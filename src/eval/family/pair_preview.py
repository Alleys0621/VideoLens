"""同次预测的受控证据预览，不调用回答服务。"""
import hashlib
import json
import math
from collections import Counter

from src.agent.hierarchy import evidence_text, intent_mix
from src.agent.playback import Timeline, action_span, time_policy
from .answers import BUDGET, SYSTEM, Q1_VERSION
from .corpus import csv_out, save
from .retrieval import retrieval

METHODS = ("P1", "H3")
LIMIT = 3
DEPTH = 5


def public_questions(episodes, questions):
    """预测和渲染只接收这五个字段。"""
    result = []
    seen = set()
    for q in questions:
        key, vid, t = q["qid"], q["video_id"], q.get("time_s")
        if key in seen or vid not in episodes or episodes[vid].video != vid:
            raise ValueError(f"{key} 题号重复或剧集不符")
        if (type(t) not in (int, float) or not math.isfinite(t)
                or not 0 <= t <= episodes[vid].end):
            raise ValueError(f"{key} 发问时间缺失或越界")
        seen.add(key)
        result.append(dict(qid=key, video_id=vid, time_s=t, question=q["question"],
                           history=q.get("history", "").strip()))
    if not result:
        raise ValueError("配对预览需要已完成的问答题")
    return result


def _visible(ep, t):
    timeline = Timeline(list(ep.events.values()), list(ep.actions.values()), ep.scenes,
                        list(ep.segs.values()))
    rows = timeline.at(t)
    closed = {r.data["event_id"]: r for r in rows if r.segment is None}
    active = {(r.data["event_id"], r.data["action_id"], r.data["segment_id"]): r
              for r in rows if r.segment is not None}
    return timeline, closed, active


def _checked_hits(ep, view, pred, method):
    timeline, closed, active = view
    ranked = pred["ranks"][method]
    actions = pred["actions"][method]
    supports = pred["supports"].get(method, {})
    paths = pred["paths"].get(method, {})
    segments = pred["segment_ids"][method]
    if (len(ranked) > DEPTH or len(set(ranked)) != len(ranked)
            or not (actions.keys() | supports.keys() | paths.keys()) <= set(ranked)
            or segments.keys() != (actions.keys() | supports.keys())
            or actions.keys() & supports.keys() or (method == "P1" and (supports or paths))):
        raise ValueError("排名与证据引用不一致")
    hits = []
    for rank, k in enumerate(ranked, 1):
        aid, sid = actions.get(k), segments.get(k)
        row = active.get((k, aid, sid)) if k in actions else closed.get(k)
        if row is None:
            raise ValueError("未播、跨集或动作与语段不匹配")
        item = dict(rank=rank, event_id=k, span=list(row.span), action_id=aid,
                    segment_id=sid, kind="action" if aid else "event")
        if k in supports:
            support = supports[k]
            if not any(ref["action_id"] == support for ref in row.data["actions"]):
                raise ValueError("辅助动作不属于入选事件")
            action = timeline.actions[support]
            if action["evidence"]["segment_id"] != sid:
                raise ValueError("辅助动作与语段不匹配")
            span = action_span(action, timeline.segs, timeline.frames)
            if span[1] > pred["time_s"]:
                raise ValueError("辅助动作越界")
            item["support"] = dict(action_id=support, segment_id=sid, span=list(span))
        if k in paths:
            path = paths[k]
            via, plot = path["via"], path["plot"]
            if (via == k or k not in closed or via not in closed or type(plot) is not int
                    or not 0 <= plot < len(ep.arcs) or not {k, via} <= ep.arcs[plot]):
                raise ValueError("非法剧情关联")
            direction = "前序" if (row.span, k) < (closed[via].span, via) else "后续"
            if direction != path["direction"]:
                raise ValueError("剧情关联方向不符")
            if via in ranked[:LIMIT] and rank <= LIMIT:
                item["plot_link"] = dict(via=via, plot=plot, direction=direction)
        hits.append((item, row))
    return hits


def components(ep, item, row):
    title = row.data["title"] if row.segment is None else "已播动作"
    parts = {"base": f"[{item['event_id']} {row.span[0]}–{row.span[1]}s] {title}\n{row.data['summary']}"}
    if "support" in item:
        support = item["support"]
        seg = ep.segs[support["segment_id"]]
        a, b = support["span"]
        parts["support"] = f"语音识别 [{a}–{b}s] {seg.get('speaker_pred') or '未知'}：{seg['text'].strip()}"
    if "plot_link" in item:
        parts["plot_link"] = evidence_text({"plot_link": item["plot_link"]}).strip()
    return parts


