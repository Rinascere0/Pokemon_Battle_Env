# 更新日志

每个 PR 一条，按日期倒序、按 PR 编号分组。修掉的问题写修复前的症状、原因、修复后的行为和守住它的回归测试；小功能写是什么、怎么用；局部重写写改了什么、为什么、怎样确认行为没变。怎么写见 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 第 5 节。

2026-11-30 及之前的条目按提交号分组，提交号是当天整理后的：那两天的提交合成了每个功能点一个，原先分散在几个提交里的同一件事并在一条里。2026-11-29 之前这里只记修复，那天其余的提交在下面的"补记"里各有一行，整体见 [`MILESTONES.md`](MILESTONES.md)。新功能的细节在各自的文档里（AI 的在 [`ai/`](ai/)）。发现了但还没有修的问题见 [`PENDING_ISSUES.md`](PENDING_ISSUES.md)。

## 2026-12-02

### #38 — Emergency Exit gives way as a request, once the move is over: the engine calls nothing back (phase 2c of the refactor)

**带 Emergency Exit 的宝可梦招式结算完才换人，换人是流程的请求；引擎里最后一处回调对局要换人的地方没有了。这个 PR 改了规则，不只是搬结构**（局部重写 + 规则修复，架构重构阶段 2c；顺带修掉待修清单第 104 条，并把换人相遇时几处换错的地方定下来；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 修复前的症状：带 Emergency Exit 的宝可梦被打到一半血以下，当场就被换下场，不管伤害落在哪一段效果的中间。多段攻击的后几段照它的名字记在刚替上场的那只身上，招式的附加效果（麻痹）落在替上场的那只身上；战报里“Emergency Exit”那一行写的是对方的名字。换人相遇时出错：Dragon Tail 把它换下场要换两次（招式自己的换人把刚上场的又换出去）；U-turn 把它打到一半血以下时两边都换了；U-turn 的使用者被反伤打到一半血以下要换两次，原来那只又回到场上；踩着钉子换上场进到一半血以下时这一换没有换成；两边同时触发时次序看伤害落在哪。
- 改了什么：现在 `Pokemon.damage` 只做记号，对局流程（`engine/turn.py`）在引擎下一个停下来的地方问：招式结算完之后（多段攻击的每一段、附加效果都落在它身上之后），回合末的效果之后，把它换上来的那次换人之后（首发、补位、主动换人踩到钉子）。它和 U-turn 的换人是同一种请求：`BattleEnv` 当场答复，`Game.mainloop` 问自己的玩家。`Game.call_switch` 删除。换人相遇时按规则定：被招式或道具换下场，或者它就是 U-turn 的使用者又被反伤打到一半血以下，只换一次，特性不发动也不写日志；被 U-turn、Volt Switch 打到一半血以下，它换、使用者不换；两边都要换时 0 号座位先换；这一方只剩它一只、被这一下打倒、本来就在一半血以下的，不换。战报里这一行写它自己的名字。
- 没有变的：被这一下打倒的不换；本来就在一半血以下的不换；回合末的效果把它打到一半血以下，还是毒之后、下一回合之前换。最后一只照旧不换，但不再写那一行（它无处可换，特性不发动）。
- 为什么：待修清单第 104 条（规则是招式结算完才换）和架构重构里最后一处回调是同一件事，请求只能在引擎停下来的地方问。
- 怎样确认的：`ce71285` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`。500 套预置队伍里没有带这个特性的，所以基线到不了这条规则，白名单为空，记录不该动——它证明的是别的没有动。这条规则本身靠对照和用例：十四个场景（上面各种情形）在改动前后的两棵树上各打一遍，日志逐步对照，差异都是上面列的；新增 23 个用例（时机、请求、几处换人相遇、副本在请求处接着走、线程版对局的对照）；全套测试 825 个通过；24 项变异检查。
- 还没有做的：Emergency Exit 的另外三条规则（混乱中打伤自己、Sheer Force、Mold Breaker，待修清单第 106 条）；U-turn 的使用者带着逃出包带、被对方的追打触发时一回合换两次（待修清单第 107 条）；状态和事件变成纯数据。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

### #37 — The threaded game drives the turn flow: Game.mainloop asks its players, the flow plays the turns (phase 2b of the refactor)

**线程版对局接到对局流程上：`Game.mainloop` 只管问自己的玩家，回合和轮次都是 `engine/turn.py` 的**（局部重写，架构重构阶段 2b；纯结构改动，对局逐局不变；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：`Game.mainloop` 原来自己还留着一段对局流程（收首发、一轮一轮的循环、补位的循环，四十来行）。现在它建一个 `TurnFlow`，由 `Game._play` 驱动：每个请求照旧给自己的玩家发信号、等他们交进来，把答复按交来的次序交给流程；回合内被强制的换人、等的时候对局被结束（认输、窗口关了）、两轮之间继不继续，都按以前的规矩处理。`Game.send` 不再顺手把 Z 招式转换好：流程在收到动作的地方转换（`submit` 和 `play` 两处，已经转换过的照留）。线程、信号、轮询、Emergency Exit 的回调、留给策略 AI 的模拟层和引擎测试的 `Utils.step_turn` 都没动。
- 为什么：三个驱动（训练环境、线程版对局、策略 AI 的模拟层）从此走同一份流程，改流程只改一处；后面把状态变成纯数据、把最后一处回调改成请求时，不用再改第三个地方。
- 怎样确认行为没变：新增对照测试 `TheThreadedGame`：同队伍、同种子、同动作，线程版对局和 `BattleEnv` 驱动流程打出来的，11 个打完的固定场景每个决策点的观测、掩码、动作和事件都相同。`ce71285` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`（线程版的消息样本也在里面：认输、重赛、断线）；全套测试通过；18 项变异检查。
- 顺带：一条服务器测试原来靠替换 `game.utils.step_turn` 把对局停在回合中间，`Game.mainloop` 不再调它，改成替换 `game.utils.use_move`，断言没变。
- 还没有做的：Emergency Exit 的换人改成请求；状态和事件变成纯数据；`Game.mainloop` 的线程和轮询（阶段 4 换成 `Session` 时）。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

### #36 — Move the project to Python 3.12

**项目从 Python 3.7 换到 Python 3.12**（环境和文档；`requirements.txt`、`README.md`、`CLAUDE.md`、`ai/README.md`、`docs/ai/DNN_AI.md` 写明 3.12 和验过的版本；从这一批起测试只在 3.12 上跑）

- 为什么：2026-12-02 的决定。此前代码按 3.7 写，每一批验收要在 3.7 和 3.10 上各跑一遍，占验收时间的一半。
- 改了什么：等价工具读依赖版本的那一个函数改用标准库的 `importlib.metadata`（Python 3.12 的虚拟环境默认没有 setuptools，旧写法不报错，会把每个依赖都记成“没有装”），清单的用例多了一条检查。代码本身不用改。
- 怎样确认：换之前先在 Python 3.12.3 上跑全套测试（791 个，通过）；换之后 3.12 上全套 792 个通过、工具 70 个用例、冒烟五条、`ce71285` 的 16 份基线 24 条命令全部 `0 differ`。记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节。
- 注意：待修清单第 102 条的 35 条语法警告在 3.12 上导入时默认就打印，`fix/status-is-literal` 合入之后消失。Windows 上 3.12 环境的路径还没有写进 `CLAUDE.md`，环境建好后补上。
- 没有验证的：Windows；带 CUDA 的 torch；torch 1.11 存的旧模型文件在新环境下能不能加载。

### #35 — The turns of a battle as an explicit state machine that stops at every request (phase 2a of the refactor)

**对局流程只写一份：`engine/turn.py` 的 `TurnFlow`，停在每一个请求处，任一处可以复制**（局部重写，架构重构阶段 2a；纯结构改动，对局逐局不变；详细记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：一个回合怎么走原来写在 `Utils.step_turn` 的函数体里，`BattleEnv._loop` 用协程再走一遍；引擎在招式做到一半要人换人的五处地方回调对局（`game.call_switch`：Eject Button、Red Card、U-turn 这类、Dragon Tail 这类、Roar 这类，和换下场时挨 Pursuit）。现在是显式的状态机 `TurnFlow`：四种请求（选首发、出招、补位、回合内被强制的换人），`begin()`、`submit()` 一次一个请求地驱动整局；引擎原来回调的地方改成返回 `Switch`，带着换好之后接着做的几层，走到哪一步是数据，不是挂着的生成器。`BattleEnv` 驱动它，接口没变；`Game.mainloop`、`sim.play_turn` 和引擎的测试还调 `Utils.step_turn`，它现在是一层壳。引擎里只剩 Emergency Exit 一处回调。
- 为什么：这是"可复制的内核"的第一批。任一请求处 `clone()` 得到的副本有场地、双方队伍、走到哪一步和自己的随机数，和本体各自往下走，事件、观察、请求相同，彼此不牵动；共享的只有招式的数据表和图鉴。
- 怎样确认行为没变：`ce71285` 的 16 份基线在 Python 3.7 和 3.10 上各验 24 条命令，全部 `0 differ`，白名单为空，等价工具没改；回合内被强制的换人在基线里出现得不多，另外 43 个手写的场景在改动前后的两棵树上逐个停点对照（种子 1 到 14，602 次），全同。新增 `tests/test_engine_turn.py`，40 个用例；33 项变异检查每一项都有用例发现。
- 性能：训练环境、竞技场的吞吐和策略 AI 的采样都在新旧交替测量的波动之内；策略 AI 模拟层走一个回合从 166 微秒变成 181 微秒（多出的是壳和状态机逐步走的开销，记在方案里，阶段 3 重做模拟层时一起看）。复制一份对局：首发前 0.37 毫秒，之后日志里每多一条事件多约 1 微秒（第 98 回合 0.86 毫秒）。
- 带着的两个引擎修复：换下场的宝可梦不改图鉴的属性（#30）；Emergency Exit 一触发不再崩（#31）。这个分支的前两个提交就是它们同一个补丁，先合那两个 PR，再把这一分支放到新的 `master` 上时去掉它们；待修清单新增第 104 条（Emergency Exit 换人的时机）和第 105 条（被 Roar 换下场的宝可梦从后备里发动逃出包带），第 38 条补上 Transform 之后共用属性表。
- 还没有做的：`Game.mainloop` 和 `sim.play_turn` 外层的循环（下一批把线程版接到流程上，带"同队伍、同种子、同动作，线程版和新内核的事件相同"的对照）；Emergency Exit 的换人改成请求；状态和事件变成纯数据。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）。

### #34 — The arena plays on BattleEnv: one synchronous turn loop less (phase 1b of the refactor)

**`ai.arena.SyncGame` 打在 `BattleEnv` 上，只带着竞技场自己的东西（计时、策略 AI 的决策报告、谁中止、谁崩溃）；它自己那份和 `BattleEnv` 重复的回合循环删了**（纯结构改动，架构重构阶段 1b；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：`SyncGame` 自己的回合循环（`run`、`play`、`call_switch`）删除，改成向每个座位要动作、交给 `BattleEnv.step`。`BattleEnv` 的构造函数可以带来这一局的 `Game` 和日志，三个钩子说明哪些是竞技场自己的（发队伍、一回合之后对局继不继续、回合内被强制的换人座位交不出动作）；它对外的接口没有变。竞技场打出来的对局和以前逐项相同：`Game(mode='test')` 开局、真实的 `BattleLog`、座位自己发队伍、全部从模块的 `random` 取数、回合内被强制的换人交不出动作时把这一回合打完、在最后一个允许的回合分出胜负算超时。
- 为什么：同步的回合流程写了两遍（竞技场的循环和 `BattleEnv._loop`），改一处流程要改两处，还得另外证明两处一样。用竞技场这份循环的有 `play_one`（竞技场、联赛、自对弈）、等价工具的 `--driver arena` 和七个测试模块。
- 怎样确认行为没变：`ce71285` 的 16 份基线在 Python 3.7.12 和 3.10.21 上各验 24 条命令，全部 `0 differ`（没有声明的差异，白名单为空）；其中竞技场的三份（4,200 局，连同竞技场对每一局报告的东西）走的是新路径，等价工具一字未改；新增 14 个用例（`tests/test_arena.py`）；全套测试 744 个通过；18 项变异检查，17 项有用例失败，1 项没有可观察的效果。
- 顺带保住的：竞技场、联赛和策略 AI 从来不需要 numpy，现在打一局内置玩家的对局也不导入它（`ai.neural.env` 只在算掩码时导入它）。
- 性能：竞技场随机对随机每秒 67.2 → 63.8 局（慢约 5%），原因定位到每个决策点多出约 5 微秒（给 `trace` 算动作的编号、准备并校验一步、协程的收发）；会思考的玩家看不出来。记下，阶段 3 把 `BattleEnv` 变薄时再看。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）。

### #33 — Draw from the generator of the battle and report through its outlet (phase 1a of the refactor)

**一局对局的场地（`Env`）自带取随机数的发生器和报告的出口；训练环境和策略 AI 的模拟对局把自己的设在场地上，不再在运行时换掉引擎模块里的 `random` 和 `print`**（纯结构改动，架构重构阶段 1a；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来 `BattleEnv` 用 `engine_scope`、`player_scope` 在引擎运行时替换引擎的模块，策略 AI 的模拟用 `Sandbox` 做同样的事（靠一把全局锁串行），同一个进程里两局对局不能同时跑。现在 `Env` 有 `rng` 和 `outlet` 两个属性，不给就是模块的 `random` 和内置的 `print`，以前每一局都是这样：`BattleEnv` 在自己那一局的场地上设自己的发生器和一个不出声的出口，队伍也用自己的发生器造；模拟的对局是场地的副本，副本的发生器是沙盒，不会继承被复制那一局的。两个 scope 删除。有意留在模块级的四处取随机数（`RandomPlayer` 选招；开局的定分级和性格；随机预置队伍的抽取；`lib/functions.py` 的 `gen_def_type`）挪动任何一处都会改某个驱动的取数次序，由 `tests/test_engine_rng.py` 列成名单，名单之外再出现一处就失败。
- 为什么：共享的模块状态是后面每一批都要碰的。不先清掉，竞技场接不上 `BattleEnv`，模拟层也换不成内核的副本。
- 怎样确认行为没变：`ce71285` 的 16 份基线在 Python 3.7.12 和 3.10.21 上各验 24 条命令，全部 `0 differ`（没有声明的差异，白名单为空；各驱动取数的次序不变）；新增 13 个用例（两局对局交错走步、分在两个线程里各等于单独打的那一局；取数的来源；模块级取数的名单）；全套测试 730 个通过；5 项变异检查，测试和记录都发现了。
- 和原来不同的一处：`Pokemon` 的构造函数原来把每一份配置打印一遍，这条打印删了（构造函数没有出口，也没有谁读它）。
- 还没有做的：`SIM_LOCK` 留着，`ai/smart_ai/brain.py` 还在拿它；阶段 3 把模拟层换成内核的副本时删。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面，对局默认的出口就是原来的 `print`）。

