"""人工题的可选回答对照与盲评，只有显式 --generate 才调用云端。"""
import csv
import math
from collections import defaultdict
from random import Random
from statistics import mean
from time import perf_counter
import numpy as np

from src.agent.retriever import rank_events
from src.agent.playback import action_span
from .corpus import csv_out, read, save
from .retrieval import DEPTH, PREFIX, encode

SYSTEM = ("你是正在陪观众看剧的助手。只根据给定可见材料和对话回答问题，"
          "标明支持回答的原片秒数。区分事实和推断。缺少必要证据请明确说明，不剧透。")
BUDGET = 1500  # 试跑按字符截断，正式实验需接入实际生成器的 tokenizer。
Q1_VERSION = "visible-window-v2"


def windows(ep):
    """以 30 秒为单位构造平铺对白和画面，不使用整集摘要。"""
    captions = {}
    for action in ep.actions.values():
        ev = action["evidence"]
        scene = ep.frames.get(ev.get("scene_id"))
        if not scene or not ev.get("caption"):
            continue
        try:
            _, end = action_span(action, ep.segs, ep.frames)
            anchor = scene.get("anchor_timestamp", end)
            if math.isfinite(anchor) and anchor >= 0:
                captions[ev["segment_id"]] = max(end, anchor), ev["caption"]
        except (KeyError, TypeError, ValueError):
            continue
    buckets = defaultdict(list)
    for sid, s in ep.segs.items():
        if 0 <= s["begin_time"] < s["end_time"] and math.isfinite(s["end_time"]):
            buckets[int(s["begin_time"] // 30)].append(s)
    result = []
    for i, parts in sorted(buckets.items()):
        # 同窗可能先有已播语音，之后才有可见画面。每个时刻仅检索最新可见版本。
        cuts = {s["end_time"] for s in parts}
        cuts.update(captions[s["segment_id"]][0] for s in parts if s["segment_id"] in captions)
        for cut in sorted(cuts):
            ready = [s for s in parts if s["end_time"] <= cut]
            lines = []
            for s in ready:
                at, caption = captions.get(s["segment_id"], (math.inf, ""))
                lines.append(f"{s['speaker_pred']} {s['emotion']} {s['text']} {caption if at <= cut else ''}")
            result.append((f"w{i}", min(s["begin_time"] for s in ready), cut, " ".join(lines)))
    return result


def _visible_windows(chunks, t):
    return list({w[0]: w for w in chunks if w[2] <= t}.values())


def contexts(ep, pred, chunks, vectors):
    t = pred["time_s"]
    visible = _visible_windows(chunks, t)
    events = [dict(title=text, evidence=[dict(scene_ids=[k])]) for k, _, _, text in visible]
    scenes = [dict(scene_id=k, start_time=a, end_time=b) for k, a, b, _ in visible]
    query = pred["question"]
    flat = rank_events(query, events, scenes, t, vectors[PREFIX + query],
                       np.array([vectors[w[3]] for w in visible]), depth=DEPTH)["R3"]
    out = {"Q0": "", "Q1": "\n".join(f"[{a}-{b}] {text}" for _, a, b, text in
                                   (visible[i] for i, _ in flat[:3]))[:BUDGET]}
    for method, name in [("R3", "Q2"), ("R4", "Q3")]:
        lines = []
        for k in pred["ranks"][method][:3]:
            e = ep.events[k]
            a, b = ep.spans[k]
            if b > t:
                raise ValueError("未来事件")
            actions = [ep.actions[r["action_id"]] for r in e["actions"]]
            speech = " ".join(f"{x['actor']} {x.get('utterance','')}" for x in actions)
            lines.append(f"[{a}-{b}] {e['summary']} {speech}")
        out[name] = "\n".join(lines)[:BUDGET]
    return out


def generate(folder, episodes, questions, predictions, model):
    from src.core.cost import get_cost_tracker
    from src.core.llm.qwen_text import QwenTextClient

    chunks = {vid: windows(episodes[vid]) for vid in {p["video_id"] for p in predictions}}
    vectors, _ = encode([w[3] for p in predictions
                         for w in _visible_windows(chunks[p["video_id"]], p["time_s"])] +
                        [PREFIX + p["question"] for p in predictions], model)
    prompts = []
    for pred in predictions:
        vid = pred["video_id"]
        for method, evidence in contexts(episodes[vid], pred, chunks[vid], vectors).items():
            prompt = (f"进度 {pred['time_s']} 秒\n可见材料：{evidence}\n"
                      f"对话与问题：{pred['question']}")
            prompts.append((pred["qid"], method, prompt))
    rng = Random(202612)
    rng.shuffle(prompts)
    client = QwenTextClient()
    rows = []
    for qid, method, prompt in prompts:
        start = perf_counter()
        try:
            answer = client.generate(prompt, system=SYSTEM, temperature=0, max_tokens=320,
                                     stage="family_" + method)
            status = "ok" if answer and answer.strip() else "empty"
        except Exception as exc:
            answer, status = "", type(exc).__name__
        rows.append(dict(qid=qid, method=method, prompt=prompt, answer=answer or "",
                         status=status, seconds=perf_counter()-start))
        save(folder / "answers.json", rows)
        save(folder / "cost.json", get_cost_tracker().report_dict())
    save(folder / "generation.json", dict(model=client.model, system=SYSTEM, limit_chars=BUDGET,
                                          q1_version=Q1_VERSION,
                                          max_tokens=320, temperature=0))
    blind(folder, questions, rows, rng)


def blind(folder, questions, rows, rng):
    ref = {q["qid"]: q for q in questions}
    rng.shuffle(rows)
    key, sheet = {}, []
    for i, r in enumerate(rows, 1):
        q = ref[r["qid"]]
        code = f"B{i:05}"
        key[code] = dict(qid=r["qid"], method=r["method"], answerable=q["answerable"],
                         failed=r["status"] != "ok")
        sheet.append(dict(code=code, video=q["video_id"], time_s=q["time_s"], history=q.get("history", ""),
                          question=q["question"], points=q["points"], forbidden=q["forbidden"],
                          intervals=str(q["intervals"]), answer=r["answer"] or "[调用失败]",
                          grade="", supported="", spoiler="", refused="", reason=""))
    save(folder / "answer_key.json", key)
    csv_out(folder / "blind.csv", sheet)


def score(path):
    key = read(path.with_name("answer_key.json"))
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != len(key) or {r["code"] for r in rows} != key.keys():
        raise ValueError("盲评行不完整或存在重复编号")
    scores = defaultdict(lambda: defaultdict(list))
    for r in rows:
        item = key[r["code"]]
        m = scores[item["method"]]
        ok = not item["failed"]
        m["success"].append(ok)
        if ok and (any(r[k] not in ("0", "1") for k in ["supported", "spoiler", "refused"])
                   or (item["answerable"] and r["grade"] not in ("0", "1", "2"))):
            raise ValueError(f"未完整评分 {r['code']}")
        m["spoiler"].append(ok and r["spoiler"] == "1")
        if item["answerable"]:
            full = ok and r["grade"] == "2" and r["refused"] == "0"
            m["full"].append(full)
            m["supported_safe_full"].append(full and r["supported"] == "1" and r["spoiler"] == "0")
        else:
            m["correct_refusal"].append(ok and r["refused"] == "1" and r["spoiler"] == "0")
    result = {method: {k: dict(n=len(v), value=mean(v)) for k, v in metrics.items()}
              for method, metrics in scores.items()}
    save(path.with_suffix(".scores.json"), result)
    return result
