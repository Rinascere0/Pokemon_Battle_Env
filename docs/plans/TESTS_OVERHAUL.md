# 测试整治与 CI 落地计划

> 状态：**已完成（2026-12-14）**。四步全部落地：第 1 步 PR #129 `911be07`；第 2 步 PR #131 `9d21948` / #133 / #135 / #142 / #141 / #145（观察期实测与正反例验证、`tests` 必过检查、每日定时 UTC 18:30 由 PR #150 落地）；第 3 步 PR #146 / #149；第 4 步 PR #152 / #153（旧码 oracle 与旧评分冻结件删除、场景语料按今日评分重录、线程版化石对照退场）。本文件留作设计与实测数据的记录（第 2 节的耗时校准仍被 [`CLAUDE.md`](../../CLAUDE.md) 引用）。

## 1. 采纳的方向与四步落地顺序

- **核心原则：** 不删有效回归测试；本地开发继续跑定向测试，把全量单元测试回归交给 GitHub Actions CI；选测器作为本地建议工具，不替代 PR 全量回归。
- **四步顺序：**
  1. **【已完成，PR #129 `911be07`】** 单独修复 `tests/test_ui_fx.py` 的整局测试 `WindowTests.test_a_whole_battle_against_the_computer_is_shown_line_for_line`：固定双方预置队伍（001 对 002）与 `random` 种子、在问询且无播拍时认输、等对局结束且队列清空再退出事件循环、失败断言附完整上下文。
  2. **【已上线并完成观察验证，PR #131 `9d21948` / #133 `eeb81fc` / #135 / #142 / #141】** 按当前 105 个测试模块（8 个依赖分组）运行 CI 工作流（`.github/workflows/tests.yml`），完成多轮真实 runner 耗时校准与正反例（测试失败 / 缺依赖与缺子模块 / 缺分片 / 纯文档路径）实测；是否启用分支必过检查、更新 `ACCEPTANCE.md` 第 4 节及夜间定时任务待用户定夺。
  3. **【已完成，PR #146，见第 4 节】** 抽离测试模块间耦合最重的共享夹具（`tests/test_smart_ai.py` 被 26 个模块导入、`tests/test_engine_mold_breaker.py` 24 个、`tests/test_engine_turn.py` 24 个、`tests/test_rules_volatiles.py` 12 个），并落地建议型选测工具 `tools/pick_tests.py`（修补 2026-12-06 原型的两处缺口：处理已删除/不存在的 `tests/test_*.py` 路径、补齐非导入数据文件的映射规则）。`tests.test_engine_turn` 的整套脚本工具箱有意留在原处（约 400 处属性引用、11 个文件的 `flow_tests.*`，搬移风险大于收益），登记为后续可选项。
  4. **【已完成，PR #149 / #152 / #153】** 清理旧代码对照与未引用文件（`temp/test.py`、`temp/request.py`、`lib/model.py`、`lib/rl_player.py` 零引用已删；`tests/test_engine_*.py` 的 `_was_*` 旧码对照已删；`tests/old_ai_scoring.py` 及其声明差异账本 `test_old_ai_queries.py` 已删——它原是录制场景的座位实现，场景按今天的评分同 preset 重新选局（同名字同 `shows`、别的种子），`beta_crash` 换 `BetaCrashOnInTurn` 垫片座位，`test_session` 的线程版化石对照（4 条）随冻结引用退场，`tools/wire.py` 的 `wire_short` 因 `voluntary_switch` 未动而保留）。

## 2. CI 设计（第 2 步）

### 2.1 工具与职责

