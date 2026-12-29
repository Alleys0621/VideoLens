"""FIX-001 临时剧集回归与在线检索冒烟。"""
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import numpy as np
import pytest

from src.agent import companion, retriever as rt, video_utils as vu
from src.core.helpers.json_utils import save_json


def publish(cfg, text="A", video="ep", end=4, arc="e0"):
    root = Path(cfg.output_root) / video
    events, actions, segments, scenes = [], [], [], []
    for i, value in enumerate(text):
        aid, sid, frame = f"a{i}", f"s{i}", f"f{i}"
        events.append(dict(event_id=f"e{i}", title=value, summary=value,
                           actions=[dict(action_id=aid)], evidence=[dict(scene_ids=[frame])]))
        actions.append(dict(action_id=aid, evidence=dict(segment_id=sid, scene_id=frame,
                                                        timestamp=[1, 2])))
        segments.append(dict(segment_id=sid, text=value, begin_time=1, end_time=2))
        scenes.append(dict(scene_id=frame, start_time=1, end_time=end,
                           keyframe_paths=[f"{value}.jpg"]))
    save_json(dict(events=events, actions=actions, arc_updates=[dict(related_event_ids=[arc])]),
              root / "stage3_kb.json")
    save_json(dict(segments=segments), root / "audio.json")
    save_json(dict(scenes=scenes), root / "visual.json")
    return root


@pytest.fixture
def episode(tmp_path, monkeypatch):
    cfg = SimpleNamespace(output_root=str(tmp_path), model_embedding="fake", calls=[])

    def encode(texts):
        cfg.calls.append(list(texts))
        return np.array([[{"A": 1, "B": 2}[t], 0] for t in texts], dtype=np.float32)

    for module in (rt, vu):
        monkeypatch.setattr(module, "get_config", lambda: cfg)
    monkeypatch.setattr(rt, "_embed_texts", encode)
    rt.build_or_load_embeddings.cache_clear()
    vu.load_episode_data.cache_clear()
    publish(cfg)
    yield cfg
    rt.build_or_load_embeddings.cache_clear()
    vu.load_episode_data.cache_clear()


def read_pair():
    ev, seg, titles, lines = rt.build_or_load_embeddings("ep")
    return titles[0], ev[0].tolist(), lines[0], seg[0].tolist()


def test_same_count_rebuild(episode):
    assert read_pair() == ("A", [1, 0], "A", [1, 0])
    publish(episode, "B")
    warm = read_pair()
    rt.build_or_load_embeddings.cache_clear()
    disk = read_pair()
    print("连续读取", warm, "清内存后", disk)
    expected = ("B", [2, 0], "B", [2, 0])
    assert (warm, disk) == (expected, expected)


def test_online_reload(episode):
    def run(q):
        events, actions, scenes, segments, arcs = companion._load_video_data("ep")
        _, rows, *_ = companion._retrieve(q, "ep", events, actions, scenes, segments, 5, arcs=arcs)
        return rows[0]["title"], rows[0]["support"]["text"]

    assert run("A") == ("A", "A")
    publish(episode, "B")
    assert run("B") == ("B", "B")


def test_hits_and_timings(episode):
    for phase, count in [("冷读", 2), ("内存热读", 0), ("磁盘热读", 0)]:
        if phase == "磁盘热读":
            vu.load_episode_data.cache_clear()
            rt.build_or_load_embeddings.cache_clear()
        before = len(episode.calls)
        start = perf_counter()
        events, _, _, segments = vu.load_episode_data("ep")
        result = rt.build_or_load_embeddings("ep", snapshot=(events, segments))
        elapsed = (perf_counter() - start) * 1000
        calls = len(episode.calls) - before
        print(f"{phase} {calls} 次 {elapsed:.3f} ms")
        assert calls == count
        ev, seg, titles, texts = result
        assert (events[0]["event_id"], segments[0]["segment_id"]) == ("e0", "s0")
        assert titles == texts == ["A"]
        assert ev.tolist() == seg.tolist() == [[1, 0]]
        assert not ev.flags.writeable and not seg.flags.writeable
        titles.clear()


