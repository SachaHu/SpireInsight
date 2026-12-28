# SpireInsight · 0.2.0-alpha.8-dev

面向《杀戮尖塔》铁甲战士的决策研究工具。游戏内助手提供建议与中文追问，离线工作台支持复盘、比较起手和反事实试算。助手不会替玩家操作游戏。

- 从 [工作台说明](SpireInsight/README.md) 和 [游戏接入](SpireInsight/LIVE.md) 开始。这里提供源码和可复用的研究样例。Windows 启动器需要另行准备 Python 环境、Apotheosis、模型与游戏依赖。
- [AI 教练](SpireInsight/COACH.md) 支持 F6 侧栏、中文输入和鼠标发送。模型请求需要玩家主动发送，可能产生费用。每次提问至多调用模型 3 次、本地工具 2 次。
- [评测说明](SpireInsight/COACH_EVAL.md) 列出开发样例和留出样例。短程推演只用于比较已观测指标。

请将服务商配置保存在本地 `private/coach.local.json`。仓库仅包含[空配置示例](SpireInsight/coach.example.json)。存档、聊天记录、私人实验报告、模型权重和编译产物不随源码分发。文档内指向 `private/` 的链接只适用于已生成相应文件的本机。

## Apotheosis 本地实验与开源调研

## 立项判断

建议做铁甲战士的单项决策实验室。首个场景是篝火休息、升级与局面改变。最值得研究的是玩家能否得到有适用范围、可在相邻局面检验的判断依据。直接给每个选项显示胜率、画曲线、写回放已经有开源实现。

## 现有能力

| 项目 | 已能做到 | 仍需区分 |
|---|---|---|
| [官方 Advisor](https://github.com/StS-Apotheosis/Apotheosis/blob/v1.8.1/python/sts_bridge/advisor.py) 与 [winif](https://github.com/StS-Apotheosis/Apotheosis/blob/v1.8.1/python/sts_bridge/winif.py) | 策略建议、备选概率、共享重采样世界的动作后胜率估计，记录玩家操作 | 贪心推荐与胜率排序可能不一致。通常推演至下一可估值节点，由 W/V 估计结局。异步估值可能来不及写入 |
| [官方 summary](https://github.com/StS-Apotheosis/Apotheosis/blob/v1.8.1/python/sts_bridge/summary.py)、[sts-trace](https://github.com/StS-Apotheosis/sts-trace) | 按房间摘要，凭种子和操作重演，导出状态 | 同一游戏版本和记录充分性决定可复现性 |
| [Greedy5M](https://huggingface.co/datasets/StS-Apotheosis/Greedy5M-001)、[社区十万局](https://github.com/Chyn1231/apotheosis-ironclad-a20-100k) | 策略轨迹、候选偏好、聚合分析 | 官方 Greedy5M 为贪心模型数据，不含完整搜索各分支的对照结局 |
| [Steam Advisor](https://github.com/yuegu7800/Apotheosis-Steam-Advisor) | 铁甲沿用上游，中文面板、接管、局势变化 | 其余角色的规则推演不能套用铁甲模型成绩 |
| [一代 Spire Coach](https://github.com/petudesign/StS1-Decision-Review) | 手写规则教学，能指出施加易伤与打击的顺序错误 | 规则覆盖有限，未见接入本模型 |
| [二代 spire-mentor](https://github.com/tfriedel/spire-mentor) | 分支回退、搜索树、失误定位、成对模拟 | 不同游戏和模型，适合作交互对照 |

核查范围为公开代码与说明，未逐个安装社区产品。关于完整同模型教学工具的空白属于本轮检索判断。

## 运行与复现

工作区中的 [Apotheosis v1.8.1](https://github.com/StS-Apotheosis/Apotheosis/tree/v1.8.1) 来自官方标签 ZIP，未改动上游代码。Windows x64，Python 3.14，NumPy 2.5.5，self-sts-engine 1.8.1。使用项目独立 .venv 和 CPU。模型文件 models/pi3c10/agent.npz 的本机 SHA256 为 C2013B6A9F78F9AE303B4F5D781064C20A7915CAA0CBE88C8F6D22EFF7F91A65。

在本目录 PowerShell 顺序运行以下命令。第一步和第二步会分别重写对应的 JSON。

~~~powershell
.venv/Scripts/python.exe experiment.py
.venv/Scripts/python.exe full_pair.py
.venv/Scripts/python.exe upgrades.py
.venv/Scripts/python.exe report.py
~~~

- [交互报告](campfire.html) 直接打开即可，不依赖网络。
- [experiment.py](experiment.py) 从种子 42 的 A20H 开局用 pi3c10 选择 92 步，在第一幕第 7 层篝火复制局面。结果见 [experiment.json](experiment.json)。sweep 每行依次为动作编号、休息概率、升级概率。207 休息，208 升级。variants 分别在 40 血时单独改变震荡波。检查原始观察未污染。
- [full_pair.py](full_pair.py) 重放上述前缀并使用同一重采样种子 101，检查第 8 层血量与短推演一致，继续至结局。见 [full-pair.json](full-pair.json)。entry_hp 是各层首次记录时的血量，第 8 层从战后奖励页开始。
- 引擎的 [编辑接口](https://github.com/StS-Apotheosis/Apotheosis/blob/v1.8.1/crates/sts-py/src/env_episode.rs) 有阶段限制。这里的生命和牌组修改发生在战斗外。不能据此推断能随意重建缺少 RNG 和动作历史的截图，也未验证任意遗物增删。

## 证据边界

40 血是从实际 73 血篝火编辑得到的假设局面。一个单位的变化只在这份牌组和局面中产生翻转。策略偏好只反映模型行为。比较 16 组下一战结果时先在同一状态重采样，再复制，避免用真实未来信息。路径分叉后可能消耗不同次数的随机数。首组两条路线最后都赢，不能外推胜率或内部推理。未使用完整搜索、Steam、游戏 Mod、云端模型或付费 API。

建议扩展到独立留出的一批篝火，逐一比较血量阈值、升级选择与药水条件。先证明干预后方向可重复，再提供玩家可验证的教学结论。对近似等价或不稳定的局面保留不确定性。

补充对照见 [upgrades.py](upgrades.py) 与 [逐点数据](upgrades.json)。在原始牌组逐一提前升级 9 种可升级牌，各自重新扫描 75 个血量，翻转点为 38 至 44。原牌组只需从 40 变为 41 即翻转。

## 模型一致性
使用项目内置的 8339 条参考输入执行官方校验，退出码 0。此校验检验动作、掩码和数值容差，不衡量模型的游戏胜率。可独立复跑：

~~~powershell
$env:PYTHONPATH="Apotheosis-1.8.1/python"
$env:OPENBLAS_NUM_THREADS="1"
.venv/Scripts/python.exe -m sts_bridge.net Apotheosis-1.8.1/models/pi3c10
~~~
