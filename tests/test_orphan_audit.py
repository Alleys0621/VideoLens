"""在合成 P2 输出中复现成功返回但没有完整覆盖动作的情况。"""
import json
from types import SimpleNamespace

from src.eval.family.corpus import save
from src.eval.family.orphan_audit import inspect_episode
from src.agent.playback import Timeline
from src.pipeline.stage3.p1_p2_actions import call_p2


def test_omission_accepted_then_audited(tmp_path):
    actions, frames, segs = {}, {}, {}
    for i, k in enumerate(("left", "gap", "right")):
        actions[k] = dict(action_id=k, evidence=dict(timestamp=[i, i+1], segment_id=k, scene_id=k))
        frames[k] = dict(index=i, scene_id=k, start_time=i, end_time=i+1, anchor_timestamp=i+.5)
        segs[k] = dict(segment_id=k, begin_time=i, end_time=i+1, speaker_pred="某人", text=k, emotion="中性")
    event = dict(event_id="E", actions=[dict(action_id=k) for k in ("left", "right")], evidence=[], title="合成")
    def stub(**kw):
        assert "gap" in kw["prompt"]
        return json.dumps({"events": [event]})
    result = call_p2(SimpleNamespace(generate=stub), "__INPUT_ACTIONS_JSON__", dict(actions=list(actions.values())))
    assert result["events"] == [event]
    ep = SimpleNamespace(video="v", folder=tmp_path, actions=actions, frames=frames, segs=segs,
                         events={"E": event}, end=3, files={})
    kb = dict(actions=list(actions.values()), events=[event])
    save(tmp_path/"stage3_kb.json", kb)
    save(tmp_path/"stage3_dryrun.json", dict(**kb, stats={"n_p2_errors": 0}))
    save(tmp_path/"visual.json", {})
    rows, stats = inspect_episode(ep)
    assert stats["dryrun_equal"] and stats["missing"] == 1 and not stats["invalid"]
    assert rows[0]["action_id"] == "gap" and rows[0]["same_parent"] and rows[0]["q1_window"]
    timeline = Timeline([event], list(actions.values()), list(frames.values()), list(segs.values()))
    assert [r.data["action_id"] for r in timeline.at(2)] == ["left"]
    event["actions"].extend([dict(action_id="left"), dict(action_id="missing")])
    _, stats = inspect_episode(ep)
    assert stats["invalid"] == ["missing"] and stats["repeated"] == 1
