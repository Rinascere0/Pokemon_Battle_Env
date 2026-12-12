# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

本文是入口，只放每一轮都要遵守的骨架。细则在 `docs/agent_docs/`：

| 什么时候读 | 读什么 |
|---|---|
| 开始一轮工作；要写更新日志、待修条目、方案、里程碑时 | [`docs/agent_docs/WORKFLOW.md`](docs/agent_docs/WORKFLOW.md) |
| 开工时确定验证范围；阶段交付和最终验收时 | [`docs/agent_docs/ACCEPTANCE.md`](docs/agent_docs/ACCEPTANCE.md) |
| 任务要分阶段做，或者修了很久收不了口时 | [`docs/agent_docs/DELIVERY.md`](docs/agent_docs/DELIVERY.md) |

## 项目

- 第七世代 6v6 单打对战模拟器：PyQt5 界面、TCP 联机（可选 Redis 账号）、无界面的 AI 对 AI、回放。规则引擎是自研的，和官方规则有已知出入，记在 [`docs/PENDING_ISSUES.md`](docs/PENDING_ISSUES.md)。
- 项目的兼容目标、开发运行和验收环境统一为 **Python 3.12.x**，不再要求兼容 3.7/3.8。开工核实解释器完整版本和路径；其他版本的结果不能替代 3.12 验收，旧解释器下的历史记录不代表已在 3.12 上复验；保留主分支已有的 3.12 验证结果及其适用范围。
- 语言：根目录 README、代码、注释、提交说明用英文；`docs/` 下的文档用中文，往里写也用中文。

## 命令

都从仓库根目录运行。下文 `python` 指已激活的 Python 3.12 环境；先运行 `python --version`，并核实解释器路径及本轮所需依赖，不硬编码旧机器路径。安装依赖用 `python -m pip`，确保和验证使用同一解释器。测试用标准库 unittest；项目没有 lint 或格式化的配置。

```bash
python -m unittest discover -s tests -t .             # 全部测试，机器空闲时约 5 分钟
python -m unittest tests.test_engine_moves -v         # 一个模块
python -m unittest tests.test_engine_moves.FreezeDryTests -v                         # 一个类
python -m unittest tests.test_engine_moves.FreezeDryTests.test_it_hits_water_four_times_as_hard_as_ice_does -v   # 一个测试

python ai/arena.py --a SmartPlayer --b AlphaPlayer --games 100                # 无界面对战，跑基准
python ai/arena.py --a AlphaPlayer --b RandomPlayer --game-seed 12345 --teams 3,17 --workers 1   # 按种子重放一局
python ai/league.py --save <仓库外的文件>                                  # 先读 AI 五种性格的循环赛，约半小时；别放 D:\Temp（系统 TEMP，会被清空）

python run.py             # 大厅（ui/lobby.py）：人机对战、联机、回放都从这里开
python run.py --menu      # 终端菜单：0 AI 对 AI（打在终端上）、1 人机、2 联机、3 回放
python serve.py           # 服务端（main/web_server.py）：网页、人机对战和回放
python serve.py --online  # 服务端再加联机服务器（main/server.py，要 Redis）：网页和桌面客户端在这里联机；Ctrl+C 停
python tools/convert_replay.py <旧的.pkl>   # 把旧格式（pickle）的回放转成新的（.pbr.gz），放在旧文件旁边
```

两个启动脚本都在根目录：`run.py` 是客户端，`serve.py` 是服务端（不带 `--online` 时联机不开）。

测试分几组，按改动的范围挑着跑（哪些必须跑见"验收"）：引擎 `tests/test_engine_*.py`（不到 1 秒）；神经网络 `tests/test_rl_*.py`（十五个模块，约 200 秒，需要 torch；`tests/test_rl_gallery.py` 里读模型库的那几个要子模块 `ai/models` 检出着，没有就跳过）；策略和先读 AI `tests/test_smart_ai.py`、`test_genius_ai.py`、`test_genius_styles.py`（共 4–5 分钟）；旧 AI 和它们的视图 `tests/test_old_ai.py`、`tests/test_old_ai_queries.py`、`tests/test_views.py`（共约半分钟）；界面 `tests/test_ui_*.py` 和网页客户端、联机服务器 `tests/test_web_server.py`、`tests/test_web_client_js.py`、`tests/test_server.py`、`tests/test_server_session.py`（约一分多钟；联机协议的帧 `tests/test_net_protocol.py` 不用 Qt，不到 1 秒；`tests/test_web_client_js.py` 和 `tests/test_ui_fx_plan.py` 要在 PATH 上有 `node`，`tests/test_ui_fx.py` 要 PyQt5）；大厅里对战之外的游戏的行和页 `tests/test_game_pokeshark.py`（十秒上下，要 PyQt5；它的子模块没有检出时跳过并说明原因。那个游戏自己的测试在它的仓库里：`python -m unittest discover -s games/pokeshark/tests -t games/pokeshark`）；会话 `tests/test_session.py`（一分半上下；样本开着动画那一条要素材里的动画，没有就跳过并说明）；回放文件 `tests/test_replay.py`（要 PyQt5 的只有桌面回放窗口那一条）；重构阶段 5 的规则层 `tests/test_rules_registry.py`、`tests/test_rules_field.py`、`tests/test_rules_field_query.py`、`tests/test_rules_field_settle.py`、`tests/test_rules_corpus.py`（共 93 条，不到一分钟；最后一个把 562 局规则语料照脚本打一遍，几个进程一起，只要引擎）。神经网络的采集和训练见 [`docs/ai/DNN_AI.md`](docs/ai/DNN_AI.md)。

查数据不要整份读文件：`data/moves.py` 和 `data/pokedex.py` 各是一行的超大字面量。用 Python 查，键是小写的名字、去掉连字符和空格：

```bash
python -c "from data.moves import Moves; print(Moves['freezedry'])"
python -c "from data.pokedex import pokedex; print(pokedex['landorustherian'])"
```

## 架构

调用关系从上到下是：使用方（界面、联机、命令行工具）→ 对局驱动 → 玩家 → 引擎。

