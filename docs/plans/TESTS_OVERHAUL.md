# 测试整治与 CI 落地计划

> 状态：进行中（方向于 2026-12-13 采纳；第 1 步已合入 PR #129 `911be07`；第 2 步观察型 CI 在 PR #131 落地，尚未设为分支必过检查，[`ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 第 4 节暂保持现行口径）· 更新：2026-12-13

## 1. 采纳的方向与四步落地顺序

- **核心原则：** 不删有效回归测试；本地开发继续跑定向测试，把全量单元测试回归交给 GitHub Actions CI；选测器作为本地建议工具，不替代 PR 全量回归。
- **四步顺序：**
  1. **【已完成，PR #129 `911be07`】** 单独修复 `tests/test_ui_fx.py` 的整局测试 `WindowTests.test_a_whole_battle_against_the_computer_is_shown_line_for_line`：固定双方预置队伍（001 对 002）与 `random` 种子、在问询且无播拍时认输、等对局结束且队列清空再退出事件循环、失败断言附完整上下文。
  2. **【本轮 PR #131，观察模式】** 按当前 99 个测试模块（含 #130 新增的 `tests/test_rules_fixes_41.py`）、8 个依赖分组重建 CI 工作流（`.github/workflows/tests.yml`），不改 `ACCEPTANCE.md` 第 4 节、不设分支必过检查、暂不加夜间定时任务。
  3. **【待做，独立 PR】** 抽离测试模块间耦合最重的共享夹具（`tests/test_smart_ai.py`、`tests/test_engine_mold_breaker.py` 等），并落地建议型选测工具 `tools/pick_tests.py`（修补 2026-12-06 原型的两处缺口：处理已删除/不存在的 `tests/test_*.py` 路径、补齐非导入数据文件的映射规则）。
  4. **【待做，按各自退出条件】** 清理旧代码对照与未引用文件（`tests/test_engine_*.py` 的 `_was_*` 对照、`tests/old_ai_scoring.py` 夹具替换、`temp/test.py`、`temp/request.py`、`lib/model.py`、`lib/rl_player.py`）。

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
- **`*` 已知主干失败（[`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 第 202 条）：** `tools` 组中 `tests.test_session.TheThreadedGameIsTheCounterpart.test_the_samples_as_seats_that_animate_the_battle_take_them` 因 PR #125（`831ac10`）在 `main/beats.py` 新增 `beat.cues` 而未更新 `tests/equivalence_threaded_game.json.gz` 固定失败。本 PR 不顺手修复该历史条目，也不弱化用例；在观察模式下它会直接令 `group / tools` 与汇总检查 `tests` 变红，同时作为转为必过检查前必须先清掉的已知阻塞项之一。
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

## 3. 观察期与进入"必过检查"的前置条件

当前 CI 仅观察、不拦截合并；以下各项全部在真实 GitHub runner 上证实并经用户决定后，再将固定名称检查 `tests` 设为 `master` 分支保护必过项并更新 [`ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 第 4 节：

1. **修复主干已知阻塞项：** 关闭 [`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 第 202 条（`test_session.py` 动画对照）及观察期内暴露的其他偶发/固定失败（如第 170 条等）。
2. **真实 PR 负面验证：** 在真实 GitHub PR 上确认缺依赖、缺分片（或空矩阵）、用例失败三种情况都会使汇总检查 `tests` 变红，且纯文档 PR 走 `docs` 路径后 `tests` 变绿。
3. **真实 runner 耗时校准：** 收集若干次真实 PR 上 `tests` 汇总表输出的排队、准备、测试执行和最慢分片耗时，按实测更新 `CLAUDE.md`（若 `neural` 在 runner 上显著长于其他分片，可在此阶段再拆分）。
4. **后续工作（观察稳定后）：** 夜间定时重复运行与冒烟（不放进本 PR）；第 3 步夹具解耦与建议型选测器；第 4 步旧代码对照与未引用文件清理。
