"""离线重放冻结预测，导出消融载荷与完整证据单元预算对照。"""
import argparse
import csv
import hashlib
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import mean, median

import numpy as np

from . import pair_preview as pair
from .corpus import ROOT, WORK, csv_out, digest, load_episodes, read, save
from .labels import make_pack, parse_labels

GROUPS = ("A", "B", "C")
CONDITIONS = ("natural", "300", "500", "800", "1500", "matched")


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def verify(source, labels, episodes):
    manifest = read(source / "manifest.json")
    pack = make_pack(episodes)
    if (manifest["mode"] != "pair-preview" or manifest["generated"]
            or manifest["version"] != pack["version"] or manifest["label_sha256"] != digest(labels)
            or manifest["inputs"] != {k: ep.files for k, ep in episodes.items()}
            or (manifest["budget_chars"], manifest["paired_depth"], manifest["evidence_limit"])
            != (pair.BUDGET, pair.DEPTH, pair.LIMIT)):
        raise ValueError("运行模式、数据、标签或预算与原运行不一致")
    source_id = hashlib.sha256(json.dumps(manifest["source_sha256"], sort_keys=True).encode()).hexdigest()
    version = dict(input=manifest["version"], model=manifest["model"],
                   revision=manifest["model_revision"], source=source_id)
    if not version["revision"]:
        raise ValueError("缺少历史模型快照版本")
    questions, _, _ = parse_labels(pack, labels)
    previews = read(source / "pair_preview.json")
    predictions = read(source / "pair_predictions.json")
    rows, audit = pair.audit_pairs(episodes, questions, predictions, version, previews)
    audit["answerability"] = dict(Counter("可答" if q["answerable"] else "不可答" for q in questions))
    checks = read(source / "pair_checks.json")
    with (source / "pairs.csv").open(encoding="utf-8-sig", newline="") as f:
        old = list(csv.DictReader(f))
    if (old != [{k: str(v) for k, v in row.items()} for row in rows]
            or checks != {k: v for k, v in audit.items() if k != "visibility" or k in checks}):
        raise ValueError("原始比较表或汇总不一致")
    return questions, previews, rows, audit


def units(ep, record, enhanced):
    _, closed, active = pair._visible(ep, record["time_s"])
    result = []
    for item in record["presented"]:
        eid, aid, sid = (item[k] for k in ("event_id", "action_id", "segment_id"))
        row = closed[eid] if aid is None else active[eid, aid, sid]
        # 独立重建基础行，不传入融合后的 evidence、support 或剧情路径。
        identity = dict(event_id=eid, action_id=aid, segment_id=sid if aid is not None else None,
                        span=list(item["span"]))
        parts = pair.components(ep, item if enhanced else identity, row)
        if not parts["base"].startswith(item["base"]):
            raise ValueError("基础正文与时间轴不一致")
        ref = {k: item[k] for k in ("support", "plot_link") if enhanced and k in item}
        result.append(dict(**identity, **ref, parts=parts))
    return result


def allocate(items, cap):
    """先按呈现顺序放入完整正文，再按同序放入可容纳的完整增强单元。"""
    keep = [{} for _ in items]
    left = cap + 1
    for base in (True, False):
        for item, used in zip(items, keep, strict=True):
            for name, text in item["parts"].items():
                if (name == "base") != base or (not base and not used):
                    continue
                if name == "plot_link" and not any(
                        k and x["event_id"] == item["plot_link"]["via"] for x, k in zip(items, keep)):
                    continue
                if len(text) + 1 <= left:
                    used[name] = text
                    left -= len(text) + 1
    return keep


