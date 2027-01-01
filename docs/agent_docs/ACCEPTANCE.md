# 验收：等价性，以及按改动的规模来

一个改动达到最终合并门禁要证明什么，取决于它是什么、有多大。[`CLAUDE.md`](../../CLAUDE.md) 里是摘要，这里是技术细则。证明到这一级要求的程度就够了：最小充分，按风险来；阶段门禁、什么时候跑、跑几次、修几轮之后该停，在 [`DELIVERY.md`](DELIVERY.md) 第 3、6、7 节。规则职责和冲突处理见 [`WORKFLOW.md`](WORKFLOW.md) 第 1 节。

## 1. 要证明的三件事

1. **行为等价。** 重构、优化、重写不改行为：除了事先声明的差异，改动后的每一项效果都和改动前一样。
2. **有意的改变被测试守住。** 修 bug、加功能都是"声明的差异"：有测试写明新的行为，而且这些测试在改动之前的代码上是失败的。
3. **没有碰坏别的。** 跑和改动规模相称的测试和冒烟。

没声明的差异一律算没通过，哪怕它看起来是改进。那是要先告诉用户的事（[`WORKFLOW.md`](WORKFLOW.md) 第 6 节）。

动手之前先跑一遍这次要用到的测试，知道基线：本来就不绿的，不算这次改动弄坏的，但要在汇报里说，也不为了全绿去改无关的代码。汇报里测试的范围照实写：跑了哪些，结果如何，哪些没跑；局部的通过不说成全量通过，有失败的套件不说成全部通过。

运行时兼容和验收环境统一为 **Python 3.12.x**。开工时核实完整版本、解释器路径及本轮所需依赖；用其他版本跑出的结果只能补充说明，不能替代 3.12 验收。本文的耗时和历史实验结果保留原始测量背景；旧解释器上的结果不代表已在 3.12 上复验，已有 3.12 验证记录仍按其代码版本和环境范围解读。

## 2. "效果"指什么

一次改动只涉及其中几项。动手前想清楚这一次要保证哪几项，汇报时逐项交代。

| 效果 | 从哪里看 | 谁依赖它 |
|---|---|---|
| 对局的过程和结果 | 每一步的事件（`BattleEnv.events`，也就是战报文本）、胜负、回合数 | 所有使用方、回放 |
| 观测 | `Game.get_state(pid)` 的返回值 | 所有 AI、界面、编码器 `ai/neural/encode.py` |
| 合法动作 | `move_mask`、`z_mask`、`can_switch`，`BattleEnv.action_mask` | 玩家类、编码器、界面按钮 |
| AI 的决策和评分 | `ai.last_report`：选了什么、每个候选的评分、估值 | 游戏、基准、采集 `ai/neural/collect.py` |
| 对外接口 | `Player` 的 `gen_action` / `gen_switch`，`build_ai()` 和 `AI_LEVEL` 的取值，命令行的参数和输出格式，环境变量 `POKE_RL_MODEL`，录下的对局文件 | 界面、联机、工具、文档里的命令 |
| 性能 | 引擎吞吐（回合 / 秒），每个决策的耗时 | 基准、训练、游戏里的思考时间 |
| 界面和联机 | 出招、换人、认输、回放、登录、断线重连 | 用户 |

## 3. 分级

| 级别 | 是什么 | 例子 |
|---|---|---|
| **L0** | 只动文档、注释、docstring，不影响运行 | 改文档，写方案，记日志，改注释 |
| **L1** | 局部的小改，行为变化的点明确，不动任何接口 | 一个 bug 修复；一个小功能点；AI 的一个参数或一处启发式；工具的一个选项；一个函数内部的局部重写 |
| **L2** | 模块内的重构，或者接口有变化，或者一组相关的改动 | 改一个模块的结构但不改行为；`get_state` 加字段；命令行的参数或输出变了；新的玩家类、工具；数据表的改动 |
| **L3** | 跨模块的重构或新体系，或者改了大家共用的流程和格式 | 改对局流程、观测格式、动作格式、`Player` 基类；照 [`../plans/ARCHITECTURE_PROPOSAL.md`](../plans/ARCHITECTURE_PROPOSAL.md) 重构；以提速为目的的优化；引擎规则的大面积调整 |

- 级别看的是改动的性质和范围，不只是改了多少行、在哪个文件。改 `engine/turn.py` 里的对局流程是 L3；在同一个函数里修一个明确的 bug 是 L1。
- 拿不准就按高一级算。
- 一个 PR 里混了几种，按最高的算；或者拆成几个 PR。

## 4. 每一级要做什么

下面是对应等级的最终合并门禁。PREVIEW、REVIEW 按开工时写明的阶段门禁交付，列清尚未完成的最终验收；READY 必须完成本节及适用专项要求。高风险的必要安全和数据完整性验证不能留到后面。实现过程中只跑定向测试；跨阶段可复用代码、依赖、数据、配置和环境均未受影响的已通过证据，记录其依据，不因阶段切换重复全套（[`DELIVERY.md`](DELIVERY.md) 第 6 节）。

测试成功退出不等于覆盖完整：分别报告通过、失败、错误、跳过数量和跳过原因。缺 torch、node、Qt 等导致必要用例跳过时，该验证尚未完成；无关用例不适用时记录理由。必要人工验收待用户操作时标 PREVIEW/REVIEW，注明待验收；未完成必要验证不能标 READY。历史失败只有在来源、影响已说明且符合预先约定的门禁时才可接受，不能称全量通过。

**全量回归由 CI 把关（2026-12-14 起）：** 每个代码 PR 和每次 `master` 推送都在 GitHub Actions 上按 [`tools/test_groups.py`](../../tools/test_groups.py) 的 8 个分组并行跑全部单元测试（纯文档 PR 跑 [`tools/check_docs.py`](../../tools/check_docs.py)），两条路径都汇总到固定名称的检查 `tests`——它经 Actions Jobs API 核对全部分片真实运行且成功，缺分片、缺依赖、缺子模块、用例失败都会令它变红（正反例验证记录见 [`plans/TESTS_OVERHAUL.md`](../plans/TESTS_OVERHAUL.md) 第 2.4 节）。`tests` 已设为 `master` 的分支保护必过检查，它不绿时 PR 不能合并。另有每日定时运行（UTC 18:30）在 `master` 上照跑同一全量矩阵，作为 flaky 哨兵；定时运行走 push 同一条全量路径，不涉文档路径。因此：实现过程照旧只跑定向测试；下表 L2、L3 的"全部测试"由 CI 在 PR 上跑齐（`tests` 必过）来承担，本机不重复全量；等价性证据（第 5 节）、冒烟和变异检查仍按级别在本机做。

### L0：文档、注释

- 不跑测试。
- 改过的文档里，相对链接都要通；新写进文档的命令至少跑一次；写进去的事实（函数名、路径、行为）回代码核对过。

### L1：局部小改

- **测试**：给这个改动写用例。修复和功能的用例在改动之前的代码上跑应当失败，改完之后通过。然后把所在领域的测试模块整个跑一遍。
- **等价证据**：新用例和领域内已有的测试。
- **冒烟**：冒烟 1。动了引擎或 AI 的，加冒烟 2 的第一条。

### L2：模块内的重构、接口变化、一组相关改动

- **测试**：全部测试。动了引擎的没有例外，策略 AI 和训练环境都建在引擎上。只动了一个自带测试的工具，跑那个工具的测试类就够。
- **等价证据**：改动前后各录一份确定性语料，逐局比对（第 5 节）。纯修复、纯新功能的改动也跑一次，确认差异只落在声明过的范围里。
- **冒烟**：冒烟 1、2。
- **接口变了**：改掉依赖它的地方和文档（`docs/ai/`、README、待修清单里引用它的条目）。

