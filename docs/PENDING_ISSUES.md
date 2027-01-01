# 待修问题

已经发现、能复现、但还没有修的问题。修掉一条，就把它挪到 [`CHANGELOG.md`](CHANGELOG.md)。

每条写症状、位置、游戏（第七世代）里的规则、影响和验证方法；2026-12-02 起新记的条目还写级别（P0–P3）和来源，格式见 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 第 6 节。标注"验证"的结论都是 2026-11-29 在提交 `6a42c17` 的引擎上跑出来的，固定随机数用的是 `tests/test_engine_mold_breaker.py` 里的 `_Pinned`。2026-12-03（架构重构阶段 2g）起，原来写在 `Pokemon` 上、作用于一只宝可梦的方法（`damage`、`heal`、`add_status`、`add_vstate`、`end_turn`、`reset`、`use_item` 等）是 `engine/mon.py` 的函数，位置按现在的写；更早的条目里说的`Pokemon.某方法`、`self.某属性` 指的就是它们（`self` 是那只宝可梦 `pkm`）。同日（阶段 2h）起，`calc_dmg`、`check_useful`、`check_prior` 和 `calc_stat` 向对局问的事（威力、各项倍数、击中要害、命中、能不能打到、出手先后、能力值）在 `engine/queries.py`，这几条规则只留对对局做的事：条目里说伤害公式、命中和免疫、能力值的，位置写的是 `engine/queries.py` 的函数（`damage`、`accuracy`、`always_hits`、`stat_values`）。

第 1–18 条是这一轮修复过程中亲自复现的问题。第 19 条起是 2026-11-29 晚整体验证时补进来的：同一个引擎（`6a42c17`），规则对照过 Pokémon Showdown 的实现（npm 包 `@pkmn/sim` 0.11.0）和神奇宝贝百科，标注"验证"的同样是跑出来的，只是固定随机数换成了另一个替身，脚本不在仓库里。写"读代码"的是只看了代码、没有实际跑出来的。第 12 条复核后撤销。第 76、77 条是之后整理文档、用旧 AI 跑对局时顺带发现的，不属于整体验证。第 78、79 条是 2026-11-29 晚整理代理规则时顺带发现的。第 82–88 条是 2026-11-30、12-01 导入 Ubers、UU 队伍时发现的：标"验证"的同样跑过，日期写在各条里（第 82、84–88 条还写了引擎提交），脚本也不在仓库里。第 97–102 条是 2026-12-02 把对战设置移植到网页、给网页加手机布局时顺带发现的，各条里写了日期。这份清单不代表引擎的全部问题。

## 总览

「预置队伍里」一列，以及各条「影响」里说的套数，统计的是 2026-11-30 之前就有的 51 套预置队伍（001–051 号）。之后加入的预置队伍没有逐条核对，新队伍带不带这些问题以实际为准。第 82–88 条、第 90 条和第 103 条是例外：它们统计的是发现当时的全部预置队伍，各条里写了总数。第 174–193 条、第 195–198 条也是例外：它们统计的是 2026-12-11 的全部 500 套预置队伍（用项目自己的队伍解析 `data/teams.py` 逐套数的，一套队伍里带几次都算一套），各条里写了套数；第 199 条统计的是 2026-12-12 的全部 500 套，办法相同。

| 编号 | 问题 | 类别 | 预置队伍里 |
|------|------|------|------------|
| 12 | 对方换人的那一回合 Protect 失败（复核后撤销：符合规则，见该条） | 已撤销 | — |
| 15 | Smart AI 不按回合数判断对方的锁定何时结束 | AI | — |
| 18 | 16 个精灵的动态图仍然缺失 | 资源 | — |
| 67 | AI 对"对方刚上场"的判断和引擎不一致 | AI | — |
| 68 | Smart AI 的估值函数会消耗克隆体上的道具 | AI | — |
| 69 | 模拟里的引擎异常被吞掉，而且对局里不上报 | AI | — |
| 70 | Smart AI 没有把挣扎算进对方的行动 | AI | — |
| 73 | 口令明文传输 | 接口 | 联机模式 |
| 76 | 旧的 BetaPlayer 在约四成的随机对局里崩在自己的代码里 | AI | 对 14、49、51 号连首发都选不出 |
| 80 | 中止对局的采集汇总可能误报标签与动作轨迹不对齐 | 工程 | 已复现于多组队伍 |
| 81 | Smart 教师采集的长进程池可能停滞 | 工程 | 多组队伍，根因未定位 |
| 87 | 外观形态的名字读不进来（Florges-White 这类） | 资源 | 无（430 号导入时改写） |
| 89 | 联机时服务器不按分级配对，先到先配 | 工程 | —（联机的队伍由玩家自己选） |
| 90 | 预置队伍的分级跟着队伍集走，不是按禁用表：71 套带着所在分级禁用的宝可梦 | 资源 | 71 套（OU 42，UU 29） |
| 93 | 网页客户端是明文的 HTTP，服务器不检查 Host | 接口 | —（网页客户端） |
| 94 | 网页上没有观战，也没有棋谱列表 | 工程 | —（网页客户端） |
| 96 | 联机服务器有过一次两分钟不接受连接（只见到一次，没有复现） | 工程 | —（联机） |
| 97 | 高不过 560 的窗口里，网页对战设置悬停出来的配置浮层盖住旁边的卡片 | 工程 | —（网页客户端） |
| 98 | `icon.zip` 里 47 个条目不是图片：这些宝可梦在对战窗口的换人位上没有小头像 | 资源 | 无 |
| 99 | 九个名字的点、撇号、冒号和 é 留在键里，找不到自己的小头像 | 资源 | 无 |
| 100 | Gastrodon-East 在对战窗口的换人位上不退回 Gastrodon 的小头像 | 资源 | 2 套 |
| 111 | 座位的换人校验在两处和训练环境的掩码不一致：最后一只在场时收下换回它自己的动作，一只都不剩时收任何位置 | 接口 | — |
| 115 | `tests/test_web_server.py` 跑完留下没关的文件和连接（三条 `ResourceWarning`） | 工程 | — |
| 116 | 旧 AI 给招式评分时不看命中率：三成命中的招和必中的招一个价 | AI | 472 套（按 500 套数，带命中率不到 100 % 的攻击招式的） |
| 117 | 旧 AI 把一击必杀的招按对方整条 HP 评分，不看它只有三成命中 | AI | 无（按 500 套数） |
| 118 | 对战窗口在一方输了、对局还没发 End 的时候就放开 Replay 和 Rematch：开着动画时最后一个节拍还在放就能点 | 工程 | — |
| 120 | `tests/test_ui_lobby.py` 的"两个大厅在服务器上相遇"那条用例偶发失败：`[7, 5] != [6, 6]` | 工程 | — |
| 121 | 全量测试跑完之后进程偶尔不自己退出（三遍里见到一遍） | 工程 | — |
| 122 | 先读 AI 的第二眼给换不了的一方可换人：被磁力抓着的宝可梦照样换下去 | AI | 带 Magnet Pull 的队伍里会见（十局里 1,418 次） |
| 123 | 策略 AI 往假设对局的引擎对象上写自己的记号：引擎的 `clone()` 复制一个假设对局贵三倍 | 工程 | 只影响用时 |
| 128 | 对方使用没有 `OppMove:` 版本的招式时，贴着一只宝可梦的特效上下也翻了（脚下的一团火到了头顶），方向类的图片是左右镜像、不是转过去 | 界面 | — |
| 129 | 贴着宝可梦的特效离它的距离不跟着场地缩放：只在一身上的片段保持像素数（手机上散得开），两只的片段按两个站位之间的线段缩放 | 界面 | — |
| 130 | `tests/test_equivalence.py` 的"引擎崩溃"那条用例按对象的地址计数，全量里偶发失败（一遍里见到一次） | 工程 | — |
| 133 | 两条用例每跑一遍都往仓库的 `replays/` 里写回放文件：大厅的联机用例两个（两边对战窗口各存一份），网页的动画回放用例一个 | 工程 | — |
| 136 | 座位自己一方的随机时长也给了它：我方的睡眠回合、混乱和缠住的计数、替身的血量、还没发生的畏缩 | 接口 | — |
| 139 | Frisk 看出了什么、Incinerate 烧掉了什么，战报和观察都不说；被 Magician、Pickpocket 拿走道具的一方在观察里仍是"未知" | 接口 | — |
| 141 | 桌面的对战窗口在第一个状态到来以前底部六个换人位是白块（没有人给它们样式）；网页上是深色的 | 工程 | — |
| 142 | Gastrodon-East 在对战窗口的场地上没有图，场地两边的缩略图列里也是空的：形态没有自己的精灵图文件，对战窗口不退回物种的那一份（网页的控制台里是 404） | 资源 | 1 套（041）；之后加入的预置队伍里另有 093 |
| 144 | Burn Up 用掉火属性以后战报里没有这一句：引擎报的 `remove_type` 事件在日志里没有对应的措辞，写好了的那一支因为重复的 `add_type` 永远走不到 | 界面 | 无（502 个队伍文件里没有带 Burn Up 的） |
| 146 | 页面上窗口不到 326 宽的手机（320×568）轮到出招时，顶上那句提示放不进它的框：最后一个字母被截掉 | 界面 | — |
| 152 | 开着动画时桌面窗口的回合数、异常标记和 HP 要等下一条消息才更新；页面当场更新 | 界面 | — |
| 153 | 倒下那一下的 HP 条被同一节拍里后面的提示点冲掉，场上留着 `0.0%`（两头都有，Speed 4× 下偶发） | 界面 | — |
| 154 | 联机服务器停在一场刚认输的对局上时，对局的线程（4e 起是会话的线程）在 `game_end` 里 `KeyError` | 工程 | — |
| 155 | 桌面的联机窗口在第一条消息到来以前不显示 Waiting for a match…（页面显示） | 界面 | — |
| 157 | 交答顺序影响结算顺序，确定性依赖线程调度：同样队伍、种子和动作，答案到达的先后变了，首发的先后和同速时谁先出手就变 | 工程 | — |
| 158 | 连打几局时，第二局起选首发那一问的状态里回合数是上一局打到的（会话两局之间不把 `Round` 归零；4e 之前是 `Game.mainloop`） | 工程 | — |
| 165 | `app/web_server.py` 说它只用标准库，导入它却要有 PyQt5 | 工程 | — |
| 163 | 联机：一个人在等对手的时候离开，之后来的两个客户端被放进两局，各等各的，碰不上 | 接口 | —（联机） |
| 167 | 联机：对局刚结束时有客户端断开，这一局第二个座位的战绩没有记进 Redis（会话的线程在 `game_end` 里 `KeyError`） | 接口 | — |
| 170 | 联机：回到已结束的对局的页面，在网关说出这是哪一局之前点的重赛被丢掉（机器很忙时偶发；一条全套用例因此不稳定） | 接口 | — |
| 172 | 登录对话框的辅助函数在定时器的槽里断言：对话框没有来的时候进程中止，这一轮其余用例的汇总也没了（已知的诱因 #99 修了） | 工程 | — |
| 173 | 价值头和策略一起训到底：留出对局上的误差在第 1 个 epoch 最低、之后个个 epoch 都更高，留下的那个价值头不比恒猜 0 好 | AI | — |
| 198 | 一只宝可梦写了五个招式：多出来的那几行悄悄丢掉，检查说合法，打的时候只有前四个 | 接口 | 无（3000 只都是四个招式） |
| 202 | 仓库外 `158a40f/stage4/` 的 `ui-animate` / `pve-animate` 历史基线因 PR #125 新增 `beat.cues` 报差异（`tests/test_session.py` 已在 PR #133 修复） | 工程 | — |
| 204 | 320 宽的手机竖屏上，开局那句 "Choose a Pokémon to send out" 伸出窗口右缘 14 像素 | 工程 | —（网页客户端） |
| 206 | 精灵的落脚线没有铺到的三处：桌面原版开/关动画、桌面开主题、横屏关动画，矮宝可梦仍悬在半空 | 工程 | —（网页客户端） |
| 207 | 桌面上关掉 Animate 时，场地的房间中间还是原版自己那张场地图，场景只剩四周一圈 | 工程 | —（网页客户端） |
| 208 | 原版主题 1920×720 开着沙暴时见过一条极淡的竖缝（只见一次，没有复现，根因没有查） | 工程 | —（网页客户端） |
| 209 | 余烬主题的桌面上，场地为 "Moves" 标题让位以后小了一圈（1672×941 上缩放 1.281 → 1.21）：这个代价要不要接受 | 工程 | —（网页客户端） |

