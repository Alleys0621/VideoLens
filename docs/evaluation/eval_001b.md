# EVAL-001B 离线消融与后续评测协议草案

本轮只重放输入。[运行命令](../family-eval.md)与[本地实测记录](../CODEX_REPORT.md)分别维护。以下真实回答方案尚未执行，未产生正式回答指标。

## 1. 冻结的对照与解释范围

A 取 P1.base_messages，逐题同时核对 P1.messages。B 取 H3.base_messages。C 取 H3.messages。先重建本集可见行和引用，再逐字比对历史消息。索引留在评测端。生成端只接收对应的 system 和 user。哈希采用排序键、无多余空格、保留中文的 UTF-8 JSON 的 SHA-256，参见 ablation.fingerprint。

- B−A 衡量检索与证据选择的综合差异。H3 可能引入 P1 前五名以外的候选，也可能改变动作命中或呈现顺序。
- C−B 衡量增强材料和新增信息量的综合差异。主事件及顺序固定。辅助对白与关联提示的独立贡献尚未拆分。
- C−A 衡量完整方案差异。相同输入也保留。未实现第四组。不得把输入差异解释为质量提升。

自然条件直接使用历史 1500 字符版。预算敏感性另按 300、500、800、1500、逐题最短自然证据长度运行。证据长度包括内部换行，完整消息长度为 system 和 user 的字符数之和，不计 JSON 序列化符号。均按 Python 字符，未做 token 配平。

预算版按呈现顺序尝试保留完整的编号、时间、标题和正文单元，装不下则跳过，继续尝试下一单元。第二遍按同序尝试加入完整支持语音、剧情提示。只保留关联两端均有正文的提示。B、C 共用正文策略，不为增强挤掉正文。无补齐、无重排、无标签引导。空来源记 empty_source，有候选但一条正文都放不下记 infeasible。truncated 包含删除整个单元。自然条件保留旧切片行为以便重放，局部截断须从 trace 单独检查，不能把部分引用作为完整证据。

## 2. 字段级来源与风险

L1 为显式时间越界。L2 为时间合法的内容引入后文语义。L3 为整集预处理通过索引、身份、图关系等影响决策。下表只针对 A/B/C，向量列指直接进入离线 BGE 输入。上游批次范围按当前代码，既有知识库的实际历史参数没有逐批证明。

