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


@pytest.fixture
def transport(monkeypatch):
    import httpx
    import openai
    stub = Obj(queue=[], calls=[])

    def create(**kw):
        stub.calls.append(kw["messages"])
        kind = stub.queue.pop(0) if stub.queue else "ok"
        req = httpx.Request("POST", "https://example.invalid/")
        if isinstance(kind, int):
            raise openai.APIStatusError("模拟", response=httpx.Response(kind, request=req), body=None)
        if kind == "timeout":
            raise openai.APITimeoutError(request=req)
        msg = Obj(content="" if kind == "empty" else "模拟")
        choice = Obj(message=msg, finish_reason="length" if kind == "incomplete" else "stop")
        usage = None if kind == "unknown" else Obj(prompt_tokens=100, completion_tokens=50)
        return Obj(id="fake", model=pilot.MODEL, choices=[choice], usage=usage)

    client = client_with(create)
    client.close = lambda: None
    monkeypatch.setattr(pilot, "connect_model", lambda: client)
    monkeypatch.setattr(pilot.time, "sleep", lambda n: None)
    return stub


@pytest.mark.parametrize("kind,count,status", [(503, 1, "http_503"), (500, 1, "http_500"),
                                               ("timeout", 1, "unknown_delivery"), ("empty", 2, "empty"),
                                               ("incomplete", 2, "incomplete"), (429, 2, "http_429")])
def test_stop_and_recover(inputs, transport, tmp_path, kind, count, status):
    folder = tmp_path/"case"
    transport.queue = [kind]*60
    with pytest.raises(RuntimeError, match=status):
        pilot.run(folder, mode="real")
    assert len(transport.calls) == count
    transport.queue.clear()
    first = pilot.run(folder, mode="real", resume=True)
    assert first["completed"] == 3
    result = pilot.run(folder, mode="real", resume=True, confirm_remaining=True)
    failed = 1 if kind == 429 else count
    assert result["statuses"] == {"ok": 60-failed, status: failed}
    key = read(folder/"blind/private_key.json")
    assert len(key) == 60 and sum(x["failed"] for x in key.values()) == failed
    assert len(transport.calls) == 60 + int(kind == 429)


def test_first_question_and_no_replay(inputs, transport, tmp_path):
    folder = tmp_path/"real"
    with pytest.raises(ValueError):
        pilot.run(folder, mode="real", confirm_remaining=True)
    first = pilot.run(folder, mode="real")
    assert first["completed"] == 3 and len(transport.calls) == 3
    assert not (folder/"blind").exists()
    assert pilot.run(folder, mode="real", resume=True) == first
    assert len(transport.calls) == 3
    opts = dict(mode="real", resume=True, confirm_remaining=True)
    result = pilot.run(folder, **opts)
    assert result["statuses"] == {"ok": 60} and result["requests"] == 60
    assert pilot.run(folder, **opts) == result and len(transport.calls) == 60
    plan = read(folder/"manifest.json")["plan"]
    assert len({s["qid"] for s in plan[:3]}) == 1 and {s["method"] for s in plan[:3]} == set("ABC")
    assert [x["payload_id"] for x in read(folder/"answers.json")] == [s["payload_id"] for s in plan]


@pytest.mark.parametrize("limit,kind,reason", [("MAX_REQUESTS", 429, "请求次数"),
                                               ("BUDGET_CNY", "unknown", "费用未知")])
def test_limits_across_resume(inputs, transport, tmp_path, monkeypatch, limit, kind, reason):
    monkeypatch.setattr(pilot, limit, 1 if limit == "MAX_REQUESTS" else 0.015)
    transport.queue = [kind]
    folder = tmp_path/"limits"
    with pytest.raises(RuntimeError, match=reason):
        pilot.run(folder, mode="real")
    with pytest.raises(RuntimeError, match="请求次数|预算不足"):
        pilot.run(folder, mode="real", resume=True)
    assert len(transport.calls) == 1


def test_retry_then_success(inputs, transport, tmp_path):
    transport.queue = [429, "ok", "empty", "ok"]
    result = pilot.run(tmp_path/"case", mode="real")
    assert result["requests"] == 4 and result["unpriced_attempts"] == 1
    assert result["budget_used_cny"] > result["known_estimated_cny"]


def test_known_cost_and_premature_confirmation(inputs, transport, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "BUDGET_CNY", 0.011)
    folder = tmp_path/"paid"
    with pytest.raises(RuntimeError, match="预算不足"):
        pilot.run(folder, mode="real")
    with pytest.raises(ValueError, match="首题"):
        pilot.run(folder, mode="real", resume=True, confirm_remaining=True)
    assert len(transport.calls) == 1
