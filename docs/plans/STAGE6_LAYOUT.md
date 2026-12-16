# 阶段 6：外围和清理（搬目录、打包、删转发）实施方案

> 状态：**6a–6f 全部做完，阶段 6 收官**（2026-12-15/16，PR #155、#157、#158、#159、#160、#161；门禁与逐局证据见各 PR：均为 21 份记录全部 verify 0 differ、冒烟 5/5、全套 0 失败 0 错误、3 条 Playwright 预期跳过；方案 6b 行里的 `main/player.py → ai/players.py` 按用户裁定在 6d 搬了）。方案至此全部实施。6d 的实施与方案的出入记在 6d 行；6e 的实施记录记在 6e 行；6f 的记录记在 6f 行；6d 行验收里的“冒烟 3 人工走一遍”由用户做，自动化一侧的证据见 PR #159。方案写于 2026-12-14，按 `master` `8f92fdc`（#149）。
> 上游依据：[`ARCHITECTURE_PROPOSAL.md`](ARCHITECTURE_PROPOSAL.md) 路线表第 6 行「外围和清理」与第 6 节「迁移对照」；原阶段 4 的 4k（搬目录）2026-12-08 起归本阶段。
> 阶段 0–5 已全部合入（收口 PR #70 / #96 / #123 / #147）；本阶段是整份重构提案的最后一段。

## 1. 目标与验收（照提案路线表第 6 行）

把仓库的物理布局对齐提案的五层（数据 `data/`、引擎 `engine/`、会话 `session/`、决策方 `ai/`、使用方 `ui/` `net/` `app/` `web/`），删掉过渡期的转发与适配层，补上打包配置。**只搬位置、删转发，不改任何行为**：

| 提案验收项 | 本方案落地口径 |
|---|---|
| `Client_UI` 拆完 | 4f-2 已拆出展示器与视图模型；本阶段把 `Client_UI` 窗口类本身搬进 `ui/`，`main/` 不再有界面代码 |
| `main/`、`lib/` 里不再有对局的代码 | 引擎三件（`pokemon.py`、`env.py`、`utils.py`）进 `engine/`，驱动与入口进 `session/`、`app/`、`net/`，对话框与窗口进 `ui/`；`main/` 目录删除，`lib/` 目录删除 |
| 全部测试通过 | 每批全量 0 失败 0 错误，跳过逐个核对原因（CI 的 8 分组口径） |
| （提案原文还有协议与回放两项） | 已随阶段 4（4g、4i）交付，本阶段不再验 |

明确的**非目标**（写下来防止范围漂移）：

- 不做提案 6.1 节的 `engine/state.py` / `MonState` 重写（提案附录已声明"这一阶段不去补它"——状态留在 `Pokemon` / `Env` 上）；
- 不做 `BattleLog.translate` 的模板表化重写（6.2 节的 `ui/text/` 设想）：只整文件搬走，文本逐字不变；
- 不做 `Player` 按提案 6.3 的四路拆分重写、不退役 `BetaPlayer`（待修 #76 的评估）、不动 `tests/old_ai_scoring.py`（重录方案待用户点头；`_was_*` 旧对照已由 PR #152 删除）；
- 不改协议、不改回放格式、不动 `ai/neural/env.py` 的 `BattleEnv` 接口与编码器映射（`MAPPING=1` 不变）。

## 2. 现状盘点与去向表（2026-12-14，`master` `8f92fdc`）

`main/`（21 个文件）、`lib/`（7 个）、根目录（`run.py`、`serve.py`）；`from main.` 波及 79 个文件、`from lib.` 波及 138 个文件、`import main.` 24 个文件；仓库没有任何打包配置（无 `pyproject.toml` / `setup.py`）。

### 2.1 `main/` → 去处