### #32 — Make the web server's limit test wait for the first page to have its place

**网页服务器“同时最多几局”的那条测试在机器忙时不再偶发失败**（只改测试，4 行）

- 修复前的症状：`test_how_many_battles_are_played_at_once` 连着开两个页面，指望第二个被告知服务器忙。服务器在一页握手之后、收完客户端可能早发的帧（最多 0.2 秒）之后才把它计数，这一小段时间里前后脚连上来的两页争最后一个位子，机器忙时可能是第二个抢到，测试随后等十秒等不到回话。#29 的更新日志里已经写着这条测试时过时不过；架构重构阶段 1a 和 2c 的验收链里各丢过一次（负载 250 以上）。
- 改了什么：测试先等第一页拿到位子，再连第二页。服务器没有动：它从不超过 `max_pve`，前后脚连上来的两页谁拿到最后一个位子，对访问者没有区别。
- 验证：把线程切换间隔调成 1 微秒（进程于是像在忙的机器上一样频繁换线程），修之前 150 次里失败 1 次，修之后连过 300 次（Python 3.10）；3.7 上 150 次通过。3.12.3 上在这个提交的导出上跑网页服务器、网页和联机服务器三个模块，117 个通过；修的那一条连跑 100 次，0 次失败。

### #31 — Emergency Exit: the game goes on when the Pokemon gives way

**紧急脱离发动之后对局不再中止**（修复；没有对应的待修条目，是写架构重构的可复制内核时发现的）

- 修复前的症状：带 Emergency Exit 的宝可梦被打到一半血以下、换下场的那一刻，对局报 `TypeError: '>=' not supported between instances of 'NoneType' and 'int'` 结束，竞技场、训练环境和线程版对局里都一样。500 套预置队伍都没有这个特性，所以基准一直没碰到。
- 原因：`Pokemon.damage` 向对局要了换人之后什么也没返回，造成伤害的那一招拿它和 0 比较。
- 修复后：`damage` 返回它造成的伤害，对局接着进行。
- 回归测试：`tests/test_engine_exit.py`，3 个：换人之后对局继续；只有一击把它打到一半血以下才换；招式造成的伤害和报的一致。
- 留下的：按规则是招式的效果结算完才换，现在是伤害落下的地方就换；这次没有动。
- 验证：L1。全套测试在 Python 3.10.21 和 3.7.12 上各 650 个通过（跳过 1 个），冒烟 1a、1b、2a、2b、3 通过；`ce71285` 的 16 份基线 24 条命令全部 `0 differ`。没有验证的：Windows。

### #30 — A Pokemon that switched out keeps the dex's types to itself

**换下过的宝可梦不再改图鉴的属性**（修复；没有对应的待修条目，是写架构重构的可复制内核时发现的）

- 修复前的症状：一只宝可梦第二次上场之后，被 Trick-or-Treat 或 Forest's Curse 加了属性、或者用了 Burn Up 去掉属性，这个物种在图鉴里的属性就跟着变了，同一进程里之后建出来的这个物种的宝可梦一开始就是改过的属性。循环赛、服务器、采集这类连着打好几局的场合，一招就改了后面所有的对局。500 套预置队伍都没有这三招，所以基准和测试一直没碰到。
- 原因：`Pokemon.reset`（宝可梦下场时调用）把图鉴条目的那份属性表直接给了它（`attr` 就是 `base_attr`），这三招又是原地改 `attr` 的。
- 修复后：`reset` 给它一份自己的表，和构造函数一样。
- 回归测试：`tests/test_engine_types.py`，5 个：加上或去掉的属性只留在这一只身上、图鉴不变；之后建的宝可梦从图鉴的属性开始；经引擎的回合走一遍，Trick-or-Treat 和 Burn Up 各一组。
- 验证：L1。全套测试在 Python 3.10.21 和 3.7.12 上各 652 个通过（跳过 1 个），冒烟 1a、1b、2a、2b、3 通过；`ce71285` 的 16 份基线 24 条命令全部 `0 differ`。没有验证的：Windows。

### #29 — Port the rebuilt setup dialog to the web client, lay the page out for phones, and rule that UI changes reach both clients

**网页客户端的对战设置追上桌面端，并且能在手机上用**（新功能加移植，修掉原待修清单第 92 条；给代理的规则也在这里改了。详细文档 [`WEB_CLIENT.md`](WEB_CLIENT.md)）

- 修复前的症状：#25 把桌面端的对战设置对话框按新设计重做了，网页上的还是之前那一个——四个标签页加一段文字预览，预置队伍不能搜索和收藏，随机队伍看不到抽到的是哪一套，文本解析得了就能开始，不看检查。窗口按桌面的尺寸排，手机上要缩放才看得全，靠悬停才看得到的信息在触屏上点不出来。
- 是什么：网页的对战设置按 #25 之后的桌面端重新移植。两栏：左边是分级、对手和队伍来源，右边是这个来源的页面、六张卡片和检查结果。预置队伍能搜索（名称、编号、精灵和标签）、按标签筛选、收藏、按默认 / 收藏 / 最近排序；随机队伍当场抽一套、可以换一套；粘贴和导入的队伍有文本视图；一只宝可梦的配置（努力值、能力值、招式、能不能 Mega）悬停或点卡片出来；只有通过检查的队伍才能点"开始对战"。人机对战里随机队伍打的就是对话框给玩家看的那一套，和桌面端一样。
- 怎么用：和以前一样，打开页面，菜单点 1（人机）或 2（联机）。手机上用浏览器打开服务器的地址就行。
- 手机布局：屏幕小于 960×560（桌面布局缩下去也看不清）起对战窗口换手机布局，竖屏是一栏、横屏是左右两块，控件和消息都不变；390×844、360×640、412×915、844×390、667×375、915×412 不用滚动，更小的屏幕整栏滚动。触屏上点一下出提示，按住看出招说明、松手不出招。对战设置在手机上是全屏的一栏，一只宝可梦的配置是贴着底边的卡片，底上一行固定是检查结果的简称、取消和开始；屏幕矮的时候（手机横过来、高不过 560 的窗口）这一行也换成检查结果的简称。对话框的按钮不小于 44 像素，输入框是 16 号字。
- 做法：对话框在 `web/setup.js`、`web/setup.css`（页面的第七个脚本）。页面不判规则，队伍由服务器调桌面端同一个函数检查。接口：新增 `/api/presets`（每套预置的名称、编号、六只、小头像的地址和标签）；`/api/team/preview` 改成返回 `main/team_preview.py` 的模型；`/api/team/check` 并进去，删掉；`team` 消息的随机队伍可以带 `preset_id`，服务器核对它存在、属于这个分级、通过检查，人机对战中由 `myPlayer.apply_team_choice` 交给玩家。小头像和精灵图的地址由服务器给（`WebServer.icon_url`、`sprite_url`，和 `main/team_art.py` 同一套规则：素材里没有的形态退回物种的图，不是图片的条目当没有），页面不再自己拼文件名；小头像的地址和桌面的 `mini_icon` 对图鉴全部 1240 个名字比过，两边一致。对战服务器的线上协议、桌面客户端、引擎没有改。
- 规则：[`agent_docs`](agent_docs/) 加了约束，以后界面改动不再只做一边。[`WORKFLOW.md`](agent_docs/WORKFLOW.md) 2.1 写明什么算界面改动、两边在同一个 PR 里一起改、以桌面为准、移植的是行为、网页要能在手机上用；[`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 5.8 是两边的验收；根目录 `CLAUDE.md` 的工作流程和自查里各一条。
- 有意不一样的地方都在手机和触屏上（两种手机布局、点一下出提示、全屏的一栏、贴底的配置卡片、矮窗口底上的状态），记在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节。桌面上对战窗口的样子和改动前一样。
- 验证：L2（接口有变化）。`tests/test_web_client_js.py` 29 → 35 个，`tests/test_web_server.py` 50 → 56 个。验收用的机器是 Python 3.11、没有 numpy 和 torch：界面、网页、服务器相关的 13 个模块共 350 个，失败的 24 个在改动前的代码上同样失败，`test_how_many_battles_are_played_at_once` 在那台机器上时过时不过；全套其余 20 个模块改动前后结果相同；神经网络的 10 个模块没有跑。语料随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后逐局比对 0 局不同；冒烟 1a、1b、2a、2b、3 通过。对战窗口：同一局录下来的消息依次交给改动前后的页面，1280×800 和 1000×700 各 10 张截图逐像素比，除战报里 "Replay saved: 路径" 那一行外最多差 68 个像素。对战设置：无头 Chromium 里用鼠标键盘从菜单走到"开始对战"，1280×800、1024×768、900×660 全过；用触屏事件走同一遍，390×844、360×640、768×1024、844×390、667×375、915×412 全过；预置、随机、粘贴三种来源各开一局真的人机对战，打的就是对话框最后显示的六只。
- 没有验证的：真机、iOS Safari、Firefox、软键盘弹出后的样子；和桌面对话框的对照只做到 node 里的测试拿桌面的 `PresetModel`、`PresetFilter`、`_show_status`、`check_json`、`setup_theme` 比同一批输入（验收的机器上离屏的 Qt 画不出字，样子只比了位置和大小）；高不过 560 的桌面窗口用鼠标没有走完一遍；联机没有在浏览器里实打。
- 留下的：待修清单第 97–102 条。

### #28 — Add the equivalence tool and the baselines of phase 0, and refresh the architecture proposal

**等价比对工具 `tools/equivalence.py`**（新功能，架构重构阶段 0 的护栏；测试在 `tests/test_equivalence.py`，新增 70 个；详细文档 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)）

- 是什么：重构方案（[`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md)）改引擎之前先立的护栏。改动之前录下一批对局，每个决策点（选首发、出招、倒下后的补位、回合内被强制的换人）记下被问的一方看到的观测、对方那一刻的观测、合法动作、上一点以来的事件和战报文本、交出的动作，另记对局怎么结束。改动之后按同样的动作重演一遍，逐点、逐字段比较，报出每一局第一处不同的位置和字段路径：改动之前录的记录在改动之后验证通过，这个改动就是等价的。工具不改引擎。
- 怎么用：`python tools/equivalence.py record --games 2000 --seed 2026 --mirror --out <仓库外的文件>` 录制；`python tools/equivalence.py verify <文件>` 验证，退出码 0 全部相同、1 有差异、2 记录不能用。有意要的差异用 `--known <规则.json>` 逐条登记并写明原因，登记了却没有出现的规则也算验证失败。`--driver arena` 是竞技场的方式，整局再打一遍，连它报告的东西一起比；`--mode ai` 让策略 AI 按录时的种子和采样数重新决策（无限时间预算），比选择和评分；`ui` 录线程版对局发给每个座位的消息和座位交出的动作；`bench` 测性能。
- 固定样本：`tests/equivalence_scenarios.json` 是 15 个固定场景（选首发、Mega、Z、挣扎、自主换人和被强制的换人、一步里几次暂停、双方补位、踩钉子再倒下、终局，以及已知的失败）；`tests/equivalence_ui_samples.json` 是 9 个界面样本（开局、普通出招、Mega/Z、回合内换人、双方补位、认输、重赛、两种断线重连）。
- 基线：`ce71285` 上的 16 份记录放在仓库外，引擎 4,215 局、竞技场 4,200 局、AI 60 局、界面 9 个样本（10 局），每份带清单（提交号、工作区和工具的摘要、解释器和依赖的版本、数据文件的摘要，以及每局的队伍文本、分级和种子）。桌面窗口和网页对这个界面样本各留了 25 份控件状态的记录，两者之间已有的三处差别登记在案，没有改。
- 文档：`docs/agent_docs/ACCEPTANCE.md` 5.3 到 5.7 和第 6 节改用这个工具做等价检查；重构方案按 `ce71285` 复核、改写并完成评审，阶段 0 已勾上，后面的阶段按 7.3 节的门槛推进；#29 合入之后方案跟着改了：两边同改的规矩、网页的对战设置、`web/` 的文件数和行数、测试的个数，待修清单里新记的那条顺延成第 103 条。
- 查明的事（文档第 8 节）：同一个任务在 `BattleEnv` 和竞技场里不是同一场对局，两边给引擎和玩家分随机数的办法不同，所以两份基线各比各的，阶段 1b 把竞技场接到 `BattleEnv` 上时要保住竞技场原来的取数次序；线程版对局（`Game.mainloop`）按座位线程醒来的先后收动作；逐点录制比空打慢 30 倍左右，只用于等价检查。
- 验证：L2。工具的 70 个用例在 Python 3.7.12 和 3.10.21 上各通过一遍；全套 717 个在两份解释器上各通过一遍（`master` 自己 647 个），跳过 1 个；阶段 0 最初是在 #27 的 `master` 上验的（705 个对 635 个），#29 合入后重验了这一遍。16 份基线记录在两份解释器上各验了 24 条命令（AI 的另按只重演动作验了一遍），全部 `0 differ`，8,475 局没有一处差异；#29 合入后在 `b16a216` 上拿同一份基线重验（Python 3.10，24 条命令），也全部 `0 differ`。线程版对局在固定场景下与 `BattleEnv` 逐点相同，随机抽的 180 局里分出胜负的 172 局也逐点相同。两个界面的控件状态记录整个目录重跑一遍，9,266 行逐行相同。变异检查：改伤害系数、屏蔽一条事件、改事件的文本、改观测的一个字段、翻一位掩码、改一步动作、改终局、改 AI 的一个评分，每一项都定位得到字段，撤回后恢复。冒烟 1a、1b、2a、2b、3 在两份解释器上通过。
- 没有验证的：Windows 上的界面（桌面窗口是离屏渲染的，Windows 字体换成了 Liberation）；断线重连的样本记的是窗口被告知了什么，不经过真的服务器；时间数字来自别人也在用的机器，只能当量级。
- 还没有做的：克隆时间（内核还没有 `clone()`）；驱动和比对两个界面的脚本还在仓库外，阶段 4 切换之前整理进 `tools/`；待修清单第 103 条按方案在阶段 2 之后单独修。

## 2026-12-01

### #27 — Add a web client: the battle window in a browser, served by the game server

**在浏览器里打开的同一个对战窗口**（新功能，建立在 #26 之上；详细文档 [`WEB_CLIENT.md`](WEB_CLIENT.md)）

