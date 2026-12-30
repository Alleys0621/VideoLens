"""探索性统计不得丢失失败、误认时间或把缺失回答当成一致。"""
import pytest

from src.eval.family.pilot_analysis import compare, describe, references, summarize


def test_citation_scope():
    details = [dict(event_id="e1", span=[10, 20], support=dict(action_id="a2", span=[12, 13]),
                    trace=dict(support=dict(status="rendered")))]
    refs = references("e001 [12.0–13s]、第15秒、21至24秒、18-17秒、30秒、两个钟头", 23, details)
    assert [r["visible"] for r in refs] == [True, True, False, False, False]
    assert refs[0]["contained_by"] == ["e1", "a2"]
    assert refs[1]["contained_by"] == ["e1"]
    assert not refs[2]["contained_by"]
    assert not references("e015、年份2026和编号123，当前进度为 5000 秒", 5000, details)


def test_missing_and_truncated_are_not_equal():
    x = dict(input_sha256="h", answer="同", status="ok")
    groups = dict(A=x, B=dict(x, answer="异"), C=dict(x, status="incomplete"))
    pairs = compare(groups)
    assert pairs["AB"] == dict(same_input=True, same_answer=False)
    assert pairs["AC"]["same_answer"] is None


def test_success_denominator_and_retry():
    unknown = dict(input_tokens=None, output_tokens=None, estimated_cny=None, latency_s=1)
    attempt = dict(input_tokens=12, output_tokens=5, estimated_cny=.001, latency_s=2)
    row = dict(answer="缺少必要证据", attempts=[unknown, attempt], status="ok",
               finish="stop", refusal=True, refs=[])
    failed = dict(row, status="incomplete", attempts=[attempt], finish="length")
    result = summarize([row, failed, dict(row, attempts=[], status="unrun", finish=None)])
    assert result["n"] == result["attempts"] == 3
    assert result["failures"] == result["success"] == result["refusal_candidates"] == 1
    assert result["unpriced"] == result["truncated"] == 1
    assert result["totals"]["estimated_cny"] == pytest.approx(.002)
    assert describe(list(range(1, 21)))["p95"] == 19
    assert describe([]) is None