| 现在 | 去处 | 依据 |
|---|---|---|
| `main/pokemon.py`（`Pokemon`） | `engine/pokemon.py` | 引擎状态类；6.1 节（重写项已随阶段 2/5 的决定改为整搬） |
| `main/env.py`（`Env`） | `engine/env.py` | 同上 |
| `main/utils.py`（`Utils`） | `engine/utils.py` | 同上（87 行的 `effect_move` 与具名规则已在规则层） |
| `main/game.py`（`Game`、`build_ai`、`AI_LEVEL`） | `session/game.py`；`build_ai` / `AI_LEVELS` 留在文件里（6.2 节"登记处"先不另建 `make_agent`，行为不变） | 对局编排门面，桌面/网页/测试都经它 |
| `main/log.py`（`BattleLog`） | `session/log.py` | 日志由驱动给；竞技场、会话、两端的构造点都改导入 |
| `main/player.py`（`Player` ABC 与五个内置玩家类） | `ai/players.py` | 决策方基类与内置实现；`ai/legacy/tool.py`/`ai/legacy/tool2.py` 的决策逻辑随后靠拢（6b） |
| `main/ui_player.py`（`UI_Player` / `myPlayer`） | `ui/ui_player.py` | 人类座位的 Qt 实现 |
| `main/beats.py`（`Director`） | `ui/beats.py` | 节拍是使用方一侧的整理层（`ui/fx_plan.py` 的同伴） |
| `main/client_ui.py`（`Client_UI`） | `ui/battle_window.py` | 对战窗口控件；`ui/presenter.py` 已是它的展示器 |
| `main/client.py`（`Client`、五个入口） | `app/desktop.py`（入口与人机/联机/回放的装配）+ `net/client_link.py`（套接字与协议收发） | 6.4 节；拆不动的耦合部分允许先整搬进 `app/`，拆分留独立小批 |
| `main/server.py`（`Server`、`ServerSignals`、`start_session`） | `net/server.py` | 6.4 节 |
| `main/web_server.py`（`WebServer`、`PageView`、`LocalBattle`、`OnlineLink` 等） | `app/web_server.py` | 网页的使用方服务器；内部已走会话，只搬位置 |
| `main/team_selection.py`、`team_preview.py`、`team_browser.py`、`setup_theme.py`、`setup_widgets.py`、`team_art.py`、`login_diag.py` | `ui/dialogs/`（七个文件） | 6.4 节"设置对话框" |
| `main/__init__.py` | 删除（6f） | 目录消失 |

### 2.2 `lib/` → 去处

| 现在 | 去处 | 依据 |
|---|---|---|
| `engine/ids.py` 的转发块（从 `engine/rules.items` / `engine.rules.moves` 原名重导出的 15 张表） | 删除；138 处调用方直接导入 `engine.rules.items` / `engine.rules.moves`（机械替换，名字映射表随 6b 提交） | 阶段 5e/5g 留下的转发 shim |
| `engine/ids.py` 的枚举（`ActionType`、`SwitchType`、`Status`、`Stat`、`Ctg`、`Weather`、`Attr`） | `engine/ids.py`（引擎在用的）；`Signal`、`State`、`logType` 若无引用则删除，有引用的随调用方搬 | 6.4 节"合并/删除" |
| `engine/ids.py` 的显示表（`Color`、`WeatherNames`、`names`、`full_status`、`full_stat`、`upper_stat`、`Nature`） | `ui/display.py`（纯数据，不导入 Qt） | 6.4 节 |
| `engine/queries.py` 的查询分发（`calc_type_buff` 等经 `hooks.ask` 的外壳）与属性相克表 `Attr_Mat` / `get_attr_fac` | `engine/query_api.py`；相克表数值若在 `data/rules/gen7.py` 已有则读表，没有的随表搬进 `data/rules/gen7.py` | 数值来自 `data/rules/gen7.py`（R2 已接入） |
| `engine/queries.py` 的键助手（`move_to_key`、`pkm_to_key` 等） | `data/keys.py` | 6.4 节 |
| `engine/queries.py` 的 `gen_z_move`、`gen_stats` | 随调用方归 `data/`（表已在 `engine/rules/moves.py`） | 保留逻辑 |
| `ai/legacy/tool.py`、`ai/legacy/tool2.py`（Alpha/Beta 决策逻辑） | `ai/legacy/tool.py`、`ai/legacy/tool2.py`；`engine/views.py` → `ai/legacy/views.py` | 6.3 节（`ai/legacy/` 先建包放旧 AI，退役另议） |
| `data/teams.py` | `data/teams.py`（解析逻辑与返回的 `Pokemon` 不变；"纯队伍描述"的重写不在本阶段） | 6.4 节，按"保留"处理 |
| `lib/__init__.py` | 删除（6f） | 目录消失 |

### 2.3 根目录与打包

