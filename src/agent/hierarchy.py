"""Visible episode graph and query-dependent Event/Action retrieval.

Only membership IDs enter the graph. Whole-episode plot names, summaries and
outcomes are deliberately excluded from the online evidence path.
"""
from collections import defaultdict
from dataclasses import dataclass, replace
import re

from .playback import action_span
from .retriever import BM25Index, vector_search


@dataclass(frozen=True)
class Mix:
    intent: str
    action: float
    plot: float = 0.

    @property
    def event(self):
        return 1 - self.action


def intent_mix(question, policy):
    """Task intent is distinct from the time intent, e.g. ‘之前为什么…’."""
    q = re.sub(r'“[^”]*”|「[^」]*」|\s+', '', question)
    if re.search(r'为什么|为何|怎么会|原因|缘由|起因|导致|引起|引发|动机|目的|前因后果|怎么从|如何从|怎样影响|有什么关系|怎么就|如何导致|凭什么', q):
        if policy.intent == "当前":
            # 前因可能在尚未结束的当前事件中，避免只覆盖已完成事件的图压掉现场证据。
            return Mix("即时因果", .12)
        return Mix("因果", .24, .60)
    if policy.intent == "全局" or re.search(r"总结|概括|梳理|回顾|经过|来龙去脉", q):
        return Mix("情节", .16, .22)
    if policy.intent == "当前":
        # With a concrete topic both routes can vote for the same visible action.
        # For deictic questions keep the time-aware base ranking dominant.
        if re.search(r"说了?什么[?？。!！]?$|怎么了[?？。!！]?$|发生了?什么[?？。!！]?$", q) or len(q) <= 8:
            return Mix("当前指代", .09)
        return Mix("当前", .50)
    if re.search(r"什么时候|几分|多少秒|哪一段|何时|定位|哪句|原话|怎么说的|说了什么", q):
        return Mix("定位", .76)
    if policy.intent == "回溯":
        return Mix("回溯", .72)
    if "哪些" in q:
        return Mix("情节", .16, .22)
    return Mix("一般", .52)


class PlotGraph:
    """Ordered in-episode projections of arc_updates. Ignore dangling and duplicate edges."""
    def __init__(self, arcs, closed):
        self.members = defaultdict(list)
        self.clusters = []
        seen = set()
        for plot_index, arc in enumerate(arcs):
            keys = tuple(sorted(set(arc).intersection(closed), key=lambda k: (closed[k].span, k)))
            if len(keys) < 2 or keys in seen:
                continue
            seen.add(keys)
            self.clusters.append((plot_index, keys))
            for i, k in enumerate(keys):
                self.members[k].append((len(self.clusters)-1, i))

    def expand(self, scores, strength, clues=None):
        """One hop from the top three seeds; rank plots by support from multiple seeds.

        Use the strongest path, not a sum over arcs. Overlapping plots must not
        grant an event many copies of the same vote.
        """
        links = {}
        if strength == 0:
            return links
        seeds = sorted(scores, key=scores.get, reverse=True)[:3]
        for source in seeds:
            for cluster, i in self.members.get(source, ()):
                plot, members = self.clusters[cluster]
                for j, target in enumerate(members):
                    if i == j:
                        continue
                    distance = abs(i-j)
                    proximity = 1 / (1 + .6 * (distance-1))
                    support = sum(scores[k] for k in seeds if k not in (target, source) and k in members)
                    # A corroborating clause makes a related node more useful than a bare edge.
                    relevance = 1 if not clues else .85 + .7 * clues.get(target, 0)
                    bonus = strength * (scores[source] + .25 * support) * proximity * relevance
                    if bonus > links.get(target, {}).get("bonus", 0):
                        links[target] = dict(via=source, plot=plot, hops=distance,
                                             direction="前序" if j < i else "后续",
                                             bonus=bonus)
        return links