### L3：跨模块重构、新体系、以提速为目的的优化

- **动手之前**把验收口径写下来，放在本轮的方案里或者汇报里：等价指什么，哪些差异是这次要的，语料多大，跑哪些冒烟。
- **基线在改代码之前录好**（第 5 节）。
- **测试**：全部测试。重构之前先给要动的那段行为写特征测试：现在是什么样就断言什么样，重构之后必须原样通过。
- **等价证据**：第 5 节的全部。引擎的语料加大，另外比 AI 的决策和评分，两个对局驱动（训练环境和会话；线程版与策略 AI 的模拟层已删）之间保持一致。
- **优化**：另外给出新旧的实测数字（第 6 节）。
- **冒烟**：冒烟 1、2、3。动了界面或联机的，请用户在界面上过一遍。
- **关键的修复做变异检查**：把修复逐项撤掉，确认对应用例会失败。

## 5. 等价性怎么证明

### 5.1 基线在改动之前录

基线必须是改动之前的代码。已经改了一半也没关系：从基线提交导出一份干净的副本，在副本的根目录里录。

```bash
mkdir -p <临时目录>/base && git archive <基线提交> | tar -x -C <临时目录>/base
```

不要用 `git stash` 去拿旧代码，工作区里可能有别人的改动。

### 5.2 先写差异白名单

比对之前，写下这次允许出现哪些差异、为什么：

- 纯重构、纯优化：白名单是空的，语料必须逐局相同。
- 带着修复或新功能：写下哪些情况会不同。比如"用了 Rage 的对局，从用出那一招起伤害不同"。
- 改信息契约的一条裁定（多公开一样、少公开一样、换一种填法）：白名单按 [`../INFORMATION_CONTRACT.md`](../INFORMATION_CONTRACT.md) 第 7 节写。每一类差异都要对得上那条裁定说的"给什么"；属于裁定的某一类、却不是那条规则给的那个数，也算没声明（收口那一批的比较工具逐个值这样查：`as_declared`）。读观察的 AI 的决策和评分跟着变的，按 5.4 节写明白：每一个不同的决策都要站在这个座位读过声明差异的地方，或者它更早读过的地方。

比对出差异之后逐类对照，每一类都要能在白名单里找到原因。对不上的就是没声明的行为变化：要么是 bug，要么得先告诉用户。

### 5.3 引擎：确定性语料

`ai/neural/env.py` 的 `BattleEnv` 给定队伍、种子和动作序列就完全确定，换进程、换工作进程数都一样。`ai/neural/collect.py` 用它录对局，每局存下动作序列、种子、队伍和结果。

基线在副本里录，改动后在仓库里录，用同样的命令。`--save` 的文件已存在时会接着跑而不是重录，所以每次用新的文件名。

```bash
# 随机队伍、随机动作：面最广
python ai/neural/collect.py --seats RandomPlayer,RandomPlayer --games 2000 --seed 2026 --workers 4 --save <临时目录>/before.jsonl --check 0
# 旧 AI 当双方：它读观测，观测变了它的动作就会变
python ai/neural/collect.py --seats AlphaPlayer,AlphaPlayer --games 2000 --seed 2026 --workers 4 --save <临时目录>/before-alpha.jsonl --check 0
```

比对按**局号**，也就是每行 JSON 开头的编号，不能按行位置：文件是按完成顺序追加的，两次运行的行序不同。

```bash
python - <改动前的文件> <改动后的文件> <<'EOF'
import json, sys
load = lambda path: dict(json.loads(line) for line in open(path, encoding='utf-8'))
a, b = load(sys.argv[1]), load(sys.argv[2])
assert set(a) == set(b), 'the two files do not hold the same games'
bad = sorted(i for i in a if any(a[i].get(f) != b[i].get(f) for f in ('trace', 'winner', 'rounds', 'outcome')))
print('%d games, %d differ%s' % (len(a), len(bad), '' if not bad else ': ' + ', '.join(str(i) for i in bad[:20])))
EOF
```

- 2026-11-29 实测：一份 2000 局的语料录一次要 10 秒左右；同一份代码录两次 0 局不同，换一个种子 300 局全部报出不同。
- 已知问题会让固定的一些局每次都一样地出问题（例如待修清单里标了种子可复现的条目）。基线和改动后都一样，就不算差异。（原写的第 2 条混乱自击崩溃已由 #17 修掉，待修清单里不再有已知的引擎崩溃条目。）
- 这套做法比的是动作序列和结果。让对局走向改变的改动它抓得住；观测里不影响动作的字段、战报文本变了，它看不见，差异出现之后也只告诉你"第几局不同"，定位原因要靠手工。
- 逐步比对观测、事件、动作掩码和文本，并报出第一处差异的工具是 `tools/equivalence.py`，说明在 [`../plans/EQUIVALENCE_TOOL.md`](../plans/EQUIVALENCE_TOOL.md)。动了引擎、AI 或对局流程的改动（L2 起）用它；上面 `collect.py` 的做法留给只要动作序列和结果的快速检查。

    ```bash
    # 改动之前，在干净的副本里；改动之后，在仓库里跑第二条
    python tools/equivalence.py record --ai AlphaPlayer --games 2000 --seed 2026 --mirror --out <临时目录>/before.jsonl.gz
    python tools/equivalence.py verify <临时目录>/before.jsonl.gz
    python tools/equivalence.py record --scenarios tests/equivalence_scenarios.json --out <临时目录>/before-scenarios.jsonl.gz
    ```

    第一处不同的局号、决策点（回合、种类、座位）和字段路径会打印出来（`$.points[12].obs.foe_team.pkms[0].hp: recorded 251, played 238`），退出码 0 相同、1 有差异、2 出错。记录只录一次、不覆盖；`--known <规则.json>` 登记一次规则修复事先声明的差异。
- **规则语料**（2026-12-11，架构重构阶段 5 的 5a 起）：`tests/equivalence_rules.json.gz` 里 562 局照脚本打的对局，预置队伍带着、规则代码按名字比较到的每个招式、特性和道具都有对局（[`../plans/EQUIVALENCE_TOOL.md`](../plans/EQUIVALENCE_TOOL.md) 6.1 节）。`tests/test_rules_corpus.py` 在全套里把它们打一遍，和录下的结果逐行比（怎么结束、每一行战报、每个决策点双方看到的）：动了引擎规则的改动在这里就报出哪一行变了，不用另外录。结构批次里它必须原样通过；规则修复有自己的 PR，改了之后用 `tools/rule_corpus.py --expected` 重做对照的结果，仓库外的那一份记录不覆盖。它只配了预置队伍带着的名字：预置队伍里没有的（Moody、Nightmare 这些）没有对局。

### 5.4 AI：决策和评分

- 策略 AI 和先读 AI 的决定受墙钟影响。对照时固定种子，并把 `ai.time_budget` 设成 `float('inf')`。竞技场和采集的命令行没有这个开关，写在临时脚本里。
- L1、L2：`tests/test_smart_ai.py`、`tests/test_genius_ai.py`、`tests/test_genius_styles.py` 里的场景测试就是现成的"黄金决策"，同一局面该不该读、信念怎么变。改了决策逻辑，这些必须原样通过；有意改变的，改测试并在更新日志里写明。
- L3：改动之前另外录一批。用工具录（它把时间预算设成无限、采样数固定）：`python tools/equivalence.py record --mode ai --ai SmartPlayer --samples default --games 20 --out <临时目录>/before-ai.jsonl.gz`，改动后 `verify` 同一个文件，默认按录时的模式让 AI 重新决策，逐点比较选择、候选和评分；`GeniusPlayer`、`GeniusPlayer@gambler` 这类写法同理。自己写临时脚本的话：固定种子、无限时间预算下打若干局，把每个决策点的 `ai.last_report` 存下来，改动后重放比对。
- 强弱变了不属于等价问题，但要在汇报里说。跑一次基准（`ai/arena.py`），差别小于 10 个百分点不下结论。