@pytest.mark.parametrize("clear", [False, True])
@pytest.mark.parametrize("change", ["title", "text", "events", "segments", "event_id", "segment_id", "model"])
def test_ordered_inputs(episode, change, clear):
    import os
    from src.core.helpers.json_utils import load_json

    directory = publish(episode, "AB")
    rt.build_or_load_embeddings("ep")
    if clear:
        vu.load_episode_data.cache_clear()
        rt.build_or_load_embeddings.cache_clear()
    kind = "events" if change in ("title", "events", "event_id") else "segments"
    path = directory / ("stage3_kb.json" if kind == "events" else "audio.json")
    stamp = path.stat()
    data = load_json(path)
    if change == "model":
        episode.model_embedding = "fake2"
    elif change == kind:
        data[kind].reverse()
    elif change.endswith("_id"):
        data[kind][0][change] = "x0"
    else:
        data[kind][0][change] = "B"
    save_json(data, path)
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert path.stat().st_size == stamp.st_size
    ev, seg, titles, lines = rt.build_or_load_embeddings("ep")
    assert len(episode.calls) > 2
    events, _, _, segments = vu.load_episode_data("ep")
    assert (events if kind == "events" else segments) == data[kind]
    for rows, field, texts, vectors in [(events, "title", titles, ev), (segments, "text", lines, seg)]:
        assert texts == [r[field] for r in rows]
        assert vectors.tolist() == [[1 if t == "A" else 2, 0] for t in texts]


def test_scene_and_arc_change_reuse_vectors(episode):
    from src.agent.playback import Timeline
    from src.agent.hierarchy import PlotGraph
    from src.core.helpers.json_utils import load_json

    root = publish(episode, "AB")
    read_pair()
    old = companion._load_video_data("ep")
    assert Timeline(*old[:4]).at(5)
    publish(episode, "AB", end=8)
    assert not Timeline(*companion._load_video_data("ep")[:4]).at(5)
    kb = load_json(root / "stage3_kb.json")
    kb["arc_updates"][0]["related_event_ids"].append("e1")
    save_json(kb, root / "stage3_kb.json")
    new = companion._load_video_data("ep")
    closed = {r.data["event_id"]: r for r in Timeline(*new[:4]).at(9)}
    assert not PlotGraph(old[4], closed).clusters
    assert PlotGraph(new[4], closed).clusters == [(0, ("e0", "e1"))]
    kb["actions"][0]["evidence"]["timestamp"] = [1, 10]
    save_json(kb, root / "stage3_kb.json")
    assert companion._load_video_data("ep")[1] != new[1]
    read_pair()
    assert len(episode.calls) == 2


@pytest.mark.parametrize("damage", ["legacy", "truncated", "missing", "ndim", "width", "nan", "value"])
def test_disk_damage(episode, damage):
    expected = read_pair()
    path = Path(rt._cache_path("ep"))
    with np.load(path, allow_pickle=False) as data:
        payload = dict(data)
    if damage == "legacy":
        payload = {k: payload[k] for k in ("events_emb", "segs_emb")}
    elif damage == "missing":
        del payload["segs_emb"]
    elif damage == "ndim":
        payload["events_emb"] = np.zeros(1)
    elif damage == "width":
        payload["segs_emb"] = np.zeros((1, 3))
    else:
        payload["events_emb"][0, 0] = np.nan if damage == "nan" else 99
    if damage == "truncated":
        path.write_bytes(path.read_bytes()[:40])
    else:
        np.savez(path, **payload)
    rt.build_or_load_embeddings.cache_clear()
    assert read_pair() == expected and len(episode.calls) == 4
    rt.build_or_load_embeddings.cache_clear()
    assert read_pair() == expected and len(episode.calls) == 4


@pytest.mark.parametrize("fault", ["encode", "write", "replace", "invalid"])
def test_failed_rebuild_keeps_disk(episode, monkeypatch, fault):
    expected = read_pair()
    path = Path(rt._cache_path("ep"))
    old = path.read_bytes()
    publish(episode, "B")

    def fail(*args, **kwargs):
        raise OSError("模拟故障")

    with monkeypatch.context() as patch:
        if fault == "invalid":
            patch.setattr(rt, "_embed_texts", lambda texts: np.full((1, 2), np.nan))
        elif fault == "write":
            patch.setattr(np, "savez", fail)
        elif fault == "replace":
            patch.setattr(rt.os, "replace", fail)
        else:
            patch.setattr(rt, "_embed_texts", fail)
        with pytest.raises((OSError, ValueError)):
            read_pair()
    assert path.read_bytes() == old and not list(path.parent.glob("*.tmp"))
    publish(episode)
    rt.build_or_load_embeddings.cache_clear()
    assert read_pair() == expected


def test_directory_isolation(episode):
    publish(episode, "B", video="other")
    assert read_pair()[0] == "A"
    assert rt.build_or_load_embeddings("other")[0].tolist() == [[2, 0]]
    assert read_pair()[1] == [1, 0]
    assert rt._cache_path("other") != rt._cache_path("ep")