## 一、会崩溃的（对局直接中断）

> 阶段 5 规则修复 R0（2026-12-13，PR #127）已关闭本节全部 9 条崩溃条目（原 #1、#19–#23、#26、#174 已移入 [`CHANGELOG.md`](CHANGELOG.md)，原 #3 除零已止住并移至下方“二、规则错误”等待 R7 补齐官方体重）。本节仅余 #24（一用就崩的部分已在 #17 修掉，余下两回合后结算归 R6）。

## 二、规则错误

### 12. 对方换人的那一回合 Protect 失败（复核后撤销：符合规则，见该条）

- 原记录：我方换人、对方用 Protect（哪怕是第一次用），提示 "But it failed!"。当时认为与规则不符。
- 复核：这个行为符合规则。守住这类招式只在"本回合还有别的宝可梦要行动"时才成功。单打里对方主动换人，换人先结算，守住的使用者就是本回合最后一个行动的，所以失败。神奇宝贝百科"守住"页写的是"如果在本回合使用者最后行动，则招式会失败"；Pokémon Showdown 的实现（`@pkmn/sim` 0.11.0，`data/moves.js` 的 protect）是 `return !!this.queue.willAct() && this.runEvent('StallMove', pokemon)`。
- 结论：不用修，Smart AI 的建模是对的。引擎只处理了"对方换人"这一种情形，是简化，不是错误。

#### 状态与回合流程

#### 伤害与数值

#### 特性与道具

## 三、AI

### 107. 用 U-turn 的宝可梦自己的逃出包带被对方的追打触发时，这一回合它这一方换两次

- 症状：带着逃出包带的宝可梦用 U-turn（Volt Switch 同），对方后手的追打（Pursuit）打中它、触发了逃出包带：逃出包带把它换下场，替补上来之后 U-turn 自己的换人又把替补换下去，这一方一回合连换两次。
- 位置：`engine/turn.py` 的 `TurnFlow`：追打后面那一处换人算作 U-turn 使用者自己的（`UsersOwn`），和逃出包带的那一处各问一次。
- 规则：没有核实到。神奇宝贝百科（英文版）的 U-turn 和逃出包带条目只写了另一种情形：U-turn、Volt Switch 打中带逃出包带的一方并触发它时，出招的一方不换——这一种引擎是对的。出招的一方自己带着逃出包带、又被对方的招触发时换几次，没有查到依据。
- 影响：带逃出包带又会 U-turn、Volt Switch 的宝可梦，碰上后手用它打一番的对手。2026-12-01 的 500 套预置队伍里带逃出包带的有 3 套。
- 验证：2026-12-02 在架构重构的分支 `refactor/emergency-exit-request` 上用探针看过（Crobat 带逃出包带用 U-turn，对面 Golisopod 带生命宝珠、血量刚好在一半之上，用追打）：战报是逃出包带、换人，接着又一次换人。架构重构阶段 2c 的变异检查里撤销这一处归属的那一项，在录下来的对局里没有可观察的效果。核实规则之前没有动。

### 76. 旧的 BetaPlayer 在约四成的随机对局里崩在自己的代码里

- 症状：`AlphaPlayer` 对 `BetaPlayer`，随机预置队伍，两批共 1200 局。`BetaPlayer` 一侧有 463 局（38.6%，两批分别是 37.2% 和 40.0%）抛异常，对局中止。同一个 1200 局里 `AlphaPlayer` 一侧一次都没崩；另有 3 局因为有 AI 交出了非法动作被中止（旧 AI 被锁招时选了被屏蔽的招式，2026-11-30 已修复），1 局是引擎自己的异常。一局只记第一个异常，所以下表每种的比例都是下限。

| 占 1200 局 | 什么时候 | 报错和位置 | 复现用的种子和队伍 |
|---|---|---|---|
| 241 局（20.1%） | 轮到它选换上谁时，对方场上是一只已经倒下的宝可梦：双方在同一回合各有宝可梦倒下（比如对方用自爆），或者它的 U-turn / Volt Switch 打倒了对方。对方还没选出替补，观测里对方在场的那只 HP 是 0 | `ZeroDivisionError`。`ai/legacy/tool2.py` 的 `find_threaten_move`，`perc = dmg / target['hp']` | `80521324`，4,38 |
| 88 局（7.3%） | 找不到合适的队员时，`find_best_counter` / `find_best_check` 交回占位值 `{'name': None}`，还给它一个极小的权重（千万分之一或百万分之一）。它只剩最后一只、别的候选权重也很小时，占位值就被抽中 | 选招时 `find_move_id` 返回 `None`：多数在 `masks['z'][None]` 处抛 `TypeError`；能 Mega 时交出招式编号是 `None` 的动作，在 `check_valid_action` 里抛 `TypeError`。选替补时在 `find_best_switch` 末尾的 `action['id']` 抛 `KeyError` | `634621275`，2,28；`303516320`，47,30 |
| 48 局（4.0%） | 对方队伍里有 Salazzle 或 Aegislash（预置队伍 14、51），选首发时就崩 | `KeyError`。`get_moveset` 的 `Moveset[name]`：使用率统计 `data/moveset.py` 里没有这两种 | `14939938`，14,43 |
| 46 局（3.8%） | 对方场上的宝可梦还活着，但 HP 不到最大值的 0.5%（比如靠气势披带剩下 1 点）。`Game.get_state` 给对方的 `hp_perc` 是 `round(pkm.HP / pkm.maxHP, 2)`，1/304 四舍五入成 0，`calc_stats` 据此把对方的 HP 算成 0 | `ZeroDivisionError`，和第一行是同一句 | `135520872`，9,37 |
| 40 局（3.3%） | 对方队伍里有百变怪（预置队伍 49），选首发时就崩 | `KeyError: 'Hardy'`。`gen_stats` 的 `Nature[nature]`：统计里百变怪的性格写的是 Hardy，`engine/ids.py` 的性格表里只有 20 种非中性性格 | `573258819`，49,40 |

- 影响：只影响 `AI_LEVEL = 'beta'` 和基准里的 `BetaPlayer`。50 套能用的预置队伍里，它对 3 套连首发都选不出来。对局线程没有异常兜底（第 73 条），按同样的机理，界面上选 beta 的对局会卡住，没有在界面里复现。2026-12-01 复核：500 套预置队伍里有 363 套至少带一只使用率统计里没有的物种（ubers 238 套、UU 110 套每套都有，OU 8 套，原有 7 套），对方是这些队伍时它选首发就崩在 `get_moveset`：`python ai/arena.py --a BetaPlayer --b RandomPlayer --game-seed 20261201 --teams 1,393 --games 1 --workers 1` 报 `KeyError: 'froslass'`，`--teams 393,392` 报 `KeyError: 'azelf'`。也就是说随机抽预置队伍时，beta 一方现在大多数对局一开始就崩。2026-12-04 再核（PR #58，按 Beta 出招时自己的查法 `get_moveset`，每套各打一局）：是 355 套——能 Mega 进化的物种它查的是 Mega 形态那一条，统计里有，所以 OU 少 7 套、Ubers 少 1 套；另有一套（49 号，百变怪）它崩在 `Nature['Hardy']`（上表第五行）。合计 356 套它选不出首发，其余 144 套（OU 143、Ubers 1）过得去第一问。
- 建议：选替补时对方已经倒下，就不做对位计算；`hp_perc` 不要四舍五入成 0；找不到候选时不要交回占位值；`get_moveset` 查不到时退回通用配招，`ai/smart_ai/knowledge.py` 里有现成的。另一个选择是不再维护它，从 `AI_LEVEL` 的选项里拿掉。
- 验证：复现用 `python ai/arena.py --a AlphaPlayer --b BetaPlayer --game-seed <种子> --teams <队伍> --workers 1`。1200 局由仓库外的脚本逐局调用 `play_one`，按报错位置分类，队伍和种子用固定随机数 20261129 和 7 抽。第一、四行在出错的那次调用上看过对方的 `alive` 和 `hp_perc`；第二行看过它抽签时的候选和权重；第三、五行用 `get_moveset` 把预置队伍的 59 种逐个查了一遍。

### 116. 旧 AI 给招式评分时不看命中率：三成命中的招和必中的招一个价

- 症状：`AlphaPlayer`、`BetaPlayer` 给一招打分只看伤害，不乘命中率。把 Thunderbolt 的 `accuracy` 改成 30，评分一个数都不变。
- 位置：`ai/legacy/tool.py`、`ai/legacy/tool2.py` 的 `calc_dmg`：答案是 `queries.damage` 的 `fixed`，或者 `before * stab * type_buff * other`，没有命中这一项；策略（`find_best_action`、`find_best_switch`）里也没有读 `accuracy`。
- 规则：—（AI 的强弱，不是引擎的规则）。
- 影响：`AI_LEVEL` 是 `alpha`、`beta` 的对局和基准里，Stone Edge、Fire Blast、Thunder、Focus Blast、Hydro Pump 这类招和同威力的必中招一样受青睐；一击必杀的招也一样（第 117 条）。500 套预置队伍里 472 套带着命中率不到 100 % 的攻击招式（Stone Edge 193 套、Precipice Blades 178 套、Draco Meteor 93 套）。
- 连带：第 117 条。
- 建议：评分乘上 `queries.accuracy`（它算了命中率的能力等级、天气、道具和特性，必中的招答 None）。这是策略的改动，两个 AI 的决策都会变，要单独声明差异、单独比对。
- 验证：仓库根目录下贴进 `python -c` 的几行（`tests.test_old_ai_queries.py` 的种子对局里第一个出招点，Kartana 对 Heatran），打出两个相同的数。2026-12-04 在 PR #58 的树上打出 `48.94516129032258 48.94516129032258`：

  ```python
  import tests.test_old_ai_queries as Q
  from data.moves import Moves
  from lib import tool
  s = next(e['state'] for e in Q.states() if e['kind'] == 'action')
  m, f = s['my_team']['pkms'][s['my_team']['pivot']], s['foe_team']['pkms'][s['foe_team']['pivot']]
  print(tool.calc_dmg(m, f, Moves['thunderbolt'], s['env']), tool.calc_dmg(m, f, dict(Moves['thunderbolt'], accuracy=30), s['env']))
  ```

