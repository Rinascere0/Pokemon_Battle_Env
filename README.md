# Pokémon Battle Environment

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
| Ruleset | Gen VII–oriented; OU/UU-oriented move, ability, and item behavior (see changelog for incremental coverage) |
| Clients | PyQt5-based battle UI; server UI for hosting |
| Networking | Multi-game server; login and reconnect supported on the online branch |
| Data | Pokémon and move datasets derived from **Pokémon Showdown**–style sources; sample teams credited below |

---

## Requirements

- **Python** 3.8 or newer (recommended)
- **Operating system**: Windows is the primary development target; other platforms may work if dependencies install cleanly
- **Online / persistence** (when enabled): **Redis** (default server configuration expects port **6380**; adjust in `main/server.py` if needed)

---

## Installation

Clone the repository and install dependencies:

```bash
git clone https://github.com/Rinascere0/Pokemon_Battle_Env.git
cd Pokemon_Battle_Env
pip install -r requirements.txt
```

Main runtime dependencies are listed in `requirements.txt` (including **PyQt5**, **redis**, and **werkzeug** for the online server).

---

## Usage

### Entry point: `run.py`

From the repository root, run:

```bash
python run.py
```

You will be prompted to select a mode:

| Key | Mode | Description |
|-----|------|-------------|
| `0` | **AI vs. AI** | Non-interactive automatic battle (no GUI for play; suitable for smoke tests) |
| `1` | **PVE** | Human vs. built-in AI (GUI) |
| `2` | **PVP online** | Connect to a running server (GUI client) |
| `3` | **Replay** | Playback-only mode using saved logs |

### Online play

1. Start the server (host machine):

   ```bash
   python main/server.py
   ```

2. Ensure **Redis** is running if you rely on account storage and logging features configured in the server.

3. Each player runs `python run.py`, chooses **PVP online** (`2`), and connects using the host address and credentials as required by your deployment.

The server supports multiple concurrent games; see `main/server.py` for host/port and Redis settings.

### Local two-player (advanced)

Local **human vs. human** on one machine is implemented via `Game(mode='2p')` and `run_client_2p()` in `main/client.py`. This path is not exposed in the default `run.py` menu; developers may call `run_client_2p()` from a small launcher script or extend `run.py` to expose it.

### Built-in AIs (offline)

The computer opponent of the `1p` (PVE) and `test` (AI vs. AI) modes is chosen in `main/game.py` with one line:

```python
AI_LEVEL = 'genius'   # 'genius' | 'genius-gambler' | 'smart' | 'alpha' | 'beta' | 'random'
```

| Key | Class | How it plays |
|-----|-------|--------------|
| `genius` (default) | `GeniusPlayer` (`lib/genius_ai/`) | The `smart` AI with a model of the opponent: predicts the foe's next move and weighs the naive play against the read. Its character (*balanced*, *gambler*, *steady*, *fox*, *chameleon*) is drawn at random from the league for every computer player; the terminal says which one it got |
| `genius-gambler` | `GeniusPlayer(style=...)` | The reading AI with one given character (the bare name works too): reads at every chance / only where it pays a lot / expects to be read and stays unpredictable / has the foe's number after a few moves |
| `smart` | `SmartPlayer` (`lib/smart_ai/`) | Replays every candidate turn on a copy of the battle with the real engine and picks the best expected outcome |
| `alpha` | `AlphaPlayer` (`lib/tool.py`) | The previous default: a weighted random mix of simple heuristics |
| `beta` | `BetaPlayer` (`lib/tool2.py`) | Older variant of `alpha` |
| `random` | `RandomPlayer` | Uniformly random legal action |

`SmartPlayer` never acts at random. Each turn it

1. lists what it could do (each usable move, its Mega / Z form when legal, each switch),
2. lists what the foe's active Pokémon could do (revealed moves; guesses from the bundled usage statistics for the hidden slots; switching out),
3. plays every combination on a **clone** of the battle with the engine's own turn code (a handful of samples covers accuracy, critical hits, speed ties and the foe's unknown speed), and
4. scores the resulting positions (HP, status, entry hazards, the damage exchange ahead, Z moves as a limited resource) and takes the best expected value against a foe that answers sensibly.

It only reads the public observation (`Game.get_state`), never hidden information: the opponent's unrevealed moves, item and EVs are estimated from the usage statistics and corrected by the damage actually dealt and taken, its speed by who moved first. Turns that would achieve nothing (healing at full HP, a status move on a statused target, Protect twice in a row ...) are penalised, which is what keeps it from the "random useful-looking move" behaviour of the older AIs.

