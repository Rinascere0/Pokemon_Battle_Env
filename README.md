# Pokémon Battle Environment

Repository name: `Pokemon_Battle_Env`, abbreviated **PBE** throughout the docs.

A research- and play-oriented battle simulator for **Pokémon Generation VII** **6v6** singles (full teams of six), targeting **OU** and **UU** tier mechanics. The project is in **alpha**: core rules are largely implemented, but edge cases and parity with official cartridges or [Pokémon Showdown](https://pokemonshowdown.com/) are not guaranteed.

---

## Overview

This environment provides:

- **Human vs. built-in AI** (offline, graphical client)
- **Human vs. human** over a **custom TCP server** (online), with optional **Redis**-backed accounts and match logging
- **AI vs. AI** headless battles for automated testing or training workflows
- **Replay playback** from saved battle logs

Bug reports and notes on missing or incorrect mechanics are welcome.

---

## Features

| Area | Notes |
|------|--------|
| Ruleset | Gen VII–oriented; OU/UU-oriented move, ability, and item behavior (see the [changelog](docs/CHANGELOG.md) for what has been fixed and the [known issues](docs/PENDING_ISSUES.md) for what is still wrong) |
| Clients | PyQt5-based battle UI; the same window in a browser (the [web client](docs/WEB_CLIENT.md), served by `pbe-serve`) |
| Networking | Multi-game server; login and reconnect supported; web players and desktop players meet in the same server |
| Data | Pokémon and move datasets derived from **Pokémon Showdown**–style sources; sample teams credited below |
| AIs | A reading AI (`GeniusPlayer`, the default computer opponent) built on a strategy AI (`SmartPlayer`), and the older heuristic AIs; see [`docs/ai/`](docs/ai/) |

---

## Requirements

- **Python** 3.12.x is the compatibility target and required development and validation environment; results from other Python versions do not replace validation on 3.12
- **Operating system**: Windows is the primary development target; other platforms may work if dependencies install cleanly
- **Online / persistence** (when enabled): **Redis**, reached at `127.0.0.1:6380` by default (`--redis-host` and `--redis-port` of `pbe-serve` change it)
- **Web client**: any current browser (Chrome, Edge, Firefox, Safari); it adds no dependency, and `node` on the PATH is only needed to run its script tests

---

## Installation

Create and activate a Python 3.12 virtual environment, then clone the repository and install dependencies with that interpreter. On Linux/macOS use `python3.12 -m venv <environment-path>`; on Windows use `py -3.12 -m venv <environment-path>`. After activation, check `python --version` reports 3.12.x; all commands below use that environment:

```bash
git clone https://github.com/Rinascere0/Pokemon_Battle_Env.git
cd Pokemon_Battle_Env
git submodule update --init resource/assets
git submodule update --init ai/models                # optional: the archived neural networks, the opponent "Net" (91 MB)
git submodule update --init games/pokeshark       # optional: the card game in the lobby
python -m pip install -r requirements.txt
```

Main runtime dependencies are listed in `requirements.txt` (including **PyQt5**, **redis**, and **werkzeug** for the online server). The `.python-version` file declares the same 3.12 target for tools that support it; it does not switch every shell automatically. Neural-network training additionally needs Python 3.12-compatible **numpy** and **torch** builds; choose the CPU/CUDA build for the actual machine. Missing dependencies that cause required tests to skip count as incomplete validation. Historical test and benchmark records retain their original environments; results from older Python versions are not evidence of validation on 3.12. Existing validation on 3.12, including its platform and dependency limits, remains applicable to the code it covered.

**Art assets (separate repository, git submodule):** Pokémon sprites (`pkm/`), the field
backdrop (`bg.png`) and the switch-icon zip (`icon.zip`) live in a dedicated assets repository
(`PBE_assets`), mounted as a submodule at `resource/assets/` and pinned to a tag. Only the program
icon `resource/avatar.png` stays in this repository. Fetch the assets with
`git submodule update --init resource/assets` (or clone with `--recursive`). The client extracts
`resource/assets/icon.zip` into `resource/icon/` automatically on first launch. If the submodule
is not initialized, the UI shows a status line with the command above instead of failing silently.

**Archived neural networks (separate repository, git submodule):** the checkpoints at which the
imitation-learning line of the neural AI arrived are kept in `PBE_models`, mounted at `ai/models/`
(27 networks, 204 MB). `git submodule update --init ai/models` fetches them (a `--recursive`
clone takes them along). The computer opponents that play them -- **Net**, **Search** and **QSearch**
in the setup dialog, on the desktop and on the page -- are offered only while they are checked out.
What they are and how they score is in the submodule's README and in [`docs/ai/DNN_AI.md`](docs/ai/DNN_AI.md),
sections 24 to 28.

---

## Usage

### Entry points

The launchers are the two scripts at the repository root. From there, run:

```bash
python -m app            # the game: the lobby (or `pbe`, the console entry)
python -m app --menu     # the game: the terminal menu, as it was before the lobby
pbe-serve                # the server: the web client's page, with battles against the computer and replays
pbe-serve --online       # the server: the page and the game server, for online play (see Online play below)
```

`pbe-serve --help` lists the ports and the other options.

`python -m app` (or `pbe`) opens the **lobby** (1440 × 900 by default, 1024 × 640 at the least): a header, a sidebar, the pages of the main area and a status bar. What it is made of, and why it is the way it is, is in [`docs/LOBBY.md`](docs/LOBBY.md) (in Chinese).

**PokeShark**, a card game of the Three Kingdoms kind (三国杀) that is a project of its own mounted at `games/pokeshark`, is a game of the lobby, in the desktop client and in the web client: its row, after 对战中心, opens its page (the set-up, then the table); in a browser the game's two files are loaded the first time its row is clicked. Its submodule is optional: `git submodule update --init games/pokeshark` gets it, and where it is not checked out the lobby (the window's and the page's) has no row for it and the status bar says how to get it. What the game is and how to run it on its own is in its own README.

- **Quick battle**, in the sidebar, is the set-up of a battle in short: the mode (*PVE* against the computer, *PVP* online), the tier, the team (a menu of the team on, the favourites, the presets used lately, a team pasted or imported, a random one, and *more*), Start, and a line on what is not the default (the opponent's level, the team drawn) or on what keeps a battle from starting.
- **Battle centre** is the whole set-up: the setup dialog as a page of the main area (next section). It and the quick area are one set-up: what is changed on one side is shown on the other, and either Start starts the same battle.
- **Replay** asks for a replay file first and opens the replay window on it (the window has no menu of its own: to stop a replay, close it or pick another file).
- The sidebar folds into an icon bar, and stays as it was left.

A battle opens on the lobby's own page of the battle: the battle window at its own size in the middle of the main area, the menu panel at its left (the page scrolls where the main area is smaller than 1252 × 720; a replay alone needs 1130 × 720), with the lobby still around it -- the sidebar, the other pages, and a row for the battles in the navigation. Several battles may be open at once: Start opens another one, and each window is a tab in the lobby's header, standing on its dividing line (shown from the second on; a dot marks the one waiting for a move while another is in front, and the row counts them). The × on a tab closes that battle; with one battle left it is the × at the end of the navigation row. When the last window is closed the lobby is on its own page again, with the set-up as it was. Forfeit, Rematch and Replay are in a panel at the left of the battle window, always on show (Connect is there too, online). Mega and Z-Move are two buttons at the left of the moves. Online play starts the same way: pick *PVP*, press Go online, and the login dialog asks for the user name, the password and the server's address.

`python -m app --menu` keeps the terminal menu:

| Key | Mode | Description |
|-----|------|-------------|
| `0` | **AI vs. AI** | Non-interactive automatic battle (no GUI for play; suitable for smoke tests). Not in the lobby: it has no window |
| `1` | **PVE** | Human vs. built-in AI (GUI); the battle window asks for the setup first |
| `2` | **PVP online** | Connect to a running server (GUI client) |
| `3` | **Replay** | Playback-only mode: asks for a saved replay file first, then plays it in a window of its own |

### Playing against the computer

The setup dialog is 1080 × 760 (900 × 640 at the least, and never more than the screen has). It has two columns: the rules, the opponent and the source of the team on the left; on the right the page of that source over the team as six cards and the result of its check.

- **Opponent**: how strong the computer is, `genius` (the default), `smart`, `alpha` or `random`, with a line under the list on how each one plays. It applies to the battle that starts; Rematch asks again.
- **Tier**: the tier of the game, `OU`, `Ubers` or `UU`, chosen first. The presets on offer, a random team and the computer's team all come from it. A team loaded from a file or pasted in is played as given, with the computer's team drawn from the tier chosen. The tiers follow the collections the presets came from, not a ban list (71 presets carry a species Showdown bans in their tier: `docs/PENDING_ISSUES.md`, issue 90).
- **Team**: one of four sources, each with its own page, and what was put in one stays there while another is used.
  - *Preset teams* is a list of the tier's presets with their six species and their tags. It can be searched (name, number, species or tag), narrowed to a tag and ordered by favourites or by recent use; the star of a row marks the preset as a favourite. A tag a team's file does not name is inferred from what the team holds (a mega stone, Drizzle, Trick Room...) and is drawn with a dotted outline.
  - *Import from file* reads the file chosen in the browser or dropped on the page.
  - *Paste Showdown text* is an editor, with a button for the clipboard.
  - *Random team* draws a preset of the tier and shows it at once; *Draw again* draws another. In a game on this machine (against the computer, local two-player) the team shown is the team played, the game being of the tier it was drawn in.
- **Preview and check**: the cards show what the engine loads for each Pokémon: its name, item and types. Hovering a card, or clicking it to keep the panel there, shows the whole set: ability, nature, level, effort values as bars, the stats computed from them, individual values and the four moves. The *Text* switch shows the same as lines. Under the cards the status line says how the check went.
- **Only a team that passed the check starts a battle**: Start stays off while the team is not six sets, has a set that does not parse, or breaks what the engine's data checks (effort and individual value budgets, natures, abilities; say 756 EVs on one Pokémon). Each problem is a chip naming the Pokémon and the part of its set, and clicking it opens that set with what is wrong written in it. The cards still show such a team. The check is the engine's own data check, not a ban list: it does not look at species clauses or a tier's banned Pokémon.
- *Copy* and *Export* give the Showdown text of the team shown; *Favourite* marks a preset as a favourite; *Check again* checks the team once more.

The dialog comes back with the last choice (source, tier, preset, file, pasted text, opponent, sort and favourites), so the next battle, a rematch included, starts from the team and the opponent used before. In the lobby the dialog is the battle centre's page: it has no Cancel, Enter and Escape never leave the page, and what a Rematch in the battle window keeps there is what the page shows when the lobby is back. From the terminal menu the dialog is a window of its own: cancelling it before the first battle quits, later it only closes the dialog. A battle starts from Start alone: clicked, or pressed with Space or Enter once it has the focus. Return in the search field moves on to the list and Enter in the editor adds a line; Escape in the search field empties it and closes a Pokémon's set before it closes the dialog.

Outside the dialog a game is of one tier as well: in the `test` mode both AIs play teams of one tier drawn at random, and a team named by its preset number decides the tier of the game (`Game.give_tier`).

### Online play

1. Ensure **Redis** is running if you rely on account storage and logging features configured in the server.

2. Start the server (host machine):

   ```bash
   pbe-serve --online
   ```

   The game server listens on port 12345 and the page on port 8080 by default (`--port`, `--web-port`). Without Redis the server says so and ends. Ctrl+C stops it: the battles that are on are ended first, and what the game server has to say about its clients is printed meanwhile.

3. Each player runs `pbe` (or `python -m app`), picks **PVP** in the quick area, chooses a team and presses Go online: the login dialog takes the user name, the password and the server's address and port, and the battle window connects with the team and waits for the server to pair the players. (With the terminal menu, `python -m app --menu`: choose **PVP online** (`2`) and Connect.)

The server supports multiple concurrent games (the game server is `net/server.py`, the page's server `app/web_server.py`). The tier chosen in the dialog travels with the team (`RANDOM|uu`, `TEXT|uu|...`; a preset's tier is its number's), so an online game is of one tier as everywhere else. The server still pairs the first two players that connect, whatever their tiers: two named presets of different tiers can meet, and a random team follows the game's tier, not necessarily the tier its player chose (pending issue 89). A random team is still the server's to draw: online it is not necessarily the team the random page showed, which is played in games on this machine only.

### In a browser

The server also serves the battle window as a web page, so a player needs nothing but a browser:

1. Start the server:

   ```bash
   pbe-serve                   # the page: battles against the computer and replays (no Redis needed)
   pbe-serve --online          # the page and the game server: online play for the pages and for the desktop clients
   ```

   The page is at `http://<host>:8080/` by default (`--web-port`). On a server started without `--online` the online mode is grey and says so.

2. Open that address. The page has the lobby as the desktop client's, with the same battle centre (the setup dialog: the tier, the opponent and the source of the team, over a preview of the team) and the same quick area, and from it the same battle window for a battle against the computer (*PVE*), online play (*PVP*: the login dialog takes the user name and the password, the server being the one the page came from) and the replay (a `.pbr` or `.pbr.gz` file from the player's machine, asked for by the Replay entry of the navigation; a `.pkl` of the old format is converted by `python tools/convert_replay.py <file>`): moves, switching, Mega and Z-Move, Forfeit, Replay, Rematch. The battle window is a page of the lobby, the menu panel at its left (on a screen too small for it at its own size it is scaled down to fit); the × on the row for the battle in the navigation closes it, which ends the battle as closing the window does on the desktop. On a phone the lobby has a layout of its own (the quick area on top, the navigation as tabs at the bottom), as the battle window and the setup dialog do.

The engine runs on the server, not in the browser: a battle against the computer that a page starts is played by the server (eight at most at once by default). The page is plain HTML, CSS and JavaScript without a build step, and its server side needs only the standard library. What differs from the desktop client (where replays are saved, what a browser cannot do, plain HTTP), how it works and what it checks are in [`docs/WEB_CLIENT.md`](docs/WEB_CLIENT.md) (in Chinese).

### Local two-player (advanced)

Local **human vs. human** on one machine is implemented via `Game(mode='2p')` and `run_client_2p()` in `app/desktop.py`. This path is not exposed in the default `--menu` list; developers may call `run_client_2p()` from a small launcher script or extend `run.py` to expose it. The game is of the tier the first player chose; the second player's dialog opens in that tier and keeps it.

### Built-in AIs (offline)

The default computer opponent of the `1p` (PVE) and `test` (AI vs. AI) modes is chosen in `session/game.py` with one line. In the `1p` mode the setup dialog overrides it for each battle with one of `genius`, `smart`, `alpha` and `random` (`Game(mode='1p', ai_level=...)`), and with `net`, `search` and `qsearch` when the archived neural networks are checked out (the rows below); `beta` is not offered there:

```python
AI_LEVEL = 'genius'   # 'genius' | 'genius-gambler' | 'smart' | 'alpha' | 'beta' | 'random' | 'net' | 'net-<model>' | 'search' | 'qsearch'
```

| Key | Class | How it plays |
|-----|-------|--------------|
| `genius` (default) | `GeniusPlayer` (`ai/genius_ai/`) | The reading AI: the `smart` AI plus a model of the opponent. It predicts the foe's next move and weighs the naive play against the read. Its character (*balanced*, *gambler*, *steady*, *fox*, *chameleon*) is drawn at random for every computer player; the terminal says which one it got |
| `genius-gambler` | `GeniusPlayer(style=...)` | The same with one given character (the bare name works too): reads at every chance / only where it pays a lot / expects to be read and stays unpredictable / has the foe's number after a few moves |
| `smart` | `SmartPlayer` (`ai/smart_ai/`) | Replays every candidate turn on a copy of the battle with the real engine and picks the best expected outcome |
| `alpha` | `AlphaPlayer` (`ai/legacy/tool.py`) | The previous default: a weighted random mix of simple heuristics |
| `beta` | `BetaPlayer` (`ai/legacy/tool2.py`) | Older variant of `alpha` |
| `random` | `RandomPlayer` | Uniformly random legal action |
| `net`, `net-<name>` | `NetPlayer` (`ai/neural/player.py`) | A trained network playing as it learned: from the `smart` AI, and later in the line from the search player. The archived networks come with the repository as a submodule (`ai/models`, [PBE_models](https://github.com/Rinascere0/PBE_models), 204 MB: `git submodule update --init ai/models`): `net` takes one of the default series `b2` for every game -- the line's strongest bare policy --, `net-newx16_s3` that one, and the setup dialog offers the level as **Net** only while the submodule is checked out. A network trained here plays the same way by path (`POKE_RL_MODEL`); see [`docs/ai/DNN_AI.md`](docs/ai/DNN_AI.md) |
| `search` | `SearchPlayer` (`ai/neural/search.py`) | The search player of the line's deployment default `k4s2_b2`: the `b2` policy proposes its four best actions, every (action, the foe's reply) is replayed twice in the strategy AI's hypothetical world, and a value network reads the leaves. One pair `b2_s<k>` and `value_s<k>` of the same seed is drawn for every game; **Search** in the setup dialog, only while the submodule is checked out ([`DNN_AI.md`](docs/ai/DNN_AI.md), section 25) |
| `qsearch` | `TwoPlySearchPlayer` (`ai/neural/search2.py`) | The same search with the selective second layer (`q2ply`, the line's high-strength tier): stronger than `search`, about 2.5 times slower a decision; **QSearch** in the setup dialog ([`DNN_AI.md`](docs/ai/DNN_AI.md), section 28) |

`SmartPlayer` and `GeniusPlayer` read the public observation only, never hidden information, and never touch the live battle while they think. They are documented in [`docs/ai/`](docs/ai/) (in Chinese): an [overview](docs/ai/README.md) of how to choose, test and benchmark them and how to write an AI of your own, [`SMART_AI.md`](docs/ai/SMART_AI.md) on the strategy AI and [`GENIUS_AI.md`](docs/ai/GENIUS_AI.md) on the reading AI, its five characters and the league. In short: `SmartPlayer` beat the previous default 453 to 25, the reading AI plays `SmartPlayer` about even and is the default now, and its five characters are told apart by how they read rather than by how much they win. The archived networks imitate `SmartPlayer` and, from the search player on, what it chose: the strongest bare policy among them (`b2`) scores about 58 against `SmartPlayer` on teams it never saw and about 51 against `GeniusPlayer`; the search player built on it 68 and 58, its selective 2-ply version 69 to 70 and 60 ([`DNN_AI.md`](docs/ai/DNN_AI.md), sections 24 to 28).

#### Tests

```bash
python -m unittest tests.test_smart_ai -v
python -m unittest tests.test_genius_ai -v
python -m unittest tests.test_genius_styles -v
python -m unittest tests.test_engine_mold_breaker -v
python -m unittest tests.test_engine_abilities -v
python -m unittest tests.test_engine_moves -v
python -m unittest tests.test_web_server tests.test_web_client_js tests.test_server -v
```

The first two cover the strategy AIs: whole battles through the engine loop with legal actions, decisions that never modify the live battle, two AIs deciding at the same time, and the engine behaviours the opponent model relies on. The second file also checks the reading AI on paper (the four kinds of opponent and the learning) and on its fire-against-grass example of a read. `tests/test_genius_styles.py` is about the characters of the reading AI and the league: the five characters on paper and in the same example (who reads when, who learns how fast), a whole game played by each of them, and the league tool.

`tests/test_web_server.py`, `tests/test_web_client_js.py` and `tests/test_server.py` are about the clients' plumbing: the web client's server over a real socket and a real engine, the page's scripts against the Python they port (run with `node`), and the game server (tested for the first time: its bookkeeping, pairing, what happens when a client leaves, and that only the thread of the event loop writes to a client's socket). The Qt platform is set to offscreen in these modules themselves; `tests/test_web_client_js.py` needs `node` on the PATH.

`tests/test_engine_mold_breaker.py`, `tests/test_engine_abilities.py` and `tests/test_engine_moves.py` are about the engine itself: the damaging moves of a Mold Breaker (Teravolt / Turboblaze) user ignore the foe's ability (the regression it guards against: Excadrill's Earthquake not affecting Latias-Mega), Unaware ignores the foe's stat boosts, Shield Dust blocks secondary effects without raising an error, and single moves behave as they should: Flying Press, Rage, Sparkling Aria and the Fang moves hit with their effects, Freeze-Dry is super effective against Water, the locked moves (Outrage, Petal Dance, Thrash, Uproar) last two to three turns, and Uproar keeps the Pokemon on the field awake.

---

## Repository layout (high level)

| Path | Role |
|------|------|
| `app/run.py` | The launcher of the game: the lobby, or the terminal menu with `--menu` (`python -m app`, or the `pbe` console entry) |
| `app/serve.py` | The launcher of the server: the web client's page, and with `--online` the game server (`pbe-serve`, or `python -m app.serve`) |
| `CLAUDE.md` | The entry point for coding agents (Claude Code and others): the rules of a round of work in this repository; the details are in [`docs/agent_docs/`](docs/agent_docs/) |
| `main/` | Game loop, UI client (the battle window and the setup dialog), the game server (`server.py`) and the web client's server (`web_server.py`), players |
| `ui/` | The lobby the desktop client opens with (`lobby.py`), the battle animated (`fx_*.py`) and the small drawn controls of the battle window (`battle_widgets.py`: the menu panel of the battle window and the icon buttons); the battle window itself and the dialogs stay in `main/` until the refactor moves them here; `games.py` is the table of the games besides the battle and how the lobby opens each of them |
| `games/` | The games besides the battle, each a repository of its own mounted as a submodule: `games/pokeshark` (PokeShark, a card game; its README is there). Not the recorded battles, which are in `ai/games/` |
| `lib/` | Shared battle logic helpers (`const.py`, `functions.py`, `model.py`, `read_team.py`) and the scoring of the older heuristic AIs (`tool.py`, `tool2.py`) |
| `ai/` | The computer opponents that decide by calculation: the strategy AI (`smart_ai/`) behind `SmartPlayer`, the reading AI (`genius_ai/`) behind `GeniusPlayer`, the neural player (`neural/`: training environment, observation encoder, network, `NetPlayer` and its two command lines), the headless `arena.py` and `league.py` benchmarks, the recorded games (`games/`), the archived neural networks (`models/`, a submodule: `PBE_models`) and `gallery.py`, which names them; see [`ai/README.md`](ai/README.md) and [`docs/ai/`](docs/ai/README.md) |
| `tests/` | Unit and integration tests of the AIs and of the engine fixes |
| `data/` | Static game data (e.g. dex, moves) and the usage statistics the AIs use to guess a foe's moveset (`moveset.py`) |
| `team/` | Preset teams in Showdown export format, one file per team named `NNN_<slug>.txt` and picked by its number |
| `web/` | The lobby and the battle window in a browser: the page (HTML, CSS, classic JavaScript on one global, no build step), served by `app/web_server.py`; see [`docs/WEB_CLIENT.md`](docs/WEB_CLIENT.md) |
| `docs/` | All documentation except this README; see the section below and [`docs/README.md`](docs/README.md) |
| `replays/` | Typical location for replay files (if used) |

---

## Documentation

Everything except this README and `CLAUDE.md` lives under [`docs/`](docs/). Most of it is written in Chinese; [`docs/README.md`](docs/README.md) is the index.

| Document | Content |
|----------|---------|
| [`docs/CHANGELOG.md`](docs/CHANGELOG.md) | Every pull request, grouped by pull request number (by commit up to 2026-11-30): what was fixed (with the regression test that guards it), small features and local rewrites |
| [`docs/MILESTONES.md`](docs/MILESTONES.md) | The milestones: when a system or a whole feature became usable, what it changed and what is still missing |
| [`docs/PENDING_ISSUES.md`](docs/PENDING_ISSUES.md) | What is known to be wrong and is not fixed yet: crashes, rule errors, AI, interface |
| [`docs/HISTORY.md`](docs/HISTORY.md) | The original author's development notes of 2022–2025, kept as written |
| [`docs/WEB_CLIENT.md`](docs/WEB_CLIENT.md) | The web client: how to start it, what differs from the desktop client, how it works (the page, two WebSocket channels, a few HTTP endpoints), what it checks of what a page sends, and its tests |
| [`docs/LOBBY.md`](docs/LOBBY.md) | The lobby: its layout and sizes, how the quick area and the battle centre are one set-up, the three entries, what was decided and why, where the code is, and what to verify when it changes |
| [`docs/ai/`](docs/ai/) | The computer opponents: an [overview](docs/ai/README.md), the [strategy AI](docs/ai/SMART_AI.md) and the [reading AI](docs/ai/GENIUS_AI.md) |
| [`docs/plans/`](docs/plans/) | Analyses and plans: a [walk through the architecture and its weaknesses](docs/plans/PROJECT_ANALYSIS.md), an [architecture proposal](docs/plans/ARCHITECTURE_PROPOSAL.md), a [plan for a neural-network AI](docs/plans/DNN_AI_PLAN.md), and a [plan for an equivalence-check tool](docs/plans/EQUIVALENCE_TOOL.md) |
| [`docs/agent_docs/`](docs/agent_docs/) | The rules coding agents follow here; [`CLAUDE.md`](CLAUDE.md) is the entry point: the [workflow of a round of work](docs/agent_docs/WORKFLOW.md), [how changes are accepted](docs/agent_docs/ACCEPTANCE.md) and [how a task is split into stages and where it stops](docs/agent_docs/DELIVERY.md) |
| [`docs/assets/`](docs/assets/) | Files the documentation refers to: a [complete battle log](docs/assets/examples/demo.txt), a [sample of what `Game.get_state` returns](docs/assets/examples/obs_example) and the [screenshots](docs/assets/images/) |

---

## Screenshots

The lobby `python -m app` opens, with its battle centre (rendered offscreen on Linux at 1440 × 900: the fonts are not quite those of Windows):

![The lobby](docs/assets/images/lobby_home.jpg)

![The battle centre of the lobby](docs/assets/images/lobby_center.jpg)

The battle window a battle is played in:

![Battle GUI example](docs/assets/images/gui_cur.jpg)

---

## Acknowledgments

- **[Pokémon Showdown](https://pokemonshowdown.com/)** — Pokémon, move, and related data used as a reference and data source.
- **BJK** — Sample battle teams.

---

## Contributing and support

Issues and pull requests are welcome. Pull requests are squash-merged, one per change, so each of them becomes one commit. When reporting bugs, please include:

- Python version and OS  
- Mode (offline PVE, online, AI vs. AI, replay)  
- Steps to reproduce and, if possible, a minimal log or replay  

---

## Legal notice

*Pokémon* is a trademark of Nintendo, Game Freak, and The Pokémon Company. This project is an independent, non-commercial fan work and is not affiliated with or endorsed by those entities.

---

<details>
<summary>Example battle log</summary>

The game between Satoshi and BJK started!\
Satoshi's pokemons: Garchomp/Landorus-Therian/Tapu Fini/Heatran/Amoonguss/Weavile\
BJK's pokemons: Pelipper/Kingdra/Crawdaunt/Magearna/Araquanid/Swampert\

Satoshi sent out Landorus-Therian!\
BJK sent out Crawdaunt!\
[Satoshi 's Landorus-Therian 's intimidate]\
BJK 's Crawdaunt 's Atk fell!

Round 1\
BJK 's Crawdaunt used Aqua Jet!\
It's super effective!\
(Satoshi 's Landorus-Therian lost 67.5% of it's health!)\
Satoshi 's Landorus-Therian used U-turn!\
It's super effective!\
(BJK 's Crawdaunt lost 80.5% of it's health!)\
Satoshi withdrew Landorus-Therian!\
Satoshi sent out Tapu Fini!\
[Satoshi 's Tapu Fini 's Misty Surge]\
Mist swirled around the battlefield!

Round 2\
BJK 's Crawdaunt used Aqua Jet!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 13.9% of it's health!)\
Satoshi 's Tapu Fini used Taunt!\
BJK 's Crawdaunt was taunted!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 3\
BJK 's Crawdaunt used Aqua Jet!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 14.2% of it's health!)\
Satoshi 's Tapu Fini used Taunt!\
BJK 's Crawdaunt is already taunted!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 4\
BJK 's Crawdaunt used Aqua Jet!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 13.9% of it's health!)\
Satoshi 's Tapu Fini used Taunt!\
BJK 's Crawdaunt is already taunted!\
BJK 's Crawdaunt 's taunt ended!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 5\
BJK 's Crawdaunt used Aqua Jet!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 13.9% of it's health!)\
Satoshi 's Tapu Fini used Taunt!\
BJK 's Crawdaunt was taunted!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)\
The mist disappeared from the battlefield.

