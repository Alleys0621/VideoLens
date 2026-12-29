"""EVAL-001A 合成边界。无外部模型、服务或片源依赖。"""
from copy import deepcopy

import numpy as np
import pytest

from src.eval.family.answers import contexts, windows
from src.eval.family.corpus import Episode
from src.eval.family.retrieval import PREFIX, predict
from src.eval.family import pair_preview as pair


@pytest.fixture
def episode():
    ep = Episode.__new__(Episode)
    ep.video, ep.end = "one", 500.
    ep.segs, ep.actions, ep.frames, ep.events = {}, {}, {}, {}
    for i, t in enumerate([1, 20, 40, 60, 90]):
        k = str(i)
        ep.segs[k] = dict(segment_id=k, text=f"片段{k}", speaker_pred="角色", emotion="平静",
                          begin_time=t, end_time=t + 3)
        ep.frames[k] = dict(scene_id=k, start_time=t, end_time=t+2, anchor_timestamp=t+1)
        ep.actions[k] = dict(action_id=k, evidence=dict(segment_id=k, scene_id=k, timestamp=[t, t+2]))
        ep.events[k] = dict(event_id=k, title=f"标题{k}", summary=f"内容{k}",
                            actions=[dict(action_id=k)], evidence=[dict(scene_ids=[k])])
    ep.scenes = list(ep.frames.values())
    ep.arcs = [set(ep.events)]
    return ep


def q1(ep, t):
    chunks = windows(ep)
    vectors = {w[3]: np.ones(2) for w in chunks}
    vectors[PREFIX + "问"] = np.ones(2)
    return contexts(ep, dict(time_s=t, question="问", ranks={"R3": [], "R4": []}),
                    chunks, vectors)["Q1"]


def test_late_frame(episode):
    episode.segs["0"].update(begin_time=388, end_time=389.814)
    episode.frames["0"].update(start_time=389.374, anchor_timestamp=389.874, end_time=390.374)
    episode.actions["0"]["evidence"].update(timestamp=[389.374, 390.374], caption="未来画面")
    assert "片段0" not in q1(episode, 389.8)
    for t in [389.814, 389.874, 390.373]:
        text = q1(episode, t)
        assert "片段0" in text and "未来画面" not in text
    assert "未来画面" in q1(episode, 390.374)
    assert "未来画面" not in q1(episode, 389.814)


def sample(ep, t=500., question="为什么有片段0？", qid="q"):
    ep.spans = {k: ep.span(e) for k, e in ep.events.items()}
    q = dict(qid=qid, video_id=ep.video, question=question, history="固定语境", time_s=t,
             points="禁传必答点", forbidden="禁传禁透", gold=[["禁传答案"]], answerable=False)
    query = q["history"] + " " + question
    vec = {s["text"]: np.array([1., float(k)]) for k, s in ep.segs.items()}
    vec.update({e["title"]: np.array([1., float(k)]) for k, e in ep.events.items()})
    vec[PREFIX + query] = np.array([1., 0.])
    p = next(predict(ep, [(qid, query, t)], vec, {qid: question}))
    return q, p


def make(ep, q, p):
    return pair.build_pairs({ep.video: ep}, [q], [p], "v1")


def test_active_whitelist_and_wrong_segment(episode):
    parent = episode.events["0"]
    parent.update(title="未来标题_X", summary="剧透摘要_X", participants=["后续角色_X"],
                  outcome="结果_X", motivation="动机_X", actions=[dict(action_id=k) for k in ("0", "4")])
    q, p = sample(episode, 4)
    for record in make(episode, q, p):
        assert record["presented"][0]["kind"] == "action"
        assert record["presented"][0]["segment_id"] == "0"
        for payload in [record["messages"], record["base_messages"]]:
            assert "片段0" in payload["user"]
            assert not any(x in str(payload) for x in ("_X", "片段4", "禁传", "answerable", "gold"))
    for key in ("actions", "segment_ids"):
        bad = deepcopy(p)
        bad[key]["P1"]["0"] = "4"
        with pytest.raises(ValueError, match="P1"):
            make(episode, q, bad)
    p["actions"]["P1"].clear()
    p["segment_ids"]["P1"].clear()
    with pytest.raises(ValueError):
        make(episode, q, p)


@pytest.mark.parametrize("t", [None, -1, float("nan"), float("inf"), 500.1, False])
def test_invalid_time(episode, t):
    q, p = sample(episode, qid="bad-time")
    q["time_s"] = t
    with pytest.raises(ValueError, match="bad-time"):
        make(episode, q, p)
    del q["time_s"]
    with pytest.raises(ValueError, match="bad-time"):
        make(episode, q, p)