### 5.5 对局流程：一份流程，两种驱动

一个回合怎么走只写在 `engine/turn.py` 的 `TurnFlow` 里：显式的状态机，停在每一个要人决策的地方，任一时刻可以 `clone()`。两种驱动走的都是它，所以改了它就是动了所有的对局：

- `BattleEnv`（`ai/neural/env.py`）一次一个请求地驱动它；竞技场的 `SyncGame`（`ai/arena.py`）打在 `BattleEnv` 上，`tests/test_arena.py` 守着它没有自己的一份。
- 线程版的 `Game.mainloop`（`session/game.py`，线程加轮询）2026-12-09 重构阶段 4e 删除（4d 之后没有使用方，联机的对局是最后一个）。它打出来的对局——11 个固定场景、两轮之间认输的那一局、9 个界面样本（带不带动画各一份）、`tools/wire.py` 的 `short` 所对照的那一局——录在 `tests/equivalence_threaded_game.json.gz`；它曾是会话的对照，2026-12-14（PR #153）起只作 `tools/wire.py` 的 `short` 对照，会话侧由活的对局逐点对比接住（`tools/equivalence.py` 里没有 `play_threaded`）。
- `Session`（`session/session.py`，重构阶段 4 的会话）也一次一个请求地驱动它：2026-12-08（阶段 4 的 4c）起，这一台机器上的对局（桌面的人机和本地双人、网页的人机、终端的 AI 对 AI）都由它驱动，入口是 `session/match.py` 的 `play`；2026-12-08（4d）起联机服务器的对局也由它驱动（`net/server.py` 的 `start_session`，第二个客户端入座的时候）。答案带着它回答的那一问的编号，按到达的次序交给 `Battle.step`（2026-12-10 的 4g 之前服务器的客户端除外：那时的线上协议不带编号，`session/human.py` 的 `Unnumbered` 把答案算在座位当前被问的那一问上，没被问时来的、同一问的第二个留给下一问；4g 起线上的协议是第 2 版，服务器的座位也是 `Person`，`Unnumbered` 删除）。`tests/test_session.py` 守着它和线程版留下的记录逐条相同（固定场景和 9 个界面样本，每个座位的消息流），以及使用方看得到的事：开一局、关一局、引擎抛异常、认输和取消、定分级；`tests/test_server_session.py` 守着服务器在会话上的对局（真的 `Server` 和桌面客户端的那套协议：认输落在两条事件之间、结束紧跟着，中间没有提问；引擎抛异常时两个座位被告知对局结束；拿走座位、停服务器时会话取消）。
- 策略 AI 的假设世界只由这个座位有权知道的东西造（阶段 3 后面几批的第二件事）：`engine/turn.py` 的 `side_of(player)` 是座位自己那一边，照引擎复制一份对局的办法复制，不带对局的东西；`field_like(field)` 是观察说的那个场地，观察不说的按"没有"造。`SmartAI.decide_action` 向真实座位只要这一样，决策、学习和兜底都读它和观察。`tests/test_engine_turn.py` 的 `TheSideOfASeat`（几十局、每一个停下来的地方，和整局副本里的那一边逐属性对照；除了数据表不和真实对局共用容器）、`AFieldAsTold`（和真实场地逐属性对照；Air Lock 之下没有天气）、`tests/test_smart_ai.py` 的 `TheWorldOfADecision`（场地跟观察走；己方跟给的那一边走；世界里够不到真实对局；真局的每一个决策点上和原来的世界逐属性相同；被困住的宝可梦在模拟里照旧被困；向真实座位只读六个属性；兜底只读观察）守着。
- 策略 AI 的模拟（`ai/smart_ai/sim.py` 的 `simulated_battle`、`replay_turn`）推它自己造出来的假设对局，也一次一个请求地推：`TurnFlow.resume()` 让流程停在出招请求上，`replay_turn` 交进双方的动作（按座位号，0 号在前），当场答复回合中途的换人和倒下后的补位，到下一个出招请求或终局；先读 AI 的第二眼从第一眼的结局再复制一份往下打（`clone_env`、`clone_player`，和每个假设对局一样）。它不经 `Battle`：`Battle.step` 会拒掉真实座位交不出来的动作，而假设未必合法。`tests/test_smart_ai.py` 的 `TheSimulationOnTheFlow`、`tests/test_genius_ai.py` 的 `TheSecondLookOnACopy` 和 `tests/test_engine_turn.py` 的 `ABattleTakenOverWhereItStands` 守着：流程从对局站着的地方接手之后打的回合，和对局自己的流程打的相同（回合中途的换人、补位、回合末、终局）；一次模拟里的每个座位由 AI 自己的假设答复；副本的发生器是沙盒。
- 引擎的测试也走它：`tests/battle_steps.py` 的 `round_of(game, actions, serve=None, send_in=None)` 把 `Game` 的一个回合一次一个请求地推完——这一回合、回合内被强制的换人（测试当场答复，或者谢绝）、回合末和倒下之后的补位（测试说的那一只，没说是活着的第一只）——回合完流程停下，什么都不再问。`tests/test_battle_steps.py` 拿竞技场对照：同样的队伍、动作和答复，打出来的回合和竞技场打的相同（U-turn 击倒后的一次回合内换人加一次补位、Emergency Exit、把对局打完的回合；谢绝的换人；回合之间停下）。`Utils.step_turn`、`TurnFlow.play` 和 `game.call_switch` 删除：引擎的文件里没有一处调它，`Game` 和副本的壳都没有这个方法（`tests/test_engine_turn.py` 的 `WrittenOnce`）。
- 引擎不回调对局：Emergency Exit 的换人也是流程的请求，在引擎下一个停下来的地方问（招式结算完之后、回合末的效果之后、把它换上来的换人之后）。`tests/test_engine_exit.py` 守着时机（多段攻击的每一段和附加效果都落在它身上，然后才换），`tests/test_engine_turn.py` 的 `EmergencyExitAsARequest` 守着请求和几处换人相遇时的次序。
- 引擎只经 `engine/events.py` 的 `emit` 报告事件，日志是什么由驱动给。日志只管记和渲染：特性公告了就是公开的、谁输了，这两件事是引擎在 `emit` 里做的（`Pokemon.ability_revealed`、`Env.loser`；`log.loser` 从场地读）。`tests/test_engine_report.py` 守着：日志的文本不改对局，不做任何标记的日志和什么都不记的模拟对局照样有这两个标记（模拟对局的落在它自己的副本和场地上），输的那一条、认输的那一条在日志听到之前就定下输家（随这一条推给客户端的状态里要写着谁输了，客户端靠它知道对局结束了），日志取下这一条之后自己不再取（等价工具的取样也是），引擎的文件里没有直接调日志的 `add`。
- 交给日志的是数据，不是引擎的对象：座位和宝可梦各是一种记录（位置和当时的名字），事件里没有对局，拿着一条事件走不到对局（日志对象自己还持有对局）。同值的事件共用一份记录（出口里两张有界的表，只存值，各局共用）。`tests/test_engine_events.py` 守着：两种日志里没有任何引擎的对象（事件说的宝可梦和事件的目标都是记录）；记录说的是当时的位置和名字（Mimikyu 的假象被打破之后名字变了，之前的事件照旧说 Mimikyu）；读事件的（神经网络玩家的记忆、战报的文本、等价工具的冻结形式）读记录和读对象一个样；副本共用日志里的每一条事件、往各自的列表里添，不逐条复制事件（列表仍各复制一份）；改名之后是新记录，两个副本各自改名各说各的，两局之间共用，表满了清空，表里没有引擎的对象，六个线程同时打对局；模拟对局的日志什么都不记，引擎不为它做记录（对象原样交给它，它什么都不留）。
- 副本照状态的形状复制（阶段 2f）：`engine/turn.py` 里逐个属性写明一只宝可梦、一个座位、场地和流程各持有的是什么，每个容器调自己的 `copy()`，不遍历里面的值；形状之外的属性照旧逐值复制。`tests/test_engine_turn.py` 守着两件事：形状就是引擎写的样子（引擎给宝可梦、场地或流程的每个属性都在形状里，交给另一只宝可梦的容器都是只复制一次的那些，座位的每个名字都归了类）；照形状复制的副本和以前逐值遍历的副本是同一个（`walking_clone` 留在用例里当参照：同一局在几百个停下的地方各做两种副本，值、副本里谁是同一个对象、和对局共用什么，逐一相同）。
- 状态里不再有反向引用（阶段 2g）：一只宝可梦不持有座位、日志和场地。作用于它的规则是 `engine/mon.py` 的函数，显式拿到这三样，开头统一是 `(log, pkm, env, players)`；`players` 是按座位号排的一对座位（`players[pkm.pid]` 是它的座位），不是这一回合回答的先后。新写或搬动一条规则照这个开头来；事件里说到一只宝可梦时 `emit` 必须带 `players`（记事件的日志没有座位就不记，报错）。`tests/test_engine_turn.py` 的 `APokemonHoldsNoBattle` 守着源代码：`Pokemon` 的构造函数不给它对局里的任何东西，`engine/mon.py` 的每个函数都带日志、场地和座位，引擎里没有谁把座位、日志或场地当成一只宝可梦的属性去读；`tests/test_engine_report.py` 守着出口：带座位的记录，没有座位就报错，记事件的日志下模拟对局说的也是记录。`tests/test_smart_ai.py` 的 `TheSeatsOfASimulation` 守着模拟层：策略 AI 坐在哪个座位，交给规则的座位都按座位号排。
- 规则向对局问的事是纯函数（阶段 2h）：`engine/queries.py`——能力值（`stats`）、一招会做什么（`damage`：威力、攻防、倍数、击中要害的几率、会用掉的道具，只说不做）、能不能打到（`turned_away` 带原因和对方特性因此做的事，`accuracy`）、谁先出手（`order_of`）。不改状态、不抽随机数、不告诉日志；`Pokemon.calc_stat`、`Utils.calc_dmg`、`check_useful`、`check_prior` 问它，对对局做的事留在规则里（同速时抛硬币照旧每一次都抛）。`tests/test_engine_queries.py` 守着：四条规则原来的写法留在用例里，在一份对局的两份副本上新旧对照（各种机制的对局每三个停下的地方取一个，招式表里的每一招，两百多个手写的场面），答案、报错、打印和之后引擎留着的东西逐一相同；查询里只有规则说得上才运行的那一行都有对照的场面（新加一个分支，没有为它写场面就失败）；问了什么都不变（引擎留着的、发生器的位置）；查询只导入 `lib` 的表和助手，不 `emit`、不 `print`、不写任何属性或下标（自己的局部变量除外）；规则文件里不再按名字比较查询读的那些特性和道具。改了这几条规则（阶段 5 写成钩子时），用例里留的原来的写法要跟着改，只改那边改了的。
- 一只宝可梦的限制和一个座位能交什么是问出来的（阶段 3a）：`engine/legality.py`——`move_limits`（哪些招式能选、为什么不能选）、`can_act`、`can_choose`、`switch_limit`（能不能换人、为什么不能）是纯函数，回合末 `engine/mon.py` 的 `finish_turn` 问它们并把答案留在宝可梦上；`legal(player, env, players)` 按留下的限制回答一个座位现在能交什么（招式、Mega、Z、挣扎、换人、替补），带原因，不改状态、不抽随机数、不告诉日志。`tests/test_engine_legal.py` 守着：`finish_turn` 原来的写法留在用例末尾，在一份对局的两份副本上新旧对照（十二局各种机制的对局每三个停下的地方取一个，加上二十九个手写的场面，每一条限制都有），答案和之后引擎留着的东西逐一相同，每个分支都有对照的场面（新加一个分支，没有为它写场面就失败）；每一个停下的地方，座位自己的校验（`Player.check_valid_action`、`check_valid_switch`）、训练环境的掩码（`BattleEnv.action_mask` 等）和 `Game.get_state` 的掩码对每个动作的结论都和 `legal()` 说的一样（座位的校验和训练环境从来就不一致的两个局面在用例里点名）；问了什么都不变；查询只导入 `lib` 的助手，不 `emit`、不 `print`、不写任何属性或下标；`finish_turn` 里不再按名字比较特性和道具。改了这条规则（修第 51、109、110 条，或阶段 5 写成钩子时），用例末尾留的原来的写法要跟着改，只改那边改了的。
- 一个座位看得到什么由引擎来拼（阶段 3b）：`engine/observe.py` 的 `observe`——我方整份，对方按对局里看得见的给（HP 百分比取两位小数、没消耗 PP 的招式和没公开的特性和道具是 `'unrevealed'`），场地、回合数、谁输了。`Game.get_state` 和副本的壳（`engine/turn.py` 的 `_Shell`）问它，自己不拼。这个模块只导入引擎的查询（`engine/queries.py`，纯函数），不 `emit`、不 `print`、不写引擎的任何属性和下标。`tests/test_engine_observe.py` 守着：`Game.get_state` 原来的写法留在用例末尾，在十二局各种机制的对局的每一个停下的地方（双方各问一次，每三个停下的地方再问一次副本）和十个手写的场面里新旧对照，键和次序、值、以及"哪些列表和字典是引擎自己的对象、哪些是副本"逐一相同；一个座位看得到什么、看不到对方什么，举例说明；答案的键逐个钉着——多出一个字段就失败，要改清单得有意去改（能力值和体重是问的那一刻算的——原第 16 条；对方的 `is_pivot` 按对方在场的那一只算，能力等级、`vstatus` 和场地条件是副本——原第 71 条的前两点：修的时候用例末尾留的原来的写法只改了这几处；剩下的一点，对方的 `vstatus` 和 `status_turn` 整个给了出去，在这里照旧是原样：`observe` 是真值，藏它的是投影，见下一条）；问了什么都不变。`observe` 保持原样（投影拿它当"真值"对照，见下一条）：动了它，用例末尾留的原来的写法要跟着改，只改那边改了的。阶段 4 给界面换新的观察值，动的也是投影，不是 `observe`。
- 一个座位被告知什么由投影答（阶段 3 的收口；规则在 [`../INFORMATION_CONTRACT.md`](../INFORMATION_CONTRACT.md)）：`engine/project.py` 的 `project(game, pid)` 在 `observe` 之上把对方和场地按契约改写一遍，我方原样、键和次序不变；`Game.get_state`、副本的壳和 `Battle.observe` 都答投影。公开历史是一本账（`Told`，记事件的日志各持一份：`log.announced`）：`emit` 把事件交给日志之前先告诉它，`Env.step` 每回合末给它对钟，对局复制时跟着复制。三处用例：
  - `tests/test_engine_project.py`：账本——每一条公告告诉了什么、说的是谁、在哪个回合，账本被告知的和日志收到的逐条相同；投影逐条规则（手写的场面：对方的只给公开的，我方整份）；几百局、每一个停下来的地方，答案的形状和 `observe` 的相同，只在契约声明的地方不同，问了什么都不变；"特性公告过"的标记逐个特性等于公告（引擎的三处更正在这里守住）；三处调用答的都是投影。
  - `tests/test_information_boundary.py`：强测试（最终门槛）。四类停下的地方 × 契约清单里的十五项隐藏的真值——同一局在停下的地方做两份副本，真值在两份里写得不一样，其余都相同——这个座位被告知的、日志被告知的、模拟工厂拿到的（引擎替它复制的那一边、按观察造的场地、由这两样造出的假设世界连同对方的估计）必须逐值相同。每一项真值都是会被改的（`observe` 在两份副本里不同），座位被告知的不是真值说的。再加一项要藏的东西，就在 `TRUTHS` 里加一行。
  - 读观察的各方：编码器的映射（`tests/test_rl_encode.py` 的 `Mapping`：契约下的观察和同一局的真值逐个决策点比，只在座位被告知得不同的地方不同，那里填的是平均值；映射变了就把 `ai/neural/encode.py` 的 `MAPPING` 加一，表另立）；策略 AI 的假设（`tests/test_smart_ai_told.py`：睡着的对方还剩几回合、替身的血、道具、对方的愿望）；两个客户端显示的计数和提示（`tests/test_ui_status.py`、`tests/test_web_client_js.py`）。

  改一条裁定：只在 `project` 里改（`observe` 是真值，不是出口），这六个模块跟着改、只改那一处，按 L3 录基线逐点比（5.2、5.3、5.4 节）；旧模型照旧加载，但它们的决策会变，要按 5.4 节重新评估。