It thinks for about 0.1–0.3 s per turn, so the `AI vs AI` mode with ten games now takes a few minutes instead of seconds.

Tuning constants (samples per turn, time budget, how rational the foe is assumed to be, …) sit at the top of `lib/smart_ai/brain.py`.

`GeniusPlayer` is all of the above plus a theory of mind. A turn is a simultaneous move, so the best action depends on what the foe is about to do; the smart AI assumes fixed odds for that, the genius AI *predicts* it:

1. **Four kinds of opponent.** From the payoff matrix it computes what a *wild* foe (stays in and attacks), a *moody* foe (switches by mood), a *solid* foe (switches a threatened Pokémon out and brings in its best counter) and a *canny* foe (expects your read and pre-empts it) would each do. The prediction is the belief-weighted mix of the four.
2. **It learns which one it faces.** Every move the foe reveals is evidence for the kinds that saw it coming, so over a battle the belief sharpens. (No evidence, no change: a forced or sleeping foe teaches nothing.)
3. **A second look.** For the pairs of actions that matter it replays one more turn: who holds the initiative next turn is worth more than the static picture of the position shows. This is what makes a double switch (bring in what beats the counter the foe is about to send in) score above attacking into that counter.
4. **Naive or read, by expected value.** Each action is scored against the predicted replies, with a share for the worst reply. That safety margin is large while the foe's kind is unknown and shrinks as the evidence settles it: a read is only made on solid ground, and then it is really made. Plays that are equally good are mixed at random, so an opponent that expects the read cannot count on it.

The example from its test suite: a Fire type faces a Grass type it knocks out, a Water / Ground type waits on the foe's bench and a Grass type on mine. Believing the foe solid, it switches to its Grass type (the read); believing it wild or canny, it takes the knock-out.

It reads the public observation only, like the smart AI. It thinks for about 0.2–0.7 s per turn. `docs/GENIUS_AI.md` explains the model in detail; the constants sit at the top of `lib/genius_ai/belief.py` and `lib/genius_ai/brain.py`. `GeniusPlayer(deep=False)` (or `GeniusPlayer@shallow` in the arena) switches the second look off.

