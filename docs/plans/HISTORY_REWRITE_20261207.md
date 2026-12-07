# 历史重写：#6 挪走的素材从全部历史里拿掉（2026-12-07）

> 状态：已做，留作记录  ·  `master` 重写前是 `73f43a6`（167 个提交），重写后是 `2ba4e0e`（165 个）  ·  更新：2026-12-07

## 为什么

PR #6（`split-assets`）把精灵图 `resource/pkm`、背景 `resource/bg.png` 和 `resource/icon.zip` 挪进了素材子模块 [`PBE_assets`](https://github.com/Rinascere0/PBE_assets)（仓库里的 `resource/assets`）。它们只是从那以后的提交里不见了，更早的提交还带着：2,322 个对象、160 MiB 上下，谁克隆一次都要把它们全部下载。用户要的是克隆变小。

## 做了什么

工具是 git-filter-repo 2.47.0，在一个只装着远端当时两个引用（`master` 和标签 `0.1`）的克隆上跑：

```bash
git-filter-repo --invert-paths --path resource/pkm --path resource/bg.png --path resource/icon.zip
```

当时没有开着的 PR。推送是一条命令：`master` 和标签一起（`--atomic`），各带一个旧值的租约（`--force-with-lease=<引用>:<旧值>``），远端和做重写的时候不完全一样就整条不推。

推送之前核对了一遍（脚本逐个提交比），推送之后对从 GitHub 重新克隆的又看了一遍：

- 保留下来的每一个提交，树等于原来的树去掉那三条路径，父提交一一对应，作者、提交人、日期和提交说明的文字不变；那三条路径下的对象一个不剩。
- `master` 末梢的树和重写前是同一个（树的编号相同），715 个文件一个不差。
- 从 GitHub 重新克隆：包 7.3 MiB（重写前约 162 MiB），165 个提交，`resource/` 下只有 `assets` 和 `avatar.png`。

## 什么变了

- **提交号全变。** 167 个提交变 165 个：`a3e4cf1`（add resource）和 `d356ad6`（fixed pkm gif fixed switch on effect）只动这些文件，重写后是空的，没有了。其余每一个都有新号，对照表在文末；技术基线 `ce71285` 是 `9bd1b52`，重写前 `master` 的末梢 `73f43a6` 是 `2ba4e0e`。
- **提交说明里引用的提交号**由工具一并换成了新的（22 条提交说明）。
- **签名没有了。** 原来 69 个提交带签名（在网页上合并出来的 squash 提交），重写之后的都不带；此后新合并的照旧带。
- **标签 `0.1`**：`56113a0` → `35ffbd6`，同一个内容减去那三条路径。发布页 "PokeBattle 0.1" 和它的附件 `PokeBattle.exe` 不受影响；GitHub 给这个标签自动打的源码包不再带那 2,286 个文件（那个版本的树里有它们）。
- **文档和测试的说明文字**里引用 `master` 上提交号的地方改成了新号（PR #73：17 个文件、304 处、63 个提交）。

没有变的：

- 各 PR 分支自己的提交（合并之前的末梢，比如 #70 的 `5ab05a8`）不在 `master` 上，没有重写，照旧是原来的号。GitHub 在每个 PR 的 ref（`refs/pull/N/head`）下留着它们，PR 页面的文件清单照常能看；克隆里从来没有过它们。要在克隆里看，得单独去取（`git fetch origin refs/pull/70/head`），而取一个末梢会把它脚下的旧历史连同那些文件一起取回来，所以一般不要取。
- 已合并的 PR 页面写的合并提交还是重写前的号（#72 是 `73f43a6`）。GitHub 留着这些提交，按号还打得开；新的克隆里没有它们，对号查文末的表（`73f43a6` → `2ba4e0e`）。

## GitHub 那边

克隆不再下载那些文件，但 GitHub 自己的占用没有降（接口报的仓库大小重写前后都是约 165 MiB）：70 个 PR 的 ref 牵着旧提交，而 GitHub 支持只帮着清理敏感数据，不清理素材。要连 GitHub 上也清掉只有新建仓库一条路，PR 和 issue 的编号要从头来，文档里按编号写的记录就对不上了，所以没有这样做。

## 手里的旧号、旧的克隆怎么办

- 旧提交号对新提交号：查文末的表（两边 7 位的号都没有重名的）。
- 重写之前克隆的仓库：重新克隆最省事。要留着，就先取回新的历史和标签，再把自己的分支挪到新的 `master` 上（rebase，或者把自己的提交 cherry-pick 过去）：

  ```bash
  git fetch origin +refs/heads/master:refs/remotes/origin/master +refs/tags/0.1:refs/tags/0.1
  git rebase --onto origin/master <旧 master 上分支的起点> <分支>
  ```

  **不要把旧历史上的分支合并回 `master`**：合并一次，旧历史就整段回来了。

## 对照表

按时间，最早的在前。提交说明只留开头，完整的在 `git log` 里。

| 旧 | 新 | 日期 | 提交 |
|---|---|---|---|
| `2d5998b` | `a57eb6b` | 2022-05-01 | Initial commit（提交） |
| `cecccea` | `7a6bec5` | 2022-05-01 | commit（提交） |
| `8ea6b3c` | `bc44447` | 2022-05-01 | readme（提交） |
| `1c4260a` | `dda56e9` | 2022-05-01 | readme（提交） |
| `b3afbac` | `15aede1` | 2022-05-01 | readme（提交） |
| `c994066` | `c0ad42b` | 2022-05-01 | readme（提交） |
| `48a938a` | `273e92d` | 2022-05-01 | 5.1 update（提交） |
| `82ec488` | `7a640fe` | 2022-05-02 | 5.2 update（提交） |
| `ce11f6e` | `a15862a` | 2022-05-03 | 5.3 update（提交） |
| `5eab27a` | `885e280` | 2022-05-03 | 5.3 update（提交） |
| `c5fb412` | `db3e066` | 2022-05-03 | 5.3 update（提交） |
| `8e2e473` | `2735199` | 2022-05-04 | 5.3 update（提交） |
| `917a079` | `b034111` | 2022-05-04 | 5.4 update（提交） |
| `d880ef3` | `570e19a` | 2022-05-04 | 5.4 update（提交） |
| `0480232` | `b583985` | 2022-05-06 | 5.4 update（提交） |
| `95b58b8` | `19448c7` | 2022-05-06 | 5.4 update（提交） |
| `6b8e2ec` | `437cdc6` | 2022-05-06 | 5.4 update（提交） |
| `03424d3` | `c1358a9` | 2022-05-06 | 5.4 update（提交） |
| `1c1ffa5` | `4261671` | 2022-05-06 | 5.4 update（提交） |
| `cbe1d88` | `1b36165` | 2022-05-07 | 5.4 update（提交） |
| `64b3b52` | `0456437` | 2022-05-07 | 5.7 update（提交） |
| `bf66692` | `22a5d33` | 2022-05-08 | 5.7 update（提交） |
| `509a823` | `34d41f8` | 2022-05-08 | 5.7 update（提交） |
| `3cd1503` | `1ad72b6` | 2022-05-09 | 5.7 update（提交） |
| `6f34753` | `72a502c` | 2022-05-10 | 5.10 update（提交） |
| `c3ea567` | `343edbc` | 2022-05-10 | 5.10 update（提交） |
| `39f7795` | `491f435` | 2022-05-11 | 5.10 update（提交） |
| `5def6a5` | `512d9b0` | 2022-05-11 | 5.11 update（提交） |
| `8b7772e` | `d08e76e` | 2022-05-11 | 5.11 update（提交） |
| `6ef8353` | `7fb6963` | 2022-05-11 | 5.11 update（提交） |
| `630937e` | `828617e` | 2022-05-11 | 5.11 update（提交） |
| `f62de4e` | `13fc65f` | 2022-05-12 | 5.11 update（提交） |
| `61f6a4f` | `2549b5c` | 2022-05-13 | 5.11 update（提交） |
| `6a3801e` | `6aa1d92` | 2022-05-14 | 5.11 update（提交） |
| `098d418` | `9a8d8f3` | 2022-05-14 | 5.14 update gui（提交） |
| `f101f51` | `c454834` | 2022-05-15 | 5.15 update ui（提交） |
| `6417686` | `79c80d4` | 2022-05-15 | 5.15 update ui（提交） |
| `6267e2a` | `bda90be` | 2022-05-16 | Update README.md（提交） |
| `065eab3` | `eaa8459` | 2022-05-16 | 5.15 update ui（提交） |
| `ac351db` | `b71560a` | 2022-05-16 | Merge remote-tracking branch 'origin/GUI' into G…（提交） |
| `47953a2` | `991e624` | 2022-05-16 | 5.15 update ui（提交） |
| `3a882e3` | `5aa4ddc` | 2022-05-16 | 5.15 update ui（提交） |
| `2cdb8cf` | `0fc3be8` | 2022-05-16 | 5.15 update ui（提交） |
| `9ed83c4` | `f0087d0` | 2022-05-16 | 5.15 update ui（提交） |
| `00b543e` | `3338caa` | 2022-05-16 | 5.16 fix z-move enable according type（提交） |
| `a7ab19c` | `d64298b` | 2022-05-17 | 5.17 strategy-ai（提交） |
| `0c23c96` | `ebcde93` | 2022-05-17 | 5.17 substitute img（提交） |
| `ab9fdde` | `0667f82` | 2022-06-11 | 6.11 demo ai（提交） |
| `f003c65` | `1a692e4` | 2022-07-21 | fixed pkm gif fixed switch on effect（提交） |
| `d356ad6` | 没有了（只动这些文件的提交，重写后是空的） | 2022-07-21 | fixed pkm gif fixed switch on effect（提交） |
| `c46f375` | `b19c0c5` | 2022-07-21 | fixed pkm gif fixed switch on effect（提交） |
| `abe625f` | `16ba49b` | 2022-07-22 | added display latency（提交） |
| `8de09e6` | `45e7e95` | 2022-07-23 | added colorful displlay fixed intimidate substit…（提交） |
| `bfc3257` | `7b10a23` | 2022-07-23 | fixed ivs（提交） |
| `97304b8` | `a7cf0cc` | 2022-07-23 | new launcher（提交） |
| `becec28` | `afc4fe0` | 2022-07-23 | new launcher（提交） |
| `449c3be` | `1180a24` | 2022-07-23 | hp margin（提交） |
| `405997a` | `4df8d49` | 2022-07-25 | fixed off field skill(fly) added icon（提交） |
| `ee2fad0` | `3dc54be` | 2022-09-15 | added life orb recoil added min damage/heal valu…（提交） |
| `8b8a992` | `780bbdc` | 2023-06-04 | added life orb recoil added min damage/heal valu…（提交） |
| `bd49faf` | `5b668ff` | 2025-06-02 | split to client(include client_ui and client) an…（提交） |
| `3e4c624` | `341ed4e` | 2025-06-05 | (new branch online)Built server and client for o…（提交） |
| `1a76161` | `c87e5f0` | 2025-06-06 | multi games（提交） |
| `780960d` | `b4c6284` | 2025-06-07 | enable online battle（提交） |
| `6f74da1` | `62d5b69` | 2025-06-07 | enable reconnect（提交） |
| `de1d885` | `c57d8c3` | 2025-06-07 | fixed hp status update wrongly delay（提交） |
| `8bde6fb` | `fe14bf1` | 2025-06-08 | removed numpy fixed weather reset bug fixed end…（提交） |
| `21792b0` | `68f0c77` | 2025-06-09 | modify path can make exe add encore but TODO（提交） |
| `a0779cd` | `2505cbf` | 2025-06-10 | enable login（提交） |
| `d90e7b4` | `3e6b2f8` | 2025-06-10 | enable login（提交） |
| `56113a0` | `35ffbd6` | 2025-06-10 | Merge remote-tracking branch 'origin/online' int…（提交） |
| `f55ea33` | `454b38a` | 2025-06-11 | enable redis store userinfo and log TO FIX: 1. S…（提交） |
| `8e4024d` | `e212b88` | 2025-06-11 | enable redis store userinfo and log TO FIX: 1. S…（提交） |
| `388395a` | `151861d` | 2025-06-11 | Merge remote-tracking branch 'origin/online' int…（提交） |
| `b029627` | `eeade11` | 2026-01-25 | fix alpha player division 0（提交） |
| `653e8a4` | `48e7fe7` | 2026-01-25 | fix issue #1（提交） |
| `331a9a6` | `8e2372b` | 2026-04-05 | vibe hp bar（提交） |
| `402d222` | `0779f2a` | 2026-04-05 | add team set（提交） |
| `10d1164` | `21dee6d` | 2026-04-05 | surrender（提交） |
| `1e0a583` | `397ef2b` | 2026-04-05 | cool ui（提交） |
| `5e67100` | `1212d72` | 2026-04-06 | gui fix（提交） |
| `07836bf` | `658c2ca` | 2026-04-06 | refactor gui&gracefully exit（提交） |
| `2483034` | `23c54df` | 2026-04-06 | battlelog replay（提交） |
| `5e0b2be` | `54b0099` | 2026-04-07 | add replay mode（提交） |
| `f75641b` | `e435f9a` | 2026-04-07 | update readme&requirements（提交） |
| `a3e4cf1` | 没有了（只动这些文件的提交，重写后是空的） | 2026-04-07 | add resource（提交） |
| `3531d98` | `329feef` | 2026-11-28 | add SmartPlayer strategy AI, headless arena and…（提交） |
| `5c4a844` | `c3f1965` | 2026-11-28 | Add team selection dialog and configurable serve…（提交） |
| `347643e` | `86e73f8` | 2026-11-28 | Fix broken Pokemon sprites, mark .gif as binary,…（提交） |
| `184cb8f` | `c71bb33` | 2026-11-29 | Fix Mold Breaker, Unaware, Shield Dust and sever…（提交） |
| `415893c` | `6a42c17` | 2026-11-29 | Add GeniusPlayer, its five characters and the le…（提交） |
| `3237457` | `82ea4ad` | 2026-11-29 | Reorganize the documentation; add CHANGELOG, PEN…（提交） |
| `988ef9a` | `08c9766` | 2026-11-29 | Add the neural battle AI: training environment,…（提交） |
| `59199dc` | `7630cf0` | 2026-11-29 | Set the rules coding agents follow: CLAUDE.md, d…（提交） |
| `8e8d63d` | `6b7a0ac` | 2026-11-29 | Move the three computer AIs and their tools into…（提交） |
| `b123178` | `14cdd11` | 2026-11-29 | Add self-play reinforcement learning; fix its ev…（提交） |
| `62e6a1b` | `62b6583` | 2026-11-30 | Add compare_runs and record the teacher-data exp…（提交） |
| `efe57ac` | `2f7c9a7` | 2026-11-30 | Add resumable imitation training and supervised…（提交） |
| `40e1a4e` | `ee3c563` | 2026-11-30 | Re-key the changelog, milestone and plan entries…（提交） |
| `eaca576` | `aa550b4` | 2026-11-30 | Land changes through squash-merged pull requests…（提交） |
| `c533793` | `1f1a832` | 2026-11-30 | Move art assets out to a pinned PBE_assets submo…（PR 6） |
| `5a959b9` | `ba053a2` | 2026-11-30 | Fix the client UI state machine and show the bat…（PR 7） |
| `9832f25` | `9277c75` | 2026-11-30 | Record the league-opponent pilot and the 30000-g…（PR 5） |
| `34fd909` | `41fd69b` | 2026-11-30 | Keep the old AIs to the moves the engine still a…（PR 10） |
| `52ddc3c` | `7e48452` | 2026-11-30 | Let the player set up a battle: paste a team, re…（PR 8） |
| `232cece` | `f7335be` | 2026-11-30 | Open the battle window centred, elide long names…（PR 9） |
| `22ffb9f` | `5146da2` | 2026-11-30 | Parse team text with extra blank lines, trailing…（PR 12） |
| `f019bd5` | `63cd130` | 2026-11-30 | Let a game that is ended before it has started w…（PR 14） |
| `7e6610f` | `dd7d645` | 2026-11-30 | Fix five engine crashes met when other teams are…（PR 17） |
| `b6a81a8` | `38538e0` | 2026-11-30 | Fix the crash when a stat berry is eaten (#13)（PR 13） |
| `251e012` | `7e3aefe` | 2026-11-30 | Import the OU team collection and unify preset n…（PR 18） |
| `9bf82e4` | `7ba4c10` | 2026-11-30 | Fix the strategy AI's stand-in lacking the roost…（PR 15） |
| `39515fe` | `7b129a3` | 2026-11-30 | Record the team-holdout validation (#16)（PR 16） |
| `c5a5685` | `6fe053c` | 2026-12-01 | Record the team-diversity pilot on random teams…（PR 19） |
| `7d85e87` | `e33898d` | 2026-12-01 | Import the Ubers team collection as presets 153-…（PR 20） |
| `1d2dd73` | `52efe93` | 2026-12-01 | Fix the crashes of Skill Swap and Gastro Acid, a…（PR 21） |
| `4b2db73` | `fc6f35b` | 2026-12-01 | Keep the numbers of species, moves, items and ab…（PR 22） |
| `d724156` | `125c518` | 2026-12-01 | Import the UU team collection as presets 392-501…（PR 23） |
| `a7accb6` | `9a8c112` | 2026-12-01 | Play every game between teams of one tier, with…（PR 24） |
| `a6d06eb` | `82bb3a5` | 2026-12-01 | Rebuild the setup dialog after the design, and s…（PR 25） |
| `311864e` | `d165a93` | 2026-12-01 | Fix the game server: pairing at once, writes to…（PR 26） |
| `ce71285` | `9bd1b52` | 2026-12-01 | Add a web client: the battle window in a browser…（PR 27） |
| `b16a216` | `e32dabd` | 2026-12-02 | Port the rebuilt setup dialog to the web client,…（PR 29） |
| `8f95342` | `ec226a9` | 2026-12-02 | Add the equivalence tool and the baselines of ph…（PR 28） |
| `da9d936` | `db45328` | 2026-12-02 | A Pokemon that switched out keeps the dex's type…（PR 30） |
| `ca3a992` | `e5cc526` | 2026-12-02 | Emergency Exit: the game goes on when the Pokemo…（PR 31） |
| `72324ff` | `a17b09b` | 2026-12-02 | Make the web server's limit test wait for the fi…（PR 32） |
| `ba6581e` | `e141c83` | 2026-12-02 | Draw from the generator of the battle and report…（PR 33） |
| `240a29d` | `c36b22f` | 2026-12-02 | The arena plays on BattleEnv: one synchronous tu…（PR 34） |
| `8b8a542` | `3041144` | 2026-12-02 | The turns of a battle as an explicit state machi…（PR 35） |
| `669ab35` | `7ebc5a0` | 2026-12-02 | Move the project to Python 3.12 (#36)（PR 36） |
| `8deec8a` | `5d737f1` | 2026-12-02 | The threaded game drives the turn flow: Game.mai…（PR 37） |
| `cf10401` | `d136b50` | 2026-12-02 | Emergency Exit gives way as a request, once the…（PR 38） |
| `89ecba7` | `fe33ac1` | 2026-12-02 | The engine tells what happened through one door;…（PR 39） |
| `6ae5377` | `dbdbae0` | 2026-12-03 | An event is data: the engine tells a log of a se…（PR 40） |
| `06dd894` | `72b4302` | 2026-12-03 | Clarify staged agent delivery and validation rul…（PR 41） |
| `7dee0c7` | `57bec8f` | 2026-12-03 | A copy of a battle is made by the shape of the s…（PR 42） |
| `8c7c675` | `8a3aff8` | 2026-12-03 | A Pokemon holds no seat, no log and no field: wh…（PR 43） |
| `534d60c` | `7587ed3` | 2026-12-03 | The rules ask a battle through pure functions: e…（PR 44） |
| `eb56d20` | `f0a00a7` | 2026-12-03 | What a seat may hand in is answered by the engin…（PR 45） |
| `ccde5ca` | `d8c4e09` | 2026-12-03 | The battle window draws a random backdrop from r…（PR 46） |
| `10f8fc0` | `db9acec` | 2026-12-03 | What a seat sees of the battle is asked of the e…（PR 47） |
| `e7263f1` | `016c141` | 2026-12-03 | One battle as one object, and the seat's checks…（PR 48） |
| `d51f1f9` | `5129be2` | 2026-12-03 | Every step of a Battle answers a Transition: the…（PR 49） |
| `a1b6714` | `fc75e45` | 2026-12-03 | The stats a seat sees are the Pokemon's own at t…（PR 51） |
| `884f761` | `30ca3b9` | 2026-12-03 | The lobby: python run.py opens a lobby, and a ba…（PR 50） |
| `423b161` | `8952ca7` | 2026-12-03 | Of the other side, is_pivot names the Pokemon th…（PR 52） |
| `9825ee0` | `785652e` | 2026-12-04 | The battle can be animated on the web: what the…（PR 53） |
| `e026e70` | `929d6b7` | 2026-12-04 | The battle loops of the tests end on their own:…（PR 54） |
| `6f492bf` | `6ae58ad` | 2026-12-04 | AlphaPlayer, asked for a switch with no counter…（PR 55） |
| `950a4f3` | `f486519` | 2026-12-04 | Alpha and Beta ask the engine what a move would…（PR 58） |
| `f018118` | `83c34e5` | 2026-12-04 | Information contract: what a seat sees of the ot…（PR 57） |
| `4bd6549` | `2f6545c` | 2026-12-04 | The lobby on the web, online play from the lobby…（PR 56） |
| `7a89a1c` | `d424a9c` | 2026-12-04 | The lobby writes its settings only when the side…（PR 60） |
| `8f375ec` | `d639d46` | 2026-12-04 | ACCEPTANCE 8 names the stall that smoke 1b meets…（PR 61） |
| `559e9a6` | `ce809a9` | 2026-12-04 | The nine findings of ruff in the lobby's files:…（PR 62） |
| `ae4f05c` | `de7454d` | 2026-12-04 | The battle animation is completed: on the web (s…（PR 59） |
| `91559ac` | `c689f72` | 2026-12-05 | The simulations of Smart and Genius run on the e…（PR 63） |
| `d367eb6` | `cef760d` | 2026-12-05 | The tests of the engine drive the flow themselve…（PR 64） |
| `9cf889c` | `57763db` | 2026-12-05 | The world of a decision of Smart and Genius is m…（PR 65） |
| `64b8427` | `9f9e53e` | 2026-12-05 | The changelog has one section for 2026-12-03 aga…（PR 66） |
| `8840700` | `17ccbd2` | 2026-12-05 | Fix the three battle animation errors found afte…（PR 67） |
| `bf8bd05` | `ffd5983` | 2026-12-05 | The battle window's menu is in a drawer at the r…（PR 69） |
| `7222348` | `98bcfca` | 2026-12-05 | The information contract is one projection: a se…（PR 70） |
| `0033fd9` | `2fb11e3` | 2026-12-05 | The README is in English throughout with one scr…（PR 68） |
| `3cb2fe3` | `f47dfda` | 2026-12-07 | Battles in tabs: several at once on the lobby's…（PR 71） |
| `73f43a6` | `2ba4e0e` | 2026-12-07 | The battle window made anew on both clients: the…（PR 72） |
