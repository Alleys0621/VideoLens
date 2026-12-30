"""EVAL-002A 预实验，所有回答均由本地替身生成。"""
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from types import SimpleNamespace as Obj

import pytest

from src.eval.family import pilot
from src.eval.family.corpus import read, save
from src.eval.family.pair_preview import _messages


@pytest.fixture
def inputs(monkeypatch):
    questions, index, payloads = [], [], {}
    for i in range(20):
        q = dict(qid=str(i), video_id="v", time_s=10., history="上文", question="问"+str(i),
                 forbidden="隐私哨兵", points="必答哨兵", answerable=i%10 != 9)
        questions.append(q)
        row = {k: q[k] for k in ("qid", "video_id", "time_s")}
        for group in "ABC":
            pid = str(len(payloads))
            payloads[pid] = _messages(q, "正文")
            row[group] = dict(payload_id=pid, evidence_chars=2, input_sha256=pilot.fingerprint(payloads[pid]))
        index.append(row)
    batch = questions, index, payloads
    monkeypatch.setattr(pilot.blind_v2, "frozen_inputs", lambda *args, **kw: batch)
    monkeypatch.setattr(pilot, "connect_model", lambda: pytest.fail("禁止发起真实调用"))
    return batch


def test_order_and_integrity(inputs):
    plan = pilot.schedule(*inputs, 17)
    assert plan == pilot.schedule(*inputs, 17) != pilot.schedule(*inputs, 18)
    orders = ["".join(x["method"] for x in plan[i:i+3]) for i in range(0, 60, 3)]
    assert sorted(Counter(orders).values()) == [3, 3, 3, 3, 4, 4]
    for i in range(3):
        assert sorted(Counter(o[i] for o in orders).values()) == [6, 7, 7]
    assert "哨兵" not in str(plan)
    inputs[2]["1"]["user"] += "改"
    with pytest.raises(ValueError):
        pilot.schedule(*inputs, 17)


def test_dry_and_lock(inputs, tmp_path):
    folder = tmp_path/"dry"
    assert pilot.run(folder)["validated"] == 60
    assert not (folder/"answers.json").exists()
    with pytest.raises(FileExistsError):
        pilot.run(folder)
    with closing(sqlite3.connect(folder/"guard.sqlite")) as guard:
        guard.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            pilot.run(folder, resume=True)
    with pytest.raises(ValueError):
        pilot.run(folder, mode="mock", resume=True)


def test_mock_recovery(inputs, tmp_path, monkeypatch):
    folder = tmp_path/"case"
    options = dict(mode="mock", faults=True)
    assert pilot.run(folder, **options)["completed"] == 2
    with pytest.raises(ValueError):
        pilot.run(folder, resume=True, seed=1, **options)
    result = pilot.run(folder, resume=True, **options)
    assert result["statuses"] == {"ok": 58, "http_400": 1, "unknown_delivery": 1}
    assert result["model_calls"] == 0 and result["attempts"] == 61
    assert sum(g["failed"] for g in result["simulated_review"].values()) == 2
    assert all(g["answerable"] == 18 and g["unanswerable"] == 2 for g in result["simulated_review"].values())
    assert len(read(folder/"blind/private_key.json")) == 60
    assert all(pilot.blind_v2.answer_digest(a) == a["answer_sha256"] for a in read(folder/"answers.json"))
    monkeypatch.setattr(pilot, "simulate", lambda *args: pytest.fail("重复调用"))
    assert pilot.run(folder, resume=True, **options) == result
    data = read(folder/"checkpoint.json")
    data["records"].pop("1")
    save(folder/"checkpoint.json", data)
    with pytest.raises(ValueError):
        pilot.run(folder, resume=True, **options)


def test_dry_cli_default(inputs, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "WORK", tmp_path)
    monkeypatch.setattr(sys, "argv", ["pilot"])
    pilot.main()
    assert len(list((tmp_path/"runs").glob("*_pilot_dry"))) == 1
    for flags in (["--real", "--mock"], ["--rea"], ["--resume", str(tmp_path)]):
        monkeypatch.setattr(sys, "argv", ["pilot"]+flags)
        with pytest.raises(SystemExit):
            pilot.main()


def client_with(create):
    return Obj(chat=Obj(completions=Obj(create=create)))


@pytest.mark.parametrize("model,stop,outcome", [(pilot.MODEL, "stop", "ok"),
                                                 (pilot.MODEL, "length", "incomplete"),
                                                 ("other", "stop", "model_mismatch")])
def test_transport_stub(model, stop, outcome):
    def create(**kw):
        assert kw["messages"] == [dict(role="system", content="原指令"), dict(role="user", content="原输入")]
        assert kw["extra_body"] == dict(enable_search=False, enable_thinking=False)
        assert kw["seed"] == 77 and kw["model"] == pilot.MODEL and kw["max_tokens"] == 320
        choice = Obj(finish_reason=stop, message=Obj(content="替身"))
        return Obj(id="mock", model=model, choices=[choice], usage=Obj(prompt_tokens=100, completion_tokens=50))
    result = pilot.request(client_with(create), dict(system="原指令", user="原输入"), 77)
    assert result["status"] == outcome
    assert result["estimated_cny"] == (0.0006 if model == pilot.MODEL else None)
    assert pilot.cost_cny(None, 10) is None


def test_sdk_errors_not_logged():
    import httpx
    import openai
    req = httpx.Request("POST", "https://example.invalid/")
    def create(**kw):
        raise openai.RateLimitError("不应记录", response=httpx.Response(429, request=req), body=None)
    def timeout(**kw):
        raise openai.APITimeoutError(request=req)
    for factory, status in [(create, "http_429"), (timeout, "unknown_delivery")]:
        result = pilot.request(client_with(factory), dict(system="s", user="u"), 77)
        assert result["status"] == status and "不应记录" not in str(result)


def test_single_retry_with_stub(inputs, tmp_path, monkeypatch):
    calls = []
    def create(**kw):
        calls.append(kw)
        return dict(status="http_429", answer=None)
    monkeypatch.setattr(pilot, "connect_model", lambda: Obj(close=lambda: None))
    monkeypatch.setattr(pilot, "request", lambda *a: create(args=a))
    monkeypatch.setattr(pilot.time, "sleep", lambda n: None)
    with pytest.raises(RuntimeError):
        pilot.run(tmp_path/"stub", mode="real")
    assert len(calls) == 2
    records = read(tmp_path/"stub/checkpoint.json")["records"]
    assert len(records) == 1 and next(iter(records.values()))["final"]["status"] == "http_429"
