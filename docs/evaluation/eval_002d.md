# EVAL-002D 本地人工核验手册

[评分规则和实验协议](eval_003a.md) · [原预实验](eval_002b.md) · [执行报告](../CODEX_REPORT.md)

## 管理员启动

项目根目录 PowerShell，使用已有虚拟环境、FFmpeg、ffprobe 和浏览器。无需 Docker、在线陪看服务或模型。所有目录名均相对 `experiments/family/runs/`。下列为本次可用的空白副本，其他中间目录不要混用。每次重新制作会获得新编号。

~~~powershell
$py = ".venv\Scripts\python.exe"
$quality = "20261230_233618_276217_quality"
$diagnostic = "20261230_234614_490074_diagnostic"
$label = "20261230_233619_982155_label"
$pair = "20261230_234638_083106_pair"
& $py -m src.eval.family.review serve $quality
~~~

按提示设置本次访问口令，至少 10 字符。浏览器打开 [本地工作台](http://127.0.0.1:8765/)，输入口令。切换副本先 Ctrl+C，再以相同命令替换最后一个参数。端口冲突可加 `--port 8766`，使用对应的 127.0.0.1 地址。不要在两个进程中同时打开同一个副本。管理员离线操作前先停 Web 服务。

- 每名评委独立运行下列 make 命令或使用一套未使用过的空白副本。终端打印新目录。原运行目录、私有映射、旧表副本、草稿、导出和分歧表只能由管理员读取。只给评委本机浏览器，使用受限系统账户或现场监督，禁止共享运行目录、端口转发和第三方插件。程序不防有权访问磁盘的管理员。每次换人停止进程，关闭标签页，重新设置不同口令。
- 原始运行 `EVAL-002A_real_ad0f6b121ecf83a1`、冻结 `20261230_034117_893104_ablation`、原标签及项目材料须在原位置。make 先核验原实验并另写分析。映射、凭据、原片、评分表不进 Git。评委网页只能访问当前副本的随机编号和公开内容，回答中的开发集路径前缀会去除。诊断原文保留在本机管理员文件中。
- 先做质量盲评，锁定后再看诊断和同输入对照，减少截断状态、成对展示给评分带来的暗示。标签争议建议另请未接触方法表现的复核者独立完成。

~~~powershell
& $py -m src.eval.family.review audit
& $py -m src.eval.family.review make quality
& $py -m src.eval.family.review make diagnostic
& $py -m src.eval.family.review make label
& $py -m src.eval.family.review make pair
~~~

## 评委操作

1. 查看问题、历史、参考要点或禁透说明。先核对问题允许看到的时间。点击播放会按需转成最长 32 秒的本地 360p 片段，服务端将上限裁到发问进度。原片可在本机按授权复核，页面不能访问全片文件。音视频编码和浏览器回放有帧级误差，临界点请标记争议。
2. 拖动定位条，或在左侧输入起止秒数后定位、区间循环。可切换倍速、前后 0.5 秒，焦点在页面空白处时空格播放或暂停。核实说话人、画面、先后顺序。引用为单点时照录表述，再记录实际核验区间。
3. 质量页逐项选择，每个事实用“添加结论”单列，即使没有引用也要列。逐段在左侧设置区间，右侧加入并回放。核对各段合起来能否支持该结论。填写总理由和逐结论说明。失败占位直接完成，不录质量分。
4. Ctrl+S 暂存。Alt+左右键切题，修改会先暂存。浏览器刷新后再登录，用匿名编号查找。版本冲突时保留未保存文字并刷新核对。未完成、已完成、待裁决可筛选。需要复核的记录填理由并标为待裁决，保留阶段导出，在核对后完成。无法判定就保持待裁决，不要为锁定而猜测。
5. 诊断页可以只看 8 条截断，但锁定前须完成 60 条。管理员先依据原标签在 `point_rubric.csv` 的独立工作副本拆分编号和原子事实，不参考回答。评委逐点复制统一文本，标记回答是否有据覆盖。相同问题三份拆分必须一致。无正向要点可留空列表。导出 `truncation_diagnostics.csv`。同输入页对 7 对文本判断一致、部分一致或不同，截断只比较已有文字。
6. 争议页包含 S1 Q03、Q06、Q10 和 S2 Q06、Q07、Q09、Q10。按问题和已有区间回放，未给区间时手工定位。填不同解释、复核区间、意见、依据、人员代号和版本。导出 `label_adjudication.csv`，保留原标签。争议排除统计预先排除全部七题，不自动采用裁决改写真值。

## 锁定与汇总

~~~powershell
& $py -m src.eval.family.review export $quality
& $py -m src.eval.family.review lock $quality
& $py -m src.eval.family.review export $quality
$second = Read-Host "第二位评委已完成的同类副本目录名"
& $py -m src.eval.family.review lock $second
& $py -m src.eval.family.review compare $quality $second
~~~

未锁定导出仅用于检查进度。锁定校验完成状态及全部字段，之后不可再编辑。每次 export 都输出新目录。管理员按 `source.json` 回溯到副本。保留 `extended.json`、原副本、`statistics.json` 和兼容性说明。其他任务类型同样操作，作者和标签页主要看 CSV。不要把质量、诊断或不同题集混在一起比较。

比较输出 `agreement.json` 和 `disputes.json`。不比较总理由措辞，结论内容、逐条说明或区间差异也列入复核。存在分歧时，在 `resolution.json` 取 folder。独立裁决者只看新匿名材料。下列命令仅在存在分歧时执行。

~~~powershell
$r = Read-Host "裁决副本目录名"
& $py -m src.eval.family.review serve $r
& $py -m src.eval.family.review lock $r
& $py -m src.eval.family.review merge $r
$final = Read-Host "merge 输出的 final 目录名"
& $py -m src.eval.family.review export $final
~~~

合并用首份已锁定结果和争议重评生成完整锁定副本，不覆盖任一原稿。若无分歧，可直接导出首份锁定副本。单人复评时记录日期，建议间隔 7–14 天后执行以下命令。工具重排全部题目并清空新副本评分，间隔由管理员控制。报告为评委内稳定性。

~~~powershell
& $py -m src.eval.family.review repeat $quality
$again = Read-Host "repeat 输出的副本目录名"
& $py -m src.eval.family.review serve $again
& $py -m src.eval.family.review lock $again
& $py -m src.eval.family.review compare $quality $again --repeat
~~~
