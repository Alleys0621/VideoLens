# VideoLens 开发执行报告

按任务倒序维护。每条记录保留当时的代码基线、验证范围和未完成项。协作规则见 [AGENTS.md](../AGENTS.md)。本地工作区的变更只有推送到对应分支后才可由 GitHub 读取。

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
