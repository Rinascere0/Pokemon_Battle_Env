# 界面与交互审查（UI / UX Review）

状态：**调研 + 第一批（P0）已实现，未提交**。结论基于读代码（`main/client_ui.py`、`main/client.py`、
`main/ui_player.py`、`main/team_selection.py`、`main/login_diag.py`、`main/game.py`、
`main/log.py`、`main/server.py`）和现行界面截图
[`assets/images/gui_cur.jpg`](../assets/images/gui_cur.jpg)。本机没有图形环境，
界面行为用 **offscreen Qt**（隔离 venv）验证；凡标注"读代码"的条目都还没有在真实界面里复现。
实施记录见文末"五"。

与已有文档的关系：架构和数据流见 [`PROJECT_ANALYSIS.md`](PROJECT_ANALYSIS.md)；
本文只谈界面与交互。涉及引擎/网络/回放的已知问题引用
[`PENDING_ISSUES.md`](../PENDING_ISSUES.md) 的编号，不重复立项。

## 一、现状概述

- 单窗口 `Client_UI`，固定 1130×720、绝对坐标摆控件（`setGeometry`），无布局管理器、
  无缩放/高 DPI 处理（`client_ui.py:840-841`）。
- 布局：左上战场（背景图 + 双方立绘 + HP 条 + 回合徽章 + 两侧队伍缩略图），
  右侧战斗日志，左下一列功能按钮（Connect/Forfeit/Rematch/Replay/Load），
  中下 2×2 招式按钮 + Mega/Z-Move 复选框，底部一排 6 个换人槽。
- 交互链路：按钮 → `Client.send_action` →（离线 `Game.send_action` / 在线 socket）→
  `myPlayer.set_action` → 玩家线程取出交给引擎；引擎每条日志经
  `Game.send_log` → `Client.recv_msg` → `add_signal`（跨线程队列信号）→
  `add_log` → `update(state)` 全量刷新界面。
- 节奏：引擎每条日志 `sleep(latency=0.2)`（`log.py:29,699`），回放固定 450ms/快照
  （`client_ui.py:602`）。`BattleLog.set_latency` 存在但**没有任何调用方**。
- 做得好、应保留的部分：HP 条补间动画及打断时的收尾处理（`_stop_hp_anim` /
  `_update_pivot_hp_bar`）、Forfeit 二次确认、回放自动保存、队伍解析预览与合法性校验、
  日志回合分隔线、招式按钮按属性着色、按钮启用完全由引擎 mask 驱动（保证不会交出非法动作）。

## 二、优化点（按优先级）

### P0 功能缺陷 / 开箱问题

1. **联机 Rematch 不清场，回放会串局。** `on_rematch_clicked` 的在线分支只发
   `__REMATCH__`，不调 `flush_ui`（`client_ui.py:466-471`；服务器 `handle_rematch`
   也不发清场消息）。后果：旧战斗日志残留在新日志上方；`_replay_snapshots` 跨两局累积；
   `_replay_auto_saved` 保持 `True` 使第二局结束**不再自动存回放**，而 Replay 按钮会把
   两局连在一起播。离线分支有 `flush_ui`，在线没有。读代码。
2. **Connect 按钮状态失真。** `toggle_connection` 在 `connectToHost`（异步）后立即
   `setText("Disconnect")`（`client_ui.py:643`）。连接失败只走 `handle_error` 发一条状态行
   （`client.py:76-77`），`disconnected` 不触发，按钮停留在 "Disconnect" 而实际未连接。
   缺 connecting / failed 态与重试入口。读代码。
3. **对局进行中可 Load 回放的竞态。** Load 的启用条件是 `ro or not self._replay_snapshots`
   （`client_ui.py:1455`）。开局 `flush_ui` 清空快照后到第一条日志之间、以及联机已连接但
   未开局的等待期，Load 是 enabled 的；此时加载回放后 live 对局仍会 `add_log`，把实时快照
   追加进已加载的回放列表并交错播放。读代码。
4. **引擎线程异常时界面永久等待。** 对局线程无异常兜底（待修 #73），界面停在按钮禁用态，
   无超时、无错误提示。UI 侧需要一个"对局异常结束"的检测与提示（依赖 #73 的修复）。
5. **开箱缺换人槽图标。** `icon_path = resource/icon/`（`client_ui.py:34`），但仓库里只有
   `resource/icon.zip`，本 checkout 没有 `icon/` 目录，README 也没写解压步骤；
   `setIcon(QIcon(...))` 静默失败，槽位无图标（截图里作者环境是解压过的）。
   建议 README 补步骤，或启动时自动解压/缺失时提示。
6. **随机队伍可能抽到解析失败的 `team/41`（待修 #4）。** 随机模式约 1/50 概率开局即崩，
   UI 无兜底提示（叠加 P0-4 表现为界面卡死）。

### P1 核心对局体验

