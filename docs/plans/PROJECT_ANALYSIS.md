# Pokémon Battle Env — 项目深度解析

> **状态（2027-01-01 注）：本文按写作当时的代码整理，不是现状。** 下文的模式表、预设队范围、测试数量与玩家一览都是旧的；现状见根 [`README.md`](../../README.md) 与 [`CLAUDE.md`](../../CLAUDE.md)（预置队伍 500 套、`tests/` 全量 2,200 余条、四种模式、玩家有 Smart/Genius/Net 等其后加入的实现；`main/` 目录已于重构阶段 6 拆为 `engine/`、`session/`、`app/`、`ui/`）。文中"当前"字样一律按写作时读。

本文档基于写作当时（2026-11 末）的仓库代码（`main/`、`lib/`、`data/`、`team/`）整理，描述架构、关键实现路径、数据流，并列出设计缺陷与可优化方向。

---

## 1. 项目定位与能力边界

- **定位**：第七世代（Gen7）规则下的 **6v6 双打式回合制对战环境**（实际对战为 **1v1 场上精灵**，队伍 6 只），覆盖 OU/UU 等分级中的大量机制（技能、特性、天气、场地、Mega、Z 招式等，详见 [`HISTORY.md`](../HISTORY.md) 里的更新日志）。
- **运行形态**：
  - **离线**：AI vs AI（`test`）、人 vs AI（`1p`）、双人本机双窗口（`2p`，需直接调用 `client.run_client_2p()` 等，见下文 `run.py` 问题）。
  - **在线**：`server.py`（PyQt5 + `QTcpServer`）+ `client.py`（`Client` + `Client_UI`），Redis 存用户与战报索引。
- **技术栈**：Python 3、PyQt5（GUI 与网络）、Redis、`werkzeug.security`（密码哈希）、自研战斗逻辑（`Env` + `Pokemon` + `Utils`）。

---

## 2. 目录与职责一览

| 路径 | 职责 |
|------|------|
| `run.py` | 交互式选择模式入口（与 README 描述存在偏差，见缺陷节）。 |
| `main/server.py` | TCP 服务端、匹配、鉴权、多对局管理、Redis 用户/日志、向客户端推送 `str(dict)` 消息。 |
| `main/client.py` | `QTcpSocket` 客户端、连接后发送 `$用户名$密码`、收发字节流。 |
| `main/client_ui.py` | 对战主界面：立绘、HP 条动画、日志、根据 `state` 刷新按钮与图标。 |
| `main/game.py` | **对局编排中心**：模式分支、`mainloop` 线程、回合与换人流程、组装 `get_state()`。 |
| `main/env.py` | 场地：双方 **side_condition**、**slot_condition**、天气/场地/伪天气、`step()` 回合末环境推进。 |
| `main/pokemon.py` | 单精灵状态机：能力值、HP、异常、volatile、出招、伤害与效果（体量很大，与 `data/`、`engine/queries.py` 深度耦合）。 |
| `main/utils.py` | 回合内逻辑：优先度、出手顺序、换人、技能效果主流程（`step_turn`、`check_switch` 等）。 |
| `main/player.py` | AI 玩家（`AlphaPlayer` / `BetaPlayer` / `RandomPlayer`）基类 `Player`。 |
| `main/ui_player.py` | `UI_Player` / `myPlayer`：与 GUI 协作，用 `set_action` + 轮询等待提交操作。 |
| `main/log.py` | `BattleLog`：结构化日志 → 文本、推送给客户端/终端。 |
| `engine/ids.py` | `Signal`、`ActionType`、名称、Z 石、保护类技能名等常量。 |
| `data/teams.py` | Showdown 风格队伍文本解析 → `Pokemon` 列表；`tid=0` 时随机 `1–27` 号预设队。 |
| `engine/queries.py` / `ai/legacy/tool.py` / `ai/legacy/tool2.py` | 伤害、属性、各类对战辅助函数。 |
| `data/moves.py` / `data/pokedex.py` | 技能图鉴与宝可梦图鉴数据（体量较大）。 |
| `team/` | 编号队伍文件（无扩展名数字文件等），供 `read_team` 读取。 |

---

## 3. 架构设计

### 3.1 逻辑分层（概念）

```
┌─────────────────────────────────────────────────────────┐
│  UI：Client_UI（离线直连 Game / 在线经 Client+Socket）   │
└───────────────────────────┬─────────────────────────────┘
                            │ action dict / state dict
┌───────────────────────────▼─────────────────────────────┐
│  Game：回合状态机、玩家线程、调用 Utils + Env.step       │
└───────────┬─────────────────────────────┬───────────────┘
            │                             │
┌───────────▼──────────┐     ┌───────────▼──────────────┐
│ Utils（回合解析）     │     │ Env（场地/天气/场地形）   │
└───────────┬──────────┘     └───────────┬──────────────┘
            │                             │
            └───────────┬─────────────────┘
                        ▼
                 Pokemon（个体战斗状态）
```

