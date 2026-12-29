"""与旧实验相同的输入、时间边界和向量，单独保留旧线上未截断排序用于诊断。"""
import numpy as np

from src.agent.hierarchy import HistoryIndex, Mix, intent_mix
from src.agent.playback import PlaybackIndex, Timeline, TimePolicy, time_policy
from src.agent.retriever import BM25Index, apply_time_boost, build_searchable_text, rank_events, rrf_fuse

ACTION_METHODS = ("A0", "D4", "P1", "H1", "H2", "HG", "H3", "H20")


class Comparison:
    def __init__(self, ep, vectors):
        self.ep = ep
        self.timeline = Timeline(list(ep.events.values()), list(ep.actions.values()), ep.scenes,
                                 list(ep.segs.values()))
        texts = [build_searchable_text(e) for e in self.timeline.events]
        self.event_vec = np.array([vectors[x] for x in texts])
        self.segment_vec = np.array([vectors[s["text"]] for s in ep.segs.values()])
        self.full = BM25Index(texts)
        self.views = {}
        self.history = {}

    def _view(self, t, actions=True):
        if (t, actions) not in self.views:
            rows = self.timeline.at(t, include_actions=actions)
            self.views[t, actions] = PlaybackIndex(rows, self.event_vec, self.segment_vec)
        return self.views[t, actions]

    def run(self, keys, ranks, query, vector, t, depth, current_question):
        ep = self.ep
        view = self._view(t)
        policy = time_policy(current_question)
        events = [ep.events[k] for k in keys]
        positive = [(i, s) for i, s in ranks["R0"] if s > 0]
        clean = rrf_fuse(positive, ranks["R1"], top_k=depth)
        ranks["D1"] = clean
        ranks["D2"] = apply_time_boost(clean, events, ep.scenes, t)
        old5 = rrf_fuse(ranks["R0"][:5], ranks["R1"][:5], top_k=5)
        ranks["P0"] = apply_time_boost(old5, events, ep.scenes, t)
        result = {name: [keys[i] for i, _ in hits] for name, hits in ranks.items()}
        closed, _ = self._view(t, actions=False).search(query, vector, t, depth=depth, policy=policy)
        result["D3"] = [r.data["event_id"] for r, _ in closed]
        # Two timestamps may share completed IDs but expose different action prefixes.
        if t not in self.history:
            self.history[t] = HistoryIndex(self.timeline, view.rows, self.segment_vec, ep.arcs)
        history = self.history[t]
        historical = history.search(query, vector)
        mix = intent_mix(current_question, policy)
        facts = history.plot_facts(query) if mix.plot else None
        partial, supports, paths, parts = {}, {}, {}, {}
        segments = {}

        def record(name, hits):
            rows = {r.data["event_id"]: r for r, _ in hits}
            result[name] = list(rows)
            partial[name] = {k: r.data["action_id"] for k, r in rows.items() if r.segment is not None}
            if name in ("P1", "H3"):
                segments[name] = {k: (r.data if r.segment is not None else r.data["support"])["segment_id"]
                                  for k, r in rows.items() if r.segment is not None or "support" in r.data}
            if name.startswith("H"):
                supports[name] = {k: r.data["support"]["action_id"] for k, r in rows.items()
                                  if "support" in r.data}
                paths[name] = {k: r.data["plot_link"] for k, r in rows.items() if "plot_link" in r.data}
                parts[name] = {k: r.data["retrieval_parts"] for k, r in rows.items()}

        for name, limit, intent in [("A0", depth, TimePolicy("无", 0)), ("D4", depth, policy),
                                    ("P1", 5, policy)]:
            hits, _ = view.search(query, vector, t, depth=limit, policy=intent)
            record(name, hits)
            if name == "P1":
                record("H1", history.fuse(hits, historical, Mix("固定", .5), limit, use_plot=False))
                record("H2", history.fuse(hits, historical, mix, limit, use_plot=False))
                record("HG", history.fuse(hits, historical, mix, limit))
                record("H3", history.fuse(hits, historical, mix, limit, facts=facts))
            elif name == "D4":
                record("H20", history.fuse(hits, historical, mix, limit, facts=facts))
        # 独立复刻旧线上全片检索，不能混入前缀实验的可见候选。
        old = rank_events(query, self.timeline.events, ep.scenes, t, vector, self.event_vec,
                          depth=5, index=self.full, legacy_zeros=True)["R3"]
        return dict(ranks=result, actions=partial, intent=policy.intent, weight=policy.weight,
                    supports=supports, paths=paths, parts=parts, segment_ids=segments,
                    mix=dict(intent=mix.intent, event=mix.event, action=mix.action, plot=mix.plot),
                    old_full_top5=[self.timeline.events[i]["event_id"] for i, _ in old])


