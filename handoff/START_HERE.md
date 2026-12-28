# SpireInsight 续作交接 · 2026-12-27

新对话请复制 [PROMPTS.md 第一段](PROMPTS.md)。只读本文到「历史资料」前，再读 [STATUS.md](../SpireInsight/STATUS.md) 到「历史批次」前即可恢复。其余文档按需查阅。新用户指令、实际工作树和最新验证优先于历史计划。

## 从哪里接手

- 当前版本 0.2.0-alpha.8-dev，见 [STATUS.md 最新断点](../SpireInsight/STATUS.md) 和 [评测说明](../SpireInsight/COACH_EVAL.md)。已完成三题 Flash 实测。以下历史基线和本机台账仅供追溯，私人实验记录不随仓库分发。

- Windows 工作区位于项目根目录，现有仓库 dev/coach-input，本机试用 0.2.0-alpha.4，上版基线 8f07afe。**运行环境、模型和私人数据仅保存在本地**。禁止重新初始化、清理、重置或覆盖这些成果。先只读核对 git status -sb -uall、git log -3 --oneline、现有产物及 agent-monitor/spirelive 台账，最近 coachfix4/paging 已验收。不要从 HEAD 另起工作区丢失改动。
- 工作台 AI 教练见 [COACH.md](../SpireInsight/COACH.md)。菜单 6 是本机私密配置入口，禁止读取密钥。配置已测试。Steam 侧栏 F6 打开，可直接点击输入中文、点击发送。原 F2 预填、F5 发送保留。未启动游戏，等待玩家核对真实拼音候选窗与全屏鼠标位置。上次使用内置 #92 的自主分析已发 2 次真实请求，勿重发。
- rc.3 通过本机 Python 后台镜像比较两种打法，已核实旧局 10 个战斗分歧，另 2 个敌阵不符。见 private/rc3-examples.html。本地建议保留。
- M1 纯建议助手已构建，隔离安装与撤销通过。Steam 依赖已就位，助手已升级至 1.2.2。F7 解释、深入、简洁，F8 显隐。此前已取得铁甲战士真实记录。用户选择自己启动新版，待验证实机面板、快捷键和局后联动。见 [LIVE.md](../SpireInsight/LIVE.md)。Steam 适配引擎 1.6.0+steam.1 与离线 1.8.1 数据链不同。
- M2–M4 离线可用。真实 Apotheosis pi3c10，铁甲战士 A20H。用 [start.cmd](../SpireInsight/start.cmd) 打开工作台。展示局 42 共 1,375 步、28 条研究笔记、630 个资源持平诊断。其他局有独立的分级、关键分歧、盲题及复算，不能套用展示局笔记。导入格式见 [README](../SpireInsight/README.md)。未使用付费大模型。
- 两个本机样例均为离线实验。private/guide43/open.cmd 是独立模型通关局，#158 两种升级的战后生命差 −1、+5、−1。private/guide7249/open.cmd 是主动偏离 7 次的自定义阵亡局，#14 跳过对比金刚臂为 +2、0、+5。均为记录动作减替代动作。模型偏好、价值估计、样本终局分别报告，不能从少数世界推断胜率或因果规律。

## 最新断点与后续方向

1. 延长统计已统一，展示局 42 为 57/69，43 为 53/69，7249 为 12/18。7249 #62 跨层的 −22 无效，#5 节点不同。旧 coach.json.gz 保留历史值，读取工作台 guide.extended 或 CLI 的 alignment。缺严格证据不相减。见 [HORIZON](../SpireInsight/HORIZON.md)。
2. 注意 coach.legacy_versions 复核旧版源码摘要。变更 timeline.py、batch.py 或其他签名输入前，先检查旧报告兼容。备份在 private/pre-align-20261227-112237，后续快照见 private/post-align-*。不要用旧快照覆盖工作树。
3. 本机试用入口为 SpireInsight/trial.cmd。先核对玩家反馈和真实游戏日志。离线可深化跨战构筑、路线风险与多回合协同，使用独立留出与反例。

## 验证与限制

新版 Python 111/111 通过，见 private/rc2-full.log。上版 Node 两项通过，本机 HTTP 复算通过。日志在 private/strict-final.log、private/strict-43.log、private/strict-7249.log。Edge 自动化 browser.mjs 已通过。以下命令在仓库根目录按需执行，后四项依赖本机已有数据。

