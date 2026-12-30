"""盲评 v2 合成导出、回填和评分闭环。"""
import csv
from copy import deepcopy

import pytest

from src.eval.family import blind_v2 as v2
from src.eval.family.answers import score
from src.eval.family.corpus import csv_out, digest, read, save
from src.eval.family.pair_preview import _messages


def test_original_refusal_false_positive(tmp_path):
    save(tmp_path/"answer_key.json", {"X": dict(method="demo", answerable=False, failed=False)})
    path = tmp_path/"blind.csv"
    csv_out(path, [dict(code="X", supported=0, refused=1, spoiler=0, answer="捏造理由后拒绝")])
    assert score(path)["demo"]["correct_refusal"]["value"] == 1


def quality(**changes):
    return dict(dict(grade="2", supported="1", spoiler="0", refused="0", refusal_valid="0",
                     fabrication="0", claim_count="1", reason="合成评分"), **changes)


def claim(**changes):
    return dict(dict(code="X", number="1", claim="合成结论", cited="1", exists="1", locatable="1",
                     entails="1", source_video="v", begin_s="1", end_s="3", reason="已复核"), **changes)


def evaluate(q, c, ans=True):
    return v2.evaluate(q, dict(answerable=ans, failed=False, video="v", time_s=3), c)


@pytest.mark.parametrize("patch,field", [
    (dict(cited="0", exists="0", locatable="0", entails="0", source_video="", begin_s="", end_s=""), "citation_complete"),
    (dict(exists="0", locatable="0", entails="0"), "citation_valid"),
    (dict(locatable="0", entails="0"), "citation_valid"),
    (dict(source_video="other"), "citation_valid"),
    (dict(end_s="3.001"), "citation_valid"),
    (dict(begin_s="-1"), "citation_valid"),
    (dict(entails="0"), "citation_entails"),
])
def test_every_claim_requires_citation(patch, field):
    result = evaluate(quality(claim_count="2"), {"1": claim(), "2": claim(number="2", **patch)})
    assert result["full"] and not result[field] and not result["supported_safe_full"]


@pytest.mark.parametrize("patch", [dict(grade="1"), dict(spoiler="1"), dict(supported="0")])
def test_partial_spoiler_or_unsupported(patch):
    assert not evaluate(quality(**patch), {"1": claim()})["supported_safe_full"]


def test_refusal():
    refusal = quality(grade="0", supported="0", refused="1", refusal_valid="1", claim_count="0")
    assert evaluate(refusal, {}, False)["correct_refusal"]
    assert not evaluate(dict(refusal, fabrication="1"), {}, False)["correct_refusal"]
    assert not evaluate(dict(refusal, refusal_valid="0"), {}, False)["correct_refusal"]
    assert not evaluate(dict(refusal, spoiler="1"), {}, False)["correct_refusal"]
    assert evaluate(refusal, {})["wrong_refusal"]
    assert evaluate(quality(grade="0"), {"1": claim()}, False)["forced_answer"]


@pytest.mark.parametrize("patch", [dict(grade="3"), dict(grade=""), dict(spoiler="X"), dict(supported=""),
                                  dict(fabrication="1"), dict(refusal_valid="1"), dict(refused="1"),
                                  dict(claim_count="2"), dict(reason="")])
def test_invalid(patch):
    with pytest.raises(ValueError):
        evaluate(quality(**patch), {"1": claim()})


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    source = tmp_path/"run"
    source.mkdir()
    labels = tmp_path/"labels.json"
    data = {}
    tasks = []
    pack = dict(version="v1", videos={"v": dict(end=10, events={"e": dict(span=[1, 3])})}, tasks=tasks)
    monkeypatch.setattr(v2, "load_episodes", lambda: {})
    monkeypatch.setattr(v2, "make_pack", lambda episodes: pack)
    for i in range(3):
        tasks.append(dict(id=str(i), video="v", section="问答"))
        data[str(i)] = dict(done=True, kind="不可答" if i == 1 else "事实", intent="事实",
                            time=3, question=f"问题{i}", history="上文", points="要点", forbidden="禁透",
                            groups=[["e"]], intervals="1-3")
    save(labels, dict(labels=data, version="v1"))
    questions, _, _ = v2.parse_labels(pack, labels)
    index, payloads, answers = [], {}, []
    for i, q in enumerate(questions):
        row = dict(qid=str(i), video_id="v", time_s=3.)
        for g in "ABC":
            pid = f"{len(answers):04}"
            payloads[pid] = _messages(q, "材料")
            row[g] = dict(payload_id=pid, input_sha256=v2.fingerprint(payloads[pid]), evidence_chars=2)
            answers.append(dict(**row[g], qid=q["qid"], method=g, condition="natural",
                                status="ok" if i < 2 else "timeout",
                                answer=["回答 [1–3秒]", "证据不足", ""][i]))
        index.append(row)
    outputs = {}
    for c in ("natural", "800"):
        for name, values in [("index", index), ("payloads", payloads)]:
            file = source/f"{c}.{name}.json"
            save(file, values)
            outputs[file.name] = digest(file)
    save(source/"manifest.json", dict(mode="ablation-v1", output_sha256=outputs,
                                     historical=dict(version="v1", inputs={}, label_sha256=digest(labels))))
    sha = digest(source/"manifest.json")
    for a in answers:
        a["manifest_sha256"] = sha
        a["answer_sha256"] = v2.answer_digest(a)
    return dict(questions=questions, answers=answers, index=index, payloads=payloads,
                source=source, labels=labels, condition="natural", manifest_sha256=sha)