- 级别：P2。
- 来源：历史遗留。2026-12-04 做阶段 3 的"旧 AI 的评分改问引擎的查询"（PR #58）时确认：方案里的"命中"指够不够得着，要不要称量命中率留给用户定。

### 117. 旧 AI 把一击必杀的招按对方整条 HP 评分，不看它只有三成命中

- 症状：Fissure、Horn Drill、Guillotine、Sheer Cold 这四招，`AlphaPlayer`、`BetaPlayer` 的评分是对方估计的整条 HP；只要够得着，就和打出同样伤害的必中招一个价，抽签时照样被抽中。
- 位置：`engine/queries.py` 的 `fixed_damage`（`'ohko' in move` 时答 `target.HP`，这是引擎的规则，没有错）；`ai/legacy/tool.py`、`ai/legacy/tool2.py` 的 `calc_dmg` 直接取 `queries.damage` 的 `fixed`。
- 规则：一击必杀的招命中率是 30 %（数据里就是 30）；对等级比自己高的目标无效；Sheer Cold 对冰属性无效。后两条引擎里没有见到分支（`grep -n ohko` 只有两处：上面那个函数和 `main/utils.py` 里 Anticipation 的一处）——读代码所见，没有跑过，没有核实，记在这里。
- 影响：只影响带这四招的队伍。500 套预置队伍里一套都没有；自定义队伍里有，`AI_LEVEL` 是 `alpha`、`beta` 的对局就会看到。2026-12-04 之前这四招按威力 0 的公式评，只有个位数（同一个局面是 8.0），从来选不中；现在会了。这是 PR #58 事先声明的差异（`tests/test_old_ai_queries.py` 的 `DECLARED`，`fixed`）。
- 连带：第 116 条。评分乘上命中率，这一条跟着好。
- 建议：随第 116 条一起改；或者只对一击必杀的招按期望算（三成的整条 HP）。
- 验证：同第 116 条的几行，最后一句换成下面这句，打出"对方的整条估计 HP、同一个数、够得着"。2026-12-04 在 PR #58 的树上打出 `323.0 323 True`（改动前的树上同一个局面打出 `8.0 323`）：

  ```python
  print(tool.calc_dmg(m, f, Moves['fissure'], s['env']), tool.gen_stats(f)['hp'], tool.check_useful(m, f, Moves['fissure'], s['env']))
  ```

- 级别：P2。
- 来源：PR #58（阶段 3，旧 AI 的评分改问引擎的查询）引入，事先声明的差异；第 116 条是它显现出来的原因。

### 123. 策略 AI 往假设对局的引擎对象上写自己的记号：引擎的 `clone()` 复制一个假设对局贵三倍

- 症状：`TurnFlow.clone()` 复制一局真实的对局照形状复制，很快；复制一个策略 AI 的假设对局要 151 微秒，模拟层自己复制同一个对局（`clone_env` 加两个 `clone_player`）只要 43 微秒。带第二眼的 Genius 一个决策要做 250–640 次复制。
- 位置：`ai/smart_ai/evaluate.py` 的 `Evaluator` 往假设的宝可梦上写 `_fresh`、`_sig`，往场地上写 `_eid`；`ai/smart_ai/model.py` 的 `FoeMon._build` 往每一只假设的对方宝可梦上写 `_speeds`；两个 AI 往场地上写 `_speeds_resolved`。这些都不在 `engine/turn.py` 的形状表里（`OF_A_MON`、`OF_THE_FIELD`），`clone()` 只能逐值遍历它们（一个假设对局上共 32 个属性）；而且因为它们在，副本要先给十二只宝可梦的定义播种字典（72 次查表），再逐个复制。
- 规则：—（工程的）。
- 影响：只影响用时。PR #63 的第一版让第二眼用引擎的 `clone()`，带第二眼的 Genius 决策慢了 23–29 %，于是改回模拟层的复制。引擎的复制要真正接管第二眼和第一眼（提案 4.7 的目标），先得把这些记号挪走。
- 连带：没有。
- 建议：估值器的记号挪到它自己的表里（按宝可梦的座位和位置做键，不写在对象上）。挪走之后量一次 `clone()`，再让第二眼用引擎的复制。
- 验证：PR #63 的证据目录里有量的脚本和输出（`sim_cost.py`、`clone_cost2.py`、`clone_cost3.py`）；在仓库里复现：打一局 `SmartPlayer` 对 `GeniusPlayer`，在 `GeniusAI._play` 里对一个假设对局分别计时 `TurnFlow.clone()` 和 `clone_env` 加 `clone_player`。
- 级别：P3。
- 来源：PR #63（阶段 3，策略 AI 的模拟改在引擎的流程上）量代价时看到，原有行为，没有修。

- 进展（2027-01-01，本批）：`Evaluator` 的三个缓存记号（`_fresh`、`_sig`、`_eid`）挪进了估值器自己的弱键表，不再写在引擎对象上；`FoeMon._speeds` 与 `_speeds_resolved` 留在对象上——它们是假设对局的一部分，必须随复制走。随后量了复制：`TurnFlow.clone()` 200 微秒/次（master 干净导出 204），模拟层复制 17 微秒——引擎复制仍慢一个数量级，第二眼不换（换了带第二眼的 Genius 决策会慢一个数量级，不是当年的 23–29 % 可比）。缓存挪走对 clone 本身只省 2 %，clone 的贵在 12 只宝可梦整份形状复制的本身。条目留着：要引擎复制接管，先得让形状表认得假设对局要带的东西。
### 173. 价值头和策略一起训到底：留出对局上的误差在第 1 个 epoch 最低、之后个个 epoch 都更高，留下的那个价值头不比恒猜 0 好

- 症状：结构化网络的价值头和策略、候选动作的估值一起训（`value_loss = (value − z)²`，z 按这一局的胜负是 +1、−1、0），34 个 epoch 训满，检查点按留出对局上的策略损失挑最好的一个 epoch，误差不在挑选的条件里。第 5 步的八个系列（每个五个种子，共 40 个模型）里，每一个模型的留出对局上的误差都是在第 1 个 epoch 最低、后面 33 个 epoch 个个都比它高（中间偶有小幅回落，相邻两个 epoch 最多降 0.025）；训练对局上的误差一路降到 0.001 到 0.03。600 支队伍上 16 倍数据的系列（五个种子的平均）：留出对局上的误差 0.560 → 0.940，判对胜负 78.5% → 73.5%，训练对局上的误差 0.025；宽母池 16 倍：0.581 → 1.090，77.7% → 69.9%，0.004。不分胜负的对局不到 1%，恒猜 0 的误差是 0.99，所以留下的那个价值头不比它好。
- 位置：`ai/neural/train.py` 的训练循环（`value_loss`，权重 `--w-v`，默认 0.5）；价值头在 `ai/neural/model.py` 和 `ai/neural/structured.py` 的 `self.value`。
- 规则：—（训练的做法）。
- 影响：各检查点里的价值头不能用：训练方案第 6 步的搜索（叶子上的估值）和受约束的强化学习都要站在它上面。出招的时候策略不读价值头的输出，第 1 到 5 步的结论都是用策略打出来的对局量的，照旧成立；价值损失当辅助损失对策略是好是坏，没有量过。
- 连带：为什么背得下来是推测，没有验证：一个座位在一局里的约 80 个决策共用一个标签（这一局的胜负），而网络从队伍就能认出这是哪一局，34 遍下来把每一局的标签记住了。教师的动作因局面而异，策略背不动。
- 建议：价值头单独训（编码器冻结）、在留出对局上早停，或者不给它能认出对局的输入；哪一种有用要先量。
- 验证：2026-12-11 在影子座位那一个 PR 的树上跑过一遍（#95 的 `5bc2f50`；输出放在仓库之外）：`python ai/neural/collect.py --seats SmartPlayer,SmartPlayer --games 200 --workers 8 --save <仓库外>/value.jsonl --check 0`（约 3 分钟），然后 `python ai/neural/train.py --data <仓库外>/value.jsonl --arch structured --lr 3e-4 --epochs 4 --out <仓库外>/value.pt`（75 秒，内存 1.2 GB），再读检查点里的 `meta['history']`：留出的 20 局上的误差 0.873、0.991、1.031、1.061（第 1 到第 4 个 epoch），训练对局上的 0.632、0.476、0.342、0.250。方向相同；4 个 epoch 里训练对局上的误差还没有降到底。
- 级别：P2（搜索和强化学习要用它；现在的对局不受影响）。
- 来源：历史遗留（`ai/neural/train.py` 进仓库的时候，`6b7a0ac`，就带着 `value_loss`）。2026-12-11 读第 5 步各模型的训练记录时见到，不在影子座位那一个 PR（#95）的范围里，没有修。

## 四、接口与工程

### 18. 16 个精灵的动态图仍然缺失

2026-11-28 修精灵图时（见 `CHANGELOG.md`）确认 Showdown 的服务器上没有这些动态图。

- 13 个背面图的文件其实是 404 网页（约 330 字节，以 `<!DOCTYPE HTML` 开头），都在 `resource/pkm/back/` 下：basculin-blue-striped、darmanitan-galar-zen、mr.-mime-galar、necrozma-dawn-wings、necrozma-dusk-mane、oricorio-pom-pom、pichu-spiky-eared、pikachu-libre、pikachu-pop-star、pikachu-rock-star、pikachu-world、toxtricity-low-key、urshifu-rapid-strike。
- 3 个正面图根本没有文件，在 `resource/pkm/` 下：`mr.-mime-galar`、`pichu-spiky-eared`、`pikachu-world`。

2026-11-29 重新扫了一遍：已跟踪的 2290 个 `.gif` 里，不是 GIF 格式的只有上面这 13 个。

### 73. 口令明文传输

- 症状：客户端登录时把口令明文放进登录帧发出去，线上没有加密；服务器监听的是所有网卡。
- 位置：`app/desktop.py` 的 `on_connected`（`protocol.login`，经 `net/protocol.py` 写成帧）；`net/server.py` 的 `Server._login`。
- 影响：只在联机模式。同一个局域网里，或者端口开到公网时，路上的都读得到口令。
- 建议：上 TLS（或者只在可信的网络里开），另议。
- 验证：读代码。
- 进展（2026-12-10，重构阶段 4g，PR #89）：这一条原来有三样。打印没有了：客户端和服务器都不再打印带口令的帧（`tests/test_server.py`、`tests/test_server_session.py`、`tests/test_ui_lobby.py` 里有用例）。对局线程没有异常兜底那两样在 4c、4d、4e（PR #80、#82、#83）里没有了，线程版的对局已经删除。明文传输这一样留着。

### 80. 中止对局的采集汇总可能误报标签与动作轨迹不对齐

- 症状：Alpha 自对弈 2000 局中有 9 局因非法动作中止，其中 4 局被汇总为 `Records whose labels do not line up with their trace`。正常结束对局没有这项问题，修复训练挂起前后结果相同。
- 位置：`ai/neural/collect.py` 的 `labels_line_up` 与 `summarize`，以及 `ai/neural/record.py` 的动作标签记录时点。
- 影响：中止对局中的待执行动作可能已有标签，但未进入成功执行的轨迹；汇总未区分中止与正常对局。不影响本轮 PPO 或教师训练，因为中止对局不用于训练。
- 建议：核对中止时最后一个动作的记录约定，再决定调整标签记录还是汇总口径。
- 验证：`python ai/neural/collect.py --seats AlphaPlayer,AlphaPlayer --games 2000 --seed 2026 --workers 4 --check 0`，2026-11-29 得到 4 条不对齐，均为 `aborted`；例如队伍 42、40，种子 83791096。
- 连带（2026-11-30）：旧 AI 被锁招时交出非法动作的问题修复之后，同一条命令得到 0 局中止，不再出现不对齐的记录，上面的现象不能再用它复现。这一条本身没有处理，要复现得另造中止对局。