- **状态同步**：在线模式下，`Game.get_state(uid)` 构建 **完整我方信息 + 裁剪后的敌方信息**（隐藏未揭露的道具、满 PP 的未知技能等），与 `BattleLog` 文本一并 `str()` 后经 TCP 发送。
- **操作路径**：客户端按钮 → `Client.send_action` → 服务器 `read_client` → `eval(data)` → `Game.send_action` → `myPlayer.set_action` → `UI_Player` 的 `gen_action`/`gen_switch` 取出后交给 `Game.send`。

### 3.2 在线服务架构

- **传输**：TCP 流式；应用层用 **`^` 作为消息分隔符**（`client_ui.update_messages` 中 `split('^')`），并配合 `msg_buf` 处理半包。
- **鉴权**：首包格式 `$username$password`（三个分段由 `split('$')` 得到：`''`, `username`, `password`）。新用户则 `create_redis_user` 写入 Redis Hash `user:{id}`（`pwd` 为哈希、`win`/`total` 统计）。
- **匹配**：`Server.game_waiting` 保存“仅有一名玩家”的 `Game`；第二名进入时清空 `game_waiting`，两人进入同一 `game_id`。
- **断线**：`DISCONNECT` / `READY`；`remove_player_timeout` 在 START 状态下最多等待约 **120 秒** 重连（注释写 300s 与实现不一致），超时则 `Game.remove_player` → 可能 `force_end`。
- **战报持久化**：`game_end` 中 `INCR log_counter`，`SET log:{id}` 存全文，`RPUSH logs:{user_id}` 存日志 ID，并更新胜负统计。

### 3.3 离线架构

- `Game(mode='1p'|'2p'|'test')` 在本地 `add_player` AI + `myPlayer`，或通过 `game.set_client` 把 `Client` 与 `Game` 绑在同一进程，`Client.recv_msg` 直接调 `ui.send_log`，不经过网络。

---

## 4. 核心实现细节

### 4.1 `Game.mainloop`（`main/game.py`）

1. **等待两名玩家**（`while len(self.players) < 2`）。
2. 各 `player.start()` 启动 **各自线程**（`Player`/`UI_Player` 内 `Thread(target=mainloop)`）。
3. `status = START`，对每位玩家 `ui_init`（人类方初始化 UI 标记）。
4. 每只队 `set_team()` → `env.reset()` → 开局 **双方 Switch 信号** → 收集 2 个换人指令 → `utils.match_up`。
5. 主回合循环：`Signal.Move` → 收齐两动 → `utils.step_turn` → `env.step`；若有强制换人则 `Signal.Switch` 与 `check_switch` 分支。
6. 结束时若存在 `server`，调用 `server.game_end`；最后 `force_end()`，在线会 `remove_game`。

同步手段以 **`time.sleep` 轮询共享列表**（`self.moves` 长度、`self.switch_in_turn` 等）为主，而非 Queue/Event，属于“协作式多线程”风格。

### 4.2 人类操作：`myPlayer`（`main/ui_player.py`）

- `signal()` 在状态变更时调用 `game.update(pid, status)`，向 UI 推送 `action_required`（需要选招/换人时非空）。
- `gen_action` / `gen_switch` 在 `self.action is None` 时 **忙等** `sleep(0.1)`，直到 UI 调用 `set_action`。
- `check_valid_action` 失败时会 `game.force_end()`，对恶意或异常输入较“硬”。

### 4.3 `Game.get_state`（观测空间）

- **我方**：每只精灵的完整数值、技能 PP、`move_mask` / `z_mask`、能否换人、`vstatus` 等。
- **敌方**：血量以 **百分比** 暴露；技能仅在 PP 有消耗时显示具体招式，否则 `'unrevealed'`；道具在未揭露时为 `'unrevealed'`；特性依赖 `ability_revealed`。
- **环境**：天气、场地、双方 **完整** `slot_condition` / `side_condition`（若要做严格信息隐藏竞技规则，需单独审计）。

### 4.4 `Env`（`main/env.py`）

- 双方 **字典型** 场地层数/回合数；`step()` 统一递减护墙类、处理 Wish、天气与场地持续、伪天气等。
- `set_air_lock` 用计数处理多只请假王/特性交互（`air_lock` 加减）。

### 4.5 GUI（`main/client_ui.py`）

- 资源路径兼容 PyInstaller：`sys._MEIPASS` 与相对 `resource/`。
- **在线默认**连接 `115.236.153.177:47121`（`remote = True`），本地调试需改常量或改为配置。
- `update_messages`：以 `~` 开头为服务器文本提示；否则按 `^` 切分后用 **`eval` 还原 dict** 交给 `add_log`。
- HP 使用 `QVariantAnimation` 做渐变，KO 时有清理立绘与血条的逻辑（与 [`HISTORY.md`](../HISTORY.md) 里的历史 bug 修复相关）。

---

## 5. 数据与配置

- **队伍**：Showdown 导出风格；`read_team(tid=0)` 会在 `1–27` 随机选预设队文件（`team/` 下数字命名文件）。
- **图鉴与技能**：`data/pokedex.py`、`data/moves.py` 为大规模静态数据，与 Showdown 数据同源致谢见 README。
- **常量**：`engine/ids.py` 中 `names = ['Satoshi', 'BJK']` 为默认显示名；在线模式下 `myPlayer.set_game(..., name=client_key)` 会用 **用户名** 覆盖。

