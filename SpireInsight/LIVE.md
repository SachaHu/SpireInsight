# 游戏内纯建议与 Steam 局后复盘

## 首次从源码构建

适用 Windows x64。已安装 **SpireInsight - Advice Only 1.2.2** 的用户可直接看下方的 F6 用法。首次安装先按[首页](../README.md)建立根目录的 Python 3.14 虚拟环境并安装 NumPy。下列命令从仓库根目录运行。

1. 安装 Steam 版《杀戮尖塔》一代，订阅 [ModTheSpire](https://steamcommunity.com/sharedfiles/filedetails/?id=1605060445)、[BaseMod](https://steamcommunity.com/sharedfiles/filedetails/?id=1605833019) 和 [CommunicationMod](https://steamcommunity.com/sharedfiles/filedetails/?id=2131373661)。等待下载完成，使用 Play with Mods 初始化加载器，然后退出游戏和加载器。已核验组合为游戏 V2.3.4、ModTheSpire 3.30.3、BaseMod 5.56.0、CommunicationMod 1.2.1。
2. 下载 [Steam Advisor 1.1.0 Windows 完整包](https://github.com/yuegu7800/Apotheosis-Steam-Advisor/releases/download/steam-v1.1.0/Apotheosis-Steam-Advisor-1.1.0-Windows.zip)，把包含 `steam-advisor`、`python`、`engine`、`models` 和 `setup_game.py` 的目录放在 `private/steam-advisor-1.1.0`。不要运行上游安装器。
3. 将 [Eclipse ECJ 3.26.0](https://repo.maven.apache.org/maven2/org/eclipse/jdt/ecj/3.26.0/ecj-3.26.0.jar) 保存为 `private/ecj.jar`。构建脚本会核对编译器和上游文件摘要，调用游戏自带的 Java 8。
4. 准备独立的 Steam 引擎并构建助手。下面的引擎安装命令仅用于首次准备空的 `private/steam-runtime`，请勿用离线版引擎替换它。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$wheel = ".\private\steam-advisor-1.1.0\engine\wheels\self_sts_engine-1.6.0+steam.1-cp311-abi3-win_amd64.whl"
& $py -m pip install --no-deps --target .\private\steam-runtime $wheel
& $py -X utf8 -m SpireInsight.steam_setup prepare
~~~

`prepare` 在 `private/steam-passive` 中建立独立环境，定位游戏与工坊依赖，生成纯建议适配层并编译。成功后再执行以下检查。遇到版本、文件或摘要错误时先核对依赖，不要跳过校验。

~~~powershell
$steam = ".\private\steam-passive\.venv\Scripts\python.exe"
& $steam -I -X utf8 private/steam-passive/steam-advisor/live.py --check-only
& $steam -X utf8 -m SpireInsight.steam_setup stage
~~~

`stage` 在临时目录测试安装、检查和撤销。两项检查成功后，按下方「安装与启动」操作。请保留上述目录，已安装的模组运行时仍需读取工作区。

## F6 侧边聊天

打开后点侧栏底部输入框直接打中文，选字完毕后点「发送」。回车选字或换行，Esc 退出输入。仍可按 F2 预填问题，F5 确认发送。F3 预填追问，F4 预览剪贴板中的中文问题，F1 清草稿。等教练回复再切换决策。只在发送时调用已配置的服务商，可能计费，数据范围与试用步骤见 [AI 教练](COACH.md)。

## 中文实时解释

普通局铁甲战士默认展示「解释」。F7 在解释 → 深入 → 简洁之间循环，F8 隐藏或显示整个面板。只影响显示，不向游戏发送操作，也不会停止本地记录。其他角色保留原规划器说明。

### 两种起手的实时推演

首条建议先显示。助手从合法动作里选出权重最高的不同打法，同名牌打不同目标会区分。同名同目标的牌只取一个代表，权重仍按单个动作显示，没有合并。推演就绪后，面板列出实际比较的两项。百分比是模型给这个动作的权重，胜率另标。

- **默认解释**　每次用同一个模拟局面分别走首选与备选，后续都由同一个模型接手。两组都能比较时才报告差异。看下回合双方生命、存活敌人数以及资源变化。若一边当回合获胜而另一边仍需继续，只比较能否结束战斗。备选短期更好也会直说。
- **F7 深入**　有时能看到两条出牌顺序，斜线左侧为首选。只列起手已见、两次一致的牌序。「若模型看到格挡为…」仅改模型输入中的当前格挡，其他输入和可选动作固定，观察偏好是否改变。不会给玩家加格挡。血量持平且偏好改变时，这条试算会提前展示。
- **边界**　两次模拟使用重新采样的隐藏信息，不能预测实战抽牌或推断最终胜率。每条最多 16 步，推演软预算 380 毫秒。部分非战斗决定尝试跟随到下一场战斗，路径与敌阵必须对齐，尚缺实局验收。超时、状态不符或结果不可比时保留基础解释。操作后旧结果失效。局后记录只展示当时已完成的对照。

### 基础解释

- **依据和取舍**　复用离线机制表，结合可见意图、格挡、能量、目标状态、抽牌密度、营火与路线等。描述可检查的战术理由，不声称读出了模型内部思路。对话、确认和资料不足的节点可能只显示动作。
- **对比**　比较首选和已显示的另一个不同标签动作的模型权重。重复牌不合并。百分点差表示行动偏好，不能当作胜率优势。斩杀规则覆盖时不比较权重。
- **试算**　战斗中按牌面估算另一选择的伤害或格挡与剩余费用，不预测抽牌、敌人后续行动或实际结算。地图、营火、奖励选牌和商店可在镜像副本上改一处当前生命再调用相同模型。通常减 10，当前不超过 10 时加 10，受生命上限约束。动作集合变化时不展示。只代表这个测试点，不能推断连续阈值或终局胜率。
- 仅有数据的行才显示。新增解释与建议一同记录，局后报告可以回看当时可展开的内容。老记录不追填。若解释失败，原始建议仍可用。

## 首次体验

若游戏仍在主菜单，请自行选择「继续」。出现「正在接入牌局」可手动完成当前选择。看到「AI 暂停」时请自行操作，不要为测试放弃旧局。结束后双击 [trial.cmd](trial.cmd)，输入 3 查看真实记录。没有记录时不会显示演示局。完整铁甲模型体验建议等现有对局结束后用普通随机局。

## 安装与启动

1. 退出游戏和 ModTheSpire。在项目目录双击 [install-advice.cmd](install-advice.cmd)。脚本使用现成私有构建，检测游戏、模组文件和加载器清单。成功时显示 Profile OK。若实际 Windows 目录拒绝写入，请保留错误信息，在具备该目录写入权限的本机账户下再执行。无需改动存档。
2. 从 Steam 选择《杀戮尖塔》→ Play with Mods。若加载器首次初始化后重置列表，关闭加载器，先按下文 check 核对。确认选中 **SpireInsight - Advice Only**，只有 BaseMod、CommunicationMod 与 SpireInsight 三个条目。不要同时载入其他顾问、自动操作程序或原版顾问包。
3. 选择普通随机局，建议用独立的空白游戏档案测试铁甲战士。游戏正常进度会由游戏自行保存。若已有进行中的对局，不要用新开局覆盖它。首次测试只需要你自己手动操作，等待建议出现。F8 控制显示。F9、F10、P、F11 没有顾问操作功能。隐藏面板仍会记录，退出带模组运行或改用原版启动可停止采集。
4. 手动到达一个篝火，在作出选择前等建议出现。结束或退出游戏后双击 [review-steam.cmd](review-steam.cmd)。它在本机生成最新接入区段的中文 HTML。先写建议摘要，再在独立进程逐项校验及推演，三分钟超时或异常时保留摘要。若接入多次，按文件时间和起始楼层选择目标记录。未取得真实数据时不会用模型案例填充。

启动器只创建新模组列表，并保留原列表作为撤销依据。遇到文件冲突、已有顾问配置或摘要不符会停止。本构建不安装成就模组，不承诺模组局的成就行为。不要使用上游 Steam-Advisor.cmd 安装或升级，这会换回支持接管的版本。保留 private/steam-passive、private/steam-advisor-1.1.0、SpireInsight 和已安装的基础 Python。

## 纯建议的边界

- Java 适配层只向 CommunicationMod 排队 state 与 wait。移除单步、自动接管、延迟控制、自动继续、奖励点击、朝向修改、传送门和成就相关补丁。编译成品 SHA-256 固定为 2bee69957e060ac7f71c27ec5aa74674ead100d772705a1e54d7ee8acf48099b。
- Worker 删除两处自动发送分支，清理传入的 autoplay 标志，底层 Link.send 再做完整字符串白名单。测试显式注入自动信号，实际 Live.send 仅输出两次 state，收到玩家状态变化后继续跟随。这个约束只覆盖本助手，不能约束用户另行加载的模组。
- 真实模式每次附加单独写入 records。记录行动前可见状态和建议，操作由后续状态推定。多解、合并上报和未观察到的动作不算分歧。运行日志、原始消息、局部基点、随机流和快照可能含私人信息，全部留在 private 下。HTML 只显示白名单观察和推演证据，个人牌组与决策仍属私人资料。
- 篝火完整重放限铁甲战士可还原的唯一输入，四对新世界、限 16 步，另核对改变生命后的策略。其他有模型建议且唯一推定的分歧尝试保存行动前镜像，报告默认处理前 12 份，每份两对、限 12 步。快照读取与解压各限 8 MiB，前缀限 10000 步。拒绝镜像、输入、手牌、牌组、资源等不一致的节点。地图候选和商店细项依赖采集时同步。斩杀规则覆盖沿用当时记录。缺失、掩码外动作和不支持的局面可能只有摘要。
- 这是 Steam 版的可观察区段复盘。尚不能将任意真人存档转换为 1.8.1 的完整时间轴，不能保证每个玩家操作都能被唯一还原。不要将引擎预测当作真人结果。详见 [建议日志](JOURNAL.md) 和 [源版本重放](STEAM.md)。

## 本地核验与撤销

仓库根目录运行，preview 只预览，undo 按安装记录归档该安装新增且未变更、未被其他配置引用的文件。撤销不会取消 Steam 工坊订阅或删除私人记录。

~~~powershell
$py='private/steam-passive/.venv/Scripts/python.exe'
& $py -I -X utf8 private/steam-passive/steam-advisor/live.py --check-only
& $py -X utf8 -m SpireInsight.steam_setup stage
& $py -X utf8 -m SpireInsight.steam_setup check
& $py -X utf8 -m SpireInsight.steam_setup preview
& $py -X utf8 -m SpireInsight.steam_setup undo
~~~

从指定记录重放第 3 条非篝火分歧时，3 指日志序号。省略 --decision 会同时处理关联的篝火。

~~~powershell
& $py -X utf8 -m SpireInsight.steam_review --journal 'private/steam-passive/steam-advisor/records/文件名.ndjson' --decision 3 --open
~~~

实机验收要核对 steam-advisor/logs 下的 worker、模组加载清单、屏幕建议与人工动作。核查 records 的来源和断点、captures 内同一序号的独立重放、reports 的偏好误差和干预结果。只有清单校验成功不能证明实际已加载。退出后再验证一次原始存档仍可正常继续。

## 重建

本地源码依赖按 [STEAM.md](STEAM.md) 准备，额外在 private/ecj.jar 放入 Maven Central 的 org.eclipse.jdt:ecj:3.26.0，摘要由 steam_setup.py 固定。仓库根的 .venv、private/steam-runtime 和 Steam 游戏及工坊依赖需要已就绪。首次准备可执行以下命令。构建期检查固定源码和编译产物，版本变更需要重新审查。请勿在游戏运行期间重新生成。

~~~powershell
.venv/Scripts/python.exe -X utf8 -m SpireInsight.steam_setup prepare
.venv/Scripts/python.exe -X utf8 -m unittest SpireInsight.test_live SpireInsight.test_passive SpireInsight.test_journal SpireInsight.test_divergence
~~~
