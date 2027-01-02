# 更新日志

每个 PR 一条，按日期倒序、按 PR 编号分组。修掉的问题写修复前的症状、原因、修复后的行为和守住它的回归测试；小功能写是什么、怎么用；局部重写写改了什么、为什么、怎样确认行为没变。怎么写见 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 第 5 节。

2026-11-30 及之前的条目按提交号分组，提交号是当天整理后的：那两天的提交合成了每个功能点一个，原先分散在几个提交里的同一件事并在一条里。2026-11-29 之前这里只记修复，那天其余的提交在下面的"补记"里各有一行，整体见 [`MILESTONES.md`](MILESTONES.md)。新功能的细节在各自的文档里（AI 的在 [`ai/`](ai/)）。发现了但还没有修的问题见 [`PENDING_ISSUES.md`](PENDING_ISSUES.md)。

2026-12-07 把 #6 挪走的素材从历史里拿掉，提交号全部换过：这里引用的 `master` 上的提交号都是重写之后的，旧号对新号查 [`plans/HISTORY_REWRITE_20261207.md`](plans/HISTORY_REWRITE_20261207.md)。各 PR 分支自己的提交（合并之前的末梢）没有重写，照旧是原来的号。

## 2027-01-02

### #215 — Real sprite and icon fallbacks, Essentials-aligned clip mapping, and the setup popover below the cards (pending issues 18, 98, 128, 129, 97; 206 and 207 closed as already fixed)

- **形态到物种的逐段回退（原第 18、142 条的延伸）**：`app/web_server.py` 的 `_sprite_file_of`/`_sprite_path`/`_icon_file_of`、`ui/dialogs/team_art.py` 的 `sprite_path`/`mini_icon`、`ui/battle_window.py` 的 `_sprite_file`/`_mini_sprite` 把形态回退改成一次去一段连字符（`Necrozma-Dawn-Wings` → `Necrozma-Dawn` → `Necrozma`；`Pichu-Spiky-eared` 走两段到 `pichu`）。
- **不是图片的素材按没有算（原第 18、98 条）**：素材库曾把 Showdown 上没有的图存成 404 网页（13 个背面 gif、icon.zip 里 47 个条目）。服务器 `_sprite_is_gif` 校验 GIF 魔数（负例缓存）、`_icon_entry` 只收 PNG 条目（`/assets/icon/...` 不再把 HTML 当 `image/png` 发出），桌面 `battle_window._is_gif` 同一套；素材子模块未更新时客户端干净退回物种的图。素材真身（12 个背面动画 gif、2 个正面 gif、29 个真图标）在 [`PBE_assets` PR #6](https://github.com/Rinascere0/PBE_assets/pull/6) 补回，其合并后子模块指针另一次提交跟进；本 PR 在新旧两种素材状态下测试都成立。
- **片段换算对齐 Essentials（原第 128、129 条）**：`ui/fx_plan.py` 与 `web/fx.js` 的 `mapper`——焦点 1、2 的图片按它所贴那只的站位平移，距离按场地缩放（横 `w/512`、纵 `h/384`，同焦点 4），线段反过来不再翻（脚下的一团火回到脚下）；只有焦点 3 的图片跟线段走并在线段反向时左右镜像（`ui/fx_stage.py` 与 `web/fx.js` 的 `cel` 同步）；只在一身上放的片段里各格子离站位的距离走同一套场地缩放，手机竖屏不再散开。条目验证例：使用者 (433,156)、目标 (222,277) 时目标头顶 36 像素的图落在目标上方 34.5 像素（原先是它脚下）。`tests/test_ui_fx_plan.py` 两端对账全绿，桌面与网页的记录数按新规则更新。
- **对战设置的悬停浮层不盖卡片（原第 97 条）**：`web/setup.js` 的 `present_detail`——悬停（非钉住）的浮层会盖到卡片行时改放到卡片行下方、限高在页脚之上自己滚；1024×540 复现实测第五张卡中心 `elementFromPoint` 取到卡片自己。
- **原第 206、207 条复核关闭**：两处修复已在 PR #200（`33c9777`）上 master（落脚线桌面档与主题 dy 重调、`[data-fx="off"] #bg > img` 隐藏原版图），条目当时没有销。本轮真实 Chromium 逐项验证：1672×941 原版/黑曜/余烬各开、关动画，静态精灵图底精确落在场地的 353/244、动画开着时舞台在同一条线上，主题下精灵站在场景光环上、名牌随行，横屏关动画精灵与名牌一致，主题关动画房间中央不再露出原版场地图。
- **验收：** 分组门禁 `lib` 187/187、`desktop` 451/451、`web` 305/305、`tools` 201 过 + 3 预期跳过全绿；`tools/check_docs.py` 0 断链；新增回归 6 条。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 18、97、98、128、129 条（206、207 一并复核关闭），清单 20 → 13 条、总览与正文一一对应；[`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) 第 4.4 节与第 11.2 节的表、第 11.7 节按新规则改写。

### #214 — Online tier matchmaking and waiting-room disconnect fix (pending issues 89, 163)

- **分级顺序与线协议扩展（原第 89 条）**：`data/teams.py` 定义分级序 `TIER_ORDER = ('uu', 'ou', 'ubers')` 与 `TIER_RANK`（`uu < ou < ubers`）、`can_play_in_tier`、`allowed_match_tiers` 与中英文越级提示 `tier_mismatch_notice`；`ui/setup_choices.py` 与 `web/net.js` 的 `TeamChoice` 新增 `match_tier`、`effective_team_tier()`、`effective_match_tier()`、`with_match_tier()`、`parse_team_wire()`。同分级保持既有线格式不变（`PRESET|392`、`RANDOM|uu`、`TEXT|uu|<b64>`、`RANDOM`），仅在跨级挑战高分级时追加可选后缀 `|<match_tier>`（如 `PRESET|392|ou`、`RANDOM|uu|ubers`、`TEXT|uu|<b64>|ou`），高分级降级在严格模式与 `team_wire_problem` 一律拦截；`net/protocol.py` 的 `REASONS` 新增 `'tier'` 并支持 `refused(reason, user, detail)`。
- **服务器按匹配分级排队与防降级（原第 89 条）**：`net/server.py` 将单一 `game_waiting` 改为按匹配分级分桶的 `waiting_games`（保留向后兼容的 `game_waiting` 属性），`verify_client` 与 `handle_rematch` 统一走 `_enqueue_client()`：低分级队伍可跨级进入更高分级队列（如 UU 队进入 OU 队列与 OU 对手配对），通过 `Game._fixed_match_tier` 保持该局 `match_tier` 不被低分级预置队伍拉低，并向跨级玩家下发一条 `notice` 提示推荐更低分级；高分级队伍降级登录直接回 `refused('tier', ...)` 关连接、不污染在线表与等待表，降级重赛回 `notice` 拒绝入队；不同分级并发排队互不串配。
- **等待对手时断线清理（原第 163 条）**：`_enqueue_client()` 仅在 `len(game.players) == 2` 凑齐两人时移出 `waiting_games` 并开会话；`remove_player_timeout()` 在等待中的玩家断线后同步清理 `game_clients` 中的断线套接字，等待局变空时将其从 `waiting_games`、`games`、`game_clients` 移除，登录与重赛两条路径都不再导致后续两名玩家被拆进两局各自干等。
- **桌面端与网页端双端同步（原第 89 条）**：
  - 桌面端：`TeamSelectionDialog`（`online=True` 与大厅 PvP 模式）及 `LoginDialog`（传入 `team_tier`/`match_tier`）新增 `匹配分级` 下拉框，低于队伍分级的项禁用并标 `（不可低于队伍分级）`；跨级挑战时显示琥珀色提示推荐更低分级，切换队伍分级自动重置匹配分级避免静默越级；大厅侧栏快捷区（`ui/lobby.py` `QuickChip` 新增 `'warn'` 态）显示 `跨分级匹配 <目标> · 推荐 <本队>` 可点击警告芯片；对战窗口 Connect 与在线 Rematch 同步透传。
  - 网页端：`web/setup.js`（`// __MORE__` 之上新增纯函数与 Python 逐项对账）、`web/setup.css`、`web/net.js`、`web/lobby.js`、`web/lobby.css`、`web/dialogs.js`、`web/dialogs.css`、`web/app.js`、`web/battle.js` 全量同步桌面交互与提示，并在真实无头 Chromium（1280×800 桌面与 390×844 手机竖屏）实测通过、0 报错、0 溢出。
- **验收：** 新增 16 条回归（覆盖 `test_tiers`、`test_net_protocol`、`test_server`、`test_server_session` 真 TCP 服务器、`test_login_dialog`、`test_ui_setup`、`test_ui_lobby`、`test_web_server`、`test_web_client_js` Node/Python 对账），`lib`/`desktop`/`web`/`tools` 四组全绿，`tools/check_docs.py` 0 断链。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 89、163 条；同步更新 [`ONLINE_PROTOCOL.md`](ONLINE_PROTOCOL.md) 与 `CLAUDE.md`。

### #213 — Test stability fixes and preset tier ruling (pending issues 90, 120, 130, 172)

- **双大厅联机用例按回合作答（原第 120 条）**：`tests/test_ui_lobby.py` 的 `OnTheServerTests.test_two_lobbies_meet_on_the_server_and_play_till_one_gives_up` 原先按累计问答次数停在 `min(answered) >= 6`，随机队伍在头五回合倒下触发补位时可能产出 `[7, 5]`/`[5, 7]` 或单方停摆。改为记录双方已答到的最高回合 `rounds`，跳过 `round > 5` 的请求并在双方均答完第 5 回合（`min(rounds) >= 5`）后停止，同时校验 `min(rounds) >= 5` 与 `min(answered) >= 6`。
- **引擎崩溃计数改按对象弱引用（原第 130 条）**：`tests/test_equivalence.py` 的 `EngineChanged.test_an_engine_crash_is_told_apart_and_plays_the_same_again` 改用 `weakref.WeakKeyDictionary()` 按 `env` 对象计数，不再按 `id(env)` 地址计数，杜绝前一局 `Env` 回收后地址复用继承旧计数导致漏崩。新增 `test_crash_counter_tracks_env_object_not_address` 回归测试。
- **四处登录对话框定时器槽不再直接断言（原第 172 条）**：`tests/test_ui_lobby.py` 的 `OnlineTests.login_as`、`OnlineTests.cancelled`、`OnTheServerTests.go_online` 与 `tests/test_web_client_js.py` 的 `LobbyTests.login` 均改为在槽内只记录所见模态控件（`isinstance(..., LoginDialog)` / `is not None` 才操作），把断言移到调用返回后的测试体并附带 `seen`、`launch_state`、`start_enabled`、`chips` 诊断信息，避免 PyQt5 槽内未捕获异常触发 `qFatal`（退出码 134）中止整套测试。新增 `test_login_helpers_do_not_assert_inside_qt_timer_slot` 回归测试。
- **预置队伍分级口径确认（原第 90 条，维持现状）**：按用户 2027-01-02 决定，预置队伍分级维持按队伍集编号段划分（`PRESET_TIERS`），不按 Showdown 禁用表重分或改队；从待修清单关闭第 90 条并同步更新 `CLAUDE.md` 说明。
- **验收：** `tests.test_equivalence.EngineChanged`（含新回归）、`tests.test_ui_lobby`（连跑多遍验证稳定）、`tests.test_web_client_js.LobbyTests`、`tools/check_docs.py` 全绿。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 90、120、130、172 条，并同步清理总览表中 31 条正文已关闭的历史残留行使总览表与正文一一对应；同步更新 `CLAUDE.md`。

### #211 — Legacy AI weighs accuracy below half HP and gates OHKO moves (pending issues 116, 117)

- **未过半看期望，过半或秒杀只看伤害（原第 116 条）**：`ai/legacy/tool.py` 新增共享的 `hit_chance`（问 `engine/queries.py` 的 `accuracy`，含天气、特性、道具与能力等级，必中招答 `1.0`）与 `rate_move`，Alpha（`find_best_move`）与 Beta（`find_threaten_move`）共用。命中伤害低于目标当前 HP 的一半时按期望 `dmg * acc` 计分；达到一半（过半 / 2HKO）或满血（秒杀）产生质变时，直接按原始伤害计分、不乘命中率。`calc_dmg` 保持纯命中伤害口径，不改动既有类型相性测试；顺带补齐 `tool.py:gen_stats` 中性格项的 `.lower()`（此前遇 `Calm`/`Careful` 等带 `SpD` 的性格会 `KeyError`）。
- **一击必杀非必要或有可靠方案不放（原第 117 条）**：当同一出招方还有另一招可用非 OHKO 招式满足"必中（命中率 100%）且打掉至少一半 HP（含必中秒杀）"或"高命中（≥ 80%）直接秒杀"时，OHKO 招式评分为 `0`（不放）；仅在被墙或别无他招能打时才允许选用，且按期望（`acc * target_hp`，默认三成血量）计分，不再按整条 HP 虚高或误触发 Beta 的半血威胁档。结实等免疫照旧由 `check_useful` 拦截。
- **等价场景同步：** 因声明的旧 AI 评分改动使 `both_in_turn` 旧种子 179 轨迹偏移，在 `tests/equivalence_scenarios.json` 将该场景重选至种子 59（同预置 `[352, 385]`、同座位，126 点 / 56 回合，满足 `both_in_turn` 全部特征与断言）。
- **验收：** `tests.test_old_ai.AccuracyAndOhkoPolicyTests` 7 条回归（改前 5/7 失败、改后全绿）；`tests.test_old_ai` 27 条、`tests.test_engine_moves`、`tests.test_views` 全绿；`lib` 分组门禁 182/182、`tools` 分组门禁（含 `test_equivalence` / `test_session` / `test_wire`）全绿；Alpha 对 Beta 60 局烟测全部打完、0 异常。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 116、117 条。

### #212 — Core edges: cosmetic forms, Burn Up log, multi-game round reset, Qt-free web server, Eject Button on Pursuit, and aborted-game labels (pending issues 80, 87, 107, 144, 158, 165)

- **外观形态与默认形态名正常解析（原第 87 条）**：`data/teams.py` 的 `normalize_team_text` 增加外观形态映射（覆盖 `data/pokedex.py` 全部 109 条 `cosmeticFormes` 与 Showdown 导出的默认形态后缀如 `Vivillon-Meadow`、`Unown-A`、`Deerling-Spring`、`Flabébé-White`、`Aegislash-Shield`、`Minior-<色>-Meteor`）；仅在 `dex_key` 不在图鉴时才归并到本体，保留昵称/性别/道具，不碰 `Floette-Eternal`/`Gastrodon-East`/`Aegislash-Blade` 等独立形态，未知物种照旧报 `TeamParseError`。`data/dex.py` 将 `cosmeticFormes` 状态更新为 `read by the team reader`。
- **Burn Up 战报措辞（原第 144 条）**：`session/log.py` 删掉重复的 `elif event == 'add_type':` 死分支，补上 `elif event == 'remove_type': log = 'lost its ' + val + ' type!'`，实测 Moltres 用 Burn Up 后战报输出 `lost its Fire type!`。
- **连打多局第二局起首发问答回合归零（原第 158 条）**：`session/session.py` 的 `Session._game()` 每局开头加 `game.Round = 0`，连打三局时每局首发请求的 `round` 均为 `0`。
- **`app/web_server.py` 摆脱 PyQt5 传递导入（原第 165 条）**：将原在对话框模块里的无 Qt 逻辑分别抽到 `ui/preset_catalog.py`（预置目录与标签搜索）、`ui/team_check.py`（队伍解析校验与摘要）、`ui/setup_choices.py`（`TeamChoice`/`BattleSetup`/AI 档位文案/联机串解析），原三个对话框模块原名重导出保持兼容（`team_preview.check_team` 保留对 `parse_team_sets` 补丁的转发）；`app/web_server.py` 改导无 Qt 模块并核准说明与 [`WEB_CLIENT.md`](WEB_CLIENT.md) 措辞。独立子进程屏蔽 `PyQt5` 启动 `WebServer` 实测 `/api/config`、`/api/presets`、`/api/team/preview` 全部 200 通过。
- **U-turn + 逃出包带 + 追打不再换两次（原第 107 条）**：`engine/turn.py` 的 `PursuitTail.go()` 在返回 `UsersOwn` 前检查使用者是否仍是本方在场宝可梦（`get_pivot() is self.user`）——被追打触发逃出包带换下后，替补留在场上，不再触发 U-turn 的第二次换人。同步更新 `tests/test_engine_turn.py` 的 `TheFramesOfANestedMove.test_the_switches_come_nested_and_in_order` 断言为单次换人（保留嵌套帧栈校验与拒换分支）。607 局规则语料全绿无回归。
- **中止对局采集记录标签与轨迹严格对齐（原第 80 条）**：`ai/neural/record.py` 的 `play_game` 缓存每步待定标签，仅在 `env.step` 返回后按实际写入 `env.trace` 的动作提交标签（并防 `action is None`）；无论在 `ask`、`_prepare` 还是回合内 `in_turn` 中止，`labels_line_up` 均保持 `True`，汇总不再对中止对局误报。
- **验收：** 6 组新回归共 10 条（改前全红、改后全绿）；`engine` 分组门禁 401/401、`rules` 组 350/350（含 607 局语料与 `test_rules_registry`）；受影响的 8 个模块（`test_read_team`、`test_team_text`、`test_log_wording`、`test_rl_collect`、`test_session`、`test_ui_setup_parts`、`test_ui_setup`、`test_web_server`）296/296 全绿；`check_docs` 0 断链。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 80、87、107、144、158、165 条；同步核准 `CLAUDE.md` 与 [`WEB_CLIENT.md`](WEB_CLIENT.md) 对 `web_server` 依赖的措辞。

### #210 — BetaPlayer stops crashing in its own code (pending issue 76)

- **倒下的目标不做对位（原第 76 条第一行，241/1200 局）**：`find_threaten_move` 对 `alive` 为假的目标直接答"没有威胁"（对位从未成形），不再拿它的 hp 0 去除。
- **活的但 hp 被 hp_perc 舍成 0 的目标按 1 点算（第四行，46/1200 局）**：`perc = dmg / (target['hp'] or 1)`——气势披带剩下 1/304 的幸存者不再炸出 ZeroDivisionError。
- **找不到合适队员就答 (None, 0)，不再交占位值（第二行，88/1200 局）**：`find_best_counter` / `find_best_check` 删掉 `{'name': None}` 加千万分之一权重的做法——占位值被抽中后，选招在 `masks['z'][None]`、选替补在 `action['id']` 上接连炸开。`find_best_switch` 全零权重时改交第一个能进场的真队员；`find_best_action` 里抽到不认识的招式时退回掩码允许的第一招（`allowed_move`）。
- **使用率统计里没有的物种退回通用配招（第三行，355/500 套预置队伍！）**：`get_moveset` 查不到就按 `ai/smart_ai/knowledge.py` 的现成法则现做一套（`guess_spread` 的典型努力值与性格、`generic_stab` 的本系招、`dex_ability` 的最合理特性）——此前 Beta 对方一上来就 KeyError，随机预置队伍里大多数对局根本选不出首发。统计里的占位招式（Ditto 那条写着 'Nothing'）在威胁计算里跳过。
- **中性性格不加不减（第五行，40/1200 局）**：`gen_stats` 用 `Nature.get`——统计里百变怪的性格写着 Hardy，性格表里没有它。
- **验收：** 条目六条复现种子（80521324/4,38 等）逐局打完，`undecided: none`、AI 内部错误 0；AlphaPlayer 对 BetaPlayer 随机预置 60 局全部打完、0 崩溃（改前约四成）；`tests.test_old_ai` 新增 `BetaPlayerCrashTests` 七条（五类崩溃各有单位复现 + 六种子全打到终局），在改动前的 tool2 上 7/7 全红、修复后全绿；整模块 20 条全绿。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 76 条。

### #209 — The merged rounds' bookkeeping restored (docs only)

- **恢复五个丢失的更新日志小节**：#200（对战窗口六处显示修复）、#201（联机的三个边缘）、#202（换人校验一处答案与五招式报错）、#203（信息契约最后两条裁定）、#204（工程轮）的代码都已并入（各自的 squash），小节却在 squash 次序里丢了——按合并次序补回。
- **删掉 19 条已修条目**：上述五个 PR 与 #205 点名删除的条目，其代码改动都在 master 上核对过（`_sprite_file` 的形态退回、`icon_key`、`may_send_in`、`written` 计数、`_tell_mine`/`+frisk`/`burnitem`、`WebServer.replays_dir` 与大厅夹具的扫走、`net/server.py` 的收尾与落账、`client.css` 的窄窗换行等），条目现在才真正从 [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 下去掉。清单从 54 条减到 35 条。
- **验收：** `tools/check_docs.py` 0 断链；纯文档改动，无代码。

### #208 — The strategy AI aligns with the engine (pending issues 15, 67, 68, 69, 70, 122)

- **对方的乱击锁定按次数结束（原第 15 条）**：`FoeMon.usable_move_ids` 不再把 Outrage 一族的锁当成无期——用满两次后引擎本就以一半的概率收锁、三次必然收锁，模型从第二次起重新列出全部招式（乱击本身仍在其中，模拟里引擎自己续锁）；`Memory.pivot_is_lead` 随之无人再读，删掉。
- **对方"刚上场"的两个标记照引擎的算（原第 67 条）**：`switch_on` 只在入场后第一次决策时为真（回合中换上来的那只，引擎把 `switch_on` 保持到下一回合末，也还是这一次首见）；`activate` 在任何决策看得见它之前就被入场本身消费掉，恒为假——原先首发第 2 回合仍带着 `fresh`、第 1 回合 `activate` 为真的两处不一致（条目实测的前两种情形）消失。
- **估值改问不消耗的查询（原第 68 条）**：`Evaluator.damage` 从结算用的 `Utils.calc_dmg` 换到 `engine.queries.damage`（掷骰照旧钉在最高、不暴击，单次数值与原先逐一相同；零消耗，条目点名的"一般宝石被第一次估值吃掉、第二次估值看到没有宝石的宝可梦"消失——回归测试按条目的 Mamoswine 场景读两次并断言宝石还在）。这一处是声明的差异：同一决策里的后续估值数字不再因道具被吃而变小。
- **模拟里的引擎异常可见（原第 69 条）**：`SmartAI._simulate` 与 `GeniusAI` 的对应处吞掉的异常，现在第一次完整打印栈、之后每 50 次提示一行（stderr），`engine_errors` 计数照旧——对手带 Moody 时整局兜底分数下棋不再无声。
- **没 PP 读作挣扎而不是空过（原第 70 条）**：第一眼列举对方回招时，招式全部没 PP 就列出挣扎（照 Genius 的补法提进 Smart；`_foe_replies` 抽成方法），残局不再把我方所有动作评成同一个数。
- **换不了的不列换人（原第 122 条）**：第一眼的 `_foe_switch_candidates` 与第二眼的 `_leaf_actions` 都问 `engine.legality.switch_limit`，磁力抓着、arena 抓着、锁在连续招式里、要硬直的一方不再在估值里换下去（PR #63 量过的 1,418 次会拒的换人从估值的动作表里消失）。声明的差异：被困一方的估值变化来自不再列出做不到的动作。
- **验收：** `tests.test_smart_ai`+`tests.test_smart_ai_told` 89 条、`tests.test_genius_ai`+`tests.test_genius_styles` 全绿、`tests.test_arena` 91 条全绿；新增回归 11 条（锁的次数、两个入场标记、挣扎、宝石读两次、磁力下的第一眼与第二眼）；AI 的活局测试照旧全绿。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 15、67、68、69、70、122 条；第 116、117、173 条留给用户定夺（命中率计价是条目里写明留给用户的策略改动；价值头要先用实验量方案）。

### #205 — The tests leave nothing behind (pending issues 115, 133; 203 closed as already fixed)

- **`tests.test_web_server` 不再留没关的文件和连接（原第 115 条）**：比对 `web/battle.js` 的那一行补上 `with open`；三条 `ResourceWarning` 的连接泄漏对到三处一次性的 `WsClient`（拍落没有鲨鱼服务器的、服务器停了之后的、没开联机模式的），各补一行 `client.drop()`。`-X tracemalloc -W always::ResourceWarning` 全模块两遍：**90/90 全绿、0 条 ResourceWarning**（改前 3 条）。
- **两条用例不再往仓库的 `replays/` 里写回放（原第 133 条）**：大厅的夹具记下测试开始时 `replays/` 的现状，收尾把这一局里新出现的回放文件扫走（回放照常走真实的落盘路径，不动 `client_ui._replays_dir`——在线窗口的流程会经它，测试里补丁它一次让 CI 在认输等待上挂了两次），全部大厅用例受益；`/api/replay/save` 的落点从 `project_root` 下挪到 `WebServer.replays_dir` 这个属性（生产路径不变，仍是 `<仓库>/replays`），动画回放那条用例把它指到临时目录并跑完即删。两条用例前后 `replays/` 逐文件相同。
- **203 按"已经是这样"关闭**：`tearDownModule` 偶发 `pop from empty list` 的机制（`_old_targets` 栈）已随夹具重写消失，全仓无此名字；现在的 `tearDownModule` 是普通 `contextlib.redirect_stdout`，无栈可空。本批恰好在动这个模块，按条目自己的建议核实后移出清单。
- **验收：** `tests.test_web_server` 90 条两遍全绿（tracemalloc 开）、`tests.test_ui_lobby`（大厅夹具改动）与两条点名用例复跑全绿；`check_docs` 0 断链。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 115、133 条，第 203 条按"已是如此"移出。
### #207 — The training env stops when the engine stops; the evaluator stops writing on the engine's objects (pending issue 113; 123 progressed)

- **`BattleEnv._go_on` 有了看门狗（原第 113 条）**：`while True` 的每一圈，对局必须比上一圈往前走了（等着的请求变了，或回合数变了——回合读 `battle.round`，即流程自己的计数），否则抛出，`step` 按引擎出错处理：非严格模式记 `CRASH` 与栈，严格模式原样抛。条目点名的四种变异（`Battle.served` 不让流程走、`Battle.next_round` 什么也不开、环境的换人交不上去、环境开不出下一回合）各有回归：桩对局停在原地，看门狗带着停点说 `stopped moving`，整模块 24 条 3.6 秒（改前这种情况转到时限）。
- **策略 AI 的估值记号离开引擎对象（原第 123 条，进展）**：`Evaluator` 的 `_fresh`/`_sig`/`_eid` 三个缓存挪进估值器自己的弱键表（按对象弱键，无 id 复用别名；条目建议的 (座位,位置) 键被弱键替代——同样不写在对象上），AI 的行为不变（`test_smart_ai`、`test_genius_ai`、`test_smart_ai_told`、`test_arena`、`test_genius_styles` 95+98 条全绿）。`FoeMon._speeds` 与 `_speeds_resolved` 留在对象上：它们是假设对局的一部分，必须随复制走。随后按条目的次序量了复制：`TurnFlow.clone()` 200 微秒/次（master 干净导出 204，缓存挪走只省 2 %），模拟层复制 17 微秒——第二眼不换引擎复制（数量级之差，非当年的 23–29 %）。条目留开，进展记在条目里。
- **验收：** `tests.test_rl_env` 24 条、`tests.test_smart_ai`+`tests.test_genius_ai` 98 条、`tests.test_smart_ai_told`+`tests.test_arena`+`tests.test_genius_styles` 95 条全绿；`check_docs` 0 断链。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 113 条，第 123 条记进展。
### #206 — Dead members and lint findings in the window, the server and the desktop client (pending issues 148, 145)

- **五个没人读的成员删掉（原第 148 条；4e 已删 `Game` 三个和 `UI_Player.last_status`，这是剩下的）**：`net/server.py` 的 `Server.users`、`app/desktop.py` 的 `Client.inited`/`Client.key_id`/`Client._offline_team_choice`（写入处随 `apply_team_choice_to_player` 保留、属性不再存）与 `ui/battle_window.py` 的 `_BATTLE_LOG_HR_HTML`，页面的客户端照桌面接口写的两处（`web/net.js` 的 `inited`、`_offline_team_choice`）一并删。`Client.key_id` 顺带少消耗一个全局随机数（原第 75 条同源）。对每个名字在全仓非测试源码里数过：只剩定义或赋值。
- **窗口里 ruff 的具体发现清掉（原第 145 条）**：`ui/battle_window.py` 的四个没用到的 import（`COLUMN`、`QComboBox`、`QRect`、`read_team`）、末尾 `run()` 里没用的局部变量 `app`、一处多余的分号；`app/desktop.py` 随 `key_id` 删除后多余的 `import random` 一起。同一组选择（E4/E7/E9/F）在这几个文件上从 12 条降到 **6 条 E402**——条目里写明留下的那类（`sys.path` 处理之后的模块顶部 import），不改。
- **验收：** `tests.test_ui_client tests.test_ui_status tests.test_server_session tests.test_server` 162 条全绿；desktop + web 两组门禁见 PR 描述；`check_docs` 0 断链。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 148、145 条。
(The training env stops when the engine stops (pending issue 113); the evaluator's marks leave the engine's objects (123, progressed))
(The tests leave nothing behind (pending issues 115, 133; 203 already fixed))

### #203 — The information contract closes its last two open rulings (pending issues 139, 136)

- **Frisk 与 Incinerate 说出它们做了什么（原第 139 条）**：`Told` 的账本收下 `+frisk`（目标身上的道具被看出，记 (True, 名字)）与 `burnitem`（持有者的道具被烧掉，记 (False, 名字)）；`engine/rules/ability_entry.py` 的 Frisk、`engine/rules/moves_settle.py` 的 Incinerate 改发这两个事件。被 Magician / Pickpocket 拿走道具的一方在观察里不再是"未知"（第 139 条 (3) 复核为已修）。账本随对局复制，投影从它数出公开的道具知识；条目里点名的三个测试模块各添了用例。
- **我方随机定下的量按投影藏起（原第 136 条）**：`engine/project.py` 新增 `_tell_mine`，按条目自己的建议只藏随机定下的那几样——我方睡眠剩的回合给 0、混乱/缠住的计数和替身血量给 1/0 的标志、还没公告的畏缩不给；定长的状态照真值。策略 AI 的模拟世界经 `side_of` 照旧拿引擎的整份己方。144 局规则语料在合并树上重录（此前预期的树没有 R10 与英文战报），逐局首处差异全部归因于 `my_team` 改写，0 未解释。
- **验收：** `tests.test_engine_project`、`tests.test_information_boundary`、`tests.test_rl_encode`、`tests.test_rules_corpus` 全绿。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 139、136 条；[`INFORMATION_CONTRACT.md`](INFORMATION_CONTRACT.md) 补我方一节。

### #204 — The engineering round: tests collected once, no warnings, no stray draws, the arena's edges (pending issues 140, 160, 102, 75, 79, 201)

- **用例只收集一次（原第 140 条）**：`tests/test_ci_tools.py` 新增收集唯一性用例——整棵树一次发现，用例 id 无重复、总数 2000+。
- **大厅夹具不再重复收集（原第 160 条）**：`tests/test_ui_lobby.py` 复用 `tests.test_ui_setup` 的装载用例（`setup_tests.LocalBattleTests.once_teams_are_loaded`），不再自己抄一份。
- **`is` 误用（原第 102 条）**：`engine/queries.py` 的 `user.status is 'brn'` 改为 `==`（CPython 的驻留让它碰巧能跑，语义上必须是相等）。
- **构造期不再抽全局随机数（原第 75 条）**：`SmartAI` 的默认种子、genius 的性格、net 的模型、search 的种子都改走私有发生器（`session/game.py` 的 `genius_style`/`net_model`/`search_player`/`build_ai` 增加 `rng=None`；`ai/smart_ai/brain.py` 存 `self.rng`）；竞技场与联赛显式传种子的路径不变。随新序列挪了两处钉值（`tests/test_smart_ai.py` 的边界 `>= 20`、`tests/test_replay.py` 的 12 局状态数 2084 → 2428）。
- **竞技场的边缘（原第 79、201 条）**：`ai/arena.py --game-seed` 的汇总说清建了什么（1 对队伍、单边）；`play_one` 的 setup 错误结果带上汇总要读的键（`aborted_by`/`crashed_pid`/`names`），建不出来的座位不再让汇总 KeyError，还把它想列的 setup 错误行藏住。
- **验收：** ai / tools / neural 三组门禁全绿（`tests.test_ci_tools`、`tests.test_ui_lobby`、`tests.test_arena`、`tests.test_replay`、`tests.test_session` 在内）。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 140、160、102、75、79、201 条。

### #201 — The online seats keep what they said across the edges (pending issues 154, 167, 170)

- **认输停住的服务器不再 KeyError（原第 154 条）**：会话在一场刚认输的对局上收尾时，读取座位名字的窗口放宽到落账之后（`net/server.py`）。
- **对局刚结束时断开的客户端不丢第二座位的战绩（原第 167 条）**：两个座位的名字保活到 Redis 落账之后（`net/server.py` 的收尾序列）。
- **报出对局之前的重赛不再被丢（原第 170 条）**：页面回到刚结束的对局、网关还没说出这是哪一局时点的重赛记下来，报出时补发（`app/web_server.py` 的 `_rematch_kept`）。
- **验收：** `tests.test_server_session`、`tests.test_web_server` 全绿。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 154、167、170 条。

### #186 — Docs accuracy sweep (pending issues 77, 78, 119, 131, 135, 147, 156, 193)

### #202 — What the seat may do is what the masks always said, and the sheet says so too (pending issues 111, 198)

- **换人校验只有一处答案（原第 111 条）**：座位校验与训练环境掩码不一致的两处收拢到 `engine/legality.py` 的 `may_send_in`——倒下的位换不了、场上的那位不能再选；会话的校验照它说（`engine/actions.py`）。
- **写了五个招式的队伍不再悄悄过关（原第 198 条）**：`data/teams.py` 的解析数 `- ` 行，超过四个招式明确报错（引擎按四个招式槽运作，多余的在打的时候用不上）；`read_set` 的九个正则补上 `r` 前缀。
- **验收：** `tests.test_engine_actions`、`tests.test_read_team`、`tests.test_team_text` 全绿。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 111、198 条。

### #200 — The battle window round: six display fixes across desktop and web (pending issues 146, 204, 99, 100, 142, 153, 118, 155; 152 and 141 closed as already fixed)

- **窄窗的提示放得下（原第 146、204 条）**：320 CSS px 的手机窗里，出招提示与开局提示按可用宽度换行缩排（`web/client.css`），最后一个字母不再伸出右缘。
- **九个名字取得到自己的小头像（原第 99 条）**：图标键名清洗进 `data/keys.py` 的 `icon_key`（点、撇号、冒号、百分号去掉，é 拼作 e）。
- **没有自己的图的形态退回物种的图（原第 100、142 条）**：`ui/battle_window.py` 的 `_sprite_file` 对带 `-` 的名字退回前一段（Gastrodon-East 退回 Gastrodon），场地图同一条路。
- **被打断的倒下补间把欠着的清场补上（原第 153 条）**：一拍中途换页/关窗时，倒下的 HP 条在其结束时清掉（`ui/battle_window.py` 记着欠账），场上不再留 `0.0%`。
- **一方输了、End 未到时不提前放开 Replay/Rematch（原第 118 条）**：`_battle_over` 的门。
- **第一条消息之前窗口说它在等什么（原第 155 条）**："Waiting for a match…" 进 `ui/format.py` 的措辞表，桌面与页面同源。
- **复核关条目（原第 152、141 条）**：开动画时的当场更新与换人位的样式在 master 上已修，不改代码，条目关闭。
- **验收：** desktop 与 web 两组门禁全绿；`check_docs` 0 断链。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删掉第 146、204、99、100、142、153、118、155 条，复核关闭第 152、141 条。

一轮 L0 纯文档清理，把八条"文档"类待修条目一次修掉，没有代码改动；`tools/check_docs.py` 全绿（34 个 Markdown 文件、869 条相对链接）。

- **77**：`docs/ai/SMART_AI.md` 不再把已撤销的第 12 条当成引擎偏差的例子，改为指向 `PENDING_ISSUES.md` 的"规则错误"一节（它引用的另一处 `ARCHITECTURE_PROPOSAL.md` 已不存在，无从修起）。
- **78**：`docs/plans/PROJECT_ANALYSIS.md` 标题下加"历史状态"横幅：写明它按重构前的代码写成，数值不再反映现状。
- **119**：`docs/agent_docs/ACCEPTANCE.md` 冒烟 1b 的预期改成基线真正报出的口径——"AI 内部错误为 0、打满上限的对局数与基线相同"，不再要求基线里不存在的 `undecided: none`。
- **131**：`docs/plans/BATTLE_ANIMATION.md` 与 `docs/README.md` 把阶段 B、C 记成已合并（PR #53/#59），勾掉对应的复选框并注上合并号。
- **135**：根 README 的对战窗口截图（`docs/assets/images/gui_cur.jpg`）按该条自己建议的办法用 `tools/ui_dump.py qt` 离屏重录：现在的大厅对战页（带精灵、动画三按钮、队伍卡），1130×744。
- **147**：`docs/plans/AI_EXPERIMENT_AUDIT_20261130.md` 五个指向仓库之外的相对链接改成反引号里的 `~/workspace/pokemon_experiments/...` 路径并加注（`check_docs` 不检查这类路径，已手工核对）。
- **156**：`docs/plans/STAGE4_SESSION.md` 3.4 节改准：线上走的是 JSON 一行一帧，元组到客户端那一头变成列表。
- **193**：`docs/agent_docs/ACCEPTANCE.md` 两处过时：已知崩溃列表里不再列已修的第 2 条（加注第 17 条仍开着），"四个对局驱动"改为两个。

`docs/PENDING_ISSUES.md` 删去这八条。

## 2026-12-31

### #180 — The battle log speaks English（原待修清单第 143 条）：所有格、its、解冻、开局一行

- **是什么：** 战报每一行都由 `session/log.py` 的 `BattleLog.translate` 拼出，宝可梦主人的所有格一直多一个空格（`"Satoshi 's Entei"`），四处把所有格代词写成 `it's`。修复：所有格贴上（`"Satoshi's Entei"`；拼好的整行把 `"'s"` 前的多余空格收掉，所有格开头的分支也贴上：`"Entei's type changed to Flying!"`、`"[Entei's +illusion]"`、裸座位也一样 `"Bob's field"`）；`lost`/`heal` 说 `its health`，中毒的消耗拼对并说 `its poison`，`+brn` 说 `its burn`；解冻说 `thawed out!`（原来是 `is out of frozen!`）；开局一行说主人的宝可梦（`X's Pokémon: A/B/C`，原来写 `pokemons`）。同函数里三处同类缺陷顺手修掉、在此披露：`was destoryed!` → `destroyed`、`illusion disappeard!` → `disappeared`、Unnerve 的 `makes the pokemons on field to nervous to eat berries!` → `makes the Pokémon on the field too nervous to eat berries!`（原第 144 条 `remove_type` 没有措辞仍开着，它要先修引擎一侧重复的 `add_type`，不在本 PR 范围）。
- **声明的连带：** `ai/arena.py` 的 `_USE` 与 `log_stats` 里两处按"名字 + 空格"认行的计数（`avoided the attack!` 记漏招、`fainted!` 记击倒）跟着新措辞走——条目点名了 `_USE`，两处计数是同一依赖，由钉住措辞的夹具找出；浪费回合的统计口径没变。
- **验收：** 新增 `tests/test_log_wording.py`（lib 组，6 条；修复前失败——条目自己的验证配方在旧树上打出的就是旧句子）；钉着战报措辞的九个测试模块更新（`test_beats`、`test_smart_ai`、`test_engine_events`、`test_engine_exit`、`test_engine_gastro_acid`、`test_engine_skill_swap`、`test_rules_fixes_r4a`、`test_rules_fixes_r8`、`test_web_server`，连同 `test_smart_ai`/`test_arena`/`test_engine_events` 复跑 100 条全绿）；录制的夹具带上声明的替换——规则语料的期望文件按正规流程从本树新录的记录重新合成（`equivalence.py record --scenarios` 607 局、`decided 22 / timeout 585` 与 master 上现录的同一分布，timeout 是脚本对局按设计的结局；再 `rule_corpus.py --expected` 合成），`tests.test_rules_corpus` 连 digest 全绿；`equivalence_threaded_game.json.gz`、`equivalence_ui_samples.json`、五个 presenter 夹具带同样的替换（`test_wire`、`test_session`、`test_ui_presenter` 随后全绿）；`tests/replay_new_format.pbr.gz` **有意保留旧措辞**——它是历史文件 `replay_old_format.pkl.gz` 的转换产物，转换不改写文字（它的三条用例钉的正是这一点）；`test_web_server` 89 条全绿（开局一行的 34 字截断夹具随新措辞挪了一位）。
- **文档：** [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 删去第 143 条；`CLAUDE.md` 的分组用例数按实测改对（多组的数字自上次更新后已漂移）。

## 2026-12-24

### #179 — A Choice lock is back at the first request after a Magic Room or an Embargo wears off (pending issue 210)

- **是什么：** 修复前，带着讲究道具的宝可梦出过一招，之后对方的 Magic Room（或 Embargo）上场：空间（封印）期间不锁（这是对的，照 Showdown），但散去以后的第一次请求四个招都能选，到那一回合末才锁回去——晚一个请求。原因：一只宝可梦下一回合的限制在回合末定（`engine/mon.py` 的 `finish_turn`），以前先问限制、最后才再问一次能力值；回合末的流开头问过一次能力值，但那时 Magic Room 还在（计数在流之后的 `Env.step` 里减），Embargo 也还在（计数在流里减），限制看到的道具是"没有生效"。现在 `finish_turn` 先问能力值（道具由此回到生效）再问限制，照 Showdown（`data/conditions.ts` 的 `choicelock` 每次请求时问 `pokemon.ignoringItem()`）：空间或封印一散，下一次请求就锁。这是 R8（#172）最后一次修正带出来的（#177 的复核记了这一处）。
- **修法：** `engine/mon.py` 的 `finish_turn`：末尾那次 `calc_stat(env)` 挪到问限制之前（Roost 结束的清理仍在它前面）。`calc_stat` 不抽数、不改状态，调用次数不变，留在宝可梦上的能力值不变。跟着早一个请求回来的是问"生效的道具"的三处：讲究道具的锁、讲究背心的限制（#178，同一个钩子点）、逃出包能不能换人。特性不在此列（散气来和走的时候 `Env.set_neutralizing_gas` 自己把场上两只的 `ability` 设好）。
- **声明的差异：** 魔法空间或封印于回合末到期时，场上带着讲究道具（出过招）、讲究背心（有变化招式）或逃出包（被困住）的宝可梦，紧接着的请求里锁、限制、能不能换人按道具已恢复生效算；此后整局不同（含结局）。这一回合里道具被拍落、被换走，或者空间、封印在这一回合里开始的，不变。全文见 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 的 R10 一节。
- **验收：** 新用例 [`../tests/test_rules_fixes_r10.py`](../tests/test_rules_fixes_r10.py) 7 条（4 条在 #178 的树上失败、3 条护栏），修复后全过；变异检查 **4/4** 全见。规则语料 607 局的期望不变。对最新基线（`~/workspace/pbe_equivalence/20261223_master_95d4ba1/stage5/`）逐局审计：9,141 局 17 局差异，与 #178 的审计逐局相同，本 PR 没有添一局（这套基线里 Magic Room 只在 12 局的记录里出现过、Embargo 一次也没有）；有差异的五份记录 `verify --known` 通过；面向客户端的 46 个样本全部相同。门禁：冒烟 5/5；八组全绿 ai 147 / engine 394 / rules 350 / lib 159 / tools 199+3 预期跳过 / neural 234 / desktop 449 / web 289（共 2,221 条，2,218 过、0 失败、0 错误）；`check_docs` 0 断链。
- **文档：** [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（R10 记录一节）、[`RULE_COVERAGE.md`](RULE_COVERAGE.md)（R10 行）、[`CLAUDE.md`](../CLAUDE.md)（"引擎"一条写明 `finish_turn` 的次序；规则组计数）。

### #178 — An Assault Vest keeps its holder from status moves (pending issue 211)

- **是什么：** 修复前，带着讲究背心的宝可梦照常选、照常用变化招式（守住、剧毒、强化一类）。原因：引擎里这件道具只有特防 ×1.5 一处（`stats` 钩子），"持有者只能选攻击招式"从来没有做，也不在任何一个未实现清单上（原 `PENDING_ISSUES.md` 第 211 条）。现在照 Pokémon Showdown 的实现（`data/items.ts` 的 `assaultvest.onDisableMove`）和神奇宝贝百科：持有者 Status 类的招式不能选，Me First 除外；四个招都是变化类时挣扎。读的是此刻生效的道具——Magic Room、Embargo、Klutz 之下没有限制，道具被拍落、被换走以后限制跟着道具走。不出字，不公告道具。
- **修法：** `engine/rules/item_query.py` 新增查询侧处理函数 `assault_vest_keeps_status_moves`，登记在 `may_switch_or_act`（讲究道具的锁所在的钩子点）；`engine/legality.py` 的 `move_limits` 道具那一行改成"道具有效就问"，"选过没有"挪进讲究道具的处理函数自己（讲究锁的行为不变，有护栏测试）。发招的结算不改。
- **声明的差异：** 带着背心、道具生效的宝可梦，变化招式不能选：掩码为 False（原因 `item`），`legal()` 说同一件事，交进来被校验拒绝，都是变化类时挣扎；照脚本的座位那一步交不出，随机座位和策略 AI（自己场上那只）的候选里少了这些招；此后整局不同。预置队伍里带背心的 77 只（74 个文件）配的都是攻击招式，这个限制碰不到它们。全文见 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 的 R9 一节。
- **验收：** 规则语料重录：607 局 6 局不同（全部在声明内）。对最新基线（`~/workspace/pbe_equivalence/20261223_master_95d4ba1/stage5/`）逐局审计：**9,141 局 17 局差异全部归因，0 未解释**，有差异的五份记录逐份 `verify --known` 通过；面向客户端的 46 个样本全部相同；策略 AI 另造 36 局专探，修复后带着背心的 969 个决策点里 0 次选变化招式（修复前 1,289 个里 495 次）。变异检查 **8/8** 全见。门禁：冒烟 5/5；八组全绿 ai 147 / engine 394 / rules 343 / lib 159 / tools 199+3 预期跳过 / neural 234 / desktop 449 / web 289（共 2,214 条，2,211 过、0 失败、0 错误）；`check_docs` 0 断链。新用例 [`../tests/test_rules_fixes_r9.py`](../tests/test_rules_fixes_r9.py) 11 条（9 条在修复前失败、2 条护栏）。
- **文档：** [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（R9 记录一节）、[`RULE_COVERAGE.md`](RULE_COVERAGE.md)（基准 R9、里程碑行、638 个登记处理函数、6.2 节一条注）、[`CLAUDE.md`](../CLAUDE.md)（规则组计数、R 系列）。

- #177：R8（#172）的记录补合入后的复核——24 份记录 4,903 局差异全部归因（原审计跑在最终修正之前、漏读 32 局、不含面向客户端的五份记录；证据另存在仓库外 `~/workspace/pbe_equivalence/20261224_audit_r8_master_95d4ba1/`）；`tests/test_rules_fixes_r8.py` 新增 2 条端到端测试（`TheChoiceLockFollowsTheItemInForce`），守住讲究道具的锁跟着此刻生效的道具走——#172 最后一次修正没写进 PR 的连带作用，在 R8 之前的树上失败、在最终代码上通过。

### #175 — Outgoing.add gives back the frame added once the kept window is full

- **是什么：** 修复前的症状：一局联机对局打到约 490 条消息、8 MiB 以后（按样本每帧约 17 KB 估），客户端收到的不再是新的消息，而是对局最开头的几行和"选首发"的那一问，之后的新消息一条也到不了。原因：`net/protocol.py` 的 `Outgoing.add` 给一帧编号、留下它，再把保留的窗口修剪到上限（`KEPT_FRAMES`、`KEPT_BYTES`），修剪的循环写的是 `number, cell = self.kept.popleft()`——把刚写好的那一帧的名字 `cell` 换成了淘汰掉的最旧一帧，所以从第一帧需要腾地方的那一帧起，`add` 交回的是被淘汰的帧；`net/server.py` 的三处（`send_message` 发对局的消息、同一函数里状态写不出来时那条不带状态的结束帧、`_outcome_told` 补发的结束帧）照旧把它写进套接字，新帧编了号、留在窗口里，却没有发出去。自 #92（`8505f45`，2026-12-10，保留窗口就是那一次加的）就在，和规则引擎无关（#172 之后样本 `opening_moves_switch` 从 42 回合 / 352 条变成 58 回合 / 516 条，才越过了窗口）。窗口以内的对局一直是好的；人机对战（`/ws/pve`）不经过 `Outgoing`，不受影响。修复：循环用另一个名字（`gone`），`add` 交回加进去的那一帧；留下什么、淘汰什么都没变，回来补帧的客户端（`since`）照旧。
- **验收：** 回归测试 `tests/test_net_protocol.py` 的 `WhatTheServerKeepsTests.test_add_gives_back_the_frame_added_even_when_it_made_room`（新增 1 条；修复前失败：按帧数和按字节两种上限，第 4 帧起交回的是第 1、2、3 帧；修复后通过）。lib / tools / web 三组 647 条：644 过、0 失败、0 错误、3 条预期跳过（`test_ui_dump.PageDumpTests`）；`tools/wire.py online` 的九个样本在修复后的树上录两遍，两遍相同 9/9、与 `ui` 记录相同 9/9、重放校验通过——修复前九个里有三个越过窗口（`opening_moves_switch`、`reconnect_answered`、`reconnect_asked`，各 8.75 MB 一座）录不出来（exit 2：`Satoshi is asked for a 2, the script of its seat has a turn here`），窗口以内的六个样本修复前后逐帧相同（6/6）；冒烟 1a、1b 通过。没有在真机上打过一局越过窗口的联机对局（录线工具的座位是经真的服务器、套接字和 `Messages` 读流的）。合入后重录完整的 `stage5/` 基线（`20261223_master_95d4ba1` 那套缺 `online/`，就是这个缺陷）。
- **文档：** [`ONLINE_PROTOCOL.md`](ONLINE_PROTOCOL.md) 第 1 节上限表下面补一句实测（长对局会越过窗口：58 回合的样本每座 516 帧、8.75 MB；越过只是最旧的帧不再留给回来的客户端，连着的座位照旧收到每一帧）。表里写的窗口行为（最旧的先丢、序号照旧往后数）从这次修复起才成立。

## 2026-12-23

### #174 — ci: 钉住 PyQt5 5.15.11——上游 5.15.12（2026-12-22）弄坏 offscreen 平台插件，Qt 三组全红

- **是什么：** 外部故障，仓库代码没坏：PyQt5 5.15.12 于 2026-12-22 18:05Z 发上 PyPI，仓库两处安装（`requirements.txt` 的 `>=5.15.0`、CI torch profile 的裸 `PyQt5`）都不锁版，那之后的每个 CI run 都装到它——建 `QApplication` 时 offscreen 平台插件找不到（`Could not find the Qt platform plugin "offscreen"`，SIGABRT 134，desktop/tools 另有段错误 139），desktop / tools / web 三个 Qt 组在所有分支上挂，master 自己 2026-12-22T23:28Z 的定时 run 也是红。两处安装都钉回已知好的 **5.15.11**（与 `PyQt5-Qt5` 5.15.19 搭配，本仓库 2026-12-02 验证过、12-22 16:22Z CI 还在用的组合），`requirements.txt` 附原因注释；上游弄清之前不解除。
- **验收：** 时间线证据钉死机制（最后全绿 2026-12-22T16:22Z → PyPI 发布 18:05Z → 第一次红 23:28Z；只导入不建 `QApplication` 的 neural 组幸免，旁证）；本 PR 自身 CI 的 desktop / tools / web 三组跑绿即为回归验证。
- **文档：** 无（`requirements.txt` 的注释即说明）。

### #173 — feat(web): 对战窗口第 3 轮——天气盖满房间、等比缩略图、血条让位、余烬横幅居中、mega 放完动画再切形态

- **是什么：** 用户 2026-12-22 的五条，全部在网页端；手机版面到像素不动（主题只添颜色字体的"桌面专用"规则保持，`ArenaThemeTests` 守着）。①宽比例屏幕上沙暴、冰雹、雨和地形染色只盖画布中间——开着动画时画布现在就是整间房（场景图、天气层、地形颜色都画满房间，镜头推近时场景放大到盖住为止），关动画时地形纱原来只染房间两边（被不透明画布挡着），现在整间房一样。②对方名册缩略图原来被拉到卡的框上（1672×941 上 83×52、1024 宽上 29×52）——现在等比、正中画成方形（`object-fit: contain`），手机上的方卡照旧。③满血的血条站在百分比底下——主题把数字实际占的宽度写在血条轨道上（`data-hp-room`，`web/arena.js` 的 `barRoom`），血条从轨道宽里扣掉它；48 块主题名牌里 18 块的血条变短，其余 30 块与原版全部逐像素照旧。④余烬桌面：`_fit_field` 把横幅（50 高、连边距 68）算进扣掉的高度，房间底边离 "Moves" 标题 8 像素以上（四个桌面尺寸量到 8.1–8.7；原待修第 205 条关闭），横幅里两边的名字各自站在半区的中间（此前靠左）；代价是余烬桌面场地小一圈（1672×941 缩放 1.281→1.21），黑曜、原版不变。⑤Mega 进化在效果片段放完的那一刻才换成 Mega 的样子（此前片段一开始精灵图和名字就换了）：`ui/beats.py` 的 `Director.feed` 把 `mega` 这一步的开始、命中两个提示点定成事件报出来时的样子，`ui/fx_plan.py` 和 `web/fx.js` 的 `plan` 把结束提示点放在片段放完的那一刻；页面另等画布放完片段才设窗口（`web/fx.js` 的 `_asOver`），接手这一拍时先预热精灵图（`_warm`）。
- **验收：** 每条改前/改后成对截图与量到的数（证据在轮次工作区、仓库外的 `round3_evidence/`，无头 Chromium）；手机（360×800 / 320×640 / 915×412 / 800×360）与超宽屏（1920×1080 / 2560×1440）整页回归，最后一处改动之后的两遍整局回归（六尺寸 × 三观感）；320×640 开局提示语伸出右缘 14 像素为改前已有的既有问题（待修 204，未动）。`tests.test_web_client_js` + `tests.test_beats` + `tests.test_ui_fx_plan` + `tests.test_ui_fx` + `tests.test_web_server` + `tests.test_equivalence` **370 条全绿**（0 失败、0 错误、0 跳过）。
- **文档：** [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 2 节（十一个脚本）、第 4 节五条、第 6 节验证记录；[`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) 的 `transform` 行记了 mega 的切换时机。

### #172 — fix(engine): R8 回合末合并为一条按全场速度排序的流；Magic Guard 静默于一切非直接伤害

- **是什么：** 用户 2026-12-22 第 6 条的两点。①回合末以前是 0 号座位整段、再 1 号座位整段（许愿在 `Env.step` 里、预知未来在两段之后），同一回合末双方判定谁先谁后没有统一的说法（用户的例子：Tapu Lele 快于 Reuniclus，沙暴却先判 Reuniclus）。现在回合末的全部判定合并成 `Utils.residuals` 里的一条流，每一处各站官方的位置——天气 → 预知未来 → 许愿 → 场地回复/毒疗/剩饭 → 水之环 → 扎根 → 寄生种子 → 中毒/剧毒 → 灼伤 → 噩梦 → 怨念 → 束缚 → 计数状态 → 宝珠 → 特性最后（蜕皮从最前挪到最后）——同一位置按全场速度排、同速抛一次硬币（一只已倒下时不抛）；中途倒下不再回到流的头部。`mon.end_turn` 拆成 15 个 `end_turn_*` 规则函数，由 `end_turn_one` 驱动。②Magic Guard 对一切非直接伤害既不掉血也不出字（以前是掉了字不掉血）：沙暴/冰雹、毒/剧毒、灼伤、噩梦、怨念、束缚、一般反伤、飞踢系落空砸地；剧毒计数照常上涨；寄生种子的吸取方照旧拿不到回复，挣扎的反伤照旧落地。**混乱自伤照常落地**：Showdown 把它按伪招式结算、神奇宝贝百科写明 "Magic Guard does not prevent confusion damage"，两份权威一致；与用户"无视一切"的字面相反，已在 PR 里单列请用户确认。③顺带修一个真崩溃（镜像局测试抓出）：AI 假设世界里回合中被强制替换的宝可梦没有留存的能力值，回合末 `quicker_of` 抛 `AttributeError`；流的头部现在对两只在场者都 `calc_stat`。
- **声明的差异：** A1 次序互换（双方行互换或同一只的两处互换；连带缺口不大时第二口不再出字、对方道具可能不再被公告）、A2 许愿挪到异常扣血之前、A3 预知未来一击落在回复之前、A4 蜕皮挪到扣血之后、B1 免疫的伤害不再出字、C 同速硬币（新的一次抽数，之后整局随机数后移）、D 抽数次序表、E AI 随对局/硬币/假设世界结算而变。全文见 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 的 R8 一节。
- **验收：** 规则语料重录为新真相：607 局 45 局不同（39 硬币位移 + 6 规则变化，全部逐抽追过、全在声明内）；对旧基线（`~/workspace/pbe_equivalence/20261215_master_d413e97/stage6/`）三方重放审计（修复前树 / 无硬币变体 / 新树）**4,886 局差异全部归因，0 未解释**；变异检查 **39/39** 全见；真 flaky 一条（同速双 Magikarp 的许愿测试，新鲜进程 6/16 失败）钉住，engine+rules 全组新进程 ×4 清扫无其他。门禁：冒烟 5/5，八组全绿 ai 147 / engine 394 / rules 330 / lib 158 / tools 199+3 预期跳过 / neural 234 / desktop 448 / web 258，`check_docs` 0 断链。新用例 [`../tests/test_rules_fixes_r8.py`](../tests/test_rules_fixes_r8.py) 11 条守住流次序与静默；`equivalence_threaded_game.json.gz` 走线上路径重录，forced_by_foe / hazard_faint / timeout 三个场景种子重选（7 / 75 / 10）。
- **文档：** [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（§2.5 旧次序标注为 R8 前、§2.6 抽数表、R8 记录一节）、[`RULE_COVERAGE.md`](RULE_COVERAGE.md)（基准 R8、里程碑行、637 个登记处理函数）、[`CLAUDE.md`](../CLAUDE.md)（规则组计数、R 系列）。

## 2026-12-21

### #171 — fix(web): 片段和宝可梦球跟着场地大小画；主题的名册不再翻战报

- **是什么：** 用户两点的跟进。①片段的贴图按固定的 `EFFECT_SCALE`（1.4×）画，不跟场地：竖屏的绘图空间只有 342 宽（桌面 598），一张贴图照桌面原大画出、占了大半个场地（用户的意见：竖屏动画太大）。倍数现在跟着场地的宽走（`ui/fx_plan.py` 的 `effect_scale`、`web/fx.js` 的 `effectScale`，600 为桌面基准），出场的宝可梦球——半径、抛物线、放出的白圈、收回的光束和 `draw_ball` 的几条固定线宽（球的 dict 多带一个比例 `k`）——和没有片段时客户端自己画的冲击圈（两端的 `burst()` 加 `k` 参数）同一比例；照片段 poses 精灵的那一格仍走精灵自己的缩放，精灵大小不变。两处声明的差异：桌面画布量出来 598 宽，桌面片段比改前小 0.33%；镜头的抖动和推近不随场地缩（几像素的屏幕效果，缩了反而看不见）。②手机上黑曜、余烬把对方的队伍面板装在最近几行战报的条里，条上任何一处的点击都翻开整个战报的抽纸——点缩略图也翻。面板现在把自己的点击拦下（`web/arena.js` 的 `foe_box` 不让它冒泡），条的标题行和最近几行照旧翻；原版没有这个面板，桌面尺寸上面板站在整个战报的头上、那里本来就没有开抽纸的处理器，都不变。
- **验收：** 无头 Chromium：竖屏 360×800 黑曜动画开着，画布量到 342×142、`PBE.fx.effectScale(342)`=0.798（改前固定 1.4），改前/改后出场的同拍截图（球明显变小、贴图的大白圈消失）；横屏 915×412 画布 598.0 宽、比例 1.3953 对 1.4（声明内），改前/改后桌面截图对照界面没动；名册的触发点改前五处全开抽纸、改后只有条的标题和行开（改前/改后各一组截图），页面无报错。`tests.test_web_client_js` + `tests.test_ui_fx_plan` + `tests.test_ui_fx` **170 条全绿**（0 失败、0 错误、0 跳过），新用例三条：`effect_scale`/`effectScale` 两端口账与片段随场地的比例（342 对 600，球的半径与 `k`）、名册的点击不再翻战报（假页面有了会冒泡、会被 `stopPropagation` 拦下的点击；手搭的 `Stage` 补了 `stage.w`——cel 现在读它）。
- **文档：** [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节两条（片段随场地的大小、名册不触发战报），第 6 节记了这轮的验证。

### #170 — fix(web): 对战窗口手机侧的四处跟进

- **是什么：** 用户四点意见的手机侧收尾（接 #169 的手机排法）：①最近几行战报只装当前回合——上一回合的行在新回合的第一行战报来了就清掉，不在回合分隔线处清（那样正在选招时栏是空的）；整个战报照旧一点 "Full log" 就有（`battle.js` 的 `_live_add`/`_append_battle_log_line`，桌面没有这一条）。②竖屏两边对角——对手右上（名牌左、精灵右），我方左下（精灵左、名牌右），和横屏一个朝向（`client.css` 竖屏 `#field` 格子的 `#myPivot`/`#myInfo` 格位互换）。③竖屏名牌上的能力标记放不下就折行，小牌一枚不少，不再缩成带省略号的灰牌；横屏开着动画时名牌是画布画的，照旧一行（`battle.js` 的 `_set_tokens_label` 在竖屏不再量宽退让，`web/format.js` 的 `tokensHtml` 加 `breaks` 用可断行的空格连接；`client.css`/`arena.css` 把竖屏名牌列从 `minmax(150px, auto)` 钉成 `150px`——折行的宽度会把 auto 列撑到 282，把精灵挤没，量出来的）。④精灵站在地面上，不悬空——竖屏压到格子底边差几像素，横屏画布照同一条线画（600×370 场地上我方 342、对方 232）：`ui/fx_plan.py` 新的 `FEET_INSETS`/`feet_of`/`place_of`，`web/fx.js` 的 `Stage` 照它算，`client.css` 竖屏 `.pivot` 底对齐；桌面不改（主题的场景和光环是照"精灵居中"调的，落脚线一铺就错位——`PENDING_ISSUES` 206）。桌面尺寸的原版、关动画的横屏也照旧居中，同条登记。
- **验收：** 无头 Chromium 竖屏 360×800 / 320×640、横屏 800×360 / 915×412，原版+黑曜+余烬，开/关动画，各开一局打几招；整局打完（竖屏第 21 回合 Victory、横屏第 32 回合，Rematch 行放得下）；七枚能力标记塞进名牌（竖屏在 150 里折三行，桌面照旧一行退让）。桌面 1672×941 对基线 `80d5438` 的导出逐元素比计算样式：差异全是对局状态噪声，样式规则零不同（本轮每条改动都挂在手机布局或竖屏的紧凑排法上）。`tests.test_web_client_js` + `tests.test_web_server` + `tests.test_ui_fx_plan` + `tests.test_ui_fx` + `tests.test_ui_client` **312 条全绿**（0 失败、0 错误、0 跳过），新用例六条：战报条跟着回合走（分隔线不空栏）、名牌折行（竖屏折、桌面退让）、落脚线两端口账（`feet_of`/`place_of` 逐点相同、脚够到地面、桌面保持正中）。
- **顺带登记（[`PENDING_ISSUES.md`](PENDING_ISSUES.md) 204–207，均为披露后用户未答复或本轮界定的范围）：** 320 宽竖屏开局的提示出窗 14 像素（原版自己，#169 轮发现）；余烬桌面 "Moves" 标题被房间压 18 像素（#169 轮发现，两个修法待用户定）；落脚线未铺到的桌面三处（桌面原版开/关动画、桌面开主题、横屏关动画）；主题桌面关动画时房间中间露原版场地图（#169 轮发现）。
- **文档：** [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节的手机布局一条重写（四点并入），第 6 节记了这轮的验证；第 7 节补落脚线的三处。

### #169 — feat(web): 对战窗口的竞技场主题（黑曜、余烬，和原版三选一）

- **是什么、怎么用：** 网页对战窗口的一层界面皮肤，照用户给的 `Arena_UI_Implementation` v2 实现包做（两张目标截图 1672×941 是对账标准，仓库不收；场景图 `web/skins/*.webp` 进仓库）。原版、黑曜（Obsidian）、余烬（Ember）三选一：选择在大厅顶栏右端的三枚按钮（顶栏窄于 380 时并成一枚菜单钮），手机的对局页在窗口工具栏里的一枚小圆点钮（原版下也在，不然手机上的对局选不了主题）；选择记在浏览器的本地存储（`Pokemon_Battle_Env/lobby/skin`），原版时页面和原来一样，对局进行中切换也只是把窗口重排一次，不碰对局。只有网页有；桌面的 PyQt 窗口没有这一层（两边有意不一样）。
- **桌面尺寸上：** 大厅的头部并入开着那扇窗口的工具栏、合成设计的那一条顶栏（`dock`，头部搬进工具栏，不是工具栏搬进头部）；场地的房间画成素材里那一幕（画布盖房间正中，`cover()` 和 `object-fit: cover` 是同一套裁法，房间和画布是同一张画），两只宝可梦和名牌按画布自己的像素平移到场景的两个光环上；对局中持续的地形画布不再画，整间房铺一层它的颜色、脚下画圈；对方的六只挪到战报顶上的面板里；余烬的两边名字和回合是场地上方的连续横幅、大厅的导航进对局自己的菜单，黑曜的侧栏是设计的那条窄图标栏。
- **手机上（同一轮的第二遍）：** 窗口是原版自己的布局，到像素——工具栏、场地、名牌、招式卡、队伍卡和两处战报的每一处大小都还是 `client.css` 的，主题只添颜色、字体和卡片的小形状（黑曜的切角、余烬的圆角）；`arena.css` 里凡给窗口部件定大小的规则都写明是桌面的，一条单测逐规则守着（首版把桌面的尺寸带上了手机，出过余烬队伍卡过高、名字被截、"More" 被挤出窗口、名牌被挤到场地上沿的毛病）。对方队伍的面板在手机上站在最近几行战报的头上（竖屏标题加六个 36 的小方格、横屏一行）；地形照旧由画布画；竖屏最近几行战报最矮 130（原版 66，320×640 上窗口因此多滚 64 像素）。
- **实现：** `web/arena.js`（678 行，铺上撤下、选择器、dock、横幅、名牌、地形三问 `soft`/`field`/`ground`）、`web/arena.css`（1,059 行，361 条规则每条点名主题或选择器自己的类）、`web/skins/`；十一个钩子（`battle.js` 4、`app.js` 1、`lobby.js` 1、`fx.js` 5）都先问 `PBE.arena`；`app/web_server.py` 加 1 行把 `web/skins/` 送给页面。
- **验收（L2）：** `tests.test_web_client_js` + `tests.test_web_server` + `tests.test_ui_fx_plan` **206 条全绿**（0 失败、0 错误、0 跳过；`ArenaThemeTests` 16 条，本轮新加 5 条：对方的队伍面板跟着屏幕走、场上状态的空牌只读原版自己的记号、选择器的菜单只关一次、余烬菜单里的导航只在桌面上、桌面尺寸的规则不出桌面而手机保持原版布局）。无头 Chromium 手机七尺寸（360×800、412×915、320×640、800×360、915×412、667×375、568×320）× 三观感：工具栏、场地、招式卡、队伍卡的位置和大小与原版逐项相同，无横向溢出、无页面报错；对局中换主题两个方向、Mega/Z、地形、整个战报的抽纸、菜单、打完一局、大厅各页都走过。桌面四尺寸与上一交付副本逐元素比计算样式：黑曜 0 差异，余烬只差名牌（字号 14→18、圆角 8→10，设计里的大小，首版两条规则误触桌面）。
- **声明的差异和已知问题（详见 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 7 节）：** 余烬在桌面尺寸上，场地上方的横幅（68 高）没有算进场地的缩放，高度说了算的屏幕上（1672×941）房间的底边压住 "Moves" 标题 18 像素——两个修法（缩放把它算进去 / 收矮余烬的招式卡）等用户定；桌面关掉 Animate 时场地中间还是原版自己那张场地图（精灵和名牌已按场景挪好）；战报的语义色未做，"认输"字样和倒下的 FNT 在黑曜底色上对比度 3.8–4.4:1；品牌字样保留 "Pokémon Battle Env"；HP 条颜色随引擎 `hp_rgb`；真机、Firefox 和 Safari 上没有看过。
- **文档：** [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 2 节（入口）、第 4 节（主题的有意不同）、第 6 节（这轮的验证记录）、第 7 节（没有做的）；[`CLAUDE.md`](../CLAUDE.md) 架构一节的主题一句。

## 2026-12-18

### #168 — fix(web): the phone log sheet keeps its head (and its Close) on the screen

- **修复前（用户 2026-12-18 手机端报告）：** 手机竖屏把整个战报打开后，整屏都是战报、没有回到对战的出口。战报抽纸的高度写的是 `height: min(76dvh, 620px)`——不认识动态视口单位 `dvh` 的手机内核（微信 X5、旧 Android WebView 等）把这一整条声明丢掉，抽纸失去高度上限，随战报内容向上长到超出屏幕：表头连同右上角的 Close 被顶出屏幕上方，抽纸又把遮罩全部盖住——对局打得越久（战报越长）点开越必现。新一点的内核（`vh` 及以上）不受影响，所以此前没暴露。
- **修复：** 抽纸的高度给两行——先 `height: min(76vh, 620px)` 兜底（`vh` 到处都认识），再 `height: min(76dvh, 620px)`（认 `dvh` 的浏览器用它收得贴一点）。表头连同 Close 从此总在屏内；认 `dvh` 的浏览器行为不变。
- **验证：** 无头 Chromium 移动仿真（iPhone 13 / Pixel 7 竖屏、iPhone 13 横屏、iPad）：抽纸打开后 Close 都在屏内、点它关掉（改动前后一致）；服务器送出的 `client.css` 确认两行都在（旧内核按级联落到 `vh` 兜底行）。桌面布局的战报是常驻右栏，无抽纸，不受影响。

### #167 — fix(ui): a move's animation stays on the target when the phone's line is clamped

- **症状：** 手机竖屏上，对手宝可梦会出现“两只一样的重复显示”：命中它的招式动画（如精神强念）播放时，场上有两个完整的对手轮廓叠在一起，且整体偏离它的名牌。
- **原因：** 竖屏布局里双方宝可梦同一列（x 相同），`mapper` 的最小距离钳制（`|dx|<64` 时 `sx=±64/256`，为了让 clip 的画面“保持长度、不折叠”）以使用者一侧为锚——目标宝可梦的 cel 被整体画到真实位置右侧 64px 处（实测 cel [326,35] 对位置 [262,35]）。动画播放期间该对手由 clip 接管绘制（常态绘制被抑制），“本体 + 素材自带的光环副本（同心放大至 160%、半透明紫染，素材本意）”整体悬到场地右缘，光环的右半被画布裁掉，剩下的不对称轮廓读作“第二只对手”。桌面端 dx 大、钳制不触发，同一段动画正常。
- **修复后：** 被钳制的轴上，目标的 cel（pattern −2）改为按目标自己的位置取值（与 `home` 变体同一语义），其余输出逐点不变：桌面端可证零变化（不钳制时新分支不触发）；竖屏实测目标 cel 偏移 64 → 0，光环围绕目标本身绘制。`web/fx.js` 与 `ui/fx_plan.py`（桌面播放器同一钳制，窄窗口同样触发）两端同步。
- **回归测试：** `tests/test_ui_fx_plan.py` 的 `test_the_clamped_line_leaves_the_target_on_its_place`——竖屏钳制轴上目标 cel 落在目标位置且自身偏移保留、桌面无钳制时挤压不变，同一批用例两端 node 对账；改动前该用例失败（原实现给出 [326,35] / [264,232]）。

### #166 — feat(session): the archive's best models are computer opponents

- **内容：** 训练线三类最优模型成为对局里的电脑对手（[`docs/ai/DNN_AI.md`](ai/DNN_AI.md) 第 24/25/28 节；模型库检出着才在列表里，和 `net` 一致）：
  - `net`（裸策略）：改从模型库**默认系列**取——默认系列这一轮换到 **`b2`**（用户 2026-12-18 的裁定：级别 `net` 打归档里最强的裸策略；原默认 `newx16` 留作第 5 步的记录，PBE_models [#3](https://github.com/Rinascere0/PBE_models/pull/3) 随本 PR 的指针一并进），每局随机取 `b2_s0..s4` 之一，同 `genius` 每局随机取性格。
  - `search`（1-ply 搜索）：线里独立确认的部署默认 **`k4s2_b2`**（4 候选 × 2 采样 × 价值网估叶）；每局随机取一套 `b2_s<k>` + 同种子的 `value_s<k>`（`session/game.py` 的 `search_player`，`gallery.seeds(series)` 报系列持有的种子）。
  - `qsearch`（2-ply 搜索）：高强度档 **`q2ply`**（top2 2 / k2 2 / s2 1），同一套配对。
- **界面：** 对战设置对话框的“AI 对手”各多一项 Net / Search / QSearch，名字与说明在 `ui/dialogs/team_selection.py` 的三张表里；网页经 `/api/config` 拿同一份（`ai_levels`/`ai_names`/`ai_notes`），页面侧无需另改。
- **验收（L1，动了对局入口和模型库默认）：** 全套 **2,133 条：2,125 通过、0 失败归本改动**、8 处失败为桌面/网页组子模块未检出的环境性失败（未改动 master 上逐一同败归因）、67 条跳过；`tests/test_rl_gallery.py`（无库时新级别照“不在”报错、有库时类型/knobs/归档路径/同种子配对逐项守住）、`tests/test_tiers.py`（两个搜索级别逐分级接队伍）、`tests/test_ui_setup.py`（对话框选项与全级别可构造）、`tests/test_engine_rng.py`（`search_player` 的抽取登记）；`check_docs` 通过。竞技场冒烟：`search` 级别的选手对 SmartPlayer 真局 0 内部错误、约 50 ms/决策（载下口径）。
- **声明的差异：** `net` 抽的是 `b2_s<k>`（不再 `newx16_s<k>`——这就是本轮的目的）；`search`/`qsearch` 是新增对手级别。要复现某张网络的旧对局，照旧用 `net-<名字>` 或 `search:`/`qsearch:` 座位指定。
- **顺带更正（同一段文字里的旧数，一并改掉）：** 根 [`README.md`](../README.md) 把模型库写成“12 个网络、91 MB”和“167 MB”，是加 `b2` 系列（#132）之前的数，照 `models.json` 更正为 27 个网络、204 MB；级别表加上 `search`、`qsearch` 两行；结尾一句“最好的网络对教师 49.5、分不出高下”是第 5 步的结论，改写成现状（`b2` 约 58 / 51，搜索 68 / 58，2-ply 69–70 / 60；对策略 AI / 对 Genius）。桌面端离屏实测：7 个等级都在下拉里，三条新说明完整放得下。

## 2026-12-17

### #165 — PokeShark in the lobby: three more modes; the submodule at PokeShark #38

**大厅里的 PokeShark 带到它仓库的 master `52e0d4a`（#36–#38），并跟进它改掉的两个被宿主测试钉着的字。** 宿主自己的界面、引擎、AI、联机协议不变。

- **子模块** `games/pokeshark`：`f490711` → `52e0d4a`（PokeShark master）。带进来的三个模式：
  - **八人身份局**（#36）：一主二忠四反一内，身份可选或随机发，主公体力上限多一并先出牌。
  - **斗地主**（#37，取代力敌双雄——用户裁定替换而不是新增）：随机发 1 地主 2 农民、全都公开，地主先出并持【飞扬】【跋扈】，农民阵亡时另一名回 1 点体力或摸两张牌。游戏仓库为此按声明重录了它的两份语料。
  - **欢乐成双 2v2**（#38）：一号位和四号位一伙、二号位和三号位一伙，队伍公开；四号位初始五张牌且首轮拥有【飞扬】，一号位首轮少摸一张；搭档阵亡时另一名摸一张牌。
- **测试钉子**（`tests/test_web_server.py`）：开局表单的模式列表由三个改成五个（多出 `happy_pair`、`eight_player_identity`）；在没有身份的模式里选身份被拒的话，从「`an identity is chosen in five_player_identity only`」改成「`an identity is chosen in an identity game only`」（游戏 #36 把这一句从写死五人局改成按模式数据判）。
- **声明的差异：** 大厅里 PokeShark 的开局页多出三个模式，选它们开的局按游戏仓库的新规则打；上述拒绝消息里的一句话变了。
- **验收（L1）：** 依赖 `games/pokeshark` 的两个测试分组 `desktop`、`web`（18 个模块）在本分支的树上 **706 条全过、0 失败、0 错误、0 跳过**（193 s，机器默认字体环境，同 CI）。带着游戏页面测试用的字体文件（`FONTCONFIG_FILE`）再跑时，宿主自己的 4 条几何钉子（`test_ui_lobby` 的标签条、`test_ui_setup` 的下拉框高度与状态行芯片）差 1–2 像素：那是游戏仓库门禁用的环境，不是宿主的。
- **没做的：** 真机。PokeShark #39（土地云头像用灵兽形态的图）当时尚未合入，不在本次指针里，合入后要再提一次指针。

### #162 — A pivot whose hit ended the battle does not switch its user out

- **修复前的症状：** U-turn 等后攻换人的招式把对方最后一只宝可梦打倒时，对局已经分出胜负，引擎仍向出招一方的座位要补位换人，并把这次换人做掉，然后才在回合末判负：战报里"游戏已结束"之后跟着一次没有意义的换上/换下。
- **原因：** `Utils._pivot_switch` 只看使用者自己是否还活着（倒了才不换），不看对方一侧是否已经全倒。
- **修复后的行为：** 这一击把对方一侧打到全倒时，对局先分胜负：使用者留在场上，不再要补位、不再换人；胜负照旧在回合末由 `Utils.check_switch` 判定并宣布。对方一侧还有宝可梦时，换人照旧。Baton Pass、Parting Shot 本身不造成伤害，走同一处出口，行为不受影响；Dragon Tail / Circle Throw（`target.alive` 挡住）与 Eject Button / Red Card（持有者存活才触发）原本就不触发，未改。
- **回归测试：** 新模块 `tests/test_rules_pivot_battle_end.py`（登记进 `tools/test_groups.py` 的 `rules` 组）：U-turn 打倒对方最后一只→使用者留下、`flow.done`；对方还有替补→照旧换上；Volt Switch 打倒对方最后一只→使用者留下。三条在 `5135d88` 上失败，随本修复通过。
- **验收（L1，动了引擎）：** `tests.test_rules_settle_moves` + `tests.test_rules_fixes_41`（14）、`tests.test_engine_turn`（86）、`tests.test_engine_exit`（5）、`tests.test_battle_steps`（15）全绿；`tests.test_rules_corpus`（607 局规则语料）原样通过——语料里没有这一情形的对局，无差异、不重录；`tests.test_session`（39）与 `tests.test_equivalence`（71）的录像对照全绿；`tests.test_genius_ai`（37）、`tests.test_smart_ai`（61）全绿。冒烟 1a（随机 500 局）：`Illegal actions the environment had to replace: 0`、重放 20/20 一致；冒烟 2a（SmartPlayer vs AlphaPlayer 8 局）：`undecided: none`、`AI internal errors: 0`。Python 3.12.3（`~/workspace/poke_envs/py312`）。
- **声明的差异：** 一处规则变化——决定胜负的那一击不再触发其后的换人效果（本修复要修的行为），其余对局结果与 607 局语料逐局相同。

### #164 — fix(search): the leaf reads the round the turn leaves the battle in

- **修复前：** 搜索选手（[`docs/ai/DNN_AI.md`](ai/DNN_AI.md) 第 25 节）在假设世界里回放候选 × 回应时，投影读到的轮次是错的。假设世界是整个搜索共享的一个 `SimGame`，而引擎的回合流程在每个回放回合末把它的轮数 +1（`TurnFlow._replacements`），所以投影读到的是"这一决策已经回放了几回合"，不是对局的轮次：对方的回应视图恒读到 0，一片叶子读到的是它自己的重放序号（同一决策的叶子互相说不在同一天），第 2 层（`qsearch:`）的对手视图读到层-1 的重放总数、叶子接着往下数。轮次经 `observe` 的 `'round'` 进编码器的特征 1682（`min(round,200)*0.005`）——这一处特征对搜索的每一次投影都是伪的。
- **原因与修复：** 搜索路径上 `game.Round` 的读者只有 `observe` 一处（记忆数 'round' 事件不看值、`Told.note` 不存它们）。语义现在一处说清（`ai/neural/search.py` 的 `_sim_round`：每个投影先把共享世界设到该点座位会看到的轮次），五个投影点各设一次——对方的回应读决策所在的轮，叶子读决策的下一轮，第 2 层的视图和叶子读再往后一、两轮（`ai/neural/search2.py`）。
- **证据：** 固定轨迹探针（未训练小网、预设队、种子固定，`qsearch:` 与 `search:` 双座位）：修复前伪影坐实（对手视图 0、同一决策的叶子轮次互不一致、层-2 视图 = 重放总数），修复后五处全部读真实轮次（R / R+1 / R+1 / R+2，逐行均匀成立）。守住它的回归测试：`tests/test_search_leaf_round.py` 3 条（登记 `neural` 组；跨 30/37 轮的对局上断言到每一片叶子）。
- **声明的差异（行为影响，配对回归单独记录）：** 搜索决策可能因轮次特征而变。现部署的 `q2ply` 预设在两棵树上打同一批对局（master 对本分支，五种子 × 200 对 × {Smart, Genius}，共 8,000 局，逐局配对）：配对分差（胜 +1/负 −1/超时 0）Smart **−0.006 [−0.035, +0.023]**、Genius **−0.002 [−0.032, +0.029]**，双双跨零——没有可验证的对局行为变化；两臂零搜索错误，改判次数 45,901 → 44,984（约 −2%，决策确实动了一点）。读数与如实注记（现行部署网是在带伪影的叶子上训出来的，这批对局读不出训练/部署的分布差）记在 [`docs/ai/DNN_AI.md`](ai/DNN_AI.md) 第 28 节。
- **验收（L2）：** 全套 2,129 条：2,121 通过、0 失败归本改动、8 处失败为桌面/网页组的子模块未检出环境性失败（未改动的 master 上逐一同败对照归因）、67 条跳过；`test_search2` 8/8、`test_rl_search` 11/11、新 3 条全绿；`check_docs` 841 链接 OK。

## 2026-12-16

### #161 — chore(stage6f): the wrap-up — main/ and the root shells are gone, the docs point at the new homes

- **内容：** 阶段 6 第六批（[`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md) 6f，收口）：
  - 删根目录薄壳 `run.py` / `serve.py`（用户 2026-12-16 拍板，照方案原案）与 `main/__init__.py`（`main/` 目录就此删除）。入口只剩 `python -m app` / `pbe` / `pbe-serve`；`app/run.py` 的 USAGE 改为 `usage: python -m app [--menu]`。
  - 两处按路径启动服务器的测试（`tests/test_web_server.py` 的 `EntryPointTests`）改走 `python -m app.serve`、`cwd=ROOT`（`-m` 需要仓库根在 sys.path；argparse 的 prog 仍是 `serve.py`——`-m` 下取模块文件名，`usage: serve.py` 的断言不变）；`tools/ui_dump.py` 起服务器的 Popen 同改；`tools/pick_tests.py` 的 `run.py`/`serve.py` READ_BY 行换成 `app/__main__.py`（无人导入的 `-m` 入口），`tests/test_pick_tests.py` 的钉子随行；`tests/test_game_shutdown.py` 的 `mainloop` 扫描表从 `main`/`session` 换成 `app`/`session`（线程对局的老家 `main/` 已删，4e 那批的守卫照原意扫现居的两个家）。
  - 全仓 `grep -rn 'from main\.|from lib\.|import main\b|import lib\b'` 复核为 0（命中的两行是 `from app.run import main` 的名字尾词）；`web/` 静态注释里 6a/6c/6d 搬走模块的旧提法 33 处清完；带提交号的历史记述（`7587ed3`、`91c07fd`、"that tree's"）与 `tests/test_engine_observe.py` 的 "Before stage 3b" 注记按当时的位置保留。
  - 文档全量清点：CLAUDE.md（命令块去重、入口一段改写、大厅一节）、README（16 处用法与两行仓库结构表）、LOBBY/WEB_CLIENT/ONLINE_PROTOCOL；[`MILESTONES.md`](MILESTONES.md) 记一条（阶段 6 收官，整份重构提案的路线表走完）；方案状态头与 6f 行补实施记录；提案 744 行勾线（路线表完成，文件去留按 WORKFLOW 第 8 条另开小 PR）。
- **验收（用户拍板删薄壳，实际超出方案 L0，按 L1 走）：** 全套 **2,149 条：2,146 通过、0 失败 0 错误、3 条 Playwright 预期跳过**（`-m` 形式的服务器入口测试在套件里实测）；`check_docs` 841 链接 OK；`python -m app --help` / `pbe-serve --help` 冒烟通过。
- **声明的差异：** `python run.py` / `python serve.py` 两个命令不复存在（用户拍板）；`pbe-serve` 与 `python -m app.serve` 的 argparse prog 名仍分别是 `pbe-serve` 与 `serve.py`（`-m` 的固有行为），帮助文本以此为准。

## 2026-12-15

### #160 — build(stage6e): the packaging config enters the repository

- **内容：** 阶段 6 第五批（[`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md) 6e，L1）：
  - 新增 `pyproject.toml`（setuptools）：八个 Python 包（`app/ai/data/engine/net/session/ui` 及其子包，`ai/models` 子模块排除）；依赖与 [`requirements.txt`](../requirements.txt) 一致（PyQt5/redis/werkzeug，numpy/torch 作 `ai` 可选组——`requirements.txt` 本身不动，CI 矩阵继续从源码跑）；console 入口 `pbe = app.__main__:main`、`pbe-serve = app.serve:main`；数据不打包，`pyproject.toml` 里注释说明各数据位置（`data/`、`team/`）与两个子模块（`resource/assets`、`games/pokeshark`）的检出关系；`pip install -e .` 把文件留在原地、程序照仓库相对路径找它们。版本取静态 `1.0.0`（发行版自己的；回放头仍盖提交号，`session/replay.program_version`）。
  - 新增 `app/__main__.py`：`python -m app` 与 `run.py` 等价（同一 `app.run.main`）。
  - [`CLAUDE.md`](../CLAUDE.md) 命令段补 `pip install -e .` 与三条入口，薄壳一段说明入口在 `app/`。
  - 顺带自纠：6d 的文档清扫把 CLAUDE.md 三处"6c 前 `main/…`"的历史注记误换成了"6c 前 `ui/…`"，本轮改回。
- **验收（安装产物只冒烟，不进 CI）：** `pip install -e . --no-build-isolation --no-deps` 装入本机共享环境后，`python -m app --help`、`pbe --help`、`pbe-serve --help`、`python -m app.serve --help` 四条入口全部打出用法并退出 0（首跑的 `data/teams.py` 转义序列 SyntaxWarning 是待修 #102 类已知噪音，与打包无关）；冒烟后 `pip uninstall` 恢复环境干净。全套 **2,149 条：2,146 通过、0 失败 0 错误、3 条 Playwright 预期跳过**（从源码跑，与 CI 口径相同）。`check_docs` 通过。
- **声明的差异：** 无行为差异——三条入口与根目录两个薄壳走同一 `main`；仓库外行为只有"多出两条命令"。

### #159 — refactor(stage6d): the drivers, the two ends and the entries move onto the five layers

- **内容：** 阶段 6 第四批（[`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md) 6d，纯搬运、零行为变化）：驱动、两端与入口归位，`main/` 里只剩空的 `__init__.py`（6f 删）。
  - `main/game.py` → `session/game.py`；`main/log.py` → `session/log.py`；`main/player.py` → `ai/players.py`（用户裁定的那一件）；`main/client.py` → `app/desktop.py`；`main/web_server.py` → `app/web_server.py`；`main/server.py` → `net/server.py`；根目录 `run.py`/`serve.py` → `app/run.py`/`app/serve.py`，根目录留薄壳（薄壳只导入并调用 `main`）。新增 `app/` 包。
  - 约 120 处导入按脚本改写（模块式/别名式/`from main import X[, Y]` 三类形态，行尾注释保留换行——本批的改写器第一版在这里吞过行，22 个文件从 `HEAD` 恢复后重写，见"怎样确认"）。规格串 `main.player:AlphaPlayer` → `ai.players:AlphaPlayer`（竞技场/联赛的文档示例与 `tests/test_genius_styles` 的钉子）。
  - 动态与路径形式的手修：`patch('main.server.…')` ×5 → `net.server`；`__import__('main.log')` 与源码串 `'main/log.py'`、`'main.player'`、`'main.game'` 等 → 新家；守卫的路径表（`ENGINE_FILES` ×2、`MODULE_DRAWS`、`RULE_CODE` → `ai/players.py`、`tools/rule_names.py` 的 `RULE`、`tools/pick_tests.py` 的范围与 `READ_BY`、`tests/test_game_shutdown.py` 的源码扫描表）；"谁在问登记表"的键 `player.py` → `players.py`。
  - `engine/utils.py` 模块级不再导入上层（`__main__` 演示块里的 `Player`/`BattleLog` 改块内延迟导入）；`engine/turn.py` 的 `_Seat` 仍继承 `Player`——引擎因此还导入 `ai/players.py`，这一处上行导入随提案 6.3 的 `Player` 拆分（阶段外）保留，记在 CLAUDE.md 玩家一节。
  - 选测器 `tools/pick_tests.py`：`EVERYTHING` 的 `net/` 改成逐个文件（`net/server.py` 搬进来后不再被"协议改动即全量"一并算上，恢复按导入到达）；`READ_BY` 加 `app/run.py`、`app/serve.py`（无人导入的入口）。
  - 根薄壳只导出 `main`：`tests/test_ui_lobby.py` 改认 `app.run`（薄壳再导出的名字补丁不到，第一轮因此挂过真大厅，见"怎样确认"）。
  - 文档活指针同步：CLAUDE.md（含薄壳一节与 `_Seat` 披露）、README、INFORMATION_CONTRACT、LOBBY、WEB_CLIENT、ONLINE_PROTOCOL、MILESTONES、待修清单 49 处、ACCEPTANCE/WORKFLOW、ai/ 三份、POKESHARK.md（含一条相对链接）、EQUIVALENCE_TOOL；历史记录（更新日志旧条目、已关闭 plans 的记述）按"当时的位置"保留。方案 6d 行补实施记录：`client.py` 整搬（`net/client_link.py` 的拆分按 2.1 节许可留作独立小批）；6f 行补记 `web/` 静态注释里 6a/6c 模块的旧提法约 35 处归 6f 清点。
- **等价证据：** 基线沿用 `d413e97`（引擎行为零改动；6b/6c 已在它上面 21 项 verify 0 differ）。21 份记录在本批树上逐项 verify 全部 0 differ、冒烟 5/5（门禁脚本 smoke-3 的导入改指 `session.game`）。全套 **2,149 条：2,146 通过、0 失败 0 错误、3 条 Playwright 预期跳过**。`check_docs` 832 链接 OK。入口脚本两条 CLI 路径（`run.py --nope` 用法报错、`serve.py --help`）与入口测试 5/5 另行实测。
- **怎样确认（失败一轮 + 一次挂死）：** 第一轮全套 351 错误 + 3 失败，根子是本批改写器丢了行尾换行——带 `# noqa` 的改写行把下一行吞进注释（语法合法、语句丢失），`git diff --numstat` 的"加行 < 删行"精确点出 22 个文件，从 `HEAD` 恢复、修好改写器后重跑，随后补 `patch('main.server.…')` 字符串、动态导入、路径表三处（此前漏在四类形态之外）。改完的套件在 `test_ui_lobby` 挂死 3.5 小时：根薄壳再导出的 `run_client_lobby` 补丁不到，`run.main([])` 真开了大厅进 Qt 事件循环——根薄壳改为只导出 `main`、测试认 `app.run` 后入口测试 5/5；全套件此后经 `watchdog_suite.py` 跑（10 分钟无输出即转储全部线程栈并退出 99），本轮 13.7 分钟自然结束。守卫的修正只改期望与指向、不改守法。

### #158 — refactor(stage6c): the dialogs and the window-side files move onto ui/

- **内容：** 阶段 6 第三批（[`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md) 6c，纯搬运、零行为变化）：`main/ui_player.py` → `ui/ui_player.py`；`main/beats.py` → `ui/beats.py`；`main/client_ui.py` → `ui/battle_window.py`（模块随方案改名，导入方以 `import ui.battle_window as client_ui` 保留局部名）；七个对话框 `team_selection`/`team_preview`/`team_browser`/`setup_theme`/`setup_widgets`/`team_art`/`login_diag` → `ui/dialogs/`（新包，带空 `__init__.py`）。
  - 约 90 处导入按脚本改写（仓库外 `tools/rewrite_6c.py`，模块式/别名式/`from main import X[, Y]` 四类形态；改写器曾把模块式 `from main import beats` 误写成名字式 `from ui.beats import beats`，20 行当场改正；本批没有星号式与花别名式）。`main/` 里留下的 `game.py`/`client.py`/`web_server.py`（6d 搬）的导入同步改写。
  - 搬进 `ui/dialogs/` 的两处按 `__file__` 相对拼仓库根的路径补一层 `..`（`team_art._resource_dir` 的 `resource/`、`team_selection.team_base_dir` 的 `team/`；同层的 `ui/battle_window.py` 不受影响）；`tests/test_game_shutdown.py` 的源码扫描表跟着指到 `ui/ui_player.py`。
  - 文档活指针同步：[`CLAUDE.md`](../CLAUDE.md) 五处、待修清单 43 处、[`LOBBY.md`](LOBBY.md)/[`WEB_CLIENT.md`](WEB_CLIENT.md)/[`MILESTONES.md`](MILESTONES.md)；历史记录（更新日志旧条目、已关闭的 plans）按"当时的位置"保留。[EQUIVALENCE_TOOL.md](plans/EQUIVALENCE_TOOL.md) 补记 ui_dump 在 `d413e97` 语料上的新口径（四个字宽类环境字段，master 逐字段计数相同）。
- **等价证据：** 基线沿用 `d413e97`（`~/workspace/pbe_equivalence/20261215_master_d413e97/stage6/`；6b 已在它上面 21 项 verify 0 differ，本批只动使用方位置、引擎行为零改动，同一基线复用）。`tools/ui_dump.py run` 双端逐项对账（基线 `ui/corpus`，25 份 × 两座位 × online/offline）：桌面与网页各自对流的逐行比 **50/50 全同**；桌面对网页按文档口径 skip 后剩的四个字段（caption ×2、badges/1 ×2，字宽类环境差异）与 master（`168e30d`）同语料同命令**逐字段计数完全相同**（6,231 行比、4201 处原始差异两树一致）。21 份基线记录 verify 全部 0 differ、冒烟 5/5。分组 desktop+web+lib+tools：1,063 条 0 失败、0 多余跳过；全套 **2,149 条：2,146 通过、0 失败、0 错误、3 条 Playwright 预期跳过**（全套顺序下待修 #203 的偶发未出现）。
- **怎样确认（失败一轮）：** 首轮四组 4 处失败/错误、5 个多余跳过，同一根子——七个对话框从 `main/`（1 层）搬到 `ui/dialogs/`（2 层）后按 `__file__` 拼 `..` 的路径差一层（`team_art.SPRITE_DIR` 误报"缺少素材"→ `web_server` 的 `sprite_url` 为 None、`test_ui_setup_parts` 的 5 条 ArtTests 跳过、`test_web_client_js` 的素材提示断言），加 `test_game_shutdown` 的扫描表仍指 `main/ui_player.py`；修后第二轮 0 失败。另见待修清单新记 [#203](PENDING_ISSUES.md)：`--group desktop web lib tools` 合跑时 `test_web_server` 的 `tearDownModule` 偶发 pop 空列表——master 上同命令可复现（对照树 `168e30d`），与 6c 无关；单组、`desktop+web` 两组合跑与全套 8 组顺序均绿。

### #157 — refactor(stage6b): lib/ dissolves onto the five-layer layout

- **内容：** 阶段 6 第二批（[`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md) 6b，纯搬运、零行为变化）：`lib/` 七个文件按五层各归其位，`lib/` 目录删除。
  - `lib/const.py` 拆解：枚举与状态常量（`SwitchType`/`ActionType`/`Status`/`Weather`/`logType`/`vstatus_turn`/`full_status`/`full_stat`）→ 新 `engine/ids.py`；`Signal` → 新 `net/ids.py`；显示表（`Color`/`WeatherNames`/`upper_stat`/`names`）→ 新 `ui/display.py`；`Z_MOVES`/`sound_move` → 新 `data/derived.py`；`Nature`/`gen_stats` → 新 `data/stats.py`；键表（`move_to_key`/`pkm_to_key`/`dex_key`/`item_to_key`/`None2Zero` 与私有的 `_DEX_KEY`/`_DEX_ALIASES`/`_ITEM_KEY`）→ 新 `data/keys.py`；类型相性矩阵与共享查询助手（`Attr_Mat`/`Attr_dict`/`calc_type_buff`/`get_attr_fac`/`imm_poison`/`imm_ground`/`get_ct`/`calc_stat_lv`/`calc_acc_lv`/`gen_z_move`/`gen_def_type`）并入 `engine/queries.py`（`gen_def_type` 的 `rng` 改为必填关键字参数：唯一调用方 `engine/utils.py` 一直传 `rng=env.rng`，"查询不抽随机数"的守卫因此原样保留）；`allowed_move` 并入 `engine/legality.py`。
  - `lib/views.py` → `engine/views.py`（`Seen` 的读者 `engine/rules/moves_query.py` 在引擎里）；`lib/read_team.py` → `data/teams.py`；`lib/tool.py`/`lib/tool2.py` → `ai/legacy/tool.py`/`ai/legacy/tool2.py`（新增 `ai/legacy/__init__.py`）。
  - 141 个文件里的 `from lib.…` 导入改写为指向新家（仓库外脚本机械改写，`grep` 复核 0 残留）；星号导入曾把模块名和重导出的名字带进导入方命名空间，逐一显式化（`engine/utils.py` 的 `random`/`Pokemon`、`engine/queries.py` 的表导入、`ai/neural/ids.py` 的 `const.Attr_dict`/`const.Attr_Mat` 等）；别名导入两处（`setup_theme` 的 `Color as TYPE_RGB`、`test_battle_steps` 的 `names as GAME_NAMES`）保留原名。
  - 守护与工具同步：`tests/test_rules_registry.py`（`RULE_CODE` 加 `data/teams.py`；"谁在问登记表"按新家重生成 9 条）、`tests/test_engine_queries.py`/`tests/test_engine_legal.py` 的 import 白名单按新家重生成（`lib.functions` 消失；legality 现在直接导入 `engine.queries`，不再经重导出）、状态表 `psn`/`tox` 两行的 `read_by` 加 `engine/views.py:_seen`（读者随文件搬家进入规则层）、`tests/test_rules_item_tables.py` 删去守着已删转发 shim 的 `test_lib_const_reexports_the_same_objects`（用例 2,142→2,141 的那一条）、`tools/rule_names.py`/`tools/pick_tests.py` 的扫描范围（`lib/` → `ai/legacy/`，新增 `data/`）、`tools/anim_import.py` 的导入、[`CLAUDE.md`](../CLAUDE.md) 属性相性与用例总数两处。
  - 与方案 6b 行的差异：`main/player.py → ai/players.py` 不在本批——`engine/utils.py` 仍导入 `main/player.py`（先动它会让引擎向上依赖决策方），按用户裁定随 6d 一并处理。
- **等价证据：** 基线录于 `d413e97`（`~/workspace/pbe_equivalence/20261215_master_d413e97/stage6/`，73 文件/118 MB，24 步记录全部退出码 0；旧基线目录一律未动）。21 份记录在本批树上逐项 verify 全部 0 differ（7 条引擎/竞技场、607 局规则语料、Smart/Genius 与六种性格的 AI 决策评分、桌面 UI 与动画样本、wire 三通道），冒烟 5/5。分支随后 rebase 到 #156（qsearch）合入后的 `master` `94a9a10`：qsearch 的六个文件无一引用 `lib`（它经 `engine/ids` 的同名导入取枚举，新家直接接住），`tests/test_search2` 8/8；合并树上全套重跑 **2,149 条：2,146 通过、0 失败、0 错误、3 条 Playwright 预期跳过**（`test_ui_dump` 的 3 条要运行中的页面，CI 口径相同）。
- **怎样确认（失败一轮）：** 首轮全套 26 处失败/错误均为机械改写期的已知类：桌面/web 装载失败（星号导入丢了 `utils.random`/`Pokemon`，显式化后消失）与三处守卫的旧期望集（两个 import 白名单、`test_rules_registry` 的"谁在问"表）；修正后第二轮全绿。守卫的更新只改期望、不改守法：queries 仍不许 `random`/`emit`/`print` 出现（`gen_def_type` 收必填的 rng，模块里没有随机数）。

### #156 — feat(search): the selective 2-ply search as an opted-in seat (qsearch:)

- **内容：** 新模块 `ai/neural/search2.py`（`TwoPlySearchAI` / `TwoPlySearchPlayer`）：搜索选手（`ai/neural/search`，未改动）的选择性 2-ply 版本——第 1 层照父类逐字；第 1 层评分前二的己方动作，在模态对手回复的延续上再往深看一小步（该处策略的前 `k2=2` 个己方动作 × 同一对手模型的回复 × 每对 `s2=1` 个新隐藏配置，价值网批量读新叶；备份 `max_a2 E_j2` 只替换该格）。第 2 层只读模拟世界里当时可见的信息（`project` + 喂了本回合公开事件的记忆副本），双方同时行动照旧。`record.build_seat` 新增 `qsearch:<策略网>[+<价值网>]` 座位（显式启用的高强度预设，参数 candidates 4 / samples 2 / top2 2 / k2 2 / s2 1）；**默认 `search:` 座位、部署配置 `k4s2_b2` 与 `k2s2_b2`、其余一切座位都不变**。`tests/test_search2.py` 8 条新用例，登记进 `tools/test_groups.py` 的 `neural` 组。设计、证据与用法见 [`docs/ai/DNN_AI.md`](ai/DNN_AI.md) 第 28 节。
- **证据（训练线 §Q，独立赛程，树 `1776d53`）：** 相对部署基线 `k4s2_b2`：对 Smart **+3.38 [+0.61, +6.12]**、对 Genius **+3.97 [+0.99, +7.07]**（双双区间下界 > 0）——本 PR 的依据。延迟（净加载单进程单线程、逐决策中位 / P95、50 局）：`k4s2_b2` 43.1/66.2 ms，等延迟对照臂（samples=5）84.3/146.8 ms，本预设 102.2/129.9 ms。**相对等延迟 1-ply 臂的优势未达预置门槛**（开发 +3.78 [+1.31, +6.21]、独立确认 +2.23 [−0.80, +5.36] 区间跨零），如实记录、本 PR 不作此主张。
- **三个回归点与守它们的测试：** 默认配置仍走 1-ply（`test_the_default_seat_is_the_one_ply_search`、`test_a_plain_search_report_says_nothing_of_a_second_layer`、`test_without_deepening_it_is_the_parent_search`——`top2=0` 的新模块与父类逐局逐字段相同）；显式启用才走 2-ply（`test_the_second_layer_runs_when_opted_in`、`test_what_it_says_is_what_the_backup_made`、`test_a_game_through_the_real_seat_builder`）；第 2 层只读当时可见的信息（`test_nothing_of_the_live_battle_is_touched`、`test_the_second_layer_never_projects_the_live_battle`）。
- **怎样确认：** `test_search2` 8 条全绿；`test_rl_search` 11 条与改动前相同（2 条跳过同前）；`neural` 组本地全绿（CI `tests` 全量为必过检查）；新模块同码打过 30,000 局独立确认、0 缺。

### #155 — refactor(stage6a): the three engine files move from main/ into engine/

- **内容：** 阶段 6 第一批（[`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md) 6a，纯搬运、零行为变化）：`main/pokemon.py`、`main/env.py`、`main/utils.py` → `engine/pokemon.py`、`engine/env.py`、`engine/utils.py`（`git mv`，`utils.py` 仅一行随动）。54 个文件的导入随之改写；护栏读的路径表（`RULE_CODE`、`ENGINE_FILES`、`SPEAKING`、副本形状表）、规则声明表的 `read_by` 行、`data/dex.py` 的数据交代表、`tools/rule_names.py` / `tools/pick_tests.py` 的扫描范围同步；[`CLAUDE.md`](../CLAUDE.md) 的引擎一节改为新位置并注明"下面各批的记录里写的 `main/…` 是它们当时的位置"；待修清单 3 处路径提及更新。`engine/utils.py` 仍导入 `main/player.py`、`main/log.py`（6d 批次搬）。
- **等价证据：** 基线在 `aa328ab` 上重录（`~/workspace/pbe_equivalence/20261215_master_aa328ab/stage6/`，54 文件/117 MB，旧基线目录一律未动；此前 `20261214_master_5031735` 因 #153 重选等价场景而作废场景记录，原样保留；其中 `pve-animate` 两条线流录制时 `resource/assets` 未检出、beats 缺失，补检出后重录进 `pve-animate-assets/`，旧文件未覆盖）。30 份记录在本批树上逐项 verify **21/21 全部 0 differ**（含 607 局规则语料、Smart/Genius 与六种性格的 AI 决策评分、桌面 UI 与动画样本、wire 三通道），冒烟 5/5。全套 **2,142 条：2,139 通过、0 失败、0 错误、3 条 Playwright 预期跳过**（`test_ui_dump` 的 3 条要运行中的页面，CI 口径相同）。
- **怎样确认（失败一轮）：** 首轮全套 3 处失败均为同一环境原因——本机口径 `PYTHONDONTWRITEBYTECODE=1` 下 `serve.py` 子进程无字节码缓存、每次重编译并在 stderr 打出 `data/teams.py` 的转义序列告警（待修 #102）与 `engine/queries.py:351` 的 `is 'str'` 字面量告警，冲掉断言精确行数的 3 条 `EntryPointTests`；按 CI 的实际条件焐热缓存后第二轮全绿。两条告警都是既有代码的潜在隐患，本轮不修（#102 的类；`is 'str'` 一处为 #102 未覆盖的新位置，记此存照）。

## 2026-12-14

### #154 — docs: the tests overhaul plan is complete

- **内容（纯文档 L0）：** [`plans/TESTS_OVERHAUL.md`](plans/TESTS_OVERHAUL.md) 状态头标为**已完成（2026-12-14）**，四步的落地链（#129；#131/#133/#135/#142/#141/#145 + #150 的每日定时；#146/#149；#152/#153）写进状态头；文件留作设计与实测数据记录（第 2 节耗时校准仍被 `CLAUDE.md` 引用）。四步至此全部收官：修复 flaky → CI 与必过检查 → 夹具解耦与选测器 → 旧代码对照与未引用文件清理。
- **怎样确认：** `check_docs` 链接核对；纯文档 PR，全量回归由必过检查 `tests` 承担（ACCEPTANCE 第 4 节口径）。

### #153 — tests: the old AI's frozen scoring goes; the equivalence scenarios re-chosen on today's scoring

**测试整治计划第 4 步收口（用户"继续"拍板；L2，引擎行为零改动；声明差异：场景语料按今日评分重录，约一成决策点换边——PR #58 曾就此预先声明）。** `tests/old_ai_scoring.py`（971 行冻结评分公式）不只是测试夹具：它是 `tests/equivalence_scenarios.json` 的座位实现（`equivalence_seats.py` 的 `AlphaAsItWas`/`BetaAsItWas`，"让每局还是被选中的那一局"）与 `test_old_ai.py` 重放旧局面的公式来源。删除它意味着场景语料按今天的评分重录，本轮照此办理：

- **删除：** `tests/old_ai_scoring.py`（971 行）、`tests/test_old_ai_queries.py`（6 条，stage 3 的声明差异账本——账本使命随冻结件结束，#58 时的声明差异记录在更新日志）；`test_old_ai.py` 待修 #83 回归测试去掉"按录制评分重放"的旧腿（今日评分的"打到终局不中止"回归保留）；`equivalence_seats.py` 删 `AlphaAsItWas`/`BetaAsItWas` 与旧评分模块副本，`NamesTheFaintedOne` 改继承 `AlphaPlayer`，新增 `BetaCrashOnInTurn`（旧公式在回合内换人问询处的除零今天不再有玩家会犯，`beta_crash` 场景以垫片座位保留"玩家崩溃"路径的演示）。
- **场景重录（同名字、同 `shows`、别的种子）：** 受影响 10 个场景在同 preset（个别同 seed）下按今日评分重新选局——`features()`（与 `test_equivalence.py` 同一读取）逐场景核对 `shows` ⊆ 实测、outcome 一致，14/14 全过；`timeout` 在原 presets 原 seed 下今日 Alpha 同样打满 300 回合上限。`tests/equivalence_ui_samples.json` 是按场景名引局的静态规格，无需重录。
- **会话的线程版化石对照退场（4 条）：** `test_session.py` 的"与线程版逐消息对比"（场景 11 条、九个样本、两轮之间认输、连续对局计数）钉在 4e 冻结记录上，场景一换即不可再生（线程版实现已删）。其中**活行为保留**：`BattleEnv` 逐点对比（session == 引擎当前行为，不依赖冻结）原样保留；"两轮之间认输"与"连续对局计数"重写为对会话自身行为的结构断言；`tools/wire.py` 的 `wire_short` 因 `voluntary_switch` 场景未动而**保留**对照（`tests/equivalence_threaded_game.json.gz` 文件不删）。此弱化在 PR 里明示。
- **`test_beats.py`：** 整局测试换 `AlphaPlayer`（断言是结构性守卫：节拍与日志逐行一致，路径随评分移动不伤守卫）。
- **文档：** CLAUDE.md（旧 AI 评分句、lib 组 7 模块 / 158 条、总数 108 / 2,145）、`EQUIVALENCE_TOOL.md`（场景选局史一段改写）、`ACCEPTANCE.md`（线程记录的对照范围收窄）、plan §1 第 4 项标完成。PENDING #102 不涉（其清单为引擎/库文件）。
- **怎样确认：** 场景 14/14 `features`+outcome 全过（本机脚本，与 CI 同一断言）；`test_session` 39/39 OK（assets 检出后）、`test_equivalence`/`test_wire`/`test_old_ai`/`test_beats` 定向全过；`py_compile`、`test_groups --check`（107/8）、loader 全量 107 模块 / 2,142 用例；`check_docs` 提交后运行。全量回归由必过检查 `tests` 承担。

### #152 — tests: remove the stage-3 old-vs-new oracle family (`TheWayItWasAndTheWayItIs` + `_was_*`)

**测试整治计划第 4 步（用户拍板；只动 `tests/` 与文档，引擎行为零改动）。** 阶段 3 重构留下的"新旧对照" oracle：把规则改写前的旧实现逐字冻结在测试里，在一份对局的两份副本上一边问旧实现、一边问新查询，逐问对比答案与引擎状态。阶段 5 已收官（5a–5h + R0–R7），规则语料 607 局逐行比对与各直测已承担守卫，冻结旧码的对照使命结束（CLAUDE.md 原"是否删除待用户决定"由用户拍板删除）。

- **删除（三文件净减约 1,470 行、8 个用例）：** `test_engine_queries.py` 的 `TheWayItWasAndTheWayItIs`（3 条）+ `_was_calc_stat` / `_was_calc_dmg` / `_was_check_useful` / `_was_check_prior`（7587ed3 冻结件，821 行）+ 仅服务于它的 `_ask_stats` / `_ask_moves` / `_ask_order` / `_guarded` / `_Traced` / `ORDER_MOVES`；`test_engine_legal.py` 的同类（3 条）+ `_was_finish_turn` + `_ask_the_end_of_the_turn` / `_kept` / `_guarded` / `_Traced`；`test_engine_actions.py` 的同类（2 条）+ `_TheWayItWas`（7587ed3 的 `Player` 校验冻结件）+ `_ask*` / `_Heard` / `_Window` / `_situations` / `_the_way_it_was` / `_concluding` / `_Traced`。**有意保留：** `test_engine_battle.py` / `test_engine_turn.py` 的 `TwoCopies` 双副本对拍原样不动——它对拍的是"裸 `TurnFlow` vs `Battle` 驱动器"，两边都是现行代码，不是旧码 oracle；三份文头同步改写。
- **守卫不弱化的两处补写：** ① `UI_Player.check_valid_switch`（活代码，窗口玩家自己的措辞）原来在 oracle 里和规则裁定对比——瘦身为无 TwoCopies 的直测 `WhatTheWindowSays`（25+ 个手造场面 × 两座位 × 全部换人位 × common 形态逐项对比，最小 `_WindowShim` 供给抽象方法）；② oracle 顺带守的"规则每条路径都被某场面跑到"（`_concluding`/`_guarded` 的行覆盖断言）随 oracle 删除——其广度由 607 局语料、`WhatTheQueriesSay` / `LegalSaysWhatIsEnforced` / `AskingChangesNothing` 的停点扫测接住，此弱化在 PR 里明示。
- **文档：** CLAUDE.md 删两处 oracle 记载、总数行修正为 108 模块 / 2,151 用例（#147 只更新了 rules 行，总数漏更，本 PR 一并修）、engine 组 20 / 394；plan §1 第 4 项更新（`old_ai_scoring.py` 的调查结论与重录方案记入）。
- **怎样确认：** 三模块 50/50 OK、`test_engine_battle`（TwoCopies 使用方）17/17 OK；`py_compile`、`test_groups --check`（108/8）、loader 全量收集 108 模块 / 2,151 用例；`check_docs --base origin/master --head HEAD`（在提交后运行）；全量回归由必过检查 `tests` 在 CI 承担。

### #151 — docs: close stage 5 in the entry docs and write the stage 6 layout plan

- **内容：** ① 阶段 5 收官的记录口径更新：[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 状态行改为"R7（PR #147，`master` `e404b75`）已合入"并把"等用户决定"清单收成余下的一项（1.2 节其余默认值；`_was_*` 旧对照的去留已由 #152 落定）；[`CLAUDE.md`](../CLAUDE.md) 规则层一节改为"R0–R7 已全部合入、`规则错误` 类清零"，规则语料计数 591 → 607；[`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 的状态行、路线表第 5/6 行与阶段勾选表同步（阶段 5 勾完、阶段 6 挂方案）。② 新增 [`plans/STAGE6_LAYOUT.md`](plans/STAGE6_LAYOUT.md)：架构提案最后一段"外围和清理"的分批实施方案——`main/`（21 个文件）与 `lib/`（7 个）的逐个去向表、`pyproject.toml` 打包配置、6a–6f 六批串行的级别与验收、每批相同的等价口径（30 份基线 0 differ、607 局语料逐局、AI 决策对照、UI dump、全量 0 skip）与明确的非目标；[`README.md`](README.md) 登记新方案并更新提案行。纯文档改动（L0），不跑测试。

### #150 — ci: nightly full-matrix run on master as a flaky watch

- **内容：** [`tests.yml`](../.github/workflows/tests.yml) 新增 `schedule` 触发（`cron: '30 18 * * *'`，UTC 18:30 / 北京时间次日凌晨 2:30）：定时运行在 `master` 上照跑与 push 相同的 8 分片全量矩阵并汇总到固定检查 `tests`，作为 flaky 哨兵。schedule 事件没有 PR base，`plan` 作业的 docs-only 判定本就只认 `pull_request` 事件，定时运行天然走全量路径，`check_ci_run` 无需改动；与 push 同名的并发组在 `master` 上不互相取消（排队顺跑）。纯文档 PR 的路径不变。
- **文档同步：** `CLAUDE.md` 的 CI 说明与 [`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 4 节补一句每日定时；[`plans/TESTS_OVERHAUL.md`](plans/TESTS_OVERHAUL.md) 第 3 节第 5 项标记落地。
- **怎样确认：** 工作流 YAML 结构校验通过；触发块为唯一行为改动，PR 自身按既有 `pull_request` 路径跑全矩阵全绿；schedule 生效与时间以合并后 Actions 的定时运行记录为准（首个应在次日 UTC 18:30 附近出现）。

### #149 — chore: remove unreferenced legacy files (temp/, lib/model.py, lib/rl_player.py)

- **内容（测试整治计划第 4 步的无争议部分；删四个零引用文件）：** `temp/test.py`（原作者的一次性数据查看脚本）与 `temp/request.py`（原作者的一次性精灵图下载脚本，带写死的 `D:/` Windows 路径）——全仓无任何引用；`lib/model.py`（242 字节，无导入方，仅 `tools/rule_names.py` 的扫描名单列了它，名单同步去掉这一项）；`lib/rl_player.py`（空文件，当年预留给强化学习玩家的位置，无引用）。`docs/plans/ARCHITECTURE_PROPOSAL.md` 的残余清单里这四项本就标了"删除"。
- **怎样确认：** 全仓 `grep`（`*.py`/`*.md`/`*.yml`/`*.js`/`*.css`）仅余方案文档的历史记载（不改写历史方案里的行）；`python tools/rule_names.py . --name 'Speed Boost'` 删项后实跑正常；`py_compile`、`test_groups --check` OK；本机 `run_tests.py --group lib` 164/164 OK 0 跳过（改动在 `lib/`，选测器按 EVERYTHING 名单建议全量、删除路径一律全量，全量回归由必过检查 `tests` 在 CI 承担）。

### #148 — docs: record E/E′, the data-scaling round, and the confirmed low-budget search frontier (DNN_AI §27)

- **内容（纯文档 L0 改动，无代码变化）：** 把第 6 步 2026-12-13/14 的三段后续结果按仓库外的结果文件（每个数字都由生成器从 JSON 读出，无一手抄）写进 [`ai/DNN_AI.md`](ai/DNN_AI.md) 新增的第 27 节：E 与 E′ 换搜索候选两次都未过双对手确认线（+0.94 [-1.64, +3.93] 与 +0.50 [-2.39, +3.59]，迭代"搜索→蒸馏"路线不做）；C 的数据量对照（10 万 vs 20 万局，严格嵌套、等更新数约 142k）主配对差 +0.10 [-3.38, +3.22] / -0.04 [-2.94, +2.81]，硬标签配方在 10 万局饱和、停止扩采；部署预算行的价值校准核查（50,000 局严格留出搜索轨迹，MSE 0.57695、斜率 0.9707、可靠 5/5，不触发重训）与低预算搜索强度–延迟前沿及其全新独立队伍确认（`b2` K=2,S=2：66.69 [63.56, 69.73] / 58.47 [55.30, 61.83]，29.6 毫秒；`b2` K=4,S=2：68.42 [65.37, 71.57] / 57.68 [54.58, 60.70]，41.9 毫秒；两条确认线都过）。[`MILESTONES.md`](MILESTONES.md) 的第 6 步条目补一句后续；同时记下读法收紧：改判一致率不是已证实的学习上限，后续对评分遗憾与稳定大分差劣选率一起看。
- **怎样确认：** `python tools/check_docs.py --base origin/master --head HEAD` 通过（链接与命令核对）；`python tools/test_groups.py --check` 通过；纯文档 PR，全量回归由必过检查 `tests` 在 CI 承担（[`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 4 节口径）。

### #146 — tests: shared fixtures out of the three hottest test modules; advisory selector `tools/pick_tests.py`

**测试整治计划第 3 步（L2 重构，行为不变；只动 `tests/` 与 `tools/`，产品代码零改动）。** 背景：测试模块靠互相导入共享夹具，改一个夹具牵动几十个文件——`test_smart_ai` 被 26 个模块导入、`test_engine_mold_breaker` 24 个、`test_engine_turn` 24 个、`test_rules_volatiles` 12 个；"按改动选测试"也因此没有立足点。

- **`tests/fixtures.py`（新增）：** 把三个源模块里无依赖的共享夹具**原样搬出**（不重命名、不改行为）：smart_ai 11 项（`REAL_RANDOM`、`PRESETS`、`quiet`、`_send_leads`、`_freeze`、`_live_state`、`_sheet`、`SWEEPER`、`_action_of`、`_two_teams`、`_one_turn`）、mold_breaker 16 项（`_Pin`、`_Pinned`、`_block`、`FODDER`、`_team`、`_battle`、`_move_action`、`_turn`、`_mentions`、`_pivot`、`_lost`、`_mon`、`EXCADRILL` 等）、volatiles 6 项（`THE_59`、`_Told`、`_Rng`、`_world` 等）。文件名不匹配 `tests/test*.py` 发现规则，unittest 不把它当测试模块（`tools/test_groups.py --check` 继续核对，仍 107 模块 / 8 组）。约 53 个导入方改写为 `from tests.fixtures import ...`，别名（`_battle as _mb_battle` / `_flow_battle` 等）与注释列位保持原样，`test_arena`、`test_rules_fixes_r0` 两处函数体内的行内导入同步改写并保持缩进。**有意不动的：** `test_engine_turn` 的整套脚本工具箱（`Plan`、`FODDER`、`_battle`、`_freeze`、`Steady` 等）留在原处——它与 `fixtures.py` 里的同名物**不是同一个函数**（engine_turn 的 `_freeze` 处理 `EventMon`/`EventSeat`，`_battle` 形状不同），且 11 个文件的 `flow_tests.*` 属性引用约 400 处，逐个换名风险远大于收益（登记为后续可选项）；`test_smart_ai_told.py` 的 `smart_tests.BehaviourTests._battle` 保持原样。
- **`tools/pick_tests.py`（新增，建议型选测器，2026-12-06 原型落地上仓库并修补其两处缺口）：** 回答"这次改动建议跑哪些测试"。分组只读 `tools/test_groups.py` 一份登记表（单一事实来源）；对仓库 `.py` 做 AST 导入闭包——"一个模块被谁导入"即"动它该跑哪些测试"，改动落在 `tests/` 里时它自己入组。EVERYTHING 名单（`engine/`、`session/`、`net/`、`lib/`、`data/`、`team/`、`main/` 核心、`tests/fixtures.py`、`tools/test_groups.py`、`tools/run_tests.py`、`requirements.txt`、`.github/` 等）一律建议全量；`docs/`、`*.md` 等不动测试；READ_BY 规则给不进导入闭包的文件（`web/*`、`resource/assets*`、`run.py`、`serve.py`、`tests/presenter_*.json.gz` 与 `tests/wording_cases.json.gz` → `test_ui_presenter`、`tests/equivalence_threaded_game.json.gz` → `test_session`）；`tests/` 下其它数据文件按字面量扫描点名它的测试兜底（`data_readers`）。闭包达 60 个模块（`everything_at`）扩成全量——实测桌面绘图与动画排布文件经 `main/game.py → main/client_ui.py` 本就通到 96/107 个测试模块，扩全量是照实说。**原型缺口修补：** ① `git diff --name-status` 的 D 条目（删除的路径，含删除的 `tests/test_*.py`）一律全量——删除的测试没法定向；② `tests/` 下无任何规则点名的新数据文件、`--paths` 给的无人点名的非 `.py` 路径，报 unknown 并建议全量（宁可多跑）。CLI（除 `--check` 外总是退出 0——它是建议，不是门禁）：`--base origin/master` / `--working-tree` / `--paths` / `--why`（说每个被选中模块被哪条改动选中）/ `--group rules`（只在某几组里挑）/ `--groups` / `--check`（分组登记表与发现规则校对，不一致退出 1）。CLAUDE.md 命令区新增一行。
- **`tests/test_pick_tests.py`（新增 17 条，登记进 `tools` 组，该组现 7 模块 / 202 条，全仓 107 模块 / 2,148 用例）：** 分组登记表核对、每条映射规则的正例（docs 不动、EVERYTHING 全量、web/assets/入口/展示器夹具的 READ_BY、闭包、`tests/test_engine_turn` 经闭包入组、unknown→全量、删除→全量、行内导入计数）、命令行输出。
- **怎样确认：** 全部 `tests/*.py`、`tools/*.py` `py_compile` 通过（SyntaxWarning 仅余 `old_ai_scoring.py`、`test_engine_queries.py` 等既有项，PENDING #102）；`test_groups --check` OK；`check_docs --base origin/master --head HEAD` OK（33 文件 / 790 链接）；夹具直接导入方定向复跑六批全过——mold_breaker+volatiles+battle_steps+status_handlers **47**、smart_ai **61**、genius_ai+genius_styles **73**、session+views+play **93**（1 预期跳过）、server+arena **82**、engine_legal **21**、test_engine_report **27**（它经 `flow_tests` 用 engine_turn 的脚本工具箱——首推时 CI 的 engine 分片抓到本地定向批次漏掉的这一处 `NameError`，补回导入后全过），共 **404 条 OK**；`tests.test_pick_tests` 17/17 OK；选测器自证 `--working-tree` 对本 PR 自身改动建议全量（`tests/fixtures.py` 在 EVERYTHING 名单）。全量回归由必过检查 `tests` 在 CI 承担（[`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 4 节口径）。

### #147 — Stage 5, rule fixes R7: fix the final 9 rule issues (pending issues 3, 62, 63, 64, 103, 109, 176, 177, 189)

**架构重构阶段 5 规则修复 R7（最后 9 条规则问题，规则修复批次收官）：** 关闭待修清单原 #3（34 个 Gmax / Eternamax 形态图鉴体重为 0）、#62（冰属性可被冻结、电属性可被麻痹）、#63（冰冻时解冻招式只公告不解冻）、#64（精神场地挡下负先制招式、不接地目标也被挡）、#103（Roar / Whirlwind / Dragon Tail / Circle Throw 换上的宝可梦由被换下的一方挑）、#109（首发的第一回合不判定能不能换人）、#176（重力之下地面系招式打不到任何宝可梦）、#177（电气地形也让不接地的宝可梦不会睡着）与 #189（一层墙和极光幕叠成 1/4 减伤），至此待修清单中 `规则错误` 类条目清零。全部修复均带有先失败回归测试（9/9 失败，修后 9/9 通过）、逐项撤回变异检查（14/14 全见）、单提交完整 L3 门禁（**2,140/2,140 OK**、0 失败、0 错误、0 跳过；冒烟 5/5 过）以及全部 30 份 post-R2 基线逐局审计（8,974 处差异对局/样本 100% 归因于声明修复，0 未解释、0 崩溃、0 AI 错误）。

- **修复内容（对照 Pokémon Showdown 第七世代实现）：**
  - **原 #3（Gmax / Eternamax 体重）：** `data/pokedex.py` 全部 34 个零体重条目改填各自 `baseSpecies` 的官方体重（`R0` 在 `weight_ratio_power` 留下的兜底护栏保留）；`tests/test_views.py` 的观察体重兜底用例改为断言投影对隐藏体重仍按 1.0 处理。
  - **原 #62（类型免疫冻结与麻痹）：** `engine/rules/statuses.py` 的 `par` 行加 `immune_types=('Electric',)`、`frz` 行加 `immune_types=('Ice',)`，`add_status` 对secondary效果同样生效。
  - **原 #63（解冻招式）：** `status_settle.py:before_frozen_move` 对 7 个解冻招式（`Fusion Flare`、`Flare Blitz`、`Flame Wheel`、`Scald`、`Steam Eruption`、`Burn Up`、`Sacred Fire`）公告 `-frz`、清空 `status` 并直接结算，不再落入 20% 自然解冻掷点。
  - **原 #64（精神场地与快速防守）：** `main/utils.py` 优先度拦截改查 `queries.priority(user, move) > 0`（负先制的 `Circle Throw` / Roar / Dragon Tail 不再被挡）并向处理函数传 `grounded`；`field_settle.py:the_psychic_terrain_before_priority` 只保护接地的目标；Quick Guard 同样只挡正先制。
  - **原 #103（强制换人随机拖人）：** `main/utils.py` 新增 `_random_phaze`，Roar / Whirlwind / Dragon Tail / Circle Throw 与 Red Card 直接从存活替补里随机拖一只上场（含登场钉子与上场特性，不再向被换下一方询问）；无存活替补或 Suction Cups 拒绝时失败。
  - **原 #109（首发第一回合的限制）：** `engine/turn.py` 的 LEAD 分支在 `match_up` 之后立即 `finish_turn`，Arena Trap / Shadow Tag / Magnet Pull 困住首发从第一回合起生效（`test_a_lead_is_not_held_before_the_first_turn_has_ended` 改写为held版本）。
  - **原 #176（重力接地）：** `engine/queries.py:imm_ground` 经 `hooks.ask_field('grounded', ...)` 让重力使所有宝可梦接地；`calc_type_buff` 对接地后的飞行属性不再免疫地面系招式。
  - **原 #177（电气地形接地才防眠）：** `field_settle.py:the_electric_terrain_before_status` 加 `not imm_ground(pkm, env)`。
  - **原 #189（墙与极光幕不叠加）：** `engine/queries.py:damage` 对 `ask_side('power_and_damage', ...)` 的墙因子只取第一个（反射壁/光墙/极光幕两两叠加仍为 0.5×）；`_was_calc_dmg` 对照同步改为 `elif`。
- **回归测试、语料、基线验证与训练线提示：**
  - 新增 `tests/test_rules_fixes_r7.py`（9 条测试：修复前 9/9 失败，修后 9/9 通过；`mutations_r7.py` 14 项变异检查 **14/14 全见**），归入 `tools/test_groups.py`（`rules` 组，全仓 107 模块 / 8 组，`--check` 通过）。
  - 随机换人使 `forced_by_foe` / `both_in_turn` / `several_pauses` 三个固定场景的种子轨迹偏移：重选种子（分别为 7 / 6 / 3 号配对）并同步 `tests/equivalence_threaded_game.json.gz`、4 份特征夹具与 `test_engine_legal`/`test_engine_turn`/`test_engine_events`/`test_engine_mold_breaker`/`test_equivalence`/`test_session`/`test_replay`/`test_rules_field_query`/`test_rules_field_settle`/`test_rules_status_tables`/`test_rules_volatiles`/`test_rules_settle_items`/`test_rules_status_moves`/`test_rules_settle_moves` 等测试（22 处内联答案改为重力/免疫/随机拖人后的新值）。
  - **完整单提交 L3 门禁 `gate-r7b`（`df635ed`，变基至 `master` `9dbae8c`，`web-r7b` `:30054` 已停）：** 冒烟 5/5 退出码 0（51 s）；全套单元测试（三子模块检出）**`Ran 2140 tests in 954.972s — OK`（2,140 通过、0 失败、0 错误、0 跳过）**；全部 30 份 post-R2 基线（9,150 局/样本）经 `--show 9999` 逐局审计：**8,974 处差异对局/样本 100% 归因于 R3–R7 声明修复，0 未解释、0 崩溃、0 AI 错误**；607 局规则语料在探针下 **607/607 逐局相同**（980 处 / 976 处监视 / 636 个登记处理函数）。
  - **训练线提示：** 既有神经模型检查点训练于上述 9 条规则修复之前；观测与动作编码格式不变，新旧检查点均可加载，但重力、强制换人、冻结/麻痹免疫与解冻相关对局的策略与估值分布会随正确规则产生预期变化。

### #145 — docs: `tests` is now a required check on master (ACCEPTANCE §4)

- **内容（纯文档 L0 改动；分支保护本身于本 PR 开启前经 REST API 落地并回读验证）：**
  - [`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 4 节新增"全量回归由 CI 把关"一段：每个代码 PR 与 `master` 推送按 8 个分组在 CI 跑全部单元测试（纯文档 PR 跑文档检查），汇总到固定检查 `tests`，它已设为 `master` 分支保护必过项；下表 L2、L3 的"全部测试"由 CI 承担，本机不重复全量，等价性证据、冒烟与变异检查仍按级别在本机做。
  - `CLAUDE.md`：CI 工作流说明由"当前以观察模式运行"改为"在每个 PR 与 `master` 推送上运行，固定检查 `tests` 是 `master` 的分支保护必过项"。
  - [`plans/TESTS_OVERHAUL.md`](plans/TESTS_OVERHAUL.md)：状态头与第 3 节更新为"必过检查已开启"（`strict=false`、不要求最新基线、管理员未单独设限），第 4 项前置条件标记完成，后续工作仅余第 3 步夹具解耦/选测器与夜间定时任务。
- **怎样确认：** `GET /repos/.../branches/master/protection` 回读显示 `required_status_checks.checks == [{context: 'tests', app_id: 15368}]`、`strict=false`、`enforce_admins=false`、`allow_force_pushes=false`；本 PR 自身作为纯文档 PR 在必过检查生效后跑 `plan → docs → tests` 全绿（门禁的实地演示）；`python tools/test_groups.py --check` 与 `python tools/check_docs.py --base origin/master --head HEAD` 通过。

### #144 — Stage 5, rule fixes R6-b: implement 6 status-move, volatile, and field-condition issues (pending issues 42, 43, 85, 138, 191, 199)

**架构重构阶段 5 规则修复 R6-b（6 条状态招式、易变状态与场地条件修复）：** 关闭待修清单原 #42（Tailwind / Safeguard / Mat Block / Mist / 鬼系 Curse / Ingrain / Aqua Ring / Perish Song 八项场地与易变效果）、#43（22 个未处理变化招式：After You / Quash / Instruct / Power Split / Guard Split / Psycho Shift / Entrainment / Bestow / Switcheroo / Venom Drench / Refresh / Acupressure / Camouflage / Copycat / Me First / Mimic / Mirror Move / Nature Power / Assist / Recycle / Reflect Type / Spite）、#85（Heal Block 阻断回复招式与治疗）、#138（9 个无效果易变招式：Laser Focus / Bide / Charge / Electrify / Helping Hand / Powder / Rage Powder / Snatch / Spotlight）、#191（Crafty Shield 挡不住变化招式）与 #199（Fairy Lock / Ion Deluge & Plasma Fists / Lucky Chant / Wide Guard），全部 6 条移出待修清单（并同步清理 R6-a 总览表残留的 18 行）。规则层新增 **54** 个登记处理函数（`582 → 636`）、1 个新钩子点 `before_heal`（激活钩子点 `166 → 175`），场地状态未读清单归零（`field.UNREAD == ()`），规则语料扩至 **607 局**（607/607 一致）。全部修复均带有先失败回归测试（22/22 失败，修后 22/22 通过）、逐项撤回变异检查（51/51 全见）、单提交完整 L3 门禁（`2,130/2,130 OK`、0 失败、0 错误、0 跳过；冒烟 5/5 过）以及全部 30 份 post-R2 基线逐局审计（8,974 处差异对局/样本 100% 归因于声明修复，0 未解释、0 崩溃、0 AI 错误）。

- **修复内容（对照 Pokémon Showdown 第七世代实现）：**
  - **原 #42（8 项场地与易变效果）：** `field_query.py` 新增 `@field('stats', 'tailwind')`（速度 ×2，接入 `queries.stat_values`）；`field_settle.py` 新增 `safeguard_before_status`（阻挡对方异常、混乱与哈欠，自身 `Rest`/毒宝珠/火焰宝珠传 `self_inflicted=True`，穿透无视）、`mat_block_before_move`（与 `first_turn_only_gate` 联动，仅首回合挡下带 `protect` 标志的攻击招式）与 `mist_before_stat_drop`（在 `mon.boost` 挡对方降能力，`apply_status_fields` 与 `defog` 补传 `src=user`）；`status_settle.py` 新增鬼系 `curse_at_end_of_turn`（回合末扣 1/4 最大 HP）、`ingrain`（回合末回 1/16 `drain=True`、困住主动换人且 Shed Shell 可逃、阻挡强制换人、在 `engine/queries.py:imm_ground` 接地）、`aquaring`（按第七世代 Showdown/52poke 官方规则回合末回 1/16 `drain=True`）；`Pokemon.perish_count`（纳入 `MON_VALUE`，倒下/下场清零、Baton Pass 继承）与 `@move('perishsong')`（`sound_blocked` 判隔音免疫，倒数 `4→3→2→1→0` 倒下；`queries.turned_away` 跳过 `target == 'all'`）。
  - **原 #43（22 个变化招式）：** 在 `main/utils.py` 提炼 `_execute_move` 与带 `_call_depth` 递归保护的 `_run_called_move`，新增 `Env.last_move`（纳入 `OF_THE_FIELD` 与 `AFieldAsTold.HIDDEN`）；在 `engine/rules/moves_status.py` 与 `moves.py` 声明表完整实现全部 22 招（含 `After You`/`Quash`/`Instruct`、`Power Split`/`Guard Split`、`Psycho Shift`、`Entrainment`、`Bestow`/`Switcheroo`、`Venom Drench`/`Refresh`/`Acupressure`/`Camouflage`、`Copycat`/`Me First`/`Mimic`（下场复原 `base_info`）/`Mirror Move`/`Nature Power`/`Assist`、`Recycle`/`Reflect Type`/`Spite`）。
  - **原 #85（Heal Block）：** 登记 `may_switch_or_act`（`legality.HEAL_BLOCKED`）、`before_move`（`resolve_move` 阻断 `heal` 招式）与新钩子点 `before_heal`（`mon.heal(..., blockable=False)` 阻断回复招式、吸取、`Wish`、`Leech Seed`、`Ingrain`、`Aqua Ring`、`Rest` 与 Z 回复，按第七世代规则不阻断剩饭/黑色污泥/树果/替身）。
  - **原 #138（9 个易变招式）：** 将 9 招迁入 `volatiles.COUNTED` 与 `engine/ids.py:vstatus_turn` 正常回合末倒数（同时在 `engine/project.py` 保持 `LEFT` 与信息契约及神经编码 `MAPPING=1` 对齐）；实现 `Laser Focus`（要害 +3）、`Charge`（电招 ×2）、`Bide`（`Pokemon.bide_damage`，1–2 回合 `hold` 蓄力，第 3 回合 2× 固定反击无视属性免疫）、`Electrify`（改目标本回合招式为电系）、`Powder`（火招扣 1/4 最大 HP 并取消）、`Snatch`（抢夺 `snatch` 招式并在 `_execute_move` 互换 `user, target`）、`Helping Hand`（单打失败）及 `Rage Powder`/`Spotlight` 1 回合倒计时。
  - **原 #191 & #199（Crafty Shield、Fairy Lock、Ion Deluge / Plasma Fists、Lucky Chant、Wide Guard）：** 修正 `crafty_shield_before_move` 拦截对方单体/敌侧变化招式；`Fairy Lock`（2 回合，`fairylock` 在 `switch_limit` 困住非幽灵且无 Shed Shell 者）；`Ion Deluge`（一般系改电系）与 `Plasma Fists`（`after_attack` 展开 `iondeluge`）；`Lucky Chant`（`block_critical_hit`，接入 `queries.crit_chance(..., env=None)`）；`Wide Guard`（拦截 `allAdjacent`/`allAdjacentFoes`）。
- **回归测试、语料、基线验证与训练线提示：**
  - 新增 `tests/test_rules_fixes_r6b.py`（22 条测试：旧代码 `82bf3bc` 上 22/22 失败，修后 22/22 通过；`mutations_r6b.py` 51 项变异检查 **51/51 全见**），归入 `tools/test_groups.py`（`rules` 组，全仓 106 模块 / 8 组，`--check` 通过）。
  - 规则语料由 591 局扩至 **607 局**（补入 16 局 R6-b 场景），同步 `tests/equivalence_threaded_game.json.gz`、`tests/status_handler_turns.json.gz` 及 `test_engine_legal`/`test_engine_project`/`test_engine_queries`/`test_engine_turn`/`test_rules_field`/`test_rules_field_settle`/`test_rules_move_tables`/`test_rules_registry`/`test_rules_status_tables`/`test_smart_ai`。
  - **完整单提交 L3 门禁 `gate-r6b-final`（`2b91dd8`，变基至 `master` `ffd0ac8` 后复验 PR #135/#142 相关用例 25/25 通过）：** 冒烟 5/5 退出码 0（53 s）；全套单元测试（三子模块检出，`web-r6b-final` `:30053` 已停）**`Ran 2130 tests in 856.973s — OK`（2,130 通过、0 失败、0 错误、0 跳过）**；全部 30 份 post-R2 基线（9,150 局/样本）经 `--show 9999` 逐局审计：**8,974 处差异对局/样本 100% 归因于 R3–R6-b 声明修复，0 未解释、0 崩溃、0 AI 错误**；607 局规则语料在探针下 **607/607 逐局相同**（978 处 / 974 处监视 / 636 个登记处理函数）。
  - **训练线提示：** 既有神经模型检查点训练于上述状态招式、易变状态与场地条件修复之前；`engine/project.py:LEFT` 与编码映射 `MAPPING=1` 保持不变，全部旧检查点均可正常加载。

### #143 — Stage 5, rule fixes R6-a: fix 18 move-mechanics rules (pending issues 5, 7, 9–11, 13, 24, 33, 36–38, 44–46, 66, 178, 180, 190)

**架构重构阶段 5 规则修复 R6-a（18 条招式机制修复）：** 关闭待修清单原 #5（Rest 睡眠时长/满血/重复使用/换状态）、#7（Snore 睡眠可用与清醒失败）、#9（锁定/蓄力招式被打断后残留）、#10（离场二回合招式首回合未离场且未加 Dive）、#11（二回合蓄力计数不重置致后续变三回合）、#13（锁定/蓄力续回合重复扣 PP）、#24（Future Sight / Doom Desire 当回合即结算伤害）、#33（Focus Punch 受击不打断）、#36（Struggle 属性相性/STAB/反伤错误）、#37（Sleep Talk 抽到禁招与 PP/专爱错扣）、#38（Transform 共享招式与 PP 列表而非独立 5 PP）、#44（8 个 0 威力攻击招式 Super Fang / Frustration / Flail / Reversal / Wring Out / Crush Grip / Punishment / Beat Up）、#45 & #190（击中要害未无视不利攻防等级与光墙/反射壁/极光幕）、#46（ignoreDefensive 招式未无视防守等级）、#66（回合中替补上场 Fake Out / First Impression 失效）、#178（Mind Blown 反伤 `perc=50` 错写）与 #180（KO 或打在替身上时吸取/反伤计算为 0），全部 18 条移出待修清单。规则层新增 15 个登记处理函数（`567 → 582`）与 3 个新钩子点（`before_turn`、`future_attack`、`hit_powers`，激活钩子点 `162 → 166`），接入 `data/dex.py` 的 `sleepUsable`、`struggleRecoil`、`ignoreDefensive` 三字段，并同步校准 `SmartAI._track_move` 的两回合蓄力与离场追踪。全部修复均带有先失败回归测试（17/17 失败，修后 17/17 通过）、逐项撤回变异检查（34/34 全见）、单提交完整 L3 门禁（`2,108/2,108 OK`、0 失败、0 错误、0 跳过；冒烟 5/5 过）以及全部 30 份 post-R2 基线逐局审计（8,974 处差异对局/样本 100% 归因于声明修复，0 未解释、0 崩溃、0 AI 错误）。

- **修复内容（对照 Pokémon Showdown 第七世代实现）：**
  - **原 #5 & #7（Rest、Snore 与 Sleep Talk 门禁）：** `moves_status.py:rest` 满血报 `0heal`、已睡报 `fail`，否则先走全部阻睡检查再经 `add_status(..., fixed_turns=2, replace=True)` 覆写为固定 2 回合睡眠并回满血；接入 `data/dex.py` 的 `sleepUsable`，`status_settle.py:before_sleep_move` 放行 `sleepUsable` 招式，新增 `@move('before_move_gate', 'snore')`（清醒时失败）并修正 `sleep_talk_gate` 与 `statuses.STATUSES['slp'].read_by`。
  - **原 #9、#10、#11 & #13（锁定、二回合蓄力与离场招式）：** `Utils._abort_move` 在招式提前打断/失败时统一清除 `destinybond`、`lock_move`、`charge`/`charge_round`/`off_field`，`move_hits` 在目标倒下或未命中时同步解除锁定；`moves.py:OFF_FIELD_MOVES` 补入 `Dive`，`effects/attack.py:apply_charge_and_off_field` 首回合蓄力清零 `charge_round` 并置 `off_field`、次回合出招清零 `charge_round` 与 `off_field`；`resolve_move` 续回合不重复扣 PP；同步校准 `ai/smart_ai/brain.py` 的 `_OFF_FIELD` 与 `_track_move` 及 `tests/test_smart_ai.py`。
  - **原 #24（Future Sight / Doom Desire）：** 在 `field.py:SLOT_CONDITIONS` 新增 `'future'` 行并在 `hooks.py` / `field_settle.py` 登记 `future_attack`；`mon.py:add_future` 写入纯值字典并公告 `predict`，`resolve_move` 拦截 `isFutureMove` 不在当回合造成伤害，`TurnFlow._play` 回合末在 `_exits_first` 与 `check_switch` 前调用 `utils.step_future` 两回合后按第五世代起属性相性结算（同步 `field_like`）。
  - **原 #33（Focus Punch）：** 新增 `Pokemon.focus_punch`（纳入 `MON_VALUE`）与 `before_turn` 钩子点，`TurnFlow._open_turn` 调用 `utils.open_turn` 触发 `focus_punch_prepare`，本体直伤（不含替身与画皮）打断蓄力，`focus_punch_gate` 报 `lost_focus` 失败。
  - **原 #36（Struggle）：** 接入 `struggleRecoil`，登记 `type_effectiveness`/`bypass_type_immunity` 使挣扎无视属性免疫与神奇守护、不吃 STAB 与皮肤类改属性、造成 `max(1, round(maxHP / 4))` 无视魔法防守与坚硬脑袋的直接反伤（`damage(..., direct=True)`）。
  - **原 #37（Sleep Talk）：** `moves.py` 新增 `SLEEP_TALK_UNUSABLE`，`mon.py:get_random_move` 过滤禁招与蓄力招式，无可抽招式时扣 Sleep Talk 自身 PP 并报 `fail`；正常发动扣 Sleep Talk 自身 PP 与专爱锁定。
  - **原 #38（Transform）：** `mon.py:transpose` 将 `attr`、`moves`、`move_infos` 深拷贝为独立列表并设 `pp`/`maxpp` 为 5；`engine/turn.py` 将 `'attr'` 由 `MON_ONCE` 迁至 `MON_OWN`。
  - **原 #44（8 个 0 威力攻击招式）：** 登记 `superfang`（`fixed_damage` 减半）、`frustration`（102）、`flail`/`reversal`（第七世代 48 档 20–200）、`wringout`/`crushgrip`、`punishment` 与多段按队伍健康成员物攻种族值分击结算的 `beatup`（新钩子 `hit_powers`，跳过亲子爱）。
  - **原 #45、#46 & #190（击中要害与 `ignoreDefensive`）：** 接入 `ignoreDefensive`；`queries.py:attack_defense(..., crit=False)` 对 `ignoreDefensive` 无视防守等级（己方纯朴除外）、对要害无视攻方负等级与防方正等级；`Damage` 新增 `crit_before`/`crit_other` 槽位使要害绕过双墙与极光幕且不改动非要害与 AI 估值接口。
  - **原 #66（中盘换入 Fake Out / First Impression）：** 新增 `Pokemon.just_switched`（纳入 `MON_VALUE`），回合中换入后保留 `switch_on` 至下一回合。
  - **原 #178 & #180（Mind Blown 反伤、KO/替身吸取与反伤）：** `mind_blown_recoil` 修正 `perc=50 → 1 / 2`；`mon.py:damage` 击倒时返回实际扣血、打在替身上返回负的实际伤替身量，`effect_move` 汇总 `dealt_total` 交 `apply_drain` 与 `apply_recoil`。
- **回归测试、语料、基线验证与训练线提示：**
  - 新增 `tests/test_rules_fixes_r6a.py`（17 条测试：旧代码 `ee857f6` 上 17/17 失败，修后 17/17 通过；`mutations_r6a.py` 34 项变异检查 **34/34 全见**），归入 `tools/test_groups.py`（`rules` 组，全仓 105 模块 / 8 组，`--check` 通过）。
  - 规则语料由 583 局扩至 **591 局**（补入 8 局 R6-a 招式场景），重选 `timeout`、`both_replacement`、`smart`、`forced_by_foe` 场景种子并同步 `tests/equivalence_threaded_game.json.gz`、3 份录制特征夹具与 `test_engine_queries`/`test_old_ai_queries`/`test_engine_turn`/`test_battle_steps`/`test_replay`/`test_smart_ai` 等测试。
  - **完整单提交 L3 门禁 `gate-r6a-final`（`e7d7e39`，变基至 R5 `5f7b211` 对应 `4a30f89` 文件树逐字节一致，基线 `0f26775`）：** 冒烟 5/5 退出码 0（35 s）；全套单元测试（三子模块检出，`web-r6a-3` `:30052` 已停）**`Ran 2108 tests in 836.018s — OK`（2,108 通过、0 失败、0 错误、0 跳过）**；全部 30 份 post-R2 基线（9,150 局/样本）经 `--show 9999` 逐局审计：**8,974 处差异对局/样本 100% 归因于 R3/R4-a/R4-b/R5/R6-a 声明修复，0 未解释、0 崩溃、0 AI 错误**；591 局规则语料在探针下 **591/591 逐局相同**（882 处 / 880 处监视 / 582 个登记处理函数）。
  - **训练线提示：** 既有神经模型检查点训练于上述 18 条招式机制修复（含要害无视墙与不利等级、KO/替身吸取反伤、Rest/Sleep Talk/Transform/Future Sight/Focus Punch/Struggle/Fake Out）之前；观测与动作编码格式不变，新旧检查点均可加载，但受影响对局的策略与估值分布会随正确规则产生预期变化。

### #142 — tools/check_ci_run: allow skipped matrix placeholder job on docs-only PRs

- **修复前：** 纯文档 PR 在真实 GitHub Actions 上运行时（如 PR #141 run `49192693485`），被 `if: needs.plan.outputs.docs_only != 'true'` 跳过的矩阵作业仍会在 Actions Jobs API 里返回一条占位记录 `group / ${{ matrix.group }}`（`status='completed'`、`conclusion='skipped'`）。`tools/check_ci_run.py:verify_run` 未排除 `conclusion == 'skipped'` 的条目，导致汇总检查 `tests` 误报 `unexpected group jobs ran on docs-only PR` 并失败；同时 `format_timing_report` 也会把该 0.0s 占位条目打印成最慢分片。
- **修复后：** `verify_run` 在纯文档路径下仅对实际执行（`conclusion != 'skipped'`）的 `group / *` 作业报错；`format_timing_report` 计算最慢分片时跳过 `conclusion == 'skipped'` 的条目。
- **怎样确认：** 在 `tests/test_ci_tools.py` 新增 `test_docs_only_path_allows_skipped_group_placeholder_and_rejects_ran_group`（修复前失败，修复后 17/17 通过）；拿真实 run `49192693485` 的 Jobs API 返回离线复跑 `tools/check_ci_run.py` 通过（`Aggregate check OK` 且不再误报最慢分片）；`tools/test_groups.py --check`（105 模块 / 8 组）、`tools/check_docs.py` 与冒烟 1a、1b 通过。

### #141 — docs: record CI observation-period timings and negative verification

- **内容（纯文档 L0 改动，同步实地验证 CI 纯文档路径 `plan → docs → tests`）：**
  - 按 2026-12-13 至 12-14 共 15 次真实 GitHub Actions `ubuntu-24.04` runner 运行（8 次首次全绿轮总墙钟中位 300 秒 / 范围 286–384 秒，8 分片测试步骤中位之和 14.3 分钟）校准 `CLAUDE.md` 的 8 组测试耗时说明。
  - 在 `docs/plans/TESTS_OVERHAUL.md` 新增第 2.4 节，补录 15 轮实测耗时表以及真实 GitHub PR 上的全部正反例验证记录（代码 PR 全绿、测试失败拉红、缺 `numpy`/缺 `games/pokeshark` 触发 `ModuleNotFoundError` 与 `SKIP_MISMATCH` 拉红、缺分片时即便已跑分片全绿仍由 Jobs API 拉红、纯文档路径 `docs_only=true` 跳过代码矩阵并令 `tests` 变绿），并更新第 3 节前置条件状态。
- **怎样确认：** 首次实跑（run `49192693485`）`plan`/`docs` 通过、矩阵跳过，并暴露矩阵占位作业误报问题（已在 PR #142 修复）；rebase 至 #135/#142 合入后的 `master` 复跑，`plan → docs → tests` 全绿（纯文档路径实地验证完成）。`python tools/test_groups.py --check`（105 模块 / 8 组）与 `python tools/test_groups.py --docs-only --base origin/master --head HEAD --why`（返回 `true`）、`python tools/check_docs.py --base origin/master --head HEAD` 通过。

### #139 — Stage 5, rule fixes R5: fix 10 held-item rules and White Herb crash (pending issues 82, 84, 105, 175, 181, 183, 195, 196, 197, 203)

**架构重构阶段 5 规则修复 R5（全部 10 条道具规则与 P1 崩溃）：** 关闭待修清单原 #82（专属 Z 纯晶）、#84（Thick Club / Soul Dew / Bright Powder / Weakness Policy / Power Herb 五种未实现道具）、#105（被强制换下后场下误触逃出包带）、#175（Air Balloon 恒不生效）、#181（Eject Button / Red Card 被变化招式触发）、#183（Big Root 误放大自我回复）、#195（Knock Off / Trick / Magician 拿走不可移除道具与 Sticky Hold 道具）、#196（Trick 顺序反了导致复制或误移）、#197（Thief / Covet 不偷道具）及 P1 崩溃原 #203（White Herb `emit` 漏传 `actor` 致 `BattleLog` 抛 `TypeError`），全部 10 条移出待修清单（全仓 500 套预置队伍携带的 137 种道具中，除 3 枚原初/白金宝珠变身机制外 134/137 种已全部支持）。规则层新增 9 个登记处理函数（`558 → 567`）与 1 个新钩子点 `before_charge`（激活钩子点 `160 → 162`）。全部修复均带有先失败回归测试（18/18 失败，修后 18/18 通过）、逐项撤回变异检查（30/30 全见）、完整 L3 门禁（`2,091/2,091 OK`、0 失败、0 错误、0 跳过；冒烟 5/5 过）以及全部 30 份 post-R2 基线逐局审计（6,114 处差异对局/样本 100% 归因于声明修复，0 未解释、0 崩溃、0 AI 错误）。

- **修复内容（对照 Pokémon Showdown 第七世代实现）：**
  - **原 #203（P1 崩溃，White Herb）：** 将 `white_herb` 从 `before_stat_drop` 迁至 `after_stat_drop`，`emit(log, actor=pkm, event='+whiteherb', players=players)` 补齐 `actor`/`players`，并在多段降能力招式（`Close Combat`、`Superpower`、`Parting Shot` 等经 `defer_herb`）结束后一次性复原全部 `< 0` 能力等级（无负等级时不触发，且在 Clear Body / Defiant / Competitive 之后结算）。
  - **原 #82（专属 Z 纯晶）：** 在 `engine/rules/items.py` 新增全部 17 种第七世代物种专属 Z 纯晶表 `EXCLUSIVE_Z_CRYSTALS`（`Z_CRYSTALS` 保持 18 种属性 Z 石以守住桌面/网页素材校验）与 `z_move_compatible(name, species, move)`；`engine/queries.py:gen_z_move(move, item=None)` 生成真实专属 Z 招式（接入 `engine/turn.py`、`ai/smart_ai/brain.py`、`ai/neural/shadow.py`），并登记 `genesissupernova`（展开精神场地）与 `clangoroussoulblaze`（五项能力 +1）；鉴于 Ultra Burst 尚未实现，放行 `Necrozma-Dusk-Mane` / `Necrozma-Dawn-Wings` 使用 `Ultranecrozium Z`。
  - **原 #84（五种未实现道具）：** `Thick Club`（`@item('stats', 'thickclub')`，可拉可拉/嘎啦嘎啦物攻 ×2）、`Soul Dew`（按第七世代官方规则：`@item('offensive_damage_item', 'souldew')`，拉帝亚斯/拉帝欧斯超能与龙系招式威力 ×1.2）、`Bright Powder`（`@item('accuracy_target', 'brightpowder')`，对手命中 ×0.9）、`Weakness Policy`（`@item('after_damage', 'weaknesspolicy')`，受到非固定伤害直接效果绝佳攻击且存活、攻/特攻未满 +6 时双攻 +2）与 `Power Herb`（`@item('before_charge', 'powerherb')`，日光优先级检查后消耗跳过蓄力回合且不置 `off_field`，公告 `+powerherb`）。
  - **原 #175（Air Balloon）：** 删去 `is AIR_BALLOON` 对象同一性错误比较；空气气球正常提供离地状态、入场公告（重力下不公告，已登记进 `field.py:PSEUDO_WEATHER['gravity'].read_by`），仅受直接攻击（`user is not None`）时爆裂并消耗，间接伤害不爆。
  - **原 #105 & #181（Eject Button / Red Card）：** `main/utils.py:move_after_hit` 仅在非变化招式（`move['category'] != 'Status'`）、目标仍存活且仍为场上主力（`players[target.pid].get_pivot() is target`）时问 `after_hit_switch`。
  - **原 #183（Big Root）：** `engine/mon.py:heal(..., drain=False)` 传 `drain` 给 `big_root(val, drain=False)`；仅 `apply_drain`、寄生种子吸取与 `strength_sap` 传 `drain=True`，自我回复招式不再被放大。
  - **原 #195、#196 & #197（不可移除道具、Sticky Hold、Trick、Thief & Covet）：** 统一 `items.is_unremovable(name, holder=None)`（标准化形态键 `_species_key` 兼容 `Seen` 小写无连字符物种名），保护全部属性/专属 Z 纯晶、对应物种超级石（异物种超级石可被移除）、阿尔宙斯石板、银伴战兽存储碟、盖诺赛克特卡带（`DRIVES`）与原始/白金宝珠（`SPECIES_ORBS`）；`lose_item(..., source=None)` 强制校验 Sticky Hold（公告特性）并清理残留 `choice_move`；`Pokemon.can_lose_item` 与 `knock_off_power` 统一调用 `is_unremovable`；`Trick` 先校双方空手、Sticky Hold 与双边可移除性再交换（按官方规则单边无道具时正常转移且不复制）；登记 `@move('on_hit', 'thief')` 与 `@move('on_hit', 'covet')` 在使用者存活且无道具时偷取可移除道具。
- **回归测试、语料、基线验证与训练线提示：**
  - 新增 `tests/test_rules_fixes_r5.py`（18 条测试：旧代码 `6726da1` 上 18/18 失败含 2 处 `#203` `TypeError`，修后 18/18 通过；`mutations_r5.py` 30 项变异检查 **30/30 全见**），登记进 `tools/test_groups.py`（`rules` 组，全仓 104 模块 / 8 组，`--check` 通过）。
  - 规则语料由 571 局扩至 **583 局**（补入 12 局 R5 道具场景），顺带修复被原 `#105` 掩盖的 `tests/test_equivalence.py:120` `features()` 少截 1 步（`points[back:i + 1]`），重选 `hazard_faint`（种子 31）与 `several_pauses`（种子 88）特征种子，重录 `tests/equivalence_threaded_game.json.gz` 并同步 8 份道具/查询夹具与测试。
  - **完整 L3 门禁 `gate-r5`（`ee857f6`，基线 `0f26775`，首轮一次全绿）：** 冒烟 5/5 退出码 0（34 s）；全套单元测试（三子模块检出，`web-r5` `:30051` 已停）**`Ran 2091 tests in 831.726s — OK`（2,091 通过、0 失败、0 错误、0 跳过）**；全部 30 份 post-R2 基线（9,150 局/样本）经 `--show 9999` 逐局审计：**6,114 处差异对局/样本 100% 归因于 R3/R4-a/R4-b/R5 声明修复，0 未解释、0 崩溃、0 AI 错误**；583 局规则语料在探针下 **583/583 逐局相同**（863 处 / 861 处监视 / 567 个登记处理函数）。
  - **训练线提示：** 既有神经模型检查点训练于专属 Z 石（101 套预置）、五种无效果道具（43 套）、Air Balloon、Knock Off/Trick/Thief/Covet 不可移除保护与 Big Root/Eject Button/White Herb 修复之前；观测与动作编码格式不变，新旧检查点均可加载，但受影响对局的策略与估值分布会随正确道具规则产生预期变化。

### #138 — Stage 5, rule fixes R4-b: implement Primal weathers and 12 abilities (pending issues 126, 186)

**架构重构阶段 5 规则修复 R4-b（3 个原始/超级天气特性 + 12 个未实现特性，共 15 个特性；R4 收尾）：** 关闭待修清单原 #126（Desolate Land、Primordial Sea、Delta Stream）与原 #186（Justified、Cursed Body、Early Bird、Queenly Majesty、Telepathy、Aura Break、Bad Dreams、Corrosion、Parental Bond、Surge Surfer、Symbiosis、Neutralizing Gas）全部移出待修清单（全仓 500 套预置队伍携带的 131 种特性至此 100% 实现）。经规则层新增 34 个登记处理函数（`524 → 558`）与 7 个新钩子点（`suppress_abilities`、`sleep_countdown`、`reverse_aura`、`bypass_status_immunity`、`extra_hit`、`after_hit_by_move`、`ally_item_used`，激活钩子点 `149 → 160`）。全部修复均带有先失败回归测试（17/17 失败，修后 17/17 通过）、逐项撤回变异检查（24/24 全见）、完整 L3 门禁（`2,073/2,073 OK`、0 失败、0 错误、0 跳过；冒烟 5/5 过）以及全部 30 份 post-R2 基线逐局审计（5,631 处差异对局/样本 100% 归因于声明修复，0 未解释、0 崩溃、0 AI 错误）。

- **修复内容（对照 Pokémon Showdown 第七世代实现）：**
  - **原 #126（Desolate Land / Primordial Sea / Delta Stream 原始天气三特性）：**
    - 在 `engine/rules/field.py:WEATHER` 新增 `desolateland`、`primordialsea`、`deltastream` 三行（`turns=0, counted=None`）与 `PRIMAL_WEATHERS` / `PRIMAL_WEATHER_ABILITY`。
    - `main/env.py` 在 `set_weather` 中实现原始天气优先级（常规天气招式/特性被拦截并报 `fail`，原始天气之间允许互相覆盖），新增 `clear_primal_weather` 在持有者换下/倒下/特性被替换时立即收走（除非对方在场宝可梦同持该特性）。
    - `engine/rules/field_query.py` 复用晴/雨能力值、威伤与命中处理函数并新增 `desolate_land_blocks_water`、`primordial_sea_blocks_fire`（`turned_away` 蒸发/熄灭，在特性吸收前生效）与 `delta_stream_in_effectiveness`（`type_effectiveness` 在 `engine/queries.py:calc_type_buff` 与 `engine/queries.py:turned_away` 双向抹平飞行系弱点）。
    - 同步 `moves_status.py:weather_heal`（晴/终结之地回 2/3，雨/始源之海/沙暴/冰雹回 1/4，乱流按 1/2）、`moves_settle.py:weather_ball`、`effects/attack.py:apply_charge_and_off_field`、`abilities.py`/`ability_status.py` 晴雨特性，以及 `main/log.py`、`ui/format.py`、`main/beats.py` & `web/fx.js`（复用日照/雨天常驻片段）、`engine/project.py:WEATHERS`、`ai/neural/encode.py`（映射进既有 5 槽 `WEATHERS`，`FIELD_FEATS` 与 `MAPPING = 1` 不变）与 `ai/smart_ai/{evaluate,brain}.py`。
  - **原 #186（12 个未实现特性）：**
    - `Justified`（`abilities.py:after_damage`，受恶系招式攻击提升物攻 +1）、`Cursed Body`（`ability_hit.py:after_hit_by_move`，受直接攻击 30% 定身，倒下亦触发）、`Early Bird`（`ability_query.py:sleep_countdown` 返回 2，配合 `status_settle.py:before_sleep_move` 睡眠倒数加倍）、`Queenly Majesty`（`ability_move.py:before_priority` 拦截先制度 > 0 对对手招式）、`Telepathy`（`ability_query.py:turned_away` 免疫己方攻击）、`Aura Break`（`ability_entry.py` 入场公告 + `ability_query.py:reverse_aura` 将暗黑/妖精气场由 1.3× 反转为 0.75×）、`Bad Dreams`（`abilities.py:end_of_turn` 使睡眠对手每回合损最大 HP 的 1/8）、`Corrosion`（`ability_query.py:bypass_status_immunity` 允许对毒/钢系施加中毒/剧毒）、`Parental Bond`（`ability_query.py:extra_hit` 返回 0.25，在 `Utils.effect_move` 内执行二段结算且保持 `Utils.calc_dmg` 六参签名不变，段间刷新能力等级并分段结算附加效果）、`Surge Surfer`（`field_query.py:the_electric_terrain_in_the_stats` 电气场地下速度翻倍）、`Symbiosis`（`ability_status.py:ally_item_used` 队友消耗道具时传递自身道具）与 `Neutralizing Gas`（`Env.neutralizing_gas`、`queries.CANT_SUPPRESS_ABILITIES`、`Utils.switch_on` Pass 0 优先抑制、`Env.set_neutralizing_gas` 进退场升降场上光环特性与恢复 `ability`/`activate`）。
    - 统一 6 个场上光环特性（`Air Lock`、`Cloud Nine`、`Desolate Land`、`Primordial Sea`、`Delta Stream`、`Neutralizing Gas`）的 `before_switch_out` 与 `ability_replaced` 生命周期签名，`engine/mon.py` 无硬编码特性名。
- **回归测试、语料、基线验证与训练线提示：**
  - 新增 `tests/test_rules_fixes_r4b.py`（17 条测试：旧代码 `3283062` 上 17/17 失败，修后 17/17 通过；`mutations_r4b.py` 24 项变异检查 **24/24 全见**），登记进 `tools/test_groups.py`（`rules` 组，全仓 103 模块 / 8 组，`--check` 通过）。
  - 规则语料由 568 局扩至 **571 局**（补入 `ability-desolateland-blocks-water`、`ability-primordialsea-blocks-fire`、`ability-surgesurfer-in-electricterrain`），同步更新 `tests/test_rules_registry.py`、`tests/test_rules_field.py`、`tests/test_views.py`、`tests/test_engine_project.py`、`tests/test_engine_queries.py`、`tests/test_old_ai_queries.py`、`tests/test_anim_import.py`、`tests/test_beats.py`、`tests/test_battle_steps.py`、`tests/test_equivalence.py`、`tests/test_session.py` 与 `tests/equivalence_threaded_game.json.gz`。
  - **完整 L3 门禁 `gate-r4b` / `gate-r4b-suite3`（`6726da1` / `50f284d`，基线 `0f26775`）：** 冒烟 5/5 退出码 0（34 s）；全套单元测试（三子模块检出，`web-r4b3` `:30050` 已停）**`Ran 2073 tests in 818.298s — OK`（2,073 通过、0 失败、0 错误、0 跳过）**；全部 30 份 post-R2 基线（9,150 局/样本）经 `--show 9999` 逐局审计：**5,631 处差异对局/样本 100% 归因于 R3/R4-a/R4-b 声明修复，0 未解释、0 崩溃、0 AI 错误**；571 局规则语料在探针下 **571/571 逐局相同**（858 处 / 856 处监视 / 558 个登记处理函数）。
  - **训练线提示：** 既有神经模型检查点训练于原始天气与上述 12 个特性未实现之前（涉及 Ubers 180 套含原始固拉多/原始盖欧卡队伍及 OU/UU 含 Justified/Cursed Body 等特性队伍）；`ai/neural/encode.py` 保持特征维度与 `MAPPING = 1` 不变，新旧检查点仍可加载，但策略与估值分布会在上述对局上发生预期变化。

### #137 — Stage 5, rule fixes R4-a: fix 19 broken abilities (pending issues 34, 51, 52, 54–59, 61, 106, 108, 110, 124, 127, 166, 182, 184, 185)

**架构重构阶段 5 规则修复 R4-a（19 条损坏特性修复）：** 关闭待修清单原 #34、#51、#52、#54–#59、#61、#106、#108、#110、#124、#127、#166、#182、#184、#185 共十九条条目（全部移出待修清单），同步新增 6 个规则层登记处理函数（`518 → 524`，激活钩子点 `146 → 149`，新增查询钩子点 `block_ohko`）、接入 `data/dex.py` 的 `hasCrashDamage` 字段、新增 `Pokemon.truant_loaf`（同步 `MON_VALUE` 与 `SmartAI` 估值 `act_prob`）并在 `engine/project.py:Told` 登记 `+truant` 与 `steal`。全部修复均带有先失败回归测试（22/23 失败 + 1 条 Mold Breaker 对照组通过，修后 23/23 通过）、逐项撤回变异检查（23/23 全见）、完整 L3 门禁（`2,056/2,056 OK`、0 失败、0 错误、0 跳过；冒烟 5/5 过）以及全部 30 份 post-R2 基线逐局审计（4,342 处差异对局/样本 100% 归因于声明修复，0 未解释、0 崩溃、0 AI 错误）。

- **修复内容（对照 Pokémon Showdown 第七世代实现）：**
  - **原 #34（Truant 不生效）：** 在 `Pokemon` 新增驻场标记 `truant_loaf`（`reset`/`faint`/`set_ability`/`mega_evolve` 清零，纳入 `MON_VALUE`），在 `ability_move.py` 登记 `@ability('before_move', 'truant')` 隔回合懒惰并公告 `+truant`，`ability_query.py:loafs` 改为读 `pkm.truant_loaf`，`ai/smart_ai/evaluate.py:act_prob` 在懒惰回合返回 `0.0`，`Told.acted` 登记 `+truant`。
  - **原 #51 与 #110（Shadow Tag / Magnet Pull / Arena Trap 困人判断错误）：** `engine/legality.py:switch_limit` 改为把被困宝可梦 `pkm`（而非 `target`）传给 `trap_opponent`；在 `ability_query.py` 登记 `shadow_tag`（幽灵系与同带 Shadow Tag 者可逃），同步给 `magnet_pull`（仅钢系且非幽灵）与 `arena_trap`（被困方接地且非幽灵）补齐幽灵系免疫。
  - **原 #52（Sturdy 未实现）：** 在 `engine/hooks.py` 新增 `block_ohko` 查询钩子点并在 `ability_query.py` 登记 `sturdy`（由 `queries.turned_away` 拦截一击必杀，可被 Mold Breaker 穿透）；在 `abilities.py` 登记 `@ability('before_faint', 'sturdy')` 于满血受对手攻击致死时以 1 HP 存活（优先于 Focus Sash，同样可被 Mold Breaker 穿透）。
  - **原 #54（Sand Force 无效且不免疫沙暴伤害）：** `ability_query.py:sand_force` 修复 `env.weather == 'Sandstorm'` 字符串比较（原误比 `Weather.Sandstorm` 整数枚举），并在 `abilities.py` 登记 `@ability('weather_at_end_of_turn', 'sandforce')` 免疫沙暴回合末伤害，同步登记至 `field.py:WEATHER['Sandstorm'].read_by`。
  - **原 #55（Reckless 无效）：** 将 `data/dex.py` 的 `hasCrashDamage` 由 `unwired` 转为 `read`，`ability_query.py:reckless` 改为判断 `'recoil' in move or move.get('hasCrashDamage')`（排除无 `recoil` 字段的 `Struggle`）。
  - **原 #56（Hustle 不加攻击）：** 在 `ability_query.py` 登记 `@ability('stats', 'hustle')` 使物攻 ×1.5（保留既有物理招式命中 ×0.8）。
  - **原 #57（Big Pecks 保护的是攻击）：** `ability_status.py:big_pecks` 改为保护 `stat == 'def'`（替代原 `'atk'`）。
  - **原 #58（Cute Charm 永远不触发）：** `ability_hit.py:cute_charm` 检查 `target.alive` 并传入 `user=target`（防守方而非攻击方自己），`status_settle.py:apply_attract` 同步要求施加方存活。
  - **原 #59（Oblivious 不拦截挑拨和着迷）：** `ability_status.py:oblivious` 改为在 `key in ('attract', 'taunt')` 时公告特性并返回 `True`，`engine/mon.py:add_vstate` 收到 `True` 时中止挂状态并返回 `False`。
  - **原 #61（Clear Body 等特性不挡黏黏网）：** `field_settle.py:sticky_web_on_entry` 传 `src=foe, bypass_sub=True` 调用 `boost`，使 Clear Body / White Smoke / Full Metal Body 正常拦截，且 Defiant / Competitive 正常响应。
  - **原 #106（Emergency Exit 混乱自伤 / Sheer Force 触发异常）：** `mon.damage` 与 `abilities.py:emergency_exit` 新增 `suppress_exit` 标志；`main/utils.py` 对混乱自伤和 Sheer Force 生效招式传 `suppress_exit=True`（Mold Breaker 攻击照常触发逃脱）。
  - **原 #108（Unnerve 下树果隔次失效）：** `engine/queries.py:item_in_force` 改为检查 `pkm.base_item`（而非上次被清空的 `pkm.item`），消除交替失效。
  - **原 #124（Air Lock / Cloud Nine 登场不生效、下场/倒下计数失衡）：** `ability_entry.py` 新增 `suppress_weather` 在 `switch_in` 时 `env.set_air_lock(1)`；`imposter`/`trace` 传 `entering=True` 避免重复加数；`env.set_air_lock` 夹紧非负；`mon.faint` 仅在存活转倒下时执行 `before_switch_out`、`mon.switch` 仅对存活离场方执行、`mon.mega_evolve` 在脱离气闸/无关天气时同步减 1。
  - **原 #127（Pickpocket 写成 Magician）：** 拆分为防守方接触触发的 `pickpocket`（`contact_after_item`，经 `attack.py:apply_contact` 透传 `lose_item`）与攻击方命中触发的 `magician`（`item_after_hit`），分别公告窃取者特性并报告 `steal` 事件（`Told` 同步标记被偷方道具消失）。
  - **原 #166（Pressure 扣成负 PP 导致招式无限用）：** `main/pokemon.py:loss_pp` 夹紧至 `max(0, ...)`，`engine/legality.py:move_limits` 改为 `pkm.pp[move_id] <= 0`。
  - **原 #182（Color Change 把宝可梦变成 `NoAttr`）：** `main/utils.py:effect_move` 调用 `damage` 时传入 `attr=move['type']`，`abilities.py:color_change` 过滤 `NoAttr` 与已有属性。
  - **原 #184（Magic Guard 下寄生种子仍给种下者回血）：** `engine/mon.py:end_turn` 结算 `leechseed` 前检查 `before_damage` 且仅在 `dmg > 0` 时给对方回血。
  - **原 #185（被同命带走的攻击方仍触发 Moxie / Beast Boost / Battle Bond）：** `engine/mon.py:damage` 在 Destiny Bond 带走攻击方后重新检查 `if user.alive:` 再触发 `after_dealing_damage`。
- **回归测试、语料与基线验证：**
  - 新增 `tests/test_rules_fixes_r4a.py`（23 条测试：旧代码 `3933430` 上 22/23 失败共 26 处断言失败 + 1 条 Mold Breaker 对照组通过，修后 23/23 通过；`mutations_r4a.py` 23 项变异检查 **23/23 全见**），登记进 `tools/test_groups.py`（`rules` 组，全仓 102 模块 / 8 组，`--check` 通过）。
  - 规则语料由 567 局扩至 **568 局**（补入 `ability-shadowtag-traps`，旧 567 局中仅 8 局因本轮声明修复变化），并同步更新 5 份特性特征夹具、`tests/test_engine_project.py`（Kecleon 改用 `Bite`）、`tests/test_engine_queries.py`（补 `Sturdy against OHKO` 分支覆盖）、`tests/test_rules_registry.py`、`tests/equivalence_scenarios.json`（消除 #166 无限 PP 假超时并重选 `timeout`/`forced_by_foe`/`several_pauses` 种子）、`tests/equivalence_threaded_game.json.gz` 与 `tests/test_session.py`。
  - **完整 L3 门禁 `gate-r4a`（`5a61842`，基线 `0f26775`）：** 冒烟 5/5 退出码 0（32 s）；全套单元测试（三子模块检出，`web-r4a` `:30049` 已停）**`Ran 2056 tests in 836.508s — OK`（2,056 通过、0 失败、0 错误、0 跳过）**；全部 30 份 post-R2 基线（9,150 局/样本）经 `--show 9999` 逐局审计：**4,342 处差异对局/样本 100% 归因于 R3/R4-a 声明修复（UI/线协议 4 处差异全为 #52 Skarmory Sturdy 触发），0 未解释、0 崩溃、0 AI 错误**；568 局规则语料在探针下 **568/568 逐局相同**（810 处 / 809 处监视 / 524 个登记处理函数）。

### #136 — Stage 5, rule fixes R3: fix volatile status durations, effects, No Guard, and faint cleanup (pending issues 6, 8, 28–32, 35, 40, 86, 88, 137, 192)

**架构重构阶段 5 规则修复 R3（回合内状态时长、效果、No Guard 与倒下清理，13 条）：** 关闭待修清单原 #6、#8、#28、#29、#30、#31、#32、#35、#40、#86、#88、#137、#192 共十三条条目（全部移出待修清单），同步新增 11 个规则层登记处理函数（`507 → 518`，钩子点 `145 → 146`）、扩展 `engine/project.py` 公开历史账本（`Told.acted` 与 8 键 `LEFT`）、校准策略 AI 估值/模拟、界面展示（`ui/format.py`）与神经网络编码器（`ai/neural/encode.py`）。全部修复均带有先失败回归测试（19/20 失败 + 1 条先手挑拨对照组，修复后 20/20 通过）、逐项撤回变异检查（19/19 全见）、完整 L3 门禁（2,033/2,033 通过、0 失败、0 错误、0 跳过；冒烟 5/5 过）以及全部 30 份 post-R2 基线逐局审计（3,503 处差异对局/样本 100% 归因于本轮 13 项声明修复，0 未解释、0 崩溃、0 AI 错误）。

- **修复内容（对照 Pokémon Showdown `@pkmn/sim` 0.11.0 第七世代实现）：**
  - **原 #6（Yawn 完全无效）：** 将 `yawn` 纳入 `volatiles.COUNTED`（`turns=2`，`BY_ROUND`），在 `engine/rules/status_settle.py` 登记 `apply_yawn`（先查目标已有异常/场地/特性/喧闹阻挡睡眠）与 `yawn_at_end_of_turn`（2 回合末倒数至 0 时触发 `add_status('slp')`），并在 `engine/mon.py` 新增 `_sleep_blocked` 供其调用。
  - **原 #8（持续 1 回合的混乱无效果）：** `volatiles.VOLATILES['confusion']` 改为 `ITS_OWN`、`('random', 2, 5)`、`counted=False`、`end_told='-confusion'`（移出 `COUNTED`），改为在 `status_settle.py:confusion_stops_move` 出招前自减并在归零时公告 `-confusion`（实际阻挡 1–4 次行动尝试）。
  - **原 #28（Encore 结束后仍被锁招）：** 在 `Pokemon` 新增 `encore_move`（与 `MON_VALUE`、`FoeMon` 同步），`apply_encore` 拒绝未出招、0 PP 或 `ENCORE_FAIL_MOVES`（`engine/rules/moves.py`），按先/后手设为 3 或 4 回合；`encore_limits_move` 改读 `encore_move`；新增 `encore_overrides_move` 在后手已被再来一次覆盖本回合已选招式时强制改出锁定招式；`end_turn` 在锁定招式 0 PP 时提前结束并在倒数归零时清空 `encore_move` 并公告 `-encore`。
  - **原 #29（Destiny Bond 永久有效）：** 在 `Utils` 新增 `_clear_destiny_bond`，所有行动前阻断路径与成功行动后均清除 `destinybond`；在 `moves_settle.py` 登记 `destiny_bond_gate` 拒绝连续使用同命；在 `mon.damage` 于 `faint()` 前捕获 `had_destiny_bond` 确保倒下清理易变状态后同命仍正确带走攻击方。
  - **原 #30 与 #40（Lock-On / Mind Reader 无效 & No Guard 全 miss）：** `main/utils.py:check_useful` 的 `if always_hit: return True`（`True == 1 == Miss`）修为 `return Hit`（`0`），同时在 `moves_status.py` 登记 `lock_on`（`@move('lockon')`、`@move('mindreader')`，设为 `duration=2`、已锁定时失败），在 `mon.switch` 换下时清零对手 `lockon`（接棒除外）。
  - **原 #31（Taunt 只拦两回合）：** 在 `status_settle.py` 登记 `apply_taunt`，目标本回合尚未出手时设 3 回合、已出手时设 4 回合（先手与后手施加均完整封锁 3 回合）；`engine/project.py:Told` 新增 `acted` 集合使公开历史投影同步区分先/后手施加的 `taunt`/`encore`。
  - **原 #32（Torment 与 Attract 无效）：** `torment` 改为 `UNTIL_SWITCH`（第七世代规则：持续至换下，不按 3 回合倒数），在 `status_query.py` 登记 `torment_limits_move` 并在 `engine/legality.py` 接入 `TORMENTED`；`Pokemon` 新增 `attract_user`（纳入 `MON_RARE`、`side_of`、`sim.link_traps`），`apply_attract` 绑定施加者并在 `status_settle.py` 登记 `attract_stops_move`（50% 无法行动，施加者换下或倒下时自动解除），`ai/smart_ai/evaluate.py:act_prob` 同步乘 `0.5`。
  - **原 #35（Hyper Beam 类无硬直回合）：** 在 `status_settle.py` 登记 `recharge_stops_move`（`before_move`），`Utils.resolve_move` 出招前调用并公告 `+mustrecharge`、清零 `mustrecharge` 且跳过行动；`ai/smart_ai/evaluate.py:act_prob` 在 `mustrecharge` 时返回 `0.0`。
  - **原 #86 与 #192（Magnet Rise 与 Telekinesis 永不结束）：** 两者均纳入 `volatiles.COUNTED`（按第七世代 Showdown 设为 `magnetrise: 5`、`telekinesis: 3`，均带 `end_told`），回合末自动递减并公告失效。
  - **原 #88（非幽灵系 Curse 给对手挂上被诅咒标记）：** 在 `engine/hooks.py` 新增 `targets_self` 查询钩子点并在 `moves_query.py` 登记 `curse_targets_self`（`'Ghost' not in user.attr`），`engine/effects/status.py` 跳过 `Curse` 的通用 `volatileStatus`，`moves_status.py:curse` 在幽灵系对已诅咒目标使用时返回失败。
  - **原 #137（倒下宝可梦保留定长易变状态）：** `engine/mon.py:faint` 清零所有非零 `vstatus` 与驻场绑定字段（`encore_move`、`attract_user`、`trap_move`、`trap_user`、`lock_move`、`disable_move`、`charge`、`off_field`），并解除对方指向该宝可梦的 `attract`。
- **信息契约、界面与编码器同步：**
  - `magnetrise`、`telekinesis`、`yawn` 纳入 `volatiles.COUNTED` 后，`engine/project.py:LEFT` 自动从 5 键扩展为 8 键（`disable`、`embargo`、`encore`、`healblock`、`magnetrise`、`taunt`、`telekinesis`、`yawn`）。
  - 同步更新 `ui/format.py`（补 `'yawn': 'Drowsy'` 与 `_VSTATUS_TURNS`）、`tools/wording_fixture.py`、`tests/wording_cases.json.gz`、`ai/neural/encode.py`（`magnetrise` 改走公开计数，移出未计数均值表 `MEAN`；`MAPPING = 1` 与既有模型检查点维度不变），以及 `main/log.py` 英文战报模板。
- **回归测试、语料与基线验证：**
  - 新增 `tests/test_rules_fixes_r3.py`（20 条测试：旧代码 `0f26775` 上 19 失败 + 1 条先手挑拨对照组通过，修复后 20/20 通过；`mutations_r3.py` 19 项变异检查 **19/19 全见**），登记进 `tools/test_groups.py`（`rules` 组，全仓 101 模块 / 8 组，`--check` 通过）。
  - 规则语料由 566 局扩至 **567 局**（补入 `move-encore-locks-and-ends`），旧 566 局中 22 局因本轮声明修复变更并全部核清；修复 #40 No Guard 后消除了原随机/场景测试中因 Doublade `No Guard` 导致连 Struggle 都必 miss 的死循环，重选真实超时种子（`tests/equivalence_scenarios.json` `timeout` 与 `tests/test_battle_steps.py` `STALLED` 改用 `[306, 201]`），并重录受声明修复影响的规则特征夹具（`settle_items` 1/57、`settle_moves` 3/73、`status_moves` 5/68、`status_handler_turns`、`test_rules_volatiles`）与 `tests/equivalence_threaded_game.json.gz`、`tests/test_replay.py`（12 局全 `'ok'`、0 diff，快照数 `1926 → 2060`）。
  - **完整 L3 门禁 `gate-r3` / `gate-r3b`（基线 `0f26775`）：** 冒烟 5/5 退出码 0（32 s）；全套单元测试 `gate-r3b`（`16bab06`，三子模块检出，`web-r3b` `:30048` 已停）**`Ran 2033 tests in 837.829s — OK`（2,033 通过、0 失败、0 错误、0 跳过）**；全部 30 份 post-R2 基线（录于 `0f26775`，共 9,150 局/样本）全量运行且经 `--show 9999` 逐局审计：**3,503 处差异对局/样本 100% 归因于 13 项声明修复，0 未解释、0 崩溃、0 AI 错误**；567 局规则语料在覆盖探针下 **567/567 逐局相同**（796 处 / 795 处监视 / 518 个登记处理函数）。

### #135 — tests/test_web_server: eliminate thread-sync races in gateway, queue, and tier tests (pending issues 194, 200)

- **修复前（关闭原 `PENDING_ISSUES.md` 第 194、200 条，移出待修清单）：**
  - **原 #194 第一处（CI 观察期实测反复命中，如 PR #133 attempt 1 与 `master` `0f26775` run `49131918076`）：** `OnlineGatewayTests.test_what_the_page_is_told_of_a_state_a_window_can_show_and_of_one_it_cannot` 是 `OnlineGatewayTests` 里唯一在 `self._login(client)` 返回 `{'kind': 'open'}` 后未等待 `self.game.said_frame_within(protocol.login(...))` 就直接调用 `self.game.say_frame(...)` 的用例。当 `_FakeGameServer` 的 `accept()` 线程晚于 `open` 返回时，`self.conns` 为空，`say_frame` 静默发给 0 个连接，导致 `client.recv(10)` 必等满 10 秒返回 `None`。
  - **原 #194 第二处：** `ThePageIsPlayedItsBattle` 多处仅等待 `pending(session, ...)` / `not session.running` / `lead_asked()` 就立即断言播放队列 `one._play.waiting` 或 `session.request_of(1)`，会话线程投递最后一条消息或 `ask_shown` 尚未完成时即偶发失败。
  - **原 #200：** `PveChannelTests.test_the_battle_is_of_the_tier_the_dialog_chose` 把两处 `client.send({'kind': 'start', ...})` 写在 `patch.object(player_mod, 'read_team', ...)` 之外，会话线程在替身装上之前就抽完电脑队伍时，`computer_draw.call_args_list` 为空。
- **修复后（仅改 `tests/test_web_server.py` 与文档，产品代码未动）：**
  - `_FakeGameServer.say` / `say_frame` 在 `self.conns` 为空时直接抛 `AssertionError`（杜绝静默丢帧）；上述网关用例补齐 `self.assertTrue(self.game.said_frame_within(protocol.login(2, 'alice', 'pw', 'RANDOM')))`。
  - `ThePageIsPlayedItsBattle` 在 `_until` 条件中同步等待 `one._play.waiting` 到位（及 `self.page.told == 1`）。
  - `PveChannelTests.test_the_battle_is_of_the_tier_the_dialog_chose` 将两处 `client.send({'kind': 'start', ...})` 移入各自的 `with ... patch.object(...)` 块内。
- **怎样确认：** 在 `_ThreadedSocket.run` 的 `accept()` 后注入 80 ms 延迟：修复前 100% 复现原 CI 报错 `None != {'kind': 'game', ...}`，修复后 5/5 通过；三条修复用例连续跑 15 轮 45/45 通过；完整 `tests.test_web_server`（89/89）与 `web` 全组（5 模块 / 258/258）通过；`tools/test_groups.py --check`（101 模块 / 8 组）与 `tools/check_docs.py` 通过；冒烟 1a、1b 通过。

## 2026-12-13

### #134 — Stage 5, rule fixes R2: wire Gen 7 global constants into the engine (pending issues 47–50)

**架构重构阶段 5 规则修复 R2（第七世代全局常数，4 条）：** 关闭待修清单原 #47、#48、#49、#50 四条全局常数条目（全部移出待修清单），将引擎与策略 AI 统一接入零导入的第七世代常数单点真值模块 `data/rules/gen7.py`。全部修复均带有先失败回归测试（10/10）、逐项撤回变异检查（14/14 全见）以及 566 局规则语料内存消融零回归证明（仅撤回本次声明的四组常数时 566/566 逐局零差异）。

- **修复内容（附原编号、症状、修复后行为与 AI 校准）：**
  - **原 #47（场地加成 1.3 倍与青草场地地面减半范围）：** 修复前 `engine/rules/field_query.py` 使用第八世代 `1.3` 倍场地加成，且青草场地在攻击方接地时将全部地面属性招式减半。修复后接入 `data/rules/gen7.py` 的 `TERRAIN_POWER = 1.5` 与 `GRASSY_TERRAIN_HALVED = ('Earthquake', 'Bulldoze', 'Magnitude')`（`engine/queries.py:damage` 传入 `move_name`）：电气/青草/精神场地对接地攻击方对应属性招式加成为第七世代 `1.5` 倍；青草场地仅在**目标接地**时将 `Earthquake`、`Bulldoze`、`Magnitude` 三招减半（对齐 Pokémon Showdown 第七世代实现，`Earth Power` / `Mud Shot` 等不再减半）。
  - **原 #48（第六世代基础暴击率与混乱自击率）：** 修复前 `engine/queries.py:get_ct(0)` 返回 `1/16`，`engine/rules/status_settle.py:confusion_stops_move` 使用 `0.3`，`ai/smart_ai/evaluate.py:act_prob` 硬编码 `0.7`。修复后统一接入 `data/rules/gen7.py` 的 `CRIT_RATE = (1/24, 1/8, 1/2, 1)` 与 `CONFUSION_SELF_HIT = 1/3`，并同步将 `SmartAI` 估值 `act_prob` 的混乱行动概率校准为 `1 - CONFUSION_SELF_HIT`（`2/3`）。
  - **原 #49（命中与闪避等级误用能力等级公式）：** 修复前 `engine/queries.py:stat_values` 与 `engine/views.py:_own` 对命中/闪避使用 `calc_stat_lv`（以 2 为底，`+1` 为 `3/2`、`−1` 为 `2/3`）。修复后在 `engine/queries.py` 新增 `calc_acc_lv` 委托 `data/rules/gen7.py:ACC_STAGE_MULT`（以 3 为底，`+1` 为 `4/3`、`+2` 为 `5/3`、`−1` 为 `3/4`；`calc_stat_lv` 同步委托 `STAGE_MULT`），并在 `engine/queries.py` 与 `engine/views.py` 统一改调 `calc_acc_lv`。
  - **原 #50（伤害乱数非 16 档离散值）：** 修复前 `main/utils.py:calc_dmg` 使用连续 `env.rng.uniform(0.85, 1)`（最大值 `1.00` 实际不可达），且 `ai/smart_ai/sim.py:FixedRandom.choice` 固定返回 `seq[0]`（若直接切换会使 `Evaluator` 的 `FixedRandom(1.0)` 错拿最低档 `85/100`）。修复后 `calc_dmg` 改为 `env.rng.choice(DAMAGE_ROLLS) / 100`（85–100 共 16 个等概率离散档位，含 100%），同步校准 `FixedRandom.choice` / `randint` 按 `self.roll` 夹紧索引（`FixedRandom(1.0)` 准确返回最大档 `100`）。
- **回归测试、夹具重录与 CI 分组：**
  - 新增 `tests/test_rules_fixes_r2.py`（10 条先失败回归测试，旧代码 `0396594` 上 10/10 失败、修复后 10/10 通过；`mutations_r2.py` 14 项变异检查 **14/14 全见**），并同步登记进 `tools/test_groups.py`（`rules` 组，全仓 100 模块 / 8 组，`--check` 通过）。
  - 按方案第 4 节更新受声明全局常数影响的测试与夹具：`tests/test_engine_abilities.py`（#49）、`tests/test_engine_queries.py`（`_was_*` 与 `WhatTheQueriesSay` 同步 #47–#50）、`tests/test_rules_registry.py`（`TheNumbersOfTheSeventhGeneration` 与 `TheLayerIsInnocuous.GIVEN` 允许 `data.rules.gen7`）、`tests/test_engine_turn.py`（`Steady.choice` 与 `EXIT_JOB` 触发数）、`tests/test_engine_mold_breaker.py`（`_Pin` 夹紧）、`tests/test_engine_battle.py`、`tests/test_old_ai.py`、`tests/test_old_ai_queries.py`（修复 `target_old['item']` 已为 `None` 时 `knock_off` 夹具误还原 `UNREVEALED` 的测试假设）、`tests/test_beats.py`、`tests/test_equivalence.py`、`tests/test_replay.py`、`tests/test_session.py`；重选 `tests/equivalence_scenarios.json` 中 3 条特征种子（`both_in_turn → 66`、`several_pauses → 56`、`struggle → 11`）；重录 9 份规则特征夹具（`_Rng`/`RecordedRolls` 同步记录 `choice`）、566 局规则语料预期 `tests/equivalence_rules.expected.json.gz`（502/566 局更新）与 `tests/equivalence_threaded_game.json.gz`（11 场景逐一验证 `Session == BattleEnv`，动画节拍保持 v1 形态以兼容 PR #133 `_beat_as_v1` 校验）。
- **验证与训练线说明：**
  - **566 局规则语料消融证明：** 仅在内存中将四组声明常数临时还原为 R1-b 旧值时，**566/566 局与 `0396594` 预期逐局零差异**，证明除四项声明常数外零意外改动。
  - **完整 L3 门禁 `gate-r2` / `gate-r2b`：** 冒烟 5/5 退出码 0（37 s，`1a` 0 非法动作 20/20 重放相同、`1b` `undecided: none`、`2a`/`2b` 0 AI 内部错误）；全套单元测试 `gate-r2b`（`fa3bd61`，三子模块检出，`web-r2` `:30047` 已停）**`Ran 1997 tests in 811.791s — OK`（1,997 通过、0 失败、0 错误、0 跳过）**；31 份旧历史基线（`07a424a` / `5e8065d`，9,155 局/样本）全量运行 0 崩溃、0 AI 内部错误，所有含伤害对局按声明在首个伤害/暴击/场地结算处预期分叉（合入 `master` 后将按方案第 4 节第 3 条另录 `stage5/` 新基线，不覆盖旧基线）；566 局新规则语料在探针下 **566/566 逐局相同**（761 处 / 760 处监视 / 507 个处理函数）。
  - 期间 `master` 合入 PR #131（CI 分组）与 PR #133（`test_session` v2 `beat.cues` 校验）；分支变基至 `eeb81fc`（`3437276`）后运行 `tools/test_groups.py --check`（100 模块 / 8 组）与 `test_ci_tools` + `test_session` + `test_wire` + `test_rules_fixes_r2` + `test_rules_registry` **121/121 OK**（50.6 s），`tools/check_docs.py` 与 `l0_docs.py` 全通。
  - **通知训练线（全局规则变更）：** 原 #47–#50 影响几乎全部对局的暴击期望（1/16 → 1/24）、伤害离散分布（16 档含 100%）、混乱自击率（30% → 1/3）、命中/闪避等级倍率（3 为底）及三大场地 1.5 倍加成/青草场地减半范围；既有神经网络检查点均训练于旧常数引擎，建议后续采集与评估基于合入 R2 后的新 `master` 进行。

### #133 — tests/test_session: validate v2 beat.cues patches against the frozen threaded-game baseline

- **修复前（部分关闭原 `PENDING_ISSUES.md` 第 202 条中的单元测试失败）：** PR #125（`831ac10`）在 `main/beats.py` 为带动画的节拍新增逐 cue 状态补丁（`beat.v == 2`、`beat['cues']`），而重构阶段 4e 留下的历史线程版冻结记录 `tests/equivalence_threaded_game.json.gz`（录于 `2b91354`，`beat.v == 1`）不含该字段，导致 `tests/test_session.py` 的 `TheThreadedGameIsTheCounterpart.test_the_samples_as_seats_that_animate_the_battle_take_them` 在检出 `resource/assets` 时固定失败，并令 CI `group / tools` 与汇总检查 `tests` 变红。
- **修复后（仅改测试与文档，产品代码与冻结记录 `tests/equivalence_threaded_game.json.gz` 均不动）：**
  - 在 `tests/test_session.py` 的 `TheThreadedGameIsTheCounterpart` 新增 `_beat_as_v1` / `_msg_as_v1`：严格校验每条 v2 节拍的键集（`['cues', 'kind', 'parts', 'v']`）、`len(beat['cues']) == len(ui.fx_plan.plan(beat, None, 1)['cues'])` 及每条非空补丁的 `[path, value]` 结构，并要求全部 9 个样本与 `u_turn` 均实际产出非空 v2 补丁；随后仅撤除 PR #125 声明的 `v: 2 -> 1` 与 `cues`，其余全部消息与字段继续同冻结的线程版记录逐条精准比对。
  - `u_turn` 的重复执行一致性断言（`again['messages'] == mine['messages']`）仍保留完整 v2 消息原样比对。
  - 更新 `docs/PENDING_ISSUES.md` 第 202 条（移除已修复的 `tests/test_session.py` 部分，仅留仓库外 `158a40f/stage4/` 历史动画基线备忘）以及 `CLAUDE.md`、`docs/plans/TESTS_OVERHAUL.md` 中的对应说明。
- **怎样确认：** `tests.test_session` 42/42 通过；4 项变异检查全见（`for_seat` 退回 v1 丢弃 `cues`、截短 `cues` 长度、注入空补丁 `[]`、改动 `beat.kind` 均失败）；`tools` 全组 6 模块 184 条（181 通过 + 3 预期跳过精准匹配，0 失败）；`tools/test_groups.py --check`（99 模块 / 8 组）与 `tools/check_docs.py`（33 份 Markdown / 链接全通）通过；冒烟 1a、1b 通过。

### #132 — ai/models: the series b2 of the confirmed recipe of B-prime

训练线 B′（改判标签的对照）确认的配方进了模型库：`b2_structured_s0.ep3.pt` 到 `b2_structured_s4.ep3.pt`（五个，37.8 MB；模型库一共 27 个网络、204.3 MB）。**没有改代码**：子模块 `ai/models` 指向 `Rinascere0/PBE_models` 的新提交（Rinascere0/PBE_models#2，已按合并提交合入），`tests/` 相对基线零差异，文档记 B′ 的读数。细节在 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 26 节。
- **配方**：数据、划分、顺序、优化器、学习率和更新数同 `distill`；策略动作损失把确认的改判标签（搜索改掉自己策略网的第一选择、存储的 float16 特征在原则上分不出先后的近并列不算）加权 4 倍并归一化（加权平均；其余损失和一切度量不动）。加权本身在仓库外（包装仓库自己的 `train.py` 实现），没有进仓库。
- **读数**（500 组开发对子）：B2 − B0 对策略 AI **+3.64 [+0.40, +6.67]**（筛选线 ≥ +2.0：过），对 Genius +2.51 [+0.10, +4.99]；B1 +1.26 [-0.53, +3.18]，没入围。**独立确认**（冻结赛程 `99ab5ddf0bee460b…`，500 组这条线没用过的队伍，种子 20261299/20261300，四方同赛程）：对策略 AI **+3.34 [+0.40, +6.23]**（过），对 Genius **+1.65 [-0.90, +4.09]**（过）——**B2 确认**。一致率诊断（同批留出新局）：改判决策上一致 B0 25.0% → B2 39.1%，未改判 91.0% → 86.0%。对搜索选手 -13.15 [-17.06, -9.34]。
- **默认系列没有动**（还是 `newx16`）：`b2` 没有过预先写下的第 6 步原线（对搜索的差距还在）；`b2` 照样归档、带着读数，对手级别可按名字取（`POKE_RL_MODEL=b2_s0`）。
- **文档**：[`MILESTONES.md`](MILESTONES.md) 的神经网络那一条补了 B′ 的一句；[`ai/DNN_AI.md`](ai/DNN_AI.md) 第 26 节多了 B′ 的小节。
- **测试**：本 PR 没有加新用例、也没有改任何测试（`tests/` 相对基线零差异）；`tests/test_rl_gallery.py` 照旧读得进 27 个网络。
- **顺带记下的**：没有。

- **怎样确认（L1，Python 3.12.3，torch 2.8.0+cpu，numpy 2.2.6；门禁跑在 `edd9011` 上，基线 `eeb81fc`）**：

  - 冒烟：0 line(s) not as expected; 1a: Illegal actions the environment had to replace: 0;Replayed 20 games: 20 came out the same.; 1b:   undecided: {'timeout': 1} | avg rounds of decided games: 41.8 | AI internal errors: 0; 2a:   undecided: none | avg rounds of decided games: 33.4 | AI internal errors: 0; 2b:   undecided: none | avg rounds of decided games: 106.8 | 
  - 用例：no file under tests/ differs from the base eeb81fc (the pull request adds no test and changes none)
  - 语料，随机座位，2,000 局：2000 games in each, 139405 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，`AlphaPlayer` 对 `AlphaPlayer`，2,000 局：2000 games in each, 111095 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，两个结构化网络按检查点的路径，300 局：300 games in each, 24676 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，同样两个网络按名字，300 局：300 games in each, 24676 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，影子座位对策略 AI，40 局：40 games in each, 3262 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，策略 AI 对先读 AI，40 局：40 games in each, 2806 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，搜索座位按名字对按两个文件的路径，20 局：20 games in each, 1874 decision points; 0 differ; the recordings: by path exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt, by name exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt; errors in the recordings: /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/gate_b2/corpora/s
  - 语料，搜索座位按名字，20 局，录两遍：20 games in each, 1874 decision points; 0 differ
  - 语料，蒸馏出来的网络对策略 AI，20 局，录两遍：20 games in each, 1738 decision points; 0 differ; Illegal actions the environment had to replace: 0;
  - 神经网络测试组：15 modules; Ran 174 tests in 186.825s OK  skipped: 0 lines of 'skipped'; load 11.25 21.35 32.91
  - 没有模型库的检出：exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt_plain at the same commit (edd9011), the archive absent: Ran 21 tests in 26.844s OK (skipped=7) ; skipped 7, 
  - ruff：All checks passed! on 1 changed Python files (F, E9)（脚本点名的那个测试文件相对基线未变，这一跑只是走个过场）。
  - 树没被动：0 entries in git status at the end, 0 at the start。
  - 语料允许的差异在比对以前写下（门禁的文件里，仓库外）：九组前后都录的语料一条也不许不同；搜索座位按名字和按路径录出来的必须逐局相同；按名字录两遍、蒸馏出来的网络录两遍必须各自相同。

### #131 — Add observation-mode GitHub Actions CI workflow and test-group runner

- **做了什么（测试整治第 2 步；观察模式，不改产品代码与现行 `ACCEPTANCE.md` 第 4 节口径）：**
  - 新增 [`tools/test_groups.py`](../tools/test_groups.py)：定义全部 99 个测试模块的 8 个依赖分组（`ai`、`engine`、`rules`、`lib`、`tools`、`neural`、`desktop`、`web`），以 `unittest.TestLoader.discover` 规则校对分组完整性（`--check`），输出工作流矩阵（`--matrix`）与纯文档 PR 判定（`--docs-only`）。
  - 新增 [`tools/run_tests.py`](../tools/run_tests.py)：标准库 `unittest` 运行器，输出每模块耗时、每模块后恢复 `stdout`/`stderr`，并按精确用例 ID 与跳过原因核对预期跳过（全仓仅 `tests/test_ui_dump.py` 的 3 条 Playwright 浏览器测试预期跳过；任何未预期跳过、原因变化、加载失败或零用例均返回非零）。
  - 新增 [`tools/check_docs.py`](../tools/check_docs.py)（文档索引、根目录规矩、相对链接校验）与 [`tools/check_ci_run.py`](../tools/check_ci_run.py)（汇总作业 `tests` 的校验器：结合 `needs` 与 Actions Jobs API 确认全部预期分片真实运行且通过，并输出排队/准备/测试执行/最慢分片耗时表）。
  - 新增 [`.github/workflows/tests.yml`](../.github/workflows/tests.yml)：代码 PR 与 `master` 推送跑完整 8 组矩阵（各组显式准备 Python 3.12、所需子模块、`node`、Qt 系统库、CPU `torch`），纯文档 PR 跑 `docs` 校验，两条路径统一汇聚到固定检查名 `tests`；暂不设分支必过检查，暂不加夜间定时任务。
  - 新增 `tests/test_ci_tools.py`（16 条测试，归入 `tools` 组）；按 4 核容器实测更新 `CLAUDE.md`“命令”一节的分组与耗时说明；新增 [`docs/plans/TESTS_OVERHAUL.md`](plans/TESTS_OVERHAUL.md) 并在 [`docs/README.md`](README.md) 登记。
- **怎样确认：** `tests.test_ci_tools` 16/16 通过；`tools/test_groups.py --check`（99 模块 / 8 组，含 #130 新增的 `tests/test_rules_fixes_41.py`）与 `tools/check_docs.py`（33 份 Markdown / 链接全通）通过；8 组在隔离的 4 核 `ubuntu:24.04` 容器中按各自最小依赖与子模块全部实跑（基线 `fd67066` 98 模块 1,991 条：1,987 通过、3 预期跳过逐条 ID+原因匹配、1 失败为既有主干待修第 202 条 `test_session.py` 动画对照，未弱化亦未顺手修改；合入 #129 后 `desktop` 在 `911be07` 复跑 448/448 通过；合入 #130 变基至 `0396594` 后 `rules` 25 模块 / 182 条容器实跑全过）；5 项反向缺依赖/缺子模块/缺 `node` 校验全部以非零退出并报 `SKIP_MISMATCH`；冒烟 1a、1b 通过；PR #131 首次在 GitHub Actions 真实 `ubuntu-24.04` runner 实跑（run `49099278686`，全轮总墙钟 7 分 09 秒，最慢分片 `neural` 测试 294s / 总计 343s）：7/8 分片绿、`group / tools` 仅因第 202 条红，固定汇总检查 `tests` 经 Actions Jobs API 输出耗时表并准确拉红。

### #130 — Stage 5, rule fixes R1-b: fix Baton Pass, Parting Shot, Healing Wish and Lunar Dance (pending issue 41)

**架构重构阶段 5 规则修复 R1-b（原 #41 独立 PR：换人与牺牲招式四招）：** 关闭待修清单原 #41（移出待修清单），按第七世代规则完整实现 `Baton Pass`、`Parting Shot`、`Healing Wish` 与 `Lunar Dance`，并顺带记录测试中发现的预存白色香草 `BattleLog` 崩溃为待修 #203。每项修复均带有在旧代码上先失败的场景回归测试与逐项撤掉变异检查（12/12 全见）。

- **修复内容（原 #41，症状、原因与修复后行为）：**
  - **Baton Pass（接棒）：** 修复前 `main/utils.py` 写错招式名 `'Boton Pass'` 导致永不换人，且 `engine/mon.py:switch` 中 `pkm.stat_lv = old_pivot.stat_lv`（与 `reset()` 共用同一字典导致强化当场清零）及 `old_pivot['substitute']`（对 `Pokemon` 对象做下标访问必抛 `TypeError`）本身不可用。修复后：
    - 在 `engine/rules/moves_settle.py` 登记 `@move('before_move_gate', 'batonpass')`（全队仅剩最后一只存活时失败不换）与 `@move('after_hit_switch', 'batonpass')` 返回 `'baton'`（登记处理函数 +2，删除 `main/utils.py` 死分支 `'Boton Pass'`）；
    - 在 `engine/rules/volatiles.py` 声明零导入元组 `BATON_PASS`（第七世代 15 个可接棒易变状态：`aquaring`、`cantescape`、`confusion`、`curse`、`embargo`、`focusenergy`、`gastroacid`、`healblock`、`ingrain`、`leechseed`、`lockon`、`magnetrise`、`powertrick`、`substitute`、`telekinesis`，并同步 `READ_BY_TABLE`，规则层外清单残余再降 2 处至 118 处）；
    - 在 `engine/turn.py` 新增 `BatonPass(UsersOwn)` 并将 `stat_lv` 从 `MON_ONCE` 迁回 `MON_OWN`（不再共享引用），在 `engine/battle.py` 暴露只读属性 `Battle.baton_pass` 守住 `BattleEnv` 边界，贯穿 `TurnFlow.submit`、`BattleEnv._call_switch`、`Utils.check_switch`、`Player.switch`、`SimPlayer.switch` 与 `engine/mon.py:switch(..., boton=True)` 复制 `old_pivot.stat_lv.copy()` 与 `volatiles.BATON_PASS`；经 `Utils._pivot_switch` 对真实对手检查 `Pursuit` 截击。
  - **Parting Shot（抛下狠话）：** 修复前引擎无任何处理（另纠正待修原稿笔误：官方/数据描述均为降攻击与特攻而非特防）。修复后在 `engine/rules/moves_status.py` 登记 `@move('partingshot')`（登记处理函数 +1），在 `engine/mon.py:boost` 新增 `bypass_sub=False` 使声音类 `Parting Shot` 穿透替身的同时保留 `src=user`（完整遵守 Clear Body / Hyper Cutter / Defiant / Competitive / Mirror Armor / Contrary / White Herb）；仅当至少一项能力实际变化（或触发 White Herb）时返回 `('pivot', user.pid)` 经 `Utils._pivot_switch` 检查 `Pursuit` 并立即换人，否则公告失败且不换人。Z-Parting Shot 现会在立即换人后当场治疗并解除接替宝可梦的异常状态。
  - **Healing Wish & Lunar Dance（治愈之愿与新月舞）：** 修复前使用者为全队最后一只存活宝可梦时仍自杀判负，自伤走通用 `damage` 会被 Magic Guard / Focus Sash / Endure 拦下，且 `Lunar Dance` 不回复接替宝可梦的 PP。修复后：
    - 在 `engine/rules/moves_settle.py` 登记 `@move('before_move_gate', 'healingwish')` 与 `'lunardance'`（登记处理函数 +2），全队无存活替补时失败且不倒下、不设位置条件；
    - 在 `engine/mon.py` 新增 `sacrifice(log, pkm, env, players)` 并在 `engine/effects/attack.py:apply_self_destruct` 接入（仅 `slotCondition` 类自杀招式传入，不新增具名分支），无视 Magic Guard / Focus Sash / Sturdy / Endure 直接濒死并正常触发 `after_opponent_faints`（Soul-Heart）；
    - 在 `engine/rules/field_settle.py:lunar_dance_on_switch` 补齐 `pkm.pp = pkm.maxpp.copy()`（回复全部 PP；`Healing Wish` 仅回满 HP 与解除异常，不回 PP）。
  - 同步更新 `data/dex.py` `MOVE_FIELDS['selfSwitch']` 注释（保持 `unwired` 状态）。
- **回归测试与旧夹具更新：**
  - 新增 `tests/test_rules_fixes_41.py`（13 条先失败场景回归测试：Baton Pass 5 条含 `BattleEnv` 与 `clone()`、Parting Shot 5 条含替身/Clear Body/Defiant/Pursuit/Z-Parting Shot、Healing Wish & Lunar Dance 3 条；旧代码 `fd67066` 上 **13/13 失败**，修复后 **13/13 通过**；`mutations_41.py` 12 处逐项撤回 **12/12 全见**）。
  - 更新受声明差异影响的既有测试与夹具：`tests/test_engine_moves.py`（`ZPartingShotTests` 改由 `serve=lambda seat: 1` 接住立即换人并验证立刻回血解异常）、`tests/status_moves.json.gz`（68 个场景中仅 `z-effect-healreplacement` 1 处变化）、`tests/test_engine_turn.py`（移除人工构造的旧 `stat_lv` 共享别名断言）、`tests/test_rules_registry.py`（登记处理函数总数 502 → 507）。
- **验证、全量基线核查与训练线说明：**
  - 完整 L3 门禁 `gate-r1b`（`5bc5cf5`，三子模块检出，`web-r1b` `:30046` 已停）：冒烟 5/5 退出码 0（71 s，0 非法动作、20/20 重放相同、0 AI 内部错误）；全套单元测试 `1,987/1,988` 通过（825.7 s，0 错误、0 跳过；唯一失败为主干预存待修 #202 的 `test_session.py` 动画 `beat.cues` 对照）；31 份历史基线共 **9,155 局/样本**经 `--show 9999` 逐局全量核查（`audit_baselines_41.py`），**0 处未声明差异**——相对 `master fd67066`（R1）共新增 **+61 处差异**（0 处消失，61/61 全部严格来自 #41：Healing Wish 32、Lunar Dance 28、GeniusAI 模拟 Healing Wish 1，另有 2 局与既有 R1/#124 差异重叠），其余 841 处均为合入在前的 #124（Pain Split）、#125（`beat.cues`）与 #128（R1）；规则语料 `rules.jsonl.gz` 经 `--known` 校验 `562 games, 541 same, 0 differ, 21 as known`（退出码 0），566 局新规则语料在探针下 566/566 逐局相同。
  - 期间 `master` 合入 PR #129（`911be07`，仅改 `tests/test_ui_fx.py` 与 `docs/CHANGELOG.md`，零文件重叠）；分支变基至 `911be07`（`ae49a34`，19 个改动文件逐字节相同）后重跑 `test_rules_fixes_41`、`test_rules_registry` 与 `test_ui_fx` 共 **94/94 OK**（11.8 s）。
  - 策略 AI（`SmartAI` / `GeniusAI`）经 `SimPlayer.switch(..., baton=...)` 直接运行真实引擎，已自动反映四招机制（基线 `ai-genius-fox-ai` 第 3 局即体现 Healing Wish 模拟估值变化）；**通知训练线**：500 套预置队伍中 29 套携带 `Healing Wish`、3 套携带 `Lunar Dance`（`095`、`226`、`227`；0 套携带 `Baton Pass` 或 `Parting Shot`），新规则下上述对局的最后一只存活失败保护、无视 Magic Guard/Focus Sash 自伤与新月舞 PP 回复会产生预期行为差异。

### #129 — tests/test_ui_fx: the whole-battle test plays one battle that can be replayed, and leaves its event loop only once the seat was shown all it was told

- **修复前：** `WindowTests.test_a_whole_battle_against_the_computer_is_shown_line_for_line`（#59 写的）每跑一次抽一对随机的 OU 预置队伍，引擎和电脑的动作取自没有播种的 `random`：一局和一局不同，失败了没法重放（验收文档 5.7 节：对局类的用例不要用随机预置队伍）。认输在 40 毫秒一次的定时器上数够六拍就发，不看窗口是不是正在播一拍、座位手里的消息放完没有；窗口一看到对局结束就退出事件循环；断言失败时只有两份列表的差别。2026-12-06 记过它在忙机器上偶发少末尾一到三行（那时还是线程版的对局）。
- **修复后（只动这一条用例；产品代码没动）：**
  - 双方队伍是按编号的预置（001 对 002），`random` 在开局前播种。队伍、种子、拍数、定时器的间隔和上限、兜底的时限都在 `WindowTests.WHOLE_BATTLE` 一处：同一份数据每次是同一局。
  - 窗口在被问到动作、已经放过六拍、座位被告知的都显示了、窗口没有在播的拍时才认输，结束不打断任何一拍；窗口只在对局结束、座位被告知的都显示了、没有在播的拍时才离开事件循环。
  - 每条失败的断言都说出种子、队伍、tick 数、有没有认输、为什么离开事件循环、窗口此刻的状态（在不在被问、有没有在播的拍、队列里在显示什么、还压着几条）和最后收到的六条消息；逐行对账失败时另说从第几行起不同、两边各是什么、两边末尾各六行。
  - 逐行对账、动画失败计数、回放留拍的断言原样保留；另加一条"窗口被告知了开局和两队"（原先那种情况报的是一条下标错误）。
- **这条用例在改动之前还稳不稳（2026-12-13 实测）：** 12-06 记的那种失败没有再出现。改动之前在 `831ac10` 和 `1c0867c` 上各跑 240 次（独占四核 40 次，同四核压 16 个忙循环 40 次，单核压 8 个 40 次，再各 40 次让窗口的线程和会话的线程在队列每次收发前后随机等待 0–30 毫秒、0–200 毫秒、单核加 0–30 毫秒），480 次全过。`1c0867c` 上带探针的 120 次里，座位队列收到的 1,736 条消息没有一条没被显示；认输那一拍的显示有 404 次（每 40 次 105 到 181 次）被队列的收尾作废、改为和终局一并交给窗口，行一行不少；窗口被告知对局结束的那一刻没有一次还有没说的行或在播的拍。原因在阶段 4j 起的队列：终局的消息和认输那一拍一起交给窗口，窗口的播放器收到不是拍的消息就把没说的行立刻说完（`session/play.py` 的 `drain`、`ui/fx_player.py` 的 `interrupt`）。所以这一条是把用例做成可重放的、把结束的时机和失败时说的话定下来，不是修一个还能复现的缺陷。
- **怎样确认：** 改之后在 `fd67066` 上同样六种条件各 40 次，240 次全过（此前在 `831ac10`、`6579e27`、`1c0867c` 上也各 240 次全过）；`fd67066` 上带探针的 120 次全部是同一局，认输 120/120 发生在窗口被问到动作、没有在播的拍的时候，1,680 条消息没有一条没被显示（424 次陈旧显示随终局一并交付），被告知对局结束时 120/120 都没有没说的行和在播的拍。五个变异在 `fd67066` 上各被察觉，每一条都失败并说出原因：播放器不说认输那一行、队列丢掉带那一行的消息、认输没被会话看到（对局不结束，到 tick 上限）、tick 上限调到 25、兜底时限调到 600 毫秒。`tests.test_ui_fx` 48 条通过；冒烟 1a（500 局，0 条引擎崩溃，非法动作 0，重放 20/20 相同）、1b（`undecided` 只有已知的那一局超时，待修第 36 条；`AI internal errors: 0`）。

### #128 — Stage 5, rule fixes R1: fix the six typo and one-line rule entries (pending issues 60, 65, 125, 179, 187, 188)

**架构重构阶段 5 规则修复第二组 R1（错名和一两行，6 条）：** 关闭待修清单原 #60、#65、#125、#179、#187、#188 六条错名/一两行修复（均移出待修清单）。原归于 R1 列表的 #41（Baton Pass、Parting Shot、Healing Wish、Lunar Dance）经核查需新增完整接棒、换人降攻防与治愈之愿/新月舞结算时机机制，不属于改错名，保留在待修清单并延后至独立 PR。每项修复均带有在旧代码上先失败的场景回归测试与逐项撤掉变异检查（14/14 全见）。

- **修复内容（附原编号、症状与修复后行为）：**
  - **原 #60（Snow Cloak 拼错为 `'Snow Clock'`）：** 修复前 `engine/rules/field_query.py:hail_in_the_stats` 比较 `'Snow Clock'`，冰雹下 Snow Cloak 闪避加成从不生效。修复后改为 `'Snow Cloak'`，冰雹下闪避提高为 `1.25` 倍（100% 命中招式可打偏）。
  - **原 #65（Coba Berry 挂错为 `'Fighting'`）：** 修复前 `engine/rules/items.py:ATTR_BERRIES` 将 Coba Berry 映射到 `'Fighting'`，飞行系克制伤害不减半、反倒对格斗系生效。修复后改为 `'Flying'`，仅在被效果绝佳的飞行系招式击中时减半伤害并消耗树果。
  - **原 #125（Spiky Shield 三处错拼 `'spikeshield'` / `'Spike Shield'`）：** 修复前 `volatiles.py` 少标 `protects=True` 且把错拼 `'spikeshield'` 留在 `NOT_KEYS`，`status_settle.py:apply_protection` 未登记 `'spikyshield'`，`moves.py:PROTECT_MOVES` 写成 `'Spike Shield'`，导致连用不衰减且接触反伤走不到。修复后三处统一为 `'spikyshield'` / `'Spiky Shield'`（登记处理函数 +1），首次使用挡住攻击并对接触攻击者造成 1/8 最大 HP 反伤，连用按 1/3 衰减，非守住招式重置连用计数。
  - **原 #179（Morning Sun 原名写错为 `'Sunlight'`）：** 修复前 `weather_heal` 未登记 `'morningsun'`，Morning Sun 回复 0 HP（预置队伍 28 套受影响）。修复后在 `engine/rules/moves_status.py:weather_heal` 登记 `@move('morningsun')`（登记处理函数 +1），晴天回 2/3、无天气回 1/2、其他天气回 1/4 最大 HP。
  - **原 #187（`main/utils.py` 三个数据表不存在的招式错名死分支）：** 全部迁出 `main/utils.py` 并按正确编号登记进规则层（登记处理函数 +3，`main/utils.py` 清单残余再降 3 处至 12 处）：
    - **Natural Gift**（原 `'Nature Gift'`）：在 `engine/rules/moves_settle.py` 新增 `@move('move_type', 'naturalgift')` 按所持树果（`NATURE_GIFT`）决定属性与威力；`natural_gift_gate` 在未持有效树果时公告失败并立即中止（原漏写 `return True` 仍打 1 点伤害），持有效树果时经 `use_item` 消耗树果。
    - **Hidden Power Fire**（原 `'Hidden Power [Fire]'`）：在 `engine/rules/moves_settle.py:thaw_on_hit` 登记 `@move('on_hit', 'hiddenpowerfire')`，命中冰冻目标时解冻。
    - **Conversion 2**（原 `'Conversion2'`，`data/moves.py` 名为 `'Conversion ex'`）：在 `engine/rules/moves_status.py` 登记 `@move('conversion2')`，修正原 `move_to_key[...]` 下标调用崩溃、补上目标尚未出招的失败守卫、修正取反的失败判定，并经 `env.rng` 从克制/免疫目标上一招且排除自身当前属性的类型中抽取新属性（`engine/queries.py:gen_def_type`）。
  - **原 #188（带句点、撇号、冒号、重音或百分号的物种建不出宝可梦）：** 在 `engine/queries.py` 新增 `dex_key(name)`（NFKD 折叠 + 仅保留小写字母与数字 + `pokestarufoex` 别名），同步扩展 `data/teams.py` 的 `_team_regex`、`_species_abilities`、`legality_problems`、`read_set` 与 `main/pokemon.py`、`engine/mon.py`、`engine/views.py`、`ai/legacy/tool.py`、`ai/legacy/tool2.py`、`ai/smart_ai/knowledge.py` 的图鉴查表，原未命中的全部 13 个图鉴物种（`Mr. Mime`、`Farfetch'd`/`Farfetch’d`、`Mime Jr.`、`Flabébé` NFC/NFD、`Zygarde-10%`、`Oricorio-Pa'u`、`Type: Null`、`Sirfetch'd`、`Mr. Rime`、`MissingNo.`、`Pokestar UFO-ex`/`-2` 等）均可正常解析构建并走合法性校验；界面头像键 `pkm_to_key` 保持原样不触及第 99 条。
- **回归测试、语料与旧夹具更新：**
  - 新增 `tests/test_rules_fixes_r1.py`（13 条先失败场景回归测试，旧代码 13/13 失败、修复后 13/13 通过；`mutations_r1.py` 14 处逐项撤回 **14/14 全见**）。
  - 按方案第 4 节更新钉着旧错名的特征测试与夹具：`tests/test_rules_field_query.py`（2 场景）、`tests/test_engine_queries.py`（Snow Cloak + `WEAK_TO['Flying']`）、`tests/test_rules_item_tables.py`、`tests/test_rules_query_items.py` + `tests/query_items.json.gz`（仅 `coba-berry` 1 场景）、`tests/test_rules_status_tables.py`、`tests/test_rules_volatiles.py`（4 处 `spikyshield`）、`tests/test_rules_status_handlers.py` + `tests/status_handler_turns.json.gz`（仅 3 处 `spikyshield`）、`tests/test_rules_move_tables.py`（纳入 `PROTECT_MOVES` 校验）、`tests/test_rules_settle_moves.py` + `tests/settle_moves.json.gz`（仅 2 处 `naturalgift`）、`tests/test_rules_registry.py`（登记处理函数总数 497 → 502）。
  - `tests/equivalence_rules.json.gz` 新增 `Morning Sun` 与 `Spiky Shield` 各 2 个场景（562 → 566 局）并重录 `tests/equivalence_rules.expected.json.gz`（原有 562 局中仅 20 局 `Natural Gift` 变化，其余 542 局逐行相同）。
- **验证与训练线说明：**
  - 完整 L3 门禁 `gate-r1`（`2e926bc`）：冒烟 5/5 退出码 0（42s，0 非法动作、0 AI 错误）；全套单元测试 `1,974/1,975` 通过（902s，0 跳过、0 错误；唯一失败的 `test_session.py` 动画样本对照系主干 PR #125 `831ac10` 新增 `beat.cues` 未同步夹具所致，已顺带记入待修清单 #202）；31 份历史基线共 **9,155 局/样本**逐局全量核查（`--show 9999`，**0 处未声明差异**）：其中 R1 修复触发 324 处（Morning Sun 277、Natural Gift 26、Spiky Shield 14、Hidden Power Fire 解冻 7），合入在前的 #124（Pain Split）占 501 处、#125（`beat.cues`）占 16 处；规则语料 `rules.jsonl.gz` 经 `--known` 校验 `541 same, 0 differ, 21 as known`（退出码 0）。变基至 `master 1c0867c`（PR #126，零文件重叠）后重跑 4 个受影响测试模块 `184/184 OK`（18.0s）。
  - 策略 AI（`SmartAI` / `GeniusAI`）直接通过真实引擎模拟，已自动反映上述修复，无需改动 AI 代码；**通知训练线**：28 套预置队伍带 Morning Sun、1 套带 Spiky Shield（391）、1 套带 Natural Gift（471）、91 套带 Hidden Power Fire，新规则下这些对局会与旧模型采集语料产生预期行为差异。

### #126 — 对战窗口的栏目名用英文：Moves、Switch、Battle Log

**照用户 2026-12-13 的要求，对战窗口里的字都是英文（大厅暂时还是中文）。** 量过范围：窗口里对局的文字——提示语、提示框、招式信息、战报正文——本来就是英文；中文的只有 2026-12-12 改版时照设计文档写下的栏目名。两端共用的一张表 `ui/format.py` 的 `LABELS`（桌面窗口读它，网页经 `/api/config` 取）十二个词换成英文：Moves、Switch、Battle Log、Full log、Back、More、Close、Online、Replay、Field、`{n} unread`、`Jump to latest`；网页另有三处零散的字（关闭按钮的读屏标签、全屏按钮的提示和读屏标签）。大厅里那一枚全屏按钮的读屏标签跟着变成英文（同一个函数画的，看不见）。

- **有意没动的**：大厅（导航、快捷对战、对战中心、状态栏）照旧是中文，等它自己改；"几条新战报"写成 `{n} unread`，单复数不用分。
- **跟着改的测试**：钉着中文的那几条断言（`tests/test_web_client_js.py`、`tests/test_ui_client.py`）。
- **文档**：[`CLAUDE.md`](../CLAUDE.md)、[`WEB_CLIENT.md`](WEB_CLIENT.md) 里引用栏目名的地方。

### #127 — Fix the nine crashes of pending issues 1, 3, 19–23, 26, 174 (stage 5 rule fixes, group R0)

**架构重构阶段 5 规则修复第一组 R0（九条崩溃）：** 修复待修清单中全部 9 条导致对局中断的引擎崩溃（原 #1、#19、#20、#21、#22、#23、#26、#174 移出待修清单；原 #3 止住除零，图鉴中 `*-Gmax` 体重本身保留待 R7 补齐官方数值）。每项修复均带有在旧代码上先失败的场景回归测试与逐项撤掉变异检查（10/10 全见）。

- **修复内容（附原编号、症状与修复后行为）：**
  - **原 #1（Nightmare）：** 修复前 `engine/rules/status_settle.py:apply_nightmare` 把状态字符串当字典下标读（`pkm.status['slp']`）直接抛 `TypeError`，且 `engine/mon.py:end_turn` 对醒着的宝可梦也扣 1/4 HP、睡着时再重复扣 1/8 HP。修复后改为按状态码比较 `pkm.status == 'slp'`，并把回合末噩梦结算登记进 `engine/rules/status_settle.py:nightmare_at_end_of_turn`（登记处理函数总数 496 → 497）：睡着时回合末扣 1/4 最大 HP，醒着时自动清除噩梦且不扣血；同步更新 `statuses.py`/`volatiles.py` `read_by`。
  - **原 #3（Heavy Slam / Heat Crash 除零，R0 一半）：** 修复前对图鉴体重为 0 的 `*-Gmax` 形态抛 `ZeroDivisionError`。修复后 `engine/rules/moves_query.py:weight_ratio_power` 在 `target.weight <= 0` 时按与攻击方同重（比值 `1.0`，最低威力档 40）结算；图鉴体重本身留待 R7。
  - **原 #19（Moody）：** 修复前 `engine/mon.py:end_turn` 传给 `moody` 的采样回调调用 `env.rng.sample(values)` 少传 `k` 抛 `TypeError`。修复后传 `k=2` 抽取两项不同能力（一项 +2、另一项 −1）。
  - **原 #20（Download）：** 修复前 `engine/rules/ability_entry.py:download` 读不存在的 `target.SpD` 抛 `AttributeError`。修复后改读缓存属性 `target.Sdef`（防御高于特防升特攻，否则升攻击）。
  - **原 #21（Toxic Boost）：** 修复前 `engine/rules/ability_query.py:toxic_boost` 读不存在的 `user.poison or user.toxic` 抛 `AttributeError`。修复后改为 `user.status in ('psn', 'tox')`，同步更新 `statuses.py` `read_by` 与 `tests/test_views.py` `Seen` 槽位检查。
  - **原 #22（Normalize）：** 修复前 `engine/rules/ability_move.py:normalize` 写 `move_type *= 1.2` 对字符串乘浮点抛 `TypeError`。修复后返回 `('Normal', power * 1.2)`。
  - **原 #23（Harvest）：** 修复前 `engine/rules/abilities.py:harvest` 检查 `'Berry' in pkm.use_item`（方法/不存在属性）抛异常。修复后改为 `'Berry' in pkm.used_item`，吃过树果回合末按规则回收（大晴天 100%，否则 50%）。
  - **原 #26（Illusion）：** 修复前 `engine/rules/abilities.py:break_illusion` 不区分直接/间接伤害，中毒、天气、反伤、凸凸头盔等 `user is None` 的间接伤害也会解除幻术。修复后仅在 `user is not None`（招式直接伤害）时解除幻术。
  - **原 #174（Speed Boost + 替身）：** 修复前 `engine/rules/abilities.py:speed_boost` 把特性名 `'Speed Boost'` 当作造成升降的宝可梦传给 `boost(..., src='Speed Boost')`，带替身时替身拦截分支把字符串当作座位发事件导致 `AttributeError`。修复后不再传 `src`（默认 `None` 表示自身发动），带替身回合末照常提速。
- **回归测试与旧夹具更新：**
  - 新增 `tests/test_rules_fixes_r0.py`（14 条场景测试，全部先在旧代码失败、修复后通过；10/10 逐项撤掉变异全见）。
  - 按方案第 4 节第 5 条更新钉着旧崩溃的用例与夹具：`tests/test_rl_env.py`（`FailureReports` 改用注入异常测试崩溃上报路径）、`tests/test_rules_volatiles.py`（`NightmareToday`）、`tests/test_engine_queries.py`、`tests/test_engine_report.py`（`doors >= 215`）、`tests/test_rules_registry.py`（497 个处理函数）及 5 份能力特征测试夹具（148 个场景中仅 9 个声明修复场景变化，其余 139 个逐字节未变）。
- **验证：** 全套单元测试 `1,949/1,949 OK`（0 失败、0 错误、0 跳过，937.9s，含 562 局规则语料）；31 份历史基线（阶段 4 的 30 份引擎/策略 AI/界面/联机记录 + 规则语料）全部 `0 differ`（837s）；5 项冒烟全过（44s，0 非法动作、0 AI 内部错误）；变基至最新 `master` `831ac10`（含 #124、#125，零文件重叠）后重跑 16 个规则与引擎受影响测试模块 `207/207 OK`（59.7s，含更新后的 562 局规则语料）。通知训练线：九条变更均为原先崩溃/预置队伍未携带的路径，预置队伍对局与 31 份历史基线均无行为变化。

### #125 — Live per-cue battle UI updates, Poké Ball sendout/withdraw animation, and Struggle button

- **形态 / 血量 / 濒死即时刷新（双端同步）：**
  - **修复前：** 一拍只下发拍末状态，Mega 进化立绘、回合内多次伤血/回血与中途濒死收回都会拖到拍末或延迟刷新。
  - **修复后：** `main/beats.py`（`Director`）与 `main/game.py`（`Game.standing`）在每个事件记录脱离引擎引用的瞬时状态并以 v2 差异补丁（`beat['cues']`）下发；`ui/fx_plan.py`、`ui/fx_player.py`、`main/web_server.py` 与 `web/fx.js` / `web/net.js` / `web/battle.js` 在每个 cue 即时刷新界面与场地天气/地形（兼容旧版 v1 节拍）。
  - **回归测试：** `tests/test_beats.py`（`StandingPerCue`）、`tests/test_ui_fx.py`（`test_the_states_a_window_is_set_to_along_a_beat_are_cue_states`）。
- **精灵球放出与收回简单动画（双端同步）：**
  - 新增 `ui/fx_plan.py:ball` 与 `web/fx.js:ball`，在 `fx:sendout`（抛球弧线旋转 + 白光爆发）与 `fx:withdraw`（红色收回光束 + 球体飞回）期间分别由 `ui/fx_stage.py:draw_ball` 与 `web/fx.js:drawBall` 绘制（减弱动效 `calm` 模式下关闭）。
  - **回归测试：** `tests/test_ui_fx_plan.py`（`test_the_pokeball_on_sendout_and_withdraw_matches_the_page`，Python/JS 逐项对账）。
- **无合法招式时仅显示 Struggle（双端同步）：**
  - **修复前：** 专爱道具锁招后出现 PP 耗尽或被 Disable 等无合法招式场景时，界面未切为仅显示 Struggle。
  - **修复后：** `ui/presenter.py` 在需要选招且 `move_mask` 全为 0 时仅显示 1 个可用的 `Struggle` 按钮并禁用 Z 招式开关（桌面与网页共用）。
  - **回归测试：** `tests/test_ui_presenter.py`（`test_with_no_move_to_choose_the_one_button_is_struggle`）、`tests/test_engine_legal.py`（`test_a_pokemon_locked_by_an_item_into_a_move_it_cannot_use_struggles`）。

### #124 — Fix Pain Split HP average to round down for both sides

- **修复前（待修清单原 #39）：** `engine/rules/moves_status.py` 的 `pain_split` 用浮点除法 `(user.HP + target.HP) / 2` 计算平均体力，双方体力之和为奇数时产生小数体力值。
- **修复后：** 改为整数向下取整 `(user.HP + target.HP) // 2`（仍受各自 `maxHP` 上限约束）；重录规则语料预期 `tests/equivalence_rules.expected.json.gz`（仅 `move:Pain Split (move-painsplit-attacked)` 一局摘要变化），并从 `docs/PENDING_ISSUES.md` 移除原 #39。
- **回归测试：** `tests/test_engine_moves.py` 新增 `PainSplitTests`（奇数和、整数类型与上限截断）；`tests.test_engine_moves` 与 `tests.test_rules_corpus`（562 局）41/41 通过。

### #123 — Stage 5, batch 5h: final rule coverage report, rule-authoring docs and Stage 5 structural wrap-up (closes 5h)

**架构重构阶段 5（数据驱动的规则层）最后一个纯结构批次 5h（收口，叠在 PR #122 `refactor/stage5g-query-moves` 上）：阶段 5 全部结构批次 5a–5h 收尾。** 本 PR 仅包含文档与最终覆盖报告，全部运行代码、数据与测试与通过完整 L3 门禁的 PR #122（`fc96d56`）逐字节相同。

- **改了什么：**
  - 新增 [`docs/RULE_COVERAGE.md`](RULE_COVERAGE.md) 并在 [`docs/README.md`](README.md) 登记：记录 5a–5g 全部 **496 个登记处理函数**（145 个钩子点、15 个处理模块）、5 个零导入声明表模块、2 个通用效果模块、562 局规则语料覆盖实测（753 处 / 751 处监视，329 个处理函数命中）、各批特征测试与变异检查总账、规则层外全部 125 处残余清单逐项核查（**0 处未解释**，满足 5h 收口停下条件）、预置队伍未实现的 12 个特性与 16 种道具、`data/dex.py` 未接线字段清单（招式 28 / 图鉴 15）及相对 5a 累计 +6.6% 的成对性能实测轨迹。
  - 更新 [`docs/agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md)（新增第 5.9 节：补全 `tools/rule_names.py` / `tools/rule_coverage.py` 用法、纯结构批次与规则修复 PR 的声明差异/`--known`/新基线命名/AI 校准/变异检查验收口径）、[`CLAUDE.md`](../CLAUDE.md)（“写一条规则”改为规则层登记写法，同步 5h 状态与规则测试数量 22 模块 142 条）、[`docs/MILESTONES.md`](MILESTONES.md)（新增 2026-12-13 阶段 5 结构批次里程碑）与 [`docs/plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态置为 5a–5h 全部完成，列出待用户决定的 R0–R7 规则修复先后与 `_was_*` 旧对照函数去留）。
  - 按方案 5h 第 3 条，`tests/test_engine_queries.py` 的 `_was_calc_stat` 等四个旧对照与 `tests/test_engine_legal.py` 的 `_was_finish_turn` 原样保留，待用户确认是否删除。
- **怎样确认：** `git diff fc96d56..HEAD -- engine main lib ai ui web session net tools tests data` 为空，复用 PR #122 完整 L3 门禁证据（全套 1,934/1,934 OK 0 跳过、31/31 历史基线 0 differ、5/5 冒烟退出码 0、累计 CPU +6.6%）；另在本树实跑 7 份文档相对链接校验（0 断链）、文档中全部命令（`rule_names.py`、`rule_coverage.py`）与规则层定向测试全部通过。

### #122 — Stage 5, batch 5g (2/2): register 33 query-side move rules (closes 5g)

**架构重构阶段 5（数据驱动的规则层）第七批 5g（攻击招式）的第二个也是最后一个 PR（叠在 PR #121 `refactor/stage5g-settle-moves` 上）：5g 收尾。** 查询侧读招式的全部 33 处规则（8 个查询钩子点）搬进纯查询模块 `engine/rules/moves_query.py`，`engine/queries.py` 与 `engine/queries.py` 不再散落按招式名顺序分支。对局的过程和结果不变（L3，差异白名单为空）。

- **改了什么：**
  - `engine/rules/moves_query.py`（纯查询模块，排除在 `TheLayerIsInnocuous.SETTLE` 之外，纳入 `tests/test_views.py` `Seen` 槽位检查）：登记全部 **33 处**查询侧招式处理函数，覆盖 `fixed_damage`（5：`Counter`、`Mirror Coat`、`Endeavor`、`Nature's Madness`、`Guardian of Alola`）、`power`（16：`Knock Off`、`Stored Power`、`Avalanche`、`Revenge`、`Payback`、`Earthquake`、`Pursuit`、`Return`、`Water Shuriken`、`Acrobatics`、`Low Kick`、`Grass Knot`、`Heavy Slam`、`Heat Crash`、`Electro Ball`、`Gyro Ball`）、`attack_defense`（1：`Foul Play`）、`damage_modifier`（5：`Rollout`、`Ice Ball`、`Triple Kick`、`Triple Axel`、`Facade`）、`ignore_burn_damage_penalty`（1：`Facade`，复用 `Guts` 同一查询钩子点）、`reaches_off_field`（2：`Earthquake`、`Thunder`）、`turned_away_status`（1：`Thunder Wave`）、`type_effectiveness`（2：`Flying Press`、`Freeze-Dry`）。
  - `engine/hooks.py`、`engine/queries.py`、`engine/queries.py`、`engine/rules/volatiles.py`：`hooks.py` 新增 7 个查询钩子点并导入 `moves_query`；`queries.py` 与 `functions.py:calc_type_buff` 全程经 `hooks.ask(MOVE_POINT_HOOKS, ...)` O(1) 位置参数分发，零注册表旁路，并移除 `queries.py` 未使用的 `math`/`mega_stones`/`memories`/`plates` 导入；`volatiles.py` 更新 `substitute` 读方为 `moves_query.py:knock_off_power`。
  - 守卫与测试：新增 `tests/test_rules_query_moves.py` + 干净 `db7a62b` 录制的 `tests/query_moves.json.gz`（74 个场面）；同步更新 `tests/test_engine_queries.py`、`tests/test_views.py`、`tests/test_rules_registry.py`。
- **清单与覆盖报告。** 清单从 #121 的 547 处（规则代码 310）降至 **519 处（规则代码 282、策略 AI 152、界面 85）**；规则代码招式位置从 69 处降至 **41 处**（`engine/queries.py` 31 → 2 仅剩 `ct_move` 与 `ConfusionHit`、`engine/queries.py` 3 → 1 仅剩 `Z_POWER_OVERRIDES`；`queries.py` 道具 5 → 1、物种 3 → 0）。覆盖报告 753 处（751 处监视，含 **496 个登记处理函数**：特性 211、招式 108、道具 106、场地 42、回合内状态 26、异常 3），562/562 局规则语料在包装下逐局相同。
- **特征测试与变异检查。** 74 组旧代码录制场面覆盖全部 33 个查询侧招式处理函数；变异检查逐一撤掉 `MOVE_POINT_HOOKS` 全部 33 个查询招式处理函数并恢复字典次序，**33/33 全见（0 漏网）**。
- **性能实测（两份干净导出交替成对 CPU 时间，单线程数学库，32 轮 × 4 遍 = 每棵树 128 遍）：**
  - 相对 PR #121（`db7a62b` 对 `fc96d56`）：中位数 0.7133 → 0.7219 秒，**+1.2%**（95% 区间 −0.8% 到 +3.5%；均值 +2.1%）。
  - 相对 5a 基线（`52cf2af` 对 `fc96d56`）：累计中位数 0.6631 → 0.7068 秒，**+6.6%**（95% 区间 **+5.1% 到 +8.0%**；均值 +5.6%），5b–5g 全部 496 个处理函数收齐后整体 95% 置信区间稳稳低于 10% 预算。
- **声明的差异**：无（白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、5g 一节、第 10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `fc96d56` 上；本提交只动文档）**：
  - 全套（三子模块检出着，页面服务器 `:30042` 开着）：`Ran 1934 tests in 918.603s`，`OK`——通过 1934、失败 0、错误 0、跳过 0（#121 为 1933，多的 1 条是 `tests/test_rules_query_moves.py`）。
  - 语料：31 份历史记录（阶段 4 的 30 份和 562 局规则语料）全部 0 differ（825 秒；协议第 1 版线上 8 相同 + 1 仅 4g 声明差异；“退出码 0 而不是 0 differ 的记录：0”）。
  - 界面的 dump 没有重录：未改任何公告（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），7 份界面与线上记录全部 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码均为 0（实跑 45 秒；AI 内部错误 0）。
  - 预算：0 次失败运行（定向 173/173、变异 33/33 与全量 L3 门禁一次通过）。

### #121 — Stage 5, batch 5g (1/2): move tables, generic attack effects and 42 settle-side move rules

**架构重构阶段 5（数据驱动的规则层）第七批 5g（攻击招式）的第一个 PR（叠在 PR #120 `refactor/stage5f-status-moves` 上）：招式声明表、通用攻击效果与全部 42 个结算侧招式处理函数。** 对局的过程和结果不变（L3，差异白名单为空）。

- **改了什么：**
  - `engine/rules/moves.py`（零导入声明模块）：收纳 `PROTECT_MOVES`、`PULSE_MOVES`、`RECOIL_MOVES`、`BITING_MOVES`、`CRIT_MOVES`（`engine/ids.py` 原名重导出同一对象，原样保留 `'Spike Shield'` 与 `'Double Edge'`）、`Z_POWER_OVERRIDES`（`engine/queries.py:gen_z_move` 改读表，消除 7 处 `if/elif`）、`SELF_DESTRUCT_MOVES`、`CHARGE_SUN_MOVES` 与 `OFF_FIELD_MOVES`。
  - `engine/effects/attack.py`（纳入 `TheLayerIsInnocuous.SETTLE` 与 `tests/test_engine_report.py` 守卫）：收纳七个通用攻击效果解释器——`apply_self_destruct`、`apply_charge_and_off_field`、`apply_hit_count`、`apply_contact`、`apply_secondaries`、`apply_drain`、`apply_recoil`；随机数函数由调用方经参数传入，严格保持原抽数次序与报告次序。
  - `engine/hooks.py` 与 `engine/rules/moves_settle.py`（纳入 `SETTLE` 与 `test_engine_report.py` 守卫）：`hooks.py` 新增 `MOVE_POINT_HOOKS` 与双参数 `@move(point, id)`（保留 5f 的单参数 `@move(id)` / `MOVE_HOOKS`），登记全部 **42 个**结算侧招式处理函数（13 个钩子点：`move_type`、`before_move_use`、`before_move_gate`、`before_hit_effect`、`on_miss`、`break_protect`、`before_hits`、`hit_count`、`on_hit`、`secondary_effect`、`after_attack`、`after_attack_item`、`after_hit_switch`）；无法命中数据表的遗留错名（`'Nature Gift'` 第 187 条、`'Hidden Power [Fire]'`、`'Boton Pass'` 第 41 条）保持在调用处注释留存而不按错名登记。
  - 接线、元数据与工具：`main/utils.py` 再删 230 余行招式分支；`engine/rules/field.py`、`statuses.py`、`volatiles.py` 与 `data/dex.py` 同步更新读方（`field.py` 中不再残留非旧测试的 `main/utils.py` 读方）；`tools/rule_coverage.py` 补齐 `MOVE_POINT_HOOKS` 监视；`tools/rule_names.py` 修正仅跳过 `data/moves.py` 而不跳过 `engine/rules/moves.py`。
  - 守卫与测试：新增 `tests/test_rules_settle_moves.py` + 旧代码 `4237f26` 录制的 `tests/settle_moves.json.gz`（73 个场面）、`tests/test_rules_move_tables.py`（3 条声明表与 Z 招式威力校验）；同步更新 `tests/test_engine_report.py`、`tests/test_rules_registry.py`、`tests/test_rules_corpus.py`（随着 463 条规则迁入 O(1) 登记表，单测内剩余字面量询问下限同步调至 `>= 150`）。
- **清单与覆盖报告。** 清单从 #120 的 577 处（规则代码 340）降至 **547 处（规则代码 310、策略 AI 152、界面 85）**；规则代码招式位置从 99 处降至 **69 处**（`main/utils.py` 35 → 5，`engine/queries.py` 9 → 3）。覆盖报告 748 处（746 处监视，含 **463 个登记处理函数**：特性 211、道具 106、招式 75、场地 42、回合内状态 26、异常 3），562/562 局规则语料在包装下逐局相同。
- **特征测试与变异检查。** 73 组旧代码录制场面 + 3 条表测试；变异检查逐一撤掉 `MOVE_POINT_HOOKS` 全部 42 个结算侧招式处理函数并恢复字典次序，**42/42 全见（0 漏网）**。
- **性能实测（两份干净导出交替成对 CPU 时间，单线程数学库，32 轮 × 4 遍 = 每棵树 128 遍）：**
  - 相对 PR #120（`4237f26` 对 `7e27bea`）：中位数 0.7147 → 0.7293 秒，**+2.0%**（95% 区间 −1.0% 到 +4.4%；均值 **−0.1%**）。
  - 相对 5a 基线（`52cf2af` 对 `7e27bea`）：累计中位数 0.6884 → 0.7185 秒，**+4.4%**（95% 区间 +1.4% 到 +7.1%；均值 +4.0%），463 个处理函数落地后仍不到 10% 预算的一半。
- **声明的差异**：无（白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、5g 一节、第 10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `7e27bea` 上；本提交只动文档）**：
  - 全套（三子模块检出着，页面服务器 `:30041` 开着）：`Ran 1933 tests in 940.953s`，`OK`——通过 1933、失败 0、错误 0、跳过 0（#120 为 1929，多的 4 条是 `tests/test_rules_settle_moves.py` 1 条与 `tests/test_rules_move_tables.py` 3 条）。
  - 语料：31 份历史记录（阶段 4 的 30 份和 562 局规则语料）全部 0 differ（814 秒；协议第 1 版线上 8 相同 + 1 仅 4g 声明差异；“退出码 0 而不是 0 differ 的记录：0”）。
  - 界面的 dump 没有重录：未改任何公告（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），7 份界面与线上记录全部 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码均为 0（实跑 45 秒；AI 内部错误 0）。
  - 预算：1 次失败定向运行（`attack.py` 导入形式与语料 `asked` 阈值随 O(1) 登记表同步），1 个修复循环；首轮门禁因缺少 `evidence/tests/` 目录未启动 `suite`（0 用例运行），补建目录后单步补跑通过。

### #120 — Stage 5, batch 5f: extract status-move effects and register 33 status moves (closes 5f)

**架构重构阶段 5（数据驱动的规则层）第六批 5f（变化招式，叠在 PR #119 `refactor/stage5e-query-items` 上）：5f 收尾。** 把 `Utils.resolve_move` 的 Z 变化招式效果、`Utils.effect_move` 变化招式段的全部通用字段和通用回复迁入 `engine/effects/status.py`，把全部 33 个具名变化招式经 `@move(...)` 登记进 `engine/rules/moves_status.py`；对局的过程和结果不变（L3，差异白名单为空）。

- **改了什么：**
  - `engine/effects/status.py`（纳入 `TheLayerIsInnocuous.SETTLE` 与 `tests/test_engine_report.py` 守卫）：收纳三个通用变化招式解释器——`apply_z_status`（六种 `zMove['effect']` 与 `zMove['boost']`）、`apply_status_fields`（`boosts`、`status`、`volatileStatus`、`weather`、`pseudoWeather`、`terrain`、`sideCondition`、`slotCondition`）、`apply_generic_heal`（`heal` 比例回复）。
  - `engine/rules/moves_status.py`（纳入 `SETTLE` 与 `test_engine_report.py` 守卫）：经 `@move(...)` 登记全部 **33 个**具名变化招式（`Belly Drum`、`Topsy-Turvy`、`Psych Up`、`Defog`、`Trick`、`Heart Swap`、`Power Swap`、`Guard Swap`、`Speed Swap`、`Conversion`、`Pain Split`、`Haze`、`Curse`、`Heal Bell`、`Aromatherapy`、`Moonlight`、`Synthesis`、`Shore Up`、`Roost`、`Rest`、`Strength Sap`、`Soak`、`Forest's Curse`、`Trick-or-Treat`、`Roar`、`Whirlwind`、`Skill Swap`、`Simple Beam`、`Worry Seed`、`Gastro Acid`、`Mean Look`、`Spider Web`、`Block`）；`Roar`/`Whirlwind` 强制换人返回 `('switch', target.pid)` 由 `effect_move` 包装为 `Switch`，其余返回 `True` 区分命中具名处理函数；`apply_status_fields` 仍先于 `hooks.ask_move` 运行以保持 `Curse` / `Gastro Acid` 先触发 `volatileStatus` 的既有次序；待修第 187 条中无法命中数据名的 `'Conversion2'`（数据名 `'Conversion ex'`）保留死分支注释，`'Sunlight'`（未实现的 `'Morning Sun'`）不进入登记表。
  - `engine/hooks.py`、`main/utils.py`、`engine/rules/field.py`、`data/dex.py`、`tools/rule_coverage.py`：`hooks.py` 导入 `moves_status`；`main/utils.py` 删除 217 行变化招式分支；`field.py` 将 `sunnyday` 与 `Sandstorm` 的 `read_by` 更新至 `moves_status.py:weather_heal` 与 `shore_up`；`data/dex.py` 更新通用字段阅读位置说明；`tools/rule_coverage.py` 补齐对 `hooks.MOVE_HOOKS` 的监视与统计。
  - 守卫与测试：新增 `tests/test_rules_status_moves.py` + 旧代码 `7c5053e` 录制的 `tests/status_moves.json.gz`（68 个场面覆盖全部 Z 变化效果、全部通用字段、通用回复与全部 33 个具名变化招式）；更新 `tests/test_engine_report.py` 与 `tests/test_rules_registry.py`（`rule_files()` 递归扫描 `engine/` 子目录以持续校验搬入 `engine/effects/` 的数据字段读取，`TheStateOfTheBatch.MOVE` 锁定 33 个招式登记）。
- **清单与覆盖报告。** 清单从 #119 的 606 处（规则代码 369）降至 **577 处（规则代码 340、策略 AI 152、界面 85）**；规则代码招式位置从 128 处降至 **99 处**（`main/utils.py` 64 → 35，变化招式分支仅余未命中死分支 `'Conversion2'` 与 5 处 `resolve_move` 命中前门控）。覆盖报告 740 处（738 处监视，含 **421 个登记处理函数**：特性 211、道具 106、场地 42、招式 33、回合内状态 26、异常 3），562/562 局规则语料在包装下逐局相同。
- **特征测试与变异检查。** 68 组旧代码录制场面覆盖全部通用字段与全部 33 个具名变化招式；变异检查逐一撤掉 `MOVE_HOOKS` 全部 33 个登记项并恢复字典次序，**33/33 全见（0 漏网）**。
- **性能实测（两份干净导出交替成对 CPU 时间，单线程数学库，32 轮 × 4 遍 = 每棵树 128 遍）：**
  - 相对 PR #119（`7c5053e` 对 `b0a2763`）：中位数 0.6327 → 0.6355 秒，**+0.4%**（95% 区间 −0.3% 到 +2.4%；均值 +0.7%）。
  - 相对 5a 基线（`52cf2af` 对 `b0a2763`）：累计中位数 0.6734 → 0.6997 秒，**+3.9%**（95% 区间 +1.5% 到 +5.8%；均值 +2.3%），仍稳稳低于 10% 预算。
- **声明的差异**：无（白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、5f 一节、第 10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `b0a2763` 上；本提交只动文档）**：
  - 全套（三子模块检出着，页面服务器 `:30039` 开着）：`Ran 1929 tests in 933.611s`，`OK`——通过 1929、失败 0、错误 0、跳过 0（#119 为 1928，多的 1 条是本 PR 的 `tests/test_rules_status_moves.py`）。
  - 语料：31 份历史记录（阶段 4 的 30 份和 562 局规则语料）全部 0 differ（819 秒；协议第 1 版线上 8 相同 + 1 仅 4g 声明差异；“退出码 0 而不是 0 differ 的记录：0”）。
  - 界面的 dump 没有重录：未改任何公告（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），7 份界面与线上记录全部 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码均为 0（实跑 44 秒；AI 内部错误 0）。
  - 预算：0 次失败运行（定向 281/281、变异 33/33 与全量 L3 门禁一次通过）。

### #119 — Stage 5, batch 5e (2/2): register query-side item rules (closes 5e)

**架构重构阶段 5（数据驱动的规则层）第五批 5e（道具）的第二个也是最后一个 PR（叠在 PR #118 `refactor/stage5e-items` 上）：5e 收尾。** 查询侧读道具的全部 76 处规则（8 个查询钩子点）搬进纯查询模块 `engine/rules/item_query.py`，`engine/queries.py`、`engine/legality.py` 与 `engine/queries.py` 不再散落按道具名分支。对局的过程和结果不变（L3，差异白名单为空）。

- **改了什么：**
  - `engine/rules/item_query.py`（纯查询模块，不进 `TheLayerIsInnocuous.SETTLE`，严禁 `emit` / 抽随机数 / 写状态）：登记 **76 处**查询侧道具处理函数，覆盖 `may_switch_or_act`（Choice Band / Specs / Scarf）、`bypass_trap`（Shed Shell）、`grounded`（Air Balloon，与 `item_settle.py` 共用 `engine/rules/items.py` 的 `AIR_BALLOON` 保留第 175 条）、`stats`（Choice Band / Specs / Scarf / Assault Vest / Eviolite）、`critical_stage`（Scope Lens / Razor Claw）、`offensive_damage_item`（45 个：Muscle Band、Wise Glasses、Expert Belt、Life Orb、Normal Gem、Metronome 及 18 系共 39 种属性强化石板/道具）、`defensive_damage_item`（17 种 `ATTR_BERRIES`，保留 `Coba Berry -> Fighting` 与 `Chilan Berry` 减半普通系）、`accuracy`（Wide Lens / Zoom Lens）。
  - `engine/queries.py`、`engine/legality.py`、`engine/queries.py`：全程经 `hooks.ask(ITEMS, ...)` 位置参数分发，零注册表旁路，不放宽 `test_engine_queries.py` 守卫；`stat_values` 合并为单个 `values` 列表依次经特性、天气、Unburden、道具、麻痹与 Wonder Room（省去每调用一次的列表重建与两次 7 元解包）；`damage` 用两次 O(1) 钩子查找取代 25 处攻击道具顺序分支与 2 处减伤果分支；移除 `engine/queries.py` 未使用的 `attr_berry` 导入与 `engine/legality.py` 的 `CHOICE_ITEMS`。
  - 守卫与测试：新增 `tests/test_rules_query_items.py` + 旧代码 `110c290` 录制的 `tests/query_items.json.gz`（87 场面 + Air Balloon 接地恒等契约）；同步更新 `tests/test_engine_queries.py`、`tests/test_engine_legal.py`、`tests/test_rules_registry.py`、`tests/test_views.py`（将 `item_query.py` 纳入 `Seen` 槽位检查）。
- **清单与覆盖报告。** 清单从 #118 的 661 处（规则代码 424）降至 **606 处（规则代码 369、策略 AI 152、界面 85）**；规则代码道具位置从 92 处降至 **55 处**（`engine/queries.py` 40 → 5 仅剩 `item_in_force` `'Berry'` 与 `Knock Off` 4 处、`engine/legality.py` 3 → 0、`engine/queries.py` 1 → 0；其余均为 8 张声明表、投影映射、形态/建队判定、5g 招式相关与场地/特性交叉引用）。覆盖报告 736 处（734 处监视，含 **388 个登记处理函数**：特性 211、道具 106 / 99 个道具 / 25 个钩子点、场地 42、回合内状态 26、异常 3），562/562 局规则语料在包装下逐局相同。
- **特征测试与变异检查。** 87 组旧代码录制场面覆盖全部 76 处查询道具登记；变异检查逐一撤掉 `ITEM_HOOKS` 全部 76 个查询道具处理函数并恢复字典次序，**76/76 全见（0 漏网）**。
- **性能实测（两份干净导出交替成对 CPU 时间，单线程数学库，32 轮 × 4 遍 = 每棵树 128 遍）：**
  - 相对 PR #118（`110c290` 对 `665ede6`）：中位数 0.7075 → 0.7140 秒，**+0.9%**（95% 区间 −1.3% 到 +2.1%；均值 +0.3%，几乎零开销）。
  - 相对 5a 基线（`52cf2af` 对 `665ede6`）：累计中位数 0.7120 → 0.7270 秒，**+2.1%**（95% 区间 +0.7% 到 +4.7%；均值 +4.0%），5b–5e 全部 388 个处理函数落地后仍稳稳低于 10% 预算。
- **声明的差异**：无（白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、5e 一节、第 10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `665ede6` 上；本提交只动文档）**：
  - 全套（三子模块检出着，页面服务器 `:30038` 开着）：`Ran 1928 tests in 836.412s`，`OK`——通过 1928、失败 0、错误 0、跳过 0（#118 为 1926，多的 2 条是本 PR 的 `tests/test_rules_query_items.py`）。
  - 语料：31 份历史记录（阶段 4 的 30 份和 562 局规则语料）全部 0 differ（701 秒；协议第 1 版线上 8 相同 + 1 仅 4g 声明差异；“退出码 0 而不是 0 differ 的记录：0”）。
  - 界面的 dump 没有重录：未改任何公告（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），7 份界面与线上记录全部 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码均为 0（等守卫后实跑 45 秒；AI 内部错误 0）。
  - 预算：0 次失败运行（定向 148/148、变异 76/76 与全量 L3 门禁一次通过）。

### #118 — Stage 5, batch 5e (1/2): item declaration tables and settle-side item rules

**架构重构阶段 5（数据驱动的规则层）第五批 5e（道具）的第一个 PR（叠在 PR #115 `refactor/stage5d-query-abilities-pr` 上）：把八张道具分类表迁入规则层声明模块 `engine/rules/items.py`，并把 `engine/mon.py` 与 `main/utils.py` 里全部 30 处结算侧道具规则迁入 `engine/rules/item_settle.py`。** 对局的过程和结果不变（L3，差异白名单为空）。

- **改了什么：**
  - `engine/rules/items.py`（零导入声明模块）：收纳原 `engine/ids.py` 的八张道具表（`Z_CRYSTALS` 18、`MEGA_STONES` 47、`MEMORIES` 17、`TYPE_PLATES` 17、`HP_BERRIES` 5、`STAT_BERRIES` 5、`ATTR_BERRIES` 17、`NATURE_GIFT` 67）与 `is_unremovable` 辅助函数；`engine/ids.py` 原名重导出同一对象，AI、界面、工具与测试零改动；保留现行遗留项（`Coba Berry -> 'Fighting'`）。
  - `engine/rules/item_settle.py`（纳入 `TheLayerIsInnocuous.SETTLE` 与 `tests/test_engine_report.py` 守卫）：在 `hooks.ITEM_HOOKS` 上登记 30 处结算侧道具处理函数（29 个道具、17 个钩子点，新增 9 个结算钩子点：`after_volatile`、`recovery_berry`、`stat_berry`、`after_terrain_end_of_turn`、`before_faint`、`after_hit_switch`、`contact_item`、`after_move_damage`、`after_move_heal`），覆盖 Lum Berry、Mental Herb、Big Root、White Herb（保持无 `actor`/`players` 报告）、Air Balloon（上下场与受伤均保留 `is AIR_BALLOON` 恒等判定以保持第 175 条现行行为）、Sitrus Berry、5 种回复树果、5 种能力树果（严格保持 Emergency Exit 夹在回复果与能力果之间）、Leftovers、Black Sludge、Toxic Orb、Flame Orb、Focus Sash（保持先于 Endure）、Choice Band/Scarf/Specs 锁招、Eject Button / Red Card（返回 `(pid,)` / `()` 区分无处理，保持触发但未换人时仍跳过 U-turn）、Rocky Helmet、Life Orb、Shell Bell。
  - `engine/mon.py` 与 `main/utils.py`：全部 14 处（`mon.py`）和 8 处（`utils.py`）结算侧道具分支改为经 `hooks.ask(hooks.ITEM_HOOKS, ...)` 分发，`lose_item` 改用 `items.is_unremovable`。
  - 工具与守卫：`tools/rule_coverage.py` 补齐对 `hooks.ITEM_HOOKS` 的监视与统计；`tools/rule_names.py` 的 `shared_tables` 追踪重导出别名（并采用 `TYPE_PLATES` 避开 `ui/fx_plan.py` 的 `PLATES` 命名冲突）；同步更新 `tests/test_engine_report.py`、`tests/test_engine_turn.py`、`tests/test_rules_registry.py`，新增 `tests/test_rules_item_tables.py` 与 `tests/test_rules_settle_items.py`。
- **清单与覆盖报告。** 清单从 #115 的 682 处（规则代码 445）降至 **661 处（规则代码 424、策略 AI 152、界面 85）**；规则代码道具位置从 114 处降至 **92 处**（`engine/mon.py` 16 → 0，`main/utils.py` 12 → 5，剩余集中在 5e-2 查询侧 `engine/queries.py` 40 处与 5g 招式相关逻辑）。覆盖报告 714 处（713 处监视，含 **312 个登记处理函数**：特性 211、道具 30、场地 42、回合内状态 26、异常 3），562/562 局规则语料在包装下逐局相同。
- **特征测试与变异检查。** 新增 `tests/test_rules_settle_items.py` + 旧代码 `624e3e1` 录制的 `tests/settle_items.json.gz`（57 个场面 + Air Balloon 恒等契约测试）以及 `tests/test_rules_item_tables.py`（5 条表校验）。变异检查逐一撤掉 `ITEM_HOOKS` 全部 30 个登记项并恢复字典次序，**30/30 全部被察觉（0 漏网）**。
- **性能实测（两份干净导出交替成对 CPU 时间，单线程数学库，32 轮 × 4 遍 = 每棵树 128 遍）：**
  - 相对 PR #115（`624e3e1` 对 `86d9a13`）：中位数 0.8665 → 0.8635 秒，**−0.3%**（95% 区间 −4.2% 到 +4.7%；均值 +1.7%，冷路径无明显增量）。
  - 相对 5a 基线（`52cf2af` 对 `86d9a13`）：累计中位数 0.7720 → 0.7970 秒，**+3.2%**（95% 区间 −0.1% 到 +6.1%；均值 +3.3%），稳稳低于方案 1.2 节的 10% 预算。
- **声明的差异**：无（白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、5e 一节、第 10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `86d9a13` 上；本提交只动文档）**：
  - 全套（三子模块检出着，页面服务器 `:30037` 开着）：`Ran 1926 tests in 1029.919s`，`OK`——通过 1926、失败 0、错误 0、跳过 0（#115 为 1919，多的 7 条是本 PR 新增的 2 条结算道具用例与 5 条道具声明表用例）。
  - 语料：31 份历史记录（阶段 4 的 30 份和 562 局规则语料）全部 0 differ（866 秒；协议第 1 版线上 8 相同 + 1 仅 4g 声明差异；“退出码 0 而不是 0 differ 的记录：0”）。
  - 界面的 dump 没有重录：未改任何公告（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），7 份界面与线上记录全部 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码均为 0（等待守卫后实际运行 49 秒；AI 内部错误 0）。
  - 预算：1 次失败定向运行（`tests/test_rules_registry.py` 仍期望 `item` 登记表为空、`tests/test_engine_turn.py` 计数 5 处 `Switch` 返回因 Eject Button/Red Card 共用 1 处变为 4），1 个修复循环；此后定向、30/30 变异与全量 L3 门禁一次通过。
  - 
### #114 — ai/models: the distilled networks and the search player's value networks as two new series

训练这条线的第 6 步留下的网络进了模型库：蒸馏出来的五个策略（训练方案 7.5 节）和搜索选手用的五个价值网。**没有改代码**：子模块 `ai/models` 指向 `Rinascere0/PBE_models` 的新提交 `e04e736`（Rinascere0/PBE_models#1），`tests/test_rl_search.py` 多一条，文档记读数。细节在 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 26 节。

- **模型库多了两个系列**（22 个网络，167 MB；原来是 12 个、91 MB）。`distill_s0` 到 `distill_s4`：模型库里的 `newx16_s<k>` 在新旧各 100,000 局上再训 3 个 epoch 的权重，逐字节同评估时读的文件。`value_s0` 到 `value_s4`：给搜索选手估叶子用的价值网（同 `newx16_s<k>` 的训练，停在第 1 个 epoch 的第 5 到 7 个十分之一）。`models.json` 的格式升到 2；曲线的八个系列和它们的十二个网络同原来逐键相同。
- **读数**（500 组换边对子，同 #101；得分是百分数，方括号里是 95% 区间）：蒸馏出来的策略对策略 AI 52.73 [49.13, 56.12]，对 Genius 48.13 [44.89, 51.45]；出发的 `newx16` 是 49.50 [45.91, 53.07] 和 44.94 [41.74, 48.17]；搜索选手是 67.42 [64.13, 70.70] 和 57.45 [54.53, 60.63]。蒸馏 − 裸策略：对策略 AI **+3.23 [+0.08, +6.33]**，对 Genius **+3.19 [+0.65, +5.48]**；蒸馏 − 搜索选手：对策略 AI -14.69 [-19.01, -10.35]。预先写下的线（+3.0 以上、区间不含零，不明确比搜索选手差，对 Genius 不整个在零以下）：没过。
- **默认系列没有动**（还是 `newx16`）：蒸馏出来的策略没有过预先写下的线。
- **搜索选手的价值网按名字**：`search:newx16_s0+value_s0`、`POKE_RL_VALUE=value_s0`；第 24、25 节里说价值网在仓库外的几句改了。
- **文档**：[`MILESTONES.md`](MILESTONES.md) 的神经网络那一条补了第 6 步；根 `README.md` 的 AI 表、`CLAUDE.md` 的玩家一节指向第 26 节。
- **测试**：`tests/test_rl_search.py` 多 1 条（`TheGameTests.test_the_archived_value_network_is_taken_by_name`）：价值网按名字打一局，同两个文件按路径打的那一局逐项相同。
- **顺带记下的**：待修第 202 条（竞技场一侧的玩家建不出来时汇总自己崩了）。不在这一条的范围里，没有修。

- **怎样确认（L1，Python 3.12.3，torch 2.8.0+cpu，numpy 2.2.6；门禁跑在 `991a272` 上，基线 `c1096d8`）**：

  - 冒烟：0 line(s) not as expected; 1a: Illegal actions the environment had to replace: 0;Replayed 20 games: 20 came out the same.; 1b:   undecided: {'timeout': 1} | avg rounds of decided games: 39.2 | AI internal errors: 0; 2a:   undecided: none | avg rounds of decided games: 33.4 | AI internal errors: 0; 2b:   undecided: none | avg rounds of decided games: 107.2 | AI internal errors: 0; 4distill (a distilled network by name through the collector): Illegal actions the environment had to replace: 0; 5search (the search seat with both networks by name): Illegal actions the environment had to replace: 0; 6arena (a distilled network by its variable, against RandomPlayer):   undecided: none | avg rounds…
  - 新用例在基线上：exit 1 in the export of c1096d8 with the published archive and the new test file: Ran 11 tests in 34.695s FAILED (errors=1) ; the one error is the test that was added (ERROR: test_the_archived_value_network_is_taken_by_name (tests.test_rl_search.TheGameTests.test_the_archived_value_network_is_taken_by_name) ), 0 failures, 10 pass, 0 skipped of 11
  - 语料，随机座位，2,000 局：2000 games in each, 138997 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，`AlphaPlayer` 对 `AlphaPlayer`，2,000 局：2000 games in each, 110568 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，两个结构化网络按检查点的路径，300 局：300 games in each, 24688 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，同样两个网络按名字，300 局：300 games in each, 24688 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，影子座位对策略 AI，40 局：40 games in each, 3223 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，策略 AI 对先读 AI，40 局：40 games in each, 2803 decision points; 0 differ; exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt
  - 语料，搜索座位按名字（`search:newx16_s3+value_s3`）对同一座位按两个文件的路径，20 局：20 games in each, 1806 decision points; 0 differ; the recordings: by path exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c…
  - 语料，搜索座位按名字，20 局，录两遍：20 games in each, 1806 decision points; 0 differ
  - 语料，蒸馏出来的网络对策略 AI，20 局，录两遍：20 games in each, 1722 decision points; 0 differ; Illegal actions the environment had to replace: 0;
  - 神经网络测试组：15 modules; Ran 174 tests in 217.555s OK  skipped: 0 lines of 'skipped'; load 144.08 144.60 143.66
  - 没有模型库的检出：exit 0 in /home/yanjie.shen/workspace/pokemon_experiments/20261211_step6/6c/pr/wt_plain at the same commit (991a272), the archive absent: Ran 21 tests in 30.451s OK (skipped=7) ; skipped 7, passed 14
  - ruff：All checks passed! on 1 changed Python files (F, E9)
  - 语料允许的差异在比对以前写下（门禁的文件里，仓库外）：六个前后都录的语料一条也不许不同；搜索座位按名字和按路径录出来的必须逐局相同；按名字录两遍、蒸馏出来的网络录两遍必须各自相同。

### #117 — PokeShark in the lobby: full-viewport mobile gaming while playing; submodule at PokeShark #6

**接入 PokeShark 手机端单屏画面格局重设计（PokeShark #6），并在大厅网页侧于对局期间释放手机全屏视口。** 桌面客户端（PyQt）与桌面端网页（≥960×560）不变，引擎/AI/联机协议不变。

- **子模块** `games/pokeshark`：`d8c569c` → `f490711`（PokeShark master：#6 的横屏优先单屏无滚动牌桌 + 竖屏单屏无滚动排布、74×104 单行手牌含借出牌、mini 牌居中浮窗应答盘、右侧滑出战报抽屉含暗底遮罩与「关闭」键，并修复手机端 `layoutTable` 清 `cssText` 导致对手立绘与势力色丢失的问题；随本次冲突解决一并带入 #6 之后到 #35 的全部合入——英雄草案 #19–#22、扩展包 #24、AI 优化 #25–#33、规则修正 #34/#35）。
- **大厅手机端对局全视口**（`web/lobby.css`）：在 `@media (max-width: 959px), (max-height: 559px)` 下新增 `#lobby[data-game="true"][data-playing="true"]` 4 条规则，对局期间隐藏 50 px 底部导航栏 `.lb-nav`、去除 `.lb-body` 外边距并锁 `.lb-game` 不外滚（离开对局点游戏顶条「离开」或结算页「返回开局」，开局设置页底部导航保持可见）。
- **测试**：`tests/test_web_client_js.py` 钉住新增 4 条 CSS 规则。
- **怎样确认**（首次验证一次全过，0 轮修复循环）：读大厅与游戏的四个模块 `tests.test_game_pokeshark tests.test_ui_lobby tests.test_web_client_js tests.test_web_server` 共 254 个全过（139.6 s，OK）；游戏仓库定向 3 模块 137 OK、全量 + 双语料 865 OK、样例 8/8 不变；大厅网页无头 Chromium 实测 9 种尺寸（932×430 / 844×390 / 800×360 / 667×375 / 640×360 / 390×844 / 360×640 及桌面 1440×900 / 1366×768）全部 0 失败并逐张看图确认。未重跑与大厅/网页无关的引擎与 AI 全量套件，未在真机实测。
- **文档**：[`LOBBY.md`](LOBBY.md)（第 9 节）、[`WEB_CLIENT.md`](WEB_CLIENT.md)（第 4 节）、[`plans/POKESHARK.md`](plans/POKESHARK.md)（第 7 节第 25 条）。
- **冲突解决（2026-12-16）：** 在 #161 之后的 master 上重放本 PR：`docs/CHANGELOG.md` 一处冲突（本条小节归位到 master 同日块的末尾），其余五处文件自动合并无损；子模块改钉 `f490711`（见上）。随指针前进，`tests/test_web_server.py` 的 SharkChannelTests 改照游戏仓库自己的做法（其 #27）在其 `tests/frozen_ai.py`（AI 起点冻结的电脑）下打整局——这里钉的是通道、不是当天的电脑：表单键多出 `packs`（PokeShark #24），整局数字照游戏自己的 `test_shark_server.py`（首拍 950 ms 不变、489 步、65 回合内奸胜不变），其余四条全屏 CSS 规则与其钉子、大厅各文档不受影响。四个模块 **255 条全过**（135.3 s，OK）。

## 2026-12-12

### #116 — 对战窗口：大屏上场地的画面随窗口放大，手机全屏时长的是战报，战报的行不再压成点阵，横屏两列 1:1

**界面改版的第二轮（用户试玩 #109 之后的三点意见，[`plans/BATTLE_UI_DESIGN.md`](plans/BATTLE_UI_DESIGN.md) 的"G"）。** 网页客户端，四条：

- **PC 大屏**：场地缩放的 1.6 上限删掉（`battle.js` 的 `_fit_field`），画面就是那一列能占的宽和框子的高里更小的那份——2560×1440 上场地 1556×960（原来停在上限 960×592）。屏幕高度不够的地方本来就是高度说了算，1920×1080（973×600）、1440×900、1366×768 分毫不动。
- **手机竖屏**：进浏览器全屏（视口变高）时，长出来的是最近几行战报，场地一寸不动——按视口高度放大场地的规则删了，"小一档"改问屏幕的宽（全屏只加高不加宽，场地切换前后同一个尺寸）。
- **战报的点阵**（横竖屏都有、和全屏无关）：最近几行的行是那格弹性行的项且有 `overflow`，自动最小高是 0，行数一多每行被压成 2–4 像素、看着是点阵；行现在 `flex: none` 守住自己的高，装不下由那一格自己滚。
- **手机横屏**：两列各占一半（场地那一列至少和场地一样宽、至少一半），行距、工具栏和卡片收紧把高度还给场地——800×360 上场地 343×212 → 376×232，队伍卡 110 → 127 宽，招式卡 58 → 50 高。
- **改变浏览器大小时排布跟着重排**：装好之后场地的框子被样式表钉在和场地一样大，量它的观察器从此不再响，窗口拖着不走；现在观察框子和它站的格子两个。
- **场地状态栏不再压在"选择招式"上**（2026-12-13，用户在 PC 全屏时发现的）：对局中新增场地状态时状态栏出现在场地下方，场地的缩放没有重算，状态栏被挤出框子、盖住了下一行的标题。状态栏现在也在场地的观察器里：它出现、消失或换行，场地都重量一次（1920×1080：缩放 1.789 → 1.724，状态栏收在标题上方 8 像素）。
- **手机上的场地状态分得清是谁的**（2026-12-13）：以前手机上所有状态排在一行、不显示归属。现在每组带一个小色标（`FIELD` 灰、`YOU` 蓝、`FOE` 红）；竖屏的条幅里各组单独成行时按场地的上下排，横屏画在场地的左上角、一组一行（场地、对方、我），小屏横屏不再整个隐藏。PC 的状态栏不变（三组本来带字）。
- **招式标题前的图形与 PC 队伍行对齐**（2026-12-13）：招式的标题前是交叉的两剑（两端，和队伍的精灵球一样 14 像素、不带字）；网页的桌面布局里队伍行隐去标题行且左端不留精灵球，六张卡直接与场地、招式左对齐（桌面客户端和手机竖屏保留精灵球与标题行）。
- **PC 上画面填满左上（2026-12-13）**：招式保持两行两张，队伍的标题行在网页的桌面上不显示（桌面客户端保留，记入 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节），工具栏和卡片收紧，场地的列最多吃到窗口的 76%——2560×1440 上场地 1556×960 → 1657×1022，1920×1080 上 973×600 → 1073×662。顺带修了一个旧账：可用宽度一直按场地的框子的内边距和列距算（少了 34 像素），1024×768 上把战报压过它的 300 下限；现在按窗口的算。
- **非全屏的 PC 上画面也填满（2026-12-13 晚）**：浏览器窗口不满屏时场地的缩放是高度说了算，画面比视口的 57% 窄，"场地那一列至少 57%"的下限把列撑得比画面宽，招式卡虚宽、画面两侧又见黑边（1920×940 上两侧各 82 像素）。视口高过 820 的桌面上下限改为 460 像素，列跟画面走：1920×940 上内侧留白归零，招式卡 500 → 418 宽；战报的上限 560 → 680，1920×1080 上距窗沿只差 5 像素、非全屏上画面仍是主角（用户在同屏对过的三种战报宽度里选的这一档）。矮屏（高不到 820，四个招式排一行）仍留 57%——那里四个卡需要它，1024×768 逐像素不变。

文档：[`CLAUDE.md`](../CLAUDE.md)（网页客户端一条）、[`WEB_CLIENT.md`](WEB_CLIENT.md)（三种布局的数字、竖屏全屏、点阵）、[`plans/BATTLE_UI_DESIGN.md`](plans/BATTLE_UI_DESIGN.md)（G 一节）。两端的有意不同没有变化（场地的缩放是网页的，桌面窗口固定 1130×744）。

### #115 — Stage 5, batch 5d (2/2): register query-side ability rules (5d-7)

**架构重构阶段 5（数据驱动的规则层）第四批 5d（特性）的第二个也是最后一个 PR：5d 收尾。** 查询侧读特性的 75 处登记（27 个查询钩子点）搬进纯查询模块 `engine/rules/ability_query.py`，并收尾 `main/utils.py:406` 的 `Unaware`；`engine/queries.py`、`engine/legality.py`、`engine/queries.py`、`main/pokemon.py` 全程经 `hooks.ask` 分发，不再散落按特性名比较。对局的过程和结果不变（L3，差异白名单为空）。

- **改了什么：**
  - `engine/rules/ability_query.py`（纯查询模块，不进 `TheLayerIsInnocuous.SETTLE`，严禁 `emit` / 抽随机数 / 写状态）：登记 75 处查询侧特性处理函数，覆盖 `block_held_item`（Klutz）、`block_berry_use`（Unnerve）、`keep_item`（Sticky Hold）、`paralysis_speed`（Quick Feet）、`grounded`（Levitate）、`poison_immunity`（Immunity）、`always_hits`（No Guard）、`ignore_burn_damage_penalty`（Guts）、`can_choose`（Truant）、`trap_opponent`（Arena Trap / Magnet Pull，保留第 110 条现行判定）、`stats`（Defeatist / Huge Power / Pure Power / Guts / Marvel Scale / Quick Feet / Tangled Feet）、`weight`（Heavy Metal / Light Metal）、`critical_stage`（Super Luck）、`critical_hit`（Merciless / Sniper）、`stab`（Adaptability）、`offensive_damage_early`（10 个，含 Sheer Force / Flare Boost / Toxic Boost / Flash Fire / Mega Launcher / Analytic / Blaze / Overgrow / Torrent / Swarm）、`damage_aura`（Dark Aura / Fairy Aura）、`offensive_damage_late`（10 个，含 Sand Force 保留第 54 条与 Reckless 保留现行 `recoil` 标志读法）、`defensive_damage`（10 个）、`absorb_move`（8 个）、`block_by_move_flag`（Bulletproof / Soundproof）、`bypass_type_immunity`（Scrappy）、`block_by_effectiveness`（Wonder Guard）、`accuracy` / `accuracy_target` / `accuracy_late`（Victory Star / Compound Eyes / Wonder Skin / Hustle）、`priority`（Prankster / Triage / Gale Wings）。
  - `engine/queries.py`、`engine/legality.py`、`engine/queries.py`、`main/pokemon.py`、`main/utils.py`：全部改为经 `hooks.ask`（热路径用位置参数，避免每次构造关键字字典；`stat_values` 与 `ask_field` 共用同一个 `values` 列表）询问登记表；移除 `TURNED_AWAY_BY`、`WHAT_IT_DOES` 与未使用的 `Weather` 导入；保留 `MOLD_BREAKER_SEES_THROUGH` 集合字面量；`main/utils.py:406` 改问已登记的 `ignore_stat_stages`；`engine/queries.py` 伤害计算中的 `Infiltrator` 复用已登记的 `bypass_substitute`。
  - 声明表与守卫：`engine/rules/statuses.py`（`brn` 增 `flare_boost`，`psn`/`tox` 改指 `merciless`）、`engine/rules/volatiles.py`（`confusion` 改指 `tangled_feet`）、`engine/rules/field.py`（更新 `Sandstorm` 注释）；`tests/test_engine_queries.py` 仅放行 `('hooks', 'ask')`，无任何注册表旁路或回调函数名特判；`tests/test_engine_legal.py`、`tests/test_rules_registry.py`、`tests/test_views.py`（把 `ability_query.py` 纳入 `Seen`/`Field` 属性槽位检查）同步更新。
- **清单与覆盖报告。** 清单从 #113 的 756 处（规则代码 519）降至 **682 处（规则代码 445、策略 AI 152、界面 85）**；规则代码里按特性名比较的地方从 **90 处降至 22 处**，且全部有主：`engine/queries.py` 2 处（`MOLD_BREAKER_SEES_THROUGH` 表定义与 `ability_in_force` 查表）、`engine/rules/field_query.py` 7 处（天气查询处理函数）、`engine/rules/field_settle.py` 2 处（钉子 `Magic Guard`）、`engine/project.py` 1 处（`Illusion` 投影）、`main/utils.py` 1 处（历史调试输出 `user.ability == 'trace'`）、`engine/mon.py` 5 处与 `main/utils.py` 4 处动态分发（字面量名单为空）。覆盖报告 705 处（含 282 个登记处理函数：特性 211 / 183 个特性 / 78 个钩子点、场地 42、回合内状态 26、异常 3），562/562 局规则语料在包装下逐局相同。
- **特征测试与变异检查。** 新增 `tests/test_rules_query_abilities.py` 与旧代码 `b837006` 录制的 `tests/query_abilities.json.gz`（135 个场面，覆盖全部 75 处新登记及复用的 `Infiltrator`、`Unaware`）。变异检查逐一撤掉 75 个新查询处理函数和 2 个复用查询处理函数并恢复字典次序，**77/77 全部被察觉（0 漏网）**（其中由变异检查定位并补齐了 `Reckless` 的 `flags['recoil']` 场景）。
- **性能实测（两份干净导出交替成对 CPU 时间，单线程数学库，32 轮 × 4 遍 = 每棵树 128 遍）：**
  - 相对 PR #113（`b837006` 对 `2fa88e0`）：中位数 0.6095 → 0.6370 秒，**+4.5%**（整轮自举 95% 区间 +3.3% 到 +5.8%；均值 +4.8%）。
  - 相对 5a 基线（`52cf2af` 对 `2fa88e0`）：累计中位数 0.6430 → 0.6350 秒，**−1.2%**（95% 区间 −2.5% 到 +0.2%；均值 −0.9%）——5b、5c 与整个 5d 全部落地后，仍快于阶段 5 动手前，稳稳低于方案 1.2 节的 10% 预算。
- **声明的差异**：无（白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、5d 一节、第 10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `2fa88e0` 上，#113 合入后变基到 `master` `c1096d8` 得 `ab9ec4a`，文件树 `a6f59577` 逐字节相同；本提交只动文档）**：
  - 全套（三子模块检出着，页面服务器 `:30036` 开着）：`Ran 1919 tests in 824.136s`，`OK`——通过 1919、失败 0、错误 0、跳过 0（#113 为 1918，多的 1 条是本 PR 的 `tests/test_rules_query_abilities.py`）。
  - 语料：31 份历史记录（阶段 4 的 30 份和 562 局规则语料）全部 0 differ（700 秒；协议第 1 版线上 8 相同 + 1 仅 4g 声明差异；“退出码 0 而不是 0 differ 的记录：0”）。
  - 界面的 dump 没有重录：未改任何公告（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），7 份界面与线上记录全部 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码均为 0（40 秒；1a 500 局非法替换 0、重放 20/20 相同；1b 1 局超时系第 119 条；2a/2b/3 的 AI 内部错误 0）。
  - 预算：1 次失败定向运行（`tests/test_views.py` 需把 `ability_query.py` 纳入 `Seen`/`Field` 槽位检查），1 个修复循环；此后定向 270/270、变异 77/77 与全量 L3 门禁一次通过。

### #113 — Stage 5 perf: fast-path hook field dispatch, stat_values stages and flat copies

**架构重构阶段 5 性能收口 PR（不破坏任何规则层边界，把阶段 5 累计引擎 CPU 成本从 +19.7% 压到比 5a 基线快 3.2%，重新满足 10% 预算并为 5d-7 及 5e–5h 留出余量）。** 对局的过程和结果不变（L3，差异白名单为空）。

- **改了什么（6 个文件，零接口变化、零规则清单污染、零覆盖工具特判）：**
  - `engine/hooks.py`：`ask_field` 针对单类查询（`len(kinds) == 1`）走快速路径（天气/地形为 `None` 时直接返回 `[]`，不查字典）；`ask_field`、`ask_side`、`ask_slot` 仅在有非空返回值时才分配结果列表。`engine/queries.py` 不读 `env.weather`、`env.pseudo_weather` 或 `hooks.FIELD_AT`。
  - `engine/queries.py`：`stat_values` 跳过零能力等级的 `calc_stat_lv(0)` 恒等乘法（每 60 局省去约 33 万次调用），`if ability:` / `if item:` 守卫跳过空值下的连续字符串比较，`('Huge Power', 'Pure Power')` 改用元组字面量；`MOLD_BREAKER_SEES_THROUGH` 改为集合字面量（保持 `tools/rule_names.py` 清单完全一致且 O(1) 查找）。
  - `main/utils.py`、`main/pokemon.py`、`engine/mon.py`、`main/player.py`：把热点里对扁平原始列表/字典的 `copy.deepcopy` 替换为浅拷贝——`resolve_move` 的 `move.copy()`（全仓库仅修改顶层 `type`/`basePower`）、`Psych Up` 的 `target.stat_lv.copy()`、`Pokemon.__init__` 的 `self.pp.copy()` / `list(self.base_attr)` / `self.base_stats.copy()`、`engine/mon.py` 形态变化/换人/重置的 `list(...)` / `.copy()`、`RandomPlayer.gen_switch` 的 `list(self.alive)`；清理三处不再使用的 `copy` 导入。
- **清单与覆盖。** `tools/rule_names.py` 与 PR #112 逐行一致（756 处，规则代码 519 处）；`tools/rule_coverage.py` 562/562 局规则语料在包装下逐局相同。
- **性能实测（两份干净导出交替成对 CPU 时间，单线程数学库，32 轮 × 4 遍 = 每棵树 128 遍）：**
  - 相对 PR #112（`f08c96e` 对 `abd03a4`）：中位数 0.7250 → 0.6084 秒，**−16.1%**（整轮自举 95% 区间 −17.8% 到 −14.5%；均值 −16.1%）。
  - 相对 5a 基线（`52cf2af` 对 `abd03a4`）：累计中位数 0.6280 → 0.6079 秒，**−3.2%**（95% 区间 −4.7% 到 −1.8%；均值 −3.1%）——不仅回到方案 1.2 节的 10% 预算内，而且快于阶段 5 动手前。
- **声明的差异**：无（白名单为空）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `3011f17` 上，#112 合入后变基到 `master` `e8f836d` 得 `d243199`，文件树 `dbbbdee2` 逐字节相同；本提交只动文档）**：
  - 全套（三子模块检出着，页面服务器开着）：`Ran 1918 tests in 794.236s`，`OK`——通过 1918、失败 0、错误 0、跳过 0。
  - 语料：31 份历史记录（阶段 4 的 30 份和 562 局规则语料）全部 0 differ（694 秒；协议第 1 版线上 8 相同 + 1 仅 4g 声明差异；“退出码 0 而不是 0 differ 的记录：0”）。
  - 界面的 dump 没有重录：未改任何公告（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），7 份界面与线上记录全部 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码均为 0（36 秒；AI 内部错误 0）。
  - 预算：0 次失败运行（定向 482/482、全量门禁一次通过）。

### #112 — Stage 5, batch 5d (1/2): register settle-side ability rules (5d-1 through 5d-6)

**架构重构阶段 5（数据驱动的规则层）第四批 5d（特性）的第一个 PR：按用户确认合并 5d-1 至 5d-6 全部结算侧特性为一个 PR，变基到 `master` `1429598`（#110、#106、#111 合入之后）之上。** 结算侧读特性的 136 处登记（122 个不同特性、51 个钩子点）搬进五个模块，由 `engine/hooks.py` 登记分发，`engine/mon.py`、`main/utils.py` 和 `engine/rules/field_settle.py` 不再按特性名分支。对局的过程和结果不变。

- **五个特性处理模块（均纳入 `tests/test_engine_report.py` 与 `TheLayerIsInnocuous.SETTLE` 守卫）：**
  - `engine/rules/abilities.py`（5d-1 回合末与下场 + 5d-2 受伤、倒下与强制换人，30 处登记 / 29 个特性）：Poison Heal、Shed Skin、Solar Power、Dry Skin、Rain Dish、Hydration、Ice Body、Overcoat、Speed Boost、Moody、Harvest、Cloud Nine、Air Lock、Natural Cure、Regenerator、Magic Guard、Heatproof、Infiltrator、Gluttony、Disguise、Battle Bond、Moxie、Beast Boost、Soul-Heart、Illusion、Color Change、Weak Armor、Emergency Exit、Suction Cups；`engine/mon.py` 在晴朗无天气时跳过天气钩子分发，保持原有先后次序和 `to_give_way` 记号。
  - `engine/rules/ability_status.py`（5d-3 异常、能力变化、回复、道具失去与特性替换，46 处登记 / 45 个特性）：Flower Veil、Leaf Guard、Insomnia、Vital Spirit、Sweet Veil、Water Bubble、Water Veil、Immunity、Magma Armor、Limber、Synchronize、Oblivious（保留第 59 条现行行为）、Own Tempo、Liquid Ooze、Contrary、Simple、White Smoke、Full Metal Body、Clear Body、Mirror Armor、Keen Eye、Hyper Cutter、Big Pecks、Competitive、Defiant、Unburden、Air Lock/Cloud Nine 替换处理，以及 17 个受 Simple Beam / Worry Seed / Skill Swap / Gastro Acid / Entrainment 保护的特性替换策略。
  - `engine/rules/ability_entry.py`（5d-4 上场特性，22 处登记 / 22 个特性）：按旧源码激活次序登记 Imposter、Trace、Anticipation、Frisk、Mold Breaker、Pressure、Unnerve、四种天气、四种场地、Download（保留第 20 条读缓存属性）、Intimidate（含 Adrenaline Orb）、Cloud Nine、Air Lock、Fairy Aura、Dark Aura，以及入场钉子前的 Illusion。
  - `engine/rules/ability_move.py`（5d-5 行动前特性，17 处登记 / 17 个特性）：Mold Breaker、Teravolt、Turboblaze、Unaware、Inner Focus、Steadfast、Pressure、Aerilate、Galvanize、Refrigerate、Pixilate、Normalize（保留原有字符串乘浮点异常）、Liquid Voice、Damp、Stance Change、Protean、Magic Bounce。
  - `engine/rules/ability_hit.py`（5d-6 命中、接触、附加效果与要害结算，21 处登记 / 21 个特性）：Skill Link、Mummy、Iron Barbs、Rough Skin、Aftermath、Gooey、Cute Charm、Poison Point、Flame Body、Static、Effect Spore、Poison Touch（保留原有目标判定与使用者公告）、Magician、Pickpocket、Sheer Force、Shield Dust、Serene Grace、Stench、Rock Head、Battle Armor、Shell Armor。
- **跟着改的。** `engine/rules/field_settle.py` 移出由特性拥有的 3 个天气处理函数（Leaf Guard、晴天/雨天特性段，场地处理函数 45 → 42）；`engine/rules/field.py`、`engine/rules/statuses.py`、`engine/rules/volatiles.py` 的 `read_by` 指向新的特性处理函数；`tests/test_rules_field.py` 允许非场地处理函数模块（`engine/rules/abilities.py`、`engine/rules/ability_status.py`）按字面量核对天气键；`tests/test_engine_report.py` 纳入五个新模块并逐文件守卫 `emit` 门；`tests/test_engine_turn.py` 改在 `engine/rules/abilities.py` 的 `emergency_exit` 核对 `to_give_way` 记号；`tests/test_rules_registry.py` 更新登记清单与导入守卫。
- **清单与覆盖报告。** 清单从 #110 的 861 处（规则代码 624）降到 **756 处（规则代码 519、策略 AI 152、界面 85）**；规则代码里按特性名比较的地方从 196 处降到 **89 处**（主要剩 5d-7 查询侧的 `engine/queries.py` 63 处）。覆盖报告 702 处（含 207 个登记处理函数：场地 42、异常 3、回合内状态 26、特性 136），562 局规则语料在包装下重放全部与记录相同，136 个特性处理函数中 89 个在语料跑过，全部 136 个均由特征测试与变异检查覆盖。
- **特征测试与变异检查。** 新增 6 组在旧代码上录制的特征测试模块（`tests/test_rules_end_turn_abilities.py` 42 场面、`tests/test_rules_damage_abilities.py` 35 场面、`tests/test_rules_status_abilities.py` 50 场面 + 3,210 组特性替换组合、`tests/test_rules_entry_abilities.py` 41 场面、`tests/test_rules_before_move_abilities.py` 31 场面、`tests/test_rules_hit_abilities.py` 35 场面，共 234 场面 + 3,210 替换组合）。变异检查逐一撤掉 `ABILITY_HOOKS` 里全部 136 个登记处理函数（恢复原字典次序），**136/136 全部被对应特征测试察觉（0 漏网）**。
- **声明的差异**：无（结构批次，白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、5d 一节、第 9、10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；全套测试跑在 `fc012b3` 上，31 份历史记录与 5 项冒烟跑在程序树逐字节相同的 `4c98043` 上；随后无冲突变基到合入 #106/#111 PokeShark 后的 `master` `1429598`，所有引擎/规则/特性测试文件与门禁树逐字节相同，本提交只动文档）**：
  - 全套（三个子模块检出着，页面服务器开着）：`Ran 1914 tests in 803.277s`，`OK`——通过 1914、失败 0、错误 0、跳过 0（#110 为 1907，多的 7 条是本 PR 的 6 个特性特征测试模块）。
  - 语料：31 份记录（阶段 4 的 30 份和 562 局规则语料）全部 0 differ（729 秒；协议第 1 版线上为 8 相同 + 1 仅 4g 声明差异；“退出码 0 而不是 0 differ 的记录：0”）。
  - 界面的 dump 没有重录：没有改任何公告的名字、主体或次序（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），7 份界面与线上记录全部 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码均为 0（48 秒；1a 500 局非法替换 0、重放 20/20 相同；1b 1 局超时系第 119 条；2a/2b/3 的 AI 内部错误 0）。
  - 性能（两份干净导出交替成对 CPU 时间实测，单线程数学库，每轮 4 遍）：相对 #110（`093df35`，32 轮 / 128 遍）中位数 0.7276 → 0.7470 秒，**+2.7%**（整轮自举 95% 区间 +1.4% 到 +3.7%；均值 +2.6%）；相对 5a（`52cf2af`，24 轮 / 96 遍）累计中位数 0.6171 → 0.7387 秒，**+19.7%**（95% 区间 +16.1% 到 +20.9%；均值 +17.8%），超出 10% 阶段预算——按用户裁定，紧接着的下一个 PR 专门做干净的查询与拷贝热路径优化，把累计成本压回 10% 预算以内后再推进 5d-7 查询侧特性。
  - 预算：1 次失败运行（门禁初跑 `4c98043` 全套 1913/1914 通过、仅 `tests/test_rules_field.py` 1 条 `read_by` 守卫失败），1 个修复循环（更新守卫后定向 229/229、变异 136/136、全套 1914/1914 一次通过）。

### #111 — PokeShark in the lobby: no head over a game's page while a game is on; the submodule at the sixth list (PokeShark #5)

**把游戏的第六份清单接进大厅（用户 2026-12-12 的六条：第 1 条是规则，在 PokeShark #4；第 2 到第 6 条是界面，在 PokeShark #5）。** 大厅自己只改一件事：一局里游戏那一页没有页头，多出来的 56 高归游戏（第 4 条：“PokeShark标题可以像PBE对战一样，进入游戏就不显示了，给游戏画面足够空间”）。其余四条在游戏自己的页面里（只涉及自己牌的应答在手牌里答、应答盘各栏平齐、答案是角色时点角色卡、空装备栏的灰字），桌面和网页都变了，本仓库的代码不改。

- **子模块** `games/pokeshark`：`fbf3ace` → `d8c569c`（PokeShark #5 分支的头，摞在 #4、#3 上面）。合并的次序：先合 PokeShark #3、#4、#5，再把这里的指针改到那边合并出来的提交，后合这里；本 PR 的分支摞在 #106 的分支上，#106 先合。
- **一局里没有页头**（桌面 `ui/games.py`、`ui/lobby.py`；网页 `web/lobby.js`、`web/lobby.css`）：`Game` 多一项 `playing(opened)`，页面建好以后交出它的一个 Qt 信号（`None` 是游戏的这个版本不说）。大厅建那一页时接上它（`LobbyWindow._hear_playing`）；牌桌在那一页上的时候页头藏起来，同“我的对战”那一页；说过的话记着（`_game_on`），人去了别的页再回来照旧没有页头，大厅自己的页各有各的页头。网页上大厅挂载游戏时把 `playing` 交给它（`open_game`），根元素上标 `data-playing`，`lobby.css` 由此不画页头。游戏的地方：1440×900 里 1136×716 → 1136×772，1366×768 里 1062×584 → 1062×640（`tests/test_game_pokeshark.py` 量桌面；无头 Chromium 里量大厅的网页，也是这两个数）；手机上 390×844、360×640 里页头那一行（35 高）同样归它。
- **跟着改的测试**（多 3 个）：`tests/test_ui_lobby.py` 的 `GamePageTests` 多 2 个（一个会说话的假游戏：说牌桌在它的页上，页头没有了、说牌桌走了又有了，人不在那一页时说过的话留着；不说话的游戏大厅照旧）；`tests/test_game_pokeshark.py` 多 1 个（开了一局：那一页没有页头，游戏拿了整块高度——1440×900 里 1136×772，1366×768 里 1062×640，不出滚动条；人去大厅再回来照旧；游戏的“离开”以后页头回来）；`tests/test_web_client_js.py` 不多用例，钉着页面文件的那一条多了五句（挂载时交给游戏的 `playing`、`game_on`、两处 `data-playing`、样式表的那一条）。
- **怎样确认**（阶段门禁，2026-12-12，跑在 #106 的分支加这一版的树上；子模块在 PokeShark #5 的头上）：读大厅和游戏的四个模块 `tests.test_game_pokeshark tests.test_ui_lobby tests.test_web_client_js tests.test_web_server`，Ran 244 tests in 149.417s，OK；本仓库的整套，Ran 1856 tests in 1008.214s，OK (skipped=10)。真页面在无头的浏览器里看的是大厅的网页（1440×900、1366×768、1024×640、390×844、360×640、844×390），各从大厅点开那一行、开一局，再把这一轮的六个模型交给页面：一局里没有页头；没有横向滚动条，没有哪两块盒子互相压着，手机上手要点的都不小于 40×40。桌面的大厅离屏画了 1440×900 和 1366×768（开局页、一局里、一局进行着时人回到大厅）。图在那一轮的证据目录里，不在仓库里。
- **顺带改正的一处**：[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节说游戏那一页同桌面“有意不一样的三处”，#106 加上第四处的时候没有改这个数，这里是“四处”。
- **没有做的**：没有在 Windows 上、真的屏幕和手机上看过。1024×640 的大厅网页上，一局开始以后游戏的页还停在点“开始对局”时滚到的位置（游戏待修清单第 37 条，等用户定在哪一边改）。
- **文档**：[`CLAUDE.md`](../CLAUDE.md)（大厅那一段）、[`LOBBY.md`](LOBBY.md)（第 1 节的主区域、第 9 节）、[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节、[`plans/POKESHARK.md`](plans/POKESHARK.md) 第 7 节第 24 条。

### #110 — Stage 5, batch 5c (2/2): register status and volatile-status rules

**架构重构阶段 5c 收尾。** 异常和回合内状态接入钩子登记表。附加前处理替身、喧闹和状态自身的限制，行动前处理畏缩、睡眠、冰冻、麻痹、混乱和 Taunt。纯查询处理 Encore、Disable、Taunt、束缚和充能后的行动或换人限制。守住类的持续判定、接触副作用和束缚的回合末结算也由处理函数承担。

- 在旧实现上录制 76 组先手、后手、行动受阻和换下的脚本场景，逐步对照事件、状态和 RNG。额外验证已生效的 Spiky Shield 被接触时的结果；招式本身原有的问题仍记在待修清单。
- 1,907 项全套测试和五项冒烟检查通过。规则语料 562 局逐局相同，31 份历史记录无新增差异。每个登记项被禁用后，至少有一项特征用例能察觉变化。
- 成对基准测了每棵树 32 次，60 局的 CPU 时间中位数从 0.8065 秒到 0.7926 秒，95% 区间为 −4.2% 到 +3.6%，样本分不出确定的变化。

### #109 — 对战窗口改版：一排工具栏压着一块棋盘，招式卡和队伍卡，等读者的战报；网页按屏幕排成三种布局（含用户试玩后的四点意见）

**界面改版：照用户 2026-12-12 给的设计重排了对战窗口（[`plans/BATTLE_UI_DESIGN.md`](plans/BATTLE_UI_DESIGN.md)），桌面（PyQt）和网页在同一个 PR 里；用户当天在真机上试玩之后给的四点意见也在里面（那一份文档的 F 一节）。** 设计的对象是网页的三种屏幕（PC、手机竖屏、手机横屏），那时的横屏是功能缺陷：不滚动看不到己方全部队员。原则是战场完整、操作常驻、关键战报可见、次要功能按需展开。两边共有的东西（窗口显示什么、怎么操作、文案）一起改；只属于网页的排法记在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节，大厅对战页的变化记在 [`LOBBY.md`](LOBBY.md) 第 3、4 节。

- **窗口（两边）。** 顶部一排工具栏：这一局是什么和第几回合、现在该做什么、Animate、Sound、Speed 三个图标和"更多"图标。窗口左边的菜单面板（2026-12-07 起）没有了：Forfeit 在"更多"后面的一张菜单里（联机时还有 Connect），点别处或 Esc 收起；对局一结束 Rematch 和 Replay 直接站在工具栏里，Forfeit 不再出现；回放窗口和自己那一局正在回放的窗口，工具栏里是 Replay/Stop（以前回放窗口没有这两样，要停下只能关掉它）。桌面的窗口从 1130×720 变成 1130×744，大厅的对战页上只有窗口；侧栏在那一页开出来时自己折成图标栏、离开时展开，玩家自己折或展过就以玩家的为准（大厅自己的这一下不写设置）。
- **卡片（两边）。** 招式是四张卡：左边一条属性色的竖条，名字下面一行是属性 · 类别 · PP（视图模型 `moves[i]` 多给 `info`；威力和命中还在悬停提示里）。卡的底色带一成属性的颜色，属性的名字用属性的颜色向白提亮了写（`ui/format.py` 的 `TYPE_TINT`、`type_ink`，网页的同一条算式在 `web/format.js`；点不了的卡底色减半，刚点下去的那张多些）——用户试玩时说四张卡一个底色分不出来。队伍是六张卡：图标、名字和 HP、底边的血条、右上角的异常状态标签；出场的那只蓝描边，濒死的变灰，场上那只换不出去时有一把锁、悬停说原因（视图模型 `switch[i]` 多给 `on_field`、`status`、`lock`）。Mega 和 Z-Move 从招式左边竖着的两个大按钮（52×114，石头 48×48）变成"选择招式"标题右边的两个小开关（高 26，里面 18×18 的石头图或记号），只在场上这只宝可梦用得上时出现（视图模型 `masks.mega`、`masks.z`）。队伍卡宽了（桌面客户端 176，原来是 157；网页的桌面布局里和窗口一样宽），放得下的名字不再截。
- **血条和场上状态（两边）。** 血条的颜色换成设计里较柔和的三种（`ui/format.py` 的 `hp_rgb`，网页的 `hpZoneRgb` 是同一张表）：过半 `101,196,140`，五分之一到一半 `223,185,87`，再低 `219,113,120`，归零 `145,153,161`（原来是 `0,255,50`、`255,255,0`、`255,0,0`、`145,153,161`），变色的界线从四分之一改到五分之一；百分比站在血条旁边，血条最多 96 像素宽、12 高（原来铺满 150 宽的轨、16 高）。能力变化从 `+2 Atk` 写成 `Atk ↑2`（悬停提示照旧，升红降蓝的颜色照旧）。场上状态从战报下面常驻的三行变成场地下面的一行小牌，没有状态就不占地方。
- **战报（两边）。** 以前每来一行战报都滚到底，翻回去看的时候会被拽走；现在读者停在上面它就不动，底边浮出一枚"几条新战报 · 跳至最新"，点它或者自己滚到底就恢复跟着走。手机上不显示这一枚。
- **网页的三种布局。** 原来是把 1130×720 的窗口连同菜单面板等比缩小（小于 960×560 换手机布局，横屏要滚 102 像素才看得到全部队员）。现在窗口填满它在大厅里的那一页，由 `web/app.js` 的 `fit()` 选一种（写在 `<html data-layout>` 上）。桌面的：场地是一张整体缩放的 600×370 画布（最大 1.6 倍），缩放量定了以后场地的框子和场地一样大、那一列和场地一样宽，多出来的宽度给战报（至多 560），再多整扇窗口在页面上居中——用户在宽屏上看到场地两侧两大块黑底，这一条是照他的意见改的；左边场地和招式，右边战报，最底下是和窗口一样宽的一行队伍。手机竖屏：一栏，最近几行战报在招式上面、占满队伍底下剩下的高度（用户看到队伍底下空着一截黑），整个战报是从底下升起来的抽纸。手机横屏：一屏分四块，不滚动（用户要的：战报右上，招式右下，换人左下），连大厅的导航也不留，回大厅靠工具栏的返回键。手机上整个战报的出口：用户试玩时进去了出不来（原来只有一个 14 像素大的灰色 × 和点暗处）；现在头上一枚写着"关闭"的按钮（`LABELS` 的 `close`，44 高），按住它拖过 72 像素也收起，点暗处和 Esc 照旧。`/api/config` 多给 `labels`（窗口的栏目名，`ui/format.py` 的 `LABELS`，页面不另抄一份）。
- **夹具重录的原因。** `tests/wording_cases.json.gz` 和 4h 的那一份逐叶子比，52 个叶子不同，都是能力变化的牌的文字和 HTML，另有制作的日期；视图模型的夹具（`tests/presenter_*.json.gz`）多出来的是上面说的字段。`tests/test_replay.py` 拿旧回放对基线的时候把声明的这几项折算回去再比。
- **声明的差异，和怎样确认没别的。** 比对之前写下的清单在仓库外这一轮的材料里（`~/workspace/pbe_battleui2/logs/DECLARED.txt`，各有守着它的用例）。`tools/ui_dump.py` 把阶段 4a 的两份语料交给离屏的桌面窗口和无头 Chromium 里的页面：不开动画，桌面对网页（登记的字段不比）4,633 条记录 0 条不同，各对基线 4,633 条、声明之外 0 条；开动画，桌面对网页（`--no-beats`）1,204 条 0 条不同（带着节拍的记录比是 2,574 条里 9 条，都是待修第 152 条），各对基线 2,574 条、声明之外 0 条。第一次比对找出两处没声明、两个窗口之间也不一样的（网页桌面布局里队伍卡太窄、名字截得早；窗口清空时队伍卡的颜色），修了以后重录，就是上面的数。
- **测试。** 新增和改过的用例：`tests/test_ui_client.py`（`CardTests`、`LogReaderTests`、`BattleControlsTests` 的工具栏、菜单、开关、战末的那几个按钮）、`tests/test_ui_lobby.py`（对战页、侧栏自己折叠）、`tests/test_ui_fx.py`、`tests/test_ui_presenter.py`、`tests/test_ui_status.py`、`tests/test_ui_switch_slots.py`、`tests/test_replay.py`、`tests/test_web_client_js.py`（工具栏和菜单的元素、三种布局的规则、卡片的规则、`LogReaderTests`）。全套 `Ran 1873 tests in 1126.566s`，`OK`——失败 0、错误 0、跳过 0（三个子模块都检出着，页面的服务器开着）；冒烟 1a、1b、2a、2b 的退出码都是 0。阶段 E 的测试—修复循环越了 [`agent_docs/DELIVERY.md`](agent_docs/DELIVERY.md) 第 7 节的三轮预算，继续是用户当天的原话；用户试玩之后那一段（F）用满了三轮才通过门禁。经过在方案文档里。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)（网页客户端一条、容易踩的坑）、[`LOBBY.md`](LOBBY.md)（第 3、4 节）、[`WEB_CLIENT.md`](WEB_CLIENT.md)（第 1、4、6、7 节）、[`MILESTONES.md`](MILESTONES.md)、[`plans/BATTLE_UI_DESIGN.md`](plans/BATTLE_UI_DESIGN.md)（新）。
- **没有验证的。** 用户在真机上试玩过改版的头一版（PC 上的网页，手机的两个方向），照他的意见改的那一版真机上还没有看，手机上的排法只在无头 Chromium 的触屏模拟里量过；Windows 上的桌面客户端没有看（桌面的窗口只在 Linux 上离屏看过）。这一支立在 #103 之上（含它的三个提交，已变基到 `master` `d75221d`）：合并次序是先 #103，再这一支。
- **顺带记下的。** `tests/test_web_server.py` 的用例在很忙的机器上偶发失败，不在这一轮的范围里：新见到的记在 [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 第 200 条，第 194 条的那一条这一轮又见到一回。

### #108 — Stage 5, batch 5c (1/2): the statuses and the volatile statuses are declared in tables

**架构重构阶段 5（数据驱动的规则层）的第三批（5c，异常和回合内状态）的第一个 PR，最初立在 #107 的分支（`46912f3`）之上；#107 合入后变基到 `master`。** 六种异常和一只宝可梦带着的 59 个回合内状态各有一张声明表：`engine/rules/statuses.py`、`engine/rules/volatiles.py`。今天散写在代码里的名单和数字，六个地方改读表：`Pokemon.__init__`（键）、`add_status`（挡住异常的属性、睡眠的计数抽多少）、`add_vstate`（替身挡住哪些、守住类、Mental Herb 拿掉哪些、各存几回合）、`end_turn`（数哪些、到 0 报什么）、`finish_turn`（Roost）、`reset`（毒的计数）。对局的过程和结果不变。

- **表里有什么。** `engine/rules/statuses.py` 6 行：存成的键、日志怎么说它、计数从几起（睡眠抽 1 到 3，其余是 1）、计数在哪走、换下时回不回到 1（只有毒）、`add_status` 挡住哪些属性（火不被灼伤，毒和钢不被中毒；电会被麻痹、冰会被冰冻，第 62 条原样）、哪些函数读它。`engine/rules/volatiles.py` 59 行，按 `Pokemon.vstatus` 的次序：哪些招式的行按名字给它（8 个是引擎自己设的，没有招式的行点名）；今天归哪一类——17 个回合末递减（就是 `engine.ids.vstatus_turn`）、2 个自己计数（Uproar、替身）、40 个到换下为止，和方案 3.6 节数的一样；`add_vstate` 为它存什么（1、10000、抽的范围、Disable 5、Encore 3、替身的血量。Magnet Rise 和 Telekinesis 的招式行写着 5 回合和 3 回合，引擎存下这个数却从不数）；到 0 报什么；替身挡不挡；Mental Herb 拿不拿掉；是不是守住类；哪些函数读它。**32 个键只公告、没有规则读**（`announced_only()`）。规则层不抽随机数：要抽的范围由行声明（`drawn_from()`），抽在结算的代码里，次序不变。
- **有意留下的。** 没有登记任何处理函数：异常和回合内状态自己的规则（Taunt、Encore、Disable、守住类、畏缩、混乱、束缚、睡眠、冰冻、麻痹）是 5c 的第二个 PR。写在 `add_status`、`add_vstate` 里的特性和道具（Insomnia、Water Bubble、Immunity、Magma Armor、Limber、Own Tempo、Oblivious、Synchronize、Lum Berry、Mental Herb）原样，等 5d-3 和 5e。`engine/legality.py` 的 `move_limits`、`can_act`、`switch_limit` 不动：方案把 `move_limits` 列在读表的地方里，但它们不持有名单，只有四处按键的读法、各带自己的规则（Encore 和 `lock_move`、Taunt 和招式的类别、`mustrecharge`、`partiallytrapped`），由第二个 PR 登记——和方案的措辞不一样，在这里说明。没有修任何规则。拼错的 `spikeshield` 原样留在 `NOT_KEYS` 里；**它只在 `add_vstate` 的守住名单里**（第 125 条说的也是这里）。方案 5c 一节说 `engine.ids.vstatus_turn` 里也有这个错字，不对：那里和招式表一样拼作 `spikyshield`，所以 Spiky Shield 的键会被数下去，丢掉的只是守住——不查连续使用，`protect_move` 也不设成它。
- **跟着改的。** `engine/hooks.py` 的 `volatile()` 拒绝不是一行的键（和 `field()` 一样），给第二个 PR 用。`tests/test_rules_registry.py` 登记两个新模块（都不导入任何东西）和读它们的 `engine/mon.py`、`main/pokemon.py`。**阶段 4d 的一条守卫改了**：`tests/test_engine_legal.py` 的 `test_the_rule_that_acts_holds_no_rule_of_its_own` 原先期望 `finish_turn` 点名且只点名 `'roost'`，现在它什么都不点名（Roost 是表里的一行）。清单 871 → 863 处（规则代码 642 → 634、策略 AI 152、界面 77）：少的 8 处是 `add_status` 的睡眠计数和火属性、`reset` 的毒、`add_vstate` 的四个名单（替身挡住的十个名字、到换下为止的三个、守住类、Mental Herb 的六个）和 `finish_turn` 的 Roost；没有新增，表是声明而不是比较。覆盖报告 664 → 656 处（清单的 619 → 611，加 45 个登记的场地处理函数），562 局在包装之下重放全部与记录相同；异常 26 处（22 处打到过、0 处只问过、4 处从没问），属性 83 处（59 处打到过、11 处只问过、12 处从没问、1 处没法看），回合内状态 59 处（29 处打到过、21 处只问过、9 处从没问）；预置队伍带着的名字那三张表没有变。
- **用例。** `tests/test_rules_volatiles.py`（8 条，286 个场面：`add_vstate` 152、`end_turn` 67、`finish_turn` 9、`reset` 5、`add_status` 53），答案由探针录自旧代码 `46912f3`，先在旧代码上通过（提交 1），再放表（提交 2）；今天的两件事各有一条测试照实说：Nightmare 让引擎崩溃（第 1 条）；`drowsy` 和 `spikeshield` 是名单里的名字却不是键，引擎在读到名单之前就对它们报错。`tests/test_rules_status_tables.py`（13 条）拿两张表对着数据、对着代码：键和次序、名字、三类时长、引擎原来持有的名单、存什么、读者、只公告的键。
- **变异检查。** 旧代码上 75 处（引擎原来持有的每一个名单、数字和读法）全部被点名的场面看见；新代码上 64 处（表的行和读表的地方）全部被看见；每次按哈希还回。第一遍在旧代码上找到我场面里的两个漏洞、在新代码上找到其中一个（另两处是我点名的场面不对）：`reset` 的答案没有记异常和它的计数；没有锁着招式的场面，看不出 Uproar 结束时放开锁。补了场面再查，全部看见。
- **声明的差异**：无（结构批次，白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、5c 一节、第 9、10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `bc6dcf5` 上；这一条所在的提交只动文档；#107 还开着，所以门禁跑在叠在 #107 分支上的树上）**：
  - 全套（工作树里，三个子模块检出着，页面服务器开着）：`Ran 1881 tests in 1224.258s`，`OK`——通过 1881、失败 0、错误 0、跳过 0（#107 的树上是 1860，多的 21 条是这一批的两个模块：特征测试 8 条、表测试 13 条）。
  - 语料：31 份记录（阶段 4 的 30 份和规则语料）都是 0 differ（1091 秒；规则语料 562 局、562 局相同；协议第 1 版的线上那一份是它的工具说的“除了 4g 声明的差异之外相同”）；“退出码 0 而不是 0 differ 的记录：0”。
  - 界面的 dump 没有重录：没有改任何公告的名字、主体和次序（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），286 个场面钉着这六处告诉日志的每一条事件，7 份界面与线上记录都是 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码都是 0（1a 随机座位 500 局，被环境替换的非法动作 0，重放 20 局、20 局相同；1b 的 20 局里 1 局打到回合上限，是第 119 条记的；2a、2b、3 的 AI 内部错误 0）。
  - 性能：`bench` 跑在 `bc6dcf5` 的一份干净导出上（`bench-bc6dcf5.json`：引擎 3728 回合每秒、录一份记录是打这一局的 32.0 倍；Smart 每步 0.12 秒（每秒 66 个样本、1246 次模拟）、Genius 每步 0.38 秒（20、808）；工作进程的内存峰值 123 MB；负载 738/703/617，量完时 580/652/608）。动手之前那一份是 5b 第三个 PR 的 `bench-483537d.json`（同一份代码；引擎 3535 回合每秒、31.3 倍；Smart 每步 0.12 秒（66、1248）、Genius 每步 0.40 秒（19、768）；内存峰值 114 MB；负载（量完时）805/513/292）。两遍的负载不同，`bench` 在这台机器上分不清一成以内的差别：只当量级，成对的测量才是比得出的那一个；两份干净导出成对对量（`tools/ab_engine_5c.py`：两棵树各起新进程、交替着打基准那 60 局，比 CPU 时间；64 轮、每棵树 320 遍）：中位数 1.1134 → 1.1174 秒，**+0.4%**（平均数 −0.3%；最小值 0.9114 → 0.9150 秒；墙钟时间的中位数 −0.3%）；按整轮自举的 95% 区间，中位数 −0.8% 到 +1.7%，平均数 −1.9% 到 +1.3%。
  - 预算：失败的运行 1 次（第 2 次，439 条里 3 条失败、1 条错误：三条是新写的表测试自己的笔误，一条是上面说的阶段 4d 的守卫），修复循环 1 个；之后旧代码上 8/8、新代码上 439/439 通过，门禁一次通过。

**架构重构阶段 5（数据驱动的规则层）的第二批（5b，场地状态）的第三个、也是收尾 PR，立在 `master` `d75221d`（#104、#105 合入之后）之上。** 结算侧读场地状态的 23 处成了登记的处理函数：`engine/mon.py` 的 `add_status`、`end_turn`、`switch`，`main/env.py` 的 `Env.step`（许愿），以及 `main/utils.py` 的 `switch_on`（四种种子）和 `resolve_move`（Crafty Shield、Psychic Terrain、Quick Guard）不再按名字比天气、地形、场地条件和位置条件，改问登记表（`engine.hooks`）。对局的过程和结果不变。

- **处理函数。** `engine/rules/field_settle.py`，23 个，六个结算侧钩子点：`before_status`（Misty Terrain 接地、Electric Terrain 催眠不看接地——第 177 条、太阳下的 Leaf Guard）、`end_of_turn`（Grassy Terrain 接地回 1/16、四种天气的回合末结算块、许愿的倒计时和回复）、`switch_in`（`healingwish`、`lunardance`、Z 效果 `heal` 按源码 `elif` 次序，`ask_slot(..., first=True)` 只触发第一个在着的；四种地形的四种种子）、`entry_hazards`（`toxicspikes`、`spikes`、`stickyweb`、`stealthrock` 按源码次序，接地判定在三者之前算一次）、`before_move`（`craftyshield`，第 191 条）、`before_priority`（新开结算侧钩子点：`psychicterrain` 与 `quickguard`，严格保持 `craftyshield` → `psychicterrain` → `quickguard` 的次序）。处理函数只导入 `engine.events.emit`、`engine.hooks.field`、`engine.ids.logType`，所需原语（`damage`、`heal`、`boost`、`add_status`、`cure_status`、`use_item`、`imm_ground`、`imm_poison`）由询问处传入，任意导入顺序无循环导入。
- **登记表的小增补。** `engine/hooks.py` 的 `ask_field`、`ask_side`、`ask_slot`（及 `tools/rule_coverage.py` 的包装函数）把前面的路由参数定为仅位置参数（`/`），让结算侧调用方可以经关键字传 `pkm=` 而不撞参；`ask_slot` 加仅关键字参数 `first=False`，为 `True` 时在第一个返回非 `None` 的处理函数后停下。
- **有意留下的。** 归属特性或招式自身的读取留给各自批次：Harvest 的太阳（`engine/mon.py:end_turn`，中间隔着 Moody 的抽取，5d）、Weather Ball 与 Solar Beam/Solar Blade（5g）、按天气回复的招式（5f）、Brick Break / Psychic Fangs 破墙（5g）、Sand Force（第 54 条，5d），以及只在 `__main__` 调用的旧测试方法 `Utils.step_turn_pkm`。本 PR 之后，地形和位置条件在规则代码里归零，场地状态清单从 44 处降到 9 处（5b 动手前 80 处）。
- **跟着改的。** `engine/rules/field.py` 的 `read_by` 改为点名 `engine/rules/field_settle.py` 的 23 个处理函数；`tests/test_engine_report.py` 的 `SPEAKING` 加入 `engine/rules/field_settle.py`（共 236 处 `emit` 门）；`tests/test_rules_registry.py` 更新 `TheStateOfTheBatch`（12 个钩子点、45 个场地处理函数、五个询问模块）、`TheFieldIsAsked`（查询/结算分文件、位置条件与钉子次序、`ask_slot(..., first=True)`、八种导入次序）与 `TheLayerIsInnocuous`（登记 `field_settle.py`，仅 `SETTLE` 允许调用 `emit`，仍禁止打印、抽随机数、读时钟、开文件）。清单总计 900 → 871 处（规则代码 671 → 642）；覆盖报告 664 处含 45 个登记的场地处理函数（22 查询 + 23 结算），562 局重放全部相同；45 个里 39 个在某一局跑过（没跑到的 6 个都在特征测试里）。预置队伍带着的名字里，Wish 从“哪儿都没打到”变成 7 处里 4 处打到；Dry Skin、Overcoat、Electric Seed、Psychic Seed 的比较现在写在天气或地形的处理函数里，状态在着才问得到，给它们配的对局里没有那时候（特征测试里有）。
- **用例。** `tests/test_rules_field_settle.py`（8 条，168 个场面：`add_status` 34、`end_turn` 40、`switch_slot` 14、`switch_hazards` 38、`env_step` 7、`switch_on` 17、`resolve_move` 18），先在旧代码 `d75221d` 上录答案并通过（提交 1），再搬入处理函数（提交 2）。
- **变异检查。** 搬之前在旧代码上做 28 处变异全部被特征测试看见；搬之后做 38 处（23 个处理函数逐个撤掉、15 处询问破坏含去掉 `first=True` / 问错一侧 / 接地恒真）全部被点名场面看见，每次按哈希还回。
- **声明的差异**：无（结构批次，白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、3.7 节、5b 一节、第 9、10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `483537d` 上；这一条所在的提交只动文档）**：
  - 全套（工作树里，三个子模块检出着，页面服务器开着）：`Ran 1860 tests in 819.884s`，`OK`——通过 1860、失败 0、错误 0、跳过 0（第二个 PR 之后是 1852，多的 8 条是这一批的特征测试）。
  - 语料：31 份记录（阶段 4 的 30 份和规则语料）都是 0 differ（700 秒；规则语料 562 局、562 局相同；协议第 1 版的线上那一份是它的工具说的“除了 4g 声明的差异之外相同”）；“退出码 0 而不是 0 differ 的记录：0”。
  - 界面的 dump 没有重录：没有改任何公告的名字、主体和次序（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），168 个结算场面钉着每一条事件，7 份界面与线上记录都是 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码都是 0（1a 随机座位 500 局，被环境替换的非法动作 0，重放 20 局、20 局相同；1b 的 20 局里 1 局打到回合上限，是第 119 条记的；2a、2b、3 的 AI 内部错误 0）。
  - 性能：`bench` 跑在 `483537d`（引擎 3535 回合每秒、录一份记录是打这一局的 31.3 倍；Smart 每步 0.12 秒（每秒 66 个样本、1248 次模拟）、Genius 每步 0.40 秒（19、768）；工作进程的内存峰值 114 MB；负载 560/384/229，量完时 805/513/292。和 `bench-78dfbeb.json`（负载 152 到 202 时量的）不可比：机器忙了三四倍，所以另做成对的测量），另成对交替实测三遍（`tools/ab_engine_5b3.py`：两棵树各起新进程、交替着打基准那 60 局，比 CPU 时间。① `master` `d75221d` 的一份干净导出对工作树里的这棵树（16 轮、每棵树 80 遍）：中位数 1.0978 → 1.1200 秒，+2.0%（平均数 +3.8%；最小值 0.9217 → 1.0195 秒；墙钟时间的中位数 +1.0%）。② 这棵树的一份干净导出对工作树里的它，代码相同（8 轮、每棵树 40 遍）：+1.3%（平均数 +2.9%）——①里有多少是代码的，说不清。③ 两份干净导出对量（64 轮、每棵树 320 遍）：中位数 1.0922 → 1.1099 秒，**+1.6%**（平均数 +0.9%；墙钟时间的中位数 +1.1%）；按整轮自举的 95% 区间，中位数 +0.8% 到 +2.7%，平均数 −0.7% 到 +2.6%。所以结算侧的处理函数让引擎在基准这份活计上多花约 +1.6% 的 CPU 时间（查询侧 #105 量到的是 +10.5%；两处前后相乘约 +12.3%，两遍不是同一时段量的）：它们都在冷路径上（一次异常、一回合、一次换人、一招各问几次，不在 `stat_values` 里），不多，但不是零。#105 留下的查询侧性能预算问题不受这个 PR 影响，仍等用户裁定。

### #107 — Stage 5, batch 5b (3/3): the settle side's reads of the field are handlers the registry asks

**架构重构阶段 5（数据驱动的规则层）的第二批（5b，场地状态）的第三个、也是收尾 PR，立在 `master` `d75221d`（#104、#105 合入之后）之上。** 结算侧读场地状态的 23 处成了登记的处理函数：`engine/mon.py` 的 `add_status`、`end_turn`、`switch`，`main/env.py` 的 `Env.step`（许愿），以及 `main/utils.py` 的 `switch_on`（四种种子）和 `resolve_move`（Crafty Shield、Psychic Terrain、Quick Guard）不再按名字比天气、地形、场地条件和位置条件，改问登记表（`engine.hooks`）。对局的过程和结果不变。

- **处理函数。** `engine/rules/field_settle.py`，23 个，六个结算侧钩子点：`before_status`（Misty Terrain 接地、Electric Terrain 催眠不看接地——第 177 条、太阳下的 Leaf Guard）、`end_of_turn`（Grassy Terrain 接地回 1/16、四种天气的回合末结算块、许愿的倒计时和回复）、`switch_in`（`healingwish`、`lunardance`、Z 效果 `heal` 按源码 `elif` 次序，`ask_slot(..., first=True)` 只触发第一个在着的；四种地形的四种种子）、`entry_hazards`（`toxicspikes`、`spikes`、`stickyweb`、`stealthrock` 按源码次序，接地判定在三者之前算一次）、`before_move`（`craftyshield`，第 191 条）、`before_priority`（新开结算侧钩子点：`psychicterrain` 与 `quickguard`，严格保持 `craftyshield` → `psychicterrain` → `quickguard` 的次序）。处理函数只导入 `engine.events.emit`、`engine.hooks.field`、`engine.ids.logType`，所需原语（`damage`、`heal`、`boost`、`add_status`、`cure_status`、`use_item`、`imm_ground`、`imm_poison`）由询问处传入，任意导入顺序无循环导入。
- **登记表的小增补。** `engine/hooks.py` 的 `ask_field`、`ask_side`、`ask_slot`（及 `tools/rule_coverage.py` 的包装函数）把前面的路由参数定为仅位置参数（`/`），让结算侧调用方可以经关键字传 `pkm=` 而不撞参；`ask_slot` 加仅关键字参数 `first=False`，为 `True` 时在第一个返回非 `None` 的处理函数后停下。
- **有意留下的。** 归属特性或招式自身的读取留给各自批次：Harvest 的太阳（`engine/mon.py:end_turn`，中间隔着 Moody 的抽取，5d）、Weather Ball 与 Solar Beam/Solar Blade（5g）、按天气回复的招式（5f）、Brick Break / Psychic Fangs 破墙（5g）、Sand Force（第 54 条，5d），以及只在 `__main__` 调用的旧测试方法 `Utils.step_turn_pkm`。本 PR 之后，地形和位置条件在规则代码里归零，场地状态清单从 44 处降到 9 处（5b 动手前 80 处）。
- **跟着改的。** `engine/rules/field.py` 的 `read_by` 改为点名 `engine/rules/field_settle.py` 的 23 个处理函数；`tests/test_engine_report.py` 的 `SPEAKING` 加入 `engine/rules/field_settle.py`（共 236 处 `emit` 门）；`tests/test_rules_registry.py` 更新 `TheStateOfTheBatch`（12 个钩子点、45 个场地处理函数、五个询问模块）、`TheFieldIsAsked`（查询/结算分文件、位置条件与钉子次序、`ask_slot(..., first=True)`、八种导入次序）与 `TheLayerIsInnocuous`（登记 `field_settle.py`，仅 `SETTLE` 允许调用 `emit`，仍禁止打印、抽随机数、读时钟、开文件）。清单总计 900 → 871 处（规则代码 671 → 642）；覆盖报告 664 处含 45 个登记的场地处理函数（22 查询 + 23 结算），562 局重放全部相同；45 个里 39 个在某一局跑过（没跑到的 6 个都在特征测试里）。预置队伍带着的名字里，Wish 从“哪儿都没打到”变成 7 处里 4 处打到；Dry Skin、Overcoat、Electric Seed、Psychic Seed 的比较现在写在天气或地形的处理函数里，状态在着才问得到，给它们配的对局里没有那时候（特征测试里有）。
- **用例。** `tests/test_rules_field_settle.py`（8 条，168 个场面：`add_status` 34、`end_turn` 40、`switch_slot` 14、`switch_hazards` 38、`env_step` 7、`switch_on` 17、`resolve_move` 18），先在旧代码 `d75221d` 上录答案并通过（提交 1），再搬入处理函数（提交 2）。
- **变异检查。** 搬之前在旧代码上做 28 处变异全部被特征测试看见；搬之后做 38 处（23 个处理函数逐个撤掉、15 处询问破坏含去掉 `first=True` / 问错一侧 / 接地恒真）全部被点名场面看见，每次按哈希还回。
- **声明的差异**：无（结构批次，白名单为空）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（状态行、3.7 节、5b 一节、第 9、10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `483537d` 上；这一条所在的提交只动文档）**：
  - 全套（工作树里，三个子模块检出着，页面服务器开着）：`Ran 1860 tests in 819.884s`，`OK`——通过 1860、失败 0、错误 0、跳过 0（第二个 PR 之后是 1852，多的 8 条是这一批的特征测试）。
  - 语料：31 份记录（阶段 4 的 30 份和规则语料）都是 0 differ（700 秒；规则语料 562 局、562 局相同；协议第 1 版的线上那一份是它的工具说的“除了 4g 声明的差异之外相同”）；“退出码 0 而不是 0 differ 的记录：0”。
  - 界面的 dump 没有重录：没有改任何公告的名字、主体和次序（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条），168 个结算场面钉着每一条事件，7 份界面与线上记录都是 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码都是 0（1a 随机座位 500 局，被环境替换的非法动作 0，重放 20 局、20 局相同；1b 的 20 局里 1 局打到回合上限，是第 119 条记的；2a、2b、3 的 AI 内部错误 0）。
  - 性能：`bench` 跑在 `483537d`（引擎 3535 回合每秒、录一份记录是打这一局的 31.3 倍；Smart 每步 0.12 秒（每秒 66 个样本、1248 次模拟）、Genius 每步 0.40 秒（19、768）；工作进程的内存峰值 114 MB；负载 560/384/229，量完时 805/513/292。和 `bench-78dfbeb.json`（负载 152 到 202 时量的）不可比：机器忙了三四倍，所以另做成对的测量），另成对交替实测三遍（`tools/ab_engine_5b3.py`：两棵树各起新进程、交替着打基准那 60 局，比 CPU 时间。① `master` `d75221d` 的一份干净导出对工作树里的这棵树（16 轮、每棵树 80 遍）：中位数 1.0978 → 1.1200 秒，+2.0%（平均数 +3.8%；最小值 0.9217 → 1.0195 秒；墙钟时间的中位数 +1.0%）。② 这棵树的一份干净导出对工作树里的它，代码相同（8 轮、每棵树 40 遍）：+1.3%（平均数 +2.9%）——①里有多少是代码的，说不清。③ 两份干净导出对量（64 轮、每棵树 320 遍）：中位数 1.0922 → 1.1099 秒，**+1.6%**（平均数 +0.9%；墙钟时间的中位数 +1.1%）；按整轮自举的 95% 区间，中位数 +0.8% 到 +2.7%，平均数 −0.7% 到 +2.6%。所以结算侧的处理函数让引擎在基准这份活计上多花约 +1.6% 的 CPU 时间（查询侧 #105 量到的是 +10.5%；两处前后相乘约 +12.3%，两遍不是同一时段量的）：它们都在冷路径上（一次异常、一回合、一次换人、一招各问几次，不在 `stat_values` 里），不多，但不是零。#105 留下的查询侧性能预算问题不受这个 PR 影响，仍等用户裁定。
### #106 — PokeShark in the lobby: the theme's art, the sprites of the wild kingdom, the interface redesigned after the user's review; the lobby's gate no longer crashes (PokeShark #3)

**把 PokeShark 从 2026-12-10 夜里到 12-12 的改动接进大厅：主题的图位、野之国度的五十个武将、牌面、战报和应答盘、按用户的评审意见做的界面整体改版（都在它自己的仓库里，PokeShark #3）。** 大厅自己的界面没有变。本仓库改的是子模块的指针、一条给主题的图的路由、把精灵图的目录交给游戏的页面，和跟着改的两个测试文件。游戏那一侧的每一条在它自己的 `docs/CHANGELOG.md` 的 #3 下面。

- **子模块** `games/pokeshark`：`8e674d6` → `fbf3ace`（PokeShark #3 分支的头）。合并的次序同 #84、#90：先合 PokeShark #3，再把这里的指针改到那边合并出来的提交，后合这里。
- **`/shark/art/<地址>`**（`main/web_server.py`，`ui/games.py` 的 `POKESHARK_ART`、`pokeshark_art`，`web/lobby.js` 的 `SHARK_ART`）：游戏主题的图（牌桌、武将的像、牌面的图、卡背、按键的框和字体）由大厅的服务器给游戏的网页，按它的模型里带的地址（`art/table.jpg`、`art/card/tao.png`）。哪个文件有、各是什么类型由游戏自己说（它仓库里的 `pokeshark.server.art_file`），大厅不看它的目录；主题没有的地址、想借地址出那个目录的、它的代码，都是 404。缓存的头同页面自己的文件（`no-cache`），图片和字体不压缩。桌面那一页自己读它自己的目录。
- **精灵图交给游戏的页面**：野之国度的武将用宝可梦的名字，游戏的主题没有它们的像。桌面开那一页时把这个仓库的精灵图目录交给它（`ui/games.py` 的 `sprite_dir()` → `SharkPage(sprites=…)`；素材没有检出时是 None），网页挂载时交给它 `/assets/pkm/`。图片留在这个仓库的素材里，不进游戏的仓库（用户的话，2026-12-11）。
- **大厅的门禁崩过一次，已修**。修复前：本仓库读大厅和游戏的四个模块第一次运行，3 秒后进程崩掉（段错误）——`tests/test_game_pokeshark.py` 的“开了一局牌、人去看别的页、牌局自己往下走”用 `quick()` 把每种停顿都设成 0，游戏的页面在这样的节奏下同时进行几十项动效。原因在游戏仓库的 `pokeshark/ui/fx.py`：登记动效的那一段把目标控件存进动画的动态属性，开一项新的之前再一项一项读回来；PyQt 把存进去的控件留作指针，控件销毁以后（零停顿下一张手牌还在滑就被移走了）再读就是读已释放的内存。修复后：进行中的动效记在 Python 对象里，控件销毁时那一项当场收掉，同时进行的最多 32 项（`CAP`）；按真的停顿打完的整局同时进行的最多 11 项，玩的人碰不到这个崩溃。守住它的：游戏仓库的 `tests/test_shark_ui_parts.py` 多 4 个（滑行中的牌被移走、翻面中的牌被销毁、超过上限、零停顿下托管打完一整局），本仓库的那一个用例本身就是回归。量到的：同一个场景（页面可见、零停顿）修复前 10 次里 10 次崩，修复后 40 次里 0 次。
- **跟着改的测试**（`tests/test_web_server.py`、`tests/test_game_pokeshark.py`）：`PageTests` 多 1 个（`/shark/art/`：按地址给的图和字体同磁盘上的文件逐字节相同、类型和缓存的头对，主题没有的地址、出目录的、它的代码都是 404，游戏不在时也是 404）；钉着开局表单的键的那一行加上 `art` 和 `pools`；它固定的一局（甘宁）写明武将池是 `standard`——页面在什么都没记着时选的是宝可梦（游戏的更新日志，2026-12-11）。
- **怎样确认**（阶段门禁：读大厅和游戏的四个模块，同 #84、#90；2026-12-12，跑在 `master` `d75221d` 加这一版的树上）：`tests.test_game_pokeshark tests.test_ui_lobby tests.test_web_client_js tests.test_web_server` 共 241 个，通过 241、失败 0、错误 0、跳过 0（130 秒）。真页面在无头的浏览器里对着这一版的预览服务器各走了一遍：大厅（1440×900）开一局三国的、一局野之国度的、调到 4× 托管以后去别的一页再回来、离开，30 项检查都过（控制台没有报错，主题的图和精灵图每个都答 200）；游戏自己的页面（1240×820）同样的走法，23 项都过。主题的 44 个图在两个服务器上按模型带的地址逐个答 200，出目录的地址是 404。游戏仓库自己的门禁记在 PokeShark #3 里（全量 846 个，两份语料逐局相同）。
- **整套测试**（2026-12-12 17:13，合并门禁这一级）：`python -m unittest discover -s tests -t .` 跑在这一版的树上（`98ea294` 的干净检出，仓库外的 `wt_host_gate`），1853 个：通过 1850、失败 0、错误 0、跳过 3（23 分钟）。先前在 PR 的工作树上跑的那一次（`76_host_whole`，1853 个）有 1 个失败——`tests.test_game_pokeshark` 的“开了一局牌、人去看别的页、牌局自己往下走”断言仓库里没有 `saves/`——因为预览服务器 :30071 是从那棵树起的，用户在它上面试玩的三局把记录写进了那棵树的 `saves/pokeshark/`（待修清单第 51 条说的正是这件事），同代码无关；所以在一棵没有副产品的干净树上整套重跑，就是上面这一遍。
- **没有做的**：没有在 Windows 上、真的屏幕和手机上看过；我自己在预览服务器上没有把一局打到结束。
- **文档**：[`CLAUDE.md`](../CLAUDE.md)、[`LOBBY.md`](LOBBY.md) 第 9 节、[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 2 到 6 节、[`plans/POKESHARK.md`](plans/POKESHARK.md) 第 5 节的 C1。

- **提交和 PR**（2026-12-12，用户说“一直推进你的进程，并阶段性PR”之后）：PokeShark #3 先开（两个提交：`6b6aa77` 这一线的全部改动连同第 76 条的修复，`fbf3ace` 更新日志挪到 PR 的编号下），本仓库 #106（分支 `feat/pokeshark-ui-and-wild-kingdom`，从 `d75221d` 起）。合并的次序同 #84、#90；两个都不由开 PR 的人合。

### #105 — Stage 5, batch 5b (2/3): the query side's reads of the field are handlers the registry asks

**架构重构阶段 5（数据驱动的规则层）的第二批（5b，场地状态）的第二个 PR，立在 #104 之上（#104 已合入，`master` `c0927e5`；这一支变基到它上面，树逐字节相同）。** 查询侧读场地状态的 22 处成了登记的处理函数：`engine/queries.py` 的 `item_in_force`、`stat_values`、`damage`、`accuracy`、`order_of` 和 `engine/queries.py` 的 `imm_ground` 不再比天气、地形、伪天气和墙的名字，改问登记表（`engine.hooks`）。对局的过程和结果不变。

- **为什么。** 5b 的第一个 PR（#104）把“场地能有哪些状态、每一样怎么存”写成了表，读它们的规则还照旧在原处按名字比。第二批先搬查询侧（纯函数，只读场地）：动手之前写下特征测试（244 个场面，答案从旧代码录），再一个钩子点一个钩子点地搬，搬完答案一个不变。结算侧是第三个 PR。
- **处理函数。** `engine/rules/field_query.py`，22 个，六个钩子点：`stats`（太阳、雨、沙暴、冰雹对能力值——答它们的特性——和 Wonder Room）、`power_and_damage`（四种地形、太阳、雨、Mud Sport、Water Sport、三种墙）、`accuracy`（太阳、雨、冰雹）、`priority`（Trick Room）、`grounded`（重力）、`item_in_force`（Magic Room）。一个处理函数只拿那一点手边的东西——场地和那一点给的——，答那一段代码原来答的。
- **怎么问。** `hooks.ask_field(point, env, kinds, *given, **named)`：按给的几种状态一种一种问。天气、地形同一时间只有一样在，按在着的那个状态查它的处理函数；伪天气可以同时有几样，按登记的次序走一遍——旧代码连乘的次序，乘积一位不差；答 `None` 的不算。`hooks.ask_side(point, env, pkm, …)` 和 `ask_slot`：一侧的场地条件是拿着那只宝可梦问场地要的（`env.get_sidecond(pkm)`），和搬之前一样。所以旧 AI 拼的视图（`engine/views.py`，这个 PR 没动）和 `tests/test_old_ai_queries.py` 为关掉声明的差异“屏幕”造的场地都照旧答。那一点给处理函数的东西照原样递过去（位置的或关键字的）；引擎问得最多的 `stat_values` 按位置给（按关键字贵三成）。
- **读着场地、这个 PR 没搬的。** Harvest 的太阳（随特性在 5d 搬）、Weather Ball 的属性和 Solar Beam 的蓄力（随招式搬）、Sand Force（待修第 54 条）、`Utils.step_turn_pkm`：留给拥有那条规则的批次。
- **跟着改的。** `engine/rules/field.py` 的 `read_by`：搬走的 22 处写处理函数的名字，表测试两个方向都守（行点名的读者在；登记了的处理函数都被它的行点名）。`tools/rule_coverage.py`：每个登记了的处理函数在报告里有一处自己的位置（跑过、状态关着时被问过、从没问）。清单里规则代码少了 22 处（693 → 671）。
- **用例。** `tests/test_rules_field_query.py`（7 条，244 个场面，其中 24 个问的是旧 AI 拼的那种视图）；`tests/test_rules_registry.py` 加了“场地怎么问”——在着的那一个答、其余不答，键不在表里拒绝，只有查询的钩子点，一侧和位置按宝可梦问，给的东西照递，处理函数的次序，六种导入次序；`tests/test_engine_queries.py` 的形状守卫放行两处询问，七个天气特性的名字去处理函数的模块里找；`tests/test_views.py` 的守卫连登记表问场地的几样一起数。
- **变异检查 36 处**（处理函数 22、问登记表的地方 14），每处都有为它点名的场面答案变，做完文件按哈希还回。
- **声明的差异**：无（结构批次，白名单是空的）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)（规则层一条、规则层的用例）；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（3.7 节、5b 一节、第 9、10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `78dfbeb` 上，就是 #104 的 `152c214` 加这一批的两个提交；这一条所在的提交只动文档。#104 合入之后分支变基到 `c0927e5` 上，树逐字节相同，门禁没有重跑）**：
  - 全套（工作树里，三个子模块都检出着，页面的服务器开着）：`Ran 1852 tests in 1017.729s`，`OK`——失败 0、错误 0、跳过 0。
  - 语料：都是 0 differ（886 秒；规则语料 562 局、562 局相同；协议第 1 版的线上那一份照旧是“除了 4g 声明的差异之外相同”）。
  - 界面的 dump 没有重录：这一批没有改任何公告的名字、主体和次序（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条）。依据：244 个场面逐个钉着查询侧对每种场地状态的答案；31 份记录里两个界面和线上收到什么的那 7 份也是 0 differ。
  - 冒烟 1a、1b、2a、2b、3：退出码都是 0（1a：500 局、被环境替换的非法动作 0、重放 20 局都相同；1b 的 10 局里 1 局打到回合上限，第 119 条）。
  - 特征测试的答案由探针在旧代码上录（#104 的 `3258717` 的干净导出），处理函数放进去之后 244 个场面 0 个坏、0 个不同；搬之前在旧代码上做的 32 处改动都被它看见。
- **性能**（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 1.2 节的门槛）：`bench` 在这一批的树上去过一次（`bench-78dfbeb.json`：引擎每秒 5808 回合，Smart 每步 0.13 秒，Genius 每步 0.26 秒；这台机器当时比量前一份时空一半，两份不可比），所以成对地量了——改动前后各起新进程，在同一几分钟里交替着跑，比 CPU 时间。基准那 60 局（只有引擎）：中位数 0.9606 → 1.0613 秒，**+10.5%**，正是给整个阶段的预算；两种策略 AI（基准用的那一局）：Smart 每秒 CPU 时间的模拟数 +3.2%，Genius −3.9%，都在测量的波动里（同一棵树和它的一份原样副本比，差 0.2% 到 2.1%），策略 AI 的决策看不出变慢。**等用户定**：改门槛，还是单开一个提速的 PR，还是照这样往下做（方案第 10 节 5b 的第二个 PR“性能”一条）。

### #104 — Stage 5, batch 5b (1/3): the field states declared in five tables that Env reads

**架构重构阶段 5（数据驱动的规则层）的第二批（5b，场地状态）的第一个 PR。** 场地能有的每一样状态在 `engine/rules/field.py` 里各是一行声明——四种天气、四种地形、八种伪天气、十五种场地条件、四种位置条件（三种是招式设的，`heal` 是变化招式的 Z 效果写的），共 35 行——`Env` 设它、数它、清它的时候读表，不再自己拿着这些事实。行为没有变。读场地状态的规则还写在原来的地方，那是这一批的第二、第三个 PR。方案在 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（5b 一节记着和方案不一样的地方，第 10 节记着这一批的经过）。

- **为什么。** 5a 放的是骨架（登记表、规则语料、清单）。要搬的第一类规则是读场地状态的；搬之前先回答“场地能有哪些状态、每一样今天怎么存、多久、谁延长它、在哪里数、哪些规则读它”，写成数据。以后“这一样今天归错了类”的时长问题（第 8、28–32 条这些）是改声明里的一行，不再是散在 `Env` 几个方法里的比较。
- **一行说什么。** `FieldState`：`key`（存成的键）、`name`（设它的招式的名字，照招式表）、`turns`（几回合）、`longer`（哪种道具延长到几回合）、`layers`（能铺几层）、`needs`（要什么天气）、`again`（再设一次是关掉还是失败）、`counted`（`Env` 的哪个方法数它）、`initial`（没设时场地里是什么）、`keeps`（设上之后场地里存什么）、`read_by`（规则代码里读它的函数）。`CLEARED` 说 Rapid Spin 和 Defog 各从哪一侧拿走哪几样，按告诉的次序。
- **`Env` 读表的八处。** `reset`、`set_weather`、`set_terrain`、`set_pseudo_weather`、`add_sidecond`、`add_slotcond`、`step`（数场地条件的那一段）、`clear_field`。四块石头和 Terrain Extender、Light Clay、Spikes 三层和 Toxic Spikes 两层、Aurora Veil 要冰雹、房间再设一次关掉，都是表里的一行；回合数、事件和次序都是 `master` 上的。
- **只是声明、`Env` 还不读的。** 天气、地形、伪天气三张表的 `counted`（`Env.step` 照旧按名字数它们的回合，Wish 那一段也是）；`read_by`（56 条，`52cf2af` 上规则代码里读它的函数，给第二、第三个 PR 当工作清单，也是一条守卫：清单工具在规则代码里找到的每一处读场地状态的，都有行点名）。两处清单看不到、也不算读者：Sand Force 在 `damage` 里问的是 `env.weather == Weather.Sandstorm`，右边是数，永远不成立（第 54 条）；治疗类招式在太阳之外的天气里回四分之一，走的是没有名字的 `elif env.weather`。
- **用例。** `tests/test_rules_field.py`，35 条。29 条特征测试——天气 6、地形 4、伪天气 5、一步之内告诉日志的次序 1、场地条件 10、位置条件 3、场地保存的键和次序 1——每一种状态设上、到时、被顶掉、在对的一侧和错的一侧，验留下来的状态和告诉日志的事件；它们是在 `Env` 读表之前写的，先在 `52cf2af` 上通过。6 条把表对着招式表和代码核：每一样状态是某张表的一行；招式表说设的就是表里的键，名字和招式表的一样；行的次序是场地保存和告诉的次序；一行说的时长；一行点名的读者在、读它的键；没人读的正好是那八样。`tests/test_rules_registry.py` 多一条（规则层的文件里只有场地状态的表被导入，导入它的只有 `env.py`），共 26 条。
- **变异检查 47 处**（26 处改表、21 处改 `Env`），每处都有为它点名的用例失败，做完文件按哈希还回。
- **待修清单第 199 条**（[`PENDING_ISSUES.md`](PENDING_ISSUES.md)）：Fairy Lock、Ion Deluge、Lucky Chant、Wide Guard 没有效果——公告了、数着回合，没有规则读它。回代码核过、对照过 Showdown 的数据（读文本）、照条目里的命令跑过，一条也没有修。
- **声明的差异**：无（结构批次，白名单是空的）。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)（规则层一条、规则层的用例）；[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)（3.6 节、5b 一节、第 9、10 节）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（6.1 节）。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `931f463` 上，就是 `master` `cc6df5e` 加这一批；这一条所在的提交只动文档）**：
  - 全套（工作树里，三个子模块都检出着，页面的服务器开着）：`Ran 1838 tests in 1171.194s`，`OK`——失败 0、错误 0、跳过 0。
  - 语料：阶段 4 的 30 份记录和规则语料的记录共 31 份，都是 0 differ（1174 秒；规则语料 562 局、562 局相同）。动手之前在 `52cf2af` 上验过一遍，也是 0 differ。#101 在这一批做到一半时合入了，分支变基到 `cc6df5e`，上面这些是变基之后的树上跑的。
  - 界面的 dump 没有重录：这一批没有改任何公告的名字、主体和次序（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 5 节第 3 条）。依据：动的八个方法告诉日志的每一条事件（设上、到时、被顶掉、清掉，和一步之内的次序）被 29 条特征测试逐条钉着，`git diff` 里 `emit` 的调用只换了取值的地方；31 份记录里两个界面和线上收到什么的那 7 份逐行比对都是 0 differ。
  - 冒烟 1a（随机座位 500 局，被环境替换的非法动作 0；重放 20 局都相同）、1b（10 局里 1 局打到回合上限，第 119 条）、2a、2b、3：退出码都是 0，AI 内部错误 0。
  - 这个测试模块放进 `cc6df5e` 的干净导出里：导入不成功（没有 `engine.rules.field`）；给那个名字放一个空模块，它的 29 条特征测试在旧代码上 `Ran 29 tests in 0.139s`，`OK`。
  - 性能 `bench` 前后各一次（`52cf2af` 上和门禁之后），只当量级：引擎每秒 4210 → 4072 回合，Smart 每步 0.11 → 0.11 秒，Genius 每步 0.36 → 0.37 秒；都在 5a 量到的测量自身的波动里（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 第 1.2 节的门槛，数在第 10 节）。
  - 门禁之后 #102（大厅的样式，只动了 `web/lobby.css` 的两行）合入了，分支变基到 `05aca72`。门禁没有重跑：这一批的程序文件和门禁那棵树上是同一批对象，记录重放的对局和消息没有一份读样式表。变基之后的树上重跑了读那份样式表的两个模块（`tests/test_web_server.py`、`tests/test_web_client_js.py`）、大厅的模块和这一批的两个模块：`Ran 224 tests in 145.549s` 和 `Ran 61 tests in 17.710s`，都是 `OK`，没有跳过的。
  - 预算：这一批写特征测试的时候越了测试—修复的预算（新测试跑了九遍没有计数，00:10 停下，用户的“好的，继续”之后从授权那一轮的第一遍重新数起），经过记在方案第 10 节；九遍里每一处失败都是测试自己的笔误，没有一处是对引擎的发现。
### #103 — The browser's fullscreen has a button in the lobby's header and a fourth one in the window's row of toggles

**小功能：浏览器的全屏有了自己的按钮，两处入口、全状态常驻。** 大厅头部右端一枚（`web/lobby.js` 接线）；对战窗口的动画面板行多一枚第四枚（`web/fx.js`：Animate、Sound、Speed、Fullscreen）——手机的对战页上头部本来就不在，窗口这一枚顶上；回放和联机的窗口是同一行。状态是整个页面的，逻辑在一处：`web/pbe.js` 新增 `PBE.fullscreen`，点击进入/退出，`fullscreenchange` 时页面上每一枚带 `data-fs` 的按钮一起重画，Esc 和浏览器自带菜单改变状态时按钮跟着翻；模块在 `init()` 之前不碰文档，无浏览器的脚本读取（`tests/test_web_client_js.py`）照旧安全。图标两枚新画（`web/setup.js`：expand 四角向外、shrink 向内收回）。浏览器没有这个 API（iPhone 的 Safari）时两枚都自动隐藏，不显示死控件。桌面窗口没有这枚：系统自己的控制在那里，有意不一样记在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节。
- **排布不受影响**：桌面的行从 72px 加宽到 97px（四枚 22、间隔 3），叠在场地背景图的空处（对方名牌最右到 458，行从 464 起）；手机的行本来就是整行居中；窗口尺寸与缩放不变。
- **验证**：无头 Chromium 1280×720、390×844 两档：两枚各自进入/退出、图标与 aria 状态随每次变化翻转（重画走 `fullscreenchange`，Esc 与浏览器菜单同路），回放与联机窗口可用，全屏中新开的窗口按钮直接画对（`init()` 每次调用都以重画收尾）。自动化测试最初按用户的话豁免；变基到 `05aca72` 之后补跑了 `tests.test_web_client_js`（Python 3.12.3，node）：第一次 73 条里 1 条失败——`PageFilesTests` 钉着动画面板行「三枚按钮、72 宽」的结构，是本 PR 改掉而没有跟着改的；两处断言按新结构更新（四枚、97 宽），并多钉一条「`fx.js` 只在浏览器有 Fullscreen API 时显示第四枚」，重跑 73 条通过、失败 0、错误 0、跳过 0。同轮发现并另行修复的窄屏大厅溢出见 #102，手机档的验证依赖它。

### #102 — The lobby holds one column as wide as the screen: the nowrap facts of the status bar no longer push the whole page over the right edge of a phone

**修复：窄屏上整个大厅被状态栏的一句话推出屏幕右缘。** 修复前：大厅的网格只声明了行、没有声明列，单根隐式列按内容取宽；games/pokeshark 未检出的服务器上状态栏有一条 404px 宽、不换行的「缺少 PokeShark……」，列被撑到 559px——390 宽的手机上头部（徽章已在屏外）、快捷对战卡和开始按钮都够不着；事实条目的省略号是它设计的退化方式，但列本身不受屏幕约束，永远轮不到生效。修复后（`web/lobby.css`）：`#lobby` 显式 `grid-template-columns: minmax(0, 1fr)`——一根列，永不宽于屏幕；`.lb-fact` 加 `min-width: 0`，省略号接手。桌面不受影响（列本来就等于视口宽）；games 检出着的服务器不显现这条提示，所以此前没被发现。
- **怎样发现的**：2026-12-12 给 :30010 加网页全屏按钮时（games 未检出正是让提示显形的条件）。
- **怎样确认**：仓库没有浏览器层的自动测试设施，网页观感按约定在浏览器里看：无头 Chromium 在 1280×720（与改前一致）和 390×844（头部 0–390，徽章、快捷卡、开始按钮全部回到屏内）两档逐项量过。

## 2026-12-11

### #101 — ai/neural: a search player -- the network's own candidates replayed one turn ahead, the leaves valued by a network

**往前看一回合的网络选手（`SearchPlayer`，训练方案第 6 步的量具）。** 策略网给出候选和对方的回应，策略 AI 的假设世界和模拟把这一回合一格格回放，价值网给叶子上的数；候选里最好的被选上，除非它赢策略网自己的第一选择不到 0.02。做法、座位、代价和没验证的见 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 25 节。

- **为什么。** 策略网追平了教师，教师靠多采样没有余量；带着价值损失早停的价值头靠得住。下一步是让网络用上搜索，这一条 PR 只放那件东西进来；它比裸的策略网强多少，读数在仓库外（训练这条线的实验目录），不随这条 PR。
- **用法。** 座位 `search:<策略网>[+<价值网>]`（`ai.neural.record` 读，各是路径或模型库里的名字）；竞技场里 `ai.neural.search:SearchPlayer`，两个网络读 `POKE_RL_MODEL` 和 `POKE_RL_VALUE`。`SearchPlayer(checkpoint, value, candidates, samples, seed)`。首发、补位、被强制的换人照旧是策略网自己的；采样数是定数，同一局每次打出来相同；搜索出错照策略网的，记 `search.errors`。
- **对照臂。** `search:<策略网>+hand`：叶子用策略 AI 自己的估值（`ai.smart_ai.evaluate.state_value`），余量 0.1。
- **声明的差异**：新模块 `ai/neural/search.py`；`NetPlayer` 多一个方法 `_keep`（`_catch_up` 末了调它，`NetPlayer` 和 `ShadowedPlayer` 的行为不变）；`build_seat` 多认一种座位写法。其余的座位（`net:`、`shadow:`、各个内置选手）走原来的路，下面的语料逐局相同。
- **用例。** `tests/test_rl_search.py`，10 条（没有 torch 时都跳过）：同一局打两遍逐项相同、动作合法；候选只有一个时就是 `NetPlayer`；搜索失败只丢那一步的搜索；决策前后座位的观察、记忆、公开历史的账、日志、模块的随机数发生器都没变；做的就是说的（`last_report` 对得上）；对方的回应和概率；对照臂的叶子是 `state_value`；对方那一份记忆喂的是同一串事件；座位按写法造出来；模型库检出着时归档的网络带对照臂打一局。
- **文档。** `docs/ai/DNN_AI.md`（第 25 节；第 24 节“没有放进来的”里价值网络那一句）、`CLAUDE.md`（玩家一条、测试分组的数目）、`ai/README.md`、`docs/ai/README.md`。
- **怎样确认（L2，Python 3.12.3，torch 2.8.0+cpu，numpy 2.2.6；门禁跑了三轮：第一轮在 `bf9d0ca` 上，第二轮在 `c46593c` 上，第三轮在 `e389a82` 上——就是这一棵树去掉这一条所在的、只动 `docs/CHANGELOG.md` 的那个提交；基线是 `master` `52cf2af`）。** 下面各项是第三轮的数。经过：第一轮（基线 `5d0399d`）的全套里有一条失败：`tests/test_engine_events.py` 守着 `keeps_events` 只在 `ai/smart_ai/sim.py` 里赋值，`SearchLog` 也赋了它（赋的是不赋时的默认值）；去掉那一行是 `c46593c`（只动 `ai/neural/search.py` 的一行和注释），第二轮在它上面重跑了那个文件够得着的几项，都过了（全套 `Ran 1767 tests in 1026.982s, OK (skipped=3)`）。之后 #100 并进了 `master`，动了引擎和数据表（`engine/hooks.py`、`engine/effects`、`data/dex.py`），这一条变基到 `52cf2af` 上：我改的另外七个文件同变基前逐字节相同，`CLAUDE.md` 和这一份各并了两边。基线动了谁都依赖的模块，所以第三轮把整个门禁从头跑了一遍；前两轮的数不再作数，只留在这里当经过。
  - 冒烟（第三轮）：1a、1b、2a、2b，和走搜索的两道——1a: Illegal actions the environment had to replace: 0; Replayed 20 games: 20 came out the same.; 1b: undecided: {'timeout': 1}；avg rounds of decided games: 39.2；AI internal errors: 0; 2a: undecided: none；avg rounds of decided games: 33.4；AI internal errors: 0; 2b: undecided: none；avg rounds of decided games: 107.2；AI internal errors: 0; 4search (the seat search:newx16_s0+hand through the collector): Illegal actions the environment had to replace: 0; 5arena (the arena's SearchPlayer, both networks by their variables, against RandomPlayer): undecided: none；avg rounds of decided games: 33.8；AI internal errors: 0。
  - 新的测试模块放进 `52cf2af` 的干净导出里跑：退出码 1，模块没有导入成功（`ImportError: Failed to import test module: test_rl_search`）；`Ran 1 test in 0.000s`，`FAILED (errors=1)`，0 个通过。
  - 语料，改动前（`52cf2af` 的导出）和改动后（第三轮的树）各录一份、逐局比对，允许的差异在比对之前写下（五份为空）：随机座位 2,000 局、138,997 个决策：0 条不同；AlphaPlayer 的座位 2,000 局、110,568 个决策：0 条不同；两个结构化网络（按检查点的路径） 300 局、24,688 个决策：0 条不同；影子座位（`shadow:<路径>` 对策略 AI） 40 局、3,223 个决策：0 条不同；策略 AI 对不带第二眼的先读 AI 40 局、2,803 个决策：0 条不同。只作参考、不是门禁的一项：第三轮的“改动前”同第一轮的“改动前”逐局比（random 0 条不同；alpha 0 条不同；neural-by-path 0 条不同；shadow 0 条不同；smart 0 条不同）——#100 没有改变这五种座位的任何一局。
  - 搜索的座位（`search:newx16_s3+<仓库外的一个价值网>` 对策略 AI，20 局）：第三轮录了两遍，两遍之间 0 条不同；同第一轮、第二轮的录逐局比，都是 0 条不同——基线动了，搜索选手打的局一局没变。对照臂（`+hand`）：Illegal actions the environment had to replace: 0。
  - 全套（工作树里，三个子模块都检出着）：`Ran 1802 tests in 1097.578s`，`OK (skipped=3)`，失败 0、错误 0。跳过的 3 个都在 `tests/test_ui_dump.py` 里，是要有网页服务器的页面（没设 `POKE_WEB` 时跳过；不设它单跑这一个模块是 `Ran 23 tests in 1.630s`、`OK (skipped=3)`，跳过的理由都是这一条）。对着从这一棵树起的服务器（端口 30041，树 `e389a82`，没有未提交的改动）设了 `POKE_WEB` 再跑这一个模块：`Ran 23 tests in 11.110s`，`OK`。
  - 模型库没有检出的检出里（同一提交的另一棵工作树，没有子模块）跑新的模块和 `tests.test_rl_gallery`：`Ran 20 tests in 43.171s`，`OK (skipped=6)`；14 个通过、跳过 6 个（新模块里要模型库的 1 个，`tests/test_rl_gallery.py` 里要的 5 个）。
  - 神经网络那一组 15 个模块：`Ran 173 tests in 282.294s`；ruff（F、E9）All checks passed!，4 个改动的 Python 文件。

### #100 — Stage 5, batch 5a: the guardrails — the rule layer's skeleton, the rule corpus, the inventory and the coverage of the rules

**架构重构阶段 5（数据驱动的规则层）的第一批（5a，护栏）。** 引擎的规则代码一行没改，没有任何地方问新的登记表；这一批放的是后面七批要用的东西：规则层的骨架、一份照脚本打的对局语料（规则一动它就报出哪一行变了）、数“规则代码在哪里按名字比较”的清单和“语料打到了哪一处”的覆盖报告。方案在 [`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)，这一批的记录、和方案不一样的地方在它的 5a 一节和第 10 节，工具的说明在 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) 6.1 节。

- **基线核过。** 阶段 4 的 15 份语料的 23 次 `verify`、两个界面的 dump、线上的记录共 30 份，在 `5e8065d` 的代码上都是 0 differ。性能量了一次（`tools/equivalence.py bench`），以后每一批和它比。
- **规则语料**（`tests/equivalence_rules.json.gz`，记录在仓库外）：562 局照脚本打的对局，7 到 18 回合。预置队伍带着招式 291 个、特性 131 个、道具 137 个，规则代码按名字比较到其中 322 个，每一个都有对局（`tests/test_rules_corpus.py` 守着这一点）。对局是给每个名字配的：`tools/rule_corpus.py` 读招式表，按这一条规则在哪里被问搭场面，对方挑一只这一招打得中的，需要掷骰的几局按覆盖报告试出种子。
- **照脚本出招的座位和场景的三样新写法。** `tests/equivalence_seats.py` 的 `Scripted`（每一步写招式名、`Z <招式>`、`Mega <招式>` 或 `switch <位置>`；交不出来的一步留在脚本里，座位交出第一个能用的，对局不会因为座位停下）；场景文件里多了 `teams`、`scripts`、`rounds`（`tools/equivalence.py` 把它们交给对局），场景文件可以是压缩的。
- **两个工具。** `tools/rule_names.py`：语法树里按名字比较的地方，938 处（规则代码 711、策略 AI 150、界面 77），每一处带探针，`python tools/rule_names.py . --name 'Speed Boost'`。`tools/rule_coverage.py`：把语料在包着探针的代码里重放（只在内存里），报每一处比到了自己的名字没有，没打到的逐处列出来；探针不改变对局（562 局都和记录相同）。
- **骨架。** `engine/hooks.py`：招式、特性、道具、场地状态、回合内状态五张登记表，按数据里的名字索引，登记一个不在名字表里的编号当场报错；`data/dex.py`：编号和名字对起来，招式表 69 个字段、图鉴 38 个字段各有一行交代引擎今天怎么对待它；`data/abilities.py`、`data/items.py`：`tools/make_name_tables.py` 从 Pokémon Showdown 的数据（`@pkmn/sim` 0.11.0，当文本读、不运行）生成的名字表；`data/rules/gen7.py`：第七世代数值的七个常数和出处，引擎还不读；`engine/effects/`、`engine/rules/`：空的包。
- **用例。** `tests/test_rules_registry.py`（25 条）：两项自检、字段交代和数据表的键一一对应、预置队伍 500 套照旧读得进来、清单工具找得到每一类名字、规则层的文件不打印、不抽随机数、不读时钟、不开文件、登记表是空的且引擎不问它。`tests/test_rules_corpus.py`（10 条）。`tests/test_engine_rng.py`、`tests/test_engine_turn.py` 守着的文件名单加上规则层的文件。变异检查七处，各有用例失败。
- **待修清单第 195–198 条**（[`PENDING_ISSUES.md`](PENDING_ISSUES.md)）：击落、戏法和 Magician 拿得走带不走的东西（195；`Pokemon.can_lose_item` 写着这条规则，没有调用者）；戏法的结算顺序反了（196）；Thief 和 Covet 只有伤害（197）；一只宝可梦写了五个招式时多出来的悄悄丢掉、检查说合法（198）。回代码核过、对照过 Showdown、照命令跑过，一条也没有修。
- **跟着改的文档**：[`CLAUDE.md`](../CLAUDE.md)（规则层、规则层的用例、名字表）；[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 5.3 节（规则语料怎么用）；[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（命令、6.1 节、第 9 节）；[`README.md`](README.md)。
- **怎样确认（L3，Python 3.12.3；门禁跑在 `2fe956e` 上，就是 `master` `5d0399d` 加这一批）**：
  - 全套（工作树里，三个子模块都检出着，页面的服务器开着）：`Ran 1792 tests in 929.992s`，`OK`——失败 0、错误 0、跳过 0。
  - 语料：阶段 4 的 30 份记录都是 0 differ；规则语料的记录 562 局、562 局相同、0 differ。动手之前先在 `5e8065d` 的代码上验过那 30 份，也是 0 differ。#99 合入之后分支变基到 `5d0399d`，上面这些是变基之后的树上跑的。
  - 界面的 dump 对 `8505f45`：不带动画 4633 条、带动画 2574 条，桌面和网页各自对基线都是 0 differ；带动画时桌面对网页有 9 条不同，是第 152 条登记的。
  - 冒烟 1a（随机座位 500 局，被环境替换的非法动作 0；重放 20 局都相同）、1b、2a、2b、3：退出码都是 0（1b 默认的 20 局里 1 局打到回合上限，第 119 条）。
  - 变异检查七处，各有用例失败：登记表不查名字、交代表删一行、清单工具漏一类、改一条规则（剩饭回十分之一）时语料的对局报出不同的行、规则层的模块导入时抽随机数、探针什么都不记、比对不比战报的行。
  - 定向：`tests.test_rules_corpus`、`tests.test_rules_registry`、`tests.test_equivalence`、`tests.test_engine_rng`、`tests.test_engine_turn` 共 200 条通过；`tests.test_wire`、`tests.test_ui_dump` 44 条，通过 41、跳过 3（没有起页面的服务器时页面那三条跳过；门禁的全套里都跑了）。
  - 门禁第一次跑的时候全套那一步没有起来（本轮的日志目录没有建，一条用例都没执行），补上后单独重跑；上面的数字是重跑的那一次。
  - 没有验证的：覆盖报告的后三栏（实现了、有行为断言、不支持）现在还没有东西可数；规则语料只配预置队伍带着的名字；性能的数字是量级（量了两次，两种策略 AI 的每秒样本数差 9% 到 13%，方向不一）；这一批不动界面，没有开给人看的服务器。

### #99 — ai/models: the archived networks as a submodule; the computer opponent "Net"

**内置的模型库。** 训练方案第 4、5 步数据量曲线上的 12 个网络（8 个系列各留种子 0，默认系列 `newx16` 留全 5 个种子；每个系列都是用 5 个种子训练和评估的，分数按五个种子记在 `models.json` 里；每个文件是那一次训练最后一个 epoch 的检查点，同评估时读的文件逐字节相同）放进了单独的仓库 [`Rinascere0/PBE_models`](https://github.com/Rinascere0/PBE_models)，作为子模块挂在 `ai/models/`；主仓库里新文件 `ai/gallery.py` 把网络的名字（`newx16_s3`）换成检查点的路径，对局、`NetPlayer`、采集的座位都认。既是训练里程碑的存档，也是现成的对手：对战设置里的“Net”。用法、每个系列有多强和这批网络标记的三个读数见 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 24 节。

- **子模块。** `.gitmodules` 多一项 `ai/models`（91 MB，`git clone --recursive` 会一起带上；只要代码的克隆不带，程序照常）。设了 `ignore = untracked`：自己训练的网络照旧可以放进这个目录，`git status` 不报子模块里有东西。`ai/models/.gitkeep` 和 `ai/.gitignore` 里的 `!models/.gitkeep` 删了，`models/*` 那一条留着（子模块没检出时放进来的文件也不报）。
- **模型库（`ai/gallery.py`）。** 读 `ai/models/models.json`：`available()`、`names()`、`path(名字)`、`default()`（默认系列 `newx16` 的五个种子）、`checkpoint_of(文本)`。存在的文件、带目录分隔符的、以 `.pt` 结尾的是路径，照旧；其余当名字，没有的名字报 `ValueError`，话里说明是模型库不在（给出检出的命令）还是名字不对（列出有哪些名字）。只用到标准库：`main/game.py` 导入它，不带上 torch、numpy。
- **电脑对手的级别。** `net`：默认系列里每一局随机取一个（同 `genius` 每一局取一个性格）；`net-<名字>`：指定的那一个，如 `net-newx16_s3`。`AI_LEVELS` 在模型库检出着时多一项 `net`，对战设置对话框的“AI 对手”里多一项“Net”，桌面和网页都有——两边的列表都照 `AI_LEVELS` 和 `main/team_selection.py` 的三张表生成（网页经 `/api/config` 拿同一份），`web/` 没有改代码。没检出时这一项不出现，`build_ai('net')` 报错说明怎么办。
- **`NetPlayer`。** 认名字：`NetPlayer.load('newx16_s3')`、`POKE_RL_MODEL=newx16_s3`、座位 `net:newx16_s3`；多一个属性 `checkpoint`，是它实际加载的路径（网络是传进来的时候是 `None`）。
- **声明的差异**（每一条都有用例）：模型库检出着时 `AI_LEVELS` 和 `/api/config` 的 `ai_levels` 多一项、三张表多 `net` 一项；`build_ai` 认 `net`、`net-<名字>`；`NetPlayer` 认名字、多一个属性；不认识的级别的报错文字里多了这两个级别；级别 `net` 每一局取一个网络，取的是模块级的 `random`（同 `genius` 取性格），`main/game.py` 里因此多一处取数的函数 `net_model`，`tests/test_engine_rng.py` 点名的那张清单里记着。别处不变：语料逐局相同，其中一份改动前写检查点的路径、改动后写同一个网络的名字。
- **用例。** 新的 `tests/test_rl_gallery.py`（10 条）。`tests/test_ui_setup.py` 里钉着 `AI_LEVELS` 的两条改成“四个，加上模型库检出着时的 `net`”；`tests/test_neural_ids.py` 一条的说明改了；`tests/test_engine_rng.py` 里点名“哪里还可以用模块级随机数”的清单多了 `net_model`。
- **顺带修的一处（挡住这一轮的全套：待修第 172 条的诱因）。** `tests/test_ui_fx.py` 的 `WindowTests.test_a_whole_battle_against_the_computer_is_shown_line_for_line`（#59 写的）给 `APP.exec_()` 留的兜底 `QTimer.singleShot(140000, APP.quit)` 在对局早些结束以后没有撤掉：那条用例里起跑以后第 140 秒，它退掉当时正在跑的事件循环。全套里正赶上登录对话框的 `exec_()`（对话框还开着就返回 0），那一条用例失败，登录对话框的辅助函数留在定时器里的断言在后面的事件循环里失败，进程中止（退出码 134，这一轮其余用例的汇总都没有了；02:19 阶段 4 的 4h 第一次验证那一次中止的症状相同，多半也是它）。现在它是有名字的 `QTimer`，用例的 `finally` 里停掉。待修第 172 条改成只剩写法上的隐患（四处辅助函数在槽里断言），级别 P2 → P3。待修第 134 条说的就是这个定时器（它自己给了这个修法），那一条删掉。
- **文档。** 根 README（安装、内置对手的表和一段）、`CLAUDE.md`（玩家一条、测试分组的数目）、`ai/__init__.py`、`ai/README.md`、`docs/ai/README.md`、`docs/ai/DNN_AI.md`（第 24 节，第 2 节的一句）、`docs/MILESTONES.md`、`docs/PENDING_ISSUES.md`（第 134 条删掉，第 172 条改写，新增第 194 条）。
- **怎样确认（L2，Python 3.12.3，torch 2.8.0+cpu，numpy 2.2.6；门禁跑在 `000e27d` 上，就是这一棵树去掉这一段数字所在的那一处改动——只动 `docs/CHANGELOG.md`，没有测试读它）：**
  - 冒烟：1a（随机座位 500 局）Illegal actions the environment had to replace: 0;Replayed 20 games: 20 came out the same.；1b（Alpha 对随机 10 局）undecided: {'timeout': 1} | avg rounds of decided games: 39.2 | AI internal errors: 0；2a（Smart 对 Alpha 4 局）undecided: none | avg rounds of decided games: 33.4 | AI internal errors: 0；2b（Genius 浅读对 Smart 2 局）undecided: none | avg rounds of decided games: 107.2 | AI internal errors: 0；新的一扇门，`POKE_RL_MODEL=newx16_s3`、竞技场里网络对 `RandomPlayer` 10 局：NetPlayer      wins   20 (100.0% of decided) | per game: failed moves 0.10, no-effect moves 0.90, switches 2;  RandomPlayer   wins    0 (  0.0% of decided) | per game: failed moves 0.60, no-effect moves 1.00, switches 1;  undecided: none | avg rounds of decided games: 28.8 | AI internal errors: 0。
  - 新的测试模块放进 `5e8065d` 的干净导出里跑：退出码 1，模块没有导入成功（`ImportError: cannot import name 'gallery' from 'ai'`）；`Ran 1 test in 0.000s`，`FAILED (errors=1)`，0 个通过。
  - 语料，改动前（`5e8065d` 的导出）和改动后（这一棵树）各录一份、逐局比对，允许的差异在比对之前写下（三份为空，第四份只允许 `sides` 按名字对路径不同）：随机座位 2,000 局、138,997 个决策点，0 条不同；`AlphaPlayer` 2,000 局、110,568 个决策点，0 条不同；两个网络按检查点的路径点名 300 局、24,688 个决策点，0 条不同；同样两个网络按模型库里的名字点名（只在改动后录）对上那一份，300 局、24,688 个决策点，0 条不同；`sides` 都是名字对路径（不是的 0 局）。
  - 全套（工作树里，三个子模块都检出着）：`Ran 1757 tests in 942.218s`，`OK (skipped=3)`，失败 0、错误 0；跳过 3 个，都是 `tests/test_ui_dump.py` 里要有网页服务器的三条（没设 `POKE_WEB` 时跳过）。对着从这一棵树起的服务器设了 `POKE_WEB` 再跑这个模块：`Ran 23 tests in 8.902s`，`OK`，没有跳过的。
  - 模型库没有检出的检出里（同一提交的另一棵工作树，没有子模块）跑新的模块和 `tests.test_neural_ids.py`：`Ran 25 tests in 2.532s`，`OK (skipped=6)`；25 个用例里跳过 6 个（新模块里要模型库的 5 个，`tests/test_neural_ids.py` 里读归档检查点的 1 个，都说是因为模型库不在），通过 19 个。
  - 神经网络那一组 14 个模块：`Ran 163 tests in 219.042s`；ruff（F、E9）All checks passed!。
  - 门禁在这条分支上跑了四次，以上是第四次的数。第一次（`d9cfd99`）全套进程中止（退出码 134），就是上面顺带修的那一处；中止把汇总带走了，里面还有一条失败的用例当时没有看见（`tests/test_engine_rng.py` 的清单里没有 `net_model`）。第二次（`b09498d`）定时器修了以后全套跑到结束：`Ran 1757 tests in 1251.190s FAILED (failures=1, skipped=3)`，失败的只有那一条，清单里补上了。第三次起跑两分钟我自己停了：#98 在这期间合入了，这一个 PR 的编号改成 #99，分支挪到新的 `master` 上（只多了文档）。第四次是上面的数。
  - 两个客户端里看过的。网页（无头 Chromium，对着从这一棵树起的服务器）：对手列表是 ['genius', 'smart', 'alpha', 'random', 'net']，Net 的下面有说明；快捷区的标签是“对手 Net（默认 Genius）”；从页面开始的一局发出的帧里是 `"ai_level":"net"`，这一局照页面的提示点了 13 次，打到第 11 回合结束（战报的最后几行里有“Satoshi lost!”；这一局里收到 `game` 消息 51 条）；390×844 下页面没有横向溢出（0 像素）。桌面（离屏）：对战设置对话框和大厅的对战中心是同一份列表，说明折成两行。
### #98 — Stage 5 plan: the rule layer as registered handlers; twenty problems met while reading the rules recorded, none fixed

> **架构重构阶段 5（数据驱动的规则层）的方案，只改文档。** [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 第 4.4 节和第 7 节写了阶段 5 要做成什么；这份方案写照 `master` `2475423` 的代码怎么分批做过去、每一批怎么证明没有改坏。只有方案，还没有落成代码：第一批 5a（护栏）等这份方案合入之后开。写方案要通读规则代码，通读时见到的二十个问题记进了待修清单第 174–193 条，一条也没有修。

> - **方案**（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)）。做什么：把规则从“写在几个大文件里的按名字比较”改成“登记在表里的处理函数”，对局的过程和结果不变，再用这些处理函数一条一条关掉待修清单里的规则问题。第 2 节是今天的代码：规则在哪八个文件里、清单数出来的按名字比较的地方、一招怎么结算、`damage` 和回合末的次序、随机数的抽取顺序、守着这些的测试和语料（行数、项数都是脚本从代码里数出来的）。第 3 节是设计：登记表 `engine/hooks.py`、23 个钩子点（提案写的是 13 个，照清单今天要在 23 处问）、通用效果 `engine/effects/`、`data/dex.py` 和三张表、统一的时长、三项自检和覆盖报告；状态的表示法、接口和性能不变。第 4 节分九批——5a 护栏、5b 场地状态、5c 异常和回合内状态、5d 特性（七个 PR）、5e 道具、5f 变化招式、5g 攻击招式、5h 收口——每一批都是 L3，结构批次语料 0 differ、差异白名单是空的，待修清单里的条目在结构 PR 里一条也不关；规则修复另开 PR，每个要带七样（场景测试、声明的差异、新基线、AI 的校准、改钉着旧行为的用例、清单和日志、告诉训练那条线），清单里规则类的 91 条各在哪一组。第 5 到 8 节：每一批的等价证据、先后和并行、风险、不在这一阶段里的。
> - **待修清单第 174–193 条**（[`PENDING_ISSUES.md`](PENDING_ISSUES.md)；一条崩溃、十七条规则错误、一条接口、一条文档）：Speed Boost 带着替身时回合末崩（174）；Air Balloon 从不起作用（175）；重力之下地面系招式打不到人（176）；电气地形让不接地的宝可梦不会睡着（177）；Mind Blown 的使用者总是倒下（178）；Morning Sun 不回血（179）；打倒对方的那一下吸取只回 1 点、反伤只有 1 点（180）；逃出包带、红牌被变化招式打中也会发动（181）；变色把宝可梦变成 `NoAttr`（182）；大根须让自我回复也多回 30%（183）；魔法防守之下寄生种子仍让种下的一方回 1 点（184）；被同命带走的宝可梦还会“发动”Moxie 一类（185）；另外十二个特性没有任何处理（186）；三个招式名在数据表里没有对应的招式（187）；带句点、撇号的物种建不出宝可梦（188）；一层墙和极光幕叠成四分之一（189）；击中要害照样被墙减半（190）；Crafty Shield 什么变化招式也挡不住（191）；Magnet Rise 永远不结束（192）；验收文档两处过时（193）。每一条都回代码核过：十八条在对局里照条目里的命令跑出来过，第 186、193 条是读代码、读文档并跑了两条命令。另外给第 125 条（Spiky Shield 拼错）加了一段补记：`engine/ids.py` 里还有第三处 `'Spike Shield'`。各条在预置队伍里的套数是按 2026-12-11 的 500 套数的，写在总览表前面。
> - **跟着改的**：[`README.md`](README.md) 登记了这份方案，提案那一行指向它；[`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 的状态行和第 7 节清单里阶段 5 那一行指向它。
> - **等用户决定的三件**（方案的状态行里写着）：方案 1.2 节里我替用户定的几件默认做法（新旧两套不并存、状态的表示法不变、钩子点的粒度、性能的门槛等）要不要改；清单里崩溃类的九条（第 1、3、19–23、26、174 条）要不要在 5a 录新基线之前先修；这一阶段先关哪些规则问题。
> - **见到了、没有改的一处**：待修清单自己的——第 107 条的正文还在，总览表里却没有它那一行，正文里也没有“级别”“来源”两项（记下它的那一轮 #40 漏的）。补不补、归哪一类，等用户的话；方案第 10 节写着。
- **怎样确认（L0，只动文档）**：没有跑测试，没有改程序。方案里的链接指到的文件都在；方案里 24 处“文件:行号”都在各文件的行数之内；方案里按“第 N 条”引用的 37 个编号在待修清单里都有，方案自己引用的节号都在；规则修复的分组表照清单的总览表逐条对过（91 条各在一组，只有第 3 条在两组）。没有验证的：语料在 `2475423` 上还没有重新核过（#95 合入之后没有跑过 `verify`，5a 的第一件事）；方案里标了“读代码”的几处只读了没有跑。

### #97 — Stage 4 closed: #96 is merged; the record of 4j corrected

**阶段 4 的收尾，只改文档。** #96（4j，阶段 4 的最后一批）2026-12-11 11:07 由用户合入为 `master` `1ea2af9`，树和 `8df32ec` 的相同；阶段 4 的十一批（#77、#79、#80、#82、#83、#87、#88、#89、#93、#94、#96）到此都已合入。用户合入 #96 之前有没有开着动画看一局、联机打一局，没有说。

- **跟着改的**：[`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的状态行、4j 一节开头的说明、4j 的验收清单和第 9 节的那一行、第 10 节 4j 记录的标题和“留给后面的批次”“没有验的”两条；[`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 开头的状态行和第 7 节清单里阶段 4 那一行（勾上）；[`MILESTONES.md`](MILESTONES.md) 阶段 4 那一条的 PR 一行和“还差什么”。
- **第 10 节 4j 的记录更正三处**（给这一轮的证据写 README 时对着日志查出来的，#96 开出来一个小时之后；改过的提交还没有推上去 #96 就合入了，所以在这里改）。一，预算那一段：首次验证没有过的 13 次是 12 条用例（网页联机那一条两回都没有过），`tests/test_play.py` 里 5 条的期望是手推的，另一条是认输那条等的时刻不对——原来写成 6 条，各项加起来成了 14。二，“记录在哪”补上全套留下的回放、验收服务器的探针和第一次的量法。三，加了一行验收服务器的探针：交出去之前看过三回，20 项全过；第一版先读完一个页面再读另一个，量到的是读的时刻，另一个页面的三项没有过，改成每个页面一条线程才对。
- **怎样确认（L0，只动文档）**：没有跑测试，没有改程序；改过的链接指到的文件都在。
### #96 — Stage 4, batch 4j: the pace is the seat's own; the engine's thread waits for no window

**重构阶段 4 的第十一批（4j，节奏，阶段 4 的最后一批）。** 这一批以前，界面上两条消息之间的间隔是引擎的线程替它等的：`BattleLog.add` 每发一条睡 0.2 秒，开着动画时一拍发出去以后等到座位说放完了或者超时才走下一步——界面重画一帧的快慢要引擎来等，一局 85% 到 90% 的时间引擎的线程都这样占着。现在引擎一口气走完一步，座位那头的播放队列按自己的速度放。**`master` 上的一个提交**（做的时候叠在 #94 上；#93、#94 合入之后挪到了新的 `master` `ade56cf` 上，树没有变，见方案第 10 节）。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 3.7 节和 4j 一节，做出来的样子和验收的结果在第 10 节。

- **日志不再等**（`main/log.py`、`main/beats.py`）：`BattleLog.add` 记下事件、交给对局发出去、让会话看一眼（认输的边界不变），就回引擎。节拍还是 `Director` 凑的、照旧发；`presented`、`_wait`、`_Beats.shown` 删了，`flush` 只发不等，`Game.force_end` 不再叫醒日志。`latency` 留在日志上，意思改成“这一局座位的节奏”（一行显示多久）。
- **播放队列**（新文件 `session/play.py` 的 `PlayQueue`）：对局告诉一个座位的每一条消息，进队列的那一刻复制下来（深拷贝：状态里有引擎自己的列表），按座位自己的速度一条一条放——一行 0.2 秒；一拍放出去，下一条等座位说放完了才放，最多等这一拍的长度加 1 秒；问座位的那一条后面没有东西时队列空着，有了（对局没有等它答就结束了）就连着放。上限 64 条：满了把最后一个问之后等着的那几条并成一次放（战报一行不少、按次序，动画跳过），问和终局不并、不丢。`drain()`、`beats(on)`、`clear()`、`close()`。`Ticker` 是替没有事件循环的地方（网页服务器）计时的线程。
- **三个用队列的地方。** 桌面窗口：`Client` 一个队列，在窗口的线程上放；`presented()` 现在告诉队列；断线先把手里的一次放完再清窗口；窗口关了队列就关；重赛清掉；`Client_UI.send_log` 和 `add_signal` 没有使用方了，删掉。网页的人机对战：`LocalBattle` 一个队列和一条 `Ticker`，入队的是这条消息的 JSON。网页的联机：`OnlineLink` 一个队列和一条 `Ticker`，对局的消息隔 0.2 秒，其余的（`text`、`closed`）马上。页面的脚本一行不改。联机服务器本身不改。
- **答案从座位看到那一问起才算**（`session/human.py` 的 `Mailbox`、`session/session.py` 的 `ask_shown`）：引擎走在了界面前面。有队列的座位由放的那一头在放出这一条之前告诉会话，从那一刻起它的答案才算；放出来之前交来的既不算也不留。界面上本来就点不了。
- **收尾**（`Session._wind_up`）：认输、中止、取消、崩溃的时候，座位手里握着的一次放完；分出胜负的那一种照常放完。
- **声明的差异**（七条，方案 4j 一节，每一条都有用例）：引擎的线程不再等界面；一步的消息一下子都到了座位这一头，界面按自己的速度放；问在放出来之前交的答案不算；开局的三行隔一个间隔（原来一起发）；认输、中止、取消是这一步剩下的、认输那一行、结束连成一次，崩溃是这一步剩下的一次放完、结束跟在后面，界面还在放一步的时候交进来的认输，这一步的战报全部都会发；联机的帧不在服务器上隔 0.2 秒了，远端的窗口自己隔，断线回来补到的那些也按间隔放，旧客户端连新服务器时一帧一停顿没有了；终端的 AI 对 AI、冒烟和竞技场不再有 0.2 秒的停顿。看的人这一头的间隔没有变：不开动画“一步放完到下一条消息”还是 0.2 秒，开着动画还是一拍的长度。
- **用例。** 新的 `tests/test_play.py`（30 条：队列的间隔、上限、并、排空、清空、关闭、放过之后抛异常，`Ticker`，邮箱，经会话打的一局——引擎走在前头、答案从问放出来起才算、放一步的时候认输一次放完、不是分出胜负的结束才排空、拍等到座位说放完了）。`tests/test_ui_fx.py`（桌面窗口经真的 `Client` 和它的队列放的 10 条：在窗口的线程上按间隔放、放的是拷贝、一拍等 `presented`、动画关掉、断线先放完、服务器的帧排着队、问放出来才告诉会话、没有窗口的客户端、窗口关了、重赛）。`tests/test_web_server.py`（页面的两条通道 6 条）。`tests/test_beats.py`（日志不再睡、不再等，3 条新的；题目随这一批不在的 3 条删了，前后都是 25 条）。`tests/test_server_session.py`（服务器的认输落在一整步之后，替换掉题目已经不在的 `WithThePausesOfAServer`）。`tests/test_ui_client.py`、`tests/test_ui_lobby.py`（等问放出来再读）。
- **怎样确认（L3，Python 3.12.3；最后的树）：**
  - 定向的 29 个模块（凡是导入改动文件的都在内）：见方案第 10 节；29 个模块最后一次整个跑是门禁的全套。
  - 变异检查 51 对，51 对都有用例失败（`session/play.py` 20 对、`main/client.py` 11 对、`main/web_server.py` 8 对、`session/session.py` 5 对、`session/human.py` 3 对、`main/log.py` 2 对、`session/match.py` 和 `main/client_ui.py` 各 1 对），每个文件逐字节放了回去。三对撤了，都是等价的（理由在方案第 10 节）。四对第一次放进去没有查出来，是用例写得不够，补了再放进去都查出来。
  - 同一局前后相同：三个种子各一局经真的网页通道打到结束，改动之前和这一批的战报逐行相同。
  - 延迟（不作门槛；三个种子各 15 步，前后是同样三局）：不开动画，引擎的线程一步被占住的中位数 1,007 毫秒降到 3.4 毫秒；开着动画 1,705 毫秒降到 1.3 毫秒。“一步放完到下一条消息”：不开动画 201.1 对 200.2 毫秒，开着动画 1.2 对 0.6 毫秒。交了答案到这一步的第一条消息多了三四毫秒（它现在经过队列和计时线程）。
  - 五条冒烟（1a、1b、2a、2b、3）通过：退出码都是 0，超时 0 个，一共 37 秒（冒烟 3 的终端 AI 对 AI 不再有 0.2 秒的停顿，不到 1 秒就跑完）。
  - 30 份基线记录的退出码都是 0：引擎、竞技场、策略 AI 的 23 份逐局相同；`ui`、`ui-animate` 各 9 个样本、`pve`、`pve-animate` 各 7 个样本逐条相同；第 1 版的线上记录 9 个样本里 8 个逐条相同、1 个只差 #89 声明的差异，0 个不同；第 2 版的线上记录两份各 9 个样本逐条相同（713 秒）。
  - 两个界面的 dump 对 `8505f45` 上重录的基线：不开动画，桌面 4633 条、网页 4633 条；开着动画，桌面 2574 条、网页 2574 条：都是 0 条不同。桌面对网页，登记的字段不比：不开动画 0 条；开着动画 2574 条里 9 条，都是待修第 152 条说的那一处，`--no-beats` 之后 0 条。每回 50 次运行都退出 0（2,748 秒）。
  - 全套 `python -m unittest discover -s tests -t .`，带着 `POKE_WEB`：1739 个里通过 1738 个、跳过 1 个、失败 0 个、错误 0 个，644.966 秒。跳过的是 `tests/test_neural_ids.py` 里要不在 git 里的归档模型的那一条。
  - ruff（第 145 条的那一组选择）：这一批改动的 22 个 Python 文件，`3a96bd2` 上 43 条、这一批之后 43 条，两个新文件 0 条，没有新的发现。
- **待修清单**：删第 159 条（关掉一局开着动画的窗口时关窗口的线程被拖住 1.2 秒——它等的那个等待随这一批不在了：无头的桌面窗口里量过，一拍正在放的时候关，2,464 和 1,208 毫秒变成 1 和 2 毫秒）；删第 164 条（大厅的测试偶发整个进程中止：窗口销毁以后排着队的一行战报还是送到了它的槽里——它说的那一行（`add_signal` 上的 lambda）随这一批删了，现在消息只在窗口自己的线程上从队列里发出，窗口关掉的第一件事是关这个队列；它本来只在负载 300 以上偶发，没有靠多跑来验证）；第 133 条记一行进展（这一遍门禁的全套跑完，`replays/` 下还是多五个 `.pbr.gz`，根目录多一个 `log.txt`）。

### #95 — ai/neural: a shadow seat -- the network plays and the strategy AI at its seat answers every decision

**训练用的量具：影子座位（`ShadowedPlayer`）。** 网络照常出招、打完整局；座位旁边坐着一份策略 AI（`SmartAI`），它的记忆和这个座位的一样——每个回合过后告诉它网络走了哪一步，它就当作自己走的；网络每做一次决策，都问它的一份副本“你在这里会怎么做”，把它当时的候选动作和各自的评分、它对自己选的那一步的估值、它选的动作记下来，当“网络自己走到的地方、教师怎么看”的标签。对局本身和没有它的时候一模一样：问题都问副本，真的对局不碰；模块的随机数发生器用完放回原处。座位写成 `shadow:<检查点>`，在 `ai/neural/record.py` 读 `net:<检查点>` 的地方读。细节见 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 23 节。

- **为什么。** 网络是在教师走出来的局面上教的；它自己上场，走进的是自己（连同自己的错）走出来的局面，没有谁说过教师怎么看这些局面。训练方案第 5 步（7.4 节）先量的就是这一件事。用它的探针（仓库之外，2026-12-09，4 倍数据的五个模型）量到纠错（DAgger）对症的那一部分不到预先写下的线：和教师一致的比例差 2.0 个点，95% 区间 −3.0 到 −1.0。轮次不在这个 PR 里，这里只有量具。
- **用法。** `shadowed_game(job)` / `shadowed_quietly(job)`，`job` 同 `ai.neural.record.play_game`；读结果用 `notes_of(record)`，`[(决策类型, 网络的动作, 候选和评分, 价值, 教师选的)]`，每个决策一条。
- **记录里多了什么。** `record['shadow'][pid]`：`samples`、`errors`、`seconds`、`notes`，座位每次决策一条 `[候选和评分, 价值, 教师选的]`，和 `record['labels'][pid]` 一一对应。教师的查询失败时 `pick` 是 `None`：计入 `errors`，只丢这一条标签，对局照打。
- **声明的差异**：`build_seat` 认得第三种座位写法，只此一处。其余的座位（`net:`、各个内置选手）走原来的路，下面的四份语料逐局相同。
- **用例。** `tests/test_rl_shadow.py`，8 条（它们真打几十局；没有 torch 时要网络的那 4 条跳过）：
  1. 同一局带不带教师逐局相同——胜者、过程、两边各自做了什么、想了什么；两个座位都带也一样。
  2. 把一局教师自己打的录下来，让座位照着教师的动作走一遍，旁边的教师给出的候选、评分、价值、选的动作（选首发、倒下后的补位、回合内被强制的换人都在内）和当时记下来的逐个相同；打完以后模块里不留玩家。
  3. 每个决策一条记录、教师选的在候选里、候选最好的在前；教师的查询失败只丢那一条标签，对局照打；没有影子座位的对局被拒绝。
- **怎样确认（L2，Python 3.12.3；门禁跑的是树 `1bdeb39`，最后的树在 `master 2e64ec7` 上，同它只差 #97 的四个文档和本条）：**
  - 这一支开着的时候 `master` 往前走了三回（#94、#96、#97 合入），每回都把它挪到新的 `master` 上。前两回带代码：冲突只在 `CLAUDE.md` 的一行和本文件（都是文字），门禁整个重跑——`910e34d` 上全套 1656 个、620.256 秒，神经网络那一组 149.338 秒（机器空着）；`ade56cf` 上 1701 个、656.807 秒，那一组 162.126 秒。第三回（#97）只改了四个文档（本文件、`docs/MILESTONES.md`、`docs/plans/ARCHITECTURE_PROPOSAL.md`、`docs/plans/STAGE4_SESSION.md`），挪过去没有冲突。**第三遍之后门禁没有再整个重跑**，照的是 `docs/agent_docs/DELIVERY.md` 第 7 节和 `ACCEPTANCE.md` 第 4 节（没受影响的证据可以复用，写下依据）：挪过去之后的树 `e741bbc` 同第三遍跑的树 `1bdeb39` 比，`docs/` 之外 0 个文件不同（`git diff`），测试里没有哪一条读这四个文档。在 `e741bbc` 上另外跑了一遍：提到 `docs/` 或其中文档的 17 个测试模块和本支自己的 `tests.test_rl_shadow`——761 个里通过 758 个、跳过 3 个（`PageDumpTests`，要一台在服务的网页）、失败 0 个、错误 0 个，378.360 秒；ruff 没有发现。记录在仓库之外（`pr_shadow/gate4/`）。下面是第三遍门禁的数。
  - 新的用例放在 `1ea2af9` 的干净导出里（把新的测试文件拷进去）：`tests.test_rl_shadow` 导入不了（那里没有 `ai.neural.shadow`）——1 个错误、0 个通过。
  - 语料，改前（在那个导出里）对改后（在工作树里），按局号比；允许的差异在比对之前写下，是空的（哪份语料都没有影子座位）：随机对随机 2,000 局、138,997 个决策点；`AlphaPlayer` 对 `AlphaPlayer` 2,000 局、110,568 个；两个结构化网络（`t600_structured_s0` 对 `t600_structured_s1`，第 3 步的检查点）300 局、24,222 个；一个结构化网络对 `AlphaPlayer` 300 局、15,789 个：各 0 条不同。
  - 冒烟 1a、1b、2a、2b 通过（1b 的那 1 个 `timeout` 是待修第 36 条的那一局）。
  - 全套 `python -Wignore -m unittest discover -s tests -t .`：1747 个里通过 1743 个、跳过 4 个、失败 0 个、错误 0 个，923.897 秒（机器的负载在 245 上下，别的任务在跑）。跳过的 4 个：`tests/test_neural_ids.py` 里要不在 git 里的归档模型的那一条（工作树里 `ai/models` 没有归档的检查点），和 `tests/test_ui_dump.py` 的 `PageDumpTests` 里要一台在服务的网页的 3 条（没有设 `POKE_WEB`）。
  - 神经网络那一组 `tests/test_rl_*.py`（13 个模块）：153 个全过，230.839 秒（同一阵负载）。`CLAUDE.md` 里写的“约 150 秒”取的是 `910e34d` 上机器空着的那一遍。
  - ruff（`--select F,E9`）查改动的 3 个 Python 文件：没有发现。
- **没有跑的**：冒烟 3（L2 要的是 1 和 2）；基线记录的核对（`tools/equivalence.py verify …`）——引擎、策略 AI、对局的流程都没有动；挪到 `2e64ec7` 上之后全套、语料和冒烟没有再跑（见上面“怎样确认”）。
- **待修清单**：新增第 173 条（价值头和策略一起训到底：留出对局上的误差在第 1 个 epoch 最低、之后个个 epoch 都更高，留下的那个价值头不比恒猜 0 好）。读第 5 步各模型的训练记录时见到，不在这一批的范围里，没有修。

### #94 — Stage 4, batch 4i: the file of a replay is the seat's message stream, one message a line in JSON after a header

**重构阶段 4 的第十批（4i，回放）。** 回放文件原来是把窗口积累的快照列表直接 `pickle.dump` 下来的（原待修清单第 74 条）：没有版本号，数据结构一变旧回放就打不开；别人给的文件里藏了什么，打开时就执行什么。现在是读得懂的文本：一个消息一行 JSON，第一行是头。**叠在 #93（4h）上，合并的次序是先 #93、后这一个。** 方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 3.6 节和 4i 一节。

- **格式**（新文件 `session/replay.py`）：第一行是头 `{"format":"pbe-replay","version":1,"seat":…,"program":…,"messages":N}`——格式的名字、版本、座位的名字（不知道就是 `null`）、存它的程序的版本（从 `.git/HEAD` 读，读不到是 `null`）、消息数；之后一个消息一行，就是这一座位的消息流（`state`、`log`、`action_required`，开着动画存的带 `beat`），别的字段不写。整个文件可以 gzip，是不是由头两个字节认（`1f 8b`），不看扩展名：`.pbr` 是不压缩的，`.pbr.gz` 是压缩的，**两个客户端存的都是 `.pbr.gz`**。先写 `<文件>.tmp`、写完了再改名，存不成的回放不留东西；gzip 里不带时间（`mtime=0`），同一份回放是同一串字节。
- **读不了的说原因**（都是 `ReplayError`，两个窗口各说一句，不抛异常）：不是这个格式的、别的格式名、这一版程序不读的版本、截断的（一行不是完整的 JSON，或者条数比头里说的少）、没有 `state` 的行、超过 64 MiB（解压后算）、值的总数超过 8,000,000。**旧格式的 `.pkl` 认得出来**（看协议 0 到 5 的头几个字节），说的是先用 `python tools/convert_replay.py <文件>` 转换。
- **存不成也说原因**：状态里有 `NaN` 或无穷大（`allow_nan=False`），或者有 JSON 写不了的东西（集合、字节、对象）。
- **程序不再读 pickle。** `main/client_ui.py` 和 `main/web_server.py` 里的 `ReplayUnpickler` 都删了。`tools/convert_replay.py`（新）是唯一读 pickle 的地方，只对自己的旧文件用：读的时候不加载任何类、不认持久化引用（文件里要一个类就拒绝，什么都不执行），先数值的总数，每个快照只取一个消息有的四个字段；新文件默认放在旧文件旁边（`x.pkl` 变成 `x.pbr.gz`），已经有了的不覆盖，除非 `--force`；`--seat` 写座位的名字；头里的 `program` 写 `converted from <旧文件名>`。
- **两个接口的请求几乎不变**：`/api/replay/save` 收的还是 JSON 的快照（服务器写成文件；请求里可以多带一个 `seat`，是座位的名字，写进文件的头里），`/api/replay/open` 收的还是文件本身（`.pbr` 或 `.pbr.gz`）。存下来的名字是 `replays/battle_<时间>.pbr.gz`。页面的选文件框写着新格式，也认 `.pkl`（选了它，页面说去转换）。
- **声明的差异**：新存的回放是新格式、新的扩展名；旧的 `.pkl` 两个客户端都不再打开，要先用脚本转换一次，窗口说明原因。别的不变：同一份回放转换前后，视图模型在 165 帧上都相同，桌面的回放窗口 165 个快照的读数都相同（对的是改动之前的那棵树存下来的结果）。
- **文件大小**：原来两个客户端存的 `.pkl` 不压缩，一局 165 条消息的回放 1,002,177 字节；现在的 `.pbr.gz` 是 43,450 到 43,454 字节（磁盘上小了，约 23 倍）。新格式不压缩的 `.pbr` 是 2,824,300 字节，比 pickle 大（pickle 把重复的对象只存一次）；和“自己 gzip 过的旧 pickle”（19,326 字节）比，`.pbr.gz` 是它的 2.25 倍。
- **用例。** 新的 `tests/test_replay.py`（41 条，三份夹具：旧格式的自动保存、转换后的文件、改动之前那棵树算出的视图模型和窗口读数）：文件怎么写、怎么读、什么读不了、什么存不了、`program` 怎么读、转换脚本；旧回放转换前后视图模型在 165 帧上相同；桌面回放窗口 165 个快照的读数相同；12 局播种的对局 2,564 个状态写了读回来相同。`tests/test_web_server.py`：两个接口带着座位、什么被拒绝、一个手造的 pickle 不被执行。`tests/test_ui_client.py`：打开回放的几种结果、存下来的文件带着座位的名字。`tests/test_web_client_js.py`：页面的两个接口、窗口存回放、选文件框。
- **怎样确认（L3，Python 3.12.3；最后的树）：**
  - 定向的 14 个模块（凡是导入改动文件的都在内）：最后一遍 577 个全过，没有跳过的。
  - 变异检查 52 对，52 对都有用例失败（`session/replay.py` 27 对、`main/web_server.py` 5 对、`main/client_ui.py` 5 对、`tools/convert_replay.py` 8 对、页面脚本 7 对），每个文件逐字节放了回去。两对第一次放进去的时候没有查出来：选文件框里没选文件就按 Open（一条已有的用例加了断言）；`read` 向文件要多少字节（一条新写的用例——这一对在说出来的话上是等价的，上限在 `loads` 里也守着，差的只是先读进来多少）。再放进去都查出来。
  - 五条冒烟（1a、1b、2a、2b、3）通过。
  - 30 份基线记录的退出码都是 0：引擎、竞技场、策略 AI 的 23 份逐局相同；`ui`、`ui-animate` 各 9 个样本、`pve`、`pve-animate` 各 7 个样本逐条相同；第 1 版的线上记录 9 个样本里 8 个逐条相同、1 个只差 #89 声明的差异，0 个不同；第 2 版的线上记录两份各 9 个样本逐条相同。`tools/wire.py` 没有改。
  - 全套 `python -m unittest discover -s tests -t .`，带着 `POKE_WEB`：1693 个里通过 1692 个、跳过 1 个、失败 0 个、错误 0 个，584.332 秒。跳过的是 `tests/test_neural_ids.py` 里要不在 git 里的归档模型的那一条。
  - 真的页面上（无头 Chromium）从大厅的“回放”打开一份新格式的回放：选文件框写着 Pokemon battle replay (*.pbr, *.pbr.gz)，认 .pbr、.pbr.gz 和 .pkl；没选文件就按 Open，框不关；Cancel 关掉，不开窗口。选夹具那一份（`tests/replay_new_format.pbr.gz`，165 条消息）：回放窗口开在大厅的回放页上，放到第 6 条时是 Round 1、Replay · Round 1，招式都不亮；放完是 Round 38、Replay finished，战报 392 行，最后是 Latias-Mega fainted!、Satoshi lost!。回放放完还在页面上的时候，再按导航的“回放”选一份旧格式的（不压缩的 `.pkl` 和 gzip 过的各试一次）：页面说 Could not read file: This file is a replay of the old format (a pickle, .pkl). Convert it first with "python tools/convert_replay.py <the file>"; the converted file opens.，页面上原来那一份照旧；选一个不是回放的文本文件：页面说 this is no replay of this format: its first line is not whole JSON (Expecting value: line 1 column 1 (char 0))。
  - ruff（第 145 条的那一组选择）：这一批改动的 9 个 Python 文件，`b93364a` 上 25 条、这一批之后 25 条（`main/client_ui.py` 22 条，`tests/test_ui_lobby.py`、`tests/test_web_client_js.py`、`tests/test_web_server.py` 各 1 条），没有新的发现。
  - 两个界面的 dump 这一批没有重跑（这一批不改窗口显示的东西；理由在方案第 10 节 4i 的记录里）。
- **待修清单**：删第 74 条（原编号）；第 94 条、第 133 条各记一行进展。

### #93 — Stage 4, batch 4h: the page renders the same view model as the desktop window

**重构阶段 4 的第九批（4h，网页用同一份视图模型）。** 桌面窗口自 4f-2（#88）起把"一条消息里每个控件该显示什么"交给 `ui/presenter.py` 的展示器算成视图模型；网页的窗口到这一批为止还是自己在浏览器里从状态算（`web/format.js` 是 `ui/format.py` 的移植，改一处要看另外几处）。现在服务器算、页面只设：同一条消息，两个窗口显示的一样，措辞和规则只有一份。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4h 一节，动代码之前定下的细目在那一节里。

- **服务器**（`main/web_server.py` 的 `PageView`）：两条通道（`/ws/pve` 的 `LocalBattle`、`/ws/online` 的 `OnlineLink`）上各挂一个——桌面窗口的展示器，加上窗口的那份记忆（页面被问了哪一问，答了或者另一局开始才清；这一座位的名字）。发给页面的 `game` 消息照旧带 `state`、`log`、`action_required`（开着动画时带 `beat`；页面存的回放快照还是这些），另带 `view`（这一条消息的视图模型，和桌面窗口同一条消息算出来的一样）、`prompts`（答出去以后、回放的时候、回放放完的时候提示语各是什么）、开着动画时 `cues`（一拍之中窗口会被设到的那些状态的视图模型，和这一拍的提示点一一对应；哪些提示点会设窗口是 `ui/fx_plan.py` 的 `cue_states`，原来是页面播放器自己的规矩，照旧，只差待修第 152 条那一处）。状态算不出视图模型的消息照原来的样子发，不带这三样，原因写进服务器的日志。
- **回放**：视图模型带着回放的标志由服务器算。新接口 `POST /api/replay/views`（只算不存）；`/api/replay/open` 在快照之外多答 `views`、`prompts`、`cues`。回放文件的格式这一批没有动（4i 的事）。
- **页面**（`web/battle.js`、`web/net.js`、`web/fx.js`、`web/app.js`、`web/format.js`）：`apply(view, prompts)` 是桌面 `Client_UI.apply` 的移植；`update(state, action_required)`、`_stateAt`、`_update_conditions`、`_prompt_phase` 和每一处从状态算文字的删掉。页面自己留着的：血条的状态机，场上那一只"刚换上来""刚倒下"两个标记（一拍中途被打断的时候，服务器不知道这一拍放到了哪里），提示语的样子，手机布局的字号和几何。`web/format.js` 只剩 `fx.js` 和`app.js` 还用的几样。
- **`/api/config`**：多 `cleared_prompt`（窗口刚开、清空窗口的时候那一句提示，联机和人机各一），少 `upper_stat`、`weather_names`（读它们的只有搬走的函数）。
- **窗口刚开时的提示语。** 页面开出来、还没有收到消息的时候就写上那一句（联机是 Waiting for a match…）。这一批以前页面每次重新排版的时候自己算提示语，第一句就是这么来的；字改成随配置来了以后，门禁的 dump 查出联机的窗口刚开出来时那一行是空的，改在这里：窗口开出来以后（`init_ui` 之后）就设上，有用例守着。
- **声明的差异**：显示上没有。回放的两处：一份算不出视图模型的快照，`/api/replay/views` 和 `/api/replay/open` 答 400、说明原因（原来页面在浏览器里回放到那一帧时停住）；窗口上按 Replay 开始的回放先向服务器要视图模型，等着的那一会儿 Replay 按钮是灰的，要不到就说明原因，窗口照旧。
- **用例。** `tests/test_web_server.py`：`PageViewTests`（6 条：服务器交给页面的视图模型和 `Presenter.feed` 逐字段相同——`me`、答了以后不再被问、另一局开始时重置；回放接口给的 `views`、`prompts`、`cues` 和带着回放标志的 `feed` 相同；两条通道经真的对局）。`tests/test_ui_presenter.py`：`Presenter.prompts`；页面那份移植（`web/format.js` 的纯函数）原来的对账用例并到这里，输入输出留成夹具 `tests/wording_cases.json.gz`（新工具 `tools/wording_fixture.py` 生成）。`tests/test_ui_fx.py`、`tests/test_ui_fx_plan.py`：`cue_states` 拿桌面的播放器实测对照，页面 `_stateAt` 的 201 个答案留成夹具，节拍的提示点在 1、2、4 倍速上次序和条数一样也成了用例。`tests/test_web_client_js.py`：页面的客户端和播放器跟着新的消息改，移植的那些用例随移植走了。`tests/test_ui_dump.py`：答过之后的页面、另一局开始的时候页面被问什么，和两条联机消息流开头那一条记录的提示语。
- **怎样确认（L3，Python 3.12.3；最后的树）：**
  - 两个界面的 dump 对 `8505f45` 上重录的基线：不开动画，桌面 4633 条、网页 4633 条；开着动画，桌面 2574 条、网页 2574 条：都是 0 条不同。桌面对网页，登记的字段不比：不开动画 0 条；开着动画 2574 条里 9 条，都是待修第 152 条说的那一处，`--no-beats` 之后 0 条。每回 50 次运行都退出 0。
  - 定向的 14 个模块（凡是导入改动文件的都在内，两个界面工具的替身也在内）：最后一遍 559 个全过，没有跳过的（页面的 dump 用例对着一台在服务的网页跑）。
  - 变异检查 28 对，28 对都有用例失败（`main/web_server.py` 17 对：服务器上挂展示器的那一处 12 对、回放的视图模型 4 对、`cleared_prompt` 1 对；`ui/presenter.py` 的 `prompts` 4 对；`ui/fx_plan.py` 的 `cue_states` 4 对；对账工具 3 对），每个文件逐字节放了回去。另有一对撤了：把节拍按 4 倍速排而不是 1 倍速——提示点在 1、2、4 倍速上次序和条数都一样，这一对等于没改，它靠的那条性质写成了用例（`tests/test_ui_fx_plan.py`）。
  - 五条冒烟（1a、1b、2a、2b、3）通过。
  - 30 份基线记录的退出码都是 0：引擎、竞技场、策略 AI 的 23 份逐局相同；`ui`、`ui-animate` 各 9 个样本、`pve`、`pve-animate` 各 7 个样本逐条相同；第 1 版的线上记录 9 个样本里 8 个逐条相同、1 个只差 #89 声明的差异，0 个不同；第 2 版的线上记录两份各 9 个样本逐条相同。`tools/wire.py` 没有改。
  - 全套 `python -m unittest discover -s tests -t .`，带着 `POKE_WEB`：1648 个里通过 1647 个、跳过 1 个、失败 0 个、错误 0 个，590.700 秒。跳过的是 `tests/test_neural_ids.py` 里要不在 git 里的归档模型的那一条。
  - 手机的三种尺寸（390×844、360×640、844×390）在无头 Chromium 的触屏模拟里各量一次、各看一张截图：三个尺寸都没有横向滚动条，文档的宽就是屏幕的宽；390×844 上窗口里不用滚，360×640 上窗口里面向下滚 108 像素，844×390 上向下滚 102 像素。真机没有看。
  - ruff（第 145 条的那一组选择）：这一批改动的 12 个 Python 文件，`master` 11 条、这一批之后 11 条，没有新的发现。（`tests/test_ui_fx.py` 5 条、`tests/test_ui_fx_plan.py` 3 条、`tests/test_web_client_js.py`、`tests/test_web_server.py`、`tools/ui_dump.py` 各 1 条）。
- **待修清单**：新增第 171 条（`tools/ui_dump.py` 的 `cmd_run` 导入了 `tempfile` 而没有用到）、第 172 条（大厅的测试偶发整个进程中止：登录对话框没有来的时候，测试在定时器的槽里断言）。都是做这一批时见到的，没有修。

## 2026-12-10

### #92 — Fix: a client that comes back after it answered is not asked again, on the wire and in both windows

**修复 #89 合入之后查出的一个缺陷**（2026-12-10 15:50 读代码准备 4h 时见到，在真的页面里复现）。甲出了招、乙还没出的时候，甲刷新页面、用同一个名字回到这一局：页面又显示 "Choose a move or switch"，招式按钮亮着，好像还没出过招。点一下，那一下出不了手；对局本身没有错。原因有两层，都改在服务器和两个窗口里，各有用例守着（改动前失败）：

- **服务器：答过的 `request` 帧不再补发。** 回来的客户端先收到补发。登录帧带着它处理到的序号的，只补之后的；刷新过的页面、重开的桌面客户端什么都记不得，补的是这一座位留在缓冲里的全部帧。原来原样都补，其中有它答过的那一问的 `request` 帧。窗口的规矩是"消息里的 `action_required` 是空，就沿用上一次被问的那一问"，而 `resume` 告诉答过的一方"等对方"的那条消息正是空的，那一问就这样留了下来。现在 `Outgoing` 记着每一帧 `request` 的序号和它那一问的编号，`since(seq, ask)` 只补这一座位现在被问、并且它还没有答的那一问；是哪一问，由 `waited_for` 从 `resume` 帧上读出来，`verify_client` 先算出 `resume` 帧、再补发。客户端不用动：同一个进程里断线再连的桌面客户端补的只是之后的帧，本来就不受影响；`tools/wire.py` 的客户端是这一种，它录的记录在修复前后相同。
- **两个窗口："被问"是有打开的提问。** 只改服务器，提示语对了（"Waiting for the opponent…"），按钮还亮着。`ui/presenter.py` 和 `web/battle.js` 都把"`action_required` 不是 None（页面上是 null）"当作被问，而窗口的初值是 `False`（页面上是 `false`）：一个从没被问过的窗口，只要状态里的掩码允许，招式、Mega/Z 和换人位就亮着。答过之后刷新回来的页面收到的头几条消息里没有提问，它正是这样一个从没被问过的窗口。现在两处的 `asked` 只在有提问的时候为真。
- **声明的差异，两条：**
  1. 回来的客户端收到的补发里，没有它答过的 `request` 帧（原来有，窗口被重问）。它正在被问、还没有答的那一问照旧在补发里，`resume` 不重复。
  2. 没有被问的窗口什么都不亮。连带的一处：每一局开头的三条消息（开局那一行、两行队伍）期间，换人的六个位置原来就亮着——游戏还没有问首发，那时点位出不了手；现在等首发那一问到了才亮。这是初值造成的：重赛的开局（`flush_ui` 之后是 None）原来就不亮。
- **用例。** 新的 8 条：`tests/test_net_protocol.py` 两条（`waited_for` 读出是哪一问；`since` 只补在等的那一问）、`tests/test_server.py` 一条（用替身的服务器：补发里只有还在等的那一问的 `request` 帧，答过的、没有被问的都不补）、`tests/test_server_session.py` 两条（经真的服务器：答过之后作为新客户端回来的，收到的消息里没有提问；对局进行中答过一招回来的，把消息喂给桌面窗口，提示语是等对方，招式、Mega/Z 和换人位都不亮）、`tests/test_ui_presenter.py` 一条、`tests/test_ui_dump.py` 两条（桌面窗口和页面各一条：从没被问过的窗口，在一条不提问的消息上什么都不亮；页面那一条要有在服务的网页才跑）。改的 4 条：`test_one_that_missed_the_ask_itself` 的后半（页面答过之后回来的那一段）、`test_one_that_comes_back_as_another_client_is_given_all_that_was_kept`（没有答的那一问照旧补）、`TheFixtures` 和 `TheWindow`（见下一条）。
- **4f-2 的夹具。** `tests/presenter_*.json.gz` 是展示器之前的窗口读了每一条消息之后的控件，其中每一局开头的三条消息里换人位是亮的（上面差异的第 2 条）。`TheFixtures` 和 `TheWindow` 两条用例为这一处加了精确的豁免（`not_lit_before_the_lead_asked`、`as_declared`）：只在老窗口的 `action_required` 是 `False` 的消息上，只放"换人位能不能点"这一项，并且数着——五个样本一共 15 行、90 个读数，多一处、少一处都失败。
- **两个界面的 dump。** 对 4a 的基线（`158a40f` 上录的）：每个客户端 75 条记录不同（25 条流各前三条消息），450 个读数全是换人位能不能点，逐个叶子核过（仓库外的脚本）；此外 0 条。合入之后要在新的 `master` 上重录一份，给后面的批次当基线。
- **怎样确认（L2，Python 3.12.3；最后的树）：**
  - 分两段跑的。做这一轮的时候 `master` 又合入了 #90、#91，这一棵树在门禁的一半上挪到了新的 `master`（`8395a20`）上：变异检查、两个界面的 dump 和定向的模块是在挪之前跑的（`30695a4` 加这一份改动；那两个 PR 没有动它们读的任何文件），五条冒烟、全套和 30 份基线记录是在挪过去之后的提交上跑的。
  - 用例在修复不在时都失败：服务器那一半的 6 条（新的 4 条、改过的 2 条）在 `master` 的两个源文件上跑过，5 条失败、1 条出错；窗口那一半的由变异检查守着（把规矩改回去，有用例失败）。
  - 定向的 14 个模块（凡是导入改动文件的都在内，两个界面工具的替身也在内；带着一台在服务的网页，页面的 dump 用例也跑了）：513 个全过，没有跳过的。
  - 变异检查 12 对全部查出（协议模块 5、服务器 1、展示器 4、页面 2），每个文件都逐字节放了回去。
  - 两个界面的 dump 对 4a 的基线（`158a40f` 上录的）：不开动画，桌面和网页各 4,633 条记录，各 75 条不同；开着动画，各 2,574 条，各 75 条不同。逐个叶子核过：每一条都是每一局开头三条消息里换人位的 `enabled`（25 条流各 3 条，每个客户端 450 个读数），此外 0 条。核对的脚本在仓库外。
  - 五条冒烟（1a、1b、2a、2b、3）通过。
  - 30 份基线记录的退出码都是 0：引擎、竞技场、策略 AI 的 23 份逐局相同；`ui`、`ui-animate` 各 9 个样本、`pve`、`pve-animate` 各 7 个样本逐条相同；第 1 版的线上记录 9 个样本里 8 个逐条相同、1 个只差 #89 声明的差异（`reconnect_answered`），0 个不同；第 2 版的线上记录两份各 9 个样本逐条相同。`tools/wire.py` 没有改，它录下的消息流修复前后相同。
  - 全套 `python -m unittest discover -s tests -t .` 跑了两遍，都带着 `POKE_WEB`：第一遍 1633 个里失败 1 个、错误 0 个（`tests.test_web_server.GameServerTests.test_a_page_that_comes_back_after_its_battle_ended`——第 170 条说的那一个早就有的竞争：机器很忙的时候网关还没处理到 `resume`，页面已经发了重赛，被丢掉；`main/web_server.py` 这一份没有改），其余通过；第二遍 1633 个里通过 1632 个、跳过 1 个、失败 0 个、错误 0 个，853.217 秒。两遍之间只改了文档。跳过的是 `tests/test_neural_ids.py` 里要不在 git 里的归档模型的那一条。
  - ruff（第 145 条的那一组选择）：这一轮改动的 8 个 Python 文件，`master` 上 1 条、这一轮之后 1 条（`main/server.py` 里没有用到的 `QAbstractSocket`，第 132 条）；没有新的发现。
  - 真的页面上的实证在仓库外（这一轮的 `evidence/page/`）：答首发、答一招两个时候回来的页面收到的消息，喂给无头浏览器里的真页面，每一条消息之后都是提示语在等对方、招式、Mega/Z 和换人位都不亮。
- **待修清单：** 新增第 167 条（对局刚结束时有客户端断开，`game_end` 里 `KeyError`，第二个座位的战绩没有记进 Redis）、第 168 条（等断开的座位回来的时候每秒打一行 `wait reconnect`）、第 169 条（每次登录，服务器在控制台上打印口令的散列值）。都是做 4g 的验收时见到的，没有修。门禁的全套里又见到一条，记成第 170 条：回到已结束的对局的页面，在网关说出这是哪一局之前点的重赛被网关丢掉——早就有的问题，`main/web_server.py` 没有改；一条全套用例因此在很忙的机器上不稳定（这一轮的全套第一遍里失败的就是它）。

### #91 — Training: a replay store for a data file, shared by the trainings of it; a training does not hold the games while it runs

**`--cache-dir` 的重放缓存从“一个训练一份”改成“一份文件一份存储”，同一文件的训练共用；另外三处让一个训练自己的内存和每一步的时间都小下来。训练的结果不变。** 训练方案第 5 步要在 16 倍的数据上把几个种子一起训，原来的做法五个训练占 722 GB，显卡利用率 0%。细节见 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 22 节；实验在仓库外（`~/workspace/pokemon_experiments/20261209_step5/PLAN.md`）。

- 是什么、怎么用：

    ```bash
    python ai/neural/train.py --data ai/games/smart_1000.jsonl --arch structured --lr 3e-4 --epochs 34 --seed 0 --cache-dir <仓库外的目录>/replay --out <仓库外的路径>/s0.pt
    python ai/neural/train.py --data ai/games/smart_1000.jsonl --arch structured --lr 3e-4 --epochs 34 --seed 1 --cache-dir <仓库外的目录>/replay --out <仓库外的路径>/s1.pt    # 命中：文件不再回放
    ```

  - **存储**（`ai/neural/training_state.py` 的 `Store`）：一份文件全部对局的决策，一个字段一个普通的 `.npy`，加 `offsets.npy`（每局从哪一行开始）、`games.json`、`meta.json`。放在 `<目录>/<键>/`，键是数据、源码、取前多少局、座位、决策类型、编码器的哈希，不含划分。
  - **怎么读**：训练用 `numpy.load(mmap_mode='r')` 映射存储，经页缓存读。几个训练映射同一份，数据在内存里只有一份，内存紧时系统让得出去。`Decisions` 多了视图（`view`、`column`）：行在存储里，问到才取；`batch`、`which`、`summary` 走它。
  - **怎么建**（`cached_store`）：一片 400 局地建，建在 `<键>.building/` 里，好了改名成 `<键>/`，建到一半被打断的成不了存储；另一个进程在建就等它（每 5 秒看一次），不在了的进程留下的锁由后来者接手。命中时先把文件顺序读一遍，把页读进页缓存。
- 原因：缓存的键里带着种子的划分，同一个文件的每个种子各回放一遍全部对局、各存一份（16 倍数据在盘上是同样的数据五份，412 GB），训练时各把整份读进内存：两千万个决策上下一个训练占 104 到 109 GB。
- 改了什么（`ai/neural/training_state.py`、`ai/neural/decisions.py`、`ai/neural/train.py`、`ai/neural/record.py`）：
  - 按划分缓存的 `cache_key`、`cached_build` 删了，换成 `store_key`、`cached_store`。
  - `Decisions.batch` 先把切片、掩码变成行号，以前每一步都做一遍 `np.arange(n)`（n 是这一份的决策数），现在不造（`named`），行号相同。
  - **对局记录不握着训练。** 读进来的对局是 Python 对象，20 万局是 19.7 GB，以前握到训练结束。带 `--cache-dir` 时数完局数就放开，在开存储之前；要建存储的那个训练为建再读一遍，建完放开。不带时两份建完就放开。
  - **读文件时每局只留对局本身**（`load_records`）：行号存在 C 的整数数组里，不再每行握一个 int 和一个元组。放开以后它们在对局之间留下每局一个空格子，此后趁对局还在时做的小对象（开存储时每局一个）落进去，那一整块（1 MB）就收不回去——204,700 局的 19.7 GB 放开以后留下了 19.67 GB，不留格子时留下 0.57 GB。
- 有意的改变（差异白名单）：
  1. 带存储时不再打印 `training on: …` 和 `held out: …`（对局没有被回放），换成 `replay store saved: …` 或 `replay store hit: …`，括号里是整份文件的决策数和局数。
  2. 旧布局的 `.npz` 不再被读，可以删；旧代码存的训练状态不能接着训（身份里有源码的哈希）。
  3. 一个训练自己的内存和一步的时间（仓库外量的：16 倍的数据，204,700 局、20,942,649 个决策，存储 88.3 GB，RTX 5090）：训练里自己的内存 2.3 GB 上下（单独量的一个，稳态 2.25 GB；五个一起每个 2.3 GB，合计 11.4 GB）；读对局的那三分钟最高 19.9 GB（五个一起最高 93 GB，一分钟上下）；一步 16 到 19 毫秒（五个一起、机器上另有评估和测试在跑，起训以来的平均 17.9 到 18.6 毫秒），一个 epoch（36,789 步）约 660 到 690 秒。以前一个训练 104 到 109 GB、五个 722 GB；旧代码在同样的数据上一步约 33 毫秒、一个 epoch 约 1,220 秒（同一个模型最后两段的用时，四个训练一起）。`ps` 的 RSS 里另有映射的存储（82 GB），同一文件的训练映射的是同一份。
  - 引擎、策略 AI、先读 AI、竞技场、采集对局的部分和原来的网络（`model.py`）一行没动。
- 守住它的测试：`tests/test_rl_training_state.py`（15 个：原有的 8 个里，旧缓存往返那一条随按划分的缓存删了，续训那一条改成带 `--cache-dir`，新加 8 个）和 `tests/test_rl_collect.py` 多 1 个，全套从 1,617 个到 1,625 个，逐条见 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 22 节：
  - 带存储的训练和不带的逐位相同（原来的网络和结构化策略），停下再续训也相同；一份文件的训练只有一个存储、对局只回放一次；对局在第一步之前就放开（建存储的、命中的、不带缓存的三种）。
  - 存储里取出的部分同回放那些局逐字段相同；文件是普通的 `.npy`、分片不留痕迹；被打断的构建成不了存储；锁的接管和等待；`named` 给的行号同 `np.arange(n)[index]`。
  - 读文件时每局只留对局本身：数 `load_records` 读完最后一行时还握着、返回时已经放开的内存块——8,000 行是 17 块（读法照 master 的时候约 14,000 块：每行一个元组和一个 int）。
- 顺带记进待修清单的（没有修，和这次改动无关，引擎没有动）：[第 166 条](PENDING_ISSUES.md)，一招还剩 1 点 PP 时对着有 Pressure 的对手用，PP 变成 −1，这一招就再也用不完。跑门禁的冒烟 3 时见到的：那一局两边都打不死对方，到第 517 回合被冒烟的时限截断。
- 怎样确认（L3，Python 3.12.3，torch 2.8.0+cpu，numpy 2.2.6；在 `master` `30695a4` 上，门禁脚本在仓库外，2026-12-10 18:49–19:31 在这一版上跑，七段都过）：
  - 冒烟 1a、1b、2a、2b、3 都对（3 是一局 31 个回合的真实对局，47 秒，打出了战绩）。
  - 新加的测试拿到 `master` 的干净导出上去跑：`tests.test_rl_training_state` 导不进来（`ImportError`），0 个通过；`tests.test_rl_collect` 11 个里恰好新加的那一条失败。
  - 新旧代码在同样的 600 局上各训一遍（结构化策略、cpu、3 个 epoch，种子 0 和 1，带不带 `--cache-dir`）：最末一个 epoch 的权重、网络的配置、训练历史逐位相同，打印出来的行除了关于缓存的和用时也都相同；旧代码两份的决策数、局数加起来同存储的（60,644、600）。真实数据 2,000 局（三个种子）的存储对旧代码建的两份，22 条都相同。16 倍数据的整份存储对旧缓存，2,094 万行逐字段相同；三个键的存储逐字节相同：后两项读的是训练方案第 5 步留下的记录，量在 #89 以前的 `master` 加这一版改动的树上，`ai/neural` 同这一版。
  - 带神经网络的语料前后各录一遍、逐局比（`collect.py --games 300 --seed 2026`）：两份旧的归档网络互打（22,700 个决策点）、一份归档网络对 `AlphaPlayer`（17,613）、第 3 步的两个结构化检查点互打（24,222）、一个结构化检查点对 `AlphaPlayer`（15,789），各 300 局，逐局相同。
  - 全套 `python -m unittest discover -s tests -t .`：1,625 个（`master` 上是 1,617 个），通过 1,623 个、跳过 2 个、失败 0 个、错误 0 个，664 秒。跳过的两个同以前：`tests/test_neural_ids.py` 的一条要不在 git 里的归档模型，页面的 dump 那一条要一个开着的服务器。
  - 17 份基线记录（`20261208_master_07a424a/stage4`）用这一版的工具复核：都是 0 处不同。
  - 两条神经网络的测试命令：按模块名列出的 120 个 110 秒（跳过的那一个要归档模型），`tests/test_rl_*.py` 145 个 132 秒；跑的时候机器很忙（load 600 上下），这两个数偏慢。
  - 更早的两遍是在 `master` `5a1fca6`（#89 以前）加这一版改动的树上跑的。16:39–17:26 那一遍七段都过，全套 1,553 个（那棵树起初没有检出 `games/pokeshark`，跳过 24 个，其中 22 个检出以后补跑全过）。15:44–16:36 那一遍有四处没过，都不是这一版的毛病：冒烟 3 抽到的一局到第 517 回合还没有结束（上面那一条待修），被 900 秒的时限截断，单独再跑 47 秒打完；门禁脚本漏了把改过的测试文件拷进导出；当时读文件那一条测试看的是新对象落在堆的哪里，单独跑这个模块能过、在全套里过不了，改成了数内存块；门禁跑到一半往待修清单加了一条文档。
  - 这之后 `master` 合入了 #90：只动了四个文档和 `games/pokeshark` 的子模块指针（PokeShark 自己仓库里的改动），同这一版没有交集。分支变基到 `master` `6fd1bad` 上，门禁没有再跑。
- 没有验证的：存储和映射文件的读法只在 Linux 上跑过（`RssAnon`、页缓存是 Linux 的说法），Windows 上没有试；建到一半机器掉电以后的样子没有试过（只试了进程被打断的）。

### #90 — PokeShark in the lobby: the table redesigned, on the desktop page and the web page (the game's stage C)

**PokeShark 牌桌的改版（它自己的阶段 C）接到大厅里：子模块的指针、方案里的记录和这一条，本仓库没有代码改动。** 用户玩过第一版以后提了三个方向（2026-12-09），第二天加了一条（我方技能名的区域）；两端一起改，改在 PokeShark 那边（它的 PR #2）。大厅里桌面的一页和网页的一页用的是同一个页面控件、同一份页面文件，所以这边只跟着移指针。

- **子模块** `games/pokeshark`：从 `0a8fcdd` 到 PokeShark 分支 `feat/table-redesign` 的头 `8e674d6`。那个 PR squash 合并以后，这里要改到合并出来的提交（同 #84 的做法），所以合并的次序是先它后这个 PR。
- **大厅里的变化**（细节在 PokeShark 自己的文档里）：手牌一行叠着放，座位是竖的座位牌，出牌和应答一个做法（点牌 → 点角色 → 点使用或取消，两个键常驻在手牌下面），我方技能有自己的区域，牌桌的排法变了。游戏的页在大厅里的大小没有变：桌面上最窄 900、最矮 560，小了由这一页滚动。
- **桌面的一页在最小的窗口里跟着变高**：操作的那一行要两行时（观星排序的带图的按钮），游戏的页从 900×560 变成 900×596，这一页的滚动条从 114 到 150，滚到底看得到操作的那一行；之后回到 560。以前它停在 560，手牌那一行压在牌桌的下沿上 28 像素（游戏那一侧待修清单第 41 条，是这一阶段带进去的，在那边修了，带四个回归用例）。真的大厅里量的：窗口 1024×640、1366×768（不出滚动条）、1440×900（不出滚动条）。
- **网页的一页**：大小同前；[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节里游戏的页在手机上的几个数按改版以后的页面重量过。
- **方案**：[`plans/POKESHARK.md`](plans/POKESHARK.md) 第 5 节的 C0（做了什么、验收的结果、轮次、提交和两个 PR 的次序）；第 7 节第 17 条不必改了，新增第 21 条（几处设计等用户定）、第 22 条（两个预览服务器什么时候停）；开头的状态行和 [`README.md`](README.md) 里它那一行跟着改。
- **怎样确认**（指针和文档的改动；游戏的代码由它自己的测试守着，Python 3.12.3；这个 PR 的树是 `master` 的 `30695a4` 加子模块 `8e674d6`）：
  - PokeShark 自己的全量，在它的仓库里：390 个里通过 389 个、跳过 1 个、失败 0 个、错误 0 个（跳过的是不带环境变量不重放全部语料的那一个；带着 `POKESHARK_CORPUS=all` 另跑，3 个过，1,800 局同基线）。
  - 本仓库读大厅和游戏的四个模块（`tests.test_web_server`、`tests.test_web_client_js`、`tests.test_ui_lobby`、`tests.test_game_pokeshark`）在这个 PR 的树上：共 233 个，通过 231 个、失败 2 个、错误 0 个、跳过 0 个。失败的两条都是联机的用例，不读游戏的文件：`tests.test_ui_lobby` 的"两个大厅在服务器上相遇"（本仓库待修清单第 120 条，用例里的竞态，偶发；这次是 `[5, 7] != [6, 6]`）和 `tests.test_web_server` 的"对局结束以后回来的那一页"（重构阶段 4g 的用例，15 秒内没等到服务器走到那一步；当时这台机器的负载在 200 上下）。紧接着两条各自单跑都过（后者三遍都过，每遍约 1 秒）；中间什么都没改。其中 `tests.test_game_pokeshark` 16 个全过。
  - 真的大厅（桌面，离屏）带着观星排序在 1024×640、1366×768、1440×900 上量过，数在上面；大厅的网页里（这一轮的预览服务器）1440×900、1366×768、960×600、390×844、844×390 各开一局真游戏、走到第一个等人答的地方。
- **测试—修复的轮次**（记在 PokeShark 的更新日志和方案第 5 节的 C0 下）：这一轮 runner 里不过的运行 3 次（两次是新用例的期望，一次是探针自己的导入），按规则自己的说法页面的新用例用了 2 轮修复、探针 1 轮。本仓库这一侧没有用修复循环。
- **没有验证的**：真的屏幕和手机、Windows；没有用手从开局打到结局。几处设计等用户定（方案第 7 节第 21 条）。

### #89 — Stage 4, batch 4g: the online protocol, version 2

**重构阶段 4 的第八批（4g，联机协议第 2 版）。** 桌面客户端、网页的网关和对战服务器之间的话，从"把字典转成文本、用 `^` 拼起来、对面 `eval` 回去"换成 UTF-8 的 JSON：一帧一行，带上版本号。读帧、写帧、校验和上限只在新的 `net/protocol.py` 一处，三处使用方和录线上的工具都经它。窗口收到的消息没有变：从帧还原出的 `{state, log, action_required}` 和第 1 版录下的线上记录逐条相同（声明的差异五条，见下）。帧的字段、上限、拒绝的说法和两边各自怎么做在 [`ONLINE_PROTOCOL.md`](ONLINE_PROTOCOL.md)；方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 3.5、4g 两节，动代码之前定下的细目在那一节里。

- **帧。** 客户端发的四种：`login`（版本、名字、口令、队伍；回来的时候带对局和自己处理到的序号）、`answer`（对局、请求的编号、动作）、`surrender`、`rematch`。服务器发的七种：`refused`、`hello`、`events`、`request`（带这一问的编号和这个座位能交什么）、`resume`、`end`、`notice`。客户端发来的一帧最多 64 KiB，服务器发出的最多 1 MiB，服务器给每个座位留最近 1,024 帧、至多 8 MiB，连接进来 30 秒内要发登录帧。线上传的字节数是第 1 版的 87.6%（9 个样本合计 51,264,188 对 58,489,896）。
- **服务器。** 登录帧在事件循环的线程上处理，不再为每条连接起线程；发给每个座位的帧编着号留下来；客户端回来时先补上它没收到的，最后一帧 `resume` 说这个座位现在的处境；对局结束的 `end` 可以有两帧（先说结束，结局定下来再说结局）；状态里出了 `NaN` 的那一帧写不出来，这一局按出错结束，线上没有 `NaN`。
- **桌面客户端和窗口。** `new_message` 信号带的是消息本身，窗口不再切 `^`、不再 `eval`；线断了记着自己处理到哪一帧，再连上时告诉服务器。**网页的网关**跟着说第 2 版，和页面之间的消息没有变，页面的脚本没有动；它记下"服务器说出这一局是哪一局之前"页面点的认输，知道了再转（原来会丢）。
- **行为上有意改变的，五条（每条都有用例，改动前失败）：**
  1. 第 1 版的客户端被拒绝：收到第 1 版拒绝时的那一行（`~` 开头，"This server speaks the online protocol version 2: update your client"），它的窗口原样显示；按第 2 版的样子登录、版本不是 2 的，收到一帧 `refused`。
  2. 回来的一方这一回合已经答过时，被告知等对方，不再把那一问问一遍（原第 95 条）。答案带着请求的编号：只有座位当前被问的、并且是它对这一问的第一个答案才算，迟到的、第二次的、没被问时来的都丢掉，不再留到下一问。
  3. 登录帧晚到也入座；连接进来 30 秒内不发登录帧的关掉（原第 91 条）。
  4. 口令不打印：客户端和服务器都不打印带口令的帧（原第 73 条的前一点；明文传输那一点还在，条目留着）。
  5. 离开期间的战报，服务器缓冲里留着的，回来时补上（第 1 版只补最后一条）。网页刷新回来时战报从缓冲的开头起。
- **待修清单：** 第 72 条（`eval`）、第 91 条、第 95 条删除；第 73 条改成只剩"口令明文传输"；第 132 条记一行进展（`ThreadPoolExecutor` 的 import 随之没有了，另两处还在）；第 145 条记一行进展（重新数过）。
- **跟着删的：** `session/human.py` 的 `Unnumbered`，`Game.send_action` 和 `myPlayer.set_action`，`Server.split_messages`、`_parse_login_payload`、`resend`、`last_msg`，窗口的 `msg_buf`。
- **用例。** 新的 `tests/test_net_protocol.py` 37 个（帧、校验、缓冲、客户端怎么把帧变成消息，不用 Qt）；`tests/test_server.py` 改到第 2 版（`MessagesOfAClientTests` 改成 `WhatAClientWritesTests`：两条改名挪过来，多四条；新的 `TheLoginFrameTests` 7 条；`LinesToEverybodyTests` 多 1 条、`ComingBackTests` 多 4 条）；`tests/test_server_session.py` 的 `OnTheSecondProtocol` 15 个（真的 `Server`：五处差异各一条，另有答案怎么查、状态里出了 `NaN` 的一局）；`tests/test_web_server.py` 的 `OnlineGatewayTests`；`tests/test_ui_lobby.py` 多一条（口令不在客户端的任何打印里）；`tests/test_wire.py` 多两条（工具认第 1 版的记录）。新用例查出三处真缺陷，都改了：`Server.start_session` 调 `Session.subscribe` 时 `seat` 给了两次（异常被兜住，第二个客户端永远入不了座）；网关丢认输（见上）；`tools/wire.py` 里 `_quietly` 的返回值多拆了一个。门禁的全套又查出一处：两个界面工具（`tools/ui_dump.py`、`tools/ui_fixture.py`）里替身客户端的信号还是字符串的，喂不进消息本身，改了两行。
- **怎样确认（L3，Python 3.12.3）：**
  - 线上的记录：第 1 版在 `158a40f` 上录的 9 个样本经这一棵树再打一遍——8 个逐条相同，`reconnect_answered` 只差声明的第 5 条（`login` 之后多出它错过的 7 条，再是提问），0 个不同；网页人机对战的记录（不开、开着动画）各 7 个样本逐条相同。
  - 引擎、竞技场和策略 AI 的 23 份基线逐局相同。
  - 变异检查 60 对全部查出（协议模块 35、服务器 14、邮箱 3、网关 5、录线上的工具 3）；五条冒烟通过。
  - ruff（第 145 条的那一组选择）：这一批改动的 18 个 Python 文件，加上 `ui/format.py`、`ui/styles.py`、`ui/presenter.py`，`master` 上 39 条，这一批之后 37 条；三个新文件没有条。少掉的两条是 `main/server.py` 的 `ThreadPoolExecutor`（第 132 条）和 `tests/test_wire.py` 的 `re`；没有新的发现。
  - 全套 `python -m unittest discover -s tests -t .`：1617 个里通过 1615 个、跳过 2 个、失败 0 个、错误 0 个，563.355 秒；跳过的是 `tests/test_neural_ids.py` 的那条（要不在 git 里的归档模型）和页面的 dump 那一条（要一台在服务的网页服务器；这一批没有动那两个模块）。
  - 桌面客户端自己走一遍断线再连，没有专门的用例（服务器那头的每一种情形都有，经真的服务器）：留给联机的人工验收。

## 2026-12-09

### #88 — Stage 4, batch 4f-2: the presenter: the window's update is present + apply

**重构阶段 4 的第七批（4f-2，展示器 4f 的后一半）。** 一条消息里每个控件该显示什么，从对战窗口 `main/client_ui.py` 的 `update` 里搬进 `ui/presenter.py` 的 `Presenter`：一条消息喂进去，答一份视图模型（普通的字典和列表，写得成 JSON）。窗口的 `update(state, action_required)` 还在，就是两步：`present` 问展示器要视图模型，`apply` 把它设到控件上。窗口显示的东西、对局都没有变（声明的差异一条，见下）。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4f 一节，动代码之前定下的细目在那一节里。

- `ui/presenter.py`（273 行；不导入 PyQt5，只导入 `ui/format.py`、`engine.ids`、`lib.functions` 和 `data.moves`）：`Presenter.feed(state, action_required, replay_only, replaying, replay_done, me)` 答视图模型——`round`、`cond`（条件面板三行）、`my` 和 `foe`（场上那一只：`field`、`alive`、`fainted`、`changed`、`hp`、`sprite`、`tip`、`caption`、`badges`）、`moves`（四个招式按钮）、`masks`、`powers`（Mega、Z 两个按钮现在能不能点，和场上那一只带着的石头的钥匙 `stone`）、`switch`（六个换人位）、`team`、`foe_team`、`ended`、`flags`、`buttons`、`prompt`。它记着两条消息之间才定得下的两样：两边上一条消息时场上是谁、活没活着，和对局的四个标记（`started`、`over`、`loser`、`aborted`，只在不是回放的消息上更新，规则和原来窗口里的四个属性相同）。`prompt_kind` 是原来 `_prompt_phase` 那一段，`conditions` 是原来 `_update_conditions`。
- 窗口留下的：设控件，和要 Qt 才做得成的那几件（量宽度后省略、样式表、取图和图标）；血条的状态机原样留着，读视图模型的 `field`、`alive`、`fainted`、`changed`、`hp`；终局和回放的上锁；`_fx_layout`；提示条按宽度降字号。`_update_conditions`、`_prompt_phase` 和窗口自己记场上那两只的六个属性删掉，`_fx_layout` 改问 `self._presenter.on_field(side)`。窗口的 `_battle_started` 等四个属性和 `_last_round` 留着（大厅、动画播放器、dump 工具和用例在读），每一条不是回放的消息之后从视图模型照写一遍。窗口从 1,805 行到 1645 行。
- 招式按钮的悬停文字原来是 `update` 里的一个内嵌函数，现在是 `ui/format.py` 的 `move_to_tip`（语法树和原来相同）；`tests/test_web_client_js.py` 里对着页面 `moveToTip` 的那条用例改成调它，不再自己写一遍公式。`main/web_server.py` 和 `web/format.js` 各改了一行说明（它们说原件在窗口模块里）。
- 夹具和用例（全套多 11 条，`tests/test_ui_presenter.py`）：`tests/presenter_<样本>.json.gz` 五份（`hazard_faint`、`mega_z`、`opening_moves_switch`、`in_turn_switch`、`rematch`，1 号座位的本机对局，共 298 KB、1068 条消息）是改动之前的窗口（`670a752`）读了每一条消息之后的控件、血条的走法和喂血条的调用，由新工具 `tools/ui_fixture.py`（564 行，读控件的那一段也在它里面）生成；生成的时候拿展示器对过，语料里的九个样本都对过一遍（1299 条消息、132479 个字段，没有一个对不上；另外四份不进仓库）。用例三组：不开窗口，夹具里每一条消息喂给展示器，视图模型按字段对上夹具（对不上时报出是哪个字段）；同样的消息流喂给窗口，读完控件和夹具逐项相同，血条和喂血条的调用也在内；其余是手写的几条（一条消息的视图模型、场上那一只记到下一条消息、四个标记、提示的各个阶段、`PyQt5` 导不进来的进程里照样答得出、只放回放的窗口）。
- 行为上有意改变的，一条：一条算不出来的消息（比如招式表里没有的那一招）原来让窗口改到一半才停下，现在在碰任何控件之前就出错、什么都不改。有用例守着（`TheWindow.test_a_message_that_cannot_be_computed_changes_nothing`）。
- 待修清单：第 145 条记一行（重新数过：37 条到 25 条）；第 155 条记一行（它点名的 `_prompt_phase` 搬进了展示器，没有修）。
- 怎样确认（L3，Python 3.12.3；最后的树）：
  - 两个界面的 dump 对 4a 的基线（`158a40f` 上录的）：不开动画，桌面 4633 条、网页 4633 条；开着动画，桌面 2574 条、网页 2574 条：都是 0 条不同。网页那两份是复跑确认（这一批没有动页面的脚本，只改了一行注释）。dump 是在挪到新底座之前的树上跑的：之后并进来的只有文档、4f-1 补的一个样本和 PR #85 的文件，dump 用到的程序文件没有变。
  - 定向的七个模块（`tests.test_ui_presenter`、`tests.test_ui_client`、`tests.test_ui_status`、`tests.test_ui_switch_slots`、`tests.test_ui_fx`、`tests.test_ui_lobby`、`tests.test_web_client_js`）268 个全过（50 秒；也在挪到新底座之前的树上，全套的下面一条是挪之后的）。
  - 全套 `python -m unittest discover -s tests -t .`：1507 个里通过 1505 个、跳过 2 个、失败 0 个、错误 0 个，632 秒（树里有 #85 带来的用例 9 条）；跳过的是 `tests/test_neural_ids.py` 的一条（要不在 git 里的归档模型）和页面的 dump 那一条（要一台在服务的网页服务器和浏览器；这一批没有动那两个模块）。其中 `LocalBattleTests` 的 8 个被收了两遍（待修第 140、160 条）。
  - 冒烟 1a、1b、2a、2b、3 都过；28 份基线记录都是 0 differ、退出码 0；变异检查 10 处（展示器 6 处、窗口的 `apply` 3 处、`move_to_tip` 1 处），10 处都有用例失败（每处 1 到 3 个）；展示器那六处里 5 处，夹具那条用例报出了对不上的字段。
  - ruff（第 145 条的那一组选择）：37 条到 25 条——`main/client_ui.py` 从 34 条到 22 条（跟展示器走的那段代码带走了 E402 1 条和 F405 11 条），`ui/styles.py` 3 条，`ui/format.py`、`ui/presenter.py` 没有条；这一批新增和改动的别的文件上没有新的发现。

### #87 — Stage 4, batch 4f-1: the styles and the formatting functions move out of the window

**重构阶段 4 的第六批（4f-1，展示器 4f 的前一半）。** 对战窗口 `main/client_ui.py` 里两半和窗口本身无关的代码原样搬到两个新模块，逻辑一行不改：从状态算文字的纯函数和它们的表搬到 `ui/format.py`，这个模块不导入 PyQt5，是 `web/format.js` 的 Python 原件；样式函数和主窗口的样式表搬到 `ui/styles.py`。窗口从 2,470 行到 1,805 行；窗口显示的东西、对局都没有变。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4f 一节，动代码之前定下的细目在那一节里。

- 搬动是脚本做的，核对过：搬走的每个函数、每张表在 `main/client_ui.py` 里（`dacbee4`）和新模块里的语法树逐个相同；窗口文件里除了删掉的段、导入的 25 个名字、五处调用和删掉的两行 import 之外一个记号不变。
- 搬到 `ui/format.py` 的（33 个名字，带着各自的注释）：`_pivot_gender_symbol`、`_pivot_field_caption_parts`、`_move_btn_text_color`；颜色 `_C_HAZARD` 到 `_C_PLAIN`、`_C_EMPTY`、`_COND_EMPTY_HTML`；表 `_STATUS_BADGES`、`_VSTATUS_NAMES`、`_VSTATUS_TURNS`、`_VSTATUS_TOLD`、`_WEATHER_NAMES`、`_PSEUDO_NAMES`、`_SIDE_NAMES`、`_PROMPT_LOOKS`；`_esc`、`_to_int`、`_plain_token`、`_timed_token`、`_TAG_GROUND`、`_NNBSP`、`_tokens_html`、`_tokens_tip`、`_pivot_tokens`、`_field_tokens`、`_side_tokens`、`_turn_prompt`。它只导入 `html`、`engine.project.LEFT` 和 `engine.ids` 的 `upper_stat`、`WeatherNames`。
- `pkm_to_tip`：原先是 `Client_UI` 的方法（不用 `self`），现在是 `ui/format.py` 的函数，内容逐行不变、只去掉参数里的 `self`；窗口里调它的五处改成直接调函数。`Client_UI.pkm_to_tip` 没有了。
- 搬到 `ui/styles.py` 的（14 个名字）：`_ui_font_family`、`_accent_font_stack_qss`、`_accent_font_pointsize`、`_qss_move_idle`、`_qss_move_typed`、`_qss_move_chosen`、`_qss_switch_slot`、`_QSS_HP_HIDDEN`、`_hp_track_style_active`、`_hp_pct_overlay_style`、`_field_caption_style_active`、`_field_caption_style_hidden`、`_main_window_stylesheet`、`_qss_turn_prompt`。它因为 `QFont` 导入 PyQt5，从 `ui/format.py` 取 `_move_btn_text_color` 和 `_PROMPT_LOOKS`。`_qss_move_idle` 里没用的 `ff` 原样带走（第 145 条留给 4f-2 重新数）。
- 留在窗口里的：要 Qt 量宽度、画图的几个（名字标签的省略、换人位的两行字、条件标签、力量的图标）、战报的两条常量和 `Client_UI` 自己；类里读着 `self` 的算法留给 4f-2 的展示器。窗口只导入它还用的名字；`import html` 和 `from engine.project import LEFT` 不再有谁用，删掉。
- 用例（全套的个数多 3 条）：原有用例从两个新模块导入搬走的函数，断言一条没动；`pkm_to_tip` 的三处调用改成调函数（两条量悬停文字的用例不再为此建一扇窗口）。`tests/test_ui_status.py` 新增 `WhereTheFormattingLivesTests`：`ui/format.py` 在 `PyQt5` 导不进来的进程里照样导入、算得出文字；窗口模块的顶层不再定义这些名字、用到的就是新模块里的同一个对象、`Client_UI` 没有 `pkm_to_tip`；`ui/styles.py` 从 `ui/format.py` 取那两个、自己不留一份。`tests/test_web_client_js.py` 的 `test_the_hover_text_of_a_pokemon` 样本里多了一只特性公开的宝可梦（变异检查指出原来的样本没有走到特性那一行），断言没动。
- 工具和网页：`tools/ui_dump.py` 比较血条轨道样式的那一处改问 `ui.styles`；`web/format.js` 只改了头注释和 `pkmToTip` 前的注释两处（它们说原件在窗口模块里），脚本一个记号没动。
- 行为上有意改变的：没有。
- 没有补的：样式的值原来就没有用例逐条钉着（只有 `PkmBadges` 那一段有），这一批照旧，靠语法树的核对和两个界面的 dump。第 145 条（窗口文件里 ruff 的旧发现）这一批之后是 `main/client_ui.py` 34 条、`ui/styles.py` 3 条（搬过去的），没有新的发现；那一条按方案留到 4f-2 重新数。
- 待修清单：第 120 条记一行（这一批第一次跑定向的模块又见了一次）。
- 怎样确认（L3，Python 3.12.3；最后的树）：
  - 两个界面的 dump 对 4a 的基线（`158a40f` 上录的）：不开动画，桌面 4633 条、网页 4633 条；开着动画，桌面 2574 条、网页 2574 条：都是 0 条不同。网页那两份是复跑确认（这一批的脚本只改了两行注释）。
  - 全套 `python -m unittest discover -s tests -t .`：1487 个里通过 1485 个、跳过 2 个、失败 0 个、错误 0 个，565 秒；跳过的是 `tests/test_neural_ids.py` 的一条（要不在 git 里的归档模型）和页面的 dump 那一条（要一台在服务的网页服务器和浏览器；这一批没有动那两个模块）。其中 `LocalBattleTests` 的 8 个被收了两遍（待修第 140、160 条）。
  - 冒烟 1a、1b、2a、2b、3 都过；28 份基线记录都是 0 differ、退出码 0；变异检查 6 处，6 处都有用例失败（每处 1 到 5 个）。变异检查的第一遍是 5 处：改特性行结尾的那一处没有被发现，`test_the_hover_text_of_a_pokemon` 的样本里没有一只特性公开的宝可梦，用例走不到那一行；样本加了一只（断言没动），之后两遍 6 处都发现。
  - 门禁跑了三遍，上面是第三遍（11:19:12 到 11:42:09）。第一遍被会话的重启截在基线那一步。第二遍作废：变异检查的工具有一个漏洞——同样大小的变异在同一秒放回原处时，Python 把按改过的文件编的字节码缓存当成原文件自己的，冒烟和全套带着一处变异跑；工具修了（`~/workspace/pbe_stage4f1/tools/mutate.py`，在仓库外），树里的缓存清掉，从头再跑。细目在方案第 10 节这一批的记录里。

### #86 — Experts and a router on the scorer of the structured policy, a wider scorer, and a warm start from a checkpoint

**结构化策略多了三样可以往上加的东西：评分器隐层上的专家和路由（MoE）、加宽的评分器、从一个检查点续训的 `--warm-start`；什么都不加的时候，网络和原来逐位相同。** 训练方案第 4 步要回答：在结构化策略上挂动态路由的专家，收益有没有超过它的额外成本。量它就缺这三样。为此 `StructuredNet` 的构造函数多了三个参数（`experts`、`routing`、`scorer_width`），`ai/neural/train.py` 多了六个命令行参数。方案和实验在仓库外（`~/workspace/pokemon_experiments/20261209_step4/PLAN.md`）。

- 是什么、怎么用（表和细节在 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 21 节“专家和路由”）：

    ```bash
    python ai/neural/train.py --data ai/games/smart_1000.jsonl --arch structured --lr 3e-4 --epochs 34 \
        --warm-start <练好的检查点> --structured-experts 4 --out <仓库外的路径>/mixture.pt
    ```

  - **专家**（`--structured-experts N`）：N 个小网络挂在评分器的隐层上，每个读“评分器对某一个动作的结论”（宽 384），答这个动作的逻辑值加多少：384 → 64 → 384 的两层（各带 ReLU）加一个线性的读出；不合法的动作修正是 0。四个专家多出 199,940 个参数（每个 49,985）。
  - **路由**（`--structured-routing soft`，默认；`uniform` 是各专家固定各占 1/N，不建路由器）：一个线性层给每个决策算一组权重（softmax，温度 1），逻辑值是评分器的加上 α 乘以加了权的修正；带路由的四个专家一共多 200,744 个参数（路由器 804）。路由器读注意力层的输出、决策类型（4 个独热）和合法掩码按动作类别合并之后的 4 个数——普通招式、Mega 招式、Z 招式各有几个合法，能换上来的有几只。**不读 18 个合法位**：掩码是按动作的编号给的，读它就破了换编号等价（未训练的网络上量过，仓库外：只换己方后备的编号，473 次里 254 次让策略动了；改成合并后的 4 个数是 0 次）。
  - **加宽的评分器**（`--structured-scorer-width 638`）：隐层从 384 加宽，多出来的单元进门是随机权重、出门（`policy`、`q` 两个头）为零（多 199,898 个参数）：从一个检查点开始时，答的就是检查点答的。
  - **从一个检查点续训**（`--warm-start <检查点>`）：按命令行的网络建，把两边都有的权重原样拷过来（加宽的拷前几行、前几列），其余的按上面说的开始；优化器和学习率日程是新的，同 `--resume`。它和 `--resume`（只拿权重，网络不变）、`--resume-training`（留着训练状态）三者互斥。第一步之前在 cpu 上用双精度核一遍“新网络答的就是检查点答的”（训练部分的前 2,048 个决策，差超过 1e-5 就停、不训）。检查点必须是不带专家、开关和尺寸都相同的结构化策略，否则拒绝，网络一个数都不改；编号表比今天的短就补零行。
  - **α 的爬升**（`--alpha-start`，默认 0.1；`--alpha-epochs`，默认 3）：专家的修正一开始只算 α，在头几个 epoch 里按优化步数线性升到 1。α 存在权重里（`state` 里的 `alpha`）：检查点按它被量时的样子上场，分段续训接着爬。不带专家的网络不存 α。同一个种子下，带路由的和不带路由的两个网络除了路由器之外逐位相同。
  - 检查点的 `config` 只在不等于默认时才多记这三项；没有专家、评分器不加宽的检查点，`config` 和 `state` 和原来的一样。这几个参数是训练状态身份的一部分：换了一个再 `--resume-training` 会被拒。带专家的网络，每个 epoch 的验证行末尾多一段（各专家占多少、路由的熵、修正相差多少、挪动逻辑值多少），`meta['validation']['experts']` 和训练状态的 `history` 里有同样的数。
- 有意的改变（差异白名单）：
  - 多了三个构造参数、六个命令行参数；带专家或加宽的检查点，`config` 多出相应的项，`state` 里多出 `experts.*`、`alpha`（带路由的还有 `router.*`）；`train.py` 的 meta 里多出六个参数。
  - 什么都不加时行为不变：默认的结构化策略在 master `dbf48ec` 的干净导出里和在这一棵树上逐位相同，见下面“等价的证据”。
  - 引擎、策略 AI、先读 AI、竞技场、采集和原来的网络（`model.py`）一行没动。
- 守住它的测试：`tests/test_rl_structured_mixture.py`（新，11 个；全套从 1,507 个到 1,518 个）：
  - 选项的取值（`experts` 不能是负数和 1，`routing` 只认两个词，`flat` 的评分器不能配专家、也不能加宽，宽度不能小于 2 倍的 `--width`），存进配置（只存不是默认的），由配置重建之后答得一样；一份路由的检查点带着路由器改成 `uniform` 读不进来，去掉路由器之后读得进来，答的就是评分器的逻辑值加四份修正的平均。
  - 什么都不加：1,884,339 个参数，`state` 里没有 `alpha`、`experts.*`、`router.*`；把三项按默认值写出来建的网络和什么都不写的逐位相同（同一种子下全部参数、40 个决策点上的输出）。和 master 的网络逐位相同是下面“等价的证据”里仓库外的那一遍量的。
  - 四组各多多少参数（0、199,898、200,744、199,940；三种宽度下每个专家和路由器的参数数）；逻辑值就是评分器的加 α 乘以加了权的修正（照模块一层层算出来对得上，α 取 0、0.3、1）；价值头和 q 头不随 α 变；`explain` 给出的就是前向算的那一份。
  - 路由器读的是注意力层的输出、决策类型和合并后的掩码（拦下它被喂的张量来对），不是 18 个合法位；一开始给的权重离各占 1/4 不远。
  - 换编号：带路由的、固定权重的、加宽的三种网络六种重命名下最远 1.7e-07，路由给的权重最远 1.2e-07。三组的每个参数都有梯度。
  - 从一个检查点开始：三种都答检查点所答（双精度下最远 4.4e-16，其余是 0）；加宽的单元进门随机、出门为零；同一种子下带路由和不带路由的除了路由器逐位相同；编号表短三行的检查点补零行之后同样开始；不是这样的检查点（带专家的、更宽的、别的开关、别的尺寸、原来的网络、缺一个张量的）都被拒；动了权重的、和检查点无关的网络过不了自检。
  - α 的爬升（按步数列的几个点；0 个 epoch 就是一开始为 1）；四组各从命令行续训 4 个 epoch（自检那一行、策略损失下降、meta 里的六个参数、`state` 里的 α、带专家的两组每个 epoch 的验证里有专家的数、检查点上得了场；训好的带路由的检查点去掉路由器之后也上得了场）；路由混合训 3 个 epoch，第 1 个之后停下、续训，和一口气训完逐位相同，带着启动检查点再续训、换爬升的任何一项或网络再续训都被拒，被拒时不动训练状态。
- 怎样确认（L2，Python 3.12.3，torch 2.8.0+cpu，numpy 2.2.6；在 master `dbf48ec` 上跑的）：
  - 全套 `python -m unittest discover -s tests -t .`：1,518 个里通过 1,516 个、跳过 2 个、失败 0 个，575 秒
  - 新的测试模块放到 `dbf48ec` 的干净导出里跑：11 个全部出错，没有一个通过
  - 等价的证据：
    - 默认的结构化策略，在 `dbf48ec` 的干净导出里和在这一棵树上各算一遍，逐位相同（仓库外）：种子 0 下全部 1,884,339 个参数；一场随机对局 129 个决策点上的 `(logits, value, q)`；从命令行训 3 个 epoch 之后的权重、优化器状态和每个 epoch 的损失。
    - 带神经网络的语料，前后各录一遍、逐局比（`collect.py --games 300 --seed 2026`）：两份旧的归档网络互打，300 局、22,700 个决策点，逐局相同；一份归档网络对 `AlphaPlayer`，300 局、17,613 个决策点，逐局相同；第 3 步的两个结构化检查点互打，300 局、24,222 个决策点，逐局相同；一个结构化检查点对 `AlphaPlayer`，300 局、15,789 个决策点，逐局相同。
    - `07a424a` 上录的引擎、竞技场和策略 AI 的记录（#80 到 #85 验的也是这一批），拿这一棵树的 `tools/equivalence.py verify` 验：引擎和竞技场的 7 份共 8,414 局，每一份都是 0 differ、退出码 0；策略 AI 和先读 AI 的 5 份共 48 局，10 次验算每一次都是 0 differ、退出码 0
  - 冒烟 1a、1b、2a、2b、3 都过。
  - 代价（cpu）：神经网络那一组测试（十二个 `tests/test_rl_*.py` 模块）在这一棵树上 137 个用例约 105 秒（#85 时是十一个模块、126 个、约 98 秒）。
- 没有验证的：这些网络还没有在正经的数据上训过、上场量过，那是训练方案第 4 步的事（仓库外）；测试只在 cpu 的 torch 上跑过（显卡上只跑过四组各续训 2 个 epoch 的一小段，仓库外）；Windows 没有跑。

### #85 — Ablation switches for the structured policy: the moves of a set concatenated in slot order, a Pokemon that attends to the global token only, a scorer that reads the state alone, and the known flags from the command line

**结构化策略多了四个消融开关；开关都在默认值上时，网络和原来逐位相同。** 训练方案第 4 步要回答：招式当集合、宝可梦之间互相看、动作按内容评分、已知标记，这四样各值多少。为此 `StructuredNet` 的构造函数多了三个参数（`moves`、`entity`、`scorer`），和原有的 `flags` 一起是四个开关，每个把一样换成更简单的做法；`ai/neural/train.py` 多了四个命令行参数。方案和实验在仓库外（`~/workspace/pokemon_experiments/20261209_step4/PLAN.md`）。

- 是什么、怎么用（表和细节在 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 20 节“消融开关”）：

    ```bash
    python ai/neural/train.py --data ai/games/smart_1000.jsonl --arch structured --lr 3e-4 --epochs 34 \
        --structured-scorer flat --out <仓库外的路径>/ablation.pt
    ```

  - `--structured-moves ordered`（默认 `pooled`）：一只宝可梦的 4 个招式位不当集合取平均和最大，表示按槽的次序拼接。参数 1,940,019 个（多 55,680，+2.95%）。
  - `--structured-entity summary`（默认 `full`）：宝可梦在注意力里只看得到全局标记，全局标记看得到所有。只加一个掩码，参数一个不变。
  - `--structured-scorer flat`（默认 `structured`）：18 个动作不由评分器按“局面 + 谁、做什么、对谁、哪一类动作”逐个打分，改由两个头读一层只吃局面向量的隐层（宽 1320），动作只凭编号区分。评分部分的参数量和评分器相当（302,316 对 302,210）；只用来描述动作的 `kinds`、`struggle`、`move_to`、`move_own` 不再有，整个网络 1,865,181 个参数（少 19,158，−1.02%）。
  - `--structured-flags filled`（默认 `known`）：不给已知标记，就是原有的 `flags=False`，补上了命令行。
  - 检查点的 `config` 多记三项（`moves`、`entity`、`scorer`），`Net.load`、`build` 照它重建；开关之前存下的检查点读进来是默认的网络。这四个参数是训练状态身份的一部分：换了一个再 `--resume-training`，会被拒。
- 有意的改变（差异白名单）：
  - 多了四个开关、四个命令行参数；检查点的 `config` 多出 `moves`、`entity`、`scorer` 三项，`train.py` 的 meta 里多出四个参数。
  - 开关都在默认值上时行为不变：默认的结构化策略在 master `dacbee4` 的干净导出里和在这一棵树上逐位相同，见下面“等价的证据”。
  - 引擎、策略 AI、先读 AI、竞技场、采集和原来的网络（`model.py`）一行没动。
- 守住它的测试：`tests/test_rl_structured_ablations.py`（新，9 个；全套从 1,484 个到 1,493 个）：
  - 开关的取值、存进配置、由配置重建；开关之前存下的检查点读进来是默认的网络。
  - 默认的网络还是 `7129cf4` 的那一个：参数量；编号表之外的 1,847,107 个参数；种子 0 下每个层开头的三个权重是 `7129cf4` 打印的那几个数；一场对局 40 个决策点上的输出，和照这个模块的说明另写一遍的算法（一只宝可梦、一层、一个动作一次算）相差不到 2e-6。这一条在 master 上也通过：它守的是默认，开关不许碰它。
  - `ordered`：集合那一层的输入是 4 个槽的表示按次序拼起来的；除 `move_set` 和 `mon_in` 外参数的形状不变。
  - `summary`：掩码的形状和内容；参数和默认的相同，同一种子下逐位相同；一层在掩码下算出来的就是按定义写的注意力（训练、推理两种状态各验一遍）；只改己方后备上一只宝可梦的 HP，一层之后其余十一只的表示一个数都没变。
  - `flat`：评分部分的参数量和评分器相差不到 1%（四种宽度各查一遍）；两个头读的就是价值头读的那个局面向量；未训练时不偏不倚。
  - 换编号：`summary` 和默认的一样不动；`ordered` 只有换招式槽的重命名动它；`flat` 是己方后备和招式槽。
  - 每个变体的每个参数都有有限的梯度；五个变体各从命令行训 4 个 epoch，三项损失都降，检查点读得回来、打得成一局；`summary` 的训练状态换一个开关续训被拒，原样续训和一口气训完逐位相同。
- 怎样确认（L2，Python 3.12.3，torch 2.8.0+cpu，numpy 2.2.6；分支摘到 master `dacbee4` 上之后跑的，#82、#83 是做准备的时候合并的）：
  - 全套 `python -m unittest discover -s tests -t .`：1,493 个里通过 1,491 个、跳过 2 个、失败 0 个，622 秒（跳过的两个和 #81 相同）
  - 新的测试模块放到 `dacbee4` 的干净导出里跑：9 个里 8 个出错，通过的那一个是守着默认网络的那一条（它在 master 上本来就该通过）
  - 等价的证据：
    - 默认的结构化策略，在 `dacbee4` 的干净导出里和在这一棵树上各算一遍，逐位相同（仓库外）：种子 0 下全部 1,884,339 个参数；一场随机对局 129 个决策点上的 `(logits, value, q)`；从命令行训 3 个 epoch（中断、续训）之后的权重、优化器状态和每一步的损失。
    - 带神经网络的语料，前后各录一遍、逐局比（`collect.py --games 300 --seed 2026`）：两份旧的归档网络互打，300 局、22,700 个决策点，逐局相同；一份归档网络对 `AlphaPlayer`，300 局、17,613 个决策点，逐局相同；第 3 步的两个结构化检查点互打，300 局、24,222 个决策点，逐局相同；一个结构化检查点对 `AlphaPlayer`，300 局、15,789 个决策点，逐局相同。
    - `07a424a` 上录的引擎、竞技场和策略 AI 的记录（#80 到 #83 验的也是这一批），拿这一棵树的 `tools/equivalence.py verify` 验：引擎和竞技场的 7 份共 8,414 局，每一份都是 0 differ、退出码 0；策略 AI 和先读 AI 的 5 份共 48 局，10 次验算每一次都是 0 differ、退出码 0。
  - 冒烟 1a、1b、2a、2b、3 都过。
  - 代价（cpu）：神经网络那一组测试（十一个 `tests/test_rl_*.py` 模块）在这一棵树上 126 个用例约 98 秒（#81 时是十个模块、117 个、约 71 秒）；新模块单独跑 9 个用例约 15 秒。
- 没有验证的：四个变体还没有在正经的数据上训过、上场量过，那是训练方案第 4 步的事（仓库外）；测试只在 cpu 的 torch 上跑过（显卡上只核过五个变体的前向和 cpu 相差不到 2e-6，仓库外）；Windows 没有跑。

### #84 — PokeShark in the lobby: a card game mounted at games/pokeshark, with a row and a page (the desktop end and the web end)

**大厅里多了一个对战之外的游戏：PokeShark。** 它是三国杀一类的卡牌游戏，是自己一个仓库（`Rinascere0/PokeShark`，MIT），作为子模块挂在 `games/pokeshark`。导航在"对战中心"之后多一行，点开是它的开局页和牌桌，在大厅里能打完一局。桌面的大厅和网页的大厅里都是（网页是同一天下午接上的，见下面“网页的大厅里也接上了”）。说明在 [`LOBBY.md`](LOBBY.md) 第 9 节和 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 3、4 节。

- **`ui/games.py`（新增）**：对战之外的游戏的一张表。每一项是一个 `Game`：页名、行的字、英文小标、图标、在不在、怎么开它的页、不在时状态栏说什么、关大厅时怎么收尾。现在只有 PokeShark 一项，第二个游戏加一项就行。
- **`ui/lobby.py`**：导航行不写死（`nav_rows()`），游戏的行在 `nav_games`；主区域的页面栈多出它们的页（第一次点那一行时才建，也就是那一刻才装载这个游戏，`_game_pages`）；页头的字由 `_words()` 给；状态栏多一件事实（第 5 节）；关大厅时对每一个开过页的游戏调它的收尾。
- **装载**：本仓库导入游戏，游戏不知道大厅。按名字装载（`sys.modules` 里的 `pokeshark`，一个进程里只装一次），子模块的根不放进 `sys.path`。交给它的是数据目录 `saves/pokeshark`（git 不管，`.gitignore`）和 `embedded=True`。
- **子模块是可选的**：`git submodule update --init games/pokeshark`。没有检出的时候没有这一行，状态栏写一句怎么取。
- **图标**：`main/setup_theme.py` 多一个 `cards`（两张牌）。
- **大小**：最小尺寸由游戏自己说（900×560）；1440×900 和 1366×768 整页放下，1024×640 两个方向都滚。
- **测试**（桌面这一端）：`tests/test_game_pokeshark.py` 14 个（全量从 1,470 个到 1,484 个）；`tests/test_ui_lobby.py` 的 `TabOrderTests` 把游戏的行也算进去。那个游戏自己的测试在它的仓库里。
- **文档**：根 `README.md`、`CLAUDE.md`、[`LOBBY.md`](LOBBY.md) 第 9 节、[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 7 节、[`README.md`](README.md)。
- **待修清单**：新增第 164 条（大厅的测试偶发整个进程中止），这一轮接进这个游戏时见到的，没有在这里修。
- **方案**：[`plans/POKESHARK.md`](plans/POKESHARK.md) 第一次进这个仓库：E、P、W 三段的结果，T、C 的下一步和验收标准。
- **怎样确认的**（桌面这一端，01:30 到 02:02 的树上）：全量 1,484 个过，跳过 2 个，都是环境的原因；从 `7129cf4` 的干净检出上录的两份语料（AlphaPlayer 镜像 2,000 局、场景 14 局）在这棵树上 0 处不同；冒烟 1a、1b、2a、2b 都过。两个测试文件放进 `7129cf4` 的干净检出里跑不起来（新模块导入不到 `ui.games`，`TabOrderTests` 的 3 个报大厅没有 `nav_games`）；子模块没有检出的树里两个相关模块照跑，12 个跳过并说明原因。

**网页的大厅里也接上了**（2026-12-09 下午，方案 W 的第二部分；第一部分——游戏自己的网页——在它自己的仓库里，PokeShark #1）：

- **`main/web_server.py`**：`/api/config` 多一项 `games`，是 `ui/games.py` 那张表给页面的样子（页名、行的字、英文小标、图标、它的网页在不在、不在时怎么说）；`/shark/ws` 是游戏的页面和服务器之间的 WebSocket，连接交给游戏自己的服务器对象（PokeShark 的 `SharkLink`，同它单独运行时的那一份），这里只管同源检查、一帧的上限、同时最多 `--max-shark` 局（默认 16，满了回 1013；游戏的网页不在时回 1000）和收尾；`/shark/<文件>` 给它页面上的两个文件（`shark.js`、`shark.css`，从子模块里直接读，不缓存；只给这一个目录里直系的、大厅自己的文件那几种类型，没有 HTML）。打完的局记在 `saves/pokeshark/`（桌面大厅记的也是这里），`where` 是 `lobby`。
- **`web/lobby.js`、`web/lobby.css`、`web/index.html`、`web/setup.js`**：游戏的行和页不写死在 `index.html` 里，`open()` 照 `config.games` 给每一个在的游戏建一行、一页；头一回点那一行才向 `/shark/` 要它的两个文件，由游戏自己的脚本把牌桌建进这一页（`PokeShark.mount`：大厅只交给它 WebSocket 的地址、`embedded: true` 和“返回大厅”时做什么），以后再点只是回去。开着的一局留在页上，去别页再回来还是它。大厅的样式表不进游戏的页（对战窗口那份对按钮的重置在这一页里撤回）；`#lobby` 上记下“正在游戏里”（`data-game`），手机布局照这一条把地方让给游戏。图标 `cards`（`web/setup.js`）。
- **`ui/games.py`**：`Game` 多一项 `web`（它的网页在不在），`pokeshark_page()` 给它的服务器模块。读这个模块不需要 Qt（开桌面页的地方才导入），服务器就是这么读它的。
- **有意不同的两处**（[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节）：游戏的两个文件在头一回点那一行时才加载（方案里原先写的是 `index.html` 多一行 script、一行 link）；挂在大厅的网页里，游戏的页最矮 560、最窄 900，小了由大厅的页滚动（同桌面的大厅；它单独运行时窗口不到 960 宽走的是手机的一栏）。
- **测试**（网页这一端）：多 13 个，全量从 1,484 个到 1,497 个。`tests/test_web_server.py` 9 个（`/shark/` 下的文件和游戏不在时什么都不给；那一条 WebSocket 上的开局页、页面不许发的、托管下打完的一局同对局对象自己打的一样并记下战绩、答复先查再动、页面走了、同时几局、谁连得上）；`tests/test_web_client_js.py` 2 个（读页面和样式表：行和页是照服务器说的建的、第一次点到才加载、大厅的样式不进游戏的页、手机上的规则；导航的字和图标同桌面逐项相同）；`tests/test_game_pokeshark.py` 2 个（不开 Qt 读得出来；它的网页在不在）。
- **文档**：[`LOBBY.md`](LOBBY.md) 第 9 节、[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1、3 到 7 节、`CLAUDE.md`、[`plans/POKESHARK.md`](plans/POKESHARK.md)（W 的结果和轮次）。
- **待修清单**：新增第 165 条（`main/web_server.py` 说它只用标准库，导入它却要有 PyQt5），这一轮接网页时见到的，没有在这里修。游戏那一侧新记两条，在它自己的待修清单里（第 34 条：挂在大厅的网页里、页窄时牌桌挤；第 35 条：一局打完点“返回开局”以后结局那一层还盖在开局页上——这个修了，没有测试）。
- **怎样确认的**（网页这一端，L2，Python 3.12.3；这一棵树是 `7129cf4` 加上 #84 的两个提交和 W2，机器的 load average 在 120 上下）：全量 1,497 个里通过 1,495 个、跳过 2 个、失败 0 个、错误 0 个，646 秒，第一次就过（跳过的两个同 #83：`tests/test_neural_ids.py` 的一条，要不在 git 里的归档模型；页面的 dump 那一条要一个开着的服务器，它另外对着这棵树自己的服务器跑过，通过）。差异白名单是空的（没有动引擎、AI 和对局流程）：`ai/neural/collect.py` 的两份语料（RandomPlayer、AlphaPlayer 各 2,000 局，基线录在 `7129cf4` 的干净导出上）在这棵树上各 0 处不同；P 录的两份（AlphaPlayer 镜像 2,000 局、场景 14 局）各 0 differ。冒烟 1a、1b、2a、2b 都过（1b 里打到回合上限的那一局是待修第 36 条）。`attach()` 改过，`tools/wire.py verify` 对阶段 4 在 `158a40f` 上录的 `/ws/pve` 两份记录（不开动画、开着动画，各 7 个样本）：各 7 same, 0 differ。界面的 dump：对战窗口那一页在无头 Chromium 里对着阶段 4 的 25 份记录各走了一遍（`tools/ui_dump.py run --only web`，用基线录的时候那一份字体 `tools/fonts.conf`），同 `158a40f` 上录的基线逐行比：4,633 行，0 行不同。桌面那一半没有重录：这次没有动对战窗口的文件（`ui/` 里改过的只有 `ui/games.py` 和 `ui/lobby.py`，都是 P 的；对战窗口的页面文件同基线）。改动前失败、改动后通过：把这三个测试文件放进 `0df538b`（P 的树，没有 W2）里跑，169 个里 18 个不过（失败 10、错误 8）——新写的 13 个，和跟着改了的 5 个老用例（帮助里的 `--max-shark`、WebSocket 的地址不是页面、`/api/config` 的表、`cards` 图标、只检出桌面页的版本）；在这棵树上全过。子模块没有检出的树里这三个模块照跑：169 个，全过，22 个跳过并说明原因（14 个“缺少 PokeShark（games/pokeshark）：git submodule update --init games/pokeshark”，8 个“PokeShark is not checked out with its page for a browser”）。游戏自己的全量在改过的两个页面文件上 356 个过、跳过 1 个。在无头浏览器里走的（取证，不是测试；每一条期望打印 PASS 或 FAIL，有 FAIL 退出 1）：从大厅点开那一行、开局、托管下打完一局、返回开局、返回大厅，1440×900、1366×768、1024×640、390×844、360×640、844×390 各一遍，侧栏折起的 1024×760 和 1024×640 各一遍；画出来的和读数逐项比，没有横向滚动，手指点到的东西不小于 40×40，控制台干净。master 在做 W 的时候往前走了（#82、#83、#85、#87、#88、#86 合并，`7129cf4` 到 `9ec4e1b`），中间在两棵临时的合并树上（`368f912`、`dbf48ec` 各加上这一棵树，四处文档冲突手工并好，代码和测试自动合并得开）把同一套门禁各跑过一遍，都过（数字记在方案里）。转正式之前把 master（`9ec4e1b`）并进了分支（合并提交 `226d8fa`）：冲突还是 `CLAUDE.md`、更新日志、待修清单、`WEB_CLIENT.md` 这四份，按子句并的，两边的子句一条没有丢。就在并出来的这一棵树上整套门禁又跑了一遍：全量 1,545 个里通过 1,543 个、跳过 2 个、失败 0 个、错误 0 个，571 秒（17:05 到 17:15），第一次就过；`collect.py` 的两份语料各 0 处不同，P 录的两份各 0 differ；冒烟 1a、1b、2a、2b 都过；`/ws/pve` 两份记录各 7 same, 0 differ；对战窗口那一页的 dump 沿用 `dbf48ec` 上那一遍（4,633 行，0 行不同）：从那一棵树到这一棵，`web/`、`ui/`、`tools/` 里的文件逐字节相同。这以后只有文档再改过。

### #83 — Stage 4, batch 4e: the threaded game is deleted; what it played is kept as the session's counterpart

**重构阶段 4 的第五批（4e）。** 最后一个使用方（4d 的联机）搬走之后，线程版的对局驱动删除：`Game.mainloop` 和只给它用的问、等、收、发，玩家和窗口的玩家自己的线程、轮询和等待。对局的行为不变：删的是 4c、4d 已经换掉的代码，这一台机器上的对局和联机服务器的对局从 4d 起都由会话（`session/`，#79）驱动。线程版打出来的东西在删除之前录进了仓库：`tests/equivalence_threaded_game.json.gz`（在 PR #82 的树 `2b91354` 上录了四遍，逐部分相同），此后"会话和线程版逐条相同"就是"会话和这份记录逐条相同"。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4e 一节，工具的说法在 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) 5.7 节。

- 行为上有意改变的：没有。跟着变的、不是对局行为的三样：`ui` 新记录的 `driver` 一栏是 `session`（旧记录照旧能验）；全套测试的个数（见下面"用例"）；`tools/equivalence.py` 没有 `play_threaded` 了。只在工作的人看得到的地方另有两样：`ui` 记录 `verify` 时那一行里的说法从 `threaded game` 换成 `session`；两个工具的脚本座位不再让电脑认输（脚本里写到就报错；样本里认输的都是人或页面那一方）。终端 AI 对 AI 的输出照旧是 4c 第五条声明的差异，线程版自己的诊断行没有补回来。
- 删了什么：
  - `main/game.py`：`Game.mainloop`、`_play`、`_asked`、`_switch_in_turn`、`send`、`append_move`、`reset_round`、`start`、`ui_init`、`force_wait`、`set_ui`、`get_ui_player`、`request_surrender`、`_drain_surrender_request`、`_finalize_aborted_round`，收答案的四个属性（`moves`、`move_exist_pid`、`round_players`、`switch_in_turn`）和 `surrender_requested_uid`。`shutdown_and_join` 只做三件事：先 `force_end()`（座位当场被告知结束），再取消会话、等它收尾。留着的是还在用的：`surrender`（会话的 `_given_up` 调它）、`send_action`（对手入座之前客户端写来的动作）、`update`、`_count_win`、`force_end`。
  - `main/player.py`、`main/ui_player.py`：`Player.mainloop`、`start`、`wait_team_config_if_needed`、`game_ended`；`UI_Player` 的线程、`last_status`、`gen_valid_action`、`gen_valid_switch`，`myPlayer` 的 `_wait_for_action`（`gen_action`、`gen_switch` 留着，改成报错：窗口的座位经会话交答案）。`Player.signal`、`UI_Player.signal`、`myPlayer.set_action` 留着。
  - `main/client.py`：`run_client_2p` 不再调 `ui_init`。`Client.request_surrender` 照旧：有会话交给会话；客户端还没有对局、又连着服务器时发 `__SURRENDER__`。
  - `ai/neural/env.py`：`BattleEnv.reset` 里给那四个属性赋值的一行。`session/session.py`：`Session._play` 开头替每个座位 `ui_init` 的那一段。
- 是什么、怎么用：
  - 记录 `tests/equivalence_threaded_game.json.gz`（554 KB）：11 个分出胜负的固定场景、被 Roar 换下那一局开着动画的消息、"两回合之间认输"那一局、9 个界面样本（带不带动画各一份）和 `tools/wire.py` 的 `short` 所对照的那一局。`tools/equivalence.py` 的 `threaded_record()` 读它，`compare_game(recorded, played)` 比。录的工具在仓库外（`~/workspace/pbe_stage4e/tools/record_threaded.py`），只能对着还有线程版的树跑。这份记录从此是冻住的：以后哪一批改了引擎、固定场景跟着变，对照要换成会话自己录的基线。
  - `tools/equivalence.py`：`play_ui_sample(sample, jobs, animate)` 就是 `play_sample`（会话打的）。
- 用例（全套 1,488 个变成 1,484 个）：
  - 退役 10 条，主语都是线程版自己的等待，每一处这样接替：`tests/test_engine_turn.py` 的 `TheThreadedGame` 5 条（答案按交来的次序交给流程 → `tests/test_session.py` 的 `TheOrderOfTheAnswers`；两回合之间被结束的不带进下一回合 → `Cancelling` 里新加的那一条；交不出答案的一局结束 → `WhenItGoesWrong`；对局结束了等待就结束 → `Cancelling`；回合内的换人不等到对局结束 → `LocalGames` 里认输的那一条）；`tests/test_equivalence.py` 的 `ThreadedGame.test_a_game_at_the_round_limit_is_refused`（拒的是线程版自己，没有接替）；`tests/test_game_shutdown.py` 3 条（等队伍的轮询、等窗口的轮询、玩家的循环 → 这个模块里改成会话开局的两条和 `LocalGames` 里关对局的几条）；`tests/test_server.py` 的 `_switch_in_turn` 等到对局结束那一条（→ `LocalGames` 里认输的那一条）。
  - 新增 6 条：`tests/test_game_shutdown.py` 的 `NoThreadOfTheGame`（4 条：`main/game.py`、`main/player.py`、`main/ui_player.py` 里没有 `sleep`、没有起线程；`main/`、`session/` 里没有 `mainloop`，`Game`、`Player`、`UI_Player`、`myPlayer` 没有随它删掉的名字，`Signal` 的数值不动）；同一个模块的 `EndedGameTests.test_closing_a_game_whose_battle_is_in_a_turn_tells_the_window_at_once_and_waits_for_the_session`（对局在一个回合里的时候关掉它：窗口当场被告知结束，`shutdown_and_join` 等够它的时间才返回）；`tests/test_session.py` 的 `Cancelling.test_a_cancel_that_comes_while_a_round_is_played_is_seen_before_the_next_round_opens`。`PlayerOfAnEndedBattleTests.test_nothing_is_handed_in_once_the_game_is_over` 从 `tests/test_server.py` 挪到 `tests/test_game_shutdown.py`，改成会话上的。
  - 对着记录比的：`tests/test_session.py` 的 `TheThreadedGameIsTheCounterpart`（11 个固定场景、9 个界面样本带不带动画，每个座位的消息流）、`GivingUp` 里"两回合之间认输"那一条、`tests/test_wire.py` 里对着两个服务器的那一条；`TheThreadedGame` 换成 `TheSessionGame`（会话驱动的对局直接对 `BattleEnv`，场景不变），`ThreadedGame` 换成 `SessionedGame`。4c 声明的三条差异各去掉"线程版当时怎样"的那一半，会话这一半原样留着。
  - 引擎的测试里拿 `g.send`、`g.reset_round` 当装答案的袋子用的（`tests/test_engine_moves.py`、`tests/test_engine_rng.py`、`tests/test_smart_ai.py`）：测试自己攒答案，断言不变；出口那一条只少了数的两行诊断（线程版自己的）。
- 变异检查：14 处，14 处都有用例失败（每处 1 到 2 个）：`main/game.py` 4 处、`main/player.py` 2 处、`main/ui_player.py` 1 处、`main/client.py` 1 处、`session/session.py` 3 处、`ai/neural/env.py` 1 处、`tools/equivalence.py` 1 处、`tools/wire.py` 1 处。第一遍 13 处里有两处没有查出来，都是用例的事：等队伍时关对局的那一条其实没有证明会话在等（改成等到会话看邮箱的那一刻才往下，再查出来）；会话在一步打完之后、在数胜负之前各看一次"对局是不是被外面结束的"，拿掉任意一处另一处顶着（4c 的变异检查就见过），两处一起拿掉才查得出来。做完之后的一次独立复查又补了一条用例（一个回合在打的时候来的取消），配一处变异。
- 没有单独用例的两处：工具里那两处报错（脚本让电脑认输）。它们旁边的几种报错本来也没有单独的用例。
- 待修清单：第 36、73、95、121、148、154、157、158、159 条各写一行进展。第 148 条原有九处，随这一批删了四处，剩五处；`Server.start_session` 给 `game.thread` 赋的值从此只有用例读，记在那一条里，没有动。第 36 条的复现脚本改成了会话的打法，在会话上照旧复现。
- 怎样确认（L3，Python 3.12.3；最后的树是独立复查之后的改动都进了之后的那一棵，全套测试、冒烟和 `GameServerTests` 在它上面跑，基线跑在注释和说明之外与它相同的程序上）：
  - 全套 `python -m unittest discover -s tests -t .`：1484 个里通过 1482 个、跳过 2 个、失败 0 个、错误 0 个，624 秒；跳过的是 `tests/test_neural_ids.py` 的一条（要不在 git 里的归档模型）和页面的 dump 那一条（要一台在服务的网页服务器和浏览器；这一批没有动那两个模块）。其中 `LocalBattleTests` 的 8 个被收了两遍（待修第 140、160 条）。
  - `GameServerTests` 连着跑五遍，每遍 12 个都通过；冒烟 1a、1b、2a、2b、3 都过（1a 用 3 秒，1b 用 2 秒，2a 用 7 秒，2b 用 29 秒，3 用 55 秒）；1b 里打到回合上限的那一局是已知的（待修第 36 条）。
  - 等价的证据：28 份基线记录都是 0 differ——`ui` 不开动画 9 same、开动画 9 same，`online` 9 same，`/ws/pve` 7 和开着动画 7 same（对 `158a40f` 上录的基线）；引擎 4 份（2000、2000、200、14 局）、竞技场 3 份（2000、2000、200 局）、策略 AI 16 份 `verify` 都是 0 differ（对 `07a424a` 上录的基线），退出码都是 0。

### #82 — Stage 4, batch 4d: the game server's battles are played by the session; four differences are declared (protocol unchanged)

**重构阶段 4 的第四批（4d）。** 联机服务器的对局改由会话（`session/`，#79）驱动：第二个客户端入座的时候，服务器为这一局开一个会话（`main/server.py` 的 `start_session`），两个座位都是 `session/human.py` 的 `Unnumbered`；客户端写来的认输和答案交给会话；会话在两条事件之间看一眼有没有认输；拿走座位、停服务器时会话取消。线上的协议一个字节没改，旧客户端照常能连。线程版对局（`Game.mainloop`）从此没有使用方，留作会话的对照到 4e。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4d 一节（声明的四处、改动之前量到的样子、改动之后量到的），数字在它的第 10 节。

- 行为上有意改变的（四处：第一处原先写下，其余三处是动代码之前的测量和读代码补上的）：
  1. 回合进行中来的认输，"某某 surrendered!"那一行落在事件的边界上。原先可能落在一条事件的几行中间：一条事件发给两个座位之间的时候认输到，1 号座位先收到认输和结束，那条事件在结束之后才到，战报里它排在认输那一行之后。
  2. 认输那一行和结束之间没有下一问了。原先倒下那一方的座位在两者之间还被要求补位或者出招，点了也没有用（待修清单原第 162 条，随这一条删掉）。
  3. 引擎在对局里抛异常时，两个座位被告知对局结束，这一局从服务器上拿下，不记战绩。原先对局线程带着堆栈死掉，客户端什么也收不到，对局留在服务器上（待修第 73 条线程那一部分的联机一半；条目留着，口令那一件事还在）。
  4. 服务器的控制台少了线程版自己打的几行诊断：开头的 `Game N`、每份答案的 `new move from …` 和动作表。
- 时序上量到、原先的声明里没有写、按用户的话（2026-12-09）算进第 1、2 处的两处（方案 4d 一节"允许的差异"下面补的那一句）：
  - 服务器不留停顿的时候（只在测量工具的一种模式里有），认输是在会话已经发出下一问之后才被读到的：那一行落在下一问之后，认输那一行和结束之间仍然没有东西。两份记录里都是六遍中 3 遍，其中一遍的下一问发给留在局里的座位，两遍发给已经认输的座位。今天的版本在同样的时序下也偶发（机器空时录的六遍里 1 遍），只是少；服务器带着 0.2 秒的停顿时 12 局里没有出现。
  - 开局时两个首发答案都比认输先到的（只在脚本的客户端上见得到，人要在 20 毫秒内答完又认输）：对局的第一行先发给两个座位、记进战报，认输那一行落在它之后，战报 2 行。今天的 12 局里没有见到。
- 是什么、怎么用：
  - `Server.start_session(game)`：在 `verify_client` 和 `handle_rematch` 里第二个客户端入座的地方调用（都在 `_waiting_lock` 里）；已经结束的对局不起会话。`game.thread` 是会话的线程；`create_game` 不再起线程，还在等对手的那一局没有线程。对手来之前客户端写来的答案照旧留在座位里，开会话的时候交给它。
  - `Unnumbered`（`session/human.py`）：服务器这一头的座位。答案算在座位当前被问的那一问上；没被问的时候来的、同一问的第二个留给下一问，和线程版 `myPlayer` 一样（待修第 95 条：线上的协议到 4g 才带编号）。
  - `Session(..., between_events=True)`：把 `_between` 挂在 `game.between_events` 上，`BattleLog.add` 在一条事件发出去、停顿过之后调它；会话线程在那里看一眼邮箱，有认输就在那里落地。开回合那一行之后多看一次。
  - `remove_player`、`flush_server` 结束对局之后取消会话；`tools/wire.py` 的联机记录数会话取走的答案，等会话的线程（[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) 5.6 节）。
- 守住它的测试：
  - `tests/test_server_session.py`（新，12 个）：真的 `Server`、Redis 的替身、手摇的事件循环、两个说桌面客户端那套协议的客户端。第二个客户端入座才有会话；对手来之前写的答案答第一问；同一问的第二个答案留给下一问；不合法的答案对局中止、不记战绩；等对手的那一局照旧；已经结束的对局不起会话；回合进行中来的认输三种来法都是那一行紧跟着结束、中间没有提问；引擎抛异常时两个座位被告知结束；拿走座位、停服务器时会话取消，之后还能重赛。
  - `tests/test_session.py` 的 `LookedAtBetweenTwoEvents`（6 个）：认输落在两条事件之间、开回合那一行之后；没有开关的时候等这一步打完；认输那一行正在发时从外面取消；认输之后引擎抛异常；两条事件之间取消。
  - `tests/test_wire.py` 里数 `game.send` 的那一条改成数会话取走的答案；`tests/test_web_server.py`、`tests/test_ui_lobby.py` 的收尾各改一行（还在等对手的那一局没有线程可等）。
- 变异检查：`session/session.py` 6 处、`main/log.py` 1 处、`main/game.py` 2 处、`main/server.py` 10 处、`session/human.py` 2 处、`tools/wire.py` 1 处，共 22 处，22 处都有用例失败（每处 1 到 3 个）。
- 顺带发现、没有修：待修清单新记第 163 条：一个人在等对手的时候断开，之后来的两个客户端被放进两局、各等各的。今天就有的，在 `7129cf4` 上经真的联机服务器量过；修不修等用户的话。
- 怎样确认（L3，Python 3.12.3；最后的树是笔误改掉、文档改齐之后的那一棵，各项都在它上面重跑过）：
  - 定向的 14 个模块：通过 527 个、失败 0 个、跳过 0 个（在全套里数的）。
  - 全套 `python -m unittest discover -s tests -t .`：1,488 个里通过 1,486 个、跳过 2 个、失败 0 个、错误 0 个，839 秒；跳过的是 `tests/test_neural_ids.py` 的一条（要不在 git 里的归档模型）和页面的 dump 那一条（要一台在服务的网页服务器和浏览器；这一批没有动那两个模块）。其中 `LocalBattleTests` 的 8 个被收了两遍（待修第 140、160 条），不同的用例 1,480 个。
  - `GameServerTests` 连着跑十遍（笔误改掉前后各五遍），每遍 12 个都通过。
  - 等价的证据：线上记录 `online` 9 same, 0 differ，界面两份各 9 same, 0 differ，`/ws/pve` 两份各 7 same, 0 differ（对 4a 在 `158a40f` 上录的基线）；引擎 4 份、竞技场 3 份、策略 AI 16 份 `verify` 都是 0 differ（对 4b 在 `07a424a` 上录的基线）：28 份记录，退出码都是 0。
  - 回合进行中认输和引擎出错：经真的联机服务器量，改动前后两个方向各三遍（认输落在停顿里、落在一条事件发给两个座位之间和之后、开局就认输、引擎抛异常），改后三遍都相同，和改前比不同只在声明的四处之内；服务器控制台少的只有线程版自己的诊断。细目和另两处时序在方案 4d 一节。
  - 冒烟 1a、1b、2a、2b、3：都过（1a 用 3 秒，1b 用 2 秒，2a 用 9 秒，2b 用 31 秒，3 用 51 秒）；1b 里 seed 62364611 teams [209, 329] 那一局打到回合上限是已知的（待修第 36 条）。
- 预算：三轮测试—修复用满，第三轮（定向 527 个）里剩一处新用例的笔误（把会话当成了终局），停下交了 BLOCKED 的 Checkpoint。用户的话之后（2026-12-09）改掉那一处：那个模块 12 个一次通过，它的变异重跑查出来了，全套和上面各项在最后的树上重跑。
- 没有验证的：用户联机打几局（配对、认输、重赛、对局进行中断开再回来）还没有做，合并之前请打几局；服务器带着真实停顿时，回合进行中的认输只试了一个到来的时刻。

## 2026-12-08

### #81 — Structured policy for the neural player: shared encoders and one scorer over what an action does, with the relabelling tool and the diagnostics

**神经网络对战 AI 多了一种网络：结构化策略（`ai/neural/structured.py`）。** 原来的网络把 1707 个特征当一个向量，每个动作编号一个权重，网络里没有一处说“一招按它是什么来评判，不按它排在第几个”，也没有说“换人按换上来的那只评判”。仓库外的诊断量过代价：只把己方后备的位置换个编号、局面不变，归档网络的决策大半会变（`u30` 78.5%，首发决策 97.9%）。新的网络里招式和宝可梦各用一份共享的编码器，双方十二只宝可梦和一个全局标记过自注意力（没有位置信息），十八个动作由同一个评分器按“局面 + 动作内容”打分：后备换编号，换人的分数跟着宝可梦走；招式槽换编号，招式的分数跟着槽走。同一个 PR 带上诊断用的工具（重命名、语料和配置的身份、诊断的命令行）。这是训练方案第 1、2 步的代码；方案和两份报告在仓库外（`~/workspace/pokemon_experiments/` 下的 `20261201_report/MODEL_DESIGN_AND_TRAINING_PLAN.md`、`20261208_stage0_diagnosis/DIAGNOSIS.md`、`20261208_stage0_structured/STRUCTURED.md`）。

- 是什么、怎么用（设计、读法和限制在 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 20 节）：
  - `ai/neural/structured.py`（新）：`StructuredNet`，读编码器的 `x`、`ids` 和合法动作掩码，答原来的网络答的三样 `(logits, value, q)`；默认宽 192、3 层、4 个头，1,884,339 个参数。`kinds()` 由特征和掩码读出决策类型；每只宝可梦另给 30 个已知标记（HP 是不是真值、状态的回合数和各易变状态的计数有没有被告知；`flags=False` 是消融的那一支）。
  - `ai/neural/model.py`：检查点的 `config['arch']` 说是哪一种网络，`Net.load` 和新加的 `build`、`arch_of` 按它分派；`Net.load` 里“编号表变长之后把旧行放回原处”的几行提成了 `grown_tables`，两种网络共用。`NetPlayer`、`net:<检查点>` 座位和竞技场因此不用改就认得两种检查点；旧检查点的配置里没有 `arch`，照旧是原来的网络。
  - `ai/neural/train.py`：`--arch structured`，另有 `--width`、`--layers`、`--heads`；损失、批次的次序和中断续训和原来一样。

    ```bash
    python ai/neural/train.py --data ai/games/genius.jsonl --epochs 40 --arch structured --lr 3e-4 --out ai/models/structured.pt
    POKE_RL_MODEL=ai/models/structured.pt python ai/arena.py --a ai.neural.player:NetPlayer --b RandomPlayer --games 100
    ```

  - `ai/neural/permutation.py`（新）：重命名 `Relabel`，把观测和记忆里的后备位置、招式槽换个编号（局面不变），动作编号跟着映射；长的路（改写观测再编码）和短的路（搬编码器输出的坐标）逐个相同。排列一致性的诊断和结构化策略的验收都靠它。
  - `ai/neural/identity.py`（新）：配置和队伍的身份、五个“没见过”的层级；`ai/neural/relabel.py`（新）：请教师的副本重新回答，看标签稳不稳；`ai/neural/diagnose.py`（新）：诊断的命令行（`sample`、`errors`、`permute`、`speed`、`manifest`、`check`、`labels`），结果写成 JSON。
- 有意的改变（差异白名单）：
  - 多了一种网络，不加 `--arch` 时碰不到它：结构化检查点的配置里有 `arch`；`train.py` 的参数和检查点的 meta 里多出 `arch`、`heads`、`layers`、`width` 四项。
  - 除此之外行为不变：原来的网络走的路径（建网络、存、读、编号表变长之后加载、训练、中断续训）逐位相同，见下面“等价的证据”。引擎、策略 AI、先读 AI、竞技场和采集的代码一行没动。
- 守住它的测试（全套从 1,452 个到 1,470 个，新写 18 个）：
  - `tests/test_rl_structured.py`（新，10 个）：批量的形状、非法动作被掩掉、未训练时不偏不倚、存盘读盘一致（编号表变长之后旧行放回原处）；决策类型由特征读出来，和对局问的相同；每只宝可梦拿到什么、哪些被标成“已知”；排列一致性（预置队伍、都没有 PP、催眠加 U-turn 三种对局的每个决策点抽六种重命名，策略、q、价值映射回原名后相同，标记开着和关着各一遍）；在环境里打 4 局没有非法动作、局局能重放，在竞技场里被认出来；用录下来的对局训一遍，损失下降，检查点读得回来；训到一半存下完整状态再续训，和一口气训完逐位相同。
  - `tests/test_rl_permutation.py`（新，4 个）：短的路和长的路逐个相同；引擎把重命名过的对局打得和原来一样；不点名的槽的动作（挣扎）保住名字；被重命名的只有该重命名的。`tests/test_neural_identity.py`（新，4 个）：配置是上场的那一份、队伍按次序和按集合起名、一支队伍有多新、预置队伍和队伍文本是同一支队伍。
  - 三个新的测试模块放到 master `514fb4f` 的干净导出里跑，没有一个通过：两个模块导入就失败，`tests/test_rl_structured.py` 的 7 个用例出错、另外三个所在的类没有起来（`No module named 'ai.neural.identity'`、`No module named 'ai.neural.permutation'`、`No module named 'ai.neural.structured'`；`ai.neural.model` 里没有 `build`）。
- 怎样确认（L2，Python 3.12.3，torch 2.8.0+cpu，numpy 2.2.6；分支先变基到 #79、#80 合并之后的 master `514fb4f`，下面各项都是在变基后的树上跑的）：
  - 全套 `python -m unittest discover -s tests -t .`：1,470 个用例，605 秒，OK（跳过 2 个）
  - 等价的证据：
    - 带神经网络的语料，在 `514fb4f` 的干净导出里和在这一棵树上各录一遍、逐局比（`collect.py --games 300 --seed 2026`）：两份旧的归档网络互打，22,700 个决策点，300 局，逐局相同；一份归档网络对 `AlphaPlayer`，17,613 个决策点，300 局，逐局相同。
    - `07a424a` 上录的引擎、竞技场和策略 AI 的记录（阶段 4 的基线，仓库外 `~/workspace/pbe_equivalence/20261208_master_07a424a/stage4/`，master `514fb4f` 自己验的也是这一批），拿这一棵树的 `tools/equivalence.py verify` 验：引擎和竞技场的 7 份共 8,414 局，每一份都是 0 differ、退出码 0；策略 AI 和先读 AI 的 5 份共 48 局，按录时的模式让 AI 重新决策、再按动作重放，10 次验算每一次都是 0 differ、退出码 0。
    - 原来的网络在这一轮前后的两棵树上各训一遍（中断、续训），权重、优化器、学习率的日程、epoch、历史、留下的模型、最后一个检查点逐位相同，打的 6 局相同（仓库外，12 项）。
  - 冒烟 1a、1b、2a、2b、3 都过（1b 里打到回合上限的那一局是已知的，待修第 36 条，单独重放是同一个 `timeout`）。
  - 排列一致性（仓库外，报告第 3、5 节）：训过 40 个 epoch 的两个结构化网络，在留出对局的 4,000 个决策、每种重命名各 2 次下，六种重命名里最优动作一次都没有变，总变差最大 1.66e-06；同样的重命名下，同一次训练出来的原来的网络最优动作变了 47.1% 到 66.7%，归档的那个 53.5% 到 68.9%。1,000 局录下来的教师对局（112,681 个决策点）上，由特征读出的决策类型和记录逐个相同，教师的动作在掩码里都合法。
  - 代价（cpu，仓库外）：一个 epoch 结构化策略约 47 秒，原来的网络约 12 秒；一次决策 1,987 微秒对 522 微秒。神经网络那一组测试（十个 `tests/test_rl_*.py` 模块）在这一棵树上 117 个用例约 71 秒。
- 没有验证的：对 `RandomPlayer`、`AlphaPlayer` 的胜率没有量；`flags=False` 的消融没有训；自博弈和 PPO 没有对结构化网络验证；只在 cpu 上。仓库外的小流程（1,000 局，一个种子，按局留出）里，结构化策略在留出对局上比原来的网络更像教师（68.2%、69.7% 对 50.0%），但留下的检查点上首发决策不如它（63.5%、64.0% 对 72.5%）：按验证集上总的策略损失选检查点，会把只占 1.7% 的首发压后，怎样选还没有定，是下一步要带的。`ai.neural.diagnose permute` 只把策略动了的决策算作重命名过，对一个不动的策略不出数。

### #80 — Stage 4, batch 4c: the battles on this machine are played by the session; five differences are declared

**重构阶段 4 的第三批（4c）。** 桌面的人机对战和本地双人、终端菜单的 0、网页的人机对战（`/ws/pve`）都改由会话（`session/`，#79）驱动；联机的对局没有动（4d）。入口是 `session/match.py` 的 `play(game, ended=None, wait=False)`，发队伍之前定分级的规则也搬了进去（`deal_tier`），规则不变。窗口和页面没有改，`Client`、`LocalBattle` 对窗口、对页面的接口照旧（`send_action`、`request_surrender`、`presented`、`watch`），关窗口、再赛照旧调 `Game.shutdown_and_join()`。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4c 一节（怎么搬、五条声明的差异、和 4b 做成的会话不同的两处），数字在它的第 10 节。

- 行为上有意改变的（五条：前三条动代码之前写下；第四条做 4b 时发现，这一批动代码之前按建议写进声明，不要就改回；第五条做这一批时发现后补写）：
  1. 引擎在对局中抛异常时，桌面窗口收到对局结束（按中止处理：没有输家，输入锁住），不再一直等下去。原先对局的线程直接死掉，窗口什么也等不到（待修第 73 条的后一半，本地对局上的那一部分）；网页原来就这样。
  2. 同一问交来的第二个答案不算，也不留给下一问。原先对方还没交的时候，后交的会顶替先交的（`Game.append_move`）；窗口的按钮交过就锁住，人点不出第二个，桌面上看不出区别。
  3. 两个电脑座位依次决策、交卷，次序是请求列出的座位次序。原先每个电脑座位一条线程，谁先算完谁先交，首发的先后和同速时谁先出手跟着变（待修第 157 条）；终端的 AI 对 AI 属于这一种。
  4. 等回合内的换人时对方认输，当场生效。原先本地的对局要等换人交上来、到下一次提问才生效。
  5. 终端的 AI 对 AI（`python run.py --menu` 的 0；验收里冒烟 3 走的 `Game.run()` 原先自己起一个不给客户端的对局，现在也走这个入口）不再打印对局线程自己写的五样诊断：开场的座位表、`Game 0`、每份答案的 `new move from …` 和紧跟它的已交动作表、`in turn`；开头多打一行 `path …/resource/`（导入 `main.client` 时 `main/client_ui.py` 写的，菜单的 0 一直有，待修第 161 条）。对局的记录和最后的战绩照旧打出来。这一条没有专门的用例，凭的是冒烟 3 的输出。
- 是什么、怎么用：
  - `session.match.play(game, ended=None, wait=False)`：`game` 照旧准备（`Game(mode=…)`、`set_client`、`watch`、把队伍的选择交给人的座位），电脑的座位是 `Computer`，人的座位是 `Person`，会话记在 `game.session` 上。`ended` 是人的座位在对局收尾时被告知终局的回调；`wait=True` 在调用的线程上打、打完才返回（终端用）。
  - `Game.shutdown_and_join()` 对两种驱动都管：先 `force_end()`（座位当场被告知结束），再取消会话、等它收尾（不计胜负）。
  - 会话（#79）改了两处：`Session.join` 等的是会话收尾，不是打它的那条线程（`run()` 打的会话，别的线程也等得到它收尾；在打这一局的线程上调它不等、不抛异常，照此刻的状态答）；数胜负之前再看一次对局是不是被外面结束了，和 `Game.mainloop` 一样（4b 只在一步打完之后看，一步打完到数胜负之间关掉的那一局会数成打完）。后一处目前没有用例守着：变异检查三遍都没有查出来，按预算停在这里，去留等用户的话（方案 4c 一节）。
  - `tools/equivalence.py` 的 `ui` 子命令改由会话驱动（`play_sessioned`、`play_sample`，4b 的夹具 `tests/session_game.py` 挪了进来）；`tools/wire.py` 录 `/ws/pve` 时数交卷的办法跟着改。
- 守住它的测试：`tests/test_session.py` 多 14 个（通过 35 个、失败 0 个、跳过 0 个，81 秒）：
  - 开一局、关一局：照窗口和页面的样子开一局；选首发时、电脑正在决策时、等队伍时关掉；没给齐客户端的对局被拒绝。
  - 人收到的就是记录里客户端收到的（电脑按记录打、人按记录答，逐条相同）；对别的请求的答案、同一问的第二个答案都不收。
  - 最后一步里被外面结束的不计胜负（一步打着的时候；线程版对局放在旁边）；`ended` 只给人的座位；`wait` 在调用的线程上打。
  - 前四条声明里的三条各一个用例，线程版对局放在旁边作改动前的样子；终端的入口（用的是替身，看的是调用了什么、战绩那一行打没打，不看打了哪些行——第五条声明因此没有专门的用例）；定分级的规则和不抽随机数。
  - `tests/test_ui_setup.py` 的 `LocalBattleTests` 多 1 个：真窗口的点击算在当前这一问上，第二次点击不收、也不留给下一问。
- 变异检查：`session/match.py` 10 处、`session/session.py` 4 处、`main/game.py` 4 处、`main/client.py` 4 处、`main/web_server.py` 4 处、`tools/equivalence.py` 和 `tools/wire.py` 各 1 处，共 28 处：27 处都有用例失败（每处 1 到 2 个用例失败）。查不出来的一处是 `session/session.py` 里数胜负之前的那一次看（m11）：撤掉它用例照样过，它管的那个窗口没有用例守到（见"预算"）。
- 顺带发现、没有修：
  - 待修清单新记第 159 条：关掉一局开着动画的桌面窗口时，关窗口的那条线程要等导演手里正在攒的那一拍（约 1.2 秒）。今天就有的，会话驱动后数字相同。
  - 待修第 73、95 条里本地对局的那一半没有了，条目留着（联机的那一半等 4d 和协议第 2 版）。
  - 待修清单新记第 160 条：全套测试把 `LocalBattleTests` 收了两遍（`tests/test_ui_lobby.py` 为了用旁边的辅助函数导入了这个类），报出的个数多 8 个。今天就有的，这一批多的那一个用例也在里面。
  - 待修清单新记第 161 条：`main/client_ui.py` 导入时在标准输出打一行 `path …`，桌面客户端每回启动都打。今天就有的，这一批起冒烟 3 的命令也打。
- 怎样确认（L3，Python 3.12.3）：
  - 定向的 12 个模块：通过 484 个、失败 0 个、跳过 0 个，277 秒。
  - 全套 `python -m unittest discover -s tests -t .`：1,452 个里通过 1,450 个、跳过 2 个、失败 0 个，570 秒，第一次跑就过；跳过的是 `tests/test_neural_ids.py` 的一条（要不在 git 里的归档模型）和页面的 dump 那一条（要一台在服务的网页服务器和浏览器，4a 时单独在这样的环境里跑过；这一批没有动那两个模块，复用那一次的结论）；比 4b 多的 16 个是这一批新加的 15 个（会话的 14 个、`LocalBattleTests` 的 1 个），和这一组被大厅那一组又收了一遍的那 1 个（待修第 160 条）。
  - 等价的证据：界面基线不开动画、开动画各 9 same, 0 differ，对的是线程版录下的文件；`/ws/pve` 的记录重录 7 same, 0 differ，开着动画 7 same, 0 differ；联机那一份 9 same, 0 differ（作对照）；引擎、竞技场、策略 AI 在 `07a424a` 上的 15 份 `verify` 都是 0 differ（引擎、竞技场的 7 份各一遍；策略 AI 的 8 份在它自己的模式下各一遍、另在 `--mode engine` 下把动作重演一遍），23 次验算都是退出码 0。两个界面的 dump 没有重跑：这一批不改窗口和页面。
  - 冒烟 1a、1b、2a、2b、3：都过（1a 用 3 秒，1b 用 1 秒，2a 用 7 秒，2b 用 25 秒，3 用 35 秒）。
- 没有验证的：真屏幕上的桌面窗口、网页上的浏览器和 Windows 都没有经会话打过一局，等用户各打一局；联机没有动。

### #79 — Stage 4, batch 4b: the session drives a battle through `Battle.step` on one thread, and the threaded game is its counterpart (nothing uses it yet)

**重构阶段 4 的第二批（4b）。** `session/` 里有了会话：`Session` 在一条线程上照 `Game.mainloop` 的次序打一局或连打几局，选首发、出招、回合内的换人、补位都经 `Battle.step` 问和收；电脑的座位经适配器 `Computer` 当场答；人的座位把答案、认输、取消经邮箱 `Mailbox` 交给会话线程，答案带着它回答的那一问的编号。还没有使用方——桌面、网页、联机和终端照旧走线程版，所以行为不变，`main/`、`ui/`、`web/`、`engine/`、`ai/`、`lib/` 一行没动。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4b 一节：做成的形状、和它 3.2 节的示意不同的五处、验收的数字在那里和它的第 10 节。

- 是什么、怎么用：
  - `Session(game, agents, games=1)`，`agents` 按座位给 `Computer(player)` 或 `Person()`。`subscribe(listener, seat, ended=…)` 接这个座位收到的消息（和今天发给它的相同）和终局；`start()` 起会话的线程，`run()` 在调用它的线程上打，`join(timeout)` 等它结束；人的座位 `answer(action)`、`give_up()`，任何线程都能 `cancel()`。`outcomes` 每局一个 `Outcome(kind, winner, loser, rounds, by, error)`（decided、surrender、aborted、crash、cancelled），`win_loss` 是战绩，数法同 `Game._count_win`。
  - `tests/session_game.py`：对照用的夹具，`tools/equivalence.py` 里 `play_threaded`、`play_ui_sample` 的会话版——同样的场景和脚本，换由会话驱动。
- 行为上有意改变的：没有（这一批没有使用方）。会话自己的几处约定（`ended` 每个会话一次、线程是 daemon、两个电脑座位按请求列出的次序依次决策、认输在每一种等待里当场生效）写在方案 4b 一节；使用方搬过来时该声明的差异（4c 起）在方案里另行声明。
- 守住它的测试：`tests/test_session.py`（新，21 个）：
  - 线程版是对照（4 个）：11 个定下的场景，每个座位的消息逐条相同（两个座位合计 4,435 条），每个决策点、给服务器的战绩相同；答案按请求的次序交的那些，和 `BattleEnv` 的记录逐点相同；9 个界面样本不开动画、开动画各一遍，流、对局和全量记录相同。
  - 答案的次序（2 个）、答案算在哪一问上（4 个）、认输（2 个）、取消（2 个）、引擎抛异常和非法的答案（3 个）、连打几局（1 个）、电脑的座位（2 个）、构造时的检查（1 个）。
- 变异检查：`session/agents.py` 撤 1 处、`session/human.py` 3 处、`session/session.py` 11 处，15 处都有用例失败。
- 顺带发现、没有修：
  - 待修清单新记第 158 条：连打几局时，第二局起选首发那一问的状态里回合数是上一局的。
  - 待修第 157 条和方案里"4a 录的 10 局里两个座位都被问的 167 次中有 1 次是 1 号先交"数错了：是 166 次、都是 0 号先交（那一处是 1 号被连着问了两回）。两处都更正了。
  - 方案第 5 节原先让后面各批拿 `9bd1b52` 上录的引擎和 AI 基线验"0 differ"：那 15 份录好之后引擎和 AI 的行为改过（阶段 3 的信息契约等），在今天的树上直接验 15 份都报不同。在 `07a424a` 上另录了 15 份（[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) 5.4 节），这一批在它上面验过。
  - 今天本地的对局等回合内的换人时不看认输（`Game._switch_in_turn`），会话里当场生效。4c 的声明里要不要加这一条，等用户的话（方案 4c 一节）。
- 怎样确认（L3，Python 3.12.3）：
  - 全套 `python -m unittest discover -s tests -t .`：1,436 个里通过 1,434 个、跳过 2 个、失败 0 个，622 秒，第一次跑就过；跳过的是 `tests/test_neural_ids.py` 的一条（要不在 git 里的归档模型）和页面的 dump 那一条（要一台在服务的网页服务器和浏览器，4a 时单独在这样的环境里跑过；这一批没有动那两个模块，复用那一次的结论）。
  - 等价的证据：界面基线 `ui`、`ui-animate` 各 `verify` 9 same, 0 differ；线上三份（联机、`/ws/pve`、`/ws/pve` 开着动画）分别 9、7、7 same, 0 differ；引擎、竞技场、策略 AI 在 `07a424a` 上的 15 份 `verify` 都是 0 differ（引擎、竞技场的 7 份各一遍；策略 AI 的 8 份在它自己的模式下各一遍、另在 `--mode engine` 下把动作重演一遍），23 次验算都是退出码 0。
  - 冒烟 1a、1b、2a、2b、3：都过（1a 用 3 秒，1b 用 2 秒，2a 用 6 秒，2b 用 25 秒，3 用 84 秒）；1b 里 seed 62364611 teams [209, 329] 那一局打到回合上限是已知的（待修第 36 条）。
- 没有验证的：没有使用方，真屏幕上的桌面窗口、网页和联机都还没有经会话打过一局（4c、4d 的事）；会话只在这台机器的无头环境里跑过。
- #78：阶段 4 的方案 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 按 2026-12-08 用户的决定修订（只改文档）：4b 按答案到达的次序交给引擎，4c 起两个电脑座位按座位号依次交（声明的差异）；4d 的认输事先声明生效的边界；4j 做、放最后，入队保存快照；4k 的搬目录归阶段 6。另记待修第 157 条（交答顺序影响结算顺序，确定性依赖线程调度）。

### #77 — Guardrails of stage 4: the dumps of the two clients and the records of the servers are tools of the repository, with baselines on `158a40f`

**重构阶段 4 的护栏。** 两个界面各自显示什么的对账脚本、经真的联机服务器和网页服务器 `/ws/pve` 的消息记录，都进了 `tools/`，配上用例；界面的基线在 `158a40f` 上重录，放仓库外。对局、引擎、AI 和两个客户端的代码一行没动：`main/`、`ui/`、`web/`、`engine/`、`ai/`、`lib/` 都不在改动里（`tests/test_web_server.py` 里的三个替身原文搬到了 `tools/standins.py`，那个模块自己从那里导入）。方案是 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4a 一节，记录在它的第 10 节。

- 是什么、怎么用（细目在 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) 第 5 节）：
  - `tools/ui_dump.py`（`run`、`qt`、`web`、`compare`）、给页面的钩子 `tools/ui_dump_hook.js` 和它用的 `tools/fonts.conf`：同一个座位的消息流喂给桌面窗口（离屏的 Qt）和页面（无头的 Chromium，经大厅自己的 start 打开），每个事件之后把每个控件记一行，逐行比。字段跟着 #71、#72 之后的窗口走（菜单面板的四个按钮、三个图标按钮、按钮上的石头）。补了旧脚本的一处漏洞：藏着的控件不写位置和宽度（`null`），对比时 `null`、`NaN` 对任何数都算不同（以前带 `NaN` 的一对比出来是假，2026-12-01 的 dump 里这样的行有 1,621 行）。`compare` 把登记的字段留下不比：`--skip /路径`，或者只在一类事件的行里留下的 `阶段:/路径`；开着动画的语料加 `--no-beats`。
  - `tools/equivalence.py ui --animate`：座位开着动画收到的那一份（一条消息一个节拍）；`verify` 照记录头重放；素材里没有动画就拒绝。
  - `tools/wire.py`（`online`、`pve`、`verify`、`compare`）：同一批样本经 `main/server.py`（Redis 用替身）和 `/ws/pve`，记服务器发给每个座位的每一条和客户端写下的每一条；同一棵树录两遍逐条相同，拿它对 `ui` 的记录也逐条相同。
- 基线（`158a40f`，`~/workspace/pbe_equivalence/20261207_master_158a40f/stage4/`，仓库外）：`ui/`、`ui-animate/`（9 个样本，2,821 和 1,401 条消息），`dumps/plain/{a,b}`（各 25 份、4,633 行），`dumps/animate/{a,b}`（Speed 的 1×，各 25 份、2,574 行），`online/`、`pve/`、`pve-animate/`（9、7、7 个样本，各两遍）。
- 桌面对网页，登记的字段在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节"对账时登记的"：不开动画的语料 4,633 行里 2,075 行不同，留下登记的字段之后 0 行。比 2026-12-01 的登记多三处：`/icons/sound/1`（这台机器的离屏 Qt 没有声音，是环境）、`/foe/badges/3`（徽标那一行的横坐标，跟着宽度走）、联机窗口 `initial` 那一行的 `/prompt/0`、`/1`（待修第 155 条）。
- 顺带发现、没有修：待修清单新记第 152 条（开着动画时桌面窗口慢一拍）、第 153 条（倒下那一下的 HP 条被冲掉，4× 下偶发）、第 154 条（停服务器时对局的线程 `KeyError`）、第 155 条（桌面的联机窗口在第一条消息以前不显示 Waiting for a match…）、第 156 条（方案里一句说得不准）。前两条的代价：开着动画的语料上两个窗口只能比到节拍之外（留下登记的字段之后 9 行不同，`--no-beats` 之后 0 行）。
- 守住它的测试（全套从 1,374 个到 1,415 个，新写 41 个）：
  - `tests/test_ui_dump.py`（新，20 个）：比对（`null`、`NaN`、容差、勾选框不是 1）、按文件逐行比、按字段和按阶段留下、节拍的行留下、命令行的退出码、`run` 的清单、流的读法；桌面窗口对一份手造的流 dump 得出该有的键，页面的钩子得出同样的键（后一条要一台在服务的网页服务器和浏览器，没有就跳过并说明）。
  - `tests/test_wire.py`（新，19 个）：流和记录的读写、比对、脚本；经联机服务器两遍相同、和不经服务器的线程版对局的消息流逐条相同、两种回来（没答就走的、答了才走的）、记录和验证；经 `/ws/pve` 两遍相同、开着动画时带着节拍。
  - `tests/test_equivalence.py`（70 → 72）：开着动画的那一局（同一局、战报的行并成节拍、问在节拍之外）、`ui --animate` 录了再验相同；六处调用跟着 `_ui_verify_task` 多出来的一个参数改。
  - 变异检查：两个客户端各把回合数的文字改掉一个字符，对账报出 `/round/0`；三个工具里撤了十处，九处有用例失败（撤掉线上记录的播种时原来没有用例发现，补了一条），一处对记录是等价的。
- 怎样确认（L2，Python 3.12.3）：
  - 全套 `python -m unittest discover -s tests -t .`：1,415 个里通过 1,413 个、跳过 2 个（`tests/test_neural_ids.py` 要 `ai/models` 里归档的模型，它不在 git 里；页面的 dump 那一条，见下），535 秒，第一次跑就过。`python -m unittest tests.test_ui_dump tests.test_equivalence` 在有一台在服务的网页服务器和浏览器的环境里：92 个全过，没有跳过。
  - 等价的证据：`ui` 不开动画、开动画各 `verify` 9 same, 0 differ；同一个客户端的 dump 录两遍，不开动画 4,633 行、开着动画 2,574 行都是 0 行不同；线上三份各两遍逐条相同、对 `ui` 的记录逐条相同、`verify` 也都是 0 differ（9、7、7 个样本）。
  - 冒烟 1a、1b、2a、2b、3 都过（1b 里打到回合上限的那一局是已知的，待修第 36 条，单独重放是同一个 `timeout`）。
- 没有验证的：真屏幕上的桌面窗口、Windows；网页那一半只在无头的 Chromium 里；线上的记录不经过桌面客户端的窗口和真的浏览器。基线是在这一台机器上录的（dump 用的字体环境见 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) 第 5 节），换机器要重录。

## 2026-12-07

### #75 — The Mega and Z-Move buttons show the picture of the stone the Pokémon on the field holds, on both clients

**对战窗口的 Mega 和 Z-Move 两个按钮不再只有固定的两张标记：场上那只宝可梦带着 Mega 石，Mega 按钮就显示这块石头的图；带着 Z 纯晶，Z-Move 按钮就显示这颗纯晶的图。** 桌面和网页一起做的。图在素材仓库的 #5（47 张 Mega 石、35 张 Z 纯晶，各 80×80），这个 PR 的子模块指针指向它的那一个提交。

- 是什么、怎么用：
  - 石头从观察里的 `my_team['pkms'][pivot]['item']`（`pkm.base_item`）读，每个状态都读，石头换了才重设。带着石头的那一只一上场，按钮就换成它的图；换上带别的道具的、或什么也没带的，回到原来的标记（`powers/mega.png`、`powers/z.png`）；素材里连标记也没有时写招式的名字。
  - 石头的图按原比例放进 48×48 的方框，原来的两张标记还是 38×38 和 40×50。出招以后、Mega 进化和 Z 招式之后、对局结束时图都还在，只有窗口重置（再开一局）时才让位给标记。悬停提示不变，仍然只写招式的名字。
  - 图的文件名是道具名的小写，连续的其他符号换成一个下划线（`engine/queries.py` 的 `item_to_key`，网页是 `web/format.js` 的 `itemKey`）：`Charizardite X` 是 `powers/mega/charizardite_x.png`，`Electrium Z` 是 `powers/z/electrium_z.png`。两个按钮各找各的文件夹，没有表。
  - 桌面直接问文件在不在；网页由服务器告诉它素材里有哪些（`/api/config` 的 `power_stones`），再从 `/assets/powers/mega/<名字>.png`、`/assets/powers/z/<名字>.png` 取图。这是两端唯一有意不同的地方，记在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节；[`LOBBY.md`](LOBBY.md) 里写了这两个按钮。
  - 35 张 Z 纯晶是 18 种按属性的加 17 种专属的。专属的那 17 种引擎现在还用不了（待修第 82 条），带着它们时会显示图，Z 招式仍然点不出来。
- 素材：都是 Bulbagarden Archives 的 Global Link 精灵图。只有 Electrium Z 和 Fairium Z 有官方立绘，所以 Z 纯晶和 Mega 石一样统一用精灵图。
- 守住它的测试（全套从 1,366 个到 1,374 个，新写 8 个）：
  - `tests/test_ui_client.py`（38 → 43）新写 5 个：两个按钮上的石头 4 个（场上那只带的是什么；石头换了才重设；素材里没有图时是标记、连标记也没有时是名字；出招后和对局结束时还在、窗口清空时让位），`StonePicturesTests` 1 个（素材里正好是 47 + 18 + 17 张，都是 80×80 的 PNG）。
  - `tests/test_web_client_js.py`（75 → 78）新写 3 个（`itemKey` 和 `item_to_key` 对得上；`PowerMarkTests` 2 个），改 1 个（两条样式的原文）。
  - `tests/test_web_server.py`（64）改 2 个：`test_the_art`（两张图按文件原样给出、`/assets/powers/` 下九个不该有的地址是 404），`test_the_tables_the_page_starts_from`（`/api/config` 的 `power_stones`）。
  - 新写的在 `9d9bf42` 上都过不去，只有"素材里没有图时是标记"那一个例外：它钉的是旧代码本来就有的退路。
- 怎样确认（L1，Python 3.12.3）：
  - 对战窗口这一面的十二个模块在这个提交上 471 个全过，没有跳过。
  - 全套 `python -m unittest discover -s tests -t .`：1,374 个里通过 1,373 个、跳过 1 个（`tests/test_neural_ids.py` 要 `ai/models` 里归档的模型，它不在 git 里），503 秒。
  - 冒烟 1a：500 局，非法动作 0，重放的 20 局都一样；`python run.py` 离屏、空的配置目录上起得来。
  - 网页在无头 Chromium 里真打对局，每条期望打印 PASS 或 FAIL：1440×900、390×844、360×640、844×390 四个尺寸加桌面窗口离屏喂同一批状态，415 条全过；按下 Mega、按下 Z-Move 再点招式，真打完一个回合（桌面用鼠标点，390×844 上用手指点），33 条全过。
  - 路上各碰到一次待修第 120、142 条，和这一轮无关。
- 没有验证的：真屏幕上的桌面（这台机器没有显示器，只有离屏的截图）、Windows、真机上的手机。
- 合并顺序：素材仓库的 #5 先合并，这个 PR 的子模块指针指向它的那一个提交（`ac85493`）。

### #73 — The sprites, backdrop and icon that #6 moved to the assets submodule are removed from the history: a clone downloads 7 MiB instead of 162

**历史重写。只动提交号，不动任何一个文件的内容。** `resource/pkm`、`resource/bg.png`、`resource/icon.zip` 自 PR #6 起在素材子模块里，但更早的提交还带着它们（2,322 个对象，160 MiB 上下），每次克隆都要全部下载。2026-12-07 用 git-filter-repo 把它们从 `master` 的全部历史和标签 `0.1` 里拿掉，带租约强推：`master` 从 `73f43a6`（167 个提交）变成 `2ba4e0e`（165 个），从 GitHub 重新克隆，包是 7.3 MiB。

- 什么变了：提交号全变（对照表在 [`plans/HISTORY_REWRITE_20261207.md`](plans/HISTORY_REWRITE_20261207.md)；技术基线 `ce71285` 是 `9bd1b52`）；两个只动这些文件的提交（`a3e4cf1`、`d356ad6`）没有了；22 条提交说明里引用的号由工具一并换成了新的；签名没有了（原来 69 个）；标签 `0.1` 挪到重写后的同一个内容（发布页和它的 `PokeBattle.exe` 不变，标签的源码包不再带那些文件）。
- 这个 PR 带的改动：文档和测试的说明文字里引用 `master` 上提交号的 304 处（17 个文件、63 个提交）改成新号；那份记录是新文档；这份更新日志的开头多一段说明；提案开头的状态把"PR #70 开着"改成已合入。各 PR 分支自己的提交（比如 #70 的 `5ab05a8`）没有重写，照旧。
- 怎样确认行为没变：保留的每一个提交，树等于原来的树去掉那三条路径，父提交一一对应，作者、提交人、日期和提交说明的文字不变；`master` 末梢的树和重写前是同一个；从 GitHub 重新克隆是 165 个提交，那三条路径下一个对象也没有。这个 PR 只动文档和注释（L0）：改过的文档里相对链接都通，说明文字改了的四个测试模块照旧通过。
- 要知道的：GitHub 自己的占用没有降（PR 的 ref 还牵着旧提交）；旧的克隆要重新克隆，或者把分支挪到新的 `master` 上，不能把旧历史上的分支合并回来。
### #72 — The battle window made anew on both clients: the menu a panel outside the window, Mega and Z-Move two upright buttons with marks, Animate/Sound/Speed icons at the field's top right, the replay from the lobby's row, the tabs in the lobby's header

**对战窗口重新排了，桌面（`main/client_ui.py`、`ui/`）和网页（`web/`）一起，回放的打开方式和标签条的位置也跟着变。** 2026-12-06 晚到 12-07 凌晨用户对着页面的预览一条一条提，每一条都是先在页面上做、给用户看过再往下做；页面在四个预览 Checkpoint 之后用户说"这一版符合期望"（12-07 09:17），桌面照着这一版做，两端进这一个 PR。现在：菜单从窗口右边缘的抽屉（#69）换成窗口左边一块常驻的面板；回放从导航里"回放"那一行开，先问文件，窗口里不再有菜单和 Load；Mega 和 Z-Move 是招式左边两个竖着的按钮，里面是用户给的两张图；动画、声音、速度是场地右上角的三个图标，没有字；换人位不拉宽，左边一个画出来的精灵球作这一行的记号；战报拉长，和场上状态、招式的底边齐平；名字、状态标签和血条站到宝可梦正上方；标签条从对战页的顶上挪进大厅的顶栏，站在它的分割线上，多开一扇窗口不再把窗口变小。引擎、AI、对局流程和线上协议都没有动，服务器没有新的接口，只是多给出两张图。做法和原因在 [`LOBBY.md`](LOBBY.md) 第 3、4 节，两端有意不同的地方在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节。

- 是什么、怎么用：
  - **菜单面板**：Forfeit、Rematch、Replay（联机时加 Connect）在窗口左边缘外的一块面板里（110 宽，和窗口贴在一起，正中对着第一排招式的正中；按钮 84×28），桌面上一直在那里，不用悬停，也没有标签。桌面上面板由大厅画在对战页上（`ui/battle_widgets.py` 的 `MenuPanel`，`ui/lobby.py` 的 `_Holder`）；从终端菜单单独开的窗口（`run.py --menu` 的 1、2）有一个外框把窗口和面板放在一起（`Frame`）。网页给面板留出 122（面板加两侧各 6），窗口按剩下的地方缩、往右挪面板的一半：1440×900、侧栏展开时缩到 0.907 倍，1280×720 上 0.780 倍，侧栏折起后的 1440×900 和 1920×1080 以上是原尺寸；只开着一扇回放时没有面板，窗口独占这一页。桌面上窗口和面板都按原尺寸放进对战页的滚动区，两个合起来 1252×720，主区域不到这么宽就横向滚动：1440×900、侧栏展开时滚 116，折起后不用滚；1366×768 上滚 200（折起后 16），1024×640 上滚 542（折起后 358）；只开着一扇回放时还是 1130 宽。手机上按钮还是单独的一排。
  - **对战页不为焦点往右滚**（桌面上真打一局才发现的，这一轮自己带进来的问题）。带着面板以后对战页在默认尺寸上比它显示的宽，而 Qt 的滚动区会把沿着焦点链拿到焦点的控件连同周围 50 像素滚进视野；出招、换人时换人位是一个个禁用的，焦点顺着它们走，走到最右边那一个，页面就滚到右头——选完首发，左边的面板整个看不见了。离屏用例和探针里的窗口都架在假客户端上，没有焦点走动，所以验收到最后一步、真打一局时才看到。现在这一页是 `ui/lobby.py` 的 `_Page`：不为焦点往右滚，停在哪里就在哪里；往左、往上往下照 Qt 的规矩。
  - **回放**：大厅导航里的"回放"先问文件（桌面是系统的选文件框，网页是页面自己的），选了才开窗口，一开就从头播；文件读不出来或不是回放，说一句为什么，什么都不开。回放已经开着，再点"回放"是再问一个文件，换掉窗口里正播的。回放窗口里没有菜单（没有 Load，也没有 Replay 和它带着的 Stop）：要中途停下就关掉它，或者换一个文件。`run.py --menu` 的 3 也是先问文件。
  - **Mega 和 Z-Move**：招式左边一列的两个竖着的按钮（52×114），里面是图，没有字：用不了是灰色，用得了是蓝色，按下去是金色。按一下再点一个招式，这一招就带着它发出去；再按一下是放弃。按了 Z-Move 以后只有能变成 Z 招式的招式还能点。图是用户给的（素材仓库的 #4：`resource/assets/powers/mega.png`、`z.png`，这个 PR 的子模块指针指的就是它的那一个提交）；素材里没有那张图的时候，按钮写着 Mega 或 Z-Move。服务器在 `/assets/powers/` 下只给出这两个名字。
  - **三个图标**：Animate、Sound、Speed 是场地右上角的三个 22×22 的图标，没有字，亮着是开；Speed 点一下换下一档（1×、2×、4×）。对方的标签留出这一块。
  - **左下和右栏**：招式 259×114，两行。换人位从招式的左边缘起每个 157 宽，不拉宽；左边是一个画出来的精灵球（52×62 的位置里一个 32 像素的球），作这一行的记号，SWITCH 那几个字没有了（手机上不显示这个记号）。战报 534 高，场上状态和招式的底边齐平。
  - **场地**：两队的缩略图在各自那一列里居中。名字、状态标签和血条站在宝可梦正上方，开着和关着动画都是；名字条分成两段（名字在左，性别和等级在右；名字长了让位，性别和等级留着）。精灵按 1.62 倍显示（这一轮之前是 1.8 倍：精灵那一格小了）；我方的往左站，血条的左边缘和回合标记的左边缘对齐。桌面的排布写在 `ui/fx_plan.py`，和页面的逐项对账。
  - **标签条**：桌面上在大厅的顶栏里，站在它底下那条分割线上（离顶 35），从主区域的左边缘起（侧栏折起以后接在程序名字后面 24 处），到顶栏的徽章前 20 为止；标签比这还多时在条里横向滚动（条自己的滚动条不显示，用滚轮滚）。对战页保持整个高度，第二扇窗口开出来窗口不再变小（#71 时标签条在这一页顶上，占 28 高）。手机上标签条还是盖在窗口上面。
- 和以前不一样的地方（声明的差异）：两端窗口里控件的样子和位置；回放怎么开（先问文件，回放窗口里没有菜单，没有 Stop）；标签条在哪；桌面上带着面板的一扇对战窗口要主区域 1252 宽才不出滚动条（以前 1130）；页面的窗口缩得比以前多一点（给面板留出 122）；手机上窗口里要多滚十几到二十像素（360×640 上 108，以前 90；844×390 上 102，以前 82；320×568 上 180，以前 162）；用不了的 Mega、Z-Move 按钮里的图淡到什么程度，两端差不到一级；桌面的对战页不为焦点往右滚（Qt 的滚动区默认跟着焦点滚）。引擎、AI、对局流程、界面收到的消息、线上协议和服务器的接口都没有动。
- 守住它的测试（全套从 1,349 个到 1,366 个：新写 28 个，去掉 11 个，改写 28 个）：
  - `tests/test_ui_client.py`（29 → 38）：新写 17 个——`ClientUIStateTests` 2 个（回放的文件在窗口里从头播；不是回放的文件说明原因）、`FieldCaptionTests` 2 个（两段式的名字条：短的、长的）、`WindowPlacementTests` 1 个（单独开的窗口带着面板居中）、`BattleControlsTests` 9 个（窗口照页面的样式表摆、换人位的标签是精灵球、两个按钮、缺图时写名字、菜单是窗口左边的面板、不联网没有 Connect、回放窗口没有菜单、大厅页上的窗口没有外框、窗口和外框互相关）、`PowerTests` 3 个（按下选中一个并放开另一个、用不了的灰着点不动、下一个状态来了什么都不留着）；去掉 8 个（抽屉的 2 个、SWITCH 的字体、招式铺满左下、旧的窗口居中、旧的名字条 2 个、对局里不许载入回放），改写 1 个。
  - `tests/test_ui_fx.py`（36 → 36）：新写 2 个（三个图标在场地右上角；开着动画名字和血条在宝可梦正上方），去掉 2 个，改写 12 个（场地的站位和 1.62 倍）。
  - `tests/test_ui_fx_plan.py`（13 → 15）：新写 2 个（名字和血条站的地方、窗口照页面的样式表摆，都和页面逐项对），改写 1 个。
  - `tests/test_ui_lobby.py`（定义的 49 → 54 个，跑起来 56 → 61 个）：新写 5 个，都在 `BattlePageTests`（窗口连同面板在页上、标签条在顶栏的分割线上、标签多了在条里滚、回放先问文件、页面不为焦点往右滚——最后这个在没有修的树上失败），改写 5 个。
  - `tests/test_ui_status.py`（29 → 30）：新写 1 个（开着动画、一长串标签在一条里省略），改写 2 个；`tests/test_ui_switch_slots.py` 改写 1 个（换人位 157 宽）。
  - `tests/test_web_client_js.py`（75 → 75）：`PageFilesTests` 里菜单的用例换成面板的（新 1、去 1），另外 3 个改写（元素清单；对战页是主区域的第三页，标签条在顶栏的分割线上、给面板留了位置；图标的清单）；`BattleTabsTests` 的脚本改成有方框的页面、回放先让服务器读文件，28 步（原 25）；`AnimationTests` 2 个改写（精灵 1.8 改成 1.62，并和 `ui/fx_plan.py` 对；场地的画面）。改写的一共 6 个。
  - `tests/test_web_server.py`：两张图的地址照文件给出。
- 怎样确认（L2，只在 Python 3.12.3 上；基线 `f47dfda`）：
  - 定向：桌面的 `tests.test_ui_client`（38）、`tests.test_ui_fx`（36）、`tests.test_ui_fx_plan`（15）、`tests.test_ui_lobby`（61）、`tests.test_ui_status`（30）、`tests.test_ui_switch_slots`（5），网页的 `tests.test_web_client_js`（75）、`tests.test_web_server`（64），都通过，0 失败、0 错误、0 跳过。
  - 全套：`python -m unittest discover -s tests -t .`，1,366 个里 1,365 个通过、跳过 1 个（`tests/test_neural_ids.py` 要 `ai/models` 里归档的模型，这个检出里没有，和本轮无关），502 秒；基线 `f47dfda` 是 1,349 个。
  - 旧代码检查（`git archive f47dfda` 导出的干净副本，只把七个测试模块盖上去）：新写的 28 个在改动前的代码上过得去的 0 个；改写的 28 个里有 3 个也过得去（一个去掉了关于 Load 的断言，两个只是给建窗口的那个函数多传了一个参数），它们守的行为本来就没变。
  - 语料（`tools/equivalence.py`；白名单是空的：引擎、AI、对局流程都没有动）：在 `f47dfda` 的干净导出上录、在这个分支上核。界面消息 9 份，9 份相同；AlphaPlayer 对 AlphaPlayer 2,000 局（`--mirror`，种子 2026）2,000 局相同（分出胜负 1,926、超时 74；先发 4,000、换人 16,661、回合内 2,737、出招 174,434 个决策点）；固定场景 14 局，14 局相同。
  - 冒烟 1a、1b、2a、2b 如期（1b 只有已知的那一局 `timeout`，待修第 36 条）；`python run.py` 和 `python run.py --menu` 的 1、2、3 在离屏 Qt、空的配置目录上都起得来（3 停在系统的选文件框上），没有报错，没有往配置目录和仓库里写东西。
  - 网页在无头 Chromium 里（探针每一条期望打印 PASS 或 FAIL，证据在仓库外的 `~/workspace/pbe_win/`）：这一轮的场面在 1440×900、1280×720、390×844、844×390 上 102 条全过；面板在十个尺寸和状态下、从键盘操作，79 条全过；标签条在 1440×900（侧栏展开、折起、七扇窗口、页面缩到 960×560、大厅自己的一页）、1920×1080、1280×720 折起和 390×844 上 30 条全过（退出码是 1：随机抽到的队伍里有 Gastrodon-East，它没有图，待修第 142 条）；回放从那一行到窗口关掉 18 条全过；服务器给出的两张图就是用户的那两个文件，11 条全过；真打的对局里按下 Mega 再点招式，发出去的是 `[1, 0]`，按下 Z-Move 再点招式是 `[2, 0]`；多开、换标签、回放、标签上的 ×、行上的 × 走了 16 步，页面没有报错。手机上窗口里要滚多少量过：360×640 上 108，844×390 上 102，320×568 上 180，390×844、412×915 上不用滚，667×375 上 117，915×412 上 80。
  - 桌面离屏：窗口对着页面的数字 42 条全过，大厅带着面板、标签条和回放的那一行 29 条全过，精灵球 15 条全过，截图和页面的对着看；真打的对局（对手是电脑）里按下 Mega 再点招式，发出去的是 `[1, 0]`，战报里是 Alakazam-Mega used Psychic，按下 Z-Move 再点招式是 `[2, 0]`，战报里是 was surrounded by Z-Power 和 used Celebrate；对战页在三个尺寸、侧栏展开和折起时滚多少，量出来的就是第 3 节的数字；对战页跟着焦点往右滚的那一处，修以前真打的对局里选完首发页面停在 116（最右），修以后每一步都是 0。
  - ruff（E4、E7、E9、F）在这个 PR 动过的 18 个 Python 文件上前后都是 55 条，没有一条是这一轮留下的：`main/client_ui.py` 的 44 条是旧的（待修第 145 条），五个测试模块里旧的 11 条照留，其余 12 个文件前后都是 0 条；十个页面脚本 `node --check` 都过；这一轮改过的六份文档里 219 个相对链接没有坏的。
- 顺带记进待修清单的：142、143、144（Gastrodon-East 没有图、战报的英文措辞、`remove_type` 没有措辞；后两条要改的是 `main/log.py` 里战报的措辞，不在这一轮里），145（`main/client_ui.py` 里 ruff 的 44 条旧发现），146（320 宽的手机上出招时顶上那句提示的最后一个字母被截掉，重排前后一样）。141 改写了：它说的回放窗口刚打开的那一幕这一轮以后见不到了（先问文件），条目改成还见得到的情形，没有修。
- 没有验证的：Windows 上的观感；用户还没有在真屏幕上看过桌面这一版（离屏的截图和探针是这一边的全部证据）；真机上的手机；Firefox 和 Safari；联机对局里面板里的四个按钮（用例里的窗口不连服务器）；真人用鼠标和键盘操作面板、标签条（离屏没有指针，浏览器里的探针是脚本点的）；页面上同时开着七扇以上窗口时顶栏里的标签条。
- 等用户的话：素材仓库的 #3、#4 先合并，这个 PR 的子模块指针指的就是 #4 的那一个提交；正在播的回放要不要一个停下的办法；服务器存下的回放怎么拿到自己的机器上（待修第 94 条）；精灵球用不用用户自己的图；待修 141 到 146 修不修。

- #74：阶段 4 的实施方案 [`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md)（按 `master` 的 `0bae97b` 写，等用户的话开工）：有界面的使用方改由会话（`session/`）驱动，`Game.mainloop` 和玩家的线程删除；桌面窗口拆成展示器和视图模型，网页渲染同一份视图模型；联机协议换成带版本的 JSON 行，回放换成带版本号的 JSON 行（这两件原列在阶段 6，按用户 2026-12-07 的决定挪到阶段 4）。分 11 批、12 个 PR，从 4a（对账脚本进 `tools/`、在新 `master` 上重录基线）起；每批的等价都拿一个座位的消息流来对。提案的状态行、路线表第 4、6 行、"先后的依赖"、7.2 节的一行和第 10 节第 4 条，以及 `docs/README.md` 的两行跟着改；记待修第 147 条（审计文档里五个链接指向仓库之外）、第 148 条（九处写了定义、赋了值而没有人用的成员）。只有文档，没有动代码，没有跑测试（L0：改过的文档里相对链接都通，方案里的行号和数字从树上读回核对过）；147、148 两条是记下，没有修。

## 2026-12-06

### #71 — Battles in tabs: several at once on the lobby's page of the battle, each in a tab of its own, on the desktop and the page; the drawer's tab says MENU

**大厅的"我的对战"页上可以同时开几局。** 以前这一页上只有一扇对战窗口，开下一局要先关掉旧的，或者等它打完让它让位；现在每按一次"开始对战"（联机是"进入联机"）就多开一扇，各占这一页顶上的一个标签，开着对局也能接着开。导航里那一行从"对战"改叫"我的对战"。同一轮里另有一处小改：对战窗口右边缘那个抽屉的标签上写着 `MENU`，一眼看得出是个按钮（#69 之后它只有两个箭头，像拖动把手，投降和回放的按钮因此不好找）。桌面（`ui/lobby.py`）和网页（`web/`）一起改，做法和原因在 [`LOBBY.md`](LOBBY.md) 第 3、4 节，网页上的用法在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1 节。

- 是什么、怎么用：
  - **标签**：`python run.py`（桌面）或打开 `python serve.py` 给出的页面，开一局，点导航里的"大厅"，再点"开始对战"——这一页顶上出一条 28 高的标签条，"对战 1""对战 2"各占一个标签（编号只增不减，关掉的不回收）；回放至多一个，叫"回放"。只有一扇窗口的时候没有标签条，页面和 #69 以来的一样。点标签换到那一局；标签右端的 × 关掉它：关掉的正开着，就换到它前面那一扇（没有前面的换成后面的），最后一扇关掉回到大厅自己的一页。
  - **红点、灰字、计数**：别的窗口正开着的时候，等着玩家出手的那一局（要出招或换人）名字前有一个红点，打完的那一局名字是灰的；"我的对战"那一行行尾的红色数字数的是这样的局数（9 以上写 `9+`；侧栏折起时是图标右上角的一个圆点，那一行有 × 的时候挪到左上角）。两端都是每 250 ms 读一遍各扇窗口（桌面 `_watch`，页面 `marks`）。
  - **导航行**："我的对战"在有对局开着的时候出现，页名也是它；点它回到这一页（正开着的是回放时换成最后开的那一局）。行尾的 × 只在页上恰好一局的时候有——多了以后每个标签有自己的 ×。"回放"那一行在回放开着时再点，是把它换到前面来，不开第二个。
  - **开着的对局不再挡住开始**：开局的状态还是 `idle`、`starting`、`in_battle`、`failed` 四种，两处的开始只在 `starting`（正在开一局：联机的登录框还开着，或者对局正在建）的时候不能点；窗口一开到页上，设置对话框就 `rearm()`，下一份配置又能交出去。没有"打完的一局给下一局让位"这一步了。联机是每扇窗口各登录一次（同一个账号服务器只让在线一次，被拒的原因写在那扇窗口的战报里）。页上开几扇没有另设上限；网页服务器同时替所有页面打着的人机对局照旧至多 8 局（`--max-pve`），第 9 局开出来是一扇空窗口，战报里写服务器那一句，可以关掉。
  - **手机上**：底部导航多一个"我的对战"标签，行上的数字在它的右上角（那一行有 × 的时候在左上角）；标签条在这一页最上面，占 28 高，开着的时候屏幕顶部的安全区（刘海、挖孔）由它带，窗口自己的边距不再重复留顶部那一段。
  - **抽屉的标签**：两个箭头下面竖着 `MENU`（9 px 粗体），底色是主色的淡色，指针放上去加深，钉住以后箭头朝左；两端图标表里不再用的 `grip` 去掉了。
  - **网页上怎么做的**：第一扇窗口建在页面自己的 `#window` 里，之后每扇建在它的一份拷贝里（编号相同，只有正开着的那扇显示），所以窗口找自己的元素只在自己的根元素里找（`ClientUI.byId`），动画的开关写在窗口自己的元素上（`data-fx`）而不是整页上；`ClientUI` 多一个参数 `el`。`ClientUI` 的 `is_finished()`、`on_over` 和大厅的 `finished`、`over()` 随"让位"一起去掉了。
- 和以前不一样的地方（声明的差异）：只在大厅和抽屉的标签上。引擎、AI、对局流程、服务器和线上协议都没有动。
- 顺带修掉的：页面上窗口被导航行的 × 关掉以后，它的动画播放器还留在页面上（画布的循环照跑，解锁声音的两个监听器留着）。现在窗口关掉时播放器一起收掉（`Player.unbind()`）。
- 守住它的测试（全套从 1,342 个到 1,349 个：新增 9 个——桌面 7 个，其中 1 个是替换进来的；网页 2 个——去掉 2 个，改写 7 个）：
  - `tests/test_ui_lobby.py`：`BattleTabsTests` 6 个——再开一局多一个标签、开始还亮着（标签并排相隔 4，标签条 `(0, 0, 1136, 28)`，窗口 `(3, 12, 1130, 720)` 不滚动，行上计数 1、没有 ×）；点标签换窗口、标签上的 × 关窗口、关掉最后一扇回大厅；关掉正开着的换到前面那一扇；回放也是一个标签、两行各管各的；关大厅连窗口一起关；打完的一局标签灰着。去掉的两个用例都在这里："一局开着时不能再开"（由"再开一局在另一个标签里"接替）和"打完的一局让位"。
  - `tests/test_web_client_js.py`：`BattleTabsTests` 1 个——`app.js` 跑在一个带记忆的假页面上（`_TABS_PAGE`），大厅的开始、回放的行、标签和它们上面的 ×、行的 ×、登录取消、窗口建不起来、缩放和手机布局、关标签页、标签条什么时候在，共 25 步；`AnimationTests` 多 1 个（窗口关掉时画布停、两个监听器摘掉，`data-fx` 在窗口自己的元素上）。`PageFilesTests` 里对局那一页的用例按标签条改写（标签条、放窗口的房间、手机上安全区的规则都在）；快捷区和桌面逐项对账的用例里，开始的亮暗跟着改成"只在正在开的时候灰"。
- 怎样确认（L2，只在 Python 3.12.3 上；基线 `2fb11e3`）：
  - 定向：`tests.test_ui_lobby`（56 个）、`tests.test_web_client_js`（75 个），连同对战窗口、对战设置、网页服务器和动画排布的另外七个模块（九个模块合起来 410 个）都通过。
  - 全套：`python -m unittest discover -s tests -t .`，1,349 个里 1,348 个通过、跳过 1 个（`tests/test_neural_ids.py` 要 `ai/models` 里归档的模型，这个检出里没有，和本轮无关），496 秒；基线 `2fb11e3` 装得进 1,342 个。
  - 新写和改写的 16 个用例在改动前的代码上没有一个过得去（`git archive 2fb11e3` 导出的副本，只把两个测试模块盖上去）：桌面的 10 个各在用例体或收尾里出错，网页的 6 个里 4 个失败，另 2 个要素材，把素材链进副本以后也失败。
  - 语料（`tools/equivalence.py`；白名单是空的，只改了两个客户端）：在 `2fb11e3` 的干净导出上录、在这个分支上核。界面消息 9 份，9 份相同；AlphaPlayer 对 AlphaPlayer 2,000 局（`--mirror`，种子 2026）2,000 局相同（先发 4,000、换人 16,661、回合内 2,737、出招 174,434 个决策点）；固定场景 14 局，14 局相同。
  - 冒烟 1a、1b、2a、2b 如期（1b 只有已知的那一局 `timeout`，待修第 36 条）；`python run.py` 和 `python run.py --menu` 的 1、2、3 在离屏 Qt、空的配置目录上都起得来，没有报错，没有往配置目录和仓库里写东西。
  - 网页在无头 Chromium 里（1440×900、390×844、844×390）把这一页当作用户来走：再开一局、换标签、回放、标签上的 ×、行上的 ×、在大厅页上点"我的对战"、在不开着的窗口里投降，桌面尺寸 16 步、两个手机尺寸各 15 步照期望走完，页面没有报错（[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 6 节）；桌面离屏走了同样的开头几步；另开到八个和九个窗口看过标签条放得下、每扇的动画开关、画布和声音上下文各是各的，第九扇写的是服务器那一句。
  - ruff 在五个改过的 Python 文件上前后都是 0 条；十个页面脚本 `node --check` 都过。
- 顺带记进待修清单的：第 141 条（桌面的回放窗口刚打开时底部六个换人位是白块，网页上是深色的），没有修。
- 没有验证的：Windows 上的观感；真机上的手机——带刘海或挖孔的机器上标签条和顶部安全区怎么排只按规则写了（`env(safe-area-inset-top)` 在无头 Chromium 里是 0）；联机同时开两扇（要 Redis 和游戏服务器）；真人用鼠标点抽屉的标签；九个以上窗口同时开着时真实浏览器给不给那么多声音上下文（无头 Chromium 里九个都在跑）。
- 定下来的一件事：做的时候两种摆法都摆得出来——浏览器那样在页面顶部通栏放标签，或者导航里一行"我的对战"、它的页上一条标签条。选了后一种：只开一局时和以前一模一样，谁也不多占一行（[`LOBBY.md`](LOBBY.md) 第 4 节）。想要浏览器那样的话说一声，可以再改。

## 2026-12-05

### #70 — The information contract is one projection: a seat is told of the other side and of the field what the public history leaves, every reader adapted, the boundary held by a strong test (the close-out of stage 3)

**阶段 3 的收口：信息契约落到一处。`Game.get_state` 答的是投影（`engine/project.py`）——我方整份，对方和场地按契约改写：对方睡着的剩余回合、混乱和被缠住的计数不再给，天气、场地和对方屏幕还剩几回合按公开历史数，对方的道具分"未知、公告过名字、没有了"三态；公告过什么由引擎记成一本账。读观察的各方都适配，一条强测试守住边界。原 `PENDING_ISSUES.md` 第 71 条关掉**（阶段 3 的收口；用户 2026-12-04 定的次序是先定契约、再实施迁移、最后统一切换并验收）

- 是什么、怎么用：
  - **投影**：`engine/project.py` 的 `project(game, pid)` 是 `engine/observe.py` 的 `observe`（真值裁到对局里看得见的）再把对方和场地按 [`INFORMATION_CONTRACT.md`](INFORMATION_CONTRACT.md) 改写一遍；我方原样，键和次序不变，什么都不加、不拿掉。`Game.get_state`、副本的壳（`engine/turn.py` 的 `_Shell`）和 `Battle.observe`（训练环境的 `env.state()` 经它）都答投影，自己不拼。
  - **账本**：`Told`（`log.announced`）是记事件的日志各持的一本：`emit` 把事件交给日志之前先告诉它，`Env.step` 每回合末给它对钟，对局复制时跟着复制，日志收下输赢那一条之后不再记；只存值。不记事件的日志（策略 AI 的模拟对局）没有账本，投影照样答，按"什么都没公告过"。
  - **读观察的各方**：旧 AI（Alpha、Beta）不用改，`engine/views.py` 只认观察说出的道具和特性；编码器用带版本的映射（`ai/neural/encode.py`，`MAPPING = 1`：没被告知的计数填基线里的平均值，版本写进记录的第一行和检查点的 meta）；策略 AI 说出自己的假设（睡着的对方还剩几回合、新替身的血、道具、对方的愿望，`tests/test_smart_ai_told.py`）；两个客户端对方的计数只留公开历史数得出的那五种（taunt、encore、disable、embargo、heal block），道具的提示分三态。
  - **契约**成了正式文档 [`INFORMATION_CONTRACT.md`](INFORMATION_CONTRACT.md)（原草案 `plans/INFORMATION_CONTRACT.md` 删掉，CLAUDE.md 第 8 条）。要改一条裁定走第 7 节；神经网络的输入、旧模型和旧语料见 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 19 节；这一批的记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节。
- 草案（#57）留给用户定的五点按建议取定，合并时请确认（契约第 8 节）：对方的整支队伍公开；天气、场地、屏幕的剩余回合严格按公开历史；对方的道具公告之后给名字；自己一方的随机时长这一版不动（待修第 136 条）；其余裁定照表。
- 和以前不一样的地方（声明的差异）：
  - 对方和场地上契约第 5 节的每一处改写（上面几样，另有体重——没公告的特性不先说出去——和对方的 PP 不小于 0）。
  - 引擎的三处更正：Illusion、Color Change、Weak Armor 公告的是被打的那一只的特性（事件的 `actor` 和战报的文本跟着说那一只）；换特性（Skill Swap、Worry Seed）给新特性打上"公告过"的标记；凸凹头盔的事件带着持有者。
  - 读观察的 AI 的决策和评分：Alpha、Beta（读得到对方的道具和特性公告了）、Smart、Genius 和归档的神经网络模型。编码器的映射和它的道具记忆对**同一个状态**也会让喂给网络的数不同（真值是 1，投影也是 1，特征却从 0.25 变成 0.4889）。
- 做的时候定下的几件事：`observe` 不动，它是真值、是投影的原料、也是和投影对照的那一个；账本的钟是场地的（按 `round` 事件数会漏掉回合末补上来的那一只）；头几个提交把我方一侧的屏幕也按公开历史裁了，契约说自己一侧整份给自己，在任何比较留用之前改掉（`82c0e50`），之前做的比较作废重做。
- 守住它的测试（新增 78 个）：`tests/test_information_boundary.py` 17 个——强测试：同一座位的公开历史和已知信息不变、只改隐藏的真值时（十五项 × 四类停下的地方 × 两个座位），这个座位的观察、公开事件和模拟工厂的输入都相同；`tests/test_engine_project.py` 33 个——契约逐条，另守住"标记为真当且仅当公告里有它的特性"；`tests/test_smart_ai_told.py` 17 个；`tests/test_rl_encode.py` 的 `Mapping` 7 个（常量的表钉着，我方的编码按手算的值对）；`tests/test_engine_report.py` 2 个；`tests/test_ui_status.py` 1 个、`tests/test_web_client_js.py` 1 个。旧用例跟着改的：`tests/test_engine_observe.py` 原来钉的是"`Game.get_state` 和原来一样"，现在钉 `observe`（真值）和原来一样，三处调用另查它们答投影；`tests/test_smart_ai.py` 的"真局的每一个决策点上世界和原来逐属性相同"里，对方场地的剩余回合和愿望按契约。新用例拷到 `master` `ffd5983` 的树上，六个模块导入就失败（它们导入这一批才有的 `engine/project.py` 等），网页那一条的夹具模块也导入不了；变异检查把每一处改回旧样子时都有用例失败（下面）。两处旧用例这一批动过，说明如下：
  - `tests/test_old_ai.py` 里原来中止过的六局，按录制时的评分打，原先断言每一局都过了当初中止的那一回合。观察变了以后有一局（种子 786918579）在第 27 回合就结束，到不了第 47 回合。`e8c8899` 里把这条断言整个去掉了；量过以后又收窄回来：断言留着，管还到得了的五局，那一局只查不中止（`ANOTHER_PATH`）。
  - `tests/test_smart_ai_told.py` 起初按名字导入了 `tests/test_smart_ai.py` 的 `BehaviourTests`，unittest 把它的 4 个用例又收集了一遍（全套多出 4 个重复的）；改成经模块去取。`master` 上 `tests/test_ui_lobby.py` 和 `LocalBattleTests` 之间同样的事从 #50 起就有，记成待修第 140 条，没有动。
- 怎样确认（L3，只在 Python 3.12.3 上；基线 `17ccbd2`）：白名单在比较之前写下、之后改了三次（每一次的时间和原因在证据目录的 `WHITELIST.txt`）。比较做完之后 `master` 合入了 #69，分支 16:22 变基到 `ffd5983`（引擎、ai、lib、tools 和其余测试逐字节相同）。
  - 整局的对照：改动前录的 30 份记录（29 份对局 14,664 局，加客户端消息 10 局）在分支上重放：每一类差异都对上白名单，对不上的一处也没有，没有一局抛异常；只重演动作的（引擎和竞技场驱动）没有一个动作不同。差异共 6,134,719 处（对方道具的三态 92.3 %）。AI 重新决策的 22 份里 5,218 局有座位换了决策，共 46,666 个（40,364 个换了动作：神经网络座位 39,528 个、策略 AI 836 个；6,302 个动作相同、评分变了）。
  - 逐个归因：策略 AI、Alpha、Beta、Random 换了的决策都站在自己读过的声明差异上，没有例外；神经网络座位有 172 个读到的状态和录下来的一模一样，逐个核过，是编码器的映射和道具的记忆（171 个道具、1 个映射）。
  - 探针（29 份记录、14,654 局、342 万个座位的决策点，两棵树各看一遍真值和投影）：对不上的差异没有，多给过真值的没有。
  - 归档的模型：十个检查点各对 RandomPlayer 和 AlphaPlayer 400 局，两棵树上按配对比：4,000 对里 950 对胜负不同，20 个配对差平均 −0.85 个百分点（11 负 9 正，18 个区间含 0）。旧模型是按真值训的，要有一版针对这版输入的模型得在映射 1 下重训。
  - 旧语料：十份 87,297 局在两棵树上各重放一遍，87,288 局都打到最后、结局和录下的相同，0 个错误；数组的摘要 99.7 % 不同（映射 1 的特征，标签没有变）。
  - 全套测试：最后在 `0b3e814` 上（代码和测试的末梢）：1,341 个里 1,340 个通过、跳过 1 个（508 秒，负载 116 到 85）；先前在 `0394ef8` 上是 1,345 个里 1,344 个通过，多出的 4 个是重复收集的（见上面）。`master` `ffd5983` 是 1,263 个，这一批多 78 个。跳过的是 `tests/test_neural_ids.py`（要归档的模型，和这一批无关）。
  - 变异检查 84 项全部有用例失败：引擎 44、读观察的两方 33、两个客户端 7；没有存活的，没有到时限的。弱用例补过的几处：映射的表、我方的编码、后排的睡着者、页面那一处调用（`battle.js` 里 `pivotTokens` 只带 `foe` 标志的那一次）、凸凹头盔的事件。
  - 冒烟 1a、1b、2a、2b、3 通过（1b 只有已知的那一局 `timeout`，待修第 36 条）。
  - 两个客户端：`master` `ffd5983` 和分支 `37468b3` 各 25 组，桌面窗口（离屏 Qt）和网页（无头 Chromium）在每个事件之后记下每一个控件，9,266 行逐项比：6,638 行每一项相同，不同的只有两处——对方那一行提示里多一行"Item: …"（2,452 行，公告说了名字之后）和对方 Light Screen 的计数少 3（176 行，按公开历史数）；我方、招式、替补、按钮、战报和写回对局的动作都没有不同。没有人工打过一局。
  - 代价：带事件日志的无界面引擎慢约 6 %（十轮的中位数 6,999 → 6,586 回合每秒，每一轮都是旧树快）；问一次状态 36 → 46 微秒（+29 %）；编码器 +8 %，采集 −4 %；策略 AI 的决策在噪声里；线程版对局和记录的大小没有变。时间多在每一个事件都要告诉账本上。
- 顺带记进待修清单的：第 136 条（自己一方的随机时长也给了自己）、137（定长的状态留在倒下的宝可梦上）、138（九个变化招式没有任何效果）、139（Frisk、Incinerate 不出字；被 Magician、Pickpocket 拿走道具的一方在观察里仍是"未知"）、140（`tests/test_ui_lobby.py` 把 `LocalBattleTests` 收集了两遍）；第 124 条补上后半段（Air Lock 的宝可梦下场之后计数变负，再换的天气只公告、不生效），级别从 P3 提到 P2；第 120 条（大厅联机用例偶发失败，别的会话记的）补上原因。
- 没有验证的：Windows；带 CUDA 的 torch；没有在窗口、网页和联机里人工打一局（两个界面只做了控件的逐项对照）——**合并前请在桌面和网页上各打一局人机对战**，看对方的状态标签和道具提示。
- 下一步：阶段 4（会话：带编号的请求、提交、取消、认输、崩溃收尾，窗口、服务器、网页都走它），等用户的话再开。

### #69 — The battle window's menu is in a drawer at the right edge, Speed, Animation and Sound are icon buttons, the tags have no pill round them, and a battle is a page of the lobby on both clients

**对战窗口的六处改动，桌面和网页一起：Forfeit、Rematch、Replay、Load 收进右边缘的抽屉，招式铺满左下；Speed 从一排"1× 2× 4×"变成一个图标按钮；Animation 和 Sound 从勾选框变成两个图标按钮；SWITCH 用窗口自己的字体；宝可梦的状态标签外面不再包一层灰色；对局开在大厅的一页上，"返回大厅"按钮没有了**（用户 2026-12-05 提出）

- 是什么、怎么用：
  - **抽屉**：对战窗口右边缘正中一个 18×88 的竖标签。鼠标放上去，菜单（Forfeit、Rematch、Replay、Load，联机时加 Connect）滑出来盖在战报的右边；移开约 0.24 秒收起；点一下标签钉住，战报和场上状态让出 174 像素给菜单，再点一下放开。
  - **三个图标按钮**：招式下面那一行的右端，和招式的右边缘对齐。Animation、Sound 亮着是开；Speed 的图标是一个、两个、三个三角（1×、2×、4×），点一下换下一档，提示里写着现在是几倍、点下去是几倍。动画关着的时候 Speed 灰掉。
  - **招式**：两列各 289×98，从窗口的左边缘铺到场地（600 宽）的右边缘，不再给左边那一列按钮让地方。
  - **SWITCH 和状态标签**：SWITCH 是窗口自己的字体，10 pt 粗体，字距加宽。PSN、BRN、+2 Atk 这些标签各在自己的底色上：异常状态用它自己的颜色，其余在深色的小牌上，一行外头没有包着的东西；放不下的时候才省略成一个深色的药丸。
  - **对局是大厅的一页**：开始对局以后大厅不藏起来，对战窗口在主区域的"对战"页上，侧栏、状态栏和另外两页都在，可以去别处看，再点导航里的"对战"回来。这一行行尾的 × 关掉窗口，等于以前关掉对战窗口。回放也开在这一页上，由"回放"那一行代它。
  - 细节在 [`LOBBY.md`](LOBBY.md) 第 1、3、4、8 节和 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1、4、6 节。
- 做法：桌面新文件 `ui/battle_widgets.py`（`Drawer`、`Handle`、`icon_button`）；图标是画出来的，`main/setup_theme.py` 的 `draw_icon` 多了 `speed1`、`speed2`、`speed4`、`sparkle`、`sound`、`grip` 六个，网页 `web/setup.js` 画的是同样的六个。`main/client_ui.py` 是布局和标签，`ui/fx_player.py` 是三个按钮，`ui/lobby.py` 是放窗口的滚动区 `battle_page`、可关闭的导航行 `NavItem` 和 `BattleWindow` 的 `embedded`、`closing`、`over`。网页里同样的事在 `web/index.html`、`client.css`、`battle.js`、`fx.js`、`format.js`、`lobby.js`、`lobby.css`、`app.js`。
- 和以前不一样的地方（声明的差异）：
  - **打完的一局不挡下一局。** 对局结束、并且和服务器的连接也断了以后（人机本来就没有连接；联机要等那条线断开，对方可能还要再战），两处的"开始"重新能点；这时再开局，旧窗口关掉让位，新一局接替它的页面。以前要先关掉窗口才能回大厅。让位的窗口只交出页面：配置已经交给新一局了，不放回去。
  - **桌面上对局那一页放不下时出滚动条，不缩小。** 对战窗口是按坐标摆控件的固定 1130×720，Qt 没法把这样一棵控件树等比缩小；主区域不到这个尺寸就滚动：窗口不到 1434×848（侧栏折起时不到 1250×848）就有一边要滚，1366×768 上横向 78、纵向 90（侧栏折起后只有纵向的 80）。以前对局是单独的一扇窗口，多小的屏幕上都原尺寸居中。网页照旧等比缩小，只是缩进大厅的那一页里（1366×768 上 0.889 倍）。
  - **手机上对局那一页多了底下导航的 56 高**，不出大厅的顶栏、状态栏和快捷区。在这台机器的无头 Chromium 上量到窗口里要滚的量：390×844 不用滚（以前也不用）；360×640 从 36 像素变成 90；844×390 从 20 变成 82；320×568 从 154 变成 162（它原来横向还多出 28，现在没有了）。别的字体下数字会不同。
  - 引擎、对局发给界面的消息和联机的协议都没有变。
- 守住它的测试（新增 16 个，改写 3 个；旧用例里断言"大厅藏起来""Speed 是下拉框""标签的位置"的按新的行为改了期望）：`tests/test_ui_lobby.py` 多 3 个（对局在页上时别的页也看得到、打完的一局让位、关大厅连窗口一起关），人机对局和回放的两条按"对局在页上"改写；`tests/test_ui_client.py` 多 `BattleControlsTests` 4 个（招式的位置、SWITCH 的字体、抽屉的悬停、钉住和放开、不联网时抽屉里没有 Connect）；`tests/test_ui_fx.py` 多 3 个（Speed 轮换、两个开关和动画关着时 Speed 灰掉、三个按钮的位置）；`tests/test_ui_status.py` 多 2 个（标签各在自己的底色上、外头没有包裹）；`tests/test_web_client_js.py` 多 4 个（对战窗口是主区域的第三页、抽屉和三个按钮的元素在页面里、三个按钮跟着设置走和速度轮换、标签的 HTML 和桌面的 `_tokens_html` 相同）。这些新增的和改动过的用例（新增 16、改名改写 3、旧用例改了期望的 10，一共 29 个）在改动前的代码上跑过一遍：`17ccbd2` 的导出上只盖上这几个测试文件和 `ui/battle_widgets.py`，29 个没有一个通过（18 个断言失败、11 个报错）。
- 怎样确认（L2）：都在 `17ccbd2` 上带着这个分支跑的。全量一遍 1,263 个，通过 1,262 个、跳过 1 个（`tests/test_neural_ids.py` 要归档模型的那一条，和这个 PR 无关；`17ccbd2` 自己是 1,247 个）。三份语料在 `17ccbd2` 的干净导出上录、在这个分支上验，白名单是空的：界面消息 9 个样本 9 个相同，AlphaPlayer 对打 2,000 局 2,000 局相同，固定场景 14 局 14 局相同。冒烟 1a、1b、2a、2b 通过（1b 只有已知的那一局 `timeout`，待修第 36 条）；`python run.py` 和 `run.py --menu` 的 1、2、3 离屏启动，配置目录指到空目录，四次启动之后下面一个文件都没有。页面上把大厅的对战页按用户会走的路一步一步走（无头 Chromium）：1440×900 走完 11 步（开着对局回大厅、对局结束、再开一局接替页面、对战中心的开始点不出第二局、× 关掉窗口、回放开在这一页、抽屉的看一眼、钉住、放开），390×844 和 844×390 各走前 7 步，每一步和事先写下的一致，控制台没有错误；1440×900、1920×1080、1366×768 和三个手机尺寸各截了一套图（45 张），量到的和上面声明的一样（对局窗口 1130×720 放进大厅的那一页，1366×768 上缩成 0.889 倍，手机上窗口是 390×788、844×334、360×584），六个尺寸的对局各开过一张。桌面和网页量了同一组值（招式、三个图标按钮和抽屉标签的位置，提示的文字，钉住前后战报和场上状态的宽度，SWITCH 的字体，标签的底色），两端相同。桌面上量了对战那一页从多大的窗口起不用滚：1434×848（侧栏折起时 1250×848），1366×768 上横 78、竖 90（折起后竖 80），1024×640 上横 420、竖 218，和 [`LOBBY.md`](LOBBY.md) 里写的一致；对战窗口和大厅离屏各截了一套。`ruff` 的 F、E9 在改动的 Python 文件上改动前后都是同样的 40 条；`node --check` 十个脚本都过。
- 顺带抓到的一个网页缺陷，在同一个 PR 里修了：抽屉的处理原先用 `addEventListener` 挂在页面的元素上，页面里一局接一局开窗口，旧窗口的处理留了下来；第二局里鼠标离开抽屉，上一局窗口的定时器把这一局钉住的菜单收走了（战报让着地方，菜单不见）。现在处理是元素自己的属性，每开一扇窗口重设，窗口关掉时带上自己的定时器。只在页面里开过两扇窗口之后才出现，所以是在浏览器里一步一步走的时候见到的，不是用例见到的。
- 预算：让位那条用例连续 3 次验证失败，按 DELIVERY 第 7 节停下，用户授权再修一轮；那一轮里第一次验证失败（守卫放错了位置），第二次通过。阶段的测试—修复循环到停下时 3 轮，授权后又 2 轮（失败都在授权后新写的用例里）。
- 顺带记进待修清单的：第 134 条（`tests/test_ui_fx.py` 整局用例留下的看门狗定时器会关掉同一进程里后面的模态对话框）、第 135 条（根 README 里对战窗口的截图还是 #7 时候的界面）。
- 没有验证的：Windows 上的观感；桌面上真鼠标在抽屉上的悬停（离屏的 Qt 没有指针，用例是用进入和离开事件模拟的）；真手机；联机对局里网页抽屉的实际操作（桌面大厅的联机用例覆盖的是窗口的状态）。

### #68 — The README is in English throughout with one screenshot of the battle window, and the server is started by serve.py next to run.py: --online runs the game server in the same process, and the server window is removed

**根 README 里夹在英文中间的中文界面标签清掉；早期界面的三张截图删掉，只留一张；服务端收成一个入口：根目录的 `python serve.py` 给出网页、人机对战和回放，带 `--online` 时联机服务器在同一个进程里一起起，服务器窗口去掉。根目录只剩 `run.py`（客户端）和 `serve.py`（服务端）两个启动脚本**（用户 2026-12-05 提出；入口的样子和窗口的去留是用户定的）

- 是什么：
  - `python run.py` 不变：大厅，`--menu` 是终端菜单。
  - `python serve.py`：网页客户端的页面、人机对战和回放。不需要 Redis；页面大厅里的联机是灰的，写着联机未开启。
  - `python serve.py --online`：再加上联机服务器（`main/server.py`，要 Redis）。网页和桌面客户端（`python run.py` 里联机）连的是同一个服务器。联机服务器和网页在同一个进程里，一起起、一起停。
  - 端口和其余的参数都在命令行上（`python serve.py --help`）：`--web-host`、`--web-port`、`--online`、`--port`、`--redis-host`、`--redis-port`、`--max-pve`。
- 怎么用：根 README 的 "Entry points"、"Online play"、"In a browser" 三节；参数表、起来以后打哪几行、Ctrl+C 的次序在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1 节。
- 做法：`run.py` 没有动。根目录的 `serve.py` 十来行，把命令行交给 `main.web_server.main`。`main/web_server.py` 的 `main()` 多了 `--online`，`--port`、`--redis-host`、`--redis-port` 有了帮助文字：带了 `--online`，联机服务器和网页放进同一个 `QCoreApplication`。`main/server.py` 里 `ServerWindow` 和它的启动段删除，多一个 `Server.stop()`：关监听、结束进行中的对局、清登记（就是原来"停止服务器"按钮做的那几步，`flush_server`），再把还连着的客户端断开。两个模块开头的按路径启动段（`sys.path` 的处理、`if __name__ == '__main__'`）删除，模块的说明跟上。
- 声明的差异（都在命令行和服务器怎么起、怎么停上；引擎、AI、界面、线上协议没有动）：
  - `--no-online` 没有了，换成 `--online`。原来不带参数先试 Redis，连得上就连联机服务器一起起，连不上打一行、只起网页；现在不带 `--online` 不去碰 Redis，联机只有带了 `--online` 才开。
  - 带了 `--online` 而联机服务器起不来（Redis 连不上、联机的端口被占）时，打一行原因，以退出码 1 结束，网页也不起；原来是打一行、网页照常。网页的端口被占着照旧退出码 1。
  - `python main/server.py`、`python main/web_server.py` 不再是入口：按路径运行时找不到仓库里的模块（退出码 1）。启动脚本只有根目录的两个。
  - 服务器窗口没有了，窗口里的那些行都在终端上：谁连上了、谁走了、等重赛、读不懂的消息（`status_updated`、`new_message`），加上联机服务器原来就 `print` 出来的调试行（登录的用户名和口令也在其中，待修第 73 条）。`Server()` 里那句 `print('server init')` 删掉：带 `--online` 起不来时终端上只有原因那一行，起来时先是 `Game server listening on port …`。
  - Ctrl+C 的次序变了，见下一条。
- 顺带修掉的一处（去掉窗口以后 Ctrl+C 成了唯一的停止途径，所以一并修）：带联机服务器的网页服务器在有页面登录着的时候按 Ctrl+C，进程以 SIGABRT 结束（退出码 134，`RuntimeError: wrapped C/C++ object of type ServerSignals has been deleted`，有时是 `QTcpSocket`）。`master` 的 `17ccbd2` 上 `python main/web_server.py` 复现两次（没有页面登录时退出码 0）。原因：原来是先退出事件循环，再停网页和联机服务器（`close()` 加 `flush_server()`），联机服务器的客户端 socket 一个都没有断开；`main()` 返回、服务器对象销毁时，挂在它下面的客户端 socket（`QTcpSocket(self)`）跟着销毁，socket 断开时调到的那句 `client_disconnected` 去找已经销毁的服务器，PyQt5 对槽函数里的异常是直接中止进程。现在 Ctrl+C 的次序是：停网页；事件循环接着跑 0.3 秒，让联机服务器自己看到页面的连接断了；`Server.stop()`，把还连着的（没登录的连接、桌面客户端）断开；再跑 0.3 秒，让这些 socket 的槽函数跑完；最后才退出循环。两样各管一段：循环还开着，断开是在槽函数里被活着的服务器看到的；`stop()` 保证循环退出时没有还连着的客户端（一个 socket 还有东西没写完时，要等写完才说断了，那要靠循环）。原来自带窗口的那一个（`python main/server.py`）是在事件循环里点"停止服务器"的，那一段没有改（窗口删掉了）；带着登录着的客户端关掉窗口会不会同样中止，没有试过。
- 守住它的测试，在 `tests/test_web_server.py` 的 `EntryPointTests`（按路径运行 `serve.py`，从别的目录、不带 `PYTHONPATH`）：
  - 带 `--online`：`test_online_starts_the_game_server_with_the_page`（先打的两行、页面的 `/api/config` 带联机的端口、一个页面登录进联机、桌面客户端的端口连得上；Ctrl+C 退出码 0）、`test_ctrl_c_ends_the_process_cleanly_with_battles_on`（一局人机、两个页面的一局联机、一个没登录的连接都在进行时 Ctrl+C：退出码 0，没有 Traceback，两个登录的、三个离开的状态行都在输出里）、`test_online_without_redis_is_an_error_and_nothing_is_served`（只有原因那一行，退出码 1，网页的端口上没有东西在听）、`test_a_taken_port_of_the_game_server_is_an_error_with_online`。
  - 不带 `--online`：`test_without_online_the_page_is_served_and_online_is_off`（原来是 `test_the_page_is_served_without_a_window`：页面起来了，联机的 WebSocket 回"联机未开启"）、`test_the_help_names_the_script_and_its_options`。
  - 原来就有的两条改成运行 `serve.py`：`test_what_it_prints_comes_out_line_by_line_without_a_terminal`、`test_a_taken_port_is_reported`。
  - 停止次序那两条守得住：在一份把 Ctrl+C 换回 `master` 的做法的副本上（先退出循环，循环之后 `close()` 加 `flush_server()`），这 8 条跑三遍，遍遍是这两条失败（退出码 −6）；在一份循环之后才停、但用 `Server.stop()` 的副本上跑三遍都通过。
  - 随窗口删除的用例：`tests/test_web_server.py` 的 `ServerWindowTests`（3 条），`tests/test_server.py` 的 `RunningByPathTests`（1 条）。两个测试模块里把联机服务器的事件循环叫"窗口的线程"的注释和说明改成事件循环的线程（`main/server.py` 的注释一样），三条用例名跟着改；桌面客户端的对战窗口不在此列。
- README：大厅、对战设置、联机、网页客户端几节里的中文标签（快捷对战、人机 PVE、开始对战、返回大厅……共 28 处）换成英文说法（Quick battle、PVE、PVP、Go online、Preset teams、Start、Back to the lobby……）。"Entry point: `run.py`" 一节改成 "Entry points"，开头一句说启动脚本就是根目录的两个，列出四个命令；Redis 那一句改成 `serve.py` 的 `--redis-host` 和 `--redis-port`；"Online play" 和 "In a browser" 两节改成 `python serve.py --online` 和 `python serve.py`，写明不带 `--online` 时联机是灰的、Ctrl+C 先结束进行中的对局；Features 一行和介绍 `tests/test_server.py` 的那一句跟上；仓库布局的表里多一行 `serve.py`。界面上的文字没有变，还是中文。
- 文档跟着改的：`CLAUDE.md` 的命令一节（`serve.py`、`serve.py --online` 各一行，后面一句说根目录的两个脚本各是什么）；[`WEB_CLIENT.md`](WEB_CLIENT.md) 开头一段、第 1 节（一条命令、参数表、带 `--online` 起不来时怎样、Ctrl+C 的次序和原因）、第 4 节一处、第 6 节测试表的两行；[`LOBBY.md`](LOBBY.md) 三处；[`README.md`](README.md)（文档索引）里截图那一行。[`MILESTONES.md`](MILESTONES.md)、本日志更早的条目和待修清单里按路径写的旧命令、服务器窗口，是当时的记录，没有改。
- 变基：#69 先合并了（`ffd5983`），这个分支在它上面变基，两边都改过的五份文档（README、本日志、待修清单、[`WEB_CLIENT.md`](WEB_CLIENT.md)、[`LOBBY.md`](LOBBY.md)）各取两边的改动；README 里 #69 新写的两处界面标签（导航里的"对战"那一行）照本轮的规矩换成英文说法。下面的验收都在变基之后的树上跑。
- 截图：`docs/assets/images/` 里 `gui.png`、`gui_old.png`、`gui_new.png` 是早期浅色界面的三张（1132×759），除文档索引外没有地方引用，删掉；留下 README 用的 `gui_cur.jpg` 和大厅的两张。`gui_cur.jpg` 画的还是单独一扇对战窗口的旧样子，换新截图是待修第 135 条。
- 怎样确认（L2，命令行的参数变了）：`tests.test_server`、`tests.test_web_server`、`tests.test_ui_lobby` 共 140 个通过（`17ccbd2` 上是 136 个：删了 4 条窗口的用例，入口的用例多了 5 条，#69 给 `tests/test_ui_lobby.py` 加了 3 条）；语料改动前录在 `17ccbd2` 的干净导出上、改动后在最终的树上验：AlphaPlayer 对 AlphaPlayer 2,000 局逐局相同、0 局不同，固定场景 14 局相同、0 局不同；全套一遍 1,264 个，通过 1,263 个、跳过 1 个（`tests/test_neural_ids.py` 要归档模型的那一条；#69 合并后的 `master` 自己是 1,263 个）；冒烟 1a（非法动作 0，重放的 20 局都相同）、1b（`AI internal errors: 0`，`undecided: {'timeout': 1}` 是待修第 36 条的那一局）、2a、2b（都是 `undecided: none`）；启动冒烟 16 项都过：两个脚本从别的目录、不带 `PYTHONPATH` 按路径运行，`serve.py` 的页面和 `/api/config`（联机未开）都对、Ctrl+C 退出码 0，`serve.py --online` 没有 Redis 时只有一行、退出码 1、网页的端口上没有东西在听，README 里写的两条命令从仓库根目录跑（8080、6380）结果相同，`python main/server.py`、`python main/web_server.py` 按路径运行退出码 1，带上 `PYTHONPATH` 时退出码 0、什么也不起；改过的文档里的相对链接都通（230 个）；ruff（`--select F,E9,E7`）没有新的发现。
- 没有验证的：Windows；带真 Redis 的机器上人工跑一遍 `python serve.py --online`，网页和桌面客户端在里面联机（这台机器上没有 Redis，联机那一半用的是 `tests/test_web_server.py` 里的 Redis 替身）；这一轮没有在浏览器里打开页面（页面的文件没有改）。
- 顺带记进待修清单的：第 132 条（`main/server.py` 两个没用到的 import，加了拼错的状态行 `Client Disconnectd`，这一行原先只在服务器窗口里显示，现在打在终端上）、第 133 条（两条用例每跑一遍往仓库的 `replays/` 里写回放文件，全量还留下一个 `log.txt`）。

### #67 — The web page draws each Pokemon once and at its size, a move made on the user itself is played on it alone, and the other side's move is played as its clip was made

**网页对战动画的三处错误：贴图叠影（开局时两只各出现在两边，换人后三层，Z 招式之后巨大），用在自己身上的招式摆了对方的宝可梦，对方的招式片段放反了。后两处桌面窗口一样有，两端一起修。**（用户 2026-12-05 在网页上报告；原因、规则和证据在 [`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) 第 11 节；引擎没有动）

- 修复前（网页）：开局时双方的宝可梦各自出现在两个站位上；对方换人之后三层叠在一起；Victini 放完 Z 招式变得异常大。
- 原因：#59 把精灵改成 90% 的时候，放大不是整数倍的图先按整数倍铺在一张大家共用的临时画布上，再缩回去。这张画布只清掉这次要用的那一块，画的却是整张，而且它只会变大：以前铺过的图（另一只的，或者这一只前几帧放大时的）留在上面，跟着一起画到场上。
- 修复后：`web/fx.js` 的 `spread` 说出这次铺的图是画布上的哪一块，`drawPicture` 只画那一块。桌面窗口的 `Pic.put_out` 本来就给每张图各留一份，没有这一处。
- 修复前（两端）：Slack Off 是对方打哈欠、自己回血；对方用的 Leaf Blade，叶子从自己这边飞向对方；用在自己身上的招式都摆了对方（对方用守住，盾在我方身上）；通用片段里画给"两者之间"的图片出了场地（守住那一类的盾一张也看不见）。
- 原因有三处，对照 Essentials 的播放器（`009_OldBattleAnimationPlayer.rb`、`004_Visuals_PlayAnimations.rb`）核出来的：
  - 节拍层给每一个招式的目标都是对方在场的那一只，没看这一招使在谁身上。引擎对这类招式定的目标本来就是使用者自己。
  - 对方使用时专用的 `oppmove:` 片段（296 个）被当成左右镜像的 `move:` 片段放。Essentials 是把两只精灵对调、原样放：挨打的那只在片段的使用者站位上，出招的那只在目标站位上，叶子从目标站位飞向使用者站位。
  - 连带的两处：只在一身上放的片段里"两者之间"的图片按目标站位换算，离宝可梦隔着两个站位的距离；镜像又转动的图片先转后镜像，RGSS 是先镜像后转。
- 修复后：
  - `main/beats.py`：`Moves` 里目标是自己（`self`、`allySide`）的 103 个招式，节拍里这一步的目标是使用者自己（`on_itself`），片段只在它身上放。
  - 两端的 `actors`：`oppmove:` 片段的两只宝可梦格子对调，不镜像；`move:` 片段照旧。
  - 两端的 `mapper`、`frame`、`cel`：只在一身上放的片段，宝可梦只按一帧里它最后一个格子画（Essentials 的播放器把两只精灵的格子轮流设到同一张精灵上，最后一个说了算；原来一帧里画了两三遍），每个格子各按自己的站位，"两者之间"的图片按使用者站位。
  - 两端的 `drawPicture` / `Pic.draw`：先镜像、后转动。
- 声明的差异：用在自己身上的招式和通用片段，座位收到的节拍里 `target` 变了（关着动画时对局发给界面的消息不变）；对方的 296 个 `oppmove:` 片段不再镜像；只在一身上放的片段里焦点 3 的图片换了算法、宝可梦一帧只画一次；镜像又转动的图片指的方向变了；这之前开着动画存下的回放，节拍照当时记下的放。
- 守住它的测试：新增 8 个、改了 4 个，拷到 `master` 的干净导出上各失败一次（`de7454d` 上一次，#63 到 #66 合入后的 `9f9e53e` 上又一次）。`tests/test_web_client_js.py` 多 4 个（68）：铺开的图只画自己那一块、`OppMove` 片段两只对调、一只身上只画一次、先镜像后转动。`tests/test_ui_fx.py` 多 2 个（33）：后两条在桌面上。`tests/test_ui_fx_plan.py` 多 1 个（13）：两端的 `actors` 逐个相同。`tests/test_beats.py` 多 1 个（25）：Slack Off 的一步目标是使用者自己。改的 4 个：两端的 `test_the_screen_of_a_clip_on_the_field`、`test_how_a_picture_is_drawn`，和 `tests/test_web_server.py` 的 `test_a_page_that_animates_gets_beats_and_the_whole_log`（整局打下来，招式的目标是对方，用在自己身上的除外；在 `master` 上失败的那一局里，对方的 Toxapex 用 Recover，目标原来是我方在场的那一只）。
- 怎样确认（L2）：下面先是在 #59 合并后的 `de7454d` 上带着这次修复跑的，最后是挪到 `9f9e53e`（#63 到 #66 合入之后）以后重跑的。全量两遍：第一遍 1,210 个里 2 个失败（`tests/test_web_server.py` 的一条旧断言，按这次声明的差异改了；`tests/test_equivalence.py` 的一条用例偶发失败，和这次改动无关，记在待修第 130 条），第二遍 1,210 个通过、跳过 1 个（要归档模型的那一条，和这个 PR 无关；第二遍之后只把那条网页服务器用例换了个意思相同的写法，那个模块重跑通过）。四个领域模块 139 个通过。页面上把节拍手工交给播放器，看了 12 个场景（Z-Celebrate、Z Searing Shot、Slack Off、Leaf Blade、Calm Mind 各双方，Protect、Swords Dance、Psychic、U-turn），1280×800、手机的 390×844、360×640 和横过来的 844×390 都拼图逐张看过：每个站位一只，Z 招式前后 Victini 原样大，Slack Off 只有使用的那一只打哈欠，对方的 Leaf Blade 叶子从对方站位飞到我方，Calm Mind 的宝可梦只画一次、光球围着它升。`master` 上同样的场景：到处是叠影，对方打哈欠，叶子从 (185 到 197, 261 到 285) 飞向 (437 到 547, 41 到 127)。从大厅开一局（1280×800）：114.6 秒放完，63 个节拍 62 个放到底（最后一个是对局一结束就点 Replay 掐掉的，待修第 118 条），比名义时长晚 0 到 4 毫秒，1×、2×、4× 的回放各放到底，页面错误 0，179 张截图隔一张看一张。桌面上离屏和电脑打一局：31 个节拍各放完一次，40 张截图的场地看过。`tools/equivalence.py ui` 在干净的 `de7454d` 上录的 9 个界面消息样本（关着动画的那条路）在这个分支上 `verify`，9 个相同。冒烟 1a、1b、2a、2b 通过（1b 只有已知的那一局 `timeout`，待修第 36、119 条）。对局语料和 AI 决策没有录：引擎没动。挪到 `9f9e53e` 之后重跑：全量一遍 1,247 个通过、跳过 1 个（同一条），进程自己退出；五个模块 201 个通过；界面消息的 9 个样本在 `9f9e53e` 的干净导出上录、在这个分支上验，相同；冒烟同上；页面上从大厅开一局（1280×800，62 个节拍 61 个放到底，回放在 1×、2×、4× 下各放到底，页面错误 0；对局和回放的截图拼图看过：二十次上场之后每个站位还是一只，我方 Leaf Storm 的叶子从我方飞向对方；对方的 Chansey 用 Soft-Boiled 回血，蛋和光环落在它自己身上）；桌面上离屏和电脑打两局（27 个和 40 个节拍，除了驱动关窗口时还在放的那一个，都说了一次放完；截图的场地看过）。
- 为什么 #59 的验收没有拦住：叠影就在 #59 的截图里，总览缩到每张两百多像素宽，被当成了特效的一部分；驱动页面记的是每一步放了什么、放了多久，没有数过每个站位画了几张精灵图。
- 预算：测试—修复的轮数超了 DELIVERY 第 7 节的三轮（页面模块 8 遍、桌面 5 遍、节拍 6 遍），多数是用例自己的脚手架和期望写错。照实记在方案第 11.6 节。
- 顺带记进待修清单的：第 128 条（对方使用没有 `OppMove:` 版本的招式时，贴着一只的特效上下也翻了）、第 129 条（贴着宝可梦的特效离它的距离不跟着场地缩放，手机上散得开）、第 130 条（`tests/test_equivalence.py` 的一条用例按对象地址计数，全量里偶发失败）、第 131 条（对战动画方案和文档索引里阶段 B、C 的状态还停在 #59 合并之前；问过要不要一并改，没有答复）。
- 没有验证的：Windows 上的观感，真实显示器上的高 DPI，声音；Firefox、Safari、真手机。

- #66：更新日志里 2026-12-03 的两节合成一节，#41 的条目回到 #42 和 #40 之间（原待修第 112 条，从清单里删）；#57 条目里"特性带来的天气和场地只有 5 回合，延长道具对特性也生效"一句更正（核对神奇宝贝百科：第六世代起的规则，不是缺陷）；新记待修第 125 条（Spiky Shield 在 `engine/mon.py` 里拼成了 `spikeshield`，连用不失败、不反伤）、第 126 条（Desolate Land、Primordial Sea、Delta Stream 没有任何效果，预置队伍里 180 套带着原始固拉多或原始盖欧卡）和第 127 条（Pickpocket 写成了攻击方的 Magician：被打的一方带着它时不生效，带着它的攻击方反倒会偷道具；8 套预置队伍带着这两个特性之一）；待修第 121 条（全量跑完进程偶尔不退出）补记又一次见到的经过。只有文档，没有跑测试；三条都是记下，没有修。

### #65 — The world of a decision of Smart and Genius is made of what the seat is entitled to: the field the observation tells of and its own side as the engine copies it (stage 3)

**策略 AI 的假设世界只由这个座位有权知道的东西造：场地照观察说的造，己方那一边由引擎替它复制，里面没有真实对局的任何东西**（阶段 3 后面几批的第二件事，叠在 #64 上：模拟工厂只收授权的观察；决策和评分逐局相同；声明的一条差异在证据里没有出现）

- 改了什么：原来决策的上下文（`Context`）拿着真实的座位，场地是真实场地的一份副本（连观察不说的一起带着），己方的宝可梦是真实宝可梦的轻量副本，和真实的共用列表、指着真实的宝可梦。现在 `engine/turn.py` 多两样东西：`side_of(player)` 是座位自己那一边，照引擎复制一份对局的办法复制，不带对局；`field_like(field)` 是观察说的那个场地，观察不说的按"没有"造。`SmartAI.decide_action` 向真实座位只要这一样，决策、决策之间的学习和两处兜底都读这一边和观察；先读 AI（Genius）同样。
- 声明的差异：一条。Air Lock（或 Cloud Nine）之下观察不说背后的天气，造出来的世界里就没有天气。证据里没有出现（180 局里 13 局有一方带这两个特性之一，31,272 个座位的决策里 0 个站在被遮住的天气之下），原因是引擎的缺陷，记成待修第 124 条。
- "状态变成纯数据"在这里定了：量过了，不从复制入手做一次重写。一个第一眼的模拟 380 微秒里造世界只占 13 %；引擎复制一个假设对局贵，贵在策略 AI 写在引擎对象上的 32 个记号（待修第 123 条），不在状态本身。
- 怎样确认行为没变：在这一批上录的十份记录拿到改动前的树上重放 180 局全部相同，#63 的十份到这一批上重放也全部相同；两棵树各打同样的十局，794 个决策、169,108 次模拟、10,207 个支付矩阵没有一个不同；基线 `9bd1b52` 的 60 局在两棵树上首次差异逐局在同一处。全套测试 1,236 个里 1,235 个通过、跳过 1 个；补三个用例之后又跑一遍，1,239 个里 1,238 个通过、跳过 1 个（跳过的是 `tests/test_neural_ids.py`）。变异检查 20 项：第一遍 3 项没有用例看到，补了三个用例之后 20 项全部有用例失败。冒烟 1a、1b、2a、2b、3 通过。
- 代价：配对的中位数在 0.99 到 1.02 之间，没有看得出来的代价。
- 新的用例：`tests/test_engine_turn.py` 的 `TheSideOfASeat`、`AFieldAsTold`，`tests/test_smart_ai.py` 的 `TheWorldOfADecision`（其中"真局的每一个决策点上，世界和原来逐属性相同"），`CalibrationTests` 多一个。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。细节在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节的记录里。

### #64 — The tests of the engine drive the flow themselves: Utils.step_turn and TurnFlow.play are deleted (stage 3)

**引擎的测试自己推回合流程，等着不走的驱动 `Utils.step_turn` 和 `TurnFlow.play` 删除**（阶段 3 后面几批的小批，叠在 #63 上：只改测试和不再有调用处的代码；引擎的行为没有变，声明的差异没有）

- 改了什么：引擎的测试原来靠一层等着不走的驱动打回合——`Utils.step_turn` 把回合交给 `TurnFlow.play`，引擎在回合里要人换人时当场用 `game.call_switch` 答复，回合末和补位有的测试还自己写一份。现在 `tests/battle_steps.py` 的 `round_of(game, actions, serve=None, send_in=None)` 把线程版对局的一个回合一次一个请求地推完（回合内被强制的换人由 `serve` 当场答复或谢绝，倒下之后的补位由 `send_in` 说是哪一只，没说是活着的第一只），回合完流程停下。`tests/test_battle_steps.py` 拿竞技场对照：同样的队伍、动作和答复，打出来的回合相同。
- 删除的：`Utils.step_turn`、`TurnFlow.play`、`TurnFlow._whole`、副本的壳的 `call_switch`、训练环境里 `game.call_switch` 的绑定、竞技场的 `_ArenaBattle._call_switch` 和 `ask`；`tests/test_engine_turn.py` 里等着不走的那个驱动连同它的被测一起删，多守一条：引擎的文件里没有一处调 `call_switch`。`tests/test_arena.py` 少一个用例（步骤之外的强制换人：没有这样的驱动了）。
- 怎样确认行为没变：#63 在它的末梢上录的十份记录（180 局）到这一批的末梢上重放，AI 重新决策，180 局全部相同。全套测试在末梢的检出里 1,221 个里 1,220 个通过、跳过 1 个（跳过的是 `tests/test_neural_ids.py`）。变异检查 8 项全部有用例失败（第一遍有一项存活：没有场面让回合末两边的先后看得出来，补了用例）。冒烟 1a、1b、2a、2b、3 通过。
- 代价：没有量，这一批不在任何热路径上。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）。细节在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节的记录里。

### #63 — The simulations of Smart and Genius run on the engine's own turn flow: a request at a time, the switches inside the turn and the end of the turn are the flow's (stage 3)

**策略 AI 的模拟对局交给引擎自己的回合流程（`TurnFlow`），一次一个请求地推；模拟层手写的回合末和补位没有了**（阶段 3 后面几批的第一件事：只迁执行方式；假设世界怎么造没有动；决策和评分逐局相同，声明的差异没有；一次决策慢约 3 %）

- 改了什么：原来 `ai/smart_ai/sim.py` 的 `play_turn` 自己把一个回合走完：经 `Utils.step_turn` 这层壳调 `TurnFlow.play`，引擎在回合里要人换人时经 `SimGame.call_switch` 当场答复，回合末（补位的循环、`env.step`、`finish_turn`）是手写的另一份。现在 `simulated_battle` 给 AI 造一个停在出招请求上的流程（新入口 `TurnFlow.resume()`：从对局站着的地方接手，不重置什么、不告诉日志什么），`replay_turn` 交进双方的动作（按座位号，0 号在前），流程问什么答什么：回合中途被强制的换人由那个座位的"选谁上来"答复或谢绝，倒下后的补位是它说的那一只或活着的第一只，到下一个出招请求或终局。回合末、补位、回合数都是流程自己的。`play_turn`、`SimGame.call_switch`、`SimGame.pickers`、`SimGame.env` 删除。
- 先读 AI 的第二眼：每一对（我方动作 × 对方回应）在第一眼结局的副本上打。副本照每个假设对局的造法造（`clone_env`、`clone_player`、`link_traps`），不用引擎的 `clone()`：第一版用了，带第二眼的 Genius 决策慢 23–29 %——引擎复制一个假设对局要 151 微秒，模拟层的复制 43 微秒，贵在策略 AI 往引擎对象上写的 32 个形状之外的属性（记成待修第 123 条）。"引擎的 `clone()` 复制得出一个假设对局"留着，有用例守着；`Sandbox` 在没有发生器时说"没有这个东西"，`copy.deepcopy` 才走得通。
- 不经 `Battle`：`Battle.step` 会拒掉真实座位交不出来的动作，而假设未必是这样的动作（探针的十局里 1,418 次换人会被拒，都在第二眼里，原因都是磁力；第一眼的 169,108 次里没有），流程照单全收，和原来一样。记成待修第 122 条。
- 怎样确认行为没变：在 `master` `f486519` 上录的十份记录（种子 2026，180 局，两边各坐一次）到这一批的末梢上重放，AI 重新决策，180 局全部相同；反过来，在这一批上录的十份拿到改动前的树上重放，180 局全部相同；第一个提交上录的十份到末梢上重放也全部相同。每一个模拟对（两棵树各打同样的十局，被动地记，按次序逐个比）：794 个决策、169,108 次第一眼的模拟、10,207 个第二眼的支付矩阵，没有一个不同。基线 `9bd1b52` 里带策略 AI 的 60 局在改动前后都和基线不同（#51、#52 之后就是这样），首次差异逐局在同一个地方。
- 记录看到、单元测试没有看到的两处缺陷（各补了用例）：交进去的动作要按座位号排（按 AI 自己的次序交，坐在 1 号座位的 Smart 有三分之一的对局决策变了：回合末的先后跟着交进来的次序）；沙盒在没有发生器时什么都答，引擎复制它时无限递归（第二眼用引擎复制的那一版里 Genius 的记录全部不同）。
- 新的用例：`tests/test_engine_turn.py` 的 `ABattleTakenOverWhereItStands`、`tests/test_smart_ai.py` 的 `TheSimulationOnTheFlow` 和 `SandboxTests` 多的一个、`tests/test_genius_ai.py` 的 `TheSecondLookOnACopy`。全套测试：`32efce0` 上 1,123 个通过、跳过 1 个；`master` 挪动之后每挪一次再跑一遍：`2f6545c` 上头一遍有一个计时的用例失败（机器负载 390 到 530），第二遍 1,146 个通过、跳过 1 个；`ce809a9` 上 1,150 个里 1,149 个通过、跳过 1 个（打完结果之后解释器没有退出，留着 207 个线程，半小时后手工结束的；模块单独跑都正常退出，原因待查，见待修第 121 条）；末梢上（`master` `de7454d`）1,218 个里 1,217 个通过、跳过 1 个，解释器自己退出，竞技场驱动的两份记录重放 30 局全部相同。变异检查 18 项：17 项有用例失败，1 项挂住（`served()` 什么都不做时 `replay_turn` 自己的循环走不到头，时限结束它）。冒烟 1a、1b、2a、2b、3 通过。
- 代价：一次决策慢约 3 %（模拟走流程，一次一个请求，流程对每个请求的校验和簿记都做一遍；原来手写的那一段不做）。一个决策的时间花在哪里也量了：上下文 0.3 %，第一眼的模拟 56 %（造世界 13 %、引擎打这一回合 31 %、估值其余），第二眼 42 %——"状态变成纯数据"不值得为复制做全量重写，细节在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节的记录里。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。
- 下一小批：`Utils.step_turn` 和 `TurnFlow.play` 只剩引擎的测试在用，把测试迁到流程上之后删；再往后是模拟工厂只接收授权的观察、可见的历史、显式的假设和独立的随机源。

## 2026-12-04
- #61：ACCEPTANCE 第 8 节写明冒烟 1b 现在会遇到的那一局 `timeout`（待修第 36 条：挣扎没有反伤）、单独重放它的命令，以及第 36 条修掉以后删掉这一条；待修第 36 条的"验证"补了同一条命令。只有文档。判定标准没有降：有别的 `undecided`，或者 `AI internal errors` 不是 0，仍算没通过。这一局在 #56 条目的"最终门禁"里记过。文档里的命令都照着跑过，输出和写的一致。

### #60 — The lobby writes its settings only when the sidebar is folded or unfolded, and the page's icon bar gets the desktop's bolt

**大厅打开时不再写自己的设置，只在折或展侧栏的时候写，桌面和网页都是；网页折叠后的图标栏顶上补上桌面有的闪电。** 这是 #56 的条目里"顺带看到、没有改的"的第一条。

- 修复前：桌面大厅一打开就写出 `lobby.conf`（`sidebar/collapsed=false`，谁也没折过；#50 起这样），页面一打开就往本地存储写一项。原因：打开时把记住的值交给 `set_collapsed`，而它每次都写。
- 修复后：排版归 `_fold_sidebar`（页面上是 `fold_sidebar`），它不写；`set_collapsed` 是它加上记住，只有按钮会调用。只是打开、关掉大厅，两边都不写任何东西；界面上看得见的东西没有变。
- 网页图标栏的闪电：桌面折叠后侧栏顶上有闪电（`RailButton`，提示"快捷对战：展开侧栏"，点它只展开、不开局），页面从 #56 起一直没有：`#lb_rail` 的 `hidden` 类没有人摘。这是移植时漏的（[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节没有把它记成有意不同），和上一条改的是同一个函数，一起补上。现在 `fold_sidebar` 折的时候摘掉这个类、展的时候加回，提示和桌面的一样；手机布局上折叠不算数，把闪电和折叠按钮都藏起来的那条规则加了 `#lobby`，不然带着"已折叠"的记录打开手机布局时会多出闪电（先在浏览器里看到了，才改的）。
- 守住它的测试：`tests/test_ui_lobby.py` 新增 1 个（数 `setValue` 的调用：打开不写，折了写一次，再打开不写；在 `master` 的 `ui/lobby.py` 上会失败）；`tests/test_web_client_js.py` 新增 2 个（读文件：往本地存储写的只有 `set_collapsed`、打开时走的是 `fold_sidebar`；闪电开始时藏着、`fold_sidebar` 显示它、手机那条规则带 `#lobby`）。页面上碰元素的部分在 node 下没有测试，是在浏览器里看的。[`LOBBY.md`](LOBBY.md) 写了设置什么时候写，多了这两条容易再碰上的事。
- 怎样确认：界面、网页和联机的 11 个测试模块 362 个用例通过；`python run.py` 和 `run.py --menu` 的 1、2、3，配置目录指到别处，六次启动之后下面一个文件都没有（修前留下 `lobby.conf`）；真的 `LobbyWindow` 离屏开关四次，只有动手折或展时才写 `lobby.conf`，下一次打开读得到；无头 Chromium 里页面的 10 项检查在 `master` 的页面上都不过、这里都过，控制台没有错误和警告（每一次写本地存储都记了账：打开不写、点一下写一次、再打开不写；闪电在图标栏顶上，点它只展开；390×844、360×640、844×390 三个手机尺寸下带着"已折叠"的记录打开，快捷区在、闪电不在）；页面在 1440×900、1280×800、1100×800、390×844、844×390 上各走一遍（主页、对战中心、人机一局、返回大厅，1100×800 另加折叠和展开），每个状态的数值和 `master` 相同，截图除了折叠后的图标栏和随机对局以外逐像素相同；桌面的截图前后相同；冒烟 1a、1b。
- 没有验证的：没有人亲手在桌面和网页上点过；Windows、高 DPI、真手机；全套测试没跑（L1，跑的是所在领域的模块）。

### #59 — The battle animation is completed: on the web (stage B) and in the desktop window (stage C), and the Pokemon are shown at 90 %

**网页端和桌面端的对战动画做完：招式都有片段，天气和场地留在场上，有镜头和倍速（网页还有减弱动效）；精灵改成 90% 大小**（对战动画的阶段 B 和阶段 C，两端一起交付。方案和数字在 [`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) 第 9、10 节；引擎没有动）

- 是什么、怎么用：用户看完阶段 A 觉得精灵有点大，现在按 2× 的 90% 显示（1.8×），放大不是整数倍时也和整数倍一样清楚（先把像素铺到下一个整数倍，再平滑地缩到剩下的不到一倍）；站位放不下的大精灵最多占站位的九成。素材全部导入：引擎认得的 790 个招式、296 个打在对方那一侧的版本和 81 个通用片段，共 1,167 个，预置队伍的 292 种招式写法都有片段。对战窗口左栏下面多了 Speed 菜单（1×、2×、4×）；Animation、Sound 两个勾选框照旧，默认开。关掉 Animation 就是原来的窗口。
- **桌面窗口**（阶段 C，新）：`python run.py` 开一局人机对战或者看一次回放，窗口和网页一样带动画，默认开着。窗口把带节拍的消息交给 `ui/fx_player.py`：出字、HP 条、片段、上场、退场、倒下、没有片段的招式冲一下、重击的抖动和推近、留场的天气和场地，放完了告诉对局；画面由盖在背景上的 `ui/fx_stage.py` 画。时间排布和几何在 `ui/fx_plan.py`，是 `web/fx.js` 的移植，`tests/test_ui_fx_plan.py` 拿两边的算法逐项对账。开着动画时精灵 1.8×，名字和 HP 条在场地的另一侧，和网页一样；左栏下面同样有 Animation、Sound 和 Speed，记在 `QSettings` 里。带节拍的回放重放时也带动画，没有节拍的旧回放照旧。联机不播。两端有意不一样的几处在 `WEB_CLIENT.md` 第 4 节。
- 天气和场地：开始之后一直在场上，结束了才走。用的是素材自己的片段，`fx/index.json` 里多一个 `keep`，说循环哪几帧、停住哪一帧；四种场地和天气一样，是整块场地的一步（`main/beats.py` 的 `FIELD`）。两只之间发生的事（束缚、寄生种子、守护类、道具、回合末的扣血回血）打开素材里对应的通用片段（`CLIP_OF`）。
- 镜头：画布比背景大一圈、自己画背景。一击打掉 20% 以上的血时场地抖一下，50% 以上镜头往被打的那只推近 6% 再回来；被打的宝可梦在那一瞬染上招式的颜色。系统的"减弱动态效果"打开时不抖、不推、不冲，常驻的层不动。
- 素材仓库：片段和音效（69 MB）在 `Rinascere0/PBE_assets` 的 #3 里；这个 PR 的子模块指针指着它那个分支的提交（`99380b3`），#3 合并之后挪到合并后的提交。子模块还停在 `e3b4295` 的检出只有阶段 A 的 189 个片段：页面按阶段 A 的样子放，读目录的几条用例在那里失败。
- 声明的差异（都和阶段 A 比）：
  - 对局发了一个节拍之后最多等它的名义时长**加一秒**（`GRACE`）。原来只等名义时长，可页面的钟比对局晚几毫秒才开始，对局每次都先等满，下一个节拍掐掉页面那个节拍的最后几毫秒（掐掉的碰巧是空当，看不出来）。现在页面一说放完了对局马上走；量下来页面比名义时长晚 0 到 6 毫秒。
  - 关掉 Animation 时对局马上接着往下走，原来要等满正放着的那一个节拍（`master` 的代码上量到过 2.4 秒）。导演手里没讲完的半个节拍由对局线程讲下一个事件时先发出去；服务器线程不再发节拍、不再等（原来有两处会带着 `NoneType` 的异常退出）。
  - 回放里的节拍被掐掉（对局的 End 在回放中途到、回放里关掉 Animation）以后接着放下一个快照，原来回放停在那里不动。
  - `test_a_seat_that_stops_watching_gets_what_was_kept_then_the_events_again` 改了一句期望，是上面第二处差异：留下的半个节拍随对局的下一个事件发出去。
- 修掉的三个问题都是驱动页面打对局时撞见的，各有一条用例（改动前都失败）：回放停住（阶段 A 就有，见上）；下雨的第一帧抛 `Cannot read properties of undefined (reading 'length')`（浏览器给一帧的时刻可以早于那一层建起来的时刻）；关掉 Animation 之后对局等满那个节拍（见上）。Replay 点得早了本身是待修清单第 118 条，没有修。
- 做桌面端的时候又修了页面的四个问题（把它的算法逐个移植时查出来的三个，全量测试查出来的一个），各有一条用例，在 `303a3c9` 上都失败：
  - 片段画到的宝可梦每一帧被画了两遍：一遍按片段摆的，一遍按站立的盖在上面（阶段 A 就有）。跳跃、冲刺、被片段藏起来或淡出去的宝可梦，都看不出来动。拿页面自己的 `Stage` 数过：Earthquake 55 帧里的 55 帧。现在片段画到的宝可梦整步归片段画。
  - 退场、倒下放完之后宝可梦又站回来，在那之后的 0.35 秒里，直到下一次状态更新。现在那一步放完它就不在场上，换了另一只才回来。
  - 还没播到的 HP 按百分点当成比例加了回去：要吸对手四分之一血的，从命中到招式放完显示成没有血；要被反作用力扣掉十分之一的，显示成满血。
  - 联机打开的页面把"关"存了下来（存的是"现在能不能播"，不是用户的选择），之后人机对战的页面就没有动画。现在要什么和能播什么分开记，只在用户改的时候写；桌面窗口是同一个写法，一起改了。已经存下的"关"分不清是存错的还是自己关的，要再勾一次。
- 新的用例：`tests/test_ui_fx.py`（31 个，新的）、`tests/test_ui_fx_plan.py`（12 个，新的，要 `node`）；`tests/test_web_client_js.py` 多 13 个（64）、`tests/test_beats.py` 多 5 个（24）、`tests/test_anim_import.py` 多 4 个（11）、`tests/test_web_server.py` 多 3 个（62）。
- 怎样确认（L2）：网页那一半在 `83c34e5` 之上做过一遍，整条分支 rebase 到 `2f6545c`（#56）之后又在最终的代码上做了一遍，数字在方案第 9.5 节和第 10.4 节。`2f6545c` 之上：全套 1,199 个通过、跳过 1 个（和这个 PR 无关的那一条；在最终的代码上跑了三遍都通过；其中一遍打印完结果之后进程没有自己退出，另外两遍自己退了：待修清单第 121 条）；关着动画时界面收到的消息在干净的 `303a3c9` 上录（9 个样本），在这个分支上逐条相同；桌面上离屏和电脑打了一局，按节拍走到第 8 回合。`master` 又走了 #60 到 #62 之后分支再 rebase 到 `ce809a9` 上，重跑了受影响的模块：八个界面模块 255 个、网页和服务器等五个模块 187 个，各在一个进程里通过；网页在无界面的 Chromium 里从大厅开一局放到底并重放，页面错误 0。网页那一半早先做的：打随机对局的四条服务器用例各连跑 30 遍；冒烟 1a、2a、2b 如常，1b 和干净的 `83c34e5` 逐项相同（待修清单第 119 条）；无界面的 Chromium 里 1280×800、390×844（也开着减弱动效）、844×390、360×640 各打了一局并按 1×、2×、4× 重放，没有页面错误；页面变慢的两种替身下对局和回放都走到了头。
- 顺带记进待修清单的：第 118 条（Replay 和 Rematch 在对局发 End 之前就能点）、第 119 条（验收文档里冒烟 1b 的预期和基线对不上）、第 120 条（#56 的一条联机用例偶发失败，是用例里的竞态）、第 121 条（全量跑完之后进程偶尔不自己退出，三遍里见到一遍，没有查到是哪条线程）。第 114、115 条照旧。
- 没有验证的：桌面窗口只在 Linux 上离屏看过——Windows 上的观感、真实显示器上的高 DPI、声音（这台机器上放不出）、用鼠标把一局和一次回放点一遍；Safari、Firefox、真手机、设备像素比大于 2 的屏；真的切到后台的标签页（只试了两种替身）；L3 要的对局语料和 AI 决策（引擎没动，同 #53）。

### #57 — Information contract: what a seat sees of the other side, item by item, and what is to be hidden (a draft for the user)

**信息契约的草案：一个座位的观察里什么公开、什么不公开，逐项盘点、逐项裁定，等用户确认**（只加一份文档和它在 `docs/README.md` 里的一行；不改代码）

- 是什么：`docs/plans/INFORMATION_CONTRACT.md`。用户 2026-12-04 定了待修清单第 71 条的第三点走 A（先定契约，再迁移，最后统一切换并验收），这一份是第一步。内容：观察、公开事件和模拟工厂的输入各管什么；七条原则；对方的整支队伍、对方的每只宝可梦、易变状态和场地现在各给了什么，逐项裁定；引擎的标记和公告对不上的地方；策略 AI 拿真实对象的旁路；对归档模型、Smart 和 Genius、旧 AI、两个客户端的影响；实施次序（都在阶段 3 的收口批）；验收（用户要的强测试，加两条对照）；还没有查清的；要用户定的五点。
- 盘点怎么做：读代码（`master` 的 `8952ca7`），并把基线 `9bd1b52` 记录里的观察逐个值数了一遍（`engine/random` 2,000 局 259,467 个决策点，`engine/alpha` 2,000 局 199,620 个）。
- 数出来才知道的：对方的整支队伍从第一个决策点起就在观察里（六只的名字、属性、血量、异常，没上过场的也在），所有的 AI 和两个客户端都按它写；易变状态 59 个键里出现过非零值的是 21 个，其中四样不该公开——混乱和被缠住的随机计数、替身还剩多少血（等于把对方的最大血量给了出去）、还没发生的畏缩（招式命中时写上，轮到它行动才公告）；天气、场地和屏幕的剩余回合一上来就说出有没有延长的道具（基线里雨和精神场地都见过剩 6 到 8 回合，预置队伍里 27 套带延长道具）；按实际生效的特性算的对方体重把 Light Metal 说了出去（预置队伍里 21 只带它）。
- 要用户定的（文档第 9 节）：对方的整支队伍是否公开（建议保留，作为项目的规定写进契约）；剩余回合按公开历史给（建议）；对方的道具公告之后给不给名字（建议给）；自己一方的随机时长这一版动不动（建议不动，记待修）；其余裁定。
- 顺带看到的两条规则问题，不属契约，另记待修清单（和第 112 条一起的文档批）：Spiky Shield 在 `engine/mon.py` 里拼成了 `spikeshield`，连用不会失败，接触它的攻击者也不掉血；特性带来的天气和场地只有 5 回合，延长道具对特性也生效。（2026-12-04 更正，#66：后半句不是问题——第六世代起特性带来的天气和场地就是 5 回合，带对应的延长道具 8 回合，核对过神奇宝贝百科。前半句记成了待修第 125 条；当时没有看出来、更该记的是 Desolate Land、Primordial Sea、Delta Stream 没有任何效果，待修第 126 条。）
- 没有验证的：只动文档，没有跑测试；用户确认之前不实施。

### #58 — Alpha and Beta ask the engine what a move would do: no damage formula of their own, engine/queries.py answers over views of the observation (stage 3)

**`AlphaPlayer`、`BetaPlayer` 不再各留一份伤害公式：一招会做什么、够不够得着和对方的战斗能力值问引擎的查询（`engine/queries.py`）**（阶段 3 的"下一主批"；引擎没有动；两个 AI 的评分有一成到两成和原来不同，逐类声明，决策约一成换了另一招）

- 一招会做什么（`calc_dmg`）、够不够得着（`check_useful`）和对方的战斗能力值（Beta 的 `calc_stats`）问 `engine/queries.py`。新模块 `engine/views.py` 从观察的字典拼出查询要的东西：`Seen` 是一只宝可梦"像 AI 相信的那样"，查询读到的每个属性都在；`Field` 是场地。不改状态、不抽随机数、不告诉日志。`ai/legacy/tool.py` 从 723 行到 257 行，`ai/legacy/tool2.py` 从 836 行到 382 行；两个 AI 怎么选（权重、抽签、怎么估对方）没有动，照旧不称量命中率。
- 声明的差异，共 12 类（逐类列在 `tests/test_old_ai_queries.py`）：天气和场地现在算，原来拿字典比字符串，从来没算过；玩泥巴和玩水只在场上有的时候算，原来永远算，电招和火招的伤害一直被减半；光墙和反射壁读挨打的一边，原来读攻击者的一边；拍落只在对方的道具已知时乘 1.5，原来永远乘；低踢、打草结、重冲撞、热压按体重算威力；三连踢、三旋击按一击算，原来乘 6；双倍奉还、镜面反射按 0、一击必杀和守护神按固定伤害算，原来按威力 0 的公式；对方的能力值按引擎的算法算（麻痹减半速度、取整等）；我方道具在不在生效问引擎（Acrobatics 遇到不在生效的道具威力翻倍）；飞行的宝可梦没被击落时躲得开地面招式（Alpha 原来当地面招式打得中它）；Beta 对猛攻、自然之怒不再把看得见的血量比例乘两遍。
- 量到的样子：评分上 Alpha 约 11.5 %、Beta 约 23 % 和原来不同，每一处都落在上面这些类里，把这些类关掉就和原来逐个相同；AI 实际被问到的局面上约一成的决策换了另一招；对新旧的对手各打几百局，胜率在误差之内没有量到变化；一次决策的用时 Alpha 454 → 509 微秒，Beta 854 → 1,386 微秒。引擎没有动：只重演动作的 2,000 局逐局相同。
- 按旧 AI 当天走的路挑出来的对局，座位换成当时的 AI：等价工具的固定场景（`tests/equivalence_scenarios.json`，Alpha、Beta 座位换成 `tests/equivalence_seats.py` 的 `AlphaAsItWas`、`BetaAsItWas`：今天的 AI 配当时的评分 `tests/old_ai_scoring.py`，每一局还是选它时的那一局）和对战动画的六局整局（`tests/test_beats.py`，换成 `AlphaAsItWas`；用今天的 AlphaPlayer 其中一局只有 149 行，用例要的是多于 150 行）。断言都没有动。
- 新的用例：`tests/test_views.py`（21 个）、`tests/test_old_ai_queries.py`（6 个）；`tests/test_old_ai.py`（原来中止的 6 局各打两遍）、`tests/test_engine_moves.py`（旧 AI 按引擎的属性相性表评分）、`tests/test_equivalence.py` 跟着改。改动前的评分原样留在 `tests/old_ai_scoring.py`。
- 顺带看清、没有修，记进了待修清单（细节在方案 7.3 节）：第 76 条里 Beta 选不出首发的预置队伍，按它自己的查法、每套各打一局是 356 套（条目里原来写 363 套），改准了；新增第 116 条（旧 AI 不称量命中率）、第 117 条（一击必杀的招按对方整条 HP 评分，不看它只有三成命中——是这一批声明的差异带出来的，预置队伍里没有这样的招），都是 P2；第 102 条里拿 `is` 比较字面量的处数从 25 更新到 19。第 21 条（`queries.damage` 读宝可梦身上没有的 `poison`、`toxic`）、第 108 条（真身问自己的道具在不在生效，两次答案不一样）在视图里是照旧病办的。

### #55 — AlphaPlayer, asked for a switch with no counter on its bench, sends in the first Pokemon that can come in (pending issue 83)

**AlphaPlayer 被迫换人、后备里没有它看得上的队员时，换上第一个能上场的；原来固定换到 0 号位，0 号位倒下了对局就中止**（修待修清单原第 83 条；声明的差异只有这些原来中止的对局现在打下去了）

- 修复前的症状：`AlphaPlayer` 场上的宝可梦倒下、必须换人时，如果后备里没有一只的招式能对对方在场的那只造成伤害（例如只剩一只百变怪，对面是幽灵属性），它固定交出"换到 0 号位"。0 号位就是刚倒下的那一只，引擎拒绝（`Cannot switch to exhausted pokemon!`），对局中止，记为 `aborted`。被 U-turn、Roar 这类逼着换人时，0 号位正好在场，同样被拒。`master` 上 AlphaPlayer 对自己的 2,000 局里，竞技场驱动 5 局、训练环境驱动 4 局这样中止。
- 原因：`ai/legacy/tool.py` 的 `find_best_switch`：两个候选都是 `None` 时，最后的分支直接 `return {'type': ActionType.Switch, 'item': 0}`，没有看 0 号位能不能上场。同一个函数里，普通换人（`SwitchType.Common`，没有哪个驱动会这样问 AlphaPlayer）在候选缺一个时还会抽到 `None`，报 `TypeError`。
- 修复后的行为：换上队伍里第一只活着、不在场上的；一只都没有时说出在场的那一只（和 `RandomPlayer` 那时的做法一样，引擎拒绝它——只剩一只的一方引擎本来就不会问换人）。普通换人缺一个候选时拿另一个，两个都没有时同样兜底。候选都在时和原来一样（同样的种子、同样的抽签）；0 号位本来就能上场时还是 0 号位。
- 声明的差异：AlphaPlayer 原来中止在这一次换人上的对局现在打下去了。在 `master`（`8952ca7`）上先录、再到修复后的树上重放（AI 重新决策）：竞技场驱动 Alpha 对 Alpha 2,000 局里 5 局不同、Alpha 对 Random 1,000 局里 0 局、训练环境驱动 Alpha 对 Alpha 2,000 局里 4 局不同，全部是原来中止的那几局（5、0、4 局）；没有别的不同。这 9 局在训练环境里重放都打出了胜负。
- 怎样确认：`tests/test_old_ai.py` 加了 8 个用例（模块共 13 个），其中 5 个在修复前的代码上失败（3 个断言、2 个异常）：倒下之后换上第一个能上场的；回合内被逼换人时不说在场的那只；一只都换不上时说出场的那只；普通换人没有候选不报错、只有一个候选时拿它、两个都有时还是 0.7 和 0.3（200 个种子逐个和原来的抽签相同）、被迫换人时有一个拿一个；六局原来中止的对局（记录里的 4 局，加上等价工具两个固定场景的那 2 局）在训练环境里打到结束。全套测试 1,080 个通过、跳过 1 个（`master` 是 1,072 个；跳过的那个要一个不在仓库里的归档模型）。
- 连带：等价工具的两个固定场景 `aborted`、`aborted_replacement` 原来就是 AlphaPlayer 这样中止的对局，修复后工具的 3 个用例失败（只带这个修复时整套测试 1,036 个里 3 个失败）。现在 `aborted` 的 0 号座位换成测试座位 `tests/equivalence_seats.py` 的 `NamesTheFaintedOne`（第一次被要求补位时交出倒下的那一只，引擎不收，对局由它这一侧中止，环境、竞技场、线程版三个驱动里都一样），队伍和种子不变（第 1 回合中止）；`aborted_replacement` 删掉——仓库里的玩家不再交出引擎不收的动作。中止的一局的记录照旧验到它停下的地方。
- 冒烟：1a、1b、2a 通过。
- 顺带：待修清单里删掉第 83 条；`docs/plans/EQUIVALENCE_TOOL.md` 里基线 `9bd1b52` 的 `engine/alpha`（4 局）和 `arena/alpha`（5 局）注明：这 9 局在带着这个修复的树上不再中止，重放时和记录不同，是声明的差异。
- 没有验证的：Windows；没有量归档模型对 AlphaPlayer 的对局（那些原来中止在这一次换人上的也会打下去，模型自己的决策没有动：只改了 AlphaPlayer 的代码）。

### #54 — The battle loops of the tests end on their own: a bound of requests that fails a test and says what the battle was doing

**测试里打到一局结束为止的循环都有上限了：2,000 个请求之后对局还在走，就判这个用例失败，并说出对局停在哪里**（只改测试，另记待修第 113 条；引擎、AI 和工具的代码没有动）

- 文档：`docs/agent_docs/ACCEPTANCE.md` 第 7 节多一条规矩——打到一局结束为止的循环都经 `tests/battle_steps.py` 走。
- 改了什么：原来这些循环写成 `while not env.done`（七个模块里 22 处），应答一个流程的写成 `while flow.pending is not None`（两处），`tests/test_engine_turn.py` 的 `_reach` 一直答到流程等某一类请求为止（八个模块里用了 67 次），`tests/test_engine_moves.py` 的连攻一直打到解除为止。现在它们都经 `tests/battle_steps.py`：`for _ in requests(env):`、`for _ in asking(flow):`，到上限还没结束就抛 `AssertionError`，说明停在第几回合、在这一回合停了多久、在等哪个座位的哪一类答复、最后 200 个请求是什么、最后一步引擎说了什么。到上限是失败，不是"停在这里然后算通过"。连攻的循环在第十回合还锁着时同样判失败。
- 为什么：对局不结束的时候（流程有缺陷，或者被变异检查改坏了），这种循环一直转到运行器的时限，同一个模块里排在后面的用例一个都没跑。阶段 3c 的变异检查里就遇到过（#48：四项之下 `tests/test_rl_env.py` 转到时限）。
- 上限定在哪：量过的最长对局是 311 个请求（环境自己的 300 回合上限，加上倒下后的补位；500 套预置队伍里随机配对 300 局，测试用的那些队伍配对 300 局最多 176 个），上限是它的六倍上下；`tests/test_battle_steps.py` 留了一局这样的对局，钉着它在上限的四分之一以内。
- 这个上限够不着的地方（待修第 113 条）：对局也可能卡在环境自己的循环里。`BattleEnv._go_on` 是一个 `while True`，把回合内的换人交上去、开下一回合，流程不往前走时它一直转，`step` 不再返回，测试的循环根本走不到。阶段 3c 的变异检查里转不完的那四项（第 36、40、57、59 项）其实是这一种：3c 的记录里写成"一个没有上限的旧用例转个不停"，用例的循环确实没有上限，但那四项之下转的是环境。修它在 `ai/neural/env.py`（每一圈查一次对局有没有往前走），是产品代码，单独一个 PR，修不修由用户定。
- 怎样确认：六个缺陷分别放进改动前后的两棵树，各给 20 秒跑 `tests/test_rl_env` 和 `tests/test_engine_report`（47 个用例）。改动前六个之下都没有跑到头；改动后，"每一步都返回、同一个请求一直等着"的两类 1.3 秒跑到头（47 个都跑了，分别有 22 个和 27 个由上限判失败），另外四类仍然不停（就是上面那四项）。装着这些循环的 12 个模块改动前后各 354 个用例通过；新模块 `tests/test_battle_steps.py` 9 个用例；全套测试在 `8952ca7` 之上 1,037 个通过，#53 合并之后放到 `785652e` 上重跑 1,072 个通过，两次都没有失败和错误（跳过 1 个，是要一个不在仓库里的归档模型的那一个）。辅助模块的 9 项变异检查 9 项都有用例失败。
- 顺带：新记待修第 113 条（P2，带十秒钟能照做的复现步骤）。#53 的第 114 条里原来写着"跳过 113，留给主检出里另一条还没提交的条目"；这一号给了第 113 条，那一句照实改了，留给别人的那一条提交时用下一个空号。等价工具自己的循环（`tools/equivalence.py` 竞技场驱动的 `while not env.done`）也没有上限，没有动。
- 没有验证的：产品的代码一行没改，没有比对记录，没有跑冒烟。

### #56 — The lobby on the web, online play from the lobby on the desktop, and the close-out of the lobby design (stages 2 and 3)

**网页的菜单换成大厅，和桌面同一套（手机竖着、横着各有排法）；桌面的「联机 PVP」从大厅进，回到大厅时对战中心重读"再战"改过的设置**（新功能。大厅在桌面上的那一半在 #50；这个 PR 先是它的另一半，然后是收口。它原先是 `plans/LOBBY_DESIGN.md` 那份方案的后两个阶段；方案已经实现完、删掉了，以后用得上的内容在 [`LOBBY.md`](LOBBY.md)：它是什么、定下来的做法和原因、改它要验证什么。网页有意不同的地方在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节）

- 是什么、怎么用：
  - 网页：打开页面就是大厅，和 `python run.py` 打开的是同一套。侧栏的"快捷对战"里选模式、分级、队伍，点"开始对战"；"对战中心"是对战设置内嵌成一页，两处是同一份配置，哪一处改了另一处跟着变。人机、联机、回放都从这里开；对战窗口里多一个"返回大厅"，关掉窗口回到大厅，对局进行中点它等于关掉窗口（桌面尺寸下它在 Mega、Z-Move 那一行的末尾：左边一列 Load 下面那块空位给了 #53 的动画勾选框）。手机竖着时快捷区是顶上的一张卡、导航是底下的一排标签；横过来快捷区分两列，不用滚动就点得到开始。怎么用和有意不同的地方在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1、4 节。
  - 桌面：侧栏选「联机 PVP」，两处的开始都写"进入联机"；点了先登录，联机窗口带着大厅的队伍去连，由服务器配对。取消登录回到大厅，配置不动；正在开局、登录框开着、对局在打的时候，两处的开始都不能点；连不上回到大厅，快捷区一枚红芯片写原因，改一下配置就清掉。
- 改了什么：
  - 桌面：`ui/lobby.py`（`set_mode`、开局的四种状态、`open_online`、开局失败的红芯片；对战窗口还在连服务器时被关掉就中止连接）；`main/team_selection.py`（`reload_settings()`：按记住的那几项的签名判断设置变没变，变了才重读，重读前清掉留下的搜索）。Tab 的顺序没有改：量了，阶段 1 建控件的顺序就是视觉顺序，加了三个用例守着。
  - 网页：新 `web/lobby.js`、`web/lobby.css`（`ui/lobby.py` 和它的样式表的移植；不碰元素的那部分是导出的纯函数，用例拿它和桌面的大厅对同一批输入）；`team_setup()` 多一个建到给定元素里的用法（对战中心那一页），模态的那一个留给对战窗口的 Connect 和 Rematch；`web/app.js` 开的是大厅，三个入口带着大厅的设置开窗口；`web/battle.js` 藏起大厅、接上"返回大厅"、`go_online()`。`main/web_server.py` 没有改，页面没有新的接口；`main/client_ui.py` 没有改。
- 顺带修掉的两处：
  - 网页刚载入时，第一次点会没有反应（原待修清单第 114 条，#53 记下的，说的是菜单：菜单已经看得见、点得动，处理程序却要等三张表回来才挂上）。菜单没了，大厅一开始就在页面上，照原样做是同一个毛病。现在大厅的控件在 `lobby.js` 打开它之前都是灰的、下拉是空的，状态栏写"正在载入…"，打开了才放开。守住它的：`tests/test_web_client_js.py` 加了一条（页面里大厅的每个控件一开始都带 `disabled`，`open()` 负责放开），和浏览器里的实验（[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 6 节：20 次，各起一个刚启动的服务器，从第一刻盯着"对战中心"并往它上头点，没有一次点得动却没有人处理，放开之后紧接着点都进了对战中心）。这一条从待修清单里删了。
  - 对战设置在矮而宽的屏幕上（高不到 560、宽到 720：手机横过来，或者矮的桌面窗口）横向多滚一截，844×390 上内容比看得见的地方宽 151 像素。原因：那里预置列表不自己滚，它的最小宽度就成了内容的最小宽度，最长的一行比主区域宽。现在 `.preset-list` 有 `min-width: 0`，列表和主区域一样宽，对话框不横向滚动；模态的对话框和大厅里内嵌的那一个都好了。这是样式表里的事，单元测试够不着：手机尺寸的检查在 844×390 上比过，模态的对话框在 844×390、932×430、1000×500 上量过修前修后。
- 怎样确认：
  - 定向测试：十一个模块一次跑完，379 个通过，0 失败，0 错误，0 跳过（阶段 1 那十个加 `tests.test_tiers`）。新用例 24 个：`tests/test_ui_lobby.py` 14 个（`OnlineTests` 7、`OnTheServerTests` 1、`ComingBackTests` 3、`TabOrderTests` 3），`tests/test_ui_setup.py` 的 `EmbeddedDialogTests` 2 个，`tests/test_web_client_js.py` 的 `LobbyTests` 7 个和载入那一段的 1 个。在 `30ca3b9` 的干净导出上跑：前 23 个里 20 个失败、报错或者跑不起来（联机那两类在第一个用例就中止），3 个通过——`TabOrderTests` 守的是本来就对的顺序；第 24 个在那里没有大厅可查，报错。
  - 桌面从大厅连上真的 `main/server.py`：两扇大厅登录、配对、选首发、打五个回合、一边认输，两边回到大厅（`OnTheServerTests`，Redis 用替身）。
  - 两个客户端对账：同一批 40 个状态，侧栏两个下拉的文字和全部选项、提示芯片、开始按钮的文字和能不能点、状态栏，逐一相同。
  - 浏览器里：手机三个尺寸（390×844、360×640、844×390）112 项；联机从大厅走，桌面尺寸和手机的三个尺寸各 11 项；没开联机的服务器上联机是灰的；四个桌面尺寸的截图。
- 文档：`WEB_CLIENT.md` 第 1、2、3、4、6 节；根目录 `README.md` 和 `CLAUDE.md`（#50 先合了，`master` 上它们还写着 `run.py` 是终端菜单）；#50 的条目是这次补记的，它合并的时候还没有写。收口的时候：新的 [`LOBBY.md`](LOBBY.md) 接替方案；根 README 换上大厅和它的对战中心的两张真的截图；[`MILESTONES.md`](MILESTONES.md) 记大厅一条；[`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md) 5.9 记这一轮和它的验证；[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 5.7 点名大厅的测试；代码和测试里原来指向方案的注释改指 `LOBBY.md`；方案文件 `plans/LOBBY_DESIGN.md` 和它的六张设计图删掉了。
- 最终门禁（L2，在 `83c34e5` 之上的最终代码上；做法和数字记在 [`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md) 5.9）：全套测试 1131 个通过、跳过 1 个（要 `ai/models` 里有存档的检查点的那一条）；引擎语料随机对随机、Alpha 对 Alpha 各 2000 局，改动前后 0 局不同；界面收到的消息（9 个样本、18 路消息流）改动前后相同，基线的记录在分支上重演 9 个样本 9 个相同；两个对战窗口（桌面的和网页的）在同一批消息流下的控件状态改动前后 50 份逐行相同（各 25 路）；桌面的窗口和网页之间的差别是早已有的那几处，对比的结果在基线上和在分支上逐字相同；冒烟 1a、2a、2b 通过，1b 在基线和分支上输出逐字相同，是 `undecided: {'timeout': 1}`（固定种子下有一局打满 300 回合，是待修清单第 36 条）；`python run.py`、`python run.py --menu` 的 1、2、3 离屏起得来。
- 顺带看到、没有改的：大厅一启动就把它自己的设置文件写出来（`lobby.conf`，只有"侧栏折没折"一项，是默认值；#50 起就这样）；动过的 Python 文件里 `ruff` 报的 7 个旧的没用到的名字，都不是这次带进来的。
- 没有验证的：Windows 上的观感和高 DPI；真的手机（只在无头 Chromium 的触屏模拟里走过）；网页一侧是在无头浏览器里真的点过的，桌面一侧还没有请人在界面上把三个入口各走一遍（验收 5.8）。

### #53 — The battle can be animated on the web: what the battle tells reaches the page in beats, and a move plays as one clip on the field (stage A, a preview)

**网页的人机对局和回放可以带动画：一招、一次换人、一段回合末的结算各攒成一个节拍发来，页面把它作为一件事放出来；关掉动画后消息和窗口都和现在一样**（对战动画的阶段 A，只做网页端的预览；素材评估、耦合设计和这一阶段的记录在 [`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md)，第 8 节是这一阶段。PR 开成 draft，不拿去合并）

- 是什么、怎么用：`python main/web_server.py --no-online` 起网页客户端，对战窗口左栏下面多了 Animation、Sound 两个勾选框，默认开，记在浏览器的本地存储里；素材里没有动画、或者联机的时候 Animation 是灰的。开着的时候一招（连同它带来的伤害、异常、倒下）、一次换人、一只倒下、一段回合末的结算各是一件事，带音效，精灵按 2× 显示。素材只导了预置队伍里最常用的 120 个招式和 20 个通用片段，其余招式是页面自己画的"冲一下"。桌面客户端没有动画（阶段 C），联机不播。
- 怎么做成的：引擎没有动。`main/beats.py` 的 `Director` 把日志收到的事件攒成节拍（每行战报恰好在一处，次序不变，HP 的增减跟着它那一行）；座位说要动画时（`Game.watch`）`BattleLog` 把节拍交给 `Game.send_beat` 发出去，等页面回 `presented`，最多等节拍自己的时长；`web/fx.js` 按同样的时长把节拍排开、在盖着场地的画布上放片段，`web/gif.js` 解精灵 GIF 的每一帧；`tools/anim_import.py` 把 The Gen 9 Move Animation Project 的片段导入 `resource/assets/fx/`（189 个片段、11 MB，带 `CREDITS.md`；这个工具要用 Pillow，不在项目的依赖里）。片段本身在素材仓库 `PBE_assets` 里提交（它的 PR #2，合并成 `e3b4295`）；子模块 `resource/assets` 的指针指的就是它。
- 声明的差异：开着动画时页面收到的消息多一个 `beat` 字段，一条消息带一整段战报（`action_required` 是空的）；回放的快照多一个 `beat`。关着的时候没有差异：`tools/equivalence.py ui` 在干净的 `8952ca7` 上录的 9 个样本，在这个分支上 `verify` 逐条相同。
- 怎样确认：新增 `tests/test_beats.py`（19 个，其中六局完整对局里节拍的行和对局日志逐行相同）、`tests/test_anim_import.py`（7 个）、`tests/test_web_client_js.py` 多 6 个（精灵的帧和 Pillow 逐帧相同；节拍的时长和 `Director.seconds` 相同；片段的屏幕怎么映射到场地上；没有主角的步骤怎么放；页面怎么告诉服务器）、`tests/test_web_server.py` 多 3 个（开着动画打完一局、中途关掉、`/assets/fx/` 下的文件取得到、出了目录取不到），改动之前都失败；素材里没有 `fx/` 时，`test_web_server.py` 的两条跳过。八个模块 257 个通过；开着动画打完一局的那一条连跑 30 遍通过；无头 Chromium 里桌面和两种手机尺寸各打过一局。全套测试（`python -m unittest discover -s tests -t .`）1,063 个通过，跳过 1 个：`tests/test_neural_ids.py` 里要归档模型的那一条，这个检出里没有 `ai/models`，和这个 PR 无关。
- 顺带：待修清单记了第 114 条（网页的菜单比它的处理程序先出现，第一次点会丢；`master` 上就有）和第 115 条（`tests/test_web_server.py` 原有的用例留下三条 `ResourceWarning`），都没有修。
- 没有验证的：L3 要的对局语料和 AI 决策的对照（引擎的规则没有动，用户定了这个 PR 不用补）；桌面上没有看（没有动）；Safari 和 `.ogg` 音效、Windows、手机真机。

- #62：清掉 ruff（`--isolated --no-cache --select F,E9,E7 --target-version py312`）在 #56 碰过的 Python 文件里的 9 条旧发现：7 个没用的名字、2 个赋给变量的 lambda；行为不变。其中 `run_client_online` 里接住窗口的局部变量能去掉，是因为 `Client.set_ui` 本来就持有窗口；一个用例里必须留住的 `QApplication` 改名为 `_`（没有人引用的 `QApplication` 会被回收，而字体要问它）。相关 12 个测试模块 387 个用例通过，冒烟 1a、1b。这是 #56 条目里"顺带看到、没有改的"的第二条，那里说的是 7 个名字。

## 2026-12-03

### #52 — Of the other side, is_pivot names the Pokemon that side has on the field; the stages, volatile statuses and conditions of the state are copies (pending issue 71)

**`Game.get_state` 里对方的 `is_pivot` 按对方在场的那一只算；能力等级、`vstatus` 和场地条件给的是副本，调用方改不到对局**（修待修清单原第 71 条的前两点；声明的差异只有对方 `is_pivot` 的值和旧 BetaPlayer 据此改变的决策；问一次状态再多约 7 微秒）

- 改了什么：原来对方队伍里每只宝可梦的 `is_pivot` 是拿我方的在场序号算的（`player.pivot == pkm_id`），双方换人次数不一样之后指到的就是坐在替补上的那一只，或者谁也不是；现在 `engine/observe.py` 的 `foe_mon` 拿对方来算。原来状态里的 `stat_lv`、`vstatus`（双方的每只）和 `env` 里的 `slotcond`、`sidecond`、`pseudo_weather` 是引擎自己的字典，调用方改了就是对局被改了；现在是副本，值相同（场地上一格的 `Wish` 自己是一个字典，也复制）。属性和掩码照旧是引擎自己的（待修条目没有点它们）。
- 为什么：待修清单第 71 条的前两点。第一点只影响旧的 BetaPlayer（`ai/legacy/tool2.py` 的 `find_best_counter`、`find_best_check` 会拿对方队伍来猜对方会换上什么），第二点是所有调用方的隐患。
- 代价和收益：问一次状态 28.8 → 35.5 微秒（多 6.7 微秒：十二份能力等级和易变状态的字典，加上场地的几个条件），编码器 186 → 191 微秒；引擎本身和一回合的模拟不问状态，没有变。
- 声明的差异：状态里对方每只的 `is_pivot`。`9bd1b52` 的 16 份基线逐局重放、逐处比对（连同 #51 声明的差异一起）：3,558,877 处不同全在声明的几处，其中对方的 `is_pivot` 280 万处，其余是 #51 的。竞技场驱动下 Beta 对 Random 的 200 局里 45 局在第一个不同的决策处拐弯，都是 BetaPlayer 的（只有 #51 时是 7 局）；Alpha 对 Alpha 的 756 局和只有 #51 时一样；策略 AI 的 8 份记录 60 局，决策和评分都没有变；四份归档模型的记录（6,000 局）里决策不同的数目和只有 #51 时逐个相同，这一条没有改变任何一个训练好的模型的决策。
- 怎样确认：`tests/test_engine_observe.py` 加了 2 个用例、改了 2 个（模块共 24 个），叠在这一条的树下有 7 个失败：对方在场序号不同时 `is_pivot` 指对；调用方把五样都改了，对局纹丝不动，下一次问还是引擎留着的；十二局各种机制的对局每一个停下的地方、双方各问，副本里每个字典都和引擎留着的相同、且不是同一个对象，引擎有容器的地方副本就有。全套测试 1,028 个通过（跳过 1 个；挪到新的 `master` 上之后，挪之前是 990 个）；19 项变异检查（#51 的 8 项和这一条的 11 项）都有测试失败。
- 顺带：第 71 条还剩一点（对方的 `vstatus` 和 `status_turn` 整个给了出去），条目留着、改成只剩这一点：改它要动神经网络编码器的特征和两个客户端，先由用户定。
- 没有验证的：Windows；没有在窗口、网页和联机里人工打一局（客户端收到的消息逐处比过，只有声明的几处不同）。

### #51 — The stats a seat sees are the Pokemon's own at that moment, not what its last calc_stat left (pending issue 16)

**`Game.get_state` 里我方宝可梦的能力值和体重、对方宝可梦的体重，改成问状态的那一刻现算**（修待修清单原第 16 条；声明的差异只有这几项的值，以及旧 AI 和训练好的模型据此改变的决策；问一次状态多 13 微秒）

- 改了什么：原来 `engine/observe.py` 给的是宝可梦身上留着的那一份（`pkm.Atk` 等，上一次 `calc_stat` 留下的），对方宝可梦的 `weight` 也是。引擎只在宝可梦上场、结算招式和回合末重算在场的那两只，宝可梦下场时不再重算，所以替补上看到的是它下场那一刻的值（带着当时的能力等级、天气和异常状态），场上的一只在对着 Unaware 的一招之后是没有能力等级加成的那一份。现在问状态时对我方六只各调一次 `engine.queries.stats`（当前的能力等级、状态、特性、道具和场地，和 `Pokemon.calc_stat` 一样），不留在宝可梦上；对方的体重按生效中的特性算（Heavy Metal、Light Metal）。状态里的键没有变；引擎留在宝可梦上的 `Atk` 等照旧，只有引擎自己读。
- 为什么：待修清单第 16 条。300 局预置队伍的 11,917 个决策点里，6,611 处（座位的一只宝可梦）状态给的值不是它当时的值：替补上 6,040 处，场上 571 处。
- 代价和收益：问一次状态 17.0 → 29.8 微秒（多 12.8 微秒），神经网络编码器 166 → 179 微秒；引擎本身和其余基准在噪声里没有变。
- 声明的差异：
  - 状态里我方每只的 `atk`、`def`、`spa`、`spd`、`spe`、`weight` 和对方每只的 `weight`。`9bd1b52` 的 16 份基线逐局重放、逐处比对：752,808 处不同全在这几项里，掩码、事件、动作和状态的其它字段没有一处不同（工具的 `verify` 比的是状态，所以 24 条命令都 `differ`）。
  - 旧 AI 按状态里的能力值估伤害，有的决策变了：Alpha 对 Alpha 的 2,000 局里 756 局在第一个不同的决策处拐弯，都是 AlphaPlayer 的决策；Beta 对 Random 的 200 局里 7 局，都是 BetaPlayer 的。
  - 训练好的模型：输入里"我方能力值去掉能力等级"那几维，原来替补上的值带着下场时的等级，除出来的不是它自己的能力值。十八份归档模型的记录重放，模型自己的决策在有的点上变了（对自己的十份里，从 2,000 局里 18 局到 282 局不等）。十个归档的模型修复前后各评一次（各 400 局对 Random、400 局对 Alpha）：20 个区间里 19 个含 0，4,000 对里 218 对的结果变了。模型照常加载、照常对局；这些点上的输入和训练时的不同。
  - Smart、Genius 在副本上自己算，8 份记录 60 局的决策和评分都没有变。
- 怎样确认：`tests/test_engine_observe.py` 加了 7 个用例（模块共 22 个），改动前都失败；全套测试 988 个通过（跳过 1 个）；8 项变异检查 7 项被用例看到，没被看到的那一项（按 Mold Breaker 的目标算能力值）补了一个用例后重跑，看到了。
- 顺带：归档模型修复前后的对局里有 3 局中止，是待修清单第 83 条（AlphaPlayer 被迫换人时换到已经倒下的 0 号位），已经在清单上，没有修。
- 没有验证的：Windows；没有在窗口、网页和联机里人工打一局（客户端收到的消息逐处比过，只有声明的几处不同）。

### #50 — The lobby: python run.py opens a lobby, and a battle and the replay start from it (stage 1, desktop)

**`python run.py` 不再在终端里问 0–3，而是打开大厅：顶栏、侧栏（快捷对战、导航）、主工作区（大厅、对战中心两页）和状态栏。人机对战和回放从大厅开，开局时大厅藏起来，关掉对战窗口回到大厅，配置还在。`python run.py --menu` 还是终端菜单**（新功能，是大厅在桌面上的那一半；联机的入口、网页的大厅和最终验收在 #56。设计原来写在一份方案里，三个阶段都实现之后方案删掉了，现在在 [`LOBBY.md`](LOBBY.md)）

- 怎么用：`python run.py` 进大厅；侧栏的"快捷对战"里选模式、分级、队伍，点"开始对战"；要挑全部预置、粘贴或导入队伍、换对手强度，进"对战中心"（就是原来的对战设置对话框，内嵌成一页），两处是同一份配置，哪一处改了另一处跟着变。`python run.py --menu` 是终端菜单，0（AI 对 AI）只在那里。
- 改了什么：新 `ui/lobby.py`（`LobbyWindow`，和只在关闭事件里告诉大厅的 `BattleWindow`）、`tests/test_ui_lobby.py`；`main/team_selection.py` 的 `TeamSelectionDialog` 多一个 `embedded` 用法（没有标题栏和取消，开始按钮发信号不走 `accept()`，按模式显示或收起"AI 对手"，多一个 `changed` 通知）；`main/setup_theme.py` 多两个 token（`workspace`、`selected`）、七个图标和大厅的样式表；`main/client.py` 多 `run_client_lobby()`；`run.py` 不带参数进大厅。对战窗口、引擎、服务器没有动。
- 和原方案不一样的地方七条（通知合成一个 `changed` 信号，不是每样一个；图标七个，不是五个；对战中心里对话框的最小宽度是 890，不是 900；样式表给大厅自己的控件写了一条字体的基准规则；从后面的阶段挪上来的三件小事：记住侧栏折没折、回到大厅时释放关掉的对战窗口、开局失败留在大厅并写原因），现在写在 [`LOBBY.md`](LOBBY.md) 第 2、4、8 节。
- 怎样确认：新用例 38 个（`tests/test_ui_lobby.py` 33 个，`tests/test_ui_setup.py` 的 `EmbeddedDialogTests` 5 个），在改动之前的代码上都失败；界面和联机服务器的十个模块 318 个通过；从大厅开局用真实的对局线程验过（队伍、对手强度和界面上一致，关掉窗口回来能再开）；`python run.py`、`python run.py --menu` 的 1、2、3 离屏起得来。1440×900 三种状态的截图和方案里的图 1、2、4 对过，1024×640 下量了对战中心的滚动。
- 留给后面阶段的：联机的入口（这时那一段是灰的）；网页的大厅；Tab 顺序；从对战窗口的"再战"改了队伍回到大厅后，内嵌的对话框重读设置；L2 的最终门禁和文档。这些后来都在 #56 里做了。
- 没有验证的：Windows 上的观感和高 DPI。
- 补记：这一条是合并以后补的。草稿 PR 在阶段 2 开工之前就合进了 `master`（`30ca3b9`，2026-12-03 22:25），当时条目还没有写；按规则它属于 #50，所以记在这里，和阶段 2 的改动进同一个 PR。

### #49 — Every step of a Battle answers a Transition: the events of the step (phase 3d of the refactor)

**`Battle` 的每一步（`start`、`step`、`served`、`next_round`）答一个 `Transition`：这一步引擎说了什么、现在等哪个请求、终局的结果；在日志里的位置由 `Battle` 自己记，训练环境的 `events` 从它来**（纯结构改动；架构重构阶段 3d；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来这几个步骤只答现在等的请求；想要一步的事件的驱动自己在日志里记位置——训练环境 `BattleEnv` 有 `_cursor`，每一步之后用 `since` 取事件（`_drain`），竞技场的对局把 `_drain` 覆盖成什么都不做。现在 `engine/battle.py` 的 `Transition(events, request, result)`：`events` 是上一次答复之后引擎说了什么（按日志留下的样子和次序，驱动在两步之间自己说的也在里头；不记事件的日志答空的），`request` 是现在等的请求（轮与轮之间停下来和终局是 `None`），`result` 终局才有。`EventLog` 多了 `position()` 和 `kept_since()`。引擎在一步里抛了异常时这一步不答复，之前说了的用 `Battle.told_so_far()` 读。`BattleEnv` 每一步收对局答复的事件（一步没答复时才去读它之前说了的），`_cursor`、`_drain` 和竞技场的覆盖删了。
- 为什么：架构提案阶段 3 的后面几批里的头一个（7.2 节）。驱动拿到的是"这一步发生了什么"，不用自己盯着日志；阶段 4 的会话（按座位裁剪的事件、带序号）从这里出发。
- 代价和收益：引擎慢 2 % 到 3 %（性能跑 7,128 → 6,995 回合每秒，−1.9 %；同样的回合重放二十轮 140.1 → 143.2 微秒，+2.2 %；三棵树轮流二十轮 7,083 → 6,898，−2.6 %）：慢在每一步答复里抄的那三遍事件；策略 AI 的模拟、线程版、Smart 和 Genius 看不出变慢。第一版多慢 1 到 2 个百分点（每一步之后对日志的第二遍读），已去掉
- 怎样确认行为没变：`tests/test_engine_battle.py` 加了 8 个用例：十二局的每一个停下的地方，经 `Battle` 的一步和直接驱动流程（按原来看日志位置的办法）说的事件相同；一局里每个事件只来一次、次序不变；轮与轮之间、副本、被拒绝的一批、引擎出错的一步、不记事件的日志；`BattleEnv.events` 在每个决策点和原来相同。`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`；全套测试 981 个通过（跳过 1 个）；变异检查 27 项，27 项都有测试失败；没有跑不完的，没有没被看到的（这一批按 3c 的短方式验收：模块连跑三遍，变异检查只跑本阶段的模块和快的旧模块、四路并行。）
- 顺带：没有新记待修条目。
- 还没有做的：按座位裁剪、带序号的事件（阶段 4 的会话）；线程版 `Game._play` 推的还是流程，不是 `Battle`；`NetPlayer` 等按"自这个座位上一次决策以来"读事件的地方还自己记位置。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

### #48 — One battle as one object, and the seat's checks in the engine: engine/battle.py, engine/actions.py (phase 3c of the refactor)

**对局是一个对象：`engine/battle.py` 的 `Battle` 包着回合流程，驱动经它开一局、交答案、答复等的是换人、开下一回合，一批答案先整批查过，有一处不对就整批拒绝；座位自己的校验只剩"往哪儿说、答什么"，规则在 `engine/actions.py`**（纯结构改动；架构重构阶段 3c；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来训练环境 `BattleEnv` 自己拿着 `TurnFlow` 一个请求一个请求地推，交进来的动作不查就交给流程；`Player.check_valid_action`、`check_valid_switch` 各在自己的一段 `try` 里写着规则，拒绝的话和理由写在一起。现在：`engine/actions.py`（101 行）是这两条校验的规则（`take_move`、`take_switch`、`move_slot`），不收就抛 `Refused`（是 `ValueError`，带理由和先说的那一声）；`engine/battle.py`（210 行）的 `Battle` 包着 `TurnFlow`（`start`、`step(request_id, actions)`、`served`、`next_round`，答 `pending`、`done`、`result`、`legal`、`observe`，`clone`）；`Player` 的两条校验问规则，只留往哪儿说、答什么；`BattleEnv` 持有一个 `Battle`，接口没有变；`engine/legality.py` 里长凳的规则是一处（`may_send_in`）。训练环境的掩码没有动（等价比对工具把掩码的函数绑在一个没有对局对象的视图上，照旧读引擎留下的限制），窗口的玩家 `UI_Player.check_valid_switch` 留着自己的措辞，判定相同。调用方没有变，工具没有变。
- 为什么：架构提案的阶段 3c。驱动拿到的是"一局"（开、交、问），不是流程的内部；交进来的动作对不对由引擎的规则说，外面不用再走一遍；阶段 4 的会话（每一步带回这一步的事件）建立在这个对象上。
- 代价和收益：引擎慢 3 % 上下（7,158 → 6,900 回合每秒；机器平稳时二十轮 −2.9 %）：`Battle` 这一层约 2 %，整批校验不到 1 %，座位自己的校验量不出差别；策略 AI 的模拟、线程版、Smart 和 Genius 看不出变慢。
- 怎样确认行为没变：`tests/test_engine_actions.py` 留着两条校验原来的写法（从 `master` 按脚本原样取出，不手抄），在一份对局的两份副本上新旧对照：各种机制的对局每三个停下的地方和手写的场面，双方，18 个动作编号和 19 个手改错的动作——答复、说出来的话、写进动作的东西、问完之后引擎留着的一切，逐一相同。`tests/test_engine_battle.py` 在每一个停下的地方比直接推流程和经 `Battle` 推（走 `step` 和 `served`，一半的对局在轮与轮之间停下）：请求、事件、观察、合法动作和引擎留着的一切相同；一批里有一处不对就整批拒绝，什么都没动；倒下后的补位和首发不问在场那只能不能换下。`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`；全套测试 973 个通过（跳过 1 个）；变异检查 60 项，54 项有测试失败，4 项没跑完（时限之前这一批的用例已失败）；2 项没有测试看到，补了用例之后重跑，被看到
- 顺带：没有新记待修条目；第 111 条（座位的校验和掩码的两处不一致）的位置改到 `engine/actions.py`，原样留着。
- 还没有做的：`Battle` 的每一步带回这一步的事件（`Transition`，下一批）；对局自己的状态；线程版 `Game.mainloop`（`Game._play`）还是自己一次一个请求地推流程，没有换成 `Battle`；`Game.get_state` 的调用方还没有换成 `Battle.observe`。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

### #47 — What a seat sees of the battle is asked of the engine: engine/observe.py (phase 3b of the refactor)

**一个座位看得到什么由 `engine/observe.py` 的 `observe` 一处拼：我方整份，对方按对局里看得见的给，场地、回合数、谁输了；`Game.get_state` 和副本的壳问它，自己不拼。看到的和原来逐键逐值相同**（纯结构改动；架构重构阶段 3b；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来 `Game.get_state`（`main/game.py`，122 行）自己拼那份观察值，副本的壳（`engine/turn.py`）绕回它。现在拼的在 `engine/observe.py`（104 行），什么都不导入，不改状态、不抽随机数、不告诉日志：`own_mon`（我方一只的 25 项）、`foe_mon`（对方一只的 17 项：血量百分比、异常和它的回合数、能力等级、用过的招式、公开了的特性；道具从来不给）、`field_of`（天气和场地、双方的场地条件和位置条件、伪天气）、`observe(game, pid)`（整份字典，带回合数和谁输了）。`Game.get_state` 和壳的 `get_state` 各剩一句 `return observe(self, pid)`。原来拼了却没有放进答案的四份过滤后的场地条件没有搬。调用方没有变，工具没有变。
- 为什么：架构提案的阶段 3b。所有 AI 和界面都靠这份观察值看对局，"一个座位看得到什么"该有一处回答；阶段 4 的会话和以后换信息策略（比如对手模型只拿看得见的）都从它出发。
- 代价和收益：引擎看不出变慢，略快 1 % 上下（7,189 → 7,276 回合每秒）；拼一份观察值 18.3 → 16.4 微秒，省的是原来拼了却没有放进答案的四份场地条件。
- 怎样确认行为没变：`tests/test_engine_observe.py` 留着 `Game.get_state` 原来的写法（从 `master` 按脚本原样取出，不手抄），在一份对局的两份副本上新旧对照：各种机制的对局每一个停下的地方（一千两百多次）、双方，十三个手写的场面（其中三个是道具不生效的场面）；键和次序、值、引擎自己的列表和字典是不是同一个对象，逐一相同；每三个停下的地方再问一份副本，壳答的相同。答案的键有用例逐个钉着，加一项、少一项、换次序都失败。`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`；全套测试 951 个通过（跳过 1 个）；变异检查 30 项，29 项有测试失败；1 项没有测试看到（道具不生效的场面没有对照过），补了用例之后重跑，被 2 个用例看到
- 顺带：没有新记待修条目。第 16、71 条说的几点（能力值可能是旧的；几项是引擎对象的引用；对方的 `is_pivot`、易变状态和异常的回合数）原样留着，用例里点名，各自单独修。
- 还没有做的：第 16、71 条（各自单独一个 PR，带声明的差异）；"信息策略只有一份"（观察值、事件的裁剪、回放的导出问同一个地方，提案 4.7 节）还没有做，这一批只把观察值的拼法集中到一处。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

### #46 — The battle window draws a random backdrop from resource/assets/bg/

**开一个对战窗口（网页端每次加载页面）时，对战区的背景从素材仓库 `resource/assets/bg/` 里的对战背景随机抽一张；`bg/` 没有图时回退旧的 `bg.png`，两者都没有时桌面留空、网页 404（同以前文件缺失的表现）**（小功能；桌面和网页两边同改）

- 是什么：原来背景固定是素材里唯一的一张 `bg.png`。现在收集的对战背景（png/jpg/bmp）放在 `resource/assets/bg/`。桌面 `main/client_ui.py` 新增 `random_backdrop()`：按扩展名列出 `bg/`，`secrets.choice` 抽一张（不经模块级 `random`，不挪引擎的随机序列）；每个新对战窗口在 `init_ui` 里抽一次，同一窗口内 Rematch 不换背景。网页 `main/web_server.py` 的 `/assets/bg.png` 每次请求随机返回 `bg/` 里一张，按真实扩展名给 Content-Type（`_STATIC_TYPES` 补了 jpg/jpeg/bmp），缓存头从一天改为 `no-store`，浏览器每次刷新页面重新抽一张；精灵和图标的缓存不变。前端 `web/index.html` 不用改，仍旧指向 `assets/bg.png`。
- 怎么用：把背景图放进 `resource/assets/bg/` 即可，重开窗口 / 刷新页面生效。背景图本身随素材仓库的 [PBE_assets #1](https://github.com/Rinascere0/PBE_assets/pull/1) 进库，本 PR 把 `resource/assets` 指针从 `35db502`（v1.0.0）推进到 `ea3fc62`；不更新指针的旧检出没有 `bg/`，走 `bg.png` 回退。
- 守住的回归测试：`tests/test_ui_client.py` 的 `BackdropTests`（抽取落在 `bg/` 里、忽略非图片文件、回退 `bg.png`、两者皆无返回 None）；`tests/test_web_server.py` 的 `test_the_art` 断言 `/assets/bg.png` 200 + `no-store`、每次返回的确是 `bg/` 里某张图、多次请求抽到不止一张（另覆盖旧素材只有 `bg.png` 和两者皆无两种机器）。`tests.test_ui_client` + `tests.test_web_server` 全部 81 个通过；冒烟 1a、1b 通过（Python 3.12）。
- 没有验证的：真浏览器里的观感（服务器侧行为已由 HTTP 测试覆盖）；Windows。

### #45 — What a seat may hand in is answered by the engine: engine/legality.py (phase 3a of the refactor)

**一只宝可梦下一回合的限制（哪些招式能选、为什么不能选，能不能行动、能不能选招，能不能换人、为什么不能）是 `engine/legality.py` 的纯函数，回合末 `finish_turn` 问它并把答案留在宝可梦上；`legal()` 按引擎留下的限制一处回答一个座位现在能交什么，带原因**（纯结构改动；架构重构阶段 3a；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来这些条件写死在 `engine/mon.py` 的 `finish_turn` 里（38 行），条件各写一遍，只留答案（`move_mask`、`can_gen_action`、`can_gen_move`、`can_switch`），不留原因；座位的校验和训练环境的掩码各读各的，没有一个地方能回答"这个座位现在能交什么"。现在问的在 `engine/legality.py`（155 行，只导入 `typing` 和 `lib.functions`）：`move_limits`（每一招为什么不能选：锁着的招、讲究道具、再来一次、蓄力、定身法、挑衅、没有 PP）、`can_act`（要不要歇息）、`can_choose`（是不是懒惰）、`switch_limit`（Magnet Pull、Arena Trap、被招式困住、锁着的招、要歇息）；`finish_turn`（16 行）问它们，答案和原来一模一样。`legal(player, env, players)` 回答一个座位现在能交什么（`LegalActions`）：四个招式槽各一个 `Choice`（能不能选、为什么不能），`mega`、`z`、`struggle`，`switch`（在场的那只能不能作为出招回合的动作换下），`bench`（六个位置各能不能换上、为什么不能）。眼下只有用例在问 `legal()`，阶段 3c 的 `Battle.legal()` 把它交给驱动；座位的校验和掩码照旧读引擎留下的限制。
- 为什么：架构提案的阶段 3a。要知道"为什么不能选"，不再把条件抄一遍；留下的就是执行的，问的和执行的不可能各说各话。阶段 3c 的 `Battle` 门面和决策方都从这个回答出发。
- 代价和收益：引擎慢 1 % 上下（一回合 135.4 → 137.1 微秒），策略 AI 的决策看不出变慢：`finish_turn` 多问四个规则函数的价钱，没有改代码去省，合入就是接受。换来的是"为什么不能选"问得出来，带原因。
- 怎样确认行为没变：`tests/test_engine_legal.py` 留着 `finish_turn` 原来的写法（从 `master` 按脚本原样取出，不手抄），在一份对局的两份副本上新旧对照：各种机制的对局每三个停下的地方取一个（两百多个），28 个手写的场面（规则认得的每一种限制）和一个只有三招的宝可梦，留下的四样和之后引擎留着的一切逐一相同；查询里只有规则说得上才运行的那一行都在某个场面里运行过（新加一个分支、没有为它写场面就失败）。各种机制的对局每一个停下的地方（三百多个）、双方、18 个动作编号逐个交进座位的校验，答复和 `legal()` 一致（一万五千多次）；训练环境的三个掩码和 `Game.get_state` 里的掩码也一致。`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`；全套测试 932 个通过（跳过 1 个）；变异检查 40 项，38 项有测试失败，另 2 项之下对局打不完、跑到时限才停（停之前也有用例失败），没有一项测试看不到。
- 顺带：新记待修清单第 109 条（首发的第一回合不判定能不能换人：`switch()` 进场时把 `can_switch` 置为 True，要等第一回合末尾才判定）和第 110 条（Arena Trap 看的是带这个特性的宝可梦自己接不接地，不是对方），都用探针或读代码数清了，原样留着；说这些限制的待修条目，位置改到 `engine/legality.py`。第 51 条（Magnet Pull 看的是对方的属性）和 Shadow Tag 永远不成立的旧条件也不改，`legal()` 的原因按引擎实际做的说。座位的校验和训练环境的掩码本来就有两处不一致（最后一只在场的那一方收下换回它自己的动作、一只都不剩的那一方收任何位置，掩码都不给），新记第 111 条，用例里点名，原样留着。
- 还没有做的：`legal()` 还没有使用方（阶段 3c 的 `Battle.legal()`）；座位的校验还没有改成问它（阶段 3c）；掩码不动（等价比对工具把掩码的函数绑在没有对局对象的视图上）。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

### #44 — The rules ask a battle through pure functions: engine/queries.py (phase 2h of the refactor)

**规则向对局问的事集中写在 `engine/queries.py`，都是纯函数（不改状态、不抽随机数、不告诉日志）：能力值、一招会做什么、能不能打到目标、谁先出手。`Pokemon.calc_stat`、`Utils.calc_dmg`、`check_useful`、`check_prior` 改成问它，自己只留对对局做的事**（纯结构改动；架构重构阶段 2h；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来四条规则各自一个函数，问的和做的写在一起：`Pokemon.calc_stat`（118 行）、`Utils.calc_dmg`（402 行）、`Utils.check_useful`（190 行）、`Utils.check_prior`（32 行）。现在问的那一半在 `engine/queries.py`（765 行）：能力值（`ability_in_force`、`item_in_force`、`stat_values`、`weight_of`、`stats`）；一招会做什么（`power`、`crit_chance`、`attack_defense`、`damage`，答一个 `Damage`：威力、攻防、各项倍数、击中要害的几率和倍数、这一击会用掉的道具）；能不能打到（`always_hits`、`turned_away`，答一个 `TurnedAway`：原因、对方的特性和它因此做什么；`accuracy`）；谁先出手（`quicker_of`、`priority`、`order_of`）。做的那一半留在规则里：`calc_stat` 问过记住答案（4 行）；`calc_dmg` 告诉日志、抽击中要害和伤害的浮动、用掉该用掉的道具；`check_useful` 留着蓄力、离场、守住，按查询说的原因做对方特性该做的事，掷命中；`check_prior` 同速时照旧每一次都抛硬币，把结果交给查询。调用方没有变，工具没有变。
- 为什么：架构提案的阶段 2h。问和做分开以后，决策方可以随便问（问不改变什么），阶段 3 的 `legal()` 和阶段 5 把规则写成钩子都建立在这个形式上。
- 代价和收益：引擎慢 3.5 %，策略 AI 的模拟慢 6 % 到 7 %：纯函数这一层的调用开销，没有改代码去省，合入就是接受。换来的是问不改变什么：决策方可以对着对局本身问，不必另抄一份。
- 怎样确认行为没变：`tests/test_engine_queries.py` 留着这四条规则原来的写法（从改动前的树按脚本原样取出，不手抄），在一份对局的两份副本上新旧对照：各种机制的对局每三个停下的地方取一个（两百多个），招式表里的每一招（四种场地），两百多个手写的场面（规则读到的每种特性、道具、异常、等级和场地）；答案、报错、打印和之后引擎留着的东西逐一相同。查询里只有规则说得上才运行的那一行都有对照的场面（新加一个分支、没为它写场面就失败）；问了什么都不变；查询只导入 `lib` 的表和助手，不 `emit`、不 `print`、不写属性；规则文件里不再按名字比较查询读的那些特性和道具。`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`；全套测试 912 个通过（跳过 1 个）；变异检查 49 项，47 项有测试失败；另 2 项只有记录看到，补了两条用例之后重跑也有测试失败（全套在这棵树上重跑：912 个通过、跳过 1 个）。
- 顺带：两条读源代码的守卫跟着改（Mold Breaker 看穿的特性名单在 `queries.MOLD_BREAKER_SEES_THROUGH`；出口的门数从 243 处到 233 处）。待修清单里说伤害公式、命中和免疫、能力值的条目，位置改到 `engine/queries.py`（第 102 条里 `main/utils.py` 的 14 处有 5 处也搬到了这里）。
- 还没有做的：`legal()` 要的确定性限制（能不能行动、能不能选招）没有抽成查询，留给阶段 3；旧 AI 自己的伤害公式（`ai/legacy/tool.py`、`ai/legacy/tool2.py`）没有换成 `damage`（换了决策会变，要单独比决策）；让策略 AI 改问不消耗的 `damage`，决策会变，同样另议。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

### #43 — A Pokemon holds no seat, no log and no field: what happens to it are functions given them (phase 2g of the refactor)

**一只宝可梦不再持有对局里的任何东西：座位、日志、场地都由调用者交给规则。原来 `Pokemon` 上作用于它的 25 个方法成了 `engine/mon.py` 的函数，开头统一是 `(log, pkm, env, players)`；座位按座位号排，不按回答的先后；副本不再需要“把对局自己的对象换成副本的”这一步**（纯结构改动；架构重构阶段 2g；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来 `Pokemon` 上有 `self.player`（它的座位）、`self.log`、`self.env`，伤害、治疗、异常状态、能力等级、道具、形态、上下场、回合末这 25 条规则是它的方法，经这三样去拿对局。现在它只知道 `pid` 和 `pkm_id`，别的一概不持有；那 25 条规则是 `engine/mon.py` 的函数（1,013 行），每一条都带着日志、场地和按座位号排的两个座位（`players[pkm.pid]` 是它的座位），`main/pokemon.py` 从 1,338 行到 378 行。流程交给规则的永远是按座位号排的座位，不按回答的先后；告诉日志一只宝可梦时，出口按座位号查它的座位，不带座位就拒绝；副本不再换链接（形状里的 `MON_BATTLE` 删了）；策略 AI 的模拟层不再给宝可梦挂对象（`_LINK_ATTRS` 删了）；等价工具按宝可梦自己说的记它。
- 为什么：架构提案要求状态里不再有反向引用。规则能顺着一只宝可梦走到整局对局，阶段 3 的 `Battle` 外观和阶段 5 的钩子都要这一步先做掉；它也是下一批（纯函数的查询）的形式前提：规则问对局的事不必再经过一只宝可梦去拿对局。
- 代价和收益：一份对局的副本便宜约 5%（静止时 76 / 70 → 73 / 65 微秒，回合里停下来时 95 / 88 → 90 / 84）。无界面的引擎慢约 1.3%（出口每条记录多查一次座位，用剖析器定位过），记下、接受。模拟一个回合和线程版对局没有变。Smart 和 Genius 的每步决策快了 6% 到 9%，原因没有定位，不当作这一批的收益。
- 怎样确认行为没变：多了 7 个用例，守着 `Pokemon` 不给自己座位、日志、场地或对局，`engine/mon.py` 的每个函数怎么拿到对局，出口按座位说一只宝可梦、不带座位就不说，告诉一只宝可梦的每一处都带着座位，带着存事件的日志时模拟对局说的只有记录。`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`；全套测试 889 个通过（跳过 1 个）；变异检查 19 项（在副本树上各撤销一个决定，每次跑用例有时限）：12 项有用例失败，2 项之下一局打不完、测试到时限才停，1 项只有策略 AI 的记录看得出（补了一条用例守住它），4 项在每一局里等价或在这些对局里没有可观察的效果。
- 顺带：待修清单记第 108 条（Unnerve 之下树果隔一次才算在手里，对方没有 Unnerve 之后还在交替），是写下一批的对照用例时读代码看到、用探针跑出来的，没有动。
- 还没有做的：抽出纯函数的查询（阶段 2h，在做）；状态变成纯数据（另议）。
- 没有验证的：Windows；两个界面的控件记录没有重录（这一批不动界面，也不动对局的过程）；没有在窗口、网页和联机里人工打一局。

### #42 — A copy of a battle is made by the shape of the state, not by walking every value (phase 2f of the refactor)

**对局流程的副本（`TurnFlow.clone`）照状态的形状复制：一只宝可梦、一个座位、场地和流程各持有什么，逐个属性写在 `engine/turn.py` 里，每个容器调自己的 `copy()`，不再逐值遍历对局；照形状做出的副本和以前逐值遍历做出的逐一相同**（纯结构改动，为提速；架构重构阶段 2f；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来副本走遍对局的每一个值（三百四五十个，每个约 1 微秒），十二只宝可梦的每个属性也在其中；回合里停下来的时候，帧还要经 `copy.deepcopy` 的簿记。现在 `engine/turn.py` 里写下了状态的形状（`OF_A_MON` 及其后的几张表）：属性是值；是这一部分自己独有的容器，复制；是可能被两只宝可梦共用、只复制一次的容器（Transform 交出的属性表、招式和 PP，Baton Pass 交出的能力等级）；是数据表的，和对局共用；是对局自己的对象（座位、日志、场地），副本的顶上。座位、场地和流程也各有一张。形状之外的属性照旧逐值复制，所以往这些对象上放别的东西不会丢；回合里停下来的时候，帧一个槽一个槽地复制。
- 为什么：阶段 2a 以来副本走遍对局的每一个值，阶段 2e 之后走的个数不随日志变长了，可一直是三百多个。架构提案要副本快一个量级，策略 AI 才换得上内核的副本。
- 代价和收益：一份对局的副本静止时约 300 → 78 到 81 微秒，回合里停下来时约 320 到 350 → 93 到 100 微秒（快了约 4 倍和 3.5 倍）。引擎的吞吐、模拟对局和两种策略 AI 的决策没有变：副本现在只有测试在用，策略 AI 的模拟层是它自己的轻量复制。没有达到一个量级：一只宝可梦有十五个自己的容器，不共用引擎会写的东西的副本就得每个都复制一份，这是一份副本的大半；随机数发生器的复制（约 15 微秒）也省不掉。再快要改状态的表示，另议。
- 怎样确认行为没变：`tests/test_engine_turn.py` 里留着以前逐值遍历的副本（`walking_clone`）当参照：同一局在六百多个停下的地方各做两种副本，值、副本里谁是同一个对象、和对局共用什么，逐一相同。这些地方是四种请求、回合里的 U-turn、Roar、追打、逃出包带、超级进化、Z 招式和 Emergency Exit，Imposter、Future Sight、踩钉子的补位、回合之间、竞技场的对局；没有一局走得到的状态（困住、Baton Pass、形状之外的属性）用手摆出来比。另有形状守卫：引擎给宝可梦、场地和流程的每个属性都在形状里，交给另一只宝可梦的容器都是只复制一次的那些，座位的每个名字都归了类；副本整个复制的容器里只有值。`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`；全套测试 882 个通过（跳过 1 个）；28 项变异检查都有用例失败；引擎的吞吐、模拟一个回合、两种策略 AI 的决策都在波动里，没有测出代价。
- 顺带：`tests/test_engine_report.py` 的一条守卫原来在源码里找字样，现在在代码里找属性的读写（形状表把宝可梦的每个属性名都写成了字符串）。
- 还没有做的：状态里不再有反向引用；抽出纯函数的查询；状态变成纯数据（副本能不能再快一个量级由它决定）。
- 没有验证的：Windows；没有在窗口、网页和联机里人工打一局（不动界面）。

- #41：完善代理的阶段交付规范，区分阶段门禁与最终合并门禁，明确修复预算、Git 授权、验证证据复用、跳过测试与人工验收状态，以及可恢复 Checkpoint 的保留和恢复要求；统一 Python 3.12.x 指引并新增 `.python-version`，保留主分支已有迁移和验证记录。纠正文档中的合并目标和 `.gitignore` 说明，修复原 `PENDING_ISSUES.md` 第 101 条。L0 文档改动，Python 3.12.3 检查 186 个本地链接目标通过，diff 检查通过；未重跑应用测试。

### #40 — An event is data: the engine tells a log of a seat and a Pokemon as records, and a copy of a battle shares what its log keeps (phase 2e of the refactor)

**引擎交给日志的事件里不再有引擎的对象：座位和宝可梦各是一种记录（位置和当时的名字），同值的事件共用一份记录；对局流程的副本共用日志已经记下的事件，不再逐条复制**（纯结构改动，架构重构阶段 2e；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来事件里带的是引擎自己的宝可梦和玩家对象，日志里存着对局（事后读一只宝可梦，读到的是它此刻的样子，不是事件被告知时的样子），副本要一条一条地复制日志。现在 `engine/events.py` 的 `emit` 把玩家说成 `EventSeat`（坐在哪、叫什么），把宝可梦说成 `EventMon`（座位、队伍里的位置、当时的名字）。记录不可变，所以同值的事件共用一份：出口里有两张有界的表，只存值（座位按座位号和名字；宝可梦再加工队伍里的位置和当时的名字），各局共用，满了清空。战报用记录拼文本，神经网络玩家的记忆读记录和读对象一个样，等价工具把记录冻结成原来的形式（已录的基线不用重录）；`TurnFlow.clone` 共用日志已经记下的事件（装它们的列表仍各复制一份）。策略 AI 模拟对局的日志什么都不存（`keeps_events`），引擎把对象原样交给它，不做记录。
- 为什么：事件里存不下对局，拿着一条事件走不到对局（日志对象自己还持有对局）；副本不再为日志里的每一条事件付钱。这是架构提案里“事件是数据”那一步，状态变成纯数据之前的一步。
- 代价：无界面无文本的引擎慢 2% 到 3%（记录按值复用之前是 6%），全在给事件说的宝可梦做记录和查表上；模拟对局和两种策略 AI 的决策没有变慢。
- 怎样确认行为没变：`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`（没有声明的差异，白名单为空；工具认记录，冻结出来和原来一样）；新增 26 个用例（两种日志里没有引擎的对象、记录说的是当时的位置和名字、读事件的读记录和读对象一个样、副本共用日志、同值的事件共用一份记录——改名之后是新的一份、两个副本各说各的、两局之间共用、表满了清空、表里没有引擎的对象、六个线程同时打对局、模拟对局的日志不做记录、代码的形状）；全套测试 872 个通过；29 项变异检查。
- 还没有做的：状态变成纯数据（副本不再复制引擎的对象）；抽出纯函数的查询。`TurnFlow.clone()` 现在只有测试在用，策略 AI 的模拟层还是它自己的轻量复制。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

## 2026-12-02

### #39 — The engine tells what happened through one door; the two marks the log made are the engine's (phase 2d of the refactor)

**引擎的每一条事件都经 `engine/events.py` 的 `emit` 报告；“特性公告了”“谁是输家”这两个标记由引擎做，不再由战报拼文本时顺手做**（纯结构改动，架构重构阶段 2d；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来引擎在 243 处自己调日志，战报（`BattleLog.translate`）拼一条事件的文本时顺手把公告了的特性标成公开、把第一条认输记成输家；不拼文本的日志（训练环境的 `EventLog`）得把这两件事重做一遍，策略 AI 模拟的对局两件都没有。现在引擎的每一条事件都经 `emit` 交给驱动给的日志，这两个标记由 `emit` 在日志听到之前做：特性标在宝可梦身上，输家写在场地上（`Env.loser`，`log.loser` 从那里读）；输的那一条是日志取的最后一条，日志自己计数（`loss_taken`），取过之后不再取。日志只管记和渲染。
- 为什么：架构提案 4.5 节的第三处差别——对局依赖日志的文本被拼出来。出口只有一个，后面的“事件是数据”“状态是纯数据”才有地方落。
- 怎样确认行为没变：`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`（没有声明的差异，白名单为空）。验收的第一遍里线程版对局的消息记录 9 个样本都不同：对局结束时推给客户端的状态里没写谁输了（出口初版在日志听到输的那一条之后才定输家），提交之前修掉，补了用例，重跑通过；新增 21 个用例（出口的两个标记和它们的次序、两种日志、随输的那一行推给客户端的状态、模拟的对局、代码的形状），其中 16 个在这一批之前的树上失败；全套测试 846 个通过；28 项变异检查。
- 和原来不同的一处：策略 AI 模拟的对局也有这两个标记了，落在它的副本和它自己的场地上；没有谁读它们。
- 顺带：修了一处用例的助手（`ACopyTouchesNothing._mutable` 把自己临时建的字典也算进对局的容器里，地址一空出来就可能被副本的遍历撞上）；记下待修清单第 107 条（U-turn 的使用者自己的逃出包带被对方的追打触发时这一回合换两次，规则没有核实到，没有动）。
- 还没有做的：事件变成数据（阶段 2e），状态变成纯数据。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面；线程版推给客户端的状态随输的那一条对上了消息记录，窗口和网页结束时的画面没有人工看）；没有在窗口、网页和联机里人工打一局。

### #38 — Emergency Exit gives way as a request, once the move is over: the engine calls nothing back (phase 2c of the refactor)

**带 Emergency Exit 的宝可梦招式结算完才换人，换人是流程的请求；引擎里最后一处回调对局要换人的地方没有了。这个 PR 改了规则，不只是搬结构**（局部重写 + 规则修复，架构重构阶段 2c；顺带修掉待修清单第 104 条，并把换人相遇时几处换错的地方定下来；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 修复前的症状：带 Emergency Exit 的宝可梦被打到一半血以下，当场就被换下场，不管伤害落在哪一段效果的中间。多段攻击的后几段照它的名字记在刚替上场的那只身上，招式的附加效果（麻痹）落在替上场的那只身上；战报里“Emergency Exit”那一行写的是对方的名字。换人相遇时出错：Dragon Tail 把它换下场要换两次（招式自己的换人把刚上场的又换出去）；U-turn 把它打到一半血以下时两边都换了；U-turn 的使用者被反伤打到一半血以下要换两次，原来那只又回到场上；踩着钉子换上场进到一半血以下时这一换没有换成；两边同时触发时次序看伤害落在哪。
- 改了什么：现在 `Pokemon.damage` 只做记号，对局流程（`engine/turn.py`）在引擎下一个停下来的地方问：招式结算完之后（多段攻击的每一段、附加效果都落在它身上之后），回合末的效果之后，把它换上来的那次换人之后（首发、补位、主动换人踩到钉子）。它和 U-turn 的换人是同一种请求：`BattleEnv` 当场答复，`Game.mainloop` 问自己的玩家。`Game.call_switch` 删除。换人相遇时按规则定：被招式或道具换下场，或者它就是 U-turn 的使用者又被反伤打到一半血以下，只换一次，特性不发动也不写日志；被 U-turn、Volt Switch 打到一半血以下，它换、使用者不换；两边都要换时 0 号座位先换；这一方只剩它一只、被这一下打倒、本来就在一半血以下的，不换。战报里这一行写它自己的名字。
- 没有变的：被这一下打倒的不换；本来就在一半血以下的不换；回合末的效果把它打到一半血以下，还是毒之后、下一回合之前换。最后一只照旧不换，但不再写那一行（它无处可换，特性不发动）。
- 为什么：待修清单第 104 条（规则是招式结算完才换）和架构重构里最后一处回调是同一件事，请求只能在引擎停下来的地方问。
- 怎样确认的：`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`。500 套预置队伍里没有带这个特性的，所以基线到不了这条规则，白名单为空，记录不该动——它证明的是别的没有动。这条规则本身靠对照和用例：十四个场景（上面各种情形）在改动前后的两棵树上各打一遍，日志逐步对照，差异都是上面列的；新增 23 个用例（时机、请求、几处换人相遇、副本在请求处接着走、线程版对局的对照）；全套测试 825 个通过；24 项变异检查。
- 还没有做的：Emergency Exit 的另外三条规则（混乱中打伤自己、Sheer Force、Mold Breaker，待修清单第 106 条）；U-turn 的使用者带着逃出包带、被对方的追打触发时一回合换两次（待修清单第 107 条）；状态和事件变成纯数据。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

### #37 — The threaded game drives the turn flow: Game.mainloop asks its players, the flow plays the turns (phase 2b of the refactor)

**线程版对局接到对局流程上：`Game.mainloop` 只管问自己的玩家，回合和轮次都是 `engine/turn.py` 的**（局部重写，架构重构阶段 2b；纯结构改动，对局逐局不变；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：`Game.mainloop` 原来自己还留着一段对局流程（收首发、一轮一轮的循环、补位的循环，四十来行）。现在它建一个 `TurnFlow`，由 `Game._play` 驱动：每个请求照旧给自己的玩家发信号、等他们交进来，把答复按交来的次序交给流程；回合内被强制的换人、等的时候对局被结束（认输、窗口关了）、两轮之间继不继续，都按以前的规矩处理。`Game.send` 不再顺手把 Z 招式转换好：流程在收到动作的地方转换（`submit` 和 `play` 两处，已经转换过的照留）。线程、信号、轮询、Emergency Exit 的回调、留给策略 AI 的模拟层和引擎测试的 `Utils.step_turn` 都没动。
- 为什么：三个驱动（训练环境、线程版对局、策略 AI 的模拟层）从此走同一份流程，改流程只改一处；后面把状态变成纯数据、把最后一处回调改成请求时，不用再改第三个地方。
- 怎样确认行为没变：新增对照测试 `TheThreadedGame`：同队伍、同种子、同动作，线程版对局和 `BattleEnv` 驱动流程打出来的，11 个打完的固定场景每个决策点的观测、掩码、动作和事件都相同。`9bd1b52` 的 16 份基线在 Python 3.12 上验 24 条命令，全部 `0 differ`（线程版的消息样本也在里面：认输、重赛、断线）；全套测试通过；18 项变异检查。
- 顺带：一条服务器测试原来靠替换 `game.utils.step_turn` 把对局停在回合中间，`Game.mainloop` 不再调它，改成替换 `game.utils.use_move`，断言没变。
- 还没有做的：Emergency Exit 的换人改成请求；状态和事件变成纯数据；`Game.mainloop` 的线程和轮询（阶段 4 换成 `Session` 时）。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）；没有在窗口、网页和联机里人工打一局。

### #36 — Move the project to Python 3.12

**项目从 Python 3.7 换到 Python 3.12**（环境和文档；`requirements.txt`、`README.md`、`CLAUDE.md`、`ai/README.md`、`docs/ai/DNN_AI.md` 写明 3.12 和验过的版本；从这一批起测试只在 3.12 上跑）

- 为什么：2026-12-02 的决定。此前代码按 3.7 写，每一批验收要在 3.7 和 3.10 上各跑一遍，占验收时间的一半。
- 改了什么：等价工具读依赖版本的那一个函数改用标准库的 `importlib.metadata`（Python 3.12 的虚拟环境默认没有 setuptools，旧写法不报错，会把每个依赖都记成“没有装”），清单的用例多了一条检查。代码本身不用改。
- 怎样确认：换之前先在 Python 3.12.3 上跑全套测试（791 个，通过）；换之后 3.12 上全套 792 个通过、工具 70 个用例、冒烟五条、`9bd1b52` 的 16 份基线 24 条命令全部 `0 differ`。记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节。
- 注意：待修清单第 102 条的 35 条语法警告在 3.12 上导入时默认就打印，`fix/status-is-literal` 合入之后消失。Windows 上 3.12 环境的路径还没有写进 `CLAUDE.md`，环境建好后补上。
- 没有验证的：Windows；带 CUDA 的 torch；torch 1.11 存的旧模型文件在新环境下能不能加载。

### #35 — The turns of a battle as an explicit state machine that stops at every request (phase 2a of the refactor)

**对局流程只写一份：`engine/turn.py` 的 `TurnFlow`，停在每一个请求处，任一处可以复制**（局部重写，架构重构阶段 2a；纯结构改动，对局逐局不变；详细记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：一个回合怎么走原来写在 `Utils.step_turn` 的函数体里，`BattleEnv._loop` 用协程再走一遍；引擎在招式做到一半要人换人的五处地方回调对局（`game.call_switch`：Eject Button、Red Card、U-turn 这类、Dragon Tail 这类、Roar 这类，和换下场时挨 Pursuit）。现在是显式的状态机 `TurnFlow`：四种请求（选首发、出招、补位、回合内被强制的换人），`begin()`、`submit()` 一次一个请求地驱动整局；引擎原来回调的地方改成返回 `Switch`，带着换好之后接着做的几层，走到哪一步是数据，不是挂着的生成器。`BattleEnv` 驱动它，接口没变；`Game.mainloop`、`sim.play_turn` 和引擎的测试还调 `Utils.step_turn`，它现在是一层壳。引擎里只剩 Emergency Exit 一处回调。
- 为什么：这是"可复制的内核"的第一批。任一请求处 `clone()` 得到的副本有场地、双方队伍、走到哪一步和自己的随机数，和本体各自往下走，事件、观察、请求相同，彼此不牵动；共享的只有招式的数据表和图鉴。
- 怎样确认行为没变：`9bd1b52` 的 16 份基线在 Python 3.7 和 3.10 上各验 24 条命令，全部 `0 differ`，白名单为空，等价工具没改；回合内被强制的换人在基线里出现得不多，另外 43 个手写的场景在改动前后的两棵树上逐个停点对照（种子 1 到 14，602 次），全同。新增 `tests/test_engine_turn.py`，40 个用例；33 项变异检查每一项都有用例发现。
- 性能：训练环境、竞技场的吞吐和策略 AI 的采样都在新旧交替测量的波动之内；策略 AI 模拟层走一个回合从 166 微秒变成 181 微秒（多出的是壳和状态机逐步走的开销，记在方案里，阶段 3 重做模拟层时一起看）。复制一份对局：首发前 0.37 毫秒，之后日志里每多一条事件多约 1 微秒（第 98 回合 0.86 毫秒）。
- 带着的两个引擎修复：换下场的宝可梦不改图鉴的属性（#30）；Emergency Exit 一触发不再崩（#31）。这个分支的前两个提交就是它们同一个补丁，先合那两个 PR，再把这一分支放到新的 `master` 上时去掉它们；待修清单新增第 104 条（Emergency Exit 换人的时机）和第 105 条（被 Roar 换下场的宝可梦从后备里发动逃出包带），第 38 条补上 Transform 之后共用属性表。
- 还没有做的：`Game.mainloop` 和 `sim.play_turn` 外层的循环（下一批把线程版接到流程上，带"同队伍、同种子、同动作，线程版和新内核的事件相同"的对照）；Emergency Exit 的换人改成请求；状态和事件变成纯数据。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）。

### #34 — The arena plays on BattleEnv: one synchronous turn loop less (phase 1b of the refactor)

**`ai.arena.SyncGame` 打在 `BattleEnv` 上，只带着竞技场自己的东西（计时、策略 AI 的决策报告、谁中止、谁崩溃）；它自己那份和 `BattleEnv` 重复的回合循环删了**（纯结构改动，架构重构阶段 1b；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：`SyncGame` 自己的回合循环（`run`、`play`、`call_switch`）删除，改成向每个座位要动作、交给 `BattleEnv.step`。`BattleEnv` 的构造函数可以带来这一局的 `Game` 和日志，三个钩子说明哪些是竞技场自己的（发队伍、一回合之后对局继不继续、回合内被强制的换人座位交不出动作）；它对外的接口没有变。竞技场打出来的对局和以前逐项相同：`Game(mode='test')` 开局、真实的 `BattleLog`、座位自己发队伍、全部从模块的 `random` 取数、回合内被强制的换人交不出动作时把这一回合打完、在最后一个允许的回合分出胜负算超时。
- 为什么：同步的回合流程写了两遍（竞技场的循环和 `BattleEnv._loop`），改一处流程要改两处，还得另外证明两处一样。用竞技场这份循环的有 `play_one`（竞技场、联赛、自对弈）、等价工具的 `--driver arena` 和七个测试模块。
- 怎样确认行为没变：`9bd1b52` 的 16 份基线在 Python 3.7.12 和 3.10.21 上各验 24 条命令，全部 `0 differ`（没有声明的差异，白名单为空）；其中竞技场的三份（4,200 局，连同竞技场对每一局报告的东西）走的是新路径，等价工具一字未改；新增 14 个用例（`tests/test_arena.py`）；全套测试 744 个通过；18 项变异检查，17 项有用例失败，1 项没有可观察的效果。
- 顺带保住的：竞技场、联赛和策略 AI 从来不需要 numpy，现在打一局内置玩家的对局也不导入它（`ai.neural.env` 只在算掩码时导入它）。
- 性能：竞技场随机对随机每秒 67.2 → 63.8 局（慢约 5%），原因定位到每个决策点多出约 5 微秒（给 `trace` 算动作的编号、准备并校验一步、协程的收发）；会思考的玩家看不出来。记下，阶段 3 把 `BattleEnv` 变薄时再看。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面）。

### #33 — Draw from the generator of the battle and report through its outlet (phase 1a of the refactor)

**一局对局的场地（`Env`）自带取随机数的发生器和报告的出口；训练环境和策略 AI 的模拟对局把自己的设在场地上，不再在运行时换掉引擎模块里的 `random` 和 `print`**（纯结构改动，架构重构阶段 1a；没有声明的差异；记录在 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节）

- 改了什么：原来 `BattleEnv` 用 `engine_scope`、`player_scope` 在引擎运行时替换引擎的模块，策略 AI 的模拟用 `Sandbox` 做同样的事（靠一把全局锁串行），同一个进程里两局对局不能同时跑。现在 `Env` 有 `rng` 和 `outlet` 两个属性，不给就是模块的 `random` 和内置的 `print`，以前每一局都是这样：`BattleEnv` 在自己那一局的场地上设自己的发生器和一个不出声的出口，队伍也用自己的发生器造；模拟的对局是场地的副本，副本的发生器是沙盒，不会继承被复制那一局的。两个 scope 删除。有意留在模块级的四处取随机数（`RandomPlayer` 选招；开局的定分级和性格；随机预置队伍的抽取；`engine/queries.py` 的 `gen_def_type`）挪动任何一处都会改某个驱动的取数次序，由 `tests/test_engine_rng.py` 列成名单，名单之外再出现一处就失败。
- 为什么：共享的模块状态是后面每一批都要碰的。不先清掉，竞技场接不上 `BattleEnv`，模拟层也换不成内核的副本。
- 怎样确认行为没变：`9bd1b52` 的 16 份基线在 Python 3.7.12 和 3.10.21 上各验 24 条命令，全部 `0 differ`（没有声明的差异，白名单为空；各驱动取数的次序不变）；新增 13 个用例（两局对局交错走步、分在两个线程里各等于单独打的那一局；取数的来源；模块级取数的名单）；全套测试 730 个通过；5 项变异检查，测试和记录都发现了。
- 和原来不同的一处：`Pokemon` 的构造函数原来把每一份配置打印一遍，这条打印删了（构造函数没有出口，也没有谁读它）。
- 还没有做的：`SIM_LOCK` 留着，`ai/smart_ai/brain.py` 还在拿它；阶段 3 把模拟层换成内核的副本时删。
- 没有验证的：Windows；两个界面的控件记录没有重录（不动界面，对局默认的出口就是原来的 `print`）。

### #32 — Make the web server's limit test wait for the first page to have its place

**网页服务器“同时最多几局”的那条测试在机器忙时不再偶发失败**（只改测试，4 行）

- 修复前的症状：`test_how_many_battles_are_played_at_once` 连着开两个页面，指望第二个被告知服务器忙。服务器在一页握手之后、收完客户端可能早发的帧（最多 0.2 秒）之后才把它计数，这一小段时间里前后脚连上来的两页争最后一个位子，机器忙时可能是第二个抢到，测试随后等十秒等不到回话。#29 的更新日志里已经写着这条测试时过时不过；架构重构阶段 1a 和 2c 的验收链里各丢过一次（负载 250 以上）。
- 改了什么：测试先等第一页拿到位子，再连第二页。服务器没有动：它从不超过 `max_pve`，前后脚连上来的两页谁拿到最后一个位子，对访问者没有区别。
- 验证：把线程切换间隔调成 1 微秒（进程于是像在忙的机器上一样频繁换线程），修之前 150 次里失败 1 次，修之后连过 300 次（Python 3.10）；3.7 上 150 次通过。3.12.3 上在这个提交的导出上跑网页服务器、网页和联机服务器三个模块，117 个通过；修的那一条连跑 100 次，0 次失败。

### #31 — Emergency Exit: the game goes on when the Pokemon gives way

**紧急脱离发动之后对局不再中止**（修复；没有对应的待修条目，是写架构重构的可复制内核时发现的）

- 修复前的症状：带 Emergency Exit 的宝可梦被打到一半血以下、换下场的那一刻，对局报 `TypeError: '>=' not supported between instances of 'NoneType' and 'int'` 结束，竞技场、训练环境和线程版对局里都一样。500 套预置队伍都没有这个特性，所以基准一直没碰到。
- 原因：`Pokemon.damage` 向对局要了换人之后什么也没返回，造成伤害的那一招拿它和 0 比较。
- 修复后：`damage` 返回它造成的伤害，对局接着进行。
- 回归测试：`tests/test_engine_exit.py`，3 个：换人之后对局继续；只有一击把它打到一半血以下才换；招式造成的伤害和报的一致。
- 留下的：按规则是招式的效果结算完才换，现在是伤害落下的地方就换；这次没有动。
- 验证：L1。全套测试在 Python 3.10.21 和 3.7.12 上各 650 个通过（跳过 1 个），冒烟 1a、1b、2a、2b、3 通过；`9bd1b52` 的 16 份基线 24 条命令全部 `0 differ`。没有验证的：Windows。

### #30 — A Pokemon that switched out keeps the dex's types to itself

**换下过的宝可梦不再改图鉴的属性**（修复；没有对应的待修条目，是写架构重构的可复制内核时发现的）

- 修复前的症状：一只宝可梦第二次上场之后，被 Trick-or-Treat 或 Forest's Curse 加了属性、或者用了 Burn Up 去掉属性，这个物种在图鉴里的属性就跟着变了，同一进程里之后建出来的这个物种的宝可梦一开始就是改过的属性。循环赛、服务器、采集这类连着打好几局的场合，一招就改了后面所有的对局。500 套预置队伍都没有这三招，所以基准和测试一直没碰到。
- 原因：`Pokemon.reset`（宝可梦下场时调用）把图鉴条目的那份属性表直接给了它（`attr` 就是 `base_attr`），这三招又是原地改 `attr` 的。
- 修复后：`reset` 给它一份自己的表，和构造函数一样。
- 回归测试：`tests/test_engine_types.py`，5 个：加上或去掉的属性只留在这一只身上、图鉴不变；之后建的宝可梦从图鉴的属性开始；经引擎的回合走一遍，Trick-or-Treat 和 Burn Up 各一组。
- 验证：L1。全套测试在 Python 3.10.21 和 3.7.12 上各 652 个通过（跳过 1 个），冒烟 1a、1b、2a、2b、3 通过；`9bd1b52` 的 16 份基线 24 条命令全部 `0 differ`。没有验证的：Windows。

### #29 — Port the rebuilt setup dialog to the web client, lay the page out for phones, and rule that UI changes reach both clients

**网页客户端的对战设置追上桌面端，并且能在手机上用**（新功能加移植，修掉原待修清单第 92 条；给代理的规则也在这里改了。详细文档 [`WEB_CLIENT.md`](WEB_CLIENT.md)）

- 修复前的症状：#25 把桌面端的对战设置对话框按新设计重做了，网页上的还是之前那一个——四个标签页加一段文字预览，预置队伍不能搜索和收藏，随机队伍看不到抽到的是哪一套，文本解析得了就能开始，不看检查。窗口按桌面的尺寸排，手机上要缩放才看得全，靠悬停才看得到的信息在触屏上点不出来。
- 是什么：网页的对战设置按 #25 之后的桌面端重新移植。两栏：左边是分级、对手和队伍来源，右边是这个来源的页面、六张卡片和检查结果。预置队伍能搜索（名称、编号、精灵和标签）、按标签筛选、收藏、按默认 / 收藏 / 最近排序；随机队伍当场抽一套、可以换一套；粘贴和导入的队伍有文本视图；一只宝可梦的配置（努力值、能力值、招式、能不能 Mega）悬停或点卡片出来；只有通过检查的队伍才能点"开始对战"。人机对战里随机队伍打的就是对话框给玩家看的那一套，和桌面端一样。
- 怎么用：和以前一样，打开页面，菜单点 1（人机）或 2（联机）。手机上用浏览器打开服务器的地址就行。
- 手机布局：屏幕小于 960×560（桌面布局缩下去也看不清）起对战窗口换手机布局，竖屏是一栏、横屏是左右两块，控件和消息都不变；390×844、360×640、412×915、844×390、667×375、915×412 不用滚动，更小的屏幕整栏滚动。触屏上点一下出提示，按住看出招说明、松手不出招。对战设置在手机上是全屏的一栏，一只宝可梦的配置是贴着底边的卡片，底上一行固定是检查结果的简称、取消和开始；屏幕矮的时候（手机横过来、高不过 560 的窗口）这一行也换成检查结果的简称。对话框的按钮不小于 44 像素，输入框是 16 号字。
- 做法：对话框在 `web/setup.js`、`web/setup.css`（页面的第七个脚本）。页面不判规则，队伍由服务器调桌面端同一个函数检查。接口：新增 `/api/presets`（每套预置的名称、编号、六只、小头像的地址和标签）；`/api/team/preview` 改成返回 `main/team_preview.py` 的模型；`/api/team/check` 并进去，删掉；`team` 消息的随机队伍可以带 `preset_id`，服务器核对它存在、属于这个分级、通过检查，人机对战中由 `myPlayer.apply_team_choice` 交给玩家。小头像和精灵图的地址由服务器给（`WebServer.icon_url`、`sprite_url`，和 `main/team_art.py` 同一套规则：素材里没有的形态退回物种的图，不是图片的条目当没有），页面不再自己拼文件名；小头像的地址和桌面的 `mini_icon` 对图鉴全部 1240 个名字比过，两边一致。对战服务器的线上协议、桌面客户端、引擎没有改。
- 规则：[`agent_docs`](agent_docs/) 加了约束，以后界面改动不再只做一边。[`WORKFLOW.md`](agent_docs/WORKFLOW.md) 2.1 写明什么算界面改动、两边在同一个 PR 里一起改、以桌面为准、移植的是行为、网页要能在手机上用；[`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 5.8 是两边的验收；根目录 `CLAUDE.md` 的工作流程和自查里各一条。
- 有意不一样的地方都在手机和触屏上（两种手机布局、点一下出提示、全屏的一栏、贴底的配置卡片、矮窗口底上的状态），记在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节。桌面上对战窗口的样子和改动前一样。
- 验证：L2（接口有变化）。`tests/test_web_client_js.py` 29 → 35 个，`tests/test_web_server.py` 50 → 56 个。验收用的机器是 Python 3.11、没有 numpy 和 torch：界面、网页、服务器相关的 13 个模块共 350 个，失败的 24 个在改动前的代码上同样失败，`test_how_many_battles_are_played_at_once` 在那台机器上时过时不过；全套其余 20 个模块改动前后结果相同；神经网络的 10 个模块没有跑。语料随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后逐局比对 0 局不同；冒烟 1a、1b、2a、2b、3 通过。对战窗口：同一局录下来的消息依次交给改动前后的页面，1280×800 和 1000×700 各 10 张截图逐像素比，除战报里 "Replay saved: 路径" 那一行外最多差 68 个像素。对战设置：无头 Chromium 里用鼠标键盘从菜单走到"开始对战"，1280×800、1024×768、900×660 全过；用触屏事件走同一遍，390×844、360×640、768×1024、844×390、667×375、915×412 全过；预置、随机、粘贴三种来源各开一局真的人机对战，打的就是对话框最后显示的六只。
- 没有验证的：真机、iOS Safari、Firefox、软键盘弹出后的样子；和桌面对话框的对照只做到 node 里的测试拿桌面的 `PresetModel`、`PresetFilter`、`_show_status`、`check_json`、`setup_theme` 比同一批输入（验收的机器上离屏的 Qt 画不出字，样子只比了位置和大小）；高不过 560 的桌面窗口用鼠标没有走完一遍；联机没有在浏览器里实打。
- 留下的：待修清单第 97–102 条。

### #28 — Add the equivalence tool and the baselines of phase 0, and refresh the architecture proposal

**等价比对工具 `tools/equivalence.py`**（新功能，架构重构阶段 0 的护栏；测试在 `tests/test_equivalence.py`，新增 70 个；详细文档 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)）

- 是什么：重构方案（[`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md)）改引擎之前先立的护栏。改动之前录下一批对局，每个决策点（选首发、出招、倒下后的补位、回合内被强制的换人）记下被问的一方看到的观测、对方那一刻的观测、合法动作、上一点以来的事件和战报文本、交出的动作，另记对局怎么结束。改动之后按同样的动作重演一遍，逐点、逐字段比较，报出每一局第一处不同的位置和字段路径：改动之前录的记录在改动之后验证通过，这个改动就是等价的。工具不改引擎。
- 怎么用：`python tools/equivalence.py record --games 2000 --seed 2026 --mirror --out <仓库外的文件>` 录制；`python tools/equivalence.py verify <文件>` 验证，退出码 0 全部相同、1 有差异、2 记录不能用。有意要的差异用 `--known <规则.json>` 逐条登记并写明原因，登记了却没有出现的规则也算验证失败。`--driver arena` 是竞技场的方式，整局再打一遍，连它报告的东西一起比；`--mode ai` 让策略 AI 按录时的种子和采样数重新决策（无限时间预算），比选择和评分；`ui` 录线程版对局发给每个座位的消息和座位交出的动作；`bench` 测性能。
- 固定样本：`tests/equivalence_scenarios.json` 是 15 个固定场景（选首发、Mega、Z、挣扎、自主换人和被强制的换人、一步里几次暂停、双方补位、踩钉子再倒下、终局，以及已知的失败）；`tests/equivalence_ui_samples.json` 是 9 个界面样本（开局、普通出招、Mega/Z、回合内换人、双方补位、认输、重赛、两种断线重连）。
- 基线：`9bd1b52` 上的 16 份记录放在仓库外，引擎 4,215 局、竞技场 4,200 局、AI 60 局、界面 9 个样本（10 局），每份带清单（提交号、工作区和工具的摘要、解释器和依赖的版本、数据文件的摘要，以及每局的队伍文本、分级和种子）。桌面窗口和网页对这个界面样本各留了 25 份控件状态的记录，两者之间已有的三处差别登记在案，没有改。
- 文档：`docs/agent_docs/ACCEPTANCE.md` 5.3 到 5.7 和第 6 节改用这个工具做等价检查；重构方案按 `9bd1b52` 复核、改写并完成评审，阶段 0 已勾上，后面的阶段按 7.3 节的门槛推进；#29 合入之后方案跟着改了：两边同改的规矩、网页的对战设置、`web/` 的文件数和行数、测试的个数，待修清单里新记的那条顺延成第 103 条。
- 查明的事（文档第 8 节）：同一个任务在 `BattleEnv` 和竞技场里不是同一场对局，两边给引擎和玩家分随机数的办法不同，所以两份基线各比各的，阶段 1b 把竞技场接到 `BattleEnv` 上时要保住竞技场原来的取数次序；线程版对局（`Game.mainloop`）按座位线程醒来的先后收动作；逐点录制比空打慢 30 倍左右，只用于等价检查。
- 验证：L2。工具的 70 个用例在 Python 3.7.12 和 3.10.21 上各通过一遍；全套 717 个在两份解释器上各通过一遍（`master` 自己 647 个），跳过 1 个；阶段 0 最初是在 #27 的 `master` 上验的（705 个对 635 个），#29 合入后重验了这一遍。16 份基线记录在两份解释器上各验了 24 条命令（AI 的另按只重演动作验了一遍），全部 `0 differ`，8,475 局没有一处差异；#29 合入后在 `e32dabd` 上拿同一份基线重验（Python 3.10，24 条命令），也全部 `0 differ`。线程版对局在固定场景下与 `BattleEnv` 逐点相同，随机抽的 180 局里分出胜负的 172 局也逐点相同。两个界面的控件状态记录整个目录重跑一遍，9,266 行逐行相同。变异检查：改伤害系数、屏蔽一条事件、改事件的文本、改观测的一个字段、翻一位掩码、改一步动作、改终局、改 AI 的一个评分，每一项都定位得到字段，撤回后恢复。冒烟 1a、1b、2a、2b、3 在两份解释器上通过。
- 没有验证的：Windows 上的界面（桌面窗口是离屏渲染的，Windows 字体换成了 Liberation）；断线重连的样本记的是窗口被告知了什么，不经过真的服务器；时间数字来自别人也在用的机器，只能当量级。
- 还没有做的：克隆时间（内核还没有 `clone()`）；驱动和比对两个界面的脚本还在仓库外，阶段 4 切换之前整理进 `tools/`；待修清单第 103 条按方案在阶段 2 之后单独修。

## 2026-12-01

### #27 — Add a web client: the battle window in a browser, served by the game server

**在浏览器里打开的同一个对战窗口**（新功能，建立在 #26 之上；详细文档 [`WEB_CLIENT.md`](WEB_CLIENT.md)）

- 是什么：桌面客户端能做的三件事都能在网页里做，人机对战、联机、回放。页面是对战窗口（`main/client_ui.py`、`main/client.py` 和登录、对战设置两个对话框）的 HTML、CSS、JavaScript 版本：控件同名、文字相同、行为相同。引擎不在浏览器里跑，还在服务器上跑。
- 怎么用：`python main/server.py` 的窗口多一行"网页端口"（默认 8080），点"启动服务器"时页面跟着起来，状态栏显示地址；别的机器用浏览器打开这个地址就是菜单，和 `run.py` 问的一样。不带窗口：`python main/web_server.py`（网页加联机服务器，需要 Redis），加 `--no-online` 只起人机对战和回放。起来之后打一行 `Web client: http://…/`。
- 做法：页面在 `web/`，六个普通脚本共用一个全局 `PBE`，没有构建步骤，没有依赖。`main/web_server.py` 只用标准库：提供页面和素材、两张启动要用的表（`/api/config`、`/api/moves`）、对战设置在 Python 里做的两件事（`/api/team/preview`、`/api/team/check`）、回放的存和读（`/api/replay/save`、`/api/replay/open`），以及两条 WebSocket。`/ws/pve` 在服务器上用 `Game(mode='1p')` 替页面打，和 `Client.start_local_battle` 一样；`/ws/online` 是到 `main/server.py` 的网关：校验页面发来的一切（动作是两个整数，队伍是线上形式，回放文件只用不加载任何类的 `Unpickler` 读），写成线上格式交给对战服务器，对战服务器分不出对面是桌面客户端还是网页，两边在联机里遇到的是同一个服务器、同一批账号。
- 接口：服务器窗口多一项网页端口（`ServerWindow.web_port_input`、`start_web`、`stop_web`），`main/server.py` 启动时导入 `main.web_server`（`DEFAULT_WEB_PORT`、`WebServer`）。对战服务器的线上协议、桌面客户端、引擎都没有改；对战服务器自己的修复在 #26。
- 有意改变的行为：服务器窗口点"启动服务器"时同时起网页客户端；网页端口被占着的时候弹一个警告，对战服务器照常运行。对桌面客户端没有别的影响。
- 和桌面客户端有意不一样的地方（登录对话框里不能改服务器地址、不写 `log.txt`、回放文件在服务器上、窗口在小屏幕上整体缩小等）、安全上的检查：见 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4、5 节。
- 验证：L2。新增 `tests/test_web_server.py` 50 个、`tests/test_web_client_js.py` 29 个；全套 635 个通过（`master` 自己 530 个），跳过 1 个。桌面窗口和页面逐控件对账：10 组配置 5,859 条记录 323 次点击一致，看得见的差异只有这台机器的字体造成的三类。在无头 Chromium 里用鼠标键盘从头走一遍，53 项检查全过，连跑三遍都是。拿 `master` 的桌面客户端（`82bb3a5` 的代码，离屏）对着网页实打联机，两种入座顺序各 16 项全过。语料随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后 0 局不同。冒烟 1a、1b、2a、2b、3 通过。
- 没有验证的：只在无头 Chromium、替代的字体下看过；Windows 上的观感、触屏和手机、别的浏览器没有跑；真的 Redis、TLS 没有试；对打的桌面客户端是 Linux 上离屏的 Qt，不是 Windows 上的。
- 还没有做的：页面的对战设置对话框还是 #25 之前的样子（待修清单第 92 条）；没有观战和棋谱列表（第 94 条）；是明文的 HTTP，服务器不检查 Host（第 93 条）。

### #26 — Fix the game server: pairing at once, writes to sockets, and clients that leave and come back

**对战服务器（`main/server.py`）原先没有测试**（新增 `tests/test_server.py`，26 个用例）。做网页客户端（#27）时它的联机测试反复出问题，又拿桌面客户端对着网页实打，逐个查出来的。线上协议没有变，桌面客户端不用改。这些修复放在一个 PR 里，没有一条一个：它们大多在同样几个函数里（`verify_client`、`send_message`、`remove_player`、`flush_server`），是同一批测试查出来的，逐条拆开多数要写两遍。

- 配对：两个客户端同一时刻登录（或者一个在请求重赛）时，各开一局等对手，谁都等不到。原因：`verify_client` 每个连接一个线程，找"等待中的对局"和开新局之间没有互斥。修复后：`Server._waiting_lock`，后到的进先到的那一局。守住它的：`tests/test_web_server.py` 里对着真的服务器的两个用例（随 #27 进来）。
- 没登录的连接：连上端口却没在三秒内发来登录行的连接（扫端口的、卡住的客户端）占一个没有名字的座位，下一个登录的人被配给它，一直等它出场。修复后：这样的连接没有座位。守住它的：`test_a_connection_that_does_not_log_in_gets_no_seat`（`tests/test_web_server.py`）。登录行来得比三秒晚的，登上了却排不进对局，这一条没有修：待修清单第 91 条。
- 往 socket 里写：对局的线程和客户端的线程直接往客户端的 `QTcpSocket` 里写，Qt 不允许：每发一个状态报一行警告，窗口的事件循环偶尔段错误，或者空转不停。修复后：谁要写都只把要写的字节交给窗口的线程（`Server._writing`），窗口线程自己的也排队，按提出的先后写出去，所以对局结束后不会再有"请出招"发到客户端。守住它的：`LinesToEverybodyTests.test_what_is_asked_for_is_written_by_the_window_s_thread_alone`，以及 `tests/test_web_server.py` 里对着真的事件循环的 `test_a_client_is_written_to_by_the_window_s_thread_only` 和 `test_what_was_asked_for_first_is_written_first`。
- 重连时补发的状态不是最新的：客户端不在的时候发给它座位的状态没有被记下；它重新登录的那一瞬间（登录行已经处理、新连接还没放进座位）发来的状态被丢掉；运营发给所有人的一行字占掉了补发的那一条，而且在第一个还没登录的客户端那里就停了。客户端拿着旧状态点了招，引擎等的是换人，按设计整局被结束。修复后：一个座位最新的状态总会记下，把新连接放进座位和补发在同一把锁里（`Server._seats_lock`、`Server._seat`），发给所有人的一行字不动补发的那一条。守住它的：`ComingBackTests` 的前两个，`LinesToEverybodyTests.test_a_line_to_everybody_leaves_the_last_state_of_a_seat_alone`。补发的仍是座位最后一条状态，已经答过的出招会再问一遍，这一条没有修：待修清单第 95 条。
- 对局结束后才回来的客户端：对局打完、从服务器上拿掉之后它才回来，连接线程抛 `KeyError`，客户端从此挂着，等不到任何状态。修复后：它被告知对局的结局，座位留着，可以重赛。守住它的：`test_one_that_comes_back_after_its_battle_is_over_and_gone`、`test_a_battle_the_server_lists_no_more`。
- 对局进行中座位被拿走：客户端离开两分钟后座位被拿出来时，原先先拿座位再结束对局，0 号位时两边都抛 `IndexError`，座位从此留在服务器的账上，再登录被当成重连到一局已经没有了的对战。修复后：先结束对局再拿座位（`Game.remove_player`）。对局的线程多半正在打一个回合，剩下的玩家是按位置找的，所以对局结束后玩家留在原处；从外面结束的对局不再往外发东西（之后再来的战报会被客户端当成对局还在打），也不再记战绩（对局这时候已经不在服务器上，去记是 `KeyError`）。守住它的：`LeavingMidBattleTests` 的七个，其中有对局的线程正停在一个回合里的那一个。
- 两个客户端都到了、对局还没标成"开始"的那一刻有一个走了：对局带着一个玩家走下去，死在自己的线程里。修复后：对局结束；还在等第二个客户端的对局不结束，留给下一个登录的人。守住它的：`test_one_that_leaves_as_the_second_client_comes`、`test_a_battle_that_waits_for_its_second_client_keeps_waiting`。
- 回合中间的换人：对局里用了 U-turn 这类招式，引擎会在回合中间等一方选出下一只；这时对局结束了（认输、关掉窗口），那一方不会再交出选择，对局的线程就一直等下去，开过这种对局的进程也退不掉。界面那边的玩家线程同理：对局已经结束、它自己的状态还没来得及改的时候，还在等窗口的答案，接着抛异常。修复后：对局一结束就不等（`Game.call_switch`、`main/ui_player.py` 的 `gen_valid_action` 和 `gen_valid_switch`）。守住它的：`test_a_switch_asked_for_inside_a_turn_is_not_waited_for_once_the_battle_is_over`、`PlayerOfAnEndedBattleTests`。
- 同时结束：一局对局被它自己的线程和拿走座位的线程各结束一次，后到的抛 `KeyError`。修复后：`Server.remove_game` 拿不到就什么都不做。守住它的：`test_a_battle_that_is_removed_twice`。
- 离开时的异常：对局结束后、或者点了"停止服务器"之后离开的客户端，在它的线程里抛异常；两条挨着发到的消息（出招后马上认输）被当成一条读，异常从槽里出来，PyQt5 会因此结束进程；"停止服务器"逐个结束对局的时候，对局自己的线程会把对局从清单上拿走，窗口那边还在遍历这张清单，也在槽里抛异常。修复后：都不会（`Server.split_messages`、`_read_data`、`_read_move`、`flush_server`）。守住它的：`MessagesOfAClientTests`、`StoppingTheServerTests`、`LeavingClientsTests`。
- 战绩：联机的战绩记反了，赢记在输的那个座位上；没人输的一局（回合上限）记成 1 号位赢。修复后：`Game._count_win`，赢记在没有输的那个座位上，没人输的不记。守住它的：`ResultCountTests`。
- 启动：按 README 的写法 `python main/server.py`，找不到仓库里的模块。修复后：能启动。守住它的：`RunningByPathTests`。
- 验证：L3（`Game.mainloop` 是对局流程的四个实现之一，动了它）。全套 556 个通过，跳过 1 个（`master` 自己 530 个）；语料随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后逐局比对 0 局不同；冒烟 1a、1b、2a、3 通过；变异检查 24 项，每撤掉一处修复都有用例失败。
- 没有验证的：Windows；真的 Redis（用的是替身）；Windows 上的桌面客户端联机。验收时联机的测试服务器有过一次两分钟不接受连接，之后 46 次没有再出现，原因没有查明：待修清单第 96 条。

### #25 — Rebuild the setup dialog after the design, and start a battle only from a team that passed the check

**载入界面按设计稿重做**（新功能加局部重写；设计稿在仓库外的 `~/pkm/ui/battle_setup_design`，"Midnight Arena"；测试在 `tests/test_ui_setup.py`，从 28 个重写成 76 个，新的 `tests/test_ui_setup_parts.py` 25 个，`tests/test_read_team.py` 新增 5 个）

- 用法：开局的设置对话框变成 1080×760 的两栏，最小 900×640，不超过屏幕。左栏是对战规则、分级、AI 对手及其行为说明和四个队伍来源；右栏是当前来源的页面、六张卡片的队伍预览和校验状态；底部是规则摘要和取消、开始。四个来源各一页，切到别的来源时各自的草稿留着：预置队伍（搜索、按标签筛选、按收藏或最近使用排序，收藏点星标）、从文件导入（可以拖放）、粘贴 Showdown 文本、随机队伍（进页面就抽好并显示，"换一套"再抽）。悬停或点击卡片，在旁边展开整套配置。收藏、最近使用和上一次的选择一起存在系统的应用设置里。详见根目录 README 的 "Playing against the computer" 和 [`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md) 的 5.8。
- 校验：四个来源走同一处 `main.team_preview.check_team`：逐只按引擎的方式解析（`lib.read_team.parse_team_sets`，读到坏的那只也不停），再跑引擎自己的数据检查（`legality_problems`，是 `legality_errors` 带位置的写法）。状态行只有未载入、不合法、无法校验、通过四种。不合法时每处问题是一个可以点的标签，写着"第几只 · 哪一项"，点了打开那一只并把问题写在里面。查的是引擎能查的（能不能解析、EV/IV 上限、性格、特性），不是分级禁用表。
- 有意改变的行为，两条：
  - 不合法的队伍不能开局。以前预览里只写一行"合法性警告"，照常开局；现在通过校验之前"开始对战"是灰的。
  - "随机队伍"在对话框里就抽好、显示并校验，同机的对局（人机、同机双人）打的就是预览里的这一套。由 `myPlayer.set_team` 在对局定下分级之后决定：对局的分级是抽到那套队伍的分级时打它，否则照旧从对局的分级里抽（把 `main.player.test_team` 设成别的分级的队伍时才会这样）。随机队伍仍不定对局的分级（`team_tiers()` 没变）。联机没有变：队伍串仍是 `RANDOM|分级`，不带抽到的那套，由服务器抽取，所以联机时不一定是预览里的那套。抽到的那套不能按编号发：按编号的预置会定下对局的分级，两个各在别的分级里抽随机队伍的玩家就会打成 Ubers 对 OU。
- 模块：`main/team_selection.py` 拆出 `main/team_preview.py`（校验、卡片、详情）、`main/team_browser.py`（预置队伍的数据、模型、代理）、`main/setup_theme.py`、`main/setup_widgets.py`、`main/team_art.py`（精灵图和小图标）。`data/teams.py` 多了 `parse_team_sets` 和 `legality_problems`，`parse_team_sheet` 和 `legality_errors` 的行为不变。对话框的构造参数和 `get_setup()` 没变；`main/client.py`、`main/client_ui.py`、服务器和引擎都没有改。
- 顺带改的一处（单独一个提交）：[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 5.7 列的界面测试模块还是 #9 之前的样子，说 `main/login_diag.py` 没有测试，漏了 `tests/test_login_dialog.py` 和 `tests/test_ui_switch_slots.py`。
- 验证：L2。全套 530 个通过（`master` 自己 452 个），跳过 1 个；把配置目录指到别处再跑一遍，测试不写玩家自己的设置。引擎语料：随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后 0 局不同。冒烟 1a、1b、2a、2b 通过。另用脚本走真正的入口 `run_client_1p()` 的七个场景：预置、随机、粘贴、粘贴后被拒再改对、文件、取消、再战。随机队伍那一段做了变异检查。离屏渲染看过 1080×760 和 900×640 两种尺寸。
- 没有验证的：Windows 上的观感、手感和高 DPI；联机没有真的连服务器打，只确认了队伍串和服务器那一侧的代码没有变。

### #24 — Play every game between teams of one tier, with the tier chosen first in the setup dialog

**一局只用一个分级**（新功能；测试在 `tests/test_tiers.py`，新增 28 个，`tests/test_ui_setup.py` 新增 7 个、改写 6 个，`tests/test_ui_client.py` 改了 1 处断言）

- 用法：人机模式的开局设置对话框最上面多一行"分级"（OU、Ubers、UU），先选它。"预置队伍"只列这个分级的队伍，"随机队伍"从这里抽，电脑对手的随机队伍也从这里抽。自定义队伍（文件、粘贴）照给定的打。代码里 `read_team(tid=0, tier='uu')` 只在 UU 里抽。
- 对局怎么定分级：发队伍之前 `Game.give_tier` 先定分级，之后双方的随机队伍都只从这里抽（`Player.team_tier`、`Player.random_preset_team()`）。顺序是：有人按编号指定了预置队伍，就用那套队伍的分级；否则用给随机队伍选的分级（先入座的一方优先）；都没有就随机抽一个。所以 AI 对 AI 的每一局也是同一分级，一方的随机队伍跟着另一方按编号指定的队伍走。两边各按编号指定了不同分级的预置队伍时，两支都照选的打。
- 分级按队伍集划分（`data/teams.py` 的 `PRESET_TIERS`）：001–152 是 OU（001–051 和 152 是项目原有队伍），153–391 是 Ubers，392–501 是 UU。跟的是队伍来自哪个队伍集，不是禁用表：按 Showdown 最终的第七世代分级，OU 的 152 套里有 42 套、UU 的 110 套里有 29 套带着所在分级禁用的宝可梦，记在待修清单第 90 条。自己往 `team/` 里加的文件，编号不在这三段里就不属于任何分级：按编号能加载，但不在对话框任何分级的列表里，工具的随机配对也不用它。
- 同机双人和联机：同机双人（`run_client_2p`）的对局是先选的玩家定的分级，第二个玩家的对话框开在这个分级上、不能改。联机时队伍串带着分级（`RANDOM|分级`、`TEXT|分级|base64`，`PRESET|编号` 的分级按编号算），服务器照旧把队伍串装到座位上，对局按上面同一条规则定分级，`main/server.py` 没有改。服务器的配对本身还是先到先配，记在待修清单第 89 条：两个不同分级的预置队伍会遇上，后入座一方的随机队伍跟的是对局的分级，不一定是他自己选的。
- 工具：随机配的两支队伍是同一分级的（`pool_of_one_tier`）：`ai/arena.py`、`ai/league.py`、`ai/neural/collect.py`、`ai/neural/compare_runs.py`、`ai/neural/selfplay.py`（训练的对局和评估）。队伍池只有一个分级时不为分级多抽随机数，配出来的对局和以前逐局相同；`--teams` 给了队伍照给的打。`usable_team_ids()` 不再返回不属于任何分级的预置。
- 接口：`read_team(tid=0, tier=…)`、`list_preset_team_ids(tier=…)`、`preset_tier`；`Player.team_tiers()`（玩家类说出自己对分级的要求）、`Game.give_tier()` 和 `Game.match_tier`；`TeamChoice.tier`；`TeamChoice.to_wire()` 的三种串（旧串照样能读）；`TeamSelectionDialog(tier=…)`、`Client_UI.ask_battle_setup(tier=…)`；`compare_runs.team_pairs`。按编号加载队伍不变，`read_team(tid=0)` 不给分级时仍在全部预置里抽。
- 有意改变的行为：对局里的随机队伍不再跨分级，工具在默认队伍池上的随机配对也是。队伍给定的对局（录下的每一局、回放、语料）和以前相同：`SyncGame` 只在有玩家自己选队伍时才定分级。根 `README.md`、`CLAUDE.md` 和 `docs/ai/README.md` 相应改了。
- 验证：L3（动了 `Player` 基类、对局流程里发队伍之前的一步和队伍串）。全套 452 个通过（`master` 自己 417 个），冒烟 1a、1b、2a、2b、3 通过。新用例放到 `master` 的代码上跑：`tests/test_tiers.py` 28 个没有一个通过，新版 `tests/test_ui_setup.py` 在那边导入不了。变异检查 24 项，每项撤掉一个决定，都有对应用例失败（其中 4 项失败的用例比我预计的少，核对后是预期写错，不是用例漏）。语料在 `master` 和本次提交上各录一份、逐局比对，全部相同：随机和旧 AI 在原有 49 套上 300 局；策略 AI 对旧 AI 24 局（固定时间预算，含决策和评分）；两个随机 AI 在 110 套 UU 上 2000 局；两个旧 AI 在 238 套 Ubers 上 2000 局；随机对旧 AI 在 152 套 OU 上 1000 局。有意改变的那部分单独看过：默认队伍池（全部 500 套）上随机对旧 AI 300 局，`master` 有 183 局两边不同分级，这里是 0（OU 89、UU 111、Ubers 100）。
- 没有验证的：界面只跑了离屏测试和离屏渲染，Windows 上的观感请过一遍；联机没有实际跑过（这台机器没有 Redis，服务器也没有测试；服务器拿到两个队伍串之后做的事，由 `tests/test_tiers.py` 照 `verify_client` 的调用方式测了）；`compare_runs.py`、`selfplay.py` 没有按命令行跑（配对有单元测试）。

### #23 — Import the UU team collection as presets 392-501

**预置队伍从 390 套变成 500 套**（2026-11-30 收集的 gen7uu 队伍：Smogon 论坛五个 UU 帖子里链接到的 pokepast.es 粘贴 97 套，data.pkmn.cc 的样本队伍列表 13 套；回归测试在 `tests/test_read_team.py`，新增 1 个、改写 1 个）

- 用法：新队伍是 `read_team(392)` 到 `read_team(501)`，没有空缺。`read_team(tid=0)` 现在从 500 套里抽，设置对话框的"预置队伍"标签页同样列到 501。
- 数据：110 套，一个源文件一套，编号 = 来源编号 + 391。源数据里有 12 支队伍出现了两次（两个帖子各贴一次）：9 套只是出场顺序、招式顺序不同，3 套努力值差 4–8 点，照源数据都留着，和 OU、Ubers 一个文件一套的做法一致；以后要去重，删掉那 12 个文件即可，不用重新编号。500 套全部能加载、通过合法性检查。
- 源数据的 5 处笔误导入时改掉了：`Florges-White` 写成 `Florges`（图鉴里外观形态只是本体条目下的一个名单，没有自己的条目），`Fightinium-Z`、`Fightnium Z` 是 Fightinium Z，`Leftover` 是 Leftovers，一行努力值 `4SpD` 补回空格。三个道具名不改的话，宝可梦会带着一个没有效果的道具上场。
- 编码器编号：#22 之后新名字要登记，`python -m ai.neural.ids --write` 追加了 8 个道具（Aloraichium Z、Black Glasses、Bright Powder、Decidium Z、Flame Orb、Metal Coat、Soul Dew、Thick Club），道具表从 169 行到 177 行，其余编号不动。之前训练的检查点照常加载，这 8 个道具对它是"未知"。
- 待修清单：第 82 条扩成八种专属 Z 石，101 套带其中一种，Z 招式点不出来，还会被拍落。新增第 84 条：Thick Club、Soul Dew、Bright Powder、Weakness Policy、Power Herb 五种道具在引擎里没有任何效果，43 套带；第 85 条：Heal Block 不拦回血；第 86 条：Magnet Rise 用过之后不换下场就永不失效；第 87 条：外观形态的名字读不进来；第 88 条：非幽灵系的 Curse 用完，对方身上一直带着"被诅咒"的标记，策略 AI 的估值会读到它。第 76、83 条补了在 500 套上的实测：beta 旧 AI 对上其中 363 套连首发都选不出来；第 83 条在 UU 队伍上又见到两局。
- 有意改变的行为：随机预置队伍里会出现 UU 队伍。有 UU 队伍的对局约 11% 打到回合上限算平局，其他预置是 0.5–1%，这一批里受队伍多。`training_state.identity` 随 `team/` 变化，之前的训练不能接着续跑。
- 验证：全套 417 个通过（`master` 自己 416 个），冒烟 1a、1b、2a、2b 通过。`master` 的 390 套逐套比对加载结果，和 `master` 相同。原有 49 套上，随机对旧 AI 的 300 局、策略 AI 的 24 局语料，改动前后逐局相同。500 套每套 12 局、两种座位共 12000 局：引擎里没有一局崩溃，357 局打到回合上限，12 局被中止，都是第 83 条。500 套里的 137 种道具、131 种特性名都对照过 Showdown 的数据，没有写错的；Mega 石、通用 Z 晶体、石板、树果都在引擎的表里。
- 没有验证的：UU 分级禁用表没有离线核对；攻击招式的伤害公式没有逐个审计（UU 用到的 54 个变化招式逐个用过了：完全没有效果的，除了已经记在第 42、43 条里的 Perish Song、Recycle、Refresh、Spite，只有第 85 条的 Heal Block）；界面只跑了离屏测试；beta 旧 AI 没进扫描。

### #22 — Keep the numbers of species, moves, items and abilities written down, and only append to them

**神经网络查嵌入表用的编号改成写在文件里、只往后追加**（此前不在待修清单上；回归测试在 `tests/test_neural_ids.py`，新增 15 个用例）

- 症状：网络靠编号查四张嵌入表（宝可梦、招式、道具、特性）。编号原先每次导入编码器时按名字排序现算，道具和特性还要看 `team/` 下的预置队伍，所以数据或预置队伍里一有新增，排在后面的名字编号全部移位。存下来的网络多半不报错，而是查到别的名字的向量，编号超出表的才崩。#18 和 #20 相隔不到一小时，各移动了一次：修改前的 `master` 上有 852 个种类、143 个道具、22 个特性的编号和归档检查点训练时不同。数据以后还会增加，不能每次都重训。
- 后果（以归档的 10000 局模型的种子 0 为例，#18 之后的代码，归档的前 150 局教师数据，16332 个决策）：388 个出不了招，其余 14.6% 出的招变了，和教师出招的一致率从 89.7% 掉到 78.1%。
- 修复后：编号写在 `ai/neural/ids.py` 的四张表里，第几行就是几号，0 是"未知"，只往后追加，删掉的名字编号保留。开头是 #18 之前的顺序，在那之前训练的检查点原样可用；#18、#20 新增的接在后面，其中 #20 的 14 个道具就是用新命令在 #20 之上追加的。编码器按表查，没有编号的名字是"未知"，照常出招。`Net.load` 按当前的表建网络，旧检查点的行按编号原样放回，多出来的行是零，等于未知，下一次训练时才开始学。
- 用法：数据、图鉴或预置队伍里来了新名字，`python -m ai.neural.ids` 列出还没有编号的，加 `--write` 接到各自的表末尾；有名字没编号时 `tests/test_neural_ids.py` 会失败。
- 验证：新用例按摘要固定了各表开头的那批编号；旧的 1239 / 860 / 149 / 271 个名字逐个核对过，编号与 #18 之前相同，按编号查到的基础值和招式数据也相同。归档的 10000 局模型（种子 0）在修复前后看同样 16332 个决策：普通特征完全相同；16075 个编号未变的决策出招全部一致；其余 257 个都在同一局，那里有一只百变怪的特性被 #18 从 Transposer 改成了 Imposter，其中 8 个决策换了招。把 `ai/neural/model.py` 换回原来的，5 个加载用例失败；把 `ai/neural/encode.py` 换回原来的，3 个编号用例失败。全套测试 416 个通过。
- 连带：[`ai/DNN_AI.md`](ai/DNN_AI.md) 的部件表加了 `ai/neural/ids.py`，第 2 节加了这两条命令和一段说明。

### #21 — Fix the crashes of Skill Swap and Gastro Acid, and keep a league test to its own marker file

三件互不相干的小事，合成一个 PR。前两件是引擎崩溃，都是打预置队伍以外的队伍时碰到的，预置队伍里没有这两招；回归测试在 `tests/test_engine_skill_swap.py` 和 `tests/test_engine_gastro_acid.py`，各 4 个用例。

- **Skill Swap 遇到不能交换的特性就崩**
  - 症状：两边的特性有一个不能交换时（Stance Change、Battle Bond 等），对局以 `TypeError: can only concatenate str (not "bool") to str` 结束。队伍多样性试点（#19）的评估里有 5 局这样中止。
  - 原因：`main/utils.py` 里这一招的代码先把对方的特性写给使用者，`Pokemon.set_ability` 拒绝时返回 `False`，代码随后把这个返回值当成使用者原来的特性，写给了对方。
  - 修复后：被拒绝时谁也不换，和游戏里这一招失败一样。其余不变。
- **Gastro Acid 一用就崩**
  - 症状：抑制成功就以 `TypeError: can only concatenate str (not "NoneType") to str` 结束。是修 Skill Swap 时在它下面几行发现的。
  - 原因：特性变更的日志（`main/log.py`）要一个名字，被抑制的特性没有。Trace 到被抑制的特性时也一样，原先同样会崩。
  - 修复后：日志写明特性被抑制。处理这一招的那一行还把 `==` 写成了 `in`，行为上没有差别。
- **联赛工具的一个测试和别的测试进程共用一个标记文件**（`tests/test_genius_styles.py`，新增 1 个用例；只改测试）
  - 症状：`test_a_game_whose_worker_died_is_played_again` 让一个工人进程"死一次"，靠系统临时目录里一个固定名字的文件。两个测试进程同时跑时（两个 worktree、两个会话），后来者读到对方的标记，工人不死，用例以 `0 != 1` 失败；三个同时跑，12 次里 12 次失败。
  - 修复后：标记文件按测试进程的编号命名；新用例同时起两个测试进程，两个都要通过。
- 顺带：`tests/test_smart_ai.py` 里一句注释把"比估计的更耐打"写成了"更脆"，只改注释。
- 验证：两个崩溃的新用例在 `master` 上分别以这两个 `TypeError` 结束（7 个和 3 个错误），修复后通过。两个崩溃修复各自改动前后录 2000 局随机队伍、2000 局 AlphaPlayer 对 AlphaPlayer 的语料，逐局相同。真实 OU 队伍上各 2180 局：Gastro Acid 逐局相同，Skill Swap 只有原先崩掉的 8 局不同，现在打到最后。全套测试 401 个通过。
- 没有对照游戏核对的：被抑制的特性再遇到 Skill Swap、Simple Beam、Worry Seed 和 Trace 时的行为。引擎只是把特性置空，这样的招式照样生效，Trace 的使用者会得到一个空特性。

## 2026-11-30

### #20 — Import the Ubers team collection as presets 153-391

**预置队伍从 152 套变成 390 套**（2026-11-30 抓的 pokepast.es gen7ubers 队伍；回归测试在 `tests/test_read_team.py`，新增 3 个、改写 1 个）

- 用法：新队伍是 `read_team(153)` 到 `read_team(391)`，180 号空着。`read_team(tid=0)` 现在从 390 套里抽，设置对话框的"预置队伍"标签页同样列到 391。
- 数据：238 套，编号 = 来源编号 + 152。来源 028 号（即 180 号）没有导入，那份粘贴里一只宝可梦给了两套努力值。26 套里的 Ditto 只会 Transform 一招，照 049 号的写法写满四行。390 套全部能加载、通过合法性检查。
- 解析（`data/teams.py`）：性格行写在 IVs 之后也认，data.pkmn.cc 就这样导出，这一批里只有 370 号的一只。原来这种写法整只解析不了（报"无法解析队伍片段"），现在正常加载。
- 合法性检查：没写性格和中性性格（Hardy 等五种）不再算问题，这一批里有 6 只是这样。`gen_stats` 对它们不加不减（同一只宝可梦，Jolly 的速度是 105，不带性格是 96），AlphaPlayer 带这样的首发各打 50 局没有出错。别的未知性格仍然报出来，改成"不是真实性格"。特性池从这只宝可梦的基础物种、各形态和变化前的形态一路收集：Groudon-Primal 导出时带的是 Drought，原初回归之前的特性。
- 连带：待修清单第 82 条扩成六种专属 Z 石，98 套预置队伍带其中一种，Z 招式点不出来；条目里原来只写了 Mewnium Z，把 Marshadium Z 记成格斗属性也不对（它升级的 Spectral Thief 是幽灵属性），已改正。新增第 83 条：AlphaPlayer 被迫换人时找不到候选就换到 0 号位，那一格倒下了对局就中止。
- 有意改变的行为：随机预置队伍里会出现 ubers 队伍。Groudon、Kyogre 的 Primal 形态和 Necrozma 的各个形态按形态条目直接打；原初回归和 Ultra Burst 没有机制，宝珠和 Ultranecrozium Z 是死道具。粘贴的队伍文本里性格行在 IVs 之后的，原来加载不了，现在能加载；没写性格或中性性格的，原来在预览里有一条警告，现在没有。编码器的道具表按队伍文件里出现的名字建，从 155 行长到 169 行，特性表还是 270 行，之前训练的检查点不能直接加载；`training_state.identity` 随 `team/` 变化。
- 验证：全套 392 个通过（`master` 自己 390 个），冒烟 1a、1b、2a、2b 通过。#18 之前就有的 52 套（001–051 和原来的 `team/ex`）逐套比对加载结果，和 `master` 相同。能用的 49 套上，随机对旧 AI 的 300 局、策略 AI 的 24 局语料，改动前后逐局相同。390 套每套 12 局、两种座位共 9360 局：引擎里没有一局崩溃，55 局打到回合上限算平局，12 局被中止，都是第 83 条。
- 没有验证的：界面只跑了离屏测试。

### #19 — Record the team-diversity pilot on random teams

只改文档。第 17 节的留出验证之后做的试点，记在 [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 18 节；执行情况在[审计方案](plans/AI_EXPERIMENT_AUDIT_20261130.md)第 8 节。

- 做了什么：教师（`SmartPlayer`）在 600 支随机组成的队伍上自对弈 12000 局。在这份数据上训出的模型和预置队伍数据训出的归档模型放进同一赛程，对 Smart 比较，共 25500 局。判定规则在开跑前落盘，门槛只看归到网络的异常。
- 结果：按预先规则确认。没见过的随机队伍上，随机队伍数据训出的 `r120` 对 Smart 是 12.33%，预置队伍数据训出的 `u10` 是 7.33%，差 **+5.00 [+2.10,+7.87]**；严格等预算的对照（`r36` 减 `p`）是 **+3.57 [+0.80,+6.50]**。
- 收益只落在随机队伍上：91 套真实 OU 队伍上五个模型都在 7.6%～10.2%，这一列各差值的区间都含零。只在随机队伍上训练的模型，在预置队伍上比 `u10` 低 20.60 个点：每个模型都只在它的训练队伍池里打得好。
- 队伍多了以后再加数据，在没见过的随机队伍上开始有帮助（+3.00 [+0.10,+5.80]）；见过一支队伍仍然值 4～6.5 个点。
- 含义：队伍池有用，但只到和训练数据同一种类的队伍。不在随机队伍上做 100000 局采集；下一步用真实 OU 队伍当队伍池，再做一次留出。
- 顺带：25500 局评估里 24 局引擎崩溃，没有一局归到网络。其中 Baneful Bunker（原待修清单第 25 条）和混乱自击（原第 2 条）的崩溃已由 #17 修复，Skill Swap 的崩溃另行修复。
- 日志：这一天早先的条目原先各自插在不同的空档里，为了让同时开着的 PR 互不冲突。这里按编号重新排了序，条目的文字没有变。
- 验证：第 18 节的 73 个数字逐个对照实验目录的汇总文件、逐局记录和九个训练日志。没有运行测试，只动了文档。

### #18 — Import the OU team collection and unify preset naming to NNN_slug.txt

**预置队伍从 51 套变成 152 套，文件统一叫 `team/NNN_说明.txt`**（2026-11-30；叠在 #17 上，合之前先合 #13 和 #17。数据是从 pokepast.es 抓的 100 套 gen7ou 队伍。回归测试在 `tests/test_read_team.py`，新增 23 个用例；`tests/test_ui_setup.py` 新增 2 个，`tests/test_engine_abilities.py` 新增 1 个）

- 用法：`read_team(1)` 到 `read_team(152)`，编号就是文件名开头的三位数。`read_team(tid=0)` 还是在全部预置队伍里随机抽，现在是从 152 套里抽；设置对话框的"预置队伍"标签页也按编号列。
- 命名：原来的 51 套编号不变，文件名后面加上队伍的说明（`team/17` 变成 `team/017_zard_x_gastrodon_balance.txt`）；原来的 `team/ex` 是 152 号；新导入的是 052–151 号，等于来源编号加 51。`team_info.txt` 删掉了，它写的两句（49、50 号是测试用的）进了文件名。只写数字的旧文件名（`team/17`）仍然认，同一编号两种写法并存时取 `NNN_说明.txt`。
- 解析（`data/teams.py`）：pokepast.es 的导出每行行尾带空格，带昵称和 `Happiness:` 这类引擎用不上的行。在 #12 理整齐文本的那一步之后，再去掉这些元数据行、把昵称去掉（`normalize_team_text`）。两个招式挤在一行的（`Toxic/Haze`），或者读完不到 4 个招式的，直接报错并说明原因：正则式遇到斜杠就停，后面的招式行会悄悄丢掉。Ditto 只有一招，照 49 号原来的写法把 Transform 写满四行。
- 合法性检查（`legality_errors`）：努力值和个体值的上限、性格、特性是不是这只宝可梦（或它的形态）能有的。它单独一层，只提醒不拦截：设置对话框把查出来的问题列在预览里，查不出问题才写"已通过合法性检查"。不查重复的宝可梦，引擎接受，测试套件也故意这么组队。152 套全部能加载、全部通过检查。
- 数据：图鉴补上 Gastrodon-East（原 `PENDING_ISSUES.md` 第 4 条；041 号和 093 号需要它），49 号的 Ditto 特性从编造的 `Transposer` 改成图鉴里的 `Imposter`。来源里 044、046 两套（即 095、097 号）的粘贴里留着两个选项（`Jolly / Timid Nature`、`Diamond Storm / Moonblast`、`Thunder Wave / Flash Cannon`），各按第一个导入。带 Mewnium Z 的 Mew 点不出 Z 招式，记成清单第 82 条。
- Imposter（原第 53 条，已删）：引擎的入场变身只认 `'Transposer'` 这个图鉴里没有的名字，所以只改 49 号的数据会让它的百变怪反而不变身。这个 PR 的第一个提交让引擎认 `Imposter`，49 号的百变怪和改动前一样一上场就变身。
- 有意改变的行为：49 号的 Ditto 特性名变了，对局行为不变；别处来的带 Imposter 的百变怪（比如粘贴的队伍）现在入场会变身，原来不会。以前能加载但少了招式的队伍文本，现在报错并说明原因。编码器的表按队伍文件里出现的名字建，道具从 149 行长到 155 行，特性从 271 行变成 270 行（`Transposer` 没有了），原来训练的检查点不能直接加载；`training_state.identity` 把 `team/` 下的文件也算进去，随之变化。
- 验证：全套 386 个通过（叠在 #17 的 360 个上，加本次 26 个）。冒烟 1b、2a、2b 通过。冒烟 1a 在本分支单独跑时 500 局里有 7 局崩，都是 138 号那只带 Salac Berry 的 Kommo-o，正是 #13 修的崩溃；把 #13 的修复叠上来之后 0 局崩。49 号对局行为不变：它自己的 100 局随机对旧 AI、100 局旧 AI 对旧 AI 的语料，改动前后逐局相同。原来能加载的另外 49 套上，随机对旧 AI 的 300 局、策略 AI 的 24 局语料，改动前后逐局相同。原来能加载的 50 套逐套比对加载结果（种类、道具、特性、性格、努力值、个体值、招式、能力值、属性、体重），和 `master` 相同，只有 41、49 号如上所述不同。152 套每套 12 局、两种座位共 3648 局（叠在 #17 和 #13 上）没有一局崩，13 局打到回合上限算平局。
- 没有验证的：界面只跑了离屏测试，没有看真实窗口；带 Ubers 队伍的那一批还没有进仓库。

### #17 — Fix six engine crashes met when other teams are played

**六个一用就崩的地方**（2026-11-30 给导入的队伍做对局扫描时发现；回归测试在 `tests/test_engine_moves.py` 和 `tests/test_engine_abilities.py`，新增 9 个用例。原来的 51 套预置队伍里只有第一条碰得到，所以之前的整体验证没有遇到别的；#8 之后设置对话框可以粘贴任意 Showdown 文本，玩家现在就会碰到。同一个扫描里的第七个，能力树果，记在 #13。）

- **混乱自击（原 `PENDING_ISSUES.md` 第 2 条，已删）**
  - 症状：带 Tough Claws 的宝可梦混乱时打到自己，对局就崩，抛 `TypeError: argument of type 'NoneType' is not iterable`。
  - 原因：自击按 `ConfusionHit` 这个招式结算，它没有 `flags`，`Utils.calc_dmg` 里对它做 `'contact' in flag`。
  - 修复后：没有 `flags` 就当空的。原条目说 Strong Jaw、Reckless、Mega Launcher 读 `flag` 的写法相同、按代码看也会崩，这次验证了，四者都崩，现在都不崩。自击不是接触招式，Tough Claws 不给它加成。
- **Future Sight（原第 24 条的崩溃部分）**
  - 症状：首发还没有换过时，第一次对它用 Future Sight 就崩，抛 `AttributeError: 'Pokemon' object has no attribute 'future'`。
  - 原因：`Pokemon.future` 只在换下时的 `reset()` 里初始化，`__init__` 里没有。
  - 修复后：在 `__init__` 里初始化。这一条剩下的规则错误（当回合就打中对方，两回合后不再结算）还留在清单里，条目按复核的结果重写了。
- **Baneful Bunker（原第 25 条，已删）**
  - 症状：用 Baneful Bunker 的当回合，对方用接触招式来打就崩，抛 `TypeError: Pokemon.add_status() missing 1 required positional argument: 'env'`。
  - 原因：给攻击方下毒时少传了 `env`。
  - 修复后：用接触类特性下毒时的同一个调用，攻击方中毒，对局继续；不接触的招式照旧被守住，谁也不中毒。
- **阿尔宙斯带 Z 纯晶**
  - 症状：带 Z 纯晶的阿尔宙斯构造不出来，抛 `KeyError: 'Normalium Z'`。
  - 原因：多属性（Multitype）只跟石板走，代码却把 Z 纯晶也拿去查石板的表。
  - 修复后：只查石板，带 Z 纯晶的阿尔宙斯保持普通系。
- **Z-Memento、Z-Parting Shot（原第 27 条，已删）**
  - 症状：一用就崩，抛 `AttributeError: 'Pokemon' object has no attribute 'slotCondition'`。
  - 原因：Z 效果记在了宝可梦身上一个不存在的属性里。
  - 修复后：记在这一方的场地状态里，之后换上来的宝可梦回满 HP 并解除异常。Parting Shot 自己的效果（降能力和换人）仍然没有实现，见清单第 41 条。
- **Mega 进化**
  - 症状：魔法空间、笨拙或查封生效的回合里下 Mega 进化的指令，或者石头已经被拍落之后，抛 `TypeError: 'NoneType' object is not subscriptable`。
  - 原因：`mega_evolve()` 从 `item` 里读石头名字末尾的 X 或 Y，这三者会让它当回合为空，拍落之后也没有了。
  - 修复后：从 `base_item` 读，Mega 石不受这三者影响；手里没有石头时，这个指令按普通招式打出去。
- 验证：全套 360 个通过（原来 351 个，加上本次 9 个），冒烟 1a、1b、2a、2b 通过。原来的预置队伍行为不变：能用的 49 套上，随机对旧 AI 的 300 局、策略 AI 的 24 局语料，改动前后逐局相同。把导入的 152 套 OU 队伍（另一个 PR）叠在本分支和 #13 上，每套 12 局、两种座位共 3648 局：改动之前那一遍扫描记录到的 759 局里崩了 31 局（Future Sight 25、Baneful Bunker 3、能力树果 3）；只有前三个修复时 3648 局里崩了 1 局，是混乱自击；现在没有一局崩，其余 13 局打到回合上限算平局。
- 没有验证的：阿尔宙斯、Z-Parting Shot、Mega 进化三个是在 Ubers 队伍的对局里遇到的，那一批队伍还没有进仓库；它们在修复之后的对局扫描，留到那批队伍的 PR 里记。

### #16 — Record the team-holdout validation

只改文档，没有改引擎、训练和采集代码。审计方案（[`plans/AI_EXPERIMENT_AUDIT_20261130.md`](plans/AI_EXPERIMENT_AUDIT_20261130.md)）的 P2：第 16 节确认的扩容收益，能不能到达网络没见过的队伍。

- [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 17 节记录队伍留出验证：50 支预置队伍固定留出 10 支作测试队伍，训练和验证都排除它们；对照数据不排除，但与留出数据逐位置决策数相同。留出模型、对照模型各两个数据规模，三个种子，和归档模型一起打同一赛程，共 162000 局。判定规则在训练开始前落盘。
- 结果：按预先规则不判定，4 个格子的异常率达到 1%，全是 AlphaPlayer 自己的非法动作；主要指标 −0.20 [−3.57,+3.38]。描述性的结论三个种子、三个对手方向一致：没见过某支队伍的模型执掌它，对 Smart 只有 7%～12%，见过它的对照模型有 33%～42%；留出模型之间的扩容在见过的队伍上 +6.87，在没见过的队伍上没有可测的提升；见过的队伍上留出模型与归档模型相当。事后补的探索性评估（54000 局，不属于预注册）表明问题主要在执掌陌生的队伍，不在对手陌生。
- 含义：在同样这 50 支队伍上继续加数据，收益落在见过的队伍上，对队伍之外没有帮助；扩大采集之前先验证队伍的多样性。
- 审计方案加第 7 节，记 P2 的执行情况和它与原文的出入；文件顶部的状态行原先还写着 30000 局重训在等结果，改成现在的状态。
- 顺带核实的两件事在别处修了：待修清单原第 14 条（旧 AI 被锁招时交出非法动作）在这里复现并量出了比例，由 #10 修复；策略 AI 记账步骤的 `KeyError: 'roost'`（216000 局里 37 次）由 #15 修复。
- 验证：第 17 节的 72 个数字用脚本逐个对照实验目录的 `summary.json`、训练日志和数据清单，都一致；新加的链接能打开。权重、数据和记录在仓库外，不加入 Git。

### #15 — Fix the strategy AI's stand-in lacking the roost volatile status

**策略 AI 的替身对象缺 `roost` 键**（此前不在待修清单上；回归测试在 `tests/test_smart_ai.py`，新增 1 个用例）

- 症状：我方上一回合的攻击打中的是对方刚换上的宝可梦，它是飞行系，它那一边的场上有撒菱。这时策略 AI（`SmartPlayer`）的日志里出现 `KeyError: 'roost'`。一次 216000 局的评估里出现了 37 次。
- 原因：`ai/smart_ai/brain.py` 的 `_seen()` 给"只凭观测知道"的对方宝可梦造一个替身对象。`_learn_bulk_on_entry()` 用这一击造成的伤害估计换上来那只的耐久，要先扣掉它踩入场钉子付出的血（`hazard_hp()`）；场上有撒菱时 `imm_ground()` 去读它的 `roost` 状态，决定飞行系踩不踩，而替身的临时状态只有 smackdown、magnetrise、telekinesis 三个键。
- 影响：这一步在 `_choose()` 里包在 `_guard` 中，异常被接住，当次的决策照常做出，对局不崩。丢掉的是那一次对换上来那只耐久的估计；这对之后的决策有多大影响没有量化。
- 修复后：替身带上 `imm_ground()` 读的每一个临时状态。决策逻辑没有别的改动。
- 验证：新用例 `CalibrationTests.test_a_flying_replacement_over_my_spikes_is_measured` 让盔甲鸟（Skarmory）踩着我方的撒菱换上场、挨我方一击，断言它的耐久系数记成 0.75（这一击实际造成的伤害是预测的 75%；要是把撒菱的账算在它头上，会记成 0.44 左右）。只撤掉这一处修复重跑，它是 `tests.test_smart_ai` 38 个用例里唯一失败的，报的就是这个 `KeyError`。在 `master` `f7335be` 上全部测试 337 个通过（原有的 336 个加新用例），冒烟 1a、2a 通过。

### #14 — Let a game that is ended before it has started wind down

**开局阶段被结束的对局收不了场，进程退不出**（做 PR #8 时发现；回归测试在 `tests/test_game_shutdown.py`，新增 8 个用例，用真实的线程）

- 症状：窗口在设置对话框之后马上关掉时，对局还在等玩家选队伍，或者正在加载队伍。`shutdown_and_join()` 抛 `IndexError`（它要给还没有队伍的一席生成界面状态），窗口把这个异常吞掉了，但等着的那几个线程永远不停，进程没有窗口却一直活着。队伍已经加载完、正在写开局日志时被结束，则会有一个已经在路上的信号盖过 `End`，玩家线程被要求选首发，然后一直等下去。
- 原因：`Game.update` 不看这一席有没有队伍就生成状态；`force_end` 之后到达的信号照常送给玩家，把 `End` 覆盖掉；玩家线程只看自己的状态，不看对局是否已经结束；`wait_team_config_if_needed` 的循环不看结束信号。
- 修复后：某一席还没有队伍时 `Game.update` 什么都不发。对局结束之后，`End` 以外的信号不再送达玩家（`Player.signal`、`UI_Player.signal`）。玩家线程的几个循环每轮都看对局是否结束（`Player.game_ended`），自己的状态说什么都不算数。等队伍配置的循环随对局结束而返回，对局线程在那两处直接退出，不再去发队伍、写开局日志。对局正常打完和认输这些路径的行为没有变。
- 验证：三种时机（等队伍配置、加载队伍中、写开局日志）各用脚本在改动前后复现。改动前前两种 `shutdown_and_join()` 抛异常，进程到超时被杀时还没退出；改动后三种都不抛异常，对局线程和两个玩家线程全部结束，进程正常退出。另在分支上用真实线程完整打了两局（Alpha 20 回合、Random 82 回合），结束后只剩主线程。全套 332 个通过。
- 没有改、没有验证的：待修清单第 73 条里对局线程会一直等着的另外两种情形（线程因引擎异常死掉时不调 `force_end()`，`Game.call_switch` 等的时候不看 `end`）没有动。等第二个玩家的那段循环也加了同样的出口，但联机这一侧没有测试：某一席在拿到队伍之前掉线时，服务器上的对局现在是收场而不是抛异常，这一点没有实际跑过。

### #13 — Fix the crash when a stat berry is eaten

**能力树果一吃就崩**（此前不在待修清单上；回归测试在 `tests/test_engine_items.py`，新增 3 个用例）

- 症状：宝可梦带着 Liechi、Ganlon、Salac、Petaya、Apicot 树果，血量降到四分之一以下、吃到树果的时候，引擎抛 `KeyError: None`，对局中止。预置队伍里没有这些树果，所以基准和测试都没碰到过；别的第七世代 OU 队伍的对局里出现了。
- 原因：`main/pokemon.py` 的 `damage` 先用 `use_item()` 把树果消耗掉，再拿 `self.item` 去查它加哪一项能力，这时道具已经空了。
- 修复后：先记下是哪一颗树果再吃。其余不变。
- 验证：新用例让血量在四分之一多一点、带着树果的 Starmie 挨一下 Tackle，对应的能力升一级，对局接着打；旧代码上两个树果用例都以这个 `KeyError` 结束。改动前后各录 2000 局随机对局和 2000 局 AlphaPlayer 对 AlphaPlayer 的语料，逐局相同。全套测试在开 PR 时的 `master` 上 327 个通过，在合入 #12 之后的 `master` 上 346 个通过；冒烟 1a、1b、2a 通过。

### #12 — Parse team text with extra blank lines, trailing blanks or Windows line endings

**队伍文本抄得随意一点就加载不了，报错也看不懂**（做 PR #8 的设置对话框时发现；回归测试在 `tests/test_team_text.py`，新增 7 个用例）

- 症状：两只之间多一个空行、或第一只前面多一个空行，报 `构建宝可梦失败: '\nserperior'`；行尾多几个空格，报 `无法解析队伍片段`；Windows 换行（`\r\n`）时每一只都是 `无法解析队伍片段`。
- 原因：`data/teams.py` 的 `parse_team_sheet` 只按恰好两个换行切开，名字的正则式里 `\s` 能吃掉换行，多出来的空行就粘在下一只的名字前面；行尾的空格和 `\r` 则让后面的行对不上。
- 修复后：解析前先把文本理整齐（`_tidy_team_text`）：统一换行，去掉行尾的空格和队伍前后的空行，再按一个或多个空行切开。正则式本身没有动。本来就解析不了的内容照旧报错，文字没变。
- 连带：能加载的 50 套预置队伍逐套比对，改动前后只有一处不同，它本身就是个缺陷：`team/36` 最后一行带两个空格，暴鲤龙的第四招原先加载成 `'Substitute  '`（名字里带着空格），现在是 `Substitute`。预置文件没有改，有一个用例守住这种情况。
- 验证：引擎语料随机对随机 2000 局里 1 局不同（第 587 局，49 号对 36 号队伍，就是上面那一处造成的），旧 AI 对旧 AI 2000 局 0 局不同。全套 331 个通过。
- 没有验证的：带 BOM 或制表符的文本，以及 Showdown 导出里可能有的其他行（标题行、`Level:`）。它们照旧解析不了，报错文字不变。

### #10 — Keep the old AIs to the moves the engine still allows

**旧 AI 被锁招时交出非法动作**（原 `PENDING_ISSUES.md` 第 14 条；回归测试在 `tests/test_old_ai.py`，新增 5 个用例）

- 症状：`AlphaPlayer`（`ai/legacy/tool.py`）和 `BetaPlayer`（`ai/legacy/tool2.py`）的宝可梦被锁招时会选一个被屏蔽的招式，引擎报 `Garchomp cannot use Stealth Rock now!`，对局中止。典型的一幕是预置队伍 40 的烈咬陆鲨（隐形岩、地震、逆鳞、剑舞）：出过逆鳞被锁住之后，对方换上妖精系。AlphaPlayer 对 AlphaPlayer 的 4000 局里（预置队伍 40、26、35 交换座位），执掌 40 号队的一方对 35 号队有 20% 的对局、对 26 号队有 7% 因此中止，共 244 局。
- 原因：两个 AI 给候选打分时只看掩码允许的招式，但所有候选的权重都是零时（比如唯一能用的招式对场上目标无效，锁招期间又不能换人），不看掩码直接出第 0 招。原条目说的"没有引用 `move_mask`"不对。挑衅之后、别的招式没有 PP、讲究类道具锁招之后也会走到这个出口：随机队伍的 2000 局里有 9 局。
- 修复后：这时出掩码仍然允许的第一招；一招都不允许时照旧出第 0 招，由引擎换成挣扎。其余局面不变。
- 验证：AlphaPlayer 对 AlphaPlayer 改动前后各录一遍（`ai/neural/collect.py`），随机队伍 2000 局、上面的预置队伍 4000 局。不同的只有原先被中止的 253 局，它们都从那一步接着打完，出的正是引擎在那一步唯一允许的招式；其余 5747 局逐局相同。全部测试由 293 个增加到 298 个，都通过。冒烟 1a、1b、2a 通过。AlphaPlayer 对 RandomPlayer 100 组对的胜率 73.6% → 73.4%，中止 2 局 → 0 局。
- 连带：待修清单第 80 条的现象不能再用它原来的命令复现，已在条目里注明；[`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 5.3 节和 [`SMART_AI.md`](ai/SMART_AI.md) 里对这一条的引用一并更新。

### #9 — Open the battle window centred, elide long names in the switch slots, check the login form first, and add a .gitignore

四件互不相干的小事，合成一个 PR：界面审查（[`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md)）的第 13 条后半、第 14、15 条，和原 `PENDING_ISSUES.md` 第 17 条。

- **窗口居中（第 15 条）**：战斗窗口固定 1130×720，原先把左上角放在 (300, 300)，768 像素高的屏幕上底部会出屏。现在开在鼠标所在屏幕的正中，避开任务栏占用的区域。没有做的：允许窗口缩放，那要把按坐标摆放的控件改成布局。
- **换人槽的名字（第 13 条后半）**：战斗界面下方的六个换人槽原来 `name[:10]` 硬切，`Landorus-Therian` 显示成 `Landorus-T`。现在放不下就按槽位在图标旁边剩下的宽度省略（`Landorus-…`），放得下就完整显示（`Fletchinder`）；悬停里仍是完整名字。宽度用槽位自己的字体实测，换字体不用改数字。
- **登录对话框（第 14 条）**：用户名为空、端口不是 1～65535 的整数时，原来是对话框先关掉、主窗口再弹警告，整个表单要重填。现在对话框自己先校验：不过就在字段下面写明原因，对话框保持打开，保留已填的内容并选中要改的那一栏。端口留空仍按 12345。主窗口 `toggle_connection` 里接着做的三段检查随之删掉。
- **`.gitignore`（原 `PENDING_ISSUES.md` 第 17 条）**：仓库原先没有忽略规则，`build/`、`dist/`、`log.txt`、`replays/`、各级的 `__pycache__/` 和第一次启动时解压出来的 `resource/icon/` 都是未跟踪文件，一次 `git add -A` 就会全部进仓库。现在这些，连同 `temp/` 下新出现的文件，都不再出现在 `git status` 里；`temp/` 里已有的两个脚本照旧跟踪。只加具体路径的规矩不变，见 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 第 3 节。
- 测试：`tests/test_ui_client.py` 的 `WindowPlacementTests` 1 个，改动前窗口在 (300, 300)，用例失败。新增 `tests/test_ui_switch_slots.py` 5 个、`tests/test_login_dialog.py` 6 个；在改动前的代码上前者导入失败（没有这个函数），后者 6 个里 5 个失败。全套 336 个通过。
- 离屏渲染看过换人槽那一行和带错误提示的登录对话框。
- 没有验证的：Windows 真实显示环境下的观感。

### #8 — Let the player set up a battle: paste a team, read the full preview, pick the opponent

界面审查（[`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md)）的第 11、12 条。两处都在开局的设置对话框里，所以放进同一个 PR。

- **队伍的来源**：对话框改成四个标签页，从文件导入、粘贴 Showdown 文本、预置队伍、随机队伍，原先不能粘贴。预览原先只列六个名字，现在显示引擎实际加载到的内容：每只的道具、特性、性格、努力值（个体值不是默认值时才列）和招式。
- **记住上次的选择**：来源、预置编号、上次的文件、粘贴的文本和对手强度存进系统的应用设置（Windows 的注册表），不落在仓库里。下一次开局和 Rematch 都从这里开始。
- **对手强度**：离线对电脑时对话框最上面多一行，在 genius、smart、alpha、random 里选，对这一局生效。beta 不给选，它一成的对局会崩在自己的代码里（待修清单第 76 条）。
- **开局顺序**：为了让第一局的对手也能选，从"先建对局再问"改成"先问、再按答案建对局"。`Game(mode=…, ai_level=None)` 和 `build_ai(level=None)` 多一个可选参数，不给就是原来的 `AI_LEVEL`，所以命令行、无界面的工具和已有的测试都不受影响。第一局和 Rematch 走同一个入口 `Client.start_local_battle`。
- **有意改变的行为**：开局时在对话框里点取消直接退出程序。原先会弹一句提示再打开对话框，而对话框是模态的，用户没有办法退出。Rematch 时取消照旧只是关掉对话框。双人模式（`run_client_2p`）的两个窗口也改用这个对话框选队伍。
- 用法：`python run.py`，选 `1`。
- 测试：新增 `tests/test_ui_setup.py` 19 个，`tests/test_ui_client.py` 新增 7 个，其中一个用真实的对局线程走完"窗口 → 设置 → 开局 → 收到选首发的提示 → 关窗口"。全套 324 个通过（原有 298 个，加上本次新增的 26 个），是在合入 #10 之后的 `master` 上重放的分支上跑的。
- 等价证据：一局真实对局的 414 条界面消息分别喂给改动前后的战斗界面，415 条快照、11 组控件 0 差异；引擎语料随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后 0 局不同；冒烟 1a、1b、2a、2b 通过。
- 没有验证的：Windows 上的观感，以及记住的选择在注册表里的读写。

### #7 — Fix the client UI state machine and show the battle's status on screen

**界面状态机**（回归测试在 `tests/test_ui_client.py`，离屏运行）

- 联机 Rematch 原先不清场：旧战斗日志残留，回放快照跨两局累积，第二局结束时不再自动存回放，Replay 会把两局连着播。在线分支现在和离线分支一样先清场。
- Connect 按钮在异步连接刚发起时就显示 Disconnect，连接失败只往日志写一行，按钮不复位。现在发起后显示 `Connecting...` 并禁用，连上才变 Disconnect，失败或断开回到 Connect。
- 对局进行中也能点 Load 去加载回放，之后实时的日志会混进加载的回放里。现在对局进行中拒绝加载。
- 换人槽的图标开箱时缺失。现在第一次启动时从素材仓库的 `icon.zip` 自动解压。
- 引擎发来没有胜负的 `End` 时，界面原先把按钮又亮起来，点了没有反应。现在锁住输入并提示 "Battle ended"。对局线程直接崩掉、什么信号都不发的那一半，仍要等 [`PENDING_ISSUES.md`](PENDING_ISSUES.md) 第 73 条。

**界面上的状态显示**（`tests/test_ui_status.py`，26 个用例）

- 战斗日志下面新增条件面板，三行 `FIELD`、`YOU`、`FOE`：天气、场地、伪天气和各自的剩余回合；双方场上的隐形岩、撒菱层数、毒菱、黏黏网、各种墙和顺风、许愿。以前这些要么藏在回合徽章的悬停里，要么完全看不到。
- 每只在场宝可梦的名字上方多一个小胶囊：异常状态、能力等级（升红降蓝）、临时状态。
- 回合徽章下面多一条按阶段变色的提示：选招，选换上的宝可梦，等对方出招，胜利或失败，回放进度。
- 有意改变的行为：日志的可视高度少了 52px；回合徽章的悬停文本和面板用同一份清单（伪天气不再显示内部键名）；`flush_ui` 把待处理的操作请求复位。
- 临时状态的剩余回合数现在看得见（`Taunt 3`）。AI 本来就读得到；要不要给玩家看，等用户定。

**实现时顺带修掉的**（用例都在 `tests/test_ui_client.py`，最后一条在 `tests/test_genius_ai.py`）

- 选了招式之后界面上没有任何标记：`send_action` 把选中的按钮加粗，可带属性色的招式按钮本来就是粗体，Mega 招更是连加粗都没有。现在选中的按钮保持属性色并加一圈亮边，下一次状态到来时恢复。用例 2 个。
- 场上的名字标签把放不下的部分直接裁掉，"Landorus-Therian Lv.100" 显示成 "Landorus-Therian L"。现在只省略名字，性别和等级始终保留，完整文字在悬停里。用例 2 个。
- 每刷新一次界面，控制台多一条样式表警告：隐藏 HP 条的样式写的是 `rgb(0,0,0,0)`，Qt 只认 `rgba()`。用例 1 个，接住 Qt 的消息来断言没有警告。
- 悬停文本里对方的异常状态写成 `Status:par`（我方是 `Status: par`），临时状态用裸逗号拼接。用例 2 个。
- `test_whole_games_are_played_with_legal_actions` 断言 Genius 两局都赢，却没有给引擎播种，第二阶段的回看又按墙钟截断，谁赢靠运气：没改过的代码上跑 14 次失败 3 次。现在走同文件里的 `_replay_game`，在平均负载 145 的机器上连跑 4 次都过。只动了测试。

**文档**

- README 的界面截图换成现在的界面。它是离屏渲染的，字体和 Windows 上的不完全一样。
- [`ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 5.7 节：界面已经有一部分自动化测试，改掉"没有"的说法。
- [`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md)：界面审查的方案，哪些做了、哪些没做标在条目上。

**验证**（在最终的代码上）

- 全套测试 293 个全过。
- 引擎语料：随机对随机、旧 AI 对旧 AI 各 2000 局，改动前后 0 局不同。
- 界面语料：一局真实对局的 274 条快照逐条比对原有的控件，只有名字标签不同，就是上面那一种省略号。
- 冒烟 1a、1b、2a、2b 通过；三个带界面的模式离屏启动，没有异常。
- 没有验证的：Windows 真实显示环境下的观感。

### #6 — Move art assets out to a pinned PBE_assets submodule

素材迁到独立的仓库，本仓库不再带着 167M 的图片。

- `resource/pkm/`（约 167M）、`icon.zip`、`bg.png` 迁到素材仓库 [`PBE_assets`](https://github.com/Rinascere0/PBE_assets)，以 submodule 挂在 `resource/assets/`，钉在 tag `v1.0.0` 对应的提交 `35db502`；本仓库只留程序图标 `resource/avatar.png`。2296 个素材文件从本仓库删除。
- 项目全称 `Pokemon_Battle_Env`，文档里简称 **PBE**。
- 历史没有重写（用户选定）：旧的 clone 里仍然带着那 167M，分离止住的是今后的膨胀；要小的 clone 用 partial 或 shallow clone。
- `client_ui` 用 `assets_root` 解析立绘和背景的路径。submodule 没有初始化时，战斗日志里给出取素材的命令，不再是一片空白。README 写了 clone 之后的 submodule 步骤。
- 换人槽的图标这一步还要按 README 手动解压；下一个 PR 改成第一次启动时自动解压。
- 素材仓库的首提交清理过重复和意外的文件：4 个内容相同的 `(1)` 副本、空文件 `type`、多余的 `substitute.png`。带弯撇号（`farfetch’d`）、双点（`mime-jr..`）、百分号（`zygarde-10%`）的文件名是引擎查找时用的，没有动。
- 行为不变的部分：立绘、背景和窗口图标显示出来和以前一样，只是读的路径变了。
- 验证：导出本分支，submodule 在位时窗口能起来，立绘和背景从 submodule 加载；不在位时日志给出命令；`run.py` 的回放模式离屏启动没有异常；引擎测试 57 个通过。没有验证的：Windows 真实显示环境下的观感。

- Land changes through squash-merged pull requests; key the changelog by pull request number：流程改动。改动经 PR 进 `vibe`，由用户 squash merge，一个功能更新点合并后是一个提交；更新日志改为按 PR 编号分组，条目和改动进同一个 PR，不再为日志单独提交。细则见 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 第 3、5 节。

### #5 — Record the league-opponent pilot and the 30000-game teacher data stage

- [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 15 节记录联盟对手试点：2000 局 Smart 对阵五种性格的 Genius（只学 Smart 的座位），对照 1000 局 Smart 自对弈，三个种子、基线配置。league 减 control 对 Random/Alpha/Smart 为 −3.38/−3.47/−5.28 个百分点，对 Genius 对手的增益小且不显著：按这套协议没有明确收益，不支持扩大本次采集。两臂的决策数和更新步数没有对齐，league 的镜像对局跨了训练/验证集，这个负向结果不否定分布覆盖。
- 第 16 节记录 30000 局阶段：以 10000 局为前缀扩到 30000 局，基线配置三个种子从头重训（第一次训练在第 4 轮中断，由 `ai.neural.supervise` 监督的重训完成）。赛程 `918273653` 上对 10000 局模型（单位：个百分点）：Alpha +3.78 [+0.67,+6.62]，Smart +5.39（150 组对，区间含零）。另开独立赛程 `918273655`，每模型每个对手 500 组对，判定规则在开打前落盘：Smart **+8.73 [+4.90,+12.75]**，Alpha +4.83、Random +3.02，确认。
- 两次评估逐局核对配对一致。独立确认逐局记录了失败的责任方：22 局失败没有一局归到网络，6 局是对手 AlphaPlayer 自己交出非法动作，16 局是待修清单第 2 条的引擎崩溃；去掉有异常的对局对后差值几乎不变。第 13 节"新模型无效出招中止也更少"一句当时没有记录责任方，据此更正。
- 限制如实记下：只有三个训练种子；预置队伍与训练重叠，不是未见队伍泛化；固定 40 epoch 的扩容同时把更新步数增加约三倍；对 Smart 仍低于均势。确认评估第二次启动时 `ai.league.run_jobs` 的进程池 37 分钟没有返回一局，根因没有查到，改用带截止时间的小批次进程池完成，对局、赛程和规则不变（与待修清单第 81 条是同类现象，没有修）。只改文档，未改引擎、训练、采集代码；权重和数据归档在 `ai/models`、`ai/games`，不加入 Git。

### `2f7c9a7` — Add resumable imitation training and supervised experiment recovery

- 原监督训练检查点只含权重，`--resume` 会重建 AdamW 与退火日程，无法等价续训；新增 `--resume-training`，在完整 epoch 边界原子保存和恢复模型、优化器、调度器、历史、最佳模型及 RNG，并校验数据、源码、配置和 Torch 版本。原权重暖启动语义保留。
- 新增按内容哈希定位的重放特征缓存、进度 JSON，以及 `python -m ai.neural.supervise` 的阶段监督：5 秒心跳、真实退出码、时限和有上限的检查点恢复。监督心跳失效仍须核对 PID。用法见 [`ai/DNN_AI.md`](ai/DNN_AI.md)。
- `tests/test_rl_training_state.py` 新增 8 个用例，覆盖连续/恢复等价、暖启动后恢复、不兼容数据/日程、原子写失败、缓存一致性、子进程失败、有限重试和超时。全套 253 项通过（后补暖启动用例前）；最终领域测试和独立暂存副本各 32 项通过。CPU/CUDA 恢复与修改前后确定性小语料一致，四项采集/竞技场冒烟通过。
- 记录实验独立审计及恢复计划：复用已核对的 30000 局数据，保持基线配置，从头重训三个种子并接自动评估。运行产物不加入 Git；未将中断的第 4 epoch 或尚未完成的评估当作扩容结论。

### `62b6583` — Add compare_runs and record the teacher-data experiments

#### Compare frozen policies on a shared paired evaluation schedule

- 新增 `ai/neural/compare_runs.py`，冻结模型用相同队伍/种子交换场地，记录逐局结果、异常率、配对 bootstrap 区间与模型间差值。CLI 小规模冒烟和正式 10,000 局评估均完成。

#### Record recovery experiments and prioritize teacher data validation

- 记录两条 PPO 各 200 轮与教师扩容的统一评估：1000 局教师模型对 Alpha 得分率 76.80%，相对原 300 局提升 16.55 个百分点；当前 PPO 延训退步。下一步验证多个训练种子，暂缓搜索投入。
- 补充里程碑进度；新记待修第 80 条（中止对局标签汇总）和第 81 条（长教师采集进程池停滞，已用有截止时间的小批次完成本轮采集，根因未定位）。模型、数据和实验日志保留在本地，不加入 Git。

#### Validate teacher data gains across three matched training seeds

- 补训 1000 局的种子 1、2，并重训 300 局的种子 0、1、2；固定结构和 40 epoch，仅策略损失，使用最后一个 epoch；1000 局种子 0 复用已验证权重。新赛程种子 918273646，每模型每对手 1000 局，共 12,000 局。
- 三种子对 Alpha 的平均得分率由 61.27% 提高到 74.13%，平均提升 +12.87 个百分点，训练种子和对局对的分层配对 bootstrap 95% 区间 +8.57～+17.00。下一阶段可扩大至 3000 局，暂缓搜索和当前 PPO 配置；本轮尚未启动该采集。
- 核对全部模型元数据、结构与逐局赛程，归档新增权重和完整日志，更新正式文档与里程碑。没有改变训练代码，不重复已通过的代码测试；模型、数据和实验产物留在本地，不加入 Git。

#### Add explicit reference/candidate comparison to compare_runs

- `compare_runs.py` 原先把试点模型名（`baseline`/`alpha40`/`teacher1000`/`teacher300`）写死在建议逻辑里，新的数据量实验无法指定自己的参考与候选。新增 `--reference`/`--candidate`（须成对提供、须为两个不同的已提供模型）和 `compare_selected()`：按命名报告对照、与模型顺序无关，建议受两模型异常率门槛约束。
- 回归测试 `tests/test_rl_comparison.py` 4 个：模型逆序、新模型名、异常率门槛、CLI 缺伙伴校验。4 个通过。

#### Record teacher-data scaling and checkpoint/config experiments

- [`ai/DNN_AI.md`](ai/DNN_AI.md) 第 9–14 节记录实验系列：3000 局阶段完成；检查点选择（最佳验证 epoch 对第 40 epoch，加教师 SmartPlayer 作更强对手）；q 损失试点（无明确收益）；容量/正则网格（无明确胜者，c3_small_reg 按效率采纳）；10000 局阶段（对 Alpha +5.42 个百分点，教师差距 28%→35%）；c3 在 10000 局复测（对 Alpha 各种子全正、区间跨零，按效率采纳）。
- 每个实验用新配对赛程、交换场地、SmartPlayer 时间预算固定为无穷、按训练种子与共用对局对的分层配对 bootstrap。评估脚本在仓库外 `../pokemon_experiments/`；未改引擎、训练、采集代码。模型、数据和实验产物留本地，不加入 Git。
- 如实记录：10000 局阶段脚本 `gain_supported=False` 是参考模型 teacher3000 seed0 对 Alpha 异常率恰好 10/1000=1.0% 触发严格 <1% 门槛（9 局 aborted+1 crash），新模型各格 ≤0.1%；差值与区间本身明确为正、跨种子一致。

## 2026-11-29

### `14cdd11` — Add self-play reinforcement learning; fix its evaluation and hangs

#### Self-play reinforcement learning: rollouts, PPO and the round loop

- 自博弈强化学习（[`plans/DNN_AI_PLAN.md`](plans/DNN_AI_PLAN.md) 第 7 节的方案 B）的工具：[`ai/neural/rollout.py`](../ai/neural/rollout.py) 把一局打成训练轨迹（奖励按势函数塑形 γΦ′−Φ，终局胜 +1、负 −1、打到 150 回合上限给 −0.1 防拖延，GAE 算优势；同一对队伍、同一个引擎种子换边各打一局降方差；镜像局两个座位都学，对快照和 `AlphaPlayer` 只学学习的一方）、[`ai/neural/ppo.py`](../ai/neural/ppo.py) 做裁剪代理目标 + 价值平方误差 + 熵奖励的更新（q 头不学）、[`ai/neural/selfplay.py`](../ai/neural/selfplay.py) 是命令行：对手从"当前策略的镜像、历史快照、`AlphaPlayer`"的池里按权重抽，当前权重存在 `ai/models/<名字>/latest.pt`，中断过再跑同一条命令就从它接着来，每 2 轮存一个快照，每 4 轮对 `RandomPlayer` 和 `AlphaPlayer` 各评估几十局。15 个测试在 `tests/test_rl_selfplay.py`。从 300 局模仿的权重出发的两轮试点（每轮 8 局、4 个进程）全程跑通，约每轮 10 秒；胜率数字还在小样本的噪声里，正式训练没有跑。详见 [`ai/DNN_AI.md`](ai/DNN_AI.md)。

#### Fix the selfplay evaluation: score games by the arena's keys

- 修复前：`ai/neural/selfplay.py` 的 `evaluate()` 读对局结果里不存在的 `outcome` 键（`ai.arena.play_one` 返回的键是 `reason`），带 `--eval-every` 的自博弈训练在每一次评估时都死于 `KeyError: 'outcome'`——run r1 在第 4 轮（第一次评估）上当场退出。
- 原因：评估的计分表达式假设了一个竞技场没有给过的字段，改竞技场返回格式时没跟上。
- 现在：计分走 `win_credit()`，读 `play_one` 实际返回的键：赢 1 分、诚实的平局（到回合上限等）0.5 分、输和被网络自己打崩的对局（`reason` 以 `crash: ` 开头）0 分。
- 回归测试：`tests.test_rl_selfplay.py` 的 `test_an_evaluated_game_scores_win_tie_crash_and_loss`，用 `play_one` 的真实键形覆盖赢 / 平 / 崩 / 输四种结果（修复前该表达式对任一结果都抛 KeyError）。

#### Prevent self-play hangs on invalid actions and failed workers

- 修复 r1 在第 159 轮后挂起：`Aborted` 跨进程恢复保留玩家编号，非法内置动作仅中止该局并丢弃轨迹，采样与评估有超时，结果线程死亡及时退出并安全清理进程池缓存。
- 新增分段运行的原始退火日程参数，失败评估不再计为平局，日志及时刷新。
- `tests/test_rl_recovery.py` 新增 9 个回归用例，覆盖真实 spawn、异常传输、失效结果线程与超时等。全套 242 测试通过；干净导出副本的 43 个相关测试通过；2000 局固定种子 Alpha 语料修复前后无差异，四项冒烟通过。

### `6a42c17` — Add GeniusPlayer, its five characters and the league tool

- 先读 AI `GeniusPlayer`、它的五种性格和联赛工具 `tools/ai_league.py`。详见 [`ai/GENIUS_AI.md`](ai/GENIUS_AI.md)。
- 联赛工具加固：工作进程意外退出时，它手里那一局会重排，不再永远等下去；每局结束就落盘。
- 顺带修的测试：`tests/test_genius_ai.py` 的两个"信念学习"测试会随机失败。现在用固定种子回放，并把 AI 的时间预算设成无限：只播种不够，AI 的采样数还会随机器负载变化。

### `c71bb33` — Fix Mold Breaker, Unaware, Shield Dust and several move effects

四批引擎修复，各批带自己的回归测试：

| 修复 | 回归测试 |
|------|----------|
| Mold Breaker / Teravolt / Turboblaze | `tests/test_engine_mold_breaker.py` |
| Unaware、Shield Dust、两个拼错的特性名 | `tests/test_engine_abilities.py` |
| Flying Press、Rage、Uproar、Sparkling Aria、三个牙齿招 | `tests/test_engine_moves.py` |
| 锁定类招式的回合数、Uproar 防睡眠、Freeze-Dry、治愈异常的日志 | `tests/test_engine_moves.py` |

#### Mold Breaker: damaging moves ignore the foe's ability again

- 修复前：Mold Breaker 的 Excadrill 用 Earthquake 打 Levitate 的 Latias-Mega，提示 "It didn't effect"。Teravolt、Turboblaze 相同。
- 原因：`use_move` 第二遍重算能力值时没有带 `moldbreak`，目标特性被重新打开；另外 `Pokemon.calc_stat` 判断的是已经被置空的 `self.ability`，应该看 `current_ability`。
- 现在：攻击招式结算期间目标特性被关掉，招式结束以及 U-turn / 红牌强制换人之前恢复；`switch_on` 里 Trace 读 `current_ability`。只对攻击招式生效。

测试：新增 `tests/test_engine_mold_breaker.py`，19 个。

#### Unaware works, Shield Dust no longer raises, two misspelled abilities

**Unaware 完全无效**

- 原因：`Utils.use_move` 对双方能力值算两遍，第二遍（招式真正结算用的那遍）丢了 `raw` 参数。
- 现在：Unaware 忽略对方的攻 / 防 / 特攻 / 特防等级；速度、命中、闪避等级照常计算；混乱自击按自己强化后的能力值计算。

**Shield Dust 挡下追加效果时报错**

- 修复前：抛 `TypeError`，日志的关键字写成了 `log=`；而且对没有追加效果的招式也会提示。
- 现在：改回 `type=`，只在招式确实有追加效果时提示。

**无视名单里两个特性名拼错**

- 修复前：`'Multi Scale'`、`'Pastel Veil '` 和图鉴对不上，Multiscale 和 Pastel Veil 从来没有被 Mold Breaker 无视过。
- 现在：改成 `Multiscale`、`Pastel Veil`。

测试：新增 `tests/test_engine_abilities.py`，16 个。

#### Flying Press, Rage, Uproar, Sparkling Aria and the Fang moves work

**Flying Press 命中即崩**

- 修复前：只要打到不是免疫的目标就抛 `KeyError: 15`。
- 原因：飞行相性那一半用类型的编号 `Attr.Flying` 去查相性表，而 `get_attr_fac` 要的是类型名。
- 现在：按格斗相性 × 飞行相性计算，对鬼系无效。旧 AI 的两份副本一并修正。

**Rage / Sparkling Aria / Uproar 一用就崩**

- 修复前：抛 `KeyError`，它们要写的 volatile 状态在 `vstatus` 里没有位置。
- 现在：Rage 使用后，被对方的招式每命中一次攻击升 1 级，换下即结束；Sparkling Aria 治愈目标的灼伤，其他异常不动；Uproar 不再报错。

**火焰牙 / 冰牙 / 雷电牙没有追加效果**

- 修复前：不崩，但 10% 烧伤 / 冰冻 / 麻痹和 10% 畏缩从来不判定，因为 `effects += ['secondaries']` 加进去的是字符串。
- 现在：两个追加效果都会判定，Serene Grace 把几率翻倍。

测试：新增 `tests/test_engine_moves.py`，13 个。

#### Uproar and the rampages last the right number of turns, Freeze-Dry works

**锁定类招式多锁一回合**

- 修复前：Outrage / Petal Dance / Thrash 和 Uproar 都把使用者锁 4 回合。
- 原因：`Utils.effect_move`（`main/utils.py`）在累加锁定回合数之前就做判断，差了一回合。
- 现在：Outrage / Petal Dance / Thrash 持续 2 或 3 回合（各一半），结束后陷入混乱；Uproar 固定 3 回合。

**Uproar 不防睡眠**

- 修复前：`env.uproar` 只写不读，Uproar 除了锁 4 回合之外没有任何效果。
- 现在：Uproar 持续期间场上没有宝可梦能睡着，催眠技和 Rest 都失败；第一次使用时把场上睡着的宝可梦叫醒；第三回合末结束，招式没有完整执行（被守住、被免疫）时立即结束。状态记在 `vstatus['uproar']` 上，`env.uproar` 已删除。

**Freeze-Dry 对水系不克制**

- 修复前：Freeze-Dry 是普通的冰招，对水系减半。
- 原因：引擎和旧 AI 的三份 `calc_type_buff`（`engine/queries.py`、`ai/legacy/tool.py`、`ai/legacy/tool2.py`）都拿 `Freeze Dry` 去比招式名，而招式数据里写的是 `Freeze-Dry`，从来匹配不上。
- 现在：对水系 2 倍克制。

**治愈异常时的日志**

- 修复前：显示 `brn was cured!` 这样的状态码。
- 现在：`X's burn was cured!`、`X's poison was cured!`、`X's paralysis was cured!`、`X woke up!`、`X thawed out!`（`main/log.py`）。

测试：`tests/test_engine_moves.py` 新增 9 个，共 22 个。

这四批引擎修复之后，引擎测试共 57 个，AI 测试 102 个。

### 同一天的其他提交（补记）

- `82ea4ad`：文档重组，以及新建的更新日志、待修清单和方案。
  - 文档重组，只移动文件和改路径。AI 文档进 `ai/`，新写 `ai/SMART_AI.md`；根目录只留 README，其余进 `docs/`，原作者的更新记录搬成 `HISTORY.md`；方案进 `plans/`，示例和截图进 `assets/`。`docs/moveset.py` 挪到 `data/moveset.py`，改了两处导入。
  - 新建更新日志和待修清单；补进整体验证查出的 57 条（第 19–75 条）和之后顺带发现的第 76、77 条。
- `08c9766`：神经网络对战 AI。
  - 神经网络对战 AI 的训练环境、采集和训练工具（先是 `lib/rl/` 和 `tools/rl_*.py`，后来挪进顶层 `ai/`，见本条最后一点）、52 个测试（后增到 55 个），以及说明 [`ai/DNN_AI.md`](ai/DNN_AI.md)。
  - 修网络的初始化：主干输出先过 `LayerNorm`、三个头用 PyTorch 默认的小权重。原来没训练的网络 q 头能给到 ±10、价值头的 `tanh` 贴在 ±1 上，贴住就没有梯度——试点里它先对每个局面都输出 −1、之后都输出 +1。修完没训练的网络价值标准差 0.2–0.3，价值头能开始拟合训练局。同时：训练脚本加 `--games N`（只用局号最小的 N 局，方便在同一份文件上画学习曲线），读数据按局号排序（文件按完成顺序写，先完成的都是短局）。测试加了三条：没训练的网络必须不站边、训练要把三个头的损失都降下来、`--games` 要排除其余局。
  - [`ai/DNN_AI.md`](ai/DNN_AI.md) 按修复后的试点重测更新：每个对手 200 局，60 局 Genius 教师出的网络对 Random 61%、对 Alpha 30%；150 局 Smart 51% / 34%；300 局 Smart 72% / 52%——训练数据翻倍，各项明显变好。并记下教师数据和模型当晚随 `D:\Temp` 被清空、示例路径不再指向临时目录。
  - 神经网络相关全部挪进顶层 `ai/` 包：`lib/rl/*` → `ai/`（`collect.py` 改名 `record.py`；`data.py` 改名 `decisions.py`——按路径运行包里的脚本时，包内的 `data.py` 会顶替引擎的 `data` 包，两个命令行连引擎都导入不了），`tools/rl_collect.py`、`tools/rl_train.py` → `ai/collect.py`、`ai/train.py`；竞技场和联赛写 `ai.player:NetPlayer`；录下的对局放 `ai/games/`、模型放 `ai/models/`（`.pt` 不进 git），新增 [`../ai/README.md`](../ai/README.md)。行为不变（等价语料逐局相同），相关文档的路径已同步。
- `7630cf0`：给编码代理立了规矩：根目录新增 [`CLAUDE.md`](../CLAUDE.md)（入口和骨架），细则在 [`agent_docs/`](agent_docs/)——[`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 是每轮的工作流程和记录体系（更新日志、待修清单、方案、里程碑各记什么，实现之后删什么），[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 是按改动规模分级（L0–L3）的验收：重构和优化要证明行为等价。另新建 [`MILESTONES.md`](MILESTONES.md)（按提交记录补写了 2022-05 至今的七条里程碑）和等价比对工具的方案 [`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)（待定，还没有写代码）。根目录 README 和 [`README.md`](README.md) 的文档表里登记了新文档，`docs/README.md` 的约定改成"根目录只放 README 和 CLAUDE.md"。
- `6b7a0ac`：文档跟上 `ai/` 的重命名，再把三套电脑对手挪进去。
  - 跟进 `ai/` 的重命名：`CLAUDE.md`、[`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md)、[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md)、[`MILESTONES.md`](MILESTONES.md) 里指向 `lib/rl/*`、`tools/rl_*.py` 的路径改成 `ai/*`，冒烟 1a 和等价语料的命令走 `ai/collect.py`；`D:\Temp` 被清空一事写进验收的临时文件一节（别用它，要留的放 `ai/games/`、`ai/models/`）。
  - 三套电脑对手全部挪进 `ai/`：`lib/smart_ai` → `ai/smart_ai`、`lib/genius_ai` → `ai/genius_ai`、原顶层的 `ai/*.py` → `ai/neural/`、`tools/ai_arena.py` → `ai/arena.py`、`tools/ai_league.py` → `ai/league.py`，`tools/` 目录没了；`ai/__init__.py` 新写成什么都不导入的轻量包（`main` 和 `lib` 加载时要导入它的一部分），`ai/.gitignore` 改成忽略 `models/*`。两个命令行脚本把自己的目录从 `sys.path` 里去掉，`ai/neural/` 下的取仓库根要往上两级（按路径运行时脚本目录排最前，`ai/data.py` 一旦顶替引擎的 `data` 包，命令行连引擎都导入不了——这是 `08c9766` 那次踩过的坑，这次是它的变体：挪进子目录后 dirname 少算一次，全套测试的 CommandLineTests 抓到的）。引用和文档同步改（`docs/CHANGELOG.md` 的历史条目保留原路径）。行为不变：挪动前后各录 4090 局（random 2000、alpha 2000、Smart 60、Genius 30，种子 2026），逐局相同——包括 3023 个带策略 AI 评分的决策，只豁免墙钟字段；全套测试通过，五个冒烟命令跑过。

## 2026-11-28

- `86e73f8`：补上缺失的窗口图标和花蓓蓓（Flabebe）背面图。`.gitattributes` 把 `.gif` 标成二进制，git 不再对精灵图做换行转换。把 22 个损坏的精灵图文件换成真实的动态图。另有 16 个服务器上没有，见 `PENDING_ISSUES.md` 第 18 条。补上缺失的魔尼尼（Mime Jr.）背面动态图。
- `c3f1965`：选队对话框；服务器的地址可以配置。对战进行中也能点认输按钮。

补记：

- `329feef`：策略 AI `SmartPlayer`（`lib/smart_ai/`）、无界面的竞技场 `tools/ai_arena.py` 和第一批测试 `tests/test_smart_ai.py`。对原来的默认 AI `AlphaPlayer` 的胜率是 94.8%。详见 [`ai/SMART_AI.md`](ai/SMART_AI.md)。
