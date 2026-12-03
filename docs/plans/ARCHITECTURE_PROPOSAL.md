# 架构重构方案：数据 → 引擎 → 会话 → 决策方 → 使用方

> 状态：阶段 0（等价比对工具、三类基线、性能基线）已合入（#28）；阶段 1a（引擎从对局的场地取随机数、经它报告）、1b（竞技场打在 `BattleEnv` 上）、2a（可复制的内核的暂停切片：回合流程写成显式的状态机，停在每一个请求处，任一处可以复制）、换到 Python 3.12 的一批、阶段 2b（线程版对局接到流程上）、2c（Emergency Exit 的换人改成请求）、2d（引擎经一个出口报告）和 2e（事件是数据，副本共用日志）已合入，依次是 #33 到 #40；阶段 2f（副本照状态的形状复制）已合入（#42）；阶段 2g（状态里不再有反向引用）已合入（#43）；阶段 2h（抽出纯函数的查询）已合入（#44；引擎慢 3.5 %，记在 7.3 节）；阶段 3a（一个座位能交什么由引擎回答）已合入（#45；引擎慢 1 % 上下，记在 7.3 节）；阶段 3b（一个座位看得到什么由引擎来拼）已合入（#47；引擎略快 1 % 上下，记在 7.3 节）；阶段 3c（对局是一个对象：`Battle` 门面，动作的校验在引擎）已合入（#48；引擎慢 3 % 上下，记在 7.3 节）；阶段 3d（`Battle` 的每一步带回这一步的事件）已合入（#49；引擎慢 2 % 到 3 %，记在 7.3 节）；待修清单第 16 条的修复已合入（#51；问一次状态多 13 微秒，旧 AI 和归档模型的决策有声明的变化，记在 7.3 节）；待修清单第 71 条前两点的修复已合入（#52；问一次状态再多约 7 微秒，记在 7.3 节）；阶段 3 后面几批的先行小批——测试里的对局循环有上限——已合入（#54；只改测试；查清了 3c 变异检查里转不完的那四项转的是环境自己的循环，记为待修第 113 条）；待修清单第 83 条的修复在 PR #55 里（对着 `master`；只有原来中止的对局现在打下去，记在 7.3 节）；后面的各批按 7.2 节的次序和 7.3 节的门槛推进，一个验收之后再进下一个  ·  基线：`master` 的 `ce71285`（#27）；#29（`b16a216`）不动对局，同一份基线在它之上重验过；#30、#31 两条修复合入之后（阶段 1b 的末梢上）、阶段 2e 的树上、阶段 2f 的树上、阶段 2g 的树上、阶段 2h 的树上、阶段 3a 的树上、阶段 3b 的树上、阶段 3c 的树上和阶段 3d 的树上，24 条命令也全部 `0 differ`  ·  更新：2026-12-04
> 评审结论：五层划分可用，先补齐护栏，再逐个切换使用方。默认实施选择见第 10 节，首批 PR 和退出条件见第 7.3 节。评审和修订文档是第一步；阶段 0 的实施记在 7.2 节和 [`EQUIVALENCE_TOOL.md`](EQUIVALENCE_TOOL.md) 里。
> 文中的"第 N 条"指 [`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 里的编号。[`PROJECT_ANALYSIS.md`](PROJECT_ANALYSIS.md) 是 2026-11-29 按更早的代码写的，过时的地方记在待修清单第 78 条；现状以本文第 2 节为准。
> 读者：之后照着它改造仓库的人。代码块都是示意，用来说明接口的形状，不是最终代码。

## 0. 结论

**现状（2026-12-01 按 `ce71285` 复核）。** 已有种族值、伤害、属性相克的实现可以复用，但不能据此断言规则正确，第 45–50 条等仍记录着伤害、暴击和世代数值的问题。组织方式让这些问题难以定位和验证：

- 规则写在三个大文件的字符串分支里：`Utils` 1,717 行、`Pokemon` 1,333 行、`BattleLog.translate` 597 行；`main/utils.py` 和 `main/pokemon.py` 里按特性名比较的约 190 行，按招式名比较的约 100 行（脚本数的）。招式表里有 10 个机制字段（`selfSwitch`、`forceSwitch`、`ignoreDefensive`、`critRatio` 等）没有一行代码去读。
- 同一段回合流程写了四遍。
- 随机数和打印是模块级的全局量：引擎文件里有 29 处模块级的 `random.*`、17 处 `print(`。
- 日志对象在引擎的调用路径里改状态、推界面、睡 0.2 秒。
- 每个玩家一个线程，靠 10–100 毫秒的轮询传动作。
- 之后新添的两处：界面的逻辑有了两份实现（PyQt 的 `main/client_ui.py` 和网页的 `web/`，#27），联机之上又多了一层 JSON 网关（`main/web_server.py`）。两边传的都是 `Game.get_state` 的字典和拼好的战报文本。#29 把对战设置也移植到了网页，并立了规矩：界面改动两边在同一个 PR 里一起改。

**方案。** 把仓库分成五层，依赖只朝下：

| 层 | 放什么 | 对上的接口 |
|---|---|---|
| 数据 `data/` | 图鉴、招式、特性、道具、属性表、第七世代的数值、队伍的解析和分级 | 只读的表和纯函数 |
| 引擎 `engine/` | 可暂停、可复制的状态机；规则；查询；按座位裁剪的观察和事件 | `Battle`、动作、请求、观察、事件 |
| 会话 `session/` | 把一局对局和两个座位上的决策方接起来；请求编号、认输、取消、异常收尾、录制、回放、连打 N 局 | `Session` |
| 决策方 `ai/` | 人类、随机、旧的启发式、Smart、Genius、神经网络 | `Agent.decide(ctx) -> Action` |
| 使用方 `ui/` `net/` `app/` | PyQt 界面、网页、联机、命令行（竞技场、联赛、采集和训练） | 订阅事件和观察、提交动作 |

规则的写法换成四层：**按第七世代整理过的数据 → 通用效果 → 少数具名处理函数 → 十几个钩子点**。通用的流程里不再出现招式名、特性名、道具名；特殊的机制写在各自的处理函数和钩子里，名字在登记的时候就要和数据对得上。

**收益。**

- 待修清单现在有 95 条（编号到 103：修掉 8 条，第 12 条复核后撤销但留着；第 97–102 条是 #29 记的，第 103 条是这次复核新记的）。新结构减少重复维护和定位成本；规则遗漏、取整和时序错误仍须逐项修复，分层不会自动消除它们。
- 新增一条规则，从"在 400 行的函数里加分支"变成"加一行数据，或者加一个十几行的处理函数"。
- 界面、网页、联机、AI、训练环境不再各写一份驱动逻辑，界面的逻辑不再有两份。
- "规则实现了多少"可以由程序列出来，分三栏：实现了的、有测试的、不支持的。

**代价。** 引擎核心约 3,200 行要拆开重写，接入层要重写（大部分是变薄）。按阶段 0–6 推进（第 7 节），每个阶段拆成几个 L3 的 PR。每个 PR 结束时测试全绿、语料逐局相同（独立行为变更 PR 事先声明过的差异除外）；旧代码在最后一个依赖方迁出后删除。阶段 1–4 的结构 PR 不改规则，关联的行为修正拆开实施（第 7 节）。

**这个方案不解决的。** 规则本身还是要一条一条写对，结构只是让每条规则可见、可测。性能要实测。Smart 和 Genius 是按引擎现在的行为建模的，规则修正之后要重新校准。已经训练出来的网络认的是现在这份观测的格式，观测的字段一变，旧模型要重新评估。

**和 2026-11-29 那一版相比，这次改了什么。**

1. 现状按 `ce71285` 重新核对：行数、名字、待修清单的编号都换了；清单从 75 条变成 90 条，预置队伍从 51 套变成 500 套。
2. 后来才有的三样东西成了约束：网页客户端（界面的第二份实现、第二层协议）、神经网络编码器的编号表（`ai/neural/ids.py`，观测的格式从此有主人）、一局只用一个分级（发队伍这一步有了自己的规则）。
3. 回合流程从"生成器"改成显式的状态机：生成器停在那里的时候没法复制，回合中途的换人也就没法复制。
4. 请求带编号，`step()` 先整批校验再推进。#26 修掉的一批和第 95 条没修的那一条，都是"迟到或重复的答案被当成了这一回合的"。
5. 决策方拿不到真实对局的副本，只拿观察值和一个"假设世界"的工厂。原来写的 `fork()` 给的是真副本，对方的隐藏信息就在里面，靠决策方自己抹掉。
6. 阶段的次序变了：无界面的使用方（竞技场、采集、训练、策略 AI 的模拟）先搬，有界面的（窗口、服务器、网页）最后。规则层和会话两条线在契约稳定后可以分头推进，共享契约的变更串行合入。
7. 旧实现在过渡期可以靠适配器留着做对照，用一个退一个；原来写的是"不留两套"。

## 1. 目标和约束

目标，按优先级：

1. **规则可核对。** 每条规则只写在一个地方，旁边能标出处，能单独测。
2. **引擎和使用方解耦。** 界面、网页、网络、AI、训练环境都不需要认识引擎内部的对象。
3. **常规的扩展是局部的。** 已有机制里的新招式、新特性、新道具、新 AI、新的使用方，是"加一个文件或一行数据"。新的机制可以加阶段、加钩子，但要配交互测试。
4. **契约明确。** 引擎对外是 `Battle`、请求、观察、事件、结果五样东西，各自的边界写清楚。

约束：

- Python 3.12.x（兼容和验证统一版本，2026-12-02 起；此前是 3.7，见 7.3 节）、PyQt5，不引入重量级依赖。旧版本结果不替代 3.12 验收。
- 现有的数据表（Showdown 风格的招式和图鉴）继续用。
- 现有测试的行为断言尽量保留。2026-12-01 数的，`tests/` 下有 635 个用例：引擎 78 个，神经网络 107 个，策略、先读和旧 AI 112 个，界面 167 个，服务器和网页 105 个，队伍与分级 66 个；#29 之后 647 个，多的是服务器和网页的 12 个。它们是现成的规则说明书。
- **观测的格式有主人。** `Game.get_state` 的字典同时是编码器 `ai/neural/encode.py` 的输入、两个界面的输入、录下来的语料的形状；`ai/neural/ids.py` 里四张编号表只往后追加（#22）。新的 `Observation` 要能导出现在这个形状的字典，旧模型和旧语料才不用作废。
- **界面的逻辑现在有桌面和网页两份。** 对账的办法记在 [`WEB_CLIENT.md`](../WEB_CLIENT.md) 第 6 节。从 #29 起这是仓库的规矩（[`WORKFLOW.md`](../agent_docs/WORKFLOW.md) 2.1）：改了一边，另一边在同一个 PR 里跟着改，以桌面为准；两边都录界面语料。
- 目标仍然是第七世代的单打 6v6。双打和别的世代不在范围内，但不要堵死。
- 结构改造可以和"修规则"分头做；动到同一批文件的时候要排先后（第 8 节）。
- 按仓库工作流，经 PR 由用户 squash merge；`master@ce71285` 只标记技术基线，不指定合并目标。当前合并目标按 `CLAUDE.md` 和 `WORKFLOW.md` 为 `master`；开 PR 时仍核实目标，不因本文的历史技术基线名更改流程。重构的 PR 一律按 L3 验收（[`ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md)）。

## 2. 现状的痛点

| 编号 | 痛点 | 现在的样子 | 后果 |
|---|---|---|---|
| A | 规则写在大函数的字符串分支里 | `effect_move` 434 行、`resolve_move` 329 行、`calc_dmg` 416 行、`add_vstate` 108 行。招式表里 `selfSwitch`、`forceSwitch`、`ignoreDefensive`、`ignoreAbility`、`ignoreImmunity`、`willCrit`、`critRatio`、`stallingMove`、`breaksProtect`、`thawsTarget` 这 10 个字段没有代码读。暴击率、随机数档数、场地倍率这些常数散在各处；道具、特性没有数据表，Z 石、Mega 石、树果是手抄的 | 名字拼错就静默失效（第 41 条的 Baton Pass 写成了 `Boton Pass`，第 60、65 条）；数据里有、引擎里没有（第 33、36、41、46 条）；整类招式没处理（第 42–44、85 条）；少一个分支就是一个特性失效（第 51、52、54–64 条）；数值用的是别的世代的（第 45–50 条）；表里少一项，道具就是白带（第 82、84 条） |
| B | 没人走过的分支一走就崩 | 第 1、3、19–24、26 条都是只在很少走到的分支里才暴露的低级错误：拼错的属性名、少传的参数、用错的变量、没初始化的字段。#13、#17、#21 修掉的九处是同一类，都是导入别的队伍之后才碰到的 | 对局直接中断；对局线程没有异常兜底，界面一直等下去（第 73 条） |
| C | 持续时间各管各的 | `lib/const.py` 的 `vstatus_turn` 是一张手写名单；`Env.step` 另算一份；有的状态用 10000 表示"到换下为止" | 第 8、28–32、35、42、86、88 条 |
| D | 状态散在互相引用的对象上 | `Pokemon`、`Player`、`Game`、`Env`、`Utils`、`BattleLog` 互相持有引用。Mold Breaker、魔法空间、Gastro Acid 靠把 `ability`、`item` 改成 `None` 再改回来 | 克隆一份对局要手工写（`ai/smart_ai/sim.py` 全文 385 行）；AI 只能自己猜引擎的"刚上场"标志，猜得和引擎不一样（第 67 条）；临时置空的写法出过崩溃（#17 的 Mega 进化、#21 的 Gastro Acid） |
| E | 日志对象在引擎里做副作用 | `log.add()` 处理一条日志：拼文本、打两行 `print`、推给界面、睡 0.2 秒，都在引擎线程里。`translate` 顺手把特性标成已公开、判定输家 | 引擎离不开界面和文本；训练环境只好再写一个 `EventLog`，策略 AI 再写一个 `NullLog`，把这两个副作用各抄一遍 |
| F | 同一段回合流程写了四遍 | `Game.mainloop`（99 行）、`ai/arena.py` 的 `SyncGame.play`、`ai/smart_ai/sim.py` 的 `play_turn`、`ai/neural/env.py` 的 `BattleEnv._loop` | 改流程要改四处，漏一处就分叉。训练环境和竞技场之间有 `ParityWithTheArenaLoop` 守着，线程版没有自动化的对照 |
| G | 全局的随机数和 `print` | 引擎文件里有 29 处模块级的 `random.*`、17 处 `print(`。训练环境和策略 AI 各自在运行时替换它们，还要一把全局锁 `SIM_LOCK` | 固定种子不能复现（第 75 条）；同一进程里两个 AI 不能同时思考；开局定分级也会抽全局的随机数 |
| H | 线程加轮询 | 对局一个线程、每个玩家一个线程，`sleep(0.01)`、`sleep(0.1)` 轮询；`Game.call_switch` 在引擎走到一半的时候等玩家 | 第 73 条的卡死；退出和认输要靠标志位；网页服务器同时开的人机对战只好限 8 局（每局三个线程） |
| I | 观察、合法动作、校验各算各的 | `get_state` 返回引擎对象的引用，还泄漏对方的隐藏信息（第 71 条）；`check_valid_action` 顺手改写动作；AI、训练环境各自重算掩码 | 信息泄漏；引擎的 `switch_on`、`activate` 和 AI 的模型对不上（第 66、67 条）；能力值可能是旧的（第 16 条）；桌面和网页两个界面各自从字典里取数、各自拼文字 |
| J | 旧 AI 各带一份伤害公式 | `lib/tool.py`、`lib/tool2.py` 的 `calc_dmg` 各 330 行，已经和引擎对不上。Smart AI 的估值直接调用会消耗道具的 `Utils.calc_dmg`（第 68 条） | 同一个公式三处维护；`BetaPlayer` 约四成的对局崩在自己的代码里（第 76 条） |
| K | 界面的逻辑有两份，靠字典和战报文本驱动 | `main/client_ui.py` 2,268 行，其中 `Client_UI` 一个类 1,440 行；`web/` 是它的 JavaScript 移植，11 个文件 5,876 行（#29 之后）。两边收到的都是每条日志一份 `state`、`log`、`action_required`，每条日志把界面全量刷新一次 | 改一处要看另一处，对账的脚本不在 `master` 上；回放只能传 pickle 快照（第 74 条），网页上列不出服务器上的棋谱（第 94 条） |
| L | 联机协议没有边界 | 桌面客户端和服务器之间是 TCP 上的 `str(dict)`、`^` 分隔和 `eval`（第 72 条）；用户名、口令、队伍拼成一行登录。网页在中间加了一层网关，校验之后翻成这个格式。动作和状态都不带编号，补发的是座位最后一条状态 | 连上来的人可以在这台机器上执行代码；口令明文（第 73 条）；已经答过的出招会再问一遍（第 95 条）；晚到的登录行排不进对局（第 91 条） |
| M | 一局的"开场"散在各处 | 定分级（`Game.give_tier`）、读队伍（`Player.load_team`、`set_team`）、造 AI（`build_ai`，看全局的 `AI_LEVEL`）分别写在 `Game`、`Player` 和各个驱动里；四个驱动各做一遍，做的还不一样 | 用的是全局随机数（第 75 条）；"开局定分级不能再抽随机数"成了要人记住的规矩；工具里要靠 `pool_of_one_tier` 里专门的分支保住逐局相同 |

## 3. 总览

### 3.1 分层

```
              ┌───────────────────────────────────────────────────────────────────┐
 使用方       │ 桌面界面 (PyQt)  │  网页  │  联机服务器  │  命令行：竞技场、联赛、采集和训练  │
              └─────────────────┴───┬───┴──────┬──────┴─────────────────────┬───────┘
                                  │ 订阅事件和观察、提交动作（Qt 信号 / JSON / 直接调用）
              ┌───────────────────┴──────────┴────────────────────────────┴───────┐
 会话         │ Session：一局对局 + 两个座位上的决策方 + 事件的订阅者                   │
 session/     │ Match：连打 N 局、发队伍和定分级；认输与取消；录制；回放               │
              └───────────────────┬───────────────────────────────┬────────────────┘
                                  │ decide(观察, 合法动作)          │ 在假设世界里 step() 做模拟
              ┌───────────────────┴───────────────┐ ┌─────────────┴────────────────┐
 决策方       │ 人类 / 随机 / 旧启发式            │ │ Smart / Genius / 神经网络     │
 ai/          │                                 │ │                              │
              └─────────────────────────────────┘ └──────────────────────────────┘
              ┌───────────────────────────────────────────────────────────────────┐
 引擎         │ Battle：start · step · pending · result · observe · legal · clone  │
 engine/      │   turn/       回合流程（唯一的一份，显式的状态机，停在决策点）        │
              │   effects/    规则：数据 + 通用效果 + 处理函数 + 钩子                │
              │   queries     查询：伤害、能力值、命中、行动顺序（纯函数）            │
              │   state       战斗状态和执行状态：纯数据，可整体复制                 │
              │   visibility  信息策略：观察、事件、回放的导出都从这里裁剪           │
              └────────────────────────────────┬──────────────────────────────────┘
                                             │ 只读
              ┌────────────────────────────────┴──────────────────────────────────┐
 数据         │ 图鉴、招式、特性、道具、属性表、第七世代的数值、队伍的解析和分级        │
 data/        │                                                                   │
              └───────────────────────────────────────────────────────────────────┘
```

目标是逻辑上分成这五层，不是先把目录搬一遍。先在原来的文件旁边把东西拆出来，新模块放进新目录，旧文件留一段转发；搬目录、删转发放在最后一个阶段。哪些目录是新的、哪些留在原地：

| 目录 | 怎么办 |
|---|---|
| `data/` | `moves.py`、`pokedex.py`、`moveset.py` 原地不动。新增 `dex.py`（按第七世代整理、校验）、`rules/gen7.py`（常数）、`teams.py`（解析成纯队伍描述，从 `lib/read_team.py` 来）、`abilities.py` 和 `items.py`（名字和世代） |
| `engine/` | 新的 |
| `session/` | 新的 |
| `ai/` | **留在原地，不改名。** 三套 AI、`arena.py`、`league.py`、`ai/neural/` 的采集和训练脚本都不动，里面不再有对局流程。新增 `base.py`（`Agent`）和 `legacy/`（旧 AI，从 `main/player.py` 和 `lib/` 搬来） |
| `ui/`、`net/`、`app/` | 新的，从 `main/` 里的窗口、服务器、入口拆出来 |
| `web/` | 留在原地，变小（4.8 节） |
| `main/`、`lib/` | 最后清空：对局、玩家、日志、引擎、旧 AI 的代码都搬走或删除 |

### 3.2 依赖规则

静态的依赖是一个有向无环图：`app/` 组装 `ui/`、`web/` 的服务器、`net/`、`session/` 和 `ai/`；`session/` 依赖 `Agent` 的协议和 `engine/`；`ai/` 依赖 `engine/` 的观察、动作、查询和假设世界；`engine/` 只依赖 `data/`。`engine/` 不 import 任何上层，也不 import PyQt；`data/` 不 import `engine/`（现在读队伍就要建引擎里的 `Pokemon`，这一点要改）。

图里"在假设世界里做模拟"是调用关系，不表示引擎依赖决策方。决策方拿到的是观察值和自己造出来的假设世界，拿不到正在进行的对局，也拿不到它的完整副本。

### 3.3 六条原则

1. **引擎只做一件事**：给定动作，推进对局，吐出事件。不打印，不睡眠，不认识线程、界面、网络、AI。
2. **状态是纯数据**：能整体复制，没有反向引用；所有修改经过少数几个原语。走到哪一步也是状态，暂停的对局和走着的对局一样能复制。
3. **规则是数据加小函数**：通用的流程不按名字分支，特殊的机制写在各自的处理函数里。
4. **一份流程**：回合怎么走只写一次，所有使用方共用。
5. **输出有契约**：请求、观察、事件、结果各管各的。文本、界面、网络用的都是按座位裁剪过的；完整的内部事件只给可信的录制。
6. **数值有出处**：第七世代的常数集中在一页，每项旁边写来源。

## 4. 设计

### 4.1 对外接口：`Battle`

```python
class Battle:
    """一局对局。持有全部状态和自己的随机数。"""

    def __init__(self, teams, seed=0, rules=GEN7, rng=None): ...
    def start(self) -> Transition                          # 只调用一次：选首发请求，收到答案后才结算入场
    def step(self, request_id, actions) -> Transition      # 推进到下一个决策点或结束
    @property
    def pending(self) -> Optional[Request]                 # 现在在等谁做决定；开打之后是 None 就是结束了
    @property
    def result(self) -> Optional[Result]                   # 胜者、结束方式、回合数
    @property
    def state(self) -> BattleState                         # 只读快照；估值只读假设世界的快照
    def observe(self, seat) -> Observation                 # 这个座位看得到的一切，纯数据
    def legal(self, seat) -> LegalActions                  # 这个座位现在可以提交什么
    def clone(self) -> "Battle"                            # 完整副本，含执行进度和随机数状态
```

`Transition` 是这一步产生的事件、下一个 `Request`，或者终局的 `Result`。`Request` 带一个只增不减的编号、种类和要决定的座位。编号只在一局内递增；对外使用 `(battle_id, request_id)`，重赛新建 `battle_id`，上一局迟到的答案不能命中新一局的同号请求。会话按座位各自构造观察和合法动作，不把带着双方信息的请求原样广播。

需要玩家决定的决策点只有四种：

| 种类 | 谁 | 可选什么 |
|---|---|---|
| 选首发 | 双方同时 | 六个位置 |
| 出招 | 双方同时 | 能用的招式（各自可以带 Mega 或 Z）、能换上的位置；没有 PP 时只剩"挣扎"，仍然可以换人 |
| 回合内自主换人 | 用了 U-turn、Volt Switch 这一招的一方，当场 | 存活的替补 |
| 倒下后补位 | 倒下的一方，回合末 | 存活的替补 |

Roar、Whirlwind、Dragon Tail、Circle Throw 不在其中：规则是随机换上一只，由引擎从合法的替补里抽（第 103 条）。引擎现在也让挨招的一方来挑；阶段 2 的兼容适配仍保留这个请求，待独立修复 PR 通过后才改为引擎抽取，不能在提取状态机时顺便删掉旧请求。Eject Button、Red Card 换上来的该由谁挑，动手时一并对照规则。

三种使用方写出来是同一个形状：

```python
# 1) 同步跑完：竞技场、联赛、测试、AI 对 AI
battle = Battle(teams, seed=42)
recorder.record(battle.start())
while battle.pending:
    request = battle.pending
    actions = {seat: agents[seat].decide(context_for(battle, seat)) for seat in request.seats}   # context_for：会话辅助函数，按 4.7 节拼上下文
    recorder.record(battle.step(request.id, actions))
assert battle.result

# 2) 窗口、服务器：Session 同时发布双方请求，以 submit 收齐答案；不能串行等待两次 HumanAgent.decide
# 3) AI 模拟：在自己的假设世界里走到回合结束
sim = ctx.simulator.from_observation(ctx.view, hypothesis, seed)
sim.step(sim.pending.id, {0: my_action, 1: foe_action})
# 若停在回合内换人或补位请求，先由模拟策略回答；到下一个出招请求或终局才估值
finish_simulated_turn(sim, policy)
value = evaluate(sim.state)                                  # 纯函数
```

`step()` 的三条规矩：

- **先校验，后推进。** 编号是不是当前请求的、座位齐不齐、动作合不合法。不通过就整批拒绝，战斗/执行状态、请求编号、事件序号和随机数都不动。类型、动作下标（含负数）、多余座位也要验证，禁止原地改写调用方的动作。过期和重复的消息由会话挡掉；非法动作是重试还是判负，由会话定。
- **提交时合法、执行时失败是正常的规则事件**（畏缩、挑拨），不算非法动作。
- **中途要人决定的时候，存下进度返回。** 不等任何线程，也不替玩家默认选第一只。训练环境里"不传回调就换上第一只存活的替补"是 `BattleEnv` 自己的便利，留在那一层。

### 4.2 状态

```
BattleState
  sides:   (SideState, SideState)
  field:   FieldState                 # 天气、场地、伪天气，各带剩余回合
  turn:    int

ExecutionState
  phase, action_queue, cursor         # 走到了哪一步，排着哪些动作
  move_context                        # 正在结算的那一招：第几段命中、累计伤害、已经触发过的效果
  pending_request, next_request_id
  residual_queue, event_sequence      # 回合末要做的事，事件的序号

SideState
  team:        [MonState] * 6
  active:      int                   # 场上的位置
  conditions:  {SideCondition: Timed}    # 反射壁、顺风、撒菱……只存激活的
  mega_used:   bool
  z_used:      bool

MonState
  species, level, gender, nature, ivs, evs
  item, ability                      # 当前值；变身、形态变化要用的基础值另存
  moves:     [MoveSlot]               # 名称、当前 PP、最大 PP
  types:     (Type, ...)
  hp, max_hp: int                     # 永远是整数
  stats:     {Stat: int}              # 不含能力等级
  stages:    {Stat: int}              # -6 到 6
  status, status_turns
  volatiles: {Volatile: Timed}        # 只存激活的
  public:    PublicFacts              # 用过哪些招式、特性和道具公开了没有
  counters:  turns_on_field, move_actions, protect_chain, last_move …
```

要点：

- **位置代替引用。** 一只宝可梦用 `(哪一侧, 第几个位置)` 指代。状态里没有 `player`、`game`、`log` 这些反向引用。
- **走到哪一步也是状态。** 队列里存的是动作和效果的数据，不是闭包。所以回合中途的换人也能复制：副本和本体接着往下走得到同样的事件，改副本不影响本体。
- **标识统一。** 属性、能力值、异常状态用 `Enum`；招式、特性、道具用数据层整理过的 id，登记的时候校验。写错名字在导入时就报错，不会像 `'Snow Clock'`、`'Boton Pass'` 那样静默失效。
- **只存激活的东西。** 现在每只宝可梦一出生就带着 59 个键的 `vstatus` 字典，大部分是 0。
- **"被忽略"不改状态。** Mold Breaker、魔法空间、Gastro Acid 这类效果，是查询时带的一个开关，由钩子机制统一处理。现在的写法是把 `ability` 或 `item` 改成 `None`，用完再改回来，调用方都得记得"改回来"。
- **`clone()` 是引擎自带的。** 在每个对外返回的决策点上，状态、执行进度和随机数状态一起复制。随机数对象要能被复制；传进来做测试的随机数对象也一样。
- **返回值不能反写引擎。** `state`、观察、合法动作、请求和事件中的嵌套容器是不可变值或脱离内部对象的副本。`frozen=True` 不会冻结内部列表/字典，测试须尝试修改嵌套字段。克隆仅共享只读定义和处理函数表。
- **公开信息是状态的一部分。** "这只宝可梦用过哪些招式""特性公开了没有"由规则事件写入 `public`，`observe()` 只从这里取。现在靠"PP 小于最大值就算公开"来推断。

### 4.3 回合流程

只写一次，在 `engine/turn.py`：

```
选首发（决策点），入场效果
循环：
  回合数 + 1
  等双方出招（决策点）
  排序：换人最先；出招按先制度、速度、同速随机
  换人、Mega；入场效果（钉子、入场特性、道具）
  依次出招：
    能不能行动，这一招能不能出（睡眠、畏缩、挑拨、再来一次、硬直……）
    选定实际招式（睡梦、锁定、蓄力的第二回合），扣 PP
    目标能不能打到（守住、免疫、蓄力时在场外）
    命中
    伤害或变化效果，追加效果
    倒下检查；要自主换人的，存下进度返回请求，收到答案后入场效果，接着走
  回合末：天气、异常状态、道具、特性、回合内状态、场地状态的计时
  倒下的补位（决策点），入场效果
  胜负判定
```

实现上是显式的状态机：每个阶段的处理器从 `ExecutionState` 读进度，走到下一个阶段或者一个请求为止。不用生成器保存暂停的位置，生成器停着的时候复制不了。

三种查询各管各的意思：

- **`legal()`**：现在能提交什么。纯查询，不为麻痹、睡眠、畏缩抽随机数。
- **行动结算**：执行的时候看最新的局面，处理不能行动、替换实际招式。只有这一条路消耗随机数、修改状态。
- **行动的概率**：AI 在假设世界里用纯查询或者多次模拟估出来，不复用会改状态的检查。

共同的确定性限制由纯查询返回原因，供 `legal()`、界面和 AI 复用；执行时另走 `resolve_action()`，处理睡眠计数、麻痹/混乱抽样、懒惰与硬直等状态迁移。合法动作不等于本次一定能行动：不能因为睡眠或畏缩就禁用全部招式按钮，概率查询也不能消耗真实 RNG。第 34、35 条在独立规则修复 PR 中补上执行效果，不在提取查询时改变旧行为。

上面这张流程图只表示阶段的先后。Mega、倒下、补位、回合末的细部顺序，第七世代的阶段表说了算，每一步都有交互的用例。

### 4.4 规则怎么写

一条规则落在哪一层，看数据表能不能表达：

```
① 数据里的一行（声明式字段）
      ↓ 数据表达不了的
② 通用效果：约四十种，每种写一次，所有招式共用
      ↓ 通用效果覆盖不了的
③ 具名处理函数：@move("sleeptalk")，按 id 登记
      ↓
   特性、道具、场地、回合内状态一律写成
④ 钩子函数：挂在钩子点上，按 id 登记
```

**① 数据。** 招式表里已经有 `status`、`boosts`、`secondary`、`drain`、`recoil`、`heal`、`selfSwitch`、`slotCondition`、`sideCondition`、`weather`、`terrain`、`ignoreDefensive`、`willCrit`、`critRatio`、`multihit`、`stallingMove` 这些字段。现在的引擎只在个别招式的分支里顺手读其中几个，`selfSwitch`、`forceSwitch`、`ignoreDefensive`、`critRatio` 这些一个都没读。新的流水线逐个字段交给对应的通用效果。Sacred Sword 的"无视对方的防御等级"就是这样：数据里有 `ignoreDefensive: True`，伤害函数读它，不需要任何一行专门的代码（第 46 条）。

原始的数据表不能直接当成第七世代的规则：860 项招式里有 117 项是第八世代以后的（`num` 大于 742），52 项是极巨招式，描述里也有后面世代的机制。`data/dex.py` 把原表、固定的来源版本和 `data/rules/gen7.py` 的覆盖合成只读的定义，校验世代、目标、嵌套的效果和规则的 id。

**② 通用效果。** 附加异常状态、附加回合内状态、能力升降、固定伤害和按等级 / 体重 / HP 比例算的伤害、连续攻击、一击必杀、反伤、吸取、自我回复、蓄力两回合、延迟命中、自爆、各种换人、守住类、场地状态、天气和场地、Z 效果。数量由实际的机制定，不凑数。

**③ 具名处理函数。** 睡梦、模仿、挥指、借助这类"调用别的招式"的，戏法空间这类有特殊规则的，以及少数机制独特的招式。现在 `effect_move` 里按名字写的分支，大部分会归到 ① 和 ②，剩下的搬到这里，一个函数只管一招。

**④ 钩子。** 特性、道具、场地、回合内状态不写在查询代码的 `if` 里，而是登记到钩子点上。下面十三个是起点，有实际的使用方才开：

| 钩子点 | 什么时候问 | 例子 |
|---|---|---|
| 上场 | 一只宝可梦入场时 | 威吓、降雨、下载、复制、踩钉子 |
| 下场 | 一只宝可梦退场时 | 自然回复、再生力 |
| 行动前 | 它能不能行动，能不能出这一招 | 睡眠、畏缩、挑拨、再来一次、讲究系列、懒惰 |
| 能力值 | 查询某项能力值时 | 大力士、活力、慢启动、雪隐和沙隐的闪避 |
| 威力、伤害 | 算伤害的两个乘区 | 属性加成道具、生命宝珠、沙之力、舍身、技术员、厚脂肪、多重鳞片 |
| 能否打到 | 命中与免疫判定 | 飘浮、守住类、No Guard、锁定和心眼、蓄力时在场外 |
| 受伤、濒死 | 受到伤害时，将要倒下时 | 结实、气势披带、幻术解除 |
| 造成伤害后 | 打中对方之后 | Moxie（击倒对方后攻击上升）、生命宝珠的反伤、贝壳铃 |
| 附加异常前 | 即将被加上异常状态时 | 免疫类特性、属性免疫（冰不冻、电不麻）、神秘守护 |
| 被降能力前 | 即将被对方降低能力时 | 清净之躯、健壮胸肌、怪力钳、白雾 |
| 能力变化后 | 能力等级变了之后 | 不服输、争强好胜 |
| 回合末 | 每个回合结束时 | 天气伤害、剩饭、剧毒计数、寄生种子、加速、心情莫测、收获 |
| 能否换人 | 查询能不能主动换人时 | 沙影、磁力、陷阱、扎根 |

一个特性可以挂多个钩子（活力既改攻击又改命中）。钩子可以否决，也可以返回修改后的值。每个钩子写明在哪个阶段、什么范围、什么优先级、和同级的钩子怎么排序。"攻击方、防守方、场地、天气"是一个常用的顺序，不是所有机制都套它：回合末的顺序、多段攻击里"每一段"和"整招结束"的时机，各自定义。Mold Breaker 是"问防守方的特性时跳过一部分钩子"，不再是改写对方的 `ability`。

**查询和效果分开。** 查询钩子只读，返回值，不消耗随机数、道具，不发事件，所以 AI 的估值可以放心调用；效果钩子只有结算的路径能调，通过原语改状态。

**登记表和自检。** 处理函数和钩子都用装饰器登记，比如 `@move("sleeptalk")`、`@ability("sturdy")`。仓库里加三个检查：

1. 登记的名字必须在数据里存在（招式、特性、道具各有名字的表）。`@ability("Snow Clock")` 在导入时就报错。
2. 数据表里出现的每个字段都要有个说法：读了、是文案、有意不看、不支持。新的数据表多了一个机制字段而引擎没接上，测试失败。兼容阶段先报告已有的不支持机制，继续保留旧行为；新增或严格规则模式才在开局前拒绝，启用严格模式须独立声明行为变化，不能让现有预置队伍在结构 PR 中突然无法加载。
3. 覆盖报告：每个处理函数至少被一条测试执行到。报告分三栏：实现了的、有行为断言的、不支持的。执行到不等于规则对。

第 1、2 条能提前发现无效 id 和字段遗漏；参数、控制流和类型错误仍依赖行为与交互测试，不能保证第 1、3、19–27 条那类崩溃全部在启动时发现。第 82、84、87 条那样的数据问题，交给启动时的校验。

**统一的时长。** 所有带时间的东西用同一种写法，在一处计时。统一的是调度器（在哪几个边界递减、到期的时候做什么），每种状态自己的定义写明归哪一种：

| 时长 | 怎么计 | 例子 |
|---|---|---|
| 本回合 | 本回合结束就到期 | Mat Block、快速防守、广泛防守 |
| 到拥有者下一次行动 | 拥有者行动时到期 | 同命、心眼 |
| 固定回合数 | 每个回合末减一 | 反射壁、光墙、顺风、神秘守护、治愈之愿 |
| 按拥有者的行动计 | 拥有者每行动一次减一 | 混乱 |
| 按回合计，从施加的那一回合算 | 挑衅、再来一次、定身法这一类 | — |
| 到换下为止 | 不计，退场时清掉 | 替身、寄生种子、束缚、着迷 |

表里的归类是起点，不是结论。动手的时候逐条对照 Showdown 的实现和百科，每一条配四类场景的测试：先手施加、后手施加、该行动的时候不能行动、换下。现在的第 8、28–32、35、86、88 条和 Mat Block（第 42 条）都是这个毛病：边界不对，或者名单里漏了一项。

**数值集中。** `data/rules/gen7.py`：

```python
CRIT_RATE          = (1 / 24, 1 / 8, 1 / 2, 1)     # 第七世代；第六世代的第一档是 1/16
STAGE_MULT         = lambda n: (2 + n) / 2 if n >= 0 else 2 / (2 - n)
ACC_STAGE_MULT     = lambda n: (3 + n) / 3 if n >= 0 else 3 / (3 - n)   # 命中和闪避以 3 为底
DAMAGE_ROLLS       = tuple(range(85, 101))          # 16 档
TERRAIN_POWER      = 1.5                            # 第七世代；第八世代是 1.3
CONFUSION_SELF_HIT = 1 / 3
PP_MULTIPLIER      = 1.6                            # 本项目自己的选择，不是游戏规则
```

每一项旁边注明出处（Showdown 的实现或者神奇宝贝百科）。评审"是不是第七世代的规则"的时候，常数只看这一页；第 47–50 条的数值归到这里，第 45、46 条变成伤害函数里清清楚楚的两步。但常数对了不等于规则对了：数据的覆盖、处理函数、阶段的顺序和取整，各有各的检查。

**四个例子：现在是怎么写的，新办法怎么写。**

| 规则 | 现在 | 新办法 |
|---|---|---|
| Parting Shot（第 41 条） | 没有任何处理 | 数据里已有 `selfSwitch` 和降能力的 `boosts`；能不能换、先降还是先换，由通用效果的顺序管 |
| 结实 Sturdy（第 52 条） | `to_faint` 里只写了气势披带 | `@ability("sturdy")` 挂在"将要倒下"的钩子上，一个函数 |
| 挑衅（第 31 条） | 名单 `vstatus_turn` 里减一次，当回合就少了一回合 | 时长写明在哪一个边界递减，由统一的计时处理 |
| Fake Out（第 66 条） | `switch_on` 标志在回合末被清掉 | 数据里标"只在上场后第一次行动时有效"，看的是上场的时机；回合中途上场和回合末补位各有一条用例 |

### 4.5 事件、随机数、文本

**事件。** 引擎对外只吐事件。种类控制在二十个上下：回合开始、出招、伤害、回复、异常状态、回合内状态的开始和结束、能力变化、特性发动、道具消耗、天气和场地、换人、倒下、动作失败（带原因）、对局结束。每种是一个小的数据类，字段里带数字，主体用 `(哪一侧, 第几个位置)`，不用对象：

```python
Damage(target=(1, 0), amount=187, effectiveness=2.0, crit=False, type_='Ground')
MoveFailed(user=(0, 2), move='earthquake', reason='protected')
```

现在的 `log.add(actor, event, target, val, type)` 已经很接近这个形状，差别有三处：`actor`、`target` 是引擎对象；它同时负责拼文本和推界面；它把"特性公开了""谁是输家"顺手改了。三处都搬进引擎：前两处是 `emit()`，只往事件列表里追加；第三处是规则，写进状态。（阶段 2d 起第三处已经是引擎的了：`engine/events.py` 的 `emit` 在把事件交给日志之前做这两个标记，日志只管记和渲染。阶段 2e 起第一处也没有了：引擎交给日志的是记录，座位、队伍里的位置、当时的名字，日志里没有引擎的对象，读日志的也拿不到对局。）

**事件按座位裁剪。** 上面是内部的事件，不能原样发给玩家。同一个信息策略（4.7 节）决定每个座位、旁观者和公开的回放各能看到什么：对方的伤害只给到约定的精度，隐藏的计数、没出的动作、随机数不给。事件带只增不减的序号，界面逐条播放的时候，看的是那条事件发生时的状态，不是回合结束后的快照。`Transition` 因此包含初始裁剪快照和按序的裁剪状态增量（或等价的逐事件快照），播放时不能回读正在推进的 `Battle`。事件在发出时固化载荷，不保留可变引擎对象。（阶段 2e 起引擎交给日志的就是这样：座位和宝可梦是记录。）关闭模拟的事件记录只能省去输出收集，不能跳过公开信息更新或规则副作用。

**随机数。** `Battle(seed)` 自己持有一个 `random.Random`。所有随机都从这里取，包括随机的强制换人。测试和 AI 想固定随机数，就传一个自己的对象进去，不用再替换模块里的全局变量。查询、裁剪观察、拒绝非法的输入都不消耗随机数；决策方的随机数、假设世界的随机数和引擎的互相独立。`SyncGame` 和 `BattleEnv` 当前的玩家/引擎随机流不同：阶段 0 按驱动分别录制，阶段 1 的适配器保留旧的种子初始化和抽样次序。统一随机流或种子派生规则另开行为变更 PR，并记录随机流版本。

**文本。** `render(event) -> str` 是一张模板表，一个文件。现在 `translate` 里 597 行的分支，多数是把"事件 → 一句话"搬到模板里。结构改造的各个阶段里战报的文本一个字都不变，语料比的就是它；以后要中文文案，再加一张表。

### 4.6 会话

```python
session = Session(Battle(teams, seed), agents=[HumanAgent(), make_agent('genius', rng)])
session.subscribe(presenter.on_transition, seat=0)  # 只收到座位 0 的裁剪输出；可信录制另用内部订阅
session.run()                                # 同步跑完：竞技场、联赛、测试、AI 对 AI

session.start()                              # 或者放到一个后台线程里跑：窗口、服务器
session.submit(seat, battle_id, request_id, action)     # 人类或远端玩家的答案
session.surrender(seat)                      # 请求认输，由对局线程在安全的位置处理
session.cancel()                             # 关窗口：唤醒所有在等的决策方，结束对局
```

- **线程模型。** 一个会话只有一个引擎写线程。会话为同一个请求固定双方上下文，同时发布请求，收齐答案才调用 `step()`。人类和远端座位使用邮箱提交，不在写线程串行执行两个阻塞的 `HumanAgent.decide()`。本地 AI 可同步计算；在线模式在可取消任务中计算，再回投带编号的结果。界面经 Qt 排队信号接收不可变输出，订阅者不能回调修改引擎。
- **请求与取消。** 答案带着对局标识和请求的编号。不是当前请求的一律丢掉：迟到的、重复的、重连之后补交的都不推进引擎（第 95 条）。双方同时出招的时候，先交的一方不会出现在另一方的上下文里。人类的等待可以被唤醒；AI 的搜索拿到一个取消令牌。认输和取消排队，由对局线程在安全的边界处理。控制消息优先于尚未交给引擎的动作批次；已进入一次 `step()` 时等它返回后再处理。旧搜索结果不能写入新请求，订阅者异常不改变胜负；慢速界面使用有界播放队列与恢复快照，不能无限积压。
- **终局只收尾一次。** 自然的胜负由引擎的 `Result` 给；认输、取消、非法动作判负、崩溃是会话的 `Outcome`。两者一起交给展示和录制。`Battle.result` 不被上层伪造，战绩也只在这里记（#26 修过"同时结束"和"战绩记反"）。
- **节奏属于界面。** 现在"每条日志之间停 0.2 秒"写在引擎的调用路径里。新的做法是界面按自己的播放速度逐条展示事件，引擎一口气走完一个回合。
- **异常。** 引擎抛异常时，会话捕获它，把对局记成"崩溃"并带着堆栈结束，界面不会卡死（第 73 条）。网页服务器已经这么做了（对局线程死了就告诉页面），桌面还没有。
- **AI 的档位是参数。** `AI_LEVEL` 不再是模块全局变量，由入口传进来，随机数也一起传。
- **发队伍在引擎之外。** 入口（或者 `session/match.py`）先定分级、读或者抽队伍、造决策方，用的是它自己的随机数；`Battle` 只收两份队伍的描述。`Game.give_tier` 的规则原样搬过去：有人按编号指定了预置队伍，就用那套队伍的分级；否则用选的；都没有就抽一个。"开局定分级不能再抽随机数"这条要人记住的规矩就不需要了（第 75 条）。

### 4.7 决策方

```python
class Agent:
    def decide(self, ctx: DecisionContext) -> Action: ...

DecisionContext
  kind, request_id     # 决策点的种类和编号
  seat
  view                 # Observation
  legal                # LegalActions
  events               # 上一次替我决定之后发生的、按我这个座位裁剪过的事件
  simulator            # 假设世界的工厂：只拿得到观察值、看得到的历史和我的假设
  cancel               # 取消令牌
```

- **`Action` 是不可变的值。** `Action.move(序号, mega=False, z=False)` 和 `Action.switch(位置)`，挣扎有明确的表示，Mega 和 Z 不能同时选。现在是 `{'type': ..., 'item': ...}`，`item` 有时是序号，有时是招式的字典，中间还会被改写。
- **`Observation` 只有两类信息。** 自己的全部信息，加上对方看得见的部分。有一条测试专门检查里面没有隐藏的字段。现在 `get_state` 把对方的整个 `vstatus` 和 `status_turn` 都给了出去（第 71 条）。
- **信息策略只有一份。** `observe()`、事件的裁剪、回放的导出都问同一个地方：这个座位看得到对方的什么。按现状，对方的 HP 百分比、异常状态、能力等级、用过的招式、发动过的特性和道具是公开的；没公开的计数、没消耗 PP 的招式、没公开的道具和特性不是。界面审查第 20 条在议的"对方的 HP 显示到多细"，也在这里定。隐藏信息的边界是数据上的约定，不是给恶意的 Python 插件做的沙箱。
- **`Observation` 能导出旧格式的字典。** 和 `Game.get_state` 同一个形状，给编码器、旧语料和过渡期的界面用。字段本身修了的地方（第 16、71 条）是声明过的差异。
- **`LegalActions`** 就是现在散在三处的 `move_mask`、`z_mask`、`can_switch`，由 `legal()` 一处算出来。界面、AI、训练环境、服务器校验用的都是它。
- **人类**：在线会话使用邮箱提交，先发布所有待答座位，再等待答案。阻塞的 `HumanAgent.decide()` 包装只供独立同步调用方使用；取消会唤醒等待，不能阻塞双方请求的发布。
- **随机、旧启发式**：各一个文件，在 `ai/legacy/`。旧启发式先通过兼容查询保留原公式和决策。改用引擎的伤害与命中查询另开 PR，明确接受出招变化后再删除重复公式。
- **Smart、Genius**：决策的逻辑不动（候选、信念、评分），换的是模拟这一层。它们现在靠 `ai/smart_ai/sim.py` 克隆对局、靠 `model.py` 的 `FoeMon` 把观察值重新拼成引擎对象。新架构里 `ctx.simulator.from_observation(view, hypothesis, seed)` 造出一个自洽的假设世界：我方原样，对方按假设补全隐藏的配招、道具、速度。它是一个真正的 `Battle`，可以 `clone()`、`step()`，走到回合结束后的下一个出招请求再估值；中途冒出来的换人请求由 AI 自己的策略回答。`SeqRandom` 是采样用的随机数，作为假设世界的随机数对象传进去。估值函数改调纯函数 `damage()`，不再有消耗道具的副作用（第 68 条）。**为什么不把真实对局的副本给决策方**：副本里对方的真实配招、道具、HP 和真实的随机数状态都在，靠决策方逐个字段抹掉，漏一个就是泄漏，测试也守不住。
- **神经网络**：`BattleEnv` 的接口（`reset`、`step`、`action_mask`、`events`、`trace`、`replay`）保持不变，`in_turn` 回调是包在请求外面的一层便利。里面换成 `Battle`：第四份回合流程、`EventLog`、重算的掩码都不需要了（替换全局随机数的 `engine_scope`、`player_scope` 已经在阶段 1a 删掉）。`ai/neural/encode.py` 读 `Observation` 导出的字典，`ai/neural/ids.py` 不动，`collect.py --save` 录下的文件和训练状态照旧能读。

### 4.8 界面、网页、联机、回放

**界面。** 桌面的 `Client_UI`（1,440 行）拆成四个视图、一个展示器，加上样式和对话框：

| 新的文件 | 职责 | 从哪里来 |
|---|---|---|
| `ui/field_view.py` | 场上的两只、HP 条、动画 | `update` 里和场上有关的部分（`_update_pivot_hp_bar`、`_hp_apply_bar`） |
| `ui/team_panel.py` | 己方六只的状态、对方的六只、换人槽 | `update` 里和队伍有关的部分 |
| `ui/action_panel.py` | 四个招式按钮、Mega / Z、六个换人按钮，按 `legal` 启用 | `set_zable_move`、`gen_action_type`、`send_action` |
| `ui/log_view.py` | 战斗日志、条件面板 | `add_log`、`_append_battle_log_line`、`_update_conditions` |
| `ui/presenter.py` | 把事件和观察值翻译成上面四个视图的调用；产出视图模型 | `update`、`update_messages`、`_pivot_tokens` 一类的格式化函数 |
| `ui/styles.py` | 样式表、颜色 | 文件开头的样式函数和 `_main_window_stylesheet`（300 行） |
| `ui/dialogs/` | 对战设置、登录 | `team_selection.py` 一族六个文件和 `login_diag.py`，基本原样 |

**共享展示层。** `ui/presenter.py` 和 `ui/text/` 是纯 Python，不导入 PyQt、窗口、网络或引擎内部类，服务器、竞技场和回放工具可单独导入。视图模型只含 JSON 安全值、稳定的控件标识和动作 token，布局与动画留给各端。

**网页。** `web/` 是桌面窗口的移植，`format.js`（391 行）是 `main/client_ui.py` 里格式化函数的移植。新架构里页面不再自己算显示什么：展示器在服务器上算出视图模型（每个控件的文字、能不能点、悬停提示、HP 条的宽度和颜色），页面把它画出来、播动画。格式化和状态机的那部分脚本因此消失，两份逻辑收成一份；HP 条的动画、小屏幕上整体缩小这些留在页面里。设置对话框（第 92 条）在网页上照桌面的重做，预览和校验走 Python 那一份。

**联机。** 协议换成带版本的 JSON 行：

```
服务器 → 客户端   {"v": 2, "battle_id": "b42", "type": "request", "request_id": 12, "kind": "turn", "legal": {...}, "view": {...}}
服务器 → 客户端   {"v": 2, "battle_id": "b42", "type": "events",  "seq": 81, "items": [...]}
服务器 → 客户端   {"v": 2, "battle_id": "b42", "type": "end",     "winner": 0, "reason": "decided"}
客户端 → 服务器   {"v": 2, "battle_id": "b42", "type": "answer",  "request_id": 12, "action": {"move": 2, "z": false, "mega": false}}
```

服务器为每一局开一个会话，一条经鉴权的连接绑定一个对局和座位，对每个答案先看对局标识和请求的编号、再用 `legal()` 校验，不信任客户端。客户端只是"界面加协议"，本地不需要引擎。登录不再是把用户名、口令、队伍拼成一行（第 91、73 条）；没有 `eval`，没有 `str(dict)` 加 `^` 分隔（第 72 条）；口令不打印，打包时关掉控制台。网页的网关不再需要翻译线上格式，仍负责连接、鉴权绑定、输入校验和背压。协议还需定义帧大小上限、错误响应、未知版本拒绝、重连令牌和快照恢复。重连原子返回当前请求、本人是否已答、裁剪快照及事件游标；历史不足时发快照重置，不能盲目补发最后一条消息。

换了 JSON 不等于有了鉴权和加密。口令的存法和传输、TLS、`Host` 的名单（第 93 条）是联机这条线自己的验收项；服务器按分级配对（第 89 条）是另一件事。

**回放。** 回放文件是一份带版本号的记录，不是状态的快照：

```json
{"version": 1, "rules": "gen7", "engine": "<提交号>", "data": "<数据表的摘要>", "seed": 42,
 "teams": ["<队伍文本>", "<队伍文本>"],
 "steps": [{"request_id": 12, "kind": "turn", "actions": {"0": {"move": 1}, "1": {"switch": 3}}}],
 "controls": [], "outcome": {"kind": "decided", "winner": 0}}
```

记录里有每一次选首发、出招、自主换人、补位的选择，也有认输、取消这些控制。加载时新建一个 `Battle`，把动作逐步喂进去，事件照常发给界面；同种子、同动作和匹配的运行版本可确定性重演；大小由动作和事件量实测，不预设只有几 KB。精确重演要求引擎规则、数据和随机流版本全匹配；不匹配时拒绝精确校验，转用已录事件档案播放，或由用户显式选择试演并标出不可验证。提交号只是来源信息，不保证旧运行时仍可执行。另外可以导出一份按座位裁剪过的事件档案：浏览器里没有引擎，网页回放和分享出去的棋谱放的就是它，服务器上的棋谱也就列得出来（第 94 条）。完整队伍、种子、未公开动作和内部事件属于可信记录，不能作为公开分享文件；公开档案只含裁剪后的事件和快照，未结束对局默认不公开。训练环境保留现有 `replay(trace, teams, seed)` 格式的读取适配，不强制重写旧语料；旧 pickle 仅允许在可信离线转换工具中读取。

## 5. 和现状对比

### 5.1 痛点怎么消失

结构只消除成因。每一条待修问题仍然要有人把规则写对、配上一条测试，只是改动的地方从"400 行函数里的某个分支"变成"一个十几行的函数"。

| 痛点（第 2 节） | 新架构里 | 可局部处理的问题（仍需修复） |
|---|---|---|
| A 规则在大函数里 | 数据驱动、登记表、钩子、三项自检 | 33、36、41、43、44、46、51、52、54–65、85 |
| 数据各处手抄 | 道具、特性、Z 石都有表；`dex.py` 按第七世代整理和校验 | 3、82、84、87 |
| 数值散在各处 | 伤害函数分步骤实现，常数集中在 `rules/gen7.py` | 45–50 |
| B 没走过的分支崩溃 | 每个处理函数一条测试；名字拼错导入时就报错；启动时校验数据 | 1、19–24、26 |
| C 时间各管各的 | 统一的调度，每种状态写明边界 | 8、28–32、35、42、86、88 |
| D 状态散在对象上 | 纯数据状态，自带 `clone()`，"被忽略"是查询开关 | 67 |
| E 日志的副作用 | 事件是引擎自己的出口 | — |
| F 四份流程 | 一份 | — |
| G 全局随机数 | `Battle(seed)`；发队伍的随机数也在引擎之外 | 75 |
| H 线程轮询 | 单线程，停在决策点 | 73（线程那部分） |
| I 各算各的 | 一个 `observe()`，一个 `legal()`，一个信息策略 | 16、66、67、71 |
| J 重复的公式 | 一个纯函数 `damage()`，旧 AI 也调它 | 68、76、83 |
| K 界面两份、靠文本驱动 | 展示器出视图模型，桌面和网页只负责画 | — |
| L 联机协议没有边界 | JSON 行、请求编号、会话和座位的校验 | 72、91、95；73（口令那部分） |
| M 开场散在各处 | 发队伍在入口，引擎只收队伍的描述 | 75 |
| 回调里分不清该谁选 | 自主换人是一个请求；随机的强制换人由引擎内部结算 | 103 |
| 回放是 pickle 快照 | 带版本号的动作记录，加事件档案 | 74、94 |

清单里剩下的（第 5–13、15、18、37–40、69、70、77–81、89、90、93、96 条）成因不在结构上，或者在结构之外（资源、文档、部署、实验的工具），这张表不收。

### 5.2 四个要求各自体现在哪里

| 要求 | 体现在 |
|---|---|
| 简洁 | 使用方只需要认识 `Battle` 或 `Session` 的契约和事件；不依赖内部的对象，也没有藏着进度的调用栈 |
| 清晰 | 想知道"这一步为什么这么结算"，按固定的顺序找：`state.py` 里有什么、走到了哪个阶段 → 哪个钩子或处理函数改了它。数值去 `rules/gen7.py`，文本去模板表 |
| 解耦 | 引擎不 import 任何上层；AI 拿不到正在进行的对局；界面和网页只认识视图模型；网络只认识协议；规则和流程分开 |
| 可扩展 | 见下面六种情况 |

### 5.3 加东西的时候要写什么

| 想加 | 要写的 | 不用改的 |
|---|---|---|
| 一个机制普通的招式 | 数据里一行 | 任何引擎代码 |
| 一个机制特殊的招式 | 一个 `@move("…")` 函数加一条测试 | `effect_move`（它不存在了） |
| 已有机制里的一个特性或道具 | 一到三个钩子函数加交互测试 | 伤害函数、能力值函数、上场流程 |
| 一种 AI | 一个实现 `Agent.decide()` 的类 | 引擎、界面 |
| 一个使用方（分析工具、批量对局） | 调 `Battle` | 不用再抄一份回合流程 |
| 一种文案 | 一张模板表 | 引擎 |

## 6. 迁移对照

处理方式分四种：**保留**（逻辑不变，换个位置）、**拆分**（一个东西按职责拆到几处）、**重写**（职责变了，或者要从头按新结构写）、**删除**（新架构里不需要）。

### 6.1 引擎核心

| 现在 | 去处 | 方式 |
|---|---|---|
| `main/env.py`：`Env` 的字段（双方场地状态、天气、场地、伪天气） | `engine/state.py` 的 `FieldState`、`SideState.conditions` | 重写 |
| `Env.set_weather` / `set_terrain`（岩石类道具延长在这里判断） | `engine/effects/field.py`；道具延长是一个道具钩子 | 拆分 |
| `Env.add_sidecond` / `add_slotcond`（叠加上限、治愈之愿） | `engine/effects/side.py`，每种场地状态一个带数据的定义 | 重写 |
| `Env.step` / `step_pseudo_weather` / `set_pseudo_weather`（计时递减、治愈之愿结算） | 回合流程的"回合末"阶段加统一的时长 | 重写 |
| `Env.set_air_lock`（把天气改成 `None`） | 特性钩子：查询天气时回答"没有天气" | 重写 |
| `Env.clear_field`（清钉子、清墙） | 清场类招式的处理函数调用 `SideState.clear()` | 保留 |
| `Pokemon.__init__`（195 行：读图鉴、算能力值、PP × 1.6、Z 掩码，还打印一行） | `data/teams.py` 只解析出队伍的描述；`engine/state.py` 的 `build_mon()` 建战斗状态 | 重写 |
| `Pokemon` 里 59 个键的 `vstatus` | `MonState.volatiles`，只存激活的 | 重写 |
| `ability` / `current_ability` / `base_ability`，`item` / `base_item` / `used_item` | 当前值和形态变化要用的基础值分开存；"被忽略"是查询时的开关，不改真实值 | 重写 |
| `Pokemon.add_status`（61 行） | 原语 `set_status()` 加"附加异常前"的钩子 | 拆分 |
| `Pokemon.add_vstate`（108 行） | 原语 `add_volatile()` 加 `engine/effects/volatiles.py` | 拆分 |
| `Pokemon.boost`（77 行，特性判断在里面） | 原语 `change_stage()` 加"被降能力前""能力变化后"两个钩子 | 拆分 |
| `Pokemon.damage`（127 行，幻术、披带、树果在里面） | 原语 `deal_damage()` 加"受伤""将要倒下"钩子 | 拆分 |
| `Pokemon.heal` | 原语 `heal()` | 保留 |
| `Pokemon.calc_stat`（119 行） | 纯函数 `effective_stat()` 加"能力值"钩子 | 重写 |
| `Pokemon.end_turn`（165 行：异常、天气、树果、特性） | 回合末阶段，按"回合末"钩子的固定顺序逐个调用 | 拆分 |
| `Pokemon.finish_turn`（招式掩码、能否换人、Shadow Tag） | `engine/legality.py` 和纯函数 `can_act()`、`is_trapped()` | 重写 |
| `Pokemon.switch`（80 行：踩钉子、入场特性、道具）、`Pokemon.reset` | 回合流程的换人阶段："下场"钩子 → 清理 → "上场"钩子 | 重写 |
| `switch_on` / `activate` / `turn` / `to_switch` / `retalitate` 这些标志 | `MonState.counters` 里含义明确的计数 | 重写 |
| `set_ability` / `transpose` / `mega_evolve` / `bond_evolve` / `stance_change` | `engine/forms.py` 的几个原语，加对应的处理函数 | 拆分 |
| `use_item` / `lose_item` / `can_lose_item` | 原语 `consume_item()`、`remove_item()` | 保留 |
| `faint` / `to_faint` / `cure_status` / `cure_vstatus` / `loss_pp` / `set_lock` / `add_future` / `add_cond` / `uproar_on_field` | `engine/context.py` 里各一个小原语；`to_faint` 里的披带判断移到道具钩子 | 拆分 |
| `change_type` / `get_random_move` / `can_force_switch` | 原语 `set_types()`；睡梦的处理函数；纯函数 `can_be_forced_out()` | 保留 |
| `Utils.check_prior` | 纯函数 `action_order()` | 重写 |
| `Utils.match_up` / `switch` / `check_switch` / `switch_on`（109 行） | `engine/turn.py` 的换人阶段加上场流程 | 重写 |
| `Utils.step_turn` / `finish_turn` | 回合流程已在 `engine/turn.py`（`TurnFlow`，阶段 2a）；`step_turn` 是给策略 AI 的模拟层和引擎的测试的壳，`finish_turn` 还在 `Utils`。状态变成纯数据之后，流程读的是 `ExecutionState`，帧里不再引用引擎的对象 | 重写（回合已挪走） |
| `Utils.step_turn_pkm`（注释写着 old method for test） | — | 删除 |
| `Utils.use_move` / `resolve_move`（329 行） | `engine/turn.py` 的出招阶段：`resolve_action`（执行检查）→ 选定招式 → 能否打到 → 命中 → 结算 | 拆分 |
| `Utils.check_useful`（191 行） | 三个纯函数：`is_protected()`、`is_reachable()`、`accuracy()` | 拆分 |
| `Utils.effect_move`（434 行，按招式名分支） | 数据里的字段加约四十种通用效果，加 `engine/effects/moves.py` | 重写 |
| `Utils.calc_dmg`（416 行） | 纯函数 `damage()` 分步骤实现，加"威力""伤害"钩子；宝石和树果的消耗移到事件钩子上 | 重写 |

### 6.2 对局编排和日志

| 现在 | 去处 | 方式 |
|---|---|---|
| `Game.__init__`（按全局的 `AI_LEVEL` 造 AI） | 入口显式传入决策方和随机数 | 重写 |
| `genius_style` / `build_ai` / `AI_LEVEL` / `AI_LEVELS` / `BETA` | `ai/` 里的登记处（`make_agent`） | 保留 |
| `Game.give_tier`、`Player.team_tiers` / `random_preset_team`、`lib/read_team.py` 的 `PRESET_TIERS` / `pool_of_one_tier` | 发队伍的一步（入口或 `session/match.py`）和 `data/teams.py`；规则原样搬 | 拆分 |
| `Game.mainloop`（线程加轮询；自阶段 2b 起对局是 `engine/turn.py` 的：它一次一个请求地驱动流程，`Game._play`，发信号的等待和轮询还在这里，没有自己的回合和轮次） | `engine/` 的回合状态机加 `session.Session` | 重写（回合已挪走） |
| `Game.send` / `append_move` / `reset_round`、`moves` / `round_players` / `move_exist_pid` / `send_action`（按到达顺序收动作；Z 招式自阶段 2b 起由流程转换） | —；动作直接作为 `step()` 的参数，Z 招式的转换在 `engine/actions.py` | 删除 |
| `Game.call_switch`（阶段 2c 删除：引擎不再回调对局要换人。#26 之后对局结束就不等了。阶段 2a 之前是引擎从招式里回调它，几个驱动也用它答复回合内的换人；后来回合内的换人是流程的请求：`BattleEnv` 当场答复，`Game.mainloop` 问自己的玩家，`Game._switch_in_turn`；最后剩下回调的 Emergency Exit 在阶段 2c 也成了请求） | 回合内的换人是决策点，引擎存下进度返回；会话层可取消的等待 | 删除（阶段 2c 已删） |
| `Game.get_state`（124 行） | `engine/observe.py` 加 `engine/legality.py` | 重写 |
| `Game.send_log` / `update` / `force_wait` / `ui_init` / `start` | `Session.subscribe()`：事件和观察值分发给订阅者 | 重写 |
| `Game.surrender` / `request_surrender` / `_drain_surrender_request` / `_finalize_aborted_round` / `force_end` / `ended_from_outside` / `shutdown_and_join` / `_count_win` | `Session` 的生命周期：认输、取消、收尾、战绩，在决策点检查 | 重写 |
| `game_nums`（连打 N 局） | `session.Match` | 保留 |
| `add_player` / `remove_player` / `set_ui` / `set_server` / `set_client` / `get_ui_player` / `get_player` / `get_status` | `Session` 的构造参数和订阅 | 删除 |
| `main/game.py` 的 `run()` | `app/` 下的入口 | 保留 |
| `BattleLog.add`（翻译、两次 `print`、推界面、睡 0.2 秒；它顺手做的两个标记，特性公告了、谁是输家，阶段 2d 搬进了引擎的 `engine/events.py`，日志只管记和渲染） | `engine/context.py` 的 `emit()`：只往事件列表里追加；节奏归界面的播放队列 | 重写（两个标记已搬出；阶段 2e 起它拿到的是记录，不是引擎的对象） |
| `BattleLog.translate`（597 行） | `ui/text/en.py` 的模板表，文本不变 | 重写 |
| `BattleLog.step` / `reset` / `step_print`、写日志文件 | `session/recorder.py` | 保留 |
| `BattleLog.latency`、`print_log` | 界面的播放速度和日志开关 | 保留 |
| `ai/neural/env.py` 的 `EventLog`、`ai/smart_ai/sim.py` 的 `NullLog` | —；事件是引擎自己的出口（阶段 2d 起引擎经 `emit` 报告、日志由驱动给：`EventLog` 不再重做那两个标记，`NullLog` 什么都不做） | 删除（出口已做；两种日志还在用。阶段 2e 起日志里只有数据，副本共用它记下的事件） |
| `logType`（`lib/const.py`） | `engine/events.py` 的事件类 | 删除 |

### 6.3 玩家、AI、工具、测试

| 现在 | 去处 | 方式 |
|---|---|---|
| `Player`（线程、信号、校验、取状态、组队，全在一个基类里） | 拆成四处：`engine/legality.py`（校验）、`ai/base.py`（`Agent`）、`session`（驱动）、入口（发队伍） | 拆分 |
| `Player.mainloop` / `start` / `signal` / `game_ended`（每个玩家一个线程，靠看对局结束没有才退出） | —；只有一个对局线程，决策通过 `Agent.decide()` 请求，取消令牌叫醒 | 删除 |
| `Player.check_valid_action` / `check_valid_switch`（顺手把序号换成招式字典、换成挣扎） | `engine/actions.py` 的 `take_move` / `take_switch`（`Player` 的两个方法只留往哪儿说、答什么）和 `engine/legality.py` 的 `legal()`（阶段 3c） | 重写 |
| `Player.gen_valid_action` / `gen_valid_switch`（不合法就 `force_end`） | 引擎整批拒绝；会话按策略重试或判负，记下请求和座位 | 重写 |
| `Player.get_state` / `get_masks` | `Battle.observe()` / `Battle.legal()` | 删除 |
| `Player.load_team` / `set_team` / `wait_team_config_if_needed` | `data/teams.py` 解析出队伍的描述；入口选队伍的来源；引擎建战斗状态 | 拆分 |
| `Player` 的 `get_last_alive` / `get_pivot` / `lose` / `get_opponent_pivot` / `faint` / `use_mega` / `use_z` / `cure_all` / `switch` | `SideState` 上的字段和 `engine/context.py` 的原语 | 删除 |
| `RandomPlayer`（`main/player.py`） | `ai/random.py` | 重写（十几行） |
| `AlphaPlayer` / `BetaPlayer`（`main/player.py`），`lib/tool.py`、`lib/tool2.py`（`calc_dmg` 各 330 行，`check_useful` 各 72 行） | `ai/legacy/`：启发式规则保留，伤害和命中改调引擎的查询函数；`BetaPlayer`（第 76 条）评估之后退役 | 重写 |
| `SmartPlayer` / `GeniusPlayer`（把 `SmartAI.decide_action(player, obs)` 接到线程协议上） | `ai/base.py` 的 `Agent.decide()` 的薄实现 | 重写（很薄） |
| `ai/smart_ai/brain.py`、`evaluate.py`、`knowledge.py` | 留在原地，决策的逻辑不动；`Evaluator.damage` 改调 `damage()`；校准和记忆改读裁剪后的事件 | 部分重写 |
| `ai/smart_ai/model.py` 的 `FoeMon`、`build_moves`、`guess_evs`（把观察值重新拼成引擎里的 `Pokemon`） | 变成假设：对对方隐藏信息的猜测，交给 `ctx.simulator` 造假设世界 | 重写 |
| `ai/smart_ai/sim.py`：`Sandbox`（阶段 1a 之后只留随机数来源，不再替换模块；替换它的是 `clone_env`，给副本的场地设发生器和一个不出声的出口）、`SimPlayer`、`SimGame`、`light_copy`、`spawn`、`clone_team`、`clone_player`、`link_traps`、`clone_env`、`play_turn`、`NullLog`、全局锁 `SIM_LOCK` | —；换成 `Battle.clone()` 和 `step()`。`SeqRandom`、`FixedRandom` 留下，当假设世界的随机数对象 | 删除 |
| `ai/genius_ai/brain.py`、`belief.py`、`temperament.py` | 留在原地，逻辑不动，接入方式和 Smart 相同 | 部分重写 |
| `ai/neural/env.py`：`BattleEnv`（含 `EventLog`、重算的掩码；`engine_scope`、`player_scope` 两个替换模块的作用域已在阶段 1a 删除，自己的回合流程协程已在阶段 2a 删除：它一次一个请求地驱动 `engine/turn.py` 的 `TurnFlow`） | `Battle` 之上的薄封装，接口不变 | 重写（变薄） |
| `ai/neural/encode.py`、`ai/neural/ids.py` | 不动；编码器读 `Observation` 导出的字典 | 不变 |
| `ai/arena.py` 的 `SyncGame`（自己的回合循环已在阶段 1b 删除；现在打在 `BattleEnv` 上，带着竞技场自己的东西） | 计时和决策的记录留在竞技场这一层 | 已变薄 |
| `ai/arena.py` 的其余部分、`ai/league.py`、`ai/neural/` 的采集和训练脚本 | 留在原地 | 保留 |
| `tests/test_engine_*.py`（用 `_Pinned` 固定随机数：钉的是 `Env.default_rng`，阶段 1a 之前靠替换模块里的 `random`） | 场景保留；随机数通过 `Battle(rng=...)` 传入；每修一条问题加一条场景测试 | 保留 |
| `tests/test_smart_ai.py`、`test_genius_*.py`、`test_rl_env.py` | 断言保留，夹具改用 `Battle` 和假设世界（`Sandbox` 不在了） | 保留 |
| 新增的测试 | 三项自检；同种子同动作得到同一串事件；观察值里没有隐藏信息；`legal()` 给出的动作引擎都接受；每个决策点克隆之后接着走和本体一致；线程版和新内核对得上；每个处理函数被执行到 | 新增 |

### 6.4 界面、联机、数据

| 现在 | 去处 | 方式 |
|---|---|---|
| `main/client.py`：`Client`（套接字、登录、重赛、本地模式下直接连 `Game`）、`run_client_test` / `1p` / `2p` / `online` / `replay` 五个入口 | `app/desktop.py` 的入口，加 `net/client.py`（只管协议） | 拆分 |
| `main/client_ui.py`：模块一级的样式和格式化函数（约 800 行）、`Client_UI`（1,440 行） | 第 4.8 节的七个文件 | 拆分 |
| `Client_UI.update_messages`（`split('^')` 加 `eval`）、`add_log`（每条日志全量刷新、写 `log.txt`） | 订阅事件和观察值，协议换成 JSON；节奏在界面的播放队列里 | 重写 |
| 回放：`_replay_snapshots` 加 pickle | `session/replay.py`：带版本号的动作记录，加导出的事件档案 | 重写 |
| `main/server.py`：`Server`（连接、登录、匹配、多对局、Redis、`eval(data)`）、`ServerWindow` | `net/server.py`、`net/protocol.py`、`ui/server_window.py`；对局逻辑全部走 `Session` | 拆分 |
| `main/web_server.py`：`WebServer` 和 `_RequestHandler`（页面、素材、接口）、`_WebSocket`、`LocalBattle`（第三份"本地的对局怎么开"）、`OnlineLink`（网关）、`team_choice`（队伍串的校验）、`team_problem`（对战设置里查队伍，#29，和桌面同一个函数）、`ReplayUnpickler` | 页面、素材、接口留在网页的服务器里；`LocalBattle` 和 `Client.start_local_battle` 是同一件事，合进 `Session`；协议换成 JSON 之后 `OnlineLink` 保留转发、连接与鉴权边界 | 拆分 |
| `web/`：`battle.js`（状态机、动画）、`format.js`（格式化）、`net.js`（`Client` 的移植）、`dialogs.js`、`pbe.js`、`setup.js`（对战设置，#29，`main/team_selection.py` 的移植） | 页面只画展示器出的视图模型；动画和缩小留下 | 重写（变小） |
| `main/ui_player.py`：`UI_Player` / `myPlayer`（`set_action` 加 100 毫秒轮询、`apply_team_choice`） | `session/human.py` 的 `HumanAgent`；选队伍的那部分归入口 | 重写 |
| `main/team_selection.py`、`team_preview.py`、`team_browser.py`、`setup_theme.py`、`setup_widgets.py`、`team_art.py`（设置对话框，共 3,327 行）、`main/login_diag.py` | `ui/dialogs/` | 保留 |
| `run.py` | `app/__main__.py` | 保留 |
| 打包配置（不在仓库里；第 73 条提到的 `PokeBattle.spec`） | 配置进仓库：关掉控制台，日志走 `logging` | 新增 |
| `lib/const.py`：`ActionType` / `SwitchType` / `Status` / `Stat` / `Ctg` / `Weather` | `engine/ids.py` 和 `data/ids.py` 的枚举 | 合并 |
| `lib/const.py`：`Signal`、`State` | —（新架构里没有对应的东西） | 删除 |
| `lib/const.py`：`protect_moves`、`vstatus_turn`、`z_crystals`、`mega_stones`、`memories`、`plates`、`Z_MOVES`、树果表、`nature_gift`、`sound_move` 一类手抄的招式名单、属性相克表（`Attr`、`Attr_Mat`） | `data/derived.py`，从数据表生成。手抄的 `'Coba Berry': 'Fighting'`（第 65 条）、表里没有的八种专属 Z 石（第 82 条）不会再有 | 生成 |
| `lib/const.py`：`Color`、`WeatherNames`、`names`、`full_status`、`full_stat`、`upper_stat` | `ui/` 下的显示用表 | 保留 |
| `lib/functions.py`：`gen_stats`，`lib/const.py` 的 `Nature` | `data/stats.py`，公式不变 | 保留 |
| `lib/functions.py`：`gen_z_move` | `data/z_moves.py` | 保留 |
| `lib/functions.py`：`get_ct`、`calc_stat_lv`、`get_attr_fac`、`calc_type_buff`、`imm_poison`、`imm_ground` | `engine/queries.py`，数值来自 `data/rules/gen7.py` | 重写 |
| `lib/functions.py`：`move_to_key`、`pkm_to_key`、`None2Zero`、`gen_def_type`、`gen_atk_type` | `data/keys.py` | 保留 |
| `lib/functions.py`：`allowed_move`（掩码） | `engine/legality.py` | 保留 |
| `lib/read_team.py`：`normalize_team_text`、`parse_team_sheet`、`parse_team_sets`、`legality_problems`、`preset_tier`、`list_preset_team_ids`、`pool_of_one_tier`、`read_team` | `data/teams.py`：解析的逻辑不变，返回纯队伍的描述（现在每读一只就建一个引擎里的 `Pokemon`） | 保留 |
| `lib/model.py`（13 行，没有地方用） | — | 删除 |
| `temp/test.py`、`temp/request.py`（原作者的一次性脚本，没有地方引用） | — | 删除 |
| `data/moves.py`、`data/pokedex.py`、`data/moveset.py` | 原地不动，加一个 `data/dex.py` 按第七世代整理和校验 | 保留 |
| —（现在没有） | `data/abilities.py`、`data/items.py`：名字和世代的表，供自检用 | 新增 |

### 6.5 功能和接口

| 现在的用法 | 新架构里 |
|---|---|
| `Game(mode='1p' / '2p' / 'test' / 'online', ai_level=…)` 加全局的 `AI_LEVEL` | `Session(Battle(...), agents=[...])`，决策方由入口显式给出 |
| `player.signal(Signal.Move / Switch / ...)`，线程里轮询 | `Agent.decide(ctx)`，会话在决策点调用 |
| `Player.gen_valid_action()` 返回 `{'type': ..., 'item': ...}` | `Action.move(i, mega=..., z=...)`、`Action.switch(slot)` |
| `Game.get_state(pid)` | `Battle.observe(seat)`，加 `Battle.legal(seat)`；编码器和界面读它导出的、同形状的字典 |
| `Pokemon.move_mask` / `z_mask` / `can_switch` | `LegalActions` |
| `log.add(actor, event, target, val, type)` | `emit(Event)`；`step()` 返回的事件 |
| `BattleLog.translate` 产出的文本 | `render(event)`，文本不变 |
| `Utils.calc_dmg`（会消耗道具） | 纯函数 `damage()` |
| `Game.call_switch(player)`（阶段 2a 之前是引擎从招式里回调对局对象，四招随机换人的也是；现在引擎把换人交给对局流程；阶段 2c 起 Emergency Exit 也是请求，引擎不回调对局） | 自主换人和 Emergency Exit 返回请求（阶段 2a、2c 已做，对 `BattleEnv` 就是请求）；随机强制换人由引擎内部结算（第 103 条） |
| `ai.arena.SyncGame`、`ai.smart_ai.sim.play_turn` | `BattleEnv`；假设世界上的 `step()` |
| `ai.BattleEnv` 的 `reset` / `step` / `action_mask` / `events` / `trace` / `replay`，`collect.py --save` 录下的文件 | 原样保留 |
| `AI.last_report`（AI 的决策报告） | `Agent.last_report`，不变 |
| `Game.give_tier`、`read_team(tid=0, tier=…)`、队伍的三种线上写法（预置编号、随机、文本） | 发队伍在入口，规则不变；队伍的描述随协议换成 JSON |
| 联机：`str(dict)`、`^` 分隔、`eval`、拼成一行的登录 | JSON 行协议：请求、答案、事件、结束，带版本和请求编号 |
| 网页：`/ws/pve`、`/ws/online` 两条 WebSocket 上的 JSON 消息 | `/ws/pve` 传请求、事件和视图模型；`/ws/online` 保留转发与鉴权绑定 |
| 回放：pickle 的状态快照（`.pkl`） | 动作记录加事件档案；旧文件给读取的办法 |
| 认输、重赛、断线重连 | `Session.surrender()`；重赛是新建一局；重连按请求编号和事件的序号补发，交过的答案不再问（第 95 条） |

## 7. 迁移路线

原则：动到运行代码的阶段一律按 L3 验收。先规定允许出现哪些差异，再动手；纯结构的 PR 白名单是空的，语料必须逐局相同。旧实现可以靠适配器留着做对照，逐个使用方验收通过才删。修规则和搬结构分开提交、分开验收：旧引擎的行为是重构的基线，不等于官方的规则。每个阶段结束时测试全绿，被替代的旧代码删掉。

| 阶段 | 做什么 | 结束时的验收 |
|---|---|---|
| 0 护栏 | 做等价比对工具；录三类基线（引擎、AI 的决策和评分、界面）；记性能基线 | 工具带着测试进仓库；基线的数字记在本文；`ACCEPTANCE.md` 5.3 节改成引用工具 |
| 1 一份同步流程 | 先注入实例 RNG 和日志出口，再通过兼容适配器让竞技场和测试使用 `BattleEnv`；最后一个调用者迁出后删除 `SyncGame` 的循环 | 只剩三处流程（`Game.mainloop`、`BattleEnv`、`sim.play_turn`）；`engine_scope`、`player_scope` 删除；语料逐局相同 |
| 2 可复制的内核 | 状态变成纯数据；显式的执行状态，回合内的换人从回调变成请求；引擎自带 `clone()`；事件变成数据，日志的两个副作用搬进引擎；抽出纯函数的查询 | 语料逐局相同；克隆的测试通过；线程版和新内核对得上；引擎模块里 `print` 和模块级 `random` 的处数为 0 |
| 3 信息边界，无界面的使用方搬进来 | `Observation`、`legal()`、统一的信息策略（能导出旧格式的字典）；策略和先读 AI 的模拟换成 `clone()` 加假设世界；`BattleEnv` 变薄；旧 AI 的伤害公式改调引擎 | "观察值里没有隐藏信息"的测试通过；纯迁移的 AI 决策、评分一致，独立行为变更差异对上白名单；无人依赖后删除旧模拟实现，采样 RNG 保留；性能按同条件对照 |
| 4 会话，有界面的使用方搬进来 | `Session`（请求编号、提交、取消、认输、崩溃收尾）；窗口、服务器、网页都走它；发队伍和定分级挪到入口；桌面窗口拆成展示器加视图，网页用同一个展示器出的视图模型 | 四种决策共用一份流程，`Game.mainloop` 和玩家的线程删除；冒烟 3；各端与自身基线一致，共享视图模型字段逐条对齐；联机人工打几局 |
| 5 数据驱动的规则层 | 数据按第七世代整理；登记表、通用效果、钩子、统一的计时；按"场地状态 → 异常和回合内状态 → 特性 → 道具 → 变化招式 → 攻击招式"的顺序迁移 | 三项自检通过；每类先迁移结构并保证语料不变，再以独立规则修复 PR 关闭已验证的问题；差异对上白名单；有一份程序生成的覆盖报告 |
| 6 外围和清理 | JSON 协议（桌面和网页一起换）、带版本号的回放和事件档案、打包配置；搬目录，删转发和适配器 | 运行的路径上没有 `eval` 和不受信的 `pickle.load`；旧回放有迁移说明；`Client_UI` 拆完；`main/`、`lib/` 里不再有对局的代码；全部测试通过 |

几点说明：

- **先后的依赖。** 0 → 1 → 2 是一条线，后面的要靠前面的。2 做完且动作、状态、查询、事件和观察契约稳定后分两条线：一条是 3 → 4，无界面的使用方先搬，再是会话和有界面的使用方，动的是 `session/`、`ui/`、`net/`、`app/`；另一条是 5，规则层，动的是 `engine/effects/` 和 `data/`。4 要等 3，因为窗口和网页读的是新的观察值。两条线仍共享契约和验收语料，默认串行合入；规则变化先合入并建立新基线，再验收依赖它的迁移。6 里的协议和回放要等 4。
- **过渡期的两条约定。** 一，`BattleEnv` 的接口从头到尾不变，竞技场、采集、训练和它们的测试只适配这一次。二，`Game.mainloop` 到阶段 4 之前一直在用，靠阻塞适配器驱动同一份引擎（规模取决于实际暂停点与事件契约）（回合中途要换人时，阻塞着等玩家的线程）；阶段 2 补一条"同队伍、同种子、同动作，线程版和新内核的事件相同"的对照测试（阶段 2b 已做，`tests/test_engine_turn.py` 的 `TheThreadedGame`），阶段 4 删除 `Game.mainloop` 后，把这条护栏转为公共契约与原基线的回归测试。
- **状态先行，规则后动。** 阶段 2 先用兼容外观将原属性读写代理到纯数据状态，再在特征测试保护下改成显式上下文。可暂停的换人需要重写调用路径，不能承诺 `effect_move` 一行不改：嵌套调用栈、剩余出招、多段命中和入场再倒下均要编码进执行队列。先做可暂停、复制、恢复的纵向切片，再扩展其余阶段。规则代码搬到效果和钩子上是阶段 5 的事，一类一类来。
- **PR 的大小。** 每个 PR 只切换一个可独立验证和回退的边界，不按一天压缩范围。基线语料不可覆盖：目标分支推进时保留原基线，先验证未改的目标分支；如有合法行为变更，再创建带新来源信息的基线并记录差异。阶段 2 按状态、可暂停执行、克隆、事件与查询切片；新增纯查询先和旧函数在隔离副本上的输出对照，不在提取接口时改动结算的道具消耗。
- **阶段 1–4 相关的行为变更。** 在对应结构提取后另开 PR，事前声明差异并加回归测试：第 103 条在阶段 2 后修；第 16、71 条在阶段 3 中单独修；纯伤害查询去掉消耗副作用（第 68 条）、旧 AI 统一公式、假设世界补全或换人策略改变也须单独比对决策与评分；第 95 条在阶段 4 中单独修。不能以“AI 接口变了”概括所有决策差异；安全观测成为唯一出口后不得为旧 AI 恢复隐藏字段。
- **哪些问题现在就在旧引擎里修。** 崩溃类（第 1、3、19–24、26 条）和名字拼错的（第 41 条的 Baton Pass、第 60、65 条）都是一两行的改动，不必等。修的时候各加一条场景测试，后面的阶段直接拿来当护栏。
- **哪些问题留到阶段 5。** 成批的规则：第 42–65、82–88 条里还没修的。它们在旧结构里每一条都要往 400 行的函数里加分支，在新结构里每一条是一个十几行的处理函数加一条测试。
- **AI 要跟着规则校准。** Smart AI 是按引擎的**实际行为**建模的。引擎的行为一变（第 103 条是头一处），`ai/smart_ai` 和 `ai/genius_ai` 里对应的假设要同步改，`test_smart_ai.py` 和 `test_genius_*.py` 是护栏。第 12 条复核后撤销了：对方换人那一回合守住失败是符合规则的，不是引擎的偏差。
- **性能是验收项，不是事后优化。** 阶段 0 记下四个数字：无界面无文本时每秒能走多少回合、复制一份对局要多久、Smart 和 Genius 每步决策多久、占多少内存。2026-12-01 在一台 Linux 主机上粗测（Python 3.10，机器的负载在 100 上下）：`ai/neural/collect.py` 单进程随机对随机 5,146 回合/秒、64 回合/局；策略 AI 对旧 AI 四局，策略 AI 平均每步决策 76 毫秒，旧 AI 1 毫秒。另一台机器写作时测的单核约 3,300 回合/秒，`SMART_AI.md` 写的是每回合 0.1–0.3 秒。这些只是量级，不是门槛：比较的时候按 `ACCEPTANCE.md` 第 6 节新旧交替各测三次、取中位数。阶段 0 用 `tools/equivalence.py bench` 实测（2026-12-01，Python 3.10，一台 load average 53 的共享主机，各三次取中位数）：无界面无文本每秒 6,009 回合；Smart 每步决策 80 毫秒、Genius 263 毫秒（各自默认的时间预算）；一个工作进程峰值内存 147 MB；克隆时间要到阶段 2 内核有了 `clone()` 才测得。逐点录一份记录比空打慢 30 倍、每千局 177 MB。每个阶段均按同条件对照；超出重复测量波动的退化先定位解决，或在切换前明确记录并接受取舍，不能只凭一次计时判定通过。

### 7.1 每个阶段共同要交的东西

- 全部测试通过，冒烟 1a、1b、2a、2b、3 通过；动了界面或联机的，请用户在桌面和网页上各走一遍。
- 引擎的语料随机、旧 AI（默认 Alpha，Beta 单列已知失败）各 2,000 局逐局相同（声明过的差异逐类对上白名单）；动了 AI 的，另有固定种子、固定采样、无限时间预算下的决策和评分语料；动了界面的，另有桌面和网页的界面语料。
- 第一处差异要能解释到"哪一局、哪一步、哪一项"，不是改期望值让测试变绿。
- 克隆的用例覆盖选首发、普通回合、回合中途的自主换人、单方和双方补位、踩钉子接着倒下；拒绝输入、纯查询和观察都不改状态、不动随机数。
- 规则层的用例覆盖多段攻击、伤害的取整、同级钩子的顺序、先后手施加状态、回合末多个来源互相触发。
- 汇报里写明：哪一级，跑了什么，没验证的是什么。

### 7.2 下一步

- [x] 按 `ce71285` 复核现状，改写本提案（2026-12-01）。
- [x] 评审并补齐实施门槛与默认选择（2026-12-01，见第 7.3、10 节）。
- [x] 阶段 0：等价比对工具、三类基线、性能基线（2026-12-01 至 12-02。工具和用例是 `tools/equivalence.py`、`tests/test_equivalence.py`（70 个用例，Python 3.7 和 3.10 各通过一遍；全套测试 705 个在两份解释器上各通过一遍，冒烟 1a、1b、2a、2b、3 也各通过一遍；#29 合入后在 `b16a216` 上重验：全套 717 个，`master` 自己 647 个，冒烟照旧，16 份基线在 Python 3.10 上重验 24 条命令全部 `0 differ`）；基线在仓库外，数字和查明的事实见 [`EQUIVALENCE_TOOL.md`](EQUIVALENCE_TOOL.md) 第 6–8 节。PR #28）。
- [x] 阶段 1a：引擎从对局的场地取随机数（`Env.rng`）、经它报告（`Env.outlet`），各驱动取数的次序不变；`BattleEnv` 和策略 AI 的模拟不再替换引擎的模块，同进程里两局对局交错或分在两个线程里跑，各是单独跑的那一局；`engine_scope`、`player_scope` 删除，`SIM_LOCK` 留着。验证见 7.3 节。
- [x] 阶段 1b：竞技场（`ai.arena.SyncGame`）打在 `BattleEnv` 上，自己不再有回合流程；测试和等价工具跟着走。验证见 7.3 节。
- [x] 阶段 2a（暂停切片）：一个回合怎么走只写在 `engine/turn.py` 的 `TurnFlow` 里，显式的状态机，停在选首发、出招、补位和回合内被强制的换人；引擎在招式做到一半要人换人时不再回调对局，而是把换人和走到哪一步交给流程；`BattleEnv` 驱动它，接口没变；`Game.mainloop` 和 `sim.play_turn` 经 `Utils.step_turn` 这层壳走它。任一请求处 `clone()`：副本和本体各自往下走，事件、观察、请求和随机数相同，彼此隔离。验证见 7.3 节。
- [x] 换到 Python 3.12（2026-12-02，用户的决定，不是重构的一个阶段）：`requirements.txt` 和各处文档改成 3.12，等价工具读依赖版本改用标准库，从这一批起测试只在 3.12 上跑。验证见 7.3 节。
- [x] 阶段 2b（线程版接上）：`Game.mainloop` 经阻塞适配器（`Game._play`）驱动流程，带"同队伍、同种子、同动作，线程版和新内核的事件相同"的对照。验证见 7.3 节。
- [x] 阶段 2c（Emergency Exit 的请求）：引擎不再回调对局要换人，`Game.call_switch` 删除；`Pokemon.damage` 只做记号，流程在引擎下一个停下来的地方问（招式结算完之后、回合末的效果之后、把它换上来的换人之后）。顺带改了时机（待修清单第 104 条）：招式结算完才换。验证见 7.3 节。
- [x] 阶段 2d（引擎经一个出口报告）：`engine/events.py` 的 `emit` 是引擎唯一的出口；特性公告了就是公开的、谁输了，这两件事由它做（`Pokemon.ability_revealed`、`Env.loser`），日志只管记和渲染。验证见 7.3 节。
- [x] 阶段 2e（事件是数据，副本共用日志）：引擎交给日志的是记录（`EventSeat`、`EventMon`：座位、队伍里的位置、当时的名字），事件里没有引擎的对象；`TurnFlow.clone` 共用日志已经记下的事件，不再逐条复制（日志的列表仍各复制一份）。验证见 7.3 节。
- [x] 阶段 2f（副本照状态的形状复制）：`TurnFlow.clone` 不再逐值遍历对局。`engine/turn.py` 里逐个属性写明一只宝可梦、一个座位、场地和流程各持有的是什么，每个容器调自己的 `copy()`；形状之外的属性照旧逐值复制；照形状复制的副本和以前逐值遍历做出的副本逐一相同（`tests/test_engine_turn.py` 从同一局、在每一类停下的地方各做两种副本）。这一批把副本的价钱量清楚了：静止时约 300 → 78 到 81 微秒，回合里停下来时约 320 到 350 → 93 到 100 微秒；再往下一个量级要改状态的表示（第 8 节"性能"一行）。验证见 7.3 节。
- [x] 阶段 2g（状态里不再有反向引用）：一只宝可梦不持有座位、日志和场地；原来 `Pokemon` 上作用于它的 25 个方法成了 `engine/mon.py` 的函数，开头统一是 `(log, pkm, env, players)`；座位按座位号排（`players[pkm.pid]`），不是回答的先后；副本不再需要"把对局自己的对象换成副本的"这一步。验证见 7.3 节。
- [x] 阶段 2h（抽出纯函数的查询）：规则向对局问的事在 `engine/queries.py`，都是纯函数（不改状态、不抽随机数、不告诉日志）：能力值、一招会做什么、能不能打到、谁先出手。`calc_stat`、`calc_dmg`、`check_useful`、`check_prior` 问它，对对局做的事留在规则里；四条规则原来的写法留在用例里，在一份对局的两份副本上新旧对照。验证见 7.3 节。
- [x] 阶段 3a（一个座位能交什么由引擎回答）：一只宝可梦的限制——哪些招式能选、为什么不能选，能不能行动、能不能选招，能不能换人、为什么不能——是 `engine/legality.py` 的纯函数，回合末 `finish_turn` 问它并把答案留在宝可梦上；`legal()` 按留下的限制一处回答一个座位现在能交什么（招式、Mega、Z、挣扎、换人、替补），带原因。还没有使用方：`Battle.legal()` 把它交给驱动是阶段 3c，那时座位自己的校验问引擎的规则（`engine/actions.py`），训练环境的掩码照旧读引擎留下的限制（等价比对工具把掩码的函数绑在没有对局对象的视图上）。验收见 7.3 节。
- [x] 阶段 3b（一个座位看得到什么由引擎来拼）：`Game.get_state` 原来自己拼那份观察值（122 行），现在`engine/observe.py` 的 `observe` 拼：我方整份，对方按对局里看得见的给，场地、回合数、谁输了；不导入任何东西，不改状态、不抽随机数、不告诉日志。看到的和原来逐键逐值相同，包括待修清单第 16、71 条说的几点（各自单独修）；答案的键有用例钉着。验收见 7.3 节。
- [x] 阶段 3c（对局是一个对象，动作的校验在引擎）：`engine/battle.py` 的 `Battle` 包着 `TurnFlow`——`start`、`step(request_id, actions)`、`served`、`next_round`、`pending`、`done`、`result`、`legal`、`observe`、`clone`；一批答案先整批查过（请求的编号、座位、每个动作），不对就整批拒绝（`Refused`），什么都没动。`engine/actions.py` 是座位自己的校验原来的规则，`Player.check_valid_action` 和 `check_valid_switch` 问它，只留往哪儿说、答什么；窗口的玩家的换人校验留着它自己的措辞，判定相同。`BattleEnv` 持有一个 `Battle` 驱动它；掩码照旧读引擎留下的限制（等价比对工具把掩码的函数绑在没有对局对象的视图上，工具不动）。还没有的：每一步带回它产生的事件（`Transition`；阶段 3d 补上，按座位裁剪、带序号的留给阶段 4 的会话）、对局自己的状态。验收见 7.3 节。
- [x] 阶段 3d（`Battle` 的每一步带回这一步的事件）：`start`、`step`、`served`、`next_round` 各答一个 `Transition`——这一步引擎说了什么（日志留下的事件，含驱动在两步之间自己说的）、现在等哪个请求、终局的结果。位置由 `Battle` 在日志里记，训练环境的 `events` 从它来，自己不再记位置；按座位裁剪、带序号的事件留给阶段 4 的会话。验收见 7.3 节。
- 阶段 3 的后面几批（2026-12-04 用户定的次序；暂不开阶段 4、5：先定信息契约，再实施迁移，最后统一切换并验收）：
  - [x] 先行小批：测试里打到一局结束为止的循环都有上限（PR #54）。只改测试。查清了一件事：阶段 3c 变异检查里转不完的那四项，转的是环境自己的循环 `BattleEnv._go_on`，测试的上限够不着——记为待修第 113 条，修不修由用户定。
  - [x] 独立修复：第 83 条（AlphaPlayer 被迫换人时换到已倒下的 0 号位；PR #55）。被迫换人从合法的候选里兜底；用例覆盖候选全无、0 号位倒下、普通换人三个分支。顺带看清了一件事：等价工具的两个固定场景（`aborted`、`aborted_replacement`）本来就是靠这个缺陷才中止的对局，仓库里的玩家不再交出引擎不收的动作之后，"中止的一局"改由测试座位来给（`tests/equivalence_seats.py`）。
  - [ ] 下一主批：Alpha、Beta 的伤害和命中改调引擎的查询。两个 AI 分别核对评分与决策；声明的差异；查询不消耗道具、不改状态、不动随机数。
  - [ ] 后续批：策略 AI 现有的假设世界改在 `Battle.clone()` 加 `step()` 上执行。拆成两件事：先保持现有假设不变，只迁执行方式，争取空白名单，覆盖回合中途的换人和回合末；随后让模拟工厂只接收授权的观察、可见的历史、显式的假设和独立的随机源——现在的 `Context` 还持有真实的 player，复制 `player.env` 和己方的对象，所以"换成 `clone()` 加 `step()`"本身不等于信息隔离；后一步可能改变决策，不能预先承诺空白名单，也不能直接克隆真实的 `Battle` 再遮掉几个字段。**"状态变成纯数据"在这里定**：先测构造、克隆和模拟各自的成本，没有证据就不扩大成一次全量重写。
  - [ ] 阶段 3 收口：统一的信息投影（信息契约落到一处），拿掉真实对象的旁路，所有使用方适配。最终门槛加一条强测试：同一座位的公开历史和已知信息不变、只改隐藏的真值时，这个座位的观察、公开事件和模拟工厂的输入都相同；另有模型与旧语料的兼容检查、性能对照（重新测当前端到端的基线：各轮的百分比不能直接相加）。
  - 第 71 条的第三点（对方的易变状态和异常的回合数）在收口那一批里修，用户选的是 A：先定契约，最后一批统一改变模型的输入。编码器保留原维度和字段顺序，经版本化的映射填入安全的特征，暂不削减那 28 维；形状不变只保证能加载，行为变化仍要评估。**契约要逐项核查整个观察**，不只这两个字段：天气、场地和双方条件的剩余计数，按实际生效的特性算出来的对方体重，都要查会不会透露未公开的道具、特性或时长；第 71 条关掉不等于信息边界就完成了。契约的要点：对方状态是否存在，只公开能从公告、可见效果或公开历史确定的部分；随机选出的剩余时长和内部累计值不公开，可由公开历史推算的计数单独定义；"未知"和"没有"分开，不能把所有未知都当成 0。
  - 收口之后进阶段 4。Windows、CUDA 和人工的客户端验证不阻塞现在这些纯后端的批次，阶段 4 的桌面、网页、联机与重连验收要补齐。
- [ ] 状态变成纯数据（一只宝可梦不再靠十五个自己的容器各持一份）在 2f 之后另议：它决定副本能不能再快一个量级；到阶段 3 设计模拟层怎么换时再定。
- [ ] 之后每做完一个阶段，更新这里和开头的状态。

### 7.3 首批 PR、切换门槛与回退

阶段 0 已交付（#28）；阶段 1a、1b、2a 已合入（#33 到 #35），记录在表后；换到 Python 3.12 的一批和阶段 2b、2c、2d、2e 也已合入（#36 到 #40）；阶段 2f、2g、2h、3a、3b、3c、3d 已合入（#42 到 #49），记录在表后；待修清单第 16 条的修复已合入（#51），记录在表后；待修清单第 71 条前两点的修复在 PR #52 里（对着 `master`），记录在表后；再往后的各批尚不能视为已验证。首批交付拆分如下：

| 批次 | 具体交付 | 进入下一批的条件 |
|---|---|---|
| 0a 等价工具 | 快照规范化、逐字段差异、普通与中途换人的记录/重演、AI 重新决策模式；固定场景和变异检查 | 同版本完全一致；改事件、观察、掩码、评分、换人顺序均能定位；缺失语料和未知格式明确报错 |
| 0b 基线清单 | 两队文本、双方种子、分级、数据摘要、解释器/依赖版本、AI 配置；随机与 Alpha 各 2,000 局，Smart/Genius 各至少 20 个固定决策局面，界面固定消息样本；四项性能数字 | 原目标分支验证通过；已知失败固定复现，不静默丢弃；Python 3.7 完整验收通过（2026-12-02 起项目只用 3.12，同一份基线在 3.12.3 上也验过）；环境不可用时可继续采证，但不得将阶段 0 标为完成 |
| 1a 实例依赖 | 注入实例 RNG/日志，保留各驱动原抽样次序；同进程两个对局交错运行互不污染 | 引擎与决策语料一致；再删无调用者的全局替换，不提前移除模拟层仍使用的锁 |
| 1b 同步入口 | 竞技场通过薄适配器接 `BattleEnv`，保留统计、文本、超时、异常归属、CLI 和保存格式 | 竞技场逐步语料和输出一致，原测试通过；所有调用者迁出后删除 `SyncGame` 循环 |
| 2a 暂停切片 | 选首发、普通行动、U-turn 后继续另一方行动、补位踩钉子再倒下；旧驱动通过适配器接入 | 各暂停点复制后继续，事件/观察/请求/RNG 相同且彼此隔离；切片验证成功后再迁完其他状态和阶段（2a 已做，见表后的记录；适配器是 `Utils.step_turn` 这层壳，状态和其余各处还没迁） |

记录协议见 [`EQUIVALENCE_TOOL.md`](EQUIVALENCE_TOOL.md)。界面样本至少覆盖开局、普通出招、Mega/Z、回合内换人、双方补位、认输、重赛和重连；按各端旧行为分别留基线，已有两端差异先登记，不能用“两端一致”掩盖行为变化。

每个迁移 PR 写明旧入口、新入口、剩余调用者和删除条件。适配器只有一个选择点，禁止新旧引擎同时写同一局；失败时回退该 PR 的切换，保留原基线和失败证据。最后一个依赖方迁出前不删旧实现；删除后把跨驱动测试转成公共契约和基线回归，不能把护栏一起删掉。暂停切片或对照失败时先收窄批次，不扩大白名单。行数、耗时和 PR 数均以实施验证为准。

**阶段 1a 的记录（2026-12-02）。** 旧入口是引擎模块里的 `random` 和 `print`：`BattleEnv` 在引擎运行时用 `engine_scope`、`player_scope` 替换它们，策略 AI 的模拟用 `Sandbox` 做同样的事，测试夹具 `_Pinned` 也靠替换模块。新入口是对局场地上的 `Env.rng` 和 `Env.outlet`（`main/env.py`）；不给的时候是类的默认值，也就是模块的 `random` 和内置的 `print`，以前每一局都是这样，竞技场和线程版对局现在也还是这样。`BattleEnv` 在自己那一局的场地上设自己的发生器和一个不出声的出口，队伍也用自己的发生器造（图鉴里不分性别的精灵在造的时候抽性别）；模拟的对局是场地的副本，副本的发生器是 `Sandbox`（`clone_env(env, rng)`），不会继承被复制那一局的。旧入口已经没有调用者：`engine_scope`、`player_scope` 删除，`ai/neural/__init__.py` 不再导出它们。`SIM_LOCK` 留着：`ai/smart_ai/brain.py` 里还有两处在用它；模块替换删了以后模拟层里还有没有别的共享状态靠它串行，这一批没有逐项证明，所以不提前删，删除的条件是模拟层换成 `clone()`（阶段 3）。有意留在模块级的四处，挪动任何一处都会改某个驱动的取数次序：`RandomPlayer` 选招，开局（`give_tier`、`genius_style`），随机预置队伍的抽取，`lib/functions.py` 的 `gen_def_type`；`tests/test_engine_rng.py` 把它们列成名单，名单之外再出现一处就失败。`Pokemon` 的构造函数原来把每一份配置都打印一遍，构造函数没有出口、也没有人读，这条打印删了。

验收（L3，标准先写下再跑）：`ce71285` 的 16 份基线在 Python 3.7.12 和 3.10.21 上各验 24 条命令，白名单是空的，全部 `0 differ`（一共 8,475 局：引擎和竞技场的各份、AI 的 60 局、线程版的 9 个样本 10 局；AI 的另按只重演动作验了一遍）。全套测试 730 个在两份解释器上各通过一遍，跳过 1 个（#28 的分支上 717 个，新增 13 个；3.10 的第一遍里，#29 的一个等网页回应的测试在机器忙时失败了一次，单独重跑 12 次、不并行别的任务重跑全套都通过）；工具的 70 个用例、冒烟 1a、1b、2a、2b、3 也各通过一遍。变异检查在副本树上各撤销一个决定，测试和记录都发现了：模拟的对局继承真实对局的发生器（`SandboxTests` 3 个里 2 个失败，`ai/smart` 20 局全不同）；`BattleEnv` 不把发生器交给场地（`EngineGlobals`、`IsolationTests` 6 个里 3 个失败，引擎随机 2,000 局全不同）；伤害的随机数回到模块级（`test_engine_rng` 8 个里 4 个失败，2,000 局全不同）；队伍不用对局的发生器造（性别那一个失败，2,000 局里 1,918 局不同）；`BattleEnv` 不再不出声（2 个失败）。性能（`tools/equivalence.py bench`，改动前后的两棵树交替各测三次取中位数，一台 load average 58 到 104 的共享主机）：无界面无文本每秒 5,857 → 6,251 回合，Smart 每步 82 → 81 毫秒，Genius 272 → 275 毫秒。没有验证的：Windows；桌面窗口和网页的控件记录没有重录（这一批不动界面，出口的默认值就是原来的 `print`）。

**阶段 1b 的记录（2026-12-02）。** 旧入口是 `ai.arena.SyncGame` 自己的回合循环（`run`、`play`、`call_switch`）：和 `BattleEnv._loop` 调同一套引擎函数，写了两遍；等价工具的 `--driver arena`、`play_one`（竞技场、联赛、自对弈）和七个测试模块用它。新入口还是 `SyncGame`，但它打在 `BattleEnv` 上：向每个座位要动作，交给 `BattleEnv.step`，自己只留着计时（`think`、`calls`）、策略 AI 的决策报告（`decisions`）、谁中止、谁崩溃。`BattleEnv` 为适配器开了几处：构造时可以带来自己的 `Game` 和日志（`game`、`log`），三个钩子说明哪些是适配器自己的（`_deal`、`_goes_on`、`_refused`）；它对外的接口没有变。竞技场的对局和以前逐项相同：`Game(mode='test')` 开局、真实的 `BattleLog`、座位自己发队伍、全部从模块的 `random` 取数、回合内被强制的换人交不出动作时跳过并把这一回合打完、在最后一个允许的回合分出胜负算超时；它没有自己的发生器（引擎的测试钉 `Env.default_rng`），出口是默认的，不在一步之内的强制换人问座位。旧入口的删除条件是“所有调用者迁出”，已经满足，循环删了。剩下没动的两处：`Game.mainloop`（阶段 4 之前都在）和 `sim.play_turn`（阶段 3 换成 `clone()`）。顺带保住的一条：竞技场、联赛和策略 AI 从来不需要 numpy，现在也不需要（`ai.neural.env` 只在算掩码时导入它，`ai.neural` 被问到时才导入编码器）。

验收（L3，标准先写下再跑）：白名单为空。`ce71285` 的 16 份基线在 Python 3.7.12 和 3.10.21 上各验 24 条命令，全部 `0 differ`；其中竞技场的三份（4,200 局，连同竞技场对每一局报告的东西：日志文本、统计、谁赢、为什么没赢完、每个座位被问了几次）现在走的是新路径，等价工具一字未改。全套测试 744 个在两份解释器上各通过一遍，跳过 1 个（阶段 1a 之后 730 个，新增 14 个）；工具的 70 个用例、冒烟 1a、1b、2a、2b、3 各通过一遍。第一遍全套在两个解释器上各有 24 个引擎测试失败：竞技场的对局经 `BattleEnv` 拿到了自己的发生器和不出声的出口，引擎的测试（经 `_two_teams` 建对局、钉 `Env.default_rng`）就钉不住了；把这两处和“不在一步之内的强制换人问座位”改回竞技场原来的样子之后重验，三条各有一个测试守着。变异检查 18 项，在副本树上各撤销一个决定（记录用竞技场三份里最快的 Beta 那一份，200 局）：17 项被测试发现，其中 7 项记录也发现（换掉开局的 `Game`、日志换成 `EventLog`、座位的提问次序颠倒、给定的队伍也定分级、竞技场自己走一步、强制换人不计时、对局自己持有发生器）；1 项没有可观察的效果（训练环境自己的对局不会在回合中途被结束，`_goes_on` 的默认值只在竞技场用得上）。性能（竞技场在一个进程里连打，每份 400 局，新旧交替各 12 份取中位数，一台 load average 42 到 78 的共享主机）：随机对随机每秒 67.2 → 63.8 局，Alpha 对随机每秒 24.1 → 23.9 局。随机对随机慢了约 5%，区间几乎不重叠，原因定位到了：每个决策点多出约 5 微秒，花在给 `trace` 算动作的编号、准备并校验一步、协程的收发上；有思考时间的 AI 看不出来（Alpha 对随机在波动之内，策略 AI 每步决策要 80 毫秒上下）。这一批先记下，阶段 3 把 `BattleEnv` 变薄时再看。没有验证的：Windows；两个界面的控件记录没有重录（不动界面）。

**阶段 2a 的记录（2026-12-02）。** 旧入口有三处。一，一个回合怎么走写在 `Utils.step_turn` 的函数体里，`Game.mainloop`、`sim.play_turn` 和引擎的测试都调它。二，`BattleEnv._loop` 是同一套引擎函数的协程版，自己再走一遍。三，引擎在招式做到一半要人换人的时候回调对局（`game.call_switch`），一共五处：Eject Button 和 Red Card、U-turn / Volt Switch / Baton Pass、Dragon Tail / Circle Throw（都在 `move_after_hit` 里），Roar / Whirlwind（`effect_move`），换下场的宝可梦挨 Pursuit（`Utils.switch`）。新入口是 `engine/turn.py` 的 `TurnFlow`：显式的状态机，里面没有生成器、线程和等待。四种请求（`LEAD`、`TURN`、`REPLACE`、`IN_TURN`，字符串和 `BattleEnv` 接口的一样）。`begin()` 和 `submit(actions, request_id=None)` 一次一个请求地驱动整局；`served()` 是别的驱动替它做了（或者没做）换人之后接着走；`next_round()` 是驱动方在一轮结束处决定继续之后开下一轮；`clone()` 在任一请求处复制。引擎原来回调的地方现在返回 `Switch`：要换人的一方，和换好之后接着做的几层（最外层在前）：`AbilityBack`（Mold Breaker 的招用完把对方的特性放回去，就是 `use_move` 里 `finally` 做的事）、`MoveFrame`（哪一招、第几段、效果之后还是命中之后接着走）、`PursuitTail`、`SwitchTail`。引擎走到哪一步是数据：回合里的位置（定先后、两边的换人、Mega、先后手、回合末）和这一摞帧；一摞帧出了异常，里面的 `AbilityBack` 照样执行。`submit` 先核对答复是不是当前请求的（座位齐不齐、有没有被问、请求的编号），不对就在动任何东西之前拒绝；只剩一只的一边不会被要求换人；答复按交来的次序入账。

三种驱动。`BattleEnv` 驱动流程（`reset` 里 `begin()`，`step` 里 `submit()` 再 `_go_on()`），接口没变。回合内被强制的换人它当场答复，用的还是原来的 `_call_switch`（`in_turn` 回调，没有回调就是替补里第一只）；轮与轮之间流程停下来，由它自己的规矩决定继不继续（回合上限，对局是不是在回合里被结束）。`Game.mainloop`、`sim.play_turn` 和引擎的测试还调 `Utils.step_turn`，它现在是一层壳：`TurnFlow(...).play(动作, game.call_switch)` 把一个回合打完，回合里每次要人换人就当场答复；回合末是这层壳的停点，后面的事（`Env.step`、补位、`finish_turn`、`Round += 1`）和以前一样由调用方自己做，有测试守着两种打法相同。`Game.call_switch` 留给这些驱动，也留给最后一处回调：Emergency Exit（`Pokemon.damage`）。伤害可能来自任何一段效果的中间，把它改成请求是后面一批的事；换人的时机本身也不合规则，记成待修清单第 104 条。副本没有回调，这一处按没有回调的 `BattleEnv` 的规矩办。

副本（`clone()`）有场地、双方的队伍、走到哪一步（帧）、自己的发生器和一份自己的日志；共享的只有引擎不写的东西：招式的数据表、图鉴对一个物种说的话。副本的座位是 `_Seat`，只带引擎会读的那几样（`OF_A_PLAYER`；测试守着引擎多读一样就失败），没有谁向它要动作，答复都从 `submit()` 进来。从模块的 `random` 取数的对局（竞技场的）得到一个从模块当前状态出发的发生器。复制不走 `copy.deepcopy` 的通用簿记：纯数据整个重建，其余的东西经同一个 memo 交给 `deepcopy`，所以对局里是一个对象的东西在副本里也是一个对象，以宝可梦为键的字典换成副本的那一只；宝可梦、座位和日志先造空的、登记进 memo，再填。第一版全用 `deepcopy`，一份副本要七千六百多次调用，首发前 1.2 毫秒、第 98 回合 2.3 毫秒；改了之后 0.37 和 0.86 毫秒。还没做的：状态还是引擎自己的对象互相引用，副本是这张图的复制；日志逐条复制，越到后面越贵（每条事件约 1 微秒；阶段 2e 起不再逐条复制，见下文）；帧和事件里引用的还是引擎的对象。策略 AI 模拟层的轻量复制加走一个回合一共 0.18 毫秒，内核的副本还替不下它（见第 8 节"性能"一行）。

为这一批单独修掉的两个引擎问题挡住了这一批（副本和回调的测试要它们），各在自己的分支上、各带回归测试：换下场的宝可梦和图鉴共用属性表（Trick-or-Treat、Forest's Curse、Burn Up 会改图鉴），`fix/types-of-the-dex`；Emergency Exit 一触发对局就崩，`fix/emergency-exit-crash`。两个分支开在 `master` 上，这一条分支带着它们的 cherry-pick；它们的 PR 合入之后就是 `master` 自己的提交。顺带看到、没有修的：Transform 之后双方连属性表也共用（待修清单第 38 条补上了）；U-turn 解到一半、对方还有 Pursuit 要打的分支实战走不到（Pursuit 是先制招），引擎留着它，帧的样子有测试。

验收（L3，标准先写下再跑）：白名单为空。`ce71285` 的 16 份基线在 Python 3.7.12 和 3.10.21 上各验 24 条命令，全部 `0 differ`，等价工具一字未改。全套测试 788 个在两份解释器上各通过一遍，跳过 1 个（阶段 1b 之后 744 个，新增 44 个：流程的 36 个，两个修复的 8 个）；工具的 70 个用例、冒烟 1a、1b、2a、2b、3 各通过一遍。这些是对 `eacbcfd` 跑的，引擎和工具从那个提交起没有再动；之后这个分支只改了测试模块（见下面变异检查一段），改完的模块 40 个用例在 3.7.12、3.10.21 和 3.12.3 上各通过一遍。`tests.test_engine_turn` 在两份解释器上各连跑 20 遍，全部通过。写的时候这个模块有一个用例靠不住：Triple Kick 每一段各掷一次命中，测试给的生成器只钉住了伤害的浮动，单独跑大约四次里失败一次；换成每次都掷在中间、带种子的生成器之后才定的种子。

基线里的对局是旧玩家打出来的，回合内被强制的换人在里面不多。另外用 43 个手写的场景在阶段 1b 的树和这一棵树上对照（种子 1 到 14，共 602 次），两边在每个停下来的地方的事件、战报文本和状态都相同；脚本没有进仓库。场景是：U-turn 的 13 种（基本的，加上没打中、双方都换、再来一次、Mega、Mega 没了石头、Z、Z 变化招、后手挨 Pursuit、对面守住、气势披带、只剩一只、红牌），Roar 的 5 种（基本的，加上换上来的带着逃出包带、Suction Cups、对方同时换人、只剩一只），Dragon Tail 的 3 种（基本的、换上来的带着逃出包带、一击打倒），红牌的 3 种（基本的、Suction Cups、Z 招），Triple Kick 中途触发逃出包带的 4 种，Pursuit 追打换下场那一方的 7 种（对方带着逃出包带、一击打倒、对方也是 Pursuit、后手、双方都换人、只剩一只），双方都换人，Mega 加换人、加 Pursuit、加逃出包带，打倒后补位，双方同时倒下，和实战走不到的嵌套分支两种。验收链第一遍的这一步没有真的跑：并行的脚本调用的那个小文件没有执行权限，汇总的一行又把“两边都没有输出”算成了相同；看到输出目录是空的才发现。改了脚本（没有输出算错误，有错误退出码就不是 0）之后单独重跑了这一步：602 次两边各有一份输出，全部相同。

变异检查 33 项：在副本树上各撤销一个决定。每一项跑对局流程、竞技场和训练环境三个模块的用例（75 个，按变异所在的文件再加别的模块），再验 `engine/beta`、`engine/scenarios`、`arena/beta` 三份记录，三份都是 `0 differ` 时再验 `engine/random` 的 2,000 局。结果是 33 项每一项都有用例失败。15 项记录也发现：引擎要的强制换人被改成不停（U-turn、逃出包带、Roar），换人之后跟着要做的事被跳过，补位只问一次，补位时另一方没有交空，后一招打在已经换下场的那一只身上，回合末没有走场地，Mold Breaker 的招用完特性没有放回去，一摞帧的次序颠倒，训练环境轮与轮之间不停、回合上限永远不到、把强制换人当成请求；记录里 1 到 56 局不同。其余 18 项记录里看不出来，旧玩家的对局到不了那些地方：请求和答复的规矩（拒绝不属于当前请求的答复，按交来的次序入账，只剩一只的一边不问，回合开始要记日志，强制换人的答复要照办，多段攻击停下来之后余下的几段，停住的招式出了异常特性也要放回去，壳只打一个回合，等着不走的驱动也要答复），和副本（副本和对局共享发生器、宝可梦、日志、位置、列表、以宝可梦为键的字典；从模块的 `random` 取数的对局把 `random` 本身给了副本）。这是第二遍。第一遍（用例 72 个）有三项没有用例失败：跳过命中之后该做的事、停住的招式抛异常时特性没有放回去，这两项只有记录发现（后一项记录也没有）；后一招打错对象，三份记录里有。各补了一条用例。第二遍又有两项：以宝可梦为键的字典在副本里还用对局的那一只做键，谁都没发现，对局里现在没有这样的字典，用例在一只宝可梦和对局流程上各放了一个；训练环境把答复倒着交给流程，三份记录各有 56、15、56 局不同，原先没有用例守着次序，补了一条。第一遍还在第 17 项起停了十八分钟：副本的四个变异让“副本和对局走得一样”的用例失败，而 `assertEqual` 给两条长序列做差异分析不结束，看上去像测试挂住了；换成逐停比较、只报第一处不同的 `assert_same_walks` 之后一两秒内报出来，脚本也给每次测试加了时限。

性能（旧 `5be5bfb`，就是阶段 1b 带上两个修复；新 `eacbcfd`；新旧交替三轮取中位数，一台 load average 44 到 53 的共享主机）。训练环境自带玩家每秒 6,430 → 6,280 回合（−2.3 %；三轮旧 6,348 到 6,544，新 6,269 到 6,593，在波动之内）；竞技场单进程随机对随机每秒 64.9 → 66.8 局，Alpha 对随机 23.9 → 24.0 局；Smart 每秒采样 105 → 104 次、模拟 1,863 → 1,842 次，Genius 31 → 31 次、1,131 → 1,101 次，每步决策 76 → 77 和 254 → 261 毫秒，都在波动之内。有一处超出波动：AI 层模拟一个回合 166 → 181 微秒（+9 %；三轮的中位数旧 165 到 168，新 175 到 192）。原因定位到了：模拟层每个回合新建一个 `TurnFlow`，按 `_at` 一步一步走，每一招、每一段各建一摞帧，这是壳的代价；策略 AI 每步决策要 80 毫秒上下，看不出来。记下，阶段 3 把模拟层换成 `clone()` 加 `step()` 时重测，这一批不改。副本（只有新树有）：首发前 0.37 毫秒，停在 U-turn 的换人处 0.42 毫秒；一场只有变化招的长对局第 10、49、98、197、296 回合是 0.43、0.63、0.86、1.33、1.93 毫秒，这时日志里是 48 到 1,478 条事件；预置队伍的对局第 1 回合 0.38 毫秒。策略 AI 模拟层的轻量复制（场地和两个座位，不带日志）0.05 到 0.06 毫秒。

**换到 Python 3.12 的记录（2026-12-02）。** 这是用户的决定，不是重构的一个阶段：从阶段 2a 之后的那一轮起，项目只用 Python 3.12，测试也只在 3.12 上跑（此前代码按 3.7 写，每一批在 3.7.12 和 3.10.21 上各验一遍）。改的是：`requirements.txt` 的说明和验过的版本；`README.md`、`CLAUDE.md`、`ai/README.md`、`docs/ai/DNN_AI.md`、[`EQUIVALENCE_TOOL.md`](EQUIVALENCE_TOOL.md) 里说解释器的地方；等价工具读依赖版本的那一个函数，从 `pkg_resources` 换成标准库的 `importlib.metadata`（3.12 的虚拟环境里默认没有 setuptools，旧写法不报错，会把每个依赖都记成没有装），工具的 SHA-1 从此是 `6ca3eef9005cd9eecdf11c823b16ce052896f877`，清单的用例多了一条检查。代码本身不用改：换之前先在 3.12.3 上把全套测试打开警告跑了一遍（791 个通过；除了待修清单第 102 条的 35 条语法警告和测试、服务器里没有关的文件句柄，没有别的警告）。第 102 条的警告在 3.12 上导入时默认就打印，`fix/status-is-literal` 合入之后消失。Windows 上 3.12 环境的路径还不知道，`CLAUDE.md` 里留了位置；`.idea/` 里项目 SDK 的名字还是 `Python 3.7 (py37)`，那是本机 IDE 的配置，没有动。

验收（L2：环境、文档和工具里的一个函数；按 L3 的量跑的，只在 Python 3.12.3 上）。白名单为空。`ce71285` 的 16 份基线验 24 条命令，全部退出码 0、`0 differ`（记录是 3.10.21 录的，`verify` 在 24 条命令的每一条上都提示了解释器不同，不算差异）。工具的 70 个用例通过（114 秒），全套测试 792 个通过（339 秒，跳过 1 个），冒烟 1a、1b、2a、2b、3 通过。性能（同一棵树 `c38660d`，`tools/equivalence.py bench`，Python 3.10.21 对 3.12.3，交替各三轮取中位数，一台 load average 92 到 115 的共享主机）：无界面无文本每秒 6,185 → 7,835 回合（+27 %；三轮 5,987 到 6,197 对 7,540 到 7,899）；Smart 每秒模拟 1,782 → 2,147 次、采样 95 → 114 次，Genius 1,052 → 1,285 次、27 → 33 次；每步决策 84 → 70 毫秒和 296 → 242 毫秒；一个工作进程的峰值内存 143 → 120 MB。录一份记录比空打慢的倍数从 33 变成 41：空打快了，录制的开销（序列化和压缩）没有跟着快。之后的各批性能都按 3.12 的数和新旧同条件对照。没有验证的：Windows；带 CUDA 的 torch（这里只有 CPU 的构建）；没有为 3.12 重录基线（记录跨解释器逐局相同，所以沿用 `ce71285` 的这一份）。

**阶段 2b 的记录（2026-12-02）。** 旧入口是 `Game.mainloop` 自己还留着的那一段对局流程：收首发（给两个玩家各发一次 `Signal.Switch`，等交进来两件）、一轮一轮的循环（记回合、发两次 `Signal.Move`、等齐、调 `Utils.step_turn`、`Env.step`、补位的循环里再发 `Signal.Switch` 并调 `check_switch`、`finish_turn`、`step_print`、回合数加一），以及 `Game.send` 在入口上顺手把 Z 招式转换好。新入口还是 `Game.mainloop`，但对局本身交给 `engine/turn.py`：它建一个 `TurnFlow`（轮与轮之间停下），`begin()` 之后交给 `Game._play`。`_asked` 按请求问座位（首发和补位发 `Signal.Switch`，出招发 `Signal.Move`），等的循环和以前一样（处理认输的请求、睡 10 毫秒、对局结束就停），答复按交来的次序交给 `flow.submit`；回合内的强制换人由 `_switch_in_turn` 问（发 `Signal.Switch_in_turn`，和 `call_switch` 是同一种问法），对局在等的时候结束就不换、让流程接着走。在等的时候对局结束，照旧调 `_finalize_aborted_round`；出招做到一半、或者两轮之间对局被结束的，还是交给后面的代码判断，和以前一样。`Game.send` 不再转换 Z 招式：流程在 `submit` 和 `play` 两处转换，已经转换过的（策略 AI 的模拟层是自己转换好交进来的）照留，所以引擎的测试经 `send` 和壳交进来的原始动作照旧能打。没动的：对局和玩家的线程、信号、轮询，`Game.call_switch`（Emergency Exit 的回调），`Utils.step_turn` 这层壳（留给策略 AI 的模拟层和引擎的测试）。删掉的是 `mainloop` 里那三段等待和那一轮循环，四十来行。三个驱动从此都走同一份流程：`BattleEnv` 和 `Game.mainloop` 一次一个请求地推它，`play_turn` 经壳打一个回合。线程、信号和按到达顺序收动作的缓冲（`moves`、`round_players`、`switch_in_turn`）留到阶段 4 换成 `Session` 的时候。

验收（L3，标准先写下再跑，只在 Python 3.12.3 上）：白名单为空。`ce71285` 的 16 份基线验 24 条命令，全部退出码 0、`0 differ`，其中线程版的 9 个样本（10 局：开局、出招、Mega 和 Z 招、回合内换人、双方补位、认输、重赛、断线）走的已经是新的路径。全套测试跑了两遍：验收链在 `07417f1` 上 798 个通过（409 秒，跳过 1 个；换解释器那一批之后 792 个，新增 6 个）；变异检查之后补的四个用例进了 `6edf56b`，在 `d96575d` 上又跑了一遍，802 个通过（613 秒，跳过 1 个；这一棵是补了用例的代码和这一批的文档，分支的末梢比它只多提案里的这段记录）。工具的 70 个用例通过（127 秒），冒烟 1a、1b、2a、2b、3 通过；连跑十遍：先是这一批加的两个类（6 个用例），0 次失败；后来是补了用例的 `TheThreadedGame`（9 个用例），0 次失败。对照测试本身：11 个打完的固定场景，同队伍、同种子、同动作，线程版对局（`Game.mainloop` 带着它的线程）和 `BattleEnv` 驱动流程打出来的，每个决策点的观测、掩码、动作和事件都相同，结局也相同；其中回合内被强制的换人 16 次。

变异检查 18 项：在副本树上各撤销一个决定。15 项在线程版的适配器（`main/game.py`：答复按什么次序交给流程、上一轮的答复有没有清掉、首发和补位问的是什么信号、请求里的每个座位问没问、等的时候认输和对局结束有没有看到、答复没齐就拿走、对局结束时的收尾、轮与轮之间停不停、回合内被强制的换人怎么问怎么交、交进来的是空），3 项在流程对 Z 招式的转换（`engine/turn.py`）。每一项跑对局流程、服务器、对局收尾、训练环境和网页服务器五个模块的用例，再验 `engine/beta`、`engine/scenarios`、`arena/beta`、`ui/messages` 四份记录，四份都是 `0 differ` 时再验 `engine/random` 的 2,000 局。

第一遍在 `07417f1` 上：16 项有用例失败，其中 3 项（问的信号不对、只问第一个座位、对局结束了还在等）是因为有用例一直等不到结果，到 600 秒的上限才算失败；交进来的是空时对局不结束、流程轮与轮之间不停这两项，用例和记录都没有发现。补了四个用例（`6edf56b`：每个请求按种类问对每一个座位、交空就结束对局、对局被结束就不再等、`Game.mainloop` 每一轮自己开），把这五项重跑：问的信号不对的一项 19 个用例失败；只问第一个座位、对局结束了还在等这两项，新加的用例在十秒内失败（旧的用例还是要等到上限）；交空和不停的两项各有一个用例失败，记录仍是 `0 differ`。

记录这边：`submit` 不转换 Z 招式的那一项四份记录都不同（36、4、34、2 局）；等的时候不看认输、答复没齐就拿走这两项线程版的样本各有 1 个不同；答复的次序、上一轮的答复没清、问的信号、只问第一个座位、回合内的换人不做、换人的答复留着不清、回合内的换人当成补位来问这七项，线程版的样本不是报不同而是直接拒收，说"线程版打出来的不是 `BattleEnv` 打的那一局"（第一个或第 2 个决策点就不同，或者一回合后崩了；只问第一个座位的那一项是 300 秒没打完），训练环境和竞技场的记录看不出来，它们不走 `main/game.py`；其余各项记录都是 `0 differ`。轮与轮之间停下今天没有看得出的结果：对局从外面被结束，关掉它只是晚一步才被看到，结局相同；留着一个守住这条约定的用例，是因为阶段 4 的会话层要在这一刻决定继不继续。两遍的原样输出、线程版样本对每一项的回话，留在验收目录里。

性能（旧 `c38660d`，新 `07417f1`；新旧交替三轮取中位数，一台 load average 146 到 185 的共享主机，一次一个进程）。这一批动的是线程版对局和流程收动作的那一处。线程版对局让等价工具重放 11 个打完的固定场景（571 个决策点、237 回合），一轮 40.7 → 40.8 秒（+0.3 %；三轮旧 39.3 到 45.3 秒，新 39.1 到 44.3 秒，在波动之内）。无界面无文本、自带玩家每秒 7,155 → 7,825 回合（+9 %，是负载从一轮到另一轮的波动：三轮旧 6,972 到 7,808，新 7,442 到 7,850；这一批在这条路上只多了一次查表）。Smart 每秒采样 109 → 115 次、模拟 1,927 → 2,042 次，每步决策 73 → 69 毫秒；Genius 33 → 33 次、1,196 → 1,200 次，240 → 239 毫秒；AI 层模拟一个回合 142 → 143 微秒。没有要定位的。

没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

**阶段 2c 的记录（2026-12-02）。** 旧入口是引擎里的最后一处回调：带 Emergency Exit 的宝可梦被伤害打到一半血以下，`Pokemon.damage` 当场调 `game.call_switch`，从任何一段效果的中间把对局叫去换人。多段攻击的后几段照旧按它的名字记在换上来的那一只身上，招式的附加效果落在它下场之后（待修清单第 104 条）；战报里这一行特性写的是对方的名字。新入口：`damage` 只做记号（`Pokemon.to_give_way`，并在场地上计数，`Env.marks`），流程在引擎下一个停下来的地方问（`TurnFlow._exits_first`）：每一招之后（多段的每一段、附加效果都落在它身上之后），回合末的效果之后，把它换上来的那次换人之后（首发、补位、主动换人踩到钉子）。它是一个 `IN_TURN` 请求，和 U-turn 的一样：`BattleEnv` 经 `in_turn` 回调当场答复，`Game.mainloop` 问自己的玩家（`_switch_in_turn`），等着不走的驱动经 `Utils.step_turn` 当场答复。`Game.call_switch` 删除。几处换人相遇时按规则定：招式本身或道具把它换下场（Roar、Dragon Tail、逃出包带），或者它就是 U-turn 的使用者、又被反伤打到一半血以下，只换一次，特性不发动也不写日志；被 U-turn、Volt Switch 打到一半血以下，它换、使用者不换（`UsersOwn`）；两边的场上宝可梦都被记号时 0 号座位先换；这一方只剩它一只、它已经被这一下打倒、或者本来就在一半血以下，不换。战报里这一行写它自己的名字。`_play` 在可能落下伤害的每一步之后看一眼；没有记号时每次只比较一个计数，一回合三次。

验收（L3，标准先写下再跑，只在 Python 3.12.3 上）。声明的差异只有一处，待修清单第 104 条的时机；2026-12-01 的 500 套预置队伍里没有带 Emergency Exit 的，16 份基线里没有一局到得了它，所以白名单为空、记录不该动：`ce71285` 的 16 份基线验 24 条命令，全部退出码 0、`0 differ`。新旧两棵树上三个手写的场景（一招打中、三段的 Triple Kick、带麻痹的 Nuzzle）的战报对照记在验收目录里：旧树第一段之后就换人、后两段照它的名字记在换上来的那一只身上，附加效果在它下场之后；新树三段都打在它身上、麻痹落在它身上，然后才换；其余各行相同（12 行不同）。

全套测试：验收链在 `1928a60` 上 819 个里两个失败，照实记下。一个是 `tests/test_server.py` 的一条用例还在调这一批删掉的 `Game.call_switch`（它在线程里调，异常没有传回用例，用例只是等不到座位被问）：改成 `Game._switch_in_turn`，和 `tests/test_engine_turn.py` 里对应的那一条一样，单独跑三遍通过，并进了测试那一提交（`7d1f2cc`）。这一处是开发时漏掉的：当时只跑了引擎、竞技场和训练环境的几个模块，这一遍是这一批第一次跑全套。另一个是网页服务器的 `test_how_many_battles_are_played_at_once`，5 秒内没等到回话：那一遍跑的时候主机的 load average 在 250 到 350 之间（之前各遍是 150 到 220），全套用了 614 秒（之前 410 秒上下）；这一条单独跑三遍都通过，末梢上的那一遍全套里也通过。补了那条用例之后的末梢 `63e1e7b` 上又跑了一遍全套，825 个通过（435 秒，跳过 1 个；阶段 2b 的末梢 802 个，这一批加了 23 个；这一棵是补了用例的代码、这一批的文档和测试，分支的末梢比它只多提案里的这段记录）。工具的 70 个用例通过（197 秒），冒烟 1a、1b、2a、2b、3 通过；这一批加的测试连跑十遍，验收链里（变异检查之后补的六个用例之前）19 个用例、0 次失败，末梢上 25 个用例、0 次失败。测试本身：`tests/test_engine_exit.py` 守时机（多段、附加效果），`tests/test_engine_turn.py` 的 `EmergencyExitAsARequest` 守请求（流程停下、答复之后才换、副本在请求处接着走相同、回合末、踩钉子：两个座位、先换后换、首发和补位、几处换人相遇、最后一只、打倒了、本来就在一半血以下、进场的不欠换人、`step_turn` 当场答复；变异检查之后补的六个见下），`TheThreadedGame` 多了一局：Golisopod 被打到一半血以下换了九次，线程版对局和 `BattleEnv` 打出来的每个决策点都相同。

变异检查 24 项：在 `4331152` 的副本树上各撤销一个决定（代码和测试同 `7d1f2cc`；文档那一提交后来带着提案里的这段记录重写成了末梢）。每一项跑对局流程、Emergency Exit 的时机、招式、Mold Breaker、竞技场和训练环境六个模块的用例（153 个），再验 `engine/beta`、`engine/scenarios`、`arena/beta`、`ui/messages` 四份记录，四份都是 `0 differ` 时再验 `engine/random` 的 2,000 局。19 项在流程（`engine/turn.py`）：该看记号的五处各不看一处（每一招之后、第二招之后、第一次换人之后、第二次换人之后、回合末的效果之后）；有记号反而不看；每次都重看；记号看过以后还留在身上；最后一只也让它换；两边都要换时 1 号座位先换；招式本来就要把它换下场时再问一次；对方因这一招让了路，U-turn 的使用者照旧换人；自己要换时既问特性又问招式；特性那一行不写，或者写在被招式换下场的那一只上；首发、补位踩着钉子进到一半血以下不换；Pursuit 后面那一处换人不算 U-turn 使用者自己的。4 项在伤害（`main/pokemon.py`：不做记号、场地上不计数、本来就在一半血以下的也换、换上来的带着上一只的记号），1 项在 U-turn 自己那一处换人的归属（`main/utils.py`）。

第一遍 17 项有用例失败（有记号反而不看 16 个用例，不做记号 16 个，不写特性那一行 12 个，场地上不计数 10 个，其余各 1 到 2 个）；7 项用例和记录都没有发现。记录是 `0 differ` 在意料之中：录下来的对局到不了 Emergency Exit。六项是用例没守到，各补了一条用例（`08cc0fb`，`EmergencyExitAsARequest` 从 14 个到 20 个）：回合末的剧毒把它打到一半血以下，这一回合的胜负判定之前就换；后手的一招把它打到一半血以下，第二招结算完就换；后手的一方换人把它换了上来（踩着钉子进到一半血以下），那次换人一完就换；多段攻击的后一段把它打倒了，不换；被招式换下场的那一只，特性那一行不说它；场上没有记号时不去读场上的宝可梦（守住"有记号才看"这条约定）。第七项（Pursuit 追打之后那一处换人算不算 U-turn 使用者自己的）在每一局里都没有可观察的效果，按"在每一局里等价"记下，没有补用例：它只在另一边的座位那时也被记号时才不同，而另一边的记号（生命宝珠的反伤）在招式结算时就落下了，流程在招式后的第一处就先让那一边换，轮到这一处时场上没有别的记号。补了用例之后在末梢 `63e1e7b` 上把这六项重跑（六个模块这时 159 个用例）：每一项恰好一个用例失败，各是它自己的那一条，记录仍是 `0 differ`。两遍的原样输出留在验收目录里。

性能（旧 `1b026c2`，就是阶段 2b 的末梢；新 `63e1e7b`；新旧交替三轮取中位数，一台 load average 117 到 277 的共享主机，多数在 120 到 175，一次一个进程）。这一批动的是流程停下看记号的几处和伤害里的记号。无界面无文本、自带玩家每秒 7,376 → 7,354 回合（−0.3 %）；Smart 每秒采样 110 → 116 次、模拟 1,953 → 2,051 次，每步决策 73 → 69 毫秒；Genius 35 → 35 次、1,244 → 1,241 次，231 → 231 毫秒；线程版对局让等价工具重放 11 个固定场景（571 个决策点、237 回合），三轮各自取中位数 37.8 → 38.4 秒（+1.7 %；三轮旧 34.3 到 42.2 秒，新 36.1 到 41.0 秒）。都在波动之内。AI 层模拟一个回合三轮的中位数 138 → 143 微秒（+3.6 %；新树三轮是 141、143、169，169 的那一轮负载到了 174 以上），为它新旧交替又测了十遍（load average 211 到 219）：旧 141 微秒（各轮 137 到 199），新 142 微秒（139 到 164），+0.7 %。没有要定位的。

没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局；Emergency Exit 的另外几条规则没有动（待修清单第 106 条）。

**阶段 2d 的记录（2026-12-02）。** 旧入口：引擎自己调日志，一共 243 处；战报在拼一条事件的文本时（`BattleLog.translate`）顺手做了对局依赖的两件事：公告了的特性把这只宝可梦的特性标成公开（`Pokemon.ability_revealed`），第一条 `lose`、`surrender` 记下输家。对局依赖它的文本被拼出来：不拼文本的日志得把这两件事重做一遍（训练环境的 `EventLog` 就是这么做的），策略 AI 模拟的对局什么都不记，两件都没有。
新入口：引擎的每一条事件都经 `engine/events.py` 的 `emit` 交给驱动给的日志，两件事由它自己做，日志是什么都一样：公告了的特性在日志听到之前标上；第一条 `lose`、`surrender` 也在日志听到之前把输家写在场地上（`Env.loser`，座位的名字），因为线程版随这一条推给客户端的状态里要写着谁输了。输的那一条是日志取的最后一条：日志自己计数（`loss_taken`，`reset` 清掉），取过之后不再取，战报、训练环境的事件日志和等价工具的取样都是。`BattleLog.loser`、`EventLog.loser` 从对局的场地上读，日志的文本不再改对局里的任何东西；线程版认输的那一条也经这个出口。243 处调用是一对一搬过去的，每一处报的事件和原来一样。和原来不同的只有一处：模拟的对局也有这两个标记了，落在它的副本和它自己的场地上（原来没有），那里没有谁读它们。这一批还没有做的：事件里带的仍是引擎的对象，副本仍要复制日志里的东西（阶段 2e）。
验收（L3，标准先写下再跑，只在 Python 3.12.3 上）。没有声明的差异：这一批不动任何一条规则，白名单为空、记录一行都不该动。第一遍验收链在 `4243f44` 上：全套 843 个通过，冒烟通过，新增的测试模块连跑十遍通过，24 条命令里 23 条 `0 differ`，线程版对局的消息记录（`ui/messages`，9 个样本）9 个都不同：对局结束那一条消息里的状态 `loser` 是空的（录的是输家的名字）。这是这一批引进的缺陷，测试没有守到：战报每拼一行文本就把对局的状态推给客户端，客户端读状态里的 `loser` 知道对局结束了、谁输了；而出口初版在日志听到输的那一条之后才把输家写在场地上，随这一条推出去的状态还没写（窗口客户端会把打完的一局当成被中止的）。修法（`5ade3f1`）：输的那一条在日志听到之前就定下输家，这是引擎原来的次序（战报拼文本时记下输家，然后才推送）；输的那一条仍是日志取的最后一条，只是日志不再问场地、自己计数。补了三个用例：线程版打完一局，随输的那一行推出去的状态写着输家（这一条在修之前的树上失败）；两种日志各取下输的那一条、之后不再取。工具取样的那条用例改成新的规则。顺带记下待修清单第 107 条（`76244e2`）：U-turn 的使用者自己的逃出包带被对方的追打触发时这一回合换两次，规则没有核实到，没有动。
修之后的 `76244e2` 上重跑：`ce71285` 的 16 份基线验 24 条命令，全部退出码 0、`0 differ`；全套测试 846 个通过（397 秒，跳过 1 个；阶段 2c 的末梢 825 个，这一批加了 21 个）；工具的 70 个用例通过（102 秒；工具的取样改成读日志自己的计数，SHA-1 `a0a2789959ff6b27645adfd366c39d438558ed58`），冒烟 1a、1b、2a、2b、3 通过；这一批加的测试模块连跑十遍，21 个用例、0 次失败。测试本身：`tests/test_engine_report.py` 守着出口（公告了的特性在日志听到之前就公开，别的事件不公开；输家在日志听到之前就定下，第二条不再改别人，认输也算；什么都不取的日志照样有这两个标记）、两种日志（输家从场地上读，文本不改对局里的东西，打到结束输家那一条是最后一条，取过输之后不再取、新的一局重新开始取，工具的取样仍取得到它，副本在自己的场地上定输家，线程版的认输）、随输的那一行推给客户端的状态（线程版打完一局，里面写着输家）、模拟的对局（标记落在副本和它的场地上，活的对局上没有）和代码的形状（引擎的文件里没有直接调日志的 `add`，两种日志都不写 `ability_revealed` 和 `loser`）；最早的十八个里十六个在这一批之前的树上失败（出口用一个只转交事件的替身）。
顺带修了一处用例的助手（`a85eb54`）：`ACopyTouchesNothing._mutable` 把自己为每个座位临时建的字典也算进对局的容器里，那个地址一空出来就可能被副本的遍历撞上，于是说副本和对局共用了一个容器（其实没有）；改成一次走一个值，断言不变。
变异检查 28 项：在 `76244e2` 的副本树上各撤销一个决定。每一项跑出口的模块、对局流程、Emergency Exit、招式、Mold Breaker、竞技场、训练环境和服务器八个模块的用例（206 个），工具取样的那两项再加工具自己的 70 个用例；再验 `engine/beta`、`engine/scenarios`、`arena/beta`、`ui/messages` 四份记录，四份都是 `0 differ` 时再验 `engine/random` 的 2,000 局。11 项在出口（`engine/events.py`：公告了的特性不公开；日志听到之后才公开；任何事件都把特性公开；输的那一条不定输家；日志听到之后才定输家，就是第一遍验收链查出的那个缺陷；第二条输家改写第一条；认输不定输家；只转交事件、两个标记都不做；事件带的数值、种类、目标各有一个不说），7 项在战报（`main/log.py`：输家不从场地上读；拼文本时又把特性公开、又记输家；不等输的那一条，场地一有输家就停；输了之后还接着取；从不计数；新的一局不重新开始取），5 项在训练环境的事件日志（`ai/neural/env.py`：输家不从场地上读；不等输的那一条；输了之后还接着取；从不计数；新的一局不重新开始取），3 项在引擎绕过出口（`Utils` 里的输家和线程版的认输直接调日志的 `add`；新一局的场地留着上一局的输家），2 项在工具的取样（日志取过输了还录；日志没说自己取过输就不录）。

28 项都有用例失败：最少的 1 个，最多的 77 个（事件日志的新一局没有计数的属性，用例一调用就出错）；工具那两项各 2 个，其中 `test_the_manifest_tells_what_made_the_games` 在每一份跑了工具用例的副本上都失败（副本不是 git 检出，这一条查的就是检出），和变异无关。记录这边。线程版对局的消息记录有 17 项看得出：8 项不同（特性公开的时刻、输家的名字都在推给客户端的状态里），9 项被直接拒收，说线程版打出来的不是 `BattleEnv` 打的那一局（这一局在该结束时没有结束，或者崩了）。`engine/beta`、`engine/scenarios`、`arena/beta` 里有 18 项不同（状态里的标记，输的那一条之后的记录）。四份记录都是 `0 differ` 的有 6 项：第二条输家改写第一条的那一项在 `engine/random` 的 2,000 局里有 4 局不同；其余 5 项连它也相同——战报拼文本时再做一遍标记的两项（引擎已经先做了，做重了没有可观察的效果），事件日志输了之后还接着取的那一项（录下来的对局没有一局在输了之后还有事件），战报新的一局不重新开始取的那一项（录下来的对局没有一局用同一个日志打第二局），工具的取样把没说自己取过输的日志也关上的那一项（记录里的两种日志都带着这个计数，取样用不到默认值）；这 5 项各由自己的用例守着。原样输出留在验收目录里。

性能（旧 `ee444e7`，就是阶段 2c 的末梢；新 `76244e2`）。新旧交替三轮取中位数，一台 load average 139 到 476 的共享主机，一次一个进程。无界面无文本、自带玩家每秒 7,573 → 7,520 回合（−0.7 %；三轮旧 7,234 到 8,008，新 6,452 到 7,626，新树第三轮跑的时候负载从 243 升到了 476）；Smart 每秒采样 114 → 114 次、模拟 2,009 → 2,019 次，每步决策 70 → 70 毫秒；Genius 30 → 31 次、1,066 → 1,115 次，270 → 257 毫秒；线程版对局让等价工具重放 11 个固定场景（571 个决策点、237 回合），三轮各自取中位数 43.3 → 39.1 秒（新树第三轮的 70 到 82 秒也在那次负载里；前两轮旧 39.9 到 45.0 秒，新 33.5 到 39.1 秒）。AI 层模拟一个回合三轮的中位数 141 → 167 微秒（+18.4 %；新树三轮是 164、142、228，228 的那一轮就在那次负载里），为它新旧交替又测了十遍，负载 268 到 369，同一棵树相邻两遍能差一倍：中位数 184 → 182 微秒（−0.8 %），最快的一遍旧 139、新 154。另在一个进程里量了三种写法把一条事件交给日志各花多少（三种挨着量、各取最好的一遍，跑了三回，同一负载，load average 227 到 249）：引擎自己调 `add` 0.13 到 0.14 微秒，经出口转交 0.15 到 0.18 微秒——这一批多的是每条事件一次函数调用，一回合 8 条事件合 0.2 到 0.4 微秒，而无界面一回合约 130 微秒。结论：这一批没有测得出的代价；模拟一个回合三轮里的 +18.4 % 是第三轮的负载，不是这一批的。

没有验证的：Windows；两个界面的控件记录没有重录（不动界面；线程版推给客户端的状态随输的那一条对上了消息记录，但窗口和网页没有人工打一局看结束时的画面）；没有在窗口、网页和联机里人工打一局。

**阶段 2e 的记录（2026-12-02）。** 旧样子：引擎交给日志的事件里带的是引擎自己的对象，这一条说的是哪只宝可梦、哪个玩家。于是日志里存着对局：事后从日志里读一只宝可梦，读到的是它此刻的样子，不是事件被告知时的样子（引擎会改名：超级进化、假象被打破）；副本要一条一条地复制日志，对局越久复制得越多。
新样子：`engine.events.emit` 把玩家说成 `EventSeat`（坐在哪、叫什么），把宝可梦说成 `EventMon`（座位、队伍里的位置、当时的名字）。存事件的都不再存引擎的对象：战报用记录拼文本（`main/log.py` 不再认识 `Pokemon`），神经网络玩家的记忆读记录和读对象一个样（它本来只读编号和位置，没有改），等价工具把记录冻结成原来冻结对象的形式，已录的基线不用重录。记录从做出来的那一刻起不再变，日志存下一条事件之后也不再碰它（只往列表里添），所以 `TurnFlow.clone` 共用这些事件（已经过去的各回合，放进副本自己的列表里往上添），日志的其余属性照旧复制：副本不再逐条复制事件，走的值的个数不随日志变长（原来存 2 条事件时走 344 个值、存 396 条时走 1,009 个；现在无论存多少都是 341 到 347 个）。外层的列表仍各复制一份（过去的回合一个指针，正在打的回合里一条事件一个指针）：这一份随回合数增长，不随事件数增长，第 73 回合时在副本耗时的波动里量不出来。不可变的是记录的字段，不是日志：战报存的是字典，训练环境的事件日志存的是元组，装它们的列表是可变的，靠“存下之后不再改”的约定（现在没有代码改它）。日志对象自己仍持有对局（`EventLog.game`、`BattleLog.game`），事件里没有：拿着一条事件走不到对局。两个标记（特性公告了、输家）仍做在引擎的对象上。
只有一种日志什么都不存，策略 AI 模拟对局的 `NullLog`：它用 `keeps_events` 说明，引擎把对象原样交给它，它什么都不留。给它做记录是白做：初版每条事件都做，模拟一个回合慢了 3% 到 4%（新旧各测六遍的大数），提交之前改掉了。
验收（L3，标准先写下再跑，只在 Python 3.12.3 上）。没有声明的差异：这一批不动任何一条规则，工具把记录冻结成原来的形式，白名单为空、记录一行都不该动。验收链跑在代码、用例、工具和文档四个提交齐了的树上（分支上是 `bdc59ba`；跑的时候它还叠在阶段 2d 写记录之前的末梢 `76244e2` 上，代码、用例和工具逐字相同；原样输出里写的是叠上去之前的提交号：文档提交是 `21cc3a3`，补了两条用例的末梢是 `b9fdf78`）：`ce71285` 的 16 份基线验 24 条命令，全部退出码 0、`0 differ`；全套测试 863 个通过（589 秒，跳过 1 个；阶段 2d 的末梢 846 个，这一批加了 17 个）；工具的 70 个用例通过（208 秒；工具认记录了，SHA-1 `25a97b6294a0614e77709dcb79a79239584892e7`），冒烟 1a、1b、2a、2b、3 通过；这一批加的测试模块连跑十遍，17 个用例、0 次失败。变异检查之后补了两条用例（`8a41e84`），分支叠到阶段 2d 的末梢 `4419c46` 上，全套测试、这个模块的十遍和 24 条命令在 `8a41e84` 上又跑了一遍：全套 865 个通过（515 秒），十遍 19 个用例、0 次失败，24 条命令全部退出码 0、`0 differ`。分支的末梢只比它多文档：这一份记录，和验收文档里一句过时的话（它还说副本的工作量随日志变长）。测试本身：`tests/test_engine_events.py` 守着：两种日志里没有任何引擎的对象（打到结束的对局，一千多条事件）；记录说的是当时的位置和名字（Mimikyu 的假象被打破后改了名，之前的事件照旧说 Mimikyu）；读事件的读记录和读对象一个样（神经网络玩家的记忆、战报的文本、等价工具的冻结形式）；副本共用日志里的每一条事件、往各自的列表里添、不逐条复制事件；模拟对局的日志拿到对象、不做记录；`main/log.py` 不认识引擎的类，记录只在出口做，`keeps_events` 只在一个模块里赋值。这个模块在这一批之前的树上导入不了（没有 `EventMon`），所以“之前失败”由变异检查代替。
变异检查 20 项：在 `bdc59ba` 的副本树上各撤销一个决定。每一项跑事件、出口、对局流程、Emergency Exit、招式、Mold Breaker、竞技场、训练环境、策略 AI 和服务器十个模块的用例（262 个），工具的那三项再加工具自己的 70 个用例；再验 `engine/beta`、`engine/scenarios`、`arena/beta`、`ui/messages` 四份记录，四份都是 `0 differ` 时再验 `engine/random` 的 2,000 局。9 项在出口（`engine/events.py`）：主角、目标各有一项说成引擎的对象而不是记录；玩家不按座位说；宝可梦不按队伍里的位置说；给什么都不存的日志也做记录；日志没说自己存不存就交给它对象；模拟对局的日志说自己存事件；日志听到之后才定输家（就是阶段 2d 第一遍验收链查出的那个缺陷）；到记录上去找输家。6 项在副本（`engine/turn.py`）：记录复制而不共用；日志一条一条地复制；副本往对局的列表里添；过去的回合复制而不共用；日志的其余属性和对局共用；日志的属性装进一个自己的字典里去复制。2 项在战报（`main/log.py`）：重新认识引擎的类；不认识目标是宝可梦的记录。3 项在工具（不冻结记录；冻结宝可梦的记录时丢掉名字；冻结玩家的记录时丢掉座位）。

17 项有用例失败：最少 1 个，最多 42 个；工具那三项各有 1 个失败是 `test_the_manifest_tells_what_made_the_games`，它在每一份跑了工具用例的副本上都失败（副本不是 git 检出，这一条查的就是检出），和变异无关。3 项用例没有发现。其中两项记录看得出（`engine/beta` 23 局、`engine/scenarios` 5 局、`arena/beta` 27 局、线程版的消息 9 个样本里 4 个不同）：事件的目标说成引擎的对象，战报不认识目标是记录。原因是用例打到结束的那几局里没有一条事件带着目标（挨招、被分担疼痛这类事件少）。补了两条用例（`8a41e84`）：一局里用"分担疼痛"，目标说的是记录（座位、队伍里的位置），战报那一行写着它的座位；九种带着目标拼出来的文本（打掉道具、变身、四种交换、分担疼痛、替身挡住能力下降）各对一条。补了之后在 `8a41e84` 上把这两项重跑（这时十个模块 264 个用例）：目标说成对象的那一项 1 个用例失败，战报不认识目标的那一项 2 个，各是它们自己的。第三项（记录被复制而不共用）在现在的代码里等价，没有补用例：副本把日志里的事件整个共用、不逐个走，副本走的值里没有一条记录；两种记录放在"原样复制"的集合里，是为以后复制别的状态时遇到记录准备的。记录这边：带标记的三份记录（`engine/beta`、`engine/scenarios`、`arena/beta`）有 12 项不同，线程版的消息记录有 9 项不同、3 项被拒收（对局在该结束时没有结束）；其余 8 项——副本的 6 项、给什么都不存的日志做记录、模拟对局的日志说自己存事件——四份记录连同 `engine/random` 都是 `0 differ`（副本和模拟对局的事在录下来的对局里看不出来）。两遍的原样输出留在验收目录里。

性能（旧 `76244e2`，阶段 2d 写记录之前的末梢；新树是这一批的代码，和末梢 `8a41e84` 的相同；一台负载很不安稳的共享主机，一次一个进程）。新旧交替三轮取中位数，负载 139 到 170：无界面无文本、自带玩家每秒 7,160 → 6,755 回合（−5.7 %；三轮旧 5,685 到 7,743，新 3,387 到 7,403，新树有一遍停顿了：同一轮里三遍是 3,387、3,327、4,733，下一轮是 6,198 到 6,769；各遍里最快的是 7,812 → 7,498，−4.0 %）；Smart 每秒采样 120 → 98 次、模拟 2,116 → 1,739 次，每步决策 67 → 81 毫秒；Genius 35 → 30 次、1,269 → 1,071 次，226 → 268 毫秒；线程版对局让等价工具重放 11 个固定场景，36.6 → 41.2 秒一轮（旧 31.8 到 40.4，新 38.5 到 45.3）；AI 层模拟一个回合 144 → 154 微秒（新树三轮是 196、154、143）。中位数被停顿拖着走，所以又量了三遍。无界面和模拟一个回合新旧交替十遍（负载 182 到 258；同一棵树相邻两遍能差一倍，每轮又都是旧树先跑）：中位数无界面 −15 %、模拟一个回合 −7.6 %，符号都不可信；最快的一遍无界面 7,880 → 7,098 回合（−9.9 %），模拟一个回合 140 → 140 微秒。线程版对局、Smart、Genius 新旧交替四遍（负载 167 到 245）：线程版旧 31.4 到 40.4 秒、新 35.9 到 42.3 秒，两边自己各遍之间就差 9 到 10 秒；Smart 每步决策旧 0.064 到 0.087 秒、新 0.064 到 0.108 秒，最快的一遍都是 0.064，每秒模拟最快的一遍 2,210 → 2,230 次；Genius 旧 0.221 到 0.287 秒、新 0.222 到 0.262 秒，最快的一遍 0.221 → 0.222。把代价定下来的是最后这一遍：三棵树轮流跑、每轮换一个起头（旧树总是先跑会偏），各二十遍，负载 113 到 196。三棵树是旧的 `76244e2`、新的 `8a41e84`，和 `8a41e84` 只把训练环境日志的 `keeps_events` 改成假的第三棵（出口照旧把对象交给日志、不做记录；这条路上别的改动都不经过）。每秒回合数三轮取中位数，再看各遍里最快的一遍：旧树 7,750、8,113；关掉记录的新树 7,672、8,039，比旧树慢 1.0 %、0.9 %，在波动里；新树 7,306、7,541，比旧树慢 5.7 %、7.1 %，比关掉记录的自己慢 4.8 %、6.2 %。另在一个进程里量了一条事件交给日志各花多少（三种挨着量、各取最好的一遍，跑了三回，同一负载，load average 227 到 249）：引擎自己调 `add` 0.13 到 0.14 微秒，阶段 2d 的出口 0.15 到 0.18 微秒，带记录的出口 0.77 到 0.78 微秒——多的是给事件说的宝可梦做两个记录（座位的和它自己的，`spoken_of` 一次 0.43 到 0.68 微秒）；打完的六局里一回合 8.1 条事件。结论：这一批的代价在无界面这条路上，约 5%，全部是记录的价钱；模拟对局那条路没有代价（模拟对局的日志拿到的是对象；最快的一遍 140 → 140 微秒），两种策略 AI 的决策也没有（最快的一遍 Smart 64 → 64 毫秒，Genius 221 → 222 毫秒）；线程版对局两边各遍之间的差比新旧之差大，看不出代价。代价定位了，这一批没有压下去：Python 里给每条事件说的每只宝可梦做两个元组就是这个数。压掉一半是做得到的（宝可梦的记录做成一个带座位的扁平记录，余下约 2.5%），没有做。（后来没有用扁平记录：用的是记录按值复用，给回的更多，见下面一段。）

没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

**评审之后的改动（2026-12-02 晚）：记录按值复用，几句话改准。** 评审（`docs/plans/ROUND_MERGE_REVIEW_20261202.md`）对这一批有两点：无界面这条路上约 6% 的代价还在正式的分支里；有几句话说过头了——不可变的是记录的字段，不是日志（战报存的是字典、训练环境的事件日志存的是元组，装它们的列表是可变的，靠"存下之后不再改"的约定）；副本仍要把外层的列表各复制一份（每个过去的回合一个指针）；日志对象自己还持有对局（`EventLog.game`、`BattleLog.game`），事件里没有。
改法（`93289ac`、`5fc9948`）：记录不可变，所以同值的事件可以共用一份。`spoken_of` 把记录按值存进模块里的两张有界的表：座位按（座位号、名字），宝可梦按（座位号、玩家的名字、队伍里的位置、名字）。表里只有值，没有引擎的对象；各局共用（服务器在多个线程里同时打几局）；每张满了（4096 条）清空。改了名的宝可梦是另一份记录，和原来一样：名字在键里。类型和接口不变。`tests/test_engine_events.py` 多了 `ARecordOnceAValue` 七个用例：说同一只宝可梦的事件共用一份记录；改名之后是另一份，新一局的 Mimikyu 还是原来那份；两个副本各自改名，各说各的；两局之间共用，六只同名的宝可梦是六份，两个同名的玩家是两份；表满了清空；表里没有引擎的对象；六个线程同时打六局，日志和一局一局打出来的相同。说过头的句子改准了：`engine/events.py` 的模块说明、`engine/turn.py` 里副本的说明和两处注释、`main/log.py` 和 `ai/neural/env.py` 里各一句、`CLAUDE.md`、验收文档 5.5，和这份记录里的三句。
验收（L3，只在 Python 3.12.3 上，白名单为空）在 `5fc9948` 上：工具的 70 个用例通过（113 秒；工具没有改，SHA-1 仍是 `25a97b62…`）；全套测试 872 个通过（408 秒，跳过 1 个；`2e8fd52` 是 865 个）；冒烟 1a、1b、2a、2b、3 通过；`tests/test_engine_events.py` 连跑十遍，26 个用例、0 次失败；`ce71285` 的 16 份基线验 24 条命令，全部退出码 0、`0 differ`。变异检查 29 项，在 `5fc9948` 的副本树上：阶段 2e 原来的 20 项在这一棵树上重做（其中两项改的代码被这一轮重写了），另加记录复用的 9 项——不做复用；键里去掉宝可梦的名字、位置、座位；去掉玩家键里的座位；记录里不写座位；表从不清空；晚一条才清空；表里存引擎的对象。28 项有用例失败，最少的 1 个，最多的 46 个。记录复用的 9 项各由为它写的用例发现：5 项记录也看得出（`engine/beta` 37 到 56 局不同），4 项（不做复用、去掉玩家键里的座位、两种清空）记录是 `0 differ`——事件的值相同，只有身份不同。没有被发现的还是那 1 项（记录复制而不共用，在现在的代码里等价）。
性能（三棵树导出、轮流跑、每轮换一个起头，各二十遍，负载 88 到 102，这一次很稳）。三棵树是旧的 `76244e2`、`2e8fd52`（这一批按原来的样子）和 `5fc9948`（记录按值复用）。无界面无文本、自带玩家每秒回合数，取各遍的中位数和各遍里最快的一遍：旧树 7,868、8,035；`2e8fd52` 7,398、7,590，慢 6.0%、5.5%；`5fc9948` 7,688、7,844，比旧树慢 2.3%、2.4%，比 `2e8fd52` 快 3.9%、3.3%。余下的 2% 多里约 1% 是出口本身（上一段量过：关掉记录的新树比旧树慢 1.0%），其余是查表。一条记录在引擎自己的对象上另量了一次（同一个进程、同一段负载，三轮各七遍取最好）：交给日志的是对象 0.092 微秒，两个元组多 0.524，整份记录按值复用多 0.095（少 82%），只复用座位的记录多 0.270，扁平的一个元组多 0.201。模拟一个回合、线程版对局、Smart 和 Genius，`2e8fd52` 对 `5fc9948` 新旧交替四遍（负载 90 到 108）：模拟一个回合各遍的中位数旧 140 到 144、新 139 到 154 微秒；线程版对局旧 29.7 到 31.1 秒、新 30.4 到 32.7 秒；Smart 每步决策各遍 0.063 到 0.069 秒，两边的最快一遍都是 0.063，每秒模拟最快的一遍 2,251 → 2,255 次；Genius 各遍 0.214 到 0.246 秒，最快的一遍 0.220 → 0.214。都在波动里：这几条路不做记录（模拟对局的日志什么都不存），线程版的耗时在等待上。结论：这一批在无界面这条路上的代价从约 6% 降到 2% 到 3%，在评审给的争取目标之内。`TurnFlow.clone()` 现在只有测试在用（策略 AI 用的是模拟层自己的轻量复制），副本不再逐条复制事件不是现在策略 AI 的决策加速。

**阶段 2f 的记录（2026-12-03）。** 旧样子：`TurnFlow.clone()` 逐值地走整局（`_copy_data`），走 344 个值，每个约 1 微秒：静止时约 300 微秒，回合里停下来时约 310 到 330。走的大头是十二只宝可梦各十五个自己的容器（`vstatus` 一个就有五十九个键），里面只有数和名字，却一个个地走；阶段 2e 之后不随日志变长，也不随任何东西变短。

新样子：`engine/turn.py` 里写出状态的形状，副本照形状做。一只宝可梦（`MON_*`）、一个座位（`SEAT_*`）、场地（`OF_THE_FIELD`）和流程（`OF_A_FLOW`）各持有的是什么，逐个属性说清是哪一种：值，照抄；自己独有的容器，调它自己的 `copy()`，不遍历里面的值；可能被两只宝可梦共用、只该复制一次的容器（Transform 交出的属性和招式连同 PP，Baton Pass 交出的能力等级），经 memo 复制一次；数据表的（图鉴的条目和属性表），和对局共用，招式表的字典也在其中；对局自己的对象（一只宝可梦的座位、日志、场地；一个座位的日志、场地、对局），副本自己的顶上；形状之外的名字，照旧交给遍历复制。宝可梦、场地、座位、流程各有一段（`_mon_copy`、`_field_state`、`_seat_copy`、`_flow_copy`）；回合里停着的地方（`_turn`、`_switch` 和挂在下面的帧）由 `_copy_place` 一个槽一个槽地复制，帧里说到的宝可梦、场地、座位、招式在 memo 里遇到各自的副本。偶尔才多出来的东西留给遍历：变身留下的 `base_info`，`future` 里的条目，不是自己招式的 `next_move`（Z 招式、挣扎），困住它的那只（`trap_user`）。形状的登记是副本做起来的时候才做的，静止的对局没有帧要复制，登记就省掉。

几处是照着遍历定下的，不是另选的：

- 副本和遍历做出来的逐一相同：每一处的值，副本里哪些是同一个对象，哪些和对局共用。`tests/test_engine_turn.py` 留着旧的遍历（`walking_clone`），从同一局、在每一类停下的地方各做两种副本来比（`ACopyByTheShapeOfTheState`）：十二局不同机制的战斗的 617 个停下的地方（回合里 80 个，变身过的 79 个，带着预见的 77 个，Z 招式的字典在帧里的 1 个，超级进化过的使用者 2 个）；两局之间、带上等价工具取样的时候；竞技场打的一局；要挣扎的宝可梦；变身和 Baton Pass（引擎把 Baton Pass 的名字拼错了，待修清单第 41 条，是手工摆出来的）；陷阱和预见（没有招式表的招式会困住谁，是照引擎的调法调的；预见的条目以宝可梦本身为键，待修清单第 24 条）；形状之外的属性。
- `issuperset` 的检查留着：引擎给某个部分加了形状里没有的名字，遍历照样复制它，测试失败来说。
- 元组照 `copy.deepcopy` 的做法：里面的东西一个都没动，就还是原来那个元组。
- 座位这一段没有动（阶段 2e 的样子）。

守着形状的是 `TheShapeOfTheState` 的两个用例：`Pokemon`、`Env`、`TurnFlow` 的方法赋给 `self` 的属性（一次赋几个的逐个算）正好是形状里的名字，一个不多、一个不少；`X.<名> = Y.<名>`、`X.<名> = Y[<名>]` 这种把容器从一只交给另一只的写法（引擎的文件里找），交出去的名字正好是只复制一次的那些。差分还在每个停下的地方查两件事：照形状整份复制的容器里只有值（招式的列表里可以有招式表的字典），否则那会是副本和对局共用的一样东西；一只宝可梦只走十个值上下。差分里"和对局共用什么"的比较起初是空的：它把对象的地址映射到一组地址上，比来比去是同一份。变异检查的第一项只有旧用例看得出，才发现这一点；改成从对局自己的对象出发去数，并要求至少共用四个（图鉴的条目、招式的字典），之后第一项七个新用例都看得出。

验收（L3，标准先写下再跑，只在 Python 3.12.3 上，白名单为空）。验收链在 `9f26314` 上（分支 `refactor/copy-by-shape`，四个提交：查标记的那条用例改看代码、副本、用例、文档）：`ce71285` 的 16 份基线验 24 条命令，全部退出码 0、`0 differ`（引擎的随机 2,000 局、Alpha 2,000 局、Beta 200 局、场景 15 局，竞技场的同样四种，Smart 20 局、Genius 和六种性格各 4 到 10 局、Smart 对 Genius 6 局，线程版的消息 9 个样本，八份 AI 记录的重放）；全套测试 882 个通过（361 秒，跳过 1 个；阶段 2e 的末梢 `5fc9948` 是 872 个，这一批加了 10 个）；工具的 70 个用例通过（102 秒；工具没有改，SHA-1 仍是 `25a97b62…`），冒烟 1a、1b、2a、2b、3 通过；`tests/test_engine_turn.py` 连跑十遍，81 个用例、0 次失败。记录一行都不该动，也没有动：这一批不改任何一条规则、不改任何一条事件。

变异检查 28 项，在 `9f26314` 的副本树上各撤销一个决定。一只宝可梦 13 项：`vstatus` 和对局共用而不复制；Transform 交出去的复制两次、和对局共用；对局自己的三个链接还是对局的；困住它的那只、预见的东西、`next_move`、`base_info` 四样偶尔才有的各不走去；数据表的定义不放进 memo；形状之外的属性丢掉；图鉴的条目和属性表被复制而不共用；引擎给宝可梦加了形状里没有的属性；把容器从一只交给另一只而没有只复制一次。一个座位 2 项（`alive` 被共用；队伍被共用），场地 3 项（槽位的条件、场地条件是对局的；形状之外的属性丢掉），流程 6 项（挂着的请求是对局的对象；`_to_switch` 留着对局的座位；等着的换人、回合的列表、帧不复制；形状之外的属性丢掉），另有发生器是对局的、不是函数的出口照留、日志的列表是对局的，和标记那一项（`ability_revealed` 在唯一的地方和出口之外被改）。每一项跑这一批的两个类和副本原有的三个类、查标记的那一条（26 个用例）。28 项都有用例失败：最少的 1 个，最多的 19 个。这一批的 10 个用例看得出 27 项，其中 12 项只有它们看得出（交出去的复制两次，四样偶尔才有的各不走去，定义不进 memo，`_to_switch`，不是函数的出口，图鉴的条目被复制，多出的属性，交给另一只而没有只复制一次）；查标记的那一项只有旧用例看得出（形状表自己不守标记，守它的是 `WrittenOnce`）。

性能（旧 `6ae5377`，就是 #40 合入之后的 `master`；新 `9f26314`；两棵树导出、新旧交替，一台 load average 28 到 88 的共享主机，一次一个进程）。一份副本的价钱，七轮各取中位数和最快的一遍（微秒）：首发前 321 / 299 → 81 / 75，第 2 回合 315 / 288 → 78 / 74，第 40 回合 310 / 284 → 78 / 74，第 73 回合 308 / 288 → 78 / 75；回合里停下来（U-turn，对方还没出手）347 / 320 → 100 / 93，Emergency Exit 的请求处 321 / 302 → 93 / 88。静止时快了约 4 倍，回合里约 3.5 倍；副本走的值从 344 个降到 4 个。其余各条路都在波动里：无界面无文本、自带玩家十轮，各轮中位数旧 7,786 到 8,032、新 7,763 到 7,986 回合每秒，十轮的中位数 7,956 → 7,936（−0.3 %）；AI 层模拟一个回合三轮 138 → 140 微秒；线程版对局让工具重放三轮 28.1 到 28.4 → 28.0 到 28.3 秒一轮；Smart 每步决策两边都是 0.062 到 0.063 秒，Genius 0.215 到 0.219 → 0.213 到 0.218 秒。这几条路不走副本（策略 AI 用模拟层自己的轻量复制，一次 50 到 60 微秒，不动它），所以也不该变。

没有到的：一个量级。余下约 75 微秒里，十二只宝可梦各约 47 微秒，其中形状的四个判断约 7 微秒，其余是十五个容器各调一次 `copy()`；发生器的复制 14 到 17 微秒；余下的约 12 微秒。把引擎从不写的那些容器当定义共用，只到 57 微秒上下，而且改变了"什么是一个对象"；所以再快一个量级不靠复制得更好，要改状态的表示（一只宝可梦不再靠十五个自己的容器各持一份），连同便宜些的发生器，到阶段 3 设计模拟层怎么换时再定。现在没有产品代码调用 `TurnFlow.clone()`（只有测试在用）。

顺带改了一处用例的查法（`207ce31`）：`test_the_logs_make_no_mark` 原来在代码里找 `ability_revealed` 这个词，形状表把每个属性都写成字符串，这个词就在表里；改成在语法树里找这个属性的访问。断言不变。

没有验证的：Windows；没有在窗口、网页和联机里人工打一局（这一批不动界面，也不动对局的过程）。

**阶段 2g 的记录（2026-12-03）。** 旧样子：一只宝可梦挂着整局对局。`Pokemon` 上有 `self.player`（它的座位）、`self.log`、`self.env`，伤害、治疗、异常状态、能力等级、道具、形态、上下场、回合末这 25 条规则是它的方法，经这三样去拿对局。副本要先把对局自己的对象换成副本的（形状里的 `MON_BATTLE`，`_mon_copy` 里换链接的那一段），策略 AI 的模拟层给自己造的宝可梦也这样挂（`_LINK_ATTRS`），等价工具经链接读它的座位。规则能顺着一只宝可梦走到整局对局，阶段 3 的 `Battle` 外观和阶段 5 的钩子都要这一步先做掉。

新样子：一只宝可梦只知道 `pid` 和 `pkm_id`（`setup(pkm_id, pid)`），不持有对局里的任何东西。那 25 个方法成了 `engine/mon.py` 的函数（1,013 行），开头统一是 `(log, pkm, env, players)`：日志、这只宝可梦、场地、按座位号排的两个座位；它的座位是 `players[pkm.pid]`。`main/pokemon.py` 从 1,338 行到 378 行，留着构造函数和它自己算得出来的几件事（`calc_stat`、`prep`、扣 PP、`add_cond`、`set_lock`、`reset_stat_lv`、`can_lose_item`）。对象图是一棵树：座位持有宝可梦，场地和日志各自独立。

几处是这一批定下来的：

- 座位按座位号排，不按回答的先后。流程留着回答的先后（它据此定谁是先手），交给规则的永远是 `self.players`。`Utils` 的 `use_move`、`resolve_move`、`move_hits`、`effect_move`、`move_after_hit`、`switch` 原来带着对局，只是转交给下一层，没有一条读它，现在那个位置上是座位；`check_useful` 和 `calc_dmg` 要告诉日志一只宝可梦，也多了座位。一招停在半途时那一摞帧里的 `MoveFrame` 也带着座位。第一版把回答的先后交给了规则，验收之前一条已有的用例当场查出来：座位 1 先回答时，事件说错了座位。
- 告诉日志一只宝可梦要带座位。出口（`engine/events.py`）按座位号查它的座位，名字是被告知时那个座位的名字，不是宝可梦自己存着的；没有带座位的就拒绝，日志什么都拿不到（什么都不存的日志照旧拿到对象）。源代码的守卫跟着改：凡是告诉一只宝可梦的 `emit` 都带着 `players`，座位写出了新的写法这条就失败，直到把它加进去。
- 副本不再换链接。形状里的 `MON_BATTLE` 删了，`pid` 是它的一个值。对局里持有两次的那个元组（流程里的座位，和帧里的座位）在副本里是一个，和逐值遍历做出的一样。
- 模拟层不给宝可梦挂对象。`spawn` 和 `clone_team` 按号码说座位，原来向一只宝可梦问座位的改成把座位交给它（`by_pid`），`_LINK_ATTRS` 删了。
- 等价工具按宝可梦自己说的记它（`pid`、`pkm_id`、当时的名字），原来经链接读座位。所以工具的 SHA-1 变了：`25a97b62…` → `fcc52cfa…`。

守着的用例多了 7 个（全套 882 → 889；变异检查之后又补了一条，见下）。`tests/test_engine_turn.py` 的 `APokemonHoldsNoBattle` 三条：`Pokemon` 不给自己座位、日志、场地或对局，也不经自己读它们（它坐在哪是两个数，`setup` 拿到的）；`engine/mon.py` 的每个函数都以那四个开头，对局只经这些名字到达，里面没有一处把谁读成属性；一个座位只能经 `players[pid]` 或者作为驱动自己持有的对象到达，引擎的文件里既不读也不写一只宝可梦的 `player`。`tests/test_engine_report.py` 四条：出口按给它的座位说一只宝可梦，名字是座位的；不带座位就不说，日志拿不到什么；带着存事件的日志，模拟对局打到结束说的只有记录；凡是告诉一只宝可梦的 `emit` 都带着座位。这两个测试模块在这一批之前的树上导入不了（没有 `engine.mon`），所以“之前失败”由变异检查代替。

验收（L3，标准先写下再跑，只在 Python 3.12.3 上，白名单为空）。没有声明的差异：这一批不动任何一条规则、不改任何一条事件，记录一行都不该动。验收链在 `bc903b2` 上（代码那一个提交，当时叠在阶段 2f 写记录的末梢 `067da87` 上）：`ce71285` 的 16 份基线验 24 条命令，全部退出码 0、`0 differ`；全套测试 889 个通过（336 秒，跳过 1 个）；工具的 70 个用例通过（99 秒；工具改了一处，SHA-1 `fcc52cfacc225e3092f32bb68ad8dc811c54613d`），冒烟 1a、1b、2a、2b、3 通过；`tests.test_engine_turn` 和 `tests.test_engine_report`（109 个用例）连跑十遍，0 次失败。之后分支放到了阶段 2f 在 `master` 上的末梢 `2a7e488` 上：提交的补丁不变（`bc903b2` 就是 `433f22a`，名字的对照在验收目录的 `SHAS.txt`），树只多了 #41 带进来的东西（文档、`.python-version`、`requirements.txt` 的一行注释）和提案里阶段 2f 的记录，没有可执行的文件不同，没有另跑。分支在这之后又多了三个提交：文档（`fbf0243`）、变异检查之后补的那条用例（`d121fce`，它所在的模块 `tests.test_smart_ai` 40 个用例通过）和这份记录；可执行的文件只多这一条用例，记录不会动。

变异检查 19 项，在 `433f22a` 的副本树上各撤销一个决定。每一项跑十二个引擎模块的用例（231 个；新的是这一批的 7 个，旧的是原来就有的），再验 `engine/scenarios`、`engine/beta`、`ai/smart-vs-genius`（连重演）和 `ui/messages` 四份记录；模拟层的那两项（第 18、19 项）只跑策略 AI 的用例，它们的记录是之后补验的（四份，加八份 AI 记录和重演）。每一次跑用例都有 480 秒的时限。第一遍的脚本没有时限：第 6 项之下一局永远打不完，整个运行停了六个钟头才发现；第二遍从头重跑，下面的数都是它的。

19 项里 15 项有测试失败或跑不完：12 项有用例失败，2 项（第 6、14 项）之下一局打不完、测试到时限才停（第 6 项是六个线程各打一局的那个用例等不到结束，停之前已有 28 个旧用例失败；第 14 项是线程版对局和训练环境打同一局的那条用例，之前 3 个），第 18 项由后加的一个用例守着（见下）。其余 4 项测试和记录都没有发现，逐项看过：

- 第 2、3 项（换人的那一条按回答的先后取座位）在每一局里等价：`pkms` 这一对本来就是按座位号排的（`[players[0].get_pivot(), players[1].get_pivot()]`），`pkms[first].pid` 就是 `first`。
- 第 8 项（复制停下的地方时，里面挪动过的元组不记进 memo）在这些对局里没有可观察的效果：探针数过，617 份副本里走到这一支的元组只有一摞帧（`(AbilityBack, MoveFrame)` 68 次，`(SwitchTail, AbilityBack, MoveFrame)` 1 次），每份副本各遇到一次；同一个元组被引到两次才有分别，现在的结构里没有这样的地方。
- 第 19 项（给座位克隆的队伍留着原来的座位）在每一局里等价：`clone_team` 只有一个调用者，传的就是这只队伍自己的座位。

这一批的 7 个用例看得出 4 项（第 11、12、13、17 项：出口按座位说一只宝可梦、倒下时不带座位、把座位放回宝可梦身上、场地条件按另一个座位说），第 17 项只有它们看得出；其余有用例失败的 10 项都是原来的用例看出的（流程和副本的用例，阶段 2a 到 2f 留下的）。记录这边：用例失败的 12 项里 6 项记录也动了（第 4、5、11、12、16、17 项），跑不完的两项记录全动；有用的用例失败而记录不动的 6 项（第 1、7、9、10、13、15 项）录下来的对局到不了那些地方。第 18 项（模拟对局把座位原样交给规则，不按座位号排）策略 AI 的 39 个用例一个都没发现，记录看得出：`ai/smart-vs-genius` 6 局里 5 局、`ai/smart` 20 局里 8 局、`ai/genius` 10 局里 8 局、五种性格 24 局里 21 局的决策不同，引擎和线程版的记录不动。这是用例没守到，补了一条（`d121fce`，`tests/test_smart_ai.py` 的 `TheSeatsOfASimulation`：AI 坐在 0 号和 1 号座位各问一次，交给规则的座位按座位号排，每只宝可梦都能凭它的两个号码找到）；变异之下这一条失败（`[1, 0] != [0, 1]`），补了之后没有重跑整套变异，只重跑了这一项下的这一条。两遍的原样输出留在验收目录里。

性能（旧 `2a7e488`，就是阶段 2f 在 `master` 上的末梢；新 `433f22a`；两棵树导出、新旧交替，一台 load average 9 到 65 的共享主机，一次一个进程）。一份副本便宜了约 5%（不再换链接）：首发前 76 / 70 → 73 / 65 微秒，第 2 回合 73 / 69 → 69 / 64，第 40 回合 74 / 69 → 70 / 66，第 73 回合 73 / 70 → 70 / 66，回合里停下来（U-turn，对方还没出手）95 / 88 → 90 / 84，Emergency Exit 的请求处 88 / 82 → 83 / 78（各遍的中位数 / 最好的一遍）。无界面无文本、自带玩家十轮：各轮的中位数旧 7,813 到 7,994、新 7,729 到 7,940 回合每秒，十轮的中位数 7,949 → 7,847（−1.3 %）。这是这一批的代价，小，但在：新树的十轮里有八轮落在旧树最低的一轮（7,813，第一轮）之上、其余九轮（7,890 以上）之下。定位过（两棵树各 150 局的剖析）：出口每条记录多查一次座位，它自己的时间 0.083 → 0.096 秒；其余在剖析器看得出的范围里，剖析器之下整局两棵树一样（各 3.22 秒）。记下，接受。其余各条路：AI 层模拟一个回合三轮 141 / 144 / 138 → 139 / 140 / 138 微秒，线程版对局让工具重放三轮 27.83 到 28.19 → 27.70 到 27.89 秒一轮，都没有变。两种策略 AI 的每步决策三轮都快了：Smart 0.062 到 0.063 → 0.057 到 0.058 秒（−6.5 %、−8 %、−8 %），Genius 0.215 / 0.214 / 0.212 → 0.197 / 0.194 / 0.197 秒（−8 %、−9 %、−7 %），方向一致；原因没有定位（模拟层的改动很小），不当作这一批的收益。改动的文件里 lint 的发现从 220 处到 166 处（`engine/mon.py` 按名字导入），没有新增。

顺带记下待修清单第 108 条（紧张感 Unnerve 之下，树果隔一次才算在手里；对方没有 Unnerve 之后还在交替），是写下一批的对照用例时读代码看到、用探针跑出来的，没有动。写这份记录时查出文档提交的一处漏改：待修清单里说 `main/pokemon.py` 的某个方法的十六处位置，方法已经是 `engine/mon.py` 的函数，而文件开头写着"位置按现在的写"；十六处在这里改过来。

没有验证的：Windows；两个界面的控件记录没有重录（这一批不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

**阶段 2h 的记录（2026-12-03）。** 旧样子：问和做写在一起。四条规则各是一个函数：`Pokemon.calc_stat`（118 行）、`Utils.calc_dmg`（402 行）、`Utils.check_useful`（190 行）、`Utils.check_prior`（32 行）。要知道“这一招现在打得出多少、打不打得中”，只能把规则走一遍，而规则走一遍就告诉日志、抽随机数、用掉道具。想多问几句就得另抄一份问的那一半：策略 AI 的估值（`ai/smart_ai/evaluate.py`）另有一套静态估计，要伤害数字时在副本上调 `calc_dmg`、固定伤害的浮动；阶段 5 把规则写成钩子时，问和做混在一起，没法只换问的那一半。

新样子：问的在 `engine/queries.py`（765 行），都是纯函数，只导入 `lib` 的表和助手，不改状态、不抽随机数、不告诉日志。能力值（`ability_in_force`、`item_in_force`、`stat_values`、`weight_of`、`stats`）；一招会做什么（`fixed_damage`、`power`、`crit_chance`、`attack_defense`、`damage`，答一个 `Damage`：固定伤害，或者威力、攻防、不含倍数的式子、各项倍数、击中要害的几率和倍数、这一击会用掉的道具 `spends`；`roll` 给一击的数）；能不能打到（`always_hits`、`turned_away`，答一个 `TurnedAway`：原因、对方的特性、先说还是后说、它因此做什么；`accuracy`）；谁先出手（`quicker_of`、`priority`、`order_of`）。做的留在规则里：`Pokemon.calc_stat` 问它并记住答案（13 行，说明以外是 4 行）；`Utils.calc_dmg`（27 行）告诉日志这一击效果绝佳还是没有效果、抽击中要害和伤害的浮动（Shell Armor、Battle Armor 之下不要害）、用掉 `spends` 里点到的东西；`Utils.check_useful`（67 行）留着蓄力、离场和守住，按 `TurnedAway` 说的做对方特性该做的事（`_turned_away`），掷命中；`Utils.check_prior`（15 行）同速时抛硬币、把每一招告诉出口、问先后。四条规则的开头没有变，调用方没有变，工具没有变。

几处是这一批定下来的：

- 问的是此刻的对局，不另存一份状态：规则向一只宝可梦问它的特性和道具，拿到的是它上一次 `calc_stat` 留在身上的（`current_ability`、`item`），`item_in_force` 判断手里是不是树果时照旧读上一次留下的 `item`（待修清单第 108 条的样子没有变）。
- 一击会用掉的东西只说不用：宝石和减免树果在 `Damage.spends` 里点名，规则拿到答案才 `use_item`；查询里把局部的道具置空，只是为了让后面的倍数照旧看不到它，宝可梦身上的没有动。让策略 AI 改问它（估值时不在副本上用掉道具）是另一个 PR：决策会变，要单独比决策。
- 同速时的硬币照旧每一次都抛。旧的 `check_prior` 只要两边速度相等就抽一次 `randint`，不管最后是不是硬币决定先后。查询在没有硬币时回答 None（“硬币说了算”），规则抽了交给它。第一版的查询在没有硬币时自己拿主意，两份副本的发生器就错开了，对照当场查出来。
- 免疫的原因带着对方特性因此做的事，做留在规则里：让招式转向的特性（Water Absorb、Dry Skin 这些）是治疗四分之一、还是升一级、还是点上 Flash Fire，先做还是先说（Dry Skin 先治疗后公告），写在两张表里（`TURNED_AWAY_BY`、`WHAT_IT_DOES`），`Utils._turned_away` 照着做。
- 待修清单第 40 条照旧：必定命中（No Guard、锁定）时规则还是 `return True`，也就是 `Miss`。查询说的是“打不中不了”，规则返回什么没有改；修第 40 条或者阶段 5 写钩子的时候再动。对照的例子里专门写着这一条。
- 搬的时候抄错过两处，都是对照当场查出来的：Sand Rush、Sand Veil 比较天气的地方抄成了 `Weather.Sandstorm`（整数 2），规则比的是字符串 `'Sandstorm'`；同速时的硬币（见上）。

守着的是 `tests/test_engine_queries.py`（22 个用例；其中一条是变异检查之后补的，见下）：

- 新旧对照（`TheWayItWasAndTheWayItIs`）：四条规则原来的写法留在文件末尾（748 行），是从 `433f22a` 按脚本原样取出的，不手抄。同一局做两份副本，一份走旧写法、一份走新写法：各种机制的对局每三个停下的地方取一个（两百多个，其中有变身过的和场上开着 Mold Breaker 的），招式表里的每一招（四种场地），两百多个手写的场面（规则读到的每种特性、道具、异常、等级和场地；其中按规则字面上摆出来的有两个：Sand Force 那一支比的是整数，Reckless 读的旗子没有招式带）。每问一次比答案、比报错、比打印了什么，最后比引擎留着的一切。手写的场面之外还有一道覆盖的检查：查询里只有规则说得上才运行的那一行都在某个场面里运行过（`sys.monitoring` 只盯着那几个函数，几乎不花时间；`sys.settrace` 让同一个用例慢了五倍）——新加一个分支、没有为它写场面就失败。
- 问了什么都不变（`AskingChangesNothing`）：问之前和问之后，引擎留着的东西和发生器的位置相同，什么都没有打印。
- 查询说什么（`WhatTheQueriesSay`）：宝石和树果点了名、没有用掉；不带座位就不能告诉日志一只宝可梦；No Guard 打不中不了、却照旧 miss（第 40 条）；同速时没有硬币回答 None、给了硬币才有答案。
- 查询碰不到任何东西（`TheQueriesCannotTouchAnything`）：在源代码上查——`engine/queries.py` 只导入 `math`、`lib.const`、`lib.functions`；没有 `emit`、`print`、随机数、出口；对传进来的东西不写属性和下标（自己的局部变量除外）；调用的只有自己的函数和 `lib` 的五个助手；规则文件里不再按名字比较查询读的那些特性和道具（52 个名字）；四条规则都问 `queries.`。
- 两条读源代码的旧守卫跟着改：Mold Breaker 看穿的特性名单是 `queries.MOLD_BREAKER_SEES_THROUGH`；出口的门数从 243 处到 233 处（`check_useful` 原来在十五处告诉一只宝可梦、现在四处，`_turned_away` 两处，宝石和树果合成一个循环）。

这个测试模块在这一批之前的树上导入不了（没有 `engine.queries`），所以“之前失败”由变异检查代替。

验收（L3，标准先写下再跑，白名单是空的）：链在 `5eba94c` 上跑（2026-12-03 09:57 到 10:27，机器负载 55 到 57）：工具的 70 个用例通过（100.2 秒；工具没有改，SHA-1 同 2g，`fcc52cfa…`）；全套测试 911 个通过、跳过 1 个（352.6 秒；2g 的分支上 890 个，新加的是 `tests/test_engine_queries.py` 的 21 个）；冒烟 1a、1b、2a、2b、3 通过；`tests.test_engine_queries`、`tests.test_engine_turn`、`tests.test_engine_report` 三个模块（130 个用例）连跑十遍，0 次失败；`ce71285` 的 16 份基线 24 条命令全部 `0 differ`（引擎和竞技场的各份、AI 的 60 局、线程版的 9 个样本 10 局；AI 的另按只重演动作验了一遍）。链跑完之后，2f 和 2g 开了 PR、提案里的状态句子改了，这一批挪到 2g 的末梢上（`a315ad5`，同一个补丁），又加了一份文档的提交（`f05c5e7`）：代码和用例没有变，没有重跑；下面说的性能和变异检查是在 `f05c5e7` 的树上做的。之后又挪了两次，都是同一个补丁，每次挪的时候都核对过树和挪之前逐文件相同，没有另跑（新旧名字的对照在验收目录的 `SHAS.txt`）：#42 合并之后（11:25）跟着 2g 挪到 `master` 的 `7dee0c7` 上，#43 合并之后（12:25）直接挪到 `master` 的 `8c7c675` 上，代码现在叫 `44cd5f7`。

变异检查 49 项，在 `f05c5e7` 的副本树上各撤销一个决定（2026-12-03 10:47 到 11:55）：`engine/queries.py` 的各项回答（能力值的每一条规则、威力的每一项倍数、要害的几率、能不能打到目标和对方的特性因此做什么、谁先出手和硬币），以及 `main/utils.py` 和 `main/pokemon.py` 里留下来的"做"（硬币抽不抽、告诉日志的话和先后、用掉的道具、记住的能力值）。每一项跑 `tests.test_engine_queries` 和十二个引擎模块的用例（252 个；新的是这一批的 21 个，旧的是原来就有的），再验 `engine/scenarios`、`engine/beta`、`ai/smart-vs-genius`（连重演）和 `ui/messages` 四份记录；每一次跑用例都有 480 秒的时限（不带变异的那一遍 55 秒），记录的每一条命令 300 秒。没有一项跑到时限。

49 项里 47 项有测试失败：26 项只有这一批的用例看到，21 项新旧用例都看到。其余 2 项测试没有发现，是记录看到的：

- 第 2 项（晴天下速度加倍的那个特性，改成什么天气都加倍）：用例里只有"在晴天下"的场面，没有"不在晴天下的"；`engine-beta` 的 200 局里 2 局不同。
- 第 33 项（把招式挡开的特性回四分之一血，改成回一半）：用例只断言"回了血"，没有断言回多少；`ai/smart-vs-genius` 的 6 局里 1 局不同。

这两处各补了用例（`0f2932e`，`tests/test_engine_queries.py`）：三个场面（不在晴天下的 Chlorophyll、不在雨里的 Swift Swim、在雨里的 Sand Rush）照旧和新对照；一条用例钉住把招式挡开的八个特性各做了什么、做了多少（回多少血、升哪一级、Flash Fire 点亮）。在这棵树上把这两项重跑，各有一个用例失败（253 个用例的运行，不带变异的那一遍通过）。全套测试也在 `0f2932e` 上重跑了一遍：912 个通过、跳过 1 个（388 秒，12:03 到 12:10，机器负载 100 到 83）；其余的验证没有重跑，因为可执行的文件只多了这一条用例，记录不会动。47 项里有 32 项记录也动了，哪几份逐项记在 `mutations.txt`。

性能（`perf.sh`，改动前后的两棵树导出、交替着跑，引擎十轮、其余三轮，2026-12-03 10:39 到 10:45，机器负载 32 到 58；旧的 `4f7ac5e`，新的 `f05c5e7`）：慢了。各次重复取中位数——无界面无文本的引擎 7,835 → 7,558 回合每秒（−3.5 %；旧的各次在 7,606 到 7,927，新的在 7,342 到 7,620，两边不重叠；一回合 127.6 → 132.3 微秒）；策略 AI 模拟的一个回合 139 → 145 微秒（+4 %）；线程版重放一局 27.95 → 28.07 秒（+0.4 %，几乎全是播放的停顿）；Smart 每步决策 0.058 → 0.062 秒（+6 %；每秒模拟 2,457 → 2,296 局，−6.6 %），Genius 0.198 → 0.205 秒（+3.5 %）。

慢在哪里（`bench_rules.py`，各调一次的价钱，三轮、每轮五遍各五千次取最好）：`calc_dmg` 4.52 → 5.61 微秒（+1.09：`damage` 分成几个函数，答一个 `Damage` 记录）；`check_prior` 0.25 → 0.65 微秒（+0.40：`order_of` 排出手顺序）；`check_useful` 0.92 → 1.04 微秒（+0.12）；`calc_stat` 1.51 → 1.48 微秒（量不出差别：它一个回合被调十三次上下，每次多走四个小函数，每次不到 0.1 微秒）。按剖析数出的一回合调用次数（`calc_dmg` 0.65、`check_prior` 2.0、`check_useful` 1.7、`calc_stat` 12.9）加起来约 3 微秒，是引擎量到的每回合多出 4.7 微秒的大半，余下在两次测量的噪声里。副本不在这批里，没有量。

没有改代码去省它，这是一项取舍：便宜的办法看过——`Damage` 按位置构造只省 0.12 微秒，换来十二个字段按位置写；其余是纯函数这一层的调用开销，问和做分得越清楚越多。合并这一批就是接受：引擎慢 3.5 %，策略 AI 的模拟慢 6 % 到 7 %。规则层（阶段 5）还要在这一层上长出钩子，到时候连在一起量、一起省。

顺带：待修清单里说伤害公式、命中和免疫、能力值的条目，位置改到 `engine/queries.py`（第 102 条里 `main/utils.py` 的 14 处 `is` 比较有 5 处也搬到了这里；没有推的 `fix/status-is-literal` 再放上来的时候，`engine/queries.py` 和用例里留的参照要一起改）。

没有验证的：Windows；两个界面的控件记录没有重录（这一批不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

**阶段 3a 的记录（2026-12-03）。** 旧样子：一只宝可梦下一回合的限制写死在 `engine/mon.py` 的 `finish_turn` 里（38 行）：哪些招式能选、能不能行动、能不能选招、能不能换人，条件各写一遍，只留答案（`move_mask`、`can_gen_action`、`can_gen_move`、`can_switch`），不留原因。要知道"为什么不能选"，只能把那几段条件再抄一遍；座位的校验（`Player.check_valid_action`、`check_valid_switch`）和训练环境的掩码（`BattleEnv.action_mask`、`switch_mask`、`in_turn_mask`）各读各的留下的那几项，没有一个地方能回答"这个座位现在能交什么"。

新样子：问的在 `engine/legality.py`（155 行），都是纯函数，只导入 `typing` 和 `lib.functions`，不改状态、不抽随机数、不告诉日志。`move_limits(pkm)` 说每一招为什么不能选（`locked`、`item`、`encore`、`charging`、`disabled`、`taunt`、`no pp`，问的顺序就是规则的顺序：锁着的招、讲究道具、再来一次、蓄力、定身法、挑衅、没有 PP）；`can_act(pkm)`（要不要歇息）；`can_choose(pkm)`（是不是懒惰）；`switch_limit(pkm, env, target)`（Magnet Pull、Arena Trap、被招式困住、锁着的招、要歇息；Shed Shell 免疫前三样）。`finish_turn`（16 行，说明以外 11 行）问它们，把答案留在宝可梦上，和原来一模一样。一个座位现在能交什么由 `legal(player, env, players)` 回答（`LegalActions`）：四个招式槽各一个 `Choice`（能不能选、为什么不能），`mega`、`z`、`struggle`，`switch`（在场的那只能不能作为出招回合的动作换下），`bench`（六个位置各能不能换上、为什么）。它读的是引擎留下的那几项——`move_mask`、`z_mask`、`mega`、`can_switch`、`alive`、`pivot`——和座位的校验、训练环境的掩码读的是同一处，原因另外从规则问：留下的就是执行的，问的和执行的不可能各说各话。

几处是这一批定下来的：

- 限制是回合末定的，在补位之后（`TurnFlow._replacements` 才调 `finish_turn`）：倒下后补上来的那只，第一次行动之前已经问过了。探针数过（`probe_stale.py`、`probe_reentry.py`）：把 `ce71285` 的四份快记录重放到每一个停下的地方，留下的限制和当场再问的逐槽对照，39,424 个招式槽都一致；`can_switch` 9,856 个点里有 2 个不同，都是第一回合的首发——`switch()` 进场时把 `can_switch` 置为 True，要等第一回合末尾才判定。引擎一直就是这样（Arena Trap、Magnet Pull 困不住第一回合的对方），记成待修清单第 109 条，原样留着。
- Arena Trap 的判定看的是带这个特性的宝可梦自己接不接地，不是被挡的一方（第 110 条，这一批新记的）；Magnet Pull 看的是对方的属性而不是自己的（第 51 条）；Shadow Tag 的旧条件永远不成立，没有写进新模块。三条都原样留着，`legal()` 的原因按引擎实际做的说。
- 座位的校验和训练环境的掩码本来就有两处不一致：最后一只在场的那一方（校验收换回它自己，掩码不给）、一只都不剩的那一方（校验收任何位置）。`legal()` 照校验那样回答；用例里按环境自己的规则对照，并点名这两处。记成待修清单第 111 条，原样留着。
- 眼下只有用例在问 `legal()`。`Battle.legal()` 把它交给驱动是阶段 3c；那时座位自己的校验也改成问引擎的规则（`engine/actions.py`），训练环境的掩码不问它——等价比对工具把掩码的函数绑在一个没有对局对象的视图上（`tools/equivalence.py` 的 `_GamePoints`），工具不动，掩码就不动，照旧读引擎留下的限制。

守着的是 `tests/test_engine_legal.py`（20 个用例，749 行）：

- 新旧对照（`TheWayItWasAndTheWayItIs`）：`finish_turn` 原来的写法留在文件末尾，是从 `master`（`534d60c`）按脚本原样取出的，不手抄（先前取自 2h 分支上的一个提交，那个名字随 #44 的合入不在任何历史里了）。同一局做两份副本，一份走旧写法、一份走新写法：各种机制的对局每三个停下的地方取一个（两百多个），28 个手写的场面（规则认得的每一种限制）和一个只有三招的宝可梦。每问一次比留下的四样、比 `legal()` 的答复，最后比引擎留着的一切。手写的场面之外还有一道覆盖的检查：查询里只有规则说得上才运行的那一行都在某个场面里运行过（`sys.monitoring` 只盯着那几个函数）——新加一个分支、没有为它写场面就失败。
- 查询说什么（`WhatTheQueriesSay`）：每种限制和它的原因，每种换人的限制和它的原因；留下的就是规则说的；只有三招的宝可梦第四个槽不能选；首发之前什么都还没定；长凳上的位置；第一回合的首发不判定换人（第 109 条）。
- `legal()` 说的就是执行的（`LegalSaysWhatIsEnforced`）：各种机制的对局每一个停下的地方（三百多个）、双方、18 个动作编号逐个交进座位的校验，答复和 `legal()` 一致（一万五千多次）；训练环境的三个掩码和 `Game.get_state` 里的掩码也一致。手写的场面里再来一遍。
- 问了什么都不变（`AskingChangesNothing`）：问之前和问之后，引擎留着的东西、发生器的位置、打印了的，都相同。
- 查询碰不到任何东西（`TheQueriesCannotTouchAnything`）：在源代码上查——`engine/legality.py` 只导入 `typing`、`lib.functions`；没有 `emit`、`print`、随机数、出口；对传进来的东西不写；调用的只有自己的函数和 `imm_ground`；`finish_turn` 不再按名字认任何特性和道具，只问这四个查询。

这个测试模块在这一批之前的树上导入不了（没有 `engine.legality`），所以"之前失败"由变异检查代替。

验收（L3，标准先写下再跑，白名单是空的）：链在 `a0d516e` 上跑（2026-12-03 12:10 到 12:38，机器负载 83 上下、末尾 53；它叠在 `0f2932e` 上，是 2h 的分支当时的样子）：工具的 70 个用例通过（107.1 秒；工具没有改，SHA-1 同 2h，`fcc52cfa…`）；全套测试 932 个通过、跳过 1 个（368.2 秒；2h 的分支上 912 个，新加的是 `tests/test_engine_legal.py` 的 20 个；跳过的那一个在 `tests/test_neural_ids.py`，它要一个归档的模型，仓库里没有）；冒烟 1a、1b、2a、2b、3 通过；`tests.test_engine_legal`、`tests.test_engine_turn`、`tests.test_engine_report` 三个模块（129 个用例）连跑十遍，0 次失败；`ce71285` 的 16 份基线 24 条命令全部 `0 differ`（引擎和竞技场的各份、AI 的 60 局、线程版的 9 个样本 10 局；AI 的另按只重演动作验了一遍）。链跑完之后 #44 合入了，这一批挪到 `master` 的 `534d60c` 上（`68263ed`、`f8dbdf0`，同一个补丁，只有提案里两句状态的话不同），又加了一个提交（`74200eb`）：用例文件末尾的参考块改成从 `534d60c` 取（原来写的提交名随分支挪动不在任何历史里了），变的只有写明取自哪个提交的两行，这个模块在它上面又跑了一遍（20 个通过）；代码和其余用例没有变，没有重跑；下面说的性能和变异检查是在 `a0d516e` 的树上做的。

变异检查 40 项，在 `a0d516e` 的副本树上各撤销一个决定（2026-12-03 12:44 到 13:58）：`move_limits` 的十项（锁着的招、讲究道具、再来一次、蓄力、定身法、挑衅、没有 PP 各问不问，有没有问反了）；`can_act` 和 `can_choose` 各一项；`switch_limit` 的九项（Shed Shell、Magnet Pull、Arena Trap、被招式困住、要打完的招和要歇息，以及原因叫什么）；`legal()` 的十二项（原因、空着的槽、挣扎、Mega、Z、换下、长凳的每个位置）；`finish_turn` 的七项（留下的限制对不对、反了没有、Roost、能力值）。每一项跑 `tests.test_engine_legal` 和十三个引擎模块的用例（273 个；新的是这一批的 20 个，其余是原来就有的），再验 `engine/scenarios`、`engine/beta`、`ai/smart-vs-genius` 和 `ui/messages` 四份记录；每一次跑用例都有 480 秒的时限（不带变异的那一遍 59 秒），记录的每一条命令 300 秒。

40 项里 38 项有测试失败：33 项只有这一批的用例看到，5 项新旧用例都看到（锁着的招也能选别的、讲究道具不锁、挑衅锁住每一招；留下来的限制反了的两次：招式的、换人的）。其余 2 项跑到时限才停，停之前已经有用例失败：第 10 项（没有 PP 的招式也能选；之前 3 个新用例、1 个旧用例失败）和第 34 项（招式的限制不留；之前 5 个新用例、2 个旧用例失败）。这两项之下对局打不完，卡在 `tests/test_engine_events.py` 里六个线程同时打六局的那条用例上，480 秒后由它自己的时钟停下，记下了每个线程站在哪里。没有一项测试看不到。38 项里有 18 项记录也动了，哪几份逐项记在 `mutations.txt`。

性能（`perf.sh`，改动前后的两棵树导出、交替着跑，引擎十轮、其余三轮，2026-12-03 12:38 到 12:44，机器负载 35 到 76；旧的 `0f2932e`，新的 `a0d516e`）：引擎慢了 1 % 上下。各次重复取中位数——无界面无文本的引擎 7,388 → 7,293 回合每秒（−1.3 %；一回合 135.4 → 137.1 微秒）。两边的三十个样本合起来是 7,393 → 7,306（−1.2 %）；把它们混在一起重抽两万次，两边的均值差到这么大的有 139 次，所以这 1 % 多半是真的，不全是噪声。其余几项看不出差别：策略 AI 模拟的一个回合 154 → 150 微秒（−2 %，重抽两万次里 2,600 次）；线程版重放一局 30.06 → 28.77 秒（几乎全是播放的停顿）；Smart 每秒模拟 2,280 → 2,281 局（0 %），Genius 1,386 → 1,374 局（−0.9 %，两万次里 3,702 次）。

慢在哪里（`bench_limits.py`，`finish_turn` 调一次的价钱，三轮、每轮五遍各五千次取最好，机器负载 26）：2.52 → 2.86 微秒（三轮是 2.49 到 2.53 对 2.79 到 3.12）。多出来的是问规则：`move_limits` 0.62 微秒（四个招式槽各问一遍原因）、`switch_limit` 0.13 微秒、`can_act` 和 `can_choose` 各 0.06 微秒；`calc_stat` 1.5 微秒，没有变。一个回合问两次（双方的在场各一次），约多 0.6 微秒，是引擎量到的每回合多出 1.7 微秒的三分之一，余下在噪声里。副本不在这批里，没有量。

没有改代码去省它：多出来的就是"为什么不能选"——旧写法只留答案，新写法四个槽各带一个原因，这是这一批要留下的东西。合并这一批就是接受：引擎慢 1 % 上下，策略 AI 的决策看不出变慢。

没有验证的：Windows；两个界面的控件记录没有重录（这一批不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

**阶段 3b 的记录（2026-12-03）。** 旧样子：`Game.get_state`（`main/game.py`，122 行）自己拼那份观察值：我方每只宝可梦的二十几项、对方裁剪过的几项、场地、回合数、谁输了，都写在这一个方法里；副本的壳（`engine/turn.py` 的 `_Shell.get_state`）绕回 `Game.get_state`。所有 AI 和界面都靠它看对局，可"一个座位看得到什么"这条规则散在拼字典的代码里，引擎里没有一处能回答。

新样子：问的在 `engine/observe.py`（104 行），都是纯函数，什么都不导入，不改状态、不抽随机数、不告诉日志。`own_mon(pkm, place, player)` 说一个座位看自己队伍里的一只看到什么（整份：名字、等级、属性、性格、道具、特性、体重、血量和能力值、异常和它的回合数、能力等级、招式和 PP、易变状态、在不在场上）；`foe_mon(pkm, place, player)` 说看对方的一只看到什么（按对局里看得见的：血量百分比、异常和它的回合数、能力等级、用过的招式——没动过 PP 的是 `'unrevealed'`、公开了的特性；道具从来不给）；`field_of(env)` 说场地（天气和场地还剩几回合、双方的场地条件和位置条件、伪天气）；`observe(game, pid)` 把它们拼成 `Game.get_state` 一直答的那份字典（还有回合数和谁输了）。`Game.get_state` 和副本的壳问它，自己不拼。

几处是这一批定下来的：

- 答案的键有用例逐个钉着（我方每只的 25 个键、对方每只的 17 个键，连同次序）：加一项、少一项、换次序都失败，要改就得有意识地改清单。
- 搬的只是拼的过程，看到的东西一样也没有改。待修清单说的几点原样留着，各自单独修、各自是声明的差异：`type`、`stat_lv`、`vstatus` 和场地的几个条件还是引擎对象的引用（第 71 条）；能力值还是上一次 `calc_stat` 留下的（第 16 条）；对方的 `is_pivot` 还是拿我方的在场序号算的，对方的易变状态和异常的回合数还是整个给了出去（第 71 条）。
- 原来拼了却没有放进答案的四份过滤后的场地条件（双方的 `sideconds`、`slotconds`）没有搬：没有谁读它们。
- `'unrevealed'` 在模块里是一处常量，`main/game.py` 和 `engine/turn.py` 里不再出现。

守着的是 `tests/test_engine_observe.py`（15 个用例，556 行；其中两条是变异检查之后补的）：

- 新旧对照（`TheWayItWasAndTheWayItIs`）：`Game.get_state` 原来的写法留在文件末尾，是从 `master` 按脚本原样取出的，不手抄。各种机制的对局每一个停下的地方、双方，和十三个手写的场面（特性公开了没有、受了伤、异常、能力等级、晴天、电场地加戏法空间、反射壁、Mega 和 Z；道具不生效的三种：魔法空间、笨拙加查封、紧张感带树果），新旧答的字典逐键逐值相同、键的次序相同，原来是引擎自己的列表和字典的地方还是同一个对象；每三个停下的地方再问一份副本，副本的壳答的相同。
- 一个座位看到什么（`WhatASeatSees`）：我方整份，对方按对局里看得见的给，场地和回合数，首发之前，谁输了，在场的位置照原来的算法算；我方带着的是带着的道具，不是此刻生效中的那个（道具不生效时后者是空的）；在场的那只能不能换下，照引擎留下的说。
- 键钉着（`WhatASeatSeesIsPinned`）：两张清单；第 16、71 条说的几点在这里点名。
- 问了什么都不变（`AskingChangesNothing`）：手写的场面，各种机制的对局每三个停下的地方；问之前和问之后，引擎留着的东西、打印了的，都相同。
- 观察碰不到任何东西（`TheObservationCannotTouchAnything`）：在源代码上查——`engine/observe.py` 没有一条导入，没有 `emit`、`print`、随机数、出口；写只写自己的局部变量和自己拼的 `info` 字典；调用的只有它自己的四个函数和 `enumerate`、`zip`、`bool`、`round`，外加读在场那只的 `player.get_pivot()`。`Game.get_state` 和壳的 `get_state` 只有一句 `return observe(self, pid)`。

这个测试模块在这一批之前的树上导入不了（没有 `engine.observe`），所以"之前失败"由变异检查代替。

验收（L3，标准先写下再跑，白名单是空的）：链跑了两遍，因为中间 `master` 往前走了一步、这一批的用例也补了两条。第一遍在 `fe9bf43` 上（2026-12-03 14:08 到 14:36，机器负载开头 21、全套测试跑完时 67、末尾 122；它对着 `master` 的 `eb56d20`，#45 合入之后）：工具的 70 个用例通过（100.3 秒；工具没有改，SHA-1 同 2g、2h、3a，`fcc52cfa…`）；全套测试 945 个通过、跳过 1 个（371.3 秒；`master` 上 932 个，新加的是 `tests/test_engine_observe.py` 的 13 个；跳过的那一个在 `tests/test_neural_ids.py`，它要一个归档的模型，仓库里没有）；冒烟 1a、1b、2a、2b、3 通过；`tests.test_engine_observe`、`tests.test_engine_turn`、`tests.test_engine_report` 三个模块（122 个用例）连跑十遍，0 次失败；`ce71285` 的 16 份基线 24 条命令全部 `0 differ`（引擎和竞技场的各份、AI 的 60 局、线程版的 9 个样本 10 局；AI 的另按只重演动作验了一遍）。之后 #46（对战窗口的随机背景）合入了，改的是窗口、网页服务器、两个界面测试和资源的指针，没有碰引擎、对局、日志和 AI；变异检查又指出这一批的用例少了两条，补了进去（`22e84b8`）。分支挪到 `master` 的 `ccde5ca` 上，补丁不变，链在挪后的树上又跑了一遍（15:40 到 16:09，机器负载 59 起、全套测试跑完时 62）：工具的 70 个用例通过（110.1 秒）；全套测试 951 个通过、跳过 1 个（413.8 秒；比第一遍多 6 个：这一批补的 2 个，#46 带来的 4 个界面用例）；冒烟五条通过；三个模块（124 个用例）十遍，0 次失败；24 条命令全部 `0 differ`。PR 的尖端就是这第二遍验过的树加上后面的文档提交。性能和 30 项变异检查是在 `fe9bf43` 的树上做的，它的引擎、对局和 AI 同 `22e84b8` 逐字相同（两棵树差的只有 #46 的六个文件和那两条用例）；补过用例之后，第 13、19 两项在 `22e84b8` 上重跑了一遍。

变异检查 30 项，在 `fe9bf43` 的副本树上各撤销一个决定（2026-12-03 14:42 到 15:32）：对方看得到的十一项（血量百分比、道具、特性公开了没有和从不公开、用过的招式公开了没有和从不公开、在场的位置按对方算、易变状态和异常的回合数不给了——后三项就是第 71 条被顺手修掉的样子——属于哪一方、在场的位置）；我方看得到的十项（属于哪一方、带的说成此刻生效中的道具、特性、血量、PP 和最大 PP 对调、多一项、Mega 永远说还不能、总能换下、掩码的次序、掩码读第一只而不是在场那只）；引擎自己的列表和字典三项（能力等级、属性、场地条件换成副本）；场地、回合数、谁输了四项（回合多一、谁输了不说、天气剩几回合、场地）；问的两个入口两项（`Game.get_state` 和副本的壳给成对方的视角）。每一项跑 `tests.test_engine_observe` 和十四个引擎模块的用例（286 个；新的是这一批的 13 个，其余是原来就有的），再验 `engine/scenarios`、`engine/beta`、`ai/smart-vs-genius` 和 `ui/messages` 四份记录；每一次跑用例都有 480 秒的时限（不带变异的那一遍 63 秒），记录的每一条命令 300 秒。

30 项里 29 项有测试失败：18 项只有这一批的用例看到，10 项新旧用例都看到（对方的道具、特性两项、易变状态、在场的位置、Mega、掩码读错一只、谁输了、两个入口），1 项只有原来的用例看到——第 19 项（总能换下），这一批的用例里没有一只在场的宝可梦不能换下。其余 1 项没有测试看到，记录也没动：第 13 项（我方带的说成此刻生效中的道具），对照过的场面里没有一只的道具不生效。两项都补了用例（`22e84b8`：魔法空间、笨拙加查封、紧张感带树果三个场面，和两条样例），按同样的办法在补过的树上重跑（16:09 到 16:13，不带变异的那一遍 288 个用例通过）：第 13 项被 2 个这一批的用例看到，第 19 项被 1 个这一批的用例和 2 个原来的用例看到。29 项里有 23 项记录也动了，哪几份逐项记在 `mutations.txt`。没有一项跑到时限。

性能（`perf.sh`，改动前后的两棵树导出、交替着跑，引擎十轮、其余三轮，2026-12-03 14:36 到 14:42，机器负载 67 到 153、中位数 91，比平时重；旧的 `eb56d20`，新的 `fe9bf43`）：看不出变慢，引擎略快一点。各轮的均值取中位数——无界面无文本的引擎 7,189 → 7,276 回合每秒（+1.2 %；一回合 139.1 → 137.4 微秒）。两边的三十个样本合起来是 7,125 → 7,250（+1.8 %）；把它们混在一起重抽两万次，两边的均值差到这么大的有 866 次，所以多半是真的，不全是噪声，只是 1 % 多。其余几项看不出差别：策略 AI 模拟的一个回合 160 → 150 微秒（−6 %，重抽两万次里 2,754 次）；线程版重放一局 30.88 → 29.37 秒（几乎全是播放的停顿；两万次里 7,893 次）；Smart 每秒模拟 2,263 → 2,231 局（−1.4 %，两万次里 17,561 次），Genius 1,378 → 1,366 局（−0.8 %，两万次里 10,853 次）。

快在哪里（`bench_observe.py`，`get_state` 调一次的价钱，三轮、每轮五遍各五千次取最好，机器负载 140 上下）：18.1 到 18.5 → 16.2 到 16.7 微秒，少了一成上下。省下的就是原来拼了却没有放进答案的那四份过滤后的场地条件（`probe_observe_cost.py`，机器负载 72 上下：旧函数原样 17.8 到 18.0 微秒，只把那四段去掉 16.7 到 16.8，新代码 15.8 到 16.6；那个空的 `if True:` 去掉也量不出差别）。

没有验证的：Windows；两个界面的控件记录没有重录（这一批不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

**阶段 3c 的记录（2026-12-03）。** 旧样子：对局不是一个对象。训练环境 `BattleEnv`（`ai/neural/env.py`）自己拿着 `TurnFlow`，一个请求一个请求地推它：答复什么时候交齐、引擎在回合里强制换人之后停住的那一步什么时候送过去、下一回合什么时候开，都写在它的 `_go_on` 和 `step` 里。座位自己的校验 `Player.check_valid_action`、`check_valid_switch`（`main/player.py`）各在自己的一段 `try` 里写着规则：招式的序号换不换成招式字典、Mega 和 Z 行不行、这一招现在能不能选、换人的位置在不在范围内、倒下的和在场上的能不能换上、在场的那只能不能作为出招回合的动作换下；拒绝时说的话和拒绝的理由写在一起。要知道"一个座位交来的动作对不对"，只能在引擎之外再走一遍那两段。

新样子：两处。`engine/actions.py`（101 行）是那两条校验的规则，都是函数：`take_move(player, action)`——序号 0 到 3；把招式写进动作；Mega 和 Z 问引擎留下的限制；这一招不能选时，别的招能选就拒绝，一招都不能选就是挣扎；`take_switch(player, action, as_an_action_of_a_turn)`——类型、位置 0 到 5、这只能不能换上问 `legality.may_send_in`（倒下的、在场上的），作为出招回合的动作换下在场的那只时，还要它现在能换；`move_slot(player, item)`——一个座位把招式本身交进来时找它是第几招，Z 招式按原来的招式找。不收就抛 `Refused`（是 `ValueError`，带 `why` 和 `said`：拒绝的理由，和拒绝之前先说的一声——倒下那只之外还活着几只）。`engine/battle.py`（210 行）的 `Battle` 包着一个 `TurnFlow`：`start()`、`step(request_id, actions)`、`served(request_id)`、`next_round()`，答 `pending`、`done`、`result`（谁输了、几回合）、`legal(seat)`、`observe(seat)`、`clone()`。一批答案先整批查过——请求的编号对不对、是不是这几个座位的请求、每个座位交没交、每个动作按规则收不收——有一处不对就整批拒绝（`Refused`），什么都没有动。`Player` 的两条校验只留"往哪儿说、答什么"：问规则，被拒绝了就把 `said`（有就先说）和理由说给座位，答 False。`BattleEnv` 持有一个 `Battle`，经它驱动，接口没有变。

几处是这一批定下来的：

- 训练环境的掩码没有改成从 `legal()` 拼，`engine/observe.py` 也没有动：`tools/equivalence.py` 把 `BattleEnv.action_mask`、`switch_mask`、`in_turn_mask` 绑在一个只有 `players`、`kind`、`_forced` 的视图上（`_GamePoints`），那里没有对局对象。工具不动，掩码的代码就不动，照旧读引擎留下的限制；`tests/test_engine_legal.py` 守着掩码、校验和 `legal()` 在每一个停下的地方一致。
- 窗口的玩家 `UI_Player.check_valid_switch` 留着它自己的措辞（它自己打印），没有改成问规则：判定相同，用例在每个停下的地方对照。
- 长凳的规则只有一处：`legality.may_send_in(player, place)`，`take_switch` 和 `legal()` 都问它。
- 校验和掩码本来就不一致的两处（最后一只在场的那一方、一只都不剩的那一方，待修清单第 111 条）原样留着。
- 还没有的：`Battle` 的每一步带回这一步的事件（`Transition`，下一批）、对局自己的状态（`Battle.state`）。

守着的是两个测试模块：

- `tests/test_engine_actions.py`（13 个用例，611 行）。新旧对照（`TheWayItWasAndTheWayItIs`）：两条校验原来的写法留在文件末尾，是从 `master` 按脚本原样取出的，不手抄；各种机制的对局每三个停下的地方（两百多个）和手写的场面（规则认得的每一种限制，再加 Mega、Z 和每一边一个倒下的位置），双方，18 个动作编号和 19 个手改错的动作各交进新旧的校验——答复、说出来的话（连先后次序）、调用之后动作里被写进去的东西、问完之后引擎留着的一切，逐一相同。手写的场面里还有一道覆盖的检查（`sys.monitoring`）：规则里只有说得上才运行的 20 行都在某个场面里运行过。规则说什么（`WhatTheRuleSays`）：每一种拒绝和它的话、招式写进动作、挣扎、招式本身交进来。窗口的玩家判定相同。规则碰不到任何东西（`TheRuleCannotTouchAnything`）：在源代码上查——`engine/actions.py` 只导入招式表、动作的类型和 `engine.legality`，不 `emit`、不 `print`、不抽随机数，写只写传进来的那个动作；`Player` 的两条校验里不再有规则；长凳的规则只问一处。
- `tests/test_engine_battle.py`（9 个用例，358 行）。各种机制的对局每一个停下的地方（六百多个），直接推流程和经 `Battle` 推，走 `step` 和走 `served`，一半的对局在轮与轮之间停下：请求、事件、观察、合法动作和引擎留着的一切逐一相同。一批里有一处不对就整批拒绝（12 种，什么都没动）。等的是换人时招式不收；招式本身交进来；座位被告知什么、副本；怎么结束的；训练环境用 `Battle` 开一局；`BattleEnv` 只经 `Battle` 碰流程（在源代码上查）。倒下后的补位和首发不问在场那只能不能换下：引擎自己做出的局面里，倒下的那一只总能换下（`faint` 放开它），用例先守住这一点，再把限制手工放上去；两个座位答得不一样时，`legal` 按座位答。

这两个测试模块在这一批之前的树上导入不了（没有 `engine.actions`、`engine.battle`），所以"之前失败"由变异检查代替。

验收（L3，标准先写下再跑，白名单是空的；短方式）：链在 `802da96` 上（2026-12-03 16:13 到 16:36，机器负载开头 58、全套测试跑完时 78；这一批提交时叠在阶段 3b 的分支上，脚下是 3b 补了两条用例的 `22e84b8`，对着 `master` 的 `ccde5ca`）：工具的 70 个用例通过（102.5 秒；工具没有改，SHA-1 同 2g、2h、3a、3b，`fcc52cfa…`）；全套测试 972 个通过、跳过 1 个（381.6 秒；脚下那棵树上 951 个，新加的是 `tests/test_engine_actions.py` 的 13 个和 `tests/test_engine_battle.py` 的 8 个；跳过的那一个在 `tests/test_neural_ids.py`，它要一个归档的模型，仓库里没有）；冒烟 1a、1b、2a、2b、3 通过；`tests.test_engine_actions`、`tests/test_engine_battle`、`tests.test_engine_turn`、`tests.test_engine_report` 四个模块（130 个用例）连跑三遍，0 次失败；`ce71285` 的 16 份基线 24 条命令全部 `0 differ`（引擎和竞技场的各份、AI 的 60 局、线程版的 9 个样本 10 局；AI 的另按只重演动作验了一遍）。连跑三遍、不是十遍，下面的变异检查只跑本阶段的模块和快的旧模块，是用户 2026-12-03 为这一批选的短方式（"3c按短的方式"）：比起之前的各批，少的是这四个模块的另外七遍，和变异检查在 `tests.test_engine_turn`、`tests.test_engine_queries` 两个慢模块上的那一份；工具的测试、全套测试、冒烟、24 条基线和性能照旧。链之后，#47 合入了，分支带着同一个补丁挪到 `master` 的 `10f8fc0` 上（只差 3b 的更新日志条目、提案里的记录和待修第 112 条三份文档，基线没有重放）；变异检查指出用例少了两处，补了进去（`e47e56f`，只有用例），全套测试在这最后的代码树上又跑了一遍（17:45 到 17:52，机器负载 87 起、跑完时 66，那时变异检查还剩最后一个进程在跑）：973 个通过、跳过 1 个（376.0 秒）。再往后只有文档的提交。

变异检查 60 项，在 `802da96` 的副本树上各撤销一个决定（2026-12-03 16:42 到 17:47，四个进程各在一棵树上，每一项之前先不带变异跑一遍用例：225 个通过，24 秒）：`engine/actions.py` 21 项（换人的类型、位置 0 到 5、倒下的位置和在场的位置、先说的那一声、四句话、在场那只能不能换下问不问出招回合的换人和强制的换人、拒绝不是 `ValueError`、招式的序号、招式没写进动作、Mega、Z、不能选的招式收下、挣扎、别的招还能选也当挣扎、Z 招式的原招、挣扎本身、不是招式的字典）；`engine/legality.py` 5 项（`may_send_in` 四种、`legal()` 说哪里都能上）；`engine/battle.py` 22 项（请求的编号、请求的座位、交了空的那个座位、等换人时收下招式、在场那只能不能换下每一步都问和都不问、招式本身、不是招式的字典、`served` 不看请求也不让引擎往下走、不查就把答案交给流程、交的是调用方的而不是查过的、`start` 和 `next_round` 什么也不开、轮与轮之间不停、终局之前就有结果、赢家和回合数算错、输家说成另一边、`legal` 和 `observe` 答成对方、副本就是它自己）；`main/player.py` 7 项和 `ai/neural/env.py` 5 项（出招回合的换人不问在场那只、换人当成招式、`check_valid_switch` 永远不问限制、收下的也说不行、拒绝什么都不说、不说先说的那一声、说的话不带 `ValueError`、轮与轮之间自己往下走、环境做的换人不送过去、定局的对局不结束、不开下一回合、把别的请求的答案交给对局）。每一项跑 `tests.test_engine_actions`、`tests.test_engine_battle` 和十三个快的旧模块（225 个；新的是这一批的 21 个，其余是原来就有的），再验 `engine/scenarios`、`engine/beta`、`ai/smart-vs-genius` 和 `ui/messages` 四份记录；每一次跑用例都有 480 秒的时限，记录的每一条命令 300 秒。

60 项里 54 项有测试失败：29 项只有这一批的用例看到，23 项新旧用例都看到，2 项只有原来的用例看到（第 26 项，`legal()` 说哪里都能上，动的是 3a 的代码，由它自己的用例看到；第 60 项，环境把别的请求的答案交给对局，115 个原来的用例失败，这一批的两个模块没有，因为对局照规矩把它们整批拒绝了），其中 11 项记录也动了。4 项没有跑完（第 36、40、57、59 项：`served` 不让引擎往下走、`next_round` 什么也不开、环境做的换人不送过去、环境不开下一回合）：每一项之下先有这一批的一两个用例失败，然后一个原来的用例（`tests/test_rl_env.py` 的 `test_random_and_alpha_play_through_the_env`，它打到一局结束为止，没有上限）转个不停；480 秒的时限到了，进程却到 1,155 到 2,130 秒才结束，后面的记录命令要么 300 秒没有结论，要么有差异（第 36、57 项：`engine/beta` 200 局里 31 局不同，`ai/smart-vs-genius` 6 局里 4 局不同），这四项的记录也对不上。这一跑因此用了 65 分钟，不是预计的 20 分钟。2 项没有测试看到、记录也没动：第 31 项（在场那只能不能换下每一步都问，补位和首发也问）——引擎自己做出的局面里，倒下的那一只总能换下（`faint` 在问补位之前就放开了它），首发的从一开始就是能换的，所以对局里不会出错；第 46 项（`legal` 答成对方的座位）——唯一比对的那一处两个座位答得一样。补了一条用例、另一条里加了四行（`e47e56f`），按同样的办法在补过的树上重跑（17:10 到 17:13，不带变异的那一遍 226 个用例通过）：两项各被 1 个这一批的用例看到。记录动了哪几份，逐项记在 `mutations.txt`。

性能（`perf.sh`，改动前后的两棵树导出、交替着跑，引擎十轮、其余三轮，2026-12-03 16:36 到 16:42，机器负载 50 到 104、中位数 82；旧的 `22e84b8`，新的 `802da96`）：**引擎慢 3 % 上下**，其余看不出差别。各轮的均值取中位数——无界面无文本的引擎（内置玩家打 `BattleEnv`）7,158 → 6,900 回合每秒（−3.6 %；一回合 139.7 → 144.9 微秒；各轮的中位数 7,185 → 6,921；两边的样本混在一起重抽两万次，均值差到这么大的有 40 次）。机器平稳一些的时候另跑了二十轮（负载 72 到 95；三棵树轮流，次序每轮挪一个）：7,395 → 7,182（−2.9 %；重抽两万次里 2 次）。其余几项看不出差别：策略 AI 模拟的一个回合 150 → 150 微秒，线程版重放一局 28.5 → 28.4 秒，Smart 每秒模拟 2,293 → 2,272 局（−0.9 %，两万次里 8,434 次），Genius 1,390 → 1,391 局。

慢在哪里（几棵改动不完整的树轮流着跑，`ab_turns.sh`、`ab_turns2.sh`，逐项在证据目录的 `perf/ab-*.txt`；另有按块计时的探针 `probe_battle_cost2.py`、`bench_battle.sh`）：座位自己的两条校验改成问规则，量不出差别（改动前的树只换上 `engine/actions.py`、`engine/legality.py`、`main/player.py`，对改动前 +0.1 %，重抽两万次里 19,360 次）；`Battle` 这一层不带整批校验就已经慢 2.1 %（两万次里 107 次）——训练环境每一步都经它：向流程要请求、对编号，比请求的座位，每个答案抄一份，`submit` 里再向流程要一次；整批校验再加 0.8 %（两万次里 7,871 次，在噪声之内，三次都是这个方向）。按块计时：`Battle._checked` 两个按序号交的答案 1.35 微秒，两个按自身交的招式 1.9 到 2.2 微秒（基准里内置玩家就是这么交的；`move_slot` 0.19 到 0.25 微秒，`take_move` 0.24 到 0.31 微秒）；`Player.check_valid_action` 前后都是 0.35 微秒，`check_valid_switch` 0.33 → 0.44 微秒。

这个代价照 2h 的 3.5 % 那样写明、接受：一批答案整批查过才动、经一个对象走，就是这一批要的。要省回大半，得让训练环境每个答案只查一次（它在 `_prepare` 里经座位自己的校验查，是为了把拒绝告诉座位；`Battle.step` 又整批查一遍）：这 3 % 要紧的话，单独改。

没有验证的：Windows；两个界面的控件记录没有重录（这一批不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

**阶段 3d 的记录（2026-12-03）。** 旧样子：`Battle` 的四个步骤（`start`、`step`、`served`、`next_round`，阶段 3c）只答现在等哪个请求，别的不答。想要一步的事件的驱动自己在日志里记位置：训练环境 `BattleEnv` 有 `_cursor`，每一步之后用 `ai/neural/env.py` 的 `since` 从日志里取（`_drain`）；竞技场的对局把 `_drain` 覆盖成什么都不做，因为它的文本日志拿不出事件。"驱动怎么拿到这一步说了什么"没有一处回答。

新样子：`engine/battle.py` 的 `Transition(events, request, result)`，四个步骤各答一个。`events` 是上一次答复之后引擎说了什么，按日志留下的样子和次序；`request` 是现在等的请求（让它停在轮与轮之间的时候、终局是 `None`）；`result` 终局才有。在日志里的位置由 `Battle` 自己记（`_told`），从它被造出来的时候算起，所以副本的第一步只答它自己说的。`EventLog` 多了两个方法：`position()`（现在站在哪里）和 `kept_since(position)`（从那里起留下了什么）；答不上这两个的日志——拼文本的、什么都不记的——答不出事件，步骤照走。驱动在两步之间自己对日志说的（训练环境自己做的回合内换人：它先 `check_switch`，再 `served`）归在下一次答复里。被拒绝的一批什么都不说。引擎在一步里抛了异常，这一步不答复，位置停在一步开始的地方，之前说了的用 `Battle.told_so_far()` 读，读过就算答过。训练环境每一步把对局答复的事件收进 `events`，一步没答复时才去读它之前说了的（引擎在一步里出了错，对局在一步里停了下来）；对局照常走的那些步骤里没有什么可读，环境不再去读（第一版每一步之后都读了一遍，见下面性能一段）；`_cursor`、`_drain` 和竞技场的覆盖都删了。

几处是这一批定下来的：

- 事件的范围是"自上一次答复以来"，不是"这一次调用之内"：对局不知道两次调用之间是谁在日志上说话，驱动自己做的换人就是这种情况。
- 事件是元组，里面是日志留下的那几个元组本身（同值的记录共用一份），不复制、不裁剪、不编号：按座位裁剪和序号是阶段 4 会话的事（提案 4.5 节）。
- 不记事件的日志答空，不是报错：模拟对局（`NullLog`）和窗口的 `BattleLog` 都走这条路。
- 没有动的：`NetPlayer`、`ai.neural.decisions`、`ai.neural.rollout` 和流程的测试照旧用 `since` 自己记位置——它们要的是"自这个座位上一次决策以来"，那是一个座位的记忆，留给会话；等价比对工具不动（它的 SHA-1 在每一份记录里）；线程版 `Game._play` 推的还是流程，不是 `Battle`。
- `start()` 什么都不说（`begin()` 只是请求首发），所以训练环境第一步的事件就是第一步里说的，和原来一样。

守着的是 `tests/test_engine_battle.py`（这一批加了 8 个用例，模块共 17 个）：

- 每一个停下的地方（`TheTransitionOfAStep.test_at_every_stop_of_battles_of_many_mechanics`）：十二局各种机制的对局，每个停下的地方做两份副本，一份推流程、按原来训练环境的办法在日志里记位置取事件，一份经 `Battle` 走——回合内的换人一半交给 `step`、一半由驱动自己做再 `served`，隔一局停在轮与轮之间——两边这一步的事件（冻结成数据）、等的请求、终局的结果逐一相同（六百多个停下的地方）。
- 一局从头到尾（`test_a_whole_battle_each_event_once_in_order`）：各步的事件连起来就是日志里的全部事件，每个一次、次序不变；终局那一步带结果、不等请求；之后没有剩下没读的。
- 轮与轮之间和副本（`test_between_two_rounds_and_from_a_copy`）：一轮打完那一步既不等请求也没有结果，`next_round` 答回合和请求；围着现成流程造的对局第一步只答自己说的；副本的每一步和本体答的一样，也只答它自己说的。
- 什么都不答复的（`test_what_answers_nothing`）：被拒绝的一批；引擎出错的一步——之前说了的在 `told_so_far()` 里，读过就没有了。
- 不记事件的日志（`test_a_log_that_keeps_no_events_answers_none`）：`NullLog` 和一个拼文本的日志，事件是空的，对局和在事件日志上的那一局走到一样，引擎说的条数相同。
- 训练环境（`test_the_training_environment_hands_out_what_it_always_did`）：十二局的每一个决策点，`env.events` 和原来"自己记位置"的办法逐个相同（回合内的换人由环境自己做、轮与轮之间停下都在里面）；`reset` 之后和一步被中止之后是空的；引擎出错的一步带着出错前说的。
- 文本日志上的环境（`test_on_a_text_log_the_environment_hands_out_none`）：和竞技场的对局一样拿不出事件，对局相同，引擎说的条数相同。
- 源代码上（`TheTrainingEnvironmentDrivesTheBattle.test_it_keeps_no_place_in_the_log_of_its_own`）：`BattleEnv` 里没有 `_cursor`、不调 `since`，三个步骤都经 `_took` 收事件、问 `told_so_far()` 只在一步没答复的地方；竞技场的对局不再覆盖 `_drain`。

原来训练环境取事件的办法留在用例里（`since` 加一个位置），作为对照。

验收（L3，标准先写下再跑，白名单是空的；短方式）：链跑了两遍，都在挪到 `master` 之前的树上（提交时叠在阶段 3c 的分支上，脚下是 3c 补了变异检查之后那条用例的 `e47e56f`，对着 `master` 的 `ccde5ca`）：第一遍在第一版 `2d119c8` 上（2026-12-03 17:47 到 18:25，机器负载开头 70、全套测试跑完时 129），第二遍在最后的代码 `2cbcd03` 上（19:02 到 19:26，负载 86 起、跑完时 187；中间那个提交去掉了训练环境每一步之后对日志的第二遍读，见下面性能一段）。两遍说的相同：工具的 70 个用例通过（121.3 秒、105.0 秒；工具没有改，SHA-1 同 2g 到 3c，`fcc52cfa…`）；全套测试 981 个通过、跳过 1 个（405.5 秒、403.7 秒；脚下那棵树上 973 个，多的 8 个在 `tests/test_engine_battle.py`；跳过的那一个在 `tests/test_neural_ids.py`，它要一个归档的模型，仓库里没有）；冒烟 1a、1b、2a、2b、3 通过；对局、回合流程和门三个模块（126 个用例）连跑三遍，0 次失败；`ce71285` 的 16 份基线 24 条命令全部 `0 differ`（引擎和竞技场的各份、AI 的 60 局、线程版的 9 个样本 10 局；AI 的另按只重演动作验了一遍）。连跑三遍、不是十遍，下面的变异检查只跑本阶段的模块和快的旧模块，是短方式（用户 2026-12-03 为阶段 3c 选的，"3c按短的方式"，这一批沿用）：比起之前的各批，少的是这三个模块的另外七遍，和变异检查在 `tests.test_engine_turn`、`tests.test_engine_queries` 两个慢模块上的那一份；工具的测试、全套测试、冒烟、24 条基线和性能照旧。链之后 #48 合入了，分支带着同一个补丁挪到 `master` 的 `e7263f1` 上（只差 3c 的更新日志条目、提案里 3c 的记录和两句状态、验收文档里对局用例那一行、待修第 111 条的位置四份文档，基线没有重放），挪后对局用例的模块又跑了一遍：17 个通过（17.7 秒）。再往后只有文档的提交。

变异检查 27 项，在 `2cbcd03` 的副本树上各撤销一个决定（2026-12-03 19:32 到 19:39，433 秒；四个进程各在一棵树上，每一项之前先不带变异跑一遍用例：234 个通过）：`engine/battle.py` 16 项（一步的事件从这一步开始的地方算起、驱动在中间说的丢了；日志里的位置不往前走；一步不答事件；事件答成列表；一步不答请求；终局之前就答结果；永远不答结果；请求和结果对调；围着现成流程造的对局第一步把日志里原有的都答出来；对局读不出事件的日志上连请求也不答；对局从每种日志上读事件，不记事件的也读；引擎出错的一步把位置挪过去；读 `told_so_far()` 不算读过，读了什么都不答却算读过；`served` 不带事件；`next_round` 不带事件）；`ai/neural/env.py` 7 项（对局答复的环境什么都不收；只收它自己这一步里对局最后一步答复的；接着上一步的事件往下加；引擎出错的一步出错之前说的不收；送换人的答复、下一回合的答复、这一步的答复什么都不收）；`EventLog` 4 项（位置说成回合进行中但回合是空的、没有归档的回合；`kept_since` 只答回合进行中的事件、不管给的是什么位置都答出它留下的全部）。每一项跑 `tests.test_engine_battle` 和十五个快的旧模块（234 个：对局用例的 17 个，其中这一批新加的 8 个，其余是原来就有的），再验 `engine/scenarios`、`engine/beta`、`ai/smart-vs-genius` 和 `ui/messages` 四份记录；每一次跑用例都有 300 秒的时限并看着内存，记录的每一条命令 300 秒。

27 项都有测试失败，没有一项跑过时限，没有一项没被看到。23 项只有对局用例的模块看到；4 项原来的用例也看到（一步不答请求、请求和结果对调：模块里 14 个、原来的 71 个，四份快记录每一局都不同；读不出事件的日志上也不答请求、从每种日志上读事件：模块里 2 个和 5 个，原来的 103 个）。第一遍链在第一版 `2d119c8` 上跑过它自己的 26 项（18:32 到 18:39，411 秒；每个进程不带变异的那一遍 234 个通过）：也都有测试失败（22 项只有对局用例的模块看到，4 项原来的用例也看到），2 项记录动了（同样那两项），没有跑过时限的，没有没被看到的。中间的提交 `2cbcd03` 改了环境的 `step` 读"之前说了什么"的办法，26 项里 16 项对不上新的代码，检查的脚本照新代码重写（中止分支那一项拿掉了——那次停下之前说不了什么；加了一项：对局读不出事件的日志上不答请求）。哪一项被哪些用例看到，逐项记在 `mutations.txt`。

性能（`perf.sh`，改动前后的两棵树导出、交替着跑，引擎十轮、其余三轮，2026-12-03 19:26 到 19:31，机器负载 52 到 112、中位数 69；旧的 `e47e56f`，新的 `2cbcd03`）：**引擎慢 2 % 到 3 %**，其余看不出差别。各轮的均值取中位数——无界面无文本的引擎（内置玩家打 `BattleEnv`）7,128 → 6,995 回合每秒（−1.9 %；各轮的中位数 7,165 → 7,030；两边的样本混在一起重抽两万次，均值差到这么大的有 0 次）。另有两遍长一些的，说的相同。其一，三棵树轮流、次序每轮挪一个，二十轮（20:08 到 20:14，负载 78 到 180）：改动前的树 7,083，这一批的代码 6,898 回合每秒（中位数；−2.6 %；重抽两万次里 110 次）。其二，同样录下来的 12,905 个回合在每棵树上重放，各二十轮（20:15 到 20:17，负载 67 到 82）：一回合 140.1 → 143.2 微秒（+2.2 %；重抽两万次里 55 次）。其余几项看不出差别：策略 AI 模拟的一个回合 149.5 → 148.3 微秒，线程版重放一局 28.4 → 29.0 秒（两万次里 7,937 次），Genius 每秒模拟 1,391 → 1,385 局，Smart 2,202 → 2,279 局（+3.5 %；旧树的六个样本里有一个慢，1,981；第一遍说的是 +1.5 %；Smart 的模拟不经过这一批改的代码）。

慢在哪里。这一批的第一版（`2d119c8`）更慢：它的性能跑（18:25 到 18:31，负载 61 到 122）是 7,178 → 6,937 回合每秒（−3.4 %），在上面两遍长的里是 6,814 回合每秒（改动前的树到第一版：−3.8 %，两万次里 0 次）和一回合 146.0 微秒（+4.2 %，两万次里 0 次）。用剖析器和给环境的一步计时的基准找到了原因（`profile_turn.sh`、`bench_step.sh`，逐项在证据目录的 `perf/`）：环境每一步之后在 `finally` 里又读了一遍日志（`Battle.told_so_far`），为的是收下没答复的那一步之前说了的——可对局照常走的时候没有什么可读。单独给环境的一步计时（`bench-step.txt`：2,852 步，每棵树两轮、每轮三次）把它说成微秒：130.9 → 137.2 → 135.0（改动前的树、第一版、合入的代码）——第二遍读一步约 2 微秒，剩下的约 4 微秒。提交 `2cbcd03` 改成只在一步没答复时读（引擎在一步里抛了异常，或者对局在一步里停了下来）：从第一版到合入的代码，一回合 −1.9 %（两万次里 161 次），每秒回合数 +1.2 %（4,728 次）。剩下的是每一步答复本身：`since` 从日志里拼出的事件列表（`kept_since`）、由它做的元组和包着它的 `Transition`，再接进环境自己的列表——一步的事件抄三遍，一轮的最后一步抄的是整轮的事件。按块计时（`bench-battle.txt`）：一份对局的副本加经 `Battle` 交进去的一个回合，三轮的均值 145.7 → 151.6 微秒，同样的一份副本、回合直接交给流程是 142.7 → 145.3（`Battle` 这一层每回合多 3 到 4 微秒）；对局的副本本身 80 → 82 微秒。

这个代价照 2h 的 3.5 %、3c 的 3 % 那样写明、接受，是加在 3c 的 3 % 之上的：驱动拿到的是"这一步说了什么"，不用自己在日志里记位置，阶段 4 的会话（按座位裁剪、带序号的事件）从这里出发。要省回大半，得让一步的事件只交接一次、不抄三遍：这 2 % 到 3 % 要紧的话，单独改。

没有验证的：Windows；两个界面的控件记录没有重录（这一批不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

**待修清单第 16 条的修复的记录（2026-12-03，PR #51）。** 旧样子：`Game.get_state` 给一座位自己宝可梦的 `atk`、`def`、`spa`、`spd`、`spe`、`weight` 是宝可梦身上留着的那一份（上一次 `calc_stat` 留下的），对方宝可梦的 `weight` 也是。引擎在宝可梦上场、结算招式和回合末给它在场的那两只重算；宝可梦下场时（`engine.mon.reset`）能力等级清掉、不再重算。所以替补上看到的是它下场那一刻的值（带着当时的能力等级、天气和异常状态），场上的一只在对着 Unaware 的一招之后是没有能力等级加成的那一份。300 局预置队伍（随机对随机、Alpha 对 Beta 各 150 局）的 11,917 个决策点里，6,611 处（座位的一只宝可梦）状态给的值不是它当时的：替补上 6,040 处，场上 571 处，其中 497 处是变身之后又变回来的百变怪的体重。新样子：问状态时 `engine/observe.py` 对座位自己的六只各问一次 `engine.queries.stats`（`own_mon`：当前的能力等级、状态、特性、道具和场地，和 `Pokemon.calc_stat` 一样），不留在宝可梦上；对方的体重是 `queries.weight_of` 按生效中的特性算的（`foe_mon`）。键没有变；引擎留在宝可梦上的 `Atk` 等还是上一次 `calc_stat` 的，只有引擎自己读。

声明的差异，和量到的样子。(1) 状态里我方每只的五个能力值和体重、对方每只的体重。`ce71285` 的 16 份基线逐局重放、逐处比对（`compare_16.py`，客户端的消息另用 `compare_ui_16.py`）：752,808 处不同全在这几项里，掩码、事件、动作、状态的其它字段和对局的结果没有一处不同；工具自己的 `verify` 比的是状态，所以 24 条命令都 `differ`。(2) 旧 AI 按状态里的能力值估伤害，决策会变：竞技场驱动下 Alpha 对 Alpha 2,000 局里 756 局在第一个不同的决策处拐弯，都是 AlphaPlayer 的决策（出招 490、回合内强制换人 22、换人 244），每一处读到的状态正是在声明的那几项里变了；Beta 对 Random 200 局里 7 局，都是 BetaPlayer 的；随机玩家不读状态，不变。(3) 训练好的模型：编码器给网络的"我方能力值去掉能力等级"那几维，是拿状态里的值除以此刻的能力等级；原来的值在替补上带着下场时的等级，除出来的不是它自己的能力值。十八份归档模型的记录重放（玩家照常决策、引擎按记录走）：没有声明之外的差异；模型的决策在对 AlphaPlayer 的四份里各有 3 到 27 处是模型自己的（其余是 AlphaPlayer 的），对 RandomPlayer 的四份里 3 到 38 处，模型对自己的十份里从 18 局（`r1/net_350`）到 282 局（`smart_300`，都是 2,000 局里）不等。十个归档的模型修复前后各评一次（`ai/neural/compare_runs.py`，各 400 局对 Random、400 局对 Alpha，同样的种子和队伍）：20 个区间里 19 个含 0，4,000 对里 218 对的结果变了。(4) Smart、Genius 在副本上自己算，8 份记录 60 局的决策和评分没有变。

验收（L3，差异先写下，允许的只有上面几处；跑在阶段 3d 的分支 `4f68a81` 之上的 `15c5fb2` 上，2026-12-03 19:59 到 20:18，机器负载 48 到 82）：工具的 70 个用例通过（101.4 秒，工具没有改）；全套测试 987 个通过、跳过 1 个（391.6 秒）；冒烟 1a、1b、2a、2b、3 通过；观测模块（21 个用例）连跑三遍 0 次失败。变异检查 8 项（21:07 到 21:08，两个进程，每一项之前先不带变异跑一遍用例：149 个通过）：7 项有测试失败；1 项没有被看到——按 Mold Breaker 的目标那样算能力值：五个能力值和体重里只有 Marvel Scale（带着异常状态时的防御）依赖那些特性里的一个，对照过的场面里没有带它的座位宝可梦。补了一个用例（替补上和场上各一只，`8339a5f`），在新的树上重跑这一项，被它看到；全套测试在这个提交上又跑了一遍：988 个通过、跳过 1 个（481.1 秒，负载 177 到 402）；观测模块（22 个用例）连跑三遍 0 次失败。之后分支挪到 `master` 的 `d51f1f9` 上（只多阶段 3d 的记录和更新日志两份文档，代码和用例的补丁相同），观测模块在挪后的分支上22 个通过。代价：问一次状态 17.0 → 29.8 微秒（多 12.8 微秒：六次 `queries.stats` 约 10 微秒，加上对方的体重），编码器 166 → 179 微秒；引擎本身和各基准在噪声里没有变（无界面无文本的引擎 6,900 → 6,841 回合每秒，−0.9 %，这个基准不问状态；一回合 149.7 → 155.0 微秒，+3.6 %，两万次里 2,267 次；Smart 每秒 128.5 → 124.7 局、Genius 39.0 → 37.7，两万次里 1,477 次和 1,225 次：它们一次决策只问一次状态，是 62 毫秒和 206 毫秒里的 13 微秒）。归档模型修复前后的对局里有 3 局中止（修复前 1 局），都在 398 对 494 这一对队伍上，是待修清单第 83 条（AlphaPlayer 被迫换人时找不到能上场的队员就换到 0 号位）：修复改变的是走到那里的决策，不是这个毛病；没有修。
**待修清单第 71 条前两点的修复的记录（2026-12-03，PR #52）。** 旧样子：对方队伍里每只宝可梦的 `is_pivot` 是拿我方的在场序号算的（`player.pivot == pkm_id`），双方换人次数不一样之后，指到的是对方坐在替补上的那一只，或者谁也不是；状态里双方的 `stat_lv`、`vstatus` 和场地的 `slotcond`、`sidecond`、`pseudo_weather` 是引擎自己的字典，调用方改了就是对局被改了。新样子：`engine/observe.py` 的 `foe_mon` 拿对方来算 `is_pivot`（`belong` 是对方的座位号）；这五样给的是副本，值相同，场地上一格的 `Wish` 自己是一个字典，也复制（`_copies`）；属性和掩码照旧是引擎自己的（原条目没有点它们）。键没有变，值只变了对方的 `is_pivot`。第三点（对方的易变状态和异常的回合数整个给了出去）留着，条目改成只剩这一点：改它要动神经网络编码器读对方的那几维特征和两个客户端，先由用户定。

声明的差异，和量到的样子。(1) 状态里对方每只的 `is_pivot`：改动前 60 局的 3,148 个决策点上，双方在场的序号不同的占问到的座位的 74 %；`ce71285` 的 16 份记录里对方的 `is_pivot` 和修复后给的不同有 280 万处。这一条叠在第 16 条的修复（#51）上，逐处比对时两件的声明的差异一起写下来：16 份记录 3,558,877 处不同全在声明的几处，掩码、事件、动作、状态的其它字段和对局的结果没有一处不同（`compare_71.py`，座位按每一局自己的名字；客户端的消息另用 `compare_ui_71.py`）。副本不改值，记录看不出副本，用例看得出。(2) 旧 AI：只有 BetaPlayer 读对方的 `is_pivot`（`lib/tool2.py`），竞技场驱动下 Beta 对 Random 200 局里 45 局在第一个不同的决策处拐弯，都是 BetaPlayer 的（出招 43、换人 2；只有 #51 时是 7 局）；AlphaPlayer 只拿自己的队伍算，Alpha 对 Alpha 还是 756 局；策略 AI 的 8 份记录 60 局，决策和评分都没有变。(3) 训练好的模型：编码器不读 `is_pivot`，副本不改值；四份归档模型的记录（6,000 局）重放，决策不同的数目和只有 #51 时逐个相同（612、3、246、29），这一条没有改变任何一个训练好的模型的决策，强度没有再评。

验收（L3，差异先写下；跑在叠着第 16 条修复的 `dc30ef7` 上，脚下是它在 `master` 合入之前的末梢 `84be710`，2026-12-03 21:25 到 21:55，机器负载 152 到 277）：工具的 70 个用例通过（191.8 秒，工具没有改）；全套测试 990 个通过、跳过 1 个（591.6 秒）；冒烟 1a、1b、2a、2b、3 通过；观测模块（24 个用例）连跑三遍 0 次失败；24 条命令都 `differ`，因为状态在声明的几处变了。变异检查 19 项（22:25 到 22:28，两个进程，每一项之前先不带变异跑一遍用例：152 个通过）：19 项都有测试失败——这一条的 11 项（对方的 `is_pivot` 指到不在场的那几只 13 个用例、指到 0 号位 3 个、谁也不指 12 个；我方和对方的能力等级各 3 个、易变状态各 3 个不复制；场地的三样不复制各 3 个；格子里的 `Wish` 不复制 2 个），#51 的 8 项也都失败。之后 #51（22:25:40）和大厅的 #50（22:25:56）合入，分支挪到 `master` 的 `884f761` 上（补丁相同，和原来的末梢只差 #50 的十七个文件，都不是这一条和各份记录跑到的模块），链在挪后的末梢 `add6090` 上又跑了一遍：工具的 70 个用例通过（154.5 秒），全套测试 1,028 个通过、跳过 1 个（597.0 秒；挪之前的 990 个加上 #50 带来的 38 个），冒烟 1a、1b、2a、2b、3 通过，观测模块（24 个用例）连跑三遍 0 次失败，24 条命令照旧按声明全部 `differ`，数目和挪之前相同（22:35 到 23:02，负载 189 到 282）；观测模块（24 个用例）连跑三遍 0 次失败。代价：问一次状态 28.8 → 35.5 微秒（多 6.7 微秒，+23 %），编码器 186 → 191 微秒。这是两棵树同时各在一个核上、每一轮对调核、二十轮量出来的（22:31 到 22:33，负载 190 上下）：引擎无界面无文本 4,646 → 4,720 回合每秒（修复后的树二十轮里十一轮更快），一回合的模拟 237.5 → 241.0 微秒（九轮更快），都不问状态。队列里先跑的那一遍性能（两棵树一先一后）说引擎慢 11 %、模拟慢 34 %：那台机器那个晚上每个进程要么一路约 6,400 回合每秒、要么一路约 4,500，和跑的是哪棵树无关，修复后的树十轮里有六轮落在慢的那种上（修复前是三轮）——所以换成两棵树同时量。

**先行小批的记录（2026-12-04，PR #54）。** 只改测试。原来打到一局结束为止的循环写成 `while not env.done`（七个模块里 22 处），应答一个流程直到它什么都不等的两处，`tests/test_engine_turn.py` 的 `_reach`（八个模块里用了 67 次），还有 `tests/test_engine_moves.py` 里连攻的循环。现在它们经 `tests/battle_steps.py`：`for _ in requests(env)`、`for _ in asking(flow)`，2,000 个请求之后对局还在走就判失败，并说出停在第几回合、在这一回合停了多久、等的是哪个座位的哪一类答复、最后 200 个请求是什么、最后一步引擎说了什么；到上限是失败，不是停在那里算通过。上限取在量到的最长对局（311 个请求：环境的 300 回合上限加上倒下后的补位）的六倍上下，`tests/test_battle_steps.py` 留了一局这样的对局。验收（只改测试和一份文档，引擎、AI、工具的代码没有动，所以没有比对记录，也没有跑冒烟）：六个缺陷分别放进改动前后的两棵树，各给 20 秒——改动前，两个模块（47 个用例）在六个缺陷之下没有一个跑到头；改动后，"每一步都返回、同一个请求一直等着"的两类 1.3 秒跑到头（47 个都跑了，22 个由上限判失败），阶段 3c 变异检查里转不完的那四项（第 36、40、57、59 项）仍然不停：转的是环境自己的循环 `BattleEnv._go_on`，`step` 不返回，测试的上限够不着。所以 3c 的记录里"一个没有上限的旧用例转个不停"说得不准：用例的循环确实没有上限，那四项之下转的却是环境。记为待修第 113 条（P2，带能照做的复现），修不修由用户定。装着这些循环的 12 个模块改动前后各 354 个用例通过，新模块 9 个；全套测试1,037 个通过、没有失败和错误（跳过 1 个）；辅助模块的 9 项变异检查 9 项都被看到。

**独立修复的记录（2026-12-04，PR #55）。** 待修清单第 83 条：`AlphaPlayer` 被迫换人（场上的那一只倒下之后补位，或者被 U-turn、Roar 这类逼着换人）而后备里没有一只的招式能伤到对方在场的那一只时，`lib/tool.py` 的 `find_best_switch` 固定交出 0 号位；0 号位就是刚倒下的那一只，引擎拒绝，对局中止——`master` 上 AlphaPlayer 对自己的 2,000 局里，竞技场驱动 5 局、训练环境驱动 4 局。现在换上队伍里第一只活着、不在场上的；一只都没有时说出在场的那一只（引擎拒绝它；只剩一只的一方引擎本来就不问换人）。普通换人（`SwitchType.Common`，没有驱动这样问 AlphaPlayer）在候选缺一个时不再抽到 `None`。声明的差异：只有原来中止在这些换人上的对局。验收（L1 的规模；决策变了，所以比了记录）：在 `master`（`423b161`）上先录、到修复后的树上重放（AI 重新决策）——竞技场驱动 Alpha 对 Alpha 2,000 局（两边各坐一次）1,995 局相同、5 局不同，都是原来中止的那 5 局；Alpha 对 Random 1,000 局全部相同；训练环境驱动 Alpha 对 Alpha 2,000 局 1,996 局相同、4 局不同，都是原来中止的那 4 局（打到最后是 35、60、79、28 回合）。`tests/test_old_ai.py` 加了 8 个用例（模块共 13 个），5 个在修复前的代码上失败（3 个断言、2 个异常）；其中 6 局原来中止的对局（记录里的 4 局，加上等价工具的两个固定场景）在训练环境里打到结束。等价工具的这两个固定场景（`aborted`、`aborted_replacement`）本来就是 AlphaPlayer 这样中止的对局，修复后工具的 3 个用例失败（第一次整套测试：1,036 个里 3 个失败）：现在 `aborted` 的 0 号座位是 `tests/equivalence_seats.py` 的 `NamesTheFaintedOne`（第一次被要求补位时交出倒下的那一只，引擎不收，对局由它这一侧中止，环境、竞技场、线程版三个驱动里都如此），队伍和种子不变（第 1 回合中止，5 个点），`aborted_replacement` 删掉——仓库里的玩家不再交出引擎不收的动作；记录里对中止的对局存了什么，照旧验到它停下的地方。之后（分支放到 #54 合入后的 `master` `e026e70` 上，末梢 `0eb6ae6`）三个直接有关的模块（`tests.test_old_ai`、`tests.test_engine_turn`、`tests.test_equivalence`，167 个用例）在场景改过之后跑过一遍（153 秒，全部通过）；冒烟 1a、1b、2a 通过（1a 录 20 局重放 20 局相同，1b 十局一局到回合上限、没有中止，2a 八局都分出胜负、AI 内部错误 0）；全套测试 1,080 个通过、跳过 1 个（398 秒；跳过的是要一个不在仓库里的归档模型的那一个）。基线 `ce71285` 里 `engine/alpha`（4 局）和 `arena/alpha`（5 局）的 9 局中止对局，在带着这个修复的树上重放时和记录不同，记在 `EQUIVALENCE_TOOL.md` 里。

## 8. 取舍和风险

| 风险 | 说明 | 对策 |
|---|---|---|
| 工作量 | 引擎核心约 3,200 行要重写或拆分；招式、特性、道具的处理函数要一个一个写。2026-11-29 按 51 套预置队伍估的是 150 个招式、50 个特性；500 套之后实际用到的是 292 个招式、131 个特性、138 种道具、216 种宝可梦 | 先覆盖预置队伍实际用到的。出现在 20 套队伍以上的有 124 个招式、37 个特性、38 种道具；其余由覆盖报告列出来 |
| 性能 | Smart 和 Genius 每步要做几十到上百次"复制、走一个回合"，现在靠手工的浅拷贝和一把全局锁；纯数据的状态复制起来未必更快。阶段 2a 量到第一组数：内核的副本在首发前 0.37 毫秒，之后日志里每多一条事件多约 1 微秒（第 100 回合上下 0.86 毫秒；阶段 2e 起副本共用日志里的事件，走的值的个数不随日志变长：341 到 347 个，原来存 2 条事件时 344 个、存 396 条时 1,009 个），而模拟层自己的轻量复制加走一个回合一共 0.18 毫秒。所以策略 AI 现在还换不成内核的副本。阶段 2f 量到第二组数：副本照状态的形状复制之后，静止时约 78 到 81 微秒（原来约 300 到 320），回合里停下来时约 93 到 100（原来约 320 到 350），不随回合数变；快了约 4 倍，不到一个量级。余下的大半是十二只宝可梦各十五个自己的容器（约 47 微秒），发生器的复制另占约 15 微秒 | 阶段 0 定基线，每个阶段比一次；副本上可以关掉事件记录；慢了在那一阶段解决，不留给以后。阶段 3 让策略 AI 换用内核的副本之前，副本要先快一个量级（状态变成纯数据、日志里的对象不进副本），这是阶段 2 后面几批的验收项。阶段 2f 之后这一条要改写：靠复制得更好到头了，再快一个量级得改状态的表示（一只宝可梦的状态不再散在十五个容器里，或者只有引擎会写的那些才各有一份）；副本现在只有测试在用，这件事到阶段 3 设计模拟层怎么换时再定 |
| 行为漂移 | 结构改动意外改变了规则；结构和规则的修正混在一个 PR 里 | 结构的 PR 白名单是空的；规则的修正单独一个 PR，对着待修清单的编号，带测试 |
| 已训练的模型 | 观测的字段一变，旧模型看到的就是另一份输入 | `Observation` 导出旧格式的字典；字段的修正（第 16、71 条）记进白名单，用 `ai/neural/compare_runs.py` 把归档的模型重新评一次 |
| 两份界面 | 两边都要跟着改（#29 起是仓库的规矩，`WORKFLOW.md` 2.1），对账的脚本不在 `master` 上 | 动了界面的 PR 两边都改、都录界面语料；阶段 4 之前把对账的脚本整理进 `tools/`，配上测试 |
| 调试变间接 | 规则从一个大函数变成很多小函数和钩子，第一次看会不知道去哪找 | 覆盖报告列出每条规则的处理函数和测试；引擎提供可选的钩子跟踪数据，由诊断工具打印，不在引擎里直接输出 |
| 并行开发 | 仓库里同时有几个会话在修引擎、加队伍、做实验，合并得很快。阶段 2、5 改的是 `main/pokemon.py`、`main/utils.py`、`main/env.py`，和修规则的 PR 冲突 | 同一函数的修复和迁移串行合入，不要求长期冻结；紧急修复后重新建立有来源的基线。`BattleEnv` 接口保持兼容，数据和规则版本仍需随实验归档 |
| 过度设计 | 钩子点开得太多没人用；或者为了少开几个，把时机不同的钩子硬并在一起 | 从具体的机制里抽钩子，写明顺序和副作用；没有使用方的不预建；规则迁完之后没人用的删掉 |
| 解释器 | 2026-12-02 起是 Python 3.12（此前是 3.7），3.7 的限制（海象运算符、`dataclass` 的 `slots`）没有了。Windows 上的 3.12 环境、带 CUDA 的 torch、torch 1.11 存的旧模型文件在新环境下能不能加载，都没有在验收的这台机器上验证；待修清单第 102 条的 35 条语法警告在 3.12 上导入时默认就打印 | 环境建好之后在 Windows 上跑一遍全部测试和一次训练；第 102 条随 `fix/status-is-literal` 合入后消失；代码按 3.12 写，不为旧解释器留兼容 |

刻意不做的事：

- 不做成多世代、多对战的通用引擎。数值放在 `data/rules/gen7.py`、状态用 `(哪一侧, 第几个位置)` 指代，是为了不堵死这条路，不是为了现在就走。
- 不引入现成的框架（Gym、PettingZoo 之类）。`BattleEnv` 现有的接口已经够用，外面要包装的话是十几行的事。
- 不追求和 Pokémon Showdown 的代码结构一致。借的是它的思路：数据驱动、钩子、事件；代码按 Python 的习惯写，量力而行。
- 不给恶意的 Python 插件做沙箱。隐藏信息的边界是数据上的约定，管的是本仓库自己的决策方。

## 9. 考虑过的其他做法

| 做法 | 为什么不选 |
|---|---|
| 只修问题，不动结构 | 90 条问题里一半以上的成因相同。在旧结构里修，每一条都要在 300–400 行的函数里改，新导入的队伍还会带来同类的问题（#13、#17、#21 的九处崩溃都是这么来的）。成本随规则的数量线性增长 |
| 新写一个干净的引擎包，旧的留着，最后一次切换 | 听起来干净，但 AI、训练环境、647 个测试都依赖旧引擎内部的对象（`Pokemon` 的属性名、`Utils.calc_dmg`、`get_state` 的字典形状）。新旧并存的期间每个使用方都要适配两次，差异也要到最后才暴露 |
| 换成现成的模拟器（Pokémon Showdown 的引擎，或者把它的 JS 模拟器放在子进程里） | 规则最全，和线上一致。原先 `py37` 环境里装不上它的绑定，这是历史限制，Python 3.12 下未重新验证；放在子进程里，训练时的吞吐受进程间通信的限制；中文界面和文案要另做；也没法按需要改规则。它的数据格式和规则的写法值得照搬，本仓库的数据表本来就来自它 |
| **推荐：先统一入口，再在入口里面一块块换** | 使用方只适配一次（`BattleEnv` 的接口不变，窗口和服务器到阶段 4 才动）；引擎内部每个 PR 都有"语料相同"的硬验收；旧代码每退一步都有测试接着；风险最早暴露 |

## 10. 默认实施选择与后续确认点

以下是评审建议的默认值，足以开始阶段 0；不代表已实现或已通过 L3 验收。

1. **先做阶段 0。** 完成第 7.3 节的工具、基线和性能门槛后再改公共流程。
2. **不长期冻结引擎。** 同一函数的结构迁移与规则修复串行合入；紧急修复先行，随后建立有来源的新基线。
3. **保留 `ai/` 和现有命令入口。** 搬目录不破坏 CLI、模型加载、采集和训练接口；入口转发保留到调用者迁出。
4. **共享纯 Python 展示器。** 桌面和网页各自渲染；阶段 4 验证消息体积与队列积压后再切换。
5. **第 103 条在内核提取后单独修。** 阶段 2 先保留旧选择语义，内核验收后再改随机换人。若提前修，也先独立落地并建立新基线。
6. **对方 HP 精度先沿用现状。** 改精度是信息策略变更，届时单独确认并重评模型，不阻塞护栏与状态机提取。
7. **开 PR 时核实合并目标。** 本次技术评审不包含提交、推送或创建 PR。

## 附：术语对照

| 文中的词 | 现在对应的东西 |
|---|---|
| 引擎 `engine/` | `main/env.py`、`main/pokemon.py`、`main/utils.py` 里和规则有关的部分，加 `lib/functions.py`、`lib/const.py` |
| 会话 `Session` | `Game` 里管线程、等待、事件分发和收尾的部分；发队伍和定分级的那几处 |
| 决策方 `Agent` | `Player` 的各个子类、`main/ui_player.py` 的 `myPlayer`，加 `SmartAI.decide_action()` |
| 观察值 `Observation` | `Game.get_state()` 的返回值 |
| 合法动作 `LegalActions` | `move_mask`、`z_mask`、`can_switch`、`get_masks()` |
| 事件 `Event` | `log.add(actor, event, target, val, type)` 的一条记录 |
| 请求 `Request` | `Signal.Move`、`Signal.Switch`、`Switch_in_turn`，加 `Game.call_switch`；`BattleEnv` 的 `lead`、`turn`、`switch`、`in_turn`。阶段 2a 起对局流程自己的 `engine/turn.py` 的 `Request`（四种，字符串同 `BattleEnv` 的） |
| 执行状态 `ExecutionState` | 阶段 2a 起回合里的位置是 `engine/turn.py` 里 `TurnFlow` 的数据（走到哪一步，和一招停下来时压在它上面的帧）；帧里引用的还是引擎的对象，不是纯数据。线程版 `Game.call_switch` 等的是谁还在调用栈里 |
| 钩子 | 散在 `calc_stat`、`calc_dmg`、`add_status`、`boost`、`switch_on` 里的 `if ability == '…'` |
| 假设世界 | `ai/smart_ai/sim.py` 的 `clone_env`、`clone_player`、`light_copy`、`spawn`、`play_turn`，加 `ai/smart_ai/model.py` 的 `FoeMon` |
| 视图模型 | `Client_UI.update` 每次刷新时算出来的每个控件的状态；`web/battle.js` 里对应的那些 |