- **引擎**：`main/pokemon.py` 的 `Pokemon`（一只宝可梦的状态：它是什么、带着什么；不持有对局、日志和座位，只知道自己坐在哪个座位的哪个位置）、`engine/mon.py`（作用于一只宝可梦的规则：伤害、治疗、异常状态、能力等级、道具、形态、上下场、回合末；都是函数，开头统一是 `(log, pkm, env, players)`：日志、这只宝可梦、场地、按座位号排的两个座位）、`main/env.py` 的 `Env`（天气、场地、双方的场地条件）、`main/utils.py` 的 `Utils`（招式的结算：`use_move` → 优先度和出手顺序 → `resolve_move` / `effect_move` / `calc_dmg`，以及换人；回合流程不在这里，见下一条）。规则大多是按招式名、特性名、道具名比较的字符串分支，就写在这几个大文件里（`effect_move` 四百多行）。规则向对局问的事在 `engine/queries.py`：能力值；一招会做什么（威力、攻防、各项倍数、击中要害的几率、这一击会用掉什么）；能不能打到目标（原因，以及对方的特性因此做什么）；谁先出手。都是纯函数：不改状态、不抽随机数、不告诉日志。`Pokemon.calc_stat` 问它并记住答案；`Utils.calc_dmg`、`check_useful`、`check_prior` 问它，自己只留对对局做的事（告诉日志、抽随机数、用掉道具、蓄力和离场的推进、守住、对方特性因此做的事）。写一条规则：问的写进 `engine/queries.py`，做的留在规则里。`tests/test_engine_queries.py` 留着这四条规则原来的写法，在一份对局的两份副本上新旧对照，守着每个分支都有对照的场面、问了什么都不变。一只宝可梦下一回合的限制——哪些招式能选、为什么不能选，能不能行动、能不能选招，能不能换人、为什么不能——也是问出来的：`engine/legality.py` 的 `move_limits`、`can_act`、`can_choose`、`switch_limit`，回合末 `finish_turn` 问它，把答案留在宝可梦上（`move_mask`、`can_switch`）。一个座位现在能交什么由它的 `legal()` 一处回答：按引擎留下的限制说，带原因；`Battle.legal()` 把它交给驱动（`engine/battle.py`）。交进来的动作由 `engine/actions.py` 查（`take_move`、`take_switch`）：座位自己的校验 `Player.check_valid_action` / `check_valid_switch` 问它，只留往哪儿说、答什么。训练环境的掩码照旧读引擎留下的那几项（`tools/equivalence.py` 把掩码的函数绑在一个没有对局对象的视图上），`tests/test_engine_legal.py` 守着掩码、校验和 `legal()` 在每一个停下的地方一致。限制是回合末定的，首发的第一回合还没有定过（待修清单第 109 条）。
- **规则层（重构阶段 5，2026-12-11 起，现在有骨架、场地状态的声明表与查询侧/结算侧的处理函数）**：规则今天仍写在上面那几个大文件里、按名字比较，阶段 5 要把它们一批一批改成登记在表里的处理函数，对局的过程和结果不变。第一批 5a 放下的：`engine/hooks.py` 的登记表（招式一张，特性、道具、场地状态、回合内状态各一张，按数据里的名字索引；`@move('sleeptalk')`、`@ability('end_of_turn', 'speedboost')` 这样登记，登记一个不在名字表里的编号、或者一个不存在的钩子点，当场报错；`ask(ABILITY_HOOKS, 'end_of_turn', pkm.ability, …)` 这样问）、`engine/effects/`（空的包，带一份说明）、`data/dex.py`、`data/rules/gen7.py`。第二批 5b 的第一个 PR 放下的：`engine/rules/field.py` 的五张声明表——天气 4、地形 4、伪天气 8、场地条件 15、位置条件 4，共 35 行（`FieldState`），每一行写着这个状态存成的键、设它的招式的名字、几回合、哪种道具延长它、能铺几层、要什么天气、再设一次是关掉还是失败、在 `Env` 的哪个方法里递减、场地为它存什么、规则代码里哪些函数读它（`read_by`）；`Env` 设、数、清场地状态时读表（`reset`、`set_weather`、`set_terrain`、`set_pseudo_weather`、`add_sidecond`、`add_slotcond`、`step`、`clear_field`），行为没变（`tests/test_rules_field.py`）。第二批的第二个 PR 放下的：`engine/rules/field_query.py`——查询侧读场地状态的 22 处成了登记的处理函数，六个钩子点（`stats`、`power_and_damage`、`accuracy`、`priority`、`grounded`、`item_in_force`）；`engine/queries.py` 和 `lib/functions.py` 的 `imm_ground` 问登记表（`hooks.ask_field(point, env, kinds, *given, **named)`、`hooks.ask_side(point, env, pkm, …)`），自己不再比天气、地形、伪天气和墙的名字（`tests/test_rules_field_query.py`：244 个场面，答案录自旧代码）。怎么问：天气、地形同一时间只有一样在，按在着的那个状态查；伪天气、场地条件、位置条件可以同时有几样，按登记的次序走一遍（旧代码连乘的次序，乘积一位不差）；一侧的场地条件拿着那只宝可梦问场地（`env.get_sidecond(pkm)`），所以旧 AI 的视图不用改。第二批的第三个 PR 放下的：`engine/rules/field_settle.py`——结算侧读场地状态的 23 处成了登记的处理函数，六个钩子点（`before_status`、`end_of_turn`、`switch_in`、`entry_hazards`、`before_move`、`before_priority`）；`engine/mon.py`（`add_status`、`end_turn`、`switch`）、`main/env.py`（`Env.step` 的许愿）和 `main/utils.py`（`switch_on` 的四种种子、`resolve_move` 的 Crafty Shield / Psychic Terrain / Quick Guard）问登记表，不再自己比天气、地形、场地条件和位置条件的名字（`tests/test_rules_field_settle.py`：168 个场面，结果录自旧代码；`ask_slot(..., first=True)` 保持位置条件 `if / elif / elif` 的次序，结算处理函数经 `engine/events.py` 的 `emit` 报告并纳入 `tests/test_engine_report.py` 守卫，所需原语由询问处传入以避免循环导入）。规则代码里清单数得出的天气、地形、场地读法还剩 9 处，逐处有主：Harvest 1 处、Weather Ball 4 处、按天气回复的招式 2 处、Solar Beam / Solar Blade 1 处、旧测试方法 `step_turn_pkm` 1 处，随各自的批次搬；清单看不见的还有 Brick Break / Psychic Fangs 拆墙和 Sand Force 的那处比较。`tests/test_rules_registry.py` 记着现在哪些钩子点有人问，搬规则的批次改它。动规则之前先读 [`docs/plans/STAGE5_RULES.md`](docs/plans/STAGE5_RULES.md)：批次、每一批的验收、哪些不能动。三样护栏：`tests/equivalence_rules.json.gz` 的规则语料和 `tests/test_rules_corpus.py`（562 局照脚本打的对局，预置队伍带着、规则代码按名字比较到的每个招式、特性和道具都有对局，逐行比对——动了引擎的规则它会报出哪一行变了；结构批次里它必须原样通过，规则修复要有自己的 PR，让新的结果成为新的语料）；`tools/rule_names.py`（规则代码里按名字比较的地方，`python tools/rule_names.py . --name 'Speed Boost'`）；`tools/rule_coverage.py`（语料打到了哪一处，说明在 [`docs/plans/EQUIVALENCE_TOOL.md`](docs/plans/EQUIVALENCE_TOOL.md) 6.1 节）。规则层的模块不许打印、抽随机数、读时钟、开文件（只有登记在 `SETTLE` 里的结算侧处理函数模块可以经 `engine.events.emit` 报告，且纳入 `tests/test_engine_report.py` 守卫），能导入什么登记在 `tests/test_rules_registry.py` 的 `TheLayerIsInnocuous.GIVEN`：往规则层加一个模块，先在那里登记。数据的每个字段引擎今天怎么对待它，写在 `data/dex.py` 的交代表里；`tests/test_rules_registry.py` 拿交代表和数据表的键对着比，多一个少一个都失败。
- **日志**：引擎的每一条输出都经 `engine/events.py` 的 `emit` 交给日志，这是引擎唯一的出口；日志是什么由驱动给。交给日志的是数据，不是引擎的对象：座位是编号和名字，宝可梦是座位、队伍里的位置和当时的名字（`EventSeat`、`EventMon`），事件里存不下对局，拿着一条事件走不到对局（日志对象自己还持有对局）。同值的事件共用一份记录。窗口、终端和联机的对局是 `main/log.py` 的 `BattleLog`：拼文本、`print` 两行、推给界面或服务器，就回引擎（`latency` 留在日志上，默认 0.2 秒：2026-12-11 重构阶段 4j 起它的意思是"这一局座位的节奏"，一行显示多久，由座位那头的播放队列读，日志自己不睡也不等）；训练环境是只记事件的 `EventLog`；策略 AI 的模拟对局什么都不记，引擎也就不为它做记录（它用 `keeps_events` 说明，引擎把对象原样交给它，它什么都不留）。日志只管记和渲染：特性公告了就是公开的（`Pokemon.ability_revealed`）、谁输了（`Env.loser`）这两件事是引擎在 `emit` 里做的，`log.loser` 是从场地上读的（`tests/test_engine_report.py`）；"公告过"的标记打在公告说到的那一只身上，`tests/test_engine_project.py` 守着"标记为真当且仅当公告里有它的特性"。记事件的日志（`BattleLog`、`EventLog`）还各持一本公开历史的账（`log.announced`，`engine/project.py` 的 `Told`）：`emit` 把事件交给日志之前先告诉它，`Env.step` 每回合末给它对钟，对局复制时跟着复制；投影从这本账数出天气、场地和屏幕还剩几回合、定长的状态还剩几回合（[`docs/INFORMATION_CONTRACT.md`](docs/INFORMATION_CONTRACT.md) 6.1 节）。不记事件的日志没有账本，投影答得出，只是按"什么都没公告过"。事件是数据、副本共用日志（`tests/test_engine_events.py`）。
- **对局流程**只写了一份：`engine/turn.py` 的 `TurnFlow`，显式的状态机，停在每一个要人决策的地方（选首发、出招、倒下后的补位，以及回合内被强制的换人：U-turn、Roar、Eject Button 这类，和带 Emergency Exit 的宝可梦被打到一半血以下）。它里面没有生成器、线程和等待，引擎走到哪一步是数据，所以等着答案的对局随时可以 `clone()`：副本和本体各自往下走，结果相同，互不牵动，只共用只读的数据表和日志里已经记下的事件（副本不逐条复制事件；日志的列表各有一份）。副本照状态的形状复制：`engine/turn.py` 里逐个属性写明一只宝可梦、一个座位、场地和流程各持有的是什么（值；自己独有的容器；可能被两只宝可梦共用、只复制一次的容器；数据表的；对局自己的对象），每个容器调自己的 `copy()`，不遍历里面的值；形状之外的属性照旧逐值复制。引擎给这些对象加了属性、或者把一个容器从一只宝可梦交给另一只的时候，`tests/test_engine_turn.py` 会失败；它还从同一局、在每一类停下的地方各做两种副本，守住照形状复制的副本和以前逐值遍历做出的副本逐一相同。改流程只改这里。`engine/turn.py` 里还有给"自己造一个世界来打"的座位用的两样东西：`side_of(player)` 是座位自己那一边，照引擎复制一份对局的办法复制，里面没有对局的任何东西（困住它的那一只只留下招式的名字）；`field_like(field)` 是观察说怎样的一个场地（观察不说的按"没有"造）。各处驱动都走它，区别在谁来推（训练环境经 `engine/battle.py` 的 `Battle`：对局是一个对象——`start`、`step(request_id, actions)`、`served`、`next_round`、`pending`、`done`、`result`、`legal`、`observe`、`clone`；一批答案先整批查过，请求的编号、座位、每个动作，不对就整批拒绝，`Refused`，什么都没动；每一步答一个 `Transition`：这一步引擎说了什么、现在等哪个请求、终局的结果，在日志里的位置由它自己记）：
  - `BattleEnv`（`ai/neural/env.py`，训练环境，给定队伍、种子和动作序列就完全确定）一次一个请求地驱动 `Battle`（`flow` 是它拿着的流程），接口没变；它的 `events` 由 `Battle` 每一步带来的事件拼成，自己不在日志里记位置。基准和多数测试用的 `SyncGame`（`ai/arena.py`）打在 `BattleEnv` 上，只带着竞技场自己的东西：`Game(mode='test')`、真实的 `BattleLog`、座位自己发队伍、从模块的 `random` 取数、计时和决策记录。
  - `Session`（`session/session.py`，重构阶段 4 的会话）也一次一个请求地推它：一条线程打一局或连打几局，电脑的座位经 `session/agents.py` 当场答（两个电脑座位按请求列出的次序依次决策、交卷），人的座位把答案、认输、取消经 `session/human.py` 的邮箱交给会话线程（答案带着它回答的那一问的编号：迟到的、第二次的、没被问时的那一下都不算，也不留给下一问），答案按到达的次序交给 `Battle.step`。**这一台机器上的对局和联机服务器的对局都由它驱动**（2026-12-08，重构阶段 4c、4d）：桌面的人机和本地双人、网页的人机（`/ws/pve`）、终端的 AI 对 AI，入口是 `session/match.py` 的 `play(game)`（定分级也在那里，规则不变）；联机服务器在第二个客户端入座时为每一局开会话（`main/server.py` 的 `start_session`；两个座位都是 `session/human.py` 的 `Person`），客户端的认输和答案交给会话，会话在两条事件之间看一眼有没有认输。**联机的线上协议是第 2 版**（2026-12-10，重构阶段 4g）：UTF-8 的 JSON、一帧一行，帧的读写、校验和上限只在 `net/protocol.py` 一处，桌面客户端、联机服务器、网页的网关和录线上的工具都经它，两边都不再 `eval`；客户端回来时先补上它没收到的帧，再由 `resume` 告诉它这一座位的现状。帧、上限和每一种拒绝的说法见 [`docs/ONLINE_PROTOCOL.md`](docs/ONLINE_PROTOCOL.md)。窗口和页面的接口照旧（`send_action`、`request_surrender`、`presented`、`watch`），里面改走会话；关窗口、再赛照旧调 `Game.shutdown_and_join()`——先 `force_end()`（座位当场被告知结束），再取消会话、等它收尾；引擎抛异常时会话自己收尾，窗口被告知对局结束。线程版的对局驱动（`Game.mainloop` 和玩家的线程）在重构阶段 4e（2026-12-09）删除，`main/` 里不再为对局起线程；它留下的记录 `tests/equivalence_threaded_game.json.gz` 是会话的对照（`tests/test_session.py`）；后面各批见 [`docs/plans/STAGE4_SESSION.md`](docs/plans/STAGE4_SESSION.md)。**回放文件**（`session/replay.py`，2026-12-11，重构阶段 4i）是这个座位收到的消息流：一个消息一行 JSON，第一行是头（格式的名字、版本、座位、程序的版本、消息数），可以 gzip（两个客户端存的都是 `.pbr.gz`）；桌面窗口和网页的服务器都经它存和读，程序不读 pickle，旧的 `.pkl` 用 `tools/convert_replay.py` 转换一次，没转换的打不开并说明原因。**节奏是座位自己的**（`session/play.py`，2026-12-11，重构阶段 4j）：引擎的线程不在两条消息之间停，也不等座位放完一拍；一步的消息一下子都到了座位这一头，由座位那头的播放队列（`PlayQueue`）按座位自己的速度放——一行 0.2 秒（对局日志的 `latency`），一拍等窗口说放完了，最多等这一拍的长度加一秒；队列最多 64 条，满了把等着的一次放完（战报一行不少、按次序，动画跳过），问和终局不丢。**答案从座位看到那一问起才算**（`Session.ask_shown`）：放出来之前交来的答案既不算也不留。桌面窗口的队列在 `main/client.py` 的 `Client` 里（在窗口的线程上放），网页人机对战的在 `LocalBattle`、联机的网关在 `OnlineLink`（各有一条 `Ticker` 线程计时）；联机服务器不再隔 0.2 秒发帧，远端的窗口自己隔。认输、中止、取消、崩溃的时候座位手里握着的一次放完（`Session._wind_up`）。
  - 策略 AI 的模拟（`ai/smart_ai/sim.py`）推的是它自己造出来的假设对局（假设世界由什么造，见下面"策略 AI 怎么决策"一条），也一次一个请求地推：`simulated_battle` 让流程停在出招请求上（`TurnFlow.resume()`：从对局站着的地方接手，场地、座位和回合数都是给它的），`replay_turn` 交进双方的动作，回合中途被强制的换人和倒下后的补位由 AI 的假设当场答复（每个座位一个"选谁上来"的函数），到下一个出招请求或终局为止——回合末、补位这些原来在 `play_turn` 里手写的部分没有了，都是流程自己的。先读 AI 的第二眼从第一眼的结局再复制一份往下打（复制和每个假设对局一样做：`clone_env`、`clone_player`；引擎的 `clone()` 量过贵，记在提案 7.3 节）。它不经 `Battle`：`Battle.step` 会拒掉真实座位交不出来的动作，而假设未必合法（对方被特性困住时仍可能假设它换人），流程照旧照单全收。两边交进去的动作按座位号排（0 号在前）：回合末的先后跟着它。
  - 引擎不回调对局要换人，换人都是流程的请求。Emergency Exit 的伤害可能落在任何一段效果的中间，所以 `engine/mon.py` 的 `damage` 只做记号（`to_give_way`），流程在引擎下一个停下来的地方问：招式结算完之后（多段攻击的每一段、附加效果都落在它身上）、回合末的效果之后、把它换上来的那次换人之后。规则上几处换人相遇时谁先谁后（U-turn、Roar、逃出包带）写在 `TurnFlow._exits_first`；测试在 `tests/test_engine_turn.py` 的 `EmergencyExitAsARequest` 和 `tests/test_engine_exit.py`。

  发队伍之前先定分级（`Game.give_tier`，规则在 `session/match.py` 的 `deal_tier`）会话每局都做；`SyncGame` 只在有玩家自己选队伍时做，另外两处拿到的队伍是给定的。
