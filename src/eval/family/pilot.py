"""EVAL-002A 冻结 natural 载荷预实验。默认仅检查，不创建模型客户端。"""
import argparse
import csv
import os
import random
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from importlib.metadata import version
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.helpers.json_utils import load_json, save_json
from src.core.logging import get_logger
from . import blind_v2
from .ablation import fingerprint
from .corpus import ROOT, WORK, csv_out, digest

PIN = "ad0f6b121ecf83a18ddf043efeead58a62f8b5b2c7fbd25a75c660a39cfaf8cc"
BINDING = dict(source=WORK/"runs/20261230_034117_893104_ablation",
               labels=ROOT/"docs/experiments/assistant_demo.json", condition="natural", manifest_sha256=PIN)
MODEL = "qwen3.7-plus-2026-05-26"
ENDPOINT = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MODEL_PARAMS = dict(temperature=0.1, top_p=0.8, max_tokens=320, stream=False,
                    extra_body=dict(enable_thinking=False, enable_search=False))
PRICES = dict(input_per_million=2, output_per_million=8, currency="CNY")
MAX_REQUESTS = 66
BUDGET_CNY = 0.50
FAILURE_LIMIT = 2
INPUT_RESERVE = 4096
logger = get_logger(__name__)


def schedule(questions, index, payloads, seed):
    refs = {q["qid"]: q for q in questions}
    if (not 0 <= seed < 2**31 or len(index) != len(refs) or len(refs) != len(questions)
            or {r["qid"] for r in index} != refs.keys() or not index):
        raise ValueError("题号、题数或种子无效")
    rng = random.Random(seed)
    rows = list(index)
    rng.shuffle(rows)
    orders = list(permutations("ABC"))
    plan = []
    for i, row in enumerate(rows):
        if i % 6 == 0:
            rng.shuffle(orders)
            # 余下两题采用互为轮换的排列，使各组在每个位置出现 6 或 7 次。
            x, y, z = orders[0]
            j = orders.index((y, z, x))
            orders[1], orders[j] = orders[j], orders[1]
        q = refs[row["qid"]]
        if any(row[k] != q[k] for k in ("video_id", "time_s")):
            raise ValueError("问题进度不符")
        for g in orders[i % 6]:
            entry = row[g]
            pid = entry["payload_id"]
            msg = payloads[pid]
            if (set(msg) != {"system", "user"} or not all(isinstance(s, str) and s for s in msg.values())
                    or fingerprint(msg) != entry["input_sha256"]):
                raise ValueError("载荷字段或哈希不符")
            plan.append(dict(manifest_sha256=PIN, condition="natural", qid=row["qid"], method=g,
                             payload_id=pid, input_sha256=entry["input_sha256"]))
    if (len(plan) != len(payloads) or {p["payload_id"] for p in plan} != payloads.keys()
            or len({msg["system"] for msg in payloads.values()}) != 1):
        raise ValueError("载荷缺失、重复或系统指令不一致")
    return plan


def cost_cny(inputs, outputs):
    if inputs is None or outputs is None or inputs > 256000 or inputs < 0 or outputs < 0:
        return None
    return (inputs*PRICES["input_per_million"] + outputs*PRICES["output_per_million"])/1_000_000


def connect_model():
    from src.core.config import get_config
    from src.core.llm.qwen_text import QwenTextClient

    config = get_config()
    if config.dashscope_base_url.rstrip("/") != ENDPOINT or not config.dashscope_api_key:
        raise ValueError("请先核对百炼北京兼容端点和本地凭据")
    # generate 只返回文本。复用项目客户端的底层接口，保留 usage 且关闭 SDK 隐式重试。
    return QwenTextClient(model=MODEL).client.with_options(max_retries=0, timeout=60.0)


def request(client, payload, seed):
    import openai
    messages = [{"role": role, "content": payload[role]} for role in ("system", "user")]
    try:
        response = client.chat.completions.create(model=MODEL, messages=messages, seed=seed, **MODEL_PARAMS)
    except openai.APIStatusError as exc:
        return dict(status=f"http_{exc.status_code}", answer=None)
    except openai.OpenAIError as exc:
        return dict(status="unknown_delivery", error_type=type(exc).__name__, answer=None)
    usage = response.usage
    inputs = getattr(usage, "prompt_tokens", None)
    outputs = getattr(usage, "completion_tokens", None)
    choice = response.choices[0] if response.choices else None
    text = choice.message.content if choice else None
    reason = choice.finish_reason if choice else None
    if response.model != MODEL:
        status = "model_mismatch"
    elif not (text or "").strip():
        status = "empty"
    else:
        status = "ok" if reason == "stop" else "incomplete"
    return dict(status=status, answer=text, model_returned=response.model, response_id=response.id,
                input_tokens=inputs, output_tokens=outputs, finish_reason=reason,
                estimated_cny=cost_cny(inputs, outputs) if response.model == MODEL else None)


def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    save_json(data, str(tmp))
    with tmp.open("rb+") as f:
        os.fsync(f.fileno())
    os.replace(tmp, path)


