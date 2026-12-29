"""无网络、无本地片源依赖的回归测试。"""
import csv
from random import Random

import numpy as np
import pytest

from src.agent import retriever
from src.eval.family.answers import blind, contexts, score, windows
from src.eval.family.corpus import Episode, align_legacy, probes, save
from src.eval.family.labels import distance, macro_f1, parse_labels, rule_intent
from src.eval.family.retrieval import evidence_scores, expand, predict, evaluate, PREFIX


@pytest.fixture
def ep():
    e = Episode.__new__(Episode)
    e.video = "test"
    e.end = 150
    e.segs, e.actions, e.events, e.frames = {}, {}, {}, {}
    for i, text in enumerate(["爷爷来这里会不会很辛苦", "孩子们什么时候吃晚饭", "后来他们去奶奶家吃年夜饭"]):
        t = i*60
        k = str(i)
        e.segs[k] = dict(segment_id=k, text=text, begin_time=t, end_time=t+5, speaker_pred="刘梅", emotion="平淡语气")
        e.actions[k] = dict(action_id=k, actor="刘梅", utterance=text, evidence=dict(segment_id=k, timestamp=[t+1,t+2]))
        e.events[k] = dict(event_id=k, title=text, summary=text, actions=[dict(action_id=k)], evidence=[dict(scene_ids=[k])])
        e.frames[k] = dict(scene_id=k, start_time=t, end_time=t+3)
    e.scenes = list(e.frames.values())
    e.arcs = [{"0", "1", "2"}]
    e.spans = {k: e.span(event) for k, event in e.events.items()}
    return e


def test_online_parity(ep, monkeypatch):
    from src.agent.companion import _retrieve
    from src.agent.playback import time_policy
    from src.eval.stage3_retrieval import BM25Index
    assert BM25Index is retriever.BM25Index
    docs = list(ep.events.values())
    q = "什么时候吃晚饭"
    vec = np.array([.6, .8])
    mat = np.array([[0.,1.], [1.,0.], [1.,1.]])
    monkeypatch.setattr(retriever, "build_or_load_embeddings", lambda v, *, snapshot: (mat, mat, [], []))
    monkeypatch.setattr(retriever, "embed_query", lambda text: vec)
    lexical = BM25Index([retriever.build_searchable_text(e) for e in docs[:2]]).search(q, 5)
    dense = retriever.vector_search(vec, mat[:2], 5)
    expected = retriever.rrf_fuse(lexical, dense)
    hits, sel, top, memory, policy = _retrieve(q, "test", docs, list(ep.actions.values()),
                                              ep.scenes, list(ep.segs.values()), 66, 2, hierarchy=False)
    assert policy == time_policy(q) and policy.weight == 0
    assert [(r.parent, s) for r,s in hits] == expected
    assert sel == [docs[i] for i, _ in expected[:2]] and top == lexical[0][1]
    assert "年夜饭" not in memory
    vectors = {e["title"]: mat[i] for i,e in enumerate(docs)}
    vectors[PREFIX + q] = vec
    result = next(predict(ep, [("id",q,66)], vectors))
    assert result["ranks"]["P1"] == [d["event_id"] for d in sel]
    _, rows, *_ = _retrieve(q, "test", docs, list(ep.actions.values()), ep.scenes,
                            list(ep.segs.values()), 66, 2, arcs=ep.arcs)
    assert result["ranks"]["H3"] == [d["event_id"] for d in rows]
    for row in rows:
        key = row["event_id"]
        assert result["supports"]["H3"][key] == row["support"]["action_id"]
        assert result["parts"]["H3"][key] == row["retrieval_parts"]


def test_filter_and_probe(ep):
    assert ep.visible(4) == [] and ep.visible(5) == ["0"]
    assert ep.span({"actions": [{"action_id":"no"}]}) is None
    qs = list(probes(ep))
    assert len(qs) == 3 and qs[0]["time_s"] == 120
    qs[0]["time_s"] = 4
    ps = list(predict(ep, [(q["qid"],q["question"],q["time_s"]) for q in qs], None))
    assert ps[0]["ranks"] == {"R0":[]}
    assert "2" not in ps[1]["ranks"]["R0"]
    _, details = evaluate({"test":ep},qs,ps)
    assert not details[0]["reachable"] and details[0]["Recall@3"] == 0
    with pytest.raises(ValueError):
        evaluate({"test":ep},qs,ps[:-1])
    ps[1]["ranks"]["R0"].append("2")
    with pytest.raises(ValueError):
        evaluate({"test":ep},qs,ps)