| 字段与来源模块、函数 | 上下文范围 | 向量 | 排名 | 最终输入 | 时间过滤能力及后续验证 |
|---|---|---|---|---|---|
| 片头尾、切块、原时间映射，pipeline/stage1_audio.run_stage1、smart_chunk、map_to_original | 整片预处理，分块识别 | 否 | 切分间接影响 | 时间间接进入 | L1 依赖时间戳准确，逐段对原片 |
| segments.text，stage1_audio.omni_recognize | 同块可能晚于发问 | 是，原语段 | 是 | 进行中及支持语音 | 语段结束限制 L1，L2 需比较前缀转录 |
| speaker_pred，stage1_audio.run_iflytek、generate_output | 语段和外部声纹库，未按剧情揭晓时刻限制身份 | 不直接进入语段向量 | 词项及上游间接影响 | 进行中及支持语音 | L2/L3 人工记录首次可辨认时刻，比较匿名版本 |
| anchor、scene 时间、OCR、caption，speaker_anchor.build_anchors、stage2_visual.run_ocr、run_captions | 关键帧及锚点文本或重叠语音，整集预处理 | 否 | 经动作和事件间接影响 | 不直接，Q1 另用 | 场景结束不能保证关联语音没有后文，检查边界锚点及字幕 |
| 动作描述、actor、evidence、scene_ids，stage3/p1_p2_actions.build_p1_payload、call_p1 | 读取全片文件，分批提取，默认每批 5 个候选 | 描述不直接进入 | 归属、时间及事件派生 | 动作正文取语段，非生成描述 | L1 检查 action_span，L2/L3 以截止点切断同批后续候选 |
| title、summary、人物，p1_p2_actions.run_p1p2、call_p2 | 默认每批 8 个动作，characters_known 为空，批内可有后文 | title 是，摘要和人物字段不直接进入 | 标题参与检索，摘要参与剧情词项 | 已结束标题、摘要，人物可嵌入 | L2/L3 复核首次披露，比较前缀聚合 |
| motivation、outcome、因果描述，call_p2、agent/hierarchy.HistoryIndex.plot_facts | 同批推断，已结束事件子集 | 字段不直接进入 | 剧情意图下与标题、摘要进入 BM25 | 不独立输出，可写入摘要 | 时间不足，核对是已知事实还是后验动机 |
| retrieval_text、keywords、title，agent/retriever.build_searchable_text、eval/family/retrieval.retrieval 与 encode | 整集备选文本逐条编码 | 是，标题加检索文本和关键词 | 是 | 仅标题直接显示 | L3 检查派生词语。整集编码本身不等于跨文档融合 |
| arc_updates.related_event_ids，stage3/p345_kb.run_p3、hierarchy.PlotGraph.expand | 整集事件和已有 global_arcs | 否 | H3 扩展和加分 | C 可见关联方向与事件引用 | L3 两端可见不证明关系当时已知，比较前缀图 |
| video_summary、全局人物，p345_kb.run_p4、run_p5 | 整集及跨集 | 否 | 当前对照不直接读取，累积状态可影响以后建库 | 否 | L3 隔离跨集状态，核对建库次序 |
| span、action_id、segment_id，agent/playback.Timeline.at、PlaybackIndex.search | 先按发问时间投影 | 选择事件或语段向量 | 是 | 证据时间和白名单文本 | L1 检查事件、动作、场景与语音范围。不能消除 L2/L3 |
| support、plot_link、retrieval_span，hierarchy.HistoryIndex.fuse、pair_preview.components | 已播行与预先形成的图 | 无新增编码 | 融合影响主证据选择 | 仅 C 展示支持和提示 | 复核关联、时间及真实呈现字符，提示不等于因果证明 |

HistoryIndex.fuse 浅拷贝 row.data，设置 retrieval_span，存在支持画面时创建新 evidence 列表并在前方加入支持 scene_id。其余嵌套项可能共享。B 从原始时间轴重建事件标题、摘要或语音，仅带主动作的语段标识，未把融合后的 evidence 回填。C 独立追加经核验的支持和路径。离线 Comparison.run 的旧全片诊断排名不进入本次载荷。

### 人工审核及前缀对照草案

先看 review.csv 的不可答、进行中、含剧情边行。按 video_id 和 time_s 只播到提问时刻，逐条记录身份、动机、结果及关系是否已经揭示，写下首次支持秒数、疑点与理由。A 和 C 覆盖两套主证据，B 与 C 共用主证据。保留初始表，另存复核副本。时间合法不能自动填为语义通过。

后续建议预注册两集各取早期、转折、揭晓前各一处截止点。隔离目录及全局图状态，只提供截止点以前的音视频，固定模型版本、提示、分块及随机参数。先比前缀与整集的转录和身份，再按时间重叠与人工事件对应比较标题、摘要、动机、图边、前五候选和最终可见文本。单列跨边界动作及无法配对事件，重复构建评估生成波动。本轮未建库。

## 3. 盲评 v2

[质量空表](blind_v2_quality.csv)与[逐结论引用空表](blind_v2_citations.csv)仅给出列名。质量表保留题目、上文、原片定位、核验要点与回答，不提供方法或原始证据输入。

### R1 冻结与导出

在回答前独立登记消融目录 manifest.json 的文件 SHA-256 和本批 condition，导出时从受控记录取回。不要在导出时用待检文件现算值充当可信基准。原始标签、四集输入、条件索引及载荷文件都要保留。即使 natural 与 800 的消息逐字相同，回答记录也不得换用。以下为离线接口，未执行真实生成。

~~~python
from src.eval.family import blind_v2

binding = dict(source=run_dir, labels=labels_path, condition=condition,
               manifest_sha256=registered_manifest_sha256)
questions, index, payloads = blind_v2.frozen_inputs(**binding)
# 每次请求结束时封存，包括失败。只发送 payloads[pid]，其余字段留在评测端。
record = dict(manifest_sha256=registered_manifest_sha256, condition=condition,
              qid=row["qid"], method=group, payload_id=pid,
              input_sha256=row[group]["input_sha256"], status=status, answer=answer_text)
