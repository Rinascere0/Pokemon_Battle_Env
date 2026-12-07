# 大厅

大厅是桌面客户端和网页客户端打开时先看到的那一扇界面：`python run.py`（桌面）和 `python serve.py` 给出的页面都从这里开始，人机对战、联机和回放都从它开出来。2026-12-03 到 2026-12-04 分三个阶段做成（PR #50、#56；细账在 [`CHANGELOG.md`](CHANGELOG.md)，整体在 [`MILESTONES.md`](MILESTONES.md)，这一轮的验证在 [`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md) 5.9）。2026-12-05 起对局开在大厅自己的一页上，大厅在对局时留着（第 3、4 节），对战窗口的菜单收进右边缘的一个抽屉，招式铺满左下（[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1 节）。2026-12-06 起这一页上可以同时开几局，各占一个标签（第 3 节），抽屉的标签上写着 `MENU`。

本文写它现在是什么样、定下来的做法和各自的原因、改它的时候要验证什么。怎么用写在根目录 README 的 "Entry points" 一节和 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1 节，这里不重复。

## 1. 布局与尺寸（桌面）

| 区域 | 尺寸 | 行为 |
|---|---|---|
| 窗口 | 默认 1440×900，不超过屏幕的可用区域；最小 1024×640 | 更小的屏幕压到屏幕以内 |
| 顶栏 | 高 64 | 左边是程序图标和名字，右边是 `GEN VII · USUM` 徽章。没有设置和用户（项目里没有这两样） |
| 侧栏 | 宽 248；折叠成 64 宽的图标栏 | 手动折叠，不拖拽调宽。折没折记在 `QSettings('Pokemon_Battle_Env', 'lobby')` 的 `sidebar/collapsed`，折或展的时候才写；打开大厅只读，不写 |
| 主区域 | 其余的宽和高 | 三页：大厅、对战中心、我的对战（有对局或回放开着的时候才有东西）。前两页的页头高 56：页名 24 px，后面是英文小标（`LOBBY`、`BATTLE CENTER`）；我的对战那一页不出页头，高度都给对战窗口（同时开着两扇以上窗口的时候，最上面 28 高是标签条，其余给窗口，第 3 节） |
| 状态栏 | 高 36 | 固定，见第 5 节 |

- 侧栏上半是快捷对战：模式（`人机 PVE`、`联机 PVP`）、对战规则、使用队伍、开始对战、提示芯片、"更多对战设置 ›"；下半是导航（大厅、对战中心、回放；开着对局窗口的时候多一行"我的对战"，点它回到对局那一页，页上只有一局的时候行尾的 × 关掉它，第 3 节）和折叠按钮。点图标栏上的闪电图标是展开侧栏，不直接开局：状态只有一份，不做第二个浮层。
- 最小窗口取 1024×640：对战中心里内嵌的对话框最小 900 宽，加上图标栏 64、左右边距 32、间距 24，是 1020。
- 主区域不到 900 宽（窗口窄，或者侧栏没有折），或者高度放不下时，对战中心放在一块滚动区里出滚动条；大厅那一页不需要。对局那一页也是一块滚动区：对战窗口按它自己的 1130×720 放，主区域比它小的时候出滚动条，不缩小（第 4 节）；开着两扇以上窗口时标签条先占去 28 高。
- 这些数字在 `ui/lobby.py` 的开头（`DEFAULT_SIZE`、`MINIMUM_SIZE`、`SIDEBAR_WIDTH`、`RAIL_WIDTH`、`HEADER_HEIGHT`、`STATUS_HEIGHT`、`PAGE_HEAD_HEIGHT`），样式在 `main/setup_theme.py` 的 `lobby_stylesheet()`。

## 2. 快捷区和对战中心是同一份配置

对战中心就是开局的设置对话框 `TeamSelectionDialog`（[`plans/UI_UX_REVIEW.md`](plans/UI_UX_REVIEW.md) 5.8 的那一个），带 `embedded=True` 内嵌成主区域的一页。配置只有它那一份：分级、队伍的来源、选中的预置、抽到的随机队伍、粘贴的文本、导入的文件、对手的强度都在它的控件里，队伍的校验（`check_team`）也是它跑的。侧栏的快捷区不另存一份，只是它的一个视图：

