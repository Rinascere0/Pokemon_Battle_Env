# `ai/`：电脑对手

靠计算出招的电脑对手都在这里：代码、工具、录下的对局、训练出来的网络。每个对手怎么工作、怎么选、怎么测，见 [`docs/ai/`](../docs/ai/README.md)。

## 里面有什么

| 位置 | 内容 | 文档 |
|---|---|---|
| `smart_ai/` | 策略 AI，`SmartPlayer` 的脑子：把每个候选回合在副本上真打一遍再比较。`brain.py` 决策、`sim.py` 副本回放、`evaluate.py` 局面估值、`model.py` 从观测建立模型、`knowledge.py` 先验 | [`SMART_AI.md`](../docs/ai/SMART_AI.md) |
| `genius_ai/` | 先读 AI，`GeniusPlayer` 的脑子：在策略 AI 之上预测对方、按性格取舍。`belief.py` 预测、`temperament.py` 性格、`brain.py` 决策 | [`GENIUS_AI.md`](../docs/ai/GENIUS_AI.md) |
| `neural/` | 神经网络对战 AI：`env.py` 训练环境、`encode.py` 观测编码、`record.py` 把一局记成数据、`decisions.py` 训练数组、`model.py` 网络、`structured.py` 结构化策略（按动作内容评分的那个；带四个消融开关，评分器上可以挂专家和路由、可以加宽，`train.py --warm-start` 从一个检查点续训）、`permutation.py` 重命名（排列一致性的诊断和验收）、`diagnose.py` 诊断的命令行（错在哪里、换编号、计时、语料的身份、标签稳不稳）、`player.py` 玩家 `NetPlayer`、`shadow.py` 影子座位 `ShadowedPlayer`（网络在打，策略 AI 在旁边答，用来采学生自己走出来的局面上的教师标签）、`rollout.py` + `ppo.py` + `selfplay.py` 自博弈强化学习 | [`DNN_AI.md`](../docs/ai/DNN_AI.md) |
| `arena.py` | 命令行：两个玩家无界面对战，出胜率 | [`docs/ai/README.md`](../docs/ai/README.md) 第 3 节 |
| `league.py` | 命令行：先读 AI 的几种性格和其他玩家的循环赛，出一张表 | [`GENIUS_AI.md`](../docs/ai/GENIUS_AI.md) |
| `games/` | 录下的对局和赛果，每局一行 JSON。值得留的可以提交进 git | |
| `models/` | 训练出来的网络（`.pt`）。不进 git，见 `.gitignore` | |

`SmartPlayer`、`GeniusPlayer` 这两个 `Player` 类本身在 `main/player.py`，和 `RandomPlayer`、`AlphaPlayer`、`BetaPlayer` 放在一起，由 `main/game.py` 的 `build_ai()` 选用；旧的 `AlphaPlayer`、`BetaPlayer` 怎么选在 `lib/tool.py`、`lib/tool2.py`，一招会做什么、够不够得着和对方的能力值问 `engine/queries.py`（经 `lib/views.py` 从观察拼出的视图，一次决策里问过的留着用）。测试都在仓库的 `tests/` 里：`tests/test_smart_ai.py`、`tests/test_genius_ai.py`、`tests/test_genius_styles.py`、`tests/test_rl_*.py`、`tests/test_old_ai.py`、`tests/test_old_ai_queries.py`、`tests/test_views.py`。

## 怎么用

都从仓库根目录运行，使用 Python 3.12.x（与根目录 README 和代理验收要求一致）；先核实版本和依赖：

```bash
python ai/arena.py --a SmartPlayer --b AlphaPlayer --games 100
python ai/league.py --save ai/games/league.jsonl
python ai/neural/collect.py --seats GeniusPlayer,GeniusPlayer --games 1000 --workers 8 --save ai/games/genius.jsonl
python ai/neural/train.py --data ai/games/genius.jsonl --epochs 30 --out ai/models/genius.pt
POKE_RL_MODEL=ai/models/genius.pt python ai/arena.py --a ai.neural.player:NetPlayer --b RandomPlayer --games 100
```

## 数据不要放进系统的临时目录

`D:\Temp` 是这台机器的临时目录。2026-11-29 18:59，它下面除了正被程序占用的文件全被删了，原因没有查清，当时放在那里的教师数据、模型和日志都没能找回。要留的东西放在 `games/` 和 `models/` 里。
