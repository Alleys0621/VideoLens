"""复核固定的 002B 批次，只向新目录写派生数据。"""
from collections import Counter
from datetime import datetime
import math

from .. import pilot as p, pilot_analysis as old
from ..corpus import ROOT, WORK, read, save, csv_out, digest
from ..ablation import fingerprint
from .times import extract

SOURCE = "7d2527adfb593263df38fc843c1fee6f99c4e2753700654e8567d7a640642629"
check = old.verify


def fresh(kind):
    path = WORK/"runs"/(datetime.now().strftime("%Y%m%d_%H%M%S_%f_")+kind)
    path.mkdir(parents=True)
    return path


def inspect_record(spec, rec, payload):
    check(len(rec["attempts"]) == 1, "尝试数异常")
    a, x = rec["final"], rec["attempts"][0]
    check(all(a[k] == v for k, v in spec.items()) and fingerprint(payload) == a["input_sha256"]
          and a["answer_sha256"] == p.blind_v2.answer_digest(a) and a["answer"] == x["answer"]
          and a["answer"].strip() and a["status"] == x["status"], "回答绑定不符")
    check(x["number"] == 1 and x["response_id"] and x["model_returned"] == p.MODEL
          and (x["status"], x["finish_reason"]) in (("ok", "stop"), ("incomplete", "length"))
          and math.isfinite(x["latency_s"]) and x["latency_s"] > 0, "响应异常")
    u, v = x["input_tokens"], x["output_tokens"]
    check(all(type(n) is int and n > 0 for n in (u, v)) and v <= 320
          and (x["finish_reason"] != "length" or v == 320)
          and x["estimated_cny"] == (2*u+8*v)/1_000_000, "用量异常")
    return x


def stats(rows):
    return dict(n=len(rows), inputs=sum(x["input_tokens"] for x in rows),
                outputs=sum(x["output_tokens"] for x in rows),
                cost=round(sum(x["estimated_cny"] for x in rows), 6),
                latency=old.describe([x["latency_s"] for x in rows]),
                length=old.describe([len(x["answer"]) for x in rows]))


def reconcile(cases, rows):
    report = (ROOT/"docs/evaluation/eval_002b.md").read_text(encoding="utf-8")
    published = [[s.strip() for s in line.split("|")[1:5]]
                 for line in report.splitlines() if line.startswith(("| S1 Q", "| S2 Q"))]
    for row in published:
        if row[2] == "同 A":
            row[2] = row[1]
    actual = []
    for case in cases:
        key = ("S1 " if "/第一季/" in case["qid"] else "S2 ") + case["qid"][-3:]
        a,b,c = (case["groups"][g] for g in "ABC")
        check(b["selected"] == c["selected"], "主证据不同")
        events = [" ".join(x[-3:] for x in r["selected"]) for r in (a,b)]
        lengths = "/".join(str(len(r["answer"])) + ("*" if r["finish"]=="length" else "") for r in (a,b,c))
        actual.append([key, *events, lengths])
    check(sorted(actual) == sorted(published) and len(actual)==20, "逐题报告不符")
    check([(r["input_tokens"],r["output_tokens"],round(r["latency_s"],3)) for r in rows[:3]]
          == [(253,92,4.385),(253,92,3.661),(314,119,3.413)], "首题不符")
    check([stats(rows[:n])["cost"] for n in (3,47,48)] == [.004064,.106204,.109556], "分段费用不符")
    trace = Counter(k for c in cases for d in c["groups"]["C"]["details"]
                    for k,v in d["trace"].items() if v["status"]=="rendered")
    check(trace == dict(base=57,support=42,plot_link=10), "增强呈现数不符")
    for g, expected in zip("ABC", ((38,20,6),(34,19,7),(47,19,5))):
        values = [c["groups"][g] for c in cases]
        check((sum(len(x["refs"]) for x in values),sum(bool(x["refs"]) for x in values),
               sum(bool(x["refusal"]) for x in values)) == expected
              and all(t["visible"] for x in values for t in x["refs"]), "全量时间或拒答候选不符")
    for pair, expected in zip(("AB","BC","AC"), ((7,17,1),(0,16,0),(0,15,0))):
        values = [c["pairs"][pair] for c in cases]
        check((sum(x["same_input"] for x in values),sum(x["same_answer"] is not None for x in values),
               sum(x["same_answer"] is True for x in values)) == expected, "两两比较不符")
    return trace


def time_counts(rows, times):
    result = {}
    for group in ("all","A","B","C"):
        for reason in ("all","stop","length"):
            selected = [times[x["payload_id"]] for x in rows if group in ("all",x["group"])
                        and reason in ("all",x["finish_reason"])]
            flat = [t for data in selected for t in data]
            candidates = [x for x in flat if "visible" in x]
            result[group+"/"+reason] = dict(n=len(selected), kinds=Counter(t["kind"] for t in flat),
                with_candidate=sum(any("visible" in t for t in data) for data in selected),
                candidates=len(candidates), visible=sum(t["visible"] for t in candidates),
                contained=sum(t["contained"] for t in candidates))
    return result