| 文件 | 作用（全部仅用 Python 3.12 标准库） |
|---|---|
| `tools/test_groups.py` | 唯一分组真源（`GROUPS`）；`--check` 复刻 `unittest.TestLoader.discover` 规则校对全部 `tests/test*.py`（含子包及缺失 `__init__.py` 检查）；`--matrix` / `--group-names` 输出工作流矩阵；`--docs-only` 判定纯文档 PR（仅 `README.md`、`CLAUDE.md`、`ai/README.md` 与 `docs/**`） |
| `tools/run_tests.py` | 标准库 `unittest` 运行器：同进程逐模块执行并还原 `stdout`/`stderr`，输出每模块耗时，按 `(test_id, reason)` 逐条核对 `expected_skips`；任何加载错误、失败、报错、0 用例、未预期跳过、跳过原因变化或已声明的预期跳过未发生均返回非零 |
| `tools/check_docs.py` | 纯文档 PR 与 L0 检查：分组校验、根目录 Markdown 规矩、`docs/README.md` 索引覆盖、仓库内相对链接有效性（对 PR 改动的 `.md` 同步禁止越出仓库根的 `../` 链接） |
| `tools/check_ci_run.py` | 汇总作业 `tests` 的校验器：同时核对 `needs.*.result` 与 GitHub Actions `/actions/runs/{run_id}/attempts/{attempt}/jobs` 接口返回，验证非纯文档路径下全部预期 `group / <name>` 分片均真实运行且 `conclusion=success`（缺分片、空矩阵、取消或任一分片失败均令 `tests` 失败），并在日志与 Job Summary 输出排队/准备/测试执行/总耗时与最慢分片 |
| `.github/workflows/tests.yml` | 触发：`pull_request`（目标 `master`）、`push`（`master`）、`workflow_dispatch`。4 个作业：`plan` → 代码路径走 `group` 矩阵（`fail-fast: false`）、纯文档 PR 走 `docs` → 两条路径统一汇总到固定名称 `tests` |
| `tests/test_ci_tools.py` | 16 条单元测试，覆盖发现一致性、分组校验、跳过逐条核对、stdout 恢复、文档链接检查、汇总作业对缺分片/失败/纯文档路径的判定 |

### 2.2 8 个分组与 4 核容器实测（基线 `fd67066` + 本 PR 工具，2026-12-13）

每个分片在独立 `ubuntu:24.04`（`pbe-ci:local`，`--cpus 4 --memory 16g`）容器内运行，仅挂载本组 venv 与子模块；非 `node` 组将 `/usr/bin/node` 屏蔽为 `/dev/null` 以证明无隐式依赖：

| 分组 | 模块 | 用例 | 通过 | 失败 | 跳过（预期） | 测试步骤耗时 | 最慢模块 | 显式准备的依赖与子模块 |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `ai` | 4 | 147 | 147 | 0 | 0 (0) | 163.2s | `test_genius_ai` (78.3s) | 仅标准库 |
| `engine` | 20 | 400 | 400 | 0 | 0 (0) | 83.5s | `test_engine_turn` (33.8s) | `numpy` |
| `rules` | 24 | 169 | 169 | 0 | 0 (0) | 44.9s | `test_rules_corpus` (20.7s) | `numpy` |
| `lib` | 8 | 164 | 164 | 0 | 0 (0) | 30.5s | `test_old_ai_queries` (24.3s) | `numpy` |
| `tools` | 6 | 184 | 180 | 1* | 3 (3) | 117.1s | `test_equivalence` (70.5s) | `requirements.txt` + `numpy`、Qt、`resource/assets` |
| `neural` | 18 | 221 | 221 | 0 | 0 (0) | 203.3s | `test_rl_shadow` (58.3s) | CPU `torch` + `numpy` + `PyQt5`、Qt、`ai/models` |
| `desktop` | 13 | 448 | 448 | 0 | 0 (0) | 72.9s | `test_ui_lobby` (25.5s) | `requirements.txt`、Qt、`resource/assets`、`games/pokeshark` |
| `web` | 5 | 258 | 258 | 0 | 0 (0) | 118.9s | `test_web_server` (84.2s) | `requirements.txt`、Qt、`node`、`resource/assets`、`games/pokeshark` |
| 合计 | 98 | 1,991 | 1,987 | 1* | 3 (3) | 834.2s（串行约 13.9 分钟） | 最慢分片 `neural` 203.3s | |

- **预期跳过清单（全仓仅 3 条，均在 `tools` 组的 `tests.test_ui_dump.PageDumpTests`）：**
  - `test_the_page_dumps_the_same_keys_over_the_small_stream`
  - `test_a_page_that_was_never_asked_has_nothing_to_click`
  - `test_what_a_page_is_asked_after_it_answers_and_when_another_battle_begins`
  - 原因均为 `'needs a served page: set POKE_WEB to the address of a running server'`（需运行中的网页服务与 Playwright 浏览器）。
