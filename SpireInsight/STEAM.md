# M1 篝火采集与重放

**当前安装请按 [LIVE.md](LIVE.md) 操作。** 下文保留初期基线与上游协议说明。工坊三项依赖已于后续续作下载，纯建议 worker 已集成采集、日志与分歧重放。无需手工修改 live.py。旧版三行挂钩缺少唯一输入证明，当前真实模式会拒绝据此签发已确认的篝火记录。

离线基线和 Steam Advisor 1.1.0 的合成消息链均已走通。真人 Steam 篝火待验。本机只读探测到 Steam App 646570 build `10180494`，游戏 JAR 的 SHA-256 是 `cfad868ac8d65a88e71a0bf096fb09f78811e553effe0787c5309a655e081673`。该库没有对应的 Workshop 模组目录，未见可用于验收的已加载模组和真人节点。没有启动游戏或修改存档。

## 离线复现

在工作区根目录用 PowerShell 运行。选择新的输出文件名可以保留上次结果。

```powershell
$py = '.venv/Scripts/python.exe'
& $py -m SpireInsight.capture import experiment.json private/m1-repro.json
& $py -m SpireInsight.capture replay private/m1-repro.json act1-floor7-campfire
& $py -m SpireInsight.capture intervene private/m1-repro.json act1-floor7-campfire --hp 40 --world 101 --steps 16
& $py -m SpireInsight.capture intervene private/m1-repro.json act1-floor7-campfire --hp 41 --world 101 --steps 16
& $py -m unittest SpireInsight.test_capture -v
```

真实 pi3c10 模型在本地 1.8.1 模拟器重演 92 步，重建第 7 层篝火的 73/75 血、16 张牌。重放与导入时输出的最大概率和 logits 误差均为 0。40 血首选休息，概率约 56.18%。41 血首选升级，概率约 62.57%。采集时的独立参照来自原型的 `experiment.json`，覆盖状态标量、牌组和休息与升级的偏好。完整分布和逐步摘要由本次导入生成，供之后的进程独立重建对照。

同一编号的重采样在两个副本上开始。干预记录原始和修改后策略、执行动作、到达的层数和血量，以及终局、引擎收尾或步数上限。比较快照摘要、RNG 流、牌组与策略分布，确认原节点未变。重采样在继续模拟前完成。记录里的实际随机流只用于重放，策略推理输入是引擎观察。

## Steam Advisor 消息链

| 证据 | 实际路径与作用 |
| --- | --- |
| 游戏消息 | Java Bridge 将状态和局内按键模式写入 CommunicationMod 消息。`SteamSupport.java` 启动 `steam-advisor/live.py`。该 Python 进程调用 `agent.run_shadow`，跟随游戏已有一局，按消息计算规则配置及当前技能与牌池解锁情况。 |
| 选择时点 | `agent.py` 的人工跟随循环先确认游戏消息与模拟器副本同处一个决策，再调用 `Advisor.recommend`。后续状态由候选输入试演，找到解释玩家动作的输入后调用 `Advisor.played`。捕获的动作是顾问从状态变化推定的已确认输入。 |
| 现有日志 | `live.py` 的 `make_job` 设置 `advisor=True` 和独立的 `out`。它调用原 `advisor.from_job`，因此 Steam 模式启用 `advisor.ndjson`。单行在动作发生时写入，包含动作、推荐选项及四位小数的概率。异步估值只有实际及时返回才出现在选项中。 |
| 恢复数据 | 顾问现有的估值 worker 通过 `estimate.snapshot` 与 `estimate.Mirror` 同步。镜像记录包含种子之外的 RNG 修正、卡牌代价修正、战斗清理截断、Courier 覆盖和玩家的非掩码或替代输入。重新同步后携带最近一次采用的状态、extras 和 hints，并从该基点记录局部前缀。1.8.1 把 worker 镜像逻辑移到了 `mirror.py`。 |

