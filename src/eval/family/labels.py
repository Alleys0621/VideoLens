"""生成独立的本地标注任务和原片索引，导入时按语料版本、题号和证据边界复核。"""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import random
from statistics import mean

from .corpus import ROOT, WORK, S2, EMOTIONS, SPEAKERS, interval, normalize, read

TYPES = ["事实", "定位", "因果", "总结", "指代", "不可答"]
PLAN = "事实 因果 定位 事实 因果 总结 指代 因果 定位 不可答 事实 因果 事实 定位 总结 因果 指代 总结 不可答 不可答".split()


def make_pack(episodes):
    vids, tasks = {}, []
    for video, ep in episodes.items():
        movie = ROOT / "data/videos" / (video + ".mp4")
        if video == S2 and (WORK / "media/S02E001.mp4").exists():
            movie = WORK / "media/S02E001.mp4"
        events = {k: dict(span=ep.spans[k], title=e["title"], summary=e["summary"])
                  for k, e in ep.events.items() if ep.spans[k]}
        vids[video] = dict(src=Path(os.path.relpath(movie, WORK)).as_posix(), end=ep.end,
                           events=events, files=ep.files)
        rng = random.Random("vl-2026:" + video)
        for i, kind in enumerate(PLAN, 1):
            tasks.append(dict(id=f"{video}/Q{i:02}", video=video, section="问答", hint=kind))
        segs = sorted(ep.segs.values(), key=lambda s: s["begin_time"])
        for i in range(min(20, len(segs))):
            n = min(20, len(segs))
            s = rng.choice(segs[i*len(segs)//n:(i+1)*len(segs)//n])
            tasks.append(dict(id=video + "/A-" + s["segment_id"], video=video, section="语音",
                              span=interval(s), sid=s["segment_id"]))
        linked = set().union(*ep.arcs)
        samples = []
        for flag in [True, False]:
            pool = [k for k in events if (k in linked) == flag]
            samples += rng.sample(pool, min(len(pool), 10))
        for k in sorted(samples, key=lambda k: ep.spans[k]):
            tasks.append(dict(id=video + "/E-" + k.split("_")[-1], video=video, section="事件",
                              span=ep.spans[k], eid=k))
    stamp = json.dumps([tasks, {k: v["files"] for k, v in vids.items()}], sort_keys=True)
    return dict(version=hashlib.sha256(stamp.encode()).hexdigest()[:16], videos=vids,
                tasks=tasks, speakers=SPEAKERS, emotions=EMOTIONS, types=TYPES)


def write_page(pack):
    tpl = Path(__file__).with_name("annotate.html").read_text(encoding="utf8")
    data = json.dumps(pack, ensure_ascii=False).replace("<", r"\u003c")
    (WORK / "标注台.html").write_text(tpl.replace("__VL_PACK__", data), encoding="utf8")


def parse_labels(pack, path):
    data = read(path)
    if data.get("version") != pack["version"]:
        raise ValueError("任务批次或知识库版本不一致，不能直接复用事件映射")
    tasks = {t["id"]: t for t in pack["tasks"]}
    questions, audio, events, errors = [], [], [], []
    for key, item in data["labels"].items():
        try:
            task = tasks[key]
            if item.get("done") is not True:
                continue
            video = task["video"]
            info = pack["videos"][video]
            if task["section"] == "语音":
                if item["speaker"] not in SPEAKERS + ["不确定", "多人"]:
                    raise ValueError("角色无效")
                if item["emotion"] not in EMOTIONS + ["不确定"]:
                    raise ValueError("语调无效")
                if not item["transcript"].strip():
                    raise ValueError("缺少人工转写")
                audio.append((task, item))
            elif task["section"] == "事件":
                if item["faithful"] not in ["正确", "部分正确", "错误", "无法判断"]:
                    raise ValueError("缺少事件判定")
                if item["belongs"] not in ["是", "否", "无法判断"]:
                    raise ValueError("缺少应归主线判定")
                events.append((task, item))
            else:
                q, kind, t = item["question"].strip(), item["kind"], float(item["time"])
                if not q or kind not in TYPES or not (0 <= t <= info["end"]):
                    raise ValueError("问题、类别或播放时间无效")
                if kind == "指代" and not item.get("history", "").strip():
                    raise ValueError("指代题需要固定上文")
                groups, spans = [], []
                if kind == "不可答":
                    if not item.get("forbidden", "").strip():
                        raise ValueError("缺少不可答原因或禁透信息")
                else:
                    if not item.get("points", "").strip():
                        raise ValueError("缺少必答点")
                    for pair in item["intervals"].split():
                        start, end = map(float, pair.split("-"))
                        if not 0 <= start < end <= t:
                            raise ValueError("原片证据越界")
                        spans.append((start, end))
                    if not spans or (kind == "因果" and len(set(spans)) < 2):
                        raise ValueError("缺少证据时间段，因果题至少两处")
                    for group in item["groups"]:
                        if not group or len(set(group)) != len(group):
                            raise ValueError("证据组为空或重复")
                        for k in group:
                            if k != "MISSING" and info["events"][k]["span"][1] > t:
                                raise ValueError("引用了未来事件")
                        groups.append(group)
                    if not groups:
                        raise ValueError("未映射证据组")
                intent = item.get("intent") if kind in ("指代", "不可答") else kind
                if intent not in TYPES[:4]:
                    raise ValueError("缺少主意图")
                questions.append(dict(qid=key, video_id=video, time_s=t, question=q, kind=kind, intent=intent,
                                      history=item.get("history", ""), gold=groups, intervals=spans,
                                      answerable=kind != "不可答", points=item.get("points", ""),
                                      forbidden=item.get("forbidden", "")))
        except (KeyError, TypeError, ValueError) as e:
            errors.append(f"{key} {e}")
    if errors:
        raise ValueError("\n".join(errors))
    if not (questions or audio or events):
        raise ValueError("没有已完成标注，请先在标注台点击‘完成并下一条’再导出")
    return questions, audio, events


def distance(a, b):
    prev = list(range(len(b)+1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(prev[j]+1, row[-1]+1, prev[j-1]+(x != y)))
        prev = row
    return prev[-1]


def macro_f1(pairs):
    classes = sorted(set(y for y, _ in pairs))
    return mean(2*sum(y == p == c for y, p in pairs) /
                (sum(y == c for y, p in pairs) + sum(p == c for y, p in pairs))
                for c in classes) if classes else None


def manual_metrics(episodes, audio, events):
    sp, emo = [], []
    n = err = 0
    for task, item in audio:
        s = episodes[task["video"]].segs[task["sid"]]
        if item["speaker"] in SPEAKERS:
            sp.append(item["speaker"] == s["speaker_pred"])
        if item["emotion"] in EMOTIONS:
            emo.append((item["emotion"], s["emotion"]))
        gold = normalize(item["transcript"])
        if gold and item["transcript"].strip() != "[听不清]":
            n += len(gold)
            err += distance(gold, normalize(s["text"]))
    strata = {}
    for task, item in events:
        ep = episodes[task["video"]]
        linked = any(task["eid"] in arc for arc in ep.arcs)
        key = task["video"] + ("/已关联" if linked else "/未关联")
        strata.setdefault(key, Counter()).update(["摘要_" + item["faithful"], "应入主线_" + item["belongs"]])
    return dict(speaker_n=len(sp), speaker_accuracy=mean(sp) if sp else None,
                emotion_n=len(emo), emotion_macro_f1=macro_f1(emo), chars=n,
                cer=err/n if n else None, event_review=strata)


def rule_intent(text):
    """固定规则基线，不读可答性、标注类型或正确答案。"""
    if any(w in text for w in ("几分", "哪一段", "定位", "几秒", "何时", "什么时候", "时间点")):
        return "定位"
    if any(w in text for w in ("为什么", "原因", "为何", "怎么会", "怎么就", "动机", "目的")):
        return "因果"
    if any(w in text for w in ("总结", "讲了什么", "概括", "梳理", "回顾", "发生了什么")):
        return "总结"
    return "事实"


def manual_diagnostics(episodes, questions, predictions):
    from .corpus import iou
    from src.agent.playback import action_span
    ref = {q["qid"]: q for q in questions}
    intents = [(q["intent"], rule_intent(q["question"])) for q in questions]
    locations = []
    for pred in predictions:
        q = ref[pred["qid"]]
        if q["intent"] != "定位" or not q["answerable"]:
            continue
        ep = episodes[q["video_id"]]
        for name, ids in pred["ranks"].items():
            span = ep.spans[ids[0]] if ids else None
            if ids and (aid := pred.get("actions", {}).get(name, {}).get(ids[0])):
                span = action_span(ep.actions[aid], ep.segs, ep.frames)
            hit = max(q["intervals"], key=lambda pair: iou(span, pair)) if span else None
            overlap = iou(span, hit) if hit else 0
            locations.append(dict(qid=q["qid"], method=name, iou=overlap,
                                  hit_50=int(overlap >= .5),
                                  start_error=abs(span[0]-hit[0]) if hit else None))
    return dict(intent_n=len(intents), rule_macro_f1=macro_f1(intents),
                fixed_fact_macro_f1=macro_f1([(y, "事实") for y, _ in intents]),
                intent_confusion=Counter(f"{a} → {b}" for a, b in intents)), locations