### 81. Smart 教师采集的长进程池可能停滞

- 症状：本轮 `SmartPlayer,SmartPlayer` 采集 750 局，16 worker 在 416 局停滞，保留结果改成 8 worker 续跑后在 628 局再次停滞；工作进程均处于等待状态，文件数分钟不更新。没有结果线程退出的 traceback，不能认定与已修复的 `Aborted` 序列化异常同因。
- 位置：`ai/neural/collect.py` 调用的 `ai/league.py::run_jobs` 长进程池；实际锁等待根因尚未定位，进程堆栈附加读取被系统拒绝。
- 影响：本轮教师采集需要重启。PPO 两组均正常跑完 200 轮。改为每批 32 局、8 worker、90 秒截止并释放进程池后，完成剩余对局，抽查重放 20/20 一致。
- 建议：为长期采集提供分批进程池和超时恢复，并在复现环境中记录工作进程退出码和 Python 堆栈，继续定位根因。
- 验证：2026-11-29，`python ai/neural/collect.py --seats SmartPlayer,SmartPlayer --games 750 --workers 16 --seed 20261129 --save <独立新文件> --check 20`；保留同一文件，用 `--workers 8` 续跑。记录分别在 416 和 628 局停止增长。此问题未证明每次必现。

### 87. 外观形态的名字读不进来（Florges-White 这类）

- 症状：队伍文本里写 `Florges-White`、`Vivillon-Meadow`、`Deerling-Summer` 这种只差外观的形态时，整支队伍读不进来：`TeamParseError: 构建宝可梦失败: 'florgeswhite'`。凡是经 `data/teams.py` 的 `parse_team_sheet` 读的队伍都会遇到（预置队伍，以及训练环境里直接给的队伍文本）；Showdown 的导出里，这些形态的名字是带后缀的。
- 位置：`main/pokemon.py` 的 `Pokemon.__init__` 用名字（去掉空格和连字符、转小写）查 `data/pokedex.py`；图鉴把这些名字列在本体条目的 `cosmeticFormes` 字段里，没有自己的条目。27 个物种共列了 105 个这样的名字（Unown 的 27 种写法、Vivillon 的 17 种花纹、Furfrou、Alcremie、Minior、Flabébé 一家、四季的 Deerling 和 Sawsbuck 等）；Gastrodon-East 是补过条目的例外。
- 规则：外观形态和本体的能力、特性、属性完全相同，只是样子不同。
- 影响：预置队伍里没有。UU 的 430 号在源数据里写的是 `Florges-White`，导入时按本体写成了 `Florges`（`tests/test_read_team.py` 有一条测试守着）。
- 建议：读队伍时把 `cosmeticFormes` 里的名字换成本体，像剥昵称那样放在 `normalize_team_text` 里；或者给每个外观形态补一条和本体相同的条目。
- 验证：2026-12-01，`master` `fc6f35b` 的引擎加上这批预置队伍。`parse_team_sheet` 读一只 `Florges-White @ Leftovers`（Flower Veil，4 个招式，其余用 Magikarp 补满），抛上面的错；改成 `Florges` 就能读。

### 89. 联机时服务器不按分级配对，先到先配

- 症状：联机（`run.py` 的 2）时，服务器把最先连上并通过验证的两个客户端配成一局，不看各自的分级：选了 OU 预置队伍的玩家可以遇到选了 UU 预置队伍的玩家。两个都选"随机队伍"但分级不同的玩家配上之后，后入座的一方拿到的不是自己选的分级，而是对局的分级：先入座一方选的，或者对方按编号指定的预置队伍的分级。
- 位置：`net/server.py` 的 `verify_client` 和 `handle_rematch`（只有一个 `game_waiting`，先到先配）。
- 已经做到的：队伍串带着分级（`RANDOM|分级`、`TEXT|分级|base64`；`PRESET|编号` 的分级按编号算），服务器把分级装到座位上，对局照 `Game.give_tier` 定分级。所以联机的随机队伍总是跟着对局的分级，双方同分级，除非两边各按编号指定了不同分级的预置队伍（按编号指定的队伍不会改）。
- 影响：只在联机模式。对电脑和同机双人不受影响。
- 建议：服务器每个分级各留一个等待中的对局，同分级才配对（自定义队伍按队伍串里的分级算）；等不到同分级的人时提示玩家。旧客户端的串不带分级，只能和同样不带分级的配。这台机器上没有 Redis，`net/server.py` 导入不了：改之前先找一个能跑服务器的环境，或者把配对拆成一个不依赖 Qt 和 Redis 的函数来测。
- 验证：读代码（2026-12-01），没有实际联机跑过。服务器给对局装队伍的那一步可以单独跑，从仓库根目录：

  ```python
  import session.game as g
  from ui.dialogs.team_selection import apply_team_wire_to_my_player
  game = g.Game(1, 'online')
  for wire in ('PRESET|3', 'PRESET|392'):                   # 3 号是 OU，392 号是 UU
      apply_team_wire_to_my_player(game.get_player(game.add_player()), wire)
  game.give_tier()
  print(game.match_tier, [player._team_preset_id for player in game.players])    # ou [3, 392]
  ```

### 90. 预置队伍的分级跟着队伍集走，不是按禁用表：71 套带着所在分级禁用的宝可梦

- 症状：预置队伍的分级是按编号段划的（`data/teams.py` 的 `PRESET_TIERS`：001–152 是 OU，153–391 是 Ubers，392–501 是 UU），跟的是队伍来自哪个队伍集，没有对照禁用表。拿 Pokémon Showdown 的最终第七世代分级逐套核对 500 套预置：OU 的 152 套里有 42 套带着 UUBL 或 Uber 的宝可梦，UU 的 110 套里有 29 套带着 OU 或 UUBL 的宝可梦。Ubers 不禁宝可梦，都对得上。
  - OU：Weavile（UUBL）15 套，Latios-Mega（UUBL）9 套，Gyarados、Alakazam、Heracross-Mega 各 3–4 套，Thundurus-Therian、Hoopa-Unbound、Pinsir-Mega、Dragonite 各 2 套，Latios、Quagsire、Gallade-Mega 各 1 套；原有的 051 带 Aegislash（Uber），152 带 Blaziken（Uber）。42 套里 14 套是项目原有的队伍（001、002、004、006、012、016、026、036、040、048、049、050、051、152），28 套来自 gen7ou 队伍集。多半是队伍集收集时这些宝可梦还在 OU，后来才降下去的，这一点没有逐个核对各时期的禁用表。
  - UU：Quagsire（UUBL）17 套，Kommo-o（OU）5 套，Gliscor（OU）3 套，Breloom（UUBL）2 套，Serperior（OU）、Rotom-Wash（OU）、Buzzwole（UUBL）各 1 套。
- 位置：`team/` 下的预置队伍；`data/teams.py` 的 `PRESET_TIERS`。
- 规则：Showdown 的分级各有一张禁用表，队伍里只能有该分级允许的宝可梦：OU 不能用 Uber 和 UUBL，UU 不能用 Uber、OU 和 UUBL。
- 影响：同分级对局里会遇上越级的宝可梦。OU 的 152 套里有 42 套按最终分级打不了 OU；UU 的 29 套里，19 套只带 UUBL 的宝可梦，在 OU 合法，另 10 套带着 OU 的宝可梦，按最终分级只能进 Ubers。
- 连带：引擎本身没有禁用表，`legality_errors` 也不查分级（`data/teams.py` 里的说明写了不在它的范围内）。Ubers 的 179 号带 Giratina-Origin 和 Arceus-Ground，这两个名字在 Showdown 的分级数据里没有单独的条目，没有核对；216 号一只 Uber 也没有，但 Ubers 不禁宝可梦，是合法的。
- 建议：先定按哪张禁用表来分，第七世代最终的，还是队伍集收集当时的。定了之后两条路：改队伍，把越级的宝可梦换成源队伍里的替补；或者把整套队伍挪到它合法的分级（UU 的 19 套可以归 OU，其余 10 套和 OU 的 42 套只能进 Ubers，或者改）。`PRESET_TIERS` 是按编号段划的，挪队伍就得把它改成逐个编号的表。
- 验证：2026-12-01，用 Pokémon Showdown 的分级数据（`@pkmn/dex` 的 `formats-data`，第七世代）逐套核对 500 套预置。在仓库根目录用 grep 能数出同样的套数（宝可梦的分级以 Showdown 当时的数据为准，名单变了数字也会变）：

  ```bash
  # UU 的 29 套
  grep -l -E '^(Quagsire|Kommo-o|Gliscor|Breloom|Serperior|Rotom-Wash|Buzzwole)( \([MF]\))? ?@' team/39[2-9]_*.txt team/4??_*.txt team/50[01]_*.txt | wc -l
  # OU 的 42 套
  grep -l -E '^(Weavile|Latios-Mega|Gyarados|Alakazam|Heracross-Mega|Thundurus-Therian|Hoopa-Unbound|Pinsir-Mega|Dragonite|Latios|Quagsire|Gallade-Mega|Aegislash|Blaziken)( \([MF]\))? ?@' team/0[0-9][0-9]_*.txt team/1[0-4][0-9]_*.txt team/15[0-2]_*.txt | wc -l
  ```

### 93. 网页客户端是明文的 HTTP，服务器不检查 Host

- 症状：网页客户端（`python app/web_server.py`，或者跟着服务器窗口起来的那一个）提供的是明文 HTTP，登录的口令和对局的内容都不加密。服务器不看请求的 `Host`：被别的域名指过来（DNS rebinding）的时候，页面和接口照样答。WebSocket 只接受 `Origin` 和请求自己的 `Host` 相同的连接，而 `Host` 本身没有限制，拦不住这种请求。
- 位置：`app/web_server.py` 的 `_RequestHandler._route`、`_RequestHandler._websocket`。
- 规则：给局域网或者可信的网络用。放到不可信的网络上之前，前面要有一层 TLS，服务器只认自己的地址。
- 影响：把网页的端口开到不可信的网络上的时候。局域网里用不受影响。
- 连带：第 73 条（口令明文）照旧；原第 72 条（动作靠 `eval`）2026-12-10 起没有了（重构阶段 4g，线上是 JSON）。网页这一侧的网关只放行校验过的东西（动作是两个整数，队伍是线上形式），从浏览器过去的不会被当成别的。
- 建议：部署上用 nginx、caddy 之类做 TLS 反向代理（页面按自己是 `http://` 还是 `https://` 选 `ws://` 或者 `wss://`）；代码里加一张允许的 `Host` 名单（启动时给的主机名，加 `localhost`），不在名单里的请求回 403。
- 验证：2026-12-01 实测，对着起好的网页服务器：`curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: example.com' http://127.0.0.1:8080/api/config` 打印 200。

### 94. 网页上没有观战，也没有棋谱列表