- **玩家**：抽象基类 `Player`（`main/player.py`，`gen_action` / `gen_switch`；座位没有自己的线程，对局都由会话驱动——线程版的对局在重构阶段 4e 删除）。实现有 `AlphaPlayer` / `BetaPlayer`（`lib/tool.py`、`lib/tool2.py`：怎么选是它们自己的，一招会做什么、够不够得着和对方的能力值问 `engine/queries.py`，经 `lib/views.py` 从观察拼出的视图；一次决策里问过的视图留着用，出了决策不留）、`RandomPlayer`、`SmartPlayer`（`ai/smart_ai`）、`GeniusPlayer`（`ai/genius_ai`，继承 `SmartPlayer`）、`NetPlayer`（`ai/neural/player.py`；训练这条线留下的网络归档在子模块 `ai/models` 里，`ai/gallery.py` 把网络的名字换成检查点的路径，见 [`docs/ai/DNN_AI.md`](docs/ai/DNN_AI.md) 第 24 节）、带教师在旁边答的影子座位 `ShadowedPlayer`（`ai/neural/shadow.py`，只在采集里用，座位写成 `shadow:<检查点>`）、往前看一回合的搜索选手 `SearchPlayer`（`ai/neural/search.py`：策略网提候选、在策略 AI 的假设世界里回放这一回合、价值网估叶子，座位写成 `search:<策略网>[+<价值网>]`，见 [`docs/ai/DNN_AI.md`](docs/ai/DNN_AI.md) 第 25 节），以及人类用的 `myPlayer`（`main/ui_player.py`）。`1p` 和 `test` 模式的电脑对手由 `main/game.py` 的 `build_ai()` 决定：不指定时用 `AI_LEVEL`（默认 `genius`），对局也可以用 `Game(mode=…, ai_level=…)` 指定；`1p` 的开局设置对话框让玩家在 `AI_LEVELS`（genius、smart、alpha、random；内置的模型库检出着时还有 `net`）里选。玩家类用 `team_tiers()` 说出自己对分级的要求（按编号指定的预置队伍，或者给随机队伍选的分级），`random_preset_team()` 从对局定下的 `team_tier` 里抽。
- **观测和动作**：所有 AI 和界面都只靠 `Game.get_state(pid)`（`main/game.py`）看对局：我方完整，对方按信息契约裁剪过（没消耗 PP 的招式、没公告的道具和特性是 `'unrevealed'`；对方睡着还剩几回合、混乱和替身的计数不给；天气、场地和对方屏幕的剩余回合按公开历史数）。看得到什么分两层，都在引擎里：`engine/observe.py` 的 `observe` 是真值裁到对局里看得见的——投影的原料，也是和投影对照的那个"真值"，`tests/test_engine_observe.py` 把它钉成"和原来一样"；`engine/project.py` 的 `project` 在它之上把对方和场地按契约改写一遍，`Game.get_state`、副本的壳和 `Battle.observe` 都答投影，自己不拼。规则、做法和"改一条裁定要动哪些测试"在 [`docs/INFORMATION_CONTRACT.md`](docs/INFORMATION_CONTRACT.md)：逐条有用例（`tests/test_engine_project.py`），强测试 `tests/test_information_boundary.py` 守着最终门槛——同一座位的公开历史和已知信息不变、只改隐藏的真值时，这个座位的观察、公开事件和模拟工厂的输入都相同。能力值和体重是问的那一刻算的（`engine.queries.stats`：按当前的能力等级、状态、特性、道具和场地，不留存在宝可梦上）；对方的 `is_pivot` 按对方在场的那一只算；能力等级、`vstatus` 和场地条件给的是副本，调用方改不到对局。待修清单第 71 条在收口那一批里关掉。动作是 `{'type': ActionType, 'item': 招式序号或队伍下标}`。校验不过时 `Player.gen_valid_action` 直接 `force_end()`，所以交出非法动作等于对局中止。什么算合法（引擎留下的限制，带原因）由 `engine/legality.py` 的 `legal()` 说；校验本身在 `engine/actions.py`（`tests/test_engine_actions.py` 留着两个校验原来的写法，新旧对照）。窗口的玩家（`UI_Player`）的换人校验留着它自己的措辞，判定相同。
- **策略 AI 怎么决策**：`SmartAI` 每次决策造一个假设世界，在里面枚举"我方动作 × 对方回应"，用真实引擎逐个回放，再用 `ai/smart_ai/evaluate.py` 的手写估值打分。假设世界只由这个座位有权知道的东西造：场地照观察说的造（`engine/turn.py` 的 `field_like`），己方是引擎替它复制的那一边（`engine/turn.py` 的 `side_of`：AI 向真实座位要的唯一一样东西），对方的队伍按它的估计拼（`FoeMon`），里面没有真实对局的任何东西。`GeniusAI` 在它上面加对手模型（`belief.py`）和性格（`temperament.py`）。有测试守着：决策期间不碰真实对局；向真实座位只读 `side_of` 读的那几个属性，其余都读那一边和观察；假设世界里够不到真实对局。观察不再说的，它说出自己假设什么（[`docs/INFORMATION_CONTRACT.md`](docs/INFORMATION_CONTRACT.md) 6.3 节，`tests/test_smart_ai_told.py`）：睡着的对方还剩几回合按它连续几次决策看见对方睡着来算（`ai/smart_ai/model.py` 的 `Memory.slept`、`sleep_left`），替身按新替身算，道具是公告说出名字的那个、说没有了就没有。AI 是按引擎的**实际行为**建模的，引擎的行为一改，AI 的模型、文档和测试可能要跟着校准。
- **大厅**：`ui/lobby.py`，`python run.py` 不带参数打开的界面（`--menu` 还是终端菜单）。它是一层薄壳，架在三样原有的东西上：对战设置对话框内嵌成"对战中心"一页（配置只有它一份，侧栏的快捷区是它的视图）、对战窗口（对局开在大厅的"我的对战"页上，可以同时开几局，各占大厅顶栏里的一个标签；导航行上的 × 只在只有一局时出现，关掉它；桌面上按原尺寸连同它左边的菜单面板放进主区域的滚动区，网页上等比缩小）、`main.client` 的三个入口（人机、联机、回放）；对战之外的游戏各有自己的仓库，作为子模块挂在 `games/` 下，在导航里有一行、在主区域有一页（`ui/games.py`，现在有 PokeShark，[`docs/LOBBY.md`](docs/LOBBY.md) 第 9 节；网页的大厅里也有同一行和同一副牌桌：`main/web_server.py` 把这张表随 `/api/config` 给页面，`web/lobby.js` 照着做行和页，游戏的页面文件和它的 WebSocket 走 `/shark/`，见 [`docs/WEB_CLIENT.md`](docs/WEB_CLIENT.md) 第 3、4 节）。它是什么、为什么这样做、改它要验证什么，见 [`docs/LOBBY.md`](docs/LOBBY.md)。
- **网页客户端**：`web/` 是对战窗口和大厅在浏览器里的版本，`ui/lobby.py`、`main/client_ui.py`、`main/client.py` 和几个对话框（登录、对战设置、消息框和选文件）的 JavaScript 移植（十个普通脚本共用一个全局 `PBE`，没有构建步骤；对战设置在 `setup.js`，大厅在 `lobby.js`，和桌面同一套设计，见"每一轮的工作流程"第 2 条）；`main/web_server.py` 只用标准库，在一个 HTTP 端口上提供页面和素材、几个接口（预置队伍的列表、队伍的预览和检查、回放的存、读和视图模型；队伍由服务器调桌面对话框同一个函数检查，页面不判规则），以及三条 WebSocket：`/ws/pve` 在本机用 `Game(mode='1p')` 替页面打人机对战，`/ws/online` 是到 `main/server.py` 的网关（校验页面发来的一切，翻成线上协议第 2 版的帧，经 `net/protocol.py`），`/shark/ws` 把大厅里对战之外的游戏的页面交给那个游戏自己的服务器对象（现在是 PokeShark 的 `SharkLink`；它的页面文件从 `/shark/` 给，同时开着的局有上限，`--max-shark`）。屏幕小于 960×560 起对战窗口和大厅各自换成手机布局（`client.css`、`lobby.css` 末尾）。对战窗口 `main/client_ui.py` 显示的文字（从状态算文字的纯函数）自重构阶段 4f-1（2026-12-09）起算在 `ui/format.py`——不导入 PyQt5；样式函数和主窗口的样式表在 `ui/styles.py`（要 `QFont`，导入 PyQt5）。一条消息里每个控件该显示什么，自重构阶段 4f-2（2026-12-09）起由 `ui/presenter.py` 的 `Presenter` 算成视图模型（普通的字典和列表，写得成 JSON，不导入 PyQt5）：窗口的 `Client_UI.update` 就是 `present`（问展示器）加 `apply`（设到控件上）。**网页自重构阶段 4h（2026-12-11）起渲染的也是这一份**：服务器（`main/web_server.py` 的 `PageView`，两条通道各挂一个）随每条 `game` 消息把视图模型（`view`）和两条消息之间用的提示语（`prompts`）给页面，带节拍的消息另带一拍之中窗口会被设到的那些状态的视图模型（`cues`，`ui/fx_plan.py` 的 `cue_states`）；`web/battle.js` 的 `apply` 把它设到控件上（`Client_UI.apply` 的移植），页面自己只留血条的状态机、场上那一只"刚换上来""刚倒下"两个标记和手机布局的几何；回放的视图模型由 `/api/replay/views` 和 `/api/replay/open` 给。`web/format.js` 只剩外观的几样（标记的 HTML、提示语的样子、血条的颜色），不再是 `ui/format.py` 的移植。界面和操作以桌面客户端为准，有意不同的地方（包括手机上的排法）记在 [`docs/WEB_CLIENT.md`](docs/WEB_CLIENT.md)。
- **对战动画**：对局的事件由 `main/beats.py` 整理成"节拍"交给要动画的座位，座位那头的播放队列等窗口说放完了才放下一条（`Client.presented`、页面的 `presented`；2026-12-11 重构阶段 4j 之前是对局自己在这里等，`BattleLog.watch` 现在只管把节拍交给导演）；引擎不知道有动画这回事。窗口那一头，桌面是 `ui/fx_player.py`（出字、HP 条、放完了告诉对局；场地右上角的 Animate、Sound、Speed 三个图标按钮）和 `ui/fx_stage.py`（盖在背景上的自绘控件），网页是 `web/fx.js`（画布）和 `web/gif.js`。时间排布和几何在 `ui/fx_plan.py`，是 `web/fx.js` 里同名函数的移植：`tests/test_ui_fx_plan.py`（要 `node`）拿两边的算法在同一批输入上逐项对账。一拍之中窗口在哪些提示点被设置，自重构阶段 4h（2026-12-11）起也写在这里（`cue_states`：页面播放器原先自己的规矩），服务器照它给页面算那些状态的视图模型，`tests/test_ui_fx.py` 拿桌面的播放器实测对照。素材（`resource/assets/fx/`）由 `tools/anim_import.py` 从 The Gen 9 Move Animation Project 导入。联机不播。有意不一样的几处记在 [`docs/WEB_CLIENT.md`](docs/WEB_CLIENT.md) 第 4 节，来龙去脉在 [`docs/plans/BATTLE_ANIMATION.md`](docs/plans/BATTLE_ANIMATION.md)。
- **数据**：`data/pokedex.py`（`pokedex`）、`data/moves.py`（`Moves`）、`data/moveset.py`（使用率统计，AI 猜配招用）。规则层用的两张名字表 `data/abilities.py`、`data/items.py`（编号、名字、引入的世代）是 `tools/make_name_tables.py` 从 Pokémon Showdown 的数据（npm 包 `@pkmn/sim` 0.11.0）生成的，引擎今天不读；`data/dex.py` 把编号和名字对起来（`id_of`、`name_of`、`of_the_generation`）。`team/NNN_说明.txt`（编号 001–501，180 空缺；001–051 和 152 是项目原有队伍，其余来自外部队伍集，一个源文件一套：OU 源编号 = 仓库编号 − 51，Ubers 源编号 = 仓库编号 − 152，UU 源编号 = 仓库编号 − 391。源数据里重复的队伍照留：UU 的 110 套里有 12 套和另一套是同一支队伍）是 Showdown 导出格式的预置队伍，由 `lib/read_team.py` 按编号前缀解析，`read_team(tid=0)` 在全部预置队伍里随机抽，`read_team(tid=0, tier=…)` 只在一个分级里抽；解析前会规范化文本（去行尾空格、剥昵称、丢引擎用不到的元数据行，Nature/IVs 两种顺序都认），然后做数据层面的合法性检查（EV/IV 上限、真实性格或留空、图鉴里该物种及其形态带得起的特性）。
- **分级**：每套预置队伍按编号属于一个分级（`lib/read_team.py` 的 `PRESET_TIERS`：001–152 是 OU，153–391 是 Ubers，392–501 是 UU）。分级跟的是队伍集，没有对照禁用表（待修清单第 90 条）。一局只用一个分级，双方的随机队伍都从它里面抽。发队伍之前 `Game.give_tier` 定分级：有人按编号指定了预置队伍，就用那套队伍的分级；否则用设置对话框里选的；都没有就随机抽一个。工具里随机配两队也是同一分级（`pool_of_one_tier`），只给一个分级的队伍时，配出来的对局和以前逐局相同。联机时队伍串带着分级（`RANDOM|分级`、`TEXT|分级|base64`），服务器照同一条规则给对局定分级；服务器配对本身不按分级（待修清单第 89 条）。自己放进 `team/` 的队伍文件，编号不在这三段里就不属于任何分级：按编号能加载，但不在对话框任何分级的列表里，工具的随机配对也不用它。

