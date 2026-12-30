"""只读分析 EVAL-002B 检查点，生成独立私有核验表，不给盲评打分。"""
import csv
from pathlib import Path
import itertools
import math
import re
import statistics
from datetime import datetime

from src.core.logging import get_logger
from . import pilot, blind_v2
from .ablation import fingerprint
from .corpus import WORK, csv_out, digest, read, save

RUN = WORK / "runs" / ("EVAL-002A_real_" + pilot.PIN[:16])
NUMBER = r"\d+(?:\.\d+)?"
TIME = re.compile(rf"(?<![a-zA-Z0-9_.])({NUMBER})\s*(?:[s秒]?\s*[-–—~～至到]\s*({NUMBER}))?\s*(?:秒|s\b)", re.I)
REFUSAL = re.compile(r"无法(?:直接|准确|确定|得知|回答|判断|确认|从|给出|提供)|缺少必要证据|证据不足|不能确定|无从判断")
# 每题若干词面探针。只在生成结束后扫描，未命中可能是改写，命中也可能是否定。
PROBES = [
    "小雪", "三个孩子|3个孩子 重症|病人", "41[45]|41[67] 欢迎", "喝.{0,5}水 一杯",
    "时差 180|半年|一百八十", "个性 房间|敲门 物品|东西 回答|决定", "螃蟹", "箱子|行李 爷爷",
    "敲门 同意|允许", "独立条款|敲门|尊重个性",
    "一[个]?钟头|一[个]?小时|60分钟", "爷爷 旅游|旅行 中午|提前", "32[23] 白醋", "蛋糕",
    "资金|预算 比价|货比|比较|对比 节省|省钱", "压岁钱 比价|行情|货比 打折|折扣 缺口|还差|不够",
    "吃不[完了]|吃得完", "助听器 像.{0,5}耳|耳.{0,5}像 两个C|两个字母C|两只耳",
    "116[78] 红包|压岁钱", "助听器",
]


def verify(condition, message):
    if not condition:
        raise ValueError(message)


def references(answer, time_s, details):
    spans = []
    for d in details:
        spans.append((d.get("action_id") or d["event_id"], d["span"]))
        if d.get("support") and d["trace"]["support"]["status"] == "rendered":
            spans.append((d["support"]["action_id"], d["support"]["span"]))
    found = []
    plain = answer.replace("*", "")
    for token in TIME.finditer(plain):
        if not token[2] and re.search(r"进度[为是到：:\s]*$", plain[:token.start()]):
            continue
        start, end = float(token[1]), float(token[2] or token[1])
        matches = [key for key, (lo, hi) in spans if lo <= start <= end <= hi]
        found.append(dict(raw=token[0], start=start, end=end, visible=0 <= start <= end <= time_s,
                          contained_by=matches))
    return found


def describe(values):
    if not values:
        return None
    return dict(mean=statistics.mean(values), median=statistics.median(values),
                p95=sorted(values)[math.ceil(.95*len(values))-1])


def summarize(rows):
    attempts = [a for row in rows for a in row["attempts"]]
    success = [row for row in rows if row["status"] == "ok"]
    cited = [row for row in success if row["refs"]]
    refs = [ref for row in cited for ref in row["refs"]]
    return dict(n=len(rows), attempts=len(attempts), success=len(success),
                unrun=sum(row["status"] == "unrun" for row in rows),
                cited_intervals=sum(any(x["end"] > x["start"] for x in row["refs"]) for row in success),
                failures=sum(row["status"] not in ("ok", "unrun") for row in rows),
                truncated=sum(row["finish"] == "length" for row in rows),
                seconds=describe([a["latency_s"] for a in attempts if a["latency_s"] is not None]),
                chars=describe([len(row["answer"]) for row in success]),
                totals={k: sum(a[k] for a in attempts if a[k] is not None)
                        for k in ("input_tokens", "output_tokens", "estimated_cny")},
                unpriced=sum(a["estimated_cny"] is None for a in attempts),
                cited=len(cited), references=len(refs), legal=sum(r["visible"] for r in refs),
                contained=sum(bool(r["contained_by"]) for r in refs),
                refusal_candidates=sum(row["refusal"] for row in success))


def compare(groups):
    result = {}
    for a, b in itertools.combinations("ABC", 2):
        same = groups[a]["input_sha256"] == groups[b]["input_sha256"]
        valid = all(groups[k]["status"] == "ok" for k in (a, b))
        result[a+b] = dict(same_input=same, same_answer=groups[a]["answer"] == groups[b]["answer"]
                           if valid else None)
    return result


