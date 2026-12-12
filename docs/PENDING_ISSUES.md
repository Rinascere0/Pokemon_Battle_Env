# 待修问题

已经发现、能复现、但还没有修的问题。修掉一条，就把它挪到 [`CHANGELOG.md`](CHANGELOG.md)。

每条写症状、位置、游戏（第七世代）里的规则、影响和验证方法；2026-12-02 起新记的条目还写级别（P0–P3）和来源，格式见 [`agent_docs/WORKFLOW.md`](agent_docs/WORKFLOW.md) 第 6 节。标注"验证"的结论都是 2026-11-29 在提交 `6a42c17` 的引擎上跑出来的，固定随机数用的是 `tests/test_engine_mold_breaker.py` 里的 `_Pinned`。2026-12-03（架构重构阶段 2g）起，原来写在 `Pokemon` 上、作用于一只宝可梦的方法（`damage`、`heal`、`add_status`、`add_vstate`、`end_turn`、`reset`、`use_item` 等）是 `engine/mon.py` 的函数，位置按现在的写；更早的条目里说的`Pokemon.某方法`、`self.某属性` 指的就是它们（`self` 是那只宝可梦 `pkm`）。同日（阶段 2h）起，`calc_dmg`、`check_useful`、`check_prior` 和 `calc_stat` 向对局问的事（威力、各项倍数、击中要害、命中、能不能打到、出手先后、能力值）在 `engine/queries.py`，这几条规则只留对对局做的事：条目里说伤害公式、命中和免疫、能力值的，位置写的是 `engine/queries.py` 的函数（`damage`、`accuracy`、`always_hits`、`stat_values`）。

第 1–18 条是这一轮修复过程中亲自复现的问题。第 19 条起是 2026-11-29 晚整体验证时补进来的：同一个引擎（`6a42c17`），规则对照过 Pokémon Showdown 的实现（npm 包 `@pkmn/sim` 0.11.0）和神奇宝贝百科，标注"验证"的同样是跑出来的，只是固定随机数换成了另一个替身，脚本不在仓库里。写"读代码"的是只看了代码、没有实际跑出来的。第 12 条复核后撤销。第 76、77 条是之后整理文档、用旧 AI 跑对局时顺带发现的，不属于整体验证。第 78、79 条是 2026-11-29 晚整理代理规则时顺带发现的。第 82–88 条是 2026-11-30、12-01 导入 Ubers、UU 队伍时发现的：标"验证"的同样跑过，日期写在各条里（第 82、84–88 条还写了引擎提交），脚本也不在仓库里。第 97–102 条是 2026-12-02 把对战设置移植到网页、给网页加手机布局时顺带发现的，各条里写了日期。这份清单不代表引擎的全部问题。

## 总览

「预置队伍里」一列，以及各条「影响」里说的套数，统计的是 2026-11-30 之前就有的 51 套预置队伍（001–051 号）。之后加入的预置队伍没有逐条核对，新队伍带不带这些问题以实际为准。第 82–88 条、第 90 条和第 103 条是例外：它们统计的是发现当时的全部预置队伍，各条里写了总数。第 174–193 条、第 195–198 条也是例外：它们统计的是 2026-12-11 的全部 500 套预置队伍（用项目自己的队伍解析 `lib/read_team.py` 逐套数的，一套队伍里带几次都算一套），各条里写了套数；第 199 条统计的是 2026-12-12 的全部 500 套，办法相同。

| 编号 | 问题 | 类别 | 预置队伍里 |
|------|------|------|------------|
| 1 | Nightmare 一用就崩 | 崩溃 | 无 |
| 3 | 极巨化形态体重为 0，Heavy Slam 除零 | 崩溃 | 无（没有极巨化目标） |
| 5 | Rest 带着异常也回满血 | 规则错误 | 1 套 |
| 6 | Yawn 完全无效 | 规则错误 | 无 |
| 7 | 睡着的宝可梦不能用 Snore | 规则错误 | 无 |
| 8 | 持续 1 回合的混乱没有任何效果 | 规则错误 | 1 套（Outrage） |
| 9 | 锁定类招式被打断时不结束 | 规则错误 | 1 套（Outrage） |
| 10 | Fly 蓄力回合能被打，攻击之后一直打不到 | 规则错误 | 4 套 |
| 11 | 第二次日光束要三回合 | 规则错误 | 3 套 |
| 12 | 对方换人的那一回合 Protect 失败（复核后撤销：符合规则，见该条） | 已撤销 | — |
| 13 | Uproar 每回合都扣 PP | 规则错误 | 无 |
| 15 | Smart AI 不按回合数判断对方的锁定何时结束 | AI | — |
| 18 | 16 个精灵的动态图仍然缺失 | 资源 | — |
| 19 | Moody 的宝可梦在场过一个回合就崩 | 崩溃 | 无 |
| 20 | Download 的宝可梦一入场就崩 | 崩溃 | 无 |
| 21 | Toxic Boost 的宝可梦用物理招就崩 | 崩溃 | 无 |
| 22 | Normalize 的宝可梦用任何招式都崩 | 崩溃 | 无 |
| 23 | Harvest 的宝可梦吃过树果后回合结束就崩 | 崩溃 | 无 |
| 24 | Future Sight / Doom Desire 当回合就打中，两回合后不再结算（一用就崩的部分已修，见 #17） | 规则错误 | 无 |
| 26 | 幻术的宝可梦受间接伤害时崩 | 崩溃 | 无 |
| 28 | Encore 结束后仍被锁在原来那一招 | 规则错误 | 1 套 |
| 29 | Destiny Bond 用过之后一直有效 | 规则错误 | 无 |
| 30 | Lock-On / Mind Reader 没有效果 | 规则错误 | 无 |
| 31 | Taunt 只拦住两个回合 | 规则错误 | 21 套 |
| 32 | Torment 和 Attract 不起作用 | 规则错误 | 无 |
| 33 | Focus Punch 没有蓄力回合 | 规则错误 | 无 |
| 34 | Truant 不生效 | 规则错误 | 无 |
| 35 | Hyper Beam 这类招式没有硬直回合 | 规则错误 | 无 |
| 36 | Struggle 打不到幽灵，也没有反伤 | 规则错误 | 没 PP 时 |
| 37 | Sleep Talk 扣错 PP，还能调出变化招式 | 规则错误 | 1 套 |
| 38 | Transform 之后和对方共用 PP | 规则错误 | 1 套 |
| 39 | Pain Split 把 HP 变成小数 | 规则错误 | 8 套 |
| 40 | No Guard 下所有招式必定 miss | 规则错误 | 无 |
| 41 | Baton Pass、Parting Shot、Healing Wish、Lunar Dance 没有效果 | 规则错误 | 4 套 |
| 42 | Tailwind、Safeguard、Mat Block、Mist、鬼系 Curse、Ingrain、Aqua Ring、Perish Song 没有效果 | 规则错误 | 2 套 |
| 43 | 另外 22 个变化招式没有任何处理 | 规则错误 | 1 套 |
| 44 | 威力为 0 的攻击招式只打 1 点伤害 | 规则错误 | 无 |
| 45 | 暴击不无视能力等级和墙 | 规则错误 | 每一局 |
| 46 | Sacred Sword 等招式不无视对方的强化 | 规则错误 | 11 套 |
| 47 | 场地的数值用的是第八世代的 | 规则错误 | 无 |
| 48 | 基础暴击率和混乱自击率用的是第六世代的值 | 规则错误 | 每一局 |
| 49 | 命中和闪避等级用了能力等级的公式 | 规则错误 | 每一局 |
| 50 | 伤害随机数不是 16 档 | 规则错误 | 每一局 |
| 51 | Shadow Tag 和 Magnet Pull 不困人 | 规则错误 | 2 套 |
| 52 | Sturdy 没有实现 | 规则错误 | 无 |
| 54 | Sand Force 无效，也不免疫沙暴伤害 | 规则错误 | 2 套 |
| 55 | Reckless 无效 | 规则错误 | 无 |
| 56 | Hustle 不加攻击 | 规则错误 | 无 |
| 57 | Big Pecks 保护的是攻击 | 规则错误 | 无 |
| 58 | Cute Charm 永远不触发 | 规则错误 | 无 |
| 59 | Oblivious 不拦截挑拨和着迷 | 规则错误 | 无 |
| 60 | Snow Cloak 拼成了 Snow Clock | 规则错误 | 无 |
| 61 | 清净之躯等特性不挡黏黏网 | 规则错误 | 1 套 |
| 62 | 冰属性会被冻结，电属性会被麻痹 | 规则错误 | 冰系 / 电系 |
| 63 | 冰冻时用能解冻的招式只提示不解冻 | 规则错误 | 18 套带这些招式 |
| 64 | 精神场地挡下了负先制的招式 | 规则错误 | 无 |
| 65 | Coba Berry 挂错了属性 | 规则错误 | 无 |
| 66 | 回合中途换上场的宝可梦，下一回合用 Fake Out 会失败 | 规则错误 | 5 套 |
| 67 | AI 对"对方刚上场"的判断和引擎不一致 | AI | — |
| 68 | Smart AI 的估值函数会消耗克隆体上的道具 | AI | — |
| 69 | 模拟里的引擎异常被吞掉，而且对局里不上报 | AI | — |
| 70 | Smart AI 没有把挣扎算进对方的行动 | AI | — |
| 73 | 口令明文传输 | 接口 | 联机模式 |
| 75 | 新建一局会消耗全局随机数 | 接口 | — |
| 76 | 旧的 BetaPlayer 在约四成的随机对局里崩在自己的代码里 | AI | 对 14、49、51 号连首发都选不出 |
| 77 | `ai/SMART_AI.md` 把已经撤销的第 12 条当成引擎偏差的例子 | 文档 | — |
| 78 | `plans/PROJECT_ANALYSIS.md` 是按旧版代码写的 | 文档 | — |
| 79 | `ai/arena.py` 带 `--game-seed` 时汇总行的队伍对数和场地不对 | 工程 | — |
| 80 | 中止对局的采集汇总可能误报标签与动作轨迹不对齐 | 工程 | 已复现于多组队伍 |
| 81 | Smart 教师采集的长进程池可能停滞 | 工程 | 多组队伍，根因未定位 |
| 82 | 八种专属 Z 石不在引擎的 Z 石表里，带它们点不出 Z 招式 | 规则错误 | 101 套 |
| 84 | Thick Club、Soul Dew、Bright Powder、Weakness Policy、Power Herb 五种道具没有任何效果 | 规则错误 | 43 套 |
| 85 | Heal Block 没有效果 | 规则错误 | 1 套（UU） |
| 86 | Magnet Rise 用过之后，不换下场就不会失效 | 规则错误 | 3 套（UU） |
| 87 | 外观形态的名字读不进来（Florges-White 这类） | 资源 | 无（430 号导入时改写） |
| 88 | 非幽灵系的 Curse 用完，对方身上一直带着"被诅咒"的标记 | 规则错误 | 29 套 |
| 89 | 联机时服务器不按分级配对，先到先配 | 工程 | —（联机的队伍由玩家自己选） |
| 90 | 预置队伍的分级跟着队伍集走，不是按禁用表：71 套带着所在分级禁用的宝可梦 | 资源 | 71 套（OU 42，UU 29） |
| 93 | 网页客户端是明文的 HTTP，服务器不检查 Host | 接口 | —（网页客户端） |
| 94 | 网页上没有观战，也没有棋谱列表 | 工程 | —（网页客户端） |
| 96 | 联机服务器有过一次两分钟不接受连接（只见到一次，没有复现） | 工程 | —（联机） |
| 97 | 高不过 560 的窗口里，网页对战设置悬停出来的配置浮层盖住旁边的卡片 | 工程 | —（网页客户端） |
| 98 | `icon.zip` 里 47 个条目不是图片：这些宝可梦在对战窗口的换人位上没有小头像 | 资源 | 无 |
| 99 | 九个名字的点、撇号、冒号和 é 留在键里，找不到自己的小头像 | 资源 | 无 |
| 100 | Gastrodon-East 在对战窗口的换人位上不退回 Gastrodon 的小头像 | 资源 | 2 套 |
| 102 | 引擎和旧 AI 的文件在 Python 3.8 以上编译时有 `SyntaxWarning`，`lib/read_team.py` 有转义序列的 `DeprecationWarning` | 工程 | — |
| 103 | Roar、Whirlwind、Dragon Tail、Circle Throw 换上来的宝可梦由被换下的一方挑，规则是随机 | 规则错误 | 118 套（按 500 套数） |
| 105 | 被 Roar 这类招式强制换下的宝可梦，在场下又发动一次逃出包带 | 规则错误 | 3 套（按 500 套数，带逃出包带的） |
| 106 | Emergency Exit 在混乱中打伤自己、被 Sheer Force 的招式打中时也换人，被 Mold Breaker 的招式打中时不换 | 规则错误 | 无（按 500 套数） |
| 108 | Unnerve 下树果隔一次算能力值才失效，对方没有 Unnerve 之后还在交替 | 规则错误 | 4 套（按 500 套数） |
| 109 | 首发的第一回合不判定能不能换人：Arena Trap 困不住第一回合的对方 | 规则错误 | 2 套（按 500 套数，带 Arena Trap 的） |
| 110 | Arena Trap 看的是带这个特性的宝可梦自己接不接地，不是对方 | 规则错误 | 2 套（按 500 套数，带 Arena Trap 的） |
| 111 | 座位的换人校验在两处和训练环境的掩码不一致：最后一只在场时收下换回它自己的动作，一只都不剩时收任何位置 | 接口 | — |
| 113 | 对局卡住时训练环境自己一直转：`BattleEnv._go_on` 没有上限 | 工程 | — |
| 115 | `tests/test_web_server.py` 跑完留下没关的文件和连接（三条 `ResourceWarning`） | 工程 | — |
| 116 | 旧 AI 给招式评分时不看命中率：三成命中的招和必中的招一个价 | AI | 472 套（按 500 套数，带命中率不到 100 % 的攻击招式的） |
| 117 | 旧 AI 把一击必杀的招按对方整条 HP 评分，不看它只有三成命中 | AI | 无（按 500 套数） |
| 118 | 对战窗口在一方输了、对局还没发 End 的时候就放开 Replay 和 Rematch：开着动画时最后一个节拍还在放就能点 | 工程 | — |
| 119 | 验收文档里冒烟 1b 的预期（`undecided: none`）和基线自己的结果对不上：默认的 20 局里每一遍都有 1 局打到回合上限 | 文档 | — |
| 120 | `tests/test_ui_lobby.py` 的"两个大厅在服务器上相遇"那条用例偶发失败：`[7, 5] != [6, 6]` | 工程 | — |
| 121 | 全量测试跑完之后进程偶尔不自己退出（三遍里见到一遍） | 工程 | — |
| 122 | 先读 AI 的第二眼给换不了的一方可换人：被磁力抓着的宝可梦照样换下去 | AI | 带 Magnet Pull 的队伍里会见（十局里 1,418 次） |
| 123 | 策略 AI 往假设对局的引擎对象上写自己的记号：引擎的 `clone()` 复制一个假设对局贵三倍 | 工程 | 只影响用时 |
| 124 | Air Lock、Cloud Nine 登场时不生效：引擎只在特性被换成它们的时候才记数；带它们的宝可梦下场之后，这一局再换的天气只公告、不生效 | 规则错误 | 15 套（按 500 套数，带这两个特性之一的） |
| 125 | Spiky Shield 在引擎里拼成了 `spikeshield`：连用不会失败，打它的攻击者也不掉血 | 规则错误 | 1 套（按 500 套数） |
| 126 | Desolate Land、Primordial Sea、Delta Stream 三个特性没有任何效果 | 规则错误 | 180 套（按 500 套数，带原始固拉多、原始盖欧卡的） |
| 127 | Pickpocket 写成了攻击方的 Magician：被打的一方带着它时不生效，带着它的攻击方反倒会偷道具 | 规则错误 | 8 套（按 500 套数，OU 7 套、Ubers 1 套） |
| 128 | 对方使用没有 `OppMove:` 版本的招式时，贴着一只宝可梦的特效上下也翻了（脚下的一团火到了头顶），方向类的图片是左右镜像、不是转过去 | 界面 | — |
| 129 | 贴着宝可梦的特效离它的距离不跟着场地缩放：只在一身上的片段保持像素数（手机上散得开），两只的片段按两个站位之间的线段缩放 | 界面 | — |
| 130 | `tests/test_equivalence.py` 的"引擎崩溃"那条用例按对象的地址计数，全量里偶发失败（一遍里见到一次） | 工程 | — |
| 131 | 对战动画方案和文档索引里阶段 B、C 的状态还停在 #59 合并之前（写着"在 PR #59 里""在 draft PR #59 里"） | 文档 | — |
| 132 | `main/server.py` 里的两处小卫生问题：一个没用到的 import（`QAbstractSocket`），一条状态行把 Disconnected 拼成了 Disconnectd | 工程 | — |
| 133 | 两条用例每跑一遍都往仓库的 `replays/` 里写回放文件：大厅的联机用例两个（两边对战窗口各存一份），网页的动画回放用例一个 | 工程 | — |
| 135 | 根 README 里对战窗口的截图（`docs/assets/images/gui_cur.jpg`）还是 #7 时候的界面：左下一列按钮，没有动画的三个按钮，也不是大厅里的那一页 | 文档 | — |
| 136 | 座位自己一方的随机时长也给了它：我方的睡眠回合、混乱和缠住的计数、替身的血量、还没发生的畏缩 | 接口 | — |
| 137 | 引擎把定长的易变状态留在倒下的宝可梦上，在那里不倒数 | 规则错误 | — |
| 138 | Laser Focus、Bide、Charge、Electrify、Helping Hand、Powder、Rage Powder、Snatch、Spotlight 九个变化招式没有任何效果：只写上一个没有人读的易变状态 | 规则错误 | 无（按 502 个队伍文件数） |
| 139 | Frisk 看出了什么、Incinerate 烧掉了什么，战报和观察都不说；被 Magician、Pickpocket 拿走道具的一方在观察里仍是"未知" | 接口 | — |
| 140 | 全套测试把 `tests/test_ui_setup.py` 的 `LocalBattleTests` 收集了两遍：`tests/test_ui_lobby.py` 按名字导入了这个用例类 | 工程 | — |
| 141 | 桌面的对战窗口在第一个状态到来以前底部六个换人位是白块（没有人给它们样式）；网页上是深色的 | 工程 | — |
| 142 | Gastrodon-East 在对战窗口的场地上没有图，场地两边的缩略图列里也是空的：形态没有自己的精灵图文件，对战窗口不退回物种的那一份（网页的控制台里是 404） | 资源 | 1 套（041）；之后加入的预置队伍里另有 093 |
| 143 | 战报里的英文措辞：四处 `it's`（应为 its），其中一处还把 poison 拼成 posion；宝可梦主人的 `'s` 前多一个空格；解冻写成 "is out of frozen!" | 界面 | — |
| 144 | Burn Up 用掉火属性以后战报里没有这一句：引擎报的 `remove_type` 事件在日志里没有对应的措辞，写好了的那一支因为重复的 `add_type` 永远走不到 | 界面 | 无（502 个队伍文件里没有带 Burn Up 的） |
| 145 | `main/client_ui.py` 里 ruff 的 44 条旧发现（没用到的 import 和局部变量、没有占位符的 f-string、多余的分号、`sys.path` 之后的 import 和星号导入） | 工程 | — |
| 146 | 页面上窗口不到 326 宽的手机（320×568）轮到出招时，顶上那句提示放不进它的框：最后一个字母被截掉 | 界面 | — |
| 147 | `plans/AI_EXPERIMENT_AUDIT_20261130.md` 里五个链接指向仓库之外：只有仓库恰好放在那个实验目录旁边时才通 | 文档 | — |
| 148 | 对局、服务器、客户端和窗口里五处写了定义、赋了值而没有人用的成员（`Client.key_id` 等；原有九处，4e 随线程版对局删了四处） | 工程 | — |
| 152 | 开着动画时桌面窗口的回合数、异常标记和 HP 要等下一条消息才更新；页面当场更新 | 界面 | — |
| 153 | 倒下那一下的 HP 条被同一节拍里后面的提示点冲掉，场上留着 `0.0%`（两头都有，Speed 4× 下偶发） | 界面 | — |
| 154 | 联机服务器停在一场刚认输的对局上时，对局的线程（4e 起是会话的线程）在 `game_end` 里 `KeyError` | 工程 | — |
| 155 | 桌面的联机窗口在第一条消息到来以前不显示 Waiting for a match…（页面显示） | 界面 | — |
| 156 | `plans/STAGE4_SESSION.md` 3.4 节说"联机线上走了 JSON，元组到了客户端是列表"，说得不准 | 文档 | — |
| 157 | 交答顺序影响结算顺序，确定性依赖线程调度：同样队伍、种子和动作，答案到达的先后变了，首发的先后和同速时谁先出手就变 | 工程 | — |
| 158 | 连打几局时，第二局起选首发那一问的状态里回合数是上一局打到的（会话两局之间不把 `Round` 归零；4e 之前是 `Game.mainloop`） | 工程 | — |
| 160 | 全套测试把 `LocalBattleTests` 收了两遍（`tests/test_ui_lobby.py` 为了用旁边的辅助函数导入了这个类）：报出的个数多 8 个，多跑一份 | 工程 | — |
| 161 | `main/client_ui.py` 导入时在标准输出打一行 `path <资源目录>`：桌面客户端每回启动都打，4c 起冒烟 3 的命令也打 | 工程 | — |
| 165 | `main/web_server.py` 说它只用标准库，导入它却要有 PyQt5 | 工程 | — |
| 163 | 联机：一个人在等对手的时候离开，之后来的两个客户端被放进两局，各等各的，碰不上 | 接口 | —（联机） |
| 166 | 一招还剩 1 点 PP 时对着有 Pressure 的对手用，PP 变成 −1，这一招就再也用不完 | 规则错误 | 4 套（012、014、039、045） |
| 167 | 联机：对局刚结束时有客户端断开，这一局第二个座位的战绩没有记进 Redis（会话的线程在 `game_end` 里 `KeyError`） | 接口 | — |
| 168 | 联机：等断开的座位回来的时候，服务器每秒在控制台上打一行 `wait reconnect` | 工程 | — |
| 169 | 联机：每次登录，服务器在控制台上打印口令的散列值 | 接口 | — |
| 170 | 联机：回到已结束的对局的页面，在网关说出这是哪一局之前点的重赛被丢掉（机器很忙时偶发；一条全套用例因此不稳定） | 接口 | — |
| 171 | `tools/ui_dump.py` 的 `cmd_run` 导入了 `tempfile` 而没有用到（ruff 报 F401） | 工程 | — |
| 172 | 登录对话框的辅助函数在定时器的槽里断言：对话框没有来的时候进程中止，这一轮其余用例的汇总也没了（已知的诱因 #99 修了） | 工程 | — |
| 173 | 价值头和策略一起训到底：留出对局上的误差在第 1 个 epoch 最低、之后个个 epoch 都更高，留下的那个价值头不比恒猜 0 好 | AI | — |
| 174 | 带替身的宝可梦的加速（Speed Boost）一发动，回合末就崩 | 崩溃 | 无（带 Speed Boost 的 22 套里，同一只带替身的没有） |
| 175 | Air Balloon 从不起作用：不接地，也不会被打爆 | 规则错误 | 3 套 |
| 176 | 重力（Gravity）之下地面系招式打不到任何宝可梦 | 规则错误 | 7 套（带 Gravity 的） |
| 177 | 电气地形也让不接地的宝可梦不会睡着 | 规则错误 | 18 套（带 Electric Surge 的） |
| 178 | Mind Blown 的使用者总是倒下 | 规则错误 | 1 套 |
| 179 | Morning Sun 不回血 | 规则错误 | 28 套 |
| 180 | 打倒对方的那一下：吸取类招式只回 1 点 HP，带反伤的招式反伤也只有 1 点 | 规则错误 | 带吸取类招式的 102 套、带反伤类招式的 102 套 |
| 181 | Eject Button 和 Red Card 被变化招式打中也会发动 | 规则错误 | Eject Button 3 套、Red Card 1 套 |
| 182 | Color Change 把宝可梦变成 `NoAttr` 属性 | 规则错误 | 无 |
| 183 | Big Root 让自我回复的招式也多回 30% | 规则错误 | 无 |
| 184 | 寄生种子对带 Magic Guard 的宝可梦没扣血，种下的一方却回了 1 点 | 规则错误 | Magic Guard 36 套、Leech Seed 72 套 |
| 185 | 被同命带走的宝可梦还会“发动”Moxie、Beast Boost、Battle Bond | 规则错误 | Battle Bond 26 套、Beast Boost 96 套、Moxie 3 套、Destiny Bond 8 套 |
| 186 | 另外十二个特性没有任何处理 | 规则错误 | Justified 37 套、Cursed Body 12 套、其余各 1 到 5 套 |
| 187 | 三个招式名在数据表里没有对应的招式，那几段代码永远走不到 | 规则错误 | 1 套 |
| 188 | 带句点、撇号、冒号或 é 的物种建不出宝可梦：Mr. Mime、Farfetch'd、Mime Jr.、Type: Null 这些进不了队伍 | 接口 | 无 |
| 189 | 一层墙和极光幕（Aurora Veil）叠在一起，伤害减到四分之一 | 规则错误 | 无 |
| 190 | 击中要害的一击照样被墙减半 | 规则错误 | Reflect 20 套、Light Screen 22 套 |
| 191 | Crafty Shield 什么变化招式也挡不住 | 规则错误 | 无 |
| 192 | Magnet Rise 永远不结束 | 规则错误 | 3 套（398、411、472 号） |
| 193 | 验收文档两处过时：已修的第 2 条还写成已知的崩溃，“四个对局驱动”还在 | 文档 | — |
| 194 | 网页服务器的两条用例机器很忙时偶发失败：一条等着收一帧等了 10 秒，一条数队列里的消息时早了一步 | 工程 | — |
| 195 | 击落、戏法和 Magician 拿得走带不走的东西：Sticky Hold 的道具、阿尔宙斯的石板、原始回归的宝珠 | 规则错误 | 石板 170 套、红宝珠 201 套、蓝宝珠 17 套、白金宝珠 32 套；Knock Off 194 套、Trick 27 套 |
| 196 | 戏法（Trick）的结算顺序反了：对方的东西先到自己手里——对方带超级石或 Z 石时自己多出一份，对方没带道具时把自己的送过去 | 规则错误 | Trick 27 套 |
| 197 | Thief 和 Covet 只有伤害，不拿对方的道具 | 规则错误 | 无 |
| 198 | 一只宝可梦写了五个招式：多出来的那几行悄悄丢掉，检查说合法，打的时候只有前四个 | 接口 | 无（3000 只都是四个招式） |
| 199 | Fairy Lock、Ion Deluge、Lucky Chant、Wide Guard 没有效果 | 规则错误 | 无（带 Plasma Fists 的 3 套：430、434、491 号，它只有伤害） |
| 200 | 网页服务器的又一条用例偶发失败：替电脑抽队伍的替身装在开局之后，抽得快的时候一次也没记到 | 工程 | — |
| 201 | `ai/arena.py` 一侧的玩家建不出来时汇总自己崩了（`KeyError: 'crashed_pid'`），本该列出的 `setup-error` 看不到 | 工程 | — |

## 一、会崩溃的（对局直接中断）

### 1. Nightmare 一用就崩

- 症状：对睡着的对手使用 Nightmare 就抛 `TypeError: string indices must be integers`，对局中断。
- 位置：`engine/mon.py`，`add_vstate` 的 nightmare 分支。`if pkm.status['slp'] > 0:` 把状态码当字典用。
- 规则：Nightmare 只对睡着的宝可梦有效。睡着期间每回合结束损失 1/4 最大 HP，醒来即结束。
- 影响：51 套预置队伍里没有带它的，自定义队伍会踩到。
- 连带：这一处修好后还有第二个问题。醒着的宝可梦身上若带着噩梦，回合结束照样扣 1/4 HP。这一条是给醒着的 Snorlax 直接设上噩梦验证的。
- 验证：Gengar 对睡着的 Snorlax 用 Nightmare。

### 3. 极巨化形态体重为 0，Heavy Slam 除零

- 症状：对 `*-Gmax` 形态用 Heavy Slam 或 Heat Crash，抛 `ZeroDivisionError: division by zero`。
- 位置：`data/pokedex.py` 里 `*-Gmax` 形态的体重是 0；`engine/queries.py` 的 `power` 里是 `user.weight / target.weight`。
- 影响：这是第七世代的引擎，正常对局里不会出现极巨化形态。但队伍表里写得进，`Venusaur-Gmax` 能通过解析。从图鉴里随机抽形态的工具和测试会踩到。
- 验证：Avalugg 对队伍表里的 Venusaur-Gmax 用 Heavy Slam。

### 19. Moody 的宝可梦在场过一个回合就崩

- 症状：带 Moody 的宝可梦在场过一个回合，回合结束时抛 `TypeError: sample() missing 1 required positional argument: 'k'`，对局中断。
- 位置：`engine/mon.py`，`end_turn` 的 Moody 分支，`random.sample([...])` 少传了抽几个。
- 规则：回合结束时随机把一项能力升 2 级，再随机把另一项降 1 级。
- 影响：预置队伍里没有。
- 验证：Mew 带 Moody 用一次 Tackle，回合结束即崩。

### 20. Download 的宝可梦一入场就崩

- 症状：首发带 Download，开局就抛 `AttributeError: 'Pokemon' object has no attribute 'SpD'`。
- 位置：`main/utils.py`，`Utils.switch_on` 的 Download 分支，`target.Def > target.SpD`；属性名是 `Sdef`。
- 规则：入场时比较对方的防御和特防，防御高就把自己的特攻升 1 级，否则升攻击（相同也升攻击）。
- 影响：预置队伍里没有。Porygon2、Porygon-Z 常带这个特性。
- 验证：Mew 带 Download 作为首发。

### 21. Toxic Boost 的宝可梦用物理招就崩

- 症状：抛 `AttributeError: 'Pokemon' object has no attribute 'poison'`。
- 位置：`engine/queries.py`，`damage` 的 Toxic Boost 分支，`user.poison or user.toxic`。宝可梦身上没有这两个属性，应该看 `status`。
- 规则：中毒或剧毒时，物理招式威力 ×1.5。
- 影响：预置队伍里没有。
- 验证：Mew 带 Toxic Boost 用 Tackle。

### 22. Normalize 的宝可梦用任何招式都崩

- 症状：抛 `TypeError: can't multiply sequence by non-int of type 'float'`。
- 位置：`main/utils.py`，`Utils.resolve_move` 的 Normalize 分支写成了 `sk_type *= 1.2`，本意是给威力乘 1.2。
- 规则：自己的招式全部变成一般属性，威力 ×1.2。
- 影响：预置队伍里没有。
- 验证：Mew 带 Normalize 用 Tackle。

### 23. Harvest 的宝可梦吃过树果后回合结束就崩

- 症状：抛 `TypeError: argument of type 'method' is not iterable`。
- 位置：`engine/mon.py`，`end_turn` 的 Harvest 分支，`'Berry' in pkm.use_item`。`use_item` 是 `engine/mon.py` 的函数，应该看 `used_item`。
- 规则：回合结束时有 50% 概率拿回本局用掉的树果，大晴天下是 100%。
- 影响：预置队伍里没有。
- 验证：Mew 带 Harvest 和 Sitrus Berry，被打到半血以下、吃过树果之后的那个回合结束。

### 24. Future Sight / Doom Desire 当回合就打中，两回合后不再结算

- 症状：用 Future Sight 或 Doom Desire 的当回合，对方立刻掉血；两回合之后什么也不发生。Xatu 对满血的 Magikarp 用 Future Sight，当回合就打掉 100%；Mew 对 Magikarp 用 Doom Desire，当回合打掉 62.3%，提示效果不好；对恶系的 Absol 用 Future Sight，当回合提示没有效果。
- 位置：`main/utils.py`，`Utils.effect_move`：先用 `add_future(...)` 把招式记下，接着按普通攻击招式的流程当回合结算伤害，属性相性照常算。`engine/mon.py` 的 `add_future` 记下的东西（字典的键还写成了内置函数 `round`）之后没有代码去读，只有换下时的 `reset` 把它清空。
- 规则：招式在两回合之后才命中，命中时不看属性相性，也不做命中判定；用的当回合不造成伤害。
- 影响：预置队伍里没有。
- 验证：Xatu 对首发用 Future Sight，当回合对方就掉血。2026-11-30 在 #17 的引擎上跑的。
- 已修的部分：原先首发还没换过时一用就崩（`AttributeError: 'Pokemon' object has no attribute 'future'`，`future` 只在换下时的 `reset()` 里初始化），#17 改为在 `__init__` 里初始化，回归测试是 `tests/test_engine_moves.py` 的 `FutureSightTests`。这一条原先写的"也没有任何代码结算它"不对，症状按这次复核的改了。

### 26. 幻术的宝可梦受间接伤害时崩

- 症状：带 Illusion 的宝可梦在回合结束吃中毒、灼伤、天气这类间接伤害时抛 `TypeError: can only concatenate str (not "NoneType") to str`，对局中断。由对方造成的间接伤害（反伤、凸凸头盔）不崩，但会解除幻术。
- 位置：`engine/mon.py`，`damage` 的 Illusion 分支。它不看有没有攻击者，就把 `actor=user` 交给日志，而间接伤害的 `user` 是 `None`。
- 规则：幻术只在被招式直接造成伤害时解除；中毒、灼伤、天气、反伤这类间接伤害不解除。
- 影响：预置队伍里没有。Zoroark 一中毒或一碰上沙暴，对局就卡死。
- 验证：Snorlax 带 Illusion，被下了毒，回合结束即崩。

### 174. 带替身的宝可梦的加速（Speed Boost）一发动，回合末就崩

- 症状：带 Speed Boost 的宝可梦身上有替身时，回合末轮到加速发动就抛 `AttributeError: 'str' object has no attribute 'pid'`。引擎里的异常没有人接，对局当场结束（会话按引擎崩溃收尾、窗口被告知对局结束：这一句是读代码，没有在窗口里试）。替身在一天，每个回合末都这样。
- 位置：`engine/mon.py:747–748` 的 `end_turn` 调的是 `boost(log, pkm, env, players, 'spe', 1, 'Speed Boost')`，把特性的名字当成“造成升降的那一只宝可梦”（参数 `src`）传了进去；`boost`（`engine/mon.py:427–430`）见宝可梦身上有替身、`src` 又不是 None，就发 `+substitute_block`、把 `src` 当作 `target`；`engine/events.py:106–107` 的 `spoken_of` 把它当座位去读 `.pid`。
- 规则：加速在自己的回合末照常发动；替身挡的是对方造成的，自己造成的上升不受影响（对照过 Pokémon Showdown 的实现：Speed Boost 是 `this.boost({ spe: 1 })`）。
- 影响：自己会用替身、又带 Speed Boost 的宝可梦（Ninjask 常这样配）。预置队伍里带 Speed Boost 的 22 套，同一只宝可梦同时带替身的没有，所以预置队伍之间打不到；自己组队会踩到。
- 连带：没有。
- 建议：调用处不要把名字传给 `src`（它要的是一只宝可梦）：传 None 或者传它自己；`boost` 里替身那一条同时改成 `src is not pkm` 才成立。替身到底挡哪些由别人造成的升降，迁特性的时候对着 Showdown 再核一遍。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出 `1`，随后第二条 `_turn` 之后栈的最后一行是 `AttributeError: 'str' object has no attribute 'pid'`：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _mon, _pivot, _team, _turn, FODDER
  g = _battle(_mon('Ninjask', None, 'Speed Boost', ['Substitute', 'Splash', 'Tackle', 'Bubble']), _team(FODDER))
  me = _pivot(g, 0)
  with _Pinned(): _turn(g, 'Splash', 'Splash')      # the round goes on; Speed Boost raised Spe
  print(me.stat_lv['spe'])
  with _Pinned(): _turn(g, 'Substitute', 'Splash')  # raises at the end of this round
  ```

  ```
  1
  ```

  `1` 是没有替身时加速发动后的速度等级；第二条 `_turn` 之后栈的最后一行是 `AttributeError: 'str' object has no attribute 'pid'`，最后一帧在 `engine/events.py` 的 `spoken_of`。
- 级别：P2（崩溃，但预置队伍碰不到）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

## 二、规则错误

### 5. Rest 带着异常也回满血

- 症状：烧伤的 Snorlax 半血时用 Rest，提示 "is already burned!"，异常还在，HP 却回满了。
- 位置：`engine/mon.py` 的 `add_status` 对"已经有异常"也返回 `True`，那里留着一句 `TODO: Differ between return True and Nolog`。`Utils.effect_move` 里 Rest 写的是 `elif add_status(self.log, user, env, players, 'slp', user):`，成立就回满血（阶段 2g 之前是 `elif user.add_status('slp', env): user.heal(perc=1)`）。
- 规则：带着其他异常时 Rest 失败，不回复。
- 影响：预置队伍 1 套带 Rest，实战里很常见。
- 建议：`add_status` 在"已经有异常"时返回 `False`。
- 相关：Rest 的睡眠回合数和普通睡眠一样随机（1–3 回合），游戏里固定 2 回合。这一条是读代码确认的。

### 6. Yawn 完全无效

- 症状：被用了 Yawn 的一方什么都不发生。没有日志，之后几回合也不会睡着。
- 位置：`engine/mon.py` 的 `add_vstate` 把 `vstatus['yawn']` 设成 2（时长来自招式数据），但回合末递减的名单 `vstatus_turn`（`lib/const.py`）里没有 `yawn`，也没有任何代码读它。`main/log.py` 也没有它的文案。
- 规则：目标这一回合不睡，下一回合结束时睡着。
- 影响：预置队伍里没有带它的。

### 7. 睡着的宝可梦不能用 Snore

- 症状：睡着的 Slowbro 选 Snore，只显示 "is fast asleep"，不造成伤害。
- 位置：`Utils.resolve_move` 的睡眠判定只放行 Sleep Talk。
- 规则：Snore 只能在睡着时使用，有伤害，30% 畏缩。
- 影响：预置队伍里没有带它的。

### 8. 持续 1 回合的混乱没有任何效果

- 症状：混乱的持续回合数随机 1–4。抽到 1（25%）时，施加混乱的那一回合末就被清零。较慢的一方用 Confuse Ray 时，对方这一回合已经行动过，结果等于没有被混乱。Outrage 结束后的疲劳混乱同理，四分之一是无效的。
- 位置：`engine/mon.py` 的 `add_vstate`（`turn = random.randint(1, 4)`）和 `end_turn`（当回合末就递减）。
- 规则：持续回合数从下一回合开始算。
- 验证：Quiet 的 Gengar 对更快的 Jolteon 用 Confuse Ray。随机数固定在 0.05（抽到 1 回合）时，回合结束后混乱已经是 0；固定在 0.95（4 回合）时还剩 3。

### 9. 锁定类招式被打断时不结束

- 症状：Outrage 的第二回合全身麻痹，第三回合仍被锁着继续出 Outrage，直到打满回合数才结束并陷入混乱。
- 位置：`Utils.resolve_move`。畏缩、睡眠、冰冻、麻痹、混乱自击、没有命中这几个分支直接返回，不动锁定。
- 规则（第五到第七世代）：Outrage 因为没有成功而中断时就结束，包括没命中、睡眠、麻痹、冰冻、畏缩、被守住、被免疫。Uproar 没有完整执行时使用者立刻安静下来。守住和免疫这两种引擎已经处理了。
- 验证：只复现了"全身麻痹"一种。其余几种按代码走的是同一条路径，没有单独验证。

### 10. Fly 蓄力回合能被打，攻击之后一直打不到

- 症状：Gyarados 用 Fly，第一回合（蓄力）就被 Iron Head 打掉血。第二回合攻击落地之后，接下来几回合对方的 Iron Head 一直是 "It didn't effect"，直到 Gyarados 再次用 Fly 或被换下。
- 位置：`Utils.check_useful` 对 `off_field` 的设置和判断。
- 规则：蓄力回合在场外，多数招式打不到。攻击回合落地，之后恢复正常。
- 影响：预置队伍 4 套带 Fly。Smart AI 是按这个实际行为建模的，修引擎时要同步。
- 例外（修的时候要对上）：蓄力回合里能打到它的招式。Fly / Bounce 是 Thunder、Hurricane、Gust、Twister、Sky Uppercut、Smack Down、Thousand Arrows（Gust、Twister 威力 ×2），Dig 是 Earthquake、Magnitude（威力 ×2）；Shadow Force、Phantom Force 没有例外。No Guard 的持有者和处于 Lock-On / Mind Reader 效果下的招式也能打到。引擎现在只放行了 Earthquake 和 Thunder，而且放行在了错误的回合。
- Dig、Bounce 走的是同一段代码，没有单独验证。

### 11. 第二次日光束要三回合

- 症状：Venusaur 第一次用 Solar Beam，两回合落地。紧接着再用一次，三回合才落地。
- 位置：`engine/mon.py` 的 `end_turn` 里蓄力计数器 `charge_round` 用完后没有清零。
- 规则：每次都是两回合。
- 影响：预置队伍 3 套带 Solar Beam。Smart AI 同样按实际行为建模了。

### 12. 对方换人的那一回合 Protect 失败（复核后撤销：符合规则，见该条）

- 原记录：我方换人、对方用 Protect（哪怕是第一次用），提示 "But it failed!"。当时认为与规则不符。
- 复核：这个行为符合规则。守住这类招式只在"本回合还有别的宝可梦要行动"时才成功。单打里对方主动换人，换人先结算，守住的使用者就是本回合最后一个行动的，所以失败。神奇宝贝百科"守住"页写的是"如果在本回合使用者最后行动，则招式会失败"；Pokémon Showdown 的实现（`@pkmn/sim` 0.11.0，`data/moves.js` 的 protect）是 `return !!this.queue.willAct() && this.runEvent('StallMove', pokemon)`。
- 结论：不用修，Smart AI 的建模是对的。引擎只处理了"对方换人"这一种情形，是简化，不是错误。

### 13. Uproar 每回合都扣 PP

- 症状：Uproar 三回合扣 3 点 PP。
- 位置：`Utils.resolve_move` 开头的 `loss_pp`。
- 规则：Uproar 只在第一回合扣 PP。Outrage 等其他锁定类招式的规则没有核对。
- 影响：小。

#### 状态与回合流程

### 28. Encore 结束后仍被锁在原来那一招

- 症状：Encore 的 3 回合结束后，招式掩码还是只有被锁的那一招可用，直到换人为止。直接把别的招式交给引擎是能用的，但界面和 AI 看的都是掩码。
- 位置：`engine/mon.py`，`add_vstate` 的 encore 分支把要锁的招式写进了 `lock_move`，和 Outrage 的锁定共用一个字段；Encore 到期时没有东西清掉它。`engine/legality.py` 的 `move_limits` 按 `lock_move` 生成掩码（回合末由 `engine/mon.py` 的 `finish_turn` 问它）。
- 规则：Encore 持续 3 回合，到期后恢复自由选择。被锁的招式没有 PP 或使用失败时立刻结束。对方本回合还没行动过时 Encore 失败。
- 连带：对方还没行动时引擎不判失败，照常记下 Encore，但锁的对象是空的，等于什么都不锁。
- 影响：预置队伍 1 套带 Encore。
- 验证：更快的 Electrode 对用过 Tackle 的 Mew 用 Encore，再过 3 回合，`lock_move` 还是 `'Tackle'`，掩码是 `[True, False, False, False]`。

### 29. Destiny Bond 用过之后一直有效

- 症状：用过一次 Destiny Bond 之后，直到换下场为止，它每一次被击倒都会带走击倒它的对手。
- 位置：`lib/const.py` 的 `vstatus_turn` 里没有 `destinybond`，回合结束不会递减；只有换下时的 `reset()` 会清。
- 规则：效果持续到使用者的下一次行动。第七世代里连续使用会失败。
- 影响：预置队伍里没有。
- 验证：Mew 用 Destiny Bond，之后空过两回合，`vstatus['destinybond']` 还是 1。

### 30. Lock-On / Mind Reader 没有效果

- 症状：用了 Lock-On 或 Mind Reader，下一回合的招式照样会 miss。
- 位置：两招的原因不同，结果一样。Mind Reader 的数据里没有时长，`add_vstate` 记成 1，而 `lib/const.py` 的 `vstatus_turn` 里有 `lockon`，施加的当回合末就减到 0。Lock-On 的时长是 2，能留到下一回合，但 `engine/queries.py` 的 `always_hits` 一看有 `lockon` 就说打得中，`main/utils.py` 的 `check_useful` 就走"必定命中"那一行，也就是第 40 条的 `return True`，同样等于 miss。
- 规则：下一回合自己对目标的招式必定命中，对蓄力中的目标也有效。
- 影响：预置队伍里没有。
- 验证：Mew 先用 Mind Reader 或 Lock-On，下一回合用 Blizzard（命中 70），固定随机数 0.9，两招都 miss。

### 31. Taunt 只拦住两个回合

- 症状：更快的一方用 Taunt，对方之后只有两回合不能选变化招式，第三回合就恢复了，日志里 "taunt ended" 出现在第二回合末。
- 位置：和第 8 条是同一个原因。持续回合数在施加的那一回合末就开始递减，而那时被挑拨的一方还没行动。
- 规则：Taunt 持续 3 回合。对方本回合还没行动时，从本回合算起。
- 影响：预置队伍 21 套带 Taunt。这一条和第 8 条是这一批里影响面最大的。
- 验证：Jolly 的 Electrode 对 Mew 用 Taunt，之后三回合每回合都选 Swords Dance，只有前两回合被拦。

### 32. Torment 和 Attract 不起作用

- 症状：被 Torment 的宝可梦可以连续用同一招；被 Attract 的每回合都能行动。
- 位置：`vstatus['torment']` 和 `vstatus['attract']` 写进去之后，引擎里没有任何地方读它们。
- 规则：Torment 持续 3 回合，期间不能连续两回合用同一招。Attract 让对方每回合有 50% 概率无法行动，直到任一方下场。
- 影响：预置队伍里没有。
- 验证：被 Torment 后连续三回合用 Tackle，三次都打出来了；被 Attract 后两回合都正常行动。

### 33. Focus Punch 没有蓄力回合

- 症状：Focus Punch 直接以 150 威力、先制度 −3 打出去，先被打到也照打不误。
- 位置：`main/utils.py` 没有 Focus Punch 的处理。招式数据里它靠 `condition` 表达蓄力，引擎只认 `flags` 里的 `charge`。
- 规则：先制度 −3。回合开始时蓄力，之后被招式击中就散失注意力，这一回合不能攻击；没被打到才攻击。
- 影响：预置队伍里没有。
- 验证：更快的 Electrode 用 Tackle 打了 Mew 之后，Mew 的 Focus Punch 照常命中。

### 34. Truant 不生效

- 症状：带 Truant 的宝可梦每回合都能行动。
- 位置：`engine/legality.py` 的 `can_choose`（回合末 `engine/mon.py` 的 `finish_turn` 问它，记在 `can_gen_move` 上）算了，但引擎、界面、AI 都不读它。
- 规则：每两回合只能行动一回合。
- 影响：预置队伍里没有。Slaking 会变成没有代价的 670 种族值。
- 验证：带 Truant 的 Mew 连续四回合用 Tackle，四次都打出来了。

### 35. Hyper Beam 这类招式没有硬直回合

- 症状：Hyper Beam、Giga Impact 等用完，下一回合照常行动。招式数据用 `self: {volatileStatus: 'mustrecharge'}` 表示硬直，引擎把它记进了 `vstatus['mustrecharge']`，也把 `can_gen_action` 算成了 `False`，但没有任何代码读它，也没有代码在硬直之后清掉它。
- 位置：`engine/legality.py` 的 `can_act`（回合末 `engine/mon.py` 的 `finish_turn` 问它，记在 `can_gen_action` 上）；`lib/const.py` 的 `vstatus_turn` 里没有 `mustrecharge`。
- 规则：使用后的下一回合不能行动，也不能换人。
- 影响：预置队伍里没有。
- 验证：Mew 用 Hyper Beam，下一回合用 Tackle，照常打出。

### 36. Struggle 打不到幽灵，也没有反伤

- 症状：没有 PP 时用 Struggle，对幽灵属性是 "It didn't effect"，使用的人自己也不掉血。
- 位置：`engine/actions.py` 的 `take_move`（`Player.check_valid_action` 问它；阶段 3c 之前写在 `main/player.py` 里）把招式换成 `Moves['struggle']` 之后，它按普通招式结算：数据里它的属性是 Normal；`struggleRecoil` 没有代码读。
- 规则：Struggle 没有属性，不受属性相性影响，幽灵也吃；使用后损失最大 HP 的 1/4，魔法防守也挡不住。
- 影响：所有拖到没 PP 的对局。
- 连带（2026-12-01）：`Game.mainloop` 没有回合上限（`BattleEnv` 有 `max_rounds`）。双方最后一只都是幽灵系、又都没有 PP 时，谁也打不到谁，对局就一直打下去：电脑对电脑的随机对局 170 局里有 7 局 12–20 秒后还在打，都在第 1100 回合以后。人机对战和联机用的是同一个循环。修掉这一条，这类对局就能分出胜负；要不要另加回合上限是另一件事。（2026-12-09，重构阶段 4e：`Game.mainloop` 删除了，会话的 `Session._game` 同样没有回合上限，这一部分照旧；下面的脚本改成了会话的打法，在 4e 的树上 50 局里 20 秒后还在打的一遍有 1 局、一遍有 4 局，都在第 7,300 回合以后。）
- 验证：把 Mew 的 PP 清零，对 Gengar 用 Struggle。竞技场里拖到回合上限的一局（2026-12-04 记；冒烟 1b 在默认种子下踩到的就是它，见 [`agent_docs/ACCEPTANCE.md`](agent_docs/ACCEPTANCE.md) 第 8 节）：从仓库根目录跑 `python ai/arena.py --a RandomPlayer --b AlphaPlayer --game-seed 62364611 --teams 209,329 --workers 1`，打印 `undecided: {'timeout': 1}`：双方最后一只 Magearna 和 Bronzong 从第 180 回合起都只用 Struggle、靠 Leftovers 回血，拖满 300 回合；这一条修掉以后它应当分出胜负。连带的那一部分，从仓库根目录跑：

  ```python
  import os
  os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
  from main.game import Game
  from main.client import Client
  from session.match import play
  for k in range(50):
      game = Game(mode='test', ai_level='random'); game.game_nums = 1; game.log.set_latency(0)
      game.set_client(Client(0)); game.set_client(Client(1))
      session = play(game); session.join(20)
      if session.running: print(k, 'still on at round', game.Round)
      game.shutdown_and_join()
  ```

### 37. Sleep Talk 扣错 PP，还能调出变化招式

- 症状：扣的是被调出来的招式的 PP，Sleep Talk 自己的 PP 不动；招式表里有变化招式时也可能调出来。
- 位置：`main/utils.py` 的 `resolve_move`，睡梦中的 Sleep Talk 把 `move` 换成了被调的招式，之后照常扣 PP。`engine/mon.py` 的 `get_random_move` 只排除了 Sleep Talk 自己。
- 规则：消耗 Sleep Talk 自己的 PP（基础 10），被调的招式不扣 PP；只会调出攻击招式。
- 影响：预置队伍 1 套带 Sleep Talk。
- 验证：睡着的 Mew 连用三次 Sleep Talk，招式表是 Sleep Talk / Splash / Splash / Splash。Sleep Talk 的 PP 还是 16，两个 Splash 各少了 3，日志里调出来的也是 Splash。

### 38. Transform 之后和对方共用 PP

- 症状：变身之后自己和对方的 PP 是同一个列表，自己每用一招，对方那一招的 PP 也跟着少。复制来的 PP 是对方当前的 PP，不是每招 5 点。
- 位置：`engine/mon.py`，`transpose`，`pkm.pp = target.pp`。`moves`、`move_infos`、`maxpp` 也是直接引用对方的列表；`attr`（属性表）也是，2026-12-02 写架构重构的可复制内核时读代码看到：变身之后对其中一只用 Trick-or-Treat、Forest's Curse、Burn Up 这类原地改属性表的招，两只的属性一起变。
- 规则：复制来的招式各有 5 点 PP，和对方无关。
- 影响：预置队伍 1 套带 Transform（Ditto）。
- 验证：Ditto 对 Shuckle 变身后用 Tackle，Shuckle 那一招的 PP 从 56 变成 55。

### 39. Pain Split 把 HP 变成小数

- 症状：之后双方的 HP 是浮点数（比如 `349.0`）。
- 位置：`main/utils.py` 的 `effect_move`，Pain Split 分支，`avg_hp = (user.HP + target.HP) / 2`。
- 规则：双方当前 HP 的平均值向下取整，再各自不超过最大 HP。
- 影响：预置队伍 8 套带 Pain Split。目前没发现它引起的崩溃，但比较 HP 的地方都在拿浮点数比。
- 验证：Mew（404 HP）对 Shuckle（244 HP）用 Pain Split，Mew 的 HP 变成 `349.0`。

### 40. No Guard 下所有招式必定 miss

- 症状：任意一方带 No Guard，招式就全部 miss，提示 "avoided the attack"。
- 位置：`main/utils.py` 的 `check_useful`，必定命中时（`engine/queries.py` 的 `always_hits` 说的）写的是 `return True`。`True == 1`，而返回值 1 是 `Miss`。Lock-On 走的也是这一行。
- 规则：No Guard 的持有者和攻击它的对方，招式必定命中；不绕过属性免疫和守住。
- 影响：预置队伍里没有。Machamp、Golurk 一上场就废了。
- 验证：Machamp 带 No Guard 用 Dynamic Punch（命中 50），固定随机数 0.2，结果 miss；换成 Guts 就命中。

### 66. 回合中途换上场的宝可梦，下一回合用 Fake Out 会失败

- 症状：宝可梦在回合中途换上场（主动换人），下一回合用 Fake Out 或 First Impression 会失败。首发和替补倒下的宝可梦上场之后都正常。
- 位置：`main/utils.py` 的 `resolve_move`，`if move['name'] in ['Fake Out', 'First Impression'] and not user.switch_on`。换人时 `switch_on` 记成 `True`；可是同一次 `step_turn` 的末尾会对场上所有宝可梦调用 `end_turn`，这时入场特性已经触发过、`activate` 已经是 `False`，`end_turn` 就把 `switch_on` 清掉了。替补倒下的宝可梦是在回合结束之后才上场的，没有再经过 `end_turn`，所以不受影响。
- 规则：这两招只在使用者上场后第一次行动时有效，和怎么上场无关。Pokémon Showdown 的实现（`@pkmn/sim` 0.11.0，`data/moves.js` 的 fakeout）是 `if (source.activeMoveActions > 1) return false`：这个计数在每次上场时清零，每行动一次加一。
- 影响：预置队伍 5 套带这两招。Smart AI 对这一点的判断和引擎不一致，见第 67 条。
- 验证：第 1 回合 Mew 主动换上另一只 Mew，第 2 回合用 Fake Out，失败。两个对照：首发在第 1 回合用，命中；首发放倒之后替补上场，下一回合用，命中。U-turn、Dragon Tail 这类招式带来的换人走的是同一条路，没有单独验证。

### 86. Magnet Rise 用过之后，不换下场就不会失效

- 症状：Magnet Rise 的地面免疫应该只管 3 回合。引擎里 `magnetrise` 一用就设成 5，之后没有任何地方把它减下去：连吃 6 回合 Earthquake 都是"没有效果"，第 8 回合末还是 5。换下场再上场才清掉。
- 位置：`engine/mon.py` 的 `add_vstate` 按招式数据里的 `condition.duration` 把它设成 5；`end_turn` 只给 `lib/const.py` 的 `vstatus_turn` 名单里的状态每回合减 1，名单里没有 `magnetrise`；`lib/functions.py` 的 `imm_ground` 只要它不是 0 就给地面免疫。Telekinesis 是同一个机理，也不在名单里（读代码，没有单独验证）。
- 规则：使用后的 3 回合内（含当回合）不受地面招式影响，换下场即解除。
- 影响：预置队伍 3 套（398、411、472 号的 Klefki），UU 预置带进来的。这些对局里，Klefki 只要不换下场就免疫所有地面招式。
- 验证：2026-12-01，`master` `fc6f35b` 的引擎加上这批预置队伍。472 号的 Klefki 第一回合用 Magnet Rise，之后每回合铺一次 Spikes，对面的 Excadrill 每回合用 Earthquake：第 2 到第 7 回合都是 `It didn't effect`，Klefki 的 HP 不掉。另一局里每回合读 `magnetrise`，8 回合都是 5；换下场再回来是 0。

### 88. 非幽灵系的 Curse 用完，对方身上一直带着"被诅咒"的标记

- 症状：Scizor-Mega、Snorlax 这些非幽灵系的宝可梦用 Curse，自己的攻击、防御 +1、速度 −1 是对的，但对方身上也被记上了一个 `curse` 状态（值 10000），换下场再上场也不清除。这个标记在引擎里不扣血，影响的是看状态的三处：界面把它显示成 Cursed（`main/client_ui.py`），神经网络观测的 volatile 状态一段里有它（`ai/neural/encode.py` 的 `VSTATUS`），Smart AI 的估值把带着它的宝可梦当成每回合掉 1/4 HP，扣 0.25 乘系数（`ai/smart_ai/evaluate.py` 的 `mon_value`）。后三处是读代码。
- 位置：`main/utils.py` 的 `effect_move`。招式数据里 Curse 带 `volatileStatus: 'Curse'`，变化招式的通用分支 `if 'volatileStatus' in move` 不看使用者的属性就给 `target` 加上；前面按招式名分支的那一段（`if move['name'] == 'Curse'`）只给幽灵系加。幽灵系用的时候同一个标记被加了两次，非幽灵系用的时候被加了一次。
- 规则：非幽灵系的 Curse 只影响使用者（攻击、防御 +1，速度 −1），对方不会被加上任何状态。
- 影响：带 Curse 的预置队伍 29 套、共 30 只宝可梦（Scizor-Mega 18，Quagsire、Ho-Oh、Snorlax 各 3，Aggron-Mega 2，Hippowdon 1），全是非幽灵系在用。对局的伤害和结算不受影响（引擎本来就不给 `curse` 标记扣血，见第 42 条）；受影响的是显示和 AI 的判断：面对 Curse 使用者的那一只，不管是 Smart AI 自己的还是对方的，估值都被压低一截。
- 建议：通用分支跳过 Curse，交给按招式名的那一段。
- 验证：2026-12-01，`master` `fc6f35b` 的引擎加上这批预置队伍。027 号的 Scizor 对 Magikarp 用 Curse：Scizor 的能力等级是攻击 +1、防御 +1、速度 −1，Magikarp 的 `vstatus['curse']` 是 10000；下一回合还是 10000；Magikarp 换下场再上场，还是 10000。

### 177. 电气地形也让不接地的宝可梦不会睡着

- 症状：场上是电气地形时，不接地的宝可梦（飞行属性、飘浮）也不会睡着：对它用催眠的招式，战报说 “was protected by Electric Terrain!”。薄雾地形那一条是对的（不接地的照常睡着）。
- 位置：`engine/mon.py:223–224`，`if not imm_ground(pkm, env) and env.terrain == 'mistyterrain' or env.terrain == 'electricterrain' and status == 'slp'`：接地判定只管薄雾地形那半句，电气地形那半句对谁都成立。
- 规则：电气地形之下只有接地的宝可梦不会睡着。对照过 Pokémon Showdown 的实现（`target.isGrounded()`）。
- 影响：500 套预置队伍里带 Electric Surge 的 18 套（Tapu Koko，一上场就是电气地形）；对面带着催眠招式（Spore 17 套、Hypnosis 1 套）、又对不接地的宝可梦用的时候见得到。
- 连带：第 176 条修好以后，这一句电气地形那半句在重力之下也会跟着错，要一起改。
- 建议：两半句分开写，各自带接地判定。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  foe = _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Electric Terrain', 'Misty Terrain', 'Sleep Powder', 'Splash']))
  seen = []
  for terrain in ('Electric Terrain', 'Misty Terrain'):    # Bronzong hovers: it is not grounded
      g = _battle(_mon('Bronzong', None, 'Levitate', ['Splash', 'Tackle', 'Bubble', 'Growl']), foe)
      me = _pivot(g, 0)
      with _Pinned(): _turn(g, 'Splash', terrain)
      with _Pinned(): lines = _turn(g, 'Splash', 'Sleep Powder')
      seen.append((terrain, me.status, [line for line in lines if 'Terrain' in line]))
  print(seen)
  ```

  ```
  [('Electric Terrain', None, ["Satoshi 's Bronzong was protected by Electric Terrain!"]), ('Misty Terrain', 'slp', [])]
  ```

  前一个是电气地形：Bronzong 被保护了（错）；后一个是薄雾地形：它睡着了（对）。
- 级别：P3（规则错误，只在电气地形下对不接地的宝可梦用催眠招式时见到）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 192. Magnet Rise 永远不结束

- 症状：用了 Magnet Rise，只要不换下，地面系招式一直打不到它。
- 位置：`vstatus['magnetrise']` 设成数据里的时长（`engine/mon.py:315–317`，数据里写的是 5），而它不在每回合末减一的名单里（`lib/const.py:74` 的 `vstatus_turn`），没有谁给它减。
- 规则：Magnet Rise 持续 3 回合，用它的那一回合算第一回合，之后失效。
- 影响：500 套预置队伍里带 Magnet Rise 的 3 套（398、411、472 号）。
- 连带：Telekinesis 的计数也从不减，而且它并不让对方接地——飘浮的宝可梦被用了 Telekinesis 之后 Earthquake 照样打不到（2026-12-11 跑过）。预置队伍里没有带它的。
- 建议：这两个状态归到“按回合计”，交给统一的计时（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md) 3.6 节）。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  g = _battle(_mon('Bronzong', None, 'Heatproof', ['Magnet Rise', 'Splash', 'Tackle', 'Bubble']),
              _team(_block('Flygon', 'Leftovers', 'Levitate', ['Earthquake', 'Splash', 'Tackle', 'Bubble'])))
  me = _pivot(g, 0)
  with _Pinned(): _turn(g, 'Magnet Rise', 'Splash')      # the first of its turns
  before = me.HP
  for _ in range(2, 9):                                  # seven more rounds of Earthquake
      with _Pinned(): lines = _turn(g, 'Splash', 'Earthquake')
  print(before - me.HP, me.vstatus['magnetrise'], [line for line in lines if "didn't" in line])
  ```

  ```
  0 5 ["It didn't effect Satoshi 's Bronzong ..."]
  ```

  又挨了七个回合的 Earthquake：HP 一点没掉，`magnetrise` 的计数还是设上去的那个数。
- 级别：P3（规则错误，预置队伍里 3 套会见）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

#### 整招没有效果

### 41. Baton Pass、Parting Shot、Healing Wish、Lunar Dance 没有效果

- 症状：
  - Baton Pass：提示"使用了"，人不换，强化也不传。代码里招式名写成了 `'Boton Pass'`。
  - Parting Shot：对方的能力不降，自己也不换。
  - Healing Wish / Lunar Dance：使用者倒下，但换上来的宝可梦不回血、异常也不解。
- 位置：`main/utils.py`。Baton Pass 的分支写成了 `'Boton Pass'`，等于没有。Parting Shot 在引擎里没有任何处理，招式数据里的 `selfSwitch` 没有代码读。Healing Wish / Lunar Dance 先在 `resolve_move` 开头让使用者倒下，走不到后面写 `slotCondition` 的地方。
- 规则：Baton Pass 换人，并把能力等级和大部分回合内状态传给换上来的宝可梦。Parting Shot 让对方的攻击、特防各降 1 级，然后换人。Healing Wish / Lunar Dance 的使用者倒下，之后换上来的宝可梦回满 HP 并解除异常，Lunar Dance 还回复 PP。
- 影响：预置队伍 4 套带 Healing Wish。
- 连带：Z-Parting Shot 的 Z 效果（之后换上来的宝可梦回满 HP 并解除异常）原先一用就崩，#17 补上了，记在这一方的场地状态里，下一次换人时结算。换人本身仍然没有实现（本条）。
- 验证：分别用这四招。Baton Pass 后场上的还是原来那只；Parting Shot 后对方的攻击、特防等级都是 0；Healing Wish / Lunar Dance 后这一侧的 slot condition 是空的。

### 42. Tailwind、Safeguard、Mat Block、Mist、鬼系 Curse、Ingrain、Aqua Ring、Perish Song 没有效果

- 症状：
  - Tailwind：速度不变。
  - Safeguard：之后照样被下异常。
  - Mat Block：当回合对方的攻击照常命中，回合末就消失了。
  - 鬼系的 Curse：使用者掉一半 HP，对方不掉血。
  - Ingrain、Aqua Ring：不回血，Ingrain 也不困住自己。
  - Perish Song：什么都不会发生。
  - Mist：读代码确认没有效果。
- 位置：`main/env.py` 只给这些状态记回合数；`engine/queries.py` 的 `stat_values`（`Pokemon.calc_stat` 问的）、`engine/mon.py` 的 `add_status` 和 `end_turn`、`Utils.check_useful` 里都不读它们。Mat Block 的时长是 1，当回合末就被 `Env.step` 减到 0。
- 规则：Tailwind 4 回合内己方速度翻倍。Safeguard 5 回合内己方不被变化招式造成异常。Mat Block 在当回合挡下对方全队的攻击招式。Mist 5 回合内己方的能力等级不被对方降低。鬼系的 Curse 让对方每回合结束损失最大 HP 的 1/4。Ingrain 每回合回复 1/16，且不能主动换人；Aqua Ring 每回合回复 1/8。Perish Song 让场上所有宝可梦在 3 回合后倒下，隔音特性的不受影响。
- 影响：预置队伍 2 套（Tailwind 1、Curse 1）。
- 验证：逐个用，看速度、异常状态、HP 和日志。

### 43. 另外 22 个变化招式没有任何处理

- 症状：这些招式提示"使用了"，除此之外什么都不发生：After You、Quash、Instruct、Power Split、Guard Split、Psycho Shift、Entrainment、Bestow、Switcheroo、Venom Drench、Refresh、Acupressure、Camouflage、Copycat、Me First、Mimic、Mirror Move、Nature Power、Assist、Recycle、Reflect Type、Spite。
- 位置：`main/utils.py` 的 `effect_move`，变化招式那一支只认数据里的几个字段和四十来个招式名，这 22 个都不在。
- 规则：各自的常规效果。其中 Refresh 解除自己的中毒、灼伤、麻痹。
- 影响：预置队伍 1 套带 Refresh。
- 验证：逐个用，比对用之前和用之后双方全部宝可梦和场地的状态（HP、能力等级、异常、特性、道具、招式、场地、天气、在场位置），22 个都没有变化。

### 44. 威力为 0 的攻击招式只打 1 点伤害

- 症状：Super Fang、Flail、Beat Up、Wring Out、Punishment、Frustration 打满血的 Shuckle，都只掉 1 点 HP。
- 位置：`engine/queries.py` 的 `damage` 按 `basePower` 算伤害，这几招在数据里的威力是 0，需要单独算，引擎里没有对应的分支。Reversal、Crush Grip 走的是同一条路，没有单独验证。
- 规则：Super Fang 把对方的当前 HP 减半。Flail / Reversal 按自己剩余 HP 算威力（20 到 200）。Beat Up 按队里每只能战的宝可梦各打一下。Wring Out / Crush Grip 按对方剩余 HP 算威力。Punishment 按对方能力等级之和算威力，最高 200。
- 影响：预置队伍里没有。
- 验证：Mew 对满血的 Shuckle 用这几招，看 HP 变化。

### 85. Heal Block 没有效果

- 症状：对方用了 Heal Block，被指定的一方身上记上了 `healblock`，但之后 Recover 这类回血照样有效。日志只有"使用了"一句。
- 位置：`engine/mon.py` 的 `add_vstate` 把计数设上（每回合减 1，`lib/const.py` 的 `vstatus_turn` 里有它）；引擎里读它的只有两处，替身挡住它和 Mental Herb 解掉它。回血走的 `engine/mon.py` 的 `heal` 不看它。
- 规则：被指定的宝可梦 5 回合内不能恢复 HP，也用不出替身。
- 影响：预置队伍 1 套（458 号的 Klefki），UU 预置带进来的。
- 验证：2026-12-01，`master` `fc6f35b` 的引擎加上这批预置队伍。458 号的 Klefki 用 Heal Block，对面的 Alomomola 接着每回合用 Recover：`healblock` 从 4 逐回合减到 0，HP 照样回满。

### 179. Morning Sun 不回血

- 症状：用了 Morning Sun，HP 不变，战报里连“回复了多少”都没有；Synthesis、Moonlight 照常回。
- 位置：`main/utils.py:1033`：按天气回血的那三个名字写成了 `['Sunlight', 'Moonlight', 'Synthesis']`，没有 Morning Sun；它那一行数据里又没有 `heal` 字段（只有 `flags` 里的 `heal`），走到 `main/utils.py:1045` 的 `elif 'heal' in move` 也是 0。
- 规则：Morning Sun 回最大 HP 的 1/2，晴天 2/3，别的天气 1/4。对照过 Pokémon Showdown 的实现。
- 影响：500 套预置队伍里带 Morning Sun 的 28 套：这一招等于白带。
- 连带：没有。
- 建议：名单里的 `Sunlight` 换成 `Morning Sun`。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _mon, _pivot, _team, _turn, FODDER
  seen = []
  for move in ('Morning Sun', 'Synthesis'):
      g = _battle(_mon('Starmie', None, 'Natural Cure', [move, 'Splash', 'Tackle', 'Bubble']), _team(FODDER))
      me = _pivot(g, 0)
      me.HP = me.maxHP // 2
      with _Pinned(): _turn(g, move, 'Splash')
      seen.append((move, me.HP - me.maxHP // 2))
  print(seen)
  ```

  ```
  [('Morning Sun', 0), ('Synthesis', 162)]
  ```

  用了 Morning Sun 回了 0 点，用了 Synthesis 回了最大 HP 的一半。
- 级别：P2（规则错误，28 套队伍会见；这一招等于白带）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 187. 三个招式名在数据表里没有对应的招式，那几段代码永远走不到

- 症状：`main/utils.py` 里按名字分支的三个名字，`data/moves.py` 里没有一行的 `name` 和它相同，那几段代码永远走不到：`'Nature Gift'`（427 行；数据里这一招叫 `Natural Gift`：带着树果用出来只有“用了”这一句，没有伤害、树果也不消耗）、`'Conversion2'`（994 行；数据里这一招的 `name` 是 `Conversion ex`）、`'Hidden Power [Fire]'`（758 行，解冻的那一份名单；数据里的名字是 `Hidden Power Fire`）。`'Sunlight'`（1033 行）是第 179 条。
- 位置：如上。
- 规则：各自的常规效果（Natural Gift 按手里的树果定属性和威力，用后树果消失；Conversion 2 变成克制对方上一招的属性；被火系的招式打中解冻）。
- 影响：500 套预置队伍里带 Natural Gift 的 1 套（471 号）；另外两招没有。
- 连带：没有。
- 建议：阶段 5 迁招式时，登记表的自检（登记的名字必须在数据里存在）会把它们查出来：到时候要么补上，要么删掉这几段。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _lost, _mon, _pivot, _team, _turn
  g = _battle(_mon('Starmie', 'Oran Berry', 'Natural Cure', ['Natural Gift', 'Splash', 'Tackle', 'Bubble']),
               _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])))
  with _Pinned(): lines = _turn(g, 'Natural Gift', 'Splash')   # holding a Berry
  print(_lost(g, 1), _pivot(g, 0).item, [line for line in lines if 'Natural' in line or 'failed' in line])
  ```

  ```
  0 Oran Berry ["Satoshi 's Starmie used Natural Gift!"]
  ```

  带着树果用 Natural Gift：对方掉了多少、树果还在不在、战报里的那几句（没有伤害，树果没消耗）。

  另外运行：

  ```bash
  python -c "from data.moves import Moves; print([r['name'] for r in Moves.values() if r['name'] in ('Sunlight', 'Nature Gift', 'Conversion2', 'Hidden Power [Fire]')])"
  ```

  打出：

  ```
  []
  ```

  ```bash
  grep -n -F -e "'Nature Gift'" -e "'Conversion2'" -e "'Hidden Power [Fire]'" -e "'Sunlight'" main/utils.py
  ```

  打出：

  ```
  427:            if move['name'] == 'Nature Gift':
  758:                    if move['name'] in ['Scald', 'Steam Eruption', 'Hidden Power [Fire]']:
  994:            if move['name'] == 'Conversion2':
  1033:                if move['name'] in ['Sunlight', 'Moonlight', 'Synthesis']:
  ```

  （第一条：数据里没有一行叫这四个名字；第二条：代码里按这四个名字分支的四处。）
- 级别：P3（规则错误，预置队伍里 1 套会见）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 191. Crafty Shield 什么变化招式也挡不住

- 症状：用了 Crafty Shield，战报说全队被护住了，对方的 Thunder Wave 照常打中。
- 位置：`main/utils.py:503`：只有 `target` 是 `common` 的招式才被挡，而数据表里没有一行招式的 `target` 是 `common`（只有合成的 Z 伤害行是）。
- 规则：Crafty Shield 挡住那一回合对方全队打来的变化招式。
- 影响：500 套预置队伍里没有带它的；自己组队会见。
- 连带：没有。
- 建议：改成按招式的类别挡（变化招式），和 Mat Block（第 42 条）那一类放在一起改。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  g = _battle(_mon('Starmie', None, 'Natural Cure', ['Thunder Wave', 'Splash', 'Tackle', 'Bubble']),
              _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Crafty Shield', 'Splash', 'Tackle', 'Bubble'])))
  with _Pinned(): lines = _turn(g, 'Thunder Wave', 'Crafty Shield')   # a status move against a protected team
  print(_pivot(g, 1).status, [line for line in lines if 'crafty' in line.lower() or 'Thunder' in line])
  ```

  ```
  par ["BJK 's Magikarp used Crafty Shield!", "BJK 's team was protected by craftyshield!", "Satoshi 's Starmie used Thunder Wave!", "-craftyshield on BJK 's team ended."]
  ```

  战报说对方全队被护住了，Thunder Wave 照常打过去：Magikarp 麻痹了（`par`）。
- 级别：P3（规则错误，预置队伍里见不到）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 197. Thief 和 Covet 只有伤害，不拿对方的道具

- 症状：用 Thief（小偷）或 Covet（乞讨）打中带道具的对方，只结算伤害，双方的道具都不动，战报里也没有一句。
- 位置：规则代码里没有任何一处写这两个名字（`engine/`、`main/`、`lib/` 里搜 `'Thief'`、`'Covet'`）；击落和 Magician 的那两段（`main/utils.py:761–769`）里没有它们。它们是攻击招式，所以不在第 43 条（没有处理的变化招式）的清单里。
- 规则：对照过 Pokémon Showdown 的实现（npm 包 `@pkmn/sim` 0.11.0 的招式、道具和特性数据）：打中之后，用招式的一方没带道具时拿走对方的道具；对方带 Z 石、对得上的超级石、石板、记忆、驱动器、宝珠，或者带 Sticky Hold 时拿不走，只有伤害。
- 影响：预置队伍里没有带它们的；自己组队会用到。
- 连带：第 43 条（同样没有效果的 Switcheroo 在那边的清单里）；第 195 条（哪些道具拿不走）；第 139 条（被打的一方丢了道具没有事件）。
- 建议：和击落、戏法一起修：同一处“拿得走吗”，拿得走就从对方转给自己，并交事件。
- 验证：2026-12-11 在 `12817b3` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭几局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。

  每行是（被打的 Snorlax 之后的道具，用招式的 Blissey 之后的道具）和战报里说到 Blissey 的其余各行。

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _pivot, _turn
  PASS = ['Splash', 'Celebrate', 'Hold Hands', 'Swallow']
  def sheet(species, item, ability, moves):        # six alike; no item line when there is no item
      lines = [species] if item is None else ['%s @ %s' % (species, item)]
      text = '\n'.join(lines + ['Ability: ' + ability, 'EVs: 252 HP', 'Adamant Nature'] + ['- ' + m for m in moves])
      return '\n\n'.join(text for _ in range(6))
  out = []
  for move in ('Knock Off', 'Thief', 'Covet'):
      g = _battle(sheet('Snorlax', 'Leftovers', 'Thick Fat', PASS), sheet('Blissey', None, 'Healer', [move] + PASS[:3]))
      with _Pinned(): lines = _turn(g, 'Splash', move)
      out.append('%s by a Blissey with no item -> %r' % (
          move, ((_pivot(g, 0).item, _pivot(g, 1).item), [line for line in lines if 'Blissey' in line][1:])))
  print('\n'.join(out))
  ```

  打出的最后 3 行是：

  ```
  Knock Off by a Blissey with no item -> ((None, None), ["BJK 's Blissey knocked off Satoshi 's Snorlax's Leftovers!"])
  Thief by a Blissey with no item -> (('Leftovers', None), [])
  Covet by a Blissey with no item -> (('Leftovers', None), [])
  ```

- 级别：P3（规则错误，预置队伍碰不到；对局不崩）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的第一批（护栏和规则语料，`docs/plans/STAGE5_RULES.md` 第 5a 节）、给规则语料配对局时见到，回代码核对、对照 Pokémon Showdown 并照下面“验证”里的命令跑过，不在那一批的范围里（不动规则代码），没有修。

### 199. Fairy Lock、Ion Deluge、Lucky Chant、Wide Guard 没有效果

- 症状：
  - Fairy Lock（妖精锁）：用完的这一回合末就结束了，下一回合对方照样换人。
  - Ion Deluge（等离子阵雨）：之后这一回合里用出的一般属性招式还是一般属性。Plasma Fists（等离子闪电拳）打中之后本该设下同一场阵雨，它只有伤害。
  - Lucky Chant（幸运咒语）：之后对方打自己这一方，击中要害的几率不变。
  - Wide Guard（广域防守）：之后对方的地震照样打中。
  - 四个都照常公告、照常记回合，战报上看不出不对。
- 位置：`main/env.py` 的 `set_pseudo_weather`（`fairylock`、`iondeluge` 记 1 回合）和 `Env.step`（场地条件的递减）只管记和公告；除了日志的文字（`main/log.py`）和界面，没有一处读这四个键（`engine/`、`main/`、`lib/` 里搜 `fairylock`、`iondeluge`、`luckychant`、`wideguard`）。招式的 `pseudoWeather` 只在变化招式那一支里读（`main/utils.py:924–926`，`effect_move` 的 `else` 之下），Plasma Fists 是攻击招式，走不到。
- 规则：对照过 Pokémon Showdown 的数据（npm 包 `@pkmn/sim` 0.11.0 的 `data/moves.mjs`，读的是文字）。Fairy Lock：两回合内场上的宝可梦不能换下（`duration: 2`）。Ion Deluge：这一回合之后用出的一般属性招式变成电属性；Plasma Fists 的行也写着 `pseudoWeather: iondeluge`。Lucky Chant：5 回合内自己这一方不会被击中要害（`onCriticalHit: False`）。Wide Guard：这一回合挡下打多个目标的招式（`allAdjacent`、`allAdjacentFoes`，单打里的地震、冲浪也在内）。
- 影响：预置队伍 500 套里没有带这四个招式的；带 Plasma Fists 的有 3 套（430、434、491 号），它的伤害照常。自己组队会用到。
- 连带：第 42 条（同样只公告、没有人读的 Tailwind、Safeguard、Mat Block、Mist）；第 191 条（Crafty Shield 只挡住一种招式）；第 43 条。
- 建议：规则修复，排在阶段 5 把场地状态改成登记的处理函数之后（`docs/plans/STAGE5_RULES.md` 的 5b）：Fairy Lock 归“能否换人”（`engine/legality.py` 的 `switch_limit`），Ion Deluge 归改属性那一段（`main/utils.py` 的 `resolve_move`），Lucky Chant 归 `crit_chance`，Wide Guard 归 `Utils.check_useful`。
- 验证：2026-12-12 在 `2f53184` 上跑过（它的程序和 `master` 的 `52cf2af` 相同）。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭几局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。

  每一行是一场：括号里是这一回合战报里说到掉血的几行。

  ```python
  import contextlib, io
  from data.moves import Moves
  from engine import queries
  from lib.const import ActionType
  from tests.battle_steps import round_of
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _move_action, _pivot, _team

  KARP = _block('Magikarp', 'Expert Belt', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])

  def round(g, a, b):
      handed = [{'type': ActionType.Switch, 'item': x[1]} if isinstance(x, tuple) else _move_action(player, x)
                for player, x in zip(g.players, (a, b))]
      with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
          n = len(g.log.log_text)
          round_of(g, handed)
      return [line.strip() for line in g.log.log_text[n:] if 'lost' in line or 'tected' in line or 'shielded' in line]

  g = _battle(_team(_block('Clefable', 'Expert Belt', 'Unaware', ['Fairy Lock', 'Splash', 'Tackle', 'Bubble'])), _team(KARP))
  print('Fairy Lock, then a switch ->', round(g, 'Fairy Lock', 'Splash'), '| fairylock after the round:', g.env.pseudo_weather['fairylock'])
  print('   the next round the other side switches ->', round(g, 'Splash', ('switch', 1)), '| its pivot is Pokemon number', g.players[1].pivot)

  g = _battle(_team(_block('Garchomp', 'Expert Belt', 'Rough Skin', ['Ion Deluge', 'Plasma Fists', 'Splash', 'Bubble'])), _team(KARP))
  print('Ion Deluge, then Tackle (Normal) on a Ground Pokemon ->', round(g, 'Ion Deluge', 'Tackle'))
  g = _battle(_team(_block('Garchomp', 'Expert Belt', 'Rough Skin', ['Ion Deluge', 'Plasma Fists', 'Splash', 'Bubble'])),
              _team(_block('Clefable', 'Expert Belt', 'Unaware', ['Tackle', 'Splash', 'Flail', 'Bubble'])))
  print('Plasma Fists, then Tackle (Normal) on a Ground Pokemon ->', round(g, 'Plasma Fists', 'Tackle'), '| iondeluge:', g.env.pseudo_weather['iondeluge'])

  g = _battle(_team(_block('Clefable', 'Expert Belt', 'Unaware', ['Lucky Chant', 'Splash', 'Tackle', 'Bubble'])), _team(KARP))
  before = queries.crit_chance(_pivot(g, 1), _pivot(g, 0), Moves['slash'])[0]
  print('Lucky Chant ->', round(g, 'Lucky Chant', 'Splash'), '| the chance of a critical hit with Slash before %.3f, after %.3f'
        % (before, queries.crit_chance(_pivot(g, 1), _pivot(g, 0), Moves['slash'])[0]))

  g = _battle(_team(_block('Snorlax', 'Expert Belt', 'Thick Fat', ['Wide Guard', 'Splash', 'Tackle', 'Bubble'])),
              _team(_block('Magikarp', 'Expert Belt', 'Swift Swim', ['Earthquake', 'Splash', 'Flail', 'Bubble'])))
  print('Wide Guard, then Earthquake from the other side ->', round(g, 'Wide Guard', 'Earthquake'))
  ```

  打出的 6 行是（Garchomp 是地面属性：一般属性的 Tackle 打得动，电属性的打不动；第二行是 1：换上来了）：

  ```
  Fairy Lock, then a switch -> [] | fairylock after the round: 0
     the next round the other side switches -> [] | its pivot is Pokemon number 1
  Ion Deluge, then Tackle (Normal) on a Ground Pokemon -> ["(Satoshi 's Garchomp lost 2.4% of it's health!)", "(BJK 's Magikarp lost 12.3% of it's health!)"]
  Plasma Fists, then Tackle (Normal) on a Ground Pokemon -> ["(BJK 's Clefable lost 35.5% of it's health!)", "(Satoshi 's Garchomp lost 6.7% of it's health!)", "(BJK 's Clefable lost 12.4% of it's health!)"] | iondeluge: 0
  Lucky Chant -> ["Lucky Chant shielded Satoshi 's team from critical hits!"] | the chance of a critical hit with Slash before 0.125, after 0.125
  Wide Guard, then Earthquake from the other side -> ["Wide Guard protected Satoshi 's team!", "(Satoshi 's Snorlax lost 5.7% of it's health!)"]
  ```

- 级别：P3（规则错误，预置队伍碰不到；对局不崩）。
- 来源：历史遗留。2026-12-12 做架构重构阶段 5 的第二批（场地状态，`docs/plans/STAGE5_RULES.md` 第 5b 节）、给五张定义表写“哪些地方读它”时见到，回代码核对、对照 Pokémon Showdown 的数据并照上面“验证”里的片段跑过，不在那一批的范围里（结构批次不动规则），没有修。

#### 伤害与数值

### 45. 暴击不无视能力等级和墙

- 症状：对方防御 +2 时，暴击的伤害照样减半；对方开着反射壁时，暴击也减半。
- 位置：`engine/queries.py` 的 `damage`（击中要害的倍数在 `crit_chance`）。暴击只把伤害乘 1.5，攻击方的负等级、对方的正等级、反射壁 / 光墙 / 极光幕照常生效。
- 规则：暴击时忽略攻击方的负等级和防御方的正等级，也忽略这三种墙；烧伤、天气、道具、特性的修正照常。
- 影响：每一局。
- 验证：Stone Edge 对用过 Iron Defense 的 Shuckle，固定随机数让它必定暴击，伤害是没有强化时的 0.52 倍；对开着反射壁的目标是 0.50 倍。攻击方负等级的那一半是读代码确认的。

### 46. Sacred Sword 等招式不无视对方的强化

- 症状：对方防御 +2 之后，Sacred Sword 的伤害减半。
- 位置：招式数据里有 `ignoreDefensive`，`engine/queries.py` 的 `damage` 不读它。
- 规则：Sacred Sword、Chip Away、Darkest Lariat 计算伤害时无视对方的能力等级。
- 影响：预置队伍 11 套带 Sacred Sword。
- 验证：Sacred Sword 对用过 Iron Defense 的 Shuckle，伤害是没有强化时的 0.52 倍。另外两招读代码，没有单独验证。

### 47. 场地的数值用的是第八世代的

- 症状：电气、青草、精神场地对对应属性招式的加成是 1.3 倍；青草场地把所有地面属性招式减半。
- 位置：`engine/queries.py` 的 `damage`，"env buff" 那一段。
- 规则：第七世代里三种场地的加成都是 1.5 倍；青草场地只把地震、重踏、震级减半。
- 影响：预置队伍里没有带场地招式或场地特性的。
- 验证：Earth Power 在青草场地里的伤害是场地外的 0.50 倍；Bulldoze 也减半，这一半是对的。加成 1.3 倍是读代码确认的。

### 48. 基础暴击率和混乱自击率用的是第六世代的值

- 症状：普通招式的暴击率是 1/16；混乱时自击的概率是 30%。
- 位置：`lib/functions.py` 的 `get_ct`；`main/utils.py` 的 `resolve_move`，`random.uniform(0, 1) <= 0.3`。
- 规则：第七世代暴击率 0 级是 1/24（1 级 1/8，2 级 1/2，3 级以上必定），第六世代才是 1/16；混乱自击是 1/3。
- 影响：每一局。
- 验证：读代码。

### 49. 命中和闪避等级用了能力等级的公式

- 症状：命中 +1 时是 1.5 倍，+2 时是 2 倍，−1 时是 0.67 倍。
- 位置：`lib/functions.py` 的 `calc_stat_lv`；`engine/queries.py` 的 `stat_values`（闪避）和 `accuracy`（命中）拿它算。
- 规则：命中和闪避等级以 3 为底：+1 是 4/3，+2 是 5/3，−1 是 3/4。
- 影响：每一局，带命中或闪避等级变化的招式差得最多。
- 验证：读代码，打印各级的倍率。

### 50. 伤害随机数不是 16 档

- 症状：伤害乘的是 0.85 到 1.0 之间的连续均匀分布，最大值实际上永远取不到。
- 位置：`main/utils.py` 的 `calc_dmg` 末尾，`env.rng.uniform(0.85, 1)`（随机数是规则抽的，不在 `engine/queries.py` 里）。
- 规则：伤害乘以 85 到 100 这 16 个等概率的百分数。
- 影响：每一局，差 1–2 点伤害。
- 验证：读代码。

### 176. 重力（Gravity）之下地面系招式打不到任何宝可梦

- 症状：场上重力在，Earthquake 打一只既不是飞行属性、也没有飘浮的宝可梦也是 “It didn't effect”；同一回合末青草场地也不回血。同一个判定的别的用处都跟着反了（这几处是读代码）：重力之下入场不踩钉子、不被 Arena Trap 困住，薄雾地形不防异常，场地对接地宝可梦的加成都不算。
- 位置：`lib/functions.py:90–94` 的 `imm_ground`（名字是“对地面免疫”）最后一个条件是 `or env.pseudo_weather['gravity']`（一个整数计数，重力在的时候不为 0）：重力之下对谁都答“免疫”。读它的地方：`engine/queries.py:665–667`（地面系招式打得到谁）、`engine/queries.py:677`（飞行属性的相性）、`engine/queries.py:543–552`（场地的加成）、`engine/mon.py:223`（薄雾地形）、`engine/mon.py:657`（青草场地）、`engine/mon.py:927`（入场的钉子）、`engine/legality.py:97`（Arena Trap）。
- 规则：重力之下所有宝可梦都算接地：地面系招式打得到飞行属性和飘浮的宝可梦，入场也踩钉子，青草场地给所有宝可梦回血。对照过 Pokémon Showdown 的实现（`isGrounded`）。
- 影响：500 套预置队伍里带 Gravity 的 7 套，以及和它们对打的飞行属性、飘浮的宝可梦。
- 连带：没有。
- 建议：把“接不接地”和“地面对它有没有效”分开写，重力算进接地。改了行为，语料会变，单独一个 PR。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  moves = ['Splash', 'Tackle', 'Bubble', 'Growl']
  seen = []
  foe = _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Gravity', 'Earthquake', 'Splash', 'Tackle']))
  g = _battle(_mon('Starmie', None, 'Natural Cure', moves), foe)
  with _Pinned(): _turn(g, 'Splash', 'Gravity')
  with _Pinned(): lines = _turn(g, 'Splash', 'Earthquake')    # Starmie is neither Flying nor Levitating
  seen.append([line for line in lines if "didn't" in line])
  foe = _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Grassy Terrain', 'Gravity', 'Splash', 'Tackle']))
  g = _battle(_mon('Starmie', None, 'Natural Cure', moves), foe)
  me = _pivot(g, 0)
  with _Pinned(): _turn(g, 'Splash', 'Grassy Terrain')
  me.HP -= 100
  with _Pinned(): _turn(g, 'Splash', 'Gravity')   # at the end of this round Grassy Terrain heals
  seen.append(me.HP - (me.maxHP - 100))
  print(seen)
  ```

  ```
  [["It didn't effect Satoshi 's Starmie ..."], 0]
  ```

  前一个是 Earthquake 的战报：对 Starmie “没效果”；后一个是重力那一回合末青草场地回了多少（没有重力时同一局回 `20` 点）。
- 级别：P3（规则错误，预置队伍里 7 套会见）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 178. Mind Blown 的使用者总是倒下

- 症状：用出 Mind Blown，使用者当场倒下（HP 归零）。
- 位置：`main/utils.py:585–586` 写的是 `damage(self.log, user, env, players, perc=50)`；`engine/mon.py:509` 里 `val = int(pkm.maxHP * perc)`，`perc` 在别处都是比例（`1 / 8`、`1 / 2`）：这一下扣的是最大 HP 的 50 倍。
- 规则：用出 Mind Blown，使用者失去最大 HP 的一半（四舍五入），不倒下。对照过 Pokémon Showdown 的实现。
- 影响：500 套预置队伍里带 Mind Blown 的 1 套。
- 连带：没有。
- 建议：改成 `perc=1 / 2`。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _mon, _pivot, _team, _turn, FODDER
  g = _battle(_mon('Starmie', None, 'Natural Cure', ['Mind Blown', 'Splash', 'Tackle', 'Bubble']), _team(FODDER))
  me = _pivot(g, 0)
  with _Pinned(): _turn(g, 'Mind Blown', 'Splash')
  print(me.HP, me.maxHP, me.alive)
  ```

  ```
  0 324 False
  ```

  HP、最大 HP、还在不在场上：用了 Mind Blown 的 Starmie HP 是 0。
- 级别：P3（规则错误，预置队伍里 1 套会见）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 180. 打倒对方的那一下：吸取类招式只回 1 点 HP，带反伤的招式反伤也只有 1 点

- 症状：吸取类招式（Giga Drain、Horn Leech、Drain Punch、Oblivion Wing 这些）把对方打倒的那一下，使用者只回 1 点（“was healed 0.3%”）；带反伤的招式（Brave Bird、Double-Edge、Flare Blitz、Wood Hammer 这些）把对方打倒的那一下，反伤也只有 1 点。没打倒的时候两样都照常算。
- 位置：`main/utils.py:836–838`（吸取）和 `main/utils.py:841–846`（反伤）用的都是 `damage` 交回的数；`engine/mon.py` 的 `damage` 在对方倒下时先把 HP 置 0、再交回 `pkm.HP`（`engine/mon.py:545、569`），也就是 0；吸取那一边 `heal`（`engine/mon.py:397`）又把 0 当成至少 1。
- 规则：吸取和反伤都按这一击实际打掉的 HP（对方倒下时就是它倒下之前的 HP）乘比例。对照过 Pokémon Showdown 的实现（`target.damage()` 交回的数）。
- 影响：500 套预置队伍里带吸取类招式的 102 套、带反伤类招式的 102 套；凡是用它们收尾的一局。
- 连带：替身挡下的一击也是回 1 点——`damage` 对替身挨的一击交回 −1，`int(比例 × −1)` 是 0，`heal` 又当成至少 1（Giga Drain 打在 61 点血的替身上，替身破了，使用者回了 1 点）。对照 Pokémon Showdown 的实现，这时按替身挨的那一下算。
- 建议：`damage` 交回实际扣掉的 HP（对方倒下时也是），吸取和反伤按它算。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _mon, _pivot, _team, _turn, FODDER
  seen = []
  for move in ('Giga Drain', 'Wild Charge'):      # Giga Drain drains half of the damage, Wild Charge recoils a quarter
      g = _battle(_mon('Starmie', None, 'Natural Cure', [move, 'Splash', 'Tackle', 'Bubble']), _team(FODDER))
      me, foe = _pivot(g, 0), _pivot(g, 1)
      me.HP = me.maxHP // 2
      foe.HP = 100                                   # the knock-out: 100 HP are lost
      with _Pinned(): lines = _turn(g, move, 'Splash')
      seen.append((move, me.HP - me.maxHP // 2, [line for line in lines if 'healed' in line or 'recoil' in line or "lost 0.3%" in line]))
  print(seen)
  ```

  ```
  [('Giga Drain', 1, ["(Satoshi 's Starmie was healed 0.3% of it's health!)"]), ('Wild Charge', -1, ["Satoshi 's Starmie was hurt by the recoil!", "(Satoshi 's Starmie lost 0.3% of it's health!)"])]
  ```

  Giga Drain 那一个：本该回 50 点，回了 1 点；Wild Charge 那一个：本该扣 25 点反伤，只扣了 1 点。
- 级别：P2（规则错误，带这两类招式的队伍各 100 多套；只在打倒对方的那一下差）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 189. 一层墙和极光幕（Aurora Veil）叠在一起，伤害减到四分之一

- 症状：同一方同时有 Reflect（或者 Light Screen）和 Aurora Veil 时，伤害不是减半，是减到四分之一。
- 位置：`engine/queries.py:585–590`：三种墙各是各的 `if`，各乘一次 0.5。
- 规则：Reflect、Light Screen、Aurora Veil 不叠加：物理招式看 Reflect，没有 Reflect 才轮到 Aurora Veil；特殊招式看 Light Screen。对照过 Pokémon Showdown 的实现。
- 影响：500 套预置队伍里没有带 Aurora Veil 的，也没有能下冰雹的（招式 Hail、特性 Snow Warning 都没有），所以预置队伍里见不到；自己组队会见。
- 连带：没有。
- 建议：三行改成只取其一。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  seen = []
  for walls in ((), ('Reflect',), ('Hail', 'Aurora Veil'), ('Hail', 'Aurora Veil', 'Reflect')):
      g = _battle(_mon('Starmie', None, 'Natural Cure', ['Tackle', 'Splash', 'Bubble', 'Growl']),
                  _team(_block('Magikarp', 'Leftovers', 'Swift Swim', list(walls) + ['Splash'] * (4 - len(walls)))))
      for wall in walls:
          with _Pinned(): _turn(g, 'Splash', wall)
      with _Pinned(): lines = _turn(g, 'Tackle', 'Splash')      # a Physical move
      seen.append(('+'.join(walls) or 'none', [line for line in lines if 'lost' in line and 'Magikarp' in line][:1]))
  print(seen)
  ```

  ```
  [('none', ["(BJK 's Magikarp lost 18.4% of it's health!)"]), ('Reflect', ["(BJK 's Magikarp lost 9.0% of it's health!)"]), ('Hail+Aurora Veil', ["(BJK 's Magikarp lost 9.0% of it's health!)"]), ('Hail+Aurora Veil+Reflect', ["(BJK 's Magikarp lost 4.5% of it's health!)"])]
  ```

  四组依次是没有墙、只有 Reflect、只有 Aurora Veil、两层都有时 Tackle 打掉的最大 HP 的百分比：一层墙减半，两层减到四分之一。
- 级别：P3（规则错误，预置队伍里见不到）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 190. 击中要害的一击照样被墙减半

- 症状：Reflect 或者 Light Screen 在的那一方，被击中要害的一击也减了半。
- 位置：`engine/queries.py:585–590`：墙的减半不看是不是要害；要害是 `Utils.calc_dmg`（`main/utils.py:1190`）在查询之后才抽的、最后才乘上去的。
- 规则：击中要害的一击不受 Reflect、Light Screen、Aurora Veil 的影响。对照过 Pokémon Showdown 的实现。
- 影响：500 套预置队伍里带 Reflect 的 20 套、Light Screen 的 22 套，被击中要害的时候。
- 连带：第 189 条（同一段代码）。数据里写着必定要害的 `willCrit` 引擎也没读（Frost Breath、Storm Throw 两招是第七世代的），所以这几招在引擎里并不必定击中要害、只看几率；预置队伍里没有带这两招的。
- 建议：墙的减半挪到要害抽出来之后，并且只在不是要害的时候乘。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  seen = []
  for at, walls in ((0.5, ()), (0.5, ('Reflect',)), (0.0, ()), (0.0, ('Reflect',))):   # pinned at 0: every hit is a critical one
      g = _battle(_mon('Starmie', None, 'Natural Cure', ['Tackle', 'Splash', 'Bubble', 'Growl']),
                  _team(_block('Magikarp', 'Leftovers', 'Swift Swim', list(walls) + ['Splash'] * (4 - len(walls)))))
      for wall in walls:
          with _Pinned(at): _turn(g, 'Splash', wall)
      with _Pinned(at): lines = _turn(g, 'Tackle', 'Splash')
      hit = [line for line in lines if 'lost' in line and 'Magikarp' in line][:1]
      seen.append(('+'.join(walls) or 'none', 'critical' if any('critical' in line.lower() for line in lines) else 'plain', hit))
  print(seen)
  ```

  ```
  [('none', 'plain', ["(BJK 's Magikarp lost 18.4% of it's health!)"]), ('Reflect', 'plain', ["(BJK 's Magikarp lost 9.0% of it's health!)"]), ('none', 'critical', ["(BJK 's Magikarp lost 25.4% of it's health!)"]), ('Reflect', 'critical', ["(BJK 's Magikarp lost 12.7% of it's health!)"])]
  ```

  前两组是平常的一击，后两组是击中要害的：有 Reflect 的那一组照样减了半（12.7% 是 25.4% 的一半）。
- 级别：P3（规则错误，要击中要害才见到）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

#### 特性与道具

### 51. Shadow Tag 和 Magnet Pull 不困人

- 症状：对方有 Shadow Tag，或者对方有 Magnet Pull 而我方是钢属性，我方照样可以主动换人。
- 位置：`engine/legality.py` 的 `switch_limit`（阶段 3a 之前在 `engine/mon.py` 的 `finish_turn` 里）。Magnet Pull 判断的是对方自己是不是钢属性，应该看我方；Shadow Tag 原来的条件写的是 `target.ability == 'Shadow Tag' and not target.ability == 'Shadow Tag'`，恒为假，阶段 3a 起这一行不写了，照样不困人。同类的还有第 110 条（Arena Trap 看错了对象）和第 109 条（第一回合不判）。
- 规则：Shadow Tag 让对方不能主动换人。幽灵属性不受影响；Shed Shell 和 U-turn、Volt Switch、Baton Pass 这类换人招式不受影响；同样带 Shadow Tag 的也不受影响。Magnet Pull 只困住钢属性的对方。
- 影响：预置队伍 2 套带 Magnet Pull。
- 验证：对方带 Shadow Tag 或 Magnet Pull，一回合后我方的 `can_switch` 还是 `True`。`tests/test_engine_legal.py` 的 `test_why_it_may_not_be_switched_out` 守着现状。

### 52. Sturdy 没有实现

- 症状：满 HP 的宝可梦被一击打倒时直接倒下，不会剩下 1 点 HP。气势披带是对的。
- 位置：`engine/mon.py` 的 `to_faint` 只看了 Focus Sash。
- 规则：满 HP 时受到致命攻击会以 1 点 HP 撑住；一击必杀的招式对它无效。
- 影响：预置队伍里没有。
- 验证：满血、最大 HP 被调成 10 的 Skarmory（带 Sturdy）吃一记 Close Combat，倒下了；带 Focus Sash 的对照组剩 1 点 HP。

### 54. Sand Force 无效，也不免疫沙暴伤害

- 症状：沙暴下 Sand Force 的岩石、地面、钢属性招式没有 1.3 倍加成；它每回合还照样掉沙暴的伤害。
- 位置：`engine/queries.py` 的 `damage` 写的是 `env.weather == Weather.Sandstorm`。`Weather.Sandstorm` 是整数 2，`env.weather` 是字符串 `'Sandstorm'`，永远不相等。`engine/mon.py` 的 `end_turn` 里，沙暴免疫的名单没有它。
- 规则：沙暴下这三类招式威力 ×1.3，并且不受沙暴伤害。
- 影响：预置队伍 2 套带 Sand Force。
- 验证：沙暴下 Power Gem 的伤害和不带特性时一样；回合结束掉了 1/16 最大 HP。

### 55. Reckless 无效

- 症状：带 Reckless 用 Brave Bird，伤害没有 1.2 倍加成。
- 位置：`engine/queries.py` 的 `damage` 写的是 `'recoil' in flag`。招式数据里 `recoil` 和 `flags` 是平级的字段，不在 `flags` 里。
- 规则：有反作用力的招式和失败时自己受伤的招式（飞踢、飞膝踢）威力 ×1.2。
- 影响：预置队伍里没有。
- 验证：Brave Bird 的伤害和不带特性时一样，比值 1.00。

### 56. Hustle 不加攻击

- 症状：物理招式命中 ×0.8 有，攻击 ×1.5 没有。
- 位置：`engine/queries.py` 的 `stat_values` 没有 Hustle；只有 `accuracy` 里命中率的 0.8。
- 规则：攻击 ×1.5，物理招式命中 ×0.8。
- 影响：预置队伍里没有。
- 验证：Tackle 的伤害和不带特性时一样。

### 57. Big Pecks 保护的是攻击

- 症状：带 Big Pecks 的宝可梦被 Leer 降了防御，被 Growl 降了攻击。两个都反了。
- 位置：`engine/mon.py` 的 `boost`，`pkm.ability == 'Big Pecks' and stat == 'atk'`。
- 规则：Big Pecks 保护防御不被降低；保护攻击的是 Hyper Cutter。
- 影响：预置队伍里没有。
- 验证：对方先后用 Leer 和 Growl 各一次，结果防御等级 −1、攻击等级 0；按规则应该是防御 0、攻击 −1。

### 58. Cute Charm 永远不触发

- 症状：用接触招式打带 Cute Charm 的异性宝可梦，从来不会着迷。
- 位置：`main/utils.py` 的 `effect_move`，Cute Charm 分支 `user.add_vstate('attract', cond=None, user=user)`。传进去的是攻击者自己，性别永远相同，于是失败；应该传 `target`。
- 规则：被接触招式击中时，30% 概率让对方着迷，只对异性有效。
- 影响：预置队伍里没有。
- 验证：雄的 Mew 用 Tackle 打雌的、带 Cute Charm 的 Mew，固定随机数 0.2，攻击者的 `vstatus['attract']` 还是 0。

### 59. Oblivious 不拦截挑拨和着迷

- 症状：带 Oblivious 的宝可梦照样会被挑拨、会着迷。
- 位置：`engine/mon.py` 的 `add_vstate`，Oblivious 那一行只打印了日志，没有 `return False`。
- 规则：Oblivious 的宝可梦不会着迷，也不受 Taunt 影响。
- 影响：预置队伍里没有。
- 验证：带 Oblivious 的 Mew 被 Taunt 之后 `vstatus['taunt']` 是 2。

### 60. Snow Cloak 拼成了 Snow Clock

- 症状：冰雹下 Snow Cloak 的闪避加成没有生效。
- 位置：`engine/queries.py` 的 `stat_values`，`ability == 'Snow Clock'`。紧挨着的 `'Sand Veil'` 是对的。
- 规则：冰雹下闪避提高一级。
- 影响：预置队伍里没有。
- 验证：冰雹下用 Power Gem（命中 100）打带 Snow Cloak 的 Shuckle，固定随机数 0.9，命中了；对照组 Sand Veil 在沙暴下是 miss。

### 61. 清净之躯等特性不挡黏黏网

- 症状：带 Clear Body、White Smoke、Full Metal Body 的宝可梦踩到黏黏网照样降速度。
- 位置：`engine/mon.py` 的 `switch`，黏黏网调用 `boost(log, pkm, env, players, 'spe', -1)` 时没有传 `src`，而这几个特性只在 `src` 存在时生效。
- 规则：这三个特性不受黏黏网影响。
- 影响：预置队伍 1 套带 Clear Body。
- 验证：Registeel（Clear Body）踩着黏黏网换上场，速度等级 −1。

### 62. 冰属性会被冻结，电属性会被麻痹

- 症状：冰属性的宝可梦能被冻结，电属性的能被麻痹。
- 位置：`engine/mon.py` 的 `add_status` 只看了特性，以及火 / 毒 / 钢的属性免疫。
- 规则：冰属性不会被冻结；第六世代起电属性不会被麻痹。
- 影响：预置队伍里的冰系、电系。
- 验证：Freeze-Dry 的 10% 冰冻抽中 Glalie，日志是 "was frozen"；Nuzzle 打 Electrode，结果是麻痹。

### 63. 冰冻时用能解冻的招式只提示不解冻

- 症状：冰冻的宝可梦用 Scald，日志先说 "is out of frozen"，接着又是 "is frozen solid"，行动失败，状态还是冰冻。用名单外的火属性招式（比如 Flamethrower）时不能行动，这一半是对的。
- 位置：`main/utils.py` 的 `resolve_move`，冰冻判定只打印了 `'-frz'`，没有把 `status` 清掉，然后继续走 20% 自然解冻的判定。
- 规则：冰冻的宝可梦可以使用火焰轮、神圣之火、闪焰冲锋、十字火焰、热水、蒸汽爆炸、燃尽，使用前先解冻。其余招式不能使用。
- 影响：预置队伍 18 套带这些招式（Scald 16 套），但只有使用者被冰冻时才会遇到。
- 验证：把 Mew 设成冰冻，分别用 Scald 和 Flamethrower。

### 64. 精神场地挡下了负先制的招式

- 症状：精神场地上，Circle Throw 这种负先制的招式也会被"精神场地保护"而失败。
- 位置：`main/utils.py` 的 `resolve_move`，`if move['priority'] and ...`，负数也是真值。应该判断先制度大于 0，并且只保护地面上的宝可梦。
- 规则：精神场地上，先制度大于 0 的招式不能以地面上的宝可梦为目标。
- 影响：预置队伍里没有。
- 验证：Tapu Lele（Psychic Surge）在场，Clefable 用 Circle Throw（先制 −6），提示被保护。

### 65. Coba Berry 挂错了属性

- 症状：Coba Berry 被飞行属性的克制招式打时不会减半伤害。
- 位置：`lib/const.py` 的 `attr_berry`，`'Coba Berry': 'Fighting'`，应该是 `'Flying'`。同一个文件的 `nature_gift` 里是对的。
- 规则：被效果绝佳的招式击中时，那一次伤害减半。
- 影响：预置队伍里没有。
- 验证：Brave Bird 打带 Coba Berry 的 Shuckle，和不带时伤害相同。

### 82. 八种专属 Z 石不在引擎的 Z 石表里，带它们的宝可梦点不出 Z 招式

- 症状：宝可梦携带 Mewnium Z、Kommonium Z、Lunalium Z、Marshadium Z、Solganium Z、Ultranecrozium Z、Aloraichium Z、Decidium Z 之一时 `z_mask` 全是 False，Z 招式永远不可用，道具等于白带。
- 位置：`lib/const.py` 的 `z_crystals` 里只有 18 种按属性的晶体，没有这八种；`z_mask` 在 `main/pokemon.py` 的 `Pokemon.__init__` 里按 `z_crystals[self.item]` 的属性配招式。
- 规则：专属 Z 石只有指定的宝可梦能用，把指定的一招升级成专属 Z 招式（Mewnium Z 是指定的属性）。Showdown 的道具数据（`data/items.ts`）里这八种都没有 `zMoveType`，只有 `zMoveFrom`：Kommonium Z 把 Clanging Scales 升级成 Clangorous Soulblaze，Lunalium Z 把 Moongeist Beam 升级成 Menacing Moonraze Maelstrom，Marshadium Z 把 Spectral Thief 升级成 Soul-Stealing 7-Star Strike，Mewnium Z 把 Mew 的超能力招式升级成 Genesis Supernova，Solganium Z 把 Sunsteel Strike 升级成 Searing Sunraze Smash，Ultranecrozium Z 把 Photon Geyser 升级成 Light That Burns the Sky，Aloraichium Z 把 Thunderbolt 升级成 Stoked Sparksurfer，Decidium Z 把 Spirit Shackle 升级成 Sinister Arrow Raid。
- 影响：带这八种之一的预置队伍共 101 套（2026-12-01 的 500 套）：001–151 号里 5 套（037、061、077、125 号的 Kommo-o，138 号的 Mew），ubers 里 93 套（Marshadow 26 套，Necrozma-Dusk-Mane、Necrozma-Dawn-Wings、Lunala、Mew 等），UU 里 3 套（488、492 号的 Decidueye，500 号的 Raichu-Alola）。
- 连带：引擎的 Z 招式走通用机制（`move` 加 `is_z_move` 标记），不读 `Moves` 里的 Z 专属招式条目，所以就算补上晶体，Genesis Supernova 这类专属效果（Psychic Terrain）也不会发生；Ultranecrozium Z 在官方规则里还承担 Ultra Burst，引擎没有这个机制。这八种也不受 `main/pokemon.py` 的 `lose_item` 保护（它只认 `mega_stones` 和 `z_crystals`），会被拍落；规则上 Z 晶体不能被拍落、戏法换走。
- 建议：引擎只有按属性的通用机制（`z_crystals` 里一种晶体对应一个属性，该属性的招式都能点出 Z 版）。最近似的补法是按被升级那一招的属性补上：Kommonium Z 是 Dragon，Lunalium Z 是 Psychic，Marshadium Z 是 Ghost，Mewnium Z 是 Psychic，Solganium Z 是 Steel，Ultranecrozium Z 是 Psychic，Aloraichium Z 是 Electric，Decidium Z 是 Ghost。这样同属性的其他招式也能点出 Z 版，比规则宽。补上晶体之后，`lose_item` 的保护自动跟上来。
- 验证：2026-12-01，`master` `fc6f35b` 的引擎加上这批预置队伍。`python -c "from lib.const import z_crystals; print('Mewnium Z' in z_crystals)"` 打印 False；读全部 500 套预置，带这八种的 102 只宝可梦（138 号的 Mew、37 号的 Kommo-o、158 号的 Marshadow、500 号的 Raichu-Alola、488 号的 Decidueye 等）`z_mask` 都是全 False；把 500 号的晶体换成 Electrium Z，`z_mask` 就是 `[True, False, False, False]`。拍落：一只攻击很低的 Magikarp 对 500 号的 Raichu-Alola 用 Knock Off，道具变成 `None`；换成 Electrium Z 就还在。

### 84. Thick Club、Soul Dew、Bright Powder、Weakness Policy、Power Herb 五种道具没有任何效果

- 症状：宝可梦带着这五种道具和没带一样：数值不变，命中不变，蓄力招式照样要两回合，被效果绝佳的招式打中也不升能力，道具不会被消耗。引擎没有道具表，道具的效果都是代码里按名字写的分支，而 `main/`、`lib/`、`ai/` 的代码里没有这五个名字。
- 位置：`engine/queries.py` 的 `stat_values` 里 Item Buff 一段只有 Choice Band、Choice Specs、Choice Scarf、Assault Vest、Eviolite，Thick Club 和 Soul Dew 该在这里；`engine/queries.py` 的 `accuracy` 算命中时只看 Wide Lens、Zoom Lens、Victory Star、Compound Eyes 这些，Bright Powder 该在这里，它处理蓄力招式（`'charge' in move['flags']`）时不看道具，Power Herb 该在这里；被效果绝佳的招式击中之后的处理（`engine/queries.py` 的 `damage`、`engine/mon.py` 的 `damage`）里没有 Weakness Policy。
- 规则：Thick Club 让 Cubone、Marowak（含 Alola 形态）的攻击翻倍。Soul Dew 让 Latias、Latios 的特攻、特防各提高到 1.5 倍（第七世代）。Bright Powder 让以携带者为目标的招式命中乘 0.9。Weakness Policy 的携带者被效果绝佳的招式击中后，攻击、特攻各升 2 级，道具消耗掉。Power Herb 让蓄力招式在当回合完成，道具消耗掉。
- 影响：预置队伍 43 套带这五种（2026-12-01 的 500 套）：Power Herb 26 套（都是 Xerneas），Weakness Policy 14 套（Necrozma-Dusk-Mane 10 套，Tapu Bulu 2 套，Magearna、Zygarde-Complete 各 1 套），Thick Club 2 套（431、496 号的 Marowak-Alola），Bright Powder 1 套（419 号的 Alomomola），Soul Dew 1 套（499 号的 Latias）；364 号同时带 Power Herb 和 Weakness Policy。后三种是 UU 预置带进来的，前两种 OU、ubers 的预置里就有。
- 连带：队伍检查也不会拦写错的道具名，道理相同：引擎里没有一张合法道具的表。500 套预置里的 137 种道具名都对照过 Showdown 的道具数据，没有写错的；UU 的源数据里有三处拼错（Fightinium-Z、Fightnium Z、Leftover），导入时改掉了。使用率统计 `data/moveset.py` 里 Marowak-Alola 的道具写的就是 Thick Club。
- 验证：2026-12-01，`master` `fc6f35b` 的引擎加上这批预置队伍。用预置队伍里带这个道具的那一只实测，固定随机数，各有一个换成 Leftovers 的对照，脚本不在仓库里。
  - Thick Club：496 号的 Marowak-Alola 攻击 283，带 Leftovers 也是 283。
  - Soul Dew：499 号的 Latias 特攻 319、特防 296，带 Leftovers 相同。
  - Bright Powder：419 号的 Alomomola 吃命中 90 的 Rock Slide，随机数固定 0.85 时照样打中（按规则是 81%，应该打不中）；固定 0.95 才打不中，对照相同。
  - Weakness Policy：108 号的 Magearna 吃一记效果绝佳的 Earthquake（HP 301 掉到 28），道具还在，攻击、特攻等级都是 0。
  - Power Herb：156 号的 Xerneas 用 Geomancy，第一回合仍在蓄力，能力等级不变、道具还在，第二回合才各升 2 级。

### 103. Roar、Whirlwind、Dragon Tail、Circle Throw 换上来的宝可梦由被换下的一方挑，规则是随机

- 症状：这几招打中、对方场上的宝可梦被换下之后，引擎去问挨招的一方下一只上谁，和 U-turn 之后问使用者一样。规则上这几招换上来的是随机的，轮不到被换下的一方选；自己走的招式（U-turn、Volt Switch、Baton Pass）才由使用者挑。
- 位置：`main/utils.py` 的 `effect_move` 里 `'Dragon Tail', 'Circle Throw'` 和 `'Roar', 'Whirlwind'` 两个分支。阶段 2a 之前都是 `game.call_switch(target.player)`，几个对局驱动里的同名方法照着做；现在是 `return Switch(target.player.pid)`，对局流程（`engine/turn.py`）拿到它之后去问挨招的一方：`BattleEnv` 当场调它的回调；线程版（`Game.mainloop`）把请求变成给自己玩家的信号（`Game._switch_in_turn`，阶段 2b）；策略 AI 的模拟层（`SimGame`）经 `Utils.step_turn` 调它的 `call_switch`。问的还是挨招的一方，这一点没有变。招式数据里有 `forceSwitch` 这个字段，这四招都是 True，引擎没有读它。
- 规则：Roar、Whirlwind、Dragon Tail、Circle Throw：对方随机换上一只（对方有 Suction Cups 这类效果拦着，或者没有别的能上场的宝可梦时无效）。
- 影响：被换下的一方等于自己挑一只上来，比规则里强。人机、联机、竞技场和训练里都会遇到。预置队伍里带这四招之一的共 118 套（2026-12-01 的 500 套：OU 12、Ubers 89、UU 17；原有的 51 套里是 008、012 两套）。分招计：Roar 51 套，Whirlwind 37 套，Dragon Tail 42 套（都是 Ubers），三者有重叠；Circle Throw 没有。策略 AI 在副本里回放这几招时，也是按"对方来挑"算的。
- 连带：[`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 4.1、7 节把“随机强制换人”列为独立规则修复：内核提取先保留旧选择语义，结构验收通过后另开 PR 修复并建立新基线。Eject Button、Red Card 换上来的该由谁挑，动手时一并对照规则。
- 建议：引擎在这两个分支里自己从对方存活的替补里抽一只（用引擎的随机数，录下来的对局才照样能复现），不再调 `game.call_switch`；补一条场景测试。修的时候四个驱动都要跟着看，策略 AI 的模型要校准，按 L3 验收。
- 验证：2026-12-01，`master` `9bd1b52`。在仓库根目录粘贴运行下面几行（需要 numpy；8 号对 157 号队伍，种子 1）。`in_turn` 是引擎在回合中途要一方选出场的宝可梦时调用的。

  ```python
  import contextlib, io, random, numpy as np
  out = []
  with contextlib.redirect_stdout(io.StringIO()):        # 建宝可梦时引擎会打印
      from ai.neural.env import BattleEnv, EnvPlayer
      env = BattleEnv([EnvPlayer(), EnvPlayer()], strict=True).reset((8, 157), seed=1)
      pick, asked = random.Random(1), []
      def in_turn(env, pid):
          asked.append((env.round, pid))
          return int(np.flatnonzero(env.action_mask(pid))[0])
      while not env.done:
          before = len(asked)
          acts = {pid: pick.choice([int(a) for a in np.flatnonzero(env.action_mask(pid))]) for pid in env.to_act}
          env.step(acts, in_turn=in_turn)
          for actor, event, target, val, kind in env.events:
              if event == 'use' and val in ('Roar', 'Whirlwind', 'Dragon Tail', 'Circle Throw') and len(asked) > before:
                  out.append((asked[before][0], val, actor.player.pid, asked[before][1]))
  for turn, move, user, side in out:
      print('round %d: %s used by side %d, side %d was asked for the replacement' % (turn, move, user, side))
  ```

  打印四行，每一行被要了选择的都是挨招的那一方：

  ```text
  round 10: Dragon Tail used by side 1, side 0 was asked for the replacement
  round 12: Roar used by side 0, side 1 was asked for the replacement
  round 13: Roar used by side 0, side 1 was asked for the replacement
  round 19: Roar used by side 0, side 1 was asked for the replacement
  ```

### 105. 被 Roar 这类招式强制换下的宝可梦，在场下又发动一次逃出包带

- 症状：带着逃出包带的宝可梦被 Roar、Whirlwind、Dragon Tail、Circle Throw 强制换下、替补上来之后，它的逃出包带又发动一次：道具消耗掉，刚上来的那一只马上再被换下，这一方等于连换两次。带着红牌的那一只也一样被消耗，被换下的是出招的一方。
- 位置：`main/utils.py` 的 `move_hits`：招式的效果强制换人（`effect_move` 返回换人的请求）之后，照旧对挨招的那一只调 `move_after_hit`；它先看这一只的道具，不管这一只已经不在场上。
- 规则：逃出包带和红牌只在携带者受到招式的伤害之后、还在场上时发动；变化招式不发动，已经换下场的不发动。
- 影响：带逃出包带或红牌、又会被这几招换下的宝可梦。2026-12-01 的 500 套预置队伍里带逃出包带的有 3 套、带红牌的 1 套，带这四招的 118 套。等价工具的固定场景 `forced_by_foe`（453 号对 453 号，种子 1）第 19 回合就是它。
- 连带：第 103 条（这几招换上来的该随机）。修的时候一起定：效果强制换人之后，这一招后面的事还对哪一只做。
- 建议：效果强制换人之后，不再对挨招的那一只跑 `move_after_hit`，或者只对还在场上的做；固定场景 `forced_by_foe` 会跟着变，按声明的差异验收，另录基线。
- 验证：2026-12-02 读代码，并在架构重构的分支 `refactor/pausable-turn` 上重放固定场景 `forced_by_foe`：第 19 回合 Rhyperior 用 Roar，对方场上的 Amoonguss（带着逃出包带）被换下、Reuniclus 上来，紧接着战报是 `Amoonguss use_item Eject Button`、`Reuniclus withdraw`，对方又被要求换人。`tests/test_engine_turn.py` 在那条分支上有一条用例把这个行为照现在的样子钉住了。

### 106. Emergency Exit 在混乱中打伤自己、被 Sheer Force 的招式打中时也换人，被 Mold Breaker 的招式打中时不换

- 症状：(1) 混乱中打伤自己掉到一半血以下，引擎让它换下场，规则上不换；(2) 被 Sheer Force 加强的招式打中掉到一半血以下，引擎让它换，规则上不换；(3) 被 Mold Breaker、Teravolt、Turboblaze 的攻击招式打中掉到一半血以下，引擎不让它换，规则上会换。
- 位置：`engine/mon.py` 的 `damage` 里 `if pkm.ability == 'Emergency Exit' and pkm.HP < pkm.maxHP / 2 <= pkm.HP + val:` 这一句，只看特性名和血量。混乱中打伤自己走的也是 `damage`，所以 (1)；没有看这一招是不是 Sheer Force 的，所以 (2)；Mold Breaker 的招式结算期间目标的特性被关掉（`calc_stat` 把 `self.ability` 置空，招式结算完才放回来），所以 (3)。
- 规则：神奇宝贝百科（英文版）的 Emergency Exit 条目：受到伤害掉到一半血以下就换人，混乱中打伤自己的不换，被 Sheer Force 的招式打中的不换。Mold Breaker 只拦会削弱或挡住招式的特性（同百科的 Mold Breaker 条目），Emergency Exit 不在其列。
- 影响：自己组的 Golisopod。2026-12-01 的 500 套预置队伍里没有带这个特性的。
- 连带：换人的时机（原第 104 条：伤害落下的那一刻就换）在架构重构阶段 2c 的分支上修掉了，换成招式结算完才换，见 [`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 7.3 节；这一条说的三种情形当时没有动。
- 建议：判断时看清伤害是怎么来的：混乱中打伤自己的不算，Sheer Force 的招式造成的伤害不算，特性在 Mold Breaker 的招式期间被关掉的那一只也要看它本来的特性（`current_ability`）。每种配一个用例。
- 验证：2026-12-02 读代码、对照百科，没有写复现用例；(3) 的规则一条是按百科里 Mold Breaker 的表述推的，没有在官方对局里核对。

### 108. Unnerve 下树果隔一次算能力值才失效，对方没有 Unnerve 之后还在交替

- 症状：场上有一方带 Unnerve 时，带树果的宝可梦第一次算能力值树果被关掉（`item` 是空的），第二次算又回来了，第三次又关掉，这样交替下去；之后对方已经没有 Unnerve 了（换了特性或换了人），也还是交替。所以 Unnerve 挡树果只挡住一半的时候，挡过一次之后没有 Unnerve 也还会挡一半的时候。
- 位置：`engine/queries.py` 的 `item_in_force`（`Pokemon.calc_stat` 问它并记住），道具那一段：`pkm.item and 'Berry' in pkm.item and (...)`。判断手里是不是树果读的是上一次算完留在 `pkm.item` 里的值，不是 `base_item`：上一次把它置空了，这一次的条件就不成立，`return pkm.base_item` 又把它放回来。
- 规则：Unnerve 在场时（任何一方），双方的宝可梦都不能吃树果。
- 影响：带 Unnerve 的对局里带树果的宝可梦。预置队伍里带 Unnerve 的 4 套（388、359、382、486 号；001–051 里没有）。
- 建议：判断看 `base_item`。
- 验证：2026-12-03 在架构重构阶段 2g 的分支上用探针跑的（Blissey 带 Sitrus Berry，对面 Mamoswine 带 Unnerve，连算六次：空、Sitrus Berry、空、Sitrus Berry、空、Sitrus Berry；对面的特性换成 Thick Fat 之后照旧交替）。不看探针的复现，在仓库根目录的 Python 里：

  ```python
  import tests.test_engine_turn as T
  from engine.turn import TURN
  flow = T._battle(T._sheet('Blissey', 'Sitrus Berry', 'Natural Cure', ['Soft-Boiled', 'Toxic', 'Protect', 'Splash']),
                   T._sheet('Mamoswine', 'Leftovers', 'Unnerve', ['Earthquake', 'Ice Shard', 'Protect', 'Splash'])).flow
  T._reach(flow, T.Plan({}), TURN)
  me, foe = [p.get_pivot() for p in flow.players]
  print([me.calc_stat(flow.env, foe) or me.item for _ in range(4)])   # [None, 'Sitrus Berry', None, 'Sitrus Berry']
  ```

- 级别：P2（规则错误；不影响架构重构各阶段的验收，重构不改它）。
- 来源：历史遗留。2026-12-03 写阶段 2h 的查询对照用例时读代码发现，用探针跑出来的。

### 109. 首发的第一回合不判定能不能换人：Arena Trap 困不住第一回合的对方

- 症状：能不能主动换人（`can_switch`）是回合末由 `finish_turn` 判定的；首发进场时 `switch()` 把它直接置成 `True`，第一回合还没有判过。对方首发带 Arena Trap（按引擎自己的判定，见第 110 条）时，我方首发第一回合照样可以换人，第二回合起才困住。
- 位置：`engine/turn.py` 的 `TurnFlow._replacements`（回合末、补位之后才调 `Utils.finish_turn`）；`engine/mon.py` 的 `switch`（进场的宝可梦 `can_switch = True`）；`engine/mon.py` 的 `finish_turn` 问 `engine/legality.py` 的 `switch_limit`。
- 规则：Arena Trap、Shadow Tag、Magnet Pull 从入场那一刻起就有效。
- 影响：带 Arena Trap 的对局的第一回合。预置队伍里带 Arena Trap 的 2 套（按 500 套数）。Shadow Tag 和 Magnet Pull 在引擎里本来就不困人（第 51 条），这一条眼下只对 Arena Trap 有可见的影响。
- 建议：进场时也问一次能不能换人（`switch()` 里问 `switch_limit`）；或者座位被问到出招时现问，不靠回合末留下的值（那是行为变更，要单独比决策和记录）。
- 验证：2026-12-03 在架构重构阶段 3a 的分支上：基线 `9bd1b52` 的三份无界面的快速记录（scenarios 15 局、beta 200 局、smart-vs-genius 6 局）的 9,856 个出招决策点上，留下的 `can_switch` 和现问的 `switch_limit` 有 2 处不同，都是第一回合对 Magnezone；用例 `tests/test_engine_legal.py` 的 `test_a_lead_is_not_held_before_the_first_turn_has_ended` 用 Dugtrio 守着现状。
- 级别：P3（规则错误，只影响第一回合、带困人特性的对局；不影响架构重构各阶段的验收，重构不改它）。
- 来源：历史遗留。2026-12-03 写架构重构阶段 3a（`engine/legality.py`）时，用探针比"留下的限制"和"现在问规则"发现的。

### 110. Arena Trap 看的是带这个特性的宝可梦自己接不接地，不是对方

- 症状：对方带 Arena Trap 时，飞行属性、飘浮、被电磁飘浮浮起来的宝可梦照样不能主动换人；反过来，带 Arena Trap 的宝可梦自己离地之后（Magnet Rise、Telekinesis，或者换成了飞行属性）就不困人了。
- 位置：`engine/legality.py` 的 `switch_limit`（阶段 3a 之前在 `engine/mon.py` 的 `finish_turn` 里）：`target.ability == 'Arena Trap' and not imm_ground(target, env)`——接地与否看的是 `target`，应当看被问的那一只。
- 规则：Arena Trap 让不能主动换人的只有站在地上的对方；飞行属性、飘浮等离地的对方不受影响。
- 影响：预置队伍里带 Arena Trap 的 2 套（按 500 套数）；对上离地的宝可梦时多困住了对方。
- 建议：把 `imm_ground(target, env)` 改成看被问的那一只；和第 51 条一起修，`fix/what-is-grounded` 合入之后再看一遍 `imm_ground`。
- 验证：2026-12-03 在架构重构阶段 3a 的分支上读代码；用例 `tests/test_engine_legal.py` 的 `test_why_it_may_not_be_switched_out` 守着现状（我方飞行属性、对方带 Arena Trap：困住；对方带 Arena Trap 且是飞行属性或被电磁飘浮浮起来：不困）。没有写修复后的复现。
- 级别：P3（规则错误，和第 51 条同类；不影响架构重构各阶段的验收，重构不改它）。
- 来源：历史遗留。2026-12-03 把这条规则搬进 `engine/legality.py` 时读代码发现。

### 124. Air Lock、Cloud Nine 登场时不生效：引擎只在特性被换成它们的时候才记数

- 症状：带 Air Lock 或 Cloud Nine 的宝可梦在场时，天气的效果照常生效（雨里水招的威力、沙暴掉血、日光下的速度……）。它下场时倒会减一次计数。
- 位置：`main/env.py` 的 `set_air_lock(flag)` 给 `air_lock` 加减计数，计数大于 0 时把 `weather` 置空；只有 `engine/mon.py` 的 `set_ability` 在特性换进、换出这两个名字时调它（Role Play、Entrainment 这类换特性的招式调 `set_ability`），`switch()` 只在带这两个特性之一的宝可梦下场时 `set_air_lock(-1)`，上场时没有一处 `set_air_lock(1)`。所以计数只会是 0 或负数，`weather` 从来不会因为它们被置空。
- 规则：Air Lock、Cloud Nine 在场时所有天气的效果都被消除（天气本身还在，计时照走）；它下场后天气的效果恢复。
- 影响：预置队伍里 15 套带着这两个特性之一的宝可梦（按 500 套数）。对上的对局里，本该没有的天气效果照常算。
- 连带：观察里 `env.weather.name` 取的是 `env.weather`，这两个特性真生效时引擎把它置空，观察会说"没有天气、还剩几回合"。策略 AI 造假设场地时把这种情况当作没有天气（`engine/turn.py` 的 `field_like`；PR #65 声明的一条差异，证据的 180 局里没有出现）。修这一条时要一起看观察该怎么说背后的那个天气（[`INFORMATION_CONTRACT.md`](INFORMATION_CONTRACT.md) 第 4 节）。
- 建议：上场时 `set_air_lock(1)`（`switch()` 里下场那一处的对面），或者不靠计数，每次问"场上有没有带这两个特性的"。`Env.set_weather` 里"计数为 0 才写生效的天气"那一句要一起改：按计数是不是 0 来写，负数的时候就不写了。
- 验证：读代码（2026-12-04）。复现：`tests/test_engine_turn.py` 的 `AFieldAsTold.test_under_an_air_lock_it_has_no_weather_where_the_battle_keeps_one` 里，Pelipper（Drizzle）对 Rayquaza（Air Lock）首发之后，场地上 `weather` 仍是 `'RainDance'`、`air_lock` 是 0；那个用例是手工 `set_air_lock(1)` 才走到"背后有天气"的场面。
- 连带（2026-12-05 收口那一批的探针看到的，这是它下场之后的另一半）：带这两个特性之一的宝可梦每下场一次，计数就减一；成了负数之后 `Env.set_weather` 不再把新天气写成生效的那一个（它只在计数为 0 时写）。这一局后面再换的天气就只公告、不生效：场地上生效的还是原来那个（原来的天气计时走完就成了没有天气），伤害和速度照它算，战报和 `real_weather` 说的却是新天气。探针在基线 `engine/alpha` 的 2,000 局里见到 1 局：第 12 回合起公告的是日光，场上生效的一直是沙暴，两个座位 24 个决策点；基线其余 28 份记录里没有。真值在改动前后两棵树上相同，不是投影带来的。
- 级别：P2（规则错误，15 套队伍会见；它下场之后这一局的天气全错。2026-12-05 探针看到后半段之前记的是 P3）。
- 来源：历史遗留。PR #65（阶段 3，模拟工厂只收授权的观察）定"观察不说的按没有造"时，要看清 Air Lock 之下观察给什么，才发现的；没有修。

### 125. Spiky Shield 在引擎里拼成了 `spikeshield`：连用不会失败，打它的攻击者也不掉血

- 症状：连续用 Spiky Shield，每次都成功（Protect 连用到第二次多半失败）；被它挡下的接触招式，攻击者不掉最大 HP 的八分之一。
- 位置：招式表里这一招的 `volatileStatus` 是 `'spikyshield'`（`data/moves.py`）。`engine/mon.py` 的 `add_vstate` 把连用会衰减的守住类招式列成 `['protect', 'spikeshield', 'kingsshield', 'banefulbunker', 'endure']`，少一个 y，`'spikyshield'` 不在其中：失败的概率不走，`protect_turn` 不加，`protect_move` 也不记。反伤的那一处（`main/utils.py` 的 `check_useful`，`target.protect_move == 'spikyshield'`）要看 `protect_move`，所以走不到。
- 规则：守住的效果同 Protect，连用时成功率同样逐次降到三分之一；挡下接触招式时，攻击者受到自己最大 HP 八分之一的伤害（多段攻击只算一次）。对照过神奇宝贝百科。
- 影响：500 套预置队伍里 1 套带着它（391 号，Ubers）；自定义队伍里有。
- 连带：没有。
- 建议：`add_vstate` 那张表里的 `'spikeshield'` 改成 `'spikyshield'`。这是改规则，带着它的对局会变，要声明差异、带回归用例（连用失败、反伤）。
- 验证：仓库根目录下运行下面三行，打出 `spikyshield True False`（招式表里的名字；`add_vstate` 里有拼错的那个，没有拼对的这个；2026-12-05 在 PR #65 的末梢 `30c3c65` 上）：

  ```python
  from data.moves import Moves
  from engine import mon
  import inspect
  print(Moves['spikyshield']['volatileStatus'], "'spikeshield'" in inspect.getsource(mon.add_vstate), "'spikyshield'" in inspect.getsource(mon.add_vstate))
  ```

  对局里的复现（连用五次每次都答成功）：PR #57 的证据目录里的 `spiky_shield_probe.py`。

- 级别：P3（规则错误，预置队伍里 1 套会见）。
- 来源：历史遗留。PR #57（信息契约）盘点易变状态时跑探针看到，记在 #57 的条目里；没有修。
- 补记（2026-12-11，做架构重构阶段 5 的方案时核对）：还有第三种拼法——`lib/const.py:73` 的 `protect_moves` 里写的是 `Spike Shield`（`engine/mon.py:636`、`main/utils.py:86` 读它），所以连用 Spiky Shield 也不计入守住的连续次数。

### 126. Desolate Land、Primordial Sea、Delta Stream 三个特性没有任何效果

- 症状：带这三个特性之一的宝可梦上场，场上什么天气也不设（`env.weather` 还是 `None`）：非常日照、非常降雨、乱流都不会出现，水招照常打得到原始固拉多（Groudon-Primal），火招照常打得到原始盖欧卡（Kyogre-Primal）。
- 位置：上场时带来天气的特性只在 `main/utils.py` 认四个（`user.ability == 'Drizzle'`、`'Drought'`、`'Snow Warning'`、`'Sand Stream'`）；`engine/` 和 `main/` 里没有一处写这三个名字。
- 规则：Desolate Land 是非常日照（火招威力 ×1.5，水招失败），Primordial Sea 是非常降雨（水招威力 ×1.5，火招失败），Delta Stream 是乱流（飞行属性的弱点都不算效果拔群，天气招式和另外几个带来天气的特性失败）。三种都在带特性的宝可梦在场时持续，没有回合数；能互相取代，别的天气取代不了它们。对照过神奇宝贝百科。
- 影响：500 套预置队伍里 180 套带着前两个（Groudon-Primal 167 只、Kyogre-Primal 13 只，都在 Ubers 分级，207 套里的 180 套；队伍文本直接写原始形态和红宝珠、蓝宝珠，不靠原初回归）。这些对局里它们照常上场、照常出手，只是特性是空的。Delta Stream 属于超级进化的烈空坐，队伍文本里没有直接带的。
- 连带：`CLAUDE.md`"容易踩的坑"里写着原初回归没有机制、宝珠是死道具；[`HISTORY.md`](HISTORY.md) 里原作者 2023-06-03 的待办列着这三个特性，没有做完。
- 建议：三种天气加进 `Env`（没有回合数，带特性的宝可梦下场时收走），上场时的分支、招式的威力和能不能打到里认它们，相性认乱流。这是大改规则，Ubers 分级的对局会大变，要声明差异、重录基线。
- 验证：仓库根目录下运行下面四行，打出 `None 0`（第一回合之前场地上没有天气；换 `'Kyogre-Primal', 'Blue Orb', 'Primordial Sea'` 或 `'Rayquaza-Mega', 'Leftovers', 'Delta Stream'` 一样；2026-12-05 在 PR #65 的末梢 `30c3c65` 上，逐个回合读天气的探针把带来天气和场地的特性都试了一遍：Drizzle、Drought、Sand Stream、Snow Warning 和四种场地特性都照规则设了 5 回合、带延长道具 8 回合）：

  ```python
  import contextlib, io
  from tests.test_smart_ai import FODDER, _sheet, _two_teams
  with contextlib.redirect_stdout(io.StringIO()):
      game = _two_teams(_sheet('Groudon-Primal', 'Red Orb', 'Desolate Land', '252 HP', 'Bold', ['Splash', 'Tackle', 'Growl', 'Tail Whip']), FODDER)
  print(game.g.env.weather, game.g.env.weather_turn)
  ```

- 级别：P2（规则错误，Ubers 分级的大多数队伍带着；对局不崩）。
- 来源：历史遗留（原作者的待办）。PR #57 的条目把"特性带来的天气和场地只有 5 回合，延长道具对特性也生效"记成了问题；#66 核对神奇宝贝百科（第六世代起就是这样，不是缺陷）之后更正了那一句，又把每个带来天气和场地的特性都试了一遍，才发现没有效果的是这三个。没有修。

### 127. Pickpocket 写成了攻击方的 Magician：被打的一方带着它时不生效，带着它的攻击方反倒会偷道具

- 症状：被打的一方带着 Pickpocket、没带道具，被接触招式打中之后不偷攻击方的道具；反过来，攻击方带着 Pickpocket、没带道具，打中对方之后把对方的道具偷走（这是 Magician 的效果）。偷的时候公告的是被打一方的特性（不管它是什么）。
- 位置：`main/utils.py` 的 `resolve_move` 里招式命中之后的一处（`if user.ability in ['Magician', 'Pickpocket'] and not user.base_item:`）：两个特性写在同一个分支里，都按攻击方算，也不看招式带不带 `contact`；跟着的 `emit(log, actor=target, event=target.ability, type=logType.ability)` 公告的是 `target` 的特性。被打的一方失去道具没有事件说出。
- 规则：Magician——攻击方没带道具时，打中对方就把对方的道具偷走。Pickpocket——带着它的一方没带道具时，被接触招式打中就把攻击方的道具偷走。对照过 Pokémon Showdown。
- 影响：500 套预置队伍里 8 套带着这两个特性之一：Pickpocket 都在 Weavile 上（OU 的 48、49、50、51、150 号，都带着讲究系列道具，道具丢了之后才会生效）；Magician 在 Hoopa-Unbound 上（OU 的 16、56 号）和 Hoopa 上（Ubers 的 431 号）。带着 Pickpocket 的宝可梦被打时本该偷到道具而偷不到；它出手打中对方、自己没带道具时，反而不该偷却偷了。
- 连带：信息契约的道具三态靠事件说出道具有没有（收口那一批）：Magician 偷到之后有一条 `obtain`（攻击方得到了什么），被打的一方丢了道具没有事件。
- 建议：拆成两处——攻击方是 Magician 时偷对方的；被打的一方是 Pickpocket、招式带 `contact`、它没带道具时偷攻击方的。公告的是偷的那一方的特性；被打的一方丢了道具也交一条事件（像 `knockoff` 那样）。改规则，带着它的对局会变，要声明差异、带回归用例（被打的一方偷到、攻击方带着 Pickpocket 不偷、Magician 照旧）。
- 验证：仓库根目录下运行 `python -c "$(cat pickpocket_probe.py)"`（探针在 PR #66 的证据目录里），四个场面各打一回合：被打的一方带着 Pickpocket——双方的道具都没变（规则上它应当拿到攻击方的 Leftovers）；攻击方带着 Pickpocket——攻击方拿到了对方的 Leftovers（规则上不应当）；攻击方带着 Magician——拿到了（对）；招式没有命中——不变。2026-12-05 在 PR #65 的末梢 `30c3c65` 上。
- 级别：P3（规则错误，8 套队伍会见；对局不崩）。
- 来源：历史遗留。收口那一批（阶段 3）盘点哪些事件说出道具时读代码看到，跑了探针确认；没有修。

### 175. Air Balloon 从不起作用：不接地，也不会被打爆

- 症状：带着 Air Balloon 的宝可梦照常被地面系招式打中，入场时也没有“飘在气球上”这一句；打中以后气球还在。
- 位置：三处用 `is` 比较这个带空格的字符串：`lib/functions.py:93`（`imm_ground`，接地判定）、`engine/mon.py:577`（受攻击之后打爆）、`main/utils.py:236`（入场公告）。道具的名字是队伍解析用正则从队伍文本里切出来的（`lib/read_team.py:37`），和代码里的字面量不是同一个对象；Python 只驻留像标识符的字面量，带空格的不驻留，所以这三处永远是 False。
- 规则：带着 Air Balloon 的宝可梦不接地，不受地面系招式的攻击；入场时公告（重力之下不公告）；被伤害类招式打中（隔着替身也算）气球就爆。对照过 Pokémon Showdown 的实现。
- 影响：500 套预置队伍里带 Air Balloon 的 3 套。
- 连带：没有。
- 建议：三处改成 `==`，再按规则补上入场公告和“打中就爆”。这是声明的行为差异（语料会变），单独一个 PR。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _lost, _mon, _pivot, _team, _turn
  foe = _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Earthquake', 'Splash', 'Tackle', 'Flail']))
  seen = []
  for item, ability in (('Air Balloon', 'Natural Cure'), (None, 'Levitate')):   # holding the balloon, then hovering
      g = _battle(_mon('Starmie', item, ability, ['Splash', 'Tackle', 'Bubble', 'Growl']), foe)
      with _Pinned(): lines = _turn(g, 'Splash', 'Earthquake')   # Starmie holds the item; the foe hits with Earthquake
      seen.append((item, _lost(g, 0), _pivot(g, 0).item, [line for line in lines if 'alloon' in line or "didn't" in line]))
  print(seen)
  ```

  ```
  [('Air Balloon', 24, 'Air Balloon', []), (None, 0, 'None', ["It didn't effect Satoshi 's Starmie ..."])]
  ```

  前一个是带着气球的：HP 照样掉了、气球还在、战报里没有它；后一个是同一只宝可梦换成飘浮：HP 没掉，战报说 “It didn't effect”。

  另外运行：

  ```bash
  python -c "import re; print(re.search('(Air Balloon)', 'x Air Balloon').group(1) is 'Air Balloon')"
  ```

  打出：

  ```
  False
  ```

  （正则切出来的字符串和代码里的字面量不是同一个对象：打印的是 `False`。）
- 级别：P3（规则错误，预置队伍里 3 套会见）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 181. Eject Button 和 Red Card 被变化招式打中也会发动

- 症状：带着 Eject Button 的宝可梦被 Thunder Wave、Toxic 这样的变化招式打中，道具就发动、当场换人。Red Card 是同一段代码。
- 位置：`main/utils.py:620–656` 的 `move_after_hit` 不看这一招是不是伤害类的；`move_hits`（`main/utils.py:587–590`）在每一招的效果之后都调它。
- 规则：两个道具都是被伤害类招式打中之后才发动。对照过 Pokémon Showdown 的实现。
- 影响：500 套预置队伍里带 Eject Button 的 3 套、Red Card 的 1 套。
- 连带：没有。
- 建议：`move_after_hit` 开头加上“变化招式就返回”。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  team = _team(_block('Magikarp', 'Eject Button', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']))
  g = _battle(_mon('Starmie', None, 'Natural Cure', ['Thunder Wave', 'Splash', 'Tackle', 'Bubble']), team)
  before = _pivot(g, 1).pkm_id               # where in the team the Pokemon on the field sits
  with _Pinned(): lines = _turn(g, 'Thunder Wave', 'Splash')   # a status move hits the holder
  print(before, _pivot(g, 1).pkm_id, [line for line in lines if 'Eject' in line or 'sent out' in line])
  ```

  ```
  0 1 ["(BJK 's Magikarp used Eject Button!)", 'BJK sent out Magikarp!']
  ```

  头两个数是场上那一只在队伍里的位置（这一回合之前、之后）：被 Thunder Wave 打中，道具就发动、换人了。
- 级别：P3（规则错误，预置队伍里 4 套会见）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 182. Color Change 把宝可梦变成 `NoAttr` 属性

- 症状：带 Color Change 的宝可梦被打中以后，属性变成 `['NoAttr']`（相性表里这一列对谁都是 1：它从此对所有招式都是中性相性，原来的免疫和抵抗都没有了）。
- 位置：`engine/mon.py:587–589` 把 `damage` 的参数 `attr` 当成这一招的属性交给 `change_type`；招式的伤害调 `damage` 时传的是 `attr='NoAttr'`（`main/utils.py:690`），只有隐形岩（`engine/mon.py:949`）和灼伤（`engine/mon.py:687`）两处传真正的属性。
- 规则：变成打中它的那一招的属性。对照过 Pokémon Showdown 的实现。
- 影响：500 套预置队伍里没有带 Color Change 的。
- 连带：没有。
- 建议：`damage` 另收一个“这一击的属性”，Color Change 用它。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  g = _battle(_mon('Kecleon', None, 'Color Change', ['Splash', 'Tackle', 'Bubble', 'Growl']),
               _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Tackle', 'Splash', 'Flail', 'Bubble'])))
  me = _pivot(g, 0)
  with _Pinned(): _turn(g, 'Splash', 'Tackle')      # Kecleon is hit by a Normal move
  print(me.attr)
  ```

  ```
  ['NoAttr']
  ```

  本该是 `['Normal']`（Tackle 的属性）。
- 级别：P3（规则错误，预置队伍里见不到）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 183. Big Root 让自我回复的招式也多回 30%

- 症状：带着 Big Root 用 Recover，回 64.8% 而不是 50%：所有经 `heal()` 的回复都乘了 1.3。
- 位置：`engine/mon.py:395–396`。
- 规则：Big Root 只加强吸取类招式、寄生种子、扎根、Aqua Ring、Strength Sap 的回复（乘 1.3），对别的回复不生效。对照过 Pokémon Showdown 的实现。
- 影响：500 套预置队伍里没有带 Big Root 的。
- 连带：没有。
- 建议：`heal()` 带上“是哪一种回复”，只有那几种乘 1.3。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _mon, _pivot, _team, _turn, FODDER
  seen = []
  for item in ('Big Root', None):
      g = _battle(_mon('Starmie', item, 'Natural Cure', ['Recover', 'Splash', 'Tackle', 'Bubble']), _team(FODDER))
      me = _pivot(g, 0)
      me.HP = me.maxHP // 4
      with _Pinned(): _turn(g, 'Recover', 'Splash')
      seen.append((item, me.HP - me.maxHP // 4))
  print(seen)
  ```

  ```
  [('Big Root', 210), (None, 162)]
  ```

  带着 Big Root 用 Recover 回了多少、不带时回了多少（Recover 回的是最大 HP 的一半）。
- 级别：P3（规则错误，预置队伍里见不到）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 184. 寄生种子对带 Magic Guard 的宝可梦没扣血，种下的一方却回了 1 点

- 症状：被种下 Leech Seed 的宝可梦带 Magic Guard：回合末它不扣血，战报却照样有寄生种子那一句，种下的一方回 1 点（“healed 0.4%”）。
- 位置：`engine/mon.py:727–730`：`dmg = damage(...)` 在 Magic Guard 下交回 False（`engine/mon.py:504–505`），`heal(log, target, env, players, dmg)` 把 False 当成 0、又当成至少 1（`engine/mon.py:397`）。
- 规则：没有造成伤害就没有吸取。对照过 Pokémon Showdown 的实现。
- 影响：带 Magic Guard 的宝可梦被种下寄生种子的对局。500 套预置队伍里带 Magic Guard 的 36 套、带 Leech Seed 的 72 套。每回合差 1 点，胜负偶尔会因此不同。
- 连带：没有。
- 建议：`damage` 交回 0（不再用 False 表示“没扣”），`heal` 只在大于 0 时回。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _mon, _pivot, _team, _turn
  g = _battle(_mon('Starmie', None, 'Magic Guard', ['Splash', 'Tackle', 'Bubble', 'Growl']),
               _mon('Magikarp', None, 'Swift Swim', ['Leech Seed', 'Splash', 'Tackle', 'Flail']))
  me, foe = _pivot(g, 0), _pivot(g, 1)
  with _Pinned(): _turn(g, 'Splash', 'Leech Seed')
  foe.HP -= 60
  with _Pinned(): lines = _turn(g, 'Splash', 'Splash')   # the end of this round: Leech Seed acts
  print(me.maxHP - me.HP, foe.HP - (foe.maxHP - 60), [line for line in lines if 'leech seed' in line or 'healed' in line])
  ```

  ```
  0 1 ["Satoshi 's Starmie 's health was sapped by leech seed!", "(BJK 's Magikarp was healed 0.4% of it's health!)"]
  ```

  被种下的 Starmie 掉了 0 点；种它的 Magikarp（缺 60 点、没有道具）回了 1 点，战报里寄生种子那一句照样有。
- 级别：P3（规则错误，每回合差 1 点）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 185. 被同命带走的宝可梦还会“发动”Moxie、Beast Boost、Battle Bond

- 症状：带 Moxie 的宝可梦打倒一只当回合用了 Destiny Bond 的宝可梦，自己也倒下；战报里同命那一句之后还有一句 “[… 's Moxie]”。Beast Boost 一样。Battle Bond 更进一步：已经倒下的 Greninja 被变成了 Greninja-Ash（名字、种族值、属性都改了）。
- 位置：`engine/mon.py:547–564`：`damage` 里先结算同命（使用者倒下），之后没有再看 `user.alive` 就走 Battle Bond（`bond_evolve`）、Moxie、Beast Boost 那三段。`boost` 自己见了倒下的会返回，所以 Moxie、Beast Boost 只多一句战报；`bond_evolve` 没有这道检查。
- 规则：倒下的宝可梦不发动特性。对照过 Pokémon Showdown 的实现。
- 影响：Moxie、Beast Boost 只是战报多一句；Battle Bond 留下一只改了名字和能力的倒下的宝可梦，对局的结果应当不受影响（没有逐局比过）。500 套预置队伍里带 Battle Bond 的 26 套、Beast Boost 的 96 套、Moxie 的 3 套、Destiny Bond 的 8 套。
- 连带：没有。
- 建议：那三个 `if` 前加上 `user.alive`。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
  seen = []
  foe = _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Destiny Bond', 'Splash', 'Tackle', 'Flail']))
  for name, ability in (('Garchomp', 'Moxie'), ('Greninja', 'Battle Bond')):
      g = _battle(_mon(name, None, ability, ['Tackle', 'Splash', 'Bubble', 'Growl']), foe)
      me, her = _pivot(g, 0), _pivot(g, 1)
      with _Pinned(): _turn(g, 'Splash', 'Destiny Bond')
      her.HP = 1
      with _Pinned(): lines = _turn(g, 'Tackle', 'Splash')   # the knock-out takes the user down with Destiny Bond
      seen.append((me.alive, me.name, [line for line in lines if 'Moxie' in line or 'Bond' in line or 'Ash' in line]))
  print(seen)
  ```

  ```
  [(False, 'Garchomp', ["[Satoshi 's Garchomp 's Moxie]"]), (False, 'Greninja-Ash', ["[Satoshi 's Greninja 's Battle Bond]", "Satoshi 's Greninja transformed into Greninja-Ash!"])]
  ```

  两个都：使用者已经倒下（`False`），战报里还是有它的特性；后一个里它的名字已经是 `Greninja-Ash`。
- 级别：P3（只多一句战报和一只倒下的宝可梦的名字）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 186. 另外十二个特性没有任何处理

- 症状：这些特性在引擎里一条规则也没有，带着和没有一样：Justified、Cursed Body、Early Bird、Queenly Majesty、Telepathy、Aura Break、Bad Dreams、Corrosion、Parental Bond、Surge Surfer、Symbiosis、Neutralizing Gas。
- 位置：`engine/`、`main/`、`lib/` 里找不到这些名字（`ai/neural/ids.py` 里有的是编号表，不是规则）；Queenly Majesty、Telepathy 各只出现一次，在 `engine/queries.py` 的 `MOLD_BREAKER_SEES_THROUGH` 名单里。
- 规则：各自的常规效果。
- 影响：500 套预置队伍里带 Justified 的 37 套、Cursed Body 12 套、Early Bird 5 套、Queenly Majesty 和 Telepathy 各 3 套、Aura Break、Bad Dreams、Corrosion 各 2 套、Parental Bond、Surge Surfer、Symbiosis 各 1 套；Neutralizing Gas 没有。
- 连带：同类已经记了的：第 51 条（Shadow Tag）、第 52 条（Sturdy）、第 126 条（Desolate Land、Primordial Sea、Delta Stream）。
- 建议：阶段 5 迁特性的时候一个特性一个钩子函数加一条用例（[`plans/STAGE5_RULES.md`](plans/STAGE5_RULES.md)）。
- 验证：2026-12-11 在 `2475423` 上读代码，并从仓库根目录运行：

  ```bash
  grep -rn -F -e Justified -e "Cursed Body" -e "Early Bird" -e "Queenly Majesty" -e Telepathy -e "Aura Break" -e "Bad Dreams" -e Corrosion -e "Parental Bond" -e "Surge Surfer" -e Symbiosis -e "Neutralizing Gas" engine main lib | cut -d: -f1,2
  ```

  打出：

  ```
  engine/queries.py:35
  engine/queries.py:36
  ```

  （十二个名字里只有这两个在规则代码里出现，都在 `engine/queries.py` 的名单里。）
- 级别：P2（规则错误，带 Justified 的 37 套会见）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 195. 击落、戏法和 Magician 拿得走带不走的东西：Sticky Hold 的道具、阿尔宙斯的石板、原始回归的宝珠

- 症状：规则上拿不走的道具，在引擎里照拿。击落（Knock Off）打中带 Sticky Hold 的宝可梦，道具被打掉（战报照常是"knocked off …'s Leftovers!"），特性一声不响；也打得掉阿尔宙斯（Arceus）的石板（打掉以后它的属性不变，只是没了石板）、盖欧卡（Kyogre）的蓝宝珠、固拉多（Groudon）的红宝珠、起源形态骑拉帝纳（Giratina-Origin）的白金宝珠。戏法（Trick）和它们照常交换；带 Magician 的攻击方把它们偷走（引擎把 Pickpocket 也写在攻击方那一段里，第 127 条，结果相同）。超级石和 Z 石不会丢；带在别的宝可梦身上的超级石（本来拿得走）也丢不了。击落打在带石板的 `Arceus-Fire` 上威力还乘了 1.5（规则上石板拿不走，不该乘）。
- 位置：`engine/mon.py:168–182` 的 `lose_item` 只拦超级石和 Z 石（第 169 行）；调它的三处都不再问别的：击落 `main/utils.py:761–764`，Magician 和 Pickpocket `main/utils.py:766–769`，戏法 `main/utils.py:965–971`。Sticky Hold、Silvally 的记忆、阿尔宙斯的石板这三条写在 `main/pokemon.py:270–273` 的 `can_lose_item` 里，仓库里没有任何文件调用它；击落威力那头另有一份（`engine/queries.py:270–276`），它认的是名字正好是 `Arceus`、`Silvally` 的，预置队伍里的形态（`Arceus-Fire` 这些）不认；蓝宝珠、红宝珠、驱动器（Drive）哪里都没有写。
- 规则：对照过 Pokémon Showdown 的实现（npm 包 `@pkmn/sim` 0.11.0 的招式、道具和特性数据）：拿走道具都要过 `TakeItem` 这一道，拒绝的拿不走。Sticky Hold：别的宝可梦来拿、或者招式是击落时拒绝。石板：持有方是阿尔宙斯就不给拿；记忆：持有方是 Silvally；驱动器：持有方是 Genesect；蓝宝珠、红宝珠：持有方是对应的盖欧卡、固拉多。Z 石谁都拿不走。超级石只替对得上那一只拒绝，别的宝可梦拿着就拿得走。击落只在道具拿得走时威力乘 1.5。引擎自己的招式表里击落的说明写的也是这些（`Moves['knockoff']['desc']`，白金宝珠也在里面）；Showdown 0.11.0 的白金宝珠没有“拿不走”这一条，两边的出处不一致，修的时候定一个。
- 影响：预置队伍里阿尔宙斯带石板的 170 套、盖欧卡带蓝宝珠的 17 套、固拉多带红宝珠的 201 套、骑拉帝纳带白金宝珠的 32 套，都在 Ubers；带击落的 194 套（其中 Ubers 25 套）、带戏法的 27 套、带 Magician 的 3 套、带 Pickpocket 的 5 套。Ubers 的预置队伍之间打得到（带击落的队伍对上带石板的阿尔宙斯、带宝珠的盖欧卡和固拉多）。带 Sticky Hold 的、Silvally 带记忆的、Genesect 带驱动器的预置队伍没有（带 Genesect 的进不了场，第 20 条，驱动器那一条没有跑）。
- 连带：第 127 条（Pickpocket 和 Magician 写在同一段，偷的时候一样不问）；第 126 条（原初回归没有机制，宝珠在引擎里是死道具：拿走了只影响击落的威力和戏法，威力那一句是读 `engine/queries.py:270–276` 看的）；第 196 条（戏法换不成时的结算）。
- 建议：把“这只宝可梦的这件道具拿不走吗”写成一处（Sticky Hold、石板、记忆、驱动器、宝珠、Z 石、对得上的超级石），`lose_item`、戏法、Magician 和 Pickpocket、`engine/queries.py` 里击落的威力都问它；`can_lose_item` 删掉或者并进那一份。阶段 5 迁道具规则时一起做，或者单独修（规则修复单独开 PR、带测试和新基线）。
- 验证：2026-12-11 在 `12817b3` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭几局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。

  前十四行每行是（被打的一方之后的道具，用招式的一方之后的道具）；用招式的一方是 Blissey，带 Sitrus Berry（带 Magician 那几行不带道具）。规则上前十二行里被打的一方的道具都该留着。最后一行：石板拿不走，击落的威力不该乘 1.5，`Arceus-Fire` 带着石板时却乘了（名字正好是 `Arceus` 的才不乘）。

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _pivot, _turn
  PASS = ['Splash', 'Celebrate', 'Hold Hands', 'Swallow']
  def sheet(species, item, ability, moves):        # six alike; no item line when there is no item
      lines = [species] if item is None else ['%s @ %s' % (species, item)]
      text = '\n'.join(lines + ['Ability: ' + ability, 'EVs: 252 HP', 'Adamant Nature'] + ['- ' + m for m in moves])
      return '\n\n'.join(text for _ in range(6))
  def after(holder, move, ability='Healer', item='Sitrus Berry'):
      g = _battle(sheet(holder[0], holder[1], holder[2], PASS), sheet('Blissey', item, ability, [move] + PASS[:3]))
      target, user = _pivot(g, 0), _pivot(g, 1)
      with _Pinned(): _turn(g, 'Splash', move)
      return target.item, user.item          # what the one hit holds afterwards, what the user holds afterwards
  ARCEUS = ('Arceus-Fire', 'Flame Plate', 'Multitype')
  SILVALLY, GOLEM = ('Silvally', 'Fire Memory', 'RKS System'), ('Golem', 'Leftovers', 'Sticky Hold')
  out = []                    # gathered: the engine prints its own lines between the battles
  for holder in (ARCEUS, SILVALLY, GOLEM):
      for move in ('Knock Off', 'Trick'):
          out.append('%s hit by %s -> %r' % (holder[0], move, after(holder, move)))
      out.append('%s hit by Magician Quick Attack -> %r' % (holder[0], after(holder, 'Quick Attack', 'Magician', None)))
  for holder in (('Kyogre', 'Blue Orb', 'Drizzle'), ('Groudon', 'Red Orb', 'Drought'),
                 ('Giratina-Origin', 'Griseous Orb', 'Levitate')):
      out.append('%s hit by Knock Off -> %r' % (holder[0], after(holder, 'Knock Off')))
  out.append('Charizard hit by Knock Off -> %r' % (after(('Charizard', 'Charizardite X', 'Blaze'), 'Knock Off'),))
  out.append('Snorlax holding the stone of another Pokemon, hit by Knock Off -> %r'
             % (after(('Snorlax', 'Charizardite X', 'Thick Fat'), 'Knock Off'),))


  def lost(holder):                           # the HP a Knock Off takes from the one that holds it
      g = _battle(sheet(holder[0], holder[1], holder[2], PASS), sheet('Blissey', 'Sitrus Berry', 'Healer', ['Knock Off'] + PASS[:3]))
      me = _pivot(g, 0)
      with _Pinned(): _turn(g, 'Splash', 'Knock Off')
      return me.maxHP - me.HP


  out.append('Knock Off takes %d HP of Arceus-Fire @ Flame Plate, %d of the same with no item, %d of Arceus @ Draco Plate'
             % (lost(ARCEUS), lost(('Arceus-Fire', None, 'Multitype')), lost(('Arceus', 'Draco Plate', 'Multitype'))))
  print('\n'.join(out))
  ```

  打出的最后 15 行是：

  ```
  Arceus-Fire hit by Knock Off -> (None, 'Sitrus Berry')
  Arceus-Fire hit by Trick -> ('Sitrus Berry', 'Flame Plate')
  Arceus-Fire hit by Magician Quick Attack -> (None, 'Flame Plate')
  Silvally hit by Knock Off -> (None, 'Sitrus Berry')
  Silvally hit by Trick -> ('Sitrus Berry', 'Fire Memory')
  Silvally hit by Magician Quick Attack -> (None, 'Fire Memory')
  Golem hit by Knock Off -> (None, 'Sitrus Berry')
  Golem hit by Trick -> ('Sitrus Berry', 'Leftovers')
  Golem hit by Magician Quick Attack -> (None, 'Leftovers')
  Kyogre hit by Knock Off -> (None, 'Sitrus Berry')
  Groudon hit by Knock Off -> (None, 'Sitrus Berry')
  Giratina-Origin hit by Knock Off -> (None, 'Sitrus Berry')
  Charizard hit by Knock Off -> ('Charizardite X', 'Sitrus Berry')
  Snorlax holding the stone of another Pokemon, hit by Knock Off -> ('Charizardite X', 'Sitrus Berry')
  Knock Off takes 18 HP of Arceus-Fire @ Flame Plate, 13 of the same with no item, 13 of Arceus @ Draco Plate
  ```

- 级别：P2（规则错误；Ubers 的预置队伍之间打得到，对局的结果会不一样）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的第一批（护栏和规则语料，`docs/plans/STAGE5_RULES.md` 第 5a 节）、给规则语料配对局时见到，回代码核对、对照 Pokémon Showdown 并照下面“验证”里的命令跑过，不在那一批的范围里（不动规则代码），没有修。


### 196. 戏法（Trick）的结算顺序反了：对方的东西先到自己手里——对方带超级石或 Z 石时自己多出一份，对方没带道具时把自己的送过去

- 症状：(1) 对方带着它自己的超级石或 Z 石，戏法之后对方还带着，用戏法的一方手里多出同一块（战报是"switched its item with …"、"obtained Charizardite X!"），自己原来的道具没了。(2) 对方没带道具，戏法不失败，把自己的道具送给对方（"Satoshi 's Snorlax obtained Sitrus Berry!"），自己变成没带道具。(3) 对方带 Sticky Hold 的道具照样换走（第 195 条）。用戏法的一方自己带超级石或 Z 石时才是失败的（"But it failed!"），双方的道具都不变。
- 位置：`main/utils.py:965–971`：先把对方的道具给自己（`lose_item(self.log, user, env, players, target.item)`——对方的道具拿不走时这一步也照做），再把自己的给对方（到这一步才问对方拿不拿得走）；之前也不看对方有没有道具。
- 规则：对照过 Pokémon Showdown 的实现（npm 包 `@pkmn/sim` 0.11.0 的招式、道具和特性数据）：对方带 Sticky Hold 时招式失败（`onTryImmunity`）；双方都没带道具时失败；两样道具先各自试着拿下（`takeItem`），有一样拿不下就都放回去、招式失败，都拿得走才交换。
- 影响：带戏法的 27 套（OU 12 套、UU 15 套）；同一分级里带超级石的队伍 OU 145 套、UU 97 套，带 Z 石的 OU 141 套、UU 75 套：戏法碰上超级石和 Z 石的对方是常事，结果和规则不同。
- 连带：第 43 条（Switcheroo 完全没有效果：戏法的恶属性版本）；第 195 条（哪些道具拿不走）；第 197 条（Thief 和 Covet）。
- 建议：照 Showdown 的次序：对方没有道具或带 Sticky Hold 就失败；两样都先问拿不拿得走（用第 195 条的那一处），拿不成都放回去；都拿得走再换。
- 验证：2026-12-11 在 `12817b3` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭几局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。

  每行是（对方之后的道具，用戏法的 Blissey 之后的道具）和战报里说到 Blissey 的各行。规则上前两行招式失败、双方的道具都不变，第三行也是。

  ```python
  from tests.test_engine_mold_breaker import _Pinned, _battle, _pivot, _turn
  PASS = ['Splash', 'Celebrate', 'Hold Hands', 'Swallow']
  def sheet(species, item, ability, moves):        # six alike; no item line when there is no item
      lines = [species] if item is None else ['%s @ %s' % (species, item)]
      text = '\n'.join(lines + ['Ability: ' + ability, 'EVs: 252 HP', 'Adamant Nature'] + ['- ' + m for m in moves])
      return '\n\n'.join(text for _ in range(6))
  def trick(target, user_item='Sitrus Berry'):
      g = _battle(target, sheet('Blissey', user_item, 'Healer', ['Trick'] + PASS[:3]))
      with _Pinned(): lines = _turn(g, 'Splash', 'Trick')
      return (_pivot(g, 0).item, _pivot(g, 1).item), [line for line in lines if 'Blissey' in line or 'failed' in line]
  out = ['at Charizard @ Charizardite X -> %r' % (trick(sheet('Charizard', 'Charizardite X', 'Blaze', PASS)),),
         'at Charizard @ Firium Z -> %r' % (trick(sheet('Charizard', 'Firium Z', 'Blaze', PASS)),),
         'at a Snorlax with no item -> %r' % (trick(sheet('Snorlax', None, 'Thick Fat', PASS)),),
         'by a Blissey @ Charizardite X at Snorlax @ Leftovers -> %r'
         % (trick(sheet('Snorlax', 'Leftovers', 'Thick Fat', PASS), 'Charizardite X'),)]
  print('\n'.join(out))
  ```

  打出的最后 4 行是：

  ```
  at Charizard @ Charizardite X -> (('Charizardite X', 'Charizardite X'), ["BJK 's Blissey used Trick!", "BJK 's Blissey switched its item with Satoshi 's Charizard!", "BJK 's Blissey obtained Charizardite X!"])
  at Charizard @ Firium Z -> (('Firium Z', 'Firium Z'), ["BJK 's Blissey used Trick!", "BJK 's Blissey switched its item with Satoshi 's Charizard!", "BJK 's Blissey obtained Firium Z!"])
  at a Snorlax with no item -> (('Sitrus Berry', None), ["BJK 's Blissey used Trick!", "BJK 's Blissey switched its item with Satoshi 's Snorlax!"])
  by a Blissey @ Charizardite X at Snorlax @ Leftovers -> (('Leftovers', 'Charizardite X'), ["BJK 's Blissey used Trick!", "BJK 's Blissey switched its item with Satoshi 's Snorlax!", 'But it failed!'])
  ```

- 级别：P2（规则错误，带戏法的 27 套会见）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的第一批（护栏和规则语料，`docs/plans/STAGE5_RULES.md` 第 5a 节）、给规则语料配对局时见到，回代码核对、对照 Pokémon Showdown 并照下面“验证”里的命令跑过，不在那一批的范围里（不动规则代码），没有修。

## 三、AI

### 107. 用 U-turn 的宝可梦自己的逃出包带被对方的追打触发时，这一回合它这一方换两次

- 症状：带着逃出包带的宝可梦用 U-turn（Volt Switch 同），对方后手的追打（Pursuit）打中它、触发了逃出包带：逃出包带把它换下场，替补上来之后 U-turn 自己的换人又把替补换下去，这一方一回合连换两次。
- 位置：`engine/turn.py` 的 `TurnFlow`：追打后面那一处换人算作 U-turn 使用者自己的（`UsersOwn`），和逃出包带的那一处各问一次。
- 规则：没有核实到。神奇宝贝百科（英文版）的 U-turn 和逃出包带条目只写了另一种情形：U-turn、Volt Switch 打中带逃出包带的一方并触发它时，出招的一方不换——这一种引擎是对的。出招的一方自己带着逃出包带、又被对方的招触发时换几次，没有查到依据。
- 影响：带逃出包带又会 U-turn、Volt Switch 的宝可梦，碰上后手用它打一番的对手。2026-12-01 的 500 套预置队伍里带逃出包带的有 3 套。
- 验证：2026-12-02 在架构重构的分支 `refactor/emergency-exit-request` 上用探针看过（Crobat 带逃出包带用 U-turn，对面 Golisopod 带生命宝珠、血量刚好在一半之上，用追打）：战报是逃出包带、换人，接着又一次换人。架构重构阶段 2c 的变异检查里撤销这一处归属的那一项，在录下来的对局里没有可观察的效果。核实规则之前没有动。

### 15. Smart AI 不按回合数判断对方的锁定何时结束

- 症状：对方的 Outrage 结束后的那一回合，Smart AI 仍假设对方只能继续出 Outrage，直到对方实际用了别的招。
- 位置：`ai/smart_ai/brain.py` 的 `SmartAI._track_move`，`mem.lock` 里的计数封顶在 3，但没有被用上；`ai/smart_ai/model.py` 的 `FoeMon.usable_move_ids`。
- 影响：偶尔误判一回合。这是建模上的简化，不是崩溃。
- 验证：读代码。

### 67. AI 对"对方刚上场"的判断和引擎不一致

- 症状：Smart AI 用 `fresh` 和 `activate` 两个标记估计对方场上的宝可梦是不是刚上场、入场特性会不会再触发，再把它们写进模拟用的引擎对象。实测三种情形都和引擎对不上：
  - 第 1 回合，对方的首发：引擎里是 `switch_on=True`、`activate=False`（入场特性已经触发过了），AI 的模型是 `fresh=True`、`activate=True`。
  - 第 2 回合，同一只首发：引擎里 `switch_on=False`，AI 还是 `fresh=True`。
  - 第 3 回合，对方在第 2 回合中途换上来的那只：引擎里 `switch_on=False`，AI 是 `fresh=True`。
- 位置：`ai/smart_ai/model.py`，`FoeMon._build` 的末尾按 `pivot_seen`、`pivot_is_lead` 算这两个标记，导出引擎对象时写成 `d['switch_on']` 和 `d['activate']`；`ai/smart_ai/evaluate.py` 的 `exchange` 按 `switch_on` 决定要不要把对方的 Fake Out 算进威胁。
- 影响：前两种情形引擎是对的（第 66 条的对照），AI 在第 2 回合仍然提防对方首发的 Fake Out。第三种情形引擎是错的（第 66 条），AI 的判断反而符合规则，但它模拟用的是真实的引擎代码，所以模拟不出对方真实的 Fake Out 结果。`activate` 的差别目前没发现实际影响。只涉及带 Fake Out / First Impression 的对手，影响小。Genius AI 建立在 Smart AI 上，同样受影响。
- 验证：Smart AI 对随机 AI，第 1、2 回合双方都用第一招，第 2 回合对方中途换人。每个决策点同时读引擎里对方场上宝可梦的 `switch_on`、`activate` 和 AI 模型里的 `fresh`、`activate`，就是上面三行。

### 68. Smart AI 的估值函数会消耗克隆体上的道具

- 症状：AI 每次决策会克隆一份对局用来估值。算伤害时用到一般宝石、属性减免树果这类"用一次就没了"的道具，引擎的 `calc_dmg` 会真的把克隆体上的道具吃掉。之后同一轮决策里再用这份克隆体估值，看到的都是没有道具的宝可梦。
- 位置：`ai/smart_ai/evaluate.py` 的 `Evaluator.damage`，它调用 `Utils.calc_dmg`；`main/utils.py` 的 `calc_dmg` 里一般宝石那一段直接用掉宝石（`use_item(self.log, user, env, players)`），减免树果是 `use_item(self.log, target, env, players, add_log=False)`。阶段 2h 起有了一个不消耗的问法：`engine/queries.py` 的 `damage` 只说出这一击会用掉什么（`spends`），用掉是 `Utils.calc_dmg` 做的；让策略 AI 改问它，决策会变，要单独比决策和评分。
- 影响：对局里的真实宝可梦不受影响，偏差只在估值的数字上。带一般宝石的 Mamoswine：先算 Return（伤害 786），克隆体上的宝石就没了；接着算 Body Slam 是 504，带着宝石算应该是 655。同一个局面的静态估值，宝石被消耗之后是 0.281，宝石还在时是 0.332。
- 验证：如上。真实的那只 Mamoswine 身上的宝石还在。

### 69. 模拟里的引擎异常被吞掉，而且对局里不上报

- 症状：Smart AI / Genius AI 在克隆体上模拟回合时引擎抛了异常，这一场模拟直接改用一个兜底分数，决策照常进行。异常不打印，也不进日志，只给 `engine_errors` 加一，而这个计数只有测试会断言它等于 0。对手带 Moody 这种每回合末必崩的特性时，AI 整局都在用兜底分数下棋，没有任何提示。
- 位置：`ai/smart_ai/brain.py` 的 `_simulate`，`except Exception: self.engine_errors += 1`；`ai/genius_ai/brain.py` 里是同一种写法。
- 影响：第 19–27 条这类崩溃在 AI 对局里会表现成"AI 莫名其妙下得差"，排查时看不到报错。
- 验证：读代码。

### 70. Smart AI 没有把挣扎算进对方的行动

- 症状：对方场上的宝可梦所有招式都没有 PP 时，引擎会让它用 Struggle（第 36 条）。Smart AI 列举对方这一回合的行动时，找不到可用招式就记成"空过"，模拟里对方什么都不做，我方所有行动的评分都一样。Genius AI 在自己的 `_foe_actions` 里补上了 Struggle。
- 位置：`ai/smart_ai/brain.py` 的 `_choose`，`if not foe_acts: foe_acts = [('pass', None, 1.0)]`；`ai/smart_ai/model.py` 的 `FoeMon.usable_move_ids` 只返回还有 PP 的招式。对照 `ai/genius_ai/brain.py` 的 `_foe_actions`。
- 影响：残局里对方没 PP 时，`AI_LEVEL='smart'` 的 AI 会低估对方。Genius 是默认 AI，不受影响。
- 验证：读代码。

### 76. 旧的 BetaPlayer 在约四成的随机对局里崩在自己的代码里

- 症状：`AlphaPlayer` 对 `BetaPlayer`，随机预置队伍，两批共 1200 局。`BetaPlayer` 一侧有 463 局（38.6%，两批分别是 37.2% 和 40.0%）抛异常，对局中止。同一个 1200 局里 `AlphaPlayer` 一侧一次都没崩；另有 3 局因为有 AI 交出了非法动作被中止（旧 AI 被锁招时选了被屏蔽的招式，2026-11-30 已修复），1 局是引擎自己的异常。一局只记第一个异常，所以下表每种的比例都是下限。

| 占 1200 局 | 什么时候 | 报错和位置 | 复现用的种子和队伍 |
|---|---|---|---|
| 241 局（20.1%） | 轮到它选换上谁时，对方场上是一只已经倒下的宝可梦：双方在同一回合各有宝可梦倒下（比如对方用自爆），或者它的 U-turn / Volt Switch 打倒了对方。对方还没选出替补，观测里对方在场的那只 HP 是 0 | `ZeroDivisionError`。`lib/tool2.py` 的 `find_threaten_move`，`perc = dmg / target['hp']` | `80521324`，4,38 |
| 88 局（7.3%） | 找不到合适的队员时，`find_best_counter` / `find_best_check` 交回占位值 `{'name': None}`，还给它一个极小的权重（千万分之一或百万分之一）。它只剩最后一只、别的候选权重也很小时，占位值就被抽中 | 选招时 `find_move_id` 返回 `None`：多数在 `masks['z'][None]` 处抛 `TypeError`；能 Mega 时交出招式编号是 `None` 的动作，在 `check_valid_action` 里抛 `TypeError`。选替补时在 `find_best_switch` 末尾的 `action['id']` 抛 `KeyError` | `634621275`，2,28；`303516320`，47,30 |
| 48 局（4.0%） | 对方队伍里有 Salazzle 或 Aegislash（预置队伍 14、51），选首发时就崩 | `KeyError`。`get_moveset` 的 `Moveset[name]`：使用率统计 `data/moveset.py` 里没有这两种 | `14939938`，14,43 |
| 46 局（3.8%） | 对方场上的宝可梦还活着，但 HP 不到最大值的 0.5%（比如靠气势披带剩下 1 点）。`Game.get_state` 给对方的 `hp_perc` 是 `round(pkm.HP / pkm.maxHP, 2)`，1/304 四舍五入成 0，`calc_stats` 据此把对方的 HP 算成 0 | `ZeroDivisionError`，和第一行是同一句 | `135520872`，9,37 |
| 40 局（3.3%） | 对方队伍里有百变怪（预置队伍 49），选首发时就崩 | `KeyError: 'Hardy'`。`gen_stats` 的 `Nature[nature]`：统计里百变怪的性格写的是 Hardy，`lib/const.py` 的性格表里只有 20 种非中性性格 | `573258819`，49,40 |

- 影响：只影响 `AI_LEVEL = 'beta'` 和基准里的 `BetaPlayer`。50 套能用的预置队伍里，它对 3 套连首发都选不出来。对局线程没有异常兜底（第 73 条），按同样的机理，界面上选 beta 的对局会卡住，没有在界面里复现。2026-12-01 复核：500 套预置队伍里有 363 套至少带一只使用率统计里没有的物种（ubers 238 套、UU 110 套每套都有，OU 8 套，原有 7 套），对方是这些队伍时它选首发就崩在 `get_moveset`：`python ai/arena.py --a BetaPlayer --b RandomPlayer --game-seed 20261201 --teams 1,393 --games 1 --workers 1` 报 `KeyError: 'froslass'`，`--teams 393,392` 报 `KeyError: 'azelf'`。也就是说随机抽预置队伍时，beta 一方现在大多数对局一开始就崩。2026-12-04 再核（PR #58，按 Beta 出招时自己的查法 `get_moveset`，每套各打一局）：是 355 套——能 Mega 进化的物种它查的是 Mega 形态那一条，统计里有，所以 OU 少 7 套、Ubers 少 1 套；另有一套（49 号，百变怪）它崩在 `Nature['Hardy']`（上表第五行）。合计 356 套它选不出首发，其余 144 套（OU 143、Ubers 1）过得去第一问。
- 建议：选替补时对方已经倒下，就不做对位计算；`hp_perc` 不要四舍五入成 0；找不到候选时不要交回占位值；`get_moveset` 查不到时退回通用配招，`ai/smart_ai/knowledge.py` 里有现成的。另一个选择是不再维护它，从 `AI_LEVEL` 的选项里拿掉。
- 验证：复现用 `python ai/arena.py --a AlphaPlayer --b BetaPlayer --game-seed <种子> --teams <队伍> --workers 1`。1200 局由仓库外的脚本逐局调用 `play_one`，按报错位置分类，队伍和种子用固定随机数 20261129 和 7 抽。第一、四行在出错的那次调用上看过对方的 `alive` 和 `hp_perc`；第二行看过它抽签时的候选和权重；第三、五行用 `get_moveset` 把预置队伍的 59 种逐个查了一遍。

### 116. 旧 AI 给招式评分时不看命中率：三成命中的招和必中的招一个价

- 症状：`AlphaPlayer`、`BetaPlayer` 给一招打分只看伤害，不乘命中率。把 Thunderbolt 的 `accuracy` 改成 30，评分一个数都不变。
- 位置：`lib/tool.py`、`lib/tool2.py` 的 `calc_dmg`：答案是 `queries.damage` 的 `fixed`，或者 `before * stab * type_buff * other`，没有命中这一项；策略（`find_best_action`、`find_best_switch`）里也没有读 `accuracy`。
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
- 位置：`engine/queries.py` 的 `fixed_damage`（`'ohko' in move` 时答 `target.HP`，这是引擎的规则，没有错）；`lib/tool.py`、`lib/tool2.py` 的 `calc_dmg` 直接取 `queries.damage` 的 `fixed`。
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

### 122. 先读 AI 的第二眼给换不了的一方可换人：被磁力抓着的宝可梦照样换下去

- 症状：`GeniusPlayer` 的第二眼给每一方列下一回合的几个动作，其中有"换上后备里最合适的一只"，只要这一方还有后备。它不看在场的那一只此刻能不能换。真实座位交不出这个动作；模拟对局不经 `Battle` 的校验，流程照单全收，于是在这一眼里被磁力抓着的一方换走了。
- 位置：`ai/genius_ai/brain.py` 的 `_leaf_actions`，`if sum(pl.alive) > 1:` 那一段只看后备里有没有人。换不了的原因在 `engine/legality.py` 的 `switch_limit`（对方的 Magnet Pull、Arena Trap，被困住，锁在连续招式里，要硬直一回合）。第一眼有一处相近的：`SmartAI._foe_switch_candidates` 只看 `partiallytrapped` 和 `cantescape` 两个易变状态，不看别的。
- 影响：只影响估值，带 Magnet Pull 的（Magnezone 对钢系）和带 Arena Trap 的队伍里会见：先读 AI 把被困住的一方换人的可能算高了。2026-12-04 数过（PR #63 的探针，十局、种子 2026）：第二眼交进流程的动作里 1,418 次是 `Battle.step` 的校验会拒绝的换人（原因都是 Magnet Pull；528 次是 AI 自己这一方，890 次是对方），第一眼的 169,108 次里没有。
- 连带：第 68 条（估值里道具被吃掉）也是模拟里的估值和真实座位做得不一样的地方。模拟工厂那一批让假设只来自观察和合法动作时一并处理。
- 建议：叶子动作和第一眼的换人候选都问 `legal()`，换不了就不列。会改变决策，要声明、要重录基线。
- 验证：PR #63 的证据目录里有探针脚本和它的输出（`sim_probe.py`，`refused` 一栏）；在仓库里复现，让 GeniusPlayer 对带 Magnezone 的队伍打一局、打开 `ai.debug`，第二眼的叶子动作（`leaves`）里被磁力抓着的一方的 `theirs` 或 `mine` 里有 `'switch'`。
- 级别：P3。
- 来源：PR #63（阶段 3，策略 AI 的模拟改在引擎的流程上）量代价时看到，原有行为，没有修。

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
- 位置：`main/client.py` 的 `on_connected`（`protocol.login`，经 `net/protocol.py` 写成帧）；`main/server.py` 的 `Server._login`。
- 影响：只在联机模式。同一个局域网里，或者端口开到公网时，路上的都读得到口令。
- 建议：上 TLS（或者只在可信的网络里开），另议。
- 验证：读代码。
- 进展（2026-12-10，重构阶段 4g，PR #89）：这一条原来有三样。打印没有了：客户端和服务器都不再打印带口令的帧（`tests/test_server.py`、`tests/test_server_session.py`、`tests/test_ui_lobby.py` 里有用例）。对局线程没有异常兜底那两样在 4c、4d、4e（PR #80、#82、#83）里没有了，线程版的对局已经删除。明文传输这一样留着。

### 75. 新建一局会消耗全局随机数

- 症状：`Game()` 的构造函数里就会创建 AI 玩家（`build_ai()`）。`AI_LEVEL` 是 `genius` 时，抽性格、给 Smart AI 播种子用的都是全局的 `random`。于是"之前建过几个 Game 对象"会改变之后对局里的随机序列，固定种子的测试和基准只有建局的次数也一样时才能复现。
- 位置：`main/game.py` 的 `genius_style` 和 `Game.__init__`；`ai/smart_ai/brain.py` 的 `SmartAI.__init__`，`random.randrange(1 << 30)`。
- 影响：多进程的联赛和基准，每个进程建的局数不同。`AI_LEVEL='smart'` 按代码看也一样。
- 验证：`random.seed(100)` 之后只调用一次 `SyncGame([RandomPlayer(), RandomPlayer()])`（内部建一个 `Game`），前后的 `random.getstate()` 不相同。

### 77. `ai/SMART_AI.md` 把已经撤销的第 12 条当成引擎偏差的例子

- 症状：`ai/SMART_AI.md` 第 3 节说"引擎有几处和游戏里不一样的行为（比如对方换人的那一回合守住必失败，见 PENDING_ISSUES.md 第 10–13 条）"。第 12 条复核的结论相反：这个行为符合规则，守住的使用者是本回合最后一个行动的就失败。引擎没有错，Smart AI 的建模是对的。
- 位置：[`ai/SMART_AI.md`](ai/SMART_AI.md)"怎么给局面定价，怎么惩罚空转"一节的最后一段。
- 影响：只影响文档，读的人会以为引擎在这里有偏差。
- 建议：把例子换成仍然成立的第 10、11、13 条之一，或者去掉"比如"那半句。`ARCHITECTURE_PROPOSAL.md` 第 7 节"AI 要跟着规则校准"那一条转述了这两个例子，改的时候一并看。`ai/README.md` 第 3 节提到这个行为时没有说它是偏差，不用改。
- 验证：读这三份文档。

### 78. `plans/PROJECT_ANALYSIS.md` 是按旧版代码写的

- 症状：文档开头说"基于仓库当前代码整理"，但内容至少四处和现状对不上：
  - 预置队伍写成"`read_team(tid=0)` 时随机 `1–27` 号预设队"，现在是全部预置队伍里按编号随机抽（`team/NNN_说明.txt`，`lib/read_team.py` 的 `list_preset_team_ids`）。
  - "缺少自动化测试"，现在 `tests/` 下有 214 个。
  - `run.py` 写成三种模式、"分支里 `if game_mode == '2p'` 永远不会成立"，现在是四种模式（0 AI 对 AI、1 人机、2 联机、3 回放），没有 `2p` 分支。
  - 玩家一览只有 `AlphaPlayer` / `BetaPlayer` / `RandomPlayer`，没有后来的 `SmartPlayer` / `GeniusPlayer` / `NetPlayer`。
  写作时的代码里也没有 2026-04 的界面重做和回放模式（`run.py` 那条对照的是 `54b0099` 之前的版本）。
- 位置：`plans/PROJECT_ANALYSIS.md`，第 2 节的表、第 7.2.4 和 7.3.5 条。
- 影响：只影响文档。把它当现状读会得出错误结论（比如"没有测试"）。[`plans/ARCHITECTURE_PROPOSAL.md`](plans/ARCHITECTURE_PROPOSAL.md) 把它当作现状的逐项分析来引用。
- 建议：按现状修订，或者在开头声明按哪个版本写成、哪些已过时（`ARCHITECTURE_PROPOSAL.md` 开头就声明了基线提交）。
- 验证：读文档对照 `lib/read_team.py` 的 `read_team`、`tests/` 目录、`run.py`、`main/player.py`。

### 79. `ai/arena.py` 带 `--game-seed` 时汇总行不对

- 症状：`--game-seed 12345 --teams 3,17` 复现单局，汇总第一行是 `AlphaPlayer vs RandomPlayer: 1 games (100 team pairs, both sides) in 0s, 1 workers`。局数 1 是对的，"100 team pairs"却是 `--games` 的默认值；而且带 `--game-seed` 时只打一个场地、不打镜像，"both sides"也不成立。
- 位置：`ai/arena.py` 的 `main`，末尾的汇总 `print` 直接用 `args.games`，没有考虑 `--game-seed` 的分支（那一支打出第一局就 `break`，并跳过镜像）。
- 影响：只影响输出，局数和场地数是给人看的汇总，不影响对局。
- 建议：带 `--game-seed` 时按实际打印（1 局、单边），或者由 `jobs` 的实际长度算队伍对数。
- 验证：`python ai/arena.py --a AlphaPlayer --b RandomPlayer --game-seed 12345 --teams 3,17 --workers 1`。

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

- 症状：队伍文本里写 `Florges-White`、`Vivillon-Meadow`、`Deerling-Summer` 这种只差外观的形态时，整支队伍读不进来：`TeamParseError: 构建宝可梦失败: 'florgeswhite'`。凡是经 `lib/read_team.py` 的 `parse_team_sheet` 读的队伍都会遇到（预置队伍，以及训练环境里直接给的队伍文本）；Showdown 的导出里，这些形态的名字是带后缀的。
- 位置：`main/pokemon.py` 的 `Pokemon.__init__` 用名字（去掉空格和连字符、转小写）查 `data/pokedex.py`；图鉴把这些名字列在本体条目的 `cosmeticFormes` 字段里，没有自己的条目。27 个物种共列了 105 个这样的名字（Unown 的 27 种写法、Vivillon 的 17 种花纹、Furfrou、Alcremie、Minior、Flabébé 一家、四季的 Deerling 和 Sawsbuck 等）；Gastrodon-East 是补过条目的例外。
- 规则：外观形态和本体的能力、特性、属性完全相同，只是样子不同。
- 影响：预置队伍里没有。UU 的 430 号在源数据里写的是 `Florges-White`，导入时按本体写成了 `Florges`（`tests/test_read_team.py` 有一条测试守着）。
- 建议：读队伍时把 `cosmeticFormes` 里的名字换成本体，像剥昵称那样放在 `normalize_team_text` 里；或者给每个外观形态补一条和本体相同的条目。
- 验证：2026-12-01，`master` `fc6f35b` 的引擎加上这批预置队伍。`parse_team_sheet` 读一只 `Florges-White @ Leftovers`（Flower Veil，4 个招式，其余用 Magikarp 补满），抛上面的错；改成 `Florges` 就能读。

### 89. 联机时服务器不按分级配对，先到先配

- 症状：联机（`run.py` 的 2）时，服务器把最先连上并通过验证的两个客户端配成一局，不看各自的分级：选了 OU 预置队伍的玩家可以遇到选了 UU 预置队伍的玩家。两个都选"随机队伍"但分级不同的玩家配上之后，后入座的一方拿到的不是自己选的分级，而是对局的分级：先入座一方选的，或者对方按编号指定的预置队伍的分级。
- 位置：`main/server.py` 的 `verify_client` 和 `handle_rematch`（只有一个 `game_waiting`，先到先配）。
- 已经做到的：队伍串带着分级（`RANDOM|分级`、`TEXT|分级|base64`；`PRESET|编号` 的分级按编号算），服务器把分级装到座位上，对局照 `Game.give_tier` 定分级。所以联机的随机队伍总是跟着对局的分级，双方同分级，除非两边各按编号指定了不同分级的预置队伍（按编号指定的队伍不会改）。
- 影响：只在联机模式。对电脑和同机双人不受影响。
- 建议：服务器每个分级各留一个等待中的对局，同分级才配对（自定义队伍按队伍串里的分级算）；等不到同分级的人时提示玩家。旧客户端的串不带分级，只能和同样不带分级的配。这台机器上没有 Redis，`main/server.py` 导入不了：改之前先找一个能跑服务器的环境，或者把配对拆成一个不依赖 Qt 和 Redis 的函数来测。
- 验证：读代码（2026-12-01），没有实际联机跑过。服务器给对局装队伍的那一步可以单独跑，从仓库根目录：

  ```python
  import main.game as g
  from main.team_selection import apply_team_wire_to_my_player
  game = g.Game(1, 'online')
  for wire in ('PRESET|3', 'PRESET|392'):                   # 3 号是 OU，392 号是 UU
      apply_team_wire_to_my_player(game.get_player(game.add_player()), wire)
  game.give_tier()
  print(game.match_tier, [player._team_preset_id for player in game.players])    # ou [3, 392]
  ```

### 90. 预置队伍的分级跟着队伍集走，不是按禁用表：71 套带着所在分级禁用的宝可梦

- 症状：预置队伍的分级是按编号段划的（`lib/read_team.py` 的 `PRESET_TIERS`：001–152 是 OU，153–391 是 Ubers，392–501 是 UU），跟的是队伍来自哪个队伍集，没有对照禁用表。拿 Pokémon Showdown 的最终第七世代分级逐套核对 500 套预置：OU 的 152 套里有 42 套带着 UUBL 或 Uber 的宝可梦，UU 的 110 套里有 29 套带着 OU 或 UUBL 的宝可梦。Ubers 不禁宝可梦，都对得上。
  - OU：Weavile（UUBL）15 套，Latios-Mega（UUBL）9 套，Gyarados、Alakazam、Heracross-Mega 各 3–4 套，Thundurus-Therian、Hoopa-Unbound、Pinsir-Mega、Dragonite 各 2 套，Latios、Quagsire、Gallade-Mega 各 1 套；原有的 051 带 Aegislash（Uber），152 带 Blaziken（Uber）。42 套里 14 套是项目原有的队伍（001、002、004、006、012、016、026、036、040、048、049、050、051、152），28 套来自 gen7ou 队伍集。多半是队伍集收集时这些宝可梦还在 OU，后来才降下去的，这一点没有逐个核对各时期的禁用表。
  - UU：Quagsire（UUBL）17 套，Kommo-o（OU）5 套，Gliscor（OU）3 套，Breloom（UUBL）2 套，Serperior（OU）、Rotom-Wash（OU）、Buzzwole（UUBL）各 1 套。
- 位置：`team/` 下的预置队伍；`lib/read_team.py` 的 `PRESET_TIERS`。
- 规则：Showdown 的分级各有一张禁用表，队伍里只能有该分级允许的宝可梦：OU 不能用 Uber 和 UUBL，UU 不能用 Uber、OU 和 UUBL。
- 影响：同分级对局里会遇上越级的宝可梦。OU 的 152 套里有 42 套按最终分级打不了 OU；UU 的 29 套里，19 套只带 UUBL 的宝可梦，在 OU 合法，另 10 套带着 OU 的宝可梦，按最终分级只能进 Ubers。
- 连带：引擎本身没有禁用表，`legality_errors` 也不查分级（`lib/read_team.py` 里的说明写了不在它的范围内）。Ubers 的 179 号带 Giratina-Origin 和 Arceus-Ground，这两个名字在 Showdown 的分级数据里没有单独的条目，没有核对；216 号一只 Uber 也没有，但 Ubers 不禁宝可梦，是合法的。
- 建议：先定按哪张禁用表来分，第七世代最终的，还是队伍集收集当时的。定了之后两条路：改队伍，把越级的宝可梦换成源队伍里的替补；或者把整套队伍挪到它合法的分级（UU 的 19 套可以归 OU，其余 10 套和 OU 的 42 套只能进 Ubers，或者改）。`PRESET_TIERS` 是按编号段划的，挪队伍就得把它改成逐个编号的表。
- 验证：2026-12-01，用 Pokémon Showdown 的分级数据（`@pkmn/dex` 的 `formats-data`，第七世代）逐套核对 500 套预置。在仓库根目录用 grep 能数出同样的套数（宝可梦的分级以 Showdown 当时的数据为准，名单变了数字也会变）：

  ```bash
  # UU 的 29 套
  grep -l -E '^(Quagsire|Kommo-o|Gliscor|Breloom|Serperior|Rotom-Wash|Buzzwole)( \([MF]\))? ?@' team/39[2-9]_*.txt team/4??_*.txt team/50[01]_*.txt | wc -l
  # OU 的 42 套
  grep -l -E '^(Weavile|Latios-Mega|Gyarados|Alakazam|Heracross-Mega|Thundurus-Therian|Hoopa-Unbound|Pinsir-Mega|Dragonite|Latios|Quagsire|Gallade-Mega|Aegislash|Blaziken)( \([MF]\))? ?@' team/0[0-9][0-9]_*.txt team/1[0-4][0-9]_*.txt team/15[0-2]_*.txt | wc -l
  ```


### 93. 网页客户端是明文的 HTTP，服务器不检查 Host

- 症状：网页客户端（`python main/web_server.py`，或者跟着服务器窗口起来的那一个）提供的是明文 HTTP，登录的口令和对局的内容都不加密。服务器不看请求的 `Host`：被别的域名指过来（DNS rebinding）的时候，页面和接口照样答。WebSocket 只接受 `Origin` 和请求自己的 `Host` 相同的连接，而 `Host` 本身没有限制，拦不住这种请求。
- 位置：`main/web_server.py` 的 `_RequestHandler._route`、`_RequestHandler._websocket`。
- 规则：给局域网或者可信的网络用。放到不可信的网络上之前，前面要有一层 TLS，服务器只认自己的地址。
- 影响：把网页的端口开到不可信的网络上的时候。局域网里用不受影响。
- 连带：第 73 条（口令明文）照旧；原第 72 条（动作靠 `eval`）2026-12-10 起没有了（重构阶段 4g，线上是 JSON）。网页这一侧的网关只放行校验过的东西（动作是两个整数，队伍是线上形式），从浏览器过去的不会被当成别的。
- 建议：部署上用 nginx、caddy 之类做 TLS 反向代理（页面按自己是 `http://` 还是 `https://` 选 `ws://` 或者 `wss://`）；代码里加一张允许的 `Host` 名单（启动时给的主机名，加 `localhost`），不在名单里的请求回 403。
- 验证：2026-12-01 实测，对着起好的网页服务器：`curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: example.com' http://127.0.0.1:8080/api/config` 打印 200。

### 94. 网页上没有观战，也没有棋谱列表

- 症状：回放只能从自己的机器上传一个回放文件（`.pbr`、`.pbr.gz`；2026-12-11 以前是 `.pkl`）。对局结束自动存的回放在服务器的 `replays/` 下，页面上列不出来，也取不回来。不能看别人正在打的对局。
- 位置：`main/web_server.py`（回放只有 `/api/replay/save` 和 `/api/replay/open`）；`web/app.js`（`start('3', file)`，回放的窗口）、`web/lobby.js` 的 `open_replay` 和 `web/dialogs.js` 的 `open_file`（回放的选文件框；#72 以前是窗口菜单里的 Load）。
- 规则：桌面客户端也没有这两样（回放窗口是选文件）。网页上天然能做：服务器上的文件列出来，点开就能看。
- 影响：网页客户端的功能范围。
- 连带：原第 74 条（回放是不带版本号的 pickle）2026-12-11 起没有了（重构阶段 4i：回放是带版本号的 JSON 行，程序不读 pickle）。以后列出来的文件照样要经 `session/replay.py` 读一遍，读不了的（旧格式、坏的、截断的）不进列表。
- 建议：加一个列出 `replays/` 的接口（按时间倒序、分页）和页面上的一个列表对话框，选中的走现成的 `/api/replay/open`。观战要服务器把对局的状态另外转发一份给旁观的连接，是另一件事。
- 验证：读代码。页面的菜单只有 1、2、3 三项能点。

### 96. 联机服务器有过一次两分钟不接受连接（只见到一次，没有复现）

- 症状：验收网页客户端的时候（2026-12-01 16:37 那一轮端到端），起来不到一分钟的联机服务器（`python main/web_server.py`，对战服务器和网页在同一个进程里）在两个网页登录之后的两分钟里没有处理连接：两个页面都显示 "Connected to server!"，却一直等不到选首发；服务器的输出停在启动的三行，一条 `connect` 也没有。
- 位置：没有定位到。`connect` 是 `main/server.py` 的 `Server.incomingConnection` 打的，`QTcpServer` 一有连接就在窗口线程里调它，那一次它没有被调到。是窗口线程的事件循环没有转，还是连接没有排到监听的 socket 上，事后分不清：那一轮的服务器没有开线程栈的转储。这条清单里的别的条目都是能复现的，这一条不是，记在这里是因为原因没有查明。
- 规则：服务器对每一条连接都要接受并处理。
- 影响：联机模式，桌面客户端和网页走的是同一个对战服务器。只见到这一次。
- 连带：原第 91 条（同在入座这一步；2026-12-10 起登录帧在读到它的那一步就入座，重构阶段 4g）。
- 建议：再遇到时先看窗口线程停在哪里：起服务器时开 `faulthandler.dump_traceback_later`（每隔几秒把所有线程的栈写进一个文件），对照出事那一刻的栈。
- 验证：之后在同一份代码上想把它再引出来，都没有出现。端到端的联机部分单跑 1 遍、三部分连跑 4 遍（每遍新起服务器，都是最后一次改代码之后跑的）；一个空闲了 22 分钟的服务器再给它一对登录；另起 40 个新服务器，各在起来之后 0 到 25 秒给一对登录。每一条连接都是马上接上的，成对的登录在 0.3 秒内拿到状态。这些脚本不在仓库里。

### 97. 高不过 560 的窗口里，网页对战设置悬停出来的配置浮层盖住旁边的卡片

- 症状：窗口高不过 560 像素、用鼠标的时候（比如桌面浏览器开成 1024×540），在一张卡片上停出它的配置：旁边放不下，浮层就盖在卡片上，右边的几张都被盖住。指针从这张卡片往被盖的卡片移，先落进浮层，浮层不收起，被盖住的卡片点不到；要先把指针移出浮层，等它收起。桌面尺寸（1280×800、900×660）和手机（844×390、667×375、915×412，触屏，浮层是贴着底边的一张卡片）上点得到。
- 位置：`web/setup.js` 的 `present_detail`。桌面端对应的是 `main/team_preview.py` 的 `PokemonDetail.present`；桌面对话框最矮是 640，没有对照过更矮的情形。
- 规则：看一只的配置不该挡住点另一只。
- 影响：网页的对战设置，高不过 560 的窗口用鼠标的时候。
- 建议：不是钉住的浮层（悬停出来的那一个）在窗口矮的时候不盖卡片：放到卡片下面、限高让它自己滚；或者指针从卡片直接移进浮层时不让浮层接住指针。
- 验证：2026-12-02 实测，无头 Chromium，1024×540，鼠标。对话框打开时指针恰好停在第四张卡片（Alakazam）上，它的浮层盖住了第五、第六张，在第五张卡片的中心 `document.elementFromPoint` 取到的是浮层；同一段操作在 900×660 下取到的是第五张卡片自己。

### 98. `icon.zip` 里 47 个条目不是图片：这些宝可梦在对战窗口的换人位上没有小头像

- 症状：`resource/assets/icon.zip` 的 1239 个条目里有 47 个不是 PNG，是 162 字节的 "404 Not Found" 网页。带这些名字的宝可梦没有小头像：Farfetch'd（两个形态）、Sirfetch'd、Mr. Mime（两个形态）、Mr. Rime、Mime Jr.、Flabébé、Genesect-Chill、Xerneas-Neutral、Type: Null、Zygarde-10%、Oricorio-Pa'u、Pichu-Spiky-eared、Togedemaru-Totem、Toxtricity-Low-Key-Gmax、Sinistea-Antique、Polteageist-Antique、Eternatus-Eternamax、Pikachu 的七个形态、Pokéstar 的十七个，以及 MissingNo.、Miasmite、Chromera、Dorsoil。
- 位置：`resource/assets/icon.zip`（素材）。对战窗口的换人位按 `pkm_to_key` 取 `icon/<键>.png`，不做检查：`main/client_ui.py`、`web/battle.js`（`assets/icon/…`）。对战设置走 `team_art.mini_icon` 和 `WebServer.icon_url`，加载不出来就当没有，那里本来就是空着的。
- 规则：素材要全。
- 影响：用到这些宝可梦的对局。现在的 500 套预置队伍里一只也没有。
- 连带：第 99 条（其中九个名字另有键不对的问题）、第 100 条。第 18 条是精灵图那一半。
- 建议：补上真的图片。
- 验证：2026-12-02 读 `icon.zip`，逐个条目看文件头和大小。对战窗口里换人位的样子没有逐个看过，这一句是读代码。

### 99. 九个名字的点、撇号、冒号和 é 留在键里，取不到自己的小头像

- 症状：`lib/functions.py` 的 `pkm_to_key` 只去掉空格、连字符和弯引号（’）再转小写。小头像的文件名还去掉了 `.`、`'`、`:`、`%`，é 也写成了 e（`mrmime.png`、`mimejr.png`、`typenull.png`、`flabebe.png`、`zygarde10.png`、`oricoriopau.png`）。所以 Mr. Mime、Mr. Mime-Galar、Mr. Rime、Mime Jr.、MissingNo.、Type: Null、Zygarde-10%、Oricorio-Pa'u、Flabébé 这九个名字用这个键永远取不到自己的文件。图鉴 1240 个名字里 48 个没有自己的图片：这九个是键不对，38 个是第 98 条的占位文件，还有一个（Pokestar UFO-ex）素材包里没有这个条目。
- 位置：`lib/functions.py` 的 `pkm_to_key`。拿它取小头像的是 `main/client_ui.py`（换人位）、`main/team_art.py` 的 `mini_icon`、`main/web_server.py` 的 `icon_url`。它也是 `lib/tool.py`、`lib/tool2.py` 查图鉴用的键，不能随手改。
- 规则：—（素材的命名）。
- 影响：现在和第 98 条分不开：这九个的文件本身也是占位的，改对了键也还没有图片。其中 Oricorio-Pa'u、Zygarde-10% 带连字符，对战设置里退回了物种的小头像；其余七个是空的。补图片之前要先定下键怎么写。
- 建议：小头像单独用一个键（去掉标点，重音字母还原成 ASCII），三处取小头像的都用它；或者把文件名改成和 `pkm_to_key` 一致。
- 验证：2026-12-02 拿 `icon.zip` 的文件名对照 `pkm_to_key` 对图鉴全部名字算出来的键。

### 100. Gastrodon-East 在对战窗口的换人位上不退回 Gastrodon 的小头像

- 症状：形态没有自己的小头像时，对战设置里退回物种的那一张（`team_art.mini_icon`、`WebServer.icon_url`）；对战窗口的换人位不退：`icon/gastrodoneast.png` 不在 `icon.zip` 里，换人位就是空的。桌面和网页一样。
- 位置：`main/client_ui.py`（换人位，`pkm_to_key(pkm['name']) + '.png'`）；`web/battle.js`（`assets/icon/` 加 `F.pkmKey(pkm.name)`）。
- 规则：同一个对战里，选队时看得到的小头像，换人位上也看得到。
- 影响：带这类形态的队伍。预置队伍里是 Gastrodon-East（2 套）。图鉴里没有自己的图片、靠退回才有的三个名字是 Gastrodon-East、Oricorio-Pa'u、Zygarde-10%。
- 连带：第 98、99 条。
- 建议：换人位也走 `mini_icon` 的规则。
- 验证：2026-12-02 读 `icon.zip`：`icon/gastrodon.png` 在，`icon/gastrodoneast.png` 不在；500 套预置队伍解析出来，没有自己图片的只有 Gastrodon-East。对战窗口里换人位的样子没有看过，这一句是读代码。

### 102. 引擎和旧 AI 的文件在 Python 3.8 以上编译时有警告

- 症状（以下逐项统计来自旧环境）：项目原按 3.7 写，2026-12-02 起兼容和验证目标统一为 3.12。在 3.11 上逐个文件编译：`main/utils.py`（14 处）、`main/pokemon.py`（4 处）、`lib/tool.py`、`lib/tool2.py`（各 3 处）、`lib/functions.py`（1 处）共 25 处 `SyntaxWarning: "is" with a literal`（拿 `is`、`is not` 去比一个字符串或数字，该用 `==`）；`lib/read_team.py` 有 10 处 `DeprecationWarning: invalid escape sequence`（正则里的 `\s`、`-` 写在普通字符串里）。
- 位置：上面六个文件（2026-12-03 架构重构阶段 2g、2h 之后，其中两处的位置变了：`main/pokemon.py` 的 4 处在 `engine/mon.py`，`main/utils.py` 的 14 处里 5 处在 `engine/queries.py`）。
- 规则：—（工程）。
- 影响：3.7 上只是默认不显示的警告，不影响运行。解释器升到 3.8 以后，导入时满屏警告；把输出接走的测试会被打扰。那 25 处里有没有哪一处现在就比较出错，没有逐条看。
- 建议：逐处换成 `==`、`!=`（先看清每一处比的是什么）；正则加上 `r` 前缀。
- 验证：2026-12-02 在 Python 3.11.0 上编译，按文件和警告文本计数。2026-12-04（PR #58）更新：`lib/tool.py`、`lib/tool2.py` 的各 3 处写在伤害公式里，随公式删掉了；`grep -n " is '\| is not '" engine/*.py main/*.py lib/*.py` 现在是 19 行（`engine/mon.py` 4、`engine/queries.py` 5、`main/utils.py` 9、`lib/functions.py` 1）。拿 `is` 比较现在成立是因为两边是同一个驻留的字面量：`python -c "print(''.join(['b', 'r', 'n']) is 'brn')"` 打出 `False`（前面还有一行 `SyntaxWarning`）。

### 111. 座位的换人校验在两处和训练环境的掩码不一致

- 症状：一方只剩最后一只、它就在场上时，座位的换人校验（`Player.check_valid_switch`）收下换回它自己的动作；训练环境的掩码（`BattleEnv.action_mask`、`switch_mask`、`in_turn_mask`）不给在场的那只，这时一个位置都不给。一方一只都不剩时，校验收任何位置，掩码一个都不给。`legal()`（`engine/legality.py`）按校验那样回答。
- 位置：`engine/legality.py` 的 `may_send_in`——阶段 3c 起座位的校验（`engine/actions.py` 的 `take_switch`）和 `legal()` 都问它，原来写在 `main/player.py` 的 `Player.check_valid_switch` 里：在场的那只只在还活着两只以上时才拒（`place == player.pivot and living > 1`），倒下的位置只在还有活着的时才拒（`not player.alive[place] and living > 0`）；`ai/neural/env.py` 的三个掩码：只给活着的、不在场上的位置；`engine/legality.py` 的 `legal()` 的 `bench`。
- 规则：换人只能换上在场下的宝可梦；最后一只在场时没有可换的。一只都不剩时对局已经结束，不会再问换人。
- 影响：人打的座位（窗口、网页、联机）交来换回它自己的动作时校验放行，引擎照一次换人结算（撤回和换上的是同一只；这一步清掉什么没有核对），界面自己挡不挡也没有核对。走掩码的座位（训练环境）踩不到；对局的结果不变，基线和记录不受影响。
- 连带：窗口的玩家 `UI_Player.check_valid_switch`（`main/ui_player.py`）是同一个判定的另一种写法。
- 建议：校验改成和掩码一致：在场的位置一律拒，没有活着的就拒。这是一处声明的行为差异，带回归用例；`legal()` 和 `engine/actions.py` 的 `take_switch` 都问 `may_send_in`，改那一处，座位的校验跟着变。
- 验证：读代码；下面几行在仓库根目录、Python 3.12 下贴进解释器就能复现（第一、三个答复是 `True`，掩码全是 `False`）：

  ```python
  from types import SimpleNamespace as NS
  from lib.const import ActionType
  from main.player import Player
  from ai.neural.env import BattleEnv

  seat = NS(alive=[1, 0, 0, 0, 0, 0], pivot=0, outlet=print, pkms=[NS(name='Mamoswine')] * 6,
            get_pivot=lambda: NS(name='Mamoswine', can_switch=True))
  Player.check_valid_switch(seat, {'type': ActionType.Switch, 'item': 0}, common_action=True)
  list(BattleEnv.switch_mask(NS(players=[seat], kind='turn'), 0))
  seat.alive[:] = [0] * 6
  Player.check_valid_switch(seat, {'type': ActionType.Switch, 'item': 3})
  ```

- 级别：P3（接口不一致，只在两个边界上；走掩码的座位踩不到，对局的结果不变；不影响架构重构各阶段的验收，重构不改它）。
- 来源：历史遗留。2026-12-03 写架构重构阶段 3a（`engine/legality.py`）时读代码发现。

### 113. 对局卡住时训练环境自己一直转：`BattleEnv._go_on` 没有上限

- 症状：`BattleEnv._go_on` 是一个 `while True`：对局在等回合内的换人，就把换人交上去（`Battle.served`）；什么都不等，就开下一回合（`Battle.next_round`）；等到要谁答复、或者对局结束了才返回。流程有了缺陷、这两步都不让对局往前走的时候（交上去的换人没被算作已交，下一回合开不出来），环境就在这个循环里一直转：`step` 不再返回，采集和训练的工作进程卡到有人来结束它为止。现在的引擎里没有见到，是在变异检查里跑出来的。
- 位置：`ai/neural/env.py` 的 `BattleEnv._go_on`。
- 规则：—（工程）。
- 影响：只在引擎的流程坏了的时候。阶段 3c（PR #48）的变异检查 60 项里有 4 项（`Battle.served` 不让引擎往下走、`Battle.next_round` 什么也不开、环境做的换人不交上去、环境不开下一回合）：每一项之下 `tests/test_rl_env.py` 转到时限，同一次运行里排在后面的用例没有跑。正常的对局不受影响。
- 连带：测试里打到一局结束为止的循环原来也没有上限。对局每一步都返回、同一个请求一直等着的时候，转的是测试自己（2026-12-04 给了上限，见更新日志那一天的条目）；卡在环境自己的循环里的时候，测试的上限够不着，这一条说的是后者。
- 建议：`_go_on` 每转一圈查一次对局有没有往前走（等着的请求换了，或者回合数变了），没有就抛异常，`step` 照"引擎出错"处理，报 `CRASH` 并带上停在哪里。改的是产品代码，行为只在引擎坏了的时候不同（从一直转变成报错），带用例、单独一个 PR。
- 验证：2026-12-04 在 `master` 的 `8952ca7` 上，仓库根目录、Python 3.12 下贴进解释器（第一处是模拟缺陷的，去掉那一行再跑一遍结果是 `True`）：

  ```python
  import random, threading
  from engine.battle import Battle
  from ai.neural import BattleEnv, EnvPlayer

  Battle.served = lambda self, request_id: self._since(self._told)   # 缺陷：换人交上去了，流程没往下走

  def play():
      env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((37, 50), 0)    # 两队都带 U-turn / Volt Switch
      rng = random.Random(0)
      while not env.done:
          env.step({pid: env.random_action(pid, rng) for pid in env.to_act}, in_turn=lambda e, pid: e.random_action(pid, rng))

  thread = threading.Thread(target=play, daemon=True)
  thread.start()
  thread.join(10)
  print('对局结束了:', not thread.is_alive())      # False：第 36 回合的回合内换人之后一直停在 step 里
  ```

- 级别：P2（工程：只在引擎的流程有缺陷时出现，一出现就是一个工作进程永远不结束；不影响架构重构各阶段的验收）。
- 来源：历史遗留。阶段 3c（PR #48）的变异检查里先见到"测试转到时限"，2026-12-04 给测试里的对局循环加上限、拿同样的缺陷新旧对照时，看清转的是环境自己的循环。
### 115. `tests/test_web_server.py` 跑完留下没关的文件和连接

- 症状：`python -m unittest tests.test_web_server` 的输出里有三条 `ResourceWarning`：一条是没关的文件 `web/battle.js`（`test_web_server.py` 里比对服务器发回来的脚本的那一行），两条是到回收时才关掉的 TCP 连接（连到测试自己起的网页服务器）。
- 位置：文件在 `PageTests` 里，`self.assertEqual(f.read(), open(os.path.join(ROOT, 'web', 'battle.js'), 'rb').read())` 这一行，`open(...).read()` 没有用 `with`。连接是 `http.client` 建的（开着 `-X tracemalloc` 看到的分配栈），`_http` 自己是用完就关的；是哪几个用例留下的没有逐个对上。
- 规则：—（测试的卫生）。
- 影响：测试的结果不受影响（59 个都过），输出里多三行警告。
- 连带：没有。
- 建议：那一行改成 `with open(...) as f`；连接那两条先用 `python -X tracemalloc=12 -W always::ResourceWarning -m unittest tests.test_web_server -v` 对出是哪个用例，再在那里关掉。
- 验证：`python -m unittest tests.test_web_server 2>&1 | grep ResourceWarning`：现在有 `unclosed file ... web/battle.js` 一条和 `unclosed <socket.socket ...>` 两条，修完不再有（2026-12-04，分支 `feat/battle-fx` 的工作树；那一行在 `master` 的 `5129be2` 上就有）。
- 级别：P3。
- 来源：历史遗留。2026-12-03 做对战动画阶段 A（分支 `feat/battle-fx`）跑这个模块时看到的。

### 118. 对战窗口在一方输了、对局还没发 End 的时候就放开 Replay 和 Rematch

编号跳过 116、117：做这一轮的时候 `master` 上另一个会话的 PR 用了这两号（旧 AI 的两条）。

- 症状：开着动画打到最后一击，倒下的动画和"X lost!"那几行还在放，Replay 和 Rematch 已经能点了。这时候点 Replay：对局还在等这一个节拍，要等满它的时长（加一秒）才发 End；End 到的时候回放已经在放，正放着的那一个节拍被掐掉，回放跳过一个快照接着放。Rematch 没有看出不对。关着动画碰不上：带 `loser` 的状态之后 0.2 秒就是 End。
- 位置：`web/battle.js` 的 `update`，`var game_over = state.loser !== null && state.loser !== undefined;` 一来就 `lock_ui_game_over()`；`main/client_ui.py` 的 `update` 同一句（`game_over = state.get('loser') is not None`）。开着动画时节拍带的状态是它结束时的，最后那个节拍第一次更新窗口时 `loser` 就在了。
- 规则：—（界面）。
- 影响：只在最后两三秒里点了 Replay 才看得见：回放里少一个节拍。`master` 上（阶段 A，对局只等名义时长）更糟：回放会停在那里不动，要按一下 Stop；对战动画阶段 B 让被掐掉的回放节拍接着放（分支 `feat/battle-fx-b`，`docs/plans/BATTLE_ANIMATION.md` 第 9.3 节），这一条说的"点得早了"本身还在。
- 连带：没有。
- 建议：两处任选。窗口等 `action_required` 是 End 再当对局结束（桌面和网页都要改，看一眼 `fx.arm()` 对 `_battle_over` 的用法）；或者对局在一方输了之后不再等节拍（`BattleLog.add` 里 `lose` 之后那一个节拍不等 `presented`）。
- 验证：读代码：`grep -n "var game_over = state.loser" web/battle.js`。复现（2026-12-04，分支 `feat/battle-fx-b` 的工作树，脚本在仓库外 `~/workspace/pbe_fx/evidence_b/scripts/replaydbg.py`）：开着动画打完一局，窗口一放开 Replay 就点：点在最后一个节拍开始后 1.1 秒，End 在那个节拍开始后 6.3 秒才到。
- 级别：P3。
- 来源：历史遗留（窗口一直按 `loser` 判结束）。2026-12-04 做对战动画阶段 B（分支 `feat/battle-fx-b`）时驱动浏览器一打完就点 Replay 查出来的。

### 119. 验收文档里冒烟 1b 的预期和基线自己的结果对不上：默认的 20 局里每一遍都有 1 局打到回合上限

- 症状：冒烟 1b（`python ai/arena.py --a AlphaPlayer --b RandomPlayer --games 10 --workers 4`）每一遍都是 `undecided: {'timeout': 1}`，列出来在 `929d6b7` 上是 `seed 906488442 teams [329, 209]: timeout`，在 `83c34e5` 上是 `seed 62364611 teams [209, 329]: timeout`（同一段代码下种子和队伍是定下来的，所以不会变；是哪一局随 AlphaPlayer 的决策变过一次，#58）。`ACCEPTANCE.md` 第 8 节"怎么看结果"写着 1b 应当 `undecided: none`。
- 位置：`docs/agent_docs/ACCEPTANCE.md` 第 8 节。那一局最后是 `Bronzong @ Leftovers` 对 `Magearna @ Leftovers`，双方都没有 PP 了，只能 Struggle：满血的宝可梦挨一下 Struggle（效果不好）掉的不到最大 HP 的十六分之一，回合末吃剩的东西一下补满（`engine/mon.py` 的 `end_turn` 里 `perc=1 / 16`），谁也打不死谁，打到 300 回合的上限（`BattleEnv(max_rounds=300)`）。
- 规则：—（不是引擎的错：游戏里这样的对局也可以无限打下去，线上平台靠条款避免）。
- 影响：冒烟 1b 照文档的判法永远不过；这条冒烟真正要看的是 `AI internal errors: 0` 和有没有崩。
- 连带：没有。
- 建议：`ACCEPTANCE.md` 里把 1b 的判法改成"`AI internal errors: 0`；到回合上限的局数和基线相同（2026-12-04 在 `929d6b7`、`83c34e5` 上都是 1 局）"，或者给这条冒烟换种子、换队伍范围，避开这一对。
- 验证：2026-12-04，干净的 `929d6b7` 导出和分支 `feat/battle-fx-b` 的工作树各跑一遍，两遍逐项相同（14 胜 5 负 1 局到上限，每局的各种平均数也一样）；分支 rebase 到 `83c34e5` 之后，干净的 `83c34e5` 导出和分支又各跑一遍，逐项相同（11 胜 8 负 1 局到上限）。单独重放那一局：`929d6b7` 上是 `--a AlphaPlayer --b RandomPlayer --game-seed 906488442 --teams 329,209 --workers 1`，`83c34e5` 上是镜像的那一局 `--a RandomPlayer --b AlphaPlayer --game-seed 62364611 --teams 209,329 --workers 1`，都是 `undecided: {'timeout': 1}`，最后几十个回合都是 Struggle 加吃剩的东西。
- 级别：P3（文档的判法和实际对不上）。
- 来源：历史遗留。2026-12-04 做对战动画阶段 B（分支 `feat/battle-fx-b`）跑冒烟时看到的。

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

### 131. 对战动画方案和文档索引里阶段 B、C 的状态还停在 #59 合并之前

- 症状：[`plans/BATTLE_ANIMATION.md`](plans/BATTLE_ANIMATION.md) 开头的状态行写着"阶段 B 和阶段 C 在 PR #59 里"；第 6 节的清单里 B 一行写着"做完了，和精灵 90% 一起在 draft PR #59 里……等阶段 C 进同一个 PR、用户验收"，复选框没有勾，C 一行只有目标，也没有勾；[`README.md`](README.md) 里这份方案的介绍写着"B 和 C 在 PR #59 里"。#59（阶段 B 和 C）2026-12-04 已经合并（`de7454d`）。
- 位置：`docs/plans/BATTLE_ANIMATION.md` 第 3 行和第 6 节；`docs/README.md` 里那一行。
- 规则：—（文档）。
- 影响：只误导读这份方案的人。第 9、10 节自己的叙述和更新日志里 #59 的条目说的状态是对的。
- 连带：没有。
- 建议：三处改成"已合并（PR #59，`de7454d`，2026-12-04）"，B、C 勾上，D 留着。只动文档，不跑测试。
- 验证：读文件。
- 级别：P3。
- 来源：历史遗留（#59 合并的时候没有回头改这几处状态）。2026-12-05 修 #67 的时候（#67 也改这份方案）在 Checkpoint 里问过用户要不要一并改，没有答复，按工作流程第 6 条记在这里，没有顺手改。

### 132. `main/server.py` 里一个没用到的 import（原两个）和一条拼错的状态行

- 症状：`main/server.py` 开头引入的 `ThreadPoolExecutor`（`from concurrent.futures import …`）和 `QAbstractSocket` 在文件里都没有用到（前者的用处只剩 `Server.__init__` 里注释掉的一行 `#  self.executor = ThreadPoolExecutor(max_workers=4)`）。ruff 报两条 F401。另外 `Server.client_disconnected` 发出的状态行写的是 `Client Disconnectd: …`（`Disconnected` 少一个 e）；这一行原先只在服务器窗口里显示，#68 起打在终端上。
- 位置：`main/server.py` 开头的 import；`client_disconnected` 里那一条 `status_updated.emit`。
- 规则：—（代码的卫生）。
- 影响：没有运行时的影响。
- 连带：仓库没有 lint 的配置，别的旧文件没有查过；#62 只清了大厅那几个文件里的九处。
- 建议：删掉这两个名字，把 `Disconnectd` 改成 `Disconnected`。只动 import 和一条字符串，跑 `tests.test_server`、`tests.test_web_server`。
- 验证：`ruff check --isolated --no-cache --select F,E9,E7 --target-version py312 main/server.py`（`master` 的 `17ccbd2` 上就是这两条 F401）；拼写的这一处：`grep -n Disconnectd main/server.py`。
- 级别：P3。
- 来源：历史遗留。2026-12-05 整治根 README 和入口脚本那一轮（服务器多出根目录的启动脚本）对改过的文件跑 ruff 时见到的；不属于那一轮的范围，在 Checkpoint 里问过用户要不要另行修，没有答复，按工作流程第 6 条记在这里。
- 进展（2026-12-10，重构阶段 4g，PR #89）：`ThreadPoolExecutor` 的 import 随登录帧改在事件循环的线程上处理而没有了（4g 之后服务器不为每条连接起线程）。`QAbstractSocket` 引入了没有用到（文件开头）和拼错的 `Disconnectd`（`client_disconnected` 里那一条状态行）都还在，没有修；ruff 在这一批的树上报一条 F401。

### 133. 两条用例每跑一遍都往仓库的 `replays/` 里写回放文件

- 症状：跑这两条用例，仓库的 `replays/` 下多出三个 `battle_<时间>.pkl`，一遍 0.9 到 1.5 MB：`tests/test_ui_lobby.py` 的 `OnTheServerTests.test_two_lobbies_meet_on_the_server_and_play_till_one_gives_up` 留下相隔十几毫秒的两个（各 230 到 260 KB），`tests/test_web_server.py` 的 `AnimationChannelTests.test_what_an_animated_page_keeps_is_a_replay` 留下一个（0.45 到 1.03 MB，看那局打了多久）。`.gitignore` 挡着 `replays/`，`git status` 看不到，文件每跑一遍多三个；在玩家自己的检出里和自己打的回放混在一起。
- 位置：两处。
  - 大厅那条：两边真的对战窗口（`main/client_ui.py` 的 `Client_UI`）在对局结束时各存一份回放，`_save_replay_autosave` 经 `_replays_dir()` 存进仓库的 `replays/`。只有 `tests/test_ui_fx.py` 把 `_replays_dir` 换成了临时目录。
  - 网页那条：往 `/api/replay/save` 存一份回放。这个类的 `WebServer` 沿用 `PveChannelTests` 的，没有给 `project_root`，`main/web_server.py` 的 `replay_save` 就存进 `_project_root()/replays`，也就是仓库。同文件里 `ReplayEndpointTests` 的两条是给了临时目录的。
- 规则：—（测试的卫生）。
- 影响：只占地方、弄脏检出；用例本身没有问题，回放存进仓库的 `replays/` 是两个客户端本来的行为。
- 连带：同一类的一处：全量跑完，工作树的根目录多一个 `log.txt`（456 字节）——`Client_UI.add_log`（`main/client_ui.py` 第 2284 行）把每一行战报追加写进当前目录的 `log.txt`，`.gitignore` 也挡着它；是哪条用例写下的没有逐条对上。第 115 条（`tests/test_web_server.py` 跑完留下没关的文件和连接）是另一个模块的同类问题。
- 建议：大厅的对局类用例把 `client_ui._replays_dir` 换成临时目录（照 `tests/test_ui_fx.py` 的做法）；`AnimationChannelTests` 那条给 `WebServer` 传一个临时目录的 `project_root`，或者存完删掉。
- 验证：`git status --short --ignored | grep replays` 先看有没有；跑 `python -m unittest tests.test_ui_lobby.OnTheServerTests.test_two_lobbies_meet_on_the_server_and_play_till_one_gives_up tests.test_web_server.AnimationChannelTests.test_what_an_animated_page_keeps_is_a_replay`（约 7 秒），再 `ls -la replays/`：多出三个文件，时间对得上刚跑的那一遍。
- 级别：P3。
- 来源：历史遗留。2026-12-05 整治根 README 和入口脚本那一轮跑测试时见到工作树里多出回放文件，按文件的时间对到这两条用例，又单独跑了一遍确认。不属于那一轮的范围，在 Checkpoint 里问过用户要不要另行修，没有答复，按工作流程第 6 条记在这里。
- 进展（2026-12-11，重构阶段 4i）：留下的文件改名了，是 `battle_<时间>.pbr.gz`（gzip 过的 JSON 行）。2026-12-11 跑完定向的 14 个测试模块（这两个模块都在内），`replays/` 下多了五个，732 到 33,258 字节（732、736、8,868、8,885、33,258）：比这一条记的三个文件（合计 0.9 到 1.5 MB）小得多，个数没有少，大厅那个模块留下的不止两个（哪几条用例各留下哪几个，没有逐条对上）。这一条没有修。
- 进展（2026-12-11，重构阶段 4j）：门禁的全套跑完，`replays/` 下多了五个 `.pbr.gz`（732、736、8,843、9,166、25,763 字节），根目录的 `log.txt` 34,246 字节、1,206 行；个数和 4i 那一次记的一样。这一条没有修。

### 135. 根 README 里对战窗口的截图还是 #7 时候的界面

- 症状：`docs/assets/images/gui_cur.jpg`（根 README "The battle window a battle is played in" 下面那一张）画的是单独的一扇对战窗口：左下角竖着一列 Forfeit、Rematch、Replay、Load 四个按钮，招式只占它们右边那一段宽度，招式下面只有 Mega 和 Z-Move 两个勾选框，HP 条和状态标签也是早先的样子。现在的窗口里这四个按钮在右边缘的抽屉里，招式铺满左下，招式下面一行是 Mega、Z-Move 和 Animation、Sound、Speed 三个图标按钮，对局开在大厅的"对战"页上。
- 位置：`README.md` 里引用它的那一行；图片本身。
- 规则：—（文档）。
- 影响：只误导读 README 的人。界面本身没有问题。
- 连带：没有。#68 删掉了另外三张早期界面的截图，这一张它当作"现在的界面"留下了。
- 建议：换一张现在的截图：Windows 上对局中截一张，或者离屏渲染一张（README 里大厅那两张就是离屏渲染的）。只动文档，不跑测试。
- 验证：读文件：把图片和 `main/client_ui.py` 的 `init_ui`、[`LOBBY.md`](LOBBY.md) 第 1 节对着看。
- 级别：P3。
- 来源：历史遗留（#7 换上的，大厅 #50 和对战动画 #59 之后都没有换过）。2026-12-05 改对战窗口布局那一轮（PR #69）让差别更大了；在 Checkpoint 里问过用户要不要换，没有答复，按工作流程第 6 条记在这里。

### 136. 座位自己一方的随机时长也给了它：我方的睡眠回合、混乱和缠住的计数、替身的血量、还没发生的畏缩

- 症状：`Game.get_state(pid)` 里我方的 `status_turn`（睡着还剩几回合，引擎入睡时随机定的 1 到 3）、`vstatus` 里 confusion 和 partiallytrapped 的计数（随机的）、substitute 的血量、flinch（招式命中时就写上，轮到它行动才公告）都是真值。对方的那几样按信息契约不给了，我方的照旧。
- 位置：`engine/project.py` 的 `project` 只改写对方和场地，我方原样（[`INFORMATION_CONTRACT.md`](INFORMATION_CONTRACT.md) 第 5 节末）。
- 影响：训练环境和所有 AI 都是按"我方整份给自己"写的：策略 AI 给自己造世界时知道自己还要睡几回合、这一回合会不会畏缩，归档的模型学过我方的这些特征。真实对局里自己也不知道这些。藏掉它们会改变所有 AI 的决策和编码器的输入，范围比收口那一批（只动对方）大出不少。
- 建议：另开一批：先定我方的规则（和对方的逐条对称，还是只藏随机定下的那几样），再录基线比决策、评估模型。
- 验证：读代码。`tests/test_information_boundary.py` 的十五项隐藏真值都写在对方和场地上；同一份对局里把 `my_team` 在场那一只的 `status_turn` 从 1 换成 3，这个座位的观察会跟着变。
- 级别：P3。
- 来源：信息契约的草案（2026-12-04，#57）第 9 节第 4 点建议这一版不动、记一条待修。收口那一批（阶段 3，2026-12-05）没有另外的指示，照建议取定，没有修。

### 137. 引擎把定长的易变状态留在倒下的宝可梦上，在那里不倒数

- 症状：一只宝可梦被 Taunt（Encore、Disable、Heal Block、Embargo 同理）之后倒下，状态留在它身上，计数不再减：三回合之后真值还是 3。换下场会清掉，所以在后排的身上看不到。
- 位置：`engine/mon.py` 的 `end_turn` 只给在场的宝可梦倒数（`lib.const.vstatus_turn` 名单）；倒下时不清易变状态。
- 影响：倒下的宝可梦不会再行动，对局的结果不受影响。观察里也看不到它：收口那一批起，定长的状态按公开历史告诉座位，公告满了就是 0；那一批之前观察里给的是这个数。
- 建议：倒下时清掉易变状态。改引擎要声明差异（观察不变）。
- 验证：`tests/test_engine_project.py` 的 `test_what_the_engine_keeps_after_the_announcement_is_over_is_not_told` 里的场面：Crobat 第一回合被 Taunt、第二回合倒下，再过一回合它的 `vstatus['taunt']` 还是 2，座位被告知的是 0。
- 级别：P3。
- 来源：历史遗留。收口那一批（阶段 3，2026-12-05）给公开历史的账本对钟时发现，没有修（引擎没有动）。

### 138. 九个变化招式没有任何效果：Laser Focus、Bide、Charge、Electrify、Helping Hand、Powder、Rage Powder、Snatch、Spotlight

- 症状：这些招式提示"使用了"，除此之外什么都不发生。招式数据给它们一个易变状态，变化招式的通用分支照写了上去（招式数据里的时长：Laser Focus 2 回合、Bide 3、Charge 2，其余 1），但引擎里没有任何一处读这些状态；回合末也不给它们倒数（不在 `lib.const.vstatus_turn` 的名单里），所以它们一直留到换下场。和第 43 条的 22 个是同一类，不在那 22 个里。
- 位置：`engine/mon.py` 的 `add_vstate`（按招式数据的 `volatileStatus` 写）、`end_turn`（只给名单里的状态倒数）。按招式名，`main/utils.py`、`engine/`、`lib/` 里没有一处提到这九个。
- 规则：各自的常规效果（Laser Focus：接下来的一回合自己的招式必定击中要害；Charge：下一回合电招的威力加倍、自己的特防 +1；……）。
- 影响：502 个预置队伍文件里没有一个带着九个之中的一个；随机队伍从使用率统计里抽招式，会见。观察里这些状态都是标志 1，AI 和界面看不出异常。
- 验证：读代码（2026-12-05）：逐个在 `main/utils.py`、`engine/`、`lib/` 里按名字搜，零处；`'laserfocus' in vstatus_turn` 是 False。没有在对局里逐个试过。
- 级别：P3（规则错误，预置队伍里见不到）。
- 来源：收口那一批（阶段 3，2026-12-05）数哪些易变状态的时长数得出来时发现，原有行为，没有修。

### 139. Frisk 看出了什么、Incinerate 烧掉了什么，战报和观察都不说；被 Magician、Pickpocket 拿走道具的一方在观察里仍是"未知"

- 症状：(1) 带 Frisk 的宝可梦上场，战报只有一行"[X's Frisk]"，看不出它看出了对方带着什么；(2) Incinerate 烧掉对方的树果或宝石，战报没有一行说烧掉了什么；(3) Magician、Pickpocket 把对方的道具拿走时，拿到的一方有 `obtain` 的公告，被拿的一方没有任何事件：观察里它的道具还是 `'unrevealed'`，其实是已经没有了。拍落（`knockoff` 带着被打的那一只）和 Trick（双方都有公告）没有这个问题。
- 位置：`main/utils.py`：Frisk 的 `identify`、Incinerate 的 `burn_item`、Magician 和 Pickpocket 那一段；`engine/mon.py` 的 `lose_item`（换到新道具时公告 `obtain`，只是失去时不公告）；`main/log.py` 的 `translate` 没有这两个事件的文本。
- 影响：信息契约按公告走，所以这三处的信息不进观察：策略 AI 和旧 AI 把被拿走道具的对方当作"未知"。神经网络的编码器在收口那一批之前自己读 `identify` 和 `burn_item`，那一批起不读了（声明过的差异）。(3) 和第 127 条（Pickpocket 写反了）是同一处代码。
- 建议：给 `identify`、`burn_item` 出字；失去道具时交一条事件（照拍落的 `knockoff`）。观察会跟着多知道两样，要声明。
- 验证：读代码（2026-12-05）；`grep -n "identify\|burn_item" main/log.py` 没有结果。
- 级别：P3。
- 来源：历史遗留。收口那一批（阶段 3，2026-12-05）把编码器的道具记录换成引擎的账本时发现，没有修。

### 140. 全套测试把 `tests/test_ui_setup.py` 的 `LocalBattleTests` 收集了两遍：`tests/test_ui_lobby.py` 按名字导入了这个用例类

- 症状：`python -m unittest discover -s tests -t .` 报的"Ran 1263 tests"里有 7 个用例各跑了两遍（`LocalBattleTests` 的 7 个，id 一模一样），不同的用例其实是 1,256 个。单独跑 `tests.test_ui_lobby` 是 51 个，其中 7 个是 `tests.test_ui_setup` 的。
- 位置：`tests/test_ui_lobby.py` 第 50 行 `from tests.test_ui_setup import BROKEN_TEXT, SAMPLE_TEXT, LocalBattleTests, first_preset_that_parses, quiet, shown_team`。unittest 的 `loadTestsFromModule` 把一个测试模块的命名空间里每一个 `TestCase` 子类都收进来，不管它定义在哪个模块。
- 规则：—（是测试的组织，不是对局的问题）。每个用例在全量里跑一遍，报出来的个数是实在的。
- 影响：多跑 7 个对局用例（几秒）；各处写下的"全套 N 个"都比实际多 7（#69 的门禁写的 1,263 也是）；`tests/test_ui_setup.py` 改了这几个用例，这一份重复的不会自己变。
- 连带：收口那一批新加的 `tests/test_smart_ai_told.py` 起初也这样导入了 `tests/test_smart_ai.py` 的 `BehaviourTests`（4 个用例各跑两遍），开 PR 之前改掉了（阶段 3 收口的 PR #70）。
- 建议：改成 `import tests.test_ui_setup as setup_tests`，经模块去取；再加一条守着的用例——没有哪个测试模块的命名空间里放着别的模块定义的 `TestCase` 类（把全套的 id 收集一遍，重复的为 0）。
- 验证：在仓库根目录（2026-12-05，`master` `ffd5983`）：

      python - <<'EOF'
      import collections, unittest
      suite = unittest.defaultTestLoader.discover('tests', top_level_dir='.')
      def walk(node):
          for item in node:
              if isinstance(item, unittest.TestSuite):
                  yield from walk(item)
              else:
                  yield item
      ids = collections.Counter(test.id() for test in walk(suite))
      print(sum(ids.values()), len(ids))
      print(sorted(name for name, count in ids.items() if count > 1))
      EOF

  第一行是 `1263 1256`，第二行是 `LocalBattleTests` 的 7 个 id。
- 级别：P3。
- 来源：历史遗留（#50 带进来的，2026-12-03）。收口那一批（阶段 3，2026-12-05）核对自己加了多少用例时发现，没有修。

### 141. 桌面的对战窗口在第一个状态到来以前，底部六个换人位是白块（没有人给它们样式）；网页上是深色的

- 症状：对战窗口开出来、第一个状态还没到的时候，底部六个换人位是浅色的空块（调色板的 `#efefef` 带渐变，中心是 `#f5f5f5`），和对局里深色的换人位不一样，和窗口其余部分也不一样。状态一到，`refresh` 逐个上色，才变成深色的。网页的窗口里它们从一开始就是深色的（`web/client.css` 的 `.slot`）。
- 位置：`main/client_ui.py` 的 `Client_UI.init_ui`：换人位（`pkm_switch_0` 到 `pkm_switch_5`）建出来时没有样式表，颜色是到 `refresh` 里按状态上的。
- 规则：—（观感，不是对局的问题）。界面以桌面为准，这里是网页的那一个对。
- 影响：桌面客户端，一扇窗口开出来到第一个状态之间：联机的窗口连上以前看得最久，人机的窗口是开局以前的一瞬。2026-12-06 记这一条时说的是回放窗口刚打开、还没有载入回放的那一会儿；#72（2026-12-07）起回放先问文件，窗口一开就带着回放，那一幕见不到了。
- 连带：素材没有检出的时候（`resource/assets` 是空的），同一扇窗口里 Mega 和 Z-Move 两个按钮里没有图，只有按钮上写的名字（#72 起；以前是两个没有字的勾选框）。那是素材缺失的检出，不是支持的状态，没有另记。
- 建议：换人位建出来的时候按"空位"上一次底色，或者给它们一条样式表；网页不用动。
- 验证：2026-12-06 在 `2fb11e3` 和它上面的分支上读到了同一个值（离屏 Qt，大厅里点"回放"，读第一个换人位）；2026-12-07 在 #72 的分支上重读：联机的窗口、人机的窗口和刚建出来的回放窗口都是这个值，回放窗口有了文件以后是深色的（一条样式表，调色板 `#22242e`）。在仓库根目录这样复现（一扇联机的窗口，没有连、没有状态）：

      python - <<'EOF'
      import os
      os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
      from unittest.mock import patch
      from PyQt5.QtWidgets import QApplication
      app = QApplication([])
      import main.client_ui as client_ui
      from main.client import Client
      with patch.object(client_ui, '_ensure_icon_dir', lambda: None):   # does not unpack the icons into the repository
          window = client_ui.Client_UI(Client(0), 0, online=True, ask_setup=False)
      slot = window.pkm_switch[0]
      print(repr(slot.styleSheet()), slot.palette().button().color().name(), slot.isEnabled())
      window.close()
      EOF

  打印 `'' #efefef False`：没有样式表，调色板的按钮色是浅灰，不可点。
- 级别：P3。
- 来源：历史遗留（回放窗口一直这样；#50 起它开在大厅的页上，2026-12-03）。做对战标签那一轮（PR #71）截图时看到，没有修。2026-12-07 做对战窗口重排（PR #72）时回放改成先问文件，原先记的那一幕跟着不见了，条目改成还见得到的情形，仍没有修。

### 142. Gastrodon-East 在对战窗口的场地上没有图，场地两边的缩略图列里也是空的

- 症状：带 Gastrodon-East 的队伍打一局，它上场时场地上那一格是空的，正反面都一样；场地左右两列缩略图里它的位置也是空的。开着动画同样空着（画布读不到这个文件，退回 `<img>`，`<img>` 也读不到）。对战设置里同一只宝可梦的预览有图：那里没有形态自己的文件时退回物种的那一份，对战窗口不退。
- 位置：对战窗口按显示的名字拼文件名（空格换成连字符、转小写），取不到就是取不到。桌面的 `main/client_ui.py`：`Client_UI.change_movie`，刷新里给两列缩略图的两处 `QPixmap`；网页的 `web/battle.js`：`change_movie`、`_set_movie` 和缩略图的地址，`web/fx.js` 的 `Store.sprite`。退回的规则已经有了，只差对战窗口用上：`main/team_art.py` 的 `sprite_path`、`main/web_server.py` 的 `sprite_url`。素材：`resource/assets/pkm/gastrodon.gif` 和 `back/gastrodon.gif` 在，`gastrodon-east.gif` 正反面都没有。
- 规则：—（素材的命名）。
- 影响：带 Gastrodon-East 的队伍，预置队伍里 2 套（041、093）。按同一条规则取不到自己正面图的图鉴名字共 79 个：极巨化形态 34 个，Pokéstar 的对手 17 个，Essentials 自带的 19 个物种，以及 Flabébé（文件名是不带重音的 `flabebe.gif`）、Type: Null、Xerneas-Neutral、Ribombee-Totem、MissingNo.，和第 18 条的三个。预置队伍里出场的只有 Gastrodon-East。
- 连带：第 100 条（同一只宝可梦在换人位上没有小头像）、第 99 条（Flabébé、Type: Null 的小头像）、第 18 条。
- 建议：对战窗口的两边（桌面、网页，连同动画的画布）都按 `sprite_path` 的规则取：形态没有自己的文件就退回物种的那一份。
- 验证：2026-12-06 做对战窗口布局那一轮，网页的探针里出现 404，查到这里。用 093 号预置队伍在网页上复现了：选队时取的是 `gastrodon.gif`（对战设置的预览退回了），开打以后对战窗口取的是 `gastrodon-east.gif`，场地缩略图列里它的位置是空的；把它放上场地（`change_movie`），两面都空着，控制台里各两条 404。另外按同一条规则把图鉴的 1240 个名字和 `resource/assets/pkm` 的文件对了一遍，再把 500 套预置队伍里出场的名字对了一遍。桌面的样子是读代码，没有跑。
- 级别：P3。
- 来源：历史遗留。2026-12-06 做对战窗口布局那一轮时见到并定位（对战标签那一轮在探针里见到过一次，当时没有查到地址），没有修。

### 143. 战报里的英文措辞：四处 `it's`（应为 its），宝可梦主人的 `'s` 前多一个空格，解冻写成 "is out of frozen!"

- 症状：对战窗口的战报里有 "(BJK 's Alakazam-Mega lost 66.1% of it's health!)" 这样的句子：`it's` 应为 `its`（所有格，不是 it is），训练家的名字和 `'s` 之间多一个空格。同一个函数里还有：`was hurt by it's posion!`（poison 也拼错了）、`was hurt by it's burn!`、`was healed 50.0% of it's health!`、`is out of frozen!`（解冻），开局一行的 `X's pokemons:`，加属性时的 `X 's Entei 's type was added Fire!`。桌面和网页是同一份文字（都是 `BattleLog.translate` 拼的）。
- 位置：`main/log.py` 的 `BattleLog.translate`：第 144、150 行给宝可梦的主人拼 `名字 + ' \'s '`（多出的空格在这里）；第 177、186 行（`lost`、`heal`）和第 296、299 行（`+psn`、`+brn`）的 `it\'s`；第 329 行（`-frz`）；第 102 行（`pokemons`）；第 211 行（`add_type`）。
- 规则：—（措辞，不是对局的问题）。
- 影响：每一局的战报都这样，桌面和网页一样。对局的过程和结果不受影响：动画和 HP 条按事件的名字走（`main/beats.py`），不读这些文字。
- 连带：第 144 条（同一个函数里 `remove_type` 没有措辞）。
- 建议：改这几处的文字。去掉 `'s` 前的空格时，`ai/arena.py` 的 `_USE`（按 `"名字 's … used …!"` 认出手的那一行，统计浪费的回合）要跟着改。钉着这些文字的用例一起改：`tests/test_beats.py`（6 处）、`tests/test_smart_ai.py`（2 处）、`tests/test_web_server.py`（1 处）。
- 验证：2026-12-07 在 `2fb11e3` 上直接问 `translate`（网页的探针打一局人机对战时，战报里也见到了同样的两行）。在仓库根目录：

      python - <<'EOF'
      from engine.events import EventMon, EventSeat
      from lib.const import logType
      from main.log import BattleLog
      mon = EventMon(EventSeat(0, 'Satoshi'), 0, 'Entei')
      log = object.__new__(BattleLog)
      for event, val in [('lost', 100.0), ('heal', 50.0), ('+psn', 0), ('+brn', 0), ('-frz', 0)]:
          print(repr(log.translate({'actor': mon, 'event': event, 'target': None, 'val': val, 'logType': logType.common})))
      EOF

  打印 `"(Satoshi 's Entei lost 100.0% of it's health!)"`、`"(Satoshi 's Entei was healed 50.0% of it's health!)"`、`"Satoshi 's Entei was hurt by it's posion!"`、`"Satoshi 's Entei was hurt by it's burn!"`、`"Satoshi 's Entei is out of frozen!"`。
- 级别：P3。
- 来源：历史遗留。2026-12-07 做对战窗口布局那一轮时，用户在预览的战报里看到（"lost 100.0% of it's health!"），同意记进来；记的时候读同一个函数见到其余几处，没有修。

### 144. Burn Up 用掉火属性以后战报里没有这一句：`remove_type` 事件没有对应的措辞

- 症状：一只宝可梦用了 Burn Up，它的火属性被用掉，战报里不说这件事（这一条事件是一行空的）。
- 位置：`engine/mon.py` 的 `change_type` 在 `add=-1` 时报 `remove_type`（`main/utils.py` 里 Burn Up 调它，是唯一去掉属性的地方）。`main/log.py` 的 `BattleLog.translate` 第 210 行和第 213 行都是 `elif event == 'add_type':`：第二支（`'was removed ' + val + ' types!'`）永远走不到，`remove_type` 一支也没有。没有措辞的事件 `translate` 返回空串，照样记进战报、发出去。
- 规则：—（战报少一句，不是对局的问题：`change_type` 确实把属性去掉了）。
- 影响：只有 Burn Up。502 个预置队伍文件里没有带它的；自己放进 `team/` 的队伍里有才会见到。
- 连带：第 143 条。
- 建议：第 213 行的那一支改成 `remove_type`，文字改顺（"lost its Fire type!" 之类）；加一条用例守住 Burn Up 的这一句。
- 验证：2026-12-07 在 `2fb11e3` 上问 `translate`：`remove_type`、`val` 为 `'Fire'`，得到 `''`；`translate` 的源码里名字是 `add_type` 的分支有 2 支，`remove_type` 有 0 支。整局里用一次 Burn Up 是读代码，没有跑。
- 级别：P3。
- 来源：历史遗留。2026-12-07 记第 143 条时读同一个函数见到，没有修。

### 145. `main/client_ui.py` 里 ruff 的 44 条旧发现：两个没用到的 import、两个没用的局部变量、两个没有占位符的 f-string、一个多余的分号，以及文件开头 `sys.path` 之后的 import 和 `lib.const` 的星号导入

- 症状：`ruff check --isolated --no-cache --select E4,E7,E9,F main/client_ui.py` 报 44 条，`master` 的 `f47dfda` 上就是这 44 条：F401 两条（`QComboBox`、`QRect` 引入了没有用到；前者是 #69 把 Speed 的下拉框换成图标按钮以后留下的），F841 两条（局部变量 `ff` 和文件末尾 `__main__` 那一段的 `app` 赋了值没有用），F541 两条（没有占位符的 f-string），E703 一条（一句末尾多余的分号），E402 六条（模块顶部的 import 不在文件开头：前面有 `sys.path` 的处理），F403 一条和 F405 二十九条（`from lib.const import *`，以及从它来的名字）。后两种共 37 条，是这个文件原来的写法。
- 位置：`main/client_ui.py` 开头的 import 和文件末尾 `__main__` 那一段；`from lib.const import *` 及用到它的函数。
- 规则：—（代码的卫生）。
- 影响：没有运行时的影响。
- 连带：第 132 条（`main/server.py` 的两条 F401）。仓库没有 lint 的配置，别的旧文件没有查过；#62 只清了大厅那几个文件里的九处。
- 建议：删掉两个没用到的 import、两个没用的局部变量和那个分号，去掉两个 f-string 的 `f` 前缀（共七处，只动这几行，跑 `tests.test_ui_client`、`tests.test_ui_status`）；`sys.path` 之后 import 和星号导入的 37 条留不改，或者另议。
- 验证：`ruff check --isolated --no-cache --select E4,E7,E9,F main/client_ui.py`（`f47dfda` 上 44 条；#72 的分支上也是 44 条，同样的条目）。
- 级别：P3。
- 来源：历史遗留。2026-12-07 做对战窗口重排那一轮（PR #72）对改过的每个 Python 文件跑 ruff 时见到的；不属于那一轮的范围，在 Checkpoint 里问用户要不要另行修，记在这里等答复。
- 进展（2026-12-09，重构阶段 4f-1 和 4f-2，PR #87、#88）：重新数过，没有修。4f-1 把样式函数搬走之后是 37 条：`main/client_ui.py` 34 条（建议里的两个 f-string、没用的 `ff` 和那个分号跟着样式函数到了 `ui/styles.py`，那里现在是 3 条：两个 f-string、一个没用的局部变量），`ui/format.py` 没有条。4f-2 把展示器搬走之后是 25 条：`main/client_ui.py` 22 条（F401 两条 `QComboBox`、`QRect`；F841 一条 `app`；E703 一条；E402 4 条；F403 一条和 F405 13 条），`ui/styles.py` 3 条，`ui/format.py`、`ui/presenter.py` 没有条；两批都没有新的发现。建议里那几处现在分散在两个文件里，条数要照上面的重新对；星号导入和从它来的名字（F403 加 F405，共 14 条）还在窗口里。
- 进展（2026-12-10，重构阶段 4g，PR #89）：重新数过，没有修，这一批没有新的发现。窗口照旧：`main/client_ui.py` 22 条、`ui/styles.py` 3 条（4g 在窗口里只换了收消息的那一段）。这一批改动的 18 个 Python 文件和 `ui/format.py`、`ui/styles.py`、`ui/presenter.py` 一起，同一组选择（E4、E7、E9、F）：`master` 39 条，这一批之后 37 条；三个新文件（`net/` 的两个、`tests/test_net_protocol.py`）没有条。少掉的两条是 `main/server.py` 的 `ThreadPoolExecutor`（第 132 条）和 `tests/test_wire.py` 的 `re`。剩下不在窗口和 `ui/styles.py` 里的 12 条原来就有：`main/game.py` 3 条、`main/ui_player.py` 4 条（都是 `lib.const` 的星号导入和从它来的名字），`tests/test_web_server.py` 1 条（E402），`tests/test_ui_lobby.py` 1 条（没用的局部变量 `third`），`tools/ui_dump.py` 1 条（没用的 `tempfile`），`tools/wire.py` 1 条（没用的局部变量 `real_build`），`main/server.py` 1 条（第 132 条）。

### 146. 页面上窗口不到 326 宽的手机（320×568）轮到出招时，顶上那句提示放不进它的框：最后一个字母被截掉

- 症状：网页客户端开在 320×568 的屏上（iPhone SE 第一代那一类的宽度），人机对局轮到玩家出招，场地顶上那句 "Choose a move or switch" 放不进它的框：字从两头的边框上压过去，最后一个字母（"switch" 的 h）在窗口的右边缘被截掉。同一行左边的回合标记（"Round 1"）放得下。360×640 和 390×844 上都放得下。
- 位置：`web/client.css` 手机布局里回合标记和提示的两条规则（`[data-layout="tall"] #window .round-badge` 占网格的第 1 到第 3 列，`.turn-prompt` 占第 3 到第 5 列）；`web/battle.js` 的 `_refresh_prompt` 在手机上从 9 pt 起每次减半点，减到放得下为止，7 pt 就不再减。
- 规则：—（观感，不是对局的问题）。桌面客户端没有这种布局。
- 影响：只有页面，只有窗口不到 326 CSS 像素宽的屏。常见的手机最窄是 360，见不到。
- 建议：提示的框在这种宽度下按它有的位置省略（末尾加省略号），或者让回合标记让出一列给提示；改了以后在 320×568、360×640、390×844 上各看一眼。
- 验证：2026-12-07 在无头 Chromium 里量这两个元素的外框和内容的宽度（`scrollWidth`），`master` 的 `f47dfda` 的页面和 PR #72 的分支上一样：320×568 上回合标记 (10, 8, 178, 28)、内容 176，提示 (190, 8, 120, 28)、内容 126；360×640 上提示 160 对 158；390×844 上 190 对 188。
- 级别：P3。
- 来源：历史遗留。2026-12-07 做对战窗口重排（PR #72）验收时看手机的截图见到的；重排前后一样，不属于那一轮的范围，没有修。

### 147. `plans/AI_EXPERIMENT_AUDIT_20261130.md` 里五个链接指向仓库之外

- 症状：审计文档第 116–120 行的五个相对链接写着 `../../../pokemon_experiments/…`，目标是仓库上一级目录里的一个实验目录。仓库恰好放在那个目录旁边时它们是通的（这台机器的主检出 `~/workspace/Pokemon_Battle_Env` 是这样）；在别的工作树、别的克隆、别的机器上都是坏链接。按验收文档 L0 的门禁（改过的文档里相对链接都要通），改这份文档的那一轮会过不了。
- 位置：`docs/plans/AI_EXPERIMENT_AUDIT_20261130.md` 第 116–120 行，五个目标是 `audit.json`、`status.json`、`summary.json`、`run_stage.py`、`summary.json`。
- 规则：—（文档）。
- 影响：只影响文档。想核对审计数字的人，在别的机器上点不开那五个文件。
- 建议：把那五处改成不放链接的路径（写在反引号里，说明它们在仓库之外），或者把要引用的数字抄进文档、注明出处。
- 验证：`grep -n '\.\./\.\./\.\./' docs/plans/AI_EXPERIMENT_AUDIT_20261130.md`，2026-12-07 在 `master` 的 `0bae97b` 上是 5 处（第 116–120 行）；在一个工作树里逐个看这五个目标，都不存在。
- 级别：P3。
- 来源：历史遗留（文档写于 2026-11-30，当时仓库和实验目录放在一起）。2026-12-07 历史重写之后核对文档（PR #73 那一轮）时见到，在 Checkpoint 里披露过，没有答复；写阶段 4 的方案那一轮记在这里。

### 148. 对局、服务器、客户端和窗口里五处写了定义、赋了值而没有人用的成员

- 症状：这些成员在 `master` 的 `0bae97b` 上只有定义或赋值，没有一处读它，`tests/` 里也没有：
  - `main/game.py`：`Game.set_ui`（第 181 行；它往里添的 `self.ui` 在 `Game` 里从来没有赋过值）、`Game.get_ui_player`（193）、`Game.force_wait`（313）；
  - `main/server.py`：`Server.users`（56）；
  - `main/client.py`：`Client.inited`（26）、`Client.key_id`（39：每建一个客户端，从模块级的 `random` 抽一个 1 到 10000 的数，和第 75 条是同一类）、`Client._offline_team_choice`（32、103）；页面的客户端照桌面的接口写的两处同样没有人读（`web/net.js` 第 120、265 行）；
  - `main/ui_player.py`：`UI_Player.last_status`（14、69；等价工具里照着写的座位也有，`tools/equivalence.py` 第 912、929 行）；
  - `main/client_ui.py`：`_BATTLE_LOG_HR_HTML`（150）。
- 位置：见上。
- 规则：—（代码的卫生）。
- 影响：没有运行时的影响，只是读代码的人会以为它们有用；`Client.key_id` 让每建一个客户端多消耗一个全局随机数。
- 建议：删掉。[`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 的 4e（删线程版）会一并删 `Game` 的那三个；其余的另议。
- 验证：对每个名字在非测试的源码里数它作为属性或名字出现的行，只剩定义或赋值那一行（2026-12-07，`0bae97b`）。
- 级别：P3。
- 来源：历史遗留。2026-12-07 为阶段 4 的方案读代码（对照 `0bae97b`）时见到的；不属于那一轮的范围（只写方案），记在这里等答复。
- 进展（2026-12-09，重构阶段 4e，PR #83）：`Game.set_ui`、`Game.get_ui_player`、`Game.force_wait` 和 `UI_Player.last_status`（等价工具里照着写的那个一起）随线程版对局删除，`tests/test_game_shutdown.py` 的 `NoThreadOfTheGame` 守着 `Game`、`Player` 和窗口的玩家里没有它们。另有一处同类的、这一批没有动：`main/server.py` 的 `start_session` 给 `game.thread` 赋的值，`shutdown_and_join` 不再等它之后只有 `tests/test_server_session.py` 读。其余五处在 4e 的树上数过，照旧只有定义或赋值（`Server.users`、`Client.inited`、`Client.key_id`、`Client._offline_team_choice`、`_BATTLE_LOG_HR_HTML`），没有动。

### 152. 开着动画时，桌面窗口的回合数、异常标记和 HP 要等下一条消息才更新；页面当场更新

- 症状：动画开着的时候，一个节拍末尾那几行战报带着的变化（回合末的扣血、中毒这些 HP 和异常的变化）在桌面的对战窗口里不马上显示：回合数、状态徽标、血条和百分比、换人位上的 HP 都还是上一个状态的，直到下一条消息才换过来。页面的窗口在同一个节拍里就更新了。例：`hazard_faint` 的 1 号座位，第 2 回合末的节拍（Toxic、badly poisoned、回合末扣血）之后的"Round 3"那一行，桌面窗口还写着 Round 2、100.0%，页面已经是 Round 3、93.81%；问出招的那条消息一到，两头一样。
- 位置：`ui/fx_player.py` 的 `Player._cue`（第 385–407 行）：只有"计划里推迟的项"（`item in unapplied`）才让窗口 `ui.update`，节拍末尾 `lines` 段里的项不在其中；`web/fx.js` 的 `Player.prototype._cue`（第 1591–1613 行）对不是战报的项一律更新。
- 规则：—（观感）。
- 影响：桌面客户端，动画开着的时候，每一回合末到下一次被问之间；联机不播动画，不受影响。
- 连带：因为这一条，两个窗口开着动画时对账要把带节拍的行留下不比（`tools/ui_dump.py compare --no-beats`，[`plans/EQUIVALENCE_TOOL.md`](plans/EQUIVALENCE_TOOL.md) 第 5.1 节）。
- 建议：桌面的 `_cue` 照页面的做法，`lines` 段里的项也让窗口更新；改完这一条，对账可以去掉 `--no-beats`。
- 验证：2026-12-07 在 `158a40f` 上用 `tools/ui_dump.py` 对两头（不开速度，Speed 的 1×），证据在阶段 4 的基线目录 `~/workspace/pbe_equivalence/20261207_master_158a40f/stage4/` 的 `log/compare-final/`。在仓库根目录复现（要素材里有动画；页面那一半要浏览器工具的环境，先 `source ~/workspace/poke_envs/web_env.sh`，并照 `tools/ui_dump.py` 的 `run` 起一台本树的网页服务器、把 `POKE_WEB` 指过去）：

      python tools/equivalence.py ui --animate --out /tmp/ui-a/ui.jsonl.gz --corpus /tmp/ui-a/corpus
      python tools/ui_dump.py qt  /tmp/ui-a/corpus/hazard_faint.seat1.offline.jsonl.gz /tmp/ui-a/qt.jsonl  --mode offline --name BJK
      python tools/ui_dump.py web /tmp/ui-a/corpus/hazard_faint.seat1.offline.jsonl.gz /tmp/ui-a/web.jsonl --mode offline --name BJK
      python tools/ui_dump.py compare /tmp/ui-a/qt.jsonl /tmp/ui-a/web.jsonl --skip /icons/sound/1,/foe/badges/3,/foe/badges/4,/my/badges/4,/my/hp_w,/foe/hp_w,initial:/prompt --examples 1

  第 16、17、21、22、39、40、44、45 个事件之后的行（`phase` 是 `beat`）的 `/round/0`、`/my/pct`、`/my/badges/*`、`/my/hp_w`、`/switch/2/text` 两头不同，桌面是上一个状态的值；加上 `--no-beats` 就是 0 行不同。读代码也对得上（位置里说的两处）。
- 级别：P3。
- 来源：历史遗留（对战动画进桌面窗口时就这样，PR #53、#59）。2026-12-07 做阶段 4 的第一批 4a（两个界面的对账）时见到，不属于那一批的范围（只动 `tools/` 和 `tests/`），记在这里等答复。

### 153. 倒下那一下的 HP 条被同一节拍里后面的提示点冲掉，场上留着 `0.0%`

- 症状：动画开着、Speed 调到 4× 的时候，一只宝可梦被打倒的那一个节拍里，倒下的 HP 条（走到 0 再清掉）还没走完，下一个提示点就来了：HP 条的动画被冲掉，冲掉的时候写下当时的百分数（`0.0%`），之后目标值和它相差不到 `1e-6` 就直接返回、不清场地，于是那一侧的血条旁边一直留着 `0.0%`，到下一次 HP 变化才走。例：`both_replacement` 的 1 号座位，第 4 回合 Lucario-Mega 被打倒的那一个事件之后：一遍的 dump 里是 `0.0%`，另一遍里是空的。偶发：同一个流录两遍，碰上一遍。
- 位置：`main/client_ui.py` 的 `Client_UI._update_pivot_hp_bar`（第 1887 行起）和 `_stop_hp_anim`（第 1836 行起）；`web/battle.js` 的 `ClientUI.prototype._update_pivot_hp_bar`（第 814 行起）和 `_stop_hp_anim`（第 766 行起）。两份是同一段逻辑；4× 下只碰到过页面这一份。
- 规则：—（观感）。
- 影响：两个客户端，动画开着、速度调到 4×（或者机器慢）的时候。Speed 的 1× 下没有碰到：两个提示点隔得远。
- 连带：`tools/ui_dump.py run` 的 `--speed` 是给开着动画的语料省时间用的；基线按 1× 录就是为了避开这一条。
- 建议：冲掉动画的时候把目标值和"要清掉"一起记下，或者倒下的那一步直接清。
- 验证：2026-12-07 在 4× 下录过两遍页面的 dump，之间有 1 行不同（`both_replacement.seat1.offline`，第 32 个事件之后的行，`/my/pct`：`0.0%` 对空），证据在阶段 4 的基线目录的 `log/compare-speed4/` 和 `dumps-animate-speed4/`。复现（偶发，多录几遍；页面那一半的环境同第 152 条）：

      python tools/equivalence.py ui --animate --out /tmp/ui-a/ui.jsonl.gz --corpus /tmp/ui-a/corpus
      python tools/ui_dump.py web /tmp/ui-a/corpus/both_replacement.seat1.offline.jsonl.gz /tmp/ui-a/web1.jsonl --mode offline --name BJK --speed 4
      python tools/ui_dump.py web /tmp/ui-a/corpus/both_replacement.seat1.offline.jsonl.gz /tmp/ui-a/web2.jsonl --mode offline --name BJK --speed 4
      python tools/ui_dump.py compare /tmp/ui-a/web1.jsonl /tmp/ui-a/web2.jsonl

- 级别：P3。
- 来源：历史遗留（对战动画进桌面窗口时就这样，PR #59）。2026-12-07 做阶段 4 的第一批 4a 时见到，没有修。

### 154. 联机服务器停在一场刚认输的对局上时，对局的线程报 `KeyError`

- 症状：客户端认输以后，End 先发给两个客户端（认输是在服务器事件循环的线程上给玩家发的信号），对局的线程十来毫秒后才到服务器的账上记这一局（`game_end`）。服务器恰好在这几十毫秒里停下（`Server.stop` → `flush_server`，先把对局都结束、再把 `games` 清空），对局的线程在 `game_end` 里 `self.games[game_id]` 就 `KeyError`，线程带着回溯结束：这一局没有记进 Redis 的战绩。
- 位置：`main/game.py` 的 `Game._finalize_aborted_round`（第 306–311 行）调 `main/server.py` 的 `Server.game_end`（第 167–175 行）；`Server.flush_server`（第 104–122 行）先 `force_end`、后清空，中间没有等对局的线程。
- 规则：—。
- 影响：只在停服务器的那一瞬间还在收尾的对局；平时的对局不受影响。
- 建议：`flush_server` 结束对局之后等它们的线程结束再清账；或者 `game_end` 对已经不在账上的对局不记、不报错。
- 验证：读代码。另外 2026-12-07 `tools/wire.py` 有一版收尾时先停服务器、后等对局的线程，跑 `tests/test_wire.py` 时碰到过一次（对局线程的回溯，`KeyError: 1`）；工具改成先等对局的线程结束、再停服务器以后不再出现。
- 级别：P3。
- 来源：历史遗留。2026-12-07 做阶段 4 的第一批 4a（`tools/wire.py`）时见到，没有修。
- 进展（2026-12-09，重构阶段 4e，PR #83）：`Game._finalize_aborted_round` 随线程版对局删除。认输的那一局改由会话的线程记（`session/session.py` 的 `Session._given_up` 调 `Server.game_end`）；`Server.flush_server` 照旧先结束对局、取消会话，不等它收尾就清账，同样的先后在读得到的代码里还在。没有复现，级别不变。

### 155. 桌面的联机窗口在第一条消息到来以前不显示 Waiting for a match…

- 症状：从大厅联机，窗口开出来、正在连服务器或者已经连上、对局的第一条消息还没到的时候，桌面窗口顶上的提示语是空的。页面的窗口在同一段时间里写着 Waiting for a match…。两头 `_prompt_phase` 的措辞表里都有这一句（`matchmaking`）：页面的窗口在重新排版（`relayout`）时刷新提示语，所以一开出来就有；桌面的大厅开联机窗口的时候只把 Connect 按钮写成 Connecting…，没有人调 `flush_ui`，要到第一条消息的 `update` 才刷新。
- 位置：`ui/lobby.py` 开联机窗口的那一段（`window = BattleWindow(client, 0, online=True, embedded=True)` 之后，约第 1310–1318 行）；`main/client_ui.py` 的 `Client_UI._prompt_phase`（第 1777–1795 行）和 `_refresh_prompt`（第 1797 行起）；页面 `web/battle.js` 的 `relayout`（第 699 行起，里面调 `_refresh_prompt`）。
- 规则：—（观感）。
- 影响：桌面客户端的联机窗口，从开出来到第一条消息之间（等配对的时候）。
- 连带：两个窗口对账时，联机的 18 份 dump 的 `initial` 行在 `/prompt/0`、`/1`、`/2` 上不同，登记为留下不比的（[`WEB_CLIENT.md`](WEB_CLIENT.md) 第 4 节）。
- 建议：桌面大厅开联机窗口之后调一次 `window.flush_ui()`（它只把对局的状态复位、刷新提示语，不动别的）；要是不要这一句，就把页面 `relayout` 里的刷新收掉。按措辞表的意思是两头都写，桌面漏了一步。
- 验证：2026-12-07 在 `158a40f` 上读代码，并用 `tools/ui_dump.py` 对过两头（证据在阶段 4 的基线目录的 `log/compare/plain-qt-web-all.txt`）。在仓库根目录这样看桌面窗口（离屏 Qt；和 `ui/lobby.py` 开出来的是同一种构造）：

      QT_QPA_PLATFORM=offscreen python - <<'EOF'
      from unittest.mock import patch
      from PyQt5.QtWidgets import QApplication
      app = QApplication([])
      import main.client_ui as client_ui
      from main.client import Client
      with patch.object(client_ui, '_ensure_icon_dir', lambda: None):   # does not unpack the icons into the repository
          window = client_ui.Client_UI(Client(0), 0, online=True, ask_setup=False)
      print(repr(window.prompt_label.text()), window.prompt_label.isHidden(), window._prompt_phase())
      window.flush_ui()
      print(repr(window.prompt_label.text()), window.prompt_label.isHidden())
      window.close()
      EOF

  打印 `'' True matchmaking`，然后是 `'Waiting for a match…' False`：按它自己的状态，提示语该是那一句，只是没有人刷新。
- 级别：P3。
- 来源：历史遗留（哪一次改动引入的没有查，#71 把对战开在大厅的页上之后是这样）。2026-12-07 做阶段 4 的第一批 4a 时见到，没有修。
- 进展（2026-12-09，重构阶段 4f-2，PR #88）：没有修，症状不变。这一条点名的 `Client_UI._prompt_phase` 已经不在窗口里：判断阶段的那一段是 `ui/presenter.py` 的 `Presenter.prompt_kind`，窗口的 `_refresh_prompt` 问它。上面那段代码里打印的最后一项改成 `window._presenter.prompt_kind(window.action_required, replaying=window._replay_active, replay_done=window._replay_done, me=window.client.my_player_name())`，`flush_ui()` 前后打印的还是那两行（2026-12-09 在 4f-2 的树上看过）；位置里写的行号是当时的。

### 156. `plans/STAGE4_SESSION.md` 3.4 节说"联机线上走了 JSON，元组到了客户端是列表"，说得不准

- 症状：3.4 节"输入的形状"那一段写的是：联机线上走了 JSON，元组到了客户端是列表；本地的状态是 Python 的原样。今天的联机不是 JSON：服务器发的是 `str(字典)`，桌面客户端用 `eval` 读回去，元组到客户端还是元组（`tools/wire.py` 录下来的线上消息和本地的消息一个形状）。变成列表的是网页那一边：`/ws/pve` 是 `json.dumps`，`/ws/online` 的网关读进来再转成 JSON 给页面。
- 位置：`docs/plans/STAGE4_SESSION.md` 第 102 行。第 7 节风险表里"第 2 版协议是 JSON 的形状"那一句说的是 4g 之后，是对的。
- 规则：—（文档）。
- 影响：4f 的展示器要吃两种形状（Python 的原样、JSON 的形状）这个结论不受影响，只是两种形状各从哪一条路来的写错了一处。
- 建议：那一句改成"网页那一边是 JSON 的形状，元组到了页面是列表；桌面客户端联机时今天还是 Python 的原样，4g 之后才是 JSON"。
- 验证：读代码（`main/client.py` 的 `update_messages`、`main/web_server.py` 的 `LocalBattle` 和 `OnlineLink`），并看 `tools/wire.py online` 的记录里元组的记法（`{"$tuple": [...]}`）和 `ui` 的记录相同。
- 级别：P3。
- 来源：2026-12-07 写阶段 4 的方案时写错的。做第一批 4a 录线上的记录（`tools/wire.py`）时见到；4a 只改了这份方案的状态、4a 一节和记录，没有动 3.4 节。

### 157. 交答顺序影响结算顺序，确定性依赖线程调度

- 症状：同样的队伍、种子和动作，两个座位的答案到达的先后变了，对局就变了。首发谁先出场跟着到达的次序；双方速度相同的时候谁先出手也跟着变——同速时抽的那个随机数是"这份按答案次序排的列表里的位置"，同一次抽取，次序一换，落到的座位就换。
- 位置：`main/game.py` 的 `Game._asked`（按座位交来的次序收答案）和 `Game.append_move`；`engine/battle.py` 的 `Battle._checked` 和 `engine/turn.py` 的 `TurnFlow._take`（都照字典的次序取，不排序）；流程让首发按这份次序出场；`main/utils.py` 的 `Utils.check_prior`（速度相同时 `env.rng.randint(0, 1)`）。
- 规则：游戏里双方的首发是同时出场的，同速时谁先出手是随机的，和谁先把动作交上去无关。同速时随机分布的算法（各一半）对不对，这一条不下结论。
- 影响：线程版的对局（桌面、网页、联机、终端的 AI 对 AI）里，答案到达的次序看线程调度：两个电脑座位是谁先算完谁先交，两个座位的人是谁先点谁先交。所以一局线程版的结果不只由队伍、种子和动作决定。录下来的对局要逐条重放，次序也得录下来（`tools/equivalence.py` 的记录按决策点记了座位；`tools/wire.py` 让后交的客户端等前一个答案交进去再交）。别的驱动是另一种约定：训练环境（`BattleEnv.step`）和策略 AI 的模拟按座位号交，`tests/test_engine_turn.py` 里两种约定各有一条用例守着。阶段 4 之后（[`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 3.2 节）：会话照旧按到达的次序交给引擎（`session/`，2026-12-08 的 4b），两个电脑座位依次决策、提交，次序是请求列出的座位次序（4c 声明的差异）。
- 连带：速度不同的双方不受影响（出手先后由速度定）。首发的先后会不会改变入场特性的结算（两边的首发都带天气、覆盖之类的特性时），这里只读了代码、没有跑，不下结论。
- 建议：定一条和线程调度无关的次序规则（按座位号，或者和到达先后无关的随机次序），几个驱动统一。它会改变已有的语料（同速、首发特性、场地效果的先后），要另开一批、事先声明差异、重录基线；阶段 5 整理规则的时候一起定。
- 验证：从仓库根目录运行下面几行（`python -` 之后贴进去；种子 1，两边都是 `tests/test_engine_turn.py` 的 `FODDER`，首发都选 0 号位，第一回合 0 号用第 0 招、1 号用第 1 招，只换交答案的次序）。2026-12-08 在 `07a424a` 上三遍的输出相同：

  ```python
  import random
  from lib.const import ActionType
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
- 进展（2026-12-09，重构阶段 4e，PR #83）：位置里 `main/game.py` 的 `Game._asked`、`Game.append_move` 随线程版对局删除；按到达的次序收答案的换成了 `session/session.py` 的 `Session._answers`（它把答案按到达的次序交给 `Battle.step`），`engine/battle.py`、`engine/turn.py`、`main/utils.py` 三处和验证命令照旧。会话上两个电脑座位按座位号依次交（4c 声明的差异），两个座位的人仍是谁先点谁先交。


### 158. 连打几局时，第二局起选首发那一问带着上一局打到的回合数

- 症状：一个 `Game` 连打几局（`game_nums` 大于 1：终端菜单的 0，`Game.run()` 默认 10 局）时，第二局起，选首发那一问发出去的状态里 `round` 不是 0，是上一局打到的回合数——上一局打到第 10 回合，第二局选首发的这一问就是 10。首发交上来之后 `TurnFlow.submit` 把 `Round` 置成 1，之后照常。
- 位置：`main/game.py` 的 `Game.mainloop`（每局开头重置 `log_text`、`ended_outside`、`env` 和这一局的动作，没有 `Round`）；`main/env.py` 的 `Env.reset`（不动 `game.Round`）。对照 `ai/neural/env.py` 的 `BattleEnv.reset`（`game.Round = 0`）。阶段 4 的会话（`session/session.py` 的 `Session._game`）照 `mainloop` 的次序，也没有归零。
- 规则：—（对局驱动）。
- 影响：今天只有终端的 AI 对 AI 在一个 `Game` 上连打几局，没有界面读这个状态；桌面和网页的重赛都是新建一个 `Game`。窗口是按 `state['round']` 显示回合数的（`main/client_ui.py` 的 `update`），真有一个 `Game` 连打的两局送到窗口去，第二局选首发时窗口会先显示上一局的回合数。记录也受影响：一个会话连打的几局和单独打的同一局逐点比，第二局起第一个决策点的 `round` 不同（别的都相同）。
- 建议：每局开头把 `Round` 归零（会话里是一行）。它改的是连打时第二局起第一条消息里的一个数，要事先声明；现在没有连打的记录，不用重录。
- 验证：2026-12-08 在 `80bf7bf` 上读代码，并用会话连打三局（`short_game`、`u_turn`、`hazard_faint`）和单独打的逐局比：第二局的首发那一问带着 10，第三局带着 28，其余相同。在仓库根目录运行 `python -m unittest tests.test_session.SeveralGames`（用例里守着"只差这一处"）。
- 级别：P3。
- 来源：历史遗留（`game_nums` 连打是项目原有的）。2026-12-08 做阶段 4 的第二批 4b、写连打几局的用例时见到，没有修。
- 进展（2026-12-09，重构阶段 4e，PR #83）：`Game.mainloop` 删除；会话的 `Session._game` 照旧不归零，症状和验证命令都不变，没有修。


### 160. 全套测试把 `LocalBattleTests` 收了两遍：报出的个数多 8 个，时间多一份

- 症状：`python -m unittest discover -s tests -t .` 报的个数比各个测试模块里 `def test_` 的合计多 8 个（重构阶段 4c 的树上 1,452 个对 1,444 个）。多出来的正是 `tests/test_ui_setup.py` 的 `LocalBattleTests` 的 8 个用例：它们在大厅那一组（`tests/test_ui_lobby.py`）里又各跑了一遍。4c 之前的树上是多 7 个（1,436 个对 1,429 个），那时这个类有 7 个用例。
- 位置：`tests/test_ui_lobby.py` 为了用这个类带出的几个辅助函数和常量（`quiet`、`shown_team`、`first_preset_that_parses`、`BROKEN_TEXT`、`SAMPLE_TEXT`），写的是 `from tests.test_ui_setup import …, LocalBattleTests, …`。unittest 的发现把一个模块里每一个 `TestCase` 类都收进来，导入进来的那一个也收。
- 规则：—（测试的组织）。
- 影响：只影响全套测试报出的个数和用时（这 8 个用例各开一局真的对局），和单独跑 `tests.test_ui_lobby` 时的个数与用时；结论不受影响。
- 建议：`tests/test_ui_lobby.py` 只导入要用的函数和常量；它要是真要再跑一遍这几个用例，就写一个子类明确地继承 `LocalBattleTests`，并写明为什么。
- 验证：2026-12-08 用 unittest 的加载器数了两棵树，各在一个进程里（这一批建分支的提交 `80bf7bf` 和这一批的树；4b 没有动这些模块）：整套发现里类定义在 `tests/test_ui_setup.py` 的用例是 90 个、92 个，单独加载这个模块是 83 个、84 个（4c 多的那一个是它新加的），其中 `LocalBattleTests` 7 个、8 个；单独加载 `tests.test_ui_lobby` 是 61 个、62 个，其中 7 个、8 个的类定义在 `tests/test_ui_setup.py`。各个测试模块里 `def test_` 的合计：`80bf7bf` 上 1,408 个，加上 4b 新加的 21 个是 1,429 个（4b 的全套报 1,436 个），这一批的树上 1,444 个。脚本和输出在重构阶段 4c 的记录里（`tools/collect_counts.py`、`evidence/tests/counts-*.txt`）。
- 级别：P3。
- 来源：大厅的测试写的时候起就有。2026-12-08 做阶段 4 的第三批 4c、核全套测试的个数为什么是 1,452 时见到，没有修。

### 161. `main/client_ui.py` 导入时在标准输出打一行 `path <资源目录>`

- 症状：桌面客户端每回启动（`python run.py`、`python run.py --menu`）都在标准输出多打一行 `path <仓库>/main/../resource/`。重构阶段 4c 起 `Game.run()`（冒烟 3 的命令）走菜单的 0 的入口 `run_client_test`，这一行跟着出现在它的输出开头。
- 位置：`main/client_ui.py` 模块一级的 `print('path',path)`（`run.py` 一开始就 `from main.client import …`，`main.client` 导入它）。
- 规则：—（客户端的启动）。
- 影响：只多一行输出，没有别的。从终端启动时看得见；冒烟 3 的输出和改动前比多出这一行（[`plans/STAGE4_SESSION.md`](plans/STAGE4_SESSION.md) 4c 一节第五条声明的差异里写明了）。
- 建议：删掉这一句；要看资源目录的话，写进日志或者调试的时候打印。
- 验证：2026-12-08 读代码；对着两份冒烟 3 的输出数过，改动前（4c 之前的树上）那一局里这一行出现 0 次，改动后 1 次。
- 级别：P3。
- 来源：历史遗留（客户端一直这样）。2026-12-08 做阶段 4 的第三批 4c、交文档时对着改动前的冒烟 3 核第五条声明的差异时见到，没有修。


### 165. `main/web_server.py` 说它只用标准库，导入它却要有 PyQt5

- 症状：没装 PyQt5 的机器上 `python serve.py` 起不来（`ModuleNotFoundError: No module named 'PyQt5'`），而这个模块的说明和 [`WEB_CLIENT.md`](WEB_CLIENT.md) 第 1 节都写"服务器那一侧只用标准库"。
- 位置：`main/web_server.py` 顶上的 `from main.team_browser import TAGS, load_presets`。`main/team_browser.py` 顶上导入 `PyQt5.QtCore`、`QtGui`、`QtWidgets`（预置队伍的浏览器控件），服务器只用它那两个不碰 Qt 的函数（`TAGS` 和 `load_presets`）。
- 规则：—（服务器的依赖）。
- 影响：服务器多依赖一个它用不到的界面库，文档和事实不一致；装了 PyQt5 的机器上（包括这台开发机）没有任何影响。
- 建议：把 `TAGS` 和 `load_presets` 挪到一个不导入 Qt 的模块里（浏览器控件也从那里取），或者在服务器里到用时才导入；改完对着代码把"只用标准库"那两句核一遍。
- 验证：2026-12-09 读代码；在 Python 3.12.3 上拦掉 `PyQt5` 的导入以后 `import main.web_server` 报 `ImportError`，放开以后正常。
- 级别：P3。
- 来源：#29（2026-12-02）把重建的设置对话框移植到网页时带进来的。2026-12-09 做 PokeShark 阶段 W 的 W2（服务器的 `/api/config` 多读 `ui/games.py`）时见到，不在那个阶段的范围里，没有修。

### 163. 联机：一个人在等对手的时候离开，之后来的两个客户端各等各的，碰不上

- 症状：甲登录进联机服务器，在"等对手"的时候关掉客户端（座位当场被拿走，那一局空着留着）。之后乙、丙先后登录：乙被放进甲留下的那一局，成了它唯一的座位；丙另外开了一局。两个人各等各的，谁也等不到对方。要等其中一个也离开再登录，另一个人那一局才被接上。
- 位置：`main/server.py` 的 `Server.verify_client`：有在等的那一局（`game_waiting`）就把来的人放进去，并把 `game_waiting` 置空——不管放进去之后这一局满了没有。`Game.remove_player`（`main/game.py`）让还在等对手的那一局"空着留给下一个来的人"，于是会有空的一局被一个客户端占住、又不再算作在等的那一局。`handle_rematch` 是同一种写法。
- 规则：—（联机服务器的配对）。
- 影响：联机模式。要在"有人在等对手的时候断开"之后才出现；之后来的两个人一直停在"等对手"。
- 建议：来的人放进去之后这一局没满（只有一个座位）时，它仍然是在等的那一局（或者只在满了的时候才置空）；`handle_rematch` 同一处同理。配一条经真服务器的用例（甲离开，乙、丙先后登录，乙和丙被问首发）。
- 验证：2026-12-08 在 `7129cf4` 上经真的联机服务器量过（仓库外的探针，不在仓库里）：甲走后那一局是空的、仍然是 `game_waiting`；乙登录后被放进这一局（座位表里只有乙），`game_waiting` 变成空；丙登录后另开一局。两局各一个座位，之后三秒里乙和丙什么都没收到。
- 级别：P2。
- 来源：历史遗留。2026-12-08 做阶段 4 的第四批 4d 写用例时撞上的（那条用例已经改成不走这条路），没有修：不在这一批的范围里。

### 166. 一招还剩 1 点 PP 时对着有 Pressure 的对手用，PP 变成 −1，这一招就再也用不完

- 症状：一招的 PP 剩 1 点，这一回合对方在场的是 Pressure 的宝可梦：用完 PP 是 −1，此后这一招一直能选、一直能用。Altaria（497 号预置）的 Roost 是 16 点 PP，2026-12-10 的一局里用了 388 次。
- 位置：`main/utils.py` 的 `resolve_move` 出招时扣 PP（对方有 Pressure 扣 2，否则扣 1），`main/pokemon.py` 的 `loss_pp` 直接减，没有下限；`engine/legality.py` 的 `move_limits` 以 `pkm.pp[move_id] == 0` 判断“没有 PP”，训练环境的掩码和 `Game.get_state` 的限制都从这里来。剩 1 点时扣 2，跳过了 0。
- 规则：Pressure 让对方每用一招多扣 1 点 PP；PP 为 0 的招式不能再选。
- 影响：对着 Pressure 的宝可梦、打到一招只剩 1 点 PP 的对局。预置队伍里带 Pressure 的：001–051 中 4 套（012、014、039、045），全部预置队伍里 65 套（含 437 的 Suicune）。真实对局没有回合上限（第 36 条的连带），回复招这样用不完时两边可能都打不死对方，这一局就不会结束：2026-12-10 冒烟 3 抽到的一局（497 对 437，两边都是 `AlphaPlayer`）里，一方最后剩下的 Altaria-Mega 每回合 Roost 或 Refresh，另一方每回合在 Suicune 和 Mantine 之间换来换去，到第 517 回合被冒烟的时限截断时还没有结束。这一局的日志里没有 PP，“经过了 1 点再被 Pressure 扣成 −1”是照代码推的。
- 建议：`move_limits` 里改成不大于 0，扣 PP 时最多扣到 0；在 `tests/test_engine_legal.py` 补一个场面（剩 1 点 PP，对方有 Pressure）。
- 验证：2026-12-10 在 `5a1fca6` 上，从仓库根目录：`python -c "from data.moves import Moves; from engine import legality; from lib.read_team import read_team_by_id as r; p=[x for x in r(497) if x.name=='Altaria'][0]; s=p.moves.index('Roost'); p.pp[s]=1; p.loss_pp(Moves['roost'],2); print(p.pp[s], legality.move_limits(p)[s])"` 打印 `-1 None`；把最后的 `2` 换成 `1`（没有 Pressure）打印 `0 no pp`。
- 级别：P2。
- 来源：历史遗留。2026-12-10 给训练的重放存储跑合并门禁时冒烟 3 超时，看那一局的日志发现的，不在那一轮的范围里，没有修。

### 167. 联机：对局刚结束时有客户端断开，这一局第二个座位的战绩没有记进 Redis

- 症状：联机对局刚结束（一方认输或者打完），这一局的 `end` 刚发给两个座位，这时有客户端断开（关窗口、刷新页面）。等它回来的线程看到对局已经不在进行，就把它的座位拿出来，对局随之从服务器上拿掉（`remove_game`）。会话的线程紧接着去记战绩，`Server.game_end` 按对局号找这一局时已经找不到，抛 `KeyError`：战报写下了，两个座位的胜负和场次一个记了、一个没记（回溯停在第二个座位那一行），会话的线程带着这个异常结束。
- 位置：`session/session.py` 的 `Session._decided`、`_given_up` 调 `game.server.game_end(game.game_id, …)`；`main/server.py` 的 `Server.game_end`（用 `self.games[game_id]` 取两个座位的名字，取了两次）；`Server.remove_player_timeout` → `Game.remove_player` → `force_end(rmv=True)` → `Server.remove_game`。
- 规则：—（联机服务器）。
- 影响：联机模式，对局结束和客户端断开几乎同时的时候。人操作时很少碰得到：窗口收到结束的消息再关，中间隔着会话记战绩的那几毫秒；紧接着断开的脚本客户端碰得到。对局已经打完，只是这一局的战绩少记了一个座位的。
- 建议：对局从服务器上拿掉之前，把两个座位的名字留下来给 `game_end` 用（记在座位的记录里，或者 `game_end` 一次取好两个名字）；也可以让会话先记完战绩再拿掉对局。配一条经真服务器的用例：认输之后双方立刻断开，Redis 里两个座位的胜负、场次和战报都在，会话的线程没有异常。
- 验证：2026-12-10 16:02 停 4g 验收用的服务器（#89 的提交 `98620a7`）时，它的日志末尾有这条回溯（`~/workspace/pbe_stage4g/scratch/serve-online.log`）：第 8 局 `v-b` 认输以后，脚本客户端随即断开，日志里先出现 `remove game: 8`，接着是会话线程的 `KeyError: 8`。按代码读，`end` 是在拿掉对局之前发出的，双方都被告知了对局结束。没有另外复现。
- 级别：P2。
- 来源：#82（重构阶段 4d）起对局由会话收尾时记战绩，拿掉对局的是另一条线程。2026-12-10 做重构阶段 4g（#89）的验收时见到；记于 PR #92，没有修：不在那一个修复的范围里，修不修等用户的话。

### 168. 联机：等断开的座位回来的时候，服务器每秒在控制台上打一行 `wait reconnect`

- 症状：联机的客户端断开以后，服务器在两分钟里等它回来。这期间每秒在控制台上打一行 `<名字>  wait reconnect`，一个座位一次最多 120 行；开始等之前还打一行座位当时的状态（一个数字，没有说明）。
- 位置：`main/server.py` 的 `Server.remove_player_timeout`。
- 规则：—。
- 影响：只在控制台的输出上，对局不受影响。服务器的日志因此变得很长：4g 验收那一份（`~/workspace/pbe_stage4g/scratch/serve-online.log`，2,026 行）里这类行有 906 行。
- 建议：开始等和放弃的时候各打一行；或者一分钟打一行。同一处的 `start remove`、`connect`、`read client` 也都是每一次都打，可以一起看。
- 验证：2026-12-10 读代码；行数是那一天的服务器日志里数出来的。
- 级别：P3。
- 来源：历史遗留（联机协议第 1 版的时候就在）。2026-12-10 做 4g（#89）的验收时见到；记于 PR #92，没有修。

### 169. 联机：每次登录，服务器在控制台上打印口令的散列值

- 症状：每个客户端登录时，服务器在控制台上打一行 `[Redis]Find{'win': …, 'pwd': '<散列>', 'total': …}`：Redis 里存着的口令散列值进了日志。散列不是口令本身，但拿到它的人可以拿去离线地猜口令，所以它不该写进任何日志。第 73 条原来有"打印口令"的一点，#89 改掉了的是登录帧（明文的口令）不再打印；这一行是另一处。
- 位置：`main/server.py` 的 `Server.get_redis_user`（`print(f'[Redis]Find{user_data}')`）。
- 规则：—。
- 影响：联机模式；看得到服务器的控制台或者它的日志的人。
- 建议：去掉这一行，或者只打字段的名字。配一条用例：登录以后控制台的输出里有用户名，没有 `'pwd'`（`tests/test_server_session.py` 里查口令不在打印里的那一条，现在查的是明文的口令，可以一并查散列）。
- 验证：2026-12-10 4g 验收服务器的日志里，已有账号的每次登录都有一行（那一份日志里 22 行）。这一份日志的权限是 600，读它的时候把散列值遮掉了。
- 级别：P2。
- 来源：历史遗留。2026-12-10 给 4g（#89）的验收开服务器时见到，当时问过用户记不记，没有等到回答；按规矩在这一轮结束前记下（PR #92）。没有修。

### 170. 联机：回到已结束的对局的页面，在网关说出这是哪一局之前点的重赛被丢掉

- 症状：页面刷新着回到一局已经结束的对局时，网关先把服务器留给它这一座位的帧补给它（对局的结束就在其中），最后一帧 `resume` 才说出这是哪一局。页面在这两者之间——已经被告知对局结束了、网关还不知道对局号——发来的 `rematch`，网关不出声地丢掉，之后也不补：那一下重赛没有反应。两个时刻之间只隔网关读下一段数据的那一点时间，人手点不了这么快，实际使用中见不到；脚本客户端碰得到。`tests/test_web_server.py` 的 `GameServerTests.test_a_page_that_comes_back_after_its_battle_ended` 在页面收到结束的消息后立刻发重赛，机器很忙的时候（全套测试里：那一遍开始时负载 440，之前一小时在 440 到 1000 之间）网关偶尔还没处理到 `resume`，这一条就等满 15 秒失败。
- 位置：`main/web_server.py` 的 `OnlineLink._rematch`（`self.protocol.game is None` 时直接返回，什么都不留）。同一个窗口里的认输是留下、等对局号知道了再转的（`_surrender` 和 `_deal` 末尾的 `_gave_up`，#89 改的）；重赛没有照着做。
- 规则：—（联机的网关）。
- 影响：联机模式；刷新回到已结束的对局之后紧接着的重赛，而且只在服务器补发的数据被分先后读到的时候。
- 连带：上面那一条用例在很忙的机器上不稳定，靠全套当门禁的批次会再碰到。
- 建议：`_rematch` 照 `_surrender` 的做法——不知道对局号的时候先记下（队伍也记下），`_deal` 处理完一批帧、对局号知道之后再发；配一条用例，照 `test_a_surrender_asked_for_before_the_battle_is_named_is_kept` 的样子（先给一帧 `end`，页面发 `rematch`，等网关处理完，再给 `resume`，替身的游戏服务器应当收到那一帧重赛）。`test_what_the_page_sends_on` 里"还没被告知对局时发的重赛到不了服务器"那一段要跟着定：刚登录、还没入座的页面发的重赛，是留着等入座之后发（服务器对没结束的对局本来就忽略重赛），还是照旧丢。
- 验证：读代码，并且跑出来了。同一个探针（仓库外的脚本，用的是这个模块里 `OnlineGatewayTests` 的替身游戏服务器）在干净的 `master` `8395a20` 上和带着 PR #92 的树上各跑一遍（2026-12-10 21:35、21:36）：页面登录以后，替身服务器发一帧 `end`（页面收到 `action_required` 是 3 的消息），页面发 `{'kind': 'rematch', 'team': 'RANDOM'}`，过半秒再发 `resume`——替身服务器收到的帧里没有重赛；同一个窗口里发的认输收到了，`resume` 之后才发的重赛也收到了。全套里失败的那一次是 2026-12-10 21:00 起在带着 PR #92 的树上跑的那一遍（`evidence/tests/suite-fix90-final.log`，在仓库外）；那一条用例单独跑 15 遍、它的类跑 2 遍都过。
- 级别：P2（局部缺陷；它让一条全套用例在很忙的机器上不稳定）。
- 来源：历史遗留（网页客户端的网关起就这样，#89 给认输补了这一处，重赛没有跟）。2026-12-10 做 PR #92 的门禁时见到；记于 PR #92，没有修：不在那一个修复的范围里，修不修等用户的话。

### 171. `tools/ui_dump.py` 的 `cmd_run` 导入了 `tempfile` 而没有用到

- 症状：ruff 报一条 `F401`：`tools/ui_dump.py` 里 `cmd_run` 开头的 `import tempfile` 没有用到。用到 `tempfile` 的是 `cmd_qt`，它自己另有一行导入。运行没有任何影响。
- 位置：`tools/ui_dump.py` 的 `cmd_run`。
- 规则：—（工具）。
- 影响：多一行没有用的导入。仓库没有配置 ruff，没有哪个门禁会因此变红。
- 建议：删掉这一行。
- 验证：`ruff check --no-cache --isolated --select E4,E7,E9,F tools/ui_dump.py`：`master` `8505f45` 的文件和带着这一批（4h）改动的文件各跑一遍（2026-12-11），都是这一条，位置一样。
- 级别：P3。
- 来源：阶段 4 的 4a（`07a424a`，2026-12-08）把这个工具收进仓库时就有。2026-12-11 做阶段 4 的 4h、交文档前对改动过的文件跑 ruff 时见到，不在这一批的范围里，没有修。

### 172. 登录对话框的辅助函数在定时器的槽里断言：对话框没有来的时候进程中止，其余用例的汇总也没了（已知的诱因 #99 修了）

- 症状：`tests/test_ui_lobby.py`、`tests/test_web_client_js.py` 偶发不是某一局失败，而是整个进程中止（退出码 134）：先是一个 `F`，紧跟 `AssertionError: None is not an instance of <class 'main.login_diag.LoginDialog'>`，栈在登记给 `QTimer.singleShot(0, …)` 的 `typed_in`。见过的都在 2026-12-11：02:19:54 一次（阶段 4 的 4h 第一次验证，中止在 `OnTheServerTests.test_the_password_is_in_no_print_of_the_client`，那时同一个进程里已经跑过 487 个用例，后面还有 69 个没有跑）；16:54 一次（#99 的门禁第一次跑全套）和 17:05 前后几次（把界面和网页的 13 个模块按全套的次序单跑），都中止在 `tests/test_web_client_js.py` 的 `LobbyTests.test_the_status_bar_s_facts_and_why_a_start_failed`。unittest 的汇总都没有打出来。
- 诱因（2026-12-11 做 #99 时查出来的）：`tests/test_ui_fx.py` 的 `WindowTests.test_a_whole_battle_against_the_computer_is_shown_line_for_line`（#59 写的）给自己的 `APP.exec_()` 留了一个兜底的 `QTimer.singleShot(140000, APP.quit)`，对局早些结束以后没有撤掉。它在那条用例里起跑以后第 140 秒触发，退掉的是那一刻正在跑的事件循环：正赶上某个测试打开的登录对话框的 `exec_()`——对话框还开着，`exec_()` 就返回了 0（跟踪：`open_online` 一进 `exec_()` 就出来，`launch_state` 回到 `idle`），那一条用例断言失败（那个 `F`）；辅助函数的 0 毫秒定时器留到了后面的事件循环里，在没有模态对话框的时候断言失败，进程中止。所以那一秒前后有没有事件循环在跑决定了出不出现：全套里出了；按全套的次序单跑 13 个模块，跑 171 到 210 秒的五次都中止，跑 125 秒的一次没有；只跑其中一半（35 到 70 秒）的三次都没有。
- 已经修的：那个兜底的定时器改成有名字的 `QTimer`，用例的 `finally` 里停掉（#99；原第 134 条记的就是这个定时器，那一条删掉了）。修完按全套的次序从 `tests.test_play` 单跑到最后一个模块（38 个模块，远超过那条用例之后的第 140 秒）：`Ran 1058 tests in 691.645s`，没有中止；失败的 2 条都在 `tests/test_web_server.py`，是机器很忙时的两条（第 194 条），单独跑都通过。
- 还留着的：四处辅助函数照旧在槽里断言——`tests/test_ui_lobby.py` 的 `OnlineTests.login_as`、`cancelled`（这一处是 `QApplication.activeModalWidget().reject()`，没有对话框时是 `AttributeError`）、`OnTheServerTests.go_online`，`tests/test_web_client_js.py` 的 `LobbyTests.login`。PyQt 5.5 起，槽里没有接住的异常在打印以后跟一个 `qFatal`，进程中止。对话框因为别的原因没有来的时候，中止照旧会发生，只是现在没有已知的诱因了。
- 规则：—（测试的写法）。
- 影响：已知的诱因修了；写法上的隐患还在：一旦出现，其余用例的结果跟着丢，靠全套当门禁的批次会因此多跑一轮。真实的使用不受影响。和第 164 条是同一个机制（槽里的异常结束进程），不是同一处。
- 建议：槽里不断言：把找到的对话框记下来（没有就记 `None`，什么都不做），点过开始以后在测试里断言，并把对话框为什么没有来说出来（`lobby.launch_state`、`lobby.btn_start.isEnabled()`、`chips(lobby)`）。四处照着改。改完把 `tests.test_ui_lobby`、`tests/test_web_client_js` 连着多跑几遍，机器忙的时候也跑。
- 验证：02:19 那一次是阶段 4 的 4h 第一次验证的日志（那一轮记录里的 `evidence/tests/t1.log`）；16:54 那一次是 #99 门禁的 `suite.log`；单跑的几次，和一个把 `LobbyWindow._start`、`open_online`、`LoginDialog.exec_` 跟踪到文件里的脚本（仓库外，#99 那一轮的记录里）。修之前复现是偶发的（取决于那一秒有没有事件循环在跑）。
- 级别：P3（已知的诱因修了；剩下的是测试写法上的隐患，不影响对局；原来是 P2）。
- 来源：历史遗留（辅助函数是 #56 写的，写法一直这样，#89 改过其中一行；兜底的定时器是 #59 写的）。2026-12-11 做阶段 4 的 4h 的第一次验证时见到，记在这一条；同一天在 #99 的门禁里又出现，查出诱因。

### 188. 带句点、撇号、冒号或 é 的物种建不出宝可梦：Mr. Mime、Farfetch'd、Mime Jr.、Type: Null 这些进不了队伍

- 症状：队伍文本里有一只是 Mr. Mime、Farfetch'd、Mime Jr.、Flabébé、Type: Null（或者 Zygarde-10%、Oricorio-Pa'u）的，这一只建不出来，整份队伍读不进来，报的是 “构建宝可梦失败: 'mime'” 这样一句。预置队伍里没有这些物种；自己组的队伍会踩到。
- 位置：两处。队伍解析里物种的名字只认字母、空格和连字符（`lib/read_team.py:37` 的 `(?P<Name>[a-zA-Z\s\-]+)`），带句点、撇号、冒号或 é 的名字读出来是残缺的；引擎给物种取键的规则也只去空格和连字符（`main/pokemon.py:66`），照它取不到的图鉴条目有 13 个：farfetchd、farfetchdgalar、mrmime、mrmimegalar、mimejr、flabebe、zygarde10、oricoriopau、typenull、sirfetchd、mrrime、missingno、pokestarufo2。`lib/functions.py:137` 的 `pkm_to_key` 多去一个弯引号，是小头像用的。
- 规则：这些都是合法的物种名，照写就该建得出来。
- 影响：自己组队用到这 13 个名字里任何一个的对局；报错的那一句看不出是名字的问题。第七世代里在用的有 Farfetch'd、Mr. Mime、Mime Jr.、Flabébé、Type: Null、Zygarde-10%、Oricorio-Pa'u。
- 连带：第 99 条（同样几个名字取不到小头像）。
- 建议：队伍解析的 `Name` 放行句点、撇号、冒号和字母上的符号；取键的规则和图鉴的键对齐；加一条用例把这 13 个名字逐个建一遍。
- 验证：2026-12-11 在 `2475423` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行（拿引擎自己的测试辅助函数搭一局，随机数钉在 0.5；引擎自己会往标准输出打几行调试信息）。打出的最后一行是：

  ```python
  from tests.test_engine_mold_breaker import FODDER, _battle, _mon, _team
  seen = []
  for name, ability in (('Mr. Mime', 'Filter'), ("Farfetch'd", 'Keen Eye'), ('Mime Jr.', 'Filter'),
                        ('Type: Null', 'Battle Armor'), ('Starmie', 'Natural Cure')):
      try:
          _battle(_mon(name, None, ability, ['Splash', 'Tackle', 'Bubble', 'Growl']), _team(FODDER))
          seen.append((name, 'built'))
      except Exception as exc:                 # the team reader's own error: the team cannot be read
          seen.append((name, str(exc)[:22]))
  print(seen)
  ```

  ```
  [('Mr. Mime', "构建宝可梦失败: 'mime'"), ("Farfetch'd", "构建宝可梦失败: 'd'"), ('Mime Jr.', "构建宝可梦失败: 'NoneType' ob"), ('Type: Null', "构建宝可梦失败: 'null'"), ('Starmie', 'built')]
  ```

  前四个是建不出来的（报的是读队伍时的错），最后一个是对照。
- 级别：P2（自己组队会踩到，报错也看不出原因；预置队伍碰不到）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 193. 验收文档两处过时：已修的第 2 条还写成已知的崩溃，“四个对局驱动”还在

- 症状：`docs/agent_docs/ACCEPTANCE.md` 把待修第 2 条（混乱自击的崩溃，#17 已经修了）还写成“已知的引擎崩溃”；还写着“四个对局驱动之间保持一致”——线程版（4e）和策略 AI 的模拟层（PR #63）都删了，现在只有 `BattleEnv` 和会话两个。
- 位置：`docs/agent_docs/ACCEPTANCE.md:127`、`docs/agent_docs/ACCEPTANCE.md:73`。
- 规则：—（文档）。
- 影响：照着文档验收的人会去找不存在的崩溃和不存在的驱动。
- 连带：第 119 条（同一份文档的另一处）。
- 建议：两句改掉。
- 验证：2026-12-11 在 `2475423` 上读代码，并从仓库根目录运行：

  ```bash
  grep -n -F "（第 2 条）" docs/agent_docs/ACCEPTANCE.md
  ```

  打出：

  ```
  127:- 已知问题会让固定的一些局每次都一样地出问题：随机对局里偶尔有引擎自己崩溃（第 2 条）。基线和改动后都一样，就不算差异。
  ```

  ```bash
  grep -n -F "四个对局驱动" docs/agent_docs/ACCEPTANCE.md
  ```

  打出：

  ```
  73:- **等价证据**：第 5 节的全部。引擎的语料加大，另外比 AI 的决策和评分，四个对局驱动之间保持一致。
  ```

  （两处都还在。）
- 级别：P3（文档）。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的方案、通读规则代码时见到（`docs/plans/STAGE5_RULES.md` 第 2 节），回代码核对并照下面“验证”里的命令跑过，不在那一轮的范围里（只写文档），没有修。

### 194. 网页服务器的两条用例机器很忙时偶发失败：一条等着收一帧等了 10 秒，一条数队列里的消息时早了一步

- 症状：`tests/test_web_server.py` 的 `OnlineGatewayTests.test_what_the_page_is_told_of_a_state_a_window_can_show_and_of_one_it_cannot`（`client.recv(10)` 等不到那一帧，得到 `None`）和 `ThePageIsPlayedItsBattle.test_the_engine_goes_ahead_the_page_s_answer_counts_from_the_ask_sent_to_it_and_a_give_up_shows_all_at_once`（等到对局问首发的时候，播放队列里等着的是 3 条，期望 4 条）。2026-12-11 做 #99 时按全套的次序从 `tests.test_play` 单跑到最后一个模块（38 个模块，`Ran 1058 tests in 691.645s`），机器的负载在 375 到 514 之间，失败的只有这两条；之后这两条单独跑 3 次都通过（每次不到 1 秒）。
- 位置：第一条在 `client.recv(10)` 这一步，等的是网关替页面算出视图模型的那一帧。第二条在 `_until(… pending(session, 'lead'))` 之后的那一句断言：对局的线程走到“问首发”和第 4 条消息进队列不是同一步，测试在两者之间看了一眼。
- 规则：—（测试的写法）。
- 影响：机器很忙时全套偶发失败，重跑就好；程序本身不受影响（第二条差的是测试看的时刻；这以后断言的是放进队列的全部消息）。和第 170 条（机器很忙时偶发的另一条网页用例）是不是同一个原因，没有查。
- 建议：第一条把等待放长，或者改成等到那一帧为止；第二条在断言以前等到队列里的条数不再变（`_until(lambda: one._play.waiting == 4)`）。
- 验证：上面那一次单跑的日志（仓库外，#99 那一轮的记录里）；单独跑复现不了。2026-12-12 做对战窗口改版（PR 编号见更新日志）时第一条又失败一回：页面、窗口等七个界面模块一起跑的那一遍，机器的负载在 540 上下；这一类单独跑三遍、第三轮和最终的全套（1873 条，`OK`）里都过，日志在那一轮的材料里。
- 级别：P3（机器很忙时测试不稳，不影响对局）。
- 来源：历史遗留（两条分别是阶段 4 的 4h 和 4j 写的，#93、#96）。2026-12-11 做 #99 时见到，不在那一个 PR 的范围里，没有修。


### 198. 一只宝可梦写了五个招式：多出来的那几行悄悄丢掉，检查说合法，打的时候只有前四个

- 症状：队伍文本里一只宝可梦下面写了五个招式（Showdown 导出不会这样，自己粘贴、编辑时会），读进来只有前四个，没有任何提示；对战设置里的队伍检查答 `valid`、`issues` 为空；对局里这只宝可梦只有前四个招式。写六个也一样。少于四个是拦住的（"Hawlucha 没有读到 4 个招式（读到 3 个）…"）。
- 位置：`lib/read_team.py:34–52` 的 `_team_regex` 只认四行招式（`Move1`–`Move4`）；`lib/read_team.py:259–276` 的 `_parse_set` 数读到几个，少于四个报 `TeamParseError`，多于四个不看；`main/team_preview.py:94` 的 `check_team` 只把读到的错误列出来。
- 规则：—（接口）。
- 影响：预置队伍 500 套的 3000 只都是四个招式，碰不到；自己写的队伍会带着少掉的招式进对局，而且检查不提醒。
- 连带：没有。
- 建议：`_parse_set` 数这一段里以 `- ` 开头的行，多于四个也报错；队伍检查就跟着拦住。
- 验证：2026-12-11 在 `12817b3` 上跑过。从仓库根目录、用项目的 Python 3.12 运行下面几行。

  这一段没有打对局，引擎不往标准输出打调试信息。前两行：多写的招式行没有读进来，检查照样说合法。第三行是对照：少于四个招式是拦住的。

  ```python
  from lib.read_team import list_preset_team_ids, preset_team_path
  from main.team_preview import check_team
  head = open(preset_team_path(list_preset_team_ids()[0]), encoding='utf-8').read()      # preset 1
  lead = head.split('\n\n')[0]                                                           # the set of its lead
  written = [line for line in lead.split('\n') if line.startswith('- ')]                  # the move lines it has
  rest = [line for line in lead.split('\n') if not line.startswith('- ')]
  out = []
  for move_lines in (written + ['- Celebrate'], written + ['- Celebrate', '- Hold Hands'], written[:3]):
      text = head.replace(lead, '\n'.join(rest + move_lines), 1)
      checked = check_team(text)
      out.append('%d move lines: built with %s, check %s %s' % (
          len(move_lines), checked.sets[0][0].moves if checked.sets[0][0] else None, checked.status,
          [issue.message for issue in checked.issues]))
  print('\n'.join(out))
  ```

  打出的最后 3 行是：

  ```
  5 move lines: built with ['Acrobatics', 'High Jump Kick', 'Swords Dance', 'Substitute'], check valid []
  6 move lines: built with ['Acrobatics', 'High Jump Kick', 'Swords Dance', 'Substitute'], check valid []
  3 move lines: built with None, check invalid ['Hawlucha 没有读到 4 个招式（读到 3 个）: 引擎按 4 个招式槽运作，每只宝可梦都要写满']
  ```

- 级别：P3。
- 来源：历史遗留。2026-12-11 做架构重构阶段 5 的第一批（护栏和规则语料，`docs/plans/STAGE5_RULES.md` 第 5a 节）、给规则语料配队伍时见到（给一只宝可梦写了六个招式，被悄悄截成四个），回代码核对并照下面“验证”里的命令跑过，不在那一批的范围里，没有修。


### 200. 网页服务器的又一条用例偶发失败：替电脑抽队伍的替身装在开局之后，抽得快的时候一次也没记到

- 症状：`tests/test_web_server.py` 的 `PveChannelTests.test_the_battle_is_of_the_tier_the_dialog_chose` 偶发失败，失败在这句：`[call[1].get('tier') for call in computer_draw.call_args_list]` 期望 `['uu']`，实际是 `[]`——电脑一方抽队伍时调的那一次 `read_team`，替身没有记到。同一用例的前一句（对局的分级和两个座位的分级都是 `uu`）是对的。2026-12-12 做对战窗口改版那一轮（PR 编号见更新日志）跑 `tests.test_web_server` 时遇到一次，紧接着把同一批用例重跑一遍就通过了。
- 位置：这一条用例的开头。`client.send({'kind': 'start', …})` 写在 `with … patch.object(player_mod, 'read_team', wraps=…)` 的前面：对局由会话的线程打，收到 `start` 就开局、当场替电脑的座位抽队伍；这一步赶在下一行的替身装上之前做完，替身就什么也没记到。同一用例的后半段（预置队伍定分级的那一段）是同一个写法。
- 规则：—（测试的写法）。
- 影响：只是测试不稳，重跑就好；对局的分级是对的。和第 170、194 条不是一回事：那两条是机器很忙时等得不够久，这一条是对局开始得比替身装上还快。
- 建议：把 `client.send(…start…)` 挪进 `with` 的里面，先装替身再开局（两处）。
- 验证：那一次的输出没有留档（打在终端上，失败的两行就是上面引的那句和 `Lists differ: [] != ['uu']`）；单独重跑复现不了。
- 级别：P3（测试不稳，不影响对局）。
- 来源：历史遗留（这条用例是重构阶段 4h 写的，#93）。2026-12-12 做对战窗口改版时见到，不在那一个 PR 的范围里，没有修。

### 201. `ai/arena.py`：一侧的玩家建不出来时，汇总自己崩了（`KeyError: 'crashed_pid'`），本该列出的 `setup-error` 看不到

- 症状：给竞技场一个造不出来的座位（比如不设 `POKE_RL_MODEL` 就用 `ai.neural.player:NetPlayer`），一局也没有打，末尾本该列出的 `setup-error: …` 没有打出来，汇总自己崩在 `KeyError: 'crashed_pid'`，后面的战绩和用时也没有打。
- 位置：`ai/arena.py` 的 `play_one`：`load_player` 抛异常时返回的那一份结果没有 `aborted_by`、`crashed_pid`、`names` 三个键（打完的那一份有，`ai/league.py` 的 `_unfinished` 也有）；`main` 列没打完的对局时读 `r['crashed_pid']` 和 `r['aborted_by']`。
- 影响：只影响基准工具的出错路径（座位写错、检查点路径不对、预置队伍读不出来）。游戏不受影响。
- 验证：从仓库根目录运行 `python ai/arena.py --a ai.neural.player:NetPlayer --b RandomPlayer --games 4 --workers 4`（不设 `POKE_RL_MODEL`）：每一局都是 `setup-error: NetPlayer needs a checkpoint: give one or set POKE_RL_MODEL`，随后是上面的 `KeyError`。
- 级别：P3。
- 来源：历史遗留（汇总里的 `crashed_pid` 是 2026-11-28 加的，设置出错时返回的那一份结果没有跟上）。2026-12-12 给模型库加第 6 步的网络（#0）时试跑冒烟见到，回代码核对并照上面的命令跑过；不在那一条的范围里，没有修。
