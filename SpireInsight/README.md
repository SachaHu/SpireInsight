# SpireInsight 本地工作台 · 0.2.0-alpha.8-dev

**[AI 教练](COACH.md)**　菜单 6 填写私人配置，菜单 2 的对局复盘选择 #92，点「问 AI 教练」。游戏内按 F6，点击侧栏底部输入框，直接打中文并点「发送」。也可 F2 预填、F5 发送。仅主动发送才调用服务商，可能计费。

**本机试用**　双击桌面「SpireInsight 试用版」或 [trial.cmd](trial.cmd)。菜单 1 打开 Steam 游戏库，2 打开离线工作台，3 生成真实局后复盘，4 查看策略笔记，5 检查安装，6 配置模型。此版依赖本机工作区、两套 Python 环境、模型及 Steam 工坊文件。

**逐决策导读**　打开「对局复盘」的「哪些判断值得复查？」。先看 #19 两种购买顺序是否真的排斥，再看 #1111 的短期生命差能否保持到战后。时间轴可以筛选能力部署、重点分歧、后来执行同名操作、终点不齐的步骤。覆盖口径、反例与复现见 [证据验收](GUIDE.md)。

**先判断**　双击 [start.cmd](start.cmd)，点顶部「先判断」或在工作台地址后加 `#practice`。先试 43 血走哪条路，再移除火焰药水重选。另两题比较消耗和格挡构筑、拿牌和跳过。选「证据不足」也能查看完整数据。更改条件会清空上次揭示。独立笔记 HTML 仅供阅读。

**游戏内看建议**　先读 [纯建议安装与验证](LIVE.md)。本机已升级纯建议助手，无需重复安装。使用 Steam 的「玩 With Mods」，选择 SpireInsight - Advice Only。中文铁甲战士先显示建议，再比较两种起手到下回合或战斗结束的结果。F7 在解释、深入、简洁之间循环，F8 切换显示，隐藏仍记录，退出模组版可停止记录。已有对局选「继续」，接入时可能需手动完成当前选择。用 [review-steam.cmd](review-steam.cmd) 在游戏外查看最新一次接入的建议和操作。新版实机画面待玩家验收。

**新研究**　打开 [独立策略笔记](../private/strategy-notebook.html) 或用启动器加载新版工作台，看 #4 的出牌顺序、#15 的震荡波三战与终局、#303 的诅咒代价和 #363 的消耗联动。复现和反例见 [实验记录](EXPERIMENTS.md)。旧服务占用 8765 时新版启动器可能另选本机端口，以打开的地址为准。