~~~powershell
.venv/Scripts/python.exe -X utf8 -m unittest discover -s SpireInsight -t . -v
node SpireInsight/test_notes.mjs
node SpireInsight/test_import.mjs private/guide43 private/guide7249
.venv/Scripts/python.exe -X utf8 -m SpireInsight.check_import --directory private/guide43
.venv/Scripts/python.exe -X utf8 -m SpireInsight.check_import --directory private/guide7249
~~~

沿用最近授权范围，除非用户在新会话明确调整。允许按需请求权限和使用 Computer Use。用户决定自行继续游戏，不代为启动或操作对局。提交前审查范围，排除 private、存档、游戏文件、权重、凭据和台账。禁止自动代打、覆盖存档、外发数据、付费、推送、发布和进入 M5。

遵循适用 AGENTS.md。主会话负责取舍与最终验收，简单执行优先 Luna，关键独立复核优先 Sol，复杂排查按需 Astra。只记录实际派单，状态不明先查，不使用 Dot。用户希望只在实质阻塞、需要决定或完成时重点汇报。

## 历史资料

以下为最初原型和立项记录，阶段状态已过期。旧任务单仅作背景。
| 需要查什么 | 入口 |
|---|---|
| 产品目标、与 Steam Advisor 的分工、交付顺序 | [产品与架构](PRODUCT.md) |
| 首阶段的技术路线、测试与验收条件 | [M1 真实局面重放](M1.md) |
| 每个阶段的模型、思考强度与可复制任务单 | [会话提示词](PROMPTS.md) |
| 上游来源、许可证、复现实验命令 | [原始研究记录](../README.md) |
| 已经可以展示的真实模型实验 | [离线交互报告](../campfire.html) |

## 已有成果

工作区根目录已经初始化本地 Git 仓库，初始基线为 9cd30c0。官方源码来自标签 ZIP，位置为 `Apotheosis-1.8.1/`。使用 `.venv/Scripts/python.exe`，Windows x64、Python 3.14、NumPy 2.5.5、self-sts-engine 1.8.1。模型为 pi3c10，已用 CPU 通过上游 8339 条输入的一致性校验。上游报告的完整搜索击心率 98% 未在本机复测。本机实验均使用贪心策略。

| 证据 | 已验证的行为 |
|---|---|
| [实验脚本](../experiment.py) · [原始数据](../experiment.json) | 种子 42，从头执行 92 次动作到第一幕第 7 层篝火，原始 73/75 血、16 张牌。复制改成 40 血后休息偏好 56.18%，41 血时升级偏好 62.57%。 |
| [逐牌对照](../upgrades.py) · [数据](../upgrades.json) | 9 种牌各扫 75 档血量。提前升级防御时 38 血开始选升级，提前升级震荡波时为 44 血。 |
| [整局分支](../full_pair.py) · [数据](../full-pair.json) | 40 血下 16 对随机世界的第 8 层战后血量，休息比升级平均高 21.5625 点。仅第 101 号世界续跑到终局，两个分支均胜。 |

这些文件是合成实验基线。40 血是人工编辑值，不能标成真人实战。策略概率表示模型选择偏好，候选击心率是价值估计，终局结果是样本。展示时分别标注。一个局面的翻转点无法推广到所有篝火。

## 立项时尚未完成

尚未创建远端 Fork、启动真实 Steam 实验、验证普通存档可否完整恢复、处理跨版本映射、实现 Web 工作台或调用讲解模型。上次检查时，Steam 默认库只有旧存档和配置，缺少一代游戏本体和安装清单。运行时重新探测。不要把上游说明当成本地实机验收。

使用同一 Git 仓库下的子目录 `SpireInsight/` 存放原创代码。单独放第三方工作副本，沿用现有离线环境。不要在工作区根目录直接全量提交，避免带入虚拟环境、压缩包、权重、台账和玩家记录。已有实验脚本会覆盖同名 JSON，验证时使用副本或新输出目录。

## 跨会话续作

在主项目维护 `SpireInsight/STATUS.md`，每次到可验收节点更新以下字段。下一轮优先读取最新状态，再核对实际工作树、运行产物和任务台账。新证据优先于本文的初始状态。

~~~text
阶段与日期 / 工作树与提交 / 实际加载的引擎、模型、模组版本
改动文件 / 运行命令 / 产物路径 / 通过与失败的测试
离线验证 / Steam 实机验证 / 未验证项
当前阻塞与下一条可执行命令 / 已作出的用户决策
~~~