def simulate(i, attempt, faults):
    if faults and i == 0 and attempt == 1:
        return dict(status="http_429", answer=None)
    if faults and i == 1:
        return dict(status="http_400", answer=None)
    return dict(status="ok", answer="【模拟回答】当前材料不足，暂时无法确认。", model_returned="mock")


def mock_score(folder):
    """只在模拟目录副本验证回填和分母，盲评空表保持不变。"""
    blind = folder/"blind"
    if load_json(str(folder/"manifest.json"))["mode"] != "mock":
        raise ValueError("只有模拟批次允许自动回填")
    with TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)
        for name in ("private_key.json", "private_binding.json", "citations.csv"):
            (root/name).write_bytes((blind/name).read_bytes())
        key = load_json(str(root/"private_key.json"))
        with (blind/"quality.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            if not key[row["code"]]["failed"]:
                row.update(grade=0, supported=0, spoiler=0, refused=1, refusal_valid=1,
                           fabrication=0, claim_count=0, reason="模拟回填，仅验证流程")
        csv_out(root/"quality.csv", rows)
        scores = blind_v2.score(root)
        return {g: dict(requests=v["failure"]["n"], failed=v["failure"]["count"],
                        answerable=v["full"]["n"], unanswerable=v["correct_refusal"]["n"])
                for g, v in scores["methods"].items()}


def spending(records, reserve):
    attempts = [a for item in records.values() for a in item["attempts"]]
    costs = [a["estimated_cny"] for a in attempts]
    unknown = costs.count(None)
    known = sum(c for c in costs if c is not None)
    return dict(requests=len(costs), unpriced_attempts=unknown, known_estimated_cny=known,
                budget_used_cny=round(known + unknown * reserve, 6))


def run(folder, *, mode="dry", seed=20261230, resume=False, faults=False, confirm_remaining=False):
    if mode not in ("dry", "mock", "real") or (faults and mode != "mock"):
        raise ValueError("模式无效，故障注入只允许模拟")
    if confirm_remaining and (mode != "real" or not resume):
        raise ValueError("确认剩余请求仅允许真实模式续跑")
    questions, index, payloads = blind_v2.frozen_inputs(**BINDING)
    plan = schedule(questions, index, payloads, seed)
    if len(plan) != 60:
        raise ValueError("冻结批次不是 60 条")
    reserve = cost_cny(INPUT_RESERVE, MODEL_PARAMS["max_tokens"])
    limits = dict(max_requests=MAX_REQUESTS, budget_cny=BUDGET_CNY, reserve_cny=reserve,
                  failure_limit=FAILURE_LIMIT, first_stage=3)
    manifest = dict(version="EVAL-002A-R1", limits=limits, mode=mode, seed=seed, faults=faults, plan=plan,
                    sdk_version=version("openai"), source_sha256={p.name: digest(p) for p in
                        (Path(__file__), Path(blind_v2.__file__))},
                    model=MODEL, params=MODEL_PARAMS, endpoint=ENDPOINT, prices=PRICES,
                    retry_429=1, timeout_seconds=60, characters=sum(len(s) for p in payloads.values()
                                                                    for s in p.values()))
    if not resume:
        folder.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(folder/"guard.sqlite", timeout=0)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        path = folder/"checkpoint.json"
        if resume:
            if load_json(str(folder/"manifest.json")) != manifest:
                raise ValueError("续跑参数、顺序或载荷不匹配")
            state = load_json(str(path))
            if state["digest"] != fingerprint([manifest, state["records"]]):
                raise ValueError("检查点被修改")
        else:
            atomic(folder/"manifest.json", manifest)
            state = dict(records={})
        records = state["records"]
        completed = sum("final" in r for r in records.values())
        if confirm_remaining and completed < 3:
            raise ValueError("确认剩余请求需真实模式续跑且首题已完成")
        logger.info("执行前核对 模式=%s 模型=%s 地址=%s 参数=%s seed=%s 限制=%s 已完成=%d/60 "
                    "用量=%s 本次允许执行至第%d条", mode, MODEL, ENDPOINT, MODEL_PARAMS, seed,
                    limits, completed, spending(records, reserve), 3 if mode == "real" and not confirm_remaining else 60)

        def checkpoint():
            state["digest"] = fingerprint([manifest, records])
            atomic(path, state)

        checkpoint()
        if mode == "dry":
            return dict(mode=mode, validated=len(plan), model_calls=0, characters=manifest["characters"])
        client = None
        failures = 0
        try:
            for i, spec in enumerate(plan):
                pid = spec["payload_id"]
                if pid in records and "final" in records[pid]:
                    item = records[pid]
                    if blind_v2.answer_digest(item["final"]) != item["final"]["answer_sha256"]:
                        raise ValueError("已保存回答摘要不匹配")
                    failures = 0 if item["final"]["status"] == "ok" else failures + 1
                    continue
                if mode == "real" and i >= 3 and not confirm_remaining:
                    return dict(mode=mode, completed=i, paused="等待人工确认", **spending(records, reserve))
                item = records.setdefault(pid, dict(attempts=[]))
                attempts = item["attempts"]
                # 请求可能已送达。中断后保留失败分母，不自动再次付费。
                if attempts and attempts[-1]["status"] == "pending":
                    attempts[-1]["status"] = "unknown_delivery"
                while not attempts or (len(attempts) == 1 and attempts[-1]["status"] == "http_429"):
                    if mode == "real":
                        used = spending(records, reserve)
                        if used["requests"] >= MAX_REQUESTS:
                            raise RuntimeError("请求次数已达上限，停止发送")
                        if round(used["budget_used_cny"] + reserve, 6) > BUDGET_CNY:
                            raise RuntimeError("预算不足，停止发送")
                        if client is None:
                            client = connect_model()
                    if attempts and mode == "real":
                        time.sleep(2)
                    attempt = dict(number=len(attempts)+1, started=datetime.now(timezone.utc).isoformat(),
                                   status="pending", answer=None, input_tokens=None, output_tokens=None,
                                   estimated_cny=None, latency_s=None, model_returned=None)
                    attempts.append(attempt)
                    checkpoint()
                    if faults and i == 2 and not resume:
                        return dict(mode=mode, simulated_interruption=True, completed=i)
                    start = time.perf_counter()
                    result = (simulate(i, len(attempts), faults) if mode == "mock"
                              else request(client, payloads[pid], seed))
                    attempt.update(**result, latency_s=round(time.perf_counter()-start, 6))
                    checkpoint()
                last = attempts[-1]
                answer = dict(**spec, status=last["status"], answer=last["answer"])
                answer["answer_sha256"] = blind_v2.answer_digest(answer)
                item["final"] = answer
                checkpoint()
                if mode == "real":
                    status = last["status"]
                    failures = 0 if status == "ok" else failures + 1
                    if status not in {"ok", "empty", "incomplete"} or failures >= FAILURE_LIMIT:
                        raise RuntimeError(f"已暂停，状态 {status}，连续失败 {failures} 条，终态不会重发")
                    if last["estimated_cny"] is None or last["estimated_cny"] > reserve:
                        raise RuntimeError("费用未知或超过单次预留，已暂停，请核对账单")
        finally:
            if client is not None:
                client.close()
        answers = [records[p["payload_id"]]["final"] for p in plan]
        attempts = [a for r in records.values() for a in r["attempts"]]
        blind = folder/"blind"
        if not blind.exists():
            with TemporaryDirectory(dir=folder) as temp:
                stage = Path(temp)/"blind"
                blind_v2.export(stage, questions, answers, index, payloads, **BINDING)
                stage.rename(blind)
        key = load_json(str(blind/"private_key.json"))
        receipt = load_json(str(blind/"private_binding.json"))
        if (receipt != dict(manifest_sha256=PIN, condition="natural",
                           binding_sha256=fingerprint([PIN, "natural", key]))
                or len(key) != len(answers) or {x["answer_sha256"] for x in key.values()}
                != {a["answer_sha256"] for a in answers}):
            raise ValueError("既有盲评目录与检查点不匹配")
        atomic(folder/"answers.json", answers)
        summary = dict(mode=mode, completed=len(answers), statuses=Counter(a["status"] for a in answers),
                       attempts=len(attempts), unknown_delivery=sum(a["status"] == "unknown_delivery"
                                                                   for a in attempts))
        if mode == "mock":
            summary.update(simulated_review=mock_score(folder), actual_cny=0, model_calls=0)
        else:
            summary.update(**spending(records, reserve),
                           known_input_tokens=sum(a["input_tokens"] or 0 for a in attempts),
                           known_output_tokens=sum(a["output_tokens"] or 0 for a in attempts))
        atomic(folder/"summary.json", summary)
        return summary


def main():
    parser = argparse.ArgumentParser(description="冻结 natural 预实验，默认 dry-run", allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    for flag in ("dry-run", "mock", "real"):
        modes.add_argument("--"+flag, action="store_const", const=flag.split("-")[0], dest="mode")
    parser.set_defaults(mode="dry")
    parser.add_argument("--seed", type=int, default=20261230)
    parser.add_argument("--simulate-faults", action="store_true")
    parser.add_argument("--confirm-remaining", action="store_true", help="核对首题后授权继续剩余载荷")
    parser.add_argument("--resume", type=Path, help="已有同模式目录")
    args = parser.parse_args()
    root = WORK/"runs"
    if args.mode == "real":
        folder = root/("EVAL-002A_real_"+PIN[:16])
    else:
        folder = args.resume or root/datetime.now().strftime("%Y%m%d_%H%M%S_%f_pilot_"+args.mode)
    if args.resume and (args.resume.resolve() != folder.resolve() or folder.resolve().parent != root.resolve()
                        or not (folder/"checkpoint.json").is_file()):
        parser.error("续跑目录不匹配或无检查点")
    logger.info("实验目录 %s", folder)
    result = run(folder, mode=args.mode, seed=args.seed, faults=args.simulate_faults, resume=bool(args.resume),
                 confirm_remaining=args.confirm_remaining)
    logger.info("预实验结果 %s", result)


if __name__ == "__main__":
    main()