- **快捷区改，对话框跟着**：分级写进它的分级下拉（走它自己的 `_on_tier_change`）；选队伍调 `select_preset`，被搜索或标签筛掉时先 `clear_filter`；换模式调 `show_opponent`，显示或收起它的"AI 对手"一栏。
- **对话框改，快捷区跟着**：内嵌模式多了 `changed` 信号（分级、来源或队伍、收藏、对手变了之后发），快捷区每次整个重画两个下拉、芯片和开始按钮。
- **两处的开始是同一件事**：开始按钮能不能点跟的是对话框的 `can_submit()`（`can_start()` 加上"这一份配置还没交出去"）；快捷区的开始按钮调 `submit()`，内嵌的那一处按下发 `started` 信号，都带着此刻的 `BattleSetup`（和 `get_setup()` 同一个内容）。

内嵌的对话框和模态的差别都在 `TeamSelectionDialog` 里：

- 没有自己的标题栏（页头是大厅的），没有"取消"；开始以后页面不藏起来。窗口一开到对局那一页上 `rearm()` 就把配置交回来，页上开着对局也能接着开下一局；关掉窗口也是（第 3 节）。
- "AI 对手"一栏跟着模式显示或收起；模态的那一个在构造时就由 `choose_opponent` 定下了。
- Enter 只在开始按钮有焦点时开局，Esc 只收起精灵的配置浮层。它仍是 `QDialog`，`accept()` 和 `reject()` 都会把这一页藏起来，所以内嵌时拦下这两个键，开始按钮也不设成默认按钮。
- 回到大厅时 `reload_settings()` 重读一遍设置：对战窗口里"再战"用的是模态的那一个，和它写的是同一处（`QSettings('Pokemon_Battle_Env', 'battle setup')`）。按记住的那几项判断设置变没变，变了才重读；重读时清掉搜索和标签，不然恢复出来的队伍会被它们筛掉。
- 在这一页里对话框的最小宽度是 890：900 减去滚动条的 10（`setup_theme.SCROLL_BAR_WIDTH`）。

## 3. 三个入口和开局的状态

| 入口 | 桌面（`ui/lobby.py`） | 网页（`web/app.js` 的 `start(mode, setup)`） |
|---|---|---|
| 人机 | `open_local(setup)`：`Client(1)`、`BattleWindow(client, 1, ask_setup=False, embedded=True)`、`client.start_local_battle(setup.team, setup.ai_level)` | `'1'`：`new PBE.Client(1)`、`new PBE.ClientUI(client, 1, false, false, el)`、`apply_setup(setup)`（`el` 是这扇窗口的元素，见下） |
| 联机 | `open_online(setup)`：`LoginDialog` 先问用户名、密码、服务器的地址和端口；然后 `Client(0)`、`BattleWindow(client, 0, online=True, embedded=True)`、`set_pending_team_choice(setup.team)`、`connect_to_server(…)` | `'2'`：`PBE.dialogs.login()`，`new PBE.ClientUI(client, 0, true, false, el)`，`go_online(setup.team, login)` |
| 回放 | `open_replay()`：`Client(0)`、`BattleWindow(client, 0, online=False, replay_only=True, embedded=True)`，就是现有的回放窗口 | `'3'`：`new PBE.ClientUI(client, 0, false, true, el)` |

三种窗口都开在大厅的"我的对战"页上（`embedded`：窗口不自己 `show()`，也不往屏幕中间挪）。页上开着的窗口记在 `LobbyWindow._windows` 里（每扇一项 `_Open`：窗口、它在页面栈里的那一页、编号、标签），`battle_window` 是正开着的那一扇，`windows` 是全部：