def render(record, items, group, cap=None):
    full = group == "C"
    kept = allocate(items, cap) if cap is not None else None
    lines, details = [], []
    for i, item in enumerate(items):
        parts = item["parts"]
        if kept is None:
            line = record["presented"][i]["text" if full else "base"]
            trace = pair.trace(parts, line)
        else:
            line = "\n".join(kept[i].values())
            trace = pair.trace(kept[i], line)
            for name in parts.keys() - kept[i].keys():
                trace[name] = dict(status="dropped", total=len(parts[name]), chars=0, interval=None)
        details.append(dict(**{k: v for k, v in item.items() if k != "parts"}, trace=trace,
                            line=len(lines) if line else None))
        if line:
            lines.append(line)
    evidence = "\n".join(lines)
    messages = pair._messages(record, evidence)
    if cap is None:
        original = record["messages" if full else "base_messages"]
        if messages != original or (group == "A" and messages != record["messages"]):
            raise ValueError("历史载荷不一致")
        messages = dict(original)
    elif len(evidence) > cap:
        raise ValueError("预算越界")
    counts = pair.visibility([d["trace"] for d in details])
    state = "empty_source" if not items else "infeasible" if not lines else "ok"
    stats = dict(budget=cap if cap is not None else pair.BUDGET, state=state,
                 evidence_chars=len(evidence), messages_chars=sum(map(len, messages.values())),
                 truncated=any(c["rendered"] < c["selected"] for c in counts.values()),
                 input_sha256=fingerprint(messages), visibility=counts, details=details)
    return messages, stats


def summarize(values):
    return dict(total=sum(values), mean=mean(values), median=median(values), min=min(values),
                max=max(values), p90=float(np.percentile(values, 90)), p95=float(np.percentile(values, 95)))


def summary(rows):
    result = {}
    for group in GROUPS:
        stats = [r[group] for r in rows]
        lengths = {k: summarize([s[k] for s in stats]) for k in ("evidence_chars", "messages_chars")}
        result[group] = dict(**lengths, n=len(stats), empty=sum(not s["evidence_chars"] for s in stats),
                             truncated=sum(s["truncated"] for s in stats),
                             visibility=pair.visibility([d["trace"] for s in stats for d in s["details"]]))
    result["identical"] = {a+b: sum(r[a]["input_sha256"] == r[b]["input_sha256"] for r in rows)
                           for a, b in ("AB", "BC", "AC")}
    return result


def build(episodes, previews, comparisons):
    runs = {}
    for condition in CONDITIONS:
        rows, payloads = [], {}
        for idx, compare in enumerate(comparisons):
            a, b = previews[2*idx:2*idx+2]
            ep = episodes[a["video_id"]]
            row = dict(qid=a["qid"], video_id=ep.video, time_s=a["time_s"])
            if condition == "matched":
                cap = min(runs["natural"][0][idx][g]["evidence_chars"] for g in GROUPS)
            else:
                cap = None if condition == "natural" else int(condition)
            for g, record in zip(GROUPS, (a, b, b), strict=True):
                data = units(ep, record, g == "C")
                messages, stats = render(record, data, g, cap)
                stats["payload_id"] = f"{idx*3+GROUPS.index(g)+1:04}"
                payloads[stats["payload_id"]] = messages
                row[g] = stats
            def primary(g):
                return [(d["event_id"], d["action_id"], d["segment_id"], d["trace"]["base"])
                        for d in row[g]["details"]]
            if primary("B") != primary("C"):
                raise ValueError("H3 主证据不一致")
            rows.append(row)
        runs[condition] = rows, payloads
    return runs


def table(rows, previews, comparisons):
    output = []
    for i, (row, diff) in enumerate(zip(rows, comparisons, strict=True)):
        category = "换集合" if not diff["same_set"] else "仅换序" if not diff["same_top3"] else "相同"
        for group, p in zip(GROUPS, (previews[2*i], previews[2*i+1], previews[2*i+1])):
            stats = row[group]
            fields = {f"{k}_{s}": n for k, bucket in stats["visibility"].items() for s, n in bucket.items()}
            ids = {key: [d[key] for d in stats["details"]] for key in ("event_id", "action_id", "segment_id")}
            output.append(dict(**diff, video_id=row["video_id"], time_s=row["time_s"], category=category,
                               group=group, top5=p["top5"], top3=p["top5"][:3], top3_set=sorted(p["top5"][:3]),
                               order=p["order"], **ids, **fields,
                               base_chars=row["A" if group == "A" else "B"]["evidence_chars"],
                               **{k: v for k, v in stats.items() if k not in ("visibility", "details")}))
    return output