**Characters.** How sure the reading AI has to be before it reads, what it expects of an opponent it has not seen, how fast it learns and how predictable it keeps are not skill but temperament: `lib/genius_ai/temperament.py` holds them as one set of constants per character, fixed for the game. `GeniusPlayer` plays the *balanced* one. Four more are built in: the *gambler* (expects a sensible foe from the first turn and reads at every chance), the *steady* player (reads only where the read is worth a lot more than the plain play), the *fox* (expects to be read, and keeps its play unpredictable) and the *chameleon* (no expectations, but has the foe's number after a few moves). Take one with `AI_LEVEL = 'genius-gambler'` or `GeniusPlayer(style='gambler')` (`AI_LEVEL = 'genius'` draws one at random), replace a single trait with a keyword argument (`GeniusPlayer(style='steady', read_hurdle=0.03)`), and name it in the arena as `GeniusPlayer@gambler`. `tools/ai_league.py` plays every pair of them, with `SmartPlayer` as the non-reading yardstick, and prints one table: wins, switches, wasted moves, and how many of a player's plays were reads.

#### Benchmarking

`tools/ai_arena.py` plays AI vs. AI battles headlessly: the same engine calls as `Game.mainloop`, but without threads, so a battle takes well under a second. Besides win rates it reports the **wasted turns** per game (moves that failed or had no effect), which is what makes an AI look weak even when it wins.

```bash
python tools/ai_arena.py --a SmartPlayer --b AlphaPlayer --games 100
python tools/ai_arena.py --a SmartPlayer --b AlphaPlayer --games 2 --workers 1 --log 2   # print the battles
python tools/ai_arena.py --a GeniusPlayer --b SmartPlayer --games 40                     # the reading AI against the smart one
python tools/ai_arena.py --game-seed 12345 --teams 3,17 --workers 1                      # replay one battle
python tools/ai_league.py --save league.jsonl                                         # the five characters and SmartPlayer, one table
```

A league takes about half an hour: `--save` writes every game to the file as it ends, and the same command then plays only what is missing (`--save league.jsonl --table` prints the table of what is there so far). A worker process that dies would make a plain pool wait for its game for ever; the games are run so that such a game is played again instead.

Every team pair is played from both seats (`--no-mirror` disables it). The printed log notes the smart AI's evaluation under each round.

`SmartPlayer` against the previous default, 480 battles over three samples of random preset teams (`--games 60 --seed 1`, `100 --seed 7`, `80 --seed 99`):

| | wins of decided battles | failed moves / battle | no-effect moves / battle | Pokémon lost / battle |
|---|---|---|---|---|
| `SmartPlayer` | 453 / 478 (94.8 %) | 0.15 | 0.01 | 2.2 |
| `AlphaPlayer` | 25 / 478 | 0.20 | 0.21 | 5.9 |

(The other two battles were cut short by an invalid move of `AlphaPlayer`.) Against `RandomPlayer` it won 80 of 80. Two `SmartPlayer`s against each other finished all 70 battles without an error; those tend to be long (40–55 rounds), because both sides switch a lot to avoid bad match-ups.

`GeniusPlayer` with its default character (the balanced reading AI) plays `SmartPlayer` about even: 164 of 338 decided battles (48.5 %) over four team samples. It does not beat it, and it is not beaten by it; five variants that each change one constant all land within 47–52.5 % as well. Against `AlphaPlayer` it won 268 of 280 on three team samples (95.7 %), against `RandomPlayer` 39 of 40 (the one unfinished battle was a late-game stall, fixed since: 20 of 20 on the same teams afterwards), and 60 mirror battles all finished (about 35 rounds). The prediction of the foe's next reply is right 60 % of the time against `SmartPlayer` (20 % by chance). `docs/GENIUS_AI.md` has the numbers and what they do and do not show.

The first league (`--games 12 --seed 1`, 360 games, 34 minutes, none unfinished): `SmartPlayer` won 67 of 120 (55.8 %), the chameleon 63, the balanced player 60, the gambler 60, the fox 58 and the steady player 52. The characters are told apart by how they play — reads on 30 % / 12 % / 10 % / 6 % / 2 % of the gambler's / chameleon's / balanced player's / fox's / steady player's decisions — less by how much they win: 120 games per player is ±4.5 points, so no character is clearly better or worse than another, and none is clearly better than the non-reading `SmartPlayer`. Two pairings stand out: `SmartPlayer` beat the fox 20–4, and the balanced player beat the steady one 19–5. The table is in `docs/GENIUS_AI.md`.

#### Tests

```bash
python -m unittest tests.test_smart_ai -v
python -m unittest tests.test_genius_ai -v
python -m unittest tests.test_genius_styles -v
python -m unittest tests.test_engine_mold_breaker -v
python -m unittest tests.test_engine_abilities -v
python -m unittest tests.test_engine_moves -v
```

The first two cover the strategy AIs: whole battles through the engine loop with legal actions, decisions that never modify the live battle, two AIs deciding at the same time, and the engine behaviours the opponent model relies on. The second file also checks the reading AI on paper (the four kinds of opponent and the learning) and on the fire-against-grass example above. `tests/test_engine_mold_breaker.py`, `tests/test_engine_abilities.py` and `tests/test_engine_moves.py` are about the engine itself: the damaging moves of a Mold Breaker (Teravolt / Turboblaze) user ignore the foe's ability (the regression it guards against: Excadrill's Earthquake not affecting Latias-Mega), Unaware ignores the foe's stat boosts, Shield Dust blocks secondary effects without raising an error, and single moves behave as they should: Flying Press, Rage, Sparkling Aria and the Fang moves hit with their effects, Freeze-Dry is super effective against Water, the locked moves (Outrage, Petal Dance, Thrash, Uproar) last two to three turns, and Uproar keeps the Pokemon on the field awake.

`tests/test_genius_styles.py` is about the characters of the reading AI and the league: the five characters on paper and in the fire-against-grass example above (who reads when, who learns how fast), a whole game played by each of them, and the league table on made-up results.

---

## Implementing a custom agent

1. Subclass **`Player`** in `main/player.py` (or a module of your choice) and implement the abstract interface used by the battle loop (`gen_action`, `gen_switch`; see `SmartPlayer` for an agent that delegates to its own decision module).
2. Register your class in `main/game.py` (add it to `build_ai()` and `AI_LEVEL`, or inject it where `Game` builds its `players` list) according to your experiment or match setup. Any `Player` subclass can be benchmarked as `--a your_module:YourClass` in `tools/ai_arena.py`.
3. Add team definitions under the **`team/`** package and reference them from your player class, or reuse the built-in teams.

---

## Repository layout (high level)