Round 6\
BJK withdrew Crawdaunt!\
BJK sent out Kingdra!\
Satoshi 's Tapu Fini used Hydro Pump!\
BJK 's Kingdra avoided the attack!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 7\
BJK withdrew Kingdra!\
BJK sent out Araquanid!\
Satoshi 's Tapu Fini used Taunt!\
BJK 's Araquanid was taunted!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 8\
BJK withdrew Araquanid!\
BJK sent out Magearna!\
Satoshi 's Tapu Fini used Hydro Pump!\
(BJK 's Magearna lost 28.8% of it's health!)\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 9\
Satoshi 's Tapu Fini used Hydro Pump!\
BJK 's Magearna avoided the attack!\
BJK 's Magearna used Ice Beam!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 8.4% of it's health!)\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 10\
Satoshi 's Tapu Fini used Nature's Madness!\
(BJK 's Magearna lost 35.4% of it's health!)\
BJK 's Magearna used Trick Room!\
It twisted the dimensions!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 11\
BJK 's Magearna used Fleur Cannon!\
Satoshi 's Tapu Fini avoided the attack!\
Satoshi 's Tapu Fini used Defog!\
BJK 's Magearna 's Evasion fell!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 12\
BJK 's Magearna used Fleur Cannon!\
A critical hit!\
(Satoshi 's Tapu Fini lost 62.3% of it's health!)\
BJK 's Magearna 's Sp. Atk fell harshly!\
Satoshi 's Tapu Fini used Defog!\
BJK 's Magearna 's Evasion fell!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 13\
BJK 's Magearna used Ice Beam!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 4.2% of it's health!)\
Satoshi 's Tapu Fini used Hydro Pump!\
(BJK 's Magearna lost 31.2% of it's health!)\
(BJK 's Magearna used Iapapa Berry!)\
(BJK 's Magearna was healed 33.3% of it's health!)\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 14\
Satoshi 's Tapu Fini used Defog!\
BJK 's Magearna 's Evasion fell!\
BJK 's Magearna used Trick Room!\
The twisted dimensions returned to normal!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 15\
Satoshi 's Tapu Fini used Nature's Madness!\
(BJK 's Magearna lost 18.9% of it's health!)\
BJK 's Magearna used Ice Beam!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 4.2% of it's health!)\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)

Round 16\
Satoshi 's Tapu Fini used Nature's Madness!\
(BJK 's Magearna lost 9.3% of it's health!)\
BJK 's Magearna used Volt Switch!\
It's super effective!\
A critical hit!\
(Satoshi 's Tapu Fini lost 21.3% of it's health!)\
BJK withdrew Magearna!\
BJK sent out Pelipper!\
[BJK 's Pelipper 's Drizzle]\
It started to rain!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)\
Rain continues to fall.