- 对局是一个对象，动作的校验在引擎（阶段 3c）：`engine/battle.py` 的 `Battle` 包着 `TurnFlow`（`start`、`step(request_id, actions)`、`served`、`next_round`、`pending`、`done`、`result`、`legal`、`observe`、`clone`）；一批答案先整批查过——请求的编号、座位、每个动作——不对就整批拒绝（`Refused`，什么都没动）。`engine/actions.py` 是座位自己的校验原来的规则（`take_move`、`take_switch`、`move_slot`），`Player.check_valid_action` 和 `check_valid_switch` 问它，只留往哪儿说、答什么。`BattleEnv` 持有一个 `Battle` 驱动它（`flow` 是属性），掩码照旧读引擎留下的限制。`tests/test_engine_actions.py` 守着：两个校验原来的写法留在用例末尾，在十二局各种机制的对局每三个停下的地方取一个、和三十个手写的场面里新旧对照（答复、说了什么、动作之后的样子、报错），最后比引擎留着的一切；规则里只有条件成立才运行的那一行都运行过；窗口的玩家判定相同；这个模块不 `emit`、不 `print`、不抽随机数，只往交进来的动作里写招式。`tests/test_engine_battle.py` 守着：一个 `Battle` 和直接驱动的流程在十二局的每一个停下的地方答复相同、引擎留着的一切相同；被拒绝的一批什么都没动；招式按序号交和按自身交打出来一样；`BattleEnv` 不再碰流程；倒下后的补位和首发不问在场那只能不能换下；`legal` 按座位答。改了校验的规则、掩码或 `Battle.step` 的查法，用例末尾留的原来的写法要跟着改，只改那边改了的。
- `Battle` 的每一步带回这一步的事件（阶段 3d）：`start`、`step`、`served`、`next_round` 各答一个 `Transition`——`events`（上一次答复之后引擎说了什么，按日志留下的样子和次序；驱动在两步之间自己说的也在里头，比如训练环境自己做的回合内换人；不记事件的日志答空的）、`request`（现在等的请求；轮与轮之间停下来和终局是 `None`）、`result`（终局才有）。位置由 `Battle` 在日志里记（`EventLog` 的 `position`、`kept_since`）；引擎在一步里抛了异常时这一步不答复，之前说了的在 `told_so_far()` 里。`BattleEnv.events` 由它拼成，和原来自己记位置时逐个决策点相同，自己不再记位置。`tests/test_engine_battle.py` 守着：十二局的每一个停下的地方，经 `Battle` 的一步和直接驱动流程（按原来看日志位置的办法）说的事件相同；一局里每个事件只来一次、次序不变；轮与轮之间、副本、被拒绝的一批、引擎出错的一步、不记事件的日志；`BattleEnv.events` 在每个决策点和原来相同。改了 `Battle` 答复的拼法或 `BattleEnv` 取事件的办法，这些用例要跟着改。