- **对局开在大厅的一页上，大厅留着。** 桌面上对战窗口按原尺寸 1130×720 居中放在主区域的滚动区里（`QScrollArea#BattlePage`，里面是 `QStackedWidget`，每扇窗口一页），侧栏、状态栏和其它两页都在，对局的时候可以去别处看再回来（点导航里的大厅、对战中心；"我的对战"那一行回来）。回放也开在这一页上，由"回放"那一行代它，行尾有 ×，点它关掉回放。以前对局开在自己的窗口里、大厅藏起来，回大厅靠关窗口（网页上是"返回大厅"按钮），这个按钮没有了。
- **一页上可以同时开几局，各占一个标签。** 每按一次开始（人机或联机）就多开一扇窗口，页上给每扇窗口一个标签（`BattleTab`）：对局叫"对战 1""对战 2"……（编号只增不减，关掉的不回收），回放至多一个，叫"回放"。只有一扇窗口时页面和 2026-12-05 以来的一样，没有标签条；两扇以上时页面顶上出一条 28 高的标签条，窗口居中的地方少 28 高（1440×900 上主区域 1136×772，窗口 1130×720 仍然不用滚动）。点标签把那一扇换到前面来（`_show_window`）；标签右端的 × 关掉那一扇：关掉的正开着，就换到它前面那一扇（没有前面的换成后面的），最后一扇关掉回到大厅自己的一页。别的窗口开着的时候，等玩家出手的那一局名字前面有一个红点（`waiting`：`action_required` 是出招或换人，`WAITING`；`_watch` 每 250 ms 读一遍各扇窗口，`_poll_windows`），打完的那一局名字是灰的（`over`）。关大厅时把这一页上的窗口一起关掉。
- **导航里"我的对战"那一行**在有对局开着的时候出现，页名也是它（`PAGES['battle']`）。点它是回到这一页：正开着的是回放的时候换成最后开的那一局（`show_battles`）。行尾的 × 只在页上恰好一局的时候有（`set_cross_allowed`），多了以后每个标签有自己的 ×；那一行上有一枚红色的计数，写别的窗口正开着时等着玩家出手的局数（`NavItem.badge`，9 以上写 `9+`；侧栏折起时是图标右上角的一个圆点，那一行有 × 的时候挪到左上角）。回放开着时再点"回放"那一行是把它换到前面来，不再开第二个。
- **开着的对局不挡下一局。** 开局的状态（`launch_state`）还是四种：`idle`、`starting`、`in_battle`、`failed`。两处的开始只在 `starting` 的时候不能点（正在开一局：联机的登录框还开着，或者对局正在建）；`in_battle` 不挡，窗口一开到页上（`_open_window`）就 `rearm()`，下一份配置又可以交出去。`starting` 的时候按开始，配置原样交回。联机是每扇窗口各登录一次；同一个账号在服务器上只能在线一次，第二次登录被拒的原因写在那扇窗口的战报里。页上开几扇没有另设上限（网页服务器同时替一个页面打的人机对局至多 8 局）。
- **网页上同一回事。** 第一扇窗口建在页面自己的 `#window` 里，之后开的建在它的一份拷贝里（`web/app.js` 的 `room()`：页面加载时留一份原样），编号和原来的一样，只有正开着的那扇显示；所以窗口找自己的元素只在自己的根元素里找（`ClientUI.byId`），动画的开关写在窗口自己的元素上（`data-fx`），样式表里 `#window …` 的规则对每一份都成立。标签条是 `#battle_tabs`，窗口都在 `#battle_host` 里，`fit()` 按它的尺寸缩。
- **开不起来**（建对局时抛了异常，比如对手的档位不对）：留在或回到大厅，配置不动，快捷区一枚红芯片写原因，改一下配置就清掉。联机连不上的原因写在对战窗口的战报里，和以前一样。
- **登录取消**：回到大厅，配置不动，又能开始。
- **主区域放不下窗口的时候**：桌面上那一页出滚动条——主区域要有 1130×720 才不出：侧栏展开时窗口至少 1434×848，折起时至少 1250×848。默认的 1440×900 刚好放下；1366×768 上横向滚 78、纵向滚 90（侧栏折起后只有纵向的 80），1024×640 上是 420 和 218。网页上窗口等比缩小，见第 4 节和 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节。

## 4. 定下来的事和原因