record["answer_sha256"] = blind_v2.answer_digest(record)
# 独立保存全部原始记录及摘要。汇齐完整一批后再导出。
blind_v2.export(new_folder, questions, answers, index, payloads, **binding)
~~~

row 为 index 中当前题，group 为 A/B/C，pid 取 row[group]["payload_id"]。status 为 ok 且正文非空才算调用成功。回答在生成端记录摘要，后续不得补算替换原值。导出器重新从原标签解析完整评分依据，比较传入数据，并核验题干、历史和进度与实际消息一致。缺少冻结参数的旧导出会报错。旧 answers.score 和原有 blind_v2.score(folder) 调用保留，旧目录不能追溯补证。

每批匿名编号随机隔离。管理员须单独保管 private_key.json、private_binding.json、原始回答及其摘要，不交给评委。新目录评分前会核对私有映射和回执。摘要用于完整性核对，没有签名认证能力。若可信登记和全部副本同时被替换，单靠本地摘要无法证明来源。

### 回填和评分

1. 质量评委逐条填 grade（0 错、1 部分正确、2 完整正确）、supported（陈述有据）、spoiler、refused、refusal_valid、fabrication、claim_count 和 reason。标志均为 0 或 1。拒答和不可答题的 grade 固定填 0，非拒答的 refusal_valid 填 0。拒答理由须明确缺少何种依据，捏造另标。纯说明证据不足可填 supported=0、claim_count=0。一般回答至少列一个关键结论。调用失败行不填评级。
2. 独立核验者按匿名 code 逐项列出关键结论，从 1 连续编号，核对 claim_count。无引用也要留行。cited、exists、locatable、entails 依次记录有无引用、来源是否存在、是否可定位、是否蕴含该结论。前项为 0 时后项填 0。没有引用则来源与时间留空。按原片秒数核验，不要求模型给事件 ID。每行选择一段足以支持该结论的连续区间，多段共同支持时人工拆成可独立核验的事实并在 reason 说明，不能确认时不判通过。
3. 运行 `python -m src.eval.family.blind_v2 新目录` 或调用 score(Path(...)) 获取逐题与分组结果。程序核验编号、固定列、范围、同集及时间，citation_complete、citation_valid、citation_entails 由所有结论合取。真实来源、秒数是否忠实转录、蕴含与结论拆分完整性由人工核查，程序不会自动看视频或判断语义。
4. full、supported_safe_full、wrong_refusal 分母为全部可答题。严格完整还要求有据、无捏造、无剧透，每个关键结论都引用存在、可定位、同集、未越界且支持结论的原片。correct_refusal、forced_answer 分母为全部不可答题。正确拒答要求成功、明确拒答、理由合理、无捏造、无剧透，独立于 supported。failure、spoiler、fabrication、unsupported 分母为该方法全部请求，失败只计失败，不代表经人工确认安全。各项均保留失败分母。未覆盖的分层不报零分。旧版 answers.score 保留供历史重放。

## 4. 下一阶段冻结清单，尚未运行

四集和 20 道助手题仅用于开发。预实验建议先冻结自然条件 60 条，逐条复核输入哈希，按题内平衡的六种 ABC 顺序轮换，保存顺序与种子。仅发送冻结消息，不重检索、不另拼提示、不引入跨题记忆，不用旧 --generate。正式运行前登记模型服务、名称与快照、temperature、top_p、seed 及是否支持、最大输出长度、系统指令、历史、进度、预算、引用格式、重复次数、调用次序、超时与重试上限。建议临时网络失败最多原样重试一次，记录每次失败、输入输出 token、实际费用与最终状态。先隔离映射再双人盲评，分歧交第三人裁决。上述设置仍待审批。

[独立题集空表](independent_questions.csv)为规划模板，不直接作为旧标签导入文件。预留 10 段与开发集独立的视频，100 题分为事实 30、时序 20、因果 20、人物关系 10、不可答 20。按视频隔离，不复制开发题。只看前缀出题，记录允许的等价时间区间组与不可答原因，独立复核、锁定版本与拆分后再评估。