- 症状：回放只能从自己的机器上传一个回放文件（`.pbr`、`.pbr.gz`；2026-12-11 以前是 `.pkl`）。对局结束自动存的回放在服务器的 `replays/` 下，页面上列不出来，也取不回来。不能看别人正在打的对局。
- 位置：`app/web_server.py`（回放只有 `/api/replay/save` 和 `/api/replay/open`）；`web/app.js`（`start('3', file)`，回放的窗口）、`web/lobby.js` 的 `open_replay` 和 `web/dialogs.js` 的 `open_file`（回放的选文件框；#72 以前是窗口菜单里的 Load）。
- 规则：桌面客户端也没有这两样（回放窗口是选文件）。网页上天然能做：服务器上的文件列出来，点开就能看。
- 影响：网页客户端的功能范围。
- 连带：原第 74 条（回放是不带版本号的 pickle）2026-12-11 起没有了（重构阶段 4i：回放是带版本号的 JSON 行，程序不读 pickle）。以后列出来的文件照样要经 `session/replay.py` 读一遍，读不了的（旧格式、坏的、截断的）不进列表。
- 建议：加一个列出 `replays/` 的接口（按时间倒序、分页）和页面上的一个列表对话框，选中的走现成的 `/api/replay/open`。观战要服务器把对局的状态另外转发一份给旁观的连接，是另一件事。
- 验证：读代码。页面的菜单只有 1、2、3 三项能点。

### 96. 联机服务器有过一次两分钟不接受连接（只见到一次，没有复现）

- 症状：验收网页客户端的时候（2026-12-01 16:37 那一轮端到端），起来不到一分钟的联机服务器（`python app/web_server.py`，对战服务器和网页在同一个进程里）在两个网页登录之后的两分钟里没有处理连接：两个页面都显示 "Connected to server!"，却一直等不到选首发；服务器的输出停在启动的三行，一条 `connect` 也没有。
- 位置：没有定位到。`connect` 是 `net/server.py` 的 `Server.incomingConnection` 打的，`QTcpServer` 一有连接就在窗口线程里调它，那一次它没有被调到。是窗口线程的事件循环没有转，还是连接没有排到监听的 socket 上，事后分不清：那一轮的服务器没有开线程栈的转储。这条清单里的别的条目都是能复现的，这一条不是，记在这里是因为原因没有查明。
- 规则：服务器对每一条连接都要接受并处理。
- 影响：联机模式，桌面客户端和网页走的是同一个对战服务器。只见到这一次。
- 连带：原第 91 条（同在入座这一步；2026-12-10 起登录帧在读到它的那一步就入座，重构阶段 4g）。
- 建议：再遇到时先看窗口线程停在哪里：起服务器时开 `faulthandler.dump_traceback_later`（每隔几秒把所有线程的栈写进一个文件），对照出事那一刻的栈。
- 验证：之后在同一份代码上想把它再引出来，都没有出现。端到端的联机部分单跑 1 遍、三部分连跑 4 遍（每遍新起服务器，都是最后一次改代码之后跑的）；一个空闲了 22 分钟的服务器再给它一对登录；另起 40 个新服务器，各在起来之后 0 到 25 秒给一对登录。每一条连接都是马上接上的，成对的登录在 0.3 秒内拿到状态。这些脚本不在仓库里。

### 97. 高不过 560 的窗口里，网页对战设置悬停出来的配置浮层盖住旁边的卡片

- 症状：窗口高不过 560 像素、用鼠标的时候（比如桌面浏览器开成 1024×540），在一张卡片上停出它的配置：旁边放不下，浮层就盖在卡片上，右边的几张都被盖住。指针从这张卡片往被盖的卡片移，先落进浮层，浮层不收起，被盖住的卡片点不到；要先把指针移出浮层，等它收起。桌面尺寸（1280×800、900×660）和手机（844×390、667×375、915×412，触屏，浮层是贴着底边的一张卡片）上点得到。
- 位置：`web/setup.js` 的 `present_detail`。桌面端对应的是 `ui/dialogs/team_preview.py` 的 `PokemonDetail.present`；桌面对话框最矮是 640，没有对照过更矮的情形。
- 规则：看一只的配置不该挡住点另一只。
- 影响：网页的对战设置，高不过 560 的窗口用鼠标的时候。
- 建议：不是钉住的浮层（悬停出来的那一个）在窗口矮的时候不盖卡片：放到卡片下面、限高让它自己滚；或者指针从卡片直接移进浮层时不让浮层接住指针。
- 验证：2026-12-02 实测，无头 Chromium，1024×540，鼠标。对话框打开时指针恰好停在第四张卡片（Alakazam）上，它的浮层盖住了第五、第六张，在第五张卡片的中心 `document.elementFromPoint` 取到的是浮层；同一段操作在 900×660 下取到的是第五张卡片自己。

### 98. `icon.zip` 里 47 个条目不是图片：这些宝可梦在对战窗口的换人位上没有小头像

- 症状：`resource/assets/icon.zip` 的 1239 个条目里有 47 个不是 PNG，是 162 字节的 "404 Not Found" 网页。带这些名字的宝可梦没有小头像：Farfetch'd（两个形态）、Sirfetch'd、Mr. Mime（两个形态）、Mr. Rime、Mime Jr.、Flabébé、Genesect-Chill、Xerneas-Neutral、Type: Null、Zygarde-10%、Oricorio-Pa'u、Pichu-Spiky-eared、Togedemaru-Totem、Toxtricity-Low-Key-Gmax、Sinistea-Antique、Polteageist-Antique、Eternatus-Eternamax、Pikachu 的七个形态、Pokéstar 的十七个，以及 MissingNo.、Miasmite、Chromera、Dorsoil。
- 位置：`resource/assets/icon.zip`（素材）。对战窗口的换人位按 `pkm_to_key` 取 `icon/<键>.png`，不做检查：`ui/battle_window.py`、`web/battle.js`（`assets/icon/…`）。对战设置走 `team_art.mini_icon` 和 `WebServer.icon_url`，加载不出来就当没有，那里本来就是空着的。
- 规则：素材要全。
- 影响：用到这些宝可梦的对局。现在的 500 套预置队伍里一只也没有。
- 连带：第 99 条（其中九个名字另有键不对的问题）、第 100 条。第 18 条是精灵图那一半。
- 建议：补上真的图片。
- 验证：2026-12-02 读 `icon.zip`，逐个条目看文件头和大小。对战窗口里换人位的样子没有逐个看过，这一句是读代码。

### 120. `tests/test_ui_lobby.py` 的"两个大厅在服务器上相遇"那条用例偶发失败：`[7, 5] != [6, 6]`

- 症状：`tests.test_ui_lobby.OnTheServerTests.test_two_lobbies_meet_on_the_server_and_play_till_one_gives_up` 偶发 `AssertionError: Lists differ: [7, 5] != [6, 6] : the seats were not asked that often`。单独跑三次都过（每次约 2 秒）；和 `tests.test_ui_fx`、`tests.test_web_server` 放在一个进程里跑的那一次失败，全量里都通过。
- 位置：`tests/test_ui_lobby.py` 这条用例末尾的作答循环。它一轮一轮地看两个窗口各自攒下的请求，谁有没答的就答。"答满十二次"是在答之前看的：一方答到第六次之后，如果它下一回合的请求比对方第六次的请求先到，循环会先答它的第七次，凑满十二次就停，成了 `[7, 5]`。
- 规则：—（是用例里的竞态，不是对局的问题）。
- 影响：偶发红一条，重跑就过；读日志容易误以为联机出了问题。
- 连带：没有。
- 建议：循环里每一方最多答六次（`answered[at] < 6` 才答），或者按请求是第几回合来答。
- 验证：把 `tests.test_ui_fx tests.test_ui_lobby tests.test_web_server` 放在一个进程里多跑几遍：改之前偶见 `[7, 5]`，改之后不再有。2026-12-05 补（收口那一批在合并了 #69 的临时工作树里跑界面模块时又遇到）：第七次请求是补位，只在随机抽的队伍头五个回合里有宝可梦倒下时才有——抓到的一局里 0 号座位的首发在第 2 回合倒下、补上来的那只在第 3 回合又倒下，它被问了 7 次（首发、四次出招、两次补位），另一方 5 次。单跑这一个用例各 12 次，在 `17ccbd2` 和 `ffd5983` 上各失败 2 次（`[7, 5]`、`[5, 7]`）。只按"每方最多答六次"改，这种对局会停在 `[6, 5]`；要治本得指定头五回合不倒下的固定队伍，或者按回合数答。
- 级别：P3。
- 来源：历史遗留（#56 带进来的用例）。2026-12-04 做对战动画阶段 C（分支 `feat/battle-fx-b`）跑模块的组合时见了一次（仓库外 `~/workspace/pbe_fx/evidence_c/logs/hang_1.log`）。
- 进展（2026-12-09，重构阶段 4f-1，PR #87）：又见一次，没有修。把样式和格式化函数搬出窗口之后第一次跑定向的七个模块（341 个），这一条以 `[5, 7] != [6, 6]` 失败；什么都没改，重跑一遍就过（日志在仓库外 `~/workspace/pbe_stage4f1/evidence/tests/` 的 `r1-after-the-move.log` 和 `r1-after-the-move-b.log`）。

### 121. 全量测试跑完之后进程偶尔不自己退出

- 症状：`python -m unittest discover -s tests -t .` 打印完 `OK (skipped=1)` 之后进程还活着，要等外面来结束。2026-12-04 22:33 那一遍过了约一分钟被我按 pid 结束，当时它还有 207 条线程，都在等锁。同一个代码上之后带着探针又跑了两遍，都在打印结果后自己退了。
- 位置：没有查到。解释器退出时在等某一条不是 daemon 的线程：对局线程（`Game.mainloop`）或者玩家线程（`Player.mainloop`、`UI_Player.mainloop`；#56 起还有大厅开出去的对局）留在某一局没走到头的地方。
- 规则：—。
- 影响：跑全量的人要自己结束进程；结果已经打印出来，不影响判断。
- 又见到的一次（2026-12-04 23:00 到 23:11 那一遍，在 `master` 的 `ce809a9` 加上只动引擎的流程和策略 AI 的一个批次上）：同样是打印 `OK (skipped=1)` 之后不走，31 分钟后还有 207 条线程，21 条在 `accept()` 上等连接，其余在等锁；进程没有监听中的 TCP 端口。会起服务器或进程池的五个模块（`test_web_server`、`test_ui_lobby`、`test_server`、`test_tiers`、`test_rl_recovery`）各自单独跑都自己退出。`py-spy` 在这台机器上接不上（`ptrace_scope` 是 1）；要看栈，让全量带着 `faulthandler.register(signal.SIGUSR1, all_threads=True)` 跑，撞见时 `kill -USR1 <pid>`，每个线程的栈就写进它的日志。
- 连带：没有。
- 建议：再撞见的时候趁它还活着跑 `py-spy dump --pid <pid>`，看留下的是哪条线程、停在哪一局上。多半是某个用例结束时没有把对局收干净：`shutdown_and_join` 只等对局线程，不等玩家线程。
- 验证：—（偶发，三遍里见到一遍）。
- 级别：P3。
- 来源：待确认。在做对战动画阶段 C 的分支 `feat/battle-fx-b`（rebase 到 `2f6545c` 之后）上见到的；更早在旧代码上的那一遍是带着错误退出的，说明不了问题。
- 进展（2026-12-09，重构阶段 4e，PR #83）：对局线程和玩家线程删除了，会话的线程是 daemon，"位置"里猜的那两类线程从此不在代码里。删除之后的整套测试跑了一遍（1,483 个，666 秒），打印结果后正常退出。位置仍然没有查到，偶发，这一条留着。

