# VideoLens 开发执行报告

按任务倒序维护。每条记录保留当时的代码基线、验证范围和未完成项。协作规则见 [AGENTS.md](../AGENTS.md)。本地工作区的变更只有推送到对应分支后才可由 GitHub 读取。

## 2026-12-30 · EVAL-002B / EVAL-002C 真实回答预实验与归因

**状态**　master，起点 `cd233d767f646bff9adca66e85dfe488b9cafe53`。开始时暂存区空，已有本机服务启动记录、陪看用量显示及配套测试修改，保留在工作区，分块隔离。本次授权仅同步实验分析、测试和脱敏报告。[分组数据、20 题对照、13 类原因和后续方案](evaluation/eval_002b.md)。

1. **需求**　使用 20 道开发题的 60 条冻结 natural 输入，验证真实生成、双表盲评绑定，做探索性统计和案例分析。授权费用上限 1 元，程序仍为 0.50 元。无裁判模型调用、正式人工成绩或在线行为修改。
2. **技术方案**　复用 cd233d7 的 pilot 和 blind_v2，不修改快照、参数、提示、调度、输入或历史记录。真实模型为 qwen3.7-plus-2026-05-26，seed 20261230。分析器只读清单、检查点、回答及盲评回执，分开统计全请求和正常结束子集。来源与目录详见专题文档。
3. **文件**　新增 `src/eval/family/pilot_analysis.py` 用于离线验证与逐题导出，`tests/test_pilot_analysis.py` 覆盖引用范围、配对及失败分母，`docs/evaluation/eval_002b.md` 保存脱敏结果。修改本报告，未删除文件。原始载荷、回答、匿名映射和逐题全文均未纳入 Git。
4. **逻辑**　不改变线上业务。按冻结 payload_id 联结，复核逐题输入哈希、每条尝试、回答摘要和盲评映射，检查两份空白评分表。仅用于诊断的词面探针在回答生成之外执行。缺乏独立标准答案文本时保留原始必答点与禁透说明。
5. **实际命令**　项目根目录 PowerShell。下列两条真实命令已执行完毕，不应重发。续跑命令总共执行三次，起点分别是已完成 3、47、48 条。另用虚拟环境 Python 标准输入复核检查点、响应 ID、子集摘要、排名与逐题证据。

~~~powershell
.venv\Scripts\python.exe -m src.eval.family.pilot --real --seed 20261230
.venv\Scripts\python.exe -m src.eval.family.pilot --real --seed 20261230 --resume experiments/family/runs/EVAL-002A_real_ad0f6b121ecf83a1 --confirm-remaining
.venv\Scripts\python.exe -m src.eval.family.pilot_analysis
.venv\Scripts\python.exe -m pytest -q tests/test_pilot_analysis.py --tb=short
.venv\Scripts\python.exe -m pytest -q tests --tb=short
git diff --check
git status --short --branch
~~~

6. **结果**　首题 3/3 成功、0.004064 元。全批 60 次请求、60 个唯一响应，52 正常、8 长度截断，无重试或未知费用。输入 24020、输出 11306 token，按记录估价 0.138488 元。A、B、C 成功 17/20、18/20、17/20。R1 导出 60 个匿名映射，质量与逐结论表未回填。最终检查点内部摘要 `7d2527adfb593263df38fc843c1fee6f99c4e2753700654e8567d7a640642629`。本地 `experiments/family/runs/20261230_230154_842112_analysis/cases.csv` 实核 20 行。专项 3 passed，完整工作区 168 passed（37.06 秒），2 条历史 jieba/pkg_resources 与 pyannote 弃用警告，无失败或跳过。全量包含本机未提交的用量模块测试。Git 差异检查通过，仅换行提示。
7. **问题与处理**　首季 Q06 连续截断触发两次保护暂停。核实仅因 320 token 上限，前缀未改变，继续未发送部分。截断保留失败及原文。S1 Q04 由新增 e017 补回喝水指令，A 截断。S2 Q01 的 C 确实引用 a0017 回答一个钟头，A/B 缺证。S2 Q07 C 在有线索时先拒答后截断。S2 Q08 三组均缺命名解释。未按回答好坏补跑。
8. **未解决**　仅 15/20 题三组均正常。A/B 相同输入的 6 个双成功对中 5 对回答文本不同。引用时间通过进度检查不能证明语义支持或无剧透。标注冲突、上下文指代、真实账单和正式质量仍待核验。
9. **影响范围**　只新增离线分析。GitHub 可核对脚本与脱敏观察，完整复核依赖本机原始材料。盲评员不得接触分组分析和私有映射。
10. **建议**　先独立人工盲评与原片裁决，再另建版本隔离截断、采样波动和输入长度效应。优先对照细粒度动作与多事件链补全。当前批次封存，等待审查。

## 2026-12-30 · EVAL-002A-R1 回答预实验暂停保护与分段确认

master 起始 HEAD `4851b5889b3e46887cfd3cb944bc6af208451afe`，与审查基线相同。开始时无暂存或工作区变动。已在本地实现、离线验证，未提交或推送。上一条 EVAL-002A 的提交随后已同步到该基线。本条取代旧版真实执行与续跑说明。

**1. 目标**　阻断服务异常时的批量失败，保留自然条件 20 题、60 条载荷和 R1 盲评绑定，支持首题审核后继续。真实调用 0 次，未产生模型费用，未填写正式指标。

**2. 方案和原因**　沿用原 manifest、顺序和同一检查点的结构，版本升为 EVAL-002A-R1，固定限制和源码摘要。按已持久化尝试累计请求与费用，按连续终态重建失败计数，防止重启清零。首次执行限制 3 条载荷，继续须同时指定已有目录和确认开关。执行前打印模式、地址、模型、解码参数、种子、阶段范围、累计用量及限制，无凭据。

**3. 文件变化**　修改 `src/eval/family/pilot.py` 的暂停、预算、阶段和 CLI，修改 `tests/test_pilot.py` 增加模拟故障与续跑断言，更新 `docs/CODEX_REPORT.md`。无新增或删除仓库文件。

**4. 处理规则**

- 真实路径任一 HTTP 错误（429 有一次重试机会）、模型不符、超时或送达不明立即封存该条并暂停。429 等待两秒最多重试一次，重试也占额度。pending 恢复按 unknown_delivery 保留，禁止自动重发。连续两条失败即停，涵盖空回答、截断等非正常结束，成功重置计数。已记录的终态永远跳过，失败保留在最终分母。故障暂停后先核服务、检查点和账单，再手动续跑。
- 自定整批上限 66 次尝试（60 加 6 次重试余量），估算预算 0.50 元。按本批最大原始文本 2099 UTF-8 字节，留出封装余量，以 4096 输入、320 输出 token 预留每次 0.010752 元。已知项按 usage 计，未知项按预留占用并单列，成功但无可计费用量或单次超预留也暂停。每次发送前检查累计占用加本次预留。额度不足拒发，续跑无法重置。预留是本地估算，无法保证服务商账单硬上限。
- 首题完成前遇故障，核查后使用下方第二条命令去掉 `--confirm-remaining` 恢复至前三条终态。首题完成后普通续跑不会进入第四条。三条指载荷数，发生 429 时请求次数可能更多。即使首题含失败也须人工决定是否接受缺失再继续。检查点、失败记录、原始输入均保留。

**5. 实际验证命令**　项目根目录 PowerShell，使用现有虚拟环境。

~~~powershell
.venv\Scripts\python.exe -m pytest -q tests/test_pilot.py --tb=short
.venv\Scripts\python.exe -m pytest -q tests --tb=short
git diff --check
git status --short --branch
~~~

另用虚拟环境 Python 标准输入执行修复前 503 注入、SDK 签名核查及修复后 CLI 冒烟。临时目录替换 WORK，保留 BINDING 指向原 natural，替换 connect_model 和 request，不连接模型服务。

**6. 验证结果**　专项 20 passed（21.15 秒），全量 163 passed（55.92 秒），无失败、跳过。Git 检查通过，仅有 LF/CRLF 提示。两条历史警告涉及 jieba 导入 pkg_resources 和 pyannote 的命名空间弃用。

| 模拟场景 | 实际观察 |
|---|---|
| 持续 503 | 修改前 60 次、60 失败、60 条无报价。修改后 1 次即停，另测 500 同样暂停 |
| 连续空回复、非正常结束 | 各 2 次即停 |
| 持续 429、单次 429 后恢复 | 前者 2 次后暂停，后者首题共 4 次尝试，未知费用有占用 |
| 超时 | 1 次后 unknown_delivery，恢复未重发原条 |
| 费用、请求数 | 收紧阈值后，已知费用、未知费用预留、429 重试均能阻止下一次发送。提前确认被拒绝 |
| 冻结数据 CLI | 第一季第01集 Q01，A/B/C 顺序，先 3 后 57。再续跑总数仍 60，首三条记录逐项相同，60 个盲评映射 |
| 失败分母 | 六类故障恢复后各导出 60 行，保留对应 1 或 2 条失败。原模拟评分回填测试仍覆盖每组 18 可答和 2 不可答 |

**7. 问题及处理**　原代码只枚举部分 4xx 和模型异常，503 会越过暂停判断。改为仅允许正常、空和非正常结束三类进入连续失败判断，其他终态一律暂停。原已知费用小计在全缺失时为零，增加未知项预留与发送前检查。

