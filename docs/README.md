# 文档

仓库里除根目录 [`README.md`](../README.md) 和 [`CLAUDE.md`](../CLAUDE.md) 以外的文档都在这里，多数是中文的。

| 文档 | 内容 |
|---|---|
| [`CHANGELOG.md`](CHANGELOG.md) | 更新日志：每个 PR 一条，按日期倒序、按 PR 编号分组（2026-11-30 及之前的条目按提交号）。修掉的问题写症状、原因、修复后的行为和守住它的回归测试；小功能和局部重写也记在这里 |
| [`MILESTONES.md`](MILESTONES.md) | 里程碑：项目走到了哪几步，一个体系达到可用的时候记一条 |
| [`PENDING_ISSUES.md`](PENDING_ISSUES.md) | 发现了、能复现、还没有修的问题：会崩溃的、规则错误、AI、接口与工程 |
| [`HISTORY.md`](HISTORY.md) | 原作者 2022–2025 年的开发记录，原样保留 |
| [`WEB_CLIENT.md`](WEB_CLIENT.md) | 网页客户端：在浏览器里打开的同一个大厅和对战窗口，手机上也能用。怎么启动、和桌面客户端不一样的地方（含手机和触屏上的排法）、它是怎么做的（页面、两条 WebSocket、几个 HTTP 接口）、安全上的检查、测试 |
| [`ai/`](ai/) | 电脑对手（AI）的文档，从 [`ai/README.md`](ai/README.md) 开始：有哪些 AI、怎么选、怎么测试和跑基准、怎么写自己的 AI |
| [`agent_docs/`](agent_docs/) | 给编码代理的细则，从根目录的 `CLAUDE.md` 进入：[`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 是每一轮的工作流程和记录体系，[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 是等价性和按改动规模分级的验收，[`agent_docs/DELIVERY.md`](agent_docs/DELIVERY.md) 是分阶段交付、预算、停止条件和 Checkpoint |
| [`plans/PROJECT_ANALYSIS.md`](plans/PROJECT_ANALYSIS.md) | 整个项目的解析：架构、关键实现路径、数据流、设计缺陷和可优化的方向 |
| [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) | 重构方案，2026-12-01 按 `ce71285` 复核并完成文档评审；阶段 0（等价工具与基线）已实现（#28）。方案把仓库分成数据、引擎、会话、决策方、使用方五层；现状的十三个痛点、新设计（可复制的状态机、带编号的请求、统一的信息策略、AI 的假设世界）、现有类和函数的迁移对照表、分七个阶段的路线、首批 PR 门槛与回退 |
| [`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) | 对战动画：素材评估、耦合设计和阶段 A（网页端预览）的记录。素材是 The Gen 9 Move Animation Project（纯数据，预置队伍用到的招式全有），放进素材仓并署名；耦合上不集成进对战引擎，中间加一层把引擎事件整理成"节拍"的纯 Python 模块（`main/beats.py`），网页端一个播放器（`web/fx.js`）。阶段 A 在 draft PR #53 里，等用户看预览：人机对局和回放里按节拍播放，精灵 2×，关掉后和现在一样；桌面端、全部素材、常驻天气、联机留给后面的阶段；顺带发现的两条记进了待修清单（第 114、115 条） |
| [`plans/INFORMATION_CONTRACT.md`](plans/INFORMATION_CONTRACT.md) | 信息契约（2026-12-04 草案，等用户确认）：一个座位的观察里什么公开、什么不公开。逐项盘点对方的队伍、对方的每只宝可梦、易变状态和场地现在给了什么（读代码，并把基线记录里的观察逐个值数了一遍），裁定、影响和实施次序，阶段 3 最终门槛的强测试和两条对照，要用户定的几点；实施在阶段 3 的收口批 |
| [`plans/AI_EXPERIMENT_AUDIT_20261130.md`](plans/AI_EXPERIMENT_AUDIT_20261130.md) | 训练实验独立审计：30000 局任务中断、联盟预算/镜像划分问题，以及恢复与泛化验证的优先级 |
| [`plans/DNN_AI_PLAN.md`](plans/DNN_AI_PLAN.md) | 用深度强化学习训练对战 AI 的可行性分析和建模 / 训练方案 |
| [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) | 架构阶段 0 的等价比对工具 `tools/equivalence.py`（已实现）：录下每局每个决策点双方的观测、掩码、事件、文本和动作，改动之后重演一遍，报出第一处差异；另外让 AI 重新决策来比评分、录界面收到的消息、测性能。记录格式、固定场景、三类基线放在哪里和实测的数字都在里面 |
| [`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md) | 界面与交互审查：现状布局与交互链路、按优先级分的优化点（功能缺陷 / 核心体验 / 打磨性能）、与待修清单的边界；哪些已做、哪些待做在条目上标着，实施记录在文末 |
| [`plans/LOBBY_DESIGN.md`](plans/LOBBY_DESIGN.md) | 大厅方案（2026-12-03，参考仓库外的 `~/pkm/lobby_design`）：`python run.py` 打开的是大厅（顶栏、侧栏、主工作区、状态栏），不再问终端菜单；侧栏的快捷对战和内嵌成"对战中心"一页的现有设置对话框共用一份配置；对局照旧开在独立的对战窗口里，关掉回到大厅；导航只有大厅、对战中心、回放三项；网页的菜单换成同一套，手机上另有排法。六张设计图、和参考不一样的地方及理由、三个阶段和各自的验收标准、探针的数字（对话框和对战窗口能不能内嵌，关掉最后一个窗口 Qt 会不会退出）。四件待定的事已定；阶段 1（桌面：`python run.py` 开大厅，人机对战能开能回来）在 #50 里合进了 `master`，阶段 2（大厅里的联机、网页的大厅和它在手机上的排法）已做完，各有一份逐条的验收记录，实现时量到的几件坑也在里面；阶段 3（L2 的最终门禁和收口的文档）没有做 |
| [`assets/examples/`](assets/examples/) | 示例：一场完整对局的日志 `demo.txt`，一份 `Game.get_state` 返回值的样例 `obs_example` |
| [`assets/images/`](assets/images/) | 截图：`gui_cur.jpg` 是现在的界面（README 里用的那张；离屏渲染，字体和 Windows 上的不完全一样），另外三张是早期浅色界面的；[`lobby/`](assets/images/lobby/) 是大厅方案（[`plans/LOBBY_DESIGN.md`](plans/LOBBY_DESIGN.md)）的六张设计图 |

## 约定

- 根目录只放 `README.md` 和 `CLAUDE.md`，其余文档都放在 `docs/` 下，新文档加进上面的表。`ai/` 是 AI 的文档，那一目录有自己的说明；`agent_docs/` 是给代理的细则；`plans/` 是分析和方案；示例、截图这类文档附带的文件放在 `assets/` 下，按用途再分子目录。
- 修掉一个问题：把它从 [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 挪到 [`CHANGELOG.md`](CHANGELOG.md)。
- 一轮工作怎么记录，什么时候写更新日志、待修条目、方案和里程碑，实现之后删什么，见 [`CLAUDE.md`](../CLAUDE.md) 和 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md)；任务怎么分阶段、什么时候停、停下来交什么，见 [`agent_docs/DELIVERY.md`](agent_docs/DELIVERY.md)。
- 当前兼容和验证目标统一为 Python 3.12.x；历史文档中旧解释器下的实测结果保留原始背景，不能替代 3.12 验收；已有的 3.12 验证记录继续按其原始范围保留。具体环境检查、阶段门禁和最终合并门禁见上述代理细则。
- 代码和数据不放进来。AI 用来猜对方配招的使用率统计 `moveset.py` 在 `data/` 下（它原来放在 `docs/` 里）。
