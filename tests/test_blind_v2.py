"""盲评 v2 合成导出、回填和评分闭环。"""
import csv

import pytest

from src.eval.family import blind_v2 as v2
from src.eval.family.answers import score
from src.eval.family.corpus import csv_out, read, save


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


def test_roundtrip(tmp_path):
    folder = tmp_path/"blind"
    questions, index, payloads, answers = [], [], {}, []
    for i in range(3):
        row = dict(qid=str(i), video_id="v", time_s=3)
        questions.append(dict(**row, answerable=i != 1, question="问题", points="要点", forbidden="禁透"))
        for g in "ABC":
            pid = f"{len(answers):04}"
            payloads[pid] = dict(system="模拟", user=str(i))
            row[g] = dict(payload_id=pid, input_sha256=v2.fingerprint(payloads[pid]))
            answers.append(dict(**row[g], status="ok" if i < 2 else "timeout",
                                answer=["回答 [1–3秒]", "证据不足", ""][i]))
        index.append(row)
    v2.export(folder, questions, answers, index, payloads)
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
    answers[0]["input_sha256"] = "bad"
    with pytest.raises(ValueError):
        v2.export(tmp_path/"other", questions, answers, index, payloads)


def test_missing_claim_and_invalid_fields():
    with pytest.raises(ValueError):
        evaluate(quality(), {"1": claim(cited="0")})
    with pytest.raises(ValueError):
        evaluate(quality(), {"2": claim(number="2")})
    assert not v2.evaluate({}, dict(failed=True, answerable=False), {})["correct_refusal"]