def audit():
    f = old.RUN
    m, s = read(f/"manifest.json"), read(f/"checkpoint.json")
    qs, idx, payload = p.blind_v2.frozen_inputs(**p.BINDING)
    plan = p.schedule(qs, idx, payload, 20261230)
    records = s["records"]
    check(m["plan"] == plan and m["mode"] == "real" and not m["faults"] and m["seed"] == 20261230
          and m["params"] == p.MODEL_PARAMS and m["model"] == p.MODEL and m["endpoint"] == p.ENDPOINT
          and m["prices"] == p.PRICES and m["limits"]["budget_cny"] == .5
          and s["digest"] == fingerprint([m, records]) == SOURCE, "冻结检查点不符")
    answers = read(f/"answers.json")
    check(len(set(payload)) == len(records) == len(answers) == 60 and list(records) ==
          [x["payload_id"] for x in plan] and answers == [r["final"] for r in records.values()], "漏行或顺序异常")
    refs = {q["qid"]: q for q in qs}
    old.check_blind(f/"blind", refs, {a["payload_id"]: a for a in answers})
    index = {i["qid"]: i for i in idx}
    rows, times = [], {}
    for spec in plan:
        pid, g, qid = spec["payload_id"], spec["method"], spec["qid"]
        x = inspect_record(spec, records[pid], payload[pid])
        rows.append(dict(**x, group=g, qid=qid, payload_id=pid, input_sha256=spec["input_sha256"],
                         answer_sha256=records[pid]["final"]["answer_sha256"]))
        spans = []
        for d in index[qid][g]["details"]:
            spans.append(d["span"])
            if d.get("support"):
                spans.append(d["support"]["span"])
        times[pid] = extract(x["answer"], refs[qid]["time_s"], spans)
    for values in ([x["response_id"] for x in rows], [a["answer_sha256"] for a in answers]):
        check(len(set(values)) == 60, "响应或回答重复")
    all_stats = stats(rows)
    summary = read(f/"summary.json")
    check(summary["statuses"] == Counter(x["status"] for x in rows)
          and summary["completed"] == summary["attempts"] == summary["requests"] == 60
          and summary["known_estimated_cny"] == all_stats["cost"]
          and summary["known_input_tokens"] == all_stats["inputs"]
          and summary["known_output_tokens"] == all_stats["outputs"]
          and summary["unpriced_attempts"] == summary["unknown_delivery"] == 0, "历史汇总不一致")
    groups = {}
    for g in "ABC":
        group = [x for x in rows if x["group"] == g]
        groups[g] = {k: stats([x for x in group if k == "all" or x["finish_reason"] == k])
                     for k in ("all", "stop", "length")}
    historical = old.analyze()
    cases = read(historical/"cases.json")
    archive = WORK/"runs/20261230_230154_842112_analysis"
    if (archive/"cases.json").exists():
        check(read(archive/"cases.json")==cases, "历史逐题分析与复算不符")
    trace = reconcile(cases,rows)
    shared = [c["qid"] for c in cases if all(x["status"] == "ok" for x in c["groups"].values())]
    ab = {c["qid"]: c["pairs"]["AB"]["same_answer"] for c in cases if c["pairs"]["AB"]["same_input"]}
    check(len(shared) == 15 and Counter(ab.values()) == {True: 1, False: 5, None: 1}, "配对不符")
    # 仅与历史报告中的公布值对账，不参与生成统计。
    expected = [(17,7285,3715,4.523,4.226,6.429,249.8,253,446,5742,17,16,29,26,5,7890,14),
                (18,7390,3501,4.103,3.692,6.395,244.8,222.5,494,5397,17,17,27,27,7,8022,15),
                (17,9345,4090,4.379,4.171,6.025,279.2,278,489,6238,16,15,38,33,4,10589,15)]
    for g, exp in zip("ABC", expected):
        group = groups[g]
        stat = read(historical/"summary.json")["groups"][g]
        chars = group["stop"]["length"]
        entries = [c["groups"][g] for c in cases]
        actual = (group["stop"]["n"], group["all"]["inputs"], group["all"]["outputs"],
                  *(round(v, 3) for v in group["all"]["latency"].values()),
                  round(chars["mean"], 1), chars["median"], chars["p95"], sum(len(x["answer"]) for x in entries),
                  stat["cited"], stat["cited_intervals"], stat["legal"], stat["contained"], stat["refusal_candidates"],
                  sum(len(x["evidence"]) for x in entries), sum(bool(x["all_gold"]) for x in entries))
        check(actual == exp and stat["references"] == stat["legal"], "报告不一致 "+g)
    out = fresh("audit002d")
    csv_out(out/"attempts.csv", [{k:v for k,v in x.items() if k != "answer"} for x in rows])
    save(out/"time_v2.json", times)
    save(out/"time_counts.json", time_counts(rows,times))
    save(out/"audit.json", dict(source=SOURCE, legacy=historical.name, groups=groups, overall=all_stats,
                                rendered=trace, archived_cases_checked=(archive/"cases.json").exists(),
                                distinct_text=len({a["answer"] for a in answers}), shared=shared, ab=ab,
                                kinds=Counter(t["kind"] for v in times.values() for t in v),
                                files={x.relative_to(f).as_posix(): digest(x) for x in f.rglob("*")
                                       if x.suffix in (".json", ".csv")}))
    return out
