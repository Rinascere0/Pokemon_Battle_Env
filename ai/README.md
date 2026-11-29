# `ai/`：神经网络对战 AI

训练一个用神经网络出招的电脑对手，要用的东西都在这里：代码、录下的对局、训练出来的网络。为什么这样做、现在做到了哪一步，见 [`docs/ai/DNN_AI.md`](../docs/ai/DNN_AI.md)；方案在 [`docs/plans/DNN_AI_PLAN.md`](../docs/plans/DNN_AI_PLAN.md)。

策略 AI（`SmartPlayer`）和先读 AI（`GeniusPlayer`）不在这里：它们是手写的规则，在 `lib/smart_ai/`、`lib/genius_ai/`，由 `main/player.py` 调用。

## 里面有什么

| 位置 | 内容 |
|---|---|
| `env.py` | 训练环境 `BattleEnv`：不起线程的对局循环，同种子可重现 |
| `encode.py` | 观测编码：`Game.get_state` 变成网络能读的特征 |
| `record.py` | 把一局记成数据：动作序列、种子、队伍，以及策略 AI 对每个候选动作的评分 |
| `model.py` | 网络：策略、价值、每个动作的评分 q 三个头 |
| `player.py` | `NetPlayer`：一个普通的 `Player`，能进竞技场、联赛和游戏 |
| `decisions.py` | 重放录下的对局，生成训练用的数组 |
| `collect.py` | 命令行：多进程采集对局，写进 `games/` |
| `train.py` | 命令行：模仿学习训练，模型写进 `models/` |
| `games/` | 录下的对局，每局一行 JSON。值得留的数据集可以提交进 git |
| `models/` | 训练出来的网络（`.pt`）。不进 git，见 `.gitignore` |

测试在仓库的 `tests/` 里，和其他测试一起：`tests/test_rl_*.py`。

## 怎么用

都从仓库根目录运行，用 `py37` 的 Python：

```bash
python -m unittest tests.test_rl_env tests.test_rl_encode tests.test_rl_collect tests.test_rl_model   # 约 40 秒
python ai/collect.py --seats GeniusPlayer,GeniusPlayer --games 1000 --workers 8 --save ai/games/genius.jsonl
python ai/train.py --data ai/games/genius.jsonl --epochs 30 --out ai/models/genius.pt
POKE_RL_MODEL=ai/models/genius.pt python tools/ai_arena.py --a ai.player:NetPlayer --b RandomPlayer --games 100
```

## 数据不要放进系统的临时目录

`D:\Temp` 是这台机器的临时目录。2026-11-29 18:59，它下面除了正被程序占用的文件全被删了，原因没有查清，当时放在那里的教师数据、模型和日志都没能找回。要留的东西放在 `games/` 和 `models/` 里。