### 128. 对方使用没有 `OppMove:` 版本的招式时，贴着一只宝可梦的特效上下也翻了

- 症状：对方（画面右上）使用目录里没有 `OppMove:` 版本的招式（790 个招式片段里的 494 个，例如 Thunderbolt、Earthquake、Stone Edge、Psychic、U-turn）时，放的是它的 `Move:` 片段。片段原是按使用者在左下、目标在右上做的；现在把两个站位之间的线段反过来铺到两个站位上，贴着使用者或目标的那一部分图片（焦点 1、2）离它的偏移上下左右都取了反：作者画在目标脚下往上走的，到了它头顶往下走；画在使用者头顶的，到了它脚下。对称的图片（火球、星星、光点）看不出来。方向明确的图片（斜着飞的叶子、光束）是左右镜像的，和位置的对调差一个上下的分量。
- 位置：`web/fx.js` 的 `mapper` 里 `home` 为假的那一段（`sx`、`sy` 两个方向上的缩放，使用者站在右边时都是负的）；`ui/fx_plan.py` 的 `mapper` 是它的移植。图片的左右镜像在两端的 `cel`（`!!cel[MIRROR] !== run.map.mirror`）。
- 规则：—（观感）。Essentials 的旧格式播放器（`009_OldBattleAnimationPlayer.rb`）在这里不一样：焦点 1、2 的格子只平移，偏移原样不动、不镜像；线段反过来的时候只把焦点 3 的图片左右镜像。本仓库从阶段 A 起是有意按线段铺的（[`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) 第 4.4 节），没有照它的平移。
- 影响：只影响观感。用户 2026-12-05 报告的"位置反了"是另外三处（用在自己身上的招式摆了对方、`OppMove:` 片段当成了镜像的 `Move:` 片段、网页的贴图叠影），已经在 #67 修了；这一处是修那三处时对照 Essentials 的播放器看清的。
- 连带：没有。
- 建议：对着素材二选一，两端一起改，`tests/test_ui_fx_plan.py` 跟着对账。(a) 照 Essentials：焦点 1、2 只平移，线段反过来的时候只镜像焦点 3 的图片；(b) 把"两头对调"做彻底：位置照现在的翻，图片转 180°（`angle + 180`）而不是左右镜像。升落类的特效 (a) 好，两只之间飞的特效 (b) 好；也可能要按图片的焦点分开取。定下来之前不动。
- 验证：读代码加算：使用者在 (433, 156)、目标在 (222, 277)（1280×800 的页面）时，目标头顶 36 像素的图片（片段坐标 (384, 60)，焦点 1）现在落在 (222, 311)，在目标的脚下；Essentials 的平移落在 (222, 241)。页面在浏览器里的样子：仓库外 `~/workspace/pbe_fx/evidence_fix/scen_after2/psychic_foe/`、`uturn_foe/`（2026-12-05，分支 `fix/web-fx-ghost-pictures`）。
- 级别：P2（体验：对方用这 494 个招式里的升落类特效时，上下是反的；对称的图片看不出来）。
- 来源：历史遗留（阶段 A 定规则的时候按"线段铺到场地上"做的，没有逐项对过 Essentials 对焦点 1、2 的做法）。2026-12-05 修用户报告的网页动画三处错误（#67）时看清的。

### 129. 贴着宝可梦的特效离它的距离不跟着场地缩放

- 症状：片段里贴着一只宝可梦的图片（焦点 1、2），以及只在一身上放的片段（通用片段、用在自己身上的招式）里的全部图片，离那只宝可梦多远是按片段自己的像素数的，场地多大都不变。1280×800 的页面上场地 598×368，片段的画面 512×384 是横向铺到 1.17 倍的，这些偏移还是 1 倍：横向比作者画的样子挤进去 14%；手机竖屏（390×844）的场地只有 374×174，同样的偏移横向就比作者画的开 37%，纵向开到两倍多。能力上升的光球（`common:statup`）在桌面的尺寸上离宝可梦左右各约 90 像素，在它的尾巴和头的外侧；手机竖屏上还是 90 像素，左边的压到名字框上，右边的到了对方那一侧。两只宝可梦之间的片段（`Move:`、`OppMove:`）里贴着一只的图片另按一套缩放：两个站位之间的线段缩到场地上两个站位的距离（1280×800 上横向 0.82、纵向 0.95，纵向还随线段的方向取负，见第 128 条），和前一种不成比例。
- 位置：`web/fx.js` 的 `mapper` 里 `home` 为真的那一段（`x + user[0] - from[0]`，没有乘缩放）；`ui/fx_plan.py` 同一段。`home` 为假的那一段用的是线段的缩放。
- 规则：—（观感）。Essentials 不缩放：格子离锚点多远就是多远，精灵按 2× 画，片段也是按 2× 编排的（[`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) 第 3.3 节）；这里的精灵是 1.8×，场地另有一套大小。
- 影响：只影响观感，手机上明显一些。
- 连带：没有。
- 建议：`mapper` 多收一个场地的缩放（横向 `w / 512`、纵向 `h / 384`，焦点 4 已经这么铺了），`home` 为真的那一段乘上它；要不要连带把 `home` 为假那一段里焦点 1、2 的偏移也改成同一套缩放，和第 128 条一起定。两端一起改，`tests/test_ui_fx_plan.py` 跟着对账，手机竖屏、360×640 和横屏各看一遍。
- 验证：仓库外 `~/workspace/pbe_fx/evidence_fix/sheets/after2_calmmind_big.png`（1280×800）和 `phone_calmmind.png`（390×844）是同一段 `common:statup` 在两种尺寸下的样子（2026-12-05，分支 `fix/web-fx-ghost-pictures`）。
- 级别：P3。
- 来源：历史遗留（阶段 A 的通用片段就这样，#59 起用在自己身上的招式也走这一段）。2026-12-05 修 #67 的时候在手机尺寸上看到的。

### 130. `tests/test_equivalence.py` 里"引擎崩溃认得出来、再放一遍还是它"那条用例按对象的地址计数，全量里偶发失败

- 症状：`tests.test_equivalence.EngineChanged.test_an_engine_crash_is_told_apart_and_plays_the_same_again` 在全量里失败过一次：`AssertionError: '$.trace' != '$.final.frames'`（2026-12-05，分支 `fix/web-fx-ghost-pictures` 上的第一遍全量，仓库外 `~/workspace/pbe_fx/evidence_fix/logs/full_1.log`）；同一棵树上的第二遍全量通过。单独跑这一条（两棵树各 12 次）、这个模块单独跑（3 遍）、从 `test_anim_import` 到它的 456 个用例在一个进程里跑、跑之前先用 41 种数目的小对象扰动堆，都通过：没有按需复现出来。
- 位置：用例里的 `calls`。它把带进引擎的那个错（第 4 次回合末抛异常）按 `calls[id(env)]` 计数，一张表跟着用例走完带毛病的几局。键是 `Env` 对象的地址：前一局的 `Env` 放掉以后，地址可以给后一局的 `Env` 原样用上，这时它的计数从 5 起，碰不到 4，该崩的那一局没有崩，轨迹和记录对不上，第一处不同就在 `$.trace`，正是见到的那个断言。这是读代码得出的，地址被后一局用上的那一步没有抓到。
- 规则：—（用例的卫生）。
- 影响：全量偶发红一条，重跑就过；被测的等价工具和引擎本身没有问题。以前的全量里没有记到它失败。
- 连带：没有。
- 建议：按对象记，不按地址记：`calls = weakref.WeakKeyDictionary()`（对象放掉了，条目自己就没有了），或者每开一局清一次表。
- 验证：仓库外 `~/workspace/pbe_fx/evidence_fix/probes/eq_ids.py`、`eq_ids_suite.py` 把这条用例包起来，记下每次 `finish_turn` 收到的 `Env` 的地址。再撞见的时候拿它看该崩的那一局的地址是不是前面数过的。
- 级别：P3。
- 来源：待确认。用例是等价工具（阶段 2）带进来的。2026-12-05 修 #67 跑全量时见到的；那次改动没有碰等价工具和引擎，是不是它让进程里地址的分配变了才撞上的，没有查出来。

### 144. Burn Up 用掉火属性以后战报里没有这一句：`remove_type` 事件没有对应的措辞

- 症状：一只宝可梦用了 Burn Up，它的火属性被用掉，战报里不说这件事（这一条事件是一行空的）。
- 位置：`engine/mon.py` 的 `change_type` 在 `add=-1` 时报 `remove_type`（`main/utils.py` 里 Burn Up 调它，是唯一去掉属性的地方）。`session/log.py` 的 `BattleLog.translate` 第 210 行和第 213 行都是 `elif event == 'add_type':`：第二支（`'was removed ' + val + ' types!'`）永远走不到，`remove_type` 一支也没有。没有措辞的事件 `translate` 返回空串，照样记进战报、发出去。
- 规则：—（战报少一句，不是对局的问题：`change_type` 确实把属性去掉了）。
- 影响：只有 Burn Up。502 个预置队伍文件里没有带它的；自己放进 `team/` 的队伍里有才会见到。
- 连带：第 143 条。
- 建议：第 213 行的那一支改成 `remove_type`，文字改顺（"lost its Fire type!" 之类）；加一条用例守住 Burn Up 的这一句。
- 验证：2026-12-07 在 `2fb11e3` 上问 `translate`：`remove_type`、`val` 为 `'Fire'`，得到 `''`；`translate` 的源码里名字是 `add_type` 的分支有 2 支，`remove_type` 有 0 支。整局里用一次 Burn Up 是读代码，没有跑。
- 级别：P3。
- 来源：历史遗留。2026-12-07 记第 143 条时读同一个函数见到，没有修。

### 157. 交答顺序影响结算顺序，确定性依赖线程调度