def test_r4_and_context(ep):
    assert expand(ep, ["0","1"], [(1,.3)]) == [(1,.3),(0,1/61)]
    chunks = windows(ep)
    vec = {w[3]:np.ones(3) for w in chunks}
    vec[PREFIX+"问题"] = np.ones(3)
    out = contexts(ep,dict(time_s=80,question="问题",ranks={"R3":["1"],"R4":["1","0"]}),chunks,vec)
    assert out["Q0"] == "" and "爷爷" in out["Q3"] and "爷爷" not in out["Q2"]
    assert all("年夜饭" not in s for s in out.values())


def test_legacy_alignment(ep):
    s = ep.segs["0"]
    g = dict(s, segment_id="old", speaker_gt="刘梅", text=s["text"]+"。")
    assert align_legacy([g],[s])[0]["correct"] == 1
    assert not any(r["accepted"] for r in align_legacy([g,dict(g,segment_id="other")],[s]))
    assert not align_legacy([dict(g,begin_time=20,end_time=25)],[s])[0]["accepted"]
    assert not align_legacy([dict(g,speaker_gt="")],[s])[0]["accepted"]


def test_metrics():
    d = evidence_scores(["C","B","A"],[["A","B"],["Z"]])
    assert d["Recall@1"] == 0 and d["All@3"] == 1 and d["MRR@20"] == .5
    assert evidence_scores(["A"],[["A","MISSING"]])["Recall@3"] == .5
    assert evidence_scores(["Z"],[["A","B"],["Z"]])["All@1"] == 1
    assert distance("今天","今天天") == 1 and macro_f1([("A","B")]) == 0
    assert rule_intent("为什么不去") == "因果"


def test_labels(tmp_path):
    pack = dict(version="v",tasks=[dict(id="q",section="问答",video="v")],
                videos={"v":dict(end=90,events={"e":dict(span=[6,12])})})
    item = dict(done=True,question="谁？",kind="事实",time=15,intervals="6-10",groups=[["e"]],points="甲")
    path = tmp_path / "x.json"
    def check(**kw):
        save(path,dict(version="v",labels={"q":{**item,**kw}}))
        return parse_labels(pack,path)[0][0]
    assert check()["gold"] == [["e"]]
    assert not check(kind="不可答",intent="事实",forbidden="还未出现")["answerable"]
    for invalid in [dict(kind="因果"),dict(intervals="6-50"),dict(time=10),dict(groups=[[]]),dict(groups=[["bad"]])]:
        with pytest.raises(ValueError):
            check(**invalid)


def test_blind_score(tmp_path):
    questions = [dict(qid="q",video_id="v",time_s=1,question="?",points="A",forbidden="",
                      intervals=[],answerable=True)]
    rows = [dict(qid="q",method=m,answer="A",status=status) for m,status in [("Q1","ok"),("Q2","failed")]]
    blind(tmp_path,questions,rows,Random(1))
    path = tmp_path / "blind.csv"
    with pytest.raises(ValueError):
        score(path)
    with path.open(encoding="utf-8-sig") as f:
        grades = list(csv.DictReader(f))
    for r in grades:
        r.update(grade="2",supported="1",refused="0",spoiler="0")
    from src.eval.family.corpus import csv_out
    csv_out(path,grades)
    out = score(path)
    assert out["Q1"]["full"]["value"] == 1 and out["Q2"]["full"]["value"] == 0


def test_optional_generation_offline(ep, tmp_path, monkeypatch):
    """用内存模型验证云端分支的请求边界与失败留存，不调用外部服务。"""
    from src.eval.family import answers
    from src.core.llm.qwen_text import QwenTextClient
    from src.eval.family.corpus import read

    sent = []
    class FakeClient:
        model = "mock"

        def generate(self, prompt, **kwargs):
            sent.append(prompt)
            if kwargs["stage"] == "family_Q1":
                raise TimeoutError()
            return "示例"

    monkeypatch.setattr("src.core.llm.qwen_text.QwenTextClient", FakeClient)
    monkeypatch.setattr(answers, "encode", lambda texts, model: ({x: np.ones(2) for x in texts}, None))
    q = dict(qid="q", video_id=ep.video, question="谁？", time_s=80, answerable=True,
             points="禁止发送的答案", forbidden="禁止发送的备注", intervals=[])
    pred = dict(qid="q", video_id=ep.video, question="谁？", time_s=80,
                ranks={"R3":["1"],"R4":["1","0"]})
    answers.generate(tmp_path,{ep.video:ep},[q],[pred],"mock")
    assert len(sent) == 4 and all("禁止发送" not in p and "年夜饭" not in p for p in sent)
    assert sum(r["failed"] for r in read(tmp_path / "answer_key.json").values()) == 1
    assert (tmp_path / "blind.csv").exists()


