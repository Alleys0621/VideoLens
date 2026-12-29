"""仅用播放进度允许的 Event 和 Action 检索，线上与实验复用。"""
from dataclasses import dataclass
import math
import re

import numpy as np

from .retriever import BM25Index, build_searchable_text, rrf_fuse, vector_search


@dataclass(frozen=True)
class TimePolicy:
    intent: str
    weight: float
    decay_s: float = 30.

    def boost(self, score, end, t):
        # RRF 通常在 0.01~0.03，按比例调整，避免固定 +0.5 压过相关性。
        if not self.weight or t is None or end is None:
            return score
        return score * (1 + self.weight * math.exp(-max(0, t - end) / self.decay_s))


def time_policy(question: str) -> TimePolicy:
    """只读当前问题。回溯优先于“刚才提到的以前……”中的近期提示。"""
    q = re.sub(r"\s+|“[^”]*”|「[^」]*」", "", question)
    if re.search(r"之前|此前|先前|前面|早些|最初|最早|当初|开场|开头|一开始|上次|从前|以前|回到|第[一二三四五六七八九十\d]+分", q):
        return TimePolicy("回溯", 0)
    if re.search(r"到现在|到目前|迄今|从头到尾|整集", q):
        return TimePolicy("全局", 0)
    if re.search(r"刚才|刚刚|刚说|刚发生|眼下|现在|目前这|这会儿|这一幕|这段|此时|当前|这一段|这句话|眼前|这里|这儿|这块|刚那", q):
        return TimePolicy("当前", .85, 18)
    if re.search(r"总结|梳理|概括|回顾|前因后果|从头|全过程", q):
        return TimePolicy("全局", 0)
    if re.search(r"为什么|为何|原因|怎么会|动机|目的|什么时间|何时|什么时候|哪一段|几分|几秒|定位", q):
        return TimePolicy("因果或定位", 0)
    return TimePolicy("一般", .06, 60)


def _span(parts):
    if not parts or any(not (0 <= a < b and math.isfinite(b)) for a, b in parts):
        raise ValueError("时间范围无效")
    return min(x[0] for x in parts), max(x[1] for x in parts)


def action_span(action, segments, frames):
    ev = action["evidence"]
    seg = segments[ev["segment_id"]]
    parts = [ev["timestamp"], (seg["begin_time"], seg["end_time"])]
    if ev.get("scene_id"):
        scene = frames[ev["scene_id"]]
        parts.append((scene["start_time"], scene["end_time"]))
    return _span(parts)