- **对局是大厅的一页：桌面按原尺寸放、出滚动条，网页等比缩小。** 对战窗口 `Client_UI` 是固定 1130×720、按坐标摆控件的窗口，Qt 没法把这样一棵控件树等比缩小。2026-12-05 之前它开在自己的窗口里、大厅藏起来（原尺寸放进主区域，连 1440×900 都放不下）；用户要大厅在对局时留着，所以桌面上它按原尺寸居中放进主区域的滚动区，放不下就滚动（数字在第 3 节）。页面缩得动，按主区域等比缩小（`web/app.js` 的 `fit()`），作为有意不同记在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节。
- **大厅是薄薄一层，架在三样现有的东西上**，一样都不重写：对战设置对话框（原样内嵌，不做第二份表单）、对战窗口、`main.client` 的三个入口。引擎、服务器和线上协议都没有动。
- **引擎没有的配置项和页面不出现。** 对战规则只有分级一个下拉（OU、Ubers、UU），世代和单打写在提示里：引擎只有第七世代单打。计时器、队伍预览开关、天气、场地、自定义规则都不做。
- **导航只有三项是真的。** 大厅、对战中心、回放；队伍编辑（没有队伍编辑器，自带队伍走对战中心的粘贴和导入）、对战记录、排行榜、图鉴都没有真实页面，默认藏起来而不是灰着——一列只有三项的导航里四项是灰的，像没做完。"我的对战"那一行不算第四项：有对局开在那一页上才出现，是那一页的把手（第 3 节）。回放也不是单独的一页：它在"对战"那一页上，由"回放"那一行代它；等有了棋谱列表（待修清单第 94 条）再做成"对战记录"一页。
- **对战做成标签，一条标签条在这一页里，不做成浏览器那样的顶部标签栏。** 2026-12-06 做对战标签的时候两种都摆得出来：浏览器那样在页面顶部通栏放标签，或者导航里一行"我的对战"、它的页上一条标签条。选了后一种：大厅本来就是"导航里一行、主区域一页"的结构，标签条放进这一页里，只开一局时和 12-05 以来的一模一样，谁也不多占一行；手机上底部导航多一个标签，标签条只占 28 高。
- **抽屉的标签上写着 `MENU`。** 2026-12-05 菜单收进抽屉时标签上只有两个箭头，看上去像拖动把手，看不出是按钮：用户因此找不到投降和回放。现在标签有一层底色，两个箭头下面竖着 `MENU` 九个像素粗体，两边一样（`ui/battle_widgets.py` 的 `Handle`，`web/client.css` 的 `.drawer-handle`）。
- **大厅那一页先留空**，一行字把人引向快捷对战和对战中心；没有铺背景图。
- **快捷区的队伍下拉放不下全部预置**，依次是当前这一支、收藏、最近使用、粘贴或导入的那一支、随机队伍，最后一项"更多队伍…"跳到对战中心；只列当前分级的，全部预置到对战中心里搜。
- **配色沿用 Midnight Arena**，和内嵌的对话框是同一套 token（`main/setup_theme.py` 的 `TOKENS`；网页是 `web/setup.css` 里同一套 CSS 变量），只补两个：`workspace`（主区域留空页的底，`#151F2E`）和 `selected`（导航选中，`#304467`）。一套深蓝灰不在一扇窗口里混成两份，否则和内嵌的对话框摆在一起看得出接缝。主按钮用已有的 `primary`（`#3558D6`，白字对比度 5.97）。
- **图标是画出来的，不用字体**：`setup_theme.draw_icon`（网页是 `web/setup.js` 的 `icon`），大厅的七个画在 18 单位的网格上：`home`、`battle`、`replay`、`bolt`、`chevrons`、`chevrons_right`、`chevron_right`。
- **字体和字号**：对话框已有的字体栈；大厅的正文 14 px、页名 24、辅助 12、英文小标 11。内嵌的对话框保留它自己的（正文 10 pt）。
- **状态栏只写查得出来的事实**（第 5 节），不写"引擎就绪"这类查不出来的状态。
- **侧栏宽 248，手动折叠**，不做拖拽调宽；折叠后点图标是展开侧栏。
- **联机配对的等待和取消在对战窗口里**，和以前一样；大厅这时候在自己的页上，要看对局窗口点导航里的"对战"。

## 5. 状态栏写什么

左边是两件事实，启动时查一次：

- **素材在不在**：查的是 `main/team_art.py` 的 `SPRITE_DIR`（`resource/assets/pkm`），和对战窗口查的是同一个目录。缺了写 `git submodule update --init resource/assets`。
- **预置队伍的总数和各分级的套数**。`team/` 读不出来就写"读不到预置队伍"，不写成 0 套。