改了流程：

- `tests/test_engine_turn.py` 守着流程本身：停在哪里、问的是什么；每个停下来的地方复制之后接着走和本体相同，而且不碰本体；不是当前请求的答复被拒且什么也不改；看对局不改对局；Z 招式只转换一次；会话的对局照请求问每个座位（`Game.update`）、每一轮由对局自己开（`TheSessionGame`），`session/game.py` 不打对局，引擎的文件里没有一处调 `call_switch`；引擎的流程、训练环境和 `Utils` 里没有生成器。这个模块里的对局用定好的种子，连跑二十遍结果相同（验收阶段 2a 时在两份解释器上各跑过二十遍；阶段 2b 加进来的用例在 3.12 上另跑过十遍）。
- `tests/test_rl_env.py` 的 `ParityWithTheArenaLoop` 守着训练环境和竞技场的一致（竞技场用自己那一套：`Game(mode='test')`、真实的 `BattleLog`、模块的 `random`），必须通过。
- 会话和新内核对得上：`tests/test_engine_turn.py` 的 `TheSessionGame`。同队伍、同种子、同动作，会话（`tools/equivalence.py` 的 `play_sessioned`）打出来的，和 `BattleEnv` 驱动流程打出来的，每个决策点的观测、掩码、动作和事件都相同，结局也相同：是打完的那 11 个固定场景（U-turn、被 Roar 换下、Mega 加 Z 招、双方补位、踩钉子补位再倒下、策略 AI 打的一局等），另有一局里带 Emergency Exit 的宝可梦换了九次。它只覆盖固定的场景，不是语料：基线里的样本（`ui/messages`，认输、重赛、断线都在里面；阶段 4 的基线是线程版录的，4e 之后由会话录）每一批都要验，冒烟 3 照跑。
- 基线里的对局是旧玩家打出来的，回合内被强制的换人（U-turn、Roar、Eject Button、多段攻击中途的换人）在里面出现得不多。改了流程里这些地方，另外拿手写的场景在新旧两棵树上对照：每个场景、每个种子，两边每个停下来的地方的事件、战报文本和状态都要相同（阶段 2a 用的是 43 个场景、种子 1 到 14，脚本没有进仓库，记在方案 7.3 节）。

### 5.6 工具和命令行

- 参数、默认值、输出里别人会读的部分不变：`ai/arena.py` 末尾的胜率行，`ai/neural/collect.py` 的汇总，`ai/league.py` 的表。要变就是接口变化（L2），改掉依赖它的地方：`docs/ai/` 里写的命令，待修清单里的复现命令，`ai/neural/collect.py` 和 `ai/arena.py` 对 `ai/league.py` 里 `run_jobs` 的用法。
- 录下的对局文件（JSON 行）是数据。格式变了，旧文件要还能读，或者写明怎么迁移。

### 5.7 界面和联机