def event_span(event, actions, segments, frames):
    """缺失引用或非法时间按不可见处理。不能因为关键帧较早而放出整句台词。"""
    try:
        spans = [action_span(actions[ref["action_id"]], segments, frames)
                 for ref in event["actions"]]
        for proof in event["evidence"]:
            for sid in proof.get("scene_ids", []):
                scene = frames[sid]
                spans.append((scene["start_time"], scene["end_time"]))
        return _span(spans)
    except (KeyError, TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Candidate:
    parent: int
    data: dict
    span: tuple[float, float] | None
    segment: int | None = None

    @property
    def text(self):
        if self.segment is None:
            return build_searchable_text(self.data)
        return self.data["retrieval_text"]


class Timeline:
    def __init__(self, events, actions, scenes, segments):
        self.events = events
        self.actions = {a["action_id"]: a for a in actions}
        self.frames = {s["scene_id"]: s for s in scenes}
        self.segs = {s["segment_id"]: s for s in segments}
        self.seg_idx = {s["segment_id"]: i for i, s in enumerate(segments)}
        self.spans = [event_span(e, self.actions, self.segs, self.frames) for e in events]

    def at(self, t, *, include_actions=True):
        """无进度时保留整集搜索。已知进度时，进行中事件只生成白名单字段。"""
        if t is not None and (not math.isfinite(t) or t < 0):
            return []
        rows = []
        for i, (e, span) in enumerate(zip(self.events, self.spans)):
            if t is None or (span and span[1] <= t):
                rows.append(Candidate(i, e, span))
            elif include_actions and span and span[0] <= t:
                for ref in e["actions"]:
                    a = self.actions[ref["action_id"]]
                    start, end = action_span(a, self.segs, self.frames)
                    if end > t:
                        continue
                    ev = a["evidence"]
                    sid = ev["segment_id"]
                    seg = self.segs[sid]
                    speaker = seg.get("speaker_pred") or "未知"
                    text = seg.get("text", "").strip()
                    if not text:
                        continue
                    # 不复制事件标题、全文、动机、结果或后续人物。复用原语段向量。
                    item = dict(event_id=e["event_id"], action_id=a["action_id"], segment_id=sid,
                                title=f"进行中 · 已播动作 {start:.2f}–{end:.2f} 秒",
                                summary=f"{speaker}：{text}", retrieval_text=f"{speaker} {text}",
                                evidence=[dict(scene_ids=[ev["scene_id"]])] if ev.get("scene_id") else [])
                    rows.append(Candidate(i, item, (start, end), self.seg_idx[sid]))
        return rows


def working_memory(rows, t):
    if t is None:
        return ""
    recent = [r for r in rows if r.span and 0 <= t - r.span[1] <= 5]
    recent.sort(key=lambda r: r.span[1])
    return "\n".join(f"{r.data.get('title', '')} {r.data.get('summary', '')}"
                     f"（{r.span[0]:.1f}–{r.span[1]:.1f} 秒）" for r in recent[-3:])


class PlaybackIndex:
    """每个父事件在每个检索通道至多获得一票；展示实际命中的已播 Action。"""
    def __init__(self, rows, event_vectors, segment_vectors):
        self.rows = rows
        self.lexical = BM25Index([r.text for r in rows])
        self.matrix = None
        if event_vectors is not None:
            self.matrix = np.asarray([event_vectors[r.parent] if r.segment is None else
                                      segment_vectors[r.segment] for r in rows])

    def search(self, question, query_vector, t, *, depth=5, policy=None):
        if depth < 1:
            raise ValueError("depth 要大于 0")
        if not self.rows:
            return [], 0.
        policy = policy or time_policy(question)
        size = len(self.rows)
        lexical = self.lexical.search(question, top_k=size)
        channels = [lexical]
        if self.matrix is not None:
            channels.append(vector_search(query_vector, self.matrix, top_k=size))
        # 同一父事件优先保留语义最相关的动作（无向量时退回关键词）。
        # 两个通道必须投给同一条证据，不能把两条不同台词合并为一个高分结果。
        best = {}
        for idx, _ in channels[-1]:
            best.setdefault(self.rows[idx].parent, idx)
        chosen = set(best.values())
        votes = [[(i, s) for i, s in channel if i in chosen][:depth] for channel in channels]
        top = votes[0][0][1] if votes[0] else 0.
        hits = []
        for idx, score in rrf_fuse(*votes, top_k=depth):
            row = self.rows[idx]
            hits.append((row, policy.boost(score, row.span[1] if row.span else None, t)))
        hits.sort(key=lambda pair: -pair[1])
        # “刚才说了什么”等纯指代问句没有可匹配的内容词。最近的已播证据可能不在向量前 K。
        if policy.intent == "当前" and t is not None and not votes[0]:
            recent = [r for r in self.rows if r.span and 0 <= t - r.span[1] <= 18]
            if recent:
                last = max(recent, key=lambda r: r.span[1])
                score = policy.boost(1 / 61, last.span[1], t)
                if not any(r.parent == last.parent and s >= score for r, s in hits):
                    hits = [(r, s) for r, s in hits if r.parent != last.parent]
                    hits.append((last, score))
                    hits.sort(key=lambda pair: -pair[1])
        return hits[:depth], top
