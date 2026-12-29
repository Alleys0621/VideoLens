"""对话为核心的陪看架构 (AlleysVid 唯一主入口).

核心设计:
  - 有播放进度时按可见范围检索已完成事件与进行中事件的已播动作
  - L1 + L2 画像始终注入 user prompt
  - 5 轮短期记忆始终注入
  - Mem0 长期记忆始终注入
  - 主 LLM 默认 flash (qwen3.7-flash), COMPANION_MAIN_MODEL=plus 可切回
  - 联网开启时走 Tavily

核心: agent 是用户朋友, 以对话为主, KB 仅在需要时作为参考.

返回: {answer, reasoning, keyframes}
"""

from __future__ import annotations

import time

from langchain_openai import ChatOpenAI

from src.core.config import get_config
from src.core.logging import get_logger

logger = get_logger()


# ============================================================
# 主 LLM (固定一个模型, 不按意图切)
# 默认 flash (测速度/质量), 可用 COMPANION_MAIN_MODEL=plus 切回 plus
# ============================================================

_LLM_POOL: dict[str, ChatOpenAI] = {}

_MAIN_MODEL_KEY = "main"


def _get_main_llm() -> tuple[ChatOpenAI, str]:
    """单例 ChatOpenAI. 返回 (llm, model_key).

    模型选择 (env COMPANION_MAIN_MODEL):
      - 未设置 / 'flash' → cfg.model_text_flash (默认, 快)
      - 'plus'          → cfg.model_text (质量高, 慢)
    """
    import os as _os
    override = _os.getenv("COMPANION_MAIN_MODEL", "").strip().lower()
    model_key = "plus" if override == "plus" else "flash"

    if model_key in _LLM_POOL:
        return _LLM_POOL[model_key], model_key

    cfg = get_config()
    model_name = cfg.model_text if model_key == "plus" else cfg.model_text_flash
    _LLM_POOL[model_key] = ChatOpenAI(
        model=model_name,
        api_key=cfg.dashscope_api_key,
        base_url=cfg.dashscope_base_url,
        streaming=True,
    )
    return _LLM_POOL[model_key], model_key


# ============================================================
# 数据加载 (跟 companion.py 一致, 但简化)
# ============================================================

def _load_video_data(video_dir: str) -> tuple[list, list, list, list, list]:
    """加载一集的 events / actions / scenes / segments / arcs.

    复用 video_utils.load_episode_data (走 stage3_kb.json + visual.json + audio.json).
    """
    from src.agent.video_utils import load_episode_data
    return load_episode_data(video_dir, include_arcs=True)


# ============================================================
# 检索与时间约束
# ============================================================

def _retrieve(query, video_dir, events, actions, scenes, segments, video_time, top_k=3,
              *, arcs=(), hierarchy=True):
    """返回时间安全的证据行、工作记忆和可观察的时间策略。"""
    from src.agent.playback import Timeline, PlaybackIndex, time_policy, working_memory
    from src.agent.retriever import build_or_load_embeddings, embed_query, embedding_session

    t = float(video_time) if video_time is not None else None
    policy = time_policy(query)
    timeline = Timeline(events, actions, scenes, segments)
    rows = timeline.at(t)
    if not rows:
        return [], [], 0., "", policy
    with embedding_session():
        event_vec, segment_vec, *_ = build_or_load_embeddings(video_dir, snapshot=(events, segments))
        index = PlaybackIndex(rows, event_vec, segment_vec)
        vector = embed_query(query)
    hits, top = index.search(query, vector, t, depth=5, policy=policy)
    if hierarchy:
        from src.agent.hierarchy import HistoryIndex, intent_mix
        history = HistoryIndex(timeline, rows, segment_vec, arcs)
        mix = intent_mix(query, policy)
        hits = history.fuse(hits, history.search(query, vector), mix, 5,
                            facts=history.plot_facts(query) if mix.plot else None)
    selected = [r.data for r, _ in hits[:top_k]]
    return hits, selected, top, working_memory(rows, t), policy


# ============================================================
# Prompt 构建 (核心: 对话为核心)
# ============================================================

def _build_system_prompt() -> str:
    """读 yaml 的 Alleys 人设 (companion_prompts.system)."""
    cfg = get_config()
    prompts = cfg.prompts.get("companion_prompts", {}) or {}
    return (prompts.get("system") or "").strip()