Round 17\
Satoshi 's Tapu Fini used Defog!\
BJK 's Pelipper 's Evasion fell!\
BJK 's Pelipper used Scald!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 13.9% of it's health!)\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)\
Rain continues to fall.

Round 18\
Satoshi 's Tapu Fini used Taunt!\
BJK 's Pelipper was taunted!\
BJK 's Pelipper used U-turn!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 3.5% of it's health!)\
BJK withdrew Pelipper!\
BJK sent out Magearna!\
Satoshi 's Tapu Fini restored HP with Leftovers.\
(Satoshi 's Tapu Fini was healed 6.1% of it's health!)\
Rain continues to fall.

Round 19\
Satoshi withdrew Tapu Fini!\
Satoshi sent out Weavile!\
[Satoshi 's Weavile 's Pressure]\
Satoshi 's Weavile is exerting pressure!\
BJK withdrew Magearna!\
BJK sent out Pelipper!\
[BJK 's Pelipper 's Drizzle]\
Rain continues to fall.

Round 20\
Satoshi 's Weavile used Knock Off!\
(BJK 's Pelipper lost 50.3% of it's health!)\
BJK 's Pelipper used Defog!\
Satoshi 's Weavile 's Evasion fell!\
Rain continues to fall.

Round 21\
Satoshi 's Weavile used Icicle Crash!\
(BJK 's Pelipper lost 42.8% of it's health!)\
BJK 's Pelipper used Defog!\
Satoshi 's Weavile 's Evasion fell!\
Rain continues to fall.