## 每一轮的工作流程

一轮从用户提出一个任务开始：动手前 → 实现 → 阶段验收 → 固定成果、更新记录、收尾 → 交付 Checkpoint。提交、推送、开 PR 按已有用户授权另行执行；最终合并前补齐最终验收和 PR 记录。简单任务直接完成；分阶段任务按所选模式继续或等待用户授权。一句话：**限定范围 → 实现核心 → 定向验证 → 固定 Checkpoint → 阶段交付 → 用户验收 → 后续完善。** 下面是必须遵守的骨架，格式和细则在 [`docs/agent_docs/WORKFLOW.md`](docs/agent_docs/WORKFLOW.md)，阶段、预算和停止条件的细则在 [`docs/agent_docs/DELIVERY.md`](docs/agent_docs/DELIVERY.md)。

1. **范围**：只做本轮要求的事。没有用户的授权，不加额外的功能，不重构无关的模块，不修不阻塞的历史问题，不提前做后面的需求，也不因为测试失败自己把任务做大。待修清单里的问题不要顺手修。
2. **界面改动两边同步**：大厅、对战窗口、对战设置、登录在桌面（PyQt5）和网页（`web/`）各有一份，一份是另一份的移植。正式交付时两边一起完成、进同一个 PR，不记进待修清单往后推；阶段预览允许先做一边，但须披露另一边的缺项和后续阶段；有意不同的地方只记在 [`docs/WEB_CLIENT.md`](docs/WEB_CLIENT.md) 第 4 节。网页还要能在手机上正常使用。细则见 [`docs/agent_docs/WORKFLOW.md`](docs/agent_docs/WORKFLOW.md) 2.1，验收见 [`docs/agent_docs/ACCEPTANCE.md`](docs/agent_docs/ACCEPTANCE.md) 5.8。
3. **分阶段**：简单的任务（一个修复、一处小改、一份文档）直接做完，不拆阶段。其余的任务动手前先定阶段，每个阶段写下目标、改动范围、必要的测试、验收标准和停止条件；默认每做完一个阶段就交付一个 Checkpoint、结束这一轮，等用户授权。用户点名了模式的照点名的来："先给我看看"是只做核心，看完再说；"一次做完"是连着做完已经定下的阶段。到了验收标准就停，不因为还能优化、还能加测试、发现了无关的问题、后面的阶段没做完而接着改。细则见 [`docs/agent_docs/DELIVERY.md`](docs/agent_docs/DELIVERY.md)。
4. **提交和 PR**：改动提交在自己的分支上，经 PR 进 `master`，由用户 squash merge：一个功能更新点一个 PR，合并后历史里是一个提交，不直接往 `master` 上提交。用户说 commit 才提交，说 push 才推送，说开 PR 才开 PR。只 `git add` 本轮自己的具体路径，不要 `git add -A`：`.gitignore` 挡住了构建产物和运行时留下的文件，它没料到的文件挡不住，一次全加进去可能还是很大。互不相关的改动各开一个 PR；本次引入的回归随主改动修复；修 bug 的 PR 带上适用的回归测试。修复授权不包含提交、推送、开 PR 或合并授权。
5. **更新日志**（[`docs/CHANGELOG.md`](docs/CHANGELOG.md)）：本轮每一个 PR，不论是修复、小功能还是局部重写，合并之前都要记一条，按 PR 编号分组，和改动进同一个 PR。
6. **顺带发现的问题**（不属于本轮任务的 bug、文档错误、坏掉的工具）：先定级，再决定现在修不修。不要顺手改掉，也不要只在汇报里提一句就算了。
   - 挡住本阶段的：在本阶段范围和预算内修复、验证，不额外等修复许可；Git 操作仍按已有授权办理。超出范围或修不好时标 BLOCKED。本次引入且违反阶段标准的缺陷在本阶段解决，违反最终标准的在 READY 前解决，不能靠记 Backlog 宣称完成。
   - 不挡且超出范围的：在 Checkpoint 里披露，可以问用户是否另行修复，不因此推迟交付。
     - 要修：按 WORKFLOW 第 3 节组织独立改动和适用的回归验证；获准开 PR 后记更新日志。
     - 不修、没答复、没法问（后台运行）：本轮结束前写进 [`docs/PENDING_ISSUES.md`](docs/PENDING_ISSUES.md)，带上级别和来源，不等下一轮补记。
   - 待修清单是记录，不是执行队列：修哪几条由用户定，这一轮结束后没有授权就不去动它。级别的定法见 [`docs/agent_docs/DELIVERY.md`](docs/agent_docs/DELIVERY.md) 第 5 节。