def checked_ranking(p, name, visible, available, target_segment=None):
    """验证每个跨界结果确为已播动作，台词探针还要求命中的是指定语段。"""
    hit_actions = p.get("actions", {}).get(name, {})
    ranked = p["ranks"][name]
    if len(set(ranked)) != len(ranked) or not hit_actions.keys() <= set(ranked):
        raise ValueError("重复结果或动作未对应检索记录")
    strict = []
    for k in ranked:
        if k in visible and k not in hit_actions:
            strict.append(k)
            continue
        aid = hit_actions.get(k)
        if name not in ACTION_METHODS or (k, aid) not in available:
            raise ValueError(f"不可见事件或动作 {k} {aid}")
        if target_segment and available[k, aid] != target_segment:
            strict.append("WRONG_SEGMENT/" + k)
        else:
            strict.append(k)
    return strict


# 从四集跨界的 21 个不同事件各选一句已播台词，人工改写形式的开发探针（助手编写，非独立人工题）。
# 只在出题与计分时读取 segment_id，检索器只接收剧集、可见时刻和改写问题。
REWRITES = {
    "b0f21f1e": "有人怎么质疑食材的产地和安全性？",
    "acbd5d6a": "劝人别着急时提到了哪些待人的态度？",
    "0d4e7804": "家长担心年纪小的女儿交朋友会怎样？",
    "4c41c4a1": "有人用亲身经历说明家长反对会带来什么后果？",
    "3dd1e567": "班里那道难题只有谁能解？",
    "cfedcc8a": "他们觉得小雪这几天变得怎么样了？",
    "56cad882": "有人用了什么俗语来抱怨双重标准？",
    "42d6ca63": "他们拿小宇的年龄来解释时，说他多大了？",
    "01d76710": "大人责备孩子外出玩耍时忘记做什么？",
    "70931ced": "谈论那个人的处境时，谁流露出了同情？",
    "b2fd8c67": "展示全家合影时，孩子怎样形容父母的外貌？",
    "9e7224ff": "为什么有人担心这件事会影响其他孩子？",
    "16503ef9": "谈到儿时的照片时，他们估计那时孩子几岁？",
    "9f0bead0": "面对这么多吃的，有人提出了什么顾虑？",
    "fd8e1a58": "按往年的规律，爸爸春节期间多久不露面？",
    "db0b0a2f": "问起没在家的人时，得到的答复是什么？",
    "3f9cff06": "有人猜对方是不是也打算带孩子走做什么？",
    "ed24763e": "谁声称不用对方开口也能猜到他的想法？",
    "d15e6011": "对方身上的穿着受到了怎样的评价？",
    "e28be547": "孩子们觉得筹划的 CC 项目进展如何？",
    "76495289": "他们把摩托车的速度和什么车作了比较？",
}


def temporal_questions(episodes):
    from .corpus import probes
    result = []
    for ep in episodes.values():
        for q in probes(ep):
            sid = q["qid"].rsplit("/", 1)[-1]
            if sid not in REWRITES:
                continue
            if q["gold"][0][0] in ep.visible(q["time_s"]):
                raise ValueError("开发探针关联已变化，请重新确认数据版本")
            for prefix, t in [("刚才", q["time_s"]), ("之前", ep.end)]:
                result.append({**q, "qid": q["qid"] + "/" + prefix, "time_s": t,
                               "target_segment": sid, "kind": prefix + "改述",
                               "question": prefix + "，" + REWRITES[sid]})
    if len(result) != 2 * len(REWRITES):
        raise ValueError("四集开发探针与本次语料不匹配")
    return result
