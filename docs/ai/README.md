# AI 文档

这里是仓库里电脑对手（AI）的文档。

| 文档 | 内容 |
|---|---|
| 本文 | 有哪些 AI、怎么选、怎么测试和跑基准、怎么写自己的 AI |
| [SMART_AI.md](SMART_AI.md) | 策略 AI `SmartPlayer`：在副本上回放候选回合，选期望最高的一步 |
| [GENIUS_AI.md](GENIUS_AI.md) | 先读 AI `GeniusPlayer`：预测对方的下一步，在朴素和先读之间按期望取舍；五种性格和联赛 |
| [DNN_AI.md](DNN_AI.md) | 神经网络对战 AI（`ai/neural/`）：训练环境、观测编码、采集与训练工具，怎么用，试点结果；还在早期，没有能打的模型 |

三套 AI 的代码都在仓库的 `ai/` 目录里，目录里什么放在哪见 [`ai/README.md`](../../ai/README.md)。

引擎本身修过和还没修的问题不在这里，见上一级目录的 [`CHANGELOG.md`](../CHANGELOG.md) 和 [`PENDING_ISSUES.md`](../PENDING_ISSUES.md)；全部文档的目录在 [`docs/README.md`](../README.md)。另有一份 AI 相关的方案文档在 [`plans/DNN_AI_PLAN.md`](../plans/DNN_AI_PLAN.md)，是用深度强化学习训练对战 AI 的可行性分析和建模 / 训练方案。

## 1. 有哪些 AI

| `AI_LEVEL` | 类 | 怎么打 | 详见 |
|---|---|---|---|
| `genius`（默认） | `GeniusPlayer` | 先读 AI，每个电脑玩家随机用联赛里的一个性格 | [GENIUS_AI.md](GENIUS_AI.md) 第 6 节 |
| `genius-<性格>` | `GeniusPlayer(style=...)` | 先读 AI，指定性格：`balanced` 均衡、`gambler` 赌徒、`steady` 稳健、`fox` 老狐狸、`chameleon` 变色龙 | 同上 |
| `smart` | `SmartPlayer` | 策略 AI：不预测对方，按固定的概率假设对方的回应 | [SMART_AI.md](SMART_AI.md) |
| `alpha` | `AlphaPlayer` | 原来的默认：固定权重的随机混合 | — |
| `beta` | `BetaPlayer` | `alpha` 的旧版本 | — |
| `random` | `RandomPlayer` | 合法动作里均匀随机 | — |

三者的关系：`AlphaPlayer` 凭印象给招式打分；`SmartPlayer` 让引擎把每个候选回合真打一遍再比较；`GeniusPlayer` 在 `SmartPlayer` 之上加了对对手的建模：一个回合里双方同时出手，最好的一步取决于对方会做什么。

实测：`SmartPlayer` 对 `AlphaPlayer` 胜 94.8%；均衡性格的 `GeniusPlayer` 对 `SmartPlayer` 大致五五开（48.5%），对 `AlphaPlayer` 胜 95.7%。这两个数是 2026-12-04 之前量的。从那天起 `AlphaPlayer`、`BetaPlayer` 的一招会做什么、够不够得着和对方的能力值问引擎的查询（`engine/queries.py`），不再用自己留的一份伤害公式：评分有一成到两成和原来不同（Alpha 约 11.5%，Beta 约 23%；原来有几处一直算错，比如电招和火招的伤害一直被减半），AI 实际被问到的局面上约一成的决策换了另一招，对新旧的对手各打几百局，胜率在误差之内没有量到变化。差异逐类列在 [`ARCHITECTURE_PROPOSAL.md`](../plans/ARCHITECTURE_PROPOSAL.md) 7.3 节"旧 AI 的评分改问引擎的查询的记录"里。

## 2. 怎么选

游戏入口是 `session/game.py` 的一行：

```python
AI_LEVEL = 'genius'           # 默认：每个电脑玩家随机用联赛里的一个性格
AI_LEVEL = 'genius-gambler'   # 指定性格：genius-balanced / genius-gambler / genius-steady / genius-fox / genius-chameleon
AI_LEVEL = 'smart'            # 不读的策略 AI
```

- 游戏里（`1p` 模式）不用改这一行：开局的设置对话框能在 `genius`、`smart`、`alpha`、`random` 里选，每一局都可以换，`AI_LEVEL` 仍是默认值。`test` 模式和无界面的工具只用 `AI_LEVEL`。
- `'genius'` 每新建一个电脑玩家抽一次，所以 `test` 模式下两个电脑玩家可能性格不同。抽到哪个会在终端里打印（`player 0 plays genius/gambler`）。
- 指定性格时大小写和分隔符不限（`Genius-Fox`、`genius_steady` 都可以），直接写性格名（`'gambler'`）也行。写错了抛 `ValueError`。
- 在代码里：`GeniusPlayer()` 是均衡性格、不随机；`GeniusPlayer(style='gambler')` 换一个性格；`GeniusPlayer(style='steady', read_hurdle=0.03)` 在一个性格的基础上改一项；`SmartPlayer(ai=SmartAI(samples=12, seed=1))` 用自己的采样数。

思考时间：`SmartPlayer` 每回合约 0.1–0.3 秒；`GeniusPlayer` 约 0.2–0.7 秒，`GeniusPlayer(deep=False)` 关掉第二层回看，快 3 倍左右。

## 3. 测试和基准

测试，在仓库根目录运行：

