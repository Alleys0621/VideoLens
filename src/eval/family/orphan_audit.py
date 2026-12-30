"""只读核对已有动作、事件引用及 P2 中间产物。"""
from collections import Counter, defaultdict
from datetime import datetime

from src.agent.playback import action_span
from src.core.helpers.json_utils import save_json
from src.core.logging import get_logger
from .answers import windows, _visible_windows
from .corpus import ROOT, WORK, csv_out, load_episodes, read


def inspect_episode(ep, batch_size=8):
    kb = read(ep.folder/"stage3_kb.json")
    intermediate = ep.folder/"stage3_dryrun.json"
    dry = read(intermediate) if intermediate.exists() else None
    visual = read(ep.folder/"visual.json")
    owners = defaultdict(list)
    scenes = set()
    for eid, event in ep.events.items():
        for ref in event["actions"]:
            owners[ref["action_id"]].append(eid)
        for ref in event["evidence"]:
            scenes.update(ref.get("scene_ids", []))
    ordered = list(ep.actions)
    assigned = ep.actions.keys() & owners.keys()
    segments = {ep.actions[k]["evidence"]["segment_id"] for k in assigned}
    chunks = _visible_windows(windows(ep), ep.end)
    batches = {k: i//batch_size+1 for i, k in enumerate(ordered)}
    cross = sum(len({batches[r["action_id"]] for r in event["actions"] if r["action_id"] in batches}) > 1
                for event in ep.events.values())

    def neighbor(i, step):
        for j in range(i+step, len(ordered) if step > 0 else -1, step):
            parent = owners.get(ordered[j])
            if parent:
                return (ordered[j], parent, [ep.events[k]["title"] for k in parent])
        return None

    rows = []
    for i, aid in enumerate(ordered):
        if aid in assigned:
            continue
        a = ep.actions[aid]
        ev = a["evidence"]
        seg, frame = ep.segs[ev["segment_id"]], ep.frames[ev["scene_id"]]
        start, end = action_span(a, ep.segs, ep.frames)
        kf = ev.get("keyframe")
        before, after = neighbor(i, -1), neighbor(i, 1)
        rows.append(dict(video=ep.video, action_id=aid, ordinal=i+1, batch=batches[aid],
                         position=i%batch_size+1, segment_id=ev["segment_id"], scene_id=ev["scene_id"],
                         begin=seg["begin_time"], end=seg["end_time"], visible_start=start, visible_at=end,
                         speaker=seg["speaker_pred"], actor=a.get("actor"), voice_score=seg.get("vp_score"),
                         speech=seg["text"], utterance=a.get("utterance"), anchor=frame["anchor_timestamp"],
                         ocr=visual.get("ocr", {}).get(str(frame["index"])), caption=ev.get("caption"),
                         keyframe=kf, frame_exists=bool(kf and (ROOT/kf).is_file()),
                         previous=before, following=after,
                         same_parent=bool(before and after and set(before[1]) & set(after[1])),
                         scene_referenced=ev["scene_id"] in scenes, segment_shared=ev["segment_id"] in segments,
                         q1_window=any(w[0] == f"w{int(seg['begin_time']//30)}" and seg["text"] in w[3]
                                       for w in chunks)))
    stats = dry["stats"] if dry else {}
    return rows, dict(inputs=ep.files, events=len(ep.events), actions=len(ordered), missing=len(rows),
                      invalid=sorted(owners.keys()-ep.actions.keys()), repeated=sum(len(x)>1 for x in owners.values()),
                      positions=Counter(r["position"] for r in rows), affected_batches=len({r["batch"] for r in rows}),
                      fully_missing_batches=len(set(batches.values())-{batches[k] for k in assigned}),
                      batch_size_assumed=batch_size, cross_batch_events=cross,
                      p2_calls=stats.get("n_p2_calls"), p2_errors=stats.get("n_p2_errors"),
                      dryrun_equal=all(dry[k]==kb[k] for k in ("events", "actions")) if dry else None)


def run():
    details, summary = [], {}
    for video, ep in load_episodes().items():
        rows, summary[video] = inspect_episode(ep)
        details.extend(rows)
    folder = WORK/"runs"/datetime.now().strftime("%Y%m%d_%H%M%S_%f_orphans")
    folder.mkdir(parents=True)
    csv_out(folder/"actions.csv", details)
    save_json(summary, str(folder/"summary.json"))
    return folder


if __name__ == "__main__":
    get_logger(__name__).info("游离动作核验目录 %s", run())
