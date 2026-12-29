"""EVAL-001B 合成回归，无模型依赖。"""
from copy import deepcopy

import pytest

from test_pair_preview import episode, sample, make, pair
from src.eval.family import ablation as ab


def test_legacy_cut(episode):
    q, p = sample(episode)
    for e in episode.events.values():
        e["summary"] = "长"*800
    a, b = make(episode, q, p)
    _, audit = pair.audit_pairs({"one": episode}, [q], [p], "v1", [a, b])
    assert a["messages"] == b["messages"] and b["evidence_chars"] == 1499
    assert not any(audit["violations"].values())
    assert audit["methods"]["H3"]["supports"] == audit["methods"]["H3"]["links"] == 3
    for name in ("support", "plot_link"):
        assert audit["visibility"]["H3"][name] == dict(selected=3, rendered=0, partial=0, dropped=3)


@pytest.mark.parametrize("name", ["support", "plot_link"])
def test_partial_before_reference(episode, name, monkeypatch):
    q, p = sample(episode)
    b = make(episode, q, p)[1]
    parts = ab.units(episode, b, True)[0]["parts"]
    text = "\n".join(parts.values())
    cut = text.index(parts[name]) + len(parts[name])//2
    monkeypatch.setattr(pair, "BUDGET", 3*cut+2)
    rows = make(episode, q, p)
    _, audit = pair.audit_pairs({"one": episode}, [q], [p], "v1", rows)
    assert audit["visibility"]["H3"][name]["partial"] >= 1
    assert rows[1]["presented"][0]["text"] == text[:cut]
    if name == "plot_link":
        assert rows[1]["presented"][0]["plot_link"]["via"] not in text[text.index(parts[name]):cut]


def test_no_dangling_link_or_padding(episode):
    q, p = sample(episode)
    b = make(episode, q, p)[1]
    items = ab.units(episode, b, True)
    via = items[0]["plot_link"]["via"]
    next(x for x in items if x["event_id"] == via)["parts"]["base"] *= 300
    kept = ab.allocate(items, 1000)
    assert "plot_link" not in kept[0]
    msg, stats = ab.render(b, items, "C", 1)
    assert stats["state"] == "infeasible" and stats["evidence_chars"] == 0
    assert msg == pair._messages(q, "")
    assert ab.render(b, [], "C", 0)[1]["state"] == "empty_source"


def test_replay_and_isolation(episode, monkeypatch):
    q, p = sample(episode)
    rows = make(episode, q, p)
    def fail(*args):
        raise AssertionError("不得发起检索")
    monkeypatch.setattr(pair, "retrieval", fail)
    runs = ab.build({"one": episode}, rows, [{}])
    index, payloads = runs["natural"]
    assert list(payloads.values()) == [rows[0]["messages"], rows[1]["base_messages"], rows[1]["messages"]]
    assert all(set(v) == {"system", "user"} for v in payloads.values())
    assert "禁传" not in str(payloads)
    for c, (rr, pp) in runs.items():
        for g in "ABC":
            s = rr[0][g]
            assert ab.fingerprint(pp[s["payload_id"]]) == s["input_sha256"]
            assert s["evidence_chars"] <= s["budget"]
    for d in index[0]["B"]["details"]:
        assert "support" not in d and "plot_link" not in d
    rows[1]["presented"][0]["evidence"] = [{"scene_ids": ["污染"]}]
    rows[1]["presented"][0]["support"]["text"] = "污染"
    payloads["0003"]["user"] = "污染"
    assert "污染" not in str(ab.units(episode, rows[1], False)) + str(payloads["0002"])
    rows[1]["base_messages"]["user"] += "污染"
    with pytest.raises(ValueError):
        ab.build({"one": episode}, rows, [{}])


@pytest.mark.parametrize("case", ["动机", "身份", "结果", "关联"])
def test_semantic_risk_not_blocked_by_clock(episode, case):
    q, p = sample(episode, 65)
    marker = "后文才知_" + case
    first = p["ranks"]["H3"][0]
    if case == "身份":
        episode.segs[p["segment_ids"]["H3"][first]]["speaker_pred"] = marker
    elif case == "关联":
        via = p["ranks"]["H3"][1]
        p["paths"]["H3"] = {first: dict(via=via, plot=0, direction="前序" if first < via else "后续")}
        episode.arcs = [{first, via, "4"}]
    else:
        episode.events[first]["summary"] += marker
    rows = make(episode, q, p)
    _, audit = pair.audit_pairs({"one": episode}, [q], [p], "v1", rows)
    assert not any(audit["violations"].values())
    if case == "关联":
        assert audit["visibility"]["H3"]["plot_link"]["rendered"] == 1
        without = deepcopy(episode)
        without.arcs = []
        with pytest.raises(ValueError):
            make(without, q, p)
    else:
        assert marker in rows[1]["messages"]["user"]


def test_replay_from_files_without_encoder(episode, tmp_path, monkeypatch):
    from src.eval.family import retrieval
    from src.eval.family.corpus import digest, read, save

    q, p = sample(episode)
    episode.files = {}
    source = tmp_path/"pair"
    source.mkdir()
    labels = tmp_path/"labels.json"
    save(labels, {})
    manifest = dict(model="sim", version="v", generated=False, inputs={"one": {}},
                    source_sha256={}, label_sha256=digest(labels))
    monkeypatch.setattr(pair, "retrieval", lambda *args: ([p], "simulation"))
    pair.run_preview(source, {"one": episode}, [q], manifest)
    save(source/"manifest.json", manifest)
    monkeypatch.setattr(ab, "make_pack", lambda eps: {"version": "v"})
    monkeypatch.setattr(ab, "parse_labels", lambda *args: ([q], [], []))
    monkeypatch.setattr(ab, "load_episodes", lambda: {"one": episode})
    monkeypatch.setattr(ab, "WORK", tmp_path)
    for module, name in [(retrieval, "encode"), (retrieval, "predict"), (pair, "retrieval")]:
        monkeypatch.setattr(module, name, lambda *a: pytest.fail("不应编码或检索"))
    out = ab.run(source, labels)
    assert len(read(out/"natural.payloads.json")) == 3
    assert read(out/"manifest.json")["historical"] == manifest
    for c in ab.CONDITIONS:
        index = read(out/f"{c}.index.json")[0]
        assert all(d["segment_id"] is None for d in index["B"]["details"])
    save(source/"pair_checks.json", {})
    with pytest.raises(ValueError):
        ab.run(source, labels)