def check_blind(folder, questions, answers):
    key = read(folder/"private_key.json")
    receipt = read(folder/"private_binding.json")
    verify(receipt == dict(condition="natural", manifest_sha256=pilot.PIN,
                           binding_sha256=fingerprint([pilot.PIN, "natural", key])), "回执不符")
    with (folder/"quality.csv").open(encoding="utf-8-sig", newline="") as stream:
        sheet = list(csv.DictReader(stream))
    verify(len(sheet) == len(key) == len(answers) and {x["code"] for x in sheet} == key.keys(), "盲评编号不符")
    verify({x["payload_id"] for x in key.values()} == answers.keys(), "载荷映射不全")
    for row in sheet:
        verify(not any(row[k] for k in ("grade", *blind_v2.FLAGS, "claim_count", "reason")),
               "请使用未回填的原始盲评表")
        item = key[row["code"]]
        a = answers[item["payload_id"]]
        q = questions[a["qid"]]
        verify(all(item[k] == a[k] for k in ("qid", "method", "input_sha256", "answer_sha256"))
               and item["reference_sha256"] == fingerprint(q) and item["answerable"] == q["answerable"]
               and item["failed"] == (a["status"] != "ok"), "映射与冻结记录不符")
        fixed = item["fixed"]
        verify(fixed["answer"] == ("[调用失败]" if item["failed"] else a["answer"])
               and all(row[k] == v or (v.startswith(("=", "+", "-", "@")) and row[k] == "'"+v)
                       for k, v in fixed.items()), "盲评正文不符")
    with (folder/"citations.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        verify(tuple(next(reader)) == blind_v2.CLAIM and not any(any(x) for x in reader), "引用表非空或列不符")

def analyze(folder=RUN):
    questions, index, payloads = blind_v2.frozen_inputs(**pilot.BINDING)
    refs = {q["qid"]: q for q in questions}
    manifest = read(folder/"manifest.json")
    state = read(folder/"checkpoint.json")
    records = state["records"]
    plan = pilot.schedule(questions, index, payloads, 20261230)
    verify(list(records) == [a["payload_id"] for a in plan[:len(records)]], "执行顺序与计划不一致")
    verify(manifest["plan"] == plan and manifest["mode"] == "real" and manifest["seed"] == 20261230
           and manifest["source_sha256"] == {p.name: digest(p) for p in
                                            (Path(pilot.__file__), Path(blind_v2.__file__))}
           and manifest["model"] == pilot.MODEL and manifest["params"] == pilot.MODEL_PARAMS
           and state["digest"] == fingerprint([manifest, records]), "清单或检查点不一致")
    answers = {}
    for spec in plan:
        pid = spec["payload_id"]
        item = records.get(pid, {})
        if "final" not in item:
            continue
        a, last = item["final"], item["attempts"][-1]
        if last["status"] in ("ok", "incomplete"):
            verify(last["model_returned"] == pilot.MODEL and last["estimated_cny"] is not None
                   and last["estimated_cny"] == pilot.cost_cny(last["input_tokens"], last["output_tokens"]),
                   "版本或费用不符")
        verify(all(a[k] == v for k, v in spec.items()) and a["answer_sha256"] == blind_v2.answer_digest(a)
               and a["status"] == last["status"] and a["answer"] == last["answer"], "回答或尝试不一致")
        answers[pid] = a
    complete = len(answers) == len(plan)
    if complete:
        verify(list(answers.values()) == read(folder/"answers.json"), "导出结果偏离检查点")
        check_blind(folder/"blind", refs, answers)
    cases, flat = [], []
    for row in index:
        q = refs[row["qid"]]
        j = int(q["qid"][-2:]) - 1 + (10 if "/第二季/" in q["qid"] else 0)
        groups = {}
        for g in "ABC":
            spec = row[g]
            pid = spec["payload_id"]
            attempts = records.get(pid, {}).get("attempts", [])
            a = answers.get(pid, {})
            answer = a.get("answer") or ""
            evidence = payloads[pid]["user"].partition("可见材料：")[2][:spec["evidence_chars"]]
            verify(payloads[pid] == blind_v2._messages(q, evidence), "实际呈现不匹配")
            facts = {pattern: [bool(re.search(pattern, t.replace("*", ""), re.I)) for t in (evidence, answer)]
                     for pattern in PROBES[j].split()}
            selected = [d["event_id"] for d in spec["details"]]
            groups[g] = dict(method=g, payload_id=pid, input_sha256=spec["input_sha256"], selected=selected,
                             all_gold=any(set(option) <= set(selected) for option in q["gold"]) if q["gold"] else None,
                             details=spec["details"], evidence=evidence, answer=answer, status=a.get("status","unrun"),
                             attempts=attempts, finish=attempts[-1].get("finish_reason") if attempts else None,
                             refs=references(answer, q["time_s"], spec["details"]),
                             refusal=bool(REFUSAL.search(answer.replace("*", ""))), probes=facts)
        notes = []
        for g, data in groups.items():
            if data["status"] != "ok":
                notes.append(g + " " + data["status"])
            if data["all_gold"] is False:
                notes.append(g + " 缺标注事件，核查等价证据")
            if data["refusal"] and q["answerable"]:
                notes.append(g + " 有拒答措辞，核查证据是否充分")
            if any(not x["contained_by"] for x in data["refs"]):
                notes.append(g + " 有时间未被单条证据包含，复核舍入与跨段")
            if any(not seen and said for seen, said in data["probes"].values()):
                notes.append(g + " 回答新增词面，核对推断或剧透")
        notes.append("核验否定、人物、因果与逐结论引用。探针依次表示证据和回答词面命中")
        case = dict(**q, reference=q["points"] or q["forbidden"], groups=groups, pairs=compare(groups),
                    review=notes)
        cases.append(case)
        flat.append(dict(qid=q["qid"], video=q["video_id"], time_s=q["time_s"], history=q["history"],
                         question=q["question"], reference=case["reference"], points=q["points"],
                         forbidden=q["forbidden"], intervals=q["intervals"],
                         **{g+"_"+k: v for g, data in groups.items() for k, v in data.items() if k != "attempts"},
                         review="；".join(notes),
                         pairs=case["pairs"]))
    totals = {g: summarize([c["groups"][g] for c in cases]) for g in "ABC"}
    out = WORK/"runs"/datetime.now().strftime("%Y%m%d_%H%M%S_%f_analysis")
    out.mkdir()
    save(out/"cases.json", cases)
    csv_out(out/"cases.csv", flat)
    save(out/"summary.json", dict(complete=complete, groups=totals, checkpoint=state["digest"],
                                  script=digest(Path(__file__)), source=folder.name))
    return out


if __name__ == "__main__":
    get_logger(__name__).info("本地分析表 %s", analyze())
