"""读取已有产物。所有实验输出都在独立目录，绝不回写原片或知识库。"""
import csv
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "data/output"
WORK = ROOT / "experiments/family"
LEGACY = ROOT / "data/gt/家有儿女/001_gt.json"
S2 = "家有儿女/第二季/第001集"
EMOTIONS = "平淡语气 关切语调 开心语调 愤怒语调 悲伤语调 惊奇语调 厌恶语调 焦急语调 恐惧语调".split()
SPEAKERS = "刘梅 夏东海 刘星 夏雪 夏雨 路人".split()


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def save(p, data):
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def csv_out(p, rows):
    with p.open("w", encoding="utf-8-sig", newline="") as stream:
        if not rows:
            return
        w = csv.DictWriter(stream, fieldnames=list(rows[0]))
        w.writeheader()
        for row in rows:
            w.writerow({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
                        for k, v in row.items()})


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def normalize(text):
    return re.sub(r"[^a-z0-9一-鿿]", "", text.lower())


def interval(row):
    return row["begin_time"], row["end_time"]


def iou(x, y):
    union = max(x[1], y[1]) - min(x[0], y[0])
    return max(0, min(x[1], y[1]) - max(x[0], y[0])) / union if union > 0 else 0.


def unique(items, key):
    out = {r[key]: r for r in items}
    if len(items) != len(out) or not all(out):
        raise ValueError(f"{key} 重复或为空")
    return out


class Episode:
    def __init__(self, folder):
        self.folder = folder
        kb = read(folder / "stage3_kb.json")
        self.video = kb["video_id"]
        if self.video != folder.relative_to(OUTPUT).as_posix():
            raise ValueError(f"剧集标识与目录不符 {folder}")
        audio = read(folder / "audio.json")
        self.segs = unique(audio["segments"], "segment_id")
        self.scenes = read(folder / "visual.json")["scenes"]
        self.frames = unique(self.scenes, "scene_id")
        self.actions = unique(kb["actions"], "action_id")
        self.events = unique(kb["events"], "event_id")
        self.arcs = [set(r["related_event_ids"]) for r in kb["arc_updates"]]
        self.cost = kb.get("cost", {})
        self.start = float(audio["content_range"]["start"])
        self.end = max(float(audio["content_range"]["end"]), max(s["end_time"] for s in self.scenes))
        self.spans = {k: self.span(e) for k, e in self.events.items()}
        self.files = {f: digest(folder / f) for f in ["audio.json", "visual.json", "stage3_kb.json"]}

    def span(self, e):
        from src.agent.playback import event_span
        return event_span(e, self.actions, self.segs, self.frames)

    def visible(self, t):
        return [k for k, span in self.spans.items() if span and span[1] <= t]

    def audit(self):
        linked = set().union(*self.arcs)
        used = {r["action_id"] for e in self.events.values() for r in e["actions"]}
        return dict(video_id=self.video, segments=len(self.segs), scenes=len(self.frames),
                    actions=len(self.actions), used_actions=len(used & self.actions.keys()),
                    broken_action_refs=len(used - self.actions.keys()), events=len(self.events),
                    valid_spans=sum(map(bool, self.spans.values())), arc_updates=len(self.arcs),
                    linked_events=len(linked & self.events.keys()), broken_event_refs=len(linked - self.events.keys()),
                    emotion_outside=sum(s["emotion"] not in EMOTIONS for s in self.segs.values()),
                    p345_cny=self.cost.get("total_cost_cny"), p345_s=self.cost.get("total_latency_s"))


def load_episodes():
    folders = sorted(f.parent for f in (OUTPUT / "家有儿女").rglob("stage3_kb.json"))
    if not folders:
        raise ValueError("未发现《家有儿女》stage3_kb.json")
    return {ep.video: ep for ep in map(Episode, folders)}


def align_legacy(gt, segs):
    """旧标签仅通过一对一时间与文字匹配迁移，不使用旧预测、角色或当前模型分数筛样。"""
    candidates = {}
    for g in gt:
        text = normalize(g["text"])
        candidates[g["segment_id"]] = [s for s in segs if text and text == normalize(s["text"])
                                       and iou(interval(g), interval(s)) >= .5]
    freq = Counter(s["segment_id"] for items in candidates.values() for s in items)
    rows = []
    for g in gt:
        matches = candidates[g["segment_id"]]
        ok = len(matches) == 1 and freq[matches[0]["segment_id"]] == 1 and bool(g["speaker_gt"])
        s = matches[0] if ok else max(segs, key=lambda r: iou(interval(g), interval(r)))
        rows.append(dict(old_id=g["segment_id"], old_start=g["begin_time"], old_end=g["end_time"],
                         old_text=g["text"], old_label=g["speaker_gt"], accepted=bool(ok),
                         segment_id=s["segment_id"], start=s["begin_time"], end=s["end_time"],
                         text=s["text"], predicted=s["speaker_pred"],
                         iou=round(iou(interval(g), interval(s)), 4),
                         correct=int(g["speaker_gt"] == s["speaker_pred"]) if ok else None))
    return rows


def probes(ep):
    """用本集唯一长台词回查来源事件，关联只在构造评测集时使用。"""
    count = Counter(normalize(s["text"]) for s in ep.segs.values())
    sources = {}
    for eid, e in ep.events.items():
        for ref in e["actions"]:
            action = ep.actions.get(ref["action_id"])
            if action:
                sources.setdefault(action["evidence"].get("segment_id"), set()).add(eid)
    for sid, s in ep.segs.items():
        text = normalize(s["text"])
        if len(text) < 8 or count[text] != 1 or len(sources.get(sid, ())) != 1:
            continue
        # 固定两分钟检查点，避免利用目标事件的结束时间出题。
        t = min(ep.end, math.ceil(s["end_time"] / 120) * 120)
        if s["end_time"] <= t:
            yield dict(qid=f"{ep.video}/{sid}", video_id=ep.video, time_s=t, question=s["text"],
                       gold=[[next(iter(sources[sid]))]], kind="台词回查", answerable=True)