`ui/battle_window.py`、`app/desktop.py`、`ui/dialogs/team_selection.py` 和 `ui/dialogs/login_diag.py` 只有一部分自动化测试：`tests/test_ui_client.py`、`tests/test_ui_status.py`、`tests/test_ui_switch_slots.py`、`tests/test_login_dialog.py`、`tests/test_ui_setup.py` 和 `tests/test_ui_setup_parts.py` 在离屏的 Qt 上驱动界面（要先设 `QT_QPA_PLATFORM=offscreen`），覆盖界面状态机、场上状态的显示、换人槽的名字、登录对话框、开局的设置流程和设置对话框的各个部件（`ui/dialogs/team_selection.py` 拆在 `ui/dialogs/team_preview.py`、`ui/dialogs/team_browser.py`、`ui/dialogs/setup_theme.py`、`ui/dialogs/setup_widgets.py`、`ui/dialogs/team_art.py` 里）。对战窗口显示的文字自重构阶段 4f-1（2026-12-09）起算在 `ui/format.py`（不导入 PyQt5），样式在 `ui/styles.py`：`tests/test_ui_status.py` 不开窗口测前者（`FieldTokensTests`、`SideTokensTests`、`PivotTokensTests`、`TurnPromptTests`、`WhereTheFormattingLivesTests`），`tests/test_web_client_js.py` 的 `FormattingTests` 拿页面的 `format.js` 和它逐个对照；样式的值只有 `PkmBadges` 那一段有用例钉着，其余靠两个界面的 dump。一条消息里每个控件该显示什么自重构阶段 4f-2（2026-12-09）起由 `ui/presenter.py` 算成视图模型（不导入 PyQt5）：`tests/test_ui_presenter.py` 拿 `tests/presenter_<样本>.json.gz` 里存着的、改动之前的窗口读到的东西逐字段对展示器（不开窗口），再把同样的消息喂给窗口、读完控件逐项比，血条的走法也在内；夹具由 `tools/ui_fixture.py` 在还没有展示器的树上生成。大厅 `ui/lobby.py` 有 `tests/test_ui_lobby.py`（布局；快捷区和对战中心是同一份配置；两处的开始开同一局、关掉对战窗口回到大厅；从大厅联机，其中一类连真的 `net/server.py`；`run.py`），内嵌成对战中心那一页的对话框在 `tests/test_ui_setup.py` 的 `EmbeddedDialogTests`，网页的大厅在 `tests/test_web_client_js.py` 的 `LobbyTests`（拿桌面的大厅做输入，对同一批输入比快捷区显示什么）；大厅是什么、为什么这样做见 [`../LOBBY.md`](../LOBBY.md)。`myPlayer` 载入对话框所选队伍的那一段（`ui/ui_player.py` 的 `apply_team_choice`、`set_team`）由 `tests/test_ui_setup.py` 和 `tests/test_tiers.py` 驱动。`net/server.py` 有 `tests/test_server.py`（战绩怎么记、一条消息发给谁、离开和回来的客户端、等待中的对局、配对；不要 Redis，也不要事件循环），要事件循环的那部分在 `tests/test_web_server.py` 的 `GameServerTests` 里（真的 `Server`，Redis 用替身，要装 `redis` 包）。网页客户端（`web/`、`app/web_server.py`）有 `tests/test_web_server.py`（服务端：真的 socket、真的引擎、对战服务器配一个 Redis 替身）和 `tests/test_web_client_js.py`（页面里不碰浏览器的脚本，在 node 里跑，PATH 上要有 `node`）；网页的窗口本身（`web/battle.js` 里碰到 DOM 的部分）没有自动化测试。`ui/ui_player.py` 的其余部分只在 `tests/test_ui_client.py`、`tests/test_ui_setup.py`、`tests/test_game_shutdown.py` 的开局和收尾流程里被带到；本机的对局由会话驱动的那一段（`session/`，2026-12-08 重构阶段 4c 起：开一局、关一局、引擎抛异常、认输、定分级）由 `tests/test_session.py` 守着。动到了就：

- 有自动化测试的部分，跑上面这些模块；改了界面的观感，另外离屏渲染截图看一眼。动了网页的窗口，在浏览器里把涉及的路径真的走一遍（点按钮、输文字、按键，不是直接调函数），并和桌面窗口对着看：页面是 `ui/battle_window.py` 的移植，同一条消息进来，每个控件应该一样。动了 `net/server.py`，把 `GameServerTests` 连着多跑几遍：它测的是几个线程之间的先后，一遍过了不算；动了联机的，另外拿桌面客户端和网页实打几局（配对、认输、重赛、对局进行中刷新页面回到同一局、对局结束时不在场再回来）。
- 界面收到的消息有固定的样本：`python tools/equivalence.py ui --out <临时目录>/before-ui.jsonl.gz` 录下本地的对局发给每个座位的每条消息和座位交出的每个动作（2026-12-08 重构阶段 4c 起由会话驱动；线程版对局 4e 删除，它留下的记录 `tests/equivalence_threaded_game.json.gz` 曾是会话的对照，2026-12-14 起只作 `tools/wire.py` 的对照）（开局、出招、Mega/Z、回合内换人、双方补位、认输、重赛、断线后回来），`--animate` 录的是座位开着动画收到的那一份（节拍），`--corpus <目录>` 另外把它们写成逐条的文件，用来驱动界面；改动之后 `verify` 同一个文件。动了 `Game.get_state`、`Game.update`、`Game.send_log`、`Game.send_beat` 或对局流程的，录一遍再验证。
- 经真的服务器的记录是 `python tools/wire.py online <文件>` 和 `python tools/wire.py pve <文件>`（联机服务器；网页服务器的 `/ws/pve`）：动了 `net/server.py`、`OnlineLink`、`LocalBattle` 或线上格式的，`verify` 阶段 4 的基线（位置记在 [`../plans/EQUIVALENCE_TOOL.md`](../plans/EQUIVALENCE_TOOL.md) 第 5 节）。重连、重赛、认输在真服务器上的那一段靠它，不靠手工。
- 两个界面在同一条消息下各显示什么，用 `python tools/ui_dump.py run <语料目录> <输出目录>` 录、`python tools/ui_dump.py compare <a> <b>` 比：先各和阶段 4 的基线比（动了窗口、页面的，0 行不同；不同的行必须是自己声明的），再桌面对网页（不同的行只在登记过的字段上，登记的清单在 [`../plans/EQUIVALENCE_TOOL.md`](../plans/EQUIVALENCE_TOOL.md) 第 5 节）。网页那一半要浏览器工具的环境，用法也在那里。
- 设置对话框按屏幕的大小开，不超过屏幕：离屏平台的屏幕只有 800×600，对话框会被压到 776×552。要按它的最小尺寸 900×640 或默认的 1080×760 量它，先把 `ui.dialogs.team_selection.screen_room` 换成一块够大的屏幕（`tests/test_ui_setup.py` 的 `SetupDialogTests`、`DialogLayoutTests` 是这么做的）。
- 测试里凡是会弹出对话框的调用，都要放在"把对话框换成桩"的那个作用域里面执行。真实的对话框是模态的，离屏下没有人去点它，测试会一直停在那里。桩要接受任意的关键字参数。
- 要构建真实对话框来量它、驱动它的用例，把自己的设置文件传进去（`settings=QSettings(<临时文件>, QSettings.IniFormat)`）。不带 `settings` 的对话框会把这一次的选择写进玩家自己的设置（Windows 上是注册表）。`tests/test_ui_setup.py` 的 `setUpModule` 不放行这样的对话框；临时脚本（走 `run_client_1p` 之类入口的）要把 `team_selection.QSettings` 换成自己的文件。
- 对局类的用例不要用随机预置队伍：抽到解析不了的队伍时用例只能等到超时（线程版的对局里是线程直接退出）（2026-11-30 之前 `team/41` 就是这样，现在每套预置都解析得了，但随机抽的队伍仍让对局不可复现）。`tests/test_ui_setup.py` 的 `loadable_team()` 给的是一套一定解析得了的预置队伍。
- 做启动冒烟：进程能起来，不抛异常。
- 请用户在界面上把涉及的路径走一遍。
- 汇报里写明哪部分没有自动化验证。