| 现在 | 去处 | 依据 |
|---|---|---|
| `run.py` | `app/__main__.py`（`python -m app` 照旧能开大厅；根目录留一个 3 行的兼容薄壳到 6f 再删） | 6.4 节 |
| `serve.py` | `app/serve.py`（`python -m app.serve`；根目录同样留薄壳到 6f） | 同上 |
| （不存在） | `pyproject.toml`：setuptools 配置、包数据清单（`data/`、`team/`、`resource/`、`web/`、`games/` 子模块说明）、console 入口（`pbe=app.__main__:main`、`pbe-serve=app.serve:main`）；控制台窗口关闭、日志走 `logging` | 6.4 节"打包配置进仓库" |

## 3. 批次划分

每批一个 PR，串行合入（上一批合入、下一批 rebase）。每批的 PR 描述里写明：旧入口、新入口、剩余调用者、删除条件（提案 760 行的约定）。所有批次共同的等价口径见第 4 节。

| 批 | 内容 | 级别 | 验收重点 |
|---|---|---|---|
| **6a 引擎归位** | `main/pokemon.py` / `env.py` / `utils.py` → `engine/`，全仓导入更新；`engine/__init__.py` 不变 | L3 | 波及面最大（引擎被人人导入）：语料 607 局逐局、30 份基线 0 未解释、AI 决策/评分对照、全量 0 skip |
| **6b lib 拆解** | `engine/ids.py` 转发块删除 + 枚举/显示表分流；`engine/queries.py` 拆分；`tool`/`tool2`/`views` → `ai/legacy/`；`read_team` → `data/teams.py`；`main/player.py` → `ai/players.py` | L3 | 138 处 `from lib.` 的机械替换用脚本做、`grep` 复核为 0；旧 AI 评分对照（`test_old_ai_queries` 的逐类声明差异口径不变）；`data/teams.py` 由 `test_read_team` / `test_team_text` 全量守 |
| **6c 界面与对话框归位** | 七个对话框 → `ui/dialogs/`；`client_ui` → `ui/battle_window.py`；`beats` → `ui/beats.py`；`ui_player` → `ui/ui_player.py` | L2 | `tools/ui_dump.py` 桌面/网页逐项对账；desktop / web 分组全量；动画对照不受影响（`ui/fx_*` 不动） |
| **6d 驱动、两端与入口归位** | `game.py` → `session/game.py`；`log.py` → `session/log.py`；`client.py` → `app/desktop.py`（+`net/client_link.py` 视拆分难度）；`server.py` → `net/server.py`；`web_server.py` → `app/web_server.py`；`run.py` / `serve.py` → `app/`（根目录留薄壳）。**实施记录（2026-12-15，PR #159）：**`client.py` 整搬进 `app/desktop.py`，`net/client_link.py` 的拆分按 2.1 节的许可留作独立小批；根薄壳只导入并调用 `main`（薄壳再导出的名字补丁不到，`tests/test_ui_lobby.py` 认 `app.run`）；`engine/turn.py` 的 `_Seat` 仍继承 `Player`，引擎因此还导入 `ai/players.py`（提案 6.3 的拆分不在本阶段），`engine/utils.py` 模块级不再导入上层；选测器 `tools/pick_tests.py` 的 `net/` 改成逐个文件，搬进来的 `net/server.py` 不被“协议改动即全量”一并算上 | L2 | 冒烟 3（桌面人机、网页人机、联机各打一局）人工走一遍；`test_session` / `test_web_server` / `test_ui_client` 全量；回放存读照旧（`.pbr.gz` 头里程序版本不变） |
| **6e 打包配置** | `pyproject.toml` + 包数据 + console 入口；`pip install -e .` 后 `python -m app`、`pbe`、`pbe-serve` 三条入口冒烟。**实施记录（2026-12-15，PR #160）：**数据不打包，位置与两个子模块在 `pyproject.toml` 注释里说明；版本静态 `1.0.0`（回放头仍盖提交号）；四条入口（含 `python -m app.serve`）冒烟通过，装完即卸，共享环境恢复干净 | L1 | 安装产物只冒烟，不进 CI（CI 矩阵继续从源码跑，`requirements.txt` 不动）；`tools/check_docs.py` 里命令段落同步 |
| **6f 收口** | 删 `main/`、`lib/` 空目录与根目录薄壳；`grep -rn 'from main\.\|from lib\.\|import main\b'` 复核为 0；CLAUDE.md 架构节、README、docs/ 里所有旧路径引用全量清点改链接（含 `web/` 静态文件注释里 6a、6c 搬走的模块的旧提法，约 35 处——6c 当时只扫了 `.py`；6d 已扫本批六个模块在 `web/` 注释里的提法） | L0 | `check_docs.py` 0 断链；`grep` 复核 0；`MILESTONES.md` 记一条（整份重构提案收官）。**实施记录（2026-12-16，PR #161）：**用户拍板删掉根目录薄壳（方案原案），入口只剩 `python -m app` / `pbe` / `pbe-serve`（USAGE 改为 `python -m app [--menu]`）；`main/` 目录删除；按路径启动服务器的两处测试改走 `python -m app.serve`（cwd=仓库根）；选测器对两个入口的 READ_BY 行换成 `app/__main__.py`；`web/` 静态注释里 6a/6c/6d 搬走模块的旧提法 33 处清完；带提交号的历史记述（7587ed3、91c07fd 等）按当时位置保留 |