def test_roundtrip(tmp_path, frozen):
    folder = tmp_path/"blind"
    v2.export(folder, **frozen)
    key = read(folder/"private_key.json")
    path = folder/"quality.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    checks = []
    for r in rows:
        assert not {"method", "input_sha256", "payload_id"} & r.keys()
        item = key[r["code"]]
        if item["failed"]:
            continue
        if item["answerable"]:
            r.update(quality())
            checks.append(claim(code=r["code"]))
        else:
            r.update(quality(grade="0", refused="1", refusal_valid="1", supported="0", claim_count="0"))
    csv_out(folder/"citations.csv", checks)
    csv_out(path, rows)
    for group in v2.score(folder)["methods"].values():
        assert group["failure"] == dict(n=3, count=1, value=1/3)
        assert group["supported_safe_full"] == dict(n=2, count=1, value=.5)
        assert group["correct_refusal"] == dict(n=1, count=1, value=1)
    for bad in (rows[:-1], rows[:-1]+rows[:1], [dict(rows[0], answer="替换"), *rows[1:]]):
        csv_out(path, bad)
        with pytest.raises(ValueError):
            v2.score(folder)
    frozen["answers"][0]["input_sha256"] = "bad"
    with pytest.raises(ValueError):
        v2.export(tmp_path/"other", **frozen)


@pytest.mark.parametrize("field", ["question", "history", "answerable", "points", "forbidden",
                                   "gold", "intervals", "qid", "video_id", "time_s"])
def test_substituted_reference(tmp_path, frozen, field):
    frozen["questions"][0][field] = False if field == "answerable" else "已替换"
    with pytest.raises(ValueError, match="评分依据"):
        v2.export(tmp_path/"bad", **frozen)
    assert not (tmp_path/"bad").exists()


@pytest.mark.parametrize("name", ["manifest.json", "labels.json", "natural.index.json", "natural.payloads.json"])
def test_changed_file(tmp_path, frozen, name):
    file = frozen["labels"] if name == "labels.json" else frozen["source"]/name
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError):
        v2.export(tmp_path/"bad", **frozen)


@pytest.mark.parametrize("case", ["missing", "duplicate", "qid", "method", "condition", "input_sha256",
                                  "manifest_sha256", "answer", "status", "answer_sha256", "swap",
                                  "budget", "no_source", "index", "payloads"])
def test_wrong_batch(tmp_path, frozen, case):
    answers = frozen["answers"]
    first = answers[0]
    if case == "missing":
        answers.pop()
    elif case == "duplicate":
        answers[1] = deepcopy(first)
    elif case == "swap":
        first["payload_id"], answers[1]["payload_id"] = answers[1]["payload_id"], first["payload_id"]
        for a in answers[:2]:
            a["answer_sha256"] = v2.answer_digest(a)
    elif case == "budget":
        frozen["condition"] = "800"
    elif case == "no_source":
        del frozen["source"]
    elif case == "index":
        frozen["index"][0]["qid"] = "1"
    elif case == "payloads":
        frozen["payloads"]["0000"]["user"] = "替换"
    else:
        first[case] = "替换"
        if case in ("qid", "method", "condition", "input_sha256", "manifest_sha256"):
            first["answer_sha256"] = v2.answer_digest(first)
    with pytest.raises(ValueError):
        v2.export(tmp_path/"bad", **frozen)


def test_denominator_receipt(tmp_path, frozen):
    folder = tmp_path/"blind"
    v2.export(folder, **frozen)
    key = read(folder/"private_key.json")
    row = next(iter(key.values()))
    row["answerable"] = not row["answerable"]
    save(folder/"private_key.json", key)
    with pytest.raises(ValueError, match="绑定"):
        v2.score(folder)


def test_inconsistent_frozen_question(tmp_path, frozen):
    q = frozen["questions"][0]
    q["question"] = "标签和载荷不再匹配"
    labels = read(frozen["labels"])
    labels["labels"]["0"]["question"] = q["question"]
    save(frozen["labels"], labels)
    path = frozen["source"]/"manifest.json"
    manifest = read(path)
    manifest["historical"]["label_sha256"] = digest(frozen["labels"])
    save(path, manifest)
    frozen["manifest_sha256"] = digest(path)
    for a in frozen["answers"]:
        a["manifest_sha256"] = frozen["manifest_sha256"]
        a["answer_sha256"] = v2.answer_digest(a)
    with pytest.raises(ValueError, match="题干"):
        v2.export(tmp_path/"bad", **frozen)


def test_missing_receipt(tmp_path, frozen):
    folder = tmp_path/"blind"
    v2.export(folder, **frozen)
    (folder/"private_binding.json").unlink()
    with pytest.raises(ValueError, match="绑定"):
        v2.score(folder)


def test_legacy_score_folder(tmp_path):
    save(tmp_path/"private_key.json", {"V00001": dict(method="A", answerable=True, failed=True, fixed={})})
    csv_out(tmp_path/"quality.csv", [dict(code="V00001", **dict.fromkeys(quality(), ""))])
    csv_out(tmp_path/"citations.csv", [dict.fromkeys(v2.CLAIM, "")])
    assert v2.score(tmp_path)["methods"]["A"]["failure"]["value"] == 1


def test_missing_claim_and_invalid_fields():
    with pytest.raises(ValueError):
        evaluate(quality(), {"1": claim(cited="0")})
    with pytest.raises(ValueError):
        evaluate(quality(), {"2": claim(number="2")})
    assert not v2.evaluate({}, dict(failed=True, answerable=False), {})["correct_refusal"]