### 5.8 界面改动：桌面和网页两边都要过

规则在 [`WORKFLOW.md`](WORKFLOW.md) 第 2.1 节：界面改动两边在同一个 PR 里一起完成。最终验收两边各过一遍，缺一边就是没通过；阶段预览允许一边先交付，但须明确缺项、后续阶段及尚未满足最终合并门禁。

| | 桌面 | 网页 |
|---|---|---|
| 自动化测试 | 第 5.7 节列的 `tests/test_ui_*.py`、`tests/test_login_dialog.py` | `tests/test_web_client_js.py`（PATH 上要有 `node`）、`tests/test_web_server.py` |
| 观感 | 离屏渲染截图，或请用户在桌面上看 | 无头浏览器截图：桌面的尺寸，加手机的竖屏和横屏 |
| 操作 | 请用户在界面上把涉及的路径走一遍 | 在浏览器里真的点一遍（鼠标、键盘，手机尺寸下用触屏事件），不是直接调函数 |

- **两边对账**：同一个输入（一条状态消息、一份队伍文本、一次点击）交给两边，逐个控件比文字、能不能点、提示、校验结论。只对账改动涉及的部分，但两边都要录。
- **有意不同的地方**逐条对 [`../WEB_CLIENT.md`](../WEB_CLIENT.md) 第 4 节：新出现的差别要么写进第 4 节（先告诉用户），要么改掉。
- **手机的尺寸**至少看三种：竖屏 390×844、窄一点的 360×640、横屏 844×390。看的是：没有横向滚动条；按钮点得到（不小于约 40×40）；字看得清；对话框能滚到底，开始和取消一直在够得着的地方；输入框聚焦时页面不被键盘遮住、不被浏览器自动放大。
- **只动了桌面**（比如 Qt 自己的绘制）：也在网页里找到对应的部分，确认它本来就一致，或者一并列进改动。汇报里写明网页那一半做了什么。
- **只动了网页**（比如手机的布局）：反过来核对桌面是不是缺同样的信息。

### 5.9 规则层批次与规则修复 PR

架构重构阶段 5（[`../plans/STAGE5_RULES.md`](../plans/STAGE5_RULES.md)，结构批次 5a–5h 覆盖报告见 [`../RULE_COVERAGE.md`](../RULE_COVERAGE.md)）把具名规则收进 `engine/hooks.py`、`engine/rules/`、`engine/effects/` 和 `data/dex.py`。之后动规则层按两类走：**纯结构批次**（不改对局行为）和**规则修复 PR**（有意改变规则行为），不得混在同一个 PR 里。

**两样核查工具（均从仓库根目录在 Python 3.12 下运行）：**

```bash
# 清单扫描：规则代码（默认）、AI 或全部文件里按名字比较/查表的位置
python tools/rule_names.py .
python tools/rule_names.py . --name 'Speed Boost'
python tools/rule_names.py . --class move --scope rule

# 覆盖报告：先导出清单 JSON，再拿 tools/equivalence.py 录制的规则语料记录带探针重放，输出全部登记处理函数与剩余位置的命中明细
python tools/rule_names.py . --json <仓库外路径>/sites.json
python tools/rule_coverage.py . --sites <仓库外路径>/sites.json --corpus ~/workspace/pbe_equivalence/20261211_master_2475423/stage5/rules.jsonl.gz --out <仓库外路径>/coverage.md
```

- 详细格式与原理解释见 [`../plans/EQUIVALENCE_TOOL.md`](../plans/EQUIVALENCE_TOOL.md) 第 6.1 节。
- 规则层的纯净性（禁止打印、抽随机数、读时钟、开文件，允许的导入列表 `GIVEN`、唯一报告出口 `SETTLE`、`data/dex.py` 字段交代表同步）由 `tests/test_rules_registry.py`、`tests/test_engine_report.py` 与 `tests/test_views.py` 强制守卫；新增规则模块或钩子点必须同步更新相应守卫清单。

**纯结构批次（不改行为，L3）：**

1. **特征测试先行**：在旧代码干净导出上录制涵盖每个待迁处理函数的场景测试，先提交并通过。
2. **差异白名单为空**：`tests/test_rules_corpus.py`（562 局规则语料）与 30 份历史基线（阶段 4 引擎/策略 AI/界面/联机记录）必须全部 0 differ，未改公告时界面 dump 可按规则说明免重录。
3. **变异检查 100% 察觉**：对本批每个新增/改动处理函数逐一撤项（并恢复注册表字典次序），确认特征测试能察觉（0 漏网）；做完按文件哈希还回并清理 `__pycache__`。
4. **成对性能实测**：两份 `git archive` 干净导出在单线程数学库下交替成对测基准 60 局 CPU 时间，相对 5a 累计中位数须守在 10% 阶段预算以内。

**规则修复 PR（有意改变行为，与结构批次分开）：**

1. **先写失败的场景测试**：按官方规则（Showdown / 神奇宝贝百科）写场景回归测试，先在旧代码上跑并确认失败，修复后通过。
2. **先写声明差异白名单，并用 `--known` 验证**：动代码前写下本次修复预期影响的对局特征与原因，并写成 `tools/equivalence.py verify --known <差异说明.json>` 的声明文件；对旧基线运行 `verify --known <差异说明.json>`，确保每一处差异都落在声明范围内，无任何未声明差异。
3. **更新规则语料与新基线（不覆盖旧基线）**：
   - 更新仓库内的规则语料对照结果：`python tools/rule_corpus.py --expected`（提交进同一 PR）。
   - 若将 `data/dex.py` 中某字段从 `unwired` 改为 `read`，同步更新 `MOVE_FIELDS` / `DEX_FIELDS`。
   - 规则修复合入 `master` 后，在仓库外按新命名录一份新基线：`~/workspace/pbe_equivalence/<YYYYMMDD>_master_<短提交号>/stage5/`；**旧基线目录保留不覆盖**。
4. **AI 与下游校准**：规则变化牵动策略 AI、旧 AI（`tests/test_old_ai_queries.py`）或文档（`docs/PENDING_ISSUES.md` 挪到 `docs/CHANGELOG.md` 注明原编号）时，在同一 PR 内一并校准并说明。
5. **变异检查**：把修复逐项撤掉，确认新增的场景回归测试会失败。

## 6. 优化

以提速为目的的改动也是重构：先按第 5 节证明结果不变，再证明确实快了。

- 同一份工作量，新旧交替各测至少 3 次，报中位数。引擎的吞吐看 `python ai/neural/collect.py --seats RandomPlayer,RandomPlayer --games 2000 --workers 1` 输出的 turns/s，AI 的用时看 `ai/arena.py` 报的 ms/decision。
- 新旧交替是为了抵消机器负载。这台机器上常有别的任务，忙的时候计时能差几倍。
- 没测出差别，或者差别在噪声里，就照实写"没有测出提速"。
- 引擎和策略 AI 的几个数一次测完：`python tools/equivalence.py bench --out <临时目录>/performance.json`，每项跑三遍取中位数，写下机器的负载。它记无界面无文本时每秒走多少回合、录一份记录比空打慢多少倍和多大、Smart 和 Genius 在各自默认的时间预算下每步决策多久、每秒采样多少次、一个工作进程的峰值内存。复制一份对局要多久，`bench` 还不量：内核从阶段 2a 起有了副本（`engine/turn.py` 的 `TurnFlow.clone()`），数字是另外量了记在 [`../plans/ARCHITECTURE_PROPOSAL.md`](../plans/ARCHITECTURE_PROPOSAL.md) 7.3 节里的（阶段 2a 量的是首发之前约 0.37 毫秒，之后日志里每多一条事件多约 1 微秒；阶段 2e 起副本共用日志里的事件，走的值的个数不再随日志变长；阶段 2f 起副本照状态的形状复制，静止时约 80 微秒，原来约 300）。

