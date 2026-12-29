"""混合检索: 向量 (text-embedding-v3) + BM25 + RRF 融合 + 时间邻域.

embedding 持久化到 {output}/{video_dir}/retrieval_emb.npz (首次建, 后续加载).
向量检索用 numpy 内存余弦 (362 文档量级, <1ms, 不需要向量库).
RRF 融合 BM25 + 向量双路 rank, 兼顾关键词精确匹配 + 语义匹配.
"""

from __future__ import annotations

import functools
import math
import os
import numpy as np

from src.core.config import get_config
from src.core.helpers.json_utils import load_json
from src.core.logging import get_logger

logger = get_logger()


# ============================================================
# Embedding (DashScope qwen3.7-text-embedding)
# ============================================================

def _embed_texts(texts: list[str]) -> np.ndarray:
    """调 DashScope 批量 embedding. 返回 (N, D) float32, D 由模型决定.

    模型名来自 config/pipeline.yaml: models.embedding (cfg.model_embedding).
    """
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    import dashscope

    cfg = get_config()
    dashscope.api_key = cfg.dashscope_api_key
    embed_model = cfg.model_embedding

    all_emb: list[list[float]] = []
    batch_size = 10  # DashScope embedding batch 上限
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        resp = dashscope.TextEmbedding.call(model=embed_model, input=batch)
        if resp.status_code != 200:
            raise RuntimeError(
                f"{embed_model} 调用失败: status={resp.status_code}, "
                f"code={resp.code}, msg={resp.message}"
            )
        for item in resp.output["embeddings"]:
            all_emb.append(item["embedding"])
    return np.array(all_emb, dtype=np.float32)


def embed_query(query: str) -> np.ndarray:
    """单条 query → (1024,) 向量."""
    return _embed_texts([query])[0]


# ============================================================
# 索引构建与持久化
# ============================================================

def _cache_path(video_dir: str) -> str:
    cfg = get_config()
    return os.path.join(cfg.output_root, video_dir, "retrieval_emb.npz")


@functools.lru_cache(maxsize=8)
def build_or_load_embeddings(
    video_dir: str,
) -> tuple[np.ndarray, np.ndarray, list[str], list[str]]:
    """构建或加载一集的 embedding (events.retrieval_text + segments.text).

    首次调用时 embedding (慢, ~3-10s), 持久化 .npz; 后续加载 (<100ms).
    events/segments 数量变化 (重新建库) 时自动重建.
    内存缓存: 同 video_dir 的多次调用直接返回 (lru_cache, maxsize=8).
    调用方必须把返回的 ndarray 当只读 (vector_search 等只做矩阵乘法, 安全).

    Returns:
        (events_emb, segs_emb, events_text, segs_text)
        events_emb: (N_events, 1024); segs_emb: (N_segs, 1024)
    """
    cache = _cache_path(video_dir)
    cfg = get_config()
    ep_dir = os.path.join(cfg.output_root, video_dir)

    events = load_json(os.path.join(ep_dir, "stage3_kb.json")).get("events", []) or []
    segments = load_json(os.path.join(ep_dir, "audio.json")).get("segments", []) or []
    events_text = [build_searchable_text(e) for e in events]
    segs_text = [s.get("text", "") for s in segments]

    # 快速路径: 缓存存在 + 数量匹配 → 直接加载
    if os.path.isfile(cache):
        data = np.load(cache)
        if (
            int(data["events_emb"].shape[0]) == len(events_text)
            and int(data["segs_emb"].shape[0]) == len(segs_text)
        ):
            return data["events_emb"], data["segs_emb"], events_text, segs_text

    # 慢路径: 首次建 embedding
    logger.info(
        f"[retriever] 建 embedding: {len(events_text)} events + "
        f"{len(segs_text)} segments (首次, 后续走缓存)"
    )
    events_emb = _embed_texts(events_text)
    segs_emb = _embed_texts(segs_text)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    np.savez(cache, events_emb=events_emb, segs_emb=segs_emb)
    logger.info(f"[retriever] embedding 已缓存: {cache}")
    return events_emb, segs_emb, events_text, segs_text