- **`*` 已知主干失败（[`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 第 202 条）：** PR #131 实测时，`tools` 组中 `tests.test_session.TheThreadedGameIsTheCounterpart.test_the_samples_as_seats_that_animate_the_battle_take_them` 因 PR #125（`831ac10`）在 `main/beats.py` 新增 `beat.cues` 而固定失败（该单元测试失败已在 PR #133 修复，主干 CI 随后全绿）。
- **子模块隔离要点：** `desktop` 故意不检出 `ai/models`（否则 `test_ui_setup.test_every_level_on_offer_can_be_built` 会把 `'net'` 纳入可选 AI 列表并在无 `torch` 环境下尝试构建）；`neural` 检出 `ai/models` 并装有 CPU `torch` 与 `PyQt5`，因此 `test_neural_ids`、`test_rl_gallery`、`test_rl_search` 的归档模型用例均实际运行、0 跳过。`test_ui_fx_plan` 归入 `web` 组后，仅 `web` 组显式配置 `actions/setup-node`。
- **反向验证（容器内 5 项均以非零退出并报 `SKIP_MISMATCH`）：** 缺 `numpy`（`test_engine_legal`）、缺 `node`（`test_ui_fx_plan`）、缺 `ai/models`（`test_neural_ids`）、缺 `games/pokeshark`（`test_game_pokeshark`）、缺 `resource/assets`（`test_ui_setup_parts`）。

### 2.3 首次真实 GitHub Actions runner 实测（PR #131，run `49099278686`，2026-12-13）

PR #131 首次在 GitHub 托管 `ubuntu-24.04` runner 上触发执行（总墙钟 7 分 09 秒，`10:38:00Z`–`10:45:09Z`；公开仓库免费额度实测同时运行 5 个分片，其余 3 个排队等待）：

| 作业 | 结果 | 排队 | 准备 | 测试步骤 | 作业总耗时 |
|---|---|---:|---:|---:|---:|
| `plan` | success | 2.0s | - | - | 8.0s |
| `docs` | skipped | 0.0s | - | - | 0.0s |
| `group / rules` | success | 2.0s | 21.0s | 47.0s | 68.0s |
| `group / engine` | success | 2.0s | 11.0s | 98.0s | 109.0s |
| `group / desktop` | success | 2.0s | 51.0s | 69.0s | 120.0s |
| `group / tools` | failure (`#202`) | 2.0s | 28.0s | 132.0s | 160.0s |
| `group / web` | success | 2.0s | 58.0s | 115.0s | 173.0s |
| `group / neural` | success | 71.0s | 49.0s | 294.0s | 343.0s |
| `group / ai` | success | 113.0s | 11.0s | 170.0s | 181.0s |
| `group / lib` | success | 124.0s | 10.0s | 36.0s | 46.0s |
| `tests`（汇总） | failure（捕获 `tools` 失败） | 2.0s | - | - | 5.0s |

- **最慢分片：** `group / neural`（总计 343.0s，测试步骤 294.0s；排队 71.0s、准备 49.0s）。
- **结论：** 7/8 分片在真实 runner 上首跑即绿且 0 意外跳过；`group / tools` 180 通过 + 3 预期跳过精准匹配、仅因既有待修第 202 条（`test_session.py` 动画样本对照）失败；固定检查名 `tests` 经 Actions Jobs API 识别出 `shard 'tools' did not succeed` 并成功拉红（已实地验证"测试失败会令汇总变红"）。

### 2.4 观察期多轮实测与正反例验证（2026-12-13 至 2026-12-14）

#### 多轮真实 runner 耗时统计

截至 2026-12-14，共完成 15 次正常代码分支/主干 CI 运行（不含临时负例演练），其中 PR #133 修复第 202 条后的 8 次首次全绿轮（`49122064681`、`49123991900`、`49124135254`、`49125443051`、`49138587934`、`49154301660`、`49189910104`、`49190740648`）全轮总墙钟中位数 **300 秒（5.0 分钟）**、范围 **286–384 秒（4.8–6.4 分钟）**；8 分片串行测试步骤中位之和 **860 秒（14.3 分钟）**：

| 分片 | 绿跑样本数 | 排队（中位 / 最大） | 准备（中位 / 范围） | 测试步骤（中位 / 范围） | 作业总用时（中位 / 范围） |
|---|---:|---:|---:|---:|---:|
| `group / ai` | 15 | 2s / 113s | 11s (5–14s) | 170s (112–265s) | 181s (117–273s) |
| `group / desktop` | 15 | 2s / 49s | 45s (27–58s) | 69s (67–85s) | 116s (96–125s) |
| `group / engine` | 15 | 2s / 3s | 12s (9–18s) | 98s (83–155s) | 115s (97–167s) |
| `group / lib` | 15 | 2s / 124s | 14s (8–17s) | 36s (32–60s) | 50s (43–71s) |
| `group / neural` | 15 | 2s / 102s | 58s (42–79s) | 207s (160–300s) | 265s (207–358s) |
| `group / rules` | 15 | 2s / 3s | 15s (9–21s) | 49s (36–72s) | 66s (46–85s) |
| `group / tools` | 10 | 2s / 3s | 46s (22–65s) | 114s (90–162s) | 166s (112–191s) |
| `group / web` | 13 | 2s / 3s | 39s (25–58s) | 116s (111–122s) | 156s (137–173s) |

- 最慢分片仍为 `group / neural`（作业中位 265s，测试步骤中位 207s），次慢为 `group / ai`（181s / 170s）；当前全轮墙钟稳定在 5–6.5 分钟，暂无需拆分 `neural`。

#### 真实 GitHub PR 正反例验证结果

| 验证场景 | 真实 GitHub Actions 记录 | 实测结果 |
|---|---|---|
| 代码 PR 全量通过 | PR #133 (`49119228538` attempt 2)、#132 (`49123991900`)、#134 (`49124135254`)、#135 (`49138587934`、`49190740648`)、#136 (`49154301660`) 及 `master` 推送 (`49122064681`、`49125443051`、`49189910104`) | 8/8 分片全绿（仅精确匹配 3 条预期跳过），汇总检查 `tests` 变绿 |
| 用例失败拉红 | PR #131 (`49099278686`，`group / tools` 命中 #202)、`master` `0f26775` (`49131918076`，`group / web` 命中 #194)、PR #140 (`49190957797`，`group / web` 在未合入 #135 的 `4676b14` 上命中 #200) | 对应分片失败，汇总检查 `tests` 经 Jobs API 识别并拉红 |
| 缺依赖与缺子模块拉红 | 临时草稿 PR #140 负例 1（`b61ba17`，run `49190957797`，已关闭并删分支）：去掉 `lib` 的 `numpy` 与 `desktop` 的 `games/pokeshark` | `group / lib` 报 `ModuleNotFoundError: No module named 'numpy'` 失败；`group / desktop` 报 15 条 `SKIP_MISMATCH unexpected skip: tests.test_game_pokeshark.GameTests.*` 拒绝静默跳过并失败；汇总检查 `tests` 拉红 |
| 缺分片拉红（即便已跑分片全绿） | 临时草稿 PR #140 负例 2（`e79352f`，run `49192043984`，已关闭并删分支）：矩阵仅保留 `lib`、`expected_groups` 仍为 8 组 | `plan` 成功、`group / lib` 成功（`needs.group.result == success`）、`docs` 跳过；汇总检查 `tests` 经 Jobs API 捕获 `missing group shard(s) in workflow attempt: ai, desktop, engine, neural, rules, tools, web` 并拉红 |
| 纯文档 PR 走 `docs` 路径变绿 | PR #141（本轮文档校准 PR，仅修改 `CLAUDE.md`、`docs/plans/TESTS_OVERHAUL.md`、`docs/CHANGELOG.md`；首次实跑 `49192693485` 的 `plan`/`docs` 通过并暴露矩阵占位作业误报，由 PR #142 修复后 rebase 复跑） | `plan` 判定 `docs_only=true`，8 个 `group` 分片跳过，`docs` 运行 `tools/check_docs.py` 通过，汇总检查 `tests` 变绿 |

## 3. 观察期与进入"必过检查"的前置条件

**2026-12-14 起固定名称检查 `tests` 已设为 `master` 分支保护必过项，CI 不再只是观察。** 下列第 1–3 项前置条件均已在真实 GitHub runner 上完成（正反例验证记录见第 2.4 节）：

1. **修复主干已知阻塞项：** [`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 第 202 条已在 PR #133（`eeb81fc`）修复；观察期内在真实 runner 上复现的两处网页服务器测试竞态（原第 194、200 条）已在 PR #135（`326cad1`，已合入）修复（两轮全量 CI 均一次全绿）；关联的产品代码问题第 170 条仍在待修清单。
2. **【已完成】真实 PR 正反例验证：** 已在真实 GitHub PR 上完整证实测试失败、缺依赖/缺子模块（含 `SKIP_MISMATCH`）、缺分片三种负例均令 `tests` 变红，且纯文档 PR 走 `docs` 路径后 `tests` 变绿（见第 2.4 节）。
3. **【已完成】真实 runner 耗时校准：** 已汇总 15 次真实运行数据并更新 [`CLAUDE.md`](../../CLAUDE.md)（全轮中位 5.0 分钟，最慢分片 `neural` 265s）。
4. **【已完成】开启必过检查：** `tests` 已设为 `master` 分支保护必过项（`strict=false`、不要求最新基线；管理员未单独设限），并同步更新 [`ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 第 4 节：全量回归由 CI 承担，本机不重复全量。
5. **后续工作：** 第 4 步旧代码对照/未引用文件清理（未引用文件部分已合入 PR #149，`_was_*` 与 `old_ai_scoring` 待用户决定）；夜间定时重复运行已落地（PR #150：工作流 `schedule` UTC 18:30 每日全量矩阵作 flaky 哨兵，push 与 schedule 并发组同名、`master` 上不互相取消）。

## 4. 第 3 步：夹具解耦与建议型选测器（PR #146）

**背景：** 测试模块之间靠互相导入共享夹具，改一个夹具要牵动几十个文件：`tests/test_smart_ai.py` 被 26 个模块导入（`quiet` 25 处、`_send_leads` 4、`_two_teams` 4、`PRESETS`/`REAL_RANDOM`/`_live_state`/`_sheet` 各 2）、`tests/test_engine_mold_breaker.py` 24 个（`_battle` 23、`_block`/`_team` 20、`_pivot` 19、`_turn` 14、`_Pinned` 17）、`tests/test_engine_turn.py` 24 个（11 个文件 `import tests.test_engine_turn as flow_tests` 后约 400 处属性引用）、`tests/test_rules_volatiles.py` 12 个（`_world` 11、`_Rng` 4、`THE_59` 1）。这也让"按改动选测试"没有立足点——动任何夹具都等于动所有测试。

**`tests/fixtures.py`（新增，只动 `tests/`，产品代码零改动，L2 行为不变）：** 把三个源模块里无依赖的共享夹具**原样搬出**（不重命名、不改行为）：smart_ai 的 `REAL_RANDOM`、`PRESETS`、`quiet`、`_send_leads`、`_freeze`（简版）、`_live_state`、`_sheet`、`SWEEPER`、`_action_of`、`_two_teams`、`_one_turn` 共 11 项；mold_breaker 的 `_Pin`、`_Pinned`、`_block`、`FODDER`、`_team`、`_battle`、`_move_action`、`_turn`、`_mentions`、`_pivot`、`_lost`、`_mon`、`EXCADRILL` 等 16 项；volatiles 的 `THE_59`、`_Told`、`_Rng`、`_world` 等 6 项。文件名不匹配 `tests/test*.py` 发现规则，unittest 不把它当测试模块；`tools/test_groups.py --check` 继续以发现规则校对分组（搬移后 107 模块 / 8 组不变多出）。约 53 个导入方改写为 `from tests.fixtures import ...`，别名（`_battle as _mb_battle` / `_flow_battle` 等）与注释列位保持原样；两处函数体内的行内导入（`test_arena`、`test_rules_fixes_r0`）同步改写并保持缩进。**有意不动的：** `tests.test_engine_turn` 的整套脚本工具箱（`Plan`、`FODDER`、`_battle`、`_freeze`、`Steady` 等）留在原处——它和 `fixtures.py` 里的同名物**不是同一个函数**（engine_turn 的 `_freeze` 处理 `EventMon`/`EventSeat`，`_battle` 形状不同），且 `flow_tests.*` 属性引用遍布 11 个文件，逐个换名风险远大于收益。`tests/test_smart_ai_told.py` 经 `smart_tests.BehaviourTests._battle` 的引用也保持原样。

**`tools/pick_tests.py`（新增，建议型选测器）：** 回答"这次改动建议跑哪些测试"。分组只读 `tools/test_groups.py` 这一份登记表（单一事实来源，脚本与模块两种导入方式都认）；对仓库 `.py` 做 AST 导入闭包，"一个模块被谁导入"即"动它该跑哪些测试"，改动落在 `tests/` 里时它自己（和经闭包被它牵动的模块）入组。映射规则：

- **EVERYTHING 名单**（一律建议全量）：`engine/`、`session/`、`net/`、`lib/`、`data/`、`team/`、`main/` 核心模块、`tests/fixtures.py`、`tools/test_groups.py`、`tools/run_tests.py`、`requirements.txt`、`.python-version`、`.github/`、`.gitmodules`。
- **NOTHING 名单**：`docs/`、`*.md`、`.gitignore`、`.gitattributes`、`.idea/` ——不动测试。
- **READ_BY 规则**（不进导入闭包的文件）：`web/*` → `test_ui_fx_plan`/`test_web_client_js`/`test_web_server`；`resource/assets*` 与 `resource/assets/*` → 8 个 ASSETS 模块；`run.py`/`serve.py` → 各自的入口测试；`tests/presenter_*.json.gz`、`tests/wording_cases.json.gz` 等 → `test_ui_presenter`；`tests/equivalence_threaded_game.json.gz` → `test_session`。
- **字面量兜底**：`tests/` 下其它数据文件按字面量扫描各测试源码里点名它的（`data_readers`），谁引用谁入组。
- **闭包阈值**：`everything_at=60`——闭包达到 60 个测试模块时扩成全量。实测桌面绘图 `ui/battle_widgets.py`、动画排布 `ui/fx_plan.py` 经 `main/game.py → main/client_ui.py` 本就通到 96/107 个测试模块，扩全量是照实说，不是保守兜底。
- **删除的路径**：`git diff --name-status` 的 D 条目（含删除的 `tests/test_*.py`）一律全量——删除的测试没法定向。**原型缺口修补之一。**
- **`tests/` 下无任何规则点名的新数据文件**报为 unknown 并建议全量（宁可多跑）。`--paths` 给的不存在路径按"它将会存在"理解，非 `.py` 又无人点名时同样全量。**原型缺口修补之二。**

CLI（总是退出 0，`--check` 除外——它是建议，不是门禁）：`--base origin/master`（默认：与某分支比）/`--working-tree`（未提交改动，对照 HEAD）/`--paths a b`（直接给路径）/`--why`（说每个被选中的模块被哪条改动选中）/`--group rules`（只在某几组里挑）/`--groups`（列出全部 8 组及其模块）/`--check`（分组登记表与发现规则校对，不一致退出 1）。新增 `tests/test_pick_tests.py`（17 条，登记进 `tools` 组）：分组登记表核对、每条映射规则的正例、闭包与阈值行为、unknown→全量、删除路径→全量、行内导入计数、命令行输出。

**验收：** 全部 `tests/*.py`、`tools/*.py` `py_compile` 通过（SyntaxWarning 仅余 `old_ai_scoring.py`、`test_engine_queries.py` 等既有项，PENDING #102）；`test_groups --check` OK 107 模块 / 8 组；`check_docs --base origin/master --head HEAD` OK 33 文件 / 790 链接；夹具直接导入方定向复跑六批本机全过（mold_breaker+volatiles+battle_steps+status_handlers 47 条、smart_ai 61 条、genius_ai+genius_styles 73 条、session+views+play 93 条 1 预期跳过、server+arena 82 条、engine_legal 21 条、test_engine_report 27 条（首推时 CI 的 engine 分片抓到本地定向批次漏掉的 `flow_tests` 导入缺失，补回后全过——EVERYTHING 名单下的必过检查按设计工作），共 404 条）；`tests.test_pick_tests` 17/17 OK；loader 全量收集 107 模块 / 2,148 用例。全量回归由必过检查 `tests` 在 CI 承担（[`ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 第 4 节口径）。