class HistoryIndex:
    """Completed parents, visible Action candidates, and the local plot graph."""
    def __init__(self, timeline, rows, segment_vectors, arcs):
        self.closed = {r.data["event_id"]: r for r in rows if r.segment is None and r.span}
        self.graph = PlotGraph(arcs, self.closed)
        self.facts = None
        self.items = []
        docs, offsets = [], []
        for row in rows:
            key = row.data["event_id"]
            if row.segment is None and key not in self.closed:
                continue
            # During playback, only the sanitized candidate can nominate an action.
            # Never read the rest of its parent, even for building BM25 statistics.
            refs = row.data["actions"] if row.segment is None else [row.data]
            for ref in refs:
                aid = ref["action_id"]
                action = timeline.actions[aid]
                ev = action["evidence"]
                sid = ev["segment_id"]
                segment = timeline.segs[sid]
                text = (segment.get("text") or "").strip()
                if not text:
                    continue
                speaker = segment.get("speaker_pred") or "未知"
                docs.append(f"{speaker} {text}")
                offsets.append(timeline.seg_idx[sid])
                self.items.append(dict(event_id=key, action_id=aid, segment_id=sid, speaker=speaker,
                                       text=text, span=action_span(action, timeline.segs, timeline.frames),
                                       scene_id=ev.get("scene_id")))
        self.lexical = BM25Index(docs)
        self.vectors = segment_vectors[offsets] if segment_vectors is not None and offsets else None

    def search(self, query, vector):
        """Fuse at the same action ID, then max-pool by parent so long events get no vote multiplier."""
        n = len(self.items)
        votes = defaultdict(float)
        if self.vectors is not None:
            for rank, (i, _) in enumerate(vector_search(vector, self.vectors, n), 1):
                votes[i] += .75 * 3 / (rank + 2)
        for rank, (i, _) in enumerate(self.lexical.search(query, n), 1):
            votes[i] += .25 * 3 / (rank + 2)
        best = {}
        for i in sorted(votes, key=votes.get, reverse=True):
            item = self.items[i]
            best.setdefault(item["event_id"], (item, votes[i]))
        return best

    def plot_facts(self, query):
        """Look up visible motives and outcomes, including nodes without an explicit arc.

        Score clauses separately so an exact clue in a shorter part of a multi-part
        question can also provide a seed. Cap each event at its best clause.
        """
        if self.facts is None:
            self.facts = BM25Index([" ".join(str(r.data.get(k) or "") for k in
                                    ("title", "motivation", "outcome", "summary"))
                                    for r in self.closed.values()])
        keys = list(self.closed)
        matches = {}
        content = re.sub("为什么|怎么会|怎么办|怎样|如何|什么|后来|之前|刚才|最后|时候|一个|他们|我们", " ", query)
        for clause in re.split("[，,。？！?!；;]", content):
            if not clause.strip():
                continue
            for i, score in self.facts.search(clause, 3):
                matches[keys[i]] = max(matches.get(keys[i], 0), score / (score + 5))
        return matches

    def fuse(self, event_hits, historical, mix, depth, *, use_plot=True, facts=None):
        """Preserve the visible candidate object; never reconstruct an ongoing event from its parent."""
        by_key = {row.data["event_id"]: row for row, _ in event_hits}
        ev = {k: 3 / (rank + 2) for rank, k in enumerate(by_key, 1)}
        scores = {k: mix.event * value for k, value in ev.items()}
        # An active action can win an auxiliary vote only for the exact same
        # candidate selected by the base channel. It cannot introduce a full event.
        eligible = [k for k, (item, _) in historical.items() if k in self.closed or
                    (k in by_key and by_key[k].data.get("action_id") == item["action_id"])]
        historical = {k: historical[k] for k in eligible[:depth]}
        for k in historical:
            scores[k] = scores.get(k, 0) + mix.action * historical[k][1]
        clues = {}
        if use_plot and mix.plot and facts:
            clues = {k: mix.plot * score / 3 for k, score in facts.items()}
            for k, value in clues.items():
                scores[k] = scores.get(k, 0) + value
        links = self.graph.expand(scores, mix.plot, facts) if use_plot else {}
        anchors = sorted(scores, key=scores.get, reverse=True)[:2] if links and clues else []
        for k, link in links.items():
            scores[k] = scores.get(k, 0) + link["bonus"]
        # Avoid crowding out an independently matched anchor when a single plot
        # takes every context slot. Only restore the remainder of the clause vote.
        if links and clues:
            top = sorted(scores, key=scores.get, reverse=True)[:3]
            if len(top) == 3 and any(set(top) <= set(keys) for _, keys in self.graph.clusters):
                for k in anchors:
                    if k not in self.graph.members and k in clues:
                        scores[k] += 2 * clues[k]
                        clues[k] *= 3
        results = []
        for k in sorted(scores, key=scores.get, reverse=True)[:depth]:
            row = by_key[k] if k in by_key else self.closed[k]
            data = dict(row.data, retrieval_span=row.span)
            if k in historical and k in self.closed:
                support, _ = historical[k]
                data["support"] = support
                if support["scene_id"]:
                    data["evidence"] = [dict(scene_ids=[support["scene_id"]]), *(data.get("evidence") or [])]
            if k in links:
                data["plot_link"] = links[k]
            data["retrieval_parts"] = dict(event=mix.event * ev.get(k, 0),
                                           action=mix.action * historical[k][1] if k in historical else 0,
                                           fact=clues.get(k, 0),
                                           plot=links.get(k, {}).get("bonus", 0))
            results.append((replace(row, data=data), scores[k]))
        return results


def evidence_text(data, selected_ids=None):
    """Render actual evidence rather than treating plot co-membership as proof of causality."""
    parts = [data.get("summary") or ""]
    if span := data.get("retrieval_span"):
        parts.insert(0, f"[{span[0]:.1f}–{span[1]:.1f}s]")
    if support := data.get("support"):
        a, b = support["span"]
        parts.append(f"语音识别 [{a:.1f}–{b:.1f}s] {support['speaker']}：{support['text']}")
    if link := data.get("plot_link"):
        if selected_ids is None or link["via"] in selected_ids:
            parts.append(f"同一情节的{link['direction']}线索，关联事件 {link['via']}。仅作关联提示，不代表因果。")
    return "\n".join(parts)