# ============================================================
# 向量检索 + RRF 融合
# ============================================================

def vector_search(
    query_emb: np.ndarray, doc_emb: np.ndarray, top_k: int = 5,
) -> list[tuple[int, float]]:
    """numpy 余弦相似度检索.

    Returns: [(doc_idx, cosine_score), ...] score ∈ [0,1], 降序.
    """
    if doc_emb.shape[0] == 0:
        return []
    q = query_emb / (np.linalg.norm(query_emb) + 1e-8)
    d = doc_emb / (np.linalg.norm(doc_emb, axis=1, keepdims=True) + 1e-8)
    scores = d @ q  # (N,) 余弦相似度
    top_idx = np.argsort(scores)[-top_k:][::-1]
    return [(int(i), float(scores[i])) for i in top_idx]


def rrf_fuse(
    *ranked_lists: list[tuple[int, float]], k: int = 60, top_k: int = 5,
) -> list[tuple[int, float]]:
    """RRF (Reciprocal Rank Fusion) 融合多路 rank.

    每路 ranked_list = [(idx, score), ...] (按 score 降序).
    融合公式: fused(idx) = Σ 1/(k + rank_in_list + 1).
    默认 k=60 (业界经验值).
    """
    scores: dict[int, float] = {}
    for ranked in ranked_lists:
        for rank, (idx, _) in enumerate(ranked):
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: -x[1])[:top_k]


# ============================================================
# 时间 boost (kb 分支用): 让"这块/这段"自然命中当前时间附近的事件
# ============================================================