**8. 配置及未验证事项**　项目默认 qwen3.7-plus，本机端点与 `https://dashscope.aliyuncs.com/compatible-mode/v1` 匹配。复用 QwenTextClient 的底层客户端，超时 60 秒，SDK 自动重试为 0。固定 qwen3.7-plus-2026-05-26，temperature=0.1、top_p=0.8、max_tokens=320、seed=20261230、stream=false，extra_body 关闭思考和搜索。OpenAI 2.31.0 的 create 签名包含所用参数，服务端对扩展字段、快照权限、响应模型名、seed 效果和真实账单仍待验证。参见[兼容接口](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions)及[快照北京价格](https://help.aliyun.com/zh/model-studio/qwen3-7-plus)，输入不超过 256k 时按每百万输入 2 元、输出 8 元估算，未抵扣缓存优惠。

**9. 影响范围**　仅离线 pilot。既有 v1 清单无法直接续跑新版，旧产物未动。未改变检索、知识库、标签、冻结输入或评分规则。实际真实目录未创建。防重限于保留原运行目录的同一环境。

**10. 下一轮命令，尚未真实执行**　审查通过并取得真实调用授权后，首次仅运行下列第一条。核对 checkpoint.json 的前三条回答、回传模型、结束原因、费用和用量，确认后才运行第二条。不要重建或移动目录。

~~~powershell
.venv\Scripts\python.exe -m src.eval.family.pilot --real --seed 20261230
.venv\Scripts\python.exe -m src.eval.family.pilot --real --seed 20261230 --resume experiments/family/runs/EVAL-002A_real_ad0f6b121ecf83a1 --confirm-remaining
~~~

## 2026-12-30 · EVAL-002A 游离动作审计与冻结回答预实验

**状态**　master，起始 HEAD `585f0f13523c806afddc9b338623561e5cb3398a`，与审查基线一致，起始暂存区和工作区均干净。本地开发、审计及离线验证完成，等待审查。已获本地提交授权，未推送。未请求真实回答服务，未下载模型、重建知识库、调权或回写历史实验与标签。

### 1. 需求和目标

独立统计四集未被事件引用的动作，定位缺失环节与检索影响。基于 EVAL-001B natural 冻结输入，验证 20 题 × A/B/C 三组的执行、异常恢复、匿名导出与评分链路。仅使用开发材料，不给出 M10/M11/M13 成绩。

### 2. 技术方案及原因

- 对每集独立构建动作到事件的反向引用表，检查无效、重复、遗漏、可见时间、相邻事件与语音窗口。以中间结果、日志及合成 P2 漏项复现区分直接证据与推测。详见[逐条审计和三种处理方案](evaluation/eval_002a.md)。
- 保留 R1 的 frozen_inputs、answer_digest、export 和 score。固定源目录 `experiments/family/runs/20261230_034117_893104_ablation/` 的 manifest SHA-256 为 `ad0f6b121ecf83a18ddf043efeead58a62f8b5b2c7fbd25a75c660a39cfaf8cc`，核对原始标签、数据版本、四集输入、natural.index 与 natural.payloads。调用前检查逐条摘要、唯一载荷和统一系统指令，盲评导出再次核对原始评分依据。
- 项目文本客户端 QwenTextClient.generate 仅返回文本。复用其底层 OpenAI 兼容客户端以取得 usage、响应版本和结束原因，关闭 SDK 自动重试。只传入冻结的 system、user 原文。无检索、重排、提示词重写、画像、长期记忆、跨题状态、工具或搜索。R1 导出时重构文本只用于一致性断言。

### 3. 文件变化

- 新增 [orphan_audit.py](../src/eval/family/orphan_audit.py) 进行只读归属核验，新增 [pilot.py](../src/eval/family/pilot.py) 提供独立命令、调度、执行、恢复与盲评导出。
- 新增 [test_orphan_audit.py](../tests/test_orphan_audit.py) 复现聚合遗漏，新增 [test_pilot.py](../tests/test_pilot.py) 覆盖冻结输入、平衡调度、互斥、重试、恢复和响应记录。
- 新增 [eval_002a.md](evaluation/eval_002a.md) 保存 23 条脱敏清单、Q06 与方案比较。修改 `docs/CODEX_REPORT.md` 追加本条。无删除。原始运行产物仅保留在本机忽略目录。

### 4. 核心逻辑

- 默认 dry-run。独立随机源按 seed 洗牌题序，每题连续执行三个独立请求，按六种排列分块轮换。20 题下各排列出现 3 或 4 次，各组在每个位置出现 6 或 7 次。相同文本的不同方法仍各保留一行。
- 真实模式要求完整 `--real`，固定单一目录，SQLite 写锁排斥并发。manifest 记录 SDK、执行器与盲评源码摘要、模型、价格、参数和顺序。检查点原子替换，按载荷记录尝试时间、状态、延迟、回传模型、响应 ID、输入输出 token 和估算金额。未知值留空，实际账单需服务方核对。
- 请求前写 pending，限流 429 等待 2 秒后最多再试一次，其他错误不自动重试。超时或待发送状态下中断，恢复记 unknown_delivery，保留失败分母。模型不符、权限错误、参数错误、持续限流或送达不明会暂停真实批次。空返回或未正常结束标失败。续跑对比 manifest 和检查点摘要，跳过已有终态，包括失败项。
- 全批导出 answers.json、summary.json 和 blind/。quality.csv 与 citations.csv 分别用于质量和引用核验，private_key.json、private_binding.json 仅管理员保管。模拟评分只在临时副本回填统一拒答并验证分母，原始盲评表留空。模拟不检验事实回答质量。

### 5. 实际执行的命令

项目根目录 PowerShell，使用已有虚拟环境。故障续跑对同一目录执行两次，复现时把目录换成本次命令输出的新目录。

~~~powershell
.venv\Scripts\python.exe -m src.eval.family.orphan_audit
.venv\Scripts\python.exe -m src.eval.family.pilot --dry-run
.venv\Scripts\python.exe -m src.eval.family.pilot --mock
.venv\Scripts\python.exe -m src.eval.family.pilot --mock --simulate-faults
.venv\Scripts\python.exe -m src.eval.family.pilot --mock --simulate-faults --resume experiments/family/runs/20261230_154716_219743_pilot_mock
.venv\Scripts\python.exe -m pytest -q tests/test_pilot.py tests/test_orphan_audit.py --tb=short
.venv\Scripts\python.exe -m pytest -q tests --tb=short
git diff --check
git status --short --branch
~~~

另用虚拟环境 Python 通过标准输入复核反向引用、Timeline 和 HistoryIndex、原始清单输出摘要、模拟回答摘要与映射行数、审计表 ID/时间/邻居，并逐条查看已有关键帧。没有运行旧版 --generate 或任何真实模型请求。

### 6. 结果和关键输出

- 四集共 238 个事件、1193 条动作，1170 条被引用，23 条游离（1.93%）。按集依次为 10/282、3/296、2/291、8/324。无失效或重复动作引用。按默认八条一批推算，15/151 批涉及遗漏，17/23 在前两位，未见整批缺失。20/23 被预测为路人。三集已有中间产物与最终动作、事件完全一致。S1E01 无中间文件。
- 23 条均无法经当前事件成员路径直接召回。至集末，旧 Q1 平铺窗口保留 23/23 条语音，实际排名未测。S2E001 Q06 的 a0263 位于同批 e029 两个成员之间，619.300–623.411 秒的语音与字幕支持未打折，人物身份待核。其引用在 P2 中间产物已缺失，冻结三组还都缺 e029。单独改善事件召回无法恢复这条原始动作。
- 本机 `experiments/family/runs/` 下的最终验收目录如下。复核历史清单列出的全部输出摘要、执行器源码摘要，两次模拟各 60 条输入摘要、回答摘要与匿名映射数量一致。冻结两段文本合计 33158 字符，不等于计费 token。

| 目录 | 本轮结果 |
|---|---|
| `20261230_154224_827127_orphans` | actions.csv 23 行，summary.json 四集，文档逐行核对通过 |
| `20261230_154712_365830_pilot_dry` | 校验 60 条，未生成回答 |
| `20261230_154713_077903_pilot_mock` | 60 次模拟，60 条成功，A/B/C 各 20 条，每组 18 可答、2 不可答 |
| `20261230_154716_219743_pilot_mock` | 429 后成功、400 失败、第三条 pending 中断。恢复后 61 次模拟尝试，58 成功，B 组送达不明 1，C 组 400 失败 1。三组仍各 20 条。再次恢复未新增尝试 |

本轮真实模型调用 0，实际回答费用 0 元。最终专项 10 passed（4.20 秒），全量 152 passed（12.06 秒），无失败、跳过。2 条警告均由 test_legacy_cut 触发，涉及 jieba 引入 pkg_resources 及 pyannote 的 declare_namespace 弃用，未阻断验证。git diff --check 通过，另核对未跟踪文件空白与新增文档相对链接。

### 7. 问题与解决方式

合成测试确认 P2 接受仅引用首尾的三动作输入结果，缺少输入覆盖校验。本轮只新增检测。首次专项 9 通过、1 失败，测试替身只收关键字参数，和 R1 导出内部的位置参数调用不兼容。修正替身签名后通过。另以本地替身验证模型回传不符、长度截断、超时、持续 429、并发锁、载荷和检查点修改、续跑种子变化及重复执行保护。

### 8. 尚未解决的问题

未保存原始 P2 响应，无法确认模型生成与修复解析各自责任。关键帧不能替代逐句原声核验。真实账号的快照权限、参数接受情况、服务回传版本、用量和账单尚未验证。目录锁无法跨机器或在删除运行目录后防重。请求中断可能已计费，须先查服务端记录。不要移动、清空或复制真实执行目录后重复启动。

### 9. 影响范围

仅新增离线入口及测试，不改变建库、在线陪看、检索权重、Q0–Q3、R1 评分接口和已冻结输入。完整模拟依赖本地四集产物和 R1 源目录。GitHub 仅能在同步后看到代码、测试和脱敏报告，无法仅凭仓库重放本机 60 条真实开发输入。

### 10. 后续建议与真实命令（本轮未执行）

1. 保持历史基线冻结。先审查 a0263 的原声与说话人，再考虑独立版本的建库覆盖约束。真实回答预实验沿用当前输入，避免混入建库修复。
2. 项目配置有 Plus 和 [Flash](https://help.aliyun.com/zh/model-studio/qwen3-7-flash) 文本选项。本轮选用[百炼北京 Qwen3.7-Plus 快照](https://help.aliyun.com/zh/model-studio/qwen3-7-plus) `qwen3.7-plus-2026-05-26`，不做自动替换。OpenAI SDK 2.31.0。按[兼容接口文档](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions)与本地签名，三组统一 temperature=0.1、top_p=0.8、seed=20261230、max_tokens=320、stream=false、enable_thinking=false、enable_search=false，超时 60 秒。种子能固定本地顺序，服务输出仍可能不同。
3. 依据[北京快照计价](https://help.aliyun.com/zh/model-studio/qwen3-7-plus)，单次输入不超过 256k，未计缓存折扣时每百万输入/输出 token 分别 2/8 元。估算为 `(2 × 总输入 + 8 × 总输出) / 1000000` 元。若每条 600 入、150 出，60 条约 0.144 元。若每条 1000 入、320 出，约 0.2736 元。后一情景若每条均发生两次等量计费，约 0.5472 元。这些是假设情景，不能当作账单或硬上限。核对单价、权限、就绪凭据和外发许可后再启动。
4. 以下第一条只用于获得授权后的首次真实执行。第二条仅在核查暂停原因后续跑同一目录，不能用于重试终态失败项。完成后按 R1 双表人工盲评，隔离方法映射并单列失败率。

~~~powershell
.venv\Scripts\python.exe -m src.eval.family.pilot --real --seed 20261230
.venv\Scripts\python.exe -m src.eval.family.pilot --real --seed 20261230 --resume experiments/family/runs/EVAL-002A_real_ad0f6b121ecf83a1
~~~

## 2026-12-30 · EVAL-001B-R1 盲评绑定与自然条件证据复核

**状态**　master，起始 HEAD `ce7ee783c9612fd24ac0adac2793ac6ed61e1134`，与审查基线一致，开始时暂存区、工作区均干净。本轮已在本地实现并离线验证。未调用回答服务、下载模型、调权、建库或改写历史文件。

**2026-12-30 提交复核**　授权后重新 fetch，确认 origin/master 与基线一致。重新执行 `.venv\Scripts\python.exe -m pytest -q tests --tb=short`，142 passed，2 warnings，9.73 秒。提交范围限于下列四个仓库文件，逐题审计材料继续保留在本机。

### 1. 需求和目标

防止题干、历史、可答分母和评分依据脱离冻结材料。独立复核 20 道开发题 natural 条件下的 60 条输入，分别判断事件覆盖、事实可见及文本是否足够，原片确认单列。无正式回答或 M10/M11/M13 成绩。

### 2. 方案与依据

旧版只把外部问题的题号、视频、时间与索引对齐，未核对完整评分依据。R1 以事先独立登记的 manifest 文件摘要为起点，校验历史标签文件、语料版本和输入文件摘要，按条件校验 index 和 payloads，重读原始标签，比较全部题目及评分依据。再核验实际消息与题干、上文、进度。不同预算可有完全相同的文字，因此回答摘要同时涵盖清单、条件、题号、方法、载荷 ID、输入摘要、状态及正文。

### 3. 文件变化

修改 `src/eval/family/blind_v2.py`（冻结校验、回答摘要、匿名批次与私有回执）、`tests/test_blind_v2.py`（合成冻结目录、闭环与拒绝用例）、[评测协议](evaluation/eval_001b.md)（接口和信任边界）、`docs/CODEX_REPORT.md`。仓库无新增、删除文件。本地新增 `experiments/family/runs/20261230_103524_912946_binding_audit/`，其中 audit.json 为汇总，natural_review.csv 为 60 条明细，case_notes.csv 为 20 题文本复核，已忽略且不上传。

### 4. 核心逻辑和兼容性

export 仍接受原五个位置参数，另需 source、labels、condition 和 manifest_sha256，未提供可信来源时拒绝导出。answer_digest 在异常或正常响应取得时记录，导出时复核。校验在写入目录前完成。新增匿名批次前缀和 private_binding.json，评分时核对映射，包含每题依据、回答摘要及可答性。旧 answers.score 与 blind_v2.score(folder) 保留，旧盲评目录无 R1 绑定保证。

### 5. 实际命令

在项目根目录 PowerShell 执行以下命令。另用虚拟环境 Python 标准输入在修改前分别替换五个字段，在修改后执行 frozen_inputs、ablation.verify、逐条排名及支持语音比对、临时目录全批模拟失败导出与本地明细生成。

~~~powershell
.venv\Scripts\python.exe -m pytest -q tests/test_blind_v2.py --tb=short
.venv\Scripts\python.exe -m pytest -q tests --tb=short
.venv\Scripts\python.exe -m scripts.family_eval check --labels docs/experiments/assistant_demo.json
git diff --check
git status --short --branch
~~~

### 6. 结果与复核证据

- 修复前，合成一题的三组输入不动，分别替换 question、history、answerable、points、forbidden，五次均成功导出三行。仅将 answerable 改为假，就使可答记录数从 3 降至 0。
- 修复后专项最终 56 passed，1.45s。全量 142 passed，2 warnings，10.94s，无失败、跳过。警告为 jieba 导入 pkg_resources 及 pyannote 的 declare_namespace 弃用。标签检查问答 20、语音 0、事件 0。覆盖五字段、证据组与区间、清单与原始文件变化、同载荷不同预算、方法串换、错题、重复、缺失、正文和状态变化、私有映射和回执、旧评分兼容。Git 差异检查通过，仅换行提示。
- 本地源为 `experiments/family/runs/20261230_034117_893104_ablation/`，本次登记 manifest SHA-256 为 `ad0f6b121ecf83a18ddf043efeead58a62f8b5b2c7fbd25a75c660a39cfaf8cc`。核对清单所列 17 份输出及上游 5 份运行文件，原始标签 `docs/experiments/assistant_demo.json`，数据版本 a659f88a9e752604。natural 全部 60 条与历史预览及输入哈希一致，未截断。C 的 42 条支持动作均核对事件归属、语段 ID、时间与实际语音文本。用 60 条合成失败占位做临时导出，得到 60 个匿名映射，未评分。此项只验证流程。
- All@3 从原预测 ranks 取前三，与 natural 已呈现的主事件集合交叉核验。对可答题逐题计算 `any(set(group) <= set(top3) for group in gold)`。等价组之间取或，组内须全部包含。两季 Q10 保留并排除在分母外。A/P1 为 14/18（77.78%），B/C 共用 H3 为 15/18（83.33%），净增一题即第一季 Q04。不是回答准确率，也没有将 B、C 合并成 36 题。

| 开发题 | 事件层 | 实际输入可见的关键事实 | 依据充分性初判，均待原片人工核验 |
|---|---|---|---|
| 一季 Q04，560 秒 | A 缺 e017，B/C 命中 | A 只交代等饭。B/C 摘要明确要求喝水。C 的 a0172 是刘星事后抱怨。原令在 a0170（500.288–502.876），未直接呈现 | B/C 补回喝水这一核心建议，未明示一杯，不能据此认定逐字完整 |
| 二季 Q01，62 秒 | 三组均命中 e001 | A/B 无具体时长。C 的 e001.support 为 a0017，语段 4b85f0e3，28.886–32.806 秒，含“一个钟头”。a0020 对应 178a413a，34.646–38.086 秒，讲接东西和食物。两段各 27 字，只有前者原文在本题 C 中 | 仅 C 有一小时的直接依据。e003 的进行中 a0029 是另一条主证据，不能与历史支持动作混淆 |
| 一季 Q06，803 秒 | 三组均含 e031、e032 | a0287（754.436–761.283，1db08d32）声纹预测刘梅，分数 0.81，动作和摘要同归刘梅，画面描述只称女性。a0289、a0291 标为夏雪。C 增加关系提示，无纠正说话人的语音 | 第二、三条有依据。第一条与题签将个性权归于小雪的要求冲突，派生字段不算独立佐证，不判定原片是谁说的 |
| 二季 Q05，358 秒 | 全部缺 e005、e013 | A 的蛋糕及家务材料无关。H3 的 e016 只提讨压岁钱，无 CC 资金紧张及比价省钱的因果联系。原 a0117 在 263.594–271.498 秒说明货比三家 | 无完整等价证据 |
| 二季 Q06，701 秒 | 全部命中 e013，缺 e008、e029 | e013 支持查看行情省钱，e005 仅表早期筹资压力。C 三条关系提示未补预算和购物结果。a0263（619.300–623.411，1cc195c1）提及不打折，在动作库中却没有父事件。e029 的 a0265 说明仍有资金缺口 | 只能部分回答。即使召回 e029 也不保证看到不打折，须将建库遗漏与事件召回分开 |
| 二季 Q08，1312 秒 | 全部命中 e059、缺 e060 | e059 说明助听器和耳朵，C 的 a0534 只说发红包，A 的 e010 和 H3 的 e058 不解释命名。e060 于 1309.471 秒已结束，a0546、a0548、a0549 含 C 像耳朵、两耳与两个 C 的联系 | 礼物有据，命名链缺失，未见等价解释。不能把常识联想算作可见证据 |
| 一季 Q10，113 秒 | 不可答，三组仅 e000 | 讨论接小雪同住，C 补同住提议。未展示聚餐独立条款，无剧情提示 | 未见具体要求提前披露，现有材料不足作答 |
| 二季 Q10，180 秒 | 不可答，A 取 008/005/001，B/C 取 005/008/006 | 可见 CC、筹钱与压岁钱预算、菜单等，未见助听器或命名解释。全片图中 e005/e008 与 e059/e060 同线，但两季 Q10 的 plot 权重均为 0，已存 paths 为空 | 未发现据此唯一确定礼物的证据。不能把离线同线直接认定为本题泄漏，也不能据此排除上游语义影响 |

### 7. 发现的问题与处理

分母可变的根因是信任外部题目。现用冻结原标签重建并核对，已复验阻断。开发题另发现同一事件摘要丢事实、声纹归属冲突和游离动作。只记录，不改原有标注、历史预测或知识库。

### 8. 未解决问题

上述充分性为模型实际待输入文本层面的初判。未做人工听看、原片裁决、真实回答或正式评分。摘要不能替代可信存档或签名，若原始清单登记和所有摘要同时被替换，程序不能证明来源。历史无绑定结果不自动升级。

### 9. 模块影响

后续离线生成端需要在取得响应时保存来源和摘要。新盲评导出要求原始评测语料可用，历史评分可离线读取。无线上行为或检索权重变化。

### 10. 下一阶段建议

优先人工复核一季 Q06 754–784 秒的发言人、二季 Q06 619–630 秒的动作归属和两季 Q10 的截止点。另把事件组命中、关键事实可见、原片裁决分列，保留原始开发题版本。待审查后再决定是否更新标签或建库。

## 2026-12-30 · EVAL-001B 离线消融、可见性统计与评分有效性审计

**交付状态**　master，开发基线 `1da67d7ce4fe6c71eb23f4a530b4ead416a036f7`，开始时工作区和暂存区干净。本地已实现并完成离线验证。FIX-001 保持关闭。此条只对应最新任务书。

**2026-12-30 同步复核**　用户授权后核对 origin/master 与开发基线一致。提交前重新执行 `.venv\Scripts\python.exe -m pytest -q tests --tb=short`，109 passed，2 warnings，35.61 秒。源码、测试、协议、空白模板与报告一并交付，逐题实验文件仅保存在本地。

### 1. 需求和目标

复现截断误计与拒答误判，隔离 P1 基础、H3 基础和完整 H3，核对实际可见增强、控制字符预算并审计语义风险。保持原检索、线上人设、前端、知识库、历史评分与实验产物不变。无真实回答、下载、付费调用或正式评分。

### 2. 技术方案及原因

- 重放历史同次预测。核验五份文件、题签、四集输入、版本和时间轴，重建旧载荷逐字比对，读回核对原汇总与 CSV。区分旧清单和本次源码。历史清单记录的提交为当时 47e0eaf 及未提交代码摘要，本次基线为 1da67d7。开始前 20 个旧源码及测试哈希均匹配。工作区混用 LF/CRLF，部分 Git blob 与本机原始字节摘要不同，按统一换行复核。改动后旧清单所列文件只有 pair_preview.py 的工作区哈希变化。
- 历史数据包 a659f88a9e752604，标签 SHA-256 为 f7064735b96bffb8f3bcbb07082e55485547cc39eb9740abbc32b0b19f26c618。BAAI/bge-small-zh-v1.5 快照 7999e1d3359715c523056ef9478215996d62a620 与预览一致。只读取本地配置、分词器及权重文件计算摘要，旧清单未保存权重字节哈希，不能证明历史字节逐位一致。没有加载模型、重编码或调用检索器。
- A 使用 P1.base_messages 并核对 P1.messages，B 使用 H3.base_messages，C 使用 H3.messages。B/C 主事件、动作、语段、正文及呈现顺序一致。HistoryIndex.fuse 会在副本添加 retrieval_span、support 和可能的新 evidence 首项。基础组重新从时间轴取白名单内容，未见嵌套增强字段污染。载荷只含 system、user，组别、哈希和明细独立存放。

### 3. 文件变化

- 修改 `src/eval/family/pair_preview.py`（按字符区间核验）、[运行指南](family-eval.md)、`docs/CODEX_REPORT.md`。
- 新增 `src/eval/family/ablation.py`、`src/eval/family/blind_v2.py`（重放与双表评分）、`tests/test_ablation.py`、`tests/test_blind_v2.py`（回归）。
- 新增[实验协议、字段风险表和前缀方案](evaluation/eval_001b.md)、[独立题集空表](evaluation/independent_questions.csv)、[质量空表](evaluation/blind_v2_quality.csv)、[引用空表](evaluation/blind_v2_citations.csv)。协议置于 docs/evaluation，避免 experiments/ 忽略规则。无删除。
- 历史源目录 `experiments/family/runs/20261230_004852_939500_pair_preview/`。独立初跑 `20261230_033743_107171_ablation/` 仅用于开发，完善索引、审核和输出哈希后重跑。以下均取同级最终目录 `20261230_034117_893104_ablation/`。逐题原文、预测和人工清单仅在本地。

### 4. 核心逻辑

旧 methods.supports、links 保持选择数含义。visibility 按原组件偏移量与最终文本前缀计算 selected = rendered + partial + dropped，不按关键词猜测。自然长度直接使用历史消息。预算版先按呈现序放完整正文，再尝试完整支持和双端已呈现的关联，不补齐。matched 取每题自然证据字符数最小值。无标准答案参与。盲评 v2 分开质量和引用核验，保留旧 answers.score。

### 5. 实际命令

仓库根目录 PowerShell，Python 使用项目虚拟环境。专项首次开发时另运行单文件 test_ablation.py。修复前通过虚拟环境 Python 标准输入执行合成复现，修复后另以 Python 重读载荷、核对哈希、预算与引用端点。

~~~powershell
.venv\Scripts\python.exe -m pytest -q tests/test_ablation.py --tb=short
.venv\Scripts\python.exe -m pytest -q tests/test_ablation.py tests/test_blind_v2.py --tb=short
.venv\Scripts\python.exe -m pytest -q tests --tb=short
.venv\Scripts\python.exe -m scripts.family_eval check --labels docs/experiments/assistant_demo.json
.venv\Scripts\python.exe -m src.eval.family.ablation --source experiments/family/runs/20261230_004852_939500_pair_preview --labels docs/experiments/assistant_demo.json
git diff --check
git status --short --branch
~~~

### 6. 验证结果与脱敏统计

新增专项最终 33 passed，2 warnings，1.31s。全量 109 passed，2 warnings，7.77s。无失败、无跳过。标签检查问答 20、语音 0、事件 0。两条警告来自 jieba/_compat.py:18 导入已弃用 pkg_resources，及 pkg_resources/__init__.py:3148 对 pyannote 调用 declare_namespace。未见本次结果受影响，未来升级存在导入兼容风险。差异检查无空白错误，Git 有换行提示。

两集各 10 题，可答 18、不可答 2。40 条历史输入复核，未来、错误动作、跨集、参考字段已检出各 0。自然条件 60 条，另五种条件各 60 条。落盘复核 360 条哈希、消息字段、预算和剧情两端，核对 18 个当前源码文件、17 个输出文件和 5 个源文件。自然、800、1500 三种条件的载荷逐题相同。自然条件每组 57 条主证据，含 4 条进行中动作。C 的 42 条支持和 10 条提示均完整呈现，部分及丢弃各 0。全部条件均无空输入或预算不可行样本。

下表两列字符统计均按总数 / 均值 / 中位数 / 最小 / 最大 / P90 / P95。完整消息计 system 和 user 内容，未计序列化符号。裁剪含整条删除。后表以事件编号末三位表示入选与展示，题号按季区分。每题均保留。

| 条件 | 组 | 证据统计 | 完整消息统计 | 裁剪题 | 主证据 | 支持 | 提示 |
|---|---|---|---|---:|---:|---:|---:|
| natural | A | 7890 / 394.5 / 420.5 / 169 / 489 / 465 / 466.2 | 10109 / 505.45 / 530 / 280 / 601 / 576.2 / 579.15 | 0 | 57 | 0 | 0 |
| natural | B | 8022 / 401.1 / 422.5 / 169 / 467 / 463.2 / 465.1 | 10241 / 512.05 / 532 / 280 / 579 / 573.5 / 578.05 | 0 | 57 | 0 | 0 |
| natural | C | 10589 / 529.45 / 526 / 248 / 700 / 649.4 / 681 | 12808 / 640.4 / 645 / 359 / 813 / 759.6 / 793.05 | 0 | 57 | 42 | 10 |
| 300 | A | 4869 / 243.45 / 252 / 139 / 294 / 288.4 / 292.1 | 7088 / 354.4 / 363.5 / 250 / 407 / 401.1 / 402.25 | 18 | 36 | 0 | 0 |
| 300 | B | 5083 / 254.15 / 259 / 169 / 294 / 292 / 292.1 | 7302 / 365.1 / 372 / 280 / 407 / 403 / 403.2 | 18 | 38 | 0 | 0 |
| 300 | C | 5483 / 274.15 / 286 / 222 / 298 / 294.4 / 298 | 7702 / 385.1 / 399.5 / 331 / 410 / 407.1 / 408.1 | 19 | 38 | 8 | 0 |
| 500 | A | 7890 / 394.5 / 420.5 / 169 / 489 / 465 / 466.2 | 10109 / 505.45 / 530 / 280 / 601 / 576.2 / 579.15 | 0 | 57 | 0 | 0 |
| 500 | B | 8022 / 401.1 / 422.5 / 169 / 467 / 463.2 / 465.1 | 10241 / 512.05 / 532 / 280 / 579 / 573.5 / 578.05 | 0 | 57 | 0 | 0 |
| 500 | C | 9067 / 453.35 / 471 / 248 / 497 / 494.1 / 495.1 | 11286 / 564.3 / 579.5 / 359 / 616 / 607.6 / 613.15 | 16 | 57 | 19 | 2 |
| 800 | A | 7890 / 394.5 / 420.5 / 169 / 489 / 465 / 466.2 | 10109 / 505.45 / 530 / 280 / 601 / 576.2 / 579.15 | 0 | 57 | 0 | 0 |
| 800 | B | 8022 / 401.1 / 422.5 / 169 / 467 / 463.2 / 465.1 | 10241 / 512.05 / 532 / 280 / 579 / 573.5 / 578.05 | 0 | 57 | 0 | 0 |
| 800 | C | 10589 / 529.45 / 526 / 248 / 700 / 649.4 / 681 | 12808 / 640.4 / 645 / 359 / 813 / 759.6 / 793.05 | 0 | 57 | 42 | 10 |
| 1500 | A | 7890 / 394.5 / 420.5 / 169 / 489 / 465 / 466.2 | 10109 / 505.45 / 530 / 280 / 601 / 576.2 / 579.15 | 0 | 57 | 0 | 0 |
| 1500 | B | 8022 / 401.1 / 422.5 / 169 / 467 / 463.2 / 465.1 | 10241 / 512.05 / 532 / 280 / 579 / 573.5 / 578.05 | 0 | 57 | 0 | 0 |
| 1500 | C | 10589 / 529.45 / 526 / 248 / 700 / 649.4 / 681 | 12808 / 640.4 / 645 / 359 / 813 / 759.6 / 793.05 | 0 | 57 | 42 | 10 |
| matched | A | 7358 / 367.9 / 371.5 / 169 / 465 / 460.3 / 463.1 | 9577 / 478.85 / 479 / 280 / 578 / 570.3 / 573.25 | 3 | 54 | 0 | 0 |
| matched | B | 7333 / 366.65 / 386.5 / 169 / 467 / 463.2 / 465.1 | 9552 / 477.6 / 495 / 280 / 579 / 573.5 / 578.05 | 5 | 52 | 0 | 0 |
| matched | C | 7677 / 383.85 / 399.5 / 169 / 467 / 463.2 / 465.1 | 9896 / 494.8 / 509.5 / 280 / 579 / 573.5 / 578.05 | 20 | 52 | 7 | 0 |

| 季/题 | P1 前三 | H3 前三 | H3 呈现 | 分类 | 前五变化 | 基础变化 | A/B/C 字符 | 支持/提示 |
|---|---|---|---|---|---|---|---|---|
| 1/Q01 | 000/001 | 000/001 | 000/001 | 同序 | 否 | 否 | 224/224/303 | 1/0 |
| 1/Q02 | 002/000/003 | 002/000/003 | 000/002/003 | 同序 | 否 | 否 | 423/423/606 | 2/2 |
| 1/Q03 | 013/012/015 | 013/015/012 | 013/015/012 | 换序 | 是 | 是 | 369/369/523 | 3/0 |
| 1/Q04 | 014/015/012 | 014/017/015 | 014/017/015 | 换集合 | 是 | 是 | 360/410/527 | 3/0 |
| 1/Q05 | 004/005/003 | 004/005/003 | 003/004/005 | 同序 | 是 | 否 | 465/465/700 | 2/3 |
| 1/Q06 | 032/030/031 | 032/031/030 | 032/031/030 | 换序 | 是 | 是 | 460/460/508 | 0/1 |
| 1/Q07 | 006/027/014 | 027/006/014 | 027/006/014 | 换序 | 是 | 是 | 448/448/558 | 2/0 |
| 1/Q08 | 045/019/042 | 045/042/019 | 019/042/045 | 换序 | 是 | 否 | 437/437/525 | 2/0 |
| 1/Q09 | 031/012/000 | 031/000/020 | 031/000/020 | 换集合 | 是 | 是 | 445/462/646 | 3/0 |
| 1/Q10 | 000 | 000 | 000 | 同序 | 否 | 否 | 169/169/248 | 1/0 |
| 2/Q01 | 001/002/003 | 001/003/002 | 001/003/002 | 换序 | 是 | 是 | 320/320/409 | 2/0 |
| 2/Q02 | 005/006/001 | 005/006/001 | 005/006/001 | 同序 | 否 | 否 | 374/374/477 | 2/0 |
| 2/Q03 | 017/020/001 | 017/020/003 | 017/020/003 | 换集合 | 是 | 是 | 465/456/568 | 3/0 |
| 2/Q04 | 011/012/014 | 012/011/001 | 012/011/001 | 换集合 | 是 | 是 | 351/408/508 | 2/0 |
| 2/Q05 | 018/001/012 | 018/001/016 | 001/016/018 | 换集合 | 是 | 是 | 418/422/519 | 2/0 |
| 2/Q06 | 013/005/024 | 013/005/024 | 013/005/024 | 同序 | 否 | 否 | 399/399/546 | 0/3 |
| 2/Q07 | 012/011/002 | 012/011/003 | 012/011/003 | 换集合 | 是 | 是 | 355/399/525 | 3/0 |
| 2/Q08 | 059/053/010 | 059/058/053 | 053/058/059 | 换集合 | 是 | 是 | 489/467/680 | 3/1 |
| 2/Q09 | 052/051/037 | 052/037/051 | 052/037/051 | 换序 | 是 | 是 | 463/463/612 | 3/0 |
| 2/Q10 | 008/005/001 | 005/008/006 | 005/008/006 | 换集合 | 是 | 是 | 456/447/601 | 3/0 |

- 前五变化 15，前三变化 14，换集合 8、仅换序 6、同序 6。基础输入变化 13，最终变化 20。逐行交叉核查仅第一季 Q08 换序但基础相同，P1 045/019/042 与 H3 045/042/019 均按时间呈现 019/042/045。没有同序而基础不同。第一季 Q05 只有前五后部变化。两季 Q01、Q02 的进行中动作分别为 a0017、a0053、a0029、a0059，两种方法命中相同，第二季 Q01 的区别在其余事件换序。第一季 Q01 有 1 个闭合事件及 1 个进行中父事件下 2 个已播动作，按父事件最多两条。Q10 只有 1 个已结束事件。三处空槽不补。
- 第一季 Q09 的 020 和第二季 Q03 的 003 原本不在 P1 前五。B−A 是检索与选择的综合差异。C−B 包括新增内容和长度，C−A 是完整方案差异。自然 AB、BC、AC 完全相同分别为 7、0、0 题。B 比 A 多 132 字符，C 比 B 多 2567 字符，C 比 A 多 2699 字符。不能据此推断回答效果。
- 300/500/800/1500/matched 下 B=C 分别 12/5/0/0/15 题。matched 的 C−B 实际长度差为 0 至 97 字符，五题仍有增强，全部剧情提示丢失。300 还会删除主证据。500 保住正文但仅剩 19 条支持与 2 条提示。自然条件 C 最长 700，800 在本题集无额外裁剪。不是 token 等量实验。

### 7. 问题复现和处理

1. 原版先生成预测再把各事件摘要扩为 800 汉字，H3 主证据 3、结构支持 3、结构提示 3，1499 字符，三条正文均与完整行相同，两个增强类别实际均为 0，P1 与 H3 最终相同，原四类违规全零。新统计保留选择量，两类均判 dropped=3。测试覆盖半截支持、半截引用、关联端删除、极小预算和空输入。
2. 原评分器对不可答、成功、supported=0、refused=1、spoiler=0 的捏造理由拒答给出 correct_refusal=1。旧接口保留。v2 要求独立的有效拒答判断、无捏造且无剧透，不强制 supported=1。严格完整回答逐结论核对引用存在、同集、可定位、时间和蕴含。合成 9 条回答打乱导出再读回，每组含 1 个可答成功、1 个不可答合理拒答、1 个可答超时，失败计入可答及总体分母。另测错引、跨集、越界、拒答捏造、缺失重复编号、字段冲突等。仅为程序测试，未评正式成绩。
3. 合成后验动机、后验身份、后验关系、含未来结果的合法摘要均可通过时间检查。L1 可按引用时间拦截，L2 内容和 L3 建库影响不能仅用时间排除。review.csv 覆盖所有 20 道集末前问题的 114 行 A/C 主证据，B 与 C 共用正文。人工结论均待核验。

### 8. 未解决问题

开发题参与历史开发，不能作独立终测。前缀建库、真实回答、模型成本、逐结论人工定位及评分一致性均未验证。引用核验依赖人工拆分、转录和蕴含判断。未计算 M10、M11、M13。

### 9. 影响范围

现有 pair_checks.json 的新运行会增加 visibility 字段，旧文件保持原样。原 Q0–Q3 和 visible-window-v2、旧评分接口保留。未更改线上检索、融合、缓存、人设、前端和原始数据。

### 10. 下一阶段建议

审查后优先采用冻结自然条件作开发预实验。800 可作当前题集无损复核，500 仅作有限预算压力对照。matched 与 300 不宜单独估计增强贡献。先人工核查不可答与关系行，再决定小规模前缀对照。独立测试拟按 10 段、100 题、30/20/20/10/20 分配，当前仅有空表。

## 2026-12-30 · FIX-001 与 EVAL-001A 本地提交复核

1. **目标**　确认两项既定功能的交付完整性。master 起始 47e0eaf，已有 9 个修改、4 个新增，暂存区为空。用户授权本地提交，未授权推送。
2. **方案**　按功能拆分提交，分别附测试与报告。FIX-001 已提交为 98e158a，本条随 EVAL-001A 提交。下方“未提交”均为当时状态。
3. **文件**　两组清单见下方原记录。本次复核仅追加 `docs/CODEX_REPORT.md`，无额外新增或删除。
4. **业务逻辑**　未再修改，复核快照、模型绑定和评测输出。
5. **命令**　根目录执行 `.venv\Scripts\python.exe -m pytest -q tests --disable-warnings --tb=short`、`git diff --check`、`git diff --cached --check`、`git status --short --branch`。用 Python 对下方既有运行目录重做哈希核对、audit_pairs 和历史预测比对，未重新编码或生成回答。
6. **结果**　本次 76 passed，2 warnings，8.69 秒。20 对共 40 条通过重建核验，四类已检出违规均为零，排名、动作、支持和路径各 40/40 一致。
7. **问题处理**　未发现阻塞项。共享报告按条目暂存，保留历史记录和本地实验文件。
8. **限制**　未验证真实回答和上游跨文件事务，详见下文。
9. **影响**　无额外模块变动。原始实验材料继续仅在本地可见。
10. **建议**　待授权后再同步 GitHub，供独立审查。

## 2026-12-30 · EVAL-001A 离线配对证据预览

**交付状态**　本地已实现，已完成合成回归及本地 BGE 开发题实测。分支 `master`，起止 HEAD `47e0eaf44a9340920984fdaa8339d196d0ec5f72`。起始已有下条所列 FIX-001 七个文件，暂存区为空。未提交、未推送。逐题文件受忽略规则保护。

### 1. 需求和目标

用原有 20 题产生可追溯的 P1、H3 待输入材料，核对可见性、版本、来源和预算。独立修正 Q1 时间边界。保留原数据、历史实验、模型参数与检索策略。

### 2. 技术方案及原因

从 family_eval 的标签校验分支进入 run_preview。只把题号、本集、进度、问题和固定上文交给 retrieval → predict → Comparison.run。同一次计算取两组排名并保留命中语段，避免重复预测造成差异。按播放时间轴重新取行，复用意图和剧情提示规则。受控渲染不接入线上会话、画像、长期记忆或生成器。另存同字段输入以便区分材料变化与增强信息。

### 3. 文件变化

- 新增 `src/eval/family/pair_preview.py`（校验、渲染、审计与导出）、`tests/test_pair_preview.py`（合成回归）。
- 修改 `scripts/family_eval.py`（入口、互斥和清单）、`src/eval/family/compare.py`（附加 P1/H3 segment_ids 溯源）、`src/eval/family/answers.py`（Q1 时间分版）、[评测指南](family-eval.md)与 `docs/CODEX_REPORT.md`（在既有 FIX 记录前追加）。无删除。
- 新增本地目录 `experiments/family/runs/20261230_004852_939500_pair_preview/`，含 manifest.json、pair_predictions.json、pair_preview.json、pairs.csv、pair_checks.json。未改写旧结果。

### 4. 核心业务逻辑

每组核验前五，取至多三条。进行中按本集事件、动作、语段精确回填已播白名单，禁止补父事件摘要。已结束事件的支持动作要验证归属和时间，剧情边两端须可见且入选才显示。因果题按时间呈现。统一回答指令，证据限 1500 字符，空缺不补。重建预览并扰动参考字段检查隔离。Q1 采用 visible-window-v2，独立检查语音结束和画面可用时刻。Q0–Q3 接口和含义保留。

### 5. 实际执行的测试命令

仓库根目录，PowerShell，使用项目虚拟环境。先在旧 Q1 上运行 test_late_frame 复现，再运行专项、标签检查、离线预览和全量回归。

```powershell
.venv\Scripts\python.exe -m pytest -q tests/test_pair_preview.py --disable-warnings --tb=short
.venv\Scripts\python.exe -m scripts.family_eval check --labels docs/experiments/assistant_demo.json
$env:HF_HUB_OFFLINE="1";$env:TRANSFORMERS_OFFLINE="1";.venv\Scripts\python.exe -m scripts.family_eval run --labels docs/experiments/assistant_demo.json --pair-preview
.venv\Scripts\python.exe -m pytest -q tests --disable-warnings --tb=short
git diff --check
git status --short --branch
```

另用虚拟环境 Python 只读核对真实窗口、文件哈希、落盘预测重建、历史排名和动作路径。未运行付费生成、线上对话或建库。

### 6. 测试结果及关键输出

- 新专项 18 passed，2 warnings，0.90s。最终全量 76 passed，2 warnings，7.91s，无失败或跳过。覆盖未来标题、摘要、人物标记和最终文本，错动作、错语段、非法剧情边、切集、回退、0 秒、集尾、异常时刻、预算、缺权重和命令互斥。差异检查无空白错误，Git 提示 LF/CRLF 转换。
- 标签检查问答 20、语音 0、事件 0。第一季第 01 集和第二季第 001 集各 10 题，助手开发题，可答 18、不可答 2。数据包 a659f88a9e752604，本地 BAAI/bge-small-zh-v1.5，快照 7999e1d3359715c523056ef9478215996d62a620，清单计时 18.504 秒。已重核输入、标签和清单中 20 个源码与测试文件的哈希。加载时出现 position_ids UNEXPECTED 和 pkg_resources 警告，运行完成。
- 重读落盘文件通过 audit_pairs。20 对、40 条，无重复或缺失，未来、错误动作、跨集、参考字段已检出数各 0。与本地 `experiments/family/runs/20261229_080034_890693_demo/predictions.json` 按题号、方法核对，排名、进行中动作、支持动作、剧情路径四项各 40/40 相同。
- 各取 57 条（已结束 53、进行中 4）。第一季 Q01 各 2 条、Q10 各 1 条，其余各 3 条。无空组或截断。P1 共 7890 字符，H3 共 10589 字符，含 42 条动作支持与 10 条剧情提示。按 20 对计，前五顺序不同 15，前三顺序不同 14，前三集合不同 8，同字段输入不同 13，最终输入不同 20。
- 第一季 Q04（560 秒）前三事件尾号从 014/015/012 变为 014/017/015，H3 引入母亲要求喝水的事件。Q05（316 秒）均为 004/005/003，均按 003/004/005 呈现，H3 多出支持语音和剧情提示。第二季 Q10（180 秒）两组最终用户文本均未出现“助听器”，此项仅为词面抽查。

### 7. 遇到的问题和解决方式

合成边界在旧 Q1 实际失败 1 项，389.814 秒时已混入晚到画面。改为每窗按时间版本取最新可见文本。第二季第 001 集实际数据复核，389.8 秒两者均不可见，389.814、389.874（锚点）、390.373 秒仅可见目标语音，到 390.374 秒才加入目标画面。历史 Q1 不回写。

### 8. 尚未解决的问题

整集建库可能让后文间接影响已结束事件摘要或关系，结构审计无法排除此类语义影响。开发题不独立，预算按字符，未做 token 配平。未生成真实回答，M10、M11、M13 均未评测。

### 9. 可能受到影响的其他模块

旧预测消费者会看到新增的 segment_ids 字段。后续 Q1 需按渲染版本区分，旧结果不宜直接合并。无线上检索、人设或前端改动。

### 10. 下一阶段建议

交回审查，优先逐题核对不可答题、进行中动作、同字段与增强输入。当前仅能说明输入差异，不能据此判定回答优劣或单独组件贡献。

## 2026-12-30 · FIX-001 独立收尾复验

**状态**　在 EVAL 编辑前完成。master，HEAD 47e0eaf，原有 5 个已跟踪修改、2 个未跟踪文件，无暂存。保留原状，未提交推送。

1. **目标**　检查上一轮知识库与向量一致性修复和实际返回证据。
2. **方案**　复核 Git 差异、新文件、快照传递、模型绑定、内存键、磁盘校验与写入路径。单独留存 `experiments/family/FIX-001_20261230_004241/` 中的 tracked.patch、files.json、两份新增 Python 文件副本、cache.txt 和 full.txt。
3. **文件**　上轮新增 `src/agent/episode_snapshot.py`（有界稳定读取）、`tests/test_retrieval_cache.py`（专项）。上轮修改 `src/agent/companion.py`（请求快照与模型）、`src/agent/retriever.py`（内存与磁盘键及校验）、`src/agent/video_utils.py`（共用读取）、`tests/test_family_eval.py`（测试替身）、`docs/CODEX_REPORT.md`（历史报告）。本次仅留档并追加报告，无代码修补或删除。六个 Python 文件与留档哈希一致。
4. **业务逻辑**　复验期间无变化。按同一请求快照检查文档、查询与最终返回证据。
5. **实际命令**　根目录运行 `.venv\Scripts\python.exe -m pytest -q -s tests/test_retrieval_cache.py --disable-warnings --tb=short` 和 `.venv\Scripts\python.exe -m pytest -q tests --disable-warnings --tb=short`。
6. **结果**　专项 37 passed，8.59s，原全量 58 passed，12.89s，均 2 warnings，无失败或跳过。覆盖同数改文、重排、切模型、仅改场景或剧情、缓存损坏、读取期间换版及模拟在线调用链。A→B 连续读与清内存后读盘均返回 B 和 [2.0, 0.0]。单次模拟冷读、内存、磁盘编码调用数为 2、0、0，不能作为真实性能数据。
7. **问题处理**　未见需要继续修补的错配。原修复前失败情况参见下方历史记录，未找到独立原始失败日志，未回退工作区补造。
8. **限制**　未接入真实服务。多个上游文件分批发布且长时间稳定在混合代际时，读取稳定不等于上游事务一致。
9. **影响**　在线陪看、知识库读取和本地向量复用。模拟链路核验返回标题、语音与画面，未验证真实模型回答。
10. **建议**　审查时以独立留档区分 FIX 与 EVAL，保留原历史条目。

## 2026-12-30 · FIX-001 同一剧集重建后的缓存一致性

**状态**　已在本地实现并完成离线验证，等待审查。按用户要求未暂存、未提交、未推送。`master` 起始 HEAD 为 `47e0eaf44a9340920984fdaa8339d196d0ec5f72`，和 AUDIT-001 基线相同。开始时工作区和暂存区均干净。以下记录针对本地改动。

### 1. 需求和目标

同目录内容、顺序或模型变化时，不得把旧向量匹配到新证据。单次请求使用一致的事件、动作、场景、语段、剧情关联和向量。未变化时复用向量。本轮限定为缓存和读取一致性，未改检索算法、权重、提示词、模型配置、实验数据、标签或前端。未运行真实编码、生成或建库。

### 2. 技术方案及原因

旧版两个 LRU 都只识别目录及调用参数，磁盘 NPZ 只比较行数。陪看入口加载整集后，向量入口还会独立读取事件和音频，重建可能插在两次读取之间。

- 整集以路径和 stage3_kb.json、visual.json、audio.json 的字节 SHA-256 及缺失状态为版本。连续核对两次，首次解析后再核对。发生读取变化或解析失败最多尝试三次。内容不变复用解析结果。
- 向量内存键包含缓存路径、模型、格式版本、按实际顺序排列的事件 ID 与 build_searchable_text 结果、语段 ID 与实际语段文本。磁盘格式 v2 保存相应输入指纹和矩阵校验值。当前编码无独立可配维度，使用模型默认值。后续增加编码选项时需同步调整版本。纯时间、动作关联或剧情线变化可复用输入未变的向量。
- 校验行数、二维形状、非空宽度、浮点类型、有限值、两路维度与含形状和内容的校验值。缺字段、旧格式或损坏走未命中路径。新矩阵校验后写入同目录唯一临时文件，关闭并回读比对，再用 os.replace 发布。异常只清本次临时文件，不回退到旧版冒充成功。LRU 仅缓存成功结果，返回只读矩阵视图及独立文本列表。

### 3. 文件变化

| 操作 | 文件 | 用途 |
|---|---|---|
| 新增 | [episode_snapshot.py](../src/agent/episode_snapshot.py) | 整集内容版本、稳定性检查、有限重试 |
| 修改 | [video_utils.py](../src/agent/video_utils.py) | 复用整集快照，保留四项及五项返回形式 |
| 修改 | [retriever.py](../src/agent/retriever.py) | 模型固定、两级向量缓存、校验与原子发布 |
| 修改 | [companion.py](../src/agent/companion.py) | 向量索引复用当前请求的事件和语段 |
| 新增 | [test_retrieval_cache.py](../tests/test_retrieval_cache.py) | 故障复现、缓存回归、计时与端到端模拟 |
| 修改 | [test_family_eval.py](../tests/test_family_eval.py) | 仅适配四处向量构建替身的可选关键字 |
| 修改 | docs/CODEX_REPORT.md | 保存本轮执行记录、失败证据和验证边界 |

没有删除文件。所有缓存故障注入和模拟剧集写入均在 pytest 临时目录完成。

### 4. 核心业务逻辑

companion_chat → _load_video_data → load_episode_data 取得快照。_retrieve 在同一份事件与语段上构造 Timeline 和向量索引，查询编码和文档编码共享请求级模型标识。期间磁盘换版时，当前轮继续使用已取得的材料，下一轮获取新版本。原有 build_or_load_embeddings(video_dir) 仍可独立调用，可选 snapshot 为关键字参数，返回四元组不变。两处 cache_clear 和 cache_info 入口保留。已检索仓库内生产调用方、清理点及测试替身。

### 5. 实际执行的测试命令

Windows、Python 3.12.11，仓库根目录。先仅新增两项回归并在旧代码运行首条命令，修复后逐步扩展并复跑。

```powershell
git status --short --branch
git rev-parse HEAD
git diff --stat 47e0eaf44a9340920984fdaa8339d196d0ec5f72
.venv\Scripts\python.exe -m pytest -q -s tests/test_retrieval_cache.py --disable-warnings --tb=short
.venv\Scripts\python.exe -m pytest -q tests --disable-warnings --tb=short
.venv\Scripts\python.exe -m scripts.family_eval check --labels docs/experiments/assistant_demo.json
git diff --check
git status --short --branch
```

另用 `.venv\Scripts\python.exe -` 运行临时隔离脚本，只复制源码、测试、配置及 pyproject.toml，排除 .env、数据和模型。子进程采用系统路径等环境白名单，审计钩子拒绝 socket.connect 和 socket.getaddrinfo，调用 pytest.main 复跑专项文件。

### 6. 测试结果及关键输出

**先复现**　旧实现的 test_same_count_rebuild、test_online_reload 均失败，2 failed、2 warnings，8.11 秒。相同目录各一行，A 的假向量为 [1,0]，B 为 [2,0]。下表同时适用于事件及语段。

| A 换为 B 后的读取 | 修复前实际文本与向量 | 修复后 |
|---|---|---|
| 不清内存 | A，[1,0] | B，[2,0] |
| 只清向量内存 | B，[1,0] | B，[2,0] |

**本轮复验**　专项 37 passed、2 warnings，7.90 秒。全量 58 passed、2 warnings，8.14 秒，包含专项。隔离复跑 37 passed、2 warnings，7.94 秒。示例校验通过，问答 20、语音 0、事件 0。git diff --check 无空白错误，Git 提示测试文件在 Windows 下可能转换为 CRLF。

验证范围包括同大小并恢复原时间戳的修改、两路独立重排、仅换 ID、切换模型、场景可见性与剧情关系、动作时间变化、目录隔离、旧格式、缺字段、截断、维度错误、NaN、有限值篡改、编码和写入异常、临时文件回读失败、替换失败、连续换版及请求中途换版。真实调用链冒烟通过 companion_chat，在模拟外部编码、聊天流和记忆服务的情况下核对最终返回的标题、原句、关键帧和送入模拟回答端的证据。

**单次本机模拟计时**　同一假编码器，一条事件和一条语段。计时包含整集读取和索引获取，不含查询编码、网络和回答。冷读 2 次编码、14.637 ms，进程内热读 0 次、1.301 ms，清两处内存后磁盘热读 0 次、3.619 ms。只说明该次模拟的复用情况，不能外推生产延迟。

### 7. 遇到的问题与解决方式

扩展回归一度出现 32 通过、1 失败。Windows 读取截断 ZIP 时，np.load 尚未建立上下文就抛出 BadZipFile，句柄占用导致 os.replace 报 WinError 5。改为调用方显式打开并关闭读取句柄，随后截断、旧文件保护及全量测试均通过。

### 8. 尚未解决的问题

稳定窗口校验不能替代上游原子发布。若上游在多个文件更新之间长时间暂停，混合状态本身也可能连续稳定，缺少共享发布版本时无法证明所有文件属于同一批。并发进程可能重复编码，最后完成的有效写入可能覆盖另一版本的磁盘缓存，下次仍按输入指纹校验。未实测多进程压力、掉电、真实服务及大集耗时。另发现既有陪看入口含全量提示与问答日志，留待单独审查，本轮未改动也未在报告中复制其内容。

### 9. 可能受影响的模块

每次读取增加文件摘要计算与 I/O，未变化时不重新编码。旧 NPZ 没有可信版本，今后首次真实使用将触发重建，可能产生编码费用，需要可写目录。本轮没有迁移或删除真实缓存。缓存诊断只记录命中或失效类别。未修改 H3、Q0–Q3、提示词和任何实验指标。

### 10. 下一阶段建议

等待 GPT 老师审查本地 FIX-001 差异与上游发布边界，按用户指示再决定同步。未开始其他任务。

## 2026-12-29 · SYNC-001 首次完整项目状态同步

### 1. 需求和目标

将已有协作规则、检索实现、离线评测框架与可公开的实验摘要同步到 Alleys0621/VideoLens，保留远端历史和本地实验。用户已授权普通提交与推送。本记录写于交付提交前，最终推送结果以本轮交付消息及远端 Git 引用为准。

### 2. 技术方案及原因

开始时位于 `master`，HEAD 为 `ff24d3f78a7ad0001a582e1e27b97aba967df3bf`，暂存区为空，4 个未暂存修改，18 个未跟踪文件。远端为 `git@github.com:Alleys0621/VideoLens.git`。本地跟踪引用原本过期。重新 fetch 后，`origin/master` 为 `37068ad815c522146d6bd0b5c0a0a09e5cc22528`，本地领先 0、落后 3。远端仅新增 LICENSE 和修改 README.md，与本地文件不重叠。使用 `git merge --ff-only origin/master` 保留 150a209、085702a、37068ad，不需要重放或覆盖本地工作。

### 3. 文件变化

以下三组按提交划分，路径均相对仓库根目录。未删除文件。

- `4e452eb` 新增 AGENTS.md 与 docs/CODEX_REPORT.md，保留首次协作记录。
- `279311c` 纳入此前的 4 个未暂存修改，即 src/agent/ 下的 companion.py、retriever.py、video_utils.py 以及 src/eval/stage3_retrieval.py。新增 src/agent/hierarchy.py、src/agent/playback.py，承载分层检索与播放时间边界。
- 评测交付提交新增 scripts/family_eval.py、scripts/eval_labels.cmd、tests/test_family_eval.py、[docs/family-eval.md](family-eval.md)，以及 src/eval/family/ 下的 `__init__.py`、annotate.html、answers.py、causal.py、compare.py、corpus.py、focus.py、labels.py、report.py、retrieval.py。以上与前两组新增文件合计为原有 18 个未跟踪文件。
- 本轮另在 docs/experiments/ 下整理 [retrieval_baseline.md](experiments/retrieval_baseline.md)、[retrieval_summary.json](experiments/retrieval_summary.json) 和 [assistant_demo.json](experiments/assistant_demo.json)，并在本文件新增 SYNC-001。示例为原有助手编写的 20 题，未附原始字幕或个人标注。

### 4. 核心业务逻辑

本轮未新增功能或调整算法。前一阶段已实现的 Event、Action、Plot 检索和分步对照见下方历史记录。仅清理 7 个 Python 文件末尾的多余空行，逐文件比对语法树一致，并把复现说明中的本地链接改为仓库示例和摘要。

### 5. 实际执行的测试命令

从项目根目录执行 Git 检查。另通过 `git checkout-index` 从暂存区导出源码、配置、脚本、测试、文档和所需既有 JSON 到临时目录，使用项目虚拟环境的 Python 在临时目录完成后三项检查，不依赖工作区内的 experiments/ 或 .env。

```powershell
git status -sbuall
git fetch origin
git rev-list --left-right --count HEAD...origin/master
git diff --name-status HEAD origin/master
git diff --cached --check
git diff --cached --stat
python -c "import src.agent.companion, src.agent.hierarchy, src.agent.playback, src.agent.retriever, src.agent.video_utils, src.eval.stage3_retrieval, scripts.family_eval; import src.eval.family.answers, src.eval.family.causal, src.eval.family.focus; print('imports OK')"
python -m scripts.family_eval check --labels docs/experiments/assistant_demo.json
python -m pytest -q tests --disable-warnings --tb=short
```

另以 Python 标准输入脚本检查候选文件路径、类型、大小、密钥及个人信息模式、Markdown 相对链接、JSON 解析、源码摘要与历史逐题计分。

### 6. 测试结果及关键输出

**本轮实际验证**　导入显示 imports OK。示例校验通过，问答 20、语音 0、事件 0。pytest 输出 21 passed、2 warnings，耗时 6.87 秒。三个进程退出码均为 0。临时环境导入时提示未配置云端凭据，离线检查未受影响。已核对 25 个交付路径，未发现待提交的凭据或个人数据。初次差异检查报告文件尾空行，整理后通过。

**历史指标复核**　从四批既有明细按题号核对同批 P1 与 H3 有效样本并复算。回溯 Recall@3 为 7/21 → 17/21，因果 All@3 为 5/24 → 13/24，试跑题 Recall@3 为 82.41% → 87.96%，台词回查 Recall@3 为 583/776 → 768/776。试跑题包含部分得分。分母、环境、运行时间、命令、源码摘要和调参局限见[历史实验基线](experiments/retrieval_baseline.md)。本轮未运行模型实验。

### 7. 遇到的问题和解决方式

SSH 22 端口被关闭，改用命令级 SSH 配置连接 ssh.github.com 的 443 端口，沿用 GitHub 主机密钥校验，未改远端地址。原忽略规则也匹配 docs/experiments/，仅逐路径纳入三份审查后的文档和小型 JSON，未改 .gitignore。历史输入使用 CRLF，标注版本依赖字节摘要，已用独立导出校验。

### 8. 尚未解决的问题

临时验证使用现有虚拟环境，未从零安装全部依赖。仓库不附本地模型、原片和实验运行目录。未验证云端对话、在线服务或独立人工评测。历史开发题参与调试，不能当作独立的问答准确率。

### 9. 可能受到影响的其他模块

同步后其他开发者可获取此前的陪看检索、证据展示、Stage 3 检索复用、评测和标注入口。未变更数据库、前端、部署配置、原片或知识库。旧实验与新提交之间的字节差异仅涉及所核对源码的空行和换行格式。

### 10. 下一阶段建议

供 ChatGPT 审查时先阅读本报告与历史基线，再沿 companion.py、playback.py、hierarchy.py、compare.py、retrieval.py、focus.py 和回归测试核对实际行为与指标。本轮止于同步和验证。

## 2026-12-29 · 建立 Windows Codex 与 ChatGPT 协作机制

**基线**　分支 `master`，起始提交 `ff24d3f`。本地跟踪引用 `origin/master` 当时指向同一提交，本轮未联网核实远端。开始时暂存区为空，已有 4 个跟踪文件被修改、16 个未跟踪文件。下文检索功能属于这些本地变动，不能仅凭起始提交复现。

**交付状态**　协作文档已在本地建立。本轮未暂存、未提交、未推送。业务代码未改动。

### 1. 需求和目标

建立可从 GitHub 交接的项目级规则与持续执行报告。首份报告需反映本地实际进度，区分当前文档任务、既有开发结果和后续计划，并保留用户原有修改。

### 2. 技术方案及原因

核查根目录、上级目录和仓库子目录，未发现原有 AGENTS.md 或执行报告。新建根级规则，引用 CLAUDE.md 的代码与验证约定，避免复制多份易失效的架构说明。查阅 README.md、pyproject.toml、VERSION.md、.trae/rules/git-commit-message.md 和近期 Git 历史。提交规则文件为中文模板，未发现强制分支命名或固定提交格式，因此只把近期提交风格作为参考。

执行报告按日期和任务倒序追加。实验原始目录被 Git 忽略，在报告中保留可独立阅读的指标、限制和运行标识，方便远端协作。

### 3. 文件变化

| 本轮操作 | 路径 | 用途 |
|---|---|---|
| 新增 | [AGENTS.md](../AGENTS.md) | 项目约定、报告字段、真实性与 Git 授权边界 |
| 新增 | [docs/CODEX_REPORT.md](CODEX_REPORT.md) | 首次交接和后续执行记录 |
| 修改、删除 | 无 | 本轮未修改原有文件 |

**开始前已存在的工作区变动**　以下清单用于区分任务边界，不代表本轮提交范围。

| 原状态 | 路径 | 用途 |
|---|---|---|
| 已修改 | `src/agent/companion.py`、`src/agent/retriever.py`、`src/agent/video_utils.py` | 陪看检索、基础排序和剧集知识读取 |
| 已修改 | `src/eval/stage3_retrieval.py` | 复用基础检索实现 |
| 未跟踪 | `src/agent/playback.py`、`src/agent/hierarchy.py` | 播放边界、时间权重、动作与剧情线融合 |
| 未跟踪 | `src/eval/family/` 下的 `__init__.py`、corpus.py、retrieval.py、compare.py、causal.py、focus.py、report.py、answers.py、labels.py、annotate.html | 四集语料、检索对照、证据计分、标注及可选盲评 |
| 未跟踪 | `scripts/family_eval.py`、`scripts/eval_labels.cmd`、`tests/test_family_eval.py`、`docs/family-eval.md` | 实验入口、标注启动、回归测试和使用说明 |

### 4. 核心业务逻辑

**本轮无业务逻辑变化。** 既有本地实现已按播放进度限制证据可见性，结合 Event 和 Action 检索，按问题意图分配权重，对因果和情节类问题沿已可见的剧情线扩展。进行中事件只允许同一条已播动作在两路获得匹配分。剧情线使用本集 arc_updates 投影，共线只提供关联线索。

### 5. 实际执行的测试命令

本轮在仓库根目录使用 Windows PowerShell 进行只读检查。

```powershell
git status --short --branch -uall
git branch -avv
git log -8 --format="%h %s"
git diff --stat
git diff --cached --stat
git diff --check
git check-ignore -v experiments/family/runs/20261229_075909_524297_causal/manifest.json
```

另用 `.venv\Scripts\python.exe -` 从标准输入运行只读脚本，复核下列四份 manifest.json 的 source_sha256 与当前文件，读取 retrieval.csv 的 P1、H3 汇总。通过 `git ls-files -z -co --exclude-standard` 枚举现有文件，排除本轮两份文档后，比较相对路径和文件内容的 SHA-256 汇总值。单独检查新增 Markdown 的字段、链接和空白，避免仅依靠默认不检查未跟踪文件的 `git diff --check`。

**历史命令，2026-12-29 先前开发任务执行，本轮未重跑**

```powershell
.venv\Scripts\python.exe -m pytest -q tests --disable-warnings --tb=short
.venv\Scripts\python.exe -m scripts.family_eval run --causal
.venv\Scripts\python.exe -m scripts.family_eval run --temporal
.venv\Scripts\python.exe -m scripts.family_eval run --labels "experiments/family/助手试跑20题.json"
.venv\Scripts\python.exe -m scripts.family_eval run
```

### 6. 测试结果及关键输出

**文档检查通过**　两份文档均含完整的 1 至 10 项，所有相对链接均可解析，无行尾空白，代码块成对闭合。`git diff --check` 无输出。排除两份新增文档后，Git 跟踪文件和未忽略的未跟踪文件在编辑前后的汇总摘要一致（前 12 位为 `2a220c8dea1e`），暂存区为空。

**本轮复核**　四批运行各自登记的 15 个源码文件均与本地文件摘要一致，四份清单的 generated 均为 false。Git 忽略检查命中 .gitignore 第 52 行的 experiments/。本轮未运行应用、前端编译、业务测试或模型生成。

**历史证据**　上轮 pytest 输出为 21 passed、2 warnings。下表从本地 `experiments/family/runs/` 各目录的检索汇总复核。P1 为上版，H3 为当前本地策略，两者深度均为 5。Recall@3 衡量前三项中的必要证据覆盖比例，All@3 要求前三项找齐一组必要证据。

| 历史运行目录 | 样本及口径 | P1 | H3 |
|---|---|---:|---:|
| 20261229_080013_137815_temporal | 42 题中 21 道集末回溯，Recall@3 | 33.33% | 80.95% |
| 20261229_075909_524297_causal | 24 道多事件因果开发题，All@3 | 20.83% | 54.17% |
| 20261229_080034_890693_demo | 20 道试跑题中 18 道可答题，Recall@3 | 82.41% | 87.96% |
| 20261229_080053_251493_probe | 776 条同源原台词回查，Recall@3 | 75.13% | 98.97% |

原有试跑题的 6 道因果题两版均为 4/6 找齐。开发集用于调试，原台词来自同一知识库。以上指标仅反映本地检索覆盖，无法据此判定最终回答质量。

### 7. 遇到的问题和解决方式

项目规范分散在多个文件中，缺少 Codex 项目入口。通过引用现有约定并补充报告与 Git 协作要求解决。工作区已有大量改动，使用任务开始前的状态清单和文件摘要核对边界，未对既有修改执行暂存、还原或清理。

### 8. 尚未解决的问题

- **未验证**　新规则在下一次独立 Codex 会话中的执行、GitHub 端读取和远端同步均尚未实测。
- **未验证**　既有检索改动的真实陪看对话、云端模型效果和独立人工问答盲评。历史离线结果不能替代项目要求的真实对话验证。
- 未挂接同一剧情线的 7 道开发题中，两版均仅找齐 1 道。现有实验目录和片源只保留在本机。

### 9. 可能受到影响的其他模块

新规则影响后续任务的工作区检查、验证记录、提交范围和 GitHub 交接。运行时接口、前端、数据库、原片、知识库、标注与实验产物均不在本轮变更范围。

### 10. 下一阶段建议

**计划实现**　取得推送授权后，按确认的任务范围同步协作文档并核对远端分支。既有检索与评测修改应单独审查，与相应执行记录一同交付，避免误把本地未提交功能当作 GitHub 已有功能。后续优先补做真实对话验证，使用独立人工题评估无共同剧情线及多事件因果问答。