---

## 6. 并发与线程模型（小结）

- **Game.mainloop**：1 个线程。
- **每名 Player / UI_Player**：各 1 个 `mainloop` 线程。
- **Server**：`incomingConnection` 后对每个连接再起线程做 `verify_client`；断线处理再起线程 `remove_player_timeout`。
- **风险点**：多线程同时触碰 Qt 对象、Redis、`dict` 列表若无锁可能竞态（部分路径依赖 GIL + 单点写入习惯，非严格并发安全）。

---

## 7. 设计缺陷与可优化点

### 7.1 安全（高优先级）

1. **`eval` 解析网络与消息**（`server.py` `read_client`、`client_ui.py` `update_messages`）  
   - 任意连接者在认证后或可构造 payload 执行任意代码（视认证强弱而定）。  
   - **建议**：使用 `json.loads` / `ast.literal_eval`（仅限字面量）或 `msgpack` / protobuf 等明确 schema。

2. **明文密码传输**  
   - 首包即 `$user$password`，无 TLS。  
   - **建议**：TLS 套接字，或挑战-响应 / 令牌，且不在线上传明文密码。

3. **Redis 未鉴权假设**  
   - 默认 `localhost:6380`，若暴露到公网则风险极高。

### 7.2 正确性与一致性

1. **`Server.send_message(..., uid=None)`**（`main/server.py`）  
   - 注释掉的逻辑曾按 `game_id` 广播；当前 `uid is None` 时对 **`self.clients` 全体** 发送，易导致多房间串消息。服务器窗口“发送消息”也走此路径。  
   - **建议**：恢复“仅该 `game_id` 两名玩家”的语义，与注释一致。

2. **Redis 端口 UI**  
   - `ServerWindow` 中 `self.server.get_redis_port = self.redis_input.text()` **未用于** 构造 `redis.Redis(port=...)`，连接仍写死 `6380`。

3. **`remove_player_timeout` 与注释**  
   - 注释写 300s，循环为 `range(120)`，文档与体验不一致。

4. **`run.py` 与 README 不一致**  
   - `valid_modes = {'0':'test','1':'1p', '2':'ol'}`：选 `2` 进入 **在线** `run_client_online()`。  
   - README 中离线 **2p** 需在 `Game.py` 改 mode 或调用 `run_client_2p()`，**菜单未提供离线双人对战选项**；且分支里 `if game_mode == '2p'` 永远不会成立。

5. **`win_loss` 语义**（`game.py`）  
   - `if self.log.loser == self.players[0].name: win_loss[0] += 1 else win_loss[1] += 1` 实际累加的是 **“该索引玩家落败次数”**，变量名易误解为胜场。

6. **`game_end` 与终局**  
   - [`HISTORY.md`](../HISTORY.md) 的「ToFix」提到：对局结束后登录仍进入上一局等边界问题，需结合 `game_players` 清理与 `remove_game` 时机做状态机审查。

### 7.3 性能与可维护性

1. **忙等**  
   - 大量 `while ... time.sleep(0.01/0.1)`，CPU 空转与延迟不稳定。  
   - **建议**：`threading.Event`、`queue.Queue` 或 asyncio（若重写网络层）。

2. **协议**  
   - `str(dict)` 依赖 Python repr 风格，版本升级、键顺序、浮点精度均可能影响客户端解析；`^` 分隔与 `eval` 脆弱。  
   - **建议**：JSON + 长度前缀或换行分隔。

3. **代码重复**  
   - `Player` 与 `UI_Player` 大量重复字段与方法，长期分叉易产生不一致。可提取公共基类或组合。

4. **依赖与 API 过时**  
   - `redis.hmset` 在新版 redis-py 中已弃用，宜改为 `hset` 多字段。

5. **测试**  
   - 缺少自动化测试；复杂战斗规则回归依赖人工对战，建议对 `Utils` 关键路径加表驱动测试。

### 7.4 产品与运维

1. **硬编码公网 IP**（`client_ui.py`）不利于开源协作与环境切换。  
   - **建议**：环境变量、配置文件或启动参数。

2. **服务器与 Qt 同进程**  
   - 高负载或阻塞 Redis 时可能拖慢 UI；可考虑分离进程或使用专用网络线程 + 无 UI 服务端。

3. **日志与 `print`**  
   - 生产环境宜用 logging 级别控制，避免敏感信息（用户名、报文）刷屏。

---

## 8. 推荐阅读顺序（给维护者）

1. `engine/ids.py` → `main/game.py`（`mainloop` + `get_state`）  
2. `main/ui_player.py`（`myPlayer`）↔ `main/client_ui.py`（`update` / `add_log`）  
3. `main/utils.py` 中 `step_turn`、`check_switch`  
4. `main/pokemon.py` 与 `data/moves.py` 中具体机制时再按需深入  

---

*文档生成自代码阅读，若后续提交修改了行为，请以仓库为准并同步更新本节。*