7. **只调研、只规划、没有落成代码**：结论和下一步写进 [`docs/plans/`](docs/plans/)（新文件，或者更新已有的），在 [`docs/README.md`](docs/README.md) 登记。调研、方案、实现在同一轮完成的不用进 plans。
8. **实现之后要删**：
   - 修掉了待修清单里的一条：从 `PENDING_ISSUES.md` 删掉这一条，在更新日志里注明原编号。
   - 方案全部实现：把需要长期保留的内容（最终设计、用法）落到正式文档，删掉方案文件，改掉引用它的链接。只实现了一部分的留在 plans，更新状态和下一步。
9. **里程碑**（[`docs/MILESTONES.md`](docs/MILESTONES.md)）：新的体系或完整的功能块达到可用、全项目级的重构，在更新日志之外另记一条。单个修复、小功能、文档改动不算。
10. **验收**：见下一节。
11. **预算**：一个问题第 3 次修复验证仍失败，或者一个阶段第 3 轮测试—修复后仍未通过门禁，就停下（包含定向和全量测试；计数定义见 DELIVERY 第 7 节）：不再开新的修改，交出最近一个稳定的 Checkpoint，说明卡在哪、试过什么、还剩什么风险、建议下一步。不靠给任务改名、拆分同一个问题、不停地开子任务来绕开预算。高风险的改动不降低验证门禁；预算不足就披露未完成项并停止，不自动无限延长。
12. **Checkpoint**：交付和汇报用 [`docs/agent_docs/DELIVERY.md`](docs/agent_docs/DELIVERY.md) 第 9 节的模板。状态是 PREVIEW、REVIEW、READY、BLOCKED 之一，写明已完成、代码状态、怎么运行、跑了什么和实际结果、没做的验证、已知问题、延后的事项。分别报告测试通过、失败、错误、跳过数量及原因；必要测试跳过、必要人工验收待完成时不标 READY。工作区成果按第 9 节保存可恢复快照，不能仅用分支名代替。PREVIEW、REVIEW、BLOCKED 不说成可以合并。
13. **收尾**：清掉本轮产生的临时文件；新增的文档登记进 `docs/README.md`。文档里只有根 README 和本文件放在根目录，其余都在 `docs/` 下。