def test_swap_between_load_and_online_retrieval(episode, monkeypatch):
    first = companion._load_video_data("ep")
    publish(episode, "B")
    matrices = []
    from src.agent import playback
    original = playback.PlaybackIndex

    def capture(rows, ev, seg):
        matrices.append((ev.tolist(), seg.tolist()))
        return original(rows, ev, seg)

    monkeypatch.setattr(playback, "PlaybackIndex", capture)
    for data, text in [(first, "A"), (companion._load_video_data("ep"), "B")]:
        _, rows, *_ = companion._retrieve(text, "ep", *data[:4], 5, arcs=data[4])
        assert rows[0]["title"] == rows[0]["support"]["text"] == text
        assert rows[0]["support"]["segment_id"] == "s0"
    assert matrices == [([[1, 0]], [[1, 0]]), ([[2, 0]], [[2, 0]])]


@pytest.mark.parametrize("continuous", [True, False])
def test_swap_during_file_reads(episode, monkeypatch, continuous):
    from src.agent import episode_snapshot as snapshots
    original = snapshots.load_json
    changes = []

    def swap(path):
        value = original(path)
        if path.endswith("stage3_kb.json") and (continuous or not changes):
            changes.append(1)
            publish(episode, "B" if len(changes) % 2 else "A")
        return value

    monkeypatch.setattr(snapshots, "load_json", swap)
    if continuous:
        with pytest.raises(RuntimeError, match="三次"):
            read_pair()
        assert len(changes) == 3 and not episode.calls
    else:
        assert read_pair() == ("B", [2, 0], "B", [2, 0])


def test_invalid_cache_and_encoder_failure(episode, monkeypatch):
    path = Path(rt._cache_path("ep"))
    path.write_bytes(b"PK\x03\x04")

    def unavailable(texts):
        raise RuntimeError("编码不可用")

    monkeypatch.setattr(rt, "_embed_texts", unavailable)
    with pytest.raises(RuntimeError, match="编码不可用"):
        read_pair()
    assert path.read_bytes() == b"PK\x03\x04"


def test_partial_save_is_never_published(episode, monkeypatch):
    original = read_pair()
    path = Path(rt._cache_path("ep"))
    before = path.read_bytes()
    publish(episode, "B")

    def partial(stream, **kwargs):
        stream.write(b"incomplete")
        assert path.read_bytes() == before

    with monkeypatch.context() as patch:
        patch.setattr(np, "savez", partial)
        with pytest.raises(ValueError):
            read_pair()
    assert path.read_bytes() == before and not list(path.parent.glob("*.tmp"))
    assert read_pair() != original


def test_request_pins_model(episode, monkeypatch):
    models = []
    encode = rt._embed_texts

    def change(texts):
        models.append(rt._MODEL.get())
        episode.model_embedding = "changed"
        return encode(texts)

    monkeypatch.setattr(rt, "_embed_texts", change)
    data = companion._load_video_data("ep")
    for _ in range(2):
        companion._retrieve("A", "ep", *data[:4], 5, arcs=data[4])
    assert models == ["fake"] * 3 + ["changed"] * 3
    assert rt._MODEL.get() is None


def test_companion_chat_returns_matching_evidence(episode, monkeypatch):
    from unittest.mock import Mock
    from src.agent import mem0_client

    llm = Mock()
    llm.bind.return_value.stream.return_value = [SimpleNamespace(content="模拟回复")]
    monkeypatch.setattr(companion, "_get_main_llm", lambda: (llm, "fake"))
    monkeypatch.setattr(companion, "logger", Mock())
    monkeypatch.setattr(mem0_client, "search_relevant_memories", lambda *a, **kw: [])
    monkeypatch.setattr(vu, "async_add_memory", Mock())
    episode.prompts = {"companion_prompts": {"user_blocks": {"video_kb": {"template": "{content}"}}}}
    monkeypatch.setattr(companion, "get_config", lambda: episode)
    for value in ("A", "B"):
        publish(episode, value)
        result = companion.companion_chat(query="A", video_dir="ep", video_time=5)
        reason = result["reasoning"]
        assert reason["selected"][0]["title"] == value
        assert reason["retrieved"][0]["support"]["text"] == value
        assert result["keyframes"] == [f"{value}.jpg"]
        assert result["answer"] == "模拟回复"
        assert f"e0 {value}" in llm.bind.return_value.stream.call_args.args[0][-1].content