右边是 Python 和 Qt 的版本（运行时的 `platform.python_version()` 和 `qVersion()`）：仓库里没有版本号。网页的状态栏不写版本（浏览器里查不出来），联机没开的服务器（不带 `--online`）上多一句"联机未开启"；三张表还在路上的时候写"正在载入…"。

## 6. 网页和手机

网页是桌面的移植，名字和结构都对得起来（`web/lobby.js` 的 `show_page`、`set_collapsed`、`set_mode` 和 `ui/lobby.py` 同名）。有意不同的地方逐条记在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节，主要是：

- 对战那一页上窗口按主区域等比缩小，不出滚动条（桌面是原尺寸加滚动条）；手机上那一页不留顶栏、状态栏和快捷区，只留底下的导航标签（对局多占 56 高，数字在 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节）。
- 手机上的排法（宽不到 960，或者高不到 560）：快捷对战是一整张卡在最上面，导航是底部的一排标签；
- 对战设置在它的页面不到 900 宽时排成一栏（容器查询）。
- 大厅的控件在 `lobby.js` 打开它之前都是灰的（三张表回来之前处理程序还没有），状态栏写"正在载入…"。

## 7. 代码在哪

| 桌面 | 网页 |
|---|---|
| `ui/lobby.py`：`LobbyWindow`（顶栏、侧栏、快捷区、导航、页面栈、状态栏；`battle_page` 是放对战窗口的滚动区，`battle_tabs` 是它上面的标签条，`battle_stack` 每扇窗口一页；`_windows`、`_open_window`、`_show_window`、`_poll_windows`、`_window_closing`、`show_battles`、`close_battle`）、`BattleWindow`（`Client_UI` 的子类，`embedded`：在大厅的页上；关闭事件里先告诉大厅（`closing`），对局结束告诉大厅（`over`），并中止还在连的连接）、`BattleTab`（标签条上的一个标签）和 `NavItem`（可关闭的导航行，行尾的 ×，可带计数） | `web/lobby.js`、`web/lobby.css`：`ui/lobby.py` 和它的样式表的移植。`PBE.lobby.open({config, start, leave, show, resized})`：`gone(kind)` 一扇窗口刚开到页上，`shown(kind)` 换了正开着的那扇，`closed(kind, left)` 一扇关了（`left` 是还开着的），`waiting(n)` 是等着玩家出手的局数，`back()` 是登录取消了；标签条的样式（`.battle-tabs`、`.battle-tab`）也在这里；不碰元素的那部分是导出的纯函数（`view`、`chips`、`teamMenu`） |
| `main/team_selection.py`：`embedded` 参数、`changed` 和 `started` 两个信号、`submit()`、`rearm()`、`can_submit()`、`show_opponent()`、`reload_settings()` | `web/setup.js`：`team_setup({embedded: true, container, changed, on_start})` 把同一个对话框建进对战中心那一页；模态的那一个留给对战窗口的 Connect 和 Rematch |
| `main/setup_theme.py`：两个 token、大厅的七个图标、对战窗口的五个（`speed1`、`speed2`、`speed4`、`sparkle`、`sound`；原来还有一个 `grip`，抽屉的标签改用 `chevrons`，2026-12-06 去掉）、`lobby_stylesheet()` | `web/app.js`：打开大厅（`page_ready`），页上的窗口（`app.windows`：`start(mode, setup)` 开一扇、`show_window`、`close_window`、`leave_battle(kind)` 是导航行上的 ×、`show_again(kind)` 是导航行被点、`marks` 每 250 ms 读一遍窗口）、`page_resized()`（`fit()` 把窗口缩到它的页里）；`web/battle.js`：`go_online(team, login)`、`byId(id)`（在自己的根元素里找）、`waits()`；`web/fx.js`：`unbind()`（窗口关了，画布不再画，挂在页面上的两个监听器摘掉） |
| `ui/battle_widgets.py`：对战窗口的抽屉（`Drawer`、`Handle`）和画出来的图标按钮（`icon_button`），`ui/fx_player.py` 用它做 Animation、Sound、Speed 三个 | `web/battle.js` 的 `_menu_*`（抽屉：悬停展开、点击钉住、`_dock()`）、`web/fx.js` 的 `bind()`；`web/client.css` 的 `.drawer`、`.menu-open`、`.menu-pinned`、`.fx-button` |
| `main/client.py` 的 `run_client_lobby()`、`run.py` | `web/index.html` 的 `#lobby`（对战窗口 `#stage` 是它主区域的第三页：`#battle_tabs` 标签条在上，`#battle_host` 里是 `#window`，之后开的窗口是它的拷贝，`app.js` 放进去） |