def trace(parts, visible):
    """按每条证据内的字符区间追溯，不用词面猜测增强材料是否可见。"""
    if not "\n".join(parts.values()).startswith(visible):
        raise ValueError("文本与证据来源不符")
    result, start = {}, 0
    for name, value in parts.items():
        n = min(len(value), max(0, len(visible) - start))
        status = "dropped" if not n else "rendered" if n == len(value) else "partial"
        result[name] = dict(status=status, chars=n, total=len(value),
                            interval=[start, start+n] if n else None)
        start += len(value) + 1
    return result


def visibility(traces):
    result = {}
    for kind in ("base", "support", "plot_link"):
        counts = Counter(t[kind]["status"] for t in traces if kind in t)
        result[kind] = dict(selected=sum(counts.values()), rendered=counts["rendered"],
                            partial=counts["partial"], dropped=counts["dropped"])
    return result


def _render(ep, hits, causal):
    selected = hits[:LIMIT]
    if causal:
        selected = sorted(selected, key=lambda pair: pair[1].span)
    # 每项独立限额，避免一条长摘要挤掉其他已入选证据。
    quota = (BUDGET - len(selected) + 1) // max(1, len(selected))
    items = []
    for item, row in selected:
        parts = components(ep, item, row)
        base, text = parts["base"], "\n".join(parts.values())
        items.append(dict(**item, base=base[:quota], text=text[:quota],
                          truncated=len(text) > quota, base_truncated=len(base) > quota))
    return items


def _messages(q, evidence):
    return dict(system=SYSTEM, user=f"进度 {q['time_s']} 秒\n可见材料：{evidence}\n"
                f"固定上文：{q['history']}\n问题：{q['question']}")


def build_pairs(episodes, questions, predictions, version):
    requests = public_questions(episodes, questions)
    by_id = {p["qid"]: p for p in predictions}
    if len(by_id) != len(predictions) or by_id.keys() != {q["qid"] for q in requests}:
        raise ValueError("预测题号重复、缺失或多余")
    previews = []
    for q in requests:
        pred = by_id[q["qid"]]
        if (pred["video_id"] != q["video_id"] or pred["time_s"] != q["time_s"]
                or pred["question"] != (q["history"] + " " + q["question"]).strip()):
            raise ValueError(f"{q['qid']} 预测与问题不匹配")
        ep = episodes[q["video_id"]]
        view = _visible(ep, q["time_s"])
        causal = intent_mix(q["question"], time_policy(q["question"])).intent in ("因果", "即时因果")
        for method in METHODS:
            try:
                hits = _checked_hits(ep, view, pred, method)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{q['qid']} {method} 证据校验失败：{exc}") from exc
            items = _render(ep, hits, causal)
            evidence = "\n".join(i["text"] for i in items)
            base = "\n".join(i["base"] for i in items)
            previews.append(dict(**q, method=method, version=version, depth=DEPTH, limit=LIMIT,
                                 budget_chars=BUDGET, top5=[h[0]["event_id"] for h in hits],
                                 order="time" if causal else "rank", presented=items,
                                 evidence_chars=len(evidence), truncated=any(i["truncated"] for i in items),
                                 messages=_messages(q, evidence), base_messages=_messages(q, base)))
    return previews