Round 22\
Satoshi 's Weavile was surrounded by Z-Power!\
Satoshi 's Weavile used Subzero Slammer!\
(BJK 's Pelipper lost 6.8% of it's health!)\
BJK 's Pelipper fainted!\
Rain continues to fall.\
BJK sent out Kingdra!

Round 23\
BJK 's Kingdra used Hydro Pump!\
(Satoshi 's Weavile lost 100.0% of it's health!)\
Satoshi 's Weavile fainted!\
The rain stopped.\
Satoshi sent out Heatran!

Round 24\
BJK withdrew Kingdra!\
BJK sent out Araquanid!\
Satoshi 's Heatran used Earth Power!\
It's not very effective...\
(BJK 's Araquanid lost 10.1% of it's health!)

Round 25\
Satoshi 's Heatran used Earth Power!\
It's not very effective...\
(BJK 's Araquanid lost 10.4% of it's health!)\
BJK 's Araquanid used Liquidation!\
It's super effective!\
(Satoshi 's Heatran lost 100.0% of it's health!)\
Satoshi 's Heatran fainted!\
Satoshi sent out Amoonguss!

Round 26\
BJK 's Araquanid used Liquidation!\
It's not very effective...\
(Satoshi 's Amoonguss lost 50.0% of it's health!)\
Satoshi 's Amoonguss used Giga Drain!\
(BJK 's Araquanid lost 19.5% of it's health!)\
(Satoshi 's Amoonguss was healed 7.5% of it's health!)\
Satoshi 's Amoonguss restored HP with Black Sludge.\
(Satoshi 's Amoonguss was healed 6.0% of it's health!)

