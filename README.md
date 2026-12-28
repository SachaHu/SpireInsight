# SpireInsight

《杀戮尖塔》一代的中文决策助手。游戏中可以看建议、问教练。离线复盘时可以回到某一步，换一张牌、一个目标或一点生命，看看结果会怎样。

**0.2.0-alpha.8-dev** · 主要支持铁甲战士 · 本地 CPU 推演 · [MIT](LICENSE)

[快速开始](#快速开始) · [功能与截图](#功能与截图) · [基本架构](#基本架构) · [项目依赖](#项目依赖) · [安装与使用](#安装与使用)

![Steam 实机，第 5 层第一回合，左侧对比暴走与打击，右侧是 F6 教练的实际问答](docs/screenshots/steam-chat.png)

*Steam 实机 · 左侧按 F7 查看本地推演，右侧按 F6 追问 AI 教练。游戏截图已裁去含玩家名和对局种子的顶部区域。*

## 快速开始

只看内置示例，准备 Python 3.14 即可。无需安装游戏、下载模型或填写 API 密钥。以下命令在 Windows PowerShell 中运行，已下载源码的读者从仓库根目录执行最后一行即可。

```powershell
git clone https://github.com/SachaHu/SpireInsight.git
cd SpireInsight
py -3.14 -m SpireInsight.server --open
```

浏览器会打开[本地工作台](http://127.0.0.1:8765/#replay)。保留终端窗口，按 `Ctrl+C` 停止服务。想直接看一份静态报告，也可以用浏览器打开 [campfire.html](campfire.html)。

第一次使用，试试在「对局复盘」的时间轴里输入 **4**，点击「跳转」。先看先出痛击能多打多少伤害，再读下方的战后对照，看看这点伤害有多少次真的帮你保住了血。

## 功能与截图

### 游戏内实时建议

出牌前，左上角会给出建议和备选，绿色标记指向攻击目标。按 **F7** 切到「深入」，可以看到两种起手的模拟结果。玩家自己操作，助手不会代打。

![战斗实拍，铁甲战士有 3 点能量，面板将暴走打 1 号和打击打 1 号进行比较](docs/screenshots/steam-battle.png)

### 分支推演与 AI 教练

**先打暴走，还是先打打击？** 上图中，模型更偏好暴走。助手从同一局面做了两组配对模拟，每组都比较下面两条路线。

| 起手 | 本回合模拟顺序，均攻击 1 号 | 下回合玩家平均生命 |
| --- | --- | --- |
| 暴走 | 暴走 → 打击 → 打击 | 80 |
| 打击 | 打击 → 暴走 → 打击 | 80 |

按 **F6** 打开侧栏，输入中文后点「发送」，也可以按 **F2** 预填比较问题、**F5** 发送。按 **PgDn** 翻到「本机核对」，可以逐张检查模型引用的路线。

| 发送前的中文问题 | 同一次问答中的本机核对 |
| --- | --- |
| ![F2 预填比较问题，输入框右侧为发送按钮](docs/screenshots/steam-question.png) | ![两对模拟的玩家平均生命均为 80，侧栏列出两条出牌序列](docs/screenshots/steam-proof.png) |

> **怎样读这次回答？** 页首保留了教练的原始回复。两条路线都用了 1 张暴走和 2 张打击，短期内没有分出生命优势。这说明先打打击也可行，但无法解释策略为何把暴走排在前面，也无法预测后续抽牌或整局胜率。

<details>
<summary>查看战后选牌实拍 · 拿战斗专注，还是跳过？</summary>

在这一局的第 4 层，助手高亮了「战斗专注」，并提示抽牌限制和牌组稀释的取舍。把模型看到的生命改为 70 后，首选仍然相同。试算不会改动玩家的实际生命。

![战后选牌页，绿色边框标出战斗专注，左侧列出依据、取舍和血量试算](docs/screenshots/steam-pick.png)

</details>

### 对局复盘与分支比较

![对局复盘首页，展示四幕生命曲线、战斗场次和可跳转的决策线索](docs/screenshots/replay.png)

内置一局铁甲战士进阶 20 击败心脏的完整模型对局，共 4 幕、32 场战斗、1,375 步。可以点生命曲线回到某一层，按出牌、营火、商店等类型筛选，查看当时的手牌、敌方意图、模型首选和备选路线。

第 4 步面对 54 血的邪教徒，先痛击再打击，敌人剩 37 血。交换顺序，敌人剩 40 血。两组短程推演都相差 3 点。下方的延长对照还能看到，多打 3 点伤害并不总能换来更多战后生命。

![第 4 步的出牌对照，左侧是决策时间轴，右侧显示起手、行动前状态、重演和战后结果](docs/screenshots/combat.png)

### 决策实验室与练习

在「决策实验室」里拖动生命滑块，或提前升级一张牌，再看休息与升级的偏好曲线。图中的第 7 层篝火，40 血时首选休息，41 血时首选升级。这条分界只适用于当前牌组和局面。图中的百分比表示模型对动作的偏好，不能当作胜率。

![篝火实验室，左侧修改生命和卡牌，右侧比较 73 血原局与 40 血实验局](docs/screenshots/lab.png)

想自己练习，打开「先判断」，先选打法，再揭示对照结果。「策略研究」可以跨局比较牌组、药水和升级条件。安装本地推演引擎后，还能重新扫描条件、指定其他动作或把比较延长到战斗结束。

### 网页复盘中的教练与反例

例如，面对两只虱虫，三条模拟路线到下回合都保住了 80 血。此时只看玩家生命就会漏掉差异。

| 起手与续打 | 下回合存活敌人 |
| --- | --- |
| 打击 1 号 → 痛击 2 号 | 1 号，5 血 |
| 痛击 1 号 → 打击 2 号 | 1 号，2 血 |
| 打击 2 号 → 痛击 1 号 | 1 号，2 血 |

后两条路线交换了出牌顺序，却都把痛击给了 1 号。就这两组模拟而言，**痛击打谁**比**痛击是否先出**更能解释这 3 点差异。

可选的 AI 教练能按问题调用本地工具，比较两条路线、查看牌组，或试算生命和格挡改变后首选是否变化。下图是**网页复盘侧栏**，展示第 92 步的提问草稿。游戏内侧栏使用 F6 打开。

![网页复盘的 AI 教练侧栏，选中第 92 步，输入如果只有 40 血是否应该升级](docs/screenshots/coach.png)

## 基本架构

```mermaid
flowchart TD
    G["Steam 游戏 · CommunicationMod"] -->|局面状态| J["Java 模组 · 建议面板与 F6 输入"]
    J -->|状态与提问| W["Python 工作进程 · 校验当前决策"]
    W -->|建议与解释| J
    W -->|可见状态与操作记录| L["本机日志 · Steam 局后报告"]
    B["浏览器工作台"] <-->|本机 HTTP| H["Python 服务 · 示例与离线复盘"]
    W --> S["Steam 镜像 · 引擎 1.6.0+steam.1"]
    H --> O["离线重演 · 引擎 1.8.1"]
    S --> P["pi3c10 策略推理与配对模拟"]
    O --> P
    P --> E["本地证据核对 · 出牌、目标、资源与终点"]
    W <--> C["教练适配器 · 绑定当前决策"]
    H <--> C
    C <-->|只读工具与结果| E
    C <-->|玩家主动发送后| M["可选的语言模型 API"]
```

- **游戏接入**　[Java 侧栏](SpireInsight/CoachPanel.java) 和 [Python 会话](SpireInsight/game_coach.py) 通过进程管道通信。玩家切换决策后，旧回复失效。Steam 日志用于局后复盘，不能直接当作离线引擎的完整操作序列。
- **本地推演**　[实时分支](SpireInsight/live_pairs.py) 与 [离线时间轴](SpireInsight/timeline.py) 分开还原局面。比较两种起手时，共用同一组重新采样的隐藏信息，再由同一策略续打。战斗已结束和仍在战斗的结果分开报告。
- **解释与核对**　[战斗工具](SpireInsight/steam_tools.py) 记录可核验的轨迹，[证据整理](SpireInsight/coach_methods.py) 区分攻击目标、出牌顺序和资源差异。[模型适配器](SpireInsight/coach_api.py) 只开放当前节点支持的工具。模型仍可能误读结果，可对照本机证据复核。

## 项目依赖

| 使用场景 | 依赖及用途 |
| --- | --- |
| 浏览内置报告 | Python 3.14、现代浏览器。示例数据随源码提供 |
| 本地重新推演 | [Apotheosis v1.8.1](https://github.com/StS-Apotheosis/Apotheosis/tree/v1.8.1) 提供 Python 桥接、pi3c10 权重和 self-sts-engine 1.8.1。策略推理使用 [NumPy](https://numpy.org/) |
| 游戏内助手 | Windows x64、Steam 版《杀戮尖塔》一代、[Apotheosis Steam Advisor 1.1.0](https://github.com/yuegu7800/Apotheosis-Steam-Advisor/releases/tag/steam-v1.1.0) 的独立引擎与桥接源码、游戏自带 Java 8、Eclipse ECJ 3.26.0 |
| Steam 创意工坊 | [ModTheSpire](https://steamcommunity.com/sharedfiles/filedetails/?id=1605060445) 加载模组，[BaseMod](https://steamcommunity.com/sharedfiles/filedetails/?id=1605833019) 提供扩展接口，[CommunicationMod](https://steamcommunity.com/sharedfiles/filedetails/?id=2131373661) 提供游戏状态 |
| AI 教练（可选） | 支持 Chat Completions 和函数工具调用的接口，已测试 DeepSeek Flash |
| 浏览器自动化测试（可选） | Node.js、[Playwright Core](SpireInsight/package.json) 与本机 Chrome 或 Edge |

## 安装与使用

以下步骤以 Windows x64、PowerShell 和 Python 3.14 为例，均从仓库根目录执行。只使用网页工作台时，无需安装 Steam 模组。

### 1. 启用本地重新推演

下载 [Apotheosis v1.8.1 源码 ZIP](https://github.com/StS-Apotheosis/Apotheosis/archive/refs/tags/v1.8.1.zip)，解压到仓库根目录。确认 `Apotheosis-1.8.1/python/sts_bridge/` 和 `Apotheosis-1.8.1/models/pi3c10/agent.npz` 存在，然后创建环境并安装匹配的 Windows 引擎。

```powershell
py -3.14 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install "numpy==2.5.5" "https://github.com/StS-Apotheosis/Apotheosis/releases/download/v1.8.1/self_sts_engine-1.8.1-cp311-abi3-win_amd64.whl"
& $py -X utf8 -c "from SpireInsight.timeline import verify; print(verify(92)['kind'])"
```

核验应输出 `campfire`。停止此前启动的示例服务，双击 [start.cmd](SpireInsight/start.cmd) 重新打开工作台。进入「决策实验室」，点击「用本机模型重新扫描」。生成其他种子的对局或导入完整离线动作，见[工作台使用说明](SpireInsight/README.md)。

### 2. 启用 AI 教练（可选）

双击 [trial.cmd](SpireInsight/trial.cmd)，选择 **6**。首次打开会从[空模板](SpireInsight/coach.example.json) 创建 `private/coach.local.json`。在本机填入服务商地址、密钥和模型名，将 `enabled` 设为 `true` 并保存。使用官方 DeepSeek 时，地址填 `https://api.deepseek.com`，模型填 `deepseek-flash`。

在「对局复盘」跳转到 **92**，点「问 AI 教练」，试问「如果只剩 40 血，策略还会选择升级吗？」展开工具结果，核对试算条件与模拟终点。

**隐私与费用**　发送后，服务商会收到问题、当前决策的近期对话、可见局面摘要和工具结果。每次提问最多 3 次模型请求、2 次本地工具执行，可能产生费用。密钥只填在本机配置中，不要写入仓库模板。设回 `false` 可停用外部调用。[配置与数据范围](SpireInsight/COACH.md)

### 3. 接入 Steam（可选）

当前提供源码和构建脚本，仓库不包含游戏、模组 JAR 或预装的 Steam 运行环境。首次接入请按 [Steam 构建与安装指南](SpireInsight/LIVE.md) 准备独立引擎，完成构建与隔离检查后再运行 [install-advice.cmd](SpireInsight/install-advice.cmd)。

在 Steam 选择 **Play with Mods**，加载 **SpireInsight - Advice Only**。普通铁甲战士对局中等建议出现后再操作。结束后可用 [review-steam.cmd](SpireInsight/review-steam.cmd) 打开最近一次接入的局后报告。

| 操作 | 功能 |
| --- | --- |
| F6 | 展开或收起教练侧栏 |
| 点击输入框 → 中文输入 → 点击「发送」 | 提交当前局面的问题 |
| F2 / F3 / F5 | 预填比较问题 / 预填追问 / 确认发送 |
| PgUp / PgDn | 翻阅回复 |
| F7 / F8 | 切换解释深度 / 隐藏或显示建议面板 |

F8 只影响显示，仍会记录本机日志。要停止采集，请退出带模组的游戏。已有对局可选择「继续」，无需放弃存档。

## 许可证

SpireInsight 原创代码按 [MIT License](LICENSE) 授权。第三方项目和模型遵循各自的许可。《杀戮尖塔》及其游戏内容和商标归 Mega Crit 所有。本项目与 Mega Crit 无隶属关系。