def test_no_keyword_vote_and_dense_fallback():
    idx = retriever.BM25Index(["红色苹果", "绿色香蕉"])
    assert idx.search("不存在的北极熊") == []
    assert len(idx.search("苹果")) == 1
    assert idx.search("", legacy_zeros=True) == [(0, 0), (1, 0)]
    ranks = retriever.rank_events("北极熊", [{}, {}], [], None, np.array([0.,1.]),
                                  np.eye(2), index=idx)
    assert ranks["R0"] == [] and ranks["R2"][0][0] == 1


def test_policy_cues_and_decay():
    from src.agent.playback import time_policy
    now = time_policy("刚才他为什么离开？")
    neutral = time_policy("是谁在厨房？")
    assert now.boost(.03, 90, 100) > neutral.boost(.03, 90, 100) > .03
    assert now.boost(.03, 80, 100) < now.boost(.03, 90, 100) < .06
    assert now.boost(.03, 0, None) == .03
    for q in ("刚才提到的以前那个人是谁？", "之前的礼物是什么？", "总结到现在的剧情", "为什么要送礼？"):
        assert time_policy(q).weight == 0
    assert time_policy("刚才他说“以前”是什么意思？").intent == "当前"


def test_timeline_hides_unfinished_audio_and_future_scene(ep, monkeypatch):
    from src.agent.companion import _retrieve, _format_video_kb
    from src.agent.playback import Timeline
    e = ep.events["0"]
    e.update(title="后来揭晓", summary="未来秘密", participants=["未来人物"],
             actions=[{"action_id":"0"},{"action_id":"1"},{"action_id":"2"}],
             evidence=[dict(scene_ids=["0","1","2"])])
    ep.actions["0"]["evidence"]["scene_id"] = "0"
    ep.frames["0"]["end_time"] = 6
    events, acts, segs = [e], list(ep.actions.values()), list(ep.segs.values())
    timeline = Timeline(events, acts, ep.scenes, segs)
    assert not timeline.at(4) and not timeline.at(5) and not timeline.at(-1)
    assert timeline.at(6)[0].segment == 0
    assert timeline.at(125)[0].data == e and timeline.at(None)[0].data == e
    assert len(timeline.at(66)) == 2 and not timeline.at(66,include_actions=False)
    monkeypatch.setattr(retriever,"build_or_load_embeddings",lambda _, *, snapshot: (np.ones((1,3)),np.eye(3),[],[]))
    monkeypatch.setattr(retriever,"embed_query",lambda _: np.array([0.,1.,0.]))
    hits,selected,_,memory,_ = _retrieve("刚才谁说晚饭", "test", events, acts, ep.scenes, segs, 66)
    assert len(hits) == len(selected) == 1
    assert selected[0]["action_id"] == "1" and "晚饭" in memory
    rendered = str(selected) + memory + _format_video_kb(selected)
    assert all(w not in rendered for w in ("后来揭晓","年夜饭","未来"))
    assert not timeline.at(float("nan"))


def test_no_credit_for_wrong_segment_or_future(ep):
    from src.eval.family.compare import checked_ranking
    p = dict(ranks={"D4":["e"]},actions={"D4":{"e":"a"}})
    strict = checked_ranking(p,"D4",set(),{("e","a"):"s1"},"s2")
    assert evidence_scores(strict,[["e"]])["Recall@3"] == 0
    with pytest.raises(ValueError):
        checked_ranking(p,"D4",set(),{},"s1")


def test_current_question_without_term_hit(ep):
    from src.agent.playback import Timeline, PlaybackIndex
    tl = Timeline(list(ep.events.values()),list(ep.actions.values()),ep.scenes,list(ep.segs.values()))
    index = PlaybackIndex(tl.at(66),np.eye(3),np.eye(3))
    vec = np.array([1.,0.,0.])
    current,_ = index.search("刚才的情况？",vec,66,depth=1)
    older,_ = index.search("之前的情况？",vec,66,depth=1)
    assert current[0][0].parent == 1 and older[0][0].parent == 0


