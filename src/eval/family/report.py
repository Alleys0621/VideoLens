"""从逐题输出汇总，标明每项分母和证据等级。"""
from collections import Counter
from statistics import mean
import numpy as np

from .corpus import EMOTIONS, csv_out

NAMES = {"R0": "BM25 基线", "R1": "本地向量", "R2": "旧双路 RRF", "R3": "旧版固定时间",
         "D2": "过滤零分＋固定时间", "D3": "过滤零分＋自适应时间", "D4": "仅进行中动作（20）",
         "D1": "过滤零分，无时间", "A0": "仅进行中动作，无时间", "R4": "旧版扩展剧情线",
         "P0": "旧版可见集（5）", "P1": "上版，仅进行中动作（5）",
         "H1": "加入历史动作，等权（5）", "H2": "改为意图配权（5）",
         "HG": "加剧情线邻居（5）", "H3": "剧情线＋分句匹配（5）", "H20": "完整策略（20）"}


def table(rows):
    lines = ["|方法|题数|Recall@1|Recall@3|Recall@5|All@3|All@5|MRR@深度|",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in sorted(rows, key=lambda r: list(NAMES).index(r["method"])):
        method = row["method"]
        values = [f"{row[k]:.2%}" for k in ["Recall@1", "Recall@3", "Recall@5", "All@3", "All@5"]]
        lines.append(f"|{method} {NAMES[method]}|{row['n']}|" + "|".join(values) + f"|{row['MRR@20']:.4f}|")
    return "\n".join(lines)


def report(folder, episodes, legacy, questions, predictions, summary, details, manual, model, example=False):
    audits = [ep.audit() for ep in episodes.values()]
    csv_out(folder / "structure.csv", audits)
    csv_out(folder / "retrieval.csv", summary)
    csv_out(folder / "details.csv", details)
    csv_out(folder / "legacy.csv", legacy)
    csv_out(folder / "review_legacy.csv", [x for x in legacy if not x["accepted"]])
    csv_out(folder / "review_disagreements.csv", [x for x in legacy if x["correct"] == 0])
    counts = Counter(s["emotion"] for ep in episodes.values() for s in ep.segs.values())
    csv_out(folder / "emotions.csv", [dict(label=k, count=n, in_schema=k in EMOTIONS)
                                     for k, n in counts.most_common()])
    def total(k):
        return sum(r[k] for r in audits)
    temporal = folder.name.endswith("_temporal")
    causal = folder.name.endswith("_causal")
    title = "助手示例回放（同源，未经人工核验）" if example else ("人工标注回放" if manual is not None else "台词回查")
    if temporal:
        title = "进行中追问和集末回溯"
    if causal:
        title = "多事件因果证据覆盖（开发集）"
    lines = ["# 《家有儿女》" + title,
             "运行目录为 " + folder.name + "。数据与代码摘要见 manifest.json。", "## 建库审计",
             "|剧集|语段|动作|事件|可定位事件|剧情线关联事件|九类外语调|",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for r in audits:
        lines.append("|" + "|".join(str(r[k]) for k in ["video_id", "segments", "actions", "events",
                                                       "valid_spans", "linked_events", "emotion_outside"]) + "|")
    lines += [f"\n合计 {total('segments')} 个语段、{total('actions')} 个动作、{total('events')} 个事件。"
              f"其中 {total('used_actions')} 个动作被事件引用，{total('linked_events')} 个事件被剧情线更新引用。"
              "可定位仅指关联时间有效，不代表内容正确。跨集剧情线不能直接等同于集内情节。",
              f"{total('emotion_outside')} 个语段的语调在配置的九类之外。见 emotions.csv。"
              "保留原值，未自动改写为中性。"]
    if legacy:
        valid = [r for r in legacy if r["accepted"]]
        lines += ["## 第二季第 001 集旧说话人标签试算",
                  f"旧表 {len(legacy)} 条。只纳入去标点后文字相同、时间交并比 ≥ 0.5、双向唯一且真值非空的 {len(valid)} 条。"
                  f"另有 {len(legacy)-len(valid)} 条未纳入，请查 review_legacy.csv。候选按最大时间重叠给出，仅供复查。"]
        for name, part in [("全部已对齐", valid), ("五名主角", [r for r in valid if r["old_label"] != "路人"]),
                           ("路人", [r for r in valid if r["old_label"] == "路人"])]:
            if part:
                lines.append(f"- {name} {sum(x['correct'] for x in part)} / {len(part)}，一致率 "
                             f"{mean(x['correct'] for x in part):.2%}。")
        lines += ["预测取自现有 audio.json。旧标签的原片版本、注册样本独立性和人工来源有待确认，"
                  "匹配成功的短句可能更简单。不能将子集一致率作为整集声纹准确率。"]
    if manual is not None:
        lines += ["## 导入标注", f"语音和事件指标见 manual.json。已计 {manual['speaker_n']} 条角色标签、"
                  f"{manual['emotion_n']} 条语调标签、{manual['chars']} 个参考字符。"
                  "事件抽检按是否挂接剧情线分层，不据此推算事件召回率。"]
        lines += ["固定事实意图及关键词分类基线见 manual.json。若有可答定位题，location.csv 给出首选事件与人工区间的最大交并比、起点误差及阈值 0.5 命中标志。"]
        if example:
            lines += ["本批题目由助手参考 ASR 和已生成的事件整理，仅用于验证流程，不能用于正式论文结论。"]
    if predictions:
        lines += ["## 检索结果", f"输入 {len(predictions)} 条，"
                  f"其中 {sum(not q['answerable'] for q in questions)} 条不可答，不计入检索指标。"
                  f"编码器为 {model or '无，仅 BM25'}。"]
        if temporal:
            lines += ["对原来未结束的 21 个不同事件各取一条已播台词，由助手改述为问题。"
                      "同一问题分别在原检查点问“刚才”和在集末问“之前”。近时要求命中准确动作，集末按父事件评分。"
                      "两组可见范围和匹配粒度不同，只在组内比较策略；这不是独立人工评测。"]
        elif causal:
            lines += ["由助手根据本地事件编写，每集 6 题，集末提问。每题指定 2 或 3 个必要事件，"
                      "All@K 只衡量指定证据是否全部入选，不评价回答的逻辑、顺序或正确性。"
                      "同源弱标注，未做独立人工核验。"]
        elif manual is None:
            lines += ["抽取单集内归一化后唯一、长度至少 8 字且只关联一个事件的台词。"
                      "取台词结束后的首个 120 秒整点与集末的较早值作为提问时刻。"
                      "用既有动作关联自动确定目标事件，同源、单目标且偏重近期对白，"
                      "只反映从台词找回事件的能力，不能证明自然问答、因果推理或防剧透效果。"]
        if summary:
            base = [r for r in details if r["method"] == "R0"]
            lines += ["### 所有可答样本", table([s for s in summary if s["scope"] == "全部"]),
                      f"\n{len(base)} 条中，有 {sum(not r['reachable'] for r in base)} 条在提问时没有完整可用的目标证据，"
                      "仍保留在上表分母。按音频、画面和动作的最晚结束时间过滤。A0、D4、P1、H 系列可检索未结束事件中的已播动作。"
                      "台词探针和改述题若命中进行中事件，还需命中对应语段 ID。已完成事件沿用父事件口径。"]
            if manual is None:
                lines += [f"本批覆盖 {len({k for q in questions for group in q['gold'] for k in group})} 个不同的目标事件。按问题等权汇总，同一事件可出现多次。"]
            if any(r["reachable"] for r in base):
                lines += ["### 仅目标证据已可见", table([s for s in summary if s["scope"] == "证据可见"])]
            if any(not r["reachable"] for r in base):
                lines += ["### 目标事件未结束或缺证", table([s for s in summary if s["scope"] == "证据不全"])]
            lines += ["\nRecall@K 计算必要证据覆盖比例，等价组取最大值。All@K 要求组内证据齐全。"
                      "单一目标时两者相同。MRR@20 取前 20 项中首个相关事件的倒数排名，未命中记 0。",
                      "P0、P1、H1、H2、HG、H3 为深度 5 的前缀回放，CSV 中 MRR@20 实际截断为 5，其余深度 20。R0–R4 为历史组，保留零分票。"
                      "仅关键词模式下 R0 直接去零分。新旧均使用本地编码器，不代表云端模型绝对表现。"
                      "R4 在 R3 前三项的同一条 Arc 上查找最近前序事件，每个前序事件最多加 1/61。"
                      "关联取自整集离线建库，不能据此证明全链路没有未来语义泄漏。"]
            if model:
                zeros = sum(p["lexical_zeros"] for p in predictions)
                unsafe = sum(any(k not in episodes[p["video_id"]].visible(p["time_s"])
                                 for k in p["old_full_top5"][:3]) for p in predictions)
                lines += ["### 排序诊断", f"旧 BM25 有 {zeros} 个零分位置（按题重复计数）。"
                          "R3 → D2 只去零分，D2 → D3 换时间策略，D3 → D4 加入动作。A0 → D4 检验时间策略对新版的净影响。",
                          f"额外复刻旧线上全片检索，{unsafe}/{len(predictions)} 次在前三项带入至少一个未结束事件。"
                          "新版结果均通过时间边界检查。这里只检查检索候选，不能代表模型最终是否剧透。"]
                for a, b in [("R3","D2"),("D2","D3"),("D3","D4"),("A0","D4"),("R3","D4"),("P0","P1"),
                             ("P1","H1"),("H1","H2"),("H2","HG"),("HG","H3"),("H2","H3"),("P1","H3"),("D4","H20")]:
                    scores = {m: {r["qid"]: r["Recall@3"] for r in details if r["method"] == m} for m in [a,b]}
                    delta = [scores[b][i] - s for i, s in scores[a].items()]
                    lines.append(f"- {a} → {b}，Recall@3 提高 {sum(x>0 for x in delta)} 题，"
                                 f"持平 {delta.count(0)} 题，下降 {sum(x<0 for x in delta)} 题。")
        if temporal or causal:
            from .focus import focus_report
            lines.extend(focus_report(folder, episodes, questions, predictions, details, causal))
        ms = [p["ranking_ms"] for p in predictions]
        lines += ["## 运行开销",
                  f"单题全部所选策略合计排序 P50 {np.percentile(ms,50):.2f} ms，P95 {np.percentile(ms,95):.2f} ms。"
                  "含首次构造可见视图及历史动作索引，未计编码、网络、回答生成与播放器渲染。不能作为系统响应时间。"
                  "structure.csv 的成本和时长字段来自既有文件的 P3–P5 统计，不能视为本轮成本或整个建库成本。"]
    lines += ["## 复查入口", "retrieval.csv 按剧集和题型拆分，details.csv 列出逐题目标、前五项与分数。"
              "完整排序见 predictions.json。对于尚未标注的指标，不报告准确率。"]
    (folder / "报告.md").write_text("\n\n".join(lines).replace("|\n\n|","|\n|") + "\n", encoding="utf8")
