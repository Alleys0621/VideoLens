"""离线检索实验。预测入口只接收问题、进度与该集知识库，不读标签。"""
from collections import defaultdict
from statistics import mean
from time import perf_counter

import numpy as np

from src.agent.retriever import BM25Index, build_searchable_text, rank_events
from src.agent.playback import Timeline
from .compare import Comparison, checked_ranking

MODEL = "BAAI/bge-small-zh-v1.5"
PREFIX = "为这个句子生成表示以用于检索相关文章："
DEPTH = 20


def encode(texts, model_name=MODEL):
    """只加载本机权重。每次重新编码，避免复用无文本、无模型版本的在线缓存。"""
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(min(4, torch.get_num_threads()))
    tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=True)
    model = AutoModel.from_pretrained(model_name, local_files_only=True).eval()
    unique = sorted(set(texts), key=lambda x: (len(x), x))
    vectors = {}
    with torch.inference_mode():
        for i in range(0, len(unique), 24):
            batch = unique[i:i+24]
            data = tokenizer(batch, padding=True, truncation=True, max_length=512, return_tensors="pt")
            cls = model(**data).last_hidden_state[:, 0].cpu().numpy()
            vectors.update(zip(batch, cls, strict=True))
    return vectors, getattr(model.config, "_commit_hash", None)


def expand(ep, keys, hits):
    """R4 探索组。沿 R3 前三项的同集 Arc 各取最近的前序事件，每项只奖励一次。"""
    scores = dict(hits)
    pos = {k: i for i, k in enumerate(keys)}
    previous = set()
    for idx, _ in hits[:3]:
        k = keys[idx]
        for arc in ep.arcs:
            if k in arc:
                prior = [x for x in arc if x in pos and ep.spans[x][1] <= ep.spans[k][0]]
                if prior:
                    previous.add(pos[max(prior, key=lambda x: (ep.spans[x][1], x))])
    for idx in sorted(previous):
        scores[idx] = scores.get(idx, 0.) + 1 / 61
    return sorted(scores.items(), key=lambda x: -x[1])[:DEPTH]


def predict(ep, requests, vectors, current_questions=None):
    docs = {k: build_searchable_text(e) for k, e in ep.events.items()}
    indexes = {}
    comparison = Comparison(ep, vectors) if vectors is not None else None
    for qid, question, t in requests:
        keys = tuple(ep.visible(t))
        if keys not in indexes:
            entries = [docs[k] for k in keys]
            matrix = np.array([vectors[x] for x in entries]) if vectors is not None else None
            indexes[keys] = BM25Index(entries), matrix
        index, matrix = indexes[keys]
        qvec = vectors[PREFIX + question] if vectors is not None else None
        start = perf_counter()
        ranks = rank_events(question, [ep.events[k] for k in keys], ep.scenes, t, qvec, matrix,
                            depth=DEPTH, index=index, legacy_zeros=comparison is not None)
        if comparison is not None:
            ranks["R4"] = expand(ep, keys, ranks["R3"])
            result = comparison.run(keys, ranks, question, qvec, t, DEPTH,
                                    (current_questions or {}).get(qid, question))
        else:
            result = {"ranks": {"R0": [keys[i] for i, _ in ranks["R0"]]}}
        elapsed = (perf_counter()-start) * 1000
        yield dict(qid=qid, video_id=ep.video, question=question, time_s=t, candidates=len(keys),
                   lexical_zeros=sum(s == 0 for _, s in ranks["R0"]),
                   ranking_ms=round(elapsed, 4), **result)


def retrieval(episodes, questions, model):
    by_video = defaultdict(list)
    for q in questions:
        query = (q.get("history", "").strip() + " " + q["question"]).strip()
        by_video[q["video_id"]].append((q["qid"], query, q["time_s"]))
    texts = [build_searchable_text(e) for vid in by_video for e in episodes[vid].events.values()]
    texts.extend(s["text"] for vid in by_video for s in episodes[vid].segs.values())
    texts.extend(PREFIX + text for batch in by_video.values() for _, text, _ in batch)
    vectors, revision = encode(texts, model) if model and questions else (None, None)
    current = {q["qid"]: q["question"] for q in questions}
    predictions = [p for vid, req in by_video.items() for p in predict(episodes[vid], req, vectors, current)]
    return predictions, revision