Round 27\
BJK 's Araquanid used Liquidation!\
It's not very effective...\
A critical hit!\
(Satoshi 's Amoonguss lost 63.6% of it's health!)\
Satoshi 's Amoonguss fainted!\
Satoshi sent out Tapu Fini!\
[Satoshi 's Tapu Fini 's Misty Surge]\
Mist swirled around the battlefield!

Round 28\
Satoshi withdrew Tapu Fini!\
Satoshi sent out Landorus-Therian!\
[Satoshi 's Landorus-Therian 's intimidate]\
BJK 's Araquanid 's Atk fell!\
BJK 's Araquanid used Liquidation!\
It's super effective!\
(Satoshi 's Landorus-Therian lost 32.5% of it's health!)\
Satoshi 's Landorus-Therian fainted!\
Satoshi sent out Tapu Fini!\
[Satoshi 's Tapu Fini 's Misty Surge]

Round 29\
Satoshi 's Tapu Fini used Defog!\
BJK 's Araquanid 's Evasion fell!\
BJK 's Araquanid used Liquidation!\
It's not very effective...\
(Satoshi 's Tapu Fini lost 30.6% of it's health!)\
Satoshi 's Tapu Fini fainted!\
Satoshi sent out Garchomp!

Round 30\
Satoshi 's Garchomp evolved into Garchomp-Mega!\
Satoshi 's Garchomp-Mega used Stone Edge!\
It's super effective!\
(BJK 's Araquanid lost 60.1% of it's health!)\
BJK 's Araquanid fainted!\
BJK sent out Magearna!