双击 [start.cmd](start.cmd) 后进入 [整局复盘](http://127.0.0.1:8765/#replay)。服务只绑定 127.0.0.1。工作区已备好依赖，使用本地权重，不要求登录 Steam。运行时保留命令窗口，结束时按 Ctrl+C。若同一报告已在默认端口运行，启动器会复用它。

## 从一场战斗读懂整局

打开复盘后可切换幕、点击生命曲线、展开逐场战斗，或用线索下的编号回到决策。时间轴支持直接输入步骤并按回车。编号从 0 开始。

- **#4**。邪教徒生命 54，三点能量。两个重采样世界中，先痛击再打击，敌方总生命依次为 46、37。先打击再痛击则为 48、40。对照事后重演的易伤变化与两条执行序列，检查多出的 3 点伤害。这里只比较下一回合。
- **#92**。73 血时首选升级，单独改为 36 血后转向休息。切到实验室逐点检查 40 和 41 血之间的边界。换牌组或换局后应重新验证。
- **#347、#356、#363**。从整局线索进入同一场战斗，检查黑暗之拥、无惧疼痛和重振精神的出牌顺序与消耗收益。共同出现只能提供待验证的配合假设。

打开每步证据可核对[动作与机制](DECISIONS.md)、[条件测试](ATTRIBUTION.md)和[整局资源变化](STRATEGY.md)。当时讲解仅使用可见状态与规则，事后重演和整局总结会用到后续记录。归因衡量模型对改动的敏感性，输入探针可能无法在游戏中实现。相同卡牌换位置也可能改变首选编号。

默认报告有 1375 步，80 步只有一个合法动作。其余各取一个替代动作，导入动作偏离首选时优先对比首选。每步两对共享世界，限 16 步，止于下一回合、战斗边界、地图或终局。资源差仅取同层、同回合、同类决策的可比样本，敌方生命还要求下一回合且阵容相同。另按幕和决策类型选取替代偏好最高的 23 步，各延长到战后或终局等停止条件，三对世界复用前两对。可在「进一步验证」换动作、调样本数和终点。重复实验使用固定世界序列。

## 复盘其他离线对局

在仓库根运行。新目录必须在根目录 private 下。任选生成新种子或导入完整动作，命令中给出的是不同输出目录。中断后用 --resume 复用已写入的时间轴与兼容检查点。批量推演可能耗时较长。

~~~powershell
.venv/Scripts/python.exe -X utf8 -m SpireInsight.runbook --seed 43 --directory private/run43
.venv/Scripts/python.exe -X utf8 -m SpireInsight.runbook --input private/moves.json --directory private/imported
.venv/Scripts/python.exe -X utf8 -m SpireInsight.runbook --resume --directory private/imported
.venv/Scripts/python.exe -m SpireInsight.server --review-dir private/imported --port 8766 --open
~~~

moves.json 只含 seed 与 actions。例子 `{"seed":42,"actions":[207,209,207,207,0,0,0,0,0]}` 是刻意结束回合直至阵亡的离线回归样例，用它启动 8766 后可运行 `node SpireInsight/browser_import.mjs`。seed 是非负 63 位整数，actions 包含 1 至 10,000 个整数动作，必须从开局一直执行到终局。仅支持离线 1.8.1 铁甲战士 A20H 和 pi3c10 策略允许的候选。部分引擎指令（如弃药 106）不在策略候选中。缺步、多步或不支持的动作会被拒绝。请勿直接传入 Steam 存档或实时助手日志。

导入后复盘与练习只使用本局证据。先看导读中的分歧，选择替代动作复算，再核对同一随机世界的路径和战后边界。实验室和策略研究仍使用各自的示例。服务运行时本机可通过 /coach 读取所选记录和报告，请只在可信设备上使用。

runbook 自动生成 `mechanisms.json`。附件缺失或失效时，复盘会提示并保留新报告内已核对的战后比较。旧版 `coach.json.gz` 原件保留历史统计，可能含跨楼层差值。工作台读取 `/coach` 的 `guide.extended`，缺少严格证据时不计算生命差。响应中 `report.archive_checksum` 标识原件，`report.checksum` 对应返回的报告视图。

用 `.venv/Scripts/python.exe -m SpireInsight.timeline compare 208 207 208 --pairs 1 --short` 可复现同层异路的例子。查看 `alignment.pairs` 中的排除原因。完成对数见 `summary.paired`，战后可比对数见 `summary.endpoint_hp.paired`，本例分别为 1 和 0。详见[延长实验口径](HORIZON.md)。

关闭旧服务，第一条命令单独重建附件，随后可重新启动。第二条命令用于有导读和可比较动作的记录，验证本机接口。

~~~powershell
.venv/Scripts/python.exe -X utf8 -m SpireInsight.import_guide --directory private/imported
.venv/Scripts/python.exe -X utf8 -m SpireInsight.check_import --directory private/imported
~~~

[当前实测结果与本机入口](STATUS.md) 中的 7249 是主动偏离模型的离线测试记录。可用以下命令生成输入文件，再用上面的 --input 导入新目录。已有同名输入时不会覆盖。

~~~powershell
.venv/Scripts/python.exe -X utf8 -m SpireInsight.check_import --fixture private/moves7249.json
~~~

随库 [coach.json.gz](coach.json.gz) 解压为 JSON，rows 按步骤编号索引，longer.results 保存延长实验。校验和用于发现文件损坏和版本错配。分析代码或时间轴变化后重跑 batch 并重启服务。局外讲解预留 Python 接口 `coach.lesson(row, planner=None)`，可传入接收事实字典并返回全部引用编号排序的回调，限制说明必须排最后。程序拒绝新增文本、跨步引用和遗漏事实。默认没有外部调用。

## 建议先试这三个问题

1. **哪一滴血改变了选择？** 在决策实验室点 40 和 41 血。提前升级震荡波，再看 41 血。点「用本机模型重新扫描」会重建第 92 步，逐点推理。点「恢复原局」回到未编辑的 73 血。原局面来自模型生成轨迹，40 血为人工设定。
2. **保存哪瓶药水更影响选择？** 打开策略研究，看 2008 的 41 血，切换「原牌组」与「清空药水」。用「重建局面并核对同血量对照」复核全部可用条件。向下看逐瓶实验，再点 2003、2010 和 1012 的反例。完整结果见 [研究报告](STUDY.md)、[主实验](study.json)、[逐瓶数据](factor.json)。
3. **偏好与终局是否一致？** 对局复盘可逐步重放种子 42。选中篝火、选牌或路线，对比两个候选。先试 1 对短推演，再改为整局。每个世界先重采样，再分别强制选择，之后沿用 pi3c10 贪心策略。参见 [复盘说明](REPLAY.md) 和 [完整时间轴](timeline.json)。

模型偏好看当前动作分布。击心估值看下一可估值节点的 W 或 V 网络。实测胜负需要实际跑至终局。战后血量差只取双方均有读数的世界，阵亡和缺失要另看。多次看到同一个估值不能视作多份独立证据。

## 本地运行与复现

以下命令的工作目录是仓库根。运行时采用 Python 标准库 HTTP 服务、原生浏览器脚本和 SVG，无前端打包步骤。Windows x64 的现有 .venv 使用 Python 3.14、NumPy 2.5.5 和 self-sts-engine 1.8.1。模型目录为 Apotheosis-1.8.1/models 下的 pi3c10、w_p3c10 与 v_c10，需同版本 python/sts_bridge。上游运行时和模型未纳入 Git。时间轴按本机原生引擎及策略文件摘要核对，换平台或构建后应在对应环境重新生成并比较。

~~~powershell
.venv/Scripts/python.exe -m SpireInsight.server --open
~~~

浏览器测试需要另开终端，使用本机 Chrome 和 Node 24，已安装 playwright-core。依赖缺失时可运行 npm ci --prefix SpireInsight --ignore-scripts。测试输出截图到根目录 private/browser。

~~~powershell
.venv/Scripts/python.exe -m SpireInsight.lab
.venv/Scripts/python.exe -X utf8 -m unittest discover -s SpireInsight -t . -v
node SpireInsight/browser.mjs
~~~

第一条生成只含篝火实验室的 [单文件快照](../private/camp.html)。它复用相同页面和曲线，隐藏本机推理与其他入口。完整体验请打开服务地址。要重新生成随库数据，可依次运行下列命令，它们会重写相应的分析 JSON。study 支持 --output 输出到其他目录和 --resume 复用兼容记录。

~~~powershell
.venv/Scripts/python.exe -m SpireInsight.build_curves
.venv/Scripts/python.exe -m SpireInsight.timeline generate
.venv/Scripts/python.exe -X utf8 -m SpireInsight.batch --workers 4
.venv/Scripts/python.exe -m SpireInsight.study
.venv/Scripts/python.exe -m SpireInsight.factor
~~~

重新计算时按取消或切换条件会撤销浏览器请求，服务检测断开后终止对应计算进程。服务并发上限为 2 个计算，单次最长 15 分钟。完整对局推演消耗 CPU 较多，可减少样本。重采样世界由节点与固定实验种子生成，重复相同请求会复用同一编号序列。

## 讲解与数据边界

默认中文讲解由本地证据规则生成。追问只支持页面列出的主题，按当前血量和牌组重跑。可选的本地语言模型适配器通过启动服务前的 SPIRE_LESSON_COMMAND 环境变量配置，取值为受信任本地程序及参数的 JSON 数组。程序从标准输入读取 UTF-8 JSON 对象，包含 topic、facts、instruction。标准输出只允许返回全部事实 ID 的 JSON 排序数组，limits 必须最后出现。超时为 30 秒。模型仅组织顺序，数值和文字均来自可核对的事实，拒绝自由文本和伪造引用。真实语言模型未接入验收。未经授权不要配置会联网的程序。

[Steam 采集与补测说明](STEAM.md) 记录了源版本隔离、协议夹具、真人挂接和缺失字段。Steam 顾问配套 [本地日志](JOURNAL.md) 和独立的 HTML 复盘。真实游戏、玩家记录、模型、私有重放包和安装清单不随仓库分发。未验证真人局面、自动迁移跨版本轨迹或任意存档导入。