## 验收：等价，并且按改动的规模来

细则在 [`docs/agent_docs/ACCEPTANCE.md`](docs/agent_docs/ACCEPTANCE.md)。下表是最终合并门禁；PREVIEW、REVIEW 按事先约定的阶段门禁交付，READY 才要求完成全部适用验收。规则职责和冲突处理以 [`WORKFLOW.md`](docs/agent_docs/WORKFLOW.md) 第 1 节为准。

- **重构和优化不改变行为。** 除了事先声明的差异，改动后的每一项效果都要和改动前一致：对局的过程和结果、观测、合法动作、AI 的决策和评分、命令行的输出。修 bug、加功能就是"声明的差异"，要有测试守住。没声明的差异一律算没通过。
- **规模决定验证量。** 动手前先定级别，拿不准按高一级算：

| 级别 | 改动 | 测试 | 等价证据 | 冒烟 |
|---|---|---|---|---|
| L0 | 只动文档、注释 | 不跑 | 不用 | 文档里的链接和命令 |
| L1 | 局部小改、不动接口：一个修复、一个小功能点、一处函数内的重写 | 新用例（改动前跑应当失败），加所在领域的测试模块 | 新用例和已有的测试 | 冒烟 1；动了引擎或 AI，加冒烟 2 的第一条 |
| L2 | 模块内的重构、接口有变化、一组相关改动 | 全部 | 改动前后各录一份确定性语料，逐局比对 | 冒烟 1、2 |
| L3 | 跨模块重构、新体系、改对局流程或观测 / 动作格式、以提速为目的的优化 | 全部 | 同 L2 并加大，加比 AI 的决策和评分；优化给新旧实测 | 冒烟 1、2、3 |