- 是什么：桌面客户端能做的三件事都能在网页里做，人机对战、联机、回放。页面是对战窗口（`main/client_ui.py`、`main/client.py` 和登录、对战设置两个对话框）的 HTML、CSS、JavaScript 版本：控件同名、文字相同、行为相同。引擎不在浏览器里跑，还在服务器上跑。
- 怎么用：`python main/server.py` 的窗口多一行"网页端口"（默认 8080），点"启动服务器"时页面跟着起来，状态栏显示地址；别的机器用浏览器打开这个地址就是菜单，和 `run.py` 问的一样。不带窗口：`python main/web_server.py`（网页加联机服务器，需要 Redis），加 `--no-online` 只起人机对战和回放。起来之后打一行 `Web client: http://…/`。
- 做法：页面在 `web/`，六个普通脚本共用一个全局 `PBE`，没有构建步骤，没有依赖。`main/web_server.py` 只用标准库：提供页面和素材、两张启动要用的表（`/api/config`、`/api/moves`）、对战设置在 Python 里做的两件事（`/api/team/preview`、`/api/team/check`）、回放的存和读（`/api/replay/save`、`/api/replay/open`），以及两条 WebSocket。`/ws/pve` 在服务器上用 `Game(mode='1p')` 替页面打，和 `Client.start_local_battle` 一样；`/ws/online` 是到 `main/server.py` 的网关：校验页面发来的一切（动作是两个整数，队伍是线上形式，回放文件只用不加载任何类的 `Unpickler` 读），写成线上格式交给对战服务器，对战服务器分不出对面是桌面客户端还是网页，两边在联机里遇到的是同一个服务器、同一批账号。
- 接口：服务器窗口多一项网页端口（`ServerWindow.web_port_input`、`start_web`、`stop_web`），`main/server.py` 启动时导入 `main.web_server`（`DEFAULT_WEB_PORT`、`WebServer`）。对战服务器的线上协议、桌面客户端、引擎都没有改；对战服务器自己的修复在 #26。
- 有意改变的行为：服务器窗口点"启动服务器"时同时起网页客户端；网页端口被占着的时候弹一个警告，对战服务器照常运行。对桌面客户端没有别的影响。
- 和桌面客户端有意不一样的地方（登录对话框里不能改服务器地址、不写 `log.txt`、回放文件在服务器上、窗口在小屏幕上整体缩小等）、安全上的检查：见 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4、5 节。
- 验证：L2。新增 `tests/test_web_server.py` 50 个、`tests/test_web_client_js.py` 29 个；全套 635 个通过（`master` 自己 530 个），跳过 1 个。桌面窗口和页面逐控件对账：10 组配置 5,859 条记录 323 次点击一致，看得见的差异只有这台机器的字体造成的三类。在无头 Chromium 里用鼠标键盘从头走一遍，53 项检查全过，连跑三遍都是。拿 `master` 的桌面客户端（`a6d06eb` 的代码，离屏）对着网页实打联机，两种入座顺序各 16 项全过。语料随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后 0 局不同。冒烟 1a、1b、2a、2b、3 通过。
- 没有验证的：只在无头 Chromium、替代的字体下看过；Windows 上的观感、触屏和手机、别的浏览器没有跑；真的 Redis、TLS 没有试；对打的桌面客户端是 Linux 上离屏的 Qt，不是 Windows 上的。
- 还没有做的：页面的对战设置对话框还是 #25 之前的样子（待修清单第 92 条）；没有观战和棋谱列表（第 94 条）；是明文的 HTTP，服务器不检查 Host（第 93 条）。

### #26 — Fix the game server: pairing at once, writes to sockets, and clients that leave and come back

**对战服务器（`main/server.py`）原先没有测试**（新增 `tests/test_server.py`，26 个用例）。做网页客户端（#27）时它的联机测试反复出问题，又拿桌面客户端对着网页实打，逐个查出来的。线上协议没有变，桌面客户端不用改。这些修复放在一个 PR 里，没有一条一个：它们大多在同样几个函数里（`verify_client`、`send_message`、`remove_player`、`flush_server`），是同一批测试查出来的，逐条拆开多数要写两遍。

- 配对：两个客户端同一时刻登录（或者一个在请求重赛）时，各开一局等对手，谁都等不到。原因：`verify_client` 每个连接一个线程，找"等待中的对局"和开新局之间没有互斥。修复后：`Server._waiting_lock`，后到的进先到的那一局。守住它的：`tests/test_web_server.py` 里对着真的服务器的两个用例（随 #27 进来）。
- 没登录的连接：连上端口却没在三秒内发来登录行的连接（扫端口的、卡住的客户端）占一个没有名字的座位，下一个登录的人被配给它，一直等它出场。修复后：这样的连接没有座位。守住它的：`test_a_connection_that_does_not_log_in_gets_no_seat`（`tests/test_web_server.py`）。登录行来得比三秒晚的，登上了却排不进对局，这一条没有修：待修清单第 91 条。
- 往 socket 里写：对局的线程和客户端的线程直接往客户端的 `QTcpSocket` 里写，Qt 不允许：每发一个状态报一行警告，窗口的事件循环偶尔段错误，或者空转不停。修复后：谁要写都只把要写的字节交给窗口的线程（`Server._writing`），窗口线程自己的也排队，按提出的先后写出去，所以对局结束后不会再有"请出招"发到客户端。守住它的：`LinesToEverybodyTests.test_what_is_asked_for_is_written_by_the_window_s_thread_alone`，以及 `tests/test_web_server.py` 里对着真的事件循环的 `test_a_client_is_written_to_by_the_window_s_thread_only` 和 `test_what_was_asked_for_first_is_written_first`。
- 重连时补发的状态不是最新的：客户端不在的时候发给它座位的状态没有被记下；它重新登录的那一瞬间（登录行已经处理、新连接还没放进座位）发来的状态被丢掉；运营发给所有人的一行字占掉了补发的那一条，而且在第一个还没登录的客户端那里就停了。客户端拿着旧状态点了招，引擎等的是换人，按设计整局被结束。修复后：一个座位最新的状态总会记下，把新连接放进座位和补发在同一把锁里（`Server._seats_lock`、`Server._seat`），发给所有人的一行字不动补发的那一条。守住它的：`ComingBackTests` 的前两个，`LinesToEverybodyTests.test_a_line_to_everybody_leaves_the_last_state_of_a_seat_alone`。补发的仍是座位最后一条状态，已经答过的出招会再问一遍，这一条没有修：待修清单第 95 条。
- 对局结束后才回来的客户端：对局打完、从服务器上拿掉之后它才回来，连接线程抛 `KeyError`，客户端从此挂着，等不到任何状态。修复后：它被告知对局的结局，座位留着，可以重赛。守住它的：`test_one_that_comes_back_after_its_battle_is_over_and_gone`、`test_a_battle_the_server_lists_no_more`。
- 对局进行中座位被拿走：客户端离开两分钟后座位被拿出来时，原先先拿座位再结束对局，0 号位时两边都抛 `IndexError`，座位从此留在服务器的账上，再登录被当成重连到一局已经没有了的对战。修复后：先结束对局再拿座位（`Game.remove_player`）。对局的线程多半正在打一个回合，剩下的玩家是按位置找的，所以对局结束后玩家留在原处；从外面结束的对局不再往外发东西（之后再来的战报会被客户端当成对局还在打），也不再记战绩（对局这时候已经不在服务器上，去记是 `KeyError`）。守住它的：`LeavingMidBattleTests` 的七个，其中有对局的线程正停在一个回合里的那一个。
- 两个客户端都到了、对局还没标成"开始"的那一刻有一个走了：对局带着一个玩家走下去，死在自己的线程里。修复后：对局结束；还在等第二个客户端的对局不结束，留给下一个登录的人。守住它的：`test_one_that_leaves_as_the_second_client_comes`、`test_a_battle_that_waits_for_its_second_client_keeps_waiting`。
- 回合中间的换人：对局里用了 U-turn 这类招式，引擎会在回合中间等一方选出下一只；这时对局结束了（认输、关掉窗口），那一方不会再交出选择，对局的线程就一直等下去，开过这种对局的进程也退不掉。界面那边的玩家线程同理：对局已经结束、它自己的状态还没来得及改的时候，还在等窗口的答案，接着抛异常。修复后：对局一结束就不等（`Game.call_switch`、`main/ui_player.py` 的 `gen_valid_action` 和 `gen_valid_switch`）。守住它的：`test_a_switch_asked_for_inside_a_turn_is_not_waited_for_once_the_battle_is_over`、`PlayerOfAnEndedBattleTests`。
- 同时结束：一局对局被它自己的线程和拿走座位的线程各结束一次，后到的抛 `KeyError`。修复后：`Server.remove_game` 拿不到就什么都不做。守住它的：`test_a_battle_that_is_removed_twice`。
- 离开时的异常：对局结束后、或者点了"停止服务器"之后离开的客户端，在它的线程里抛异常；两条挨着发到的消息（出招后马上认输）被当成一条读，异常从槽里出来，PyQt5 会因此结束进程；"停止服务器"逐个结束对局的时候，对局自己的线程会把对局从清单上拿走，窗口那边还在遍历这张清单，也在槽里抛异常。修复后：都不会（`Server.split_messages`、`_read_data`、`_read_move`、`flush_server`）。守住它的：`MessagesOfAClientTests`、`StoppingTheServerTests`、`LeavingClientsTests`。
- 战绩：联机的战绩记反了，赢记在输的那个座位上；没人输的一局（回合上限）记成 1 号位赢。修复后：`Game._count_win`，赢记在没有输的那个座位上，没人输的不记。守住它的：`ResultCountTests`。
- 启动：按 README 的写法 `python main/server.py`，找不到仓库里的模块。修复后：能启动。守住它的：`RunningByPathTests`。
- 验证：L3（`Game.mainloop` 是对局流程的四个实现之一，动了它）。全套 556 个通过，跳过 1 个（`master` 自己 530 个）；语料随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后逐局比对 0 局不同；冒烟 1a、1b、2a、3 通过；变异检查 24 项，每撤掉一处修复都有用例失败。
- 没有验证的：Windows；真的 Redis（用的是替身）；Windows 上的桌面客户端联机。验收时联机的测试服务器有过一次两分钟不接受连接，之后 46 次没有再出现，原因没有查明：待修清单第 96 条。

### #25 — Rebuild the setup dialog after the design, and start a battle only from a team that passed the check

**载入界面按设计稿重做**（新功能加局部重写；设计稿在仓库外的 `~/pkm/ui/battle_setup_design`，"Midnight Arena"；测试在 `tests/test_ui_setup.py`，从 28 个重写成 76 个，新的 `tests/test_ui_setup_parts.py` 25 个，`tests/test_read_team.py` 新增 5 个）