Round 31\
Satoshi 's Garchomp-Mega used Swords Dance!\
Satoshi 's Garchomp-Mega 's Atk rose rapidly!\
BJK 's Magearna used Trick Room!\
It twisted the dimensions!

Round 32\
Satoshi 's Garchomp-Mega used Earthquake!\
It's super effective!\
(BJK 's Magearna lost 9.6% of it's health!)\
BJK 's Magearna fainted!\
The mist disappeared from the battlefield.\
BJK sent out Crawdaunt!

Round 33\
BJK 's Crawdaunt used Crunch!\
(Satoshi 's Garchomp-Mega lost 86.2% of it's health!)\
Satoshi 's Garchomp-Mega used Stone Edge!\
(BJK 's Crawdaunt lost 19.5% of it's health!)\
BJK 's Crawdaunt fainted!\
BJK sent out Swampert!

Round 34\
BJK withdrew Swampert!\
BJK sent out Kingdra!\
Satoshi 's Garchomp-Mega used Stealth Rock!\
Pointed stone floated on BJK 's field.

Round 35\
BJK 's Kingdra used Hydro Pump!\
(Satoshi 's Garchomp-Mega lost 13.8% of it's health!)\
Satoshi 's Garchomp-Mega fainted!\
Satoshi lost!

</details>