依赖：6a → 6b → 6c → 6d → 6e → 6f 串行；6c/6d 内部的文件互不依赖时可并在一个 PR 里，但**每批不得同时动 `engine/` 的导入路径和它的行为**（本阶段没有任何行为改动，语料必须逐局原样）。

## 4. 等价口径（每批相同）

1. **基线**：6a 动手前在 `master` `8f92fdc` 上录一份完整基线到 `~/workspace/pbe_equivalence/20261214_master_8f92fdc/stage6/`（30 份对局/样本记录 + 规则语料 + UI 样本 + bench），之后每批只**追加**自己的树号子目录，绝不覆盖已有目录。搬目录不改行为，30 份基线审计的目标是 **0 differ**（与阶段 5 结构批次同口径：出现任何差异即为搬错，无白名单）。
2. **语料**：`tests/test_rules_corpus.py` 607 局逐局原样通过；`tests/equivalence_rules.json.gz` 等夹具**不改内容**（若夹具里记了模块路径需同步，须在 PR 描述里逐条列出并证明只是路径字符串）。
3. **AI 对照**：`ai/arena.py --game-seed` 重放与 Smart/Genius 决策评分对照各一组（同种子同动作逐决策相同）；神经编码器 `MAPPING=1` 不变，`test_neural_identity` 通过。
4. **界面**：`tools/ui_dump.py` 桌面/网页两个窗口对同一批消息显示一致；网页在手机布局下照常。
5. **全量测试**：每批 `tools/run_tests.py` 全部 8 分组 0 失败 0 错误，跳过逐个核对原因（`test_ui_dump` 的 3 条 Playwright 用例在 CI 跳过是既有口径）；变异抽查不需要（无行为改动，护栏是语料与基线）。
6. **性能**：bench 一轮对照（搬目录不应有可测差异；出现 >2% 的漂移要查 `__pycache__` 与导入链）。

## 5. 风险与回退

- **导入波及面大**（`from main.` 79 文件、`from lib.` 138 文件）：每批用脚本机械替换 + `grep` 复核 + 全量测试兜底；`__init__.py` 不做旧名重导出（不留新的转发层，与"删转发"的目标一致）。
- **CLAUDE.md 与 docs 的路径引用**：架构节的行文大量点名 `main/pokemon.py` 等——搬哪批就改哪批点名的段落，6f 全量清点（`grep -rn 'main/' docs/ *.md` 人工过一遍），避免文档长期指错路。
- **外部脚本与子模块**：`games/pokeshark`、`ai/models` 不导入 `main.`（子模块自查）；训练线（另一条）的采集/训练脚本 import `ai.neural.*` 与 `engine.*`，6a 会碰到 `from main.` 的引用——改导入属机械替换，训练线正在跑的进程用旧树不受影响，落地前在方案评审时向训练线确认没有正在写盘的同名引用。
- **回退**：单批回退 = revert 该 PR（每批一个 PR、树号可追）；跨批不合并回退。
- **`.pbr.gz` 回放头里的"程序版本"**：取自版本字符串而非模块路径，搬目录不影响旧回放兼容；6d 验收里用一份旧回放实测打开。

## 6. 与其他悬而未决事项的边界

- `tests/old_ai_scoring.py` 的重录、§1.2 剩余默认值、PR #149 后遗留的旧 AI 退役（#76）、待修清单 AI/工程两类——都不在本阶段；本阶段 PR 不顺手修。
- 本阶段合入后，`docs/plans/ARCHITECTURE_PROPOSAL.md` 的路线表全部勾完，提案文件按 WORKFLOW 第 8 条评估去留（长期内容已落 CLAUDE.md / 各正式文档，届时另开小 PR 处理）。