def test_competing_actions_cannot_pool_votes(ep):
    from src.agent.playback import Timeline, PlaybackIndex
    e = dict(ep.events["0"], actions=[{"action_id":k} for k in ("0","1","2")])
    tl = Timeline([e],list(ep.actions.values()),ep.scenes,list(ep.segs.values()))
    rows = tl.at(69)
    assert len(rows) == 2
    idx = PlaybackIndex(rows, np.ones((1,3)), np.eye(3))
    # 关键词只命中第一句，向量选中第二句，不能同时拿到两张票。
    hits, top = idx.search("之前爷爷", np.array([0.,1.,0.]),69)
    assert len(hits) == 1 and hits[0][0].data["segment_id"] == "1"
    assert hits[0][1] == pytest.approx(1/61) and top == 0
    assert len(idx.search("爷爷",np.array([1.,0.,0.]),69)[0]) == 1


def test_empty_view_does_not_call_cloud(ep,monkeypatch):
    from src.agent.companion import _retrieve
    monkeypatch.setattr(retriever,"build_or_load_embeddings",lambda _, **kw: pytest.fail("不应建索引"))
    hits, rows, top, mem, _ = _retrieve("刚才发生什么", "test",list(ep.events.values()),
                                       list(ep.actions.values()),ep.scenes,list(ep.segs.values()),0)
    assert not hits and not rows and not mem and top == 0



def test_two_axes_of_intent():
    from src.agent.playback import time_policy
    from src.agent.hierarchy import intent_mix

    def mix(q):
        return intent_mix(q, time_policy(q))

    assert mix("之前对方提到哪件事").action > mix("一般是什么情况").action
    assert mix("这是谁的原话").action > .5
    assert mix("之前为什么拒绝").event > .5
    assert mix("之前为什么拒绝").plot > mix("刚才为什么拒绝").plot == 0
    assert mix("梳理整集故事").event > mix("谁说过这句话").action
    assert mix("之前他说“为什么”时在看谁").intent == "回溯"


def test_history_collapses_only_closed_parents(ep):
    from src.agent.playback import Timeline
    from src.agent.hierarchy import HistoryIndex, Mix

    e = dict(ep.events["0"], actions=[{"action_id": "0"}, {"action_id": "1"}])
    tl = Timeline([e, ep.events["2"]], list(ep.actions.values()), ep.scenes, list(ep.segs.values()))
    vector = np.array([0., 1., 0.])
    ongoing = HistoryIndex(tl, tl.at(64), np.eye(3), ep.arcs)
    assert [x["action_id"] for x in ongoing.items] == ["0"] and not ongoing.closed
    index = HistoryIndex(tl, tl.at(65), np.eye(3), ep.arcs)
    assert len(index.items) == 2
    history = index.search(ep.segs["1"]["text"], vector)
    assert list(history) == ["0"] and history["0"][0]["action_id"] == "1"
    assert history["0"][1] == pytest.approx(1.)
    [(chosen, score)] = index.fuse([], history, Mix("回溯", .72), 5)
    assert chosen.data["support"]["segment_id"] == "1" and score == pytest.approx(.72)
    assert "support" not in e and not index.graph.clusters
    assert not HistoryIndex(tl, tl.at(65), None, ep.arcs).search("北极熊", None)


def test_plot_projection_and_one_hop_only(ep):
    from src.agent.hierarchy import HistoryIndex, Mix
    from src.agent.playback import Timeline
    tl = Timeline(list(ep.events.values()), list(ep.actions.values()), ep.scenes, list(ep.segs.values()))
    arcs = [["ghost", "0"], ["1", "1", "0"], ["0", "1"], ["1", "2"]]
    now = HistoryIndex(tl, tl.at(66), np.eye(3), arcs)
    assert now.graph.clusters == [(1, ("0", "1"))]
    assert not now.plot_facts("年夜饭")
    early = now.graph.expand({"1": 1}, .6)
    assert early["0"]["direction"] == "前序" and early["0"]["bonus"] == pytest.approx(.6)
    assert early["0"]["plot"] == 1
    assert not now.graph.expand({"1": 1}, 0)
    end = HistoryIndex(tl, tl.at(150), np.eye(3), arcs)
    hits = end.fuse([(end.closed["0"], .02)], {}, Mix("因果", .24, .6), 5)
    assert [r.data["event_id"] for r, _ in hits] == ["0", "1"]
    assert hits[1][0].data["plot_link"]["direction"] == "后续"
    assert all(sum(r.data["retrieval_parts"].values()) == pytest.approx(s) for r, s in hits)
    assert len(end.fuse([(end.closed["0"], .02)], {}, Mix("回溯", .72), 5)) == 1
    assert not any("plot_link" in e for e in ep.events.values())