| Path | Role |
|------|------|
| `run.py` | Interactive launcher |
| `main/` | Game loop, UI client, server, players |
| `lib/` | Shared battle logic helpers; `lib/smart_ai/` is the strategy AI behind `SmartPlayer`, `lib/genius_ai/` the reading AI behind `GeniusPlayer` |
| `tools/` | `ai_arena.py`: headless AI vs. AI benchmark |
| `tests/` | Unit and integration tests of the strategy AI |
| `data/` | Static game data (e.g. dex, moves) |
| `team/` | Team definitions |
| `docs/` | Documentation assets (e.g. screenshots) |
| `replays/` | Typical location for replay files (if used) |

---

## Screenshots

![Battle GUI example](docs/gui_cur.jpg)

---

## Acknowledgments

- **[Pokémon Showdown](https://pokemonshowdown.com/)** — Pokémon, move, and related data used as a reference and data source.
- **BJK** — Sample battle teams.

---

## Contributing and support

Issues and pull requests are welcome. When reporting bugs, please include:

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

<details>
<summary>Update log (historical)</summary>

2023.6.3
【Add】\
Guardian of Alola
Dark Aura
Fairy Aura
Stance Change

【Todo】\
Primordial Sea
Desolate Land
Delta Stream

2022.9.26
【Todo】\
end game upon vs/ut kill foe 

2022.4.30

【Add】\
Base physical/special moves\
Spikes (add and effect)

【Todo】\
✔defog \
✔rapid spin\
✔leech seed\
✔knock off\ ✔status moves fail after taunt\
✔contrary\
✔counter\
✔mirror coat\
✔U-turn\
✔volt switch

2022.5.1

【Add】\
weather, ability & stop\
terrain, ability & stop\    
terrain seeds\
pressure\
pp\
protect\
hidden power\
unburden\
use item\
acrobatics\
rocky helmet & rough skin\
beast boost\
soul heart\
air balloon \
focus sash

【Todo】\
✔download \
✔anticipation\
✔unnerve\
✔intimidate\
✔frisk\
✔trace\
✔silvally\
✔arceus\
✔match-up switch-\
is to ==

2022.5.2

【Add】\
Justified\
Steadfast\
Fake Out\
First Impression

【Todo】\
✔Trick\
✔Sucker Punch\
✔Pain Split\
✔Choice Items

【ToFix】\
✔Faint over and over!

2022.5.3

【Todo】\
✔Own Tempo\
✔Vital Spirit\
✔Healing Wish\
✔Synthesis\
✔Water Bubble\
✔Skill Link

2022.5.4

【Add】\
Mega

【Todo】\
✔Roost\
✔Z-move\
✔Ability log in utils\
✔Berry\
✔struggle\
✔Ditto

2022.5.5

【Add】\
heal bell\
vstatus\
black sludge\
magic guard\
confusion hit self\
Infiltrator\
light screen reflect\
confusion hit\
brick break wall\
nightmare

【Todo】\
✔Gravity [immue judge]\
✔sleep talk

2022.5.6

【Add】\
all gen7 ou abilities\
water shuriken ash\
mega seq

【Todo】\
破格时机

2022.5.7

【Add】\
Prankster\
natural cure

【Todo】\
✔wish\
✔roar\
✔change move type before effecting\
✔z move not effected by skin

【ToFix】\
Wrong struggle

2022.5.8

【Add】\
Arceus Z Inner Focus\
moxie\
magician, pickpocket\
heatproof\
gooey\
insomnia\
weak armor\
rock head\
heavy/light metal\
Poison Touch\
Shield dust\
oblivious\
Illusion\
Emergency Exit

【ToFix】\
✔Partiallytrapped\
✔mind blown\
✔damp

2022.5.9

【Add】\
Arranged code

【Todo】\
✔Natural Gift\
Soak etc.

2022.5.11

【Todo】\
embargo log

【ToFix】\
subsitute judge->whether damaged dealt to true body

2022.5.13

【Todo】\
✔Cloud Nine

2022.7.23

【Add】\
heartswap
powerswap
guardswap
speedswap

【ToFix】\
landorus switch on bug(maybe alakazam trace bug?fixed)

2025.6.2

【Add】\
(new branch server)Split out client code which only interactive with game object\
Fix alakazam trace bug

2025.6.5

【Add】\
(new branch online)Built server and client for online gaming, compatible with current modes

【ToFix】\
✔foe pivot still display when fainted

2025.6.5

【Add】\
server support multi-games

【ToFix】\
✔client disconnect(socket peer port changes every connection)\
✔black HP bar before game start

2025.6.11

【Add】\
enable login and reconnect
enable redis store userinfo and log

【ToFix】\
1. Solar Beam 2nd round can use z-move\
2. thunder punch and paralyse elec-mons\
3. login after game finished still in last game\
4. magic guard no status(e.g burn) hp loss but hurt log
</details>
