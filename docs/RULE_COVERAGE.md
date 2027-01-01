# 规则覆盖报告（阶段 5 结构收口）

> 统计基准：架构重构阶段 5（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)）纯结构批次 5a–5h 收口 + 规则修复 **R0–R7（PR #127–#147，均已合入）** + **R8（回合末的一条流 + 魔法防守，见 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 10 节 R8 的记录）** + **R9（讲究背心拦变化招式，见 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 10 节 R9 的记录；PR #178）** + **R10（回合末的限制按道具生效算，见 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 10 节 R10 的记录）** 后的程序树（`95d4ba1` 加 R9、R10 的改动，基线 `master` `95d4ba1`）。
> 语料与数据：607 局规则语料（`tests/equivalence_rules.json.gz`）、500 套预置队伍（`team/`）、第七世代数据表（`data/moves.py`、`data/pokedex.py`、`data/abilities.py`、`data/items.py`、`data/dex.py`）。
> 工具：`tools/rule_names.py`（清单扫描）、`tools/rule_coverage.py`（带探针重放与处理函数命中统计）。详细原理与格式见 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) 第 6.1 节；规则批次与规则修复 PR 验收口径见 [`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 5.9 节。

---

## 1. 总览：阶段 5 结构演进（5a → 5h）

阶段 5 的全部纯结构批次（5a 护栏、5b 场地状态、5c 异常与回合内状态、5d 特性、热路径性能优化、5e 道具、5f 变化招式、5g 攻击招式、5h 收口）在不改变任何对局过程与结果的前提下，把原先散落在 `main/utils.py`、`engine/mon.py`、`engine/queries.py`、`engine/legality.py`、`main/env.py`、`engine/queries.py`、`engine/ids.py` 中的具名规则按家族迁入 `engine/rules/` 与 `engine/effects/`，统一经 `engine/hooks.py` 的 O(1) 注册表分发。

| 里程碑 / 批次 | PR | 清单总数（规则 / AI / 界面） | 登记处理函数 | 覆盖报告点（监视） | 全套测试（跳过） | 31 份历史基线 | 相对 5a 引擎 CPU（中位数） |
|---|---|---:|---:|---:|---:|---|---:|
| 5a 护栏 | #100 | 938（711 / 150 / 77） | 0 | 688（686） | 1,792（0） | 31/31 全 0 differ | 基线 0.0% |
| 5b-1 场地声明表 | #104 | 922（693 / 152 / 77） | 0 | 670（668） | 1,838（0） | 31/31 全 0 differ | 量级持平 |
| 5b-2 查询侧场地 | #105 | 900（671 / 152 / 77） | 22 | 670（668） | 1,852（0） | 31/31 全 0 differ | +10.5%（单 PR） |
| 5b-3 结算侧场地 | #107 | 871（642 / 152 / 77） | 45→42\* | 664（662） | 1,860（0） | 31/31 全 0 differ | +1.6%（单 PR） |
| 5c-1 异常与易变表 | #108 | 863（634 / 152 / 77） | 45→42\* | 656（654） | 1,881（0） | 31/31 全 0 differ | +0.4%（单 PR） |
| 5c-2 异常与易变规则 | #110 | 861（624 / 152 / 85） | 71 | — | 1,907（0） | 31/31 全 0 differ | −4.2% 到 +3.6%（单 PR） |
| 5d 结算侧特性（1–6） | #112 | 756（519 / 152 / 85） | 207 | 702（700） | 1,914（0） | 31/31 全 0 differ | +19.7%（触发性能 PR） |
| 热路径性能优化 | #113 | 756（519 / 152 / 85） | 207 | 702（700） | 1,918（0） | 31/31 全 0 differ | **−3.2%** |
| 5d-7 查询侧特性（收尾 5d） | #115 | 682（445 / 152 / 85） | 282 | 705（704） | 1,919（0） | 31/31 全 0 differ | **−1.2%** |
| 5e-1 道具表与结算道具 | #118 | 661（424 / 152 / 85） | 312 | 714（713） | 1,926（0） | 31/31 全 0 differ | **+3.2%** |
| 5e-2 查询侧道具（收尾 5e） | #119 | 606（369 / 152 / 85） | 388 | 736（734） | 1,928（0） | 31/31 全 0 differ | **+2.1%** |
| 5f 变化招式（收尾 5f） | #120 | 577（340 / 152 / 85） | 421 | 740（738） | 1,929（0） | 31/31 全 0 differ | **+3.9%** |
| 5g-1 招式表与结算招式 | #121 | 547（310 / 152 / 85） | 463 | 748（746） | 1,933（0） | 31/31 全 0 differ | **+4.4%** |
| 5g-2 查询侧招式（收尾 5g） | #122 | **519（282 / 152 / 85）** | **496** | **753（751）** | **1,934（0）** | **31/31 全 0 differ** | **+6.6%**（95% 区间 +5.1% 到 +8.0%） |
| 5h 收口 | #123 | 519（282 / 152 / 85） | 496 | 753（751） | 复用 #122 | 复用 #122 | 复用 #122（代码零改动） |
| R0 九条崩溃修复 | #127 | 520（283 / 152 / 85） | 497 | 755（753） | 1,949（0） | 31/31 全 0 differ | 不变（仅修复未触及基线的崩溃路径） |
| R1 六条错名/一两行 | #128 | 519（282 / 152 / 85） | 502 | 759（758） | 1,974/1,975\*（0） | 9,155 局/样本 0 未声明差异 | 规则修复（324 处声明修复 + 501 处 #124 + 16 处 #125） |
| R1-b 换人与牺牲四招（原 #41） | #130 | 517（280 / 152 / 85） | 507 | 762（761） | 1,987/1,988\*（0） | 9,155 局/样本 0 未声明差异 | 规则修复（相对 R1 新增 61 处声明修复，含前序 #124/#125/#128） |
| R2 第七世代全局常数（原 #47–#50） | #134 | 516（279 / 152 / 85） | 507 | 761（760） | 1,997/1,997（0） | 全局常数已声明分叉；566/566 消融 0 差异 | 规则修复（已合入 `325227e`；已在 `0f26775` 录 30 份 post-R2 `stage5/` 新基线） |
| R3 易变状态、时长与 No Guard（13 条） | #136 | 545（304 / 156 / 85） | 518 | 796（795） | 2,033/2,033（0） | 30 份 post-R2 基线 3,503 差异 0 未解释 | 规则修复（原 #6/#8/#28–#32/#35/#40/#86/#88/#137/#192，19/19 变异全见） |
| R4-a 19 条损坏特性修复 | #137 | 554（312 / 157 / 85） | 524 | 810（809） | 2,056/2,056（0） | 30 份 post-R2 基线 4,342 差异 0 未解释 | 规则修复（原 #34/#51/#52/#54–#59/#61/#106/#108/#110/#124/#127/#166/#182/#184/#185，23/23 变异全见） |
| R4-b 原始天气与 12 个未实现特性 | #138 | 571（328 / 158 / 85） | 558 | 858（856） | 2,073/2,073（0） | 30 份 post-R2 基线 5,631 差异 0 未解释 | 规则修复（原 #126/#186 共 15 特性，24/24 变异全见；预置 131 种特性 100% 实现） |
| R5 全部 10 条道具规则与崩溃 | #139 | 569（326 / 158 / 85） | 567 | 863（861） | 2,091/2,091（0） | 30 份 post-R2 基线 6,114 差异 0 未解释 | 规则修复（原 #82/#84/#105/#175/#181/#183/#195–#197/#203，30/30 变异全见；预置 134/137 道具支持） |
| R6-a 18 条招式机制修复 | #143 | 574（331 / 158 / 85） | 582 | 882（880） | 2,108/2,108（0） | 30 份 post-R2 基线 8,974 差异 0 未解释 | 规则修复（原 #5/#7/#9–#11/#13/#24/#33/#36–#38/#44–#46/#66/#178/#180/#190，34/34 变异全见；SmartAI 两回合校准） |
| R6-b 6 条状态/易变/场地修复 | #144 | 623（380 / 158 / 85） | 636 | 978（974） | 2,130/2,130（0） | 30 份 post-R2 基线 8,974 差异 0 未解释 | 规则修复（原 #42/#43/#85/#138/#191/#199，51/51 变异全见；场地未读清零；607 局规则语料） |
| **R7 最后 9 条规则修复（收官）** | **#147** | **625（382 / 158 / 85）** | **636** | **980（976）** | **2,140/2,140（0）** | **30 份 post-R2 基线 8,974 差异 0 未解释** | 规则修复（原 #3/#62/#63/#64/#103/#109/#176/#177/#189，14/14 变异全见；`规则错误` 清零，R0–R7 收官） |
| **R8 回合末的一条流 + 魔法防守** | #172 | 625（382 / 158 / 85） | **637** | **986（982）** | **2,140/2,140（0）** | 最新基线（`20261215_master_d413e97/stage6`）逐局审计 4,886 局差异全部归因（0 未解释） | 回合末判定成一条按速度排的流（官方次序表）、魔法防守免伤不再出字、同速硬币；39/39 变异全见；607 局语料重录（45 局变，全部声明） |
| **R9 讲究背心拦变化招式** | **#178** | 635（386 / 165 / 84；`95d4ba1` 上 634，多的一处是新处理函数的登记） | **638** | **988（984）** | **2,214/2,211（3 预期跳过）** | 最新基线（`20261223_master_95d4ba1/stage5`）逐局审计 9,141 局 17 局差异全部归因（0 未解释） | 规则修复（原 #211；8/8 变异全见；607 局语料重录（6 局变，全部声明）；策略 AI 专探 36 局，修复后 0 次选变化招式） |
| **R10 回合末的限制按道具生效算** | **#179** | 635（386 / 165 / 84） | **638** | **988（984）** | **2,221/2,218（3 预期跳过）** | 最新基线（`20261223_master_95d4ba1/stage5`）逐局审计 9,141 局 17 局差异全部归因（都是 R9 的，R10 添 0 局） | 规则修复（原 #210；4/4 变异全见；607 局语料的期望不变） |

\* 注：5b-3 合入时 `field_settle.py` 登记 23 个场地处理函数，5c-2/5d 整理后场地处理函数定格为 42 个（`field_query.py` 22 + `field_settle.py` 20）。R1（1,974/1,975）与 R1-b（1,987/1,988）的唯一 1 条预存失败为原 #202 `test_session.py` 动画对照（已于 PR #133 修复）；R2 全套门禁 `gate-r2b` 1,997/1,997 全绿 0 跳过（变基纳入 PR #131 `test_ci_tools` 16 条后全仓 100 模块 / 2,013 用例，受影响模块 121/121 全绿）。

关键结论：
- **行为受控零未声明回归**：结构批次 5a–5h 与 R0 全部 31 份历史基线 **0 differ**；R1 与 R1-b 均经 `--show 9999` 对全部 31 份历史基线共 **9,155 局/样本**逐局核查，**0 处未声明差异**；R2 通过 566 局规则语料内存消融证明（仅撤回四组声明常数时 **566/566 局逐局零差异**）并在合入后于 `0f26775` 另录 30 份 post-R2 `stage5/` 新基线；R3 在 30 份 post-R2 新基线（9,150 局/样本）上全量审计 **3,503 处差异 0 未解释**；R4-a 在全部 30 份 post-R2 新基线上全量审计 **4,342 处差异 100% 归因于 R3/R4-a 声明修复，0 未解释、0 崩溃、0 AI 错误**。
- **性能守住 10% 预算**：496 个登记处理函数收齐后，两份干净导出成对 CPU 时间实测累计相对 5a 为 **+6.6%**（整轮自举 95% 区间 +5.1% 到 +8.0%，均值 +5.6%），整个 95% 置信区间严格低于方案第 1.2 节的 10% 预算。
- **清单清点归零**：`tools/rule_names.py` 规则范围内剩余 312 处 = 规则层内部（`engine/rules/`、`engine/effects/`）184 处 + 规则层外 128 处（R4-a 仅在 `engine/mon.py:faint` 新增 1 处 `before_switch_out` 钩子分发以释放倒下宝可梦的 Air Lock / Cloud Nine）；规则层外全部 128 处均已逐项核实归类，**0 处说不清为什么要留**（见第 5 节）。

---

## 2. 规则层目录与 638 个登记处理函数分布

阶段 5 在 `engine/hooks.py`、`engine/effects/`、`engine/rules/`、`data/dex.py`、`data/rules/gen7.py` 落成完整的规则层：

### 2.1 六大家族登记汇总

| 家族（注册表） | 登记数 | 涉及独立名称 | 钩子点数 | 模块明细（登记数） |
|---|---:|---:|---:|---|
| 特性（`ABILITY_HOOKS`） | 242 | 199 | 90 | `ability_query.py`（84，纯查询）、`ability_status.py`（51）、`abilities.py`（39）、`ability_entry.py`（27）、`ability_hit.py`（22）、`ability_move.py`（19） |
| 招式（`MOVE_HOOKS` + `MOVE_POINT_HOOKS`） | 172 | 151 | 26 | `moves_settle.py`（64，15 个钩子点）、`moves_status.py`（61，主入口 `@move(id)`）、`moves_query.py`（47，纯查询，10 个钩子点） |
| 道具（`ITEM_HOOKS`） | 112 | 102 | 27 | `item_query.py`（80，纯查询，9 个钩子点）、`item_settle.py`（32，18 个钩子点） |
| 场地状态（`FIELD_HOOKS`） | 61 | 39 | 19 | `field_query.py`（36，纯查询，11 个钩子点）、`field_settle.py`（25，8 个钩子点） |
| 回合内状态（`VOLATILE_HOOKS`） | 48 | 27 | 12 | `status_settle.py`（37）、`status_query.py`（11，纯查询） |
| 异常状态（`STATUS_HOOKS`） | 3 | 3 | 1 | `status_settle.py`（3，`before_move`） |
| **合计** | **638** | — | **175** | **15 个规则处理模块** |

### 2.2 声明表、通用效果与基础设施模块

- **五张零导入声明表模块**（`engine/rules/`）：
  - `engine/rules/field.py`：五张场地状态表共 35 行（天气 4、地形 4、伪天气 8、场地条件 15、位置条件 4），`Env` 设/数/清全部读表。
  - `engine/rules/statuses.py`：6 种主要异常状态声明表。
  - `engine/rules/volatiles.py`：59 种回合内状态声明表（含生命周期、替身阻挡、Mental Herb 移除、守住类别、`BATON_PASS` 15 项可接棒状态元组与 `read_by`）。
  - `engine/rules/items.py`：8 张道具分类表（`engine/ids.py` 原名重导出）+ `AIR_BALLOON` + `is_unremovable`。
  - `engine/rules/moves.py`：5 张招式分类表（`engine/ids.py` 原名重导出）+ `Z_POWER_OVERRIDES` + `SELF_DESTRUCT_MOVES` + `CHARGE_SUN_MOVES` + `OFF_FIELD_MOVES`。
- **两个通用效果模块**（`engine/effects/`）：
  - `engine/effects/status.py`：`apply_z_status`、`apply_status_fields`、`apply_generic_heal`（变化招式通用字段与 Z 变化效果）。
  - `engine/effects/attack.py`：`apply_self_destruct`、`apply_charge_and_off_field`、`apply_hit_count`、`apply_contact`、`apply_secondaries`、`apply_drain`、`apply_recoil`（攻击招式通用管线；RNG 回调均由调用方传入，模块自身不抽随机数）。
- **纯净性守卫**：`tests/test_rules_registry.py`（`TheLayerIsInnocuous`）禁止所有规则层模块打印、抽随机数、读时钟、开文件，并限制允许的导入集合；结算侧模块全部列入 `SETTLE` 并纳入 `tests/test_engine_report.py` 唯一出口（`engine/events.py:emit`）守卫；纯查询模块（`field_query.py`、`status_query.py`、`ability_query.py`、`item_query.py`、`moves_query.py`）排除在 `SETTLE` 之外并纳入 `tests/test_views.py` `Seen` 槽位检查。

---

## 3. 567 局规则语料覆盖实测

在 R3 树（`3933430` / `16bab06`）上运行 `tools/rule_coverage.py`：
- 规则代码位置共 **796 处**（不计 `tools/rule_names.py` 扫描出的 26 张纯名字表定义），其中 **795 处可监视**（1 处为无法包装的静态检查点），包含 **518 个登记处理函数**。
- 567 局规则语料在探针包装下重放：**567/567 局与录制基线逐局相同**。

### 3.1 按名称类别的规则点命中分布

| 类别 | 规则点 | 至少一局命中（reached） | 仅以其他值问及（asked only） | 从未问及（never asked） | 不可监视 |
|---|---:|---:|---:|---:|---:|
| `ability` | 232 | 144 | 14 | 74 | 0 |
| `item` | 150 | 85 | 11 | 53 | 1 |
| `move` | 154 | 99 | 2 | 53 | 0 |
| `volatile` | 104 | 59 | 21 | 24 | 0 |
| `type` | 57 | 37 | 10 | 10 | 0 |
| `weather` | 27 | 16 | 0 | 11 | 0 |
| `status` | 27 | 20 | 0 | 7 | 0 |
| `field` | 20 | 12 | 7 | 1 | 0 |
| `species` | 13 | 9 | 2 | 2 | 0 |
| `terrain` | 12 | 12 | 0 | 0 | 0 |
| **合计** | **796** | **493** | **67** | **235** | **1** |

### 3.2 518 个登记处理函数在 567 局语料中的命中分布

| 模块 | 登记数 | 语料命中（ran > 0） | 仅关态问及（field off） | 语料未触发（由特征测试与变异检查守住） |
|---|---:|---:|---:|---:|
| `engine/rules/abilities.py` | 30 | 18 | 0 | 12 |
| `engine/rules/ability_entry.py` | 22 | 18 | 0 | 4 |
| `engine/rules/ability_hit.py` | 21 | 13 | 0 | 8 |
| `engine/rules/ability_move.py` | 17 | 14 | 0 | 3 |
| `engine/rules/ability_query.py` | 75 | 49 | 0 | 26 |
| `engine/rules/ability_status.py` | 46 | 25 | 0 | 21 |
| `engine/rules/field_query.py` | 22 | 18 | 4 | 0 |
| `engine/rules/field_settle.py` | 20 | 17 | 3 | 0 |
| `engine/rules/item_query.py` | 76 | 42 | 0 | 34 |
| `engine/rules/item_settle.py` | 30 | 23 | 0 | 7 |
| `engine/rules/moves_query.py` | 34 | 24 | 0 | 10 |
| `engine/rules/moves_settle.py` | 49 | 25 | 0 | 24 |
| `engine/rules/moves_status.py` | 38 | 23 | 0 | 15 |
| `engine/rules/status_query.py` | 6 | 6 | 0 | 0 |
| `engine/rules/status_settle.py` | 32 | 25 | 0 | 7 |
| **合计** | **518** | **340** | **7** | **171** |

说明：567 局规则语料严格由 500 套预置队伍构成，因此引擎实现了但预置队伍未携带（或未同时满足触发前置条件）的 171 个处理函数与 7 个场地处理函数在语料中未触发；这 178 个处理函数以及其余 340 个处理函数均已由各批次的特征测试与逐项撤掉变异检查 100% 守住（见第 4 节）。

---

## 4. 各批次特征测试与变异检查汇总

每一批在搬迁规则之前先在旧代码干净导出上录制特征测试，搬迁完成后对全部新增/改动处理函数逐一撤项并恢复字典次序，确认测试套件能够 100% 察觉缺失：

| 批次 | PR | 特征测试模块（`tests/`） | 旧代码录制场面 / 断言规模 | 变异检查结果（0 漏网） |
|---|---|---|---|---|
| 5a 护栏 | #100 | `test_rules_registry.py`、`test_rules_corpus.py`、`test_rules_inventory.py` | 562 局语料 + 护栏自检 | 7/7 全见 |
| 5b-1 场地表 | #104 | `test_rules_field.py` | 29 条表与 `Env` 特征测试 | 47/47 全见（表 26 + `Env` 21） |
| 5b-2 查询场地 | #105 | `test_rules_field_query.py` | 244 个场面 | 36/36 全见（处理函数 22 + 问询 14） |
| 5b-3 结算场地 | #107 | `test_rules_field_settle.py` | 168 个场面 | 38/38 全见（处理函数 23 + 问询 15） |
| 5c-1 异常易变表 | #108 | `test_rules_volatiles.py`、`test_rules_status_tables.py` | 286 个场面 + 13 条表校验 | 64/64 全见（旧代码 75/75） |
| 5c-2 异常易变规则 | #110 | `test_rules_status.py` | 76 组脚本对局 + Spiky Shield 接触 | 全部通过 |
| 5d 结算特性（1–6） | #112 | `test_rules_abilities.py` 等 6 个模块 | 234 个场面 + 3,210 组替换组合 | **136/136 全见** |
| 5d-7 查询特性 | #115 | `test_rules_query_abilities.py` | 135 个场面 | **77/77 全见**（75 新增 + 2 复用） |
| 5e-1 道具表与结算 | #118 | `test_rules_settle_items.py`、`test_rules_item_tables.py` | 57 个场面 + 5 条表校验 + Air Balloon 契约 | **30/30 全见** |
| 5e-2 查询道具 | #119 | `test_rules_query_items.py` | 87 个场面 + Air Balloon 接地契约 | **76/76 全见** |
| 5f 变化招式 | #120 | `test_rules_status_moves.py` | 68 个场面 | **33/33 全见** |
| 5g-1 招式表与结算 | #121 | `test_rules_settle_moves.py`、`test_rules_move_tables.py` | 73 个场面 + 3 条表校验 | **42/42 全见** |
| 5g-2 查询招式 | #122 | `test_rules_query_moves.py` | 74 个场面 | **33/33 全见** |
| R0 九条崩溃 | #127 | `test_rules_fixes_r0.py` | 14 条先失败场景回归 | **10/10 全见** |
| R1 六条错名/一两行 | #128 | `test_rules_fixes_r1.py` | 13 条先失败场景回归（含全部 13 个物种构建） | **14/14 全见** |
| R1-b 换人与牺牲四招（原 #41） | #130 | `test_rules_fixes_41.py` | 13 条先失败场景回归（含 `BattleEnv`、`clone`、Pursuit、Z-Parting Shot） | **12/12 全见** |
| R2 第七世代全局常数（原 #47–#50） | #134 | `test_rules_fixes_r2.py` | 10 条先失败场景回归 + 566/566 内存消融零回归证明 | **14/14 全见** |
| **R3 易变状态、时长与 No Guard（13 条）** | **#136** | `test_rules_fixes_r3.py` | 20 条先失败场景回归（19 失败 + 1 对照） + 30 份 post-R2 基线逐局审计 | **19/19 全见** |

规则层测试集合（`tests/test_rules_*.py`）现包含 **27 个模块、211 条测试用例**；全仓库单元测试 **2,033 条**（101 模块 / 8 组；`gate-r3b` **2,033/2,033 全绿、0 失败、0 错误、0 跳过**）。

---

## 5. 规则层外残余清单逐项核查（5h 停下条件）

`python tools/rule_names.py .` 在 `16bab06`（R3）上共扫描出 **545 处**（规则代码 **304**、策略 AI **156**、界面 **85**）。其中规则代码的 304 处分为两部分：
- **规则层内部 177 处**：`engine/rules/`（169 处，含 5 个声明表模块与 15 个规则处理模块自身内部比较）与 `engine/effects/`（8 处：`attack.py` 6、`status.py` 2）。
- **规则层外部 127 处**：分布在 9 个文件中，下表逐文件逐类核清，**0 处说不清为什么要留**，满足 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 4 节 5h 的收口停下条件：

| 文件 | 残余数 | 类别分布与留存依据 |
|---|---:|---|
| `engine/mon.py` | 38 | **5** 处为空字面量注册表动态分发（`ABILITY_HOOKS[...].get(...)` / `VOLATILE_HOOKS['before_volatile'].get(...)`）；**2** 处形态变换专用函数入口（`stance_change` `Aegislash`、`bond_evolve` `Greninja`）；**1** 处查通用声明表（`protect_moves`）；**30** 处为核心异常与易变状态生命周期/伤害管线原语（含 R3 新增 `encore`/`yawn`/`attract`/`lockon` 清理与 `_sleep_blocked` 入口）。 |
| `engine/queries.py` | 23 | **2** 处破格穿透总表 `MOLD_BREAKER_SEES_THROUGH` 及其查表（机制基础设施）；**1** 处 `item_in_force` 树果后缀判定（`'Berry' in pkm.item`）；**2** 处高要害招式表 `ct_move` 与混乱自伤 `ConfusionHit`；**5** 处核心异常（`par` 减速、`brn` 物理减半、异常属性免疫 `brn`/`par`/`psn`/`tox`）；**4** 处核心易变状态（`embargo`、`focusenergy`、`protect`、`lockon`）；**9** 处核心属性克制/免疫规则（`Grass`/`Fire`/`Electric`/`Poison`/`Steel`/`Ground`/`Flying`）。 |
| `main/pokemon.py` | 15 | **4** 处物种形态初始化与不可移除判断（`Silvally`、`Arceus`）；**10** 处查 `engine/rules/items.py` 导出的通用道具表（`mega_stones`、`z_crystals`、`memories`、`plates`）；**1** 处 `set_lock` 读 `uproar`。 |
| `engine/queries.py` | 13 | **1** 处 `gen_z_move` 查 `Z_POWER_OVERRIDES.get(...)`；**7** 处核心属性相性表与克制/免疫（`Z_MOVES`、`Attr_dict`、`Steel`/`Poison`/`Flying`）；**5** 处 `imm_ground`/`calc_type_buff` 核心接地易变状态（`roost`/`smackdown`/`magnetrise`/`telekinesis`）。 |
| `main/utils.py` | 16 | **1** 处注册表动态分发（`prepare_move.get`）；**2** 处 `Pursuit` 换人截击主流程逻辑（`switch` 与 `_pivot_switch`）；**2** 处通用声明表查表（`protect_moves`、`SELF_DESTRUCT_MOVES`）；**8** 处行动前门控核心易变状态（`flinch`/`confusion`/`taunt`/`magiccoat` + R3 新增 `mustrecharge`/`encore`/`attract`/`destinybond` 门控与清理）；**1** 处 `_confusion_hit` 查 `Moves['ConfusionHit']`；**1** 处历史大小写永不命中分支 `user.ability == 'trace'`（待修清理）；**1** 处遗留测试入口 `Utils.step_turn_pkm` 读 `trickroom`。 |
| `engine/project.py` | 11 | **9** 处公开历史账本（`Told.note`）事件名→道具名映射表与查表（`HELD`/`GONE`/`HURTS`）；**2** 处信息契约投影规则（`_tell_mon` 隐去 `slp` 剩余回合与 `Illusion` 特性）。 |
| `main/player.py` | 4 | **4** 处 `load_team` 查通用道具声明表（`mega_stones`、`z_crystals`）。 |
| `engine/turn.py` | 4 | **3** 处 `field_like` 为策略 AI 假设场地拷贝 `Wish`；**1** 处 `_play` Mega 进化查 `mega_stones`。 |
| `engine/ids.py` | 3 | **3** 张非具名规则分支的基础常量表定义（`WeatherNames`、`Z_MOVES`、`Attr_dict`）。 |
| **合计** | **127** | **127 处全部归因明确，0 处未解释遗留。** |

说明：`main/utils.py` 现为 643 行，其中 `Utils.effect_move` 仅保留通用分发框架与少量核心状态门控；原 #187 三处错名、原 #125 `spikeshield` 错拼与原 #41 `'Boton Pass'` 均已修齐并登记进规则层。

---

## 6. 预置队伍未实现清单（500 套预置队伍实测）

遍历 `team/` 下全部 500 套预置队伍，与引擎注册表、规则代码和声明表（含 `engine/rules/field.py` `longer` 道具延长表）逐一比对：

### 6.1 特性：携带 131 种，引擎支持 131 种，未实现 0 种（R4-a #137 与 R4-b #138 已全部清零）

原 5h 时未实现的 12 种预置携带特性（`Shadow Tag` 已在 R4-a #137 实现；`Aura Break`、`Bad Dreams`、`Corrosion`、`Cursed Body`、`Desolate Land`、`Early Bird`、`Justified`、`Parental Bond`、`Primordial Sea`、`Surge Surfer`、`Symbiosis` 连同 `Delta Stream`、`Queenly Majesty`、`Telepathy`、`Neutralizing Gas` 已在 R4-b #138 全部实现）已全部落入规则层。

### 6.2 道具：携带 137 种，引擎支持 134 种，未实现 3 种（R5 #139 已清零全部 8 种专属 Z 石与 5 种无效果道具）

注：6 种场地延长道具（`Damp Rock`、`Heat Rock`、`Icy Rock`、`Light Clay`、`Smooth Rock`、`Terrain Extender`）已在 `engine/rules/field.py` 实现；原 #82 的 8 种预置专属 Z 石（共支持全部 17 种第七世代专属 Z 纯晶）与原 #84 的 5 种道具（`Bright Powder`、`Power Herb`、`Soul Dew`、`Thick Club`、`Weakness Policy`）均已在 R5 #139 实现。剩余 3 种仅保留原初回归 / 白金宝珠形态变身机制未实现（不可移除保护已于 R5 #139 实现）：

- **3 种传说宝珠（原初回归/白金宝珠变身机制未实现，不可移除保护已实现）**：`Blue Orb`、`Griseous Orb`、`Red Orb`。

注：讲究背心（`Assault Vest`）一直算在"支持"的 134 种里，但 R9 以前引擎只做了它的特防 ×1.5，"持有者只能选攻击招式（Me First 除外）"这一条没有做，也不在任何一个未实现清单上。R9（原待修第 211 条）把它登记到 `engine/rules/item_query.py` 的 `may_switch_or_act`，见 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 10 节 R9 的记录。

---

## 7. 数据表字段交代表（`data/dex.py`）

`tests/test_rules_registry.py` 强制校验 `data/dex.py` 中的 `MOVE_FIELDS` 与 `DEX_FIELDS` 和数据表全部键一一对应；将 `unwired` 改为 `read` 属于行为变化，必须走规则修复 PR。

- **`MOVE_FIELDS`（共 69 项）**：`read` 32 项、`unwired` **28 项**、`text` 3 项、`number` 2 项、`later` 4 项。
  - 未接线的 28 项规则字段：`breaksProtect`、`critRatio`、`forceSwitch`、`hasCrashDamage`、`ignoreAbility`、`ignoreDefensive`、`ignoreEvasion`、`ignoreImmunity`、`mindBlownRecoil`、`noMetronome`、`noPPBoosts`、`noSketch`、`nonGhostTarget`、`onDamagePriority`、`onTryHit`、`pressureTarget`、`selfBoost`、`selfSwitch`、`sleepUsable`、`smartTarget`、`stallingMove`、`stealsBoosts`、`struggleRecoil`、`thawsTarget`、`tracksTarget`、`useSourceDefensiveAsOffensive`、`useTargetOffensive`、`willCrit`。
- **`DEX_FIELDS`（共 38 项）**：`read` 7 项、`read by the team reader` 3 项、`unwired` **15 项**、`text` 7 项、`number` 3 项、`later` 3 项。
  - 未接线的 15 项字段：`baseForme`、`battleOnly`、`cosmeticFormes`、`evoCondition`、`evoItem`、`evoLevel`、`evoMove`、`evoType`、`forme`、`formeOrder`、`prevo`、`requiredAbility`、`requiredItem`、`requiredItems`、`requiredMove`。

---

## 8. 性能实测轨迹（干净导出成对 A/B）

全部后半程批次采用同一套无负载干扰的测量口径：两份 `git archive` 干净导出在单线程数学库（`OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`、`MKL_NUM_THREADS=1`）下各起新进程，交替打基准 60 局，32 轮 × 4 遍 = 每棵树 128 遍，按整轮自举给 95% 区间：

| 对比对象 | 单批变化（相对前一 PR 中位数） | 相对 5a（`52cf2af`）累计中位数 | 相对 5a 整轮自举 95% 区间 | 均值 |
|---|---:|---:|---|---:|
| PR #112（5d 结算特性） | +2.7%（对 #110） | +19.7%（24 轮） | +16.1% 到 +20.9% | +17.8% |
| PR #113（热路径性能 PR） | **−16.1%**（对 #112） | **−3.2%** | −4.7% 到 −1.8% | −3.1% |
| PR #115（5d-7 查询特性） | +4.5%（对 #113） | **−1.2%** | −2.5% 到 +0.2% | −0.9% |
| PR #118（5e-1 结算道具） | −0.3%（对 #115） | **+3.2%** | −0.1% 到 +6.1% | +3.3% |
| PR #119（5e-2 查询道具） | +0.9%（对 #118） | **+2.1%** | +0.7% 到 +4.7% | +4.0% |
| PR #120（5f 变化招式） | +0.4%（对 #119） | **+3.9%** | +1.5% 到 +5.8% | +2.3% |
| PR #121（5g-1 结算招式） | +2.0%（均值 −0.1%，对 #120） | **+4.4%** | +1.4% 到 +7.1% | +4.0% |
| PR #122（5g-2 查询招式） | +1.2%（对 #121） | **+6.6%** | **+5.1% 到 +8.0%** | **+5.6%** |

---

## 9. 常用命令与复现

以下命令均从仓库根目录在 Python 3.12 环境中运行：

```bash
# 1. 扫描规则代码里所有按名字比较/查表的位置（可按 --name、--class 或 --json 输出）
python tools/rule_names.py .
python tools/rule_names.py . --name 'Speed Boost'
python tools/rule_names.py . --class move --scope rule

# 2. 先导出清单 JSON，再拿 tools/equivalence.py 录制的规则语料记录生成完整的探针覆盖报告（含全部 507 个登记处理函数命中明细）
python tools/rule_names.py . --json <仓库外路径>/sites.json
python tools/rule_coverage.py . --sites <仓库外路径>/sites.json --corpus ~/workspace/pbe_equivalence/20261211_master_2475423/stage5/rules.jsonl.gz --out <仓库外路径>/coverage.md

# 3. 跑规则层注册表与纯净性守卫 + 566 局规则语料等价测试
python -m unittest tests.test_rules_registry tests.test_rules_corpus -v

# 4. 跑全部 26 个规则层测试模块（191 条用例）
python -m unittest discover -s tests -p 'test_rules_*.py' -t .
```