def test_causal_runtime_matches_evaluation_and_renders_in_order(ep, monkeypatch):
    from src.agent.companion import _retrieve, _format_video_kb
    q = "为什么去奶奶家，之前爷爷说了什么？"
    mat = np.eye(3)
    query_vector = mat[2]
    monkeypatch.setattr(retriever, "build_or_load_embeddings", lambda v, *, snapshot: (mat, mat, [], []))
    monkeypatch.setattr(retriever, "embed_query", lambda _: query_vector)
    matrix = {v["title"]: mat[i] for i, v in enumerate(ep.events.values())}
    matrix[PREFIX + q] = query_vector
    p = next(predict(ep, [("chain", q, 150)], matrix))
    _, selected, *_ = _retrieve(q, ep.video, list(ep.events.values()), list(ep.actions.values()),
                                ep.scenes, list(ep.segs.values()), 150, arcs=ep.arcs)
    assert [e["event_id"] for e in selected] == p["ranks"]["H3"]
    assert p["paths"]["H3"] and p["mix"]["intent"] == "因果"
    assert all(e["retrieval_parts"] == p["parts"]["H3"][e["event_id"]] for e in selected)
    block = _format_video_kb(selected, causal=True)
    assert block.index("爷爷") < block.index("晚饭") < block.index("年夜饭")
    assert "不能单独证明因果" in block and "语音识别" in block
    question = dict(video_id=ep.video, qid="chain", question=q, time_s=150,
                    kind="多事件因果", answerable=True, gold=[["0", "2"]])
    evaluate({ep.video: ep}, [question], [p])
    p["supports"]["H3"]["2"] = "0"
    with pytest.raises(ValueError, match="无效历史动作"):
        evaluate({ep.video: ep}, [question], [p])
    p["supports"]["H3"]["2"] = "2"
    p["paths"]["H3"]["2"] = dict(via="ghost", plot=0)
    with pytest.raises(ValueError, match="无效剧情关联"):
        evaluate({ep.video: ep}, [question], [p])


def test_plot_crowding_preserves_unlinked_direct_fact(ep):
    from src.agent.hierarchy import HistoryIndex, Mix
    from src.agent.playback import Timeline
    extra = dict(ep.events["2"], event_id="3", title="独立线索")
    tl = Timeline([*ep.events.values(), extra], list(ep.actions.values()), ep.scenes, list(ep.segs.values()))
    history = HistoryIndex(tl, tl.at(150), np.eye(3), ep.arcs)
    base = [(history.closed[k], 1.) for k in ("0", "3", "1", "2")]
    mix = Mix("因果", .24, .60)
    graph_only = history.fuse(base, {}, mix, 5)
    assert "3" not in [r.data["event_id"] for r, _ in graph_only[:3]]
    rescued = history.fuse(base, {}, mix, 5, facts={"3": .5})
    row, score = next((r, s) for r, s in rescued[:3] if r.data["event_id"] == "3")
    assert row.data["retrieval_parts"]["fact"] == pytest.approx(.3)
    assert "plot_link" not in row.data
    assert score == pytest.approx(sum(row.data["retrieval_parts"].values()))


def test_visible_action_votes_require_same_segment(ep):
    from src.agent.hierarchy import HistoryIndex, Mix, intent_mix
    from src.agent.playback import Timeline, time_policy
    e = dict(ep.events["0"], actions=[dict(action_id=k) for k in ("0", "1", "2")])
    tl = Timeline([e], list(ep.actions.values()), ep.scenes, list(ep.segs.values()))
    visible = tl.at(67)
    idx = HistoryIndex(tl, visible, np.eye(3), ep.arcs)
    assert len(idx.items) == 2 and not idx.closed and not idx.graph.members
    historical = idx.search(ep.segs["1"]["text"], np.eye(3)[1])
    for i in (0, 1):
        [(row, score)] = idx.fuse([(visible[i], 1.)], historical, Mix("当前", .5), 5)
        assert row.data["segment_id"] == str(i) and "support" not in row.data
        assert row.data["retrieval_parts"]["action"] == pytest.approx(.5 if i else 0.)
        assert score == pytest.approx(1. if i else .5)
    assert idx.fuse([], historical, Mix("当前", .5), 5) == []
    for q, expected in [("刚才说什么？", .09), ("刚才孩子们问的是哪一顿晚饭？", .5)]:
        assert intent_mix(q, time_policy(q)).action == expected