- **基线在改动之前录。** 已经改了一半的，从基线提交导出一份干净副本来录。比对之前先写下允许出现哪些差异、为什么。
- **测试的去留**：feature 的测试、守住修复的回归测试、给重构兜底的特征测试，进 `tests/` 长期保留。为了验收临时写的复现脚本、探针、新旧对照的输出，验收完就删。
- **什么时候跑。** 实现的过程中只跑定向的测试（新用例和所在领域的模块），不要每改一小处就跑一遍全部；阶段交付前通过阶段门禁，READY 前完成这一级的最终合并门禁；跨阶段复用未受代码、依赖、数据、配置及环境变化影响的证据，注明依据。失败了先定位原因，修掉，再跑直接相关的那些：已经通过、后面的修改又碰不到的不用重跑，动了引擎这种谁都依赖的模块就都算碰到了。不删、不弱化、不绕过有效的测试来换通过。
- **汇报就是 Checkpoint**（[`docs/agent_docs/DELIVERY.md`](docs/agent_docs/DELIVERY.md) 第 9 节）：写明这一轮是哪一级、什么状态，跑了什么、结果如何；没验证的部分直说。

## 容易踩的坑

- **随机数和时钟**：引擎从对局的场地取随机数（`Env.rng`）、经场地报告（`Env.outlet`）；不给的话就是模块级的 `random` 和 `print`，竞技场和会话打的对局都是这样。要让一局可复现，引擎和玩家都得播种；`ai/neural/env.py` 的 `BattleEnv` 给自己那一局单独的发生器，已经做好。策略 AI 的采样数会随墙钟时间缩减，测试和对照里要把 `ai.time_budget` 设成 `float('inf')`，否则机器一忙结果就变。
- **开局定分级不能再抽随机数**：队伍给定的对局（竞技场、采集、录下来要重放的对局）在发队伍之前不能多抽随机数，否则引擎全局的随机序列整体后移，逐局对不上。`SyncGame.run` 只在有玩家自己选队伍时才调 `Game.give_tier`，`pool_of_one_tier` 对只有一个分级的队伍池原样返回。
- **基准有噪声**：`ai/arena.py` 不是逐局可复现的。每 80 局的胜率标准误约 ±5.6 个百分点，小于 10 个百分点的差别不下结论。机器忙时计时不可信。
- **规则问题**以 Pokémon Showdown 的实现和神奇宝贝百科为准。下结论之前回代码核对：引擎比的是数据里的 `name` 字段（`Freeze-Dry` 带连字符），招式名、特性名要照抄；属性相性查 `lib.functions.Attr_Mat`，别凭记忆。
- **同一份逻辑有多处副本**：旧 AI 不再留自己的一份伤害公式和相性表，问 `engine/queries.py`；原来的写法留在 `tests/old_ai_scoring.py`，和现在的评分之间声明的差异由 `tests/test_old_ai_queries.py` 逐类对上，引擎的规则变了、旧 AI 的评分跟着变时那里会报出没声明的差异。界面的逻辑在桌面和 `web/` 各有一份：大厅（`ui/lobby.py`、`web/lobby.js`）、对话框（`main/team_selection.py`、`web/setup.js`、`web/dialogs.js`）和动画的画法（`ui/fx_*.py`、`web/fx.js`）是移植关系，改了桌面显示什么、对话框问什么，网页要跟着改，反过来也一样，进同一个 PR（"每一轮的工作流程"第 2 条）。对战窗口显示什么自重构阶段 4h（2026-12-11）起只有一份：措辞在 `ui/format.py`，一条消息的视图模型在 `ui/presenter.py`，桌面窗口问自己的展示器，网页收服务器算好的（`main/web_server.py` 的 `PageView`）——改了这里的措辞或规则，两个窗口一起变，`tests/test_ui_presenter.py` 的夹具（`tests/presenter_*.json.gz`、`tests/wording_cases.json.gz`）要重录并说明原因；页面留着自己的一份的只有血条的状态机、场上那一只"刚换上来""刚倒下"两个标记和手机布局的几何。`tests/test_web_client_js.py` 只守得住不碰浏览器的那部分（服务器那一头在 `tests/test_web_server.py` 的 `PageViewTests`），两个窗口对同一批消息显示得一样由 `tools/ui_dump.py` 守（[`docs/plans/EQUIVALENCE_TOOL.md`](docs/plans/EQUIVALENCE_TOOL.md) 5.1 节），网页的观感和操作要另外在浏览器里看，桌面尺寸和手机尺寸都看。改一处要看另外几处。对战动画在 `ui/fx_*.py` 和 `web/fx.js` 各有一份（前者是后者的移植）：改了一边的排布、几何或者哪一帧画什么，另一边跟着改；算法上的不同 `tests/test_ui_fx_plan.py` 报得出，画法上的不同要两端各自对着截图看。对战之外的游戏在桌面是 `ui/games.py` 的一张表（行、页、在不在）；网页的大厅不另抄这张表：`main/web_server.py` 把它随 `/api/config` 给页面，`web/lobby.js` 照着现做行和页（`games`、`pageHead`）。游戏自己的页面文件和 WebSocket 从 `/shark/` 走，地址和文件名服务器和页面脚本各写了一份（`SHARK_WS`、`SHARK_FILES`；文件名另有 `ui/games.py` 的 `POKESHARK_PAGE_FILES`），再接一个游戏时三处一起改。游戏在大厅的网页里自己管自己页面上的样子（`web/lobby.css` 对按钮的重置在那一页里撤回），挂上去的大小由那个游戏自己的样式表说（[`docs/WEB_CLIENT.md`](docs/WEB_CLIENT.md) 第 4 节）。
- **`Game.get_state` 答的是投影，真值在 `observe`**：对方的计数、道具、特性、体重和场地的剩余回合都按 [`docs/INFORMATION_CONTRACT.md`](docs/INFORMATION_CONTRACT.md) 给（`engine/project.py`）。要藏什么、要多公开什么，只在 `project` 里改：`observe` 是真值，不是出口。改一条裁定是要声明的差异——先写下允许哪些差异，再动代码；钉着现状的六个测试模块跟着改（只改那一处，契约第 7 节列了是哪六个）。观察仍是快照：能力值和体重是问的那一刻算的，对方的 `is_pivot` 按对方在场的那一只算，能力等级、`vstatus` 和场地条件给的是副本；引擎留在宝可梦上的 `Atk` 等还是上一次 `calc_stat()` 的，只有引擎自己读。真实对局里自己也不知道的东西——我方的睡眠回合、混乱计数、还没发生的畏缩——这一版照旧给了我方（待修清单第 136 条）。
- **预置队伍**：`*-Gmax` 形态的体重是 0，按体重算威力的招式会除零（待修清单第 3 条）；八种专属 Z 石不在引擎的 Z 石表里，带它们的队伍（37、138 号等）Z 招式永远点不出来（待修清单第 82 条）；Thick Club、Soul Dew、Bright Powder、Weakness Policy、Power Herb 五种道具在引擎里没有任何效果（待修清单第 84 条）；ubers 预置里有 Primal/Necrozma 形态，形态条目自带对应数值可以直接打，但原初回归/Ultra Burst 没有机制，宝珠和 Ultranecrozium Z 是死道具。
- **多进程的长任务**用 `ai/league.py` 的 `run_jobs`，不要用 `multiprocessing.Pool.map`：工作进程一旦退出，`map` 会永远等下去。

## 共用的机器和工作区

这台机器上同时有用户的其他会话和长任务在跑，同一个工作区也可能有别的会话在改。

- 动手前先看 `git status`（包括暂存区）和目录现状，别按记忆里的布局干活。别的会话正在写的文件，等它停笔再挪动。
- 不用 `git stash`、`git checkout -- <文件>`、`git reset --hard` 这类会动到别人改动的命令。要看改动前的代码，导出一份：`git archive <提交> | tar -x -C <临时目录>`。
- 只结束自己启动的进程。自己的后台任务在跑的时候，别改它导入的模块。
- 交付了 Checkpoint、这一轮停下来之后，不再改这份工作区，留给用户验收。用户授权在旁边接着往下做的，用独立工作树或目录；只切换分支不能隔离未提交改动。Complete 模式先保存每个阶段的恢复依据，再继续已授权阶段。