```bash
python -m unittest tests.test_smart_ai -v        # 策略 AI
python -m unittest tests.test_genius_ai -v       # 先读 AI
python -m unittest tests.test_genius_styles -v   # 五种性格和联赛
```

三个文件共 105 个测试。

- `test_smart_ai.py`：通过引擎的真实对战循环打整局，交出的动作必须合法，决策期间真实战局不能被改动，两个 AI 同时思考不能互相干扰；还检查 AI 所依赖的引擎行为（比如对方换人的那一回合守住必失败）和默认 AI 的配置。
- `test_genius_ai.py`：同样的整局检查，加上在纸面上检查对对手的预测和学习（四类对手），以及"火系对草系"这个先读的例子。
- `test_genius_styles.py`：五种性格在同一局面里谁何时先读、谁学得多快，每个性格各打一整局，以及联赛工具。

基准（不开界面、不起会话；真实的 `Game` 每条事件都要拼战报，不适合跑几百局；2026-12-11 重构阶段 4j 之前它还每条停 0.2 秒，一局要一分钟上下）：

```bash
python ai/arena.py --a SmartPlayer --b AlphaPlayer --games 100
python ai/arena.py --a SmartPlayer --b AlphaPlayer --games 2 --workers 1 --log 2   # 打印对局，每个回合下面注着 AI 的评估
python ai/arena.py --a GeniusPlayer --b SmartPlayer --games 40                     # 先读 AI（均衡性格）对策略 AI
python ai/arena.py --game-seed 12345 --teams 3,17 --workers 1                      # 重放一局
python ai/league.py --save ai/games/league.jsonl                                   # 五个性格 + SmartPlayer 的循环赛
```

- 每一对队伍都交换场地各打一场（`--no-mirror` 关掉）。除了胜率，还报每局的"无效出招"（没打中或没效果的招式）：AI 看起来傻，多半是它。
- 每一局的两支队伍是同一个分级的预置（OU、Ubers、UU 之一），`--teams` 给了队伍就照给的打。`ai/neural/collect.py`、`ai/neural/compare_runs.py`、`ai/neural/selfplay.py` 的随机配对也是同一分级。队伍池里只有一个分级时，不为此多抽随机数，配出来的对局和以前逐局相同。
- 写法：类名（`SmartPlayer`、`AlphaPlayer`……），`GeniusPlayer@gambler`（指定性格），`GeniusPlayer@shallow`（关掉第二层回看，不带后缀的 `GeniusPlayer` 是均衡性格），或者 `模块:类名`。
- 基准不是逐局可复现的（引擎的全局随机数没有播种）。每 80 局的胜率标准误约 ±5.6 个百分点，小于 10 个百分点的差别说明不了什么。
- 联赛一届约半小时。`--save` 每局结束就落盘，中断后用同一条命令接着跑没打完的；`--table` 只根据已保存的结果出表。工作进程意外退出时，它手里那一局会重排。
- 机器忙的时候计时不可信，同一个测试在不同负载下快慢可以差好几倍。

## 4. 实现自己的 AI

1. 继承 `ai/players.py` 里的 `Player`，实现对战循环用到的接口（`gen_action`、`gen_switch`）。想把决策逻辑和玩家类分开，可以参考 `SmartPlayer`：它把决策交给 `self.ai`。
2. 在 `session/game.py` 里注册：加进 `build_ai()`，并在 `AI_LEVEL` 的注释里写上。只在实验里用的话，也可以直接把它放进 `Game` 的 `players`。任何 `Player` 子类都能在基准里用 `--a your_module:YourClass` 来跑。
3. 队伍放在 `team/` 下，在自己的玩家类里引用，或者直接用预置队伍。预置队伍按编号属于一个分级（`data/teams.py` 的 `PRESET_TIERS`）；自己加的文件，编号不在任何一段里就不属于任何分级，按编号能用，工具的随机配对不用它（会打印一行提示）。

想改现有 AI 的行为，不必新写一个类。常量都在各自文件的顶部：`ai/smart_ai/brain.py`、`ai/genius_ai/belief.py`、`ai/genius_ai/brain.py`；和性格有关的在 `ai/genius_ai/temperament.py`，也可以用关键字参数只替换其中一项。

## 5. 代码结构

| 位置 | 内容 |
|---|---|
| `ai/smart_ai/` | 策略 AI：`brain.py` 决策、`sim.py` 副本回放、`evaluate.py` 局面价值、`model.py` 从观测建立模型、`knowledge.py` 先验 |
| `ai/genius_ai/` | 先读 AI：`belief.py` 预测对方、`brain.py` 决策、`temperament.py` 性格 |
| `ai/players.py`、`session/game.py` | `SmartPlayer`、`GeniusPlayer`；`AI_LEVEL` 和 `build_ai()` |
| `ai/arena.py`、`ai/league.py` | 竞技场和联赛 |
| `ai/neural/` | 神经网络对战 AI：训练环境、观测编码、网络、`NetPlayer`、往前看一回合的搜索选手 `SearchPlayer`，采集和训练的两个命令行；录下的对局在 `ai/games/`，自己训练的模型和内置的模型库（子模块 `ai/models`，归档的网络按名字用，`ai/gallery.py`；对手的级别 `net`）都在 `ai/models/`。见 [DNN_AI.md](DNN_AI.md) |
| `tests/test_smart_ai.py`、`tests/test_genius_ai.py`、`tests/test_genius_styles.py`、`tests/test_rl_*.py` | 测试 |
| `data/moveset.py`、`team/ou.py` | AI 用来猜对方配招的使用率统计：这是数据，不是文档 |