def _format_video_kb(selected: list[dict], *, causal=False) -> str:
    """格式化 video_kb 检索结果 (作为'参考', 不是必须用)."""
    from src.agent.hierarchy import evidence_text
    if not selected:
        return "(本集知识库未检索到强相关内容, 你可以基于对话上下文自由回应)"
    parts = []
    selected_ids = {row.get("event_id") for row in selected}
    if causal:
        selected = sorted(selected, key=lambda e: e.get("retrieval_span") or (float("inf"),))
        parts.append("按播放顺序核对起因、过程和结果。时间先后或同一剧情线不能单独证明因果，缺少证据时说明不确定。")
    for e in selected:
        title = e.get("title", "")
        participants = ", ".join(e.get("participants", []) or [])
        summary = evidence_text(e, selected_ids)
        line = f"- [{e.get('event_id','')} {title}]"
        if participants:
            line += f" 角色: {participants}"
        if summary:
            line += f"\n  摘要: {summary}"
        parts.append(line)
    return "\n".join(parts)


def _format_short_term_memory(chat_history: list[dict], n: int = 10) -> str:
    """short_term_memory: 最近 n 条消息 (一轮 = 一问一答 = 2 条, 默认 10 条 = 5 轮)."""
    if not chat_history:
        return "(刚开始聊)"
    lines = []
    for h in chat_history[-n:]:
        role = "用户" if h.get("role") == "user" else "Alleys"
        lines.append(f"{role}: {h.get('content', '')}")
    return "\n".join(lines)


def _format_l1_l2(user_profile: dict | None, show_profile: dict | None) -> str:
    """L1/L2 画像 → 行为指令式文本. L1 决定"怎么回", L2 决定"回什么".

    返回空串则 profile 块自动跳过 (companion.py 拼装逻辑会过滤空 content).
    """
    if not user_profile:
        return ""

    L: list[str] = ["[user_profile · 以下指令覆盖 persona 默认行为]"]

    # ---- 表现层: 用户当下指令, 不门控, 排第一位 (跨会话即时生效) ----
    attitude = (user_profile.get("alleys_attitude") or "").strip()
    if attitude:
        L.append(f"【即时·用户直接指令】{attitude}")

    pref = user_profile.get("alleys_response_preference")
    pref_map = {
        "反问引导": "多反问推进(你觉得呢/猜下一步)",
        "直接表态": "少反问,直接给观点",
        "拱火加码": "用户吐槽时跟着加码,把感受说得更具体",
        "冷静降温": "用户激动时拉回客观,不跟着嗨",
    }
    if pref in pref_map:
        L.append(f"【即时·回应策略】{pref_map[pref]}")

    # ---- 内核层: conf_stable>=0.6 才注入 (稳定人格, 宁慢勿噪) ----
    conf_stable = float(user_profile.get("conf_stable", 0) or 0)
    if conf_stable >= 0.6:
        style = user_profile.get("interaction_style")
        style_map = {
            "吐槽型": "用户爱吐槽",
            "分析型": "用户爱分析剧情逻辑",
            "陪伴型": "用户重情绪交流",
            "提问型": "用户靠提问推进",
        }
        if style in style_map:
            L.append(style_map[style])

        initiative = user_profile.get("interaction_initiative")
        if initiative == "被动型":
            L.append("用户被动,平淡段你主动起话题(预测/挑细节),用户在说时别打断")
        elif initiative == "主动型":
            L.append("用户主动起话题,你跟进即可,不必硬找话题")

        humor = user_profile.get("humor_level")
        teasing = user_profile.get("teasing_tolerance")
        if humor == "高":
            tag = {"能被吐槽": "可反吐槽用户",
                   "只能吐槽剧情": "只吐槽剧情",
                   "完全不能": "但别吐槽任何人"}.get(teasing or "", "只吐槽剧情")
            L.append(f"接梗强,{tag}")
        elif humor == "低":
            L.append("接梗弱,少开玩笑正经聊")

        peeves = [p for p in (user_profile.get("pet_peeves") or []) if p][:4]
        if peeves:
            L.append(f"雷区(遇到可主动吐槽):{'、'.join(peeves)}")

        sp = user_profile.get("spoiler_tolerance")
        if sp == "谨慎":
            L.append("剧透谨慎,只聊已看过部分")
        elif sp == "拒绝":
            L.append("不剧透,只聊当前画面")

    # 只有头标签没有内容 → 返回空, 让拼装跳过
    if len(L) == 1:
        return ""

    # ---- L2: 回什么 ----
    if show_profile and float(show_profile.get("confidence", 0) or 0) >= 0.5:
        fav = [c for c in (show_profile.get("favorite_characters") or []) if c][:3]
        if fav:
            L.append(f"心头好(戏份相关可主动提):{'、'.join(fav)}")
        disliked = [d for d in (show_profile.get("disliked_elements") or []) if d][:3]
        if disliked:
            L.append(f"本剧雷区:{'、'.join(disliked)}")
        ops = show_profile.get("character_opinions") or []
        if isinstance(ops, list):
            for o in ops[:3]:
                if isinstance(o, dict):
                    ch = o.get("character", "")
                    op = o.get("opinion", "")
                    if ch and op:
                        L.append(f"  · {ch}: {op}")

    return "\n".join(L)


