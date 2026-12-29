# VideoLens 开发执行报告

按任务倒序维护。每条记录保留当时的代码基线、验证范围和未完成项。协作规则见 [AGENTS.md](../AGENTS.md)。本地工作区的变更只有推送到对应分支后才可由 GitHub 读取。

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