def evidence_scores(ranked, groups):
    """每组内为 AND，组间为 OR。缺库证据占位符不可命中。"""
    if not groups or any(not group for group in groups):
        raise ValueError("可答题需要非空证据组")
    if len(set(ranked)) != len(ranked):
        raise ValueError("排名中有重复 ID")
    relevant = set().union(*groups)
    values = {}
    for k in [1, 3, 5]:
        recall = max(len(set(g).intersection(ranked[:k])) / len(set(g)) for g in groups)
        values[f"Recall@{k}"] = recall
        values[f"All@{k}"] = int(recall == 1)
    values["MRR@20"] = next((1/r for r, eid in enumerate(ranked[:20], 1) if eid in relevant), 0.)
    return values


def evaluate(episodes, questions, predictions):
    gold = {q["qid"]: q for q in questions}
    if len(questions) != len(gold) or len(predictions) != len(gold) or {p["qid"] for p in predictions} != gold.keys():
        raise ValueError("题号重复或遗漏")
    details = []
    buckets = defaultdict(list)
    timelines = {vid: Timeline(list(ep.events.values()), list(ep.actions.values()), ep.scenes,
                               list(ep.segs.values())) for vid, ep in episodes.items()}
    views = {}
    for p in predictions:
        q = gold[p["qid"]]
        ep = episodes[q["video_id"]]
        key = (ep.video, q["time_s"])
        if key not in views:
            available = {(r.data["event_id"], r.data["action_id"]): r.data["segment_id"]
                         for r in timelines[ep.video].at(q["time_s"]) if r.segment is not None}
            views[key] = set(ep.visible(q["time_s"])), available
        visible, available = views[key]
        target = q.get("target_segment")
        if not target and q["kind"] == "台词回查":
            target = q["qid"].rsplit("/", 1)[-1]
        for name, ranked in p["ranks"].items():
            strict = checked_ranking(p, name, visible, available, target)
            for k, aid in p.get("supports", {}).get(name, {}).items():
                if k not in ranked or k not in visible or not any(
                        ref["action_id"] == aid for ref in ep.events[k]["actions"]):
                    raise ValueError(f"无效历史动作 {k} {aid}")
            for k, path in p.get("paths", {}).get(name, {}).items():
                ends = {k, path["via"]}
                if (len(ends) != 2 or k not in ranked or not ends <= visible
                        or not 0 <= path["plot"] < len(ep.arcs) or not ends <= ep.arcs[path["plot"]]):
                    raise ValueError(f"无效剧情关联 {k} {path}")
            if not q["answerable"]:
                continue
            possible = any(set(group) <= visible for group in q["gold"])
            sc = evidence_scores(strict, q["gold"])
            details.append(dict(qid=p["qid"], video_id=ep.video, method=name, kind=q["kind"],
                                time_s=q["time_s"], question=q["question"], reachable=possible,
                                intent=p.get("intent",""), parent_recall3=evidence_scores(ranked,q["gold"])["Recall@3"],
                                action_ids=" ".join(p.get("actions", {}).get(name, {}).values()),
                                gold="|".join(" ".join(g) for g in q["gold"]),
                                top5=" ".join(ranked[:5]), **sc))
            for scope in ["全部", ep.video, "题型/" + q["kind"], "证据可见" if possible else "证据不全",
                          "时间意图/" + p.get("intent", "无")]:
                buckets[scope, name].append(sc)
    summary = [dict(scope=scope, method=name, n=len(rows),
                    **{k: round(mean(r[k] for r in rows), 6) for k in rows[0]})
               for (scope, name), rows in sorted(buckets.items())]
    return summary, details