- 症状：同样的队伍、种子和动作，两个座位的答案到达的先后变了，对局就变了。首发谁先出场跟着到达的次序；双方速度相同的时候谁先出手也跟着变——同速时抽的那个随机数是"这份按答案次序排的列表里的位置"，同一次抽取，次序一换，落到的座位就换。
- 位置：`session/game.py` 的 `Game._asked`（按座位交来的次序收答案）和 `Game.append_move`；`engine/battle.py` 的 `Battle._checked` 和 `engine/turn.py` 的 `TurnFlow._take`（都照字典的次序取，不排序）；流程让首发按这份次序出场；`engine/utils.py` 的 `Utils.check_prior`（速度相同时 `env.rng.randint(0, 1)`）。
- 规则：游戏里双方的首发是同时出场的，同速时谁先出手是随机的，和谁先把动作交上去无关。同速时随机分布的算法（各一半）对不对，这一条不下结论。
- 影响：线程版的对局（桌面、网页、联机、终端的 AI 对 AI）里，答案到达的次序看线程调度：两个电脑座位是谁先算完谁先交，两个座位的人是谁先点谁先交。所以一局线程版的结果不只由队伍、种子和动作决定。录下来的对局要逐条重放，次序也得录下来（`tools/equivalence.py` 的记录按决策点记了座位；`tools/wire.py` 让后交的客户端等前一个答案交进去再交）。别的驱动是另一种约定：训练环境（`BattleEnv.step`）和策略 AI 的模拟按座位号交，`tests/test_engine_turn.py` 里两种约定各有一条用例守着。阶段 4 之后（[`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 3.2 节）：会话照旧按到达的次序交给引擎（`session/`，2026-12-08 的 4b），两个电脑座位依次决策、提交，次序是请求列出的座位次序（4c 声明的差异）。
- 连带：速度不同的双方不受影响（出手先后由速度定）。首发的先后会不会改变入场特性的结算（两边的首发都带天气、覆盖之类的特性时），这里只读了代码、没有跑，不下结论。
- 建议：定一条和线程调度无关的次序规则（按座位号，或者和到达先后无关的随机次序），几个驱动统一。它会改变已有的语料（同速、首发特性、场地效果的先后），要另开一批、事先声明差异、重录基线；阶段 5 整理规则的时候一起定。
- 验证：从仓库根目录运行下面几行（`python -` 之后贴进去；种子 1，两边都是 `tests/test_engine_turn.py` 的 `FODDER`，首发都选 0 号位，第一回合 0 号用第 0 招、1 号用第 1 招，只换交答案的次序）。2026-12-08 在 `07a424a` 上三遍的输出相同：

  ```python
  import random
  from engine.ids import ActionType
  import tests.test_engine_turn as t
  from tests.test_smart_ai import quiet

  @quiet
  def play(order):
      random.seed(1)
      flow = t._battle(t.FODDER, t.FODDER).flow
      tape = t.Tape(flow)
      lead = {'type': ActionType.Switch, 'item': 0}
      flow.submit({pid: lead for pid in order})
      leads = [actor[1] for actor, event, _, _, _ in tape.read() if event == 'switch']
      acts = {}
      for pid, slot in ((1, 1), (0, 0)):          # seat 1: its slot 1, seat 0: its slot 0
          acts[pid] = {'type': ActionType.Common, 'item': slot}
          assert flow.players[pid].check_valid_action(acts[pid])
      flow.submit({pid: acts[pid] for pid in order})
      moves = [(actor[1], val) for actor, event, _, val, _ in tape.read() if event == 'use']
      return leads, moves

  for order in ((0, 1), (1, 0)):
      leads, moves = play(order)
      print('answers %s: the leads enter in the order of the seats %s; the first turn is played %s' % (
          order, leads, moves))
  ```

  ```
  answers (0, 1): the leads enter in the order of the seats [0, 1]; the first turn is played [(1, 'Tackle'), (0, 'Splash')]
  answers (1, 0): the leads enter in the order of the seats [1, 0]; the first turn is played [(0, 'Splash'), (1, 'Tackle')]
  ```

  守着两种约定的用例：`python -m unittest tests.test_engine_turn.WhereItStops.test_the_answers_are_taken_in_the_order_the_seats_gave_them tests.test_engine_turn.WhereItStops.test_the_env_hands_the_flow_the_answers_in_the_order_of_the_seats`；会话上同样的复现是 `tests.test_session.TheOrderOfTheAnswers`（两遍的输出和上面相同）。另外 4a 录的界面样本（10 局，不开动画和开动画两份记录各数了一遍）里，两个座位同在一个停顿上被问的 166 次都是 0 号先交：另一种次序在基线里一次也没出现，靠它证明不出来。（2026-12-08 更正：这里和方案里原先写的是"167 次中有 1 次是 1 号先交"，数错了：那一处是 hazard_faint 第 9 回合 1 号被连着问了两回，补位的宝可梦踩场钉倒下，再问一次。）
- 级别：P3。
- 来源：历史遗留。2026-12-08 另一个会话复核阶段 4 的方案时发现（方案 3.2 节原打算让会话按座位号交、又要求消息流逐条相同）；方案已按用户当天的决定修订，程序没有修。
- 进展（2026-12-09，重构阶段 4e，PR #83）：位置里 `session/game.py` 的 `Game._asked`、`Game.append_move` 随线程版对局删除；按到达的次序收答案的换成了 `session/session.py` 的 `Session._answers`（它把答案按到达的次序交给 `Battle.step`），`engine/battle.py`、`engine/turn.py`、`main/utils.py` 三处和验证命令照旧。会话上两个电脑座位按座位号依次交（4c 声明的差异），两个座位的人仍是谁先点谁先交。

### 158. 连打几局时，第二局起选首发那一问带着上一局打到的回合数

- 症状：一个 `Game` 连打几局（`game_nums` 大于 1：终端菜单的 0，`Game.run()` 默认 10 局）时，第二局起，选首发那一问发出去的状态里 `round` 不是 0，是上一局打到的回合数——上一局打到第 10 回合，第二局选首发的这一问就是 10。首发交上来之后 `TurnFlow.submit` 把 `Round` 置成 1，之后照常。
- 位置：`session/game.py` 的 `Game.mainloop`（每局开头重置 `log_text`、`ended_outside`、`env` 和这一局的动作，没有 `Round`）；`engine/env.py` 的 `Env.reset`（不动 `game.Round`）。对照 `ai/neural/env.py` 的 `BattleEnv.reset`（`game.Round = 0`）。阶段 4 的会话（`session/session.py` 的 `Session._game`）照 `mainloop` 的次序，也没有归零。
- 规则：—（对局驱动）。
- 影响：今天只有终端的 AI 对 AI 在一个 `Game` 上连打几局，没有界面读这个状态；桌面和网页的重赛都是新建一个 `Game`。窗口是按 `state['round']` 显示回合数的（`ui/battle_window.py` 的 `update`），真有一个 `Game` 连打的两局送到窗口去，第二局选首发时窗口会先显示上一局的回合数。记录也受影响：一个会话连打的几局和单独打的同一局逐点比，第二局起第一个决策点的 `round` 不同（别的都相同）。
- 建议：每局开头把 `Round` 归零（会话里是一行）。它改的是连打时第二局起第一条消息里的一个数，要事先声明；现在没有连打的记录，不用重录。
- 验证：2026-12-08 在 `80bf7bf` 上读代码，并用会话连打三局（`short_game`、`u_turn`、`hazard_faint`）和单独打的逐局比：第二局的首发那一问带着 10，第三局带着 28，其余相同。在仓库根目录运行 `python -m unittest tests.test_session.SeveralGames`（用例里守着"只差这一处"）。
- 级别：P3。
- 来源：历史遗留（`game_nums` 连打是项目原有的）。2026-12-08 做阶段 4 的第二批 4b、写连打几局的用例时见到，没有修。
- 进展（2026-12-09，重构阶段 4e，PR #83）：`Game.mainloop` 删除；会话的 `Session._game` 照旧不归零，症状和验证命令都不变，没有修。

### 165. `app/web_server.py` 说它只用标准库，导入它却要有 PyQt5

- 症状：没装 PyQt5 的机器上 `python serve.py` 起不来（`ModuleNotFoundError: No module named 'PyQt5'`），而这个模块的说明和 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1 节都写"服务器那一侧只用标准库"。
- 位置：`app/web_server.py` 顶上的 `from ui.dialogs.team_browser import TAGS, load_presets`。`ui/dialogs/team_browser.py` 顶上导入 `PyQt5.QtCore`、`QtGui`、`QtWidgets`（预置队伍的浏览器控件），服务器只用它那两个不碰 Qt 的函数（`TAGS` 和 `load_presets`）。
- 规则：—（服务器的依赖）。
- 影响：服务器多依赖一个它用不到的界面库，文档和事实不一致；装了 PyQt5 的机器上（包括这台开发机）没有任何影响。
- 建议：把 `TAGS` 和 `load_presets` 挪到一个不导入 Qt 的模块里（浏览器控件也从那里取），或者在服务器里到用时才导入；改完对着代码把"只用标准库"那两句核一遍。
- 验证：2026-12-09 读代码；在 Python 3.12.3 上拦掉 `PyQt5` 的导入以后 `import app.web_server` 报 `ImportError`，放开以后正常。
- 级别：P3。
- 来源：#29（2026-12-02）把重建的设置对话框移植到网页时带进来的。2026-12-09 做 PokeShark 阶段 W 的 W2（服务器的 `/api/config` 多读 `ui/games.py`）时见到，不在那个阶段的范围里，没有修。

### 163. 联机：一个人在等对手的时候离开，之后来的两个客户端各等各的，碰不上

- 症状：甲登录进联机服务器，在"等对手"的时候关掉客户端（座位当场被拿走，那一局空着留着）。之后乙、丙先后登录：乙被放进甲留下的那一局，成了它唯一的座位；丙另外开了一局。两个人各等各的，谁也等不到对方。要等其中一个也离开再登录，另一个人那一局才被接上。
- 位置：`net/server.py` 的 `Server.verify_client`：有在等的那一局（`game_waiting`）就把来的人放进去，并把 `game_waiting` 置空——不管放进去之后这一局满了没有。`Game.remove_player`（`session/game.py`）让还在等对手的那一局"空着留给下一个来的人"，于是会有空的一局被一个客户端占住、又不再算作在等的那一局。`handle_rematch` 是同一种写法。
- 规则：—（联机服务器的配对）。
- 影响：联机模式。要在"有人在等对手的时候断开"之后才出现；之后来的两个人一直停在"等对手"。
- 建议：来的人放进去之后这一局没满（只有一个座位）时，它仍然是在等的那一局（或者只在满了的时候才置空）；`handle_rematch` 同一处同理。配一条经真服务器的用例（甲离开，乙、丙先后登录，乙和丙被问首发）。
- 验证：2026-12-08 在 `7129cf4` 上经真的联机服务器量过（仓库外的探针，不在仓库里）：甲走后那一局是空的、仍然是 `game_waiting`；乙登录后被放进这一局（座位表里只有乙），`game_waiting` 变成空；丙登录后另开一局。两局各一个座位，之后三秒里乙和丙什么都没收到。
- 级别：P2。
- 来源：历史遗留。2026-12-08 做阶段 4 的第四批 4d 写用例时撞上的（那条用例已经改成不走这条路），没有修：不在这一批的范围里。

### 172. 登录对话框的辅助函数在定时器的槽里断言：对话框没有来的时候进程中止，其余用例的汇总也没了（已知的诱因 #99 修了）

- 症状：`tests/test_ui_lobby.py`、`tests/test_web_client_js.py` 偶发不是某一局失败，而是整个进程中止（退出码 134）：先是一个 `F`，紧跟 `AssertionError: None is not an instance of <class 'ui.dialogs.login_diag.LoginDialog'>`，栈在登记给 `QTimer.singleShot(0, …)` 的 `typed_in`。见过的都在 2026-12-11：02:19:54 一次（阶段 4 的 4h 第一次验证，中止在 `OnTheServerTests.test_the_password_is_in_no_print_of_the_client`，那时同一个进程里已经跑过 487 个用例，后面还有 69 个没有跑）；16:54 一次（#99 的门禁第一次跑全套）和 17:05 前后几次（把界面和网页的 13 个模块按全套的次序单跑），都中止在 `tests/test_web_client_js.py` 的 `LobbyTests.test_the_status_bar_s_facts_and_why_a_start_failed`。unittest 的汇总都没有打出来。
- 诱因（2026-12-11 做 #99 时查出来的）：`tests/test_ui_fx.py` 的 `WindowTests.test_a_whole_battle_against_the_computer_is_shown_line_for_line`（#59 写的）给自己的 `APP.exec_()` 留了一个兜底的 `QTimer.singleShot(140000, APP.quit)`，对局早些结束以后没有撤掉。它在那条用例里起跑以后第 140 秒触发，退掉的是那一刻正在跑的事件循环：正赶上某个测试打开的登录对话框的 `exec_()`——对话框还开着，`exec_()` 就返回了 0（跟踪：`open_online` 一进 `exec_()` 就出来，`launch_state` 回到 `idle`），那一条用例断言失败（那个 `F`）；辅助函数的 0 毫秒定时器留到了后面的事件循环里，在没有模态对话框的时候断言失败，进程中止。所以那一秒前后有没有事件循环在跑决定了出不出现：全套里出了；按全套的次序单跑 13 个模块，跑 171 到 210 秒的五次都中止，跑 125 秒的一次没有；只跑其中一半（35 到 70 秒）的三次都没有。
- 已经修的：那个兜底的定时器改成有名字的 `QTimer`，用例的 `finally` 里停掉（#99；原第 134 条记的就是这个定时器，那一条删掉了）。修完按全套的次序从 `tests.test_play` 单跑到最后一个模块（38 个模块，远超过那条用例之后的第 140 秒）：`Ran 1058 tests in 691.645s`，没有中止；失败的 2 条都在 `tests/test_web_server.py`，是机器很忙时的两条（原第 194 条，已于 PR #135 修复），单独跑都通过。
- 还留着的：四处辅助函数照旧在槽里断言——`tests/test_ui_lobby.py` 的 `OnlineTests.login_as`、`cancelled`（这一处是 `QApplication.activeModalWidget().reject()`，没有对话框时是 `AttributeError`）、`OnTheServerTests.go_online`，`tests/test_web_client_js.py` 的 `LobbyTests.login`。PyQt 5.5 起，槽里没有接住的异常在打印以后跟一个 `qFatal`，进程中止。对话框因为别的原因没有来的时候，中止照旧会发生，只是现在没有已知的诱因了。
- 规则：—（测试的写法）。
- 影响：已知的诱因修了；写法上的隐患还在：一旦出现，其余用例的结果跟着丢，靠全套当门禁的批次会因此多跑一轮。真实的使用不受影响。和第 164 条是同一个机制（槽里的异常结束进程），不是同一处。
- 建议：槽里不断言：把找到的对话框记下来（没有就记 `None`，什么都不做），点过开始以后在测试里断言，并把对话框为什么没有来说出来（`lobby.launch_state`、`lobby.btn_start.isEnabled()`、`chips(lobby)`）。四处照着改。改完把 `tests.test_ui_lobby`、`tests/test_web_client_js` 连着多跑几遍，机器忙的时候也跑。
- 验证：02:19 那一次是阶段 4 的 4h 第一次验证的日志（那一轮记录里的 `evidence/tests/t1.log`）；16:54 那一次是 #99 门禁的 `suite.log`；单跑的几次，和一个把 `LobbyWindow._start`、`open_online`、`LoginDialog.exec_` 跟踪到文件里的脚本（仓库外，#99 那一轮的记录里）。修之前复现是偶发的（取决于那一秒有没有事件循环在跑）。
- 级别：P3（已知的诱因修了；剩下的是测试写法上的隐患，不影响对局；原来是 P2）。
- 来源：历史遗留（辅助函数是 #56 写的，写法一直这样，#89 改过其中一行；兜底的定时器是 #59 写的）。2026-12-11 做阶段 4 的 4h 的第一次验证时见到，记在这一条；同一天在 #99 的门禁里又出现，查出诱因。

### 202. 仓库外 `158a40f/stage4/` 的 `ui-animate` / `pve-animate` 历史基线因 PR #125 新增 `beat.cues` 报差异（`tests/test_session.py` 部分已于 PR #133 修复）

- 现状（2026-12-13，PR #133 修复部分后）：主干单元测试 `tests/test_session.py` 的 `TheThreadedGameIsTheCounterpart.test_the_samples_as_seats_that_animate_the_battle_take_them` 已在 PR #133 中按 PR #125 的声明差异校验 v2 `beat['cues']` 后投影至冻结的 v1 线程版记录比对（保留原封冻结的 `tests/equivalence_threaded_game.json.gz`，并保持全量 v2 消息重复一致性断言），单元测试与 CI 均已恢复全绿。
- 剩余部分：仓库外历史基线 `158a40f/stage4/ui-animate/messages.jsonl.gz`（9/9 differ）与 `158a40f/stage4/pve-animate/a.jsonl.gz`（7/7 differ）在 `tools/equivalence.py verify` / `tools/wire.py verify` 时仍因录于 PR #125 之前而报告 `beat.cues: recorded <missing>, played [null,null,null]`（属于 PR #125 声明的 v2 节拍格式变更）。
- 建议：下次大改动画/会话前在仓库外基线目录补录一份基于当前 v2 节拍格式的新动画基线。
- 级别：P3（不影响主干单元测试、CI 或实际对局）。
- 来源：PR #125（`831ac10`）引入 v2 `beat['cues']`；PR #133 已关闭其中 `tests/test_session.py` 的单元测试失败部分。

### 206. 精灵的落脚线没有铺到的三处：桌面原版开/关动画、桌面开主题、横屏关动画

- 症状：2026-12-21 晚起的"精灵以脚下的一条线放"（`web/fx.js` 的 `feet_of`/`place_of`、`client.css` 竖屏的 `.pivot`）只铺在手机的两种布局上；下面三处精灵仍取格子的正中，矮的宝可梦（Diglett、Fan Rotom 一类）悬在半空，高矮看不出来：(1) 桌面尺寸的原版，开着动画（画布照老规矩）和关着动画都居中；(2) 桌面尺寸开着主题——主题的场景光环和 `web/arena.css` 的两只 `--arena-*-dy` 是照"精灵在格子正中"调的，落脚线一铺光环就错位，要连偏移一起重调；(3) 横屏关着动画——名牌钉死在窗口上，精灵单独挪会离开名牌。
- 位置：`web/fx.js` 的 `FEET_INSETS`（只写 'wide'/'tall' 两档；桌面取不到，落回正中）；`web/client.css` 的 `.pivot`（对齐只在竖屏改了）；`web/arena.css` 桌面段的 `--arena-my-dy`/`--arena-foe-dy`。
- 规则：场上的宝可梦站在地面，矮的也踩在地上。
- 影响：桌面尺寸的观感（用户 2026-12-21 说电脑版"差不多了"，未点名桌面；横屏关动画很少用）。
- 建议：桌面原版把 `FEET_INSETS` 加 'desktop' 一档（开动画；名牌开着动画本就跟画布走，`ui/fx_plan.py` 的 `plate_tops`）；主题桌面连两只 dy 重调后加同一档；横屏关动画把名牌的顶部也改成跟着画布算。
- 验证：2026-12-21 无头 Chromium，1672×941 原版关动画：Tangrowth 的图底 364 对它脚下的地面 430 上下，悬空约 66 像素（截图在仓库外这一轮的材料里）。
- 级别：P3（桌面观感、用户未点名；横屏关动画是少用的组合）。
- 来源：2026-12-21 晚手机侧四处跟进（本轮）实现时界定的范围，桌面留了原样。

### 207. 桌面上关掉 Animate 时，场地的房间中间还是原版自己那张场地图

- 症状：桌面尺寸开着主题、关掉动画（工具栏的 Animate）时，画布不再画，`#bg` 里原版的场地图露出来，正好盖在房间的正中——场景图只剩它四周的一圈，中间一张原版的图。开着动画时房间和画布是同一张场景图，没有这个问题。
- 位置：`web/client.css` 的 `[data-fx="on"] #bg > img { visibility: hidden }` 只在开着动画时藏原版的图；`web/arena.css` 没有主题下关动画的对应一条。
- 规则：主题的房间画的是主题的场景。
- 影响：桌面开主题、关动画的组合（PR #169 交付里就有，当时口头披露过、用户未答复）。
- 建议：一条 `[data-arena-theme] #window[data-fx="off"] #bg > img { visibility: hidden }`（关动画时藏原版的图；精灵是 `<img>` 自己的，在 `.pivot` 里，不受影响），一行样式。
- 验证：2026-12-21 无头 Chromium，1672×941，余烬关动画截图（fxoff_ember_battle.png，仓库外这一轮的材料）：房间中央一张原版的沙漠图，四周一圈余烬的场景。
- 级别：P3（少用的组合、观感问题、一行样式）。
- 来源：2026-12-21 对战窗口主题轮（PR #169）的验证发现，用户未答复。

### 208. 原版主题 1920×720 开着沙暴时见过一条极淡的竖缝（只见一次，没有复现）

- 症状：桌面尺寸（1920×720）、原版观感、开着动画，沙暴进行中，房间的画面上出现过一条极淡的竖缝——像两块画面拼接的地方没有对齐。只见到这一次，之后没能复现；出现的条件不明。
- 位置：没有定位。沙暴是 `web/fx.js` 在场地的画布上画的（`FIELD` 表里 `Sandstorm` 那一段）；当时的怀疑在画布拼接的地方，没有查到根因。
- 规则：房间是一张整的画。
- 影响：观感。只知道它和沙暴同时见到过一次。
- 建议：先复现再定位——固定种子，在 1920×720 原版开着沙暴，隔 200 毫秒连拍几十帧，逐列找纵向连成一条的不连续；拍到后对到画布的拼接处。
- 验证：没有。2026-12-23 无头 Chromium 里见到一次，那一轮的材料里没有它的截图。
- 级别：P3（极淡、只见一次、观感）。
- 来源：2026-12-23 对战窗口第 3 轮（PR #173）的回归验证里见到；做那一轮的后台会话没法问用户，没有登记。2026-12-24 按用户的话登记，修不修待定。

### 209. 余烬主题的桌面上，场地为 "Moves" 标题让位以后小了一圈：这个代价要不要接受

- 症状：PR #173 起余烬（Ember）主题在桌面尺寸上把横幅算进扣掉的高度（横幅 50 高，连边距 68），房间的底边离 "Moves" 标题 8 像素以上（原第 205 条：横幅被 Moves 盖住）。代价是场地小了一圈：1672×941 上缩放 1.281 → 1.21（房间 1066×474 → 1007×448），1920×720 上 0.84 → 0.81。黑曜和原版不变。
- 位置：`web/battle.js` 的 `_fit_field`（余烬的桌面上扣掉横幅的那一段）。
- 规则：主题的目标截图（`Arena_UI_Implementation` 包）里场地和横幅的大小关系。
- 影响：余烬桌面的观感——场地比目标截图略小（1672×941 上每一边小约 5.5%）。
- 建议：这是取舍，由用户定：接受就关掉这一条；不接受就要另找地方安放横幅（例如画进房间底沿的背景、不占高度），或者让横幅和 "Moves" 标题挨得近一点。
- 验证：2026-12-23 无头 Chromium，1672×941 和 1920×720，余烬与黑曜对照，改前、改后各量一遍：`fitstates.log`，整页截图各三个尺寸。数和截图另存在仓库外、不随轮次目录清掉的 `~/workspace/pbe_pending_evidence/209_ember_desktop_arena/`（`fitstates.log`，改前 `before_ember_*.png`、改后 `after_ember_*.png`）。
- 级别：P3（观感上的取舍，PR #173 的日志里声明过）。
- 来源：2026-12-23 对战窗口第 3 轮（PR #173）关掉原第 205 条时声明的代价；用户没有答复是否接受，2026-12-24 让登记。