def _format_episode_memory(memories: list[str]) -> str:
    """episode_memory: Mem0 跨会话长期记忆."""
    if not memories:
        return "(暂无长期记忆)"
    return "\n".join(f"- {m}" for m in memories[:3])


def _build_user_prompt(
    query: str,
    video_label: str,
    chat_history: list[dict],
    user_profile: dict | None,
    show_profile: dict | None,
    long_term: list[str],
    selected: list[dict],
    web_results_text: str = "",
    working_memory: str = "",
) -> str:
    """构建 user prompt: 画像 + 记忆 + KB(参考) + query.

    完整提示词在 yaml `companion_prompts` 里定义 (含每段标题/引导语/回答要求),
    这里只负责取内容 → 跳过空段 → 填 `{content}` 占位符 → 按 yaml 顺序拼接.
    改 yaml 即可热编辑, 不用动代码.
    """
    cfg = get_config()
    prompts = cfg.prompts.get("companion_prompts", {}) or {}
    blocks = prompts.get("user_blocks", {}) or {}
    tail = prompts.get("user_tail", "")

    from src.agent.hierarchy import intent_mix
    from src.agent.playback import time_policy
    causal = intent_mix(query, time_policy(query)).intent in ("因果", "即时因果")
    # 各段内容 (key 对应 yaml user_blocks 的块名)
    contents: dict[str, str] = {
        "working_memory": working_memory,
        "user_profile": _format_l1_l2(user_profile, show_profile),
        "short_term_memory": _format_short_term_memory(chat_history, n=10),
        "episode_memory": _format_episode_memory(long_term),
        "video_kb": _format_video_kb(selected, causal=causal),
        "web_search": web_results_text,
    }

    # 按 yaml 顺序拼接非空块
    parts: list[str] = []
    for key, block in blocks.items():
        if not isinstance(block, dict):
            continue
        template = block.get("template", "")
        if not template:
            continue
        content = contents.get(key, "")
        if "{content}" in template:
            if not content:
                continue
            parts.append(template.replace("{content}", content))
        else:
            parts.append(template)
    body = "\n\n".join(parts)

    if tail:
        return f"{body}\n\n{tail.replace('{query}', query)}"
    return body


# ============================================================
# 主入口
# ============================================================