def test_rewind_and_same_id_in_two_videos(episode):
    other = deepcopy(episode)
    other.video = "two"
    other.events["0"]["summary"] = "另一集独有内容"
    q, p = sample(episode, 4)
    q2, p2 = sample(other, 4, qid="q2")
    for t, n in [(500, 3), (0, 0), (3.99, 0), (4, 1)]:
        a, b = sample(episode, t)
        for result in make(episode, a, b):
            assert len(result["presented"]) == n
            assert bool(result["evidence_chars"]) == bool(n)
    data = pair.build_pairs({"one": episode, "two": other}, [q, q2], [p2, p], "v")
    assert ["另一集独有内容" in row["messages"]["user"] for row in data] == [False, False, True, True]
    p2["qid"] = "q"
    with pytest.raises(ValueError):
        make(episode, q, p2)


def test_reference_and_budget_checks(episode):
    for e in episode.events.values():
        e["summary"] *= 400
    q, p = sample(episode)
    rows = make(episode, q, p)
    assert len(rows) == 2
    for r in rows:
        assert r["truncated"] and r["evidence_chars"] <= 1500
        assert len(r["presented"]) == 3
        assert [i["span"] for i in r["presented"]] == sorted(i["span"] for i in r["presented"])
        assert "禁传" not in str(r)
    assert rows == make(episode, dict(q, points="不同标签", answerable=True), p)
    rows[0]["messages"]["user"] += "禁传答案"
    with pytest.raises(ValueError):
        pair.audit_pairs({"one": episode}, [q], [p], "v1", rows)
    for preds in [[], [p, p]]:
        with pytest.raises(ValueError):
            pair.build_pairs({"one": episode}, [q], preds, "v")


def test_support_and_plot_references(episode):
    q, p = sample(episode)
    k, via, _, outside = p["ranks"]["H3"][:4]
    def path(src):
        return dict(via=src, plot=0, direction="前序" if k < src else "后续")
    p["paths"]["H3"] = {k: path(outside)}
    assert "关联事件" not in make(episode, q, p)[1]["messages"]["user"]
    p["paths"]["H3"] = {k: path(via)}
    h3 = make(episode, q, p)[1]
    assert "关联事件" in h3["messages"]["user"]
    assert "关联事件" not in h3["base_messages"]["user"]
    p["paths"]["H3"] = {k: path("foreign")}
    with pytest.raises(ValueError):
        make(episode, q, p)
    p["paths"]["H3"].clear()
    p["supports"]["H3"][k] = via
    with pytest.raises(ValueError):
        make(episode, q, p)


@pytest.mark.parametrize("args", [["run"], ["check", "--labels", "x"],
                                  ["run", "--labels", "x", "--generate"],
                                  ["run", "--labels", "x", "--bm25-only"]])
def test_cli_guard(args, monkeypatch):
    from scripts.family_eval import main
    monkeypatch.setattr("sys.argv", ["family_eval", *args, "--pair-preview"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


def test_missing_weights(episode, tmp_path, monkeypatch):
    q, _ = sample(episode)
    def missing(*args):
        raise OSError("missing")
    monkeypatch.setattr(pair, "retrieval", missing)
    with pytest.raises(RuntimeError, match="--model"):
        pair.run_preview(tmp_path, {"one": episode}, [q], {"model": "missing"})
    assert not list(tmp_path.iterdir())


def test_outputs_are_reference_free(episode, tmp_path, monkeypatch):
    from src.eval.family.corpus import read
    q, p = sample(episode)
    def fake(episodes, requests, model):
        assert set(requests[0]) == {"qid", "time_s", "question", "history", "video_id"}
        return [p], "simulation"
    monkeypatch.setattr(pair, "retrieval", fake)
    pair.run_preview(tmp_path, {"one": episode}, [q],
                     dict(model="test", source_sha256={}, version="v"))
    rows = read(tmp_path / "pair_preview.json")
    assert len(rows) == 2 and "禁传" not in str(rows)
    assert not any(read(tmp_path / "pair_checks.json")["violations"].values())
    assert rows[0]["messages"]["system"] == rows[1]["messages"]["system"]


def test_visible_window_empty_and_prefix(episode):
    assert q1(episode, 0) == ""
    assert "片段0" in q1(episode, 21) and "片段1" not in q1(episode, 21)
    assert q1(episode, 23).count("片段0") == 1 and "片段1" in q1(episode, 23)