- 用法：开局的设置对话框变成 1080×760 的两栏，最小 900×640，不超过屏幕。左栏是对战规则、分级、AI 对手及其行为说明和四个队伍来源；右栏是当前来源的页面、六张卡片的队伍预览和校验状态；底部是规则摘要和取消、开始。四个来源各一页，切到别的来源时各自的草稿留着：预置队伍（搜索、按标签筛选、按收藏或最近使用排序，收藏点星标）、从文件导入（可以拖放）、粘贴 Showdown 文本、随机队伍（进页面就抽好并显示，"换一套"再抽）。悬停或点击卡片，在旁边展开整套配置。收藏、最近使用和上一次的选择一起存在系统的应用设置里。详见根目录 README 的 "Playing against the computer" 和 [`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md) 的 5.8。
- 校验：四个来源走同一处 `main.team_preview.check_team`：逐只按引擎的方式解析（`lib.read_team.parse_team_sets`，读到坏的那只也不停），再跑引擎自己的数据检查（`legality_problems`，是 `legality_errors` 带位置的写法）。状态行只有未载入、不合法、无法校验、通过四种。不合法时每处问题是一个可以点的标签，写着"第几只 · 哪一项"，点了打开那一只并把问题写在里面。查的是引擎能查的（能不能解析、EV/IV 上限、性格、特性），不是分级禁用表。
- 有意改变的行为，两条：
  - 不合法的队伍不能开局。以前预览里只写一行"合法性警告"，照常开局；现在通过校验之前"开始对战"是灰的。
  - "随机队伍"在对话框里就抽好、显示并校验，同机的对局（人机、同机双人）打的就是预览里的这一套。由 `myPlayer.set_team` 在对局定下分级之后决定：对局的分级是抽到那套队伍的分级时打它，否则照旧从对局的分级里抽（把 `main.player.test_team` 设成别的分级的队伍时才会这样）。随机队伍仍不定对局的分级（`team_tiers()` 没变）。联机没有变：队伍串仍是 `RANDOM|分级`，不带抽到的那套，由服务器抽取，所以联机时不一定是预览里的那套。抽到的那套不能按编号发：按编号的预置会定下对局的分级，两个各在别的分级里抽随机队伍的玩家就会打成 Ubers 对 OU。
- 模块：`main/team_selection.py` 拆出 `main/team_preview.py`（校验、卡片、详情）、`main/team_browser.py`（预置队伍的数据、模型、代理）、`main/setup_theme.py`、`main/setup_widgets.py`、`main/team_art.py`（精灵图和小图标）。`lib/read_team.py` 多了 `parse_team_sets` 和 `legality_problems`，`parse_team_sheet` 和 `legality_errors` 的行为不变。对话框的构造参数和 `get_setup()` 没变；`main/client.py`、`main/client_ui.py`、服务器和引擎都没有改。
- 顺带改的一处（单独一个提交）：[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 5.7 列的界面测试模块还是 #9 之前的样子，说 `main/login_diag.py` 没有测试，漏了 `tests/test_login_dialog.py` 和 `tests/test_ui_switch_slots.py`。
- 验证：L2。全套 530 个通过（`master` 自己 452 个），跳过 1 个；把配置目录指到别处再跑一遍，测试不写玩家自己的设置。引擎语料：随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后 0 局不同。冒烟 1a、1b、2a、2b 通过。另用脚本走真正的入口 `run_client_1p()` 的七个场景：预置、随机、粘贴、粘贴后被拒再改对、文件、取消、再战。随机队伍那一段做了变异检查。离屏渲染看过 1080×760 和 900×640 两种尺寸。
- 没有验证的：Windows 上的观感、手感和高 DPI；联机没有真的连服务器打，只确认了队伍串和服务器那一侧的代码没有变。

### #24 — Play every game between teams of one tier, with the tier chosen first in the setup dialog

**一局只用一个分级**（新功能；测试在 `tests/test_tiers.py`，新增 28 个，`tests/test_ui_setup.py` 新增 7 个、改写 6 个，`tests/test_ui_client.py` 改了 1 处断言）

- 用法：人机模式的开局设置对话框最上面多一行"分级"（OU、Ubers、UU），先选它。"预置队伍"只列这个分级的队伍，"随机队伍"从这里抽，电脑对手的随机队伍也从这里抽。自定义队伍（文件、粘贴）照给定的打。代码里 `read_team(tid=0, tier='uu')` 只在 UU 里抽。
- 对局怎么定分级：发队伍之前 `Game.give_tier` 先定分级，之后双方的随机队伍都只从这里抽（`Player.team_tier`、`Player.random_preset_team()`）。顺序是：有人按编号指定了预置队伍，就用那套队伍的分级；否则用给随机队伍选的分级（先入座的一方优先）；都没有就随机抽一个。所以 AI 对 AI 的每一局也是同一分级，一方的随机队伍跟着另一方按编号指定的队伍走。两边各按编号指定了不同分级的预置队伍时，两支都照选的打。
- 分级按队伍集划分（`lib/read_team.py` 的 `PRESET_TIERS`）：001–152 是 OU（001–051 和 152 是项目原有队伍），153–391 是 Ubers，392–501 是 UU。跟的是队伍来自哪个队伍集，不是禁用表：按 Showdown 最终的第七世代分级，OU 的 152 套里有 42 套、UU 的 110 套里有 29 套带着所在分级禁用的宝可梦，记在待修清单第 90 条。自己往 `team/` 里加的文件，编号不在这三段里就不属于任何分级：按编号能加载，但不在对话框任何分级的列表里，工具的随机配对也不用它。
- 同机双人和联机：同机双人（`run_client_2p`）的对局是先选的玩家定的分级，第二个玩家的对话框开在这个分级上、不能改。联机时队伍串带着分级（`RANDOM|分级`、`TEXT|分级|base64`，`PRESET|编号` 的分级按编号算），服务器照旧把队伍串装到座位上，对局按上面同一条规则定分级，`main/server.py` 没有改。服务器的配对本身还是先到先配，记在待修清单第 89 条：两个不同分级的预置队伍会遇上，后入座一方的随机队伍跟的是对局的分级，不一定是他自己选的。
- 工具：随机配的两支队伍是同一分级的（`pool_of_one_tier`）：`ai/arena.py`、`ai/league.py`、`ai/neural/collect.py`、`ai/neural/compare_runs.py`、`ai/neural/selfplay.py`（训练的对局和评估）。队伍池只有一个分级时不为分级多抽随机数，配出来的对局和以前逐局相同；`--teams` 给了队伍照给的打。`usable_team_ids()` 不再返回不属于任何分级的预置。
- 接口：`read_team(tid=0, tier=…)`、`list_preset_team_ids(tier=…)`、`preset_tier`；`Player.team_tiers()`（玩家类说出自己对分级的要求）、`Game.give_tier()` 和 `Game.match_tier`；`TeamChoice.tier`；`TeamChoice.to_wire()` 的三种串（旧串照样能读）；`TeamSelectionDialog(tier=…)`、`Client_UI.ask_battle_setup(tier=…)`；`compare_runs.team_pairs`。按编号加载队伍不变，`read_team(tid=0)` 不给分级时仍在全部预置里抽。
- 有意改变的行为：对局里的随机队伍不再跨分级，工具在默认队伍池上的随机配对也是。队伍给定的对局（录下的每一局、回放、语料）和以前相同：`SyncGame` 只在有玩家自己选队伍时才定分级。根 `README.md`、`CLAUDE.md` 和 `docs/ai/README.md` 相应改了。
- 验证：L3（动了 `Player` 基类、对局流程里发队伍之前的一步和队伍串）。全套 452 个通过（`master` 自己 417 个），冒烟 1a、1b、2a、2b、3 通过。新用例放到 `master` 的代码上跑：`tests/test_tiers.py` 28 个没有一个通过，新版 `tests/test_ui_setup.py` 在那边导入不了。变异检查 24 项，每项撤掉一个决定，都有对应用例失败（其中 4 项失败的用例比我预计的少，核对后是预期写错，不是用例漏）。语料在 `master` 和本次提交上各录一份、逐局比对，全部相同：随机和旧 AI 在原有 49 套上 300 局；策略 AI 对旧 AI 24 局（固定时间预算，含决策和评分）；两个随机 AI 在 110 套 UU 上 2000 局；两个旧 AI 在 238 套 Ubers 上 2000 局；随机对旧 AI 在 152 套 OU 上 1000 局。有意改变的那部分单独看过：默认队伍池（全部 500 套）上随机对旧 AI 300 局，`master` 有 183 局两边不同分级，这里是 0（OU 89、UU 111、Ubers 100）。
- 没有验证的：界面只跑了离屏测试和离屏渲染，Windows 上的观感请过一遍；联机没有实际跑过（这台机器没有 Redis，服务器也没有测试；服务器拿到两个队伍串之后做的事，由 `tests/test_tiers.py` 照 `verify_client` 的调用方式测了）；`compare_runs.py`、`selfplay.py` 没有按命令行跑（配对有单元测试）。

### #23 — Import the UU team collection as presets 392-501

**预置队伍从 390 套变成 500 套**（2026-11-30 收集的 gen7uu 队伍：Smogon 论坛五个 UU 帖子里链接到的 pokepast.es 粘贴 97 套，data.pkmn.cc 的样本队伍列表 13 套；回归测试在 `tests/test_read_team.py`，新增 1 个、改写 1 个）

- 用法：新队伍是 `read_team(392)` 到 `read_team(501)`，没有空缺。`read_team(tid=0)` 现在从 500 套里抽，设置对话框的"预置队伍"标签页同样列到 501。
- 数据：110 套，一个源文件一套，编号 = 来源编号 + 391。源数据里有 12 支队伍出现了两次（两个帖子各贴一次）：9 套只是出场顺序、招式顺序不同，3 套努力值差 4–8 点，照源数据都留着，和 OU、Ubers 一个文件一套的做法一致；以后要去重，删掉那 12 个文件即可，不用重新编号。500 套全部能加载、通过合法性检查。
- 源数据的 5 处笔误导入时改掉了：`Florges-White` 写成 `Florges`（图鉴里外观形态只是本体条目下的一个名单，没有自己的条目），`Fightinium-Z`、`Fightnium Z` 是 Fightinium Z，`Leftover` 是 Leftovers，一行努力值 `4SpD` 补回空格。三个道具名不改的话，宝可梦会带着一个没有效果的道具上场。
- 编码器编号：#22 之后新名字要登记，`python -m ai.neural.ids --write` 追加了 8 个道具（Aloraichium Z、Black Glasses、Bright Powder、Decidium Z、Flame Orb、Metal Coat、Soul Dew、Thick Club），道具表从 169 行到 177 行，其余编号不动。之前训练的检查点照常加载，这 8 个道具对它是"未知"。
- 待修清单：第 82 条扩成八种专属 Z 石，101 套带其中一种，Z 招式点不出来，还会被拍落。新增第 84 条：Thick Club、Soul Dew、Bright Powder、Weakness Policy、Power Herb 五种道具在引擎里没有任何效果，43 套带；第 85 条：Heal Block 不拦回血；第 86 条：Magnet Rise 用过之后不换下场就永不失效；第 87 条：外观形态的名字读不进来；第 88 条：非幽灵系的 Curse 用完，对方身上一直带着"被诅咒"的标记，策略 AI 的估值会读到它。第 76、83 条补了在 500 套上的实测：beta 旧 AI 对上其中 363 套连首发都选不出来；第 83 条在 UU 队伍上又见到两局。
- 有意改变的行为：随机预置队伍里会出现 UU 队伍。有 UU 队伍的对局约 11% 打到回合上限算平局，其他预置是 0.5–1%，这一批里受队伍多。`training_state.identity` 随 `team/` 变化，之前的训练不能接着续跑。
- 验证：全套 417 个通过（`master` 自己 416 个），冒烟 1a、1b、2a、2b 通过。`master` 的 390 套逐套比对加载结果，和 `master` 相同。原有 49 套上，随机对旧 AI 的 300 局、策略 AI 的 24 局语料，改动前后逐局相同。500 套每套 12 局、两种座位共 12000 局：引擎里没有一局崩溃，357 局打到回合上限，12 局被中止，都是第 83 条。500 套里的 137 种道具、131 种特性名都对照过 Showdown 的数据，没有写错的；Mega 石、通用 Z 晶体、石板、树果都在引擎的表里。
- 没有验证的：UU 分级禁用表没有离线核对；攻击招式的伤害公式没有逐个审计（UU 用到的 54 个变化招式逐个用过了：完全没有效果的，除了已经记在第 42、43 条里的 Perish Song、Recycle、Refresh、Spite，只有第 85 条的 Heal Block）；界面只跑了离屏测试；beta 旧 AI 没进扫描。

### #22 — Keep the numbers of species, moves, items and abilities written down, and only append to them

**神经网络查嵌入表用的编号改成写在文件里、只往后追加**（此前不在待修清单上；回归测试在 `tests/test_neural_ids.py`，新增 15 个用例）

- 症状：网络靠编号查四张嵌入表（宝可梦、招式、道具、特性）。编号原先每次导入编码器时按名字排序现算，道具和特性还要看 `team/` 下的预置队伍，所以数据或预置队伍里一有新增，排在后面的名字编号全部移位。存下来的网络多半不报错，而是查到别的名字的向量，编号超出表的才崩。#18 和 #20 相隔不到一小时，各移动了一次：修改前的 `master` 上有 852 个种类、143 个道具、22 个特性的编号和归档检查点训练时不同。数据以后还会增加，不能每次都重训。
- 后果（以归档的 10000 局模型的种子 0 为例，#18 之后的代码，归档的前 150 局教师数据，16332 个决策）：388 个出不了招，其余 14.6% 出的招变了，和教师出招的一致率从 89.7% 掉到 78.1%。
- 修复后：编号写在 `ai/neural/ids.py` 的四张表里，第几行就是几号，0 是"未知"，只往后追加，删掉的名字编号保留。开头是 #18 之前的顺序，在那之前训练的检查点原样可用；#18、#20 新增的接在后面，其中 #20 的 14 个道具就是用新命令在 #20 之上追加的。编码器按表查，没有编号的名字是"未知"，照常出招。`Net.load` 按当前的表建网络，旧检查点的行按编号原样放回，多出来的行是零，等于未知，下一次训练时才开始学。
- 用法：数据、图鉴或预置队伍里来了新名字，`python -m ai.neural.ids` 列出还没有编号的，加 `--write` 接到各自的表末尾；有名字没编号时 `tests/test_neural_ids.py` 会失败。
- 验证：新用例按摘要固定了各表开头的那批编号；旧的 1239 / 860 / 149 / 271 个名字逐个核对过，编号与 #18 之前相同，按编号查到的基础值和招式数据也相同。归档的 10000 局模型（种子 0）在修复前后看同样 16332 个决策：普通特征完全相同；16075 个编号未变的决策出招全部一致；其余 257 个都在同一局，那里有一只百变怪的特性被 #18 从 Transposer 改成了 Imposter，其中 8 个决策换了招。把 `ai/neural/model.py` 换回原来的，5 个加载用例失败；把 `ai/neural/encode.py` 换回原来的，3 个编号用例失败。全套测试 416 个通过。
- 连带：[`ai/DNN_AI.md`](ai/DNN_AI.md) 的部件表加了 `ai/neural/ids.py`，第 2 节加了这两条命令和一段说明。

### #21 — Fix the crashes of Skill Swap and Gastro Acid, and keep a league test to its own marker file

三件互不相干的小事，合成一个 PR。前两件是引擎崩溃，都是打预置队伍以外的队伍时碰到的，预置队伍里没有这两招；回归测试在 `tests/test_engine_skill_swap.py` 和 `tests/test_engine_gastro_acid.py`，各 4 个用例。

- **Skill Swap 遇到不能交换的特性就崩**
  - 症状：两边的特性有一个不能交换时（Stance Change、Battle Bond 等），对局以 `TypeError: can only concatenate str (not "bool") to str` 结束。队伍多样性试点（#19）的评估里有 5 局这样中止。
  - 原因：`main/utils.py` 里这一招的代码先把对方的特性写给使用者，`Pokemon.set_ability` 拒绝时返回 `False`，代码随后把这个返回值当成使用者原来的特性，写给了对方。
  - 修复后：被拒绝时谁也不换，和游戏里这一招失败一样。其余不变。
- **Gastro Acid 一用就崩**
  - 症状：抑制成功就以 `TypeError: can only concatenate str (not "NoneType") to str` 结束。是修 Skill Swap 时在它下面几行发现的。
  - 原因：特性变更的日志（`main/log.py`）要一个名字，被抑制的特性没有。Trace 到被抑制的特性时也一样，原先同样会崩。
  - 修复后：日志写明特性被抑制。处理这一招的那一行还把 `==` 写成了 `in`，行为上没有差别。
- **联赛工具的一个测试和别的测试进程共用一个标记文件**（`tests/test_genius_styles.py`，新增 1 个用例；只改测试）
  - 症状：`test_a_game_whose_worker_died_is_played_again` 让一个工人进程"死一次"，靠系统临时目录里一个固定名字的文件。两个测试进程同时跑时（两个 worktree、两个会话），后来者读到对方的标记，工人不死，用例以 `0 != 1` 失败；三个同时跑，12 次里 12 次失败。
  - 修复后：标记文件按测试进程的编号命名；新用例同时起两个测试进程，两个都要通过。
- 顺带：`tests/test_smart_ai.py` 里一句注释把"比估计的更耐打"写成了"更脆"，只改注释。
- 验证：两个崩溃的新用例在 `master` 上分别以这两个 `TypeError` 结束（7 个和 3 个错误），修复后通过。两个崩溃修复各自改动前后录 2000 局随机队伍、2000 局 AlphaPlayer 对 AlphaPlayer 的语料，逐局相同。真实 OU 队伍上各 2180 局：Gastro Acid 逐局相同，Skill Swap 只有原先崩掉的 8 局不同，现在打到最后。全套测试 401 个通过。
- 没有对照游戏核对的：被抑制的特性再遇到 Skill Swap、Simple Beam、Worry Seed 和 Trace 时的行为。引擎只是把特性置空，这样的招式照样生效，Trace 的使用者会得到一个空特性。

## 2026-11-30

### #20 — Import the Ubers team collection as presets 153-391

**预置队伍从 152 套变成 390 套**（2026-11-30 抓的 pokepast.es gen7ubers 队伍；回归测试在 `tests/test_read_team.py`，新增 3 个、改写 1 个）

- 用法：新队伍是 `read_team(153)` 到 `read_team(391)`，180 号空着。`read_team(tid=0)` 现在从 390 套里抽，设置对话框的"预置队伍"标签页同样列到 391。
- 数据：238 套，编号 = 来源编号 + 152。来源 028 号（即 180 号）没有导入，那份粘贴里一只宝可梦给了两套努力值。26 套里的 Ditto 只会 Transform 一招，照 049 号的写法写满四行。390 套全部能加载、通过合法性检查。
- 解析（`lib/read_team.py`）：性格行写在 IVs 之后也认，data.pkmn.cc 就这样导出，这一批里只有 370 号的一只。原来这种写法整只解析不了（报"无法解析队伍片段"），现在正常加载。
- 合法性检查：没写性格和中性性格（Hardy 等五种）不再算问题，这一批里有 6 只是这样。`gen_stats` 对它们不加不减（同一只宝可梦，Jolly 的速度是 105，不带性格是 96），AlphaPlayer 带这样的首发各打 50 局没有出错。别的未知性格仍然报出来，改成"不是真实性格"。特性池从这只宝可梦的基础物种、各形态和变化前的形态一路收集：Groudon-Primal 导出时带的是 Drought，原初回归之前的特性。
- 连带：待修清单第 82 条扩成六种专属 Z 石，98 套预置队伍带其中一种，Z 招式点不出来；条目里原来只写了 Mewnium Z，把 Marshadium Z 记成格斗属性也不对（它升级的 Spectral Thief 是幽灵属性），已改正。新增第 83 条：AlphaPlayer 被迫换人时找不到候选就换到 0 号位，那一格倒下了对局就中止。
- 有意改变的行为：随机预置队伍里会出现 ubers 队伍。Groudon、Kyogre 的 Primal 形态和 Necrozma 的各个形态按形态条目直接打；原初回归和 Ultra Burst 没有机制，宝珠和 Ultranecrozium Z 是死道具。粘贴的队伍文本里性格行在 IVs 之后的，原来加载不了，现在能加载；没写性格或中性性格的，原来在预览里有一条警告，现在没有。编码器的道具表按队伍文件里出现的名字建，从 155 行长到 169 行，特性表还是 270 行，之前训练的检查点不能直接加载；`training_state.identity` 随 `team/` 变化。
- 验证：全套 392 个通过（`master` 自己 390 个），冒烟 1a、1b、2a、2b 通过。#18 之前就有的 52 套（001–051 和原来的 `team/ex`）逐套比对加载结果，和 `master` 相同。能用的 49 套上，随机对旧 AI 的 300 局、策略 AI 的 24 局语料，改动前后逐局相同。390 套每套 12 局、两种座位共 9360 局：引擎里没有一局崩溃，55 局打到回合上限算平局，12 局被中止，都是第 83 条。
- 没有验证的：界面只跑了离屏测试。

### #19 — Record the team-diversity pilot on random teams

只改文档。第 17 节的留出验证之后做的试点，记在 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 18 节；执行情况在[审计方案](plans/AI_EXPERIMENT_AUDIT_20261130.md)第 8 节。

- 做了什么：教师（`SmartPlayer`）在 600 支随机组成的队伍上自对弈 12000 局。在这份数据上训出的模型和预置队伍数据训出的归档模型放进同一赛程，对 Smart 比较，共 25500 局。判定规则在开跑前落盘，门槛只看归到网络的异常。
- 结果：按预先规则确认。没见过的随机队伍上，随机队伍数据训出的 `r120` 对 Smart 是 12.33%，预置队伍数据训出的 `u10` 是 7.33%，差 **+5.00 [+2.10,+7.87]**；严格等预算的对照（`r36` 减 `p`）是 **+3.57 [+0.80,+6.50]**。
- 收益只落在随机队伍上：91 套真实 OU 队伍上五个模型都在 7.6%～10.2%，这一列各差值的区间都含零。只在随机队伍上训练的模型，在预置队伍上比 `u10` 低 20.60 个点：每个模型都只在它的训练队伍池里打得好。
- 队伍多了以后再加数据，在没见过的随机队伍上开始有帮助（+3.00 [+0.10,+5.80]）；见过一支队伍仍然值 4～6.5 个点。
- 含义：队伍池有用，但只到和训练数据同一种类的队伍。不在随机队伍上做 100000 局采集；下一步用真实 OU 队伍当队伍池，再做一次留出。
- 顺带：25500 局评估里 24 局引擎崩溃，没有一局归到网络。其中 Baneful Bunker（原待修清单第 25 条）和混乱自击（原第 2 条）的崩溃已由 #17 修复，Skill Swap 的崩溃另行修复。
- 日志：这一天早先的条目原先各自插在不同的空档里，为了让同时开着的 PR 互不冲突。这里按编号重新排了序，条目的文字没有变。
- 验证：第 18 节的 73 个数字逐个对照实验目录的汇总文件、逐局记录和九个训练日志。没有运行测试，只动了文档。

### #18 — Import the OU team collection and unify preset naming to NNN_slug.txt

**预置队伍从 51 套变成 152 套，文件统一叫 `team/NNN_说明.txt`**（2026-11-30；叠在 #17 上，合之前先合 #13 和 #17。数据是从 pokepast.es 抓的 100 套 gen7ou 队伍。回归测试在 `tests/test_read_team.py`，新增 23 个用例；`tests/test_ui_setup.py` 新增 2 个，`tests/test_engine_abilities.py` 新增 1 个）

- 用法：`read_team(1)` 到 `read_team(152)`，编号就是文件名开头的三位数。`read_team(tid=0)` 还是在全部预置队伍里随机抽，现在是从 152 套里抽；设置对话框的"预置队伍"标签页也按编号列。
- 命名：原来的 51 套编号不变，文件名后面加上队伍的说明（`team/17` 变成 `team/017_zard_x_gastrodon_balance.txt`）；原来的 `team/ex` 是 152 号；新导入的是 052–151 号，等于来源编号加 51。`team_info.txt` 删掉了，它写的两句（49、50 号是测试用的）进了文件名。只写数字的旧文件名（`team/17`）仍然认，同一编号两种写法并存时取 `NNN_说明.txt`。
- 解析（`lib/read_team.py`）：pokepast.es 的导出每行行尾带空格，带昵称和 `Happiness:` 这类引擎用不上的行。在 #12 理整齐文本的那一步之后，再去掉这些元数据行、把昵称去掉（`normalize_team_text`）。两个招式挤在一行的（`Toxic/Haze`），或者读完不到 4 个招式的，直接报错并说明原因：正则式遇到斜杠就停，后面的招式行会悄悄丢掉。Ditto 只有一招，照 49 号原来的写法把 Transform 写满四行。
- 合法性检查（`legality_errors`）：努力值和个体值的上限、性格、特性是不是这只宝可梦（或它的形态）能有的。它单独一层，只提醒不拦截：设置对话框把查出来的问题列在预览里，查不出问题才写"已通过合法性检查"。不查重复的宝可梦，引擎接受，测试套件也故意这么组队。152 套全部能加载、全部通过检查。
- 数据：图鉴补上 Gastrodon-East（原 `PENDING_ISSUES.md` 第 4 条；041 号和 093 号需要它），49 号的 Ditto 特性从编造的 `Transposer` 改成图鉴里的 `Imposter`。来源里 044、046 两套（即 095、097 号）的粘贴里留着两个选项（`Jolly / Timid Nature`、`Diamond Storm / Moonblast`、`Thunder Wave / Flash Cannon`），各按第一个导入。带 Mewnium Z 的 Mew 点不出 Z 招式，记成清单第 82 条。
- Imposter（原第 53 条，已删）：引擎的入场变身只认 `'Transposer'` 这个图鉴里没有的名字，所以只改 49 号的数据会让它的百变怪反而不变身。这个 PR 的第一个提交让引擎认 `Imposter`，49 号的百变怪和改动前一样一上场就变身。
- 有意改变的行为：49 号的 Ditto 特性名变了，对局行为不变；别处来的带 Imposter 的百变怪（比如粘贴的队伍）现在入场会变身，原来不会。以前能加载但少了招式的队伍文本，现在报错并说明原因。编码器的表按队伍文件里出现的名字建，道具从 149 行长到 155 行，特性从 271 行变成 270 行（`Transposer` 没有了），原来训练的检查点不能直接加载；`training_state.identity` 把 `team/` 下的文件也算进去，随之变化。
- 验证：全套 386 个通过（叠在 #17 的 360 个上，加本次 26 个）。冒烟 1b、2a、2b 通过。冒烟 1a 在本分支单独跑时 500 局里有 7 局崩，都是 138 号那只带 Salac Berry 的 Kommo-o，正是 #13 修的崩溃；把 #13 的修复叠上来之后 0 局崩。49 号对局行为不变：它自己的 100 局随机对旧 AI、100 局旧 AI 对旧 AI 的语料，改动前后逐局相同。原来能加载的另外 49 套上，随机对旧 AI 的 300 局、策略 AI 的 24 局语料，改动前后逐局相同。原来能加载的 50 套逐套比对加载结果（种类、道具、特性、性格、努力值、个体值、招式、能力值、属性、体重），和 `master` 相同，只有 41、49 号如上所述不同。152 套每套 12 局、两种座位共 3648 局（叠在 #17 和 #13 上）没有一局崩，13 局打到回合上限算平局。
- 没有验证的：界面只跑了离屏测试，没有看真实窗口；带 Ubers 队伍的那一批还没有进仓库。

### #17 — Fix six engine crashes met when other teams are played

**六个一用就崩的地方**（2026-11-30 给导入的队伍做对局扫描时发现；回归测试在 `tests/test_engine_moves.py` 和 `tests/test_engine_abilities.py`，新增 9 个用例。原来的 51 套预置队伍里只有第一条碰得到，所以之前的整体验证没有遇到别的；#8 之后设置对话框可以粘贴任意 Showdown 文本，玩家现在就会碰到。同一个扫描里的第七个，能力树果，记在 #13。）

- **混乱自击（原 `PENDING_ISSUES.md` 第 2 条，已删）**
  - 症状：带 Tough Claws 的宝可梦混乱时打到自己，对局就崩，抛 `TypeError: argument of type 'NoneType' is not iterable`。
  - 原因：自击按 `ConfusionHit` 这个招式结算，它没有 `flags`，`Utils.calc_dmg` 里对它做 `'contact' in flag`。
  - 修复后：没有 `flags` 就当空的。原条目说 Strong Jaw、Reckless、Mega Launcher 读 `flag` 的写法相同、按代码看也会崩，这次验证了，四者都崩，现在都不崩。自击不是接触招式，Tough Claws 不给它加成。
- **Future Sight（原第 24 条的崩溃部分）**
  - 症状：首发还没有换过时，第一次对它用 Future Sight 就崩，抛 `AttributeError: 'Pokemon' object has no attribute 'future'`。
  - 原因：`Pokemon.future` 只在换下时的 `reset()` 里初始化，`__init__` 里没有。
  - 修复后：在 `__init__` 里初始化。这一条剩下的规则错误（当回合就打中对方，两回合后不再结算）还留在清单里，条目按复核的结果重写了。
- **Baneful Bunker（原第 25 条，已删）**
  - 症状：用 Baneful Bunker 的当回合，对方用接触招式来打就崩，抛 `TypeError: Pokemon.add_status() missing 1 required positional argument: 'env'`。
  - 原因：给攻击方下毒时少传了 `env`。
  - 修复后：用接触类特性下毒时的同一个调用，攻击方中毒，对局继续；不接触的招式照旧被守住，谁也不中毒。
- **阿尔宙斯带 Z 纯晶**
  - 症状：带 Z 纯晶的阿尔宙斯构造不出来，抛 `KeyError: 'Normalium Z'`。
  - 原因：多属性（Multitype）只跟石板走，代码却把 Z 纯晶也拿去查石板的表。
  - 修复后：只查石板，带 Z 纯晶的阿尔宙斯保持普通系。
- **Z-Memento、Z-Parting Shot（原第 27 条，已删）**
  - 症状：一用就崩，抛 `AttributeError: 'Pokemon' object has no attribute 'slotCondition'`。
  - 原因：Z 效果记在了宝可梦身上一个不存在的属性里。
  - 修复后：记在这一方的场地状态里，之后换上来的宝可梦回满 HP 并解除异常。Parting Shot 自己的效果（降能力和换人）仍然没有实现，见清单第 41 条。
- **Mega 进化**
  - 症状：魔法空间、笨拙或查封生效的回合里下 Mega 进化的指令，或者石头已经被拍落之后，抛 `TypeError: 'NoneType' object is not subscriptable`。
  - 原因：`mega_evolve()` 从 `item` 里读石头名字末尾的 X 或 Y，这三者会让它当回合为空，拍落之后也没有了。
  - 修复后：从 `base_item` 读，Mega 石不受这三者影响；手里没有石头时，这个指令按普通招式打出去。
- 验证：全套 360 个通过（原来 351 个，加上本次 9 个），冒烟 1a、1b、2a、2b 通过。原来的预置队伍行为不变：能用的 49 套上，随机对旧 AI 的 300 局、策略 AI 的 24 局语料，改动前后逐局相同。把导入的 152 套 OU 队伍（另一个 PR）叠在本分支和 #13 上，每套 12 局、两种座位共 3648 局：改动之前那一遍扫描记录到的 759 局里崩了 31 局（Future Sight 25、Baneful Bunker 3、能力树果 3）；只有前三个修复时 3648 局里崩了 1 局，是混乱自击；现在没有一局崩，其余 13 局打到回合上限算平局。
- 没有验证的：阿尔宙斯、Z-Parting Shot、Mega 进化三个是在 Ubers 队伍的对局里遇到的，那一批队伍还没有进仓库；它们在修复之后的对局扫描，留到那批队伍的 PR 里记。

### #16 — Record the team-holdout validation

只改文档，没有改引擎、训练和采集代码。审计方案（[`plans/AI_EXPERIMENT_AUDIT_20261130.md`](plans/AI_EXPERIMENT_AUDIT_20261130.md)）的 P2：第 16 节确认的扩容收益，能不能到达网络没见过的队伍。

- [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 17 节记录队伍留出验证：50 支预置队伍固定留出 10 支作测试队伍，训练和验证都排除它们；对照数据不排除，但与留出数据逐位置决策数相同。留出模型、对照模型各两个数据规模，三个种子，和归档模型一起打同一赛程，共 162000 局。判定规则在训练开始前落盘。
- 结果：按预先规则不判定，4 个格子的异常率达到 1%，全是 AlphaPlayer 自己的非法动作；主要指标 −0.20 [−3.57,+3.38]。描述性的结论三个种子、三个对手方向一致：没见过某支队伍的模型执掌它，对 Smart 只有 7%～12%，见过它的对照模型有 33%～42%；留出模型之间的扩容在见过的队伍上 +6.87，在没见过的队伍上没有可测的提升；见过的队伍上留出模型与归档模型相当。事后补的探索性评估（54000 局，不属于预注册）表明问题主要在执掌陌生的队伍，不在对手陌生。
- 含义：在同样这 50 支队伍上继续加数据，收益落在见过的队伍上，对队伍之外没有帮助；扩大采集之前先验证队伍的多样性。
- 审计方案加第 7 节，记 P2 的执行情况和它与原文的出入；文件顶部的状态行原先还写着 30000 局重训在等结果，改成现在的状态。
- 顺带核实的两件事在别处修了：待修清单原第 14 条（旧 AI 被锁招时交出非法动作）在这里复现并量出了比例，由 #10 修复；策略 AI 记账步骤的 `KeyError: 'roost'`（216000 局里 37 次）由 #15 修复。
- 验证：第 17 节的 72 个数字用脚本逐个对照实验目录的 `summary.json`、训练日志和数据清单，都一致；新加的链接能打开。权重、数据和记录在仓库外，不加入 Git。

### #15 — Fix the strategy AI's stand-in lacking the roost volatile status

**策略 AI 的替身对象缺 `roost` 键**（此前不在待修清单上；回归测试在 `tests/test_smart_ai.py`，新增 1 个用例）

- 症状：我方上一回合的攻击打中的是对方刚换上的宝可梦，它是飞行系，它那一边的场上有撒菱。这时策略 AI（`SmartPlayer`）的日志里出现 `KeyError: 'roost'`。一次 216000 局的评估里出现了 37 次。
- 原因：`ai/smart_ai/brain.py` 的 `_seen()` 给"只凭观测知道"的对方宝可梦造一个替身对象。`_learn_bulk_on_entry()` 用这一击造成的伤害估计换上来那只的耐久，要先扣掉它踩入场钉子付出的血（`hazard_hp()`）；场上有撒菱时 `imm_ground()` 去读它的 `roost` 状态，决定飞行系踩不踩，而替身的临时状态只有 smackdown、magnetrise、telekinesis 三个键。
- 影响：这一步在 `_choose()` 里包在 `_guard` 中，异常被接住，当次的决策照常做出，对局不崩。丢掉的是那一次对换上来那只耐久的估计；这对之后的决策有多大影响没有量化。
- 修复后：替身带上 `imm_ground()` 读的每一个临时状态。决策逻辑没有别的改动。
- 验证：新用例 `CalibrationTests.test_a_flying_replacement_over_my_spikes_is_measured` 让盔甲鸟（Skarmory）踩着我方的撒菱换上场、挨我方一击，断言它的耐久系数记成 0.75（这一击实际造成的伤害是预测的 75%；要是把撒菱的账算在它头上，会记成 0.44 左右）。只撤掉这一处修复重跑，它是 `tests.test_smart_ai` 38 个用例里唯一失败的，报的就是这个 `KeyError`。在 `master` `232cece` 上全部测试 337 个通过（原有的 336 个加新用例），冒烟 1a、2a 通过。

### #14 — Let a game that is ended before it has started wind down

**开局阶段被结束的对局收不了场，进程退不出**（做 PR #8 时发现；回归测试在 `tests/test_game_shutdown.py`，新增 8 个用例，用真实的线程）

- 症状：窗口在设置对话框之后马上关掉时，对局还在等玩家选队伍，或者正在加载队伍。`shutdown_and_join()` 抛 `IndexError`（它要给还没有队伍的一席生成界面状态），窗口把这个异常吞掉了，但等着的那几个线程永远不停，进程没有窗口却一直活着。队伍已经加载完、正在写开局日志时被结束，则会有一个已经在路上的信号盖过 `End`，玩家线程被要求选首发，然后一直等下去。
- 原因：`Game.update` 不看这一席有没有队伍就生成状态；`force_end` 之后到达的信号照常送给玩家，把 `End` 覆盖掉；玩家线程只看自己的状态，不看对局是否已经结束；`wait_team_config_if_needed` 的循环不看结束信号。
- 修复后：某一席还没有队伍时 `Game.update` 什么都不发。对局结束之后，`End` 以外的信号不再送达玩家（`Player.signal`、`UI_Player.signal`）。玩家线程的几个循环每轮都看对局是否结束（`Player.game_ended`），自己的状态说什么都不算数。等队伍配置的循环随对局结束而返回，对局线程在那两处直接退出，不再去发队伍、写开局日志。对局正常打完和认输这些路径的行为没有变。
- 验证：三种时机（等队伍配置、加载队伍中、写开局日志）各用脚本在改动前后复现。改动前前两种 `shutdown_and_join()` 抛异常，进程到超时被杀时还没退出；改动后三种都不抛异常，对局线程和两个玩家线程全部结束，进程正常退出。另在分支上用真实线程完整打了两局（Alpha 20 回合、Random 82 回合），结束后只剩主线程。全套 332 个通过。
- 没有改、没有验证的：待修清单第 73 条里对局线程会一直等着的另外两种情形（线程因引擎异常死掉时不调 `force_end()`，`Game.call_switch` 等的时候不看 `end`）没有动。等第二个玩家的那段循环也加了同样的出口，但联机这一侧没有测试：某一席在拿到队伍之前掉线时，服务器上的对局现在是收场而不是抛异常，这一点没有实际跑过。

### #13 — Fix the crash when a stat berry is eaten

**能力树果一吃就崩**（此前不在待修清单上；回归测试在 `tests/test_engine_items.py`，新增 3 个用例）

- 症状：宝可梦带着 Liechi、Ganlon、Salac、Petaya、Apicot 树果，血量降到四分之一以下、吃到树果的时候，引擎抛 `KeyError: None`，对局中止。预置队伍里没有这些树果，所以基准和测试都没碰到过；别的第七世代 OU 队伍的对局里出现了。
- 原因：`main/pokemon.py` 的 `damage` 先用 `use_item()` 把树果消耗掉，再拿 `self.item` 去查它加哪一项能力，这时道具已经空了。
- 修复后：先记下是哪一颗树果再吃。其余不变。
- 验证：新用例让血量在四分之一多一点、带着树果的 Starmie 挨一下 Tackle，对应的能力升一级，对局接着打；旧代码上两个树果用例都以这个 `KeyError` 结束。改动前后各录 2000 局随机对局和 2000 局 AlphaPlayer 对 AlphaPlayer 的语料，逐局相同。全套测试在开 PR 时的 `master` 上 327 个通过，在合入 #12 之后的 `master` 上 346 个通过；冒烟 1a、1b、2a 通过。

### #12 — Parse team text with extra blank lines, trailing blanks or Windows line endings

**队伍文本抄得随意一点就加载不了，报错也看不懂**（做 PR #8 的设置对话框时发现；回归测试在 `tests/test_team_text.py`，新增 7 个用例）

- 症状：两只之间多一个空行、或第一只前面多一个空行，报 `构建宝可梦失败: '\nserperior'`；行尾多几个空格，报 `无法解析队伍片段`；Windows 换行（`\r\n`）时每一只都是 `无法解析队伍片段`。
- 原因：`lib/read_team.py` 的 `parse_team_sheet` 只按恰好两个换行切开，名字的正则式里 `\s` 能吃掉换行，多出来的空行就粘在下一只的名字前面；行尾的空格和 `\r` 则让后面的行对不上。
- 修复后：解析前先把文本理整齐（`_tidy_team_text`）：统一换行，去掉行尾的空格和队伍前后的空行，再按一个或多个空行切开。正则式本身没有动。本来就解析不了的内容照旧报错，文字没变。
- 连带：能加载的 50 套预置队伍逐套比对，改动前后只有一处不同，它本身就是个缺陷：`team/36` 最后一行带两个空格，暴鲤龙的第四招原先加载成 `'Substitute  '`（名字里带着空格），现在是 `Substitute`。预置文件没有改，有一个用例守住这种情况。
- 验证：引擎语料随机对随机 2000 局里 1 局不同（第 587 局，49 号对 36 号队伍，就是上面那一处造成的），旧 AI 对旧 AI 2000 局 0 局不同。全套 331 个通过。
- 没有验证的：带 BOM 或制表符的文本，以及 Showdown 导出里可能有的其他行（标题行、`Level:`）。它们照旧解析不了，报错文字不变。

### #10 — Keep the old AIs to the moves the engine still allows

**旧 AI 被锁招时交出非法动作**（原 `PENDING_ISSUES.md` 第 14 条；回归测试在 `tests/test_old_ai.py`，新增 5 个用例）

- 症状：`AlphaPlayer`（`lib/tool.py`）和 `BetaPlayer`（`lib/tool2.py`）的宝可梦被锁招时会选一个被屏蔽的招式，引擎报 `Garchomp cannot use Stealth Rock now!`，对局中止。典型的一幕是预置队伍 40 的烈咬陆鲨（隐形岩、地震、逆鳞、剑舞）：出过逆鳞被锁住之后，对方换上妖精系。AlphaPlayer 对 AlphaPlayer 的 4000 局里（预置队伍 40、26、35 交换座位），执掌 40 号队的一方对 35 号队有 20% 的对局、对 26 号队有 7% 因此中止，共 244 局。
- 原因：两个 AI 给候选打分时只看掩码允许的招式，但所有候选的权重都是零时（比如唯一能用的招式对场上目标无效，锁招期间又不能换人），不看掩码直接出第 0 招。原条目说的"没有引用 `move_mask`"不对。挑衅之后、别的招式没有 PP、讲究类道具锁招之后也会走到这个出口：随机队伍的 2000 局里有 9 局。
- 修复后：这时出掩码仍然允许的第一招；一招都不允许时照旧出第 0 招，由引擎换成挣扎。其余局面不变。
- 验证：AlphaPlayer 对 AlphaPlayer 改动前后各录一遍（`ai/neural/collect.py`），随机队伍 2000 局、上面的预置队伍 4000 局。不同的只有原先被中止的 253 局，它们都从那一步接着打完，出的正是引擎在那一步唯一允许的招式；其余 5747 局逐局相同。全部测试由 293 个增加到 298 个，都通过。冒烟 1a、1b、2a 通过。AlphaPlayer 对 RandomPlayer 100 组对的胜率 73.6% → 73.4%，中止 2 局 → 0 局。
- 连带：待修清单第 80 条的现象不能再用它原来的命令复现，已在条目里注明；[`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 5.3 节和 [`SMART_AI.md`](ai/SMART_AI.md) 里对这一条的引用一并更新。

### #9 — Open the battle window centred, elide long names in the switch slots, check the login form first, and add a .gitignore

四件互不相干的小事，合成一个 PR：界面审查（[`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md)）的第 13 条后半、第 14、15 条，和原 `PENDING_ISSUES.md` 第 17 条。

- **窗口居中（第 15 条）**：战斗窗口固定 1130×720，原先把左上角放在 (300, 300)，768 像素高的屏幕上底部会出屏。现在开在鼠标所在屏幕的正中，避开任务栏占用的区域。没有做的：允许窗口缩放，那要把按坐标摆放的控件改成布局。
- **换人槽的名字（第 13 条后半）**：战斗界面下方的六个换人槽原来 `name[:10]` 硬切，`Landorus-Therian` 显示成 `Landorus-T`。现在放不下就按槽位在图标旁边剩下的宽度省略（`Landorus-…`），放得下就完整显示（`Fletchinder`）；悬停里仍是完整名字。宽度用槽位自己的字体实测，换字体不用改数字。
- **登录对话框（第 14 条）**：用户名为空、端口不是 1～65535 的整数时，原来是对话框先关掉、主窗口再弹警告，整个表单要重填。现在对话框自己先校验：不过就在字段下面写明原因，对话框保持打开，保留已填的内容并选中要改的那一栏。端口留空仍按 12345。主窗口 `toggle_connection` 里接着做的三段检查随之删掉。
- **`.gitignore`（原 `PENDING_ISSUES.md` 第 17 条）**：仓库原先没有忽略规则，`build/`、`dist/`、`log.txt`、`replays/`、各级的 `__pycache__/` 和第一次启动时解压出来的 `resource/icon/` 都是未跟踪文件，一次 `git add -A` 就会全部进仓库。现在这些，连同 `temp/` 下新出现的文件，都不再出现在 `git status` 里；`temp/` 里已有的两个脚本照旧跟踪。只加具体路径的规矩不变，见 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 第 3 节。
- 测试：`tests/test_ui_client.py` 的 `WindowPlacementTests` 1 个，改动前窗口在 (300, 300)，用例失败。新增 `tests/test_ui_switch_slots.py` 5 个、`tests/test_login_dialog.py` 6 个；在改动前的代码上前者导入失败（没有这个函数），后者 6 个里 5 个失败。全套 336 个通过。
- 离屏渲染看过换人槽那一行和带错误提示的登录对话框。
- 没有验证的：Windows 真实显示环境下的观感。

### #8 — Let the player set up a battle: paste a team, read the full preview, pick the opponent

界面审查（[`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md)）的第 11、12 条。两处都在开局的设置对话框里，所以放进同一个 PR。

- **队伍的来源**：对话框改成四个标签页，从文件导入、粘贴 Showdown 文本、预置队伍、随机队伍，原先不能粘贴。预览原先只列六个名字，现在显示引擎实际加载到的内容：每只的道具、特性、性格、努力值（个体值不是默认值时才列）和招式。
- **记住上次的选择**：来源、预置编号、上次的文件、粘贴的文本和对手强度存进系统的应用设置（Windows 的注册表），不落在仓库里。下一次开局和 Rematch 都从这里开始。
- **对手强度**：离线对电脑时对话框最上面多一行，在 genius、smart、alpha、random 里选，对这一局生效。beta 不给选，它一成的对局会崩在自己的代码里（待修清单第 76 条）。
- **开局顺序**：为了让第一局的对手也能选，从"先建对局再问"改成"先问、再按答案建对局"。`Game(mode=…, ai_level=None)` 和 `build_ai(level=None)` 多一个可选参数，不给就是原来的 `AI_LEVEL`，所以命令行、无界面的工具和已有的测试都不受影响。第一局和 Rematch 走同一个入口 `Client.start_local_battle`。
- **有意改变的行为**：开局时在对话框里点取消直接退出程序。原先会弹一句提示再打开对话框，而对话框是模态的，用户没有办法退出。Rematch 时取消照旧只是关掉对话框。双人模式（`run_client_2p`）的两个窗口也改用这个对话框选队伍。
- 用法：`python run.py`，选 `1`。
- 测试：新增 `tests/test_ui_setup.py` 19 个，`tests/test_ui_client.py` 新增 7 个，其中一个用真实的对局线程走完"窗口 → 设置 → 开局 → 收到选首发的提示 → 关窗口"。全套 324 个通过（原有 298 个，加上本次新增的 26 个），是在合入 #10 之后的 `master` 上重放的分支上跑的。
- 等价证据：一局真实对局的 414 条界面消息分别喂给改动前后的战斗界面，415 条快照、11 组控件 0 差异；引擎语料随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后 0 局不同；冒烟 1a、1b、2a、2b 通过。
- 没有验证的：Windows 上的观感，以及记住的选择在注册表里的读写。

### #7 — Fix the client UI state machine and show the battle's status on screen

**界面状态机**（回归测试在 `tests/test_ui_client.py`，离屏运行）

- 联机 Rematch 原先不清场：旧战斗日志残留，回放快照跨两局累积，第二局结束时不再自动存回放，Replay 会把两局连着播。在线分支现在和离线分支一样先清场。
- Connect 按钮在异步连接刚发起时就显示 Disconnect，连接失败只往日志写一行，按钮不复位。现在发起后显示 `Connecting...` 并禁用，连上才变 Disconnect，失败或断开回到 Connect。
- 对局进行中也能点 Load 去加载回放，之后实时的日志会混进加载的回放里。现在对局进行中拒绝加载。
- 换人槽的图标开箱时缺失。现在第一次启动时从素材仓库的 `icon.zip` 自动解压。
- 引擎发来没有胜负的 `End` 时，界面原先把按钮又亮起来，点了没有反应。现在锁住输入并提示 "Battle ended"。对局线程直接崩掉、什么信号都不发的那一半，仍要等 [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 第 73 条。

**界面上的状态显示**（`tests/test_ui_status.py`，26 个用例）

- 战斗日志下面新增条件面板，三行 `FIELD`、`YOU`、`FOE`：天气、场地、伪天气和各自的剩余回合；双方场上的隐形岩、撒菱层数、毒菱、黏黏网、各种墙和顺风、许愿。以前这些要么藏在回合徽章的悬停里，要么完全看不到。
- 每只在场宝可梦的名字上方多一个小胶囊：异常状态、能力等级（升红降蓝）、临时状态。
- 回合徽章下面多一条按阶段变色的提示：选招，选换上的宝可梦，等对方出招，胜利或失败，回放进度。
- 有意改变的行为：日志的可视高度少了 52px；回合徽章的悬停文本和面板用同一份清单（伪天气不再显示内部键名）；`flush_ui` 把待处理的操作请求复位。
- 临时状态的剩余回合数现在看得见（`Taunt 3`）。AI 本来就读得到；要不要给玩家看，等用户定。

**实现时顺带修掉的**（用例都在 `tests/test_ui_client.py`，最后一条在 `tests/test_genius_ai.py`）

- 选了招式之后界面上没有任何标记：`send_action` 把选中的按钮加粗，可带属性色的招式按钮本来就是粗体，Mega 招更是连加粗都没有。现在选中的按钮保持属性色并加一圈亮边，下一次状态到来时恢复。用例 2 个。
- 场上的名字标签把放不下的部分直接裁掉，"Landorus-Therian Lv.100" 显示成 "Landorus-Therian L"。现在只省略名字，性别和等级始终保留，完整文字在悬停里。用例 2 个。
- 每刷新一次界面，控制台多一条样式表警告：隐藏 HP 条的样式写的是 `rgb(0,0,0,0)`，Qt 只认 `rgba()`。用例 1 个，接住 Qt 的消息来断言没有警告。
- 悬停文本里对方的异常状态写成 `Status:par`（我方是 `Status: par`），临时状态用裸逗号拼接。用例 2 个。
- `test_whole_games_are_played_with_legal_actions` 断言 Genius 两局都赢，却没有给引擎播种，第二阶段的回看又按墙钟截断，谁赢靠运气：没改过的代码上跑 14 次失败 3 次。现在走同文件里的 `_replay_game`，在平均负载 145 的机器上连跑 4 次都过。只动了测试。

**文档**

- README 的界面截图换成现在的界面。它是离屏渲染的，字体和 Windows 上的不完全一样。
- [`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 5.7 节：界面已经有一部分自动化测试，改掉"没有"的说法。
- [`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md)：界面审查的方案，哪些做了、哪些没做标在条目上。

**验证**（在最终的代码上）

- 全套测试 293 个全过。
- 引擎语料：随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后 0 局不同。
- 界面语料：一局真实对局的 274 条快照逐条比对原有的控件，只有名字标签不同，就是上面那一种省略号。
- 冒烟 1a、1b、2a、2b 通过；三个带界面的模式离屏启动，没有异常。
- 没有验证的：Windows 真实显示环境下的观感。

### #6 — Move art assets out to a pinned PBE_assets submodule

素材迁到独立的仓库，本仓库不再带着 167M 的图片。

- `resource/pkm/`（约 167M）、`icon.zip`、`bg.png` 迁到素材仓库 [`PBE_assets`](https://github.com/Rinascere0/PBE_assets)，以 submodule 挂在 `resource/assets/`，钉在 tag `v1.0.0` 对应的提交 `35db502`；本仓库只留程序图标 `resource/avatar.png`。2296 个素材文件从本仓库删除。
- 项目全称 `Pokemon_Battle_Env`，文档里简称 **PBE**。
- 历史没有重写（用户选定）：旧的 clone 里仍然带着那 167M，分离止住的是今后的膨胀；要小的 clone 用 partial 或 shallow clone。
- `client_ui` 用 `assets_root` 解析立绘和背景的路径。submodule 没有初始化时，战斗日志里给出取素材的命令，不再是一片空白。README 写了 clone 之后的 submodule 步骤。
- 换人槽的图标这一步还要按 README 手动解压；下一个 PR 改成第一次启动时自动解压。
- 素材仓库的首提交清理过重复和意外的文件：4 个内容相同的 `(1)` 副本、空文件 `type`、多余的 `substitute.png`。带弯撇号（`farfetch’d`）、双点（`mime-jr..`）、百分号（`zygarde-10%`）的文件名是引擎查找时用的，没有动。
- 行为不变的部分：立绘、背景和窗口图标显示出来和以前一样，只是读的路径变了。
- 验证：导出本分支，submodule 在位时窗口能起来，立绘和背景从 submodule 加载；不在位时日志给出命令；`run.py` 的回放模式离屏启动没有异常；引擎测试 57 个通过。没有验证的：Windows 真实显示环境下的观感。

- Land changes through squash-merged pull requests; key the changelog by pull request number：流程改动。改动经 PR 进 `vibe`，由用户 squash merge，一个功能更新点合并后是一个提交；更新日志改为按 PR 编号分组，条目和改动进同一个 PR，不再为日志单独提交。细则见 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 第 3、5 节。

### #5 — Record the league-opponent pilot and the 30000-game teacher data stage

- [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 15 节记录联盟对手试点：2000 局 Smart 对阵五种性格的 Genius（只学 Smart 的座位），对照 1000 局 Smart 自对弈，三个种子、基线配置。league 减 control 对 Random/Alpha/Smart 为 −3.38/−3.47/−5.28 个百分点，对 Genius 对手的增益小且不显著：按这套协议没有明确收益，不支持扩大本次采集。两臂的决策数和更新步数没有对齐，league 的镜像对局跨了训练/验证集，这个负向结果不否定分布覆盖。
- 第 16 节记录 30000 局阶段：以 10000 局为前缀扩到 30000 局，基线配置三个种子从头重训（第一次训练在第 4 轮中断，由 `ai.neural.supervise` 监督的重训完成）。赛程 `918273653` 上对 10000 局模型（单位：个百分点）：Alpha +3.78 [+0.67,+6.62]，Smart +5.39（150 组对，区间含零）。另开独立赛程 `918273655`，每模型每个对手 500 组对，判定规则在开打前落盘：Smart **+8.73 [+4.90,+12.75]**，Alpha +4.83、Random +3.02，确认。
- 两次评估逐局核对配对一致。独立确认逐局记录了失败的责任方：22 局失败没有一局归到网络，6 局是对手 AlphaPlayer 自己交出非法动作，16 局是待修清单第 2 条的引擎崩溃；去掉有异常的对局对后差值几乎不变。第 13 节"新模型无效出招中止也更少"一句当时没有记录责任方，据此更正。
- 限制如实记下：只有三个训练种子；预置队伍与训练重叠，不是未见队伍泛化；固定 40 epoch 的扩容同时把更新步数增加约三倍；对 Smart 仍低于均势。确认评估第二次启动时 `ai.league.run_jobs` 的进程池 37 分钟没有返回一局，根因没有查到，改用带截止时间的小批次进程池完成，对局、赛程和规则不变（与待修清单第 81 条是同类现象，没有修）。只改文档，未改引擎、训练、采集代码；权重和数据归档在 `ai/models`、`ai/games`，不加入 Git。

### `efe57ac` — Add resumable imitation training and supervised experiment recovery

- 原监督训练检查点只含权重，`--resume` 会重建 AdamW 与退火日程，无法等价续训；新增 `--resume-training`，在完整 epoch 边界原子保存和恢复模型、优化器、调度器、历史、最佳模型及 RNG，并校验数据、源码、配置和 Torch 版本。原权重暖启动语义保留。
- 新增按内容哈希定位的重放特征缓存、进度 JSON，以及 `python -m ai.neural.supervise` 的阶段监督：5 秒心跳、真实退出码、时限和有上限的检查点恢复。监督心跳失效仍须核对 PID。用法见 [`ai/DNN_AI.md`](ai/DNN_AI.md)。
- `tests/test_rl_training_state.py` 新增 8 个用例，覆盖连续/恢复等价、暖启动后恢复、不兼容数据/日程、原子写失败、缓存一致性、子进程失败、有限重试和超时。全套 253 项通过（后补暖启动用例前）；最终领域测试和独立暂存副本各 32 项通过。CPU/CUDA 恢复与修改前后确定性小语料一致，四项采集/竞技场冒烟通过。
- 记录实验独立审计及恢复计划：复用已核对的 30000 局数据，保持基线配置，从头重训三个种子并接自动评估。运行产物不加入 Git；未将中断的第 4 epoch 或尚未完成的评估当作扩容结论。

### `62e6a1b` — Add compare_runs and record the teacher-data experiments

#### Compare frozen policies on a shared paired evaluation schedule

- 新增 `ai/neural/compare_runs.py`，冻结模型用相同队伍/种子交换场地，记录逐局结果、异常率、配对 bootstrap 区间与模型间差值。CLI 小规模冒烟和正式 10,000 局评估均完成。

#### Record recovery experiments and prioritize teacher data validation

- 记录两条 PPO 各 200 轮与教师扩容的统一评估：1000 局教师模型对 Alpha 得分率 76.80%，相对原 300 局提升 16.55 个百分点；当前 PPO 延训退步。下一步验证多个训练种子，暂缓搜索投入。
- 补充里程碑进度；新记待修第 80 条（中止对局标签汇总）和第 81 条（长教师采集进程池停滞，已用有截止时间的小批次完成本轮采集，根因未定位）。模型、数据和实验日志保留在本地，不加入 Git。

#### Validate teacher data gains across three matched training seeds

- 补训 1000 局的种子 1、2，并重训 300 局的种子 0、1、2；固定结构和 40 epoch，仅策略损失，使用最后一个 epoch；1000 局种子 0 复用已验证权重。新赛程种子 918273646，每模型每对手 1000 局，共 12,000 局。
- 三种子对 Alpha 的平均得分率由 61.27% 提高到 74.13%，平均提升 +12.87 个百分点，训练种子和对局对的分层配对 bootstrap 95% 区间 +8.57～+17.00。下一阶段可扩大至 3000 局，暂缓搜索和当前 PPO 配置；本轮尚未启动该采集。
- 核对全部模型元数据、结构与逐局赛程，归档新增权重和完整日志，更新正式文档与里程碑。没有改变训练代码，不重复已通过的代码测试；模型、数据和实验产物留在本地，不加入 Git。

#### Add explicit reference/candidate comparison to compare_runs

- `compare_runs.py` 原先把试点模型名（`baseline`/`alpha40`/`teacher1000`/`teacher300`）写死在建议逻辑里，新的数据量实验无法指定自己的参考与候选。新增 `--reference`/`--candidate`（须成对提供、须为两个不同的已提供模型）和 `compare_selected()`：按命名报告对照、与模型顺序无关，建议受两模型异常率门槛约束。
- 回归测试 `tests/test_rl_comparison.py` 4 个：模型逆序、新模型名、异常率门槛、CLI 缺伙伴校验。4 个通过。

#### Record teacher-data scaling and checkpoint/config experiments

- [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 9–14 节记录实验系列：3000 局阶段完成；检查点选择（最佳验证 epoch 对第 40 epoch，加教师 SmartPlayer 作更强对手）；q 损失试点（无明确收益）；容量/正则网格（无明确胜者，c3_small_reg 按效率采纳）；10000 局阶段（对 Alpha +5.42 个百分点，教师差距 28%→35%）；c3 在 10000 局复测（对 Alpha 各种子全正、区间跨零，按效率采纳）。
- 每个实验用新配对赛程、交换场地、SmartPlayer 时间预算固定为无穷、按训练种子与共用对局对的分层配对 bootstrap。评估脚本在仓库外 `../pokemon_experiments/`；未改引擎、训练、采集代码。模型、数据和实验产物留本地，不加入 Git。
- 如实记录：10000 局阶段脚本 `gain_supported=False` 是参考模型 teacher3000 seed0 对 Alpha 异常率恰好 10/1000=1.0% 触发严格 <1% 门槛（9 局 aborted+1 crash），新模型各格 ≤0.1%；差值与区间本身明确为正、跨种子一致。

## 2026-11-29

### `b123178` — Add self-play reinforcement learning; fix its evaluation and hangs

#### Self-play reinforcement learning: rollouts, PPO and the round loop

- 自博弈强化学习（[`plans/DNN_AI_PLAN.md`](plans/DNN_AI_PLAN.md) 第 7 节的方案 B）的工具：[`ai/neural/rollout.py`](../ai/neural/rollout.py) 把一局打成训练轨迹（奖励按势函数塑形 γΦ′−Φ，终局胜 +1、负 −1、打到 150 回合上限给 −0.1 防拖延，GAE 算优势；同一对队伍、同一个引擎种子换边各打一局降方差；镜像局两个座位都学，对快照和 `AlphaPlayer` 只学学习的一方）、[`ai/neural/ppo.py`](../ai/neural/ppo.py) 做裁剪代理目标 + 价值平方误差 + 熵奖励的更新（q 头不学）、[`ai/neural/selfplay.py`](../ai/neural/selfplay.py) 是命令行：对手从"当前策略的镜像、历史快照、`AlphaPlayer`"的池里按权重抽，当前权重存在 `ai/models/<名字>/latest.pt`，中断过再跑同一条命令就从它接着来，每 2 轮存一个快照，每 4 轮对 `RandomPlayer` 和 `AlphaPlayer` 各评估几十局。15 个测试在 `tests/test_rl_selfplay.py`。从 300 局模仿的权重出发的两轮试点（每轮 8 局、4 个进程）全程跑通，约每轮 10 秒；胜率数字还在小样本的噪声里，正式训练没有跑。详见 [`ai/DNN_AI.md`](ai/DNN_AI.md)。

#### Fix the selfplay evaluation: score games by the arena's keys

- 修复前：`ai/neural/selfplay.py` 的 `evaluate()` 读对局结果里不存在的 `outcome` 键（`ai.arena.play_one` 返回的键是 `reason`），带 `--eval-every` 的自博弈训练在每一次评估时都死于 `KeyError: 'outcome'`——run r1 在第 4 轮（第一次评估）上当场退出。
- 原因：评估的计分表达式假设了一个竞技场没有给过的字段，改竞技场返回格式时没跟上。
- 现在：计分走 `win_credit()`，读 `play_one` 实际返回的键：赢 1 分、诚实的平局（到回合上限等）0.5 分、输和被网络自己打崩的对局（`reason` 以 `crash: ` 开头）0 分。
- 回归测试：`tests.test_rl_selfplay.py` 的 `test_an_evaluated_game_scores_win_tie_crash_and_loss`，用 `play_one` 的真实键形覆盖赢 / 平 / 崩 / 输四种结果（修复前该表达式对任一结果都抛 KeyError）。

#### Prevent self-play hangs on invalid actions and failed workers

- 修复 r1 在第 159 轮后挂起：`Aborted` 跨进程恢复保留玩家编号，非法内置动作仅中止该局并丢弃轨迹，采样与评估有超时，结果线程死亡及时退出并安全清理进程池缓存。
- 新增分段运行的原始退火日程参数，失败评估不再计为平局，日志及时刷新。
- `tests/test_rl_recovery.py` 新增 9 个回归用例，覆盖真实 spawn、异常传输、失效结果线程与超时等。全套 242 测试通过；干净导出副本的 43 个相关测试通过；2000 局固定种子 Alpha 语料修复前后无差异，四项冒烟通过。

### `415893c` — Add GeniusPlayer, its five characters and the league tool

- 先读 AI `GeniusPlayer`、它的五种性格和联赛工具 `tools/ai_league.py`。详见 [`ai/GENIUS_AI.md`](ai/GENIUS_AI.md)。
- 联赛工具加固：工作进程意外退出时，它手里那一局会重排，不再永远等下去；每局结束就落盘。
- 顺带修的测试：`tests/test_genius_ai.py` 的两个"信念学习"测试会随机失败。现在用固定种子回放，并把 AI 的时间预算设成无限：只播种不够，AI 的采样数还会随机器负载变化。

### `184cb8f` — Fix Mold Breaker, Unaware, Shield Dust and several move effects

四批引擎修复，各批带自己的回归测试：

| 修复 | 回归测试 |
|------|----------|
| Mold Breaker / Teravolt / Turboblaze | `tests/test_engine_mold_breaker.py` |
| Unaware、Shield Dust、两个拼错的特性名 | `tests/test_engine_abilities.py` |
| Flying Press、Rage、Uproar、Sparkling Aria、三个牙齿招 | `tests/test_engine_moves.py` |
| 锁定类招式的回合数、Uproar 防睡眠、Freeze-Dry、治愈异常的日志 | `tests/test_engine_moves.py` |

#### Mold Breaker: damaging moves ignore the foe's ability again

- 修复前：Mold Breaker 的 Excadrill 用 Earthquake 打 Levitate 的 Latias-Mega，提示 "It didn't effect"。Teravolt、Turboblaze 相同。
- 原因：`use_move` 第二遍重算能力值时没有带 `moldbreak`，目标特性被重新打开；另外 `Pokemon.calc_stat` 判断的是已经被置空的 `self.ability`，应该看 `current_ability`。
- 现在：攻击招式结算期间目标特性被关掉，招式结束以及 U-turn / 红牌强制换人之前恢复；`switch_on` 里 Trace 读 `current_ability`。只对攻击招式生效。

测试：新增 `tests/test_engine_mold_breaker.py`，19 个。

#### Unaware works, Shield Dust no longer raises, two misspelled abilities

**Unaware 完全无效**

- 原因：`Utils.use_move` 对双方能力值算两遍，第二遍（招式真正结算用的那遍）丢了 `raw` 参数。
- 现在：Unaware 忽略对方的攻 / 防 / 特攻 / 特防等级；速度、命中、闪避等级照常计算；混乱自击按自己强化后的能力值计算。

**Shield Dust 挡下追加效果时报错**

- 修复前：抛 `TypeError`，日志的关键字写成了 `log=`；而且对没有追加效果的招式也会提示。
- 现在：改回 `type=`，只在招式确实有追加效果时提示。

**无视名单里两个特性名拼错**

- 修复前：`'Multi Scale'`、`'Pastel Veil '` 和图鉴对不上，Multiscale 和 Pastel Veil 从来没有被 Mold Breaker 无视过。
- 现在：改成 `Multiscale`、`Pastel Veil`。

测试：新增 `tests/test_engine_abilities.py`，16 个。

#### Flying Press, Rage, Uproar, Sparkling Aria and the Fang moves work

**Flying Press 命中即崩**

- 修复前：只要打到不是免疫的目标就抛 `KeyError: 15`。
- 原因：飞行相性那一半用类型的编号 `Attr.Flying` 去查相性表，而 `get_attr_fac` 要的是类型名。
- 现在：按格斗相性 × 飞行相性计算，对鬼系无效。旧 AI 的两份副本一并修正。

**Rage / Sparkling Aria / Uproar 一用就崩**

- 修复前：抛 `KeyError`，它们要写的 volatile 状态在 `vstatus` 里没有位置。
- 现在：Rage 使用后，被对方的招式每命中一次攻击升 1 级，换下即结束；Sparkling Aria 治愈目标的灼伤，其他异常不动；Uproar 不再报错。

**火焰牙 / 冰牙 / 雷电牙没有追加效果**

- 修复前：不崩，但 10% 烧伤 / 冰冻 / 麻痹和 10% 畏缩从来不判定，因为 `effects += ['secondaries']` 加进去的是字符串。
- 现在：两个追加效果都会判定，Serene Grace 把几率翻倍。

测试：新增 `tests/test_engine_moves.py`，13 个。

#### Uproar and the rampages last the right number of turns, Freeze-Dry works

**锁定类招式多锁一回合**

- 修复前：Outrage / Petal Dance / Thrash 和 Uproar 都把使用者锁 4 回合。
- 原因：`Utils.effect_move`（`main/utils.py`）在累加锁定回合数之前就做判断，差了一回合。
- 现在：Outrage / Petal Dance / Thrash 持续 2 或 3 回合（各一半），结束后陷入混乱；Uproar 固定 3 回合。

**Uproar 不防睡眠**

- 修复前：`env.uproar` 只写不读，Uproar 除了锁 4 回合之外没有任何效果。
- 现在：Uproar 持续期间场上没有宝可梦能睡着，催眠技和 Rest 都失败；第一次使用时把场上睡着的宝可梦叫醒；第三回合末结束，招式没有完整执行（被守住、被免疫）时立即结束。状态记在 `vstatus['uproar']` 上，`env.uproar` 已删除。

**Freeze-Dry 对水系不克制**

- 修复前：Freeze-Dry 是普通的冰招，对水系减半。
- 原因：引擎和旧 AI 的三份 `calc_type_buff`（`lib/functions.py`、`lib/tool.py`、`lib/tool2.py`）都拿 `Freeze Dry` 去比招式名，而招式数据里写的是 `Freeze-Dry`，从来匹配不上。
- 现在：对水系 2 倍克制。

**治愈异常时的日志**

- 修复前：显示 `brn was cured!` 这样的状态码。
- 现在：`X's burn was cured!`、`X's poison was cured!`、`X's paralysis was cured!`、`X woke up!`、`X thawed out!`（`main/log.py`）。

测试：`tests/test_engine_moves.py` 新增 9 个，共 22 个。

这四批引擎修复之后，引擎测试共 57 个，AI 测试 102 个。

### 同一天的其他提交（补记）

- `3237457`：文档重组，以及新建的更新日志、待修清单和方案。
  - 文档重组，只移动文件和改路径。AI 文档进 `ai/`，新写 `ai/SMART_AI.md`；根目录只留 README，其余进 `docs/`，原作者的更新记录搬成 `HISTORY.md`；方案进 `plans/`，示例和截图进 `assets/`。`docs/moveset.py` 挪到 `data/moveset.py`，改了两处导入。
  - 新建更新日志和待修清单；补进整体验证查出的 57 条（第 19–75 条）和之后顺带发现的第 76、77 条。
- `988ef9a`：神经网络对战 AI。
  - 神经网络对战 AI 的训练环境、采集和训练工具（先是 `lib/rl/` 和 `tools/rl_*.py`，后来挪进顶层 `ai/`，见本条最后一点）、52 个测试（后增到 55 个），以及说明 [`ai/DNN_AI.md`](ai/DNN_AI.md)。
  - 修网络的初始化：主干输出先过 `LayerNorm`、三个头用 PyTorch 默认的小权重。原来没训练的网络 q 头能给到 ±10、价值头的 `tanh` 贴在 ±1 上，贴住就没有梯度——试点里它先对每个局面都输出 −1、之后都输出 +1。修完没训练的网络价值标准差 0.2–0.3，价值头能开始拟合训练局。同时：训练脚本加 `--games N`（只用局号最小的 N 局，方便在同一份文件上画学习曲线），读数据按局号排序（文件按完成顺序写，先完成的都是短局）。测试加了三条：没训练的网络必须不站边、训练要把三个头的损失都降下来、`--games` 要排除其余局。
  - [`ai/DNN_AI.md`](ai/DNN_AI.md) 按修复后的试点重测更新：每个对手 200 局，60 局 Genius 教师出的网络对 Random 61%、对 Alpha 30%；150 局 Smart 51% / 34%；300 局 Smart 72% / 52%——训练数据翻倍，各项明显变好。并记下教师数据和模型当晚随 `D:\Temp` 被清空、示例路径不再指向临时目录。
  - 神经网络相关全部挪进顶层 `ai/` 包：`lib/rl/*` → `ai/`（`collect.py` 改名 `record.py`；`data.py` 改名 `decisions.py`——按路径运行包里的脚本时，包内的 `data.py` 会顶替引擎的 `data` 包，两个命令行连引擎都导入不了），`tools/rl_collect.py`、`tools/rl_train.py` → `ai/collect.py`、`ai/train.py`；竞技场和联赛写 `ai.player:NetPlayer`；录下的对局放 `ai/games/`、模型放 `ai/models/`（`.pt` 不进 git），新增 [`../ai/README.md`](../ai/README.md)。行为不变（等价语料逐局相同），相关文档的路径已同步。
- `59199dc`：给编码代理立了规矩：根目录新增 [`CLAUDE.md`](../CLAUDE.md)（入口和骨架），细则在 [`agent_docs/`](agent_docs/)——[`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 是每轮的工作流程和记录体系（更新日志、待修清单、方案、里程碑各记什么，实现之后删什么），[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 是按改动规模分级（L0–L3）的验收：重构和优化要证明行为等价。另新建 [`MILESTONES.md`](MILESTONES.md)（按提交记录补写了 2022-05 至今的七条里程碑）和等价比对工具的方案 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（待定，还没有写代码）。根目录 README 和 [`README.md`](README.md) 的文档表里登记了新文档，`docs/README.md` 的约定改成"根目录只放 README 和 CLAUDE.md"。
- `8e8d63d`：文档跟上 `ai/` 的重命名，再把三套电脑对手挪进去。
  - 跟进 `ai/` 的重命名：`CLAUDE.md`、[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md)、[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)、[`MILESTONES.md`](MILESTONES.md) 里指向 `lib/rl/*`、`tools/rl_*.py` 的路径改成 `ai/*`，冒烟 1a 和等价语料的命令走 `ai/collect.py`；`D:\Temp` 被清空一事写进验收的临时文件一节（别用它，要留的放 `ai/games/`、`ai/models/`）。
  - 三套电脑对手全部挪进 `ai/`：`lib/smart_ai` → `ai/smart_ai`、`lib/genius_ai` → `ai/genius_ai`、原顶层的 `ai/*.py` → `ai/neural/`、`tools/ai_arena.py` → `ai/arena.py`、`tools/ai_league.py` → `ai/league.py`，`tools/` 目录没了；`ai/__init__.py` 新写成什么都不导入的轻量包（`main` 和 `lib` 加载时要导入它的一部分），`ai/.gitignore` 改成忽略 `models/*`。两个命令行脚本把自己的目录从 `sys.path` 里去掉，`ai/neural/` 下的取仓库根要往上两级（按路径运行时脚本目录排最前，`ai/data.py` 一旦顶替引擎的 `data` 包，命令行连引擎都导入不了——这是 `988ef9a` 那次踩过的坑，这次是它的变体：挪进子目录后 dirname 少算一次，全套测试的 CommandLineTests 抓到的）。引用和文档同步改（`docs/CHANGELOG.md` 的历史条目保留原路径）。行为不变：挪动前后各录 4090 局（random 2000、alpha 2000、Smart 60、Genius 30，种子 2026），逐局相同——包括 3023 个带策略 AI 评分的决策，只豁免墙钟字段；全套测试通过，五个冒烟命令跑过。

## 2026-11-28

- `347643e`：补上缺失的窗口图标和花蓓蓓（Flabebe）背面图。`.gitattributes` 把 `.gif` 标成二进制，git 不再对精灵图做换行转换。把 22 个损坏的精灵图文件换成真实的动态图。另有 16 个服务器上没有，见 `PENDING_ISSUES.md` 第 18 条。补上缺失的魔尼尼（Mime Jr.）背面动态图。
- `5c4a844`：选队对话框；服务器的地址可以配置。对战进行中也能点认输按钮。

补记：

- `3531d98`：策略 AI `SmartPlayer`（`lib/smart_ai/`）、无界面的竞技场 `tools/ai_arena.py` 和第一批测试 `tests/test_smart_ai.py`。对原来的默认 AI `AlphaPlayer` 的胜率是 94.8%。详见 [`ai/SMART_AI.md`](ai/SMART_AI.md)。
