"""离线核对多事件覆盖、原句命中与可见的剧情关联。只在排序结束后使用参考答案。"""
from collections import defaultdict
from statistics import mean

from .corpus import csv_out

METHODS = ("P1", "H1", "H2", "HG", "H3", "D4", "H20")


def short(k):
    return k.rsplit("_", 1)[-1]


def focus_report(folder, episodes, questions, predictions, details, causal):
    """仅供内置单证据组开发集。动作不参与已完成事件的主指标，另计指定语段。"""
    by_qid = {p["qid"]: p for p in predictions}
    scores = {(r["qid"], r["method"]): r for r in details}
    buckets = defaultdict(list)
    paired, evidence = [], ["# 新版前三项与参考事件核对", "顺序为检索排名。时间为秒，角色和台词来自既有模型输出。"]
    for q in questions:
        qid = q["qid"]
        p, ep = by_qid[qid], episodes[q["video_id"]]
        group, = q["gold"]
        shared = any(set(group) <= arc for arc in ep.arcs)
        strata = ["全部", "同线" if shared else "无共同线", f"{len(group)}事件"] if causal else [q["kind"]]
        fields = dict(qid=qid, question=q["question"], time_s=q["time_s"],
                      group=" / ".join(strata), reference=" ".join(map(short, group)),
                      target_segment=q.get("target_segment", ""), **p["mix"])
        evidence.append(f"## {qid}　{q['question']}\n\n参考事件为 {fields['reference']}，分组为 {fields['group']}。")
        if "target_segment" in q:
            evidence.append("目标语段为 " + ep.segs[q["target_segment"]]["text"])
        for name in METHODS:
            top = p["ranks"][name][:3]
            info = scores[qid, name]
            sc = {metric: info[metric] for metric in ("Recall@1", "Recall@3", "Recall@5", "All@3", "All@5")}
            if causal:
                sc.update(first3=int(group[0] in top), last3=int(group[-1] in top),
                          none3=int(not set(top).intersection(group)))
            else:
                def exact(k):
                    aid = p["actions"][name].get(k) or p["supports"].get(name, {}).get(k)
                    return k in group and aid and ep.actions[aid]["evidence"]["segment_id"] == q["target_segment"]
                if name not in ("P1", "D4") or q["kind"] == "刚才改述":
                    sc.update(exact3=int(any(exact(k) for k in top)))
            for label in strata:
                buckets[label, name].append(sc)
            fields[name + "_top3"] = " ".join(map(short, top))
            for metric in ("Recall@3", "All@3", "All@5", "exact3"):
                if metric in sc:
                    fields[name + "_" + metric] = sc[metric]
                elif not causal:
                    fields[name + "_" + metric] = ""
        trace, supports = [], []
        for k in p["ranks"]["H3"][:3]:
            aid = p["actions"]["H3"].get(k) or p["supports"]["H3"].get(k)
            if k in p["actions"]["H3"]:
                title = "进行中，仅显示已播语段"
            else:
                a, b = ep.spans[k]
                title = f"{a:.1f}–{b:.1f}　{ep.events[k]['title']}"
            text = f"- {short(k)}　{title}"
            if aid:
                sid = ep.actions[aid]["evidence"]["segment_id"]
                seg = ep.segs[sid]
                text += f"　{seg['begin_time']:.1f}s {seg.get('speaker_pred', '')}「{seg['text']}」"
                supports.append(f"{short(k)}={sid}")
            path = p["paths"]["H3"].get(k)
            if path:
                rel = f"{short(path['via'])} → {short(k)}（arc_updates[{path['plot']}]，{path['direction']}）"
                trace.append(rel)
                text += "　关联路径 " + rel
            evidence.append(text)
        fields.update(H3_path=" / ".join(trace), H3_segments=" ".join(supports))
        paired.append(fields)
    aggregate = [dict(group=g, method=m, n=len(rows),
                      **{key: round(mean(r[key] for r in rows), 6) for key in rows[0]})
                 for (g, m), rows in buckets.items()]
    if not causal:
        for row in aggregate:
            row.setdefault("exact3", "")
    csv_out(folder / "paired.csv", paired)
    csv_out(folder / "strata.csv", aggregate)
    (folder / "证据核对.md").write_text("\n\n".join(evidence) + "\n", encoding="utf8")
    lines = ["### 专项诊断",
             "逐题对照见 paired.csv，前三项实际台词和关联路径见 证据核对.md，分层指标见 strata.csv。"]
    if causal:
        lines.extend(["同线指全部目标事件至少共享一条本集投影，首尾指指定证据链的首、末事件。"
                      "分组仅用于事后分析，不参与检索。分组有交叠。",
                      "|分组|方法|题数|Recall@3|All@3|All@5|首项@3|末项@3|",
                      "|---|---|---:|---:|---:|---:|---:|---:|"])
    else:
        lines.extend(["原句@3 要求前三项实际附带指定语段。P1 和 D4 在集末不附带历史原句，"
                      "空缺以横线表示。刚才组按进行中动作核对。",
                      "|分组|方法|题数|Recall@1|Recall@3|Recall@5|原句@3|",
                      "|---|---|---:|---:|---:|---:|---:|"])
    for r in aggregate:
        metrics = ["Recall@3","All@3","All@5","first3","last3"] if causal else [
            "Recall@1","Recall@3","Recall@5","exact3"]
        values = ["—" if key == "exact3" and r["method"] in ("P1","D4") and r["group"] == "之前改述"
                  else f"{r[key]:.2%}" for key in metrics]
        lines.append(f"|{r['group']}|{r['method']}|{r['n']}|" + "|".join(values) + "|")
    return lines
