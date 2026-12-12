# 等价比对工具：`tools/equivalence.py`

> 状态：已实现，71 个用例；三类基线和性能基线按 `9bd1b52` 录在仓库外（第 6、7 节）；阶段 4 的基线（界面的消息、两个界面的 dump、线上的记录）按 `158a40f` 录在仓库外（第 5 节），另有两个工具：对账的 `tools/ui_dump.py` 和录线上消息的 `tools/wire.py`；阶段 4 用的引擎、竞技场和策略 AI 的基线按 `07a424a` 录在仓库外（5.4 节）；`ui` 子命令和 `/ws/pve` 的记录自重构阶段 4c（2026-12-08）起由会话驱动，对线程版录下的基线逐条相同（5.5 节）；线程版对局在 4e（2026-12-09）删除，它打出来的对局留在仓库里作会话的对照（5.7 节）；线上的记录自 4g（2026-12-10）起说联机协议第 2 版，清单里带 `protocol`、每个座位带 `bytes`，`verify` 认得第 1 版的记录（5.8 节）；重构阶段 5 的规则语料（562 局照脚本打的对局，`tests/equivalence_rules.json.gz`）和性能的基线按 `5e8065d` 录在仓库外，生成语料、数规则代码里按名字比较的地方、出覆盖报告的是 `tools/rule_corpus.py`、`tools/rule_names.py`、`tools/rule_coverage.py`（6.1 节）  ·  技术基线：`9bd1b52`  ·  更新：2026-12-11
> 与 [`ARCHITECTURE_PROPOSAL.md`](ARCHITECTURE_PROPOSAL.md) 第 7 节一起执行。命令都从仓库根目录运行。Python 3.7.12 和 3.10.21 上各跑过一遍全部用例，两份解释器都验证过全部基线。2026-12-02 起项目只用 Python 3.12（记录在方案 7.3 节）：工具读依赖版本的办法从 `pkg_resources` 换成了标准库的 `importlib.metadata`，因为 Python 3.12 的虚拟环境里默认没有 setuptools，旧办法会把每个依赖都记成没有装。
> 工具不改引擎：只读它的状态，在日志对象上挂一个出口，在对局里用按脚本行动的座位顶替客户端（2026-12-08 重构阶段 4c 起是会话驱动的对局）。按 [`ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 是 L2。

## 1. 结论与范围

**做什么。** `record` 按一份固定的任务清单打一批对局，在每个决策点（选首发、每回合的出招、倒下后的补位、回合内被强制的换人）记下：被问的座位看到的观测、对方那一刻的观测、合法动作掩码、上一点以来引擎记的事件和战报给它们的文本、这一步提交的动作；另外记对局怎么结束。`verify` 在今天的代码上把这些对局按同样的动作再打一遍，逐点、逐字段比较，报出每局第一处不同的位置。改动之前录的记录能在改动之后验证通过，这个改动就是等价的。

**两种验证，分开做。**

- **引擎重演**（`--mode engine`，默认）：记录里的动作在空座位上严格重演（`ai.neural.env.replay_with`），比的是引擎拿这些动作做了什么：观测、掩码、事件、文本、结果。
- **AI 重新决策**（`--mode ai`）：玩家按原来的种子、采样数建一遍，时间预算无限，在重演到的每个决策点重新决定；比选择、候选和评分。往下走的仍是记录里的动作，一处决定变了不会盖住后面的。

**几个入口，各管一段。**

- `--driver env`（默认）：`BattleEnv`，采集和训练环境打对局的方式。
- `--driver arena`：`ai.arena.SyncGame`，竞技场和联赛的方式。竞技场没有按动作重演的办法，整局再打一遍，连它报告的东西（日志、统计、谁赢、为什么没赢完）一起比。
- `ui`：本地的对局发给客户端的每条消息、客户端交出的每个动作——2026-12-08 重构阶段 4c 起由会话驱动（`play_sessioned`），线程版对局（`Game.mainloop`）曾是它的对照，4e（2026-12-09）删除，对照换成它留下的记录（5.7 节）；基线是线程版录的，没有重录（5.5 节）。`ui --animate`：座位开着动画收到的那些（带着节拍）。
- `bench`：性能的几个数。

两个界面各显示什么（`tools/ui_dump.py`）和服务器放到线上的消息（`tools/wire.py`）不在这一份里，是 `tools/` 里另外的脚本，和 `ui` 用同一批样本（第 5 节）。

**规模（实测）。** 工具 2,448 行，用例 70 个。2000 局随机对局录 112 秒、31 MB，259,467 个决策点；Alpha 当双方 97 秒、24.6 MB。9 个界面样本 5 秒。这是 8 个进程在一台共享主机上跑出来的，当天的 load average 在 50 到 450 之间。（2026-12-07：工具 2,515 行，用例 72 个；`tools/wire.py` 1,132 行，用例 19 个；`tools/ui_dump.py` 903 行，加一个 227 行的给页面的钩子，用例 20 个。）

## 2. 命令

```bash
# 引擎：随机和旧 AI 各 2000 局，镜像（一对队伍从两个座位各打一次）；文件放仓库外
python tools/equivalence.py record --games 2000 --seed 2026 --mirror --out <目录>/random.jsonl.gz
python tools/equivalence.py record --ai AlphaPlayer --games 2000 --seed 2026 --mirror --out <目录>/alpha.jsonl.gz
python tools/equivalence.py record --seats BetaPlayer,RandomPlayer --games 200 --seed 2026 --mirror --out <目录>/beta.jsonl.gz
python tools/equivalence.py record --scenarios tests/equivalence_scenarios.json --out <目录>/scenarios.jsonl.gz

# 规则语料（重构阶段 5 的 5a）：562 局照脚本打的对局，每个名字一局。场景在仓库里，记录、清单和报告放仓库外（6.1 节）
python tools/equivalence.py record --scenarios tests/equivalence_rules.json.gz --out <目录>/rules.jsonl.gz --workers 14
python tools/rule_names.py . --json <目录>/rule-sites.json
python tools/rule_coverage.py . --sites <目录>/rule-sites.json --corpus <目录>/rules.jsonl.gz --out <目录>/coverage.md --json <目录>/coverage.json --workers 14

# 竞技场
python tools/equivalence.py record --driver arena --ai AlphaPlayer --games 2000 --seed 2026 --mirror --out <目录>/arena-alpha.jsonl.gz

# AI 的决策和评分：--samples 是个数，或者 default（各 AI 自己的设置）
python tools/equivalence.py record --mode ai --ai SmartPlayer --samples default --games 20 --seed 2026 --out <目录>/smart.jsonl.gz
python tools/equivalence.py record --mode ai --seats GeniusPlayer@gambler,GeniusPlayer --samples default --games 6 --seed 2026 --out <目录>/gambler.jsonl.gz

# 界面收到的消息；--corpus 另写每个座位逐条收到、交出的事，用来驱动界面
python tools/equivalence.py ui --out <目录>/ui/messages.jsonl.gz --corpus <目录>/ui/corpus
# 同一批样本，座位开着动画收到的那一份（节拍）：另一份记录，要素材里有动画
python tools/equivalence.py ui --animate --out <目录>/ui-animate/messages.jsonl.gz --corpus <目录>/ui-animate/corpus

# 同一批样本经真的服务器：联机服务器；网页服务器的 /ws/pve。用法在第 5 节
python tools/wire.py online <目录>/online/a.jsonl.gz
python tools/wire.py pve <目录>/pve/a.jsonl.gz
python tools/wire.py pve --animate <目录>/pve-animate/a.jsonl.gz

# 验证：默认按录制时的模式；--mode engine 可以验任何一份记录
python tools/equivalence.py verify <文件>
python tools/equivalence.py verify <文件> --mode engine --workers 4 --known <规则.json>

# 性能
python tools/equivalence.py bench --out <目录>/performance.json
```

- `--games` 是文件里的局数，不是对数。`--mirror` 时队伍成对，一对从两个座位各打一次，同一个种子，各有各的局号；局数必须是偶数。
- 场景文件可以压缩（`.json.gz`，规则语料就是）。规则语料的场景比固定场景多三样：`teams` 是两个座位的队伍文本（固定场景给的是预置队伍的编号）；`scripts` 是两个座位各自的脚本，给照脚本出招的座位 `tests.equivalence_seats:Scripted`——每一步写招式名、`Z <招式名>`、`Mega <招式名>` 或者 `switch <位置>`，这一步交不出来的留在脚本里，座位交出第一个能用的招式（6.1 节）；`rounds` 是这一局的回合上限（固定场景是 300）。`shows` 在规则语料里写成 `类:名字`（`item:Choice Band`），说明这一局是给谁配的。
- `--teams a,b` 指定两套预置队伍或队伍文件的路径，不指定就按 `ai.neural.collect.make_jobs` 的办法从全部能用的预置里抽：一局的两队来自同一个分级。验证不再抽队伍，打的是记录里存的队伍文本。
- `--seats` 写法和 `ai.arena.load_player` 一样：`RandomPlayer`、`AlphaPlayer`、`BetaPlayer`、`SmartPlayer`、`GeniusPlayer`、`GeniusPlayer@gambler`（性格）、`GeniusPlayer@shallow`（不做第二层回看）、`net:<检查点>`，或者 `模块:类`（固定场景里的 `tests.equivalence_seats:NamesTheFaintedOne`）。
- `--mode ai` 里有策略 AI 的必须给 `--samples`：采样多少次是固定下来的一部分。
- 记录只写一次，文件已存在就拒绝（`.part` 加链接，写一半的不会留下半个正式文件）。
- 退出码：0 全部相同，1 有差异，2 记录不能用（另一种格式、截断、缺字段、不是一份记录）。

## 3. 记录格式与快照时机

文件是 gzip 压缩的 JSON 行：第一行清单，之后一局一行 `{"game": 局号, "record": {...}}`。

**清单**记下对局依赖的一切和制作条件：格式和版本、驱动、模式、提交号、工作区的摘要（含未跟踪的文件）、工具自己的摘要、Python 及实现、平台、numpy / torch / PyQt5 / redis / werkzeug 的版本、五个数据文件的摘要（`data/moves.py`、`data/pokedex.py`、`data/moveset.py`、`lib/const.py`、`ai/neural/ids.py`）、任务清单和它的摘要、回合上限（300）、AI 配置。每个任务带双方的队伍**文本**、预置编号（只是来源）、**分级**、这一局的种子、双方的玩家和采样数。随机数都来自任务里的那一个种子：引擎的发生器用这一局的种子，策略 AI 各用一个（种子、种子加一），旧的 Random、Alpha、Beta 从模块的 `random` 取数，对局开始前用这一局的种子播过种。

**每个决策点**存：

- 种类（`lead`、`turn`、`switch`、`in_turn`）、待答座位、回合。
- `obs`（被问的座位看到的，`Game.get_state` 的字典）和 `other`（对方那一刻看到的）。
- `mask`：18 位，动作编号同 `ai.neural.env`（0–3 招式，4–7 Mega，8–11 Z，12–17 换人）。
- `events`：上一点以来记的事件，只挂在一个暂停点的第一个点上。每条是冻结过的 `actor`、`event`、`target`、`val`、`type`，加战报给它的文本 `text`。引擎对象按位置记：宝可梦是 `{'$mon': [座位, 位置, 当时的名字]}`，玩家是 `{'$player': [座位, 名字]}`。
- `action`：这一步提交的动作编号；座位什么也没交出时没有这一项。
- `digest`：以上几项的摘要，验证时从记录的数据重算一遍，记录事后被改过就按字段报出来，而不是只报摘要不符。
- AI 模式另有 `ai`：这次决定的报告（估值、采样数、模拟数、每个候选的概率和评分），没有新报告就是 `null`（上一回合留下的旧报告不算）。耗时不记。

**终局**另存最后一批事件、结束方式（`decided`、`timeout`、`aborted`、`crash`、`player-crash`、`setup-error`、`no-loser`）、胜者、回合数、谁交白卷或谁崩了、异常的类别和最后一行、经过的最后三个函数名。env 的记录带动作轨迹 `trace`（`trace_to_json` 的样子，含回合内换人），arena 的带 `play_one` 的返回值（去掉耗时）。

**每个暂停点立即固化。** `env.events` 里原来是引擎的对象，事后再序列化看到的 HP、道具、形态已经是后面的了。事件在 `add` 被调用的那一刻冻结，先于日志对象自己处理它；日志做的事（拼文本、推送、睡 0.2 秒）原样保留。标特性已公开、判输家这两件事自架构重构阶段 2d 起是引擎在 `engine/events.py` 的 `emit` 里做的，不在日志里：特性和输家都在调 `add` 之前标上、写在场地上（`Env.loser`，`log.loser` 从那里读；对局随输的那一条推给客户端的状态里要写着谁输了），所以冻结的形式没变；日志靠自己的计数（`loss_taken`）知道取过输了、不再取，取样照旧以输的那一条为最后一条。自架构重构阶段 2e 起引擎交给日志的是记录（`engine/events.py` 的 `EventSeat`、`EventMon`：座位、队伍里的位置、当时的名字），不再是对象：工具把记录冻结成和原来的对象一样的形式（`{'$player': [...]}`、`{'$mon': [...]}`），两种给法都认，基线的记录不用重录；`tests/test_engine_events.py` 守着两种给法冻结出来相同。观察在每次被问时整体冻结成 JSON 数据。元组、整数键、非有限浮点、枚举、集合、字节各有自己的记法（`{'$tuple': [...]}` 等），不认识的对象直接报错，不写 `repr`。

**中途换人**在 `in_turn` 回调里采样当时的观测、掩码和新增事件，验证用 `replay_with` 的同一个回调。连续几个换人、双方补位、补位踩钉子又倒下，各自计一个点，从不在 `step` 返回后补记。

**省地方的办法。** 每一侧的观察第一次存全的，之后只存到第 6 层为止的变化（`{"$delta": [[路径, 新值], ...]}`，一点没变是 `{"$same": true}`，去掉的键是 `{"$removed": true}`）。容器到第 6 层整个比，再往下一个变了就整个存。观测嵌套最深正好是 6 层（`my_team.pkms[0].moves[0].pp`），所以每一处变化都记到字段，验证仍能报出路径。5 局 545 个点：这样存 0.83 MB，每个点都存完整的观测是 18.3 MB，差 22 倍（一个点 1.5 KB 对 33.7 KB）。试过第 2、4、6、8 层：第 6 层以上文件不再变小，第 4 层大 1.5 倍，第 2 层大 13 倍，时间差不多。

## 4. 验证与差异定位

`verify` 按局号取任务（文件是按局号排的，但验证不依赖行位置），每局在独立的工作进程里重演：

1. 先查轨迹本身：编号不是 0–17、步数对不上、记录里有引擎现在不问的回合内换人、引擎问了而记录里没有的，各报各的错。
2. 逐点比种类、座位、回合；摘要从记录的数据重算一遍，和打出来的相同就不再往里走，不同就把观测、对方的观测、掩码、事件、动作挨个走一遍，报出第一处：`game 12 (round 9, turn, side 1): [obs] $.points[12].obs.foe_team.pkms[0].hp: recorded 251, played 238`。
3. 比结束方式、胜者、回合数、谁没交卷、异常类别；再比最后一批事件；arena 的再比报告。

- 座位交白卷或崩了的对局，引擎单独重演时认不出停下的那一刻，它会把这一步走完、不再问谁。规则是：记录的结束方式不是这两种而轨迹先用完，算差异；是这两种，就比到轨迹用完为止，停在哪里、带着什么事件由记录说了算。
- 暂停点少了、多了、动作现在不合法，都是错误，不是"差不多"。
- **已知差异**用 `--known` 登记：一个 JSON 列表，每条 `{"category": "obs", "path": "$.points[12].obs.foe_team.pkms[0].hp", "why": "第 68 条，从这一步起伤害不同", "game": 12}`（`game` 省略就对所有局生效）。它只认第一处差异、认到字段：之前的仍逐字段相同，一局不会整个跳过。登记了却没出现的规则也让验证失败。
- 空文件、零局、截断、只有摘要没有数据，都明确报错。
- 已知失败原样录下、原样验证：结束方式、异常类别、停在哪一步都要对上，不会把所有崩溃当成一回事。

变异检查（用例里各有一条）：改伤害系数、屏蔽一条 `withdraw` 事件、改一个事件的文本、改观测的一个字段、翻一位掩码、改一步动作、改终局、改 AI 的一个评分，每一项都能定位到字段；撤回之后验证恢复。

## 5. 界面样本、两个界面的对账和线上的记录

`tests/equivalence_ui_samples.json` 定了 9 个样本。每个样本是一到两局固定场景，由对局照 `BattleEnv` 取得的动作打出来：录基线时是线程版对局（`Game.mainloop` 在自己的线程里，每个座位一个线程），重构阶段 4c（2026-12-08）起是会话驱动的对局（`play_sessioned`：座位是照脚本行动的 `Player`，会话把它当作人的座位，它的客户端从一条线程上经会话交卷；线程版曾是对照，`play_ui_sample(…, sessioned=False)`，5.5 节，4e 删除，5.7 节）。座位是照脚本行动的客户端：每来一个信号就把状态作为消息发给自己的座位（和 `UI_Player.signal` 一样），每个座位收到什么、交出什么，按先后记下来。

| 样本 | 给界面看的 |
|---|---|
| `opening_moves_switch` | 开局选首发、普通出招、自主换人、终局 |
| `mega_z` | Mega 进化和 Z 招式 |
| `in_turn_switch` | U-turn 带来的回合内换人 |
| `both_replacement` | 双方一先一后补位 |
| `hazard_faint` | 补位踩钉子倒下、再补一次 |
| `surrender` | 第 5 回合一方认输：日志那一行、终局、可以重赛 |
| `rematch` | 打完一局，同一对座位再打一局 |
| `reconnect_asked` | 被问出招时断线，回来后服务器把那条询问重发 |
| `reconnect_answered` | 交了动作之后断线；对方还没交、对局还在等它的时候回来，重发的还是那条询问 |

**重连的两个样本是手工剪出来的模型。** 录这一份样本的时候，服务器给每个客户端留着最后一条状态，客户端回来时原样重发（`Server.resend`，那时由 `tests/test_server.py` 守着；2026-12-10 起服务器留的是最近的帧、回来时先补后 `resume`，样本的样子没有换，见 5.8 节）。样本在第三次被问之后截断，插一个 `offline`，再接一遍那条消息，那一条之后就不再往下记。`reconnect_answered` 对应的是"对方还没交卷"的时刻；真服务器上回来的客户端到底拿到什么，由 `tools/wire.py online` 经真的服务器录下来（5.2 节）：`reconnect_asked` 补发的确实是那一条；`reconnect_answered` 在这份样本的交卷次序下不是，对方的答案在记录里排在前面，它一答对局就往下打了，回来时给它的是下一回合的问。

**开着动画的那一份**（`ui --animate`）：座位是开着动画的窗口，对局是本地的对局（只有本地的对局把节拍发给座位），战报的行并成节拍，一条消息带着一个节拍（`"beat"`），问在节拍之外；对局不等界面把节拍放完（只是时序，不影响消息）。这是另一份记录，和不开动画的那份不能互相比（`u_turn` 一局 567 条消息对 259 条）。素材里没有动画（`resource/assets` 没有检出）就拒绝。

`ui --corpus` 为每个样本的每个座位写一个文件（`<样本>.seat<N>.jsonl.gz`），每行一件事，状态全是完整的：`{"msg": {state, log, action_required[, beat]}}`、`{"sent": {"type", "item"}}`、`{"forfeit": true}`、`{"rematch": true}`、`{"offline": true}`。这是驱动界面用的。

**`verify` 一个界面记录**：每个样本重打，比每个决策点（这是对局驱动（先是线程版，4c 起是会话）对 `BattleEnv` 的对照：样本只在两边打出同一场时才录得出来）和每条消息。消息是按座位、按先后的，内容逐字段比，路径给到 `$.streams[1][12][1].state.my_team.pkms[0].hp`。

### 5.1 两个界面的对账：`tools/ui_dump.py`

桌面窗口（离屏的 Qt，`Client_UI` 带菜单面板）和网页（无头 Chromium 里的页面）用同一个座位的同一份文件驱动，每件事之后把每个控件的状态记一行（dump），逐行比：改动前后各 dump 一遍，同一个客户端 0 行不同，就是用户看到的没有变。

    python tools/ui_dump.py run     <语料目录> <输出目录> [--speed 1|2|4] [--fontconfig tools/fonts.conf] [--no-shots]
    python tools/ui_dump.py qt      <流.jsonl.gz> <输出.jsonl> --mode online|offline --name <玩家> [--speed 1|2|4]
    python tools/ui_dump.py web     <流.jsonl.gz> <输出.jsonl> --mode online|offline --name <玩家> [--speed 1|2|4]
    python tools/ui_dump.py compare <a.jsonl 或目录> <b.jsonl 或目录> [--skip /路径,阶段:/路径,…] [--no-beats] [--examples N] [--verbose]

- **怎么驱动。** 消息按服务器写到套接字上的样子（字典的 `str` 加 `^`）从客户端的信号进去，动作按按钮的做法交（先勾 Mega 或 Z，再 `send_action`），认输、重赛走各自的按钮（问题和设置对话框换成桩），断线走客户端插座断了的两条线。桌面窗口开在一个替身客户端上；页面经大厅自己的 start 打开（#71 起对战是大厅的一页），钩子 `tools/ui_dump_hook.js` 把页面的客户端换成替身、读每个控件。
- **`run`** 把语料的每个流在两个客户端上各跑一趟：每个流联机一趟，1 号座位的流另打一趟人对电脑（断线的两个样本不适用），各 25 趟。输出目录里 `qt/`、`web/` 下每趟一个 `.jsonl`（每个事件之后一行 `{"i", "phase", "dump"}`），`shots/` 是截图，`RUNS.txt` 是每趟的退出码和用时，`SENT.txt` 是每趟写回的动作和流里的是不是一样。网页那一半要浏览器：这台机器上先 `source ~/workspace/poke_envs/web_env.sh`，字体用 `tools/fonts.conf`（页面点名的 Windows 字体族由 Liberation 顶上），`run` 自己用 `serve.py` 起一个网页服务器。
- **dump 的字段**：四个招式按钮和六个换人位（文字、可用、提示、样子），Mega 和 Z-Move（勾选、可用、提示、按钮上的图），菜单面板的四个按钮，三个图标按钮，回合，提示语（文字、显示没有、字号），双方场上那只（图、名字条、标记、血条），三行状态，战报，回放，对局的几个标志。藏着的控件不写位置和宽度（`null`）。`phase` 说这一行在哪类事件之后：`initial`（联机的窗口开出来、第一条消息以前）、`msg`、`beat`（开着动画时带节拍的消息）、`sent`、`forfeit`、`rematch`、`offline`。
- **`compare`**：按文件名配对，逐行比。数字相差不到 0.011 算相同；`null` 和 `NaN` 对任何数都算不同（2026-12-01 的脚本把带 `NaN` 的一对比成假，藏着的标记行因此对不出来，这是补上的）。报出比了多少行、多少行不同、按字段的计数和例子，路径给到 `/moves/0/text`。`--skip` 留下登记的字段不比：`/my/hp_w` 这样的路径，或者 `阶段:/路径`（只在那类事件的行里留下，例如 `initial:/prompt`）。`--no-beats` 把带节拍的行留下不比（见下面）。退出码 0 相同，1 有不同，2 读不了。
- **速度。** `--speed` 是窗口放动画的速度（Speed 按钮的 1×、2×、4×）。基线按 1× 录：4× 下同一节拍里倒下那一下的 HP 条还没走完就被下一个提示点冲掉，页面偶尔留着 `0.0%`（[`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 第 153 条），录两遍会差一行；1× 下两个提示点隔得远，碰不到。
- **开着动画时两头不能全比。** 节拍末尾"lines"那一段里带着的 HP 变化（回合末的扣血、中毒），页面当场更新，桌面窗口要到下一条消息才更新（[`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 第 152 条）：带节拍的行里桌面对网页有真的不同，所以要 `--no-beats`。各和自己的基线比是全比的。

**桌面对网页，登记的字段**（不开动画的语料，25 份、4,633 行；跳过这些之后 0 行不同）：

| 留下不比的 | 行数 | 不同的地方 |
|---|---|---|
| `/icons/sound/1` | 1,420 | 这台机器的离屏 Qt 导入不了 QtMultimedia，桌面窗口的 Sound 灰着，页面亮着（[`../WEB_CLIENT.md`](../WEB_CLIENT.md) 第 4 节：导入不了 QtMultimedia 的机器上不出声，Sound 灰掉）。是环境，不是两个客户端的差别。 |
| `/foe/badges/4`、`/my/badges/4` | 528、303 | 状态徽标那一行的宽度，页面宽 1 个像素（2026-12-01 登记的）。字数多时差得多：徽标多的一行，桌面 163 或 167，页面 182。文字各由自己的引擎量，这台机器上用的又是顶替 Windows 字体的字体（[`../WEB_CLIENT.md`](../WEB_CLIENT.md) 第 4 节"文字由浏览器的引擎排"）；在 Windows 上量出来差多少，没有验过。 |
| `/foe/badges/3` | 165 | 那一行的横坐标，跟着宽度走：303 对 302，291 对 276，320 对 311。 |
| `/my/hp_w`、`/foe/hp_w` | 72、38 | HP 为 0 时血条的宽度，桌面 0 像素、页面 2 像素（2026-12-01 登记的）。 |
| `initial:/prompt/0`、`/1`、`/2` | 各 18 | 联机的窗口开出来、第一条消息还没到：页面写着 Waiting for a match…（显示着，10 号字），桌面窗口什么都不写（藏着，字号 9.0）。真窗口也是这样，见 [`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 第 155 条。 |

复现这一张表（基线的位置见 5.3 节；这一张表 2026-12-11 在 `8505f45` 上重录的基线上重量过，条数相同，那份基线见 5.9 节）：

    python tools/ui_dump.py compare <基线>/dumps/plain/a/qt <基线>/dumps/plain/a/web --examples 2
    python tools/ui_dump.py compare <基线>/dumps/plain/a/qt <基线>/dumps/plain/a/web --skip /icons/sound/1,/foe/badges/3,/foe/badges/4,/my/badges/4,/my/hp_w,/foe/hp_w,initial:/prompt

**开着动画的语料上**（1× 录的，25 份、2,574 行），两头各自和自己录的另一遍比是全比的，都是 0 行不同。桌面对网页，留下上表这些字段之后还有 9 行不同，全在带节拍的行里，就是待修第 152 条说的那一处：`hazard_faint` 的人机那一局第 16、17、21、22、39、40、44、45 个事件之后，`rematch` 的人机那一局第 58 个之后（桌面还是上一个状态的回合数、徽标、HP，页面已经更新）；加 `--no-beats` 之后比的 1,204 行里 0 行不同。

    python tools/ui_dump.py compare <基线>/dumps/animate/a/qt <基线>/dumps/animate/a/web --skip /icons/sound/1,/foe/badges/3,/foe/badges/4,/my/badges/4,/my/hp_w,/foe/hp_w,initial:/prompt --no-beats

这些比较的结果都在基线目录的 `log/compare-final/`（汇总 `log/compare-final-SUMMARY.txt`）；4× 下录的那一对留在 `dumps-animate-speed4/`，是待修第 152、153 条的证据（`log/compare-speed4/`）。

### 5.2 线上的记录：`tools/wire.py`

同一批样本、同样的队伍、种子和动作，走完服务器这一段：记下服务器发给每个座位的每一行、客户端写下的每一行。结果是又一个座位消息流，形状和 `ui` 记录的一样，另加客户端在服务器跟前做的事。

    python tools/wire.py online  <out.jsonl.gz> [--only 名字,…] [--timeout 300] [--stall 60] [--log 文件]
    python tools/wire.py pve     <out.jsonl.gz> [--animate] [同上]
    python tools/wire.py verify  <记录.jsonl.gz>
    python tools/wire.py compare <a.jsonl.gz> <b.jsonl.gz 或 ui 的记录>

- **`online`**：`main/server.py` 的 `Server`，Redis 用替身（`tools/standins.py`），Qt 的事件循环用手摇的 `processEvents`，和 `tests/test_web_server.py` 的 `GameServerTests` 一样。座位是服务器自己的（2026-12-08 重构阶段 4d 之前是线程版对局的 `myPlayer`，之后是服务器为这一局开的会话上的座位，`session/human.py`），两个客户端是照脚本说话的 TCP 连接（2026-12-10 起说联机协议第 2 版：登录帧、答案、认输、重赛，经 `net/protocol.py`；在那之前是登录行、动作、`__SURRENDER__`、`__REMATCH__`），断线就是真的把套接字关了再登录。`pve`：网页服务器的 `/ws/pve`，一个 WebSocket 客户端替页面打，电脑的座位换成照脚本行动的；`--animate` 时页面先说要动画，记下的消息带着节拍。断线的样本在 `/ws/pve` 上没有意义（页面走了对局就结束），不录。
- **确定性。** 线上有的东西这里怎么做到两遍相同：日志不等（延迟设 0）；引擎的发生器在记录播种的地方播种（第一个座位发队伍之前）；两个客户端什么时候写由这一个"裁判"决定，客户端不会各写各的：答案等对方座位先把记录里排在前的答案交进去，认输也等；答了才走的一方回来时，对方的答案先替它扣着，等它回来再交，它拿到的才是它答过的那条问（不扣的话对局已经往下打，它拿到的战报一行一个样）。
- **记录**是 gzip 的 JSON 行：第一行清单（格式 `pbe-equivalence-wire`，`kind` 是 `online` 或 `pve`，`animate`，样本，提交号，工具的摘要；第 2 版起还有 `protocol`，协议的版本），之后一个样本一行 `{"game": 编号, "record": {"streams": [0 号座位的流, 1 号的]}}`。流和 `ui` 记录的一样（第一个状态是全的，之后是变化），加 `login`、`start`、`watch`、`status` 这几件只有在服务器跟前才有的事。记录只写一次，文件在了就拒绝。
- **`compare`**：两份线上记录逐条比；或者一份线上记录对一份 `ui` 记录：服务器发给座位的，应当就是不经服务器的对局发给它的。只比 `ui` 记录所有的那一段，回来的一方补发的那一条另外说明（第 2 版补的是它没收到的几帧，说明里写补了几条）；`pve` 的只比页面那一条（电脑的座位只收到战报，没有问）。退出码 0 相同，1 有不同，2 记录做不成或读不了。`verify` 把一份记录再打一遍，比；清单里 `protocol` 不是 2 的（或者没有这个键，那是第 1 版录的）按 5.8 节的规则比。

### 5.3 阶段 4 的基线（`158a40f`）

目录：`~/workspace/pbe_equivalence/20261207_master_158a40f/stage4/`（仓库外，不覆盖）。对局、引擎和 AI 的代码是 `158a40f` 原样；工具是这一批的（录的时候还没有提交）：`ui/` 是动工具之前录的（清单里 `worktree clean`），其余各份的清单里记着录它时工作区的摘要。目录里 `log/` 是每次录、比、验的输出和状态行。

| 文件 | 是什么 | 数字 | 录 |
|---|---|---|---|
| `ui/` | `ui` 不开动画：记录和 18 个语料文件 | 9 个样本、10 局，2,821 条消息、3,195 个事件 | 5 秒；`verify` 9 same |
| `ui-animate/` | `ui --animate`：记录和 18 个语料文件 | 9 个样本，1,401 条消息、1,775 个事件 | 2 秒；`verify` 9 same（animated） |
| `dumps/plain/{a,b}` | 两个客户端的 dump，各两遍 | 各 25 份、4,633 行 | 一遍 12 分钟；两遍之间桌面 0 行不同、页面 0 行不同 |
| `dumps/animate/{a,b}` | 同上，开着动画的语料，Speed 的 1× | 各 25 份、2,574 行 | 一遍 35 分钟；两遍之间各 0 行不同 |
| `online/{a,b}.jsonl.gz` | 经联机服务器，各一遍 | 9 个样本；每个座位的消息数同 `ui/`（重连的两个录到打完为止） | 47、50 秒 |
| `pve/{a,b}.jsonl.gz` | 经 `/ws/pve`，各一遍 | 7 个样本 | 18、19 秒 |
| `pve-animate/{a,b}.jsonl.gz` | 经 `/ws/pve`，开着动画，各一遍 | 7 个样本 | 19、18 秒 |

**每一份的结果**（2026-12-07；录、比、验的输出都在 `log/` 下）：

- `ui` 和 `ui-animate`：各 `verify` 9 samples, 9 same, 0 differ。
- dump：每一遍的 50 趟都是退出码 0，写回的动作都和流里的一样（`RUNS.txt`、`SENT.txt`）；同一个客户端的两遍之间，不开动画的 4,633 行、开着动画的 2,574 行都是 0 行不同。拿最终的脚本把一个流重新 dump 一遍（桌面、页面各一次，`surrender` 的人机那一局），和基线逐行相同；桌面窗口在测试用的环境里（`env.sh`，不带中文字体的那一份）dump 出来的也一样。
- 线上三份：a 对 b 都是 N same, 0 differ（`online` 9、`pve` 7、`pve-animate` 7）；a 对 `ui` 的记录也都是 N same（`online` 另有两条重连样本的说明，`pve` 两份另有七条"电脑的座位不比"）；a 再打一遍（`verify`）也都是 N same。录的时候工具的输出里只有它自己的行，stderr 是空的。
- 桌面对网页：不开动画的语料 2,075 行不同，全在登记的字段里，留下它们之后 0 行；开着动画的语料见 5.1 节末尾。

录这些的时候机器的 load average 在 50 上下，时间只能当量级。

### 5.4 阶段 4 用的引擎、竞技场和策略 AI 的基线（`07a424a`，2026-12-08）

目录：`~/workspace/pbe_equivalence/20261208_master_07a424a/stage4/`（仓库外，不覆盖，共 114 MB）。对局、引擎和 AI 的代码是 `master` 的 `07a424a` 原样，录在一个干净的工作树里（8 个进程，Python 3.12.3）；命令和种子同第 2 节，局数同第 6 节那 15 份，记录的格式也一样，`RECORD.txt` 是录制的输出。为什么另录一份：第 6 节的引擎、竞技场和策略 AI 那 15 份是 `9bd1b52` 上录的，录好之后合进来的 PR 改过引擎和 AI 的行为（阶段 3 的信息契约等），旧记录没有跟着重录；在今天的树上直接 `verify`，15 份都报不同（阶段 4 的 4b 试过；各份报出的头几处都落在信息契约改写过的那几项上：对方的 `is_pivot`、体重、能力值、道具。这一批没有逐类去核），当不了"0 differ"的起点。阶段 4 不动引擎和 AI 的代码，后面各批拿这一份验。

| 文件 | 驱动、模式 | 局数 | 决策点 | 怎么结束的 | 大小 | 录制 |
|---|---|---|---|---|---|---|
| `engine/random` | env | 2,000 | 259,467 | 分出胜负 1929，打到上限 71 | 31.2 MB | 107 秒 |
| `engine/alpha` | env | 2,000 | 197,832 | 分出胜负 1926，打到上限 74 | 24.5 MB | 100 秒 |
| `engine/beta` | env | 200 | 3,640 | 分出胜负 40，玩家崩溃 160（第 76 条） | 0.8 MB | 3 秒 |
| `engine/scenarios` | env | 14 | 1,188 | 分出胜负 11，中止 1，玩家崩溃 1（`beta_crash`，除零），打到上限 1 | 0.1 MB | 2 秒 |
| `arena/random` | arena | 2,000 | 252,433 | 分出胜负 1935，打到上限 65 | 34.0 MB | 125 秒 |
| `arena/alpha` | arena | 2,000 | 195,473 | 分出胜负 1929，打到上限 71 | 26.8 MB | 106 秒 |
| `arena/beta` | arena | 200 | 3,560 | 分出胜负 38，玩家崩溃 162（第 76 条） | 0.9 MB | 3 秒 |
| `ai/smart` | env，ai | 20 | 2,450 | 分出胜负 20 | 0.4 MB | 25 秒 |
| `ai/genius` | env，ai | 10 | 1,016 | 分出胜负 10 | 0.2 MB | 63 秒 |
| `ai/genius-gambler` | env，ai | 6 | 418 | 分出胜负 6 | 0.1 MB | 28 秒 |
| `ai/genius-steady` | env，ai | 4 | 277 | 分出胜负 4 | 0.1 MB | 15 秒 |
| `ai/genius-fox` | env，ai | 4 | 302 | 分出胜负 4 | 0.1 MB | 21 秒 |
| `ai/genius-chameleon` | env，ai | 4 | 340 | 分出胜负 4 | 0.1 MB | 30 秒 |
| `ai/genius-shallow` | env，ai | 6 | 502 | 分出胜负 6 | 0.1 MB | 19 秒 |
| `ai/smart-vs-genius` | env，ai | 6 | 482 | 分出胜负 6 | 0.1 MB | 17 秒 |

"分出胜负"里也有认输的；"打到上限"是 300 回合没打完；玩家崩溃是 `BetaPlayer` 自己的毛病（[`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 第 76 条），记录照留。策略 AI 的几份都是无限时间预算、各 AI 默认的采样数。录制时间是 8 个进程在一台共享主机上跑出来的，只能当量级。

阶段 4 的 4b（PR #79）在这一份上验过：`verify` 都是 0 differ（引擎、竞技场的 7 份各一遍；策略 AI 的 8 份在它自己的模式下各一遍、另在 `--mode engine` 下把动作重演一遍），23 次验算都是退出码 0。从仓库根目录重验（引擎、竞技场的 7 份各一遍；策略 AI 的 8 份在它自己的模式下各一遍，另在 `--mode engine` 下把动作重演一遍）：

    B=~/workspace/pbe_equivalence/20261208_master_07a424a/stage4
    python tools/equivalence.py verify $B/engine/random.jsonl.gz --workers 8
    python tools/equivalence.py verify $B/ai/smart.jsonl.gz --workers 8
    python tools/equivalence.py verify $B/ai/smart.jsonl.gz --mode engine --workers 8

### 5.5 重构阶段 4c：`ui` 和 `/ws/pve` 的记录改由会话驱动（2026-12-08）

本地的对局改由会话（`session/`）驱动之后（[`STAGE4_SESSION.md`](STAGE4_SESSION.md) 4c 一节），`ui` 子命令打样本的办法换了，样本、队伍、种子和动作都没有换：4b 的夹具 `tests/session_game.py` 挪了进来，是 `play_sessioned`（一个会话连打几局，座位是照脚本行动的，客户端从各自的线程上经会话交卷，到达的次序照记录）和 `play_sample`；`play_ui_sample(…, sessioned=False)` 还是线程版对局，留给对照的用例到 4e。`tools/wire.py` 录 `/ws/pve` 时，交卷改为在会话收下的那一刻数（`Mailbox.answer`、`Computer.answer`）。

基线没有重录（还是 `158a40f` 上线程版录的那一份，5.3 节）：会话驱动的树上 `ui` 不开动画、开动画各 9 same, 0 differ；`/ws/pve` 的记录重录 7 same, 0 differ，开着动画 7 same, 0 differ；联机那一份 9 same, 0 differ（作对照）。两个界面的 dump 没有重跑：窗口和页面没有改，dump 喂的是录好的消息流，不经过对局驱动。

### 5.6 重构阶段 4d：`online` 的记录改由会话驱动（2026-12-09）

联机服务器的对局改由会话驱动之后（[`STAGE4_SESSION.md`](STAGE4_SESSION.md) 4d 一节），`online` 子命令经真的联机服务器录的那一局由服务器为它开的会话来打：`tools/wire.py` 等的是会话的线程，数的是会话取走的答案（`_count_sessioned`，和 `/ws/pve` 同一个函数），不再数线程版对局的 `game.send`。样本、队伍、种子、动作和两个客户端什么时候写都没有换。

基线没有重录（还是 `158a40f` 上线程版录的那一份，5.3 节）：带 4d 改动的树上 `online` 9 same, 0 differ。重连、重赛、认输在真服务器上的那一段照旧靠它。回合进行中来的认输落在哪一行，这一份记录量不到（样本里的认输是照脚本在固定的地方写的）；那一种的量法、声明的差异和量到的数在方案 4d 一节。

### 5.7 重构阶段 4e：线程版的对局删除，对照换成它留下的记录（2026-12-09）

`Game.mainloop` 和玩家的线程删除之后（[`STAGE4_SESSION.md`](STAGE4_SESSION.md) 4e 一节），`tools/equivalence.py` 没有线程版的打法了：`play_threaded` 和 `play_ui_sample(…, sessioned=False)` 删除，`play_ui_sample(sample, jobs, animate)` 就是 `play_sample`，`ui` 子命令新录的记录里 `driver` 是 `session`（读取只要求有这一个键，`158a40f` 上线程版录的基线照旧能验），`verify` 一份 `ui` 记录时那行输出的说法也从 `threaded game` 换成 `session`。脚本座位和 `tools/wire.py` 的电脑座位不再认输：脚本里写到电脑认输就报错（会话上的认输走 `Person.give_up`，样本里认输的都是人或页面那一方）。

线程版打出来的东西在删除之前录进了仓库：`tests/equivalence_threaded_game.json.gz`（554 KB，解开 6.37 MB）。录在 PR #82 的树 `2b91354` 上，用工具的线程版打法，录了四遍（干净的工作区两遍、导出的树两遍），六个部分逐部分的 SHA-256 相同：

- `scenarios`：11 个分出胜负的固定场景（决策点、结局、两个座位各自的消息流、告诉服务器的结果）；
- `animated`：`u_turn` 开着动画的消息；
- `give_up_between_two_rounds`：`short_game` 里一步刚打完就认输的那一局（`tests/test_session.py` 的 `GivingUp`）；
- `samples`、`samples_animated`：9 个界面样本不开、开着动画的对局和消息流——就是阶段 4 界面基线（`158a40f` 上线程版录的）里那 9 个；
- `wire_short`：`tests/test_wire.py` 拿来对着两个服务器的那一个短样本的消息流。

不留 `trees` 和 `others`（比对只从"现在打的这一局"读它们）。`E.threaded_record()` 读它，`E.compare_game(recorded, played)` 比。对着它的用例：`tests/test_session.py` 的 `TheThreadedGameIsTheCounterpart` 和 `GivingUp` 里那一条、`tests/test_wire.py` 的那一条；`tests/test_engine_turn.py` 的 `TheSessionGame` 则是会话驱动的对局直接对 `BattleEnv`。录的工具在仓库外，只能对着还有线程版的树跑。这份记录从此是冻住的：以后哪一批改了引擎、固定场景跟着变，对照要换成会话自己录的基线。

带 4e 改动的树上基线没有重录，28 份都重验了一遍：`ui` 不开动画、开动画各 9 same, 0 differ；`online` 9 same, 0 differ；`/ws/pve` 两份各 7 same, 0 differ（对 `158a40f` 的基线）；引擎 4 份、竞技场 3 份、策略 AI 16 份 `verify` 都是 0 differ（对 `07a424a` 的基线）。

### 5.8 重构阶段 4g：线上的记录说联机协议第 2 版（2026-12-10）

联机的线上协议换成第 2 版之后（[`STAGE4_SESSION.md`](STAGE4_SESSION.md) 4g 一节，[`../ONLINE_PROTOCOL.md`](../ONLINE_PROTOCOL.md)），`tools/wire.py` 的两个客户端经 `net/protocol.py` 的 `Messages` 说话：登录、答案、认输、重赛都是帧，记下的消息流是 `Messages` 还原出来的，形状和以前一样。样本、队伍、种子、动作和两个客户端什么时候写都没有换。

- **清单里多了 `protocol`**（协议的版本，现在是 2）。没有这个键的记录是第 1 版录的。
- **每个样本多记了 `bytes`**：服务器实际写给每个座位的字节数。`record` 和 `verify` 把它和第 1 版为同样的消息写的字节数并排打印（第 1 版的数是按记录逐条算的）。9 个样本合计新的 51,264,188、旧的 58,489,896，87.6%。
- **`verify` 一份第 1 版的记录**（5.3 节的基线就是）：客户端回来之后那一段两边不一样，是声明的差异。只对 `online` 里"回来的一方已经答过"的样本放行，而且只放声明的两种样子。记 `rest` 为这个座位在没有人离开时从它断线的地方起收到的消息流：对局在它离开期间照打的（`reconnect_answered`），旧记录 `login` 之后是从它的下一问（或者结束）起的 `rest`，新记录是整个 `rest`（它错过的几条补上了）；对局在等对方的，旧记录是那一问再加 `rest`，新记录是一条"等对方"再加 `rest`。另外，别的座位要逐条相同，两个座位到 `login` 为止要逐条相同，不带返回打的那一遍到断线为止要和旧记录相同。认出来的报成 `1 the same but for the difference batch 4g declared`，退出码 0；别的不一样照旧算没通过。
- **`compare` 一份线上记录对一份 `ui` 记录**：回来的一方在 `ui` 记录里的样本还是手工剪的那个模型（5.1 节）；线上这一边补的不再是一条，说明里写服务器给了什么、又给了几条。
- **基线。** 第 1 版的那一份没有重录，还是 `158a40f` 上的：带 4g 改动的树上 `online` 9 个样本，8 个逐条相同，1 个只差声明的差异，0 个不同；`pve`、`pve-animate` 各 7 个逐条相同。第 2 版的线上基线是 #89 的提交 `98620a7` 上 2026-12-10 13:55 录的（它的树和合入之后的 `master` `30695a4` 的相同）：`~/workspace/pbe_equivalence/20261210_pr89_98620a7/stage4/online/`，`a.jsonl.gz`、`b.jsonl.gz` 两份，`compare` 9 个样本逐条相同，对 5.3 节的 `ui` 记录也逐条相同（两条回来的一方各有一条说明）；录的目录和其中的 `RECORD.txt` 在 5.3 节那个目录的旁边，第 1 版的留着不覆盖。PR #92（回来的客户端不再被补答过的 `request` 帧）没有动 `tools/wire.py`：它的客户端是同一个进程里断线再连的那一种，登录时带着处理到的序号，录下的记录在修复前后相同。
- **PR #92 和两个界面的 dump（5.1 节的基线）。** 这一个修复改了两个窗口"被问"的规矩，连带每一局开头的三条消息里换人位不再提前亮：带它的树上 `tools/ui_dump.py compare` 对 5.3 节的 `dumps` 报不同，每个客户端 75 条记录（25 条流的前三条消息），`by field` 里只有六个换人位的 `enabled`，450 个读数全是 True 对 False；开动画的那一份一样。逐个叶子的核对（仓库外的脚本，用工具自己的 `load_dumps` 和 `diff`）确认此外 0 条。所以 4a 的 dump 基线从 #92 起不能再按"0 行不同"来对：合入之后在新的 `master` 上重录一份、注明原因，4h 对着重录的那一份比（[`STAGE4_SESSION.md`](STAGE4_SESSION.md) 第 5 节）。

### 5.9 重构阶段 4h：两个界面的 dump 在新的 `master` 上重录（`8505f45`，2026-12-11）

原因是 5.8 节末尾那一条：PR #92 之后，5.3 节的 `dumps` 对带它的树不再"0 行不同"（每个客户端 75 条记录，只在那六个换人位的 `enabled` 上）。2026-12-10 23:17 到 12-11 00:15 在 `master` `8505f45` 的树上重录了一份：`~/workspace/pbe_fix90/wt` 的 `4c57570`（它的树 `343d33d3` 就是那个提交的树），干净；每一趟的 Qt 用这一轮自己的 `XDG_CACHE_HOME`；录的时候机器的 load average 在 740 上下，没有别的套件在跑。

- **目录**：`~/workspace/pbe_equivalence/20261210_master_8505f45/stage4/`（仓库外，不覆盖，218 MB）。`dumps/plain/a/{qt,web}` 各 25 份、4,633 行；`dumps/animate/a/{qt,web}` 各 25 份、2,574 行（Speed 的 1×）；`RUNS.txt`、`SENT.txt`、截图和每一趟的日志都在，排法同 5.3 节。另有 `RECORD.txt`（这些数）、`log/dumps.sha1`（100 个 dump 文件的 sha1）、`log/ui-dump/compare-*.out`、`log/record.status`。只录了一遍（`a`）。
- **结果**。两份语料各 50 趟都是退出码 0，写回的动作和流里的一样。对修复那一轮门禁的录制（`~/workspace/pbe_fix90/evidence/dumps`：同一段程序、同一天录的，它是对着 4a 的基线逐个叶子核过 #92 的差异的）：不开动画 4,633 条、开动画 2,574 条，桌面和网页各 0 条不同，dump 文件的 sha1 逐个相同——所以这一遍和 5.3 节"两遍之间 0 行不同"是同一个意思。对 5.3 节的 `dumps`：每个客户端、每份语料各 75 条不同，只在六个换人位的 `enabled` 上（#92 声明的差异，450 个读数）。桌面对网页，留下 5.1 节登记的字段之后：不开动画 4,633 行里 0 行不同；开动画 2,574 行里 9 行，全在带节拍的行里（待修第 152 条，和 `158a40f` 上一样是那 9 个事件），加 `--no-beats` 之后比的 1,204 行里 0 行不同。
- **从 4h 起对着的基线是这一份**：改动的树上两个客户端各 dump 一遍（网页那一遍要 `--fontconfig tools/fonts.conf`，和基线同一种字体），对 `dumps/<plain|animate>/a/<客户端>` 比，0 行不同；桌面对网页只在登记的字段上不同。5.3 节的 `dumps` 留着不动，给 #92 之前的树用；`ui`、`ui-animate`、`pve`、`pve-animate`（5.3 节）、引擎、竞技场和策略 AI 的各份（5.4 节）、第 2 版的 `online`（5.8 节）都还是各自的基线：4h 没有动对局、引擎，也没有动线上的消息（`tools/wire.py` 照旧只记 `state`、`log`、`action_required`、`beat`）。

    B=~/workspace/pbe_equivalence/20261210_master_8505f45/stage4
    python tools/ui_dump.py compare <改动后的树>/plain/web  $B/dumps/plain/a/web
    python tools/ui_dump.py compare <改动后的树>/plain/qt   $B/dumps/plain/a/qt
    python tools/ui_dump.py compare <改动后的树>/animate/web $B/dumps/animate/a/web
    python tools/ui_dump.py compare <改动后的树>/animate/qt  $B/dumps/animate/a/qt

## 6. 基线：放在哪里，里面有什么（`9bd1b52`）

目录：`~/workspace/pbe_equivalence/20261201_master_ce71285/`（仓库外，不覆盖），共 237 MB。引擎和 AI 的代码是 `9bd1b52` 原样，工作区里只多了工具、用例和文档。清单里的 `worktree` 是录制时整个工作区的摘要（16 份记录是同一个值），`tool` 是录制时工具的 SHA-1。目录里的 `README.md` 记着每个文件怎么来的、怎么再验一遍。阶段 4 的基线（界面的消息、两个界面的 dump、线上的记录，`158a40f`）在 `~/workspace/pbe_equivalence/20261207_master_158a40f/stage4/`，见第 5.3 节；阶段 4 用的引擎、竞技场和策略 AI 的基线（`07a424a`）在 `~/workspace/pbe_equivalence/20261208_master_07a424a/stage4/`，见第 5.4 节。

| 文件 | 驱动、模式 | 局数 | 决策点 | 怎么结束的 | 大小 | 录制 |
|---|---|---|---|---|---|---|
| `engine/random` | env | 2000 | 259,467 | 分出胜负 1929，打到上限 71 | 31.1 MB | 112 秒 |
| `engine/alpha` | env | 2000 | 199,620 | 1917，79，中止 4（原第 83 条，PR #55 修了） | 24.6 MB | 97 秒 |
| `engine/beta` | env | 200 | 4,232 | 40，玩家崩溃 160（第 76 条） | 0.8 MB | 3 秒 |
| `engine/scenarios` | env | 15 | 1,342 | 11，中止 2，崩溃 1，上限 1 | 0.2 MB | 2 秒 |
| `arena/random` | arena | 2000 | 252,433 | 1935，65 | 33.9 MB | 113 秒 |
| `arena/alpha` | arena | 2000 | 198,294 | 1922，73，中止 5（原第 83 条，PR #55 修了） | 27.1 MB | 103 秒 |
| `arena/beta` | arena | 200 | 4,113 | 39，玩家崩溃 161 | 0.9 MB | 2 秒 |
| `ai/smart` | env，ai | 20 | 2,388 | 全部分出胜负；2,102 份决策报告 | 0.4 MB | 28 秒 |
| `ai/genius` | env，ai | 10 | 793 | 680 份报告 | 0.2 MB | 35 秒 |
| `ai/genius-gambler` | env，ai | 6 | 572 | 488 份 | 0.1 MB | 32 秒 |
| `ai/genius-steady` | env，ai | 4 | 289 | 234 份 | 0.1 MB | 22 秒 |
| `ai/genius-fox` | env，ai | 4 | 357 | 294 份 | 0.1 MB | 25 秒 |
| `ai/genius-chameleon` | env，ai | 4 | 306 | 254 份 | 0.1 MB | 33 秒 |
| `ai/genius-shallow` | env，ai | 6 | 396 | 322 份 | 0.1 MB | 16 秒 |
| `ai/smart-vs-genius` | env，ai | 6 | 420 | 352 份 | 0.1 MB | 20 秒 |
| `ui/messages` | 线程版对局（4c 起由会话打，逐条相同） | 9 个样本、10 局 | 399 | 见第 5 节 | 0.1 MB | 5 秒 |

"分出胜负"里也有认输的；"打到上限"是 300 回合没打完。AI 的几份都是无限时间预算、各 AI 默认的采样数，策略 AI 只在出招点留报告；Smart 有 50 个出招点没有报告，都是只剩挣扎的时候（PP 用光，只有 0 号招式可用），记成 `null`。录制时间是 8 个进程并行时的墙钟时间。

界面：`ui/corpus/` 18 个文件（9 个样本 × 2 个座位）；`ui/dumps/qt/` 和 `ui/dumps/web/` 各 25 份 dump、4,633 行（联机 18 份，9 个样本 × 2 个座位；单机 7 份，人对电脑，只有座位 1，断线的两个样本不适用），各 71 张截图；两边的 dump 各 41 MB，截图 41 MB。

**两个界面之间已经有的差别**（`ui/dumps/compare/`，25 份对照，汇总在 `ui/dumps/SUMMARY.txt`；4,633 行里 1,530 行不同，只在这三处）：

- 状态徽标框的宽度，网页比桌面宽 1 个像素（61 对 62，或 60 对 61）：1,712 行。
- HP 为 0 时血条的宽度，桌面 0 像素、网页 2 像素：110 行。
- 联机时开局之前（还没有消息）提示语的字号，桌面 9.0、网页为空：18 行。

其余全部相同：文字、提示、可用与否、按钮、战报、回放的状态。两个界面写回对局的动作和样本里的一样。这些差别是登记下来的现状，不是这一轮要改的。2026-12-07 在 `158a40f` 上重录的那一份（窗口重排、对战标签之后）登记的字段见第 5.1 节。

**已知失败，原样录下。**

- AlphaPlayer 补位时找不到能上场的队员就去换 0 号位，0 号位已经倒下，对局中止（原第 83 条）：env 4 局，arena 5 局。2026-12-04 修了（PR #55）：在带着这个修复的树上重放这两份记录，这 9 局不再中止，和记录不同，是声明的差异。
- 旧 AI 的评分改问引擎的查询之后（PR #58），AlphaPlayer、BetaPlayer 重新决策时交出的动作有一成上下和原来不同，差异逐类记在方案 7.3 节。基线里有旧 AI 的四份，在改动前的树（`5683093`）和改动后的树上各验了一遍：只重演动作的 `engine/alpha`、`engine/beta`，第一处不同逐局相同，都是第 51、52 条已经声明的观察字段（`is_pivot`、能力值），这一批没有添新的；整局再打的 `arena/alpha`、`arena/beta`，第一处不同是 AI 交出的动作的局，从 0 局变成 430 局、9 局。
- BetaPlayer 崩在自己的代码里（第 76 条）：200 局里 env 160 局、arena 161 局，多数是选首发时 `KeyError`（`'cobalion'`、`'blissey'`、`'umbreon'` 等，没有它们的配招表），另有 `ZeroDivisionError` 和 `TypeError`。
- 打到 300 回合上限的：env 里随机 71 局、Alpha 79 局；arena 里 65 局、73 局。
- Smart 有 50 个出招点没有报告，都是只剩挣扎的时候，记为 `null`。

### 6.1 重构阶段 5 的规则语料和性能基线（`5e8065d`，2026-12-11）

目录：`~/workspace/pbe_equivalence/20261211_master_2475423/stage5/`（仓库外，不覆盖；目录名里的提交号是那一轮开工时的 `master`，代码和录的时候的 `5e8065d` 相同），共 1.9 MB，`RECORD.txt` 记着两个文件怎么来的。后面各批的方案和记录在 [`STAGE5_RULES.md`](STAGE5_RULES.md)。

**规则语料 `rules.jsonl.gz`**：562 局，env 驱动，两个座位都是 `Scripted`，每局照自己的场景把回合上限设成脚本长的那一方加 2（7 到 18 回合）；32 局分出胜负，530 局打到上限，一局平均 64 行战报（35 到 159 行）。预置队伍带着招式 291 个、特性 131 个、道具 137 个；规则代码按名字比较到其中 322 个（82、119、121），每一个都有对局（`tests/test_rules_corpus.py` 守着）。有对局的名字一共 334 个：176 个一局、95 个两局、58 个三局、3 个四局、2 个五局（Dry Skin、Water Bubble：同一条规则在几处相隔很远的地方发动）；多出来的 12 个名字自己没有按名字比较的地方（Giga Impact、Judgment、Lunar Dance、Magic Coat、Magnet Rise、Gravity 这些），对局留着是因为它打到了别的留下的对局都没打到的一处。另有 18 对对局内容相同（一只宝可梦的特性和它的超级石），各在自己的名字下。和阶段 4 的语料不同，这些局不是哪一批对局里挑出来的，是给每个名字配的：生成它们的 `tools/rule_corpus.py` 读招式表，按这一条规则在哪里被问（招式打中对方、挨打、用过之后到回合末、交换道具的招式、覆盖特性的招式……）搭场面，对方挑一只这一招打得中的（幽灵系招式打不中幸福蛋，就换别的墙），需要掷骰的几局（用火系招式解冻）是按覆盖报告试出来的种子。

**清单 `tools/rule_names.py`** 读语法树，数规则代码里按名字比较的地方（`--json` 存下每一处）：938 处、在读过的 99 个文件的 37 个里——规则代码 711 处（比较 564、按键查找 79、引用几个文件共用的一份名单 45、名单自己的定义 23），策略 AI 150 处，界面 77 处。每一处带着它的探针：比较的两边各一个（记下比的时候两边的值），或者整个查找一个（记下找没找到）。按类（规则代码）：特性 195、招式 127、道具 117、属性 87、回合内状态 64、天气 34、场地条件 33、异常 28、物种 13、地形 13。

5b 的第一个 PR 之后（`931f463`，2026-12-12：`Env` 读场地状态的声明表，不再自己比这些名字）：922 处——规则代码 693、策略 AI 152、界面 77（策略 AI 多的 2 处是 #101 的）；规则代码里招式 126、道具 113、天气 29、场地条件 25，其余各类不变。少的都在 `main/env.py`。清单看不见的几处读法（屏幕经别名 `target_sidecond`，拆墙经循环变量）不在这几个数里：搬规则的批次以 [`STAGE5_RULES.md`](STAGE5_RULES.md) 第 10 节的工作清单为准。

5b 的第二个 PR 之后（`78dfbeb`，2026-12-12：查询侧读场地状态的 22 处成了登记的处理函数）：900 处——规则代码 671、策略 AI 152、界面 77。规则代码少的 22 处是这样来的：搬走的读法里按天气、地形、伪天气、墙比的，和读法里按特性、招式、属性比的名字，一共 41 处不在 `engine/queries.py` 和 `lib/functions.py` 了；处理函数自己的比较回来 19 处（`engine/rules/field_query.py`：特性 7、招式 4、属性 8）。按类别：天气 29 → 17、地形 13 → 8、场地条件 25 → 19。

**覆盖 `tools/rule_coverage.py`** 把规则语料在包着探针的代码里重放一遍（只在内存里改，树不动），报三样：每一处在多少局里比到的正是它的名字（**打到了**）、多少局里问到过但比的不是它的名字（**问过**）、多少处从来没被问；预置队伍带着的每个名字，给它配的对局打到了它的哪几处；没打到的每一处逐条列出来，是没被问、问过但比的不是它，还是在别的局里打到过。重放的时候每一局都和记录比，562 局都相同（探针不改变对局）。14 个进程时每秒 70 局上下。5a 的那一份（[`STAGE5_RULES.md`](STAGE5_RULES.md) 第 10 节写着放在哪）：688 处里 471 处打到过（定义名单的 23 处不算）；招式 291 个里 209 个规则代码从来不按名字比（它们的效力在数据里：威力、属性、附加效果的几率），80 个每一处都被自己那一局打到，2 个打到一部分；特性 131 个里 12 个没有地方比它，110 个每一处，9 个一部分；道具 137 个里 16 个、30 个、91 个。没有一个名字哪儿都没打到。

**登记了的处理函数**（5b 的第二个 PR 起）：读法成了处理函数，清单里就没有那一处了，所以 `tools/rule_coverage.py` 给每个登记了的处理函数一处自己的位置（`engine.hooks.registered()`，在子进程里问，主进程照样重放）：它跑过——它的状态开着的时候它的钩子点被问到——记“打到了”，钩子点被问过而它的状态关着记“问过”，钩子点没被问过记“从没问”。报告的第二张表逐个列出（钩子点、状态、处理函数、各几局）。5b 的第二个 PR 之后：22 个处理函数，19 个在某一局里跑过，Mud Sport、Water Sport、Aurora Veil 三个语料一局也没打到（和 5a 时一样；它们的场面在 `tests/test_rules_field_query.py` 里）。第一张表：天气 26 处（17 处打到过、2 处只问过、7 处从没问；第一个 PR 之后是 29 处，16、4、9），地形 12 处（8、2、2；原 13 处，9、2、2），场地 28 处（21、4、3；原 25 处，19、3、3）。预置队伍带着的名字里，招式“每一处都被自己那一局打到”的 80 → 77、“打到一部分”的 1 → 3、“只在别的对局里打到”的 0 → 1，特性 110 → 109、“打到一部分”的 9 → 9、“只在别的对局里打到”的 0 → 1：Thunder、Hurricane、Blizzard、Swift Swim 的比较现在写在处理函数里，天气开着才问得到，给它们配的对局里没有那个天气（特征测试里有）。

**性能 `bench.json`**：机器当时很忙（平均负载 390 到 512），只当量级——引擎 4042 回合每秒，录一份记录是打这一局的 32.3 倍，每 1000 局 177.1 MB；Smart 每步决策 0.091 秒、每秒 88 个样本和 1658 次模拟；Genius 每步 0.28 秒、每秒 28 个样本和 1109 次模拟；工作进程的内存峰值 123 MB。提交之后在门禁跑过的那棵树上又量了一次（`bench-2fe956e.json`，平均负载 203 到 328）：引擎快 4%，Smart 慢 13%，Genius 快 9%——代码相同，这就是测量自己的波动。以后每一批前后各量一次，和这两次比。

## 7. 实测：确定性、开销、大小、性能

- **确定性。** 同一份代码录两次，文件逐字节相同；1、2、4、8 个工作进程录出的对局行逐字节相同。用 Python 3.10 录、3.7 验（numpy 从 2.2.6 换成 1.21.6，torch 从 2.8.0 换成 1.13.1）：16 份记录、24 条验证全部 `0 differ`，一共 8,475 局（引擎 4,215、竞技场 4,200、AI 60），其中 AI 的 60 局各验了两遍（重新决策、只重演动作），界面样本 9 个（10 局）。线程版对局发的消息两次运行相同。两个界面的 dump 整个目录重跑一遍，9,266 行逐行相同（截图不逐字节相同：场上的精灵是动图，截到的那一帧不一样）。
- **开销。** 2000 局随机对局，8 个进程：录 112 秒，验 115 秒。单个进程里一局 28 回合的对局（67 个决策点）：空打 0.007 秒，录 0.158 秒，重演 0.157 秒；40 局（2,837 回合）空打 0.51 秒，也就是每秒 5,545 回合，录 15 秒，重演 16 秒。只录动作序列的 `collect.py` 录 2000 局是 10 秒左右（`ACCEPTANCE.md` 5.3 节原先的实测）。
- **大小。** 一个决策点存下来平均 1.5 KB；平均一局压缩前 187 KB，每千局 177 MB，gzip 之后 2000 局是 25 到 34 MB。整个基线目录 237 MB，其中界面的 dump 和截图 123 MB。
- **性能的四个数**（`performance.json`，Python 3.10.21，各三次取中位数，测量时 load average 53）：无界面无文本每秒 6,009 回合（60 局 4,010 回合，一遍 0.67 秒）；Smart 每步决策 80 毫秒、Genius 263 毫秒，都是各自默认的时间预算，这时 Smart 每秒 1,876 次模拟、Genius 1,181 次；一个工作进程的峰值内存 147 MB；克隆时间内核还没有 `clone()`，记成 `null`。
- **机器。** 这是一台别人也在用的机器，这一天 load average 在 50 到 450 之间，上面的时间只能当量级；同一份录制在负载 400 上下时要 131 秒，负载 50 时 112 秒。

## 8. 这一来查明的事

- **同一个任务在 env 和 arena 里不是同一场对局。** `BattleEnv` 给引擎一个自己的发生器（从这一局的种子起；录基线时靠 `engine_scope` 替换引擎模块，阶段 1a 起是对局场地上的 `Env.rng`），玩家从模块的 `random` 取数；竞技场里引擎、玩家、队伍装载都从模块的 `random` 取数，按被调用的先后消耗，对局开始前就先取过（建 `Game(mode='test')` 时为它自己的两个 AI 各抽一次性格）。随机对随机、Alpha 对随机、Smart 对 Smart 各抽了一批任务，66 个里 66 个不同；头一处 62 个是第 0 点对方队伍里一只宝可梦的性别（队伍里没写性别的，装载时从 `random` 抽），另外 4 个在玩家的动作上。所以两个驱动各留各的基线，不互相比；阶段 1b 把竞技场接到了 `BattleEnv` 上，对局仍按竞技场原来的次序取随机数，竞技场的三份语料用不变的工具重验通过。
- **线程版对局先到先得（4e 之前的对局驱动）。** `Game.mainloop` 按座位线程醒来的先后收集动作，换人的先后、伤害都会跟着变。适配器让座位按记录里的次序交卷（对方先交够了它才交），这样线程版打出的就是 `BattleEnv` 那一场。随机对随机、Alpha 对 Alpha、Alpha 对随机各抽一批任务，分出胜负的 172 局逐点相同（双方的观测、掩码、事件、文本、动作、怎么结束的），发的消息两次运行也相同；另有 8 局打到回合上限，线程版没有上限，不打。
- **录一份记录比空打慢 30 倍左右**（机器很忙时量到过 17 倍）。采集 2000 局的语料是 10 秒，逐点记观测是两分钟。等价检查用得上，训练和采集不该带着它。

## 9. 工具自身的测试

`python -m unittest tests.test_equivalence`（71 个用例，约 2 分钟，机器忙时更久）。只要引擎、numpy 和策略 AI 要的东西：不用 pytest、torch、Qt。开着动画的那两个用例要素材里有动画，没有就跳过并说明。

- 录了再验完全相同：同一进程、换进程、换工作进程数（1、2、4），文件逐字节相同。
- 记录就是驱动打的那一局：env 的等于 `ai.neural.record.play_game`，arena 的等于 `ai.arena.play_one`，会话驱动的对局（`play_sessioned`）的等于 `BattleEnv`（固定场景，另见下；4e 之前比的是线程版）。
- 改事件值、观测字段、掩码位、文本、终局结果、动作，报告准确的字段路径；改 AI 的评分或选择只有 `--mode ai` 发现；旧报告被重复使用能发现。
- 中途换人、多次换人、入场再倒下的暂停点顺序；漏动作、多余动作、非法下标；没消费完的轨迹。
- 事件存下之后再改原对象，记录不变；嵌套容器、枚举、特殊浮点的规范化稳定；不认识的对象报错。
- 另一种版本、空文件、截断、缺字段、只有摘要的旧格式，明确报错；清单的局数和任务对不上报错。
- 引擎变了（伤害系数、少记一条事件、文本、AI 的一个评分、引擎崩溃）能发现，撤回后恢复。
- 界面样本：每个样本有它该有的东西（特性从记录里读回来核对）；没有认输的那局和 `BattleEnv` 逐点相同，认输的那局到认输那一点为止相同；每次被问之后座位交出的紧跟在询问消息之后；日志的每一行和事件的文本逐条对得上；改一条消息、删一个动作、改一个状态字段、改一步动作，路径报得出；样本文件写错了（没有对局、场景不存在、认输写错、回合里没被问过）明确报错。
- 开着动画（`ui --animate`）：还是 `BattleEnv` 打的那一局，逐点相同；战报的行并成节拍，一条消息带着一个节拍，问在节拍之外，节拍里的行和事件的行逐条对得上，各座位拿到的是自己的那一份；`ui --animate` 录了再验相同，语料的文件里带着节拍；素材里没有动画就拒绝，不写文件。

另外两个工具各有自己的用例。

`python -m unittest tests.test_wire`（19 个用例，约 15 秒）。记录的读写和比对只要引擎；经真的服务器打样本的那几个要 PyQt5、redis、werkzeug（和 `tests/test_web_server.py` 一样），没有就跳过。它们打的是这里现做的短样本（`voluntary_switch` 的一局，一方在第几回合认输），每个几秒钟；`tests/equivalence_ui_samples.json` 的样本本身靠手工录（5.3 节）。

- 流和记录：第一个状态是全的、之后是变化、再是"没变"，和 `ui` 记录一个样；元组留着；记录（压缩的和不压缩的）读了再写相同；不是这个工具的记录、别的版本、没说是哪一路的、没有样本、截断、少一条流、多一件不认得的事，都拒绝。
- 比对：两份记录的不同报到叶子；另一个记录里没有的样本、同名不是同一路的两份记录；对 `ui` 记录只比到它所有的那一段，补发的那一条另外说明。
- 脚本：`BattleEnv` 打出的动作、认输的位置、线上形式的队伍、后交的座位等先交的到了再交。
- 经联机服务器：录两遍逐条相同；和不经服务器的线程版对局的消息流逐条相同（打到第 3 回合才认输：伤害的随机数也出自工具播种的发生器）；没答就走的和答了才走的两种回来；记录、再打一遍验证、改了一处的记录验证失败；工具的输出里没有引擎和服务器的线程过后打印的东西。
- 经 `/ws/pve`：页面两遍相同，和 `ui` 记录的 1 号座位逐条相同；电脑的座位只收到战报；开着动画时消息带着节拍。
- 变异检查（2026-12-07）：撤掉播种、不数交卷、`/ws/pve` 丢掉节拍、不扣住对方的答案，各有用例失败。

`python -m unittest tests.test_ui_dump`（20 个用例）。比对逻辑、命令行的退出码、`run` 的清单、流的读法都是纯 Python、手造的 dump；桌面的 dump 在子进程里跑一个手造的四事件流（要 PyQt5）；网页的钩子那一条要浏览器工具的环境和一台本树的网页服务器（`POKE_WEB`），没有就跳过并说明，汇报里记作没验。

- 两个 dump 逐字段比，路径报到叶子；数字差在 0.011 以内算相同；`null`、`NaN` 对数算不同，`null` 对 `null`、`NaN` 对 `NaN` 算相同；一个 dump 少一个键算不同。
- 一个字段、一个阶段里的一个字段留下不比；带节拍的行留下不比，并说出留下多少。
- 桌面窗口对一份手造的流 dump 得出该有的键；页面的钩子得出同样的键。
- 变异检查（2026-12-07）：比对把藏着的控件（`null`）当成数、不认 `阶段:`、钩子不 dump 回合，各有用例失败；两个客户端各把回合数的文字改掉一个字符（`Round 3!`），对基线比，报出的字段是 `/round/0`（那一个流的 54 行全在它上面），没有改的同一趟和基线逐行相同。

固定场景在 `tests/equivalence_scenarios.json`，每个写明 `shows`：选首发、Mega、Z、挣扎、自主换人和被对方强制的换人、一步里几次暂停、双方补位、踩钉子再倒下、终局，以及停下来的一局：一局在第 1 回合补位时由 `tests/equivalence_seats.py` 的座位交出倒下的那一只，引擎不收，对局由它这一侧中止（修掉待修清单第 83 条以后，仓库里的玩家不再交出引擎不收的动作；原来中止的两局都是 AlphaPlayer 这样中止的）；BetaPlayer 被要求回合内换人时除零；打到 300 回合的上限。场景是 2026-12-01 按 AlphaPlayer、BetaPlayer 当天打的局选出来的；旧 AI 的评分改问引擎的查询之后（2026-12-04，PR #58）它们的决策有一成上下不同，这些局会走到别的路上、显示别的东西，所以场景里的 Alpha、Beta 座位换成 `tests/equivalence_seats.py` 的 `AlphaAsItWas`、`BetaAsItWas`：今天的 AI 配当时的评分（`tests/old_ai_scoring.py`），每一局还是选它时的那一局。

规则语料（6.1 节）的用例在自己的模块里。`python -m unittest tests.test_rules_corpus`（10 条，半分钟上下，几个进程一起；只要引擎）：规则代码按名字比较到的、预置队伍带着的名字都有对局；同一局不为一个名字留两遍；每一局都是短的照脚本打的对局（两个 `Scripted` 座位、一个名字、回合上限是脚本长的加 2）；562 局打出来和录的相同（怎么结束、每一行战报、每个决策点双方的摘要）；比对看得出改了一行、少一行、多一行，改了状态、掩码和结果；`tools/rule_coverage.py` 的探针不改变对局，并且说得出每一处比到了什么。`python -m unittest tests.test_rules_registry`（25 条，六秒）是规则层自己的用例，见 [`STAGE5_RULES.md`](STAGE5_RULES.md) 3.7 节。变异检查（2026-12-11，阶段 5 的 5a）：登记表不查名字、交代表删一行、清单工具漏一类（属性）、改一条规则（剩饭回十分之一）语料报出不同的行、规则层的模块导入时抽随机数、探针什么都不记、比对不比战报的行——各有用例失败。

## 10. 没有做的、下一步

- 克隆时间：内核从架构重构的阶段 2a 起有了副本（`engine/turn.py` 的 `TurnFlow.clone()`），`bench` 还不量它，记成 `null`；手量的数字在 [`ARCHITECTURE_PROPOSAL.md`](ARCHITECTURE_PROPOSAL.md) 7.3 节阶段 2a 的记录里。等阶段 2 做完、对外的 `Battle` 定下来，`bench` 改量 `Battle.clone()`。
- 对账的脚本 2026-12-07 进了仓库（阶段 4a，`tools/ui_dump.py`，第 5.1 节）；两个界面之间已知的差别只是登记，没有修。桌面那一半的联机窗口开在一个从没连过的替身客户端上，和桌面大厅开的真窗口一样，第一条消息以前不刷新提示语，所以 `initial` 那一行的提示语和页面不同（待修第 155 条）；那一条修掉时，`initial:/prompt` 就不用再留下。
- `ui` 记录里的重连样本是手工剪出来的模型（第 5 节）；经真的服务器的那一段 2026-12-07 起由 `tools/wire.py` 录（第 5.2 节）。线上的记录不经过桌面客户端的窗口和真的浏览器：人用的那一段仍靠 `tests/test_ui_lobby.py` 的联机用例和人工。一个客户端一直不回来、对局被拿走座位的那一种没有样本。
- 开着动画的 dump 只在 Speed 按钮的 1× 下录；4× 下页面有一行偶发（待修第 153 条）。
- 阶段 1b 把竞技场接到了 `BattleEnv` 上（2026-12-02）：每一局仍按竞技场原来的次序取随机数（第 8 节第一件事），竞技场的基线照用。竞技场的行为一旦合法地变了，新基线要写明来源。