def run(source, labels):
    from scripts.family_eval import provenance

    episodes = load_episodes()
    names = ("manifest.json", "pair_predictions.json", "pair_preview.json", "pair_checks.json", "pairs.csv")
    before = {n: digest(source/n) for n in names}
    questions, previews, comparisons, audit = verify(source, labels, episodes)
    runs = build(episodes, previews, comparisons)
    manifest = read(source/"manifest.json")
    if before != {n: digest(source/n) for n in names}:
        raise ValueError("读取期间原运行文件变化")
    cache = Path(os.environ.get("HF_HUB_CACHE", Path(os.environ.get("HF_HOME", Path.home()/".cache/huggingface"))/"hub"))
    snapshot = cache/("models--"+manifest["model"].replace("/", "--"))/"snapshots"/manifest["model_revision"]
    if not snapshot.resolve().is_relative_to(cache.resolve()):
        raise ValueError("非法快照路径")
    weights = {n: digest(snapshot/n) for n in ("config.json", "tokenizer.json", "model.safetensors")
               if (snapshot/n).is_file()}
    folder = WORK/"runs"/datetime.now().strftime("%Y%m%d_%H%M%S_%f_ablation")
    folder.mkdir(parents=True)
    save(folder/"audit.json", audit)
    save(folder/"summary.json", {c: summary(rows) for c, (rows, _) in runs.items()})
    natural = runs["natural"][0]
    csv_out(folder/"comparison.csv", table(natural, previews, comparisons))
    review = []
    for row, q in zip(natural, questions, strict=True):
        if row["time_s"] < episodes[row["video_id"]].end:
            for g in ("A", "C"):
                for d in row[g]["details"] or [{}]:
                    review.append(dict(qid=row["qid"], video_id=row["video_id"], time_s=row["time_s"],
                                       source=g, span=d.get("span"), payload_id=row[g]["payload_id"],
                                       unanswerable=not q["answerable"], event_id=d.get("event_id"),
                                       action_id=d.get("action_id"), segment_id=d.get("segment_id"),
                                       support=d.get("support"), plot=d.get("plot_link"),
                                       identity="待核验", motive="待核验", outcome="待核验",
                                       relation="待核验", result="待核验", reason=""))
    csv_out(folder/"review.csv", review)
    deltas = []
    for condition, (rows, payloads) in runs.items():
        save(folder/f"{condition}.payloads.json", payloads)
        save(folder/f"{condition}.index.json", rows)
        for i, row in enumerate(rows):
            entry = dict(qid=row["qid"], condition=condition, cap=row["A"]["budget"])
            for g in GROUPS:
                s = row[g]
                entry[g] = s["evidence_chars"]
                entry[g+"_before"] = natural[i][g]["evidence_chars"]
                entry[g+"_full"] = s["messages_chars"]
                entry[g+"_state"] = s["state"]
                for kind, counts in s["visibility"].items():
                    entry[g+"_"+kind] = counts["rendered"]
            for x, y in ("BA", "CB", "CA"):
                entry[x+"-"+y] = entry[x]-entry[y]
                entry[x+"-"+y+"_full"] = entry[x+"_full"]-entry[y+"_full"]
            deltas.append(entry)
    csv_out(folder/"lengths.csv", deltas)
    outputs = {p.name: digest(p) for p in folder.iterdir()}
    save(folder/"manifest.json", dict(mode="ablation-v1", source=source.name, source_files=before,
                                     historical=manifest, local_snapshot_files=weights,
                                     output_sha256=outputs, **provenance()))
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="重放已有配对预测，不加载模型")
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--labels", required=True, type=Path)
    args = parser.parse_args()
    print(run(args.source, args.labels))