def companion_chat(
    *,
    query: str,
    video_dir: str,
    user_id: str = "default",
    chat_history: list[dict] | None = None,
    web_search: bool = False,
    video_time: float | None = None,
) -> dict:
    """对话为核心的陪看主入口.

    返回 {answer, reasoning, keyframes} 跟 companion_chat 一致.
    """
    t_start = time.time()
    chat_history = chat_history or []
    video_label = video_dir

    # 1. 加载数据
    events, actions, scenes, segments, arcs = _load_video_data(video_dir)
    show = video_dir.split("/")[0] if video_dir else ""

    # 2. L1 / L2 画像
    from src.agent.profile_store import (
        load_user_profile, load_show_profile,
    )
    from src.agent.video_utils import load_watching_state
    user_profile = None
    show_profile = None
    if user_id and user_id != "default":
        user_profile = load_user_profile(user_id)
        if show:
            show_profile = load_show_profile(user_id, show)
        # 提问时刻优先。只有在缺少快照时才采用同一剧集的观看进度。
        if video_time is None:
            watching = load_watching_state(user_id)
            if watching and watching.get("video_dir") == video_dir:
                video_time = watching.get("video_time")

    # 3. 检索 (KB) - 每轮都跑, 给 LLM 当参考
    hits, selected, top_score, working_memory, policy = _retrieve(
        query, video_dir, events, actions, scenes, segments, video_time, top_k=3, arcs=arcs,
    )

    # 4. Mem0 长期记忆
    long_term: list[str] = []
    try:
        from src.agent.mem0_client import search_relevant_memories
        long_term = search_relevant_memories(user_id, query, top_k=3)
    except Exception as e:
        logger.warning(f"[companion] mem0 search 失败: {e}")

    # 5. 联网 (开启时)
    web_results_text = ""
    web_results: list[dict] = []
    if web_search:
        try:
            from src.agent.web_search import tavily_search
            results = tavily_search(query, max_results=5)
            if results:
                web_results = results
                web_results_text = "\n\n".join(
                    f"- [{i+1}] {r['title']}\n  {r['url']}\n  {r['content']}"
                    for i, r in enumerate(results)
                )
        except Exception as e:
            logger.warning(f"[companion] tavily 失败: {e}")

    t_retrieval = time.time()

    # 6. 构建 prompt
    system = _build_system_prompt()
    user_prompt = _build_user_prompt(
        query=query,
        video_label=video_label,
        chat_history=chat_history,
        user_profile=user_profile,
        show_profile=show_profile,
        long_term=long_term,
        selected=selected,
        web_results_text=web_results_text,
        working_memory=working_memory,
    )

    # 打全量 prompt 方便排查 (system / user_prompt 各一条, 用分隔符包起来便于 grep)
    logger.info(f"[prompt] === SYSTEM ===\n{system}")
    logger.info(f"[prompt] === USER ===\n{user_prompt}")

    # 7. 调主 LLM (固定模型, 真·streaming — token 级推到 LangGraph → SDK → 前端)
    from langchain_core.messages import SystemMessage, HumanMessage
    llm, _main_model_key = _get_main_llm()
    extra_body = {"enable_thinking": False}
    if web_search:
        extra_body["enable_search"] = True
    bound = llm.bind(max_tokens=400, temperature=0.7, extra_body=extra_body)
    msgs = [SystemMessage(content=system), HumanMessage(content=user_prompt)]
    pieces: list[str] = []
    t_first_token: float | None = None
    for chunk in bound.stream(msgs):
        if t_first_token is None:
            t_first_token = time.time()
        c = getattr(chunk, "content", "") or ""
        if isinstance(c, str):
            pieces.append(c)
    answer = "".join(pieces).strip()

    t_end = time.time()

    # 8. 异步写 Mem0 + 触发画像更新 (复用 video_utils 的异步逻辑)
    try:
        from src.agent.video_utils import async_add_memory, async_maybe_update_profile
        async_add_memory(user_id, query, answer, video_dir)
        if user_id and user_id != "default":
            async_maybe_update_profile(user_id, chat_history, query, answer, show=show)
    except Exception as e:
        logger.warning(f"[companion] async side effects 失败: {e}")

    # 9. keyframes (基于检索 + 当前时间)
    keyframes: list[str] = []
    if selected:
        try:
            from src.agent.video_utils import events_to_keyframes
            keyframes = events_to_keyframes(selected, scenes)
        except Exception:
            pass

    # 10. reasoning
    from src.agent.hierarchy import intent_mix
    mix = intent_mix(query, policy)
    retrieved = [
        {"event_id": row.data.get("event_id", ""),
         "title": row.data.get("title", ""),
         "action_id": row.data.get("action_id"),
         "support": row.data.get("support"),
         "plot_link": row.data.get("plot_link"),
         "parts": row.data.get("retrieval_parts"),
         "span": row.span,
         "score": round(float(s), 3)}
        for row, s in hits
    ]
    reasoning = {
        "architecture": "v2_dialog_first",
        "main_llm_model": _main_model_key,
        "query": query,
        "top_score": round(top_score, 3),
        "playback_time": video_time,
        "time_intent": policy.intent,
        "time_weight": policy.weight,
        "retrieval_intent": mix.intent,
        "weights": {"event": mix.event, "action": mix.action, "plot_gain": mix.plot},
        "retrieved": retrieved,
        "selected": [{"event_id": e.get("event_id"), "action_id": e.get("action_id"), "title": e.get("title"),
                      "participants": e.get("participants", []),
                      "summary": e.get("summary", "")} for e in selected],
        "user_profile_loaded": user_profile is not None,
        "show_profile_loaded": show_profile is not None,
        "long_term_count": len(long_term),
        "web_results": web_results,
        "timings": {
            "retrieval_ms": round((t_retrieval - t_start) * 1000),
            "llm_ms": round((t_end - t_retrieval) * 1000),
            "first_token_ms": round((t_first_token - t_retrieval) * 1000) if t_first_token else None,
            "total_ms": round((t_end - t_start) * 1000),
        },
    }

    logger.info(
        f"[companion] query={query!r} top_score={round(top_score, 2)} "
        f"selected={len(selected)} long_term={len(long_term)} "
        f"profile={user_profile is not None}/{show_profile is not None} | "
        f"retrieval={reasoning['timings']['retrieval_ms']}ms | "
        f"first_token={reasoning['timings']['first_token_ms']}ms | "
        f"llm={reasoning['timings']['llm_ms']}ms | "
        f"total={reasoning['timings']['total_ms']}ms | "
        f"answer={answer!r}"
    )

    return {"answer": answer, "reasoning": reasoning, "keyframes": keyframes}