记住的选择：队伍、分级、对手是对话框原来那一处（`battle setup`）；大厅自己只记侧栏折没折（桌面 `QSettings('Pokemon_Battle_Env', 'lobby')`，网页 `localStorage` 的 `Pokemon_Battle_Env/lobby/`），而且只在折或展的时候写：只是打开、关掉大厅，两边都不写任何东西。`main/web_server.py` 没有为大厅改过：页面不需要新的接口。

## 8. 改它的时候

**两边一起改**（[`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 2.1）：大厅在桌面和网页各有一份，一份是另一份的移植，进同一个 PR。验收按 [`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 5.7、5.8：

- **桌面**：`tests/test_ui_lobby.py`（布局、两边同步、两处开始开同一局、从大厅联机、关掉窗口回到大厅、对局那一页——窗口开在大厅的页上、行上的 × 关掉它、`BattleTabsTests`（再开一局多一个标签、开始还亮着、点标签换窗口、标签上的 × 关窗口、关掉正开着的换到前面那一扇、回放也是一个标签、关大厅连窗口一起关、打完的一局标签是灰的）、`run.py`）和 `tests/test_ui_setup.py` 的 `EmbeddedDialogTests`（内嵌的对话框），离屏 Qt。对战窗口自己的是 `tests/test_ui_client.py` 的 `BattleControlsTests`（招式的位置、抽屉、SWITCH 的字体）、`tests/test_ui_fx.py`（三个图标按钮）和 `tests/test_ui_status.py`（标签）。
- **网页**：`tests/test_web_client_js.py` 的 `LobbyTests` 拿桌面的大厅和对话框做输入（同一批输入交给页面的 `view()`，比队伍下拉的各行、芯片、开始按钮），另外在浏览器里把涉及的路径真的点一遍：桌面的尺寸和手机的三个尺寸（[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 6 节）。改了页面里的脚本或元素的编号，`tests/test_web_client_js.py` 里的脚本清单和元素的检查跟着改。`PageFilesTests` 读页面和样式表（对战窗口是主区域的第三页、标签条和窗口的房间在、抽屉和三个图标按钮的元素在、页面里没有"返回大厅"了），`BattleTabsTests` 在 node 里拿一个带记忆的假页面走 `app.js`（再开一扇窗口建在拷贝里、标签的类和内容、换窗口、关窗口、行上的 ×、缩放和手机布局、关标签页），`AnimationTests` 在 node 里走三个图标按钮和窗口关掉时的收尾；抽屉的悬停和钉住、页上的操作（点标签、标签上的 ×、行上的 ×、回放）碰真的元素，`tests/test_web_client_js.py` 管不到，在浏览器里走一遍。
- **启动冒烟**：`python run.py`、`python run.py --menu` 的 1、2、3，离屏 Qt 上都起得来；配置目录指到别处（`XDG_CONFIG_HOME`），看它没有往玩家自己的设置里写东西。

做的时候量到、以后容易再碰上的几件事：

- **回到大厅要在对战窗口的关闭事件里同步做。** Qt 在最后一个可见的顶层窗口关掉时结束应用：等关闭事件以后再 `show()`，大厅是回到一个已经在退出的应用里了。
- **对战窗口关掉时，还在连服务器的连接要中止**（`socket.abort()`）。对战窗口自己的收尾只结束已经连上的那一条；以前应用随窗口一起结束，现在大厅还在，那一条连接会没有人看着却登录上去。
- **样式表只要给一个控件写了任何字体属性，那个控件的字体就不再从根上继承**字族和字号，而是取应用程序的默认字体。所以大厅样式表的每条规则都带着 `QMainWindow#LobbyRoot`，前面另有一条只管大厅自己控件的基准规则（字体栈和 14 px）。
- **大厅显示之前，先让 `fit()` 说出屏幕是哪一种布局**（`page_ready` 里是 `open()`、`fit()`、`show_lobby()`，`fit()` 把布局告诉大厅的 `layout()`）：不然大厅主页那句提示在桌面尺寸的屏幕上写的是"上面"，等开过一扇窗口才改对。
- **页面上先于处理程序出现的控件，一开始要是 `disabled` 的**（`index.html` 里写好，`open()` 再放开）：浏览器里按钮看得见、点得动却没有人处理，这一次点击就丢了。
- **大厅的设置只在折或展的时候写。** 打开大厅时把记住的值摆出来，走的是只管排版的 `_fold_sidebar`（页面上的 `fold_sidebar`），不经 `set_collapsed`：经了它，`lobby.conf` 和页面本地存储里的那一项就在大厅一打开时写出来，谁也没折过（#50 起这样，2026-12-04 改掉）。
- **页面图标栏顶上的闪电（`#lb_rail`）靠 `hidden` 类开关**，`fold_sidebar` 折的时候摘掉、展的时候加回。样式表里折叠状态的那条规则压不过 `.hidden` 的 `!important`，没有人摘这个类，折叠后的图标栏就没有闪电（#56 漏了，2026-12-04 补上）。手机布局上折叠不算数，把闪电和折叠按钮都藏起来的那条规则要带 `#lobby`，才压得过折叠状态的那几条。
- **对战设置在矮而宽的屏幕上横向多滚**，是因为预置列表在那里不自己滚，最小宽度成了内容的最小宽度：`.preset-list` 要有 `min-width: 0`。
- **测试里的大厅**要传自己的设置文件：`LobbyWindow(settings=QSettings(…), setup_settings=QSettings(…))`，不传的对话框会把这一次的选择写进玩家自己的设置（ACCEPTANCE 5.7）。开局、开窗口的用例要登记收尾，不然进程退不出来。
- **窗口一开到页上就 `rearm()`，再 `_refresh_quick()` 一次。** 开始亮不亮按此刻的状态算（`can_submit()` 加上不在 `starting`），不靠上一次留下的样子；关掉最后一扇窗口时 `reload_settings()`（窗口里"再战"用的是模态的那一个对话框）并回到大厅自己的一页。2026-12-05 到 12-06 之间是打完的一局给下一局让位，没有这一步了。
- **一个 `paintEvent` 里只开一个 `QPainter`。** `NavItem` 的计数和 × 各开一次画，第二个在第一个还开着的时候构造，进程直接段错误（没有异常）。两样交给同一个画。
- **`show_window` 在"点的就是正开着的那一扇"时也要把页换过来。** 大厅在别的页上，点"我的对战"那一行：正开着的就是那一扇，只按"换了没有"早早返回，页却还在大厅上。桌面和网页都把"换窗口"和"把这一页显示出来"分成两步，后一步总是做。
- **网页上计数另起一个类。** 顶栏的徽章已经叫 `.lb-badge`，标签条的计数起先也叫这个名字，两套样式合在一起，顶栏的徽章被拽到页中间。现在是 `.lb-count`。
- **消息框里带 `default` 类的是有焦点的那一个**（问"投降吗"时是 No），不是第一个按钮：在浏览器里用脚本点 Yes，要按位置找。
- **页面上抽屉的处理要写成元素自己的属性**（`drawer.onmouseenter`，不用 `addEventListener`）。对战窗口的元素是页面的，一局接一局每开一扇窗口都重新赋值；监听器却跟着加它的那扇窗口留下来：第二局里鼠标离开抽屉，前一扇窗口的定时器把这一扇钉住的菜单收走了——页面里开过两扇窗口之后才出现，开第一局时看不出来。
- **用例里没有指针**：抽屉的悬停用 `QApplication.sendEvent(…, QEvent(Enter))` 模拟，并且发给抽屉自己和它的标签两处。真的指针来时 Qt 从指针底下那一层往上层层通知；只发给标签的话，抽屉自己的 `enterEvent` 不会来，菜单不展开。
- **用例里别让对战窗口去问设置**：`Client_UI(…, online=False)` 默认 `ask_setup=True`，一构造就弹真的设置对话框（写到玩家自己的设置那一处），离屏上它一直等着。要一扇不联网的窗口就传 `ask_setup=False`，或者像 `_offline_ui()` 那样换上替身。