7. **场地条件完全不可见。** `state['env']` 里有 `sidecond`/`slotcond`（隐形岩、撒菱、
   双墙、顺风、许愿等），但 UI 从不读它们；天气/场地也只藏在回合徽章的 tooltip 里
   （`env_to_tip`，`client_ui.py:1200-1218`）。这些是决策关键信息，建议在场地区域加
   双方各一行的持久化条件图标（含剩余回合），而不是靠悬停。
8. **能力等级 / 异常状态只藏在 tooltip。** pivot 的 `stat_lv`、`status`、`vstatus` 只在
   `pkm_to_tip` 悬停文本里。建议场上 caption 旁加 `+2 Atk`、`BRN`、`Sub` 等小徽章。
9. **没有"现在该做什么"的提示。** 需要换人时招式按钮被清空（`client_ui.py:1401-1404`），
   但没有文字告诉玩家"请选择换上的宝可梦"；联机时也没有"等待对方行动"的指示。
   建议加一条状态提示（可复用 `update_status`，但应从战斗日志里分离出来，见 P2-17）。
10. **无速度控制、回放控制薄弱。** 日志固定 0.2s/条、回放固定 450ms/快照，均不可调；
    回放只有 Replay/Stop，没有暂停/继续、进度条、倍速、按回合跳转。Stop 会直接重建整份
    日志跳到结尾，语义更接近"取消"而非"暂停"。建议 UI 暴露 `set_latency`（1x/2x/4x/即时）
    并给回放加进度与暂停。
11. **队伍对话框缺常用入口。** 只有 文件/预置/随机 三种模式（`team_selection.py:76-78`），
    没有"粘贴 Showdown 文本"（社区最常用）；预置预览只列名字（`_show_parse_preview`，
    `team_selection.py:189-195`），看不到招式/道具/努力值；不记住上次选择，每次 Rematch
    都从头选。建议加粘贴页、完整预览、记忆上次选择。
12. **AI 难度没有界面入口。** `AI_LEVEL` 是代码常量（`game.py:36`），换对手强度要改代码。
    建议开局/Rematch 对话框加难度下拉（genius/smart/alpha/beta/random）。
13. **名字截断。** 场上 caption 固定 150px，"Landorus-Therian ♂ Lv.100" 被截成
    "Landorus-Therian L"（截图可见；`client_ui.py:907,934`）；换人槽 `name[:10]`
    （`client_ui.py:1465`）。建议自适应宽度或省略号 + tooltip 全名。
14. **登录校验在对话框关闭之后。** 用户名空/端口非法是先 `accept` 再弹 warning
    （`client_ui.py:621-632`），用户得重开对话框重填。建议在 `LoginDialog` 内 accept 前校验。
15. **窗口位置/尺寸不友好。** `setFixedSize(1130,720)` + `move(300,300)`
    （`client_ui.py:840-841`）：1366×768 笔记本上窗口底部出屏；无布局管理器、无高 DPI
    缩放属性。建议至少屏幕居中 + 允许缩放，长期布局化。

### P2 打磨 / 性能 / 工程

16. **每条日志全量重建界面，重复解码图片。** `update()` 每 0.2s 被调一次，每次从磁盘
    解码 12 张 GIF（`client_ui.py:1466,1476`）+ 6 个 QIcon + 重算 faint 透明合成
    （`get_faint_pkm_mini`）+ 重建全部 stylesheet/tooltip。建议缓存 name→QPixmap
    （含 faint 变体）、按 state diff 增量刷新。
17. **`log.txt` 无限追加、路径相对 CWD。** 每条日志写盘（`client_ui.py:1633-1634`），
    文件无上限、位置随启动目录变；系统消息（`[Status]`）也混进战斗日志。
    建议去掉或改可选/rotating，并把系统消息分离到状态栏。
18. **招式按钮信息/操作不足。** 无对当前对方 pivot 的属性克制倍率提示、无低 PP 告警色、
    无键盘快捷键（1-4 选招、换人键）。tooltip 已有 type/category/power/accuracy，可再加克制。
19. **语言混杂。** 按钮/日志英文，对话框中文（LoginDialog/TeamSelectionDialog/部分
    QMessageBox）。建议统一或可配置。
20. **对方精确 HP% 直接显示。** `get_state` 给对方 `round(hp_perc,2)`（`game.py:450`），
    UI 再显示两位小数百分比。与原作"对方只有血条"的信息规则不同；作为模拟器可保留，
    但建议做成可选"隐藏对方精确血量"以贴近实战训练。属设计取舍，非 bug。
21. **可访问性。** HP  zone 仅绿/黄/红区分（色盲不友好，百分比文字部分缓解）；禁用招式
    文字 alpha 0.28 对比度过低；无键盘导航。
22. **`update()` 覆盖 `QWidget.update`。** `client_ui.py:1189` 的 `def update(self, state, ...)`
    遮蔽了 Qt 的 repaint 入口，属潜在隐患；建议改名 `refresh_state`。
