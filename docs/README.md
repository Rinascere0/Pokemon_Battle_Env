# 文档

仓库里除根目录 [`README.md`](../README.md) 和 [`CLAUDE.md`](../CLAUDE.md) 以外的文档都在这里，多数是中文的。

| 文档 | 内容 |
|---|---|
| [`CHANGELOG.md`](CHANGELOG.md) | 更新日志：每个 PR 一条，按日期倒序、按 PR 编号分组（2026-11-30 及之前的条目按提交号）。修掉的问题写症状、原因、修复后的行为和守住它的回归测试；小功能和局部重写也记在这里 |
| [`MILESTONES.md`](MILESTONES.md) | 里程碑：项目走到了哪几步，一个体系达到可用的时候记一条 |
| [`PENDING_ISSUES.md`](PENDING_ISSUES.md) | 发现了、能复现、还没有修的问题：会崩溃的、规则错误、AI、接口与工程 |
| [`HISTORY.md`](HISTORY.md) | 原作者 2022–2025 年的开发记录，原样保留 |
| [`WEB_CLIENT.md`](WEB_CLIENT.md) | 网页客户端：在浏览器里打开的同一个大厅和对战窗口，手机上也能用。怎么启动、和桌面客户端不一样的地方（含手机和触屏上的排法）、它是怎么做的（页面、两条 WebSocket、几个 HTTP 接口）、安全上的检查、测试 |
| [`LOBBY.md`](LOBBY.md) | 大厅：桌面客户端和网页客户端打开时先看到的界面。布局和尺寸、快捷区和对战中心怎么是同一份配置、三个入口和开局的状态、定下来的做法和原因、代码在哪、改它的时候要验证什么（做的时候量到的几件坑也在里面）、对战之外的游戏怎么接进来 |
| [`ONLINE_PROTOCOL.md`](ONLINE_PROTOCOL.md) | 联机协议（第 2 版，2026-12-10 起）：桌面客户端、网页的网关和对战服务器之间的帧——每一种带什么、上限、拒绝的四句话；服务器和客户端各自怎么做、回来的客户端看到什么；怎么验证、改它要验证什么、还没有做的 |
| [`INFORMATION_CONTRACT.md`](INFORMATION_CONTRACT.md) | 信息契约：一个座位看得到什么（架构重构阶段 3 的收口）。逐项的规则——对方的队伍、对方的每只宝可梦、易变状态、场地——公开历史怎么记（账本、投影 `engine/project.py`）、编码器的带版本的映射、策略 AI 的假设、两个客户端各显示什么；按建议取定、合并时确认的五点；改一条裁定要动哪些测试 |
| [`RULE_COVERAGE.md`](RULE_COVERAGE.md) | 规则覆盖报告（架构重构阶段 5 结构收口，PR #123）：全部 496 个登记处理函数按六大家族与 15 个模块的分布、562 局规则语料实测覆盖（753 处 / 751 处监视）、5a–5g 特征测试与变异检查总账、规则层外 125 处残余清单逐项核查（0 处未解释）、预置队伍未实现的 12 个特性与 16 种道具、`data/dex.py` 未接线字段、相对 5a 累计 +6.6% 的成对性能实测与常用复现命令 |
| [`ai/`](ai/) | 电脑对手（AI）的文档，从 [`ai/README.md`](ai/README.md) 开始：有哪些 AI、怎么选、怎么测试和跑基准、怎么写自己的 AI |
| [`agent_docs/`](agent_docs/) | 给编码代理的细则，从根目录的 `CLAUDE.md` 进入：[`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 是每一轮的工作流程和记录体系，[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 是等价性和按改动规模分级的验收，[`agent_docs/DELIVERY.md`](agent_docs/DELIVERY.md) 是分阶段交付、预算、停止条件和 Checkpoint |
| [`plans/PROJECT_ANALYSIS.md`](plans/PROJECT_ANALYSIS.md) | 整个项目的解析：架构、关键实现路径、数据流、设计缺陷和可优化的方向 |
| [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) | 重构方案，2026-12-01 按 `9bd1b52` 复核并完成文档评审；阶段 0、1、2、3 已实现（#28；#33 到 #40；#42 到 #45；#47 到 #49；阶段 3 的后面几批 #63 到 #65；收口是 PR #70），阶段 4 的实施方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md)，阶段 5 的实施方案是 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（**已全部实现**：结构 PR #100–#123、规则修复 PR #127–#147），阶段 6（外围和清理）的实施方案是 [`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md)（方案 PR #151；6a–6d 已做完），每一批的记录在 7.3 节。方案把仓库分成数据、引擎、会话、决策方、使用方五层；现状的十三个痛点、新设计（可复制的状态机、带编号的请求、统一的信息策略、AI 的假设世界）、现有类和函数的迁移对照表、分七个阶段的路线、首批 PR 门槛与回退 |
| [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) | 架构阶段 4 的实施方案（2026-12-07 按 `0bae97b` 写，2026-12-08 修订；4a 已于 2026-12-08 合入，4b 会话、4c 本地的对局 2026-12-08 做完，4d 联机服务器、4e 删线程版、4f-1 样式和格式化函数搬出窗口、4f-2 展示器 2026-12-09 做完）：有界面的使用方改由会话（`session/`）驱动，`Game.mainloop` 和玩家的线程删除；桌面窗口拆成展示器和视图模型，网页渲染同一份视图模型；联机协议换成带版本的 JSON 行（直接切换），回放换成带版本号的 JSON 行（旧文件离线转换一次）。等价的锚点是一个座位的消息流；分 10 批（4k 的搬目录归阶段 6），每批的级别、范围、用例、逐条可对的验收和停止条件；每批怎么证明等价、先后和并行、风险、不在阶段 4 里的 |
| [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) | 架构阶段 5（数据驱动的规则层）的实施方案（2026-12-11 按 `2475423` 写；**5a–5h 与规则修复 R0–R7 已全部完成**（结构 PR #100–#123：496 个登记处理函数、5 张声明表、2 个通用效果模块、31 份历史基线全 0 differ、累计引擎 CPU +6.6% 稳守 10% 预算；规则修复 PR #127–#147：636 个登记处理函数、607 局规则语料、待修清单 `规则错误` 类清零，覆盖报告落于 [`RULE_COVERAGE.md`](RULE_COVERAGE.md)）：把按名字比较的规则改成登记在表里的处理函数（`engine/hooks.py`、`engine/effects/`、`engine/rules/`、`data/dex.py`），对局的过程和结果不变，再用它们一条一条关掉待修清单里的规则问题。写了规则层设计、九批结构实施记录（第 4 节、第 10 节）、规则修复 PR 分组（R0–R7）与验收口径。通读时见到的规则问题记在待修清单第 174–193 条，做 5a 时见到的记在第 195–198 条，做 5b 时见到的记在第 199 条 |
| [`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md) | 架构阶段 6（外围和清理）的实施方案（2026-12-14 按 `8f92fdc` 写；**6a 引擎归位、6b lib 拆解、6c 界面与对话框归位、6d 驱动与两端入口归位已做完**（PR #155、#157、#158、#159），6e、6f 依次排队）：把 `main/`（21 个文件）与 `lib/`（7 个）按五层搬干净——引擎三件进 `engine/`、驱动与入口进 `session/`/`app/`/`net/`、对话框与窗口进 `ui/`、旧 AI 进 `ai/legacy/`、`engine/ids.py` 的转发块删除、`run.py`/`serve.py` 进 `app/`——并补上 `pyproject.toml` 打包配置。只搬位置、删转发，不改任何行为；分 6a–6f 六批串行，每批写明旧入口、新入口、剩余调用者与删除条件，等价口径统一（30 份基线 0 differ、607 局语料逐局、AI 决策对照、UI dump、全量 0 skip）；明确的非目标（不做 `engine/state.py`、不动 `translate` 模板化、不动 `_was_*` 旧对照） |
| [`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) | 对战动画：素材评估、耦合设计，和阶段 A（网页端预览，PR #53 已合并）、阶段 B（网页端做完）和阶段 C（桌面端对齐）的记录，B 和 C 在 PR #59 里。素材是 The Gen 9 Move Animation Project（纯数据，引擎 860 个招式里有 790 个，预置队伍用到的全有），放进素材仓并署名；耦合上不集成进对战引擎，中间加一层把引擎事件整理成"节拍"的纯 Python 模块（`main/beats.py`），两端各一个播放器（网页 `web/fx.js`，桌面 `ui/fx_player.py`、`ui/fx_stage.py`，时间排布和几何 `ui/fx_plan.py` 是前者的移植，两边逐项对账）。人机对局和回放里按节拍播放：阶段 B 加上全部素材、常驻的天气和场地、镜头、倍速、减弱动效，精灵从 2× 改成 1.8×；阶段 C 把这些搬到桌面窗口；联机和阶段 D 的打磨留给后面；顺带发现的两条记进了待修清单（第 114、115 条） |
| [`plans/POKESHARK.md`](plans/POKESHARK.md) | PokeShark：以 pixel-sanguosha 的规则核心为基础、以 sanguosha-zhongduanban 为内容和设计参考的卡牌子项目，接入大厅的方案（独立仓库加子模块已定；阶段 E 在 PokeShark 的仓库里做完、在 GitHub 的 `master` 上，等用户验收；阶段 P（桌面一端）和 W（网页一端）都做完了，在两个 PR 里：PokeShark #1 和本仓库 #84，都带着两端（2026-12-09 转正式，等用户合并；其余等用户决定第 7 节的几件事）；牌桌的改版（C0，2026-12-10）两端都做完了，在 PokeShark #2 和本仓库 #90 里，等用户合并。两个参考项目的评估和证据、上游核心要改的几处、素材与许可、一份展示器两个渲染端的分层、对局对象、主题包（先三国杀、后宝可梦）、桌面和网页各怎么做、大厅里的一页、阶段 E（规则核心与对局对象，2026-12-07 交付，上游的三处缺陷修掉了）、P（桌面）和 W（网页）的结果、C0（牌桌的改版）的结果、T（宝可梦主题）、C（内容其余部分）的下一步和验收标准 |
| [`plans/AI_EXPERIMENT_AUDIT_20261130.md`](plans/AI_EXPERIMENT_AUDIT_20261130.md) | 训练实验独立审计：30000 局任务中断、联盟预算/镜像划分问题，以及恢复与泛化验证的优先级 |
| [`plans/HISTORY_REWRITE_20261207.md`](plans/HISTORY_REWRITE_20261207.md) | 历史重写（2026-12-07）：#6 挪进素材子模块的精灵图、背景和图标从全部历史里拿掉，克隆从约 162 MiB 降到 7 MiB。什么变了（提交号全变、签名没有了、标签 `0.1` 挪了）、什么没变、GitHub 那边为什么不会变小、手里的旧提交号和旧克隆怎么办（旧历史上的分支不能合并回 `master`），旧提交号对新提交号的对照表 |
| [`plans/DNN_AI_PLAN.md`](plans/DNN_AI_PLAN.md) | 用深度强化学习训练对战 AI 的可行性分析和建模 / 训练方案 |
| [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) | 架构阶段 0 的等价比对工具 `tools/equivalence.py`（已实现）：录下每局每个决策点双方的观测、掩码、事件、文本和动作，改动之后重演一遍，报出第一处差异；另外让 AI 重新决策来比评分、录界面收到的消息、测性能。记录格式、固定场景、三类基线放在哪里和实测的数字都在里面；重构阶段 5 的规则语料、照脚本出招的座位和另外三个工具（`tools/rule_corpus.py`、`tools/rule_names.py`、`tools/rule_coverage.py`）在 6.1 节 |
| [`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md) | 界面与交互审查：现状布局与交互链路、按优先级分的优化点（功能缺陷 / 核心体验 / 打磨性能）、与待修清单的边界；哪些已做、哪些待做在条目上标着，实施记录在文末 |
| [`plans/BATTLE_UI_DESIGN.md`](plans/BATTLE_UI_DESIGN.md) | 对战窗口改版（2026-12-12）：用户给的三端界面设计（PC、手机竖屏、手机横屏）怎么落成代码——设计要点和这里的取舍、分阶段（A 网页的骨架、B 视图模型和卡片、C 桌面端、D 战报等着它的读者、E 收口、F 用户在真机上试玩之后的四点意见）、验收清单和量到的数字；窗口现在是什么样在大厅和网页客户端两份文档里，只属于网页的排法在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节；没做的 P3（战报按回合折叠/筛选/搜索、快捷键）在"下一步"里 |
| [`plans/TESTS_OVERHAUL.md`](plans/TESTS_OVERHAUL.md) | 测试整治与 CI 落地计划（2026-12-13 采纳方向；第 1 步 PR #129 已合入；第 2 步观察型 CI 在 PR #131 落地）：四步落地顺序、8 个测试分组与 4 核容器最小依赖实测耗时、严格按用例 ID 与原因核对预期跳过、纯文档 PR 与代码 PR 汇聚至固定检查名 `tests` 的设计、已知主干失败（第 202 条）及转为必过检查前的观察清单 |
| [`assets/examples/`](assets/examples/) | 示例：一场完整对局的日志 `demo.txt`，一份 `Game.get_state` 返回值的样例 `obs_example` |
| [`assets/images/`](assets/images/) | 截图：`gui_cur.jpg` 是现在的界面（README 里用的那张；离屏渲染，字体和 Windows 上的不完全一样）；`lobby_home.jpg`、`lobby_center.jpg` 是大厅和它的对战中心（README 里用的两张；离屏渲染，1440×900，字体和 Windows 上的不完全一样） |

## 约定

- 根目录只放 `README.md` 和 `CLAUDE.md`，其余文档都放在 `docs/` 下，新文档加进上面的表。`ai/` 是 AI 的文档，那一目录有自己的说明；`agent_docs/` 是给代理的细则；`plans/` 是分析和方案；示例、截图这类文档附带的文件放在 `assets/` 下，按用途再分子目录。
- 修掉一个问题：把它从 [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 挪到 [`CHANGELOG.md`](CHANGELOG.md)。
- 一轮工作怎么记录，什么时候写更新日志、待修条目、方案和里程碑，实现之后删什么，见 [`CLAUDE.md`](../CLAUDE.md) 和 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md)；任务怎么分阶段、什么时候停、停下来交什么，见 [`agent_docs/DELIVERY.md`](agent_docs/DELIVERY.md)。
- 当前兼容和验证目标统一为 Python 3.12.x；历史文档中旧解释器下的实测结果保留原始背景，不能替代 3.12 验收；已有的 3.12 验证记录继续按其原始范围保留。具体环境检查、阶段门禁和最终合并门禁见上述代理细则。
- 代码和数据不放进来。AI 用来猜对方配招的使用率统计 `moveset.py` 在 `data/` 下（它原来放在 `docs/` 里）。
