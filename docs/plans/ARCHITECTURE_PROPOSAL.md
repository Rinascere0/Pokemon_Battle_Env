# 架构重构方案：数据 → 引擎 → 会话 → 使用方

> 状态：提案，没有改动任何代码。基线是 `vibe` 分支，引擎文件和提交 `2500aaa` 相同。
> 文中的"第 N 条"指 [`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 里的编号。现状的逐项分析见 [`PROJECT_ANALYSIS.md`](PROJECT_ANALYSIS.md)，这里只引用结论。
> 读者：之后照着它改造仓库的人。代码块都是示意，用来说明接口的形状，不是最终代码。

## 0. 结论

**现状。** 引擎的核心计算是对的（种族值、伤害公式、属性相克都核对过），问题出在组织方式上：

- 规则写在三个大文件的字符串分支里：`Utils` 1,712 行、`Pokemon` 1,327 行、`BattleLog.translate` 604 行，185 处按特性名比较，81 处按招式名比较。数据表里现成的字段大半没有代码去读。
- 同一段回合流程写了四遍。
- 随机数和打印是模块级的全局量。
- 日志对象在引擎的调用路径里改状态、推界面、睡 0.2 秒。
- 每个玩家一个线程，靠 10–100 毫秒的轮询传动作。

**方案。** 把仓库分成五层，依赖只朝下：

| 层 | 放什么 | 对上的接口 |
|---|---|---|
| 数据 `data/` | 图鉴、招式、特性、道具、属性表、第七世代的数值、队伍解析 | 只读的表和纯函数 |
| 引擎 `engine/` | 状态、回合流程、规则、查询 | 一个 `Battle` 类，七个方法 |
| 会话 `session/` | 把一局对局和两个决策方接起来；事件分发、认输、取消、录制、回放、连打 N 局 | `Session` |
| 决策方 `agents/` | 人类、随机、旧的启发式、Smart、Genius、强化学习 | `Agent.decide(ctx) -> Action` |
| 使用方 `ui/` `net/` `app/` | PyQt 界面、联机、命令行（竞技场、联赛） | 订阅事件、提交动作 |

规则的写法换成四层：**数据里的声明式字段 → 约四十种通用效果 → 少数具名处理函数 → 十几个钩子点**。引擎核心里不再出现招式名、特性名、道具名。

**收益。**

- [`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 的 75 条里，绝大多数的成因在结构上消失，或者变成"一处小改 + 一条测试"。
- 新增一条规则，从"在 400 行的函数里加分支"变成"加一行数据，或者加一个十几行的处理函数"。
- 界面、联机、AI、训练环境不再各写一份驱动逻辑。
- "规则实现了多少"可以由程序列出来，不用靠人读代码。

**代价。** 引擎核心约 3,200 行要拆开重写，接入层要重写（大部分是变薄）。建议按阶段 0–5 推进（第 7 节，阶段 0 是准备），每个阶段结束时测试全绿、被替代的旧代码删掉。阶段 1、2 不改任何规则。

**这个方案不解决的。** 规则本身还是要一条一条写对，结构只是让每条规则可见、可测。性能要实测。Smart AI 是按引擎现在的行为建模的，规则修正之后要重新校准。

## 1. 目标和约束

目标，按优先级：

1. **规则可核对。** 每条规则只写在一个地方，旁边能标出处，能单独测。
2. **引擎和使用方解耦。** 界面、网络、AI、训练环境都不需要认识引擎内部的对象。
3. **加东西不改旧代码。** 新招式、新特性、新 AI、新的使用方，都是"加一个文件或一行数据"。
4. **简单。** 对外一个类七个方法；对内五个概念（状态、流程、规则、查询、事件）。

约束：

- Python 3.7（`py37` 环境）、PyQt5，不引入重量级依赖。
- 现有的数据表（Showdown 风格的招式和图鉴）继续用。
- 现有测试的行为断言尽量保留：写作时引擎 57 条、AI 105 条，它们是现成的规则说明书。
- 目标仍然是第七世代的单打 6v6。双打和别的世代不在范围内，但不要堵死。
- 结构改造的每个阶段都可以和"修规则"分头做。

## 2. 现状的十个痛点

| 编号 | 痛点 | 现在的样子 | 后果 |
|---|---|---|---|
| A | 规则写在大函数的字符串分支里 | `effect_move` 433 行、`resolve_move` 329 行、`calc_dmg` 417 行、`add_vstate` 108 行。数据表里的 `selfSwitch`、`ignoreDefensive`、`struggleRecoil`、`condition` 没有代码读。暴击率、随机数档数、场地倍率这些常数散在各处 | 名字拼错就静默失效（第 41、53、60、65 条）；数据里有、引擎里没有（第 33、36、41、46 条）；整类招式没处理（第 42–44 条）；少一个分支就是一个特性失效（第 51–61 条）；该拦的没拦（第 62、63 条）；数值用的是别的世代的（第 45–50 条） |
| B | 没人走过的分支一走就崩 | 第 1、2、19–27 条都是只在很少走到的分支里才暴露的低级错误：拼错的属性名（`SpD`、`user.poison`）、少传的参数（`random.sample`、`add_status`）、用错的变量（`sk_type *= 1.2`）、没初始化的字段（`self.future`）、错位的对象（`self.status['slp']`、`self.slotCondition`）。第 3、4 条是数据的问题 | 对局直接中断 |
| C | 持续时间各管各的 | `lib/const.py` 的 `vstatus_turn` 是一张手写名单；`Env.step` 另算一份；有的状态用 10000 表示"到换下为止" | 第 8、28、29、30、31、35 条，Mat Block（第 42 条） |
| D | 状态散在互相引用的对象上 | `Pokemon`、`Player`、`Game`、`Env`、`Utils`、`BattleLog` 互相持有引用。Mold Breaker 和魔法空间靠把 `ability`、`item` 改成 `None` 再改回来 | 克隆一份对局要 386 行手工代码（`lib/smart_ai/sim.py`）；AI 只能自己猜引擎的"刚上场"标志，猜得和引擎不一样（第 67 条） |
| E | 日志对象在引擎里做副作用 | `log.add()` 处理一条日志：拼文本、打两行 `print`、推给界面、睡 0.2 秒，都在引擎线程里。`translate` 顺手把特性标成已公开、判定输家 | 引擎离不开界面和文本；训练环境只好再写一个 `EventLog`，把这两个副作用抄一遍 |
| F | 同一段回合流程写了四遍 | `Game.mainloop`、`tools/ai_arena.py` 的 `SyncGame.play`、`lib/smart_ai/sim.py` 的 `play_turn`、`lib/rl/env.py` 的 `BattleEnv._loop` | 改流程要改四处，漏一处就分叉 |
| G | 全局的随机数和 `print` | 引擎里有 35 处模块级的 `random.*`、40 处 `print`。AI 和训练环境各自在运行时替换它们，还要一把全局锁（`SIM_LOCK`） | 固定种子不能复现（第 75 条）；测试靠替换模块变量；同一进程里两个 AI 不能同时思考 |
| H | 线程加轮询 | 对局一个线程、每个玩家一个线程，`sleep(0.01)`、`sleep(0.1)` 轮询；`Game.call_switch` 死等 | 第 73 条的卡死；退出和认输要靠标志位 |
| I | 观察、合法动作、校验各算各的 | `get_state` 返回引擎对象的引用，还泄漏对方的隐藏信息（第 71 条）；`check_valid_action` 顺手改写动作；AI、训练环境各自重算掩码 | 信息泄漏；引擎的 `switch_on`、`activate` 和 AI 的模型对不上（第 66、67 条） |
| J | 旧 AI 各带一份伤害公式 | `lib/tool.py`、`lib/tool2.py` 各 330 行，已经和引擎对不上，测试里专门断言"两者一致"。Smart AI 的估值直接调用会消耗道具的 `calc_dmg`（第 68 条） | 同一个公式三处维护 |

## 3. 总览

### 3.1 分层

```
              ┌──────────────────────────────────────────────────────────┐
 使用方       │ 桌面界面 (PyQt)  │  联机服务器 / 客户端  │  命令行：竞技场、联赛  │
              └───────────────┬───────────────┬──────────────────┬───────┘
                              │ 订阅事件、提交动作（Qt 信号 / JSON / 直接调用）
              ┌───────────────┴───────────────┴──────────────────┴───────┐
 会话         │ Session：一局对局 + 两个座位上的决策方 + 事件订阅者          │
 session/     │ Match（连打 N 局）、认输与取消、录制、回放                  │
              └───────────────┬───────────────────────────┬──────────────┘
                              │ decide(观察, 合法动作)       │ 在副本上 step() 做模拟
              ┌───────────────┴──────────────┐ ┌──────────┴──────────────┐
 决策方       │ 人类 / 随机 / 旧启发式        │ │ Smart / Genius / RL     │
 agents/      │                              │ │                         │
              └──────────────────────────────┘ └─────────────────────────┘
              ┌──────────────────────────────────────────────────────────┐
 引擎         │ Battle：start · step · pending · result · observe · legal · clone │
 engine/      │   turn/     回合流程（唯一的一份，停在决策点）               │
              │   effects/  规则：数据 + 通用效果 + 处理函数 + 钩子          │
              │   queries   查询：伤害、能力值、命中、行动顺序（纯函数）      │
              │   state     状态：纯数据，可整体复制                        │
              └──────────────────────────────┬───────────────────────────┘
                                             │ 只读
              ┌──────────────────────────────┴───────────────────────────┐
 数据         │ 图鉴、招式、特性、道具、属性表、rules/gen7 的数值、队伍解析    │
 data/        │                                                              │
              └──────────────────────────────────────────────────────────┘
```

### 3.2 依赖规则

箭头只朝下。`engine/` 不 import `session/`、`agents/`、`ui/`、`net/`，也不 import PyQt。`agents/` 可以用引擎的查询函数，但拿不到正在进行的对局，只能拿到观察值和自己的副本。

### 3.3 六条原则

1. **引擎只做一件事**：给定动作，推进对局，吐出事件。不打印，不睡眠，不认识线程、界面、网络、AI。
2. **状态是纯数据**：能整体复制，没有反向引用；所有修改经过少数几个原语。
3. **规则是数据加小函数**：引擎核心不认识任何招式名、特性名、道具名。
4. **一份流程**：回合怎么走只写一次，所有使用方共用。
5. **一个出口**：引擎对外只吐事件。文本、界面、网络、录制都从事件来。
6. **数值有出处**：第七世代的常数集中在一页，每项旁边写来源。

## 4. 设计

### 4.1 对外接口：`Battle`

```python
class Battle:
    """一局对局。持有全部状态和随机数。"""

    def __init__(self, teams, seed=0, rules=GEN7): ...
    def start(self) -> Request
    def step(self, actions, on_forced=None) -> List[Event]   # 推进到下一个决策点或结束，返回期间的事件
    @property
    def pending(self) -> Optional[Request]                    # 现在在等谁做决定；None 表示已经结束
    @property
    def result(self) -> Optional[Result]                      # 胜者、结束方式、回合数
    def observe(self, seat) -> Observation                    # 这个座位看得到的一切，纯数据
    def legal(self, seat) -> LegalActions                     # 这个座位现在可以做什么
    def clone(self) -> "Battle"                               # 完整副本，含随机数状态
```

决策点只有四种，用同一个 `Request` 表示：

| 种类 | 谁 | 可选什么 |
|---|---|---|
| 选首发 | 双方同时 | 六个位置 |
| 出招 | 双方同时 | 能用的招式（各自可以带 Mega 或 Z）、能换上的位置；没有 PP 时只剩"挣扎" |
| 回合内强制换人 | 被 U-turn、Dragon Tail 这类招式换下的一方，当场 | 存活的替补 |
| 倒下后补位 | 倒下的一方，回合末 | 存活的替补 |

三种使用方写出来是同一个形状：

```python
# 1) 同步跑完：竞技场、联赛、测试、AI 对 AI
battle = Battle(teams, seed=42).start()
while battle.pending:
    actions = {seat: agents[seat].decide(battle.context(seat)) for seat in battle.pending.seats}
    for event in battle.step(actions):
        recorder.show(event)
assert battle.result

# 2) 界面、服务器：一个后台线程跑上面的循环，人类的答案从另一个线程用 session.submit() 送进来
# 3) AI 模拟：在自己的副本上走一个回合
sim = battle.clone()
sim.step({0: my_action, 1: foe_action})
value = evaluate(sim.state)                                  # 纯函数
```

回合内的强制换人发生在引擎走到一半的时候，用 `on_forced` 回调当场要答案；不传就换上第一只存活的替补。

`step()` 对每个答案都先用 `legal()` 校验。不合法的动作不会被"尽量修正"，而是让对局以"非法动作"结束，并记下是哪个座位。

### 4.2 状态

```python
BattleState
  sides:   (SideState, SideState)
  field:   FieldState                 # 天气、场地、伪天气，各带剩余回合
  turn:    int

SideState
  team:        [MonState] * 6
  active:      int                   # 场上的位置
  conditions:  {SideCondition: Timed}    # 反射壁、顺风、撒菱……只存激活的
  mega_used:   bool
  z_used:      bool

MonState
  species, level, gender, nature, ivs, evs
  item, ability                      # 各只有一个。"被忽略"是查询时的开关，不改这里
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
- **名字用枚举。** 属性、能力、异常状态、回合内状态都是 `Enum`，值沿用数据表里的 id。写错名字在导入时就报 `AttributeError`，不会像 `'Snow Clock'` 那样静默失效。
- **只存激活的东西。** 现在每只宝可梦一出生就带着 60 个键的 `vstatus` 字典，大部分是 0。
- **"被忽略"不改状态。** Mold Breaker、魔法空间这类效果，是查询时带的一个开关，由钩子机制统一处理。现在的写法是把 `ability` 或 `item` 改成 `None`，用完再改回来，调用方都得记得"改回来"。
- **`clone()` 是引擎自带的。** 状态是纯数据，复制就是一个结构复制。随机数状态一起复制，所以副本和本体走同样的随机序列。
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
    倒下检查；需要补位时就地问（回合内强制换人，决策点）
  回合末：天气、异常状态、道具、特性、回合内状态、场地状态的计时
  倒下的补位（决策点），入场效果
  胜负判定
```

实现上是一个生成器：走到需要决定的地方 `yield` 一个 `Request`，收到答案后继续。`Battle.step()` 是它外面二十行的封装。

"能不能行动、这一招能不能出"只有一个函数 `can_act(state, mon, move)`，返回"能"或者"不能，原因是什么"。合法性、回合流程、AI 估计行动概率、界面把招式按钮灰掉并提示原因，用的都是它。Truant 和硬直现在是算出来了没人读（第 34、35 条），因为只有一个地方会读。

### 4.4 规则怎么写

一条规则落在哪一层，看数据表能不能表达：

```
① 数据里的一行（声明式字段）
      ↓ 数据表达不了的
② 通用效果：约四十种，每种写一次，所有招式共用
      ↓ 通用效果覆盖不了的
③ 具名处理函数：@move("sleep-talk")，按 id 登记
      ↓
   特性、道具、场地、回合内状态一律写成
④ 钩子函数：挂在钩子点上，按 id 登记
```

**① 数据。** 招式表里已经有 `status`、`boosts`、`secondary`、`drain`、`recoil`、`heal`、`selfSwitch`、`slotCondition`、`sideCondition`、`weather`、`terrain`、`ignoreDefensive`、`willCrit`、`critRatio`、`multihit`、`stallingMove` 这些字段。现在只有一小部分被读。新的流水线逐个字段交给对应的通用效果。Sacred Sword 的"无视对方的防御等级"就是这样：数据里有 `ignoreDefensive: True`，伤害函数读它，不需要任何一行专门的代码（第 46 条）。

**② 通用效果。** 附加异常状态、附加回合内状态、能力升降、固定伤害和按等级 / 体重 / HP 比例算的伤害、连续攻击、一击必杀、反伤、吸取、自我回复、蓄力两回合、延迟命中、自爆、各种换人、守住类、场地状态、天气和场地、Z 效果。

**③ 具名处理函数。** 睡梦、模仿、挥指、借助这类"调用别的招式"的，戏法空间这类有特殊规则的，以及少数机制独特的招式。现在 `effect_move` 里按名字写的分支，大部分会归到 ① 和 ②，剩下的搬到这里，一个函数只管一招。

**④ 钩子。** 特性、道具、场地、回合内状态不写在查询代码的 `if` 里，而是登记到钩子点上：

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

一个特性可以挂多个钩子（活力既改攻击又改命中）。钩子可以否决，也可以返回修改后的值。引擎按固定的顺序问：攻击方、防守方、场地状态、天气。Mold Breaker 是"问防守方的特性时跳过一部分钩子"，不再是改写对方的 `ability`。

**登记表和自检。** 处理函数和钩子都用装饰器登记，比如 `@move("sleep-talk")`、`@ability("sturdy")`。仓库里加三个启动时就跑的检查：

1. 登记的名字必须在数据表里存在。`@ability("Snow Clock")` 在导入时就报错。
2. 数据表里出现的每个字段，必须有代码读它。新的数据表多了一个字段而引擎没接上，测试失败。
3. 每个处理函数至少被一条测试执行到。

第 1、3 条合起来，第 1、2、19–27 条那类"没人走过的分支一走就崩"就不会再等到对局里才发现。第 3、4 条那样的数据问题，交给启动时的数据校验。

**统一的时长。** 所有带时间的东西用同一种写法，在一处计时：

| 时长 | 怎么计 | 例子 |
|---|---|---|
| 本回合 | 本回合结束就到期 | Mat Block、快速防守、广泛防守 |
| 按拥有者的行动计 | 拥有者每行动一次减一 | 挑衅、再来一次、定身法、混乱 |
| 到拥有者下一次行动 | 拥有者行动时到期 | 同命、心眼 |
| 固定回合数 | 每个回合末减一 | 反射壁、光墙、顺风、神秘守护、治愈之愿 |
| 到换下为止 | 不计，退场时清掉 | 替身、寄生种子、束缚、着迷 |

现在的第 8、28、29、30、31、35 条和 Mat Block 都是同一个毛病：该按拥有者的行动计的，按全局回合末计了；或者名单里漏了一项。

**数值集中。** `data/rules/gen7.py`：

```python
CRIT_RATE        = (1 / 24, 1 / 8, 1 / 2, 1)     # 第七世代；第六世代的第一档是 1/16
STAGE_MULT       = lambda n: (2 + n) / 2 if n >= 0 else 2 / (2 - n)
ACC_STAGE_MULT   = lambda n: (3 + n) / 3 if n >= 0 else 3 / (3 - n)   # 命中和闪避以 3 为底
DAMAGE_ROLLS     = tuple(range(85, 101))          # 16 档
TERRAIN_POWER    = 1.5                            # 第七世代；第八世代是 1.3
GRASSY_WEAKENS   = {'earthquake', 'bulldoze', 'magnitude'}
CONFUSION_SELF_HIT = 1 / 3
PP_MULTIPLIER    = 1.6                            # 本项目自己的选择，不是游戏规则
```

每一项旁边注明出处（Showdown 的实现或神奇宝贝百科）。评审"是不是第七世代的规则"时只看这一页。第 47–50 条的数值归到这里；第 45、46 条变成伤害函数里清清楚楚的两步。

**四个例子：现在是怎么写的，新办法怎么写。**

| 规则 | 现在 | 新办法 |
|---|---|---|
| Parting Shot（第 41 条） | 没有任何处理 | 数据里已有 `selfSwitch`；再加一行降能力的通用效果，完事 |
| 结实 Sturdy（第 52 条） | `to_faint` 里只写了气势披带 | `@ability("sturdy")` 挂在"将要倒下"的钩子上，一个函数 |
| 挑衅（第 31 条） | 名单 `vstatus_turn` 里减一次，当回合就少了一回合 | 时长写"按拥有者的行动计，3 次"，由统一计时处理 |
| Fake Out（第 66 条） | `switch_on` 标志在回合末被清掉 | 数据里标"只在上场后第一次行动时有效"，看的是 `move_actions` 计数 |

### 4.5 事件、随机数、文本

**事件。** 引擎对外只吐事件。种类控制在二十个上下：回合开始、出招、伤害、回复、异常状态、回合内状态的开始和结束、能力变化、特性发动、道具消耗、天气和场地、换人、倒下、动作失败（带原因）、对局结束。每种是一个小的数据类，字段里带数字：

```python
Damage(target=(1, 0), amount=187, effectiveness=2.0, crit=False, type_='Ground')
MoveFailed(user=(0, 2), move='earthquake', reason='protected')
```

现在的 `log.add(actor, event, target, val, type)` 已经很接近这个形状，差别在于它同时负责拼文本和推界面。

**随机数。** `Battle(seed)` 自己持有一个 `random.Random`。所有随机都从这里取。测试和 AI 想固定随机数，就传一个自己的对象进去，不用再替换模块里的全局变量。

**文本。** `render(event) -> str` 是一张模板表，一个文件。现在 `translate` 里 604 行的分支，多数是把"事件 → 一句话"搬到模板里；"特性被公开"和"谁是输家"这两个副作用从这里拿掉：前者是规则（写进 `public`），后者从 `result` 来。以后要中文文案，再加一张表。

### 4.6 会话

```python
session = Session(Battle(teams, seed), agents=[HumanAgent(), make_agent('genius', rng)])
session.subscribe(presenter.on_events)     # 界面、文本输出、录制、网络都从这里拿事件
session.run()                              # 同步跑完：竞技场、联赛、测试、AI 对 AI

session.start()                            # 或者放到一个后台线程里跑：界面、服务器
session.submit(seat, action)               # 人类或远端玩家的答案
session.surrender(seat)                    # 立即结束，记为认输
session.cancel()                           # 关窗口：唤醒所有在等的决策方，结束对局
```

- **线程模型。** 引擎只在一个线程里跑。界面线程只做两件事：收到事件后刷新，收到决策请求后启用按钮。人类的答案用 `submit()` 送回去。没有轮询，没有 `sleep`。
- **节奏属于界面。** 现在"每条日志之间停 0.2 秒"写在引擎的调用路径里。新的做法是界面按自己的播放速度逐条展示事件，引擎一口气走完一个回合。
- **异常。** 引擎抛异常时，会话捕获它，把对局记成"崩溃"并带着堆栈结束，界面不会卡死。训练环境里已经是这么做的，搬过来就行（第 73 条）。
- **AI 等级是参数。** `AI_LEVEL` 不再是模块全局变量，由入口传进来，随机数也一起传（第 75 条）。

### 4.7 决策方

```python
class Agent:
    def decide(self, ctx: DecisionContext) -> Action: ...

DecisionContext
  kind     # 决策点的种类
  seat
  view     # Observation
  legal    # LegalActions
  events   # 上一次替我决定之后发生的全部事件
  fork()   # Battle 的副本：对方的隐藏信息已经按我知道的清空，我可以往里填猜测，然后在上面 step()
```

- `Action` 只有两种：`Action.move(序号, mega=False, z=False)` 和 `Action.switch(位置)`。现在是 `{'type': ..., 'item': ...}`，`item` 有时是序号，有时是招式的字典，中间还会被改写。
- `Observation` 只有两类信息：自己的全部信息，加上真实对局里对方看得见的部分（用过的招式、发动过的特性、公开的道具、HP 百分比、异常状态、能力等级、公开的回合内状态）。有一条测试专门检查里面没有隐藏字段。现在 `get_state` 把对方的整个 `vstatus` 和 `status_turn` 都给了出去（第 71 条）。
- `LegalActions` 就是现在散在三处的 `move_mask`、`z_mask`、`can_switch`，由 `legal()` 一处算出来。界面、AI、训练环境、服务器校验用的都是它。
- **人类**：`HumanAgent.decide()` 阻塞在一个 `threading.Event` 上，界面调用 `submit()` 把它叫醒。`cancel()` 也会叫醒它。
- **随机、旧启发式**：各一个文件。旧启发式需要的伤害和命中改调引擎的查询函数，不再各带一份 330 行的公式。
- **Smart、Genius**：算法不动。它们现在靠 `lib/smart_ai/sim.py` 克隆对局、靠 `model.py` 把观察值重新拼成引擎对象，这两部分换成 `ctx.fork()`：拿到的是真正的副本，往里面填上自己对对方配招、道具、速度的猜测，然后 `step()`。估值函数改调纯函数 `damage()`，不再有消耗道具的副作用（第 68 条）。
- **强化学习**：`BattleEnv` 的接口（`reset`、`step`、`action_mask`、`events`、`trace`、`replay`）保持不变，里面换成 `Battle`。现在那 566 行里，第四份回合流程、`EventLog`、替换全局随机数的 `engine_scope`、重算掩码都不需要了。

### 4.8 界面、联机、回放

**界面。** `Client_UI` 一个类 1,254 行，拆成四个视图、一个展示器，加上样式和对话框：

| 新的文件 | 职责 | 从哪里来 |
|---|---|---|
| `ui/field_view.py` | 场上的两只、HP 条、动画 | `update` 里和场上有关的部分 |
| `ui/team_panel.py` | 己方六只的状态、对方的六只 | `update` 里和队伍有关的部分 |
| `ui/action_panel.py` | 四个招式按钮、Mega / Z、六个换人按钮，按 `legal` 启用 | `set_zable_move`、`gen_action_type` |
| `ui/log_view.py` | 战斗日志 | `add_log`、`_append_battle_log_line` |
| `ui/presenter.py` | 把事件和观察值翻译成上面四个视图的调用 | `update`、`update_messages`、`send_log` |
| `ui/styles.py` | 样式表、颜色 | 文件开头的二十来个样式函数和 `_main_window_stylesheet` |
| `ui/dialogs/` | 选队、登录 | `team_selection.py`、`login_diag.py`，基本原样 |

界面不再靠日志文本驱动，也不需要每条日志拿一次完整状态。

**联机。** 协议换成 JSON 行：

```
服务器 → 客户端   {"type": "request", "kind": "turn", "legal": {...}, "view": {...}}
服务器 → 客户端   {"type": "events",  "items": [...]}
服务器 → 客户端   {"type": "end",     "winner": 0, "reason": "decided"}
客户端 → 服务器   {"type": "answer",  "action": {"move": 2, "z": false, "mega": false}}
```

服务器为每一局开一个会话，对每个答案用 `legal()` 校验，不信任客户端。客户端只是"界面加协议"，本地不需要引擎。没有 `eval`，没有 `str(dict)` 加 `^` 分隔（第 72 条）。口令不再打印，打包时关掉控制台。

**回放。** 回放文件是一份带版本号的记录，不是状态的快照：

```json
{"version": 1, "rules": "gen7", "engine": "<提交号>", "seed": 42,
 "teams": ["<队伍文本>", "<队伍文本>"], "steps": [{"kind": "turn", "actions": {"0": {"move": 1}, "1": {"switch": 3}}}, ...]}
```

加载时新建一个 `Battle`，把记录里的动作逐步喂进去，事件照常发给界面。因为同种子同动作必然得到同一场对局，文件只有几 KB。引擎版本不一致时提示"结果可能不同"（第 74 条）。训练环境的 `replay(trace, teams, seed)` 是同一件事，合并成一个。

## 5. 和现状对比

### 5.1 痛点怎么消失

结构只消除成因。每一条待修问题仍然要有人把规则写对、配上一条测试，只是改动的地方从"400 行函数里的某个分支"变成"一个十几行的函数"。

| 痛点（第 2 节） | 新架构里 | 成因被消除的待修问题 |
|---|---|---|
| A 规则在大函数里 | 数据驱动、登记表、钩子、三项自检 | 33、36、41、43、44、46、51–65 |
| 数值散在各处 | 伤害函数分步骤实现，常数集中在 `rules/gen7.py` | 45–50 |
| B 没走过的分支崩溃 | 每个处理函数一条测试；名字拼错导入时就报错；启动时校验数据 | 1–4、19–27 |
| C 时间各管各的 | 统一的时长，一处计时 | 8、28–31、35、42 |
| D 状态散在对象上 | 纯数据状态，自带 `clone()`，"被忽略"是查询开关 | 67 |
| E 日志的副作用 | 事件是唯一出口 | — |
| F 四份流程 | 一份 | — |
| G 全局随机数 | `Battle(seed)` | 75 |
| H 线程轮询 | 单线程，停在决策点 | 73 |
| I 各算各的 | 一个 `observe()`，一个 `legal()` | 66、67、71 |
| J 重复的公式 | 一个纯函数 `damage()` | 68 |

### 5.2 四个特性各自体现在哪里

| 要求 | 体现在 |
|---|---|
| 简洁 | 使用方只需要认识 `Battle` 的七个方法和 `Event`。引擎内部五个概念：状态、流程、规则、查询、事件 |
| 清晰 | 想知道"这一步为什么这么结算"，按固定顺序找：`state.py` 里有什么 → `turn.py` 走到哪 → 哪个钩子或处理函数改了它。数值去 `rules/gen7.py`，文本去模板表 |
| 解耦 | 引擎不 import 任何上层；AI 拿不到正在进行的对局；界面和网络只认识事件和观察值；规则和流程分开 |
| 可扩展 | 见下面六种情况 |

### 5.3 加东西的时候要写什么

| 想加 | 要写的 | 不用改的 |
|---|---|---|
| 一个机制普通的招式 | 数据里一行 | 任何引擎代码 |
| 一个机制特殊的招式 | 一个 `@move("…")` 函数加一条测试 | `effect_move`（它不存在了） |
| 一个特性或道具 | 一到三个钩子函数 | 伤害函数、能力值函数、上场流程 |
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
| `Pokemon.__init__`（读图鉴、算能力值、PP × 1.6、Z 掩码） | `data/teams.py` 的 `build_mon()` | 重写 |
| `Pokemon` 里 60 个键的 `vstatus` | `MonState.volatiles`，只存激活的 | 重写 |
| `ability` / `current_ability` / `base_ability`，`item` / `base_item` / `used_item` | `MonState.ability`、`MonState.item` 各一个 | 重写 |
| `Pokemon.add_status`（61 行） | 原语 `set_status()` 加"附加异常前"的钩子 | 拆分 |
| `Pokemon.add_vstate`（108 行） | 原语 `add_volatile()` 加 `engine/effects/volatiles.py` | 拆分 |
| `Pokemon.boost`（77 行，特性判断在里面） | 原语 `change_stage()` 加"被降能力前""能力变化后"两个钩子 | 拆分 |
| `Pokemon.damage`（126 行，幻术、披带在里面） | 原语 `deal_damage()` 加"受伤""将要倒下"钩子 | 拆分 |
| `Pokemon.heal` | 原语 `heal()` | 保留 |
| `Pokemon.calc_stat`（119 行） | 纯函数 `effective_stat()` 加"能力值"钩子 | 重写 |
| `Pokemon.end_turn`（165 行：异常、天气、树果、特性） | 回合末阶段，按"回合末"钩子的固定顺序逐个调用 | 拆分 |
| `Pokemon.finish_turn`（招式掩码、能否换人、Shadow Tag） | `engine/legality.py` 和纯函数 `can_act()`、`is_trapped()` | 重写 |
| `Pokemon.switch`（79 行：踩钉子、入场特性、道具）、`Pokemon.reset` | 回合流程的换人阶段："下场"钩子 → 清理 → "上场"钩子 | 重写 |
| `switch_on` / `activate` / `turn` / `to_switch` / `retalitate` 这些标志 | `MonState.counters` 里含义明确的计数 | 重写 |
| `set_ability` / `transpose` / `mega_evolve` / `bond_evolve` / `stance_change` | `engine/forms.py` 的几个原语，加对应的处理函数 | 拆分 |
| `use_item` / `lose_item` / `can_lose_item` | 原语 `consume_item()`、`remove_item()` | 保留 |
| `faint` / `to_faint` / `cure_status` / `cure_vstatus` / `loss_pp` / `set_lock` / `add_future` / `add_cond` / `uproar_on_field` | `engine/context.py` 里各一个小原语；`to_faint` 里的披带判断移到道具钩子 | 拆分 |
| `change_type` / `get_random_move` / `can_force_switch` | 原语 `set_types()`；睡梦的处理函数；纯函数 `can_be_forced_out()` | 保留 |
| `Utils.check_prior` | 纯函数 `action_order()` | 重写 |
| `Utils.match_up` / `switch` / `check_switch` / `switch_on`（109 行） | `engine/turn.py` 的换人阶段加上场流程 | 重写 |
| `Utils.step_turn` / `finish_turn` | `engine/turn.py` | 重写 |
| `Utils.step_turn_pkm`（注释写着 old method for test） | — | 删除 |
| `Utils.use_move` / `resolve_move`（329 行） | `engine/turn.py` 的出招阶段：`can_act` → 选定招式 → 能否打到 → 命中 → 结算 | 拆分 |
| `Utils.check_useful`（191 行） | 三个纯函数：`is_protected()`、`is_reachable()`、`accuracy()` | 拆分 |
| `Utils.effect_move`（433 行，按招式名分支） | 数据里的字段加约四十种通用效果，加 `engine/effects/moves.py` | 重写 |
| `Utils.calc_dmg`（417 行） | 纯函数 `damage()` 分步骤实现，加"威力""伤害"钩子；宝石和树果的消耗移到事件钩子上 | 重写 |

### 6.2 对局编排和日志

| 现在 | 去处 | 方式 |
|---|---|---|
| `Game.__init__`（按全局 `AI_LEVEL` 造 AI） | 入口显式传入 `agents` 和随机数 | 重写 |
| `genius_style` / `build_ai` / `AI_LEVEL` / `BETA` | `agents/registry.py` | 保留 |
| `Game.mainloop`（89 行，线程加轮询） | `engine/turn.py` 加 `session.Session` | 重写 |
| `Game.send` / `append_move` / `reset_round` / `moves` / `round_players` / `move_exist_pid` / `send_action`（按到达顺序收动作，顺手把 Z 招式转换好） | —；动作直接作为 `step()` 的参数，Z 招式的转换在 `engine/actions.py` | 删除 |
| `Game.call_switch`（线程里死等） | 回合内的强制换人决策点，加会话层可取消的等待 | 重写 |
| `Game.get_state`（124 行） | `engine/observe.py` 加 `engine/legality.py` | 重写 |
| `Game.send_log` / `update` / `force_wait` | `Session.subscribe()`：事件和观察值分发给订阅者 | 重写 |
| `Game.surrender` / `request_surrender` / `_drain_surrender_request` / `_finalize_aborted_round` / `force_end` / `shutdown_and_join` | `Session` 的生命周期：认输、取消、收尾，在决策点检查 | 重写 |
| `game_nums`（连打 N 局） | `session.Match` | 保留 |
| `add_player` / `remove_player` / `set_ui` / `set_server` / `set_client` / `get_ui_player` / `get_player` / `get_status` | `Session` 的构造参数 | 删除 |
| `main/game.py` 的 `run()` | `app/` 下的入口 | 保留 |
| `BattleLog.add`（翻译、两次 `print`、推界面、睡 0.2 秒） | `engine/context.py` 的 `emit()`：只往事件列表里追加 | 重写 |
| `BattleLog.translate`（604 行） | `ui/text/en.py` 的模板表 | 重写 |
| `BattleLog.step` / `reset` / `step_print`、写日志文件 | `session/recorder.py` | 保留 |
| `BattleLog.latency`、`print_log` | 界面的播放速度和日志开关 | 保留 |
| `logType`（`lib/const.py`） | `engine/events.py` 的事件类 | 删除 |

### 6.3 玩家、AI、工具、测试

| 现在 | 去处 | 方式 |
|---|---|---|
| `Player`（线程、信号、校验、取状态、组队，全在一个基类里） | 拆成三处：`engine/legality.py`（校验）、`agents/base.py`（`Agent`）、`session`（驱动） | 拆分 |
| `Player.mainloop` / `start` / `signal`（每个玩家一个线程） | —；只有一个对局线程，决策通过 `Agent.decide()` 请求 | 删除 |
| `Player.check_valid_action` / `check_valid_switch`（顺手把序号换成招式字典、换成挣扎） | `engine/actions.py` 的 `parse_action()` 和 `legal()` | 重写 |
| `Player.gen_valid_action` / `gen_valid_switch`（不合法就 `force_end`） | `Session`：非法动作 → 对局结束并记录座位 | 保留 |
| `Player.get_state` / `get_masks` | `Battle.observe()` / `Battle.legal()` | 删除 |
| `Player.load_team` / `set_team` / `wait_team_config_if_needed` | `data/teams.py` 加 `TeamSource`（预置、文本、随机） | 保留 |
| `Player` 的 `get_last_alive` / `get_pivot` / `lose` / `get_opponent_pivot` / `faint` / `use_mega` / `use_z` / `cure_all` / `switch` | `SideState` 上的字段和 `engine/context.py` 的原语 | 删除 |
| `RandomPlayer` | `agents/random.py` | 重写（十几行） |
| `AlphaPlayer` / `BetaPlayer`，`lib/tool.py`、`lib/tool2.py`（各带一份 330 行的伤害公式） | `agents/legacy/`：启发式规则保留，伤害和命中改调引擎的查询函数；或者评估之后退役 | 重写 |
| `SmartPlayer` / `GeniusPlayer`（把 `ai.decide_action(player, obs)` 接到线程协议上） | `agents/smart/`、`agents/genius/` 里实现 `Agent.decide()` | 重写（很薄） |
| `lib/smart_ai/brain.py`、`evaluate.py`、`knowledge.py` | `agents/smart/`，算法不动；`Evaluator.damage` 改调 `damage()`；校准和记忆改读结构化事件 | 部分重写 |
| `lib/smart_ai/model.py` 的 `FoeMon`（把观察值重新拼成引擎里的 `Pokemon`） | `agents/smart/belief.py`：对自己的副本直接改隐藏字段 | 重写 |
| `lib/smart_ai/sim.py`：`Sandbox`、`SimPlayer`、`SimGame`、`light_copy`、`spawn`、`clone_team`、`clone_player`、`link_traps`、`clone_env`、`play_turn`、全局锁 `SIM_LOCK` | —；换成 `Battle.clone()` 和 `step()`。`SeqRandom` 留给测试用 | 删除 |
| `lib/genius_ai/brain.py`、`belief.py`、`temperament.py` | `agents/genius/`，逻辑不动，接入方式和 Smart 相同 | 部分重写 |
| `lib/rl/env.py`：`BattleEnv`（566 行，含第四份回合流程、`EventLog`、`engine_scope`、重算的掩码） | `agents/rl/env.py`：`Battle` 之上的薄封装，接口不变 | 重写（变薄） |
| `lib/rl/encode.py` | 读 `Observation`（或它导出的字典），不读 `get_state` | 小改 |
| `tools/ai_arena.py` 的 `SyncGame` | —；竞技场直接用 `Session.run()` | 删除 |
| `tools/ai_arena.py` 的其余部分、`tools/ai_league.py` | `app/arena.py`、`app/league.py` | 保留 |
| `tests/test_engine_*.py`（靠替换模块里的 `random` 来固定随机数） | 场景保留；随机数通过 `Battle(rng=...)` 传入；每修一条问题加一条场景测试 | 保留 |
| `tests/test_smart_ai.py`、`test_genius_*.py`、`test_rl_env.py` | 断言保留，夹具改用 `Session` 和 `Battle` | 保留 |
| 新增的测试 | 三项自检；同种子同动作得到同一串事件；观察值里没有隐藏信息；`legal()` 给出的动作引擎都接受；每个处理函数被执行到 | 新增 |

### 6.4 界面、联机、数据

| 现在 | 去处 | 方式 |
|---|---|---|
| `main/client.py`：`Client`（套接字、登录、重赛、本地模式下直接连 `Game`）、`run_client_*` | `app/desktop.py` 的四个入口，加 `net/client.py`（只管协议） | 拆分 |
| `main/client_ui.py`：`Client_UI`（1,254 行）、文件开头的样式函数 | 第 4.8 节的七个文件 | 拆分 |
| `Client_UI.update_messages`（`split('^')` 加 `eval`）、靠日志文本驱动界面 | 订阅结构化事件，协议换成 JSON | 重写 |
| 回放：`_replay_snapshots` 加 pickle | `session/replay.py`：带版本号的动作记录 | 重写 |
| `main/server.py`：`Server`（连接、登录、匹配、多对局、Redis、`eval(data)`）、`ServerWindow` | `net/server.py`、`net/protocol.py`、`ui/server_window.py`；对局逻辑全部走 `Session` | 拆分 |
| `main/ui_player.py`：`UI_Player` / `myPlayer`（`set_action` 加 100 毫秒轮询） | `agents/human.py` | 重写 |
| `main/team_selection.py`、`main/login_diag.py` | `ui/dialogs/` | 保留 |
| `run.py` | `app/__main__.py` | 保留 |
| `PokeBattle.spec`（`console=True`） | 打包配置：关掉控制台，日志走 `logging` | 小改 |
| `lib/const.py`：`ActionType` / `SwitchType` / `Status` / `Stat` | `engine/ids.py` 的枚举 | 合并 |
| `lib/const.py`：`Signal`、`Weather`、`State` | —（新架构里没有对应的东西） | 删除 |
| `lib/const.py`：`protect_moves`、`vstatus_turn`、`z_crystals`、`mega_stones`、`memories`、`plates`、`Z_MOVES`、树果表、属性相克表（`Attr`） | `data/derived.py`，从数据表生成。手抄的 `'Coba Berry': 'Fighting'`（第 65 条）不会再有 | 生成 |
| `lib/const.py`：`Color`、`WeatherNames`、`names` | `ui/` 下的显示用表 | 保留 |
| `lib/functions.py`：`gen_stats` | `data/stats.py`，公式不变 | 保留 |
| `lib/functions.py`：`gen_z_move` | `data/z_moves.py` | 保留 |
| `lib/functions.py`：`get_ct`、`calc_stat_lv`、`get_attr_fac`、`calc_type_buff`、`imm_poison`、`imm_ground` | `engine/queries.py`，数值来自 `data/rules/gen7.py` | 重写 |
| `lib/functions.py`：`move_to_key`、`pkm_to_key`、`None2Zero`、`gen_def_type`、`gen_atk_type` | `data/keys.py` | 保留 |
| `lib/read_team.py` | `data/teams.py`，解析逻辑不变 | 保留 |
| `lib/model.py`（14 行，没有地方用） | — | 删除 |
| `data/moves.py`、`data/pokedex.py`、`data/moveset.py` | 原地不动，加一个 `data/dex.py` 做读取和校验 | 保留 |
| —（现在没有） | `data/abilities.py`、`data/items.py`：至少要有名字和世代的表，供自检用 | 新增 |

### 6.5 功能和接口

| 现在的用法 | 新架构里 |
|---|---|
| `Game(mode='1p' / '2p' / 'test' / 'online')` 加全局的 `AI_LEVEL` | `Session(Battle(...), agents=[...])`，AI 由入口显式给出 |
| `player.signal(Signal.Move / Switch / ...)`，线程里轮询 | `Agent.decide(ctx)`，会话在决策点调用 |
| `Player.gen_valid_action()` 返回 `{'type': ..., 'item': ...}` | `Action.move(i, mega=..., z=...)`、`Action.switch(slot)` |
| `Game.get_state(pid)` | `Battle.observe(seat)`，加 `Battle.legal(seat)` |
| `Pokemon.move_mask` / `z_mask` / `can_switch` | `LegalActions` |
| `log.add(actor, event, target, val, type)` | `emit(Event)`；`step()` 返回事件列表 |
| `BattleLog.translate` 产出的文本 | `render(event)` |
| `Utils.calc_dmg`（会消耗道具） | 纯函数 `damage()` |
| `Game.call_switch(player)`（引擎回调游戏对象） | `step(actions, on_forced=...)` |
| `tools.ai_arena.SyncGame`、`lib.smart_ai.sim.play_turn` | `Session.run()`、`Battle.clone().step()` |
| `lib.rl.BattleEnv` 的 `reset` / `step` / `action_mask` / `events` / `trace` / `replay` | 原样保留 |
| `AI.last_report`（AI 的决策报告） | `Agent.last_report`，不变 |
| 联机：`str(dict)`、`^` 分隔、`eval` | JSON 行协议：请求、答案、事件、结束 |
| 回放：pickle 状态快照 | 队伍、种子、动作记录，带版本号 |
| `read_team` / `read_team_by_id` / `parse_team_sheet` | 不变 |
| 认输、重赛、断线重连 | `Session.surrender()`；重赛是新建一局；重连是重新订阅同一个会话的事件 |

## 7. 迁移路线

原则：每个阶段结束时测试全绿，被替代的旧代码删掉，不留两套。阶段 1、2 不改规则，修好的和没修的都原样保留。

| 阶段 | 做什么 | 结束时的验收 |
|---|---|---|
| 0 护栏 | 记下基线数字；给已经修掉的问题补上场景测试 | 有一组"给定队伍、种子、动作 → 期望的事件序列"的测试 |
| 1 统一驱动 | 把 `lib/rl/env.py` 的 `BattleEnv` 升级成唯一的同步入口，补上 `clone()`；竞技场、AI 的模拟、界面、服务器都改用它 | 仓库里只剩一份回合流程；引擎和对局逻辑里没有 `time.sleep`；`SyncGame` 和 `sim.play_turn` 删除；全部测试通过 |
| 2 引擎内部整理 | 从 `Utils` 里抽出纯函数的查询（伤害、能力值、命中、顺序）；把回合流程整理成生成器；引擎里去掉 `print` 和模块级的 `random`；把 `translate` 的副作用拿掉，日志变成事件 | 场景测试的输出和阶段 1 完全相同；引擎模块里 `print` 和全局 `random` 的处数为 0；AI 的估值改调纯函数 |
| 3 数据驱动的规则层 | 枚举和登记表；通用效果和钩子；按"场地状态 → 异常和回合内状态 → 特性 → 道具 → 变化招式 → 攻击招式"的顺序迁移，统一计时 | 三项自检通过；每迁移一类，这一类的待修问题关掉一批；有一份程序生成的覆盖报告 |
| 4 观察值 | 明确的信息模型，`Observation`；AI、训练环境的编码改读它 | "观察值里没有隐藏信息"的测试通过；AI 测试全绿 |
| 5 外围 | JSON 协议、带版本号的回放、界面拆分、打包配置 | 代码里没有 `eval` 和 `pickle.load`；`Client_UI` 拆完 |

几点说明：

- **阶段 1 的起点已经在仓库里。** `lib/rl/env.py` 的 `BattleEnv`（写作时另一个会话正在写）已经是不用线程、按步推进的驱动方式，`tools/ai_arena.py` 的 `SyncGame` 是同一件事的同步循环版。把这两份合成一个入口，再把 `lib/smart_ai/sim.py` 的克隆代码并进去当作 `clone()`，阶段 1 的核心就完成了。界面和服务器最后切换。
- **哪些问题现在就在旧引擎里修。** 崩溃类（第 1–4、19–27 条）和名字拼错的（第 41 条的 Baton Pass、第 53、60、65 条）都是一两行的改动，不必等。修的时候顺手各加一条场景测试，阶段 2、3 直接复用。
- **哪些问题留到阶段 3。** 成批的规则：第 42–44、51–64 条。它们在旧结构里每一条都要往 400 行的函数里加分支，在新结构里每一条是一个十几行的处理函数加一条测试。
- **AI 要跟着规则校准。** Smart AI 是按引擎的实际行为建模的，文档里举了对方换人那一回合守住会失败、蓄力招式的行为这两个例子。引擎行为一变，`lib/smart_ai` 里对应的假设要同步改，`test_smart_ai.py` 和 `test_genius_*.py` 是护栏。
- **性能是验收项，不是事后优化。** 阶段 0 记下三个数字：无界面无文本时每秒能走多少回合（另一个会话测得单核约 3,300）、克隆一份对局要多久、Smart AI 每步决策多久（README 里是 0.1–0.3 秒）。阶段 1、2 结束时都不许变慢。

## 8. 取舍和风险

| 风险 | 说明 | 对策 |
|---|---|---|
| 工作量 | 引擎核心约 3,200 行要重写或拆分；招式和特性的处理函数要一个一个写 | 先覆盖预置队伍实际用到的（`docs/plans/DNN_AI_PLAN.md` 统计过：约 150 个招式、50 个特性），其余由覆盖报告列出来 |
| 性能 | Smart 和 Genius 每步要做几十到上百次"克隆、走一个回合"，现在靠手工的浅拷贝 | 阶段 0 定基线，每个阶段比一次；副本上可以关掉事件记录 |
| 行为漂移 | 结构改动意外改变了规则 | 阶段 1、2 有"输出完全相同"的硬验收；阶段 3 起每条规则的变化都对应一条待修问题和一条测试 |
| 调试变间接 | 规则从一个大函数变成很多小函数和钩子，第一次看会不知道去哪找 | 覆盖报告列出每条规则的处理函数和测试；引擎带一个"跟踪模式"，打印每次钩子调用 |
| 并行开发 | 另一个会话在修旧引擎、写训练环境 | 阶段 2 之前引擎文件只做小修；阶段 1 先和 `lib/rl` 的作者对齐接口 |
| 过度设计 | 钩子点开得太多没人用 | 先只开第 4.4 节表里那十三个；规则迁完之后没人用的删掉 |
| Python 3.7 | 没有海象运算符、`dataclass` 不支持 `slots` | 用普通类和 `Enum` 就够，不需要新语法 |

刻意不做的事：

- 不做成多世代、多对战的通用引擎。数值放在 `rules/gen7.py`、状态用 `(哪一侧, 第几个位置)` 指代，是为了不堵死这条路，不是为了现在就走。
- 不引入现成的框架（Gym、PettingZoo 之类）。`BattleEnv` 现有的接口已经够用，外面要包装的话是十几行的事。
- 不追求和 Pokémon Showdown 的代码结构一致。借的是它的思路：数据驱动、钩子、事件；代码按 Python 的习惯写，量力而行。

## 9. 考虑过的其他做法

| 做法 | 为什么不选 |
|---|---|
| 只修问题，不动结构 | 75 条问题里绝大多数的成因相同。在旧结构里修，每一条都要在 300–400 行的函数里改，新增的规则还会带来同类问题。成本随规则数量线性增长 |
| 新写一个干净的引擎包，旧的留着对照 | 听起来干净，但 AI、训练环境、160 多条测试都依赖旧引擎内部的对象（`Pokemon` 的属性名、`Utils.calc_dmg`、`get_state` 的字典形状）。新旧并存期间每个使用方都要适配两次 |
| 换成现成的模拟器（Pokémon Showdown 的引擎，或把它的 JS 模拟器放在子进程里） | 规则最全，和线上一致。但 `py37` 环境里装不上它的绑定；放在子进程里，训练时的吞吐受进程间通信限制；中文界面和文案要另做；也没法按需要改规则。它的数据格式和规则的写法值得照搬，本仓库的数据表本来就来自它 |
| **推荐：先统一对外接口，再在接口里面一块块换** | 使用方只适配一次；引擎内部每个阶段都有"输出不变"的硬验收；旧的接入代码在阶段 1 就删掉大半，风险最早暴露 |

## 附：术语对照

| 文中的词 | 现在对应的东西 |
|---|---|
| 引擎 `engine/` | `main/env.py`、`main/pokemon.py`、`main/utils.py` 里和规则有关的部分，加 `lib/functions.py`、`lib/const.py` |
| 会话 `Session` | `Game` 里管线程和流程的部分，加 `SyncGame`、`BattleEnv._loop`、`sim.play_turn` |
| 决策方 `Agent` | `Player` 的各个子类，加 `ai.decide_action()` |
| 观察值 `Observation` | `Game.get_state()` 的返回值 |
| 合法动作 `LegalActions` | `move_mask`、`z_mask`、`can_switch`、`get_masks()` |
| 事件 `Event` | `log.add(actor, event, target, val, type)` 的一条记录 |
| 决策点 `Request` | `Signal.Move`、`Signal.Switch`、`Switch_in_turn`，加 `Game.call_switch` |
| 钩子 | 散在 `calc_stat`、`calc_dmg`、`add_status`、`boost`、`switch_on` 里的 `if ability == '…'` |
| 副本 `clone()` | `lib/smart_ai/sim.py` 的 `clone_env`、`clone_player`、`light_copy`、`spawn` |