23. **`env_to_tip` 小 bug。** 算了 `pd_name` 却仍拼原始 key（`client_ui.py:1213-1214`），
    pseudo-weather 显示不友好名。读代码。
24. **调试 print 散落。** `client_ui.py:32,776,1676`、`ui_player.py:138`（'actrion' 拼写）。
    建议清理或接 logging。

## 三、与待修清单的边界

以下不在本文立项，引用现有编号：#16/#71（`get_state` 旧能力值与引用泄漏，影响 UI 显示
正确性）、#72（网络字符串 `eval`，`client_ui.py:781,783`）、#73（口令明文 + 线程无兜底）、
#74（回放 pickle 无版本号、可执行恶意对象）、#4（team/41）、#18（16 个精灵动图缺失）。
本文 P0-4/P0-6 是它们在界面侧的表现，修复时应联动。

## 四、建议的下一步

- ~~先修 P0-1/2/3（都是界面状态机的小改动，L1，各带回归测试），并补 P0-5 的 README/自动解压。~~
  **已完成，见"五"。**
- P1-7/8/9（信息呈现）是一组相关的界面增强，建议合为一个 L2 改动统一验收。
- P1-10（速度/回放控制）与 P2-16（缓存/增量刷新）触及刷新链路，按 L2/L3 录基线比对。
- 其余 P2 可随各自改动顺带做，不单独开轮。
- 任何实现轮开始前先按 [`ACCEPTANCE.md`](../agent_docs/ACCEPTANCE.md) 定级并录基线。

## 五、本轮实施记录（P0 第一批，未提交）

改动只在界面层与 README，不碰引擎/观测/动作格式，故对局过程与结果不变（引擎测试兜底）。

- **P0-1 联机 Rematch 清场**：`on_rematch_clicked` 在线分支补 `log.clear()` + `flush_ui()`
  （`main/client_ui.py`），消除旧日志残留、快照跨局累积、第二局不自动存回放。
- **P0-2 Connect 三态**：`toggle_connection` 发起连接后置 `Connecting...` 并禁用按钮；
  新增 `_on_socket_connected` / `_on_socket_error`，`onDisconnect` 恢复可用，
  信号在 `__init__` 接好。失败/断开后按钮回到 `Connect`。
- **P0-3 Load 竞态**：新增 `_battle_started` / `_battle_over` 标记（`update` 里维护、
  `flush_ui` 复位）与 `_load_replay_allowed()`；Load 的启用与 `on_load_replay_clicked`
  入口都走它，live 对局进行中拒绝加载。
- **P0-5 图标开箱**：新增 `_ensure_icon_dir()`，首启自动把 `resource/icon.zip` 解到
  `resource/icon/`（带 zip-slip 防护、缺 zip 容忍）；`init_ui` 调用；README 补说明。
  **资源保留在本仓库**（自包含、离线可跑），不外链到其它项目，理由见汇报。

验证（隔离 venv + `QT_QPA_PLATFORM=offscreen`，本机无显示环境）：
- 新增 `tests/test_ui_client.py` 6 用例：改动前基线 3 断言失败 + 3 缺 API 错误，改动后全过。
- 引擎快测 `test_engine_moves/abilities/mold_breaker` 57 用例全过（无 collateral 回归）。
- 未做：真实显示环境下的目视/手感验收；P1/P2 未动。
- P0 已提交：`3981e89`（修复）+ `fbceb9e`（更新日志）。

## 六、素材分离（submodule，未提交）

按用户选定：**独立素材仓库 + 钉住 tag 的 submodule**；**历史暂不重写**。
命名：项目全称 `Pokemon_Battle_Env`，文档简称 **PBE**；素材仓库名 `PBE_assets`。

- 新建 sibling 仓库 `PBE_assets`（本地），迁入 `pkm/`（167M）、`icon.zip`、`bg.png`，首提交打 tag `v1.0.0`。
- 本仓库删除上述 tracked 路径（2296 个删除），`resource/assets` 挂 submodule 钉 `v1.0.0`；
  仅 `resource/avatar.png`（程序图标）留在本仓库。
- `client_ui` 新增 `assets_root`；`pkm_path`、bg、icon.zip 改指 submodule；icon 解压缓存仍在
  `resource/icon`（submodule 外，保持 submodule 干净）；缺素材时日志给明确提示而非静默空白。
- 验证：offscreen 6 用例 + 引擎 57 用例全过；smoke 确认 abra / back / bg / icon.zip / avatar 均从新路径加载成功。
- 注意：`.gitmodules` 的 url 目前是本地绝对路径（`/home/.../PBE_assets`），仅供本机；对外分享前
  需把素材仓库推到远端并改 url。历史未重写，旧 clone 仍含 167M blob（按决定接受）；需要小 clone
  时用 partial / shallow clone 缓解。