# 等价比对工具：`tools/equivalence.py`

> 状态：待定（方案，没有写代码）  ·  基线：`89d8ce8`  ·  更新：2026-11-29
> 等用户决定：做不做，什么时候做。

## 1. 结论

加一个和 `tools/ai_arena.py` 同一风格的命令行工具 `tools/equivalence.py`，两个子命令：

- **`record`**：用 `BattleEnv` 打一批确定的对局。每个决策点算一个摘要（这一步的事件、双方的观测、合法的动作），连同动作序列和结果存成 JSON 行。
- **`verify`**：用现在的代码把语料重放一遍，逐步比对。不一样的地方报出第一处：第几局、第几回合、哪一项、改动前后各是什么，再按差异的样子归类计数，方便对照白名单。

估计 250 行上下，加十来个测试，不动引擎。做完之后把 [`../agent_docs/ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 5.3 节的替代做法换成它。

## 2. 为什么要做

现在的替代做法是 `tools/rl_collect.py --save` 加一段比对，只比动作序列和胜负（[`../agent_docs/ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 5.3 节）：

- 观测里不影响动作的字段变了、战报文本变了，它看不见。
- 差异出现时只知道"第几局不同"。要知道为什么，得把两版代码各重放到那一步再手工比。

L3 的重构需要逐步比对，差异还要能定位到原因。

## 3. 做什么

### `record`

```bash
python tools/equivalence.py record --games 2000 --seed 2026 --out <文件>
python tools/equivalence.py record --games 200 --ai SmartPlayer --out <文件>   # 另外录 AI 每次出招的评分
```

- 对局怎么生成和 `tools/rl_collect.py` 一样：主种子派出每一局的种子和队伍（`make_jobs`），多进程用 `tools/ai_league.py` 的 `run_jobs`。没有 `--ai` 时双方用随机动作。
- 每个决策点，在动作交出去之前算摘要：这一步的事件（`env.events`）、双方的观测（`env.state(0)`、`env.state(1)`）、双方的动作掩码（`env.action_mask`）。
- 每局存：局号、队伍、种子、动作序列（用 `lib/rl/collect.py` 里 `trace_to_json` 的格式）、每一步的摘要、结果（胜负、回合数、`outcome`）。带 `--ai` 时另存每次出招决策的评分（`ai.last_report`）。
- 文件第一行写格式版本和录制时的提交号。

### `verify`

```bash
python tools/equivalence.py verify <文件> [--workers 4]
```

- 用 `lib/rl/env.py` 的 `replay_with` 严格重放每一局，在同样的决策点重算摘要。
- 相同的局只计数。不同的局报第一处：局号、回合、决策点的序号、哪一项（事件、哪一方的观测、动作掩码、AI 评分）、这一步交出去的动作，以及新旧在这一项上的内容（只列头几条）。
- 动作变得不再合法、重放走不下去的局单独列出，并指出差异在更早的一步。
- 末尾汇总，例如 `2000 games: 1987 same, 13 differ`，加一张按差异的样子（哪一项、事件的名称）计数的表。

## 4. 设计上要注意的

- **观测不是干净的快照。** `Game.get_state` 里有引擎对象的引用（`stat_lv`、`vstatus`、`env` 里的几项，待修清单第 71 条）。算摘要之前先规范化：递归复制成纯字典和列表，键排序。
- **事件里有对象。** `BattleEnv.events` 的每一项是 `(actor, event, target, val, type)`，`actor` 是玩家或宝可梦对象，直接序列化会带上门牌地址。换成稳定的标识：玩家用序号，宝可梦用"玩家序号加队伍下标"。`val` 里如果有对象，同样处理。
- **摘要**是 `json.dumps(..., sort_keys=True)` 的 SHA-1。每一步的摘要都存下来，`verify` 才能报出第一处不同，而不是只有一个整局的摘要。
- **语料不进仓库。** 2000 局的文件有十几 MB，放在仓库外。需要固定的小语料时用固定种子现场录。
- **不确定性。** 没有发现：`BattleEnv` 换进程、换工作进程数，实测录出来一样。重放用的是严格模式，动作一旦不合法就抛 `IllegalAction`，这本身就是要报的差异。
- **耗时**（估计，没有实测）：每个决策点多算一次摘要，大约零点几毫秒；2000 局约 20 万个决策点，4 个进程半分钟上下。

## 5. 测试：`tests/test_equivalence.py`

- 录 20 局再验：全部相同。
- 把语料里的一个摘要、一步事件、观测里的一个字段、一个掩码位改掉：`verify` 都报出来，局号、回合、项目对得上。
- 把动作序列改成一个不合法的动作：报出动作不再合法，并指向前一步。
- 事件里的对象换成标识之后，换一个进程录同一批对局，摘要相同。
- 文件的格式版本不对：报错，不猜。
- 带 AI 的语料：评分存了下来并参与比对（用固定种子、`time_budget` 无限的场景）。

## 6. 验收

L2，新工具，不动引擎：新测试加全部测试，冒烟 1、2（[`../agent_docs/ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md)）。

变异检查：录一份语料，在 `Pokemon.damage` 里故意改一个系数，`verify` 要能把它指出来，并报到出错的那一步。

## 7. 下一步

- [ ] 用户决定做不做
- [ ] `record`、`verify` 和测试
- [ ] [`../agent_docs/ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 5.3 节改成引用它，删掉替代做法；[`../ai/DNN_AI.md`](../ai/DNN_AI.md) 里提一句
- [ ] 更新日志