def audit_pairs(episodes, questions, predictions, version, previews):
    # 不读取真实答案。用额外的哨兵字段主动验证参考信息不影响渲染。
    sentinel = "__EVAL_001A_PRIVATE_REFERENCE__"
    probes = [dict(q, gold=[[sentinel]], points=sentinel, forbidden=sentinel,
                   answerable=False, intervals=[sentinel], kind=sentinel) for q in questions]
    expected = build_pairs(episodes, questions, predictions, version)
    if build_pairs(episodes, probes, predictions, version) != expected or previews != expected:
        raise ValueError("最终待输入文本或溯源记录与可见证据不符")
    violations = Counter()
    requests = {q["qid"]: q for q in public_questions(episodes, questions)}
    comparisons = []
    for left, right in zip(previews[::2], previews[1::2], strict=True):
        for entry in (left, right):
            q = requests[entry["qid"]]
            ep = episodes[q["video_id"]]
            violations["cross_episode"] += int(entry["video_id"] != ep.video)
            items = entry["presented"]
            ranked = sorted(items, key=lambda x: x["rank"])
            if [i["event_id"] for i in ranked] != entry["top5"][:LIMIT]:
                raise ValueError("入选证据不是本次排名的前三项")
            for field, key in [("text", "messages"), ("base", "base_messages")]:
                text = "\n".join(i[field] for i in items)
                if len(text) > BUDGET:
                    raise ValueError("字符预算越界")
                violations["reference_fields"] += int(entry[key] != _messages(q, text)
                                                      or sentinel in str(entry[key]))
            for item in items:
                eid = item["event_id"]
                violations["cross_episode"] += int(eid not in ep.events)
                violations["future"] += int(not 0 <= item["span"][0] < item["span"][1] <= q["time_s"])
                evidence = item.get("support", item)
                aid = evidence["action_id"]
                violations["wrong_action"] += int(aid is not None and (
                    aid not in {r["action_id"] for r in ep.events[eid]["actions"]}
                    or ep.actions[aid]["evidence"]["segment_id"] != evidence["segment_id"]))
                if aid is not None:
                    violations["future"] += int(action_span(ep.actions[aid], ep.segs, ep.frames)[1] > q["time_s"])
                if "plot_link" in item and item["plot_link"]["via"] not in entry["top5"][:LIMIT]:
                    raise ValueError("提示关联了未入选事件")
        comparisons.append(dict(qid=left["qid"], same_top5=left["top5"] == right["top5"],
                                same_top3=left["top5"][:LIMIT] == right["top5"][:LIMIT],
                                same_set=set(left["top5"][:LIMIT]) == set(right["top5"][:LIMIT]),
                                same_base=left["base_messages"] == right["base_messages"],
                                same_final=left["messages"] == right["messages"],
                                p1_chars=left["evidence_chars"], h3_chars=right["evidence_chars"]))
    if any(violations.values()):
        raise ValueError(f"配对预览检查失败 {dict(violations)}")
    counts, visible = {}, {}
    for method in METHODS:
        group = [r for r in previews if r["method"] == method]
        items = [i for r in group for i in r["presented"]]
        traces = []
        for r in group:
            ep = episodes[r["video_id"]]
            _, closed, active = _visible(ep, r["time_s"])
            for i in r["presented"]:
                row = (closed[i["event_id"]] if i["kind"] == "event" else
                       active[i["event_id"], i["action_id"], i["segment_id"]])
                traces.append(trace(components(ep, i, row), i["text"]))
        visible[method] = visibility(traces)
        counts[method] = dict(records=len(group), selected=len(items),
                              active=sum(i["kind"] == "action" for i in items),
                              supports=sum("support" in i for i in items),
                              links=sum("plot_link" in i for i in items),
                              truncated=sum(r["truncated"] for r in group),
                              empty=sum(not r["presented"] for r in group),
                              chars=sum(r["evidence_chars"] for r in group))
    return comparisons, dict(pairs=len(comparisons), total=len(previews), methods=counts, visibility=visible,
                             differences={k: sum(not r[k] for r in comparisons)
                                          for k in comparisons[0] if k.startswith("same_")},
                             violations={k: violations[k] for k in
                                         ("future", "wrong_action", "cross_episode", "reference_fields")})


def run_preview(folder, episodes, questions, manifest):
    safe = public_questions(episodes, questions)
    try:
        predictions, revision = retrieval(episodes, safe, manifest["model"])
    except (OSError, ImportError, ValueError) as exc:
        raise RuntimeError("离线编码失败，请检查本地 BGE 权重和依赖，或用 --model 指向完整快照目录。") from exc
    version = dict(input=manifest["version"], model=manifest["model"], revision=revision,
                   source=hashlib.sha256(json.dumps(manifest["source_sha256"], sort_keys=True).encode()).hexdigest())
    previews = build_pairs(episodes, safe, predictions, version)
    pairs, checks = audit_pairs(episodes, safe, predictions, version, previews)
    checks["answerability"] = dict(Counter("可答" if q["answerable"] else "不可答" for q in questions))
    manifest.update(model_revision=revision, mode="pair-preview", paired_depth=DEPTH,
                    evidence_limit=LIMIT, budget_chars=BUDGET, q1_version=Q1_VERSION)
    save(folder / "pair_preview.json", previews)
    save(folder / "pair_checks.json", checks)
    csv_out(folder / "pairs.csv", pairs)
    save(folder / "pair_predictions.json", [
        {**{k: p[k] for k in ("qid", "video_id", "time_s", "question")},
         **{k: {m: p[k].get(m, {}) for m in METHODS}
            for k in ("ranks", "actions", "supports", "paths", "segment_ids")}} for p in predictions
    ])
    print(f"已核验 {len(pairs)} 对、{len(previews)} 条受控离线证据，未调用回答模型。")