def _event_midpoint(event: dict, scenes: list[dict]) -> float | None:
    """从 event.evidence.scene_ids 推时间中点.

    取所有匹配 scene 中点时间的中位数 (避免 outlier 拉偏).
    拿不到返回 None.
    """
    scene_ids: set[str] = set()
    for ev in event.get("evidence", []) or []:
        for sid in ev.get("scene_ids", []) or []:
            if sid:
                scene_ids.add(sid)
    if not scene_ids:
        return None
    scene_map: dict[str, float] = {}
    for s in scenes:
        sid = s.get("scene_id")
        if not sid:
            continue
        try:
            mid = (float(s.get("start_time", 0)) + float(s.get("end_time", 0))) / 2
        except (TypeError, ValueError):
            continue
        scene_map[sid] = mid
    mids = [scene_map[s] for s in scene_ids if s in scene_map]
    if not mids:
        return None
    mids.sort()
    return mids[len(mids) // 2]


def apply_time_boost(
    events_fused: list[tuple[int, float]],
    events: list[dict],
    scenes: list[dict],
    video_time: float | None,
) -> list[tuple[int, float]]:
    """RRF 融合后, 对当前时间附近的事件加距离衰减 boost, 重新排序.

    距离衰减档:
      |event_mid - video_time| ≤ 5s  → +0.5
      ≤ 30s                          → +0.3
      ≤ 60s                          → +0.1
      其他                           → 不加

    video_time 为 None 或 events_fused 为空时原样返回.
    idx 越界保护: 跳过该条不加 boost.
    """
    if video_time is None or not events_fused:
        return events_fused
    vt = float(video_time)
    boosted: list[tuple[int, float]] = []
    for idx, score in events_fused:
        if idx >= len(events):
            boosted.append((idx, score))
            continue
        ev_mid = _event_midpoint(events[idx], scenes)
        if ev_mid is None:
            boosted.append((idx, score))
            continue
        dist = abs(ev_mid - vt)
        if dist <= 5:
            boosted.append((idx, score + 0.5))
        elif dist <= 30:
            boosted.append((idx, score + 0.3))
        elif dist <= 60:
            boosted.append((idx, score + 0.1))
        else:
            boosted.append((idx, score))
    boosted.sort(key=lambda x: x[1], reverse=True)
    return boosted


# BM25 超参 (Robertson-Sparck Jones 经验值)
BM25_K1 = 1.5
BM25_B = 0.75

def _tokenize(text: str) -> list[str]:
    """jieba 切词 + 过滤空白/单字噪声."""
    import jieba
    tokens = jieba.lcut(text or "")
    return [t.strip() for t in tokens if t.strip() and len(t.strip()) > 1]


class BM25Index:
    """简单 BM25 实现, 支持 Chinese via jieba."""

    def __init__(self, docs: list[str]):
        self.docs_tokens = [_tokenize(d) for d in docs]
        self.n_docs = len(self.docs_tokens)
        self.avg_dl = (
            sum(len(t) for t in self.docs_tokens) / self.n_docs
            if self.n_docs else 0.0
        )
        # 文档频率
        self.df: dict[str, int] = {}
        for tokens in self.docs_tokens:
            for tok in set(tokens):
                self.df[tok] = self.df.get(tok, 0) + 1
        # IDF (Robertson-Sparck Jones + 1 平滑)
        self.idf: dict[str, float] = {
            tok: math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))
            for tok, df in self.df.items()
        }
        # 各文档词频
        self.tf: list[dict[str, int]] = []
        for tokens in self.docs_tokens:
            tf: dict[str, int] = {}
            for t in tokens:
                tf[t] = tf.get(t, 0) + 1
            self.tf.append(tf)

    def score(self, query_tokens: list[str], doc_idx: int) -> float:
        tf_map = self.tf[doc_idx]
        dl = sum(tf_map.values())
        if dl == 0:
            return 0.0
        score = 0.0
        denom_norm = BM25_K1 * (1 - BM25_B + BM25_B * dl / (self.avg_dl or 1.0))
        for tok in query_tokens:
            if tok not in tf_map:
                continue
            tf = tf_map[tok]
            idf = self.idf.get(tok, 0.0)
            score += idf * (tf * (BM25_K1 + 1)) / (tf + denom_norm)
        return score

    def search(self, query: str, top_k: int = 10, *, legacy_zeros: bool = False) -> list[tuple[int, float]]:
        """零分文档没有关键词证据。仅复现实验基线时允许其按原始次序参与排名。"""
        q_tokens = _tokenize(query)
        scored = [(i, self.score(q_tokens, i)) for i in range(self.n_docs)]
        if not legacy_zeros:
            scored = [(i, s) for i, s in scored if s > 0]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]


def build_searchable_text(e: dict) -> str:
    """拼接 event 的可检索文本."""
    parts = [
        e.get("title", ""),
        e.get("retrieval_text", ""),
        " ".join(e.get("keywords") or []),
    ]
    return " ".join(p for p in parts if p)


def rank_events(
    query: str, events: list[dict], scenes: list[dict], video_time: float | None,
    query_emb: np.ndarray | None, doc_emb: np.ndarray | None, *,
    depth: int = 5, index: BM25Index | None = None, legacy_zeros: bool = False,
) -> dict[str, list[tuple[int, float]]]:
    """共享基础排序。调用方先选定可见集合，事件、BM25 和向量必须同序。"""
    if depth < 1:
        raise ValueError("depth 要大于 0")
    index = index or BM25Index([build_searchable_text(e) for e in events])
    if index.n_docs != len(events):
        raise ValueError("事件与 BM25 索引数量不一致")
    lexical = index.search(query, top_k=depth, legacy_zeros=legacy_zeros)
    if query_emb is None and doc_emb is None:
        return {"R0": lexical}
    if query_emb is None or doc_emb is None or len(doc_emb) != len(events):
        raise ValueError("事件与向量数量不一致")
    dense = vector_search(query_emb, doc_emb, top_k=depth)
    fused = rrf_fuse(lexical, dense, top_k=depth)
    return {"R0": lexical, "R1": dense, "R2": fused,
            "R3": apply_time_boost(fused, events, scenes, video_time)}