## 7. 测试：哪些留下，哪些清理

**长期保留**，进 `tests/`，和它守着的代码在同一个 PR 里：

- feature 的测试：新功能的行为。
- 守住修复的回归测试：修 bug 就要有。实在没法用测试守住的（比如补一个图片文件），在更新日志里写明为什么没有。
- 特征测试：给重构兜底的，断言的就是现在的行为。

**临时的**，验收完就删：

- 复现问题的脚本和对局日志，探针（打印中间量、逐局扫描种子）。
- 变异检查的脚本和各个变异版本的副本。
- 新旧对照录下的语料和输出，导出的旧代码副本。
- 试出来的草稿测试：验证了一个猜想，之后没有保留价值。

**清理的规矩**：

- 临时文件从一开始就放在仓库外的一个自建目录里，不要散在仓库根目录。**别用 `D:\Temp`**：那是这台机器的系统 TEMP，会被清空（2026-11-29 18:59 它下面未被占用的文件被删光，教师数据、模型和好几批脚本都没找回，见 [`../ai/README.md`](../ai/README.md)）。要留的语料和模型放仓库里的 `ai/games/`、`ai/models/`。
- 一轮结束前删掉这个目录，以及本轮在仓库里留下的 `__pycache__`、实验输出。只删本轮自己产生的。
- 用于恢复阶段成果的快照和对应恢复清单不属于上述临时文件，按 [`DELIVERY.md`](DELIVERY.md) 第 9 节保留；必要外部资源也不能因清理而失去可访问的恢复依据。
- 删之前确认没有正式的东西依赖它。值得长期用的脚本整理进 `tools/` 并配上测试；待修条目的"验证"要能脱离临时脚本照做（[`WORKFLOW.md`](WORKFLOW.md) 第 6 节）。
- 汇报里写一句清理了什么。

**让测试靠得住**：

- 用标准库的 `unittest`，环境里没有 pytest。文件名 `tests/test_<主题>.py`，类名说清测的是什么。
- 新用例要在改动之前的代码上跑一次，确认它会失败。把修复撤掉之后用例还通过，说明它什么都没守住。
- 固定随机数：引擎的用例用 `tests/test_engine_mold_breaker.py` 里的 `_Pin` / `_Pinned`；AI 的用例固定种子，并把 `time_budget` 设成无限。
- 打到一局结束为止的循环经 `tests/battle_steps.py` 走：`for _ in requests(env):`、`for _ in asking(flow):`，不写 `while not env.done`。对局不结束的时候，循环要判这个用例失败、说出停在哪里（第几回合、在等谁的答复），不能转到运行器的时限，让同一个模块里排在后面的用例一个都跑不到（2026-12-04；它够不着的那一种见待修第 113 条）。
- 伤害别手算绝对值。断言同一局面下两个招式的比值，或者有没有某个特性、道具前后的对比。
- 别拿机器快慢当断言：耗时、采样数、时间预算都不行。
- 不删、不弱化、不绕过有效的测试来换通过。行为是有意改的，就改测试，并在更新日志里写明为什么（第 5.4 节）。

## 8. 冒烟命令

都从仓库根目录运行。耗时是 2026-11-29 在这台机器上实测的，机器忙时会慢。

| 冒烟 | 命令 | 覆盖什么 | 大约 |
|---|---|---|---|
| 1a | `python ai/neural/collect.py --seats RandomPlayer,RandomPlayer --games 500 --workers 4` | 随机队伍、随机动作打 500 局：引擎崩不崩，有没有非法动作，重放是否一致 | 5 秒 |
| 1b | `python ai/arena.py --a AlphaPlayer --b RandomPlayer --games 10 --workers 4` | 旧 AI 和竞技场的对局循环 | 2 秒 |
| 2a | `python ai/arena.py --a SmartPlayer --b AlphaPlayer --games 4 --workers 4` | 策略 AI 完整打完 8 局 | 20 秒 |
| 2b | `python ai/arena.py --a GeniusPlayer@shallow --b SmartPlayer --games 2 --workers 4` | 先读 AI（关掉第二层回看）完整打完 4 局 | 30 秒 |
| 3 | `python -c "import session.game as g; g.AI_LEVEL='alpha'; g.game_nums=1; g.run()"` | 真实的本机对局，一局（2026-12-08 重构阶段 4c 起由会话驱动，走终端菜单的 0 的入口 `run_client_test`；最后打出一行战绩） | 1 分钟 |

怎么看结果：

- 1a：`Illegal actions the environment had to replace: 0`；有 `engine crash` 的行就算没通过，对照 `PENDING_ISSUES.md` 记下是哪一条（原先会遇到的第 2 条已在 #17 修掉）；末尾是 `Replayed 20 games: 20 came out the same.`。
- 1b：`AI internal errors: 0`，打到回合上限的局数和基线相同（见下一行的那一局）；2a、2b：`undecided: none`，`AI internal errors: 0`。`--games N` 默认双方交换场地各打一次，实际是 2N 局。
- 1b 在待修第 36 条修掉之前还会多打一行 `seed 62364611 teams [209, 329]: timeout`，`undecided` 因而是 `{'timeout': 1}`（2026-12-04 记）：这一局是交换场地后的那一局，RandomPlayer 拿 209 号队、AlphaPlayer 拿 329 号队，双方最后一只（Magearna 和 Bronzong）都没有 PP 了，从第 180 回合起都只剩挣扎；挣扎没有反伤，吃剩的东西把掉的血补回来，于是拖到 300 回合上限。它属于已知问题：照实记下，不算没通过；有别的 `undecided`，或者 `AI internal errors` 不是 0，才是没通过。单独重放这一局，应打印同一个 `timeout`：`python ai/arena.py --a RandomPlayer --b AlphaPlayer --game-seed 62364611 --teams 209,329 --workers 1`。第 36 条修掉以后这一局会分出胜负，那时删掉这一条。
- 3：进程自己结束，最后打印形如 `[1, 0]` 的战绩。
- 不过的时候先对照 `PENDING_ISSUES.md`：是已知问题就照实记下，不是就算没通过。
- 别拿 `BetaPlayer` 当冒烟：它有四成的对局会崩在自己的代码里（待修清单第 76 条）。

## 9. 验收的结果写进 Checkpoint

汇报的格式是 Checkpoint（[`DELIVERY.md`](DELIVERY.md) 第 9 节）。验收的结果写在它的"跑了什么，结果如何"和"没做的必要验证"里，不另存文件：

- 这一轮是哪一级，为什么。
- 阶段门禁和最终合并门禁分别满足了什么，剩余什么；Python 3.12.x 的完整版本、解释器路径、系统和相关依赖版本。
- 跑了什么，结果如何：哪些测试模块（多少个），语料多大（多少局，有没有差异，差异是否都对得上白名单），冒烟的哪几条。
- 有意的改变有哪些，各自由哪个用例守住。
- 没有验证的部分：比如界面没有自动化测试，机器太忙没跑全套，语料只覆盖随机对局。
- 测试通过、失败、错误、跳过数量及跳过原因；待用户完成的必要人工验收；复用的验证证据和未受影响的依据。
- 临时文件清理了什么。
- 改的是界面：桌面和网页各做了什么、各是怎么验证的（第 5.8 节）；有没有只在一边看过的。