源码入口为 [Steam Advisor 1.1.0 TESTS](https://github.com/yuegu7800/Apotheosis-Steam-Advisor/blob/steam-v1.1.0/steam-advisor/TESTS.md)、[Steam worker](https://github.com/yuegu7800/Apotheosis-Steam-Advisor/blob/steam-v1.1.0/steam-advisor/live.py)、[Agent](https://github.com/yuegu7800/Apotheosis-Steam-Advisor/blob/steam-v1.1.0/python/sts_bridge/agent.py)、[Advisor 实现](https://github.com/yuegu7800/Apotheosis-Steam-Advisor/blob/steam-v1.1.0/python/sts_bridge/advisor.py)、[Steam 版同步器](https://github.com/yuegu7800/Apotheosis-Steam-Advisor/blob/steam-v1.1.0/python/sts_bridge/estimate.py)与[上游 1.8.1 mirror](https://github.com/StS-Apotheosis/Apotheosis/blob/v1.8.1/python/sts_bridge/mirror.py)。

| 字段 | 已有、可导出或需要补采 | 缺失的后果 |
| --- | --- | --- |
| 血量、牌组升级、遗物、药水、位置、营火选项 | 从决策前消息提取。牌组保留顺序与同名副本，使用 ID、升级次数和 `misc`。带位置的版本 24 Protocol 可逐项比对引擎观察。 | 缺任一必需字段则放弃该节点，原因进入 worker 错误日志。 |
| 真实玩家输入 | 从 `played` 取得推定动作、引擎输入与标签。只在同一条建议随后收到动作时写伴随文件。 | 未确认动作、自动接管或退出时没有该决策的完整伴随文件。 |
| 精确 logits、分布及动作掩码 | 现有日志只有选项及舍入结果。采集点从顾问工作参数核对实际模型目录，用同一个顾问网络、同一个决策观察另跑一次完整前向，核对首选和已显示概率。保留引擎合法输入、向游戏的命令译码与模型掩码。 | 仅凭日志无法验证完整分布。掩码排除的合法输入仍单独可见，例如丢弃药水。 |
| 重放前缀及修正 | 同步时已在内存，伴随文件保存该时点的镜像、配置、种子以及摘要。使用 Steam 附带的镜像重建，并核对随机流、观察、输入与策略。 | 缺修正列表或采用基点会报错。损坏前缀优先诊断动作位置。仅在节点比较发现的状态差异没有更早步骤的观测参照。 |
| 异步估值 | 动作发生时读取仍属于该建议的估值状态及已返回值。保留未开始、等待中和已收到结果。 | 缺失值保持空。显示估值的精度沿用原顾问。 |

概率按合法动作对 float64 执行 softmax，logits 取模型的原始 float32 输出。重放的绝对误差阈值为概率 `1e-6`、logits `1e-5`。阈值用于同轮相同原生引擎、模型文件、推理实现和 NumPy 版本的重复计算，远严于顾问日志的小数位精度。

逐项核对命令索引及 `screen_state.rest_options` 的语义和顺序。若 `choice_list` 给出已知的内建标识，也逐项比较其位置。本地化标签原样保留，仅检查数量、重复及其中可辨识的标识。

## 同版本复现与兼容性

公共源码版本钉在 `steam-v1.1.0` 的提交 `0f65a8b180a90283f22385a427b6376059a967ca`。发布 wheel 的 SHA-256 为 `ca849543a7f35886041fdc8e67339c2608678cc88aab49e48e264d399a16ed76`。在 Python 3.14 和 NumPy 2.5.5 的本地运行中从该 wheel 加载 `self-sts-engine 1.6.0+steam.1`。离线 1.8.1 环境的包没有被覆盖。

```powershell
$py = '.venv/Scripts/python.exe'
$fork = 'private/steam-advisor-1.1.0'
git -c core.autocrlf=false clone --depth 1 --branch steam-v1.1.0 https://github.com/yuegu7800/Apotheosis-Steam-Advisor.git $fork
$wheel = (Get-ChildItem "$fork/engine/wheels/self_sts_engine-1.6.0+steam.1*.whl").FullName
& $py -m pip --disable-pip-version-check install --no-deps --no-index --target private/steam-runtime $wheel
$env:PYTHONPATH = (Resolve-Path private/steam-runtime).Path
$fixture = 'private/m1-steam-repro'
$record = & $py -X utf8 -m SpireInsight.capture_steam $fork $fixture
& $py -X utf8 -m SpireInsight.capture --repo $fork import $record "$fixture/imported.json" --source steam
& $py -X utf8 -m SpireInsight.capture --repo $fork replay "$fixture/imported.json" act1-floor7-decision92
& $py -X utf8 -m SpireInsight.capture --repo $fork intervene "$fixture/imported.json" act1-floor7-decision92 --hp 40 --world 101 --steps 16
Remove-Item Env:PYTHONPATH
```

报告的 `steam-protocol-fixture` 用该版本的 `FakeGame`、`agent.run_shadow` 和原顾问日志流程，独立模拟游戏发送的消息。从第 92 个决策提取 map `[3,6]`、73/75 血、16 张牌、遗物和药水，操作索引 207、208、209 对应休息、升级、回忆。人类替身选择休息 207，顾问建议升级 208。另起进程导入、重放并对照消息字段，策略最大概率和 logits 误差均为 0。改至 40 血后首选休息 207，原节点保持一致。实机日志和实际模组加载仍待验证。

Steam 版和 1.8.1 的 `agent.npz` SHA-256 均为 `c2013b6a9f78f9ae303b4f5d781064c20a7915caa0cbe88c8f6d22eff7f91a65`。`agent.json` 解析后的键和值相同，原始字节 SHA-256 分别为 `17555d0c05f34f18102cd715620756f775a531eaccc4a38ed9d8b30a7c4b14d5` 和 `226ba17115712bf5419be34117cd9790858f21f42f86ebe576f33b794f029cfd`。两次本地模拟在这个篝火给出相同动作映射、掩码和分布。观察结构开局即有差异，schema 标量为 513 与 515，powers 的列数为 8 与 10，relics 为 6 与 9。两套原生引擎与顾问推理代码摘要不同，Steam 模式还依据玩家解锁项目构造内容掩码。CLI 对同一份 Steam 伴随记录在 1.8.1 进程内明确报版本不匹配。跨版本的完整轨迹和真实状态兼容性仍待验证。

## 原始挂钩说明（历史记录，已由纯建议构建替代）

在可运行的独立 Steam Advisor 1.1.0 工作副本内，先核对实际加载的游戏、ModTheSpire、BaseMod、CommunicationMod 和 Advisor JAR。准备私有 JSON 清单，含 `game`、`modthespire`、`basemod`、`communicationmod`、`advisor_jar` 五个键，每项只保存 `version` 与 `sha256`。版本和摘要取实际加载的文件。消息另提供 Bridge Protocol、CommunicationMod 和语言字段。源标签的 `ApotheosisSteam.jar` 摘要为 `361dd6cca2f6fad6c2a651fcedaf0c6ec34908390b598299363143d106650eeb`。

在该副本的 `steam-advisor/live.py` 中，加入以下三行到 `advisor.from_job=live_advisor` 之后。Steam worker 通过 `-I` 启动，需显式加入本仓库位置。将下列占位符设为本机路径，捕获文件夹和清单都放在被忽略的私人目录里。该钩子使用现有的建议和动作回调。

```python
sys.path.insert(0, str(Path(r"<工作区>")))
from SpireInsight.capture_steam import attach
attach(BASE, Path(r"<工作区>/private/steam-captures"), source_manifest=Path(r"<工作区>/private/steam-install.json"))
```

在隔离配置里进入铁甲战士的篝火，保持手动模式直到做出决策，退出采集进程。用该 Steam 副本相同的 Python 环境在工作区根目录运行 `SpireInsight.capture --repo <副本> import <伴随文件> <新重放包> --source steam`。随后以 JSON 的 `node.id` 运行同样的 `replay` 和 `intervene` 命令。检查游戏和模拟器字段、掩码、首选及误差，再用新一轮重放确认干预隔离。真人恢复需要包含可重建的局部前缀。伴随文件可能含私人种子、采用基点和 RNG 数据，留在本机私有目录。
源版策略另跑了 8,339 条参考输入，复查 sts_bridge.net.passed 返回 True，本机报告 private/m1-steam-pi3c10-parity.log。采集端通过锁定摘要的 Steam translate.to_command 校验篝火选项、丢弃及使用药水命令，回归包含可使用鲜血药水的节点。
