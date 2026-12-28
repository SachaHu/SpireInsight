# Steam 建议日志与中文复盘

纯建议 worker 将日志写到 `<Steam Advisor 副本>/steam-advisor/records/`。每次接入对局建立独立的 NDJSON 文件。中断后接回同一局也会建立新文件，可按开始时间和首个可见楼层定位。库内的协议测试默认标记为 `steam-protocol-fixture`；实际 Steam worker 显式声明 `steam-game`。

在工作区根目录指定一份日志，生成可双击打开的中文 HTML。省略输出路径时，HTML 位于日志旁边。已有报告会保留。

```powershell
$py = '.venv/Scripts/python.exe'
& $py -X utf8 -m SpireInsight.journal_view '<记录目录>/<对局>.ndjson'
& $py -X utf8 -m unittest SpireInsight.test_journal -v
```

HTML 汇总当时观察到的分幕血量、楼层和主牌组变化，列出建议与推定操作分歧，并可展开逐决策信息、模型候选输入和条件胜率估值。正文仅用本地数据，字符串转义，页面禁止执行脚本和加载外部资源。该命令也可用于未完成日志，末尾被进程中断的半行会显示提示。

## 接入独立副本

在 Steam Advisor 1.1.0 的 `live.py` 内、`capture_steam.attach` 调用之后加入以下代码。前者继续生成既有的篝火重演包。

```python
from SpireInsight import journal
journal.attach(BASE, BASE / "steam-advisor" / "records", source_kind="steam-game")
```

日志钩子只包裹现有的建议、操作推定、同步状态与 worker 生命周期回调。写入失败会在标准错误流输出简短诊断，建议器照常运行。配置隔离与 Steam 操作拦截由纯建议启动器处理。

## 证据口径

- 决策由 `Advisor.recommend` 提供。行动前局面采集自这一时点的协议消息，包含幕、楼层、血量、金币、牌组、遗物、药水、当时给出的选择标签、部分战斗手牌与敌方意图。日志使用字段白名单，省略种子、RNG、卡牌 UUID、抽牌堆顺序、存档原文和安装路径。
- `Advisor.played` 依据后发协议状态反推执行过的输入。未观测的决策、同一报告内合并的操作、从中途接入、失同步和退出都可能留下缺口。多解或合并上报的操作标为一致性未知，排除于分歧统计。可比较时同时核对动作 ID 与具体引擎输入，因此不同索引选择同名副本也可能标为分歧。
- 候选覆盖顾问交给策略的未遮罩输入。页面展示顾问选项的四位小数策略权重和推定动作回调时已返回的条件估值及样本数。策略权重表示选择偏好。异步估值可能在真实点击之后、回调之前到达，或来不及返回。只有 worker 返回的成功终局才显示胜负。
- 终局和分幕资源可用于描述实际观测轨迹。反事实需要可重演的节点。篝火可按幕、楼层、上游决策序号与记录时间定位同局的伴随包，随后按 [STEAM.md](STEAM.md) 执行 `capture import --source steam`、`replay` 或 `intervene`。全局日志没有重建任意节点的镜像前缀。
- 上游 `messages.ndjson` 保存原始协议消息，可能包含种子、RNG 与重建游戏状态所需的数据。原始日志与篝火伴随包均留在本机私人目录。
- 已执行真实协议实现和本地模型的自动化测试。测试替身在第 7 层篝火选择休息，建议器建议升级，状态与篝火伴随记录对齐。真人点击、Steam 实际加载、断线重接和画面显示仍待实机验收。
