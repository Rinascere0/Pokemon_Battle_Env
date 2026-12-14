"""Tests of the characters of the reading AI and of the league they play.

Run from the repository root::

    python -m unittest tests.test_genius_styles -v

``ai/genius_ai/temperament.py`` holds, for every character of
``GeniusPlayer``, the constants that do not change with the opponent: what it
believes at the start, how much more a read has to be worth than the plain
play, how fast it learns, how wide it mixes.  Here they are checked on paper
and on the fire-against-grass example of ``tests/test_genius_ai.py``, and
``ai/league.py`` on made-up results.
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.genius_ai import belief as bl                                   # noqa: E402
from ai.genius_ai import temperament as tm                              # noqa: E402
from ai.genius_ai.brain import GeniusAI                                 # noqa: E402
from lib.read_team import parse_team_sheet                               # noqa: E402
import main.game as game_mod                                             # noqa: E402
from main.game import build_ai                                           # noqa: E402
from main.player import GeniusPlayer, RandomPlayer, SmartPlayer           # noqa: E402
from tests.fixtures import (                                                                   # noqa: E402
                                 PRESETS, REAL_RANDOM, _action_of, _live_state, _send_leads,
                                 quiet)
from ai import league as ai_league                                               # noqa: E402
from ai.arena import SyncGame, load_player                         # noqa: E402

STYLES = ('balanced', 'gambler', 'steady', 'fox', 'chameleon')
FODDER = ('Magikarp @ Leftovers\nAbility: Swift Swim\nEVs: 252 HP\nAdamant Nature\n'
          '- Splash\n- Tackle\n- Flail\n- Bubble')
# my fire type has nothing that hurts a water type; my grass type beats it
FIRE_LEAD = '\n\n'.join([
    'Charizard @ Life Orb\nAbility: Blaze\nEVs: 252 SpA / 4 SpD / 252 Spe\nTimid Nature\n'
    '- Flamethrower\n- Fire Blast\n- Roost\n- Will-O-Wisp',
    'Sceptile @ Life Orb\nAbility: Overgrow\nEVs: 252 SpA / 4 SpD / 252 Spe\nTimid Nature\n'
    '- Energy Ball\n- Giga Drain\n- Dragon Pulse\n- Focus Blast',
    FODDER, FODDER, FODDER, FODDER])
# a grass type the fire type knocks out, with a water type waiting on the bench
GRASS_LEAD = '\n\n'.join([
    'Lilligant @ Life Orb\nAbility: Chlorophyll\nEVs: 252 SpA / 4 SpD / 252 Spe\nTimid Nature\n'
    '- Giga Drain\n- Sleep Powder\n- Petal Dance\n- Synthesis',
    'Swampert @ Leftovers\nAbility: Torrent\nEVs: 252 HP / 252 Atk\nAdamant Nature\n'
    '- Earthquake\n- Waterfall\n- Ice Punch\n- Stealth Rock',
    FODDER, FODDER, FODDER, FODDER])
# (stay, switch): how each kind of opponent is expected to reply in a made-up position
DIST = {bl.WILD: [0.9, 0.1], bl.MOODY: [0.6, 0.4], bl.SOLID: [0.1, 0.9], bl.CANNY: [0.3, 0.7]}
READ = 'switch Sceptile'   # the read: to answer the Swampert the foe is expected to bring in
EAGER = ('gambler', 'balanced', 'steady', 'fox')      # from the readiest character to the most wary


def _thinking(share, other=bl.WILD):
    """A belief of ``share`` in a thinking foe (solid), sure it is of the ``other`` kind for the rest."""
    return [share * (0.94 if h == bl.SOLID else 0.03) + (1.0 - share) * (0.94 if h == other else 0.03)
            for h in bl.TYPES]


def _fire_vs_grass(style, belief, **character):
    """One decision of ``style`` in the example under ``belief``.

    Returns ``(action, how far the read is ahead of the best other play, report)``.
    """
    me = GeniusPlayer(style=style, seed=1, **character)
    me.ai.time_budget = float('inf')                  # every sample, whatever the machine is doing
    foe = RandomPlayer()
    game = SyncGame([me, foe])
    with contextlib.redirect_stdout(io.StringIO()):
        for player, text in ((me, FIRE_LEAD), (foe, GRASS_LEAD)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.g.env)
            player.set_team = lambda: None               # the teams are already in place
        _send_leads(game)
        me.ai.types = list(belief)
        action = _action_of(me)
    assert (me.ai.errors, me.ai.engine_errors) == (0, 0)
    options = dict((name, value) for value, name in me.ai.last_report['options'])
    return action, options[READ] - max(v for n, v in options.items() if n != READ), me.ai.last_report


def _seen(style, what, times):
    """The belief of ``style`` after the foe switched out (``what`` 1) or stayed in (0) ``times`` times."""
    t, w = tm.of(style), list(tm.of(style).prior)
    for _ in range(times):
        w = bl.explained(w, DIST, what, t)
    return w


def _marker(test_process):
    """The file whose absence lets a worker of the test process ``test_process`` die.

    One per test process.  It had one fixed name in the temp dir, so of two
    test processes on one machine (two checkouts, two sessions) one found the
    other's marker: its worker never died, and the game was never played again.
    """
    return os.path.join(tempfile.gettempdir(), 'test_genius_styles_dead_worker_%d' % test_process)


def _play_or_die(index, job, where):
    """What a worker of the league runs in one test: it dies on game 2, the first time it gets it."""
    where[os.getpid()] = index
    time.sleep(1.0)                    # long enough for the league to have seen this worker
    marker = _marker(os.getppid())     # the league spawns its pool from the test process
    if index == 2 and not os.path.exists(marker):
        with open(marker, 'w'):
            pass
        os._exit(3)
    where.pop(os.getpid(), None)
    return {'index': index, 'sides': list(job[:2])}


class CharacterTests(unittest.TestCase):
    """The characters on paper."""

    def test_every_character_can_be_played_with(self):
        self.assertEqual(tuple(tm.STYLES), STYLES)
        for name, t in tm.STYLES.items():
            t.check()
            self.assertEqual(t.name, name)

    def test_the_default_is_the_balanced_character(self):
        self.assertEqual((tm.of(None).name, tm.of('balanced').name), ('balanced', 'balanced'))
        t = GeniusPlayer().ai.t
        balanced = ('balanced', bl.PRIOR, (0.05, 0.35), (0.012, 0.006, 0.03), bl.LEARN, bl.NOISE, bl.FLOOR,
                    bl.DRIFT, 0.0)
        self.assertEqual((t.name, t.prior, t.alpha, t.mix, t.learn, t.noise, t.floor, t.drift, t.read_hurdle),
                         balanced)

    def test_every_player_gets_its_own_copy(self):
        mine, yours = tm.of('gambler'), tm.of('gambler')
        mine.learn = 0.1
        self.assertEqual((yours.learn, tm.of('gambler').learn), (0.5, 0.5))
        self.assertEqual(tm.STYLES['gambler'].learn, 0.5)

    def test_single_traits_can_be_replaced(self):
        t = tm.of('steady', read_hurdle=0.0, prior=[0.4, 0.2, 0.3, 0.1])
        self.assertEqual((t.read_hurdle, t.name, t.prior), (0.0, 'steady', (0.4, 0.2, 0.3, 0.1)))
        self.assertEqual(t.alpha, tm.STYLES['steady'].alpha)
        ai = GeniusAI(style='fox', deep=False, mix=(0.02, 0.006, 0.03))
        self.assertEqual((ai.t.name, ai.deep, ai.t.mix, ai.types), ('fox', False, (0.02, 0.006, 0.03),
                                                                    list(tm.STYLES['fox'].prior)))
        self.assertTrue(GeniusAI(style='fox').deep)

    def test_an_unknown_style_or_trait_is_refused(self):
        with self.assertRaises(ValueError):
            tm.of('wizard')
        with self.assertRaises(ValueError):
            GeniusPlayer(style='wizard')
        with self.assertRaises(TypeError):
            tm.of('gambler', mood='cheerful')

    def test_a_character_that_can_not_be_played_is_refused(self):
        for bad in ({'prior': (0.3, 0.2, 0.3, 0.5)}, {'prior': (0.3, 0.2, 0.3, -0.1)}, {'alpha': (0.4, 0.2)},
                    {'mix': (0.01, 0.0, 0.03)}, {'learn': 0.0}, {'noise': 1.0}, {'drift': 1.0},
                    {'floor': 0.3}):
            with self.assertRaises(ValueError, msg=bad):
                tm.of('balanced', **bad)

    def test_learning_without_a_character_is_the_balanced_one(self):
        self.assertEqual(bl.explained(list(bl.PRIOR), DIST, 1, tm.of('balanced')),
                         bl.explained(list(bl.PRIOR), DIST, 1))
        self.assertEqual(bl.stayed(list(bl.PRIOR), DIST, [1], tm.of('balanced')),
                         bl.stayed(list(bl.PRIOR), DIST, [1]))


class LearningTests(unittest.TestCase):
    """Who believes what after what it has seen."""

    def test_the_chameleon_makes_up_its_mind_fastest(self):
        """No expectations, every action taken at face value: the kind the foe ruled out is gone soonest."""
        stayed, switches = _seen('chameleon', 0, 3), _seen('chameleon', 1, 3)
        self.assertGreater(stayed[0], 0.65)
        self.assertLess(stayed[2], _seen('balanced', 0, 3)[2] - 0.02)          # a reader: written off sooner
        self.assertLess(switches[0], _seen('balanced', 1, 3)[0] - 0.02)        # a stayer likewise
        self.assertGreater(switches[2] + switches[3], 0.8)        # surely a reader of some level

    def test_the_steady_keeps_its_doubt_longest(self):
        """Three moves in the same direction convince the others before it."""
        for what, kind in ((0, bl.SOLID), (1, bl.WILD)):
            doubt = lambda style: _seen(style, what, 3)[bl.TYPES.index(kind)]
            self.assertGreater(doubt('steady'), doubt('balanced') + 0.02)
            self.assertGreater(doubt('balanced'), doubt('chameleon') + 0.02)

    def test_the_gambler_goes_on_expecting_a_sensible_foe(self):
        """A foe that stayed in does not put it off: it falls back to a foe that thinks."""
        for times in (1, 2):
            w = _seen('gambler', 0, times)
            self.assertEqual(w.index(max(w)), 2, times)
        self.assertEqual(_seen('balanced', 0, 2).index(max(_seen('balanced', 0, 2))), 0)
        self.assertGreater(_seen('gambler', 1, 1)[2], 0.7)

    def test_the_fox_goes_on_expecting_a_counter_reader(self):
        # even after the foe switched out four times
        self.assertGreater(_seen('fox', 1, 4)[3], 0.4)
        self.assertLess(_seen('balanced', 1, 4)[3], 0.35)


class ReadingTests(unittest.TestCase):
    """The fire-against-grass example, played by every character."""

    @quiet
    def test_the_gambler_reads_before_it_has_seen_anything(self):
        action, gap, _ = _fire_vs_grass('gambler', tm.STYLES['gambler'].prior)
        self.assertEqual(action, ('switch', 1))
        self.assertGreater(gap, 0.05)

    @quiet
    def test_the_others_play_straight_on_the_first_turn(self):
        for style in ('balanced', 'steady', 'fox', 'chameleon'):
            action, gap, _ = _fire_vs_grass(style, tm.STYLES[style].prior)
            self.assertEqual(action[0], 'move', style)
            self.assertIn(action[1], ('Flamethrower', 'Fire Blast'))
            self.assertLess(gap, -0.2, style)

    @quiet
    def test_the_surer_the_foe_the_readier_the_player(self):
        """At the same belief the read is worth more to the gambler than to the balanced player,
        to that one more than to the steady one, and to that one more than to the fox."""
        for solid in (0.6, 0.75):
            gaps = [_fire_vs_grass(style, _thinking(solid))[1] for style in EAGER]
            self.assertGreater(gaps[0], gaps[1] + 0.02, solid)
            self.assertGreater(gaps[1], gaps[2] + 0.05, solid)
            self.assertGreater(gaps[2], gaps[3] + 0.03, solid)
        order = ('gambler', 'balanced', 'chameleon', 'steady', 'fox')
        gaps = [_fire_vs_grass(style, _thinking(0.9))[1] for style in order]
        self.assertEqual(gaps, sorted(gaps, reverse=True))          # chameleon and balanced alike

    @quiet
    def test_the_gambler_reads_where_it_is_worth_nothing_yet(self):
        """70% sure of a thinking foe: to the others the read is worth no more than the knock-out."""
        self.assertEqual(_fire_vs_grass('gambler', _thinking(0.7))[0], ('switch', 1))
        for style in ('balanced', 'steady', 'fox'):
            self.assertEqual(_fire_vs_grass(style, _thinking(0.7))[0][0], 'move', style)

    @quiet
    def test_the_steady_reads_only_what_is_worth_a_lot(self):
        """78% sure of a thinking foe: the balanced player reads, the steady one takes the knock-out."""
        self.assertEqual(_fire_vs_grass('balanced', _thinking(0.78))[0], ('switch', 1))
        action, gap, _ = _fire_vs_grass('steady', _thinking(0.78))
        self.assertEqual((action[0], gap < -0.02), ('move', True))
        action, gap, _ = _fire_vs_grass('steady', _thinking(0.94))     # but a clear read is made
        self.assertEqual(action, ('switch', 1))
        self.assertGreater(gap, tm.STYLES['steady'].read_hurdle + 0.05)

    @quiet
    def test_the_fox_needs_the_foe_to_be_surest(self):
        """84% sure of a thinking foe: the steady player reads, the fox still takes the knock-out."""
        self.assertEqual(_fire_vs_grass('steady', _thinking(0.84))[0], ('switch', 1))
        self.assertEqual(_fire_vs_grass('fox', _thinking(0.84))[0][0], 'move')
        self.assertEqual(_fire_vs_grass('fox', _thinking(0.94))[0], ('switch', 1))

    @quiet
    def test_the_chameleon_reads_earlier_because_it_learned_earlier(self):
        """Three switches seen: the chameleon is sure enough to read, the balanced player only after four."""
        self.assertEqual(_fire_vs_grass('chameleon', _seen('chameleon', 1, 3))[0], ('switch', 1))
        self.assertEqual(_fire_vs_grass('balanced', _seen('balanced', 1, 3))[0][0], 'move')
        self.assertEqual(_fire_vs_grass('balanced', _seen('balanced', 1, 4))[0], ('switch', 1))
        for style in ('steady', 'fox'):
            self.assertEqual(_fire_vs_grass(style, _seen(style, 1, 4))[0][0], 'move', style)

    def test_a_read_pays_its_hurdle_and_a_tie_is_no_read(self):
        scores, straight = [0.50, 0.48, 0.30], [0.30, 0.52, 0.45]      # the second play is the straight one
        self.assertEqual(GeniusAI()._hurdled(scores, straight), (scores, [True, False, True]))
        for style in ('steady', 'gambler'):
            hurdle = tm.STYLES[style].read_hurdle
            self.assertEqual(GeniusAI(style=style)._hurdled(scores, straight)[0],
                             [0.5 - hurdle, 0.48, 0.3 - hurdle])
        tied = GeniusAI()._hurdled(scores, [0.30, 0.52, 0.519])
        self.assertEqual(tied[1], [True, False, False])               # a second attack as good as the first
        self.assertEqual(GeniusAI()._hurdled(scores, [0.30, 0.40, 0.45])[1], [True, True, False])

    @quiet
    def test_the_report_names_the_character_and_says_whether_it_read(self):
        self.assertEqual(_fire_vs_grass('gambler', tm.STYLES['gambler'].prior)[2]['style'], 'gambler')
        self.assertTrue(_fire_vs_grass('gambler', tm.STYLES['gambler'].prior)[2]['read'])
        self.assertFalse(_fire_vs_grass('steady', tm.STYLES['steady'].prior)[2]['read'])
        self.assertTrue(_fire_vs_grass('balanced', _thinking(1.0))[2]['read'])


class PlayerTests(unittest.TestCase):
    """The computer opponent of the game: ``AI_LEVEL`` in ``main/game.py``."""

    def setUp(self):
        self.level, self.state = game_mod.AI_LEVEL, REAL_RANDOM.getstate()

    def tearDown(self):
        game_mod.AI_LEVEL = self.level
        REAL_RANDOM.setstate(self.state)

    def test_genius_draws_a_character_from_the_league(self):
        """``AI_LEVEL = 'genius'``: every computer player gets one character of the league, at random."""
        game_mod.AI_LEVEL = 'genius'
        self.assertEqual(set(tm.LEAGUE), set(STYLES))
        REAL_RANDOM.seed(4)
        players = [build_ai() for _ in range(200)]
        drawn = [player.ai.t.name for player in players]
        self.assertEqual(set(drawn), set(STYLES))                   # all of them, over 200 players
        self.assertGreater(min(drawn.count(style) for style in STYLES), 10)
        for player in players[:3]:
            self.assertIsInstance(player, GeniusPlayer)

    def test_a_character_is_chosen_by_name(self):
        """``AI_LEVEL = 'genius-gambler'`` (or just ``'gambler'``): the computer opponent plays that character."""
        for style in STYLES:
            for level in (style, 'genius-' + style, ' Genius_' + style.upper()):
                game_mod.AI_LEVEL = level
                player = build_ai()
                self.assertIsInstance(player, GeniusPlayer)
                self.assertEqual(player.ai.t.name, style, level)
        game_mod.AI_LEVEL = 'smart'
        self.assertIsInstance(build_ai(), SmartPlayer)

    def test_an_unknown_level_is_refused(self):
        for level in ('wizard', 'genius-wizard', 'geniuses'):
            game_mod.AI_LEVEL = level
            with self.assertRaises(ValueError, msg=level):
                build_ai()

    def test_the_game_says_which_character_it_gave_each_computer_player(self):
        game_mod.AI_LEVEL = 'genius-fox'
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            game = game_mod.Game(game_id=0, mode='test')
        self.assertEqual([type(p) for p in game.players], [GeniusPlayer, GeniusPlayer])
        self.assertEqual([p.ai.t.name for p in game.players], ['fox', 'fox'])
        self.assertEqual(out.getvalue().count('plays genius/fox'), 2)

    def test_the_arena_builds_them_too(self):
        for style in STYLES:
            self.assertEqual(load_player('GeniusPlayer@' + style).ai.t.name, style)
        shallow = load_player('GeniusPlayer@shallow')
        self.assertEqual((shallow.ai.t.name, shallow.ai.deep), ('balanced', False))
        self.assertTrue(load_player('GeniusPlayer@gambler').ai.deep)
        self.assertIsInstance(load_player('SmartPlayer'), SmartPlayer)


class LiveGameTests(unittest.TestCase):
    """Whole battles through the engine loop: every character plays legally and touches nothing."""

    @staticmethod
    def _game(spec_a, spec_b, teams, seed):
        """A game of two arena specs played to the end, the same one every time.

        The engine's randomness is seeded and the AIs get no time budget: on a
        busy machine they would take fewer samples and decide differently.
        """
        state = REAL_RANDOM.getstate()
        REAL_RANDOM.seed(seed)
        try:
            players = [load_player(spec_a, seed, teams[0], 4), load_player(spec_b, seed + 1, teams[1], 4)]
            for player in players:
                if getattr(player, 'ai', None) is not None:
                    player.ai.time_budget = float('inf')
            game = SyncGame(players)
            with contextlib.redirect_stdout(io.StringIO()):
                result = game.run()
        finally:
            REAL_RANDOM.setstate(state)
        return result, game, players

    @quiet
    def test_every_character_plays_a_whole_game(self):
        for style in STYLES:
            result, game, (mine, other) = self._game('GeniusPlayer@' + style, 'RandomPlayer', PRESETS[2:], 11)
            self.assertEqual(result, 'ok', style)
            self.assertEqual((mine.ai.errors, mine.ai.engine_errors), (0, 0), style)
            self.assertTrue(any(mine.alive), style)               # it won

    @quiet
    def test_a_league_game_never_breaks(self):
        result, game, (mine, other) = self._game('GeniusPlayer@gambler', 'GeniusPlayer@fox', PRESETS[2:], 6)
        self.assertIn(result, ('ok', 'timeout'))        # a stall is possible, an abort is not
        for player in (mine, other):
            self.assertEqual((player.ai.errors, player.ai.engine_errors), (0, 0))
            self.assertTrue(0.0 <= max(player.ai.types) <= 1.0)
        self.assertEqual((mine.ai.t.name, other.ai.t.name), ('gambler', 'fox'))

    @quiet
    def test_deciding_does_not_change_the_live_battle(self):
        checks = [0]

        def guard(fn):
            def wrapped(*args, **kwargs):
                before = _live_state(game)
                action = fn(*args, **kwargs)
                self.assertEqual(_live_state(game), before, 'the live battle changed during a decision')
                checks[0] += 1
                return action
            return wrapped

        state = REAL_RANDOM.getstate()
        REAL_RANDOM.seed(5)
        try:
            mine = load_player('GeniusPlayer@chameleon', 5, PRESETS[1], 4)
            other = load_player('RandomPlayer', 6, PRESETS[0], None)
            mine.ai.decide_action = guard(mine.ai.decide_action)
            mine.ai.decide_switch = guard(mine.ai.decide_switch)
            game = SyncGame([mine, other])
            with contextlib.redirect_stdout(io.StringIO()):
                result = game.run()
        finally:
            REAL_RANDOM.setstate(state)
        self.assertEqual(result, 'ok')
        self.assertGreater(checks[0], 10)


class LeagueTests(unittest.TestCase):
    """``ai/league.py`` on made-up results."""

    BALANCED, GAMBLER, SMART = 'GeniusPlayer@balanced', 'GeniusPlayer@gambler', 'SmartPlayer'
    SPECS = [BALANCED, GAMBLER, SMART]

    @staticmethod
    def _game(spec_a, spec_b, winner, plays=((0, 0), (0, 0)), reason='ok'):
        """One game as ``ai.arena.play_one`` reports it.

        ``winner`` is the side that won (0 or 1), None if nobody did;
        ``plays[side]`` is (reads, straight plays) of a reading AI on that side.
        """
        trace = []
        for side, (reads, straight) in enumerate(plays):
            trace += [(1, side, {'read': True})] * reads + [(2, side, {'read': False})] * straight
        # per side: failed, no effect, switches, missed, KOs suffered
        return {'sides': [spec_a, spec_b], 'winner': winner, 'reason': reason, 'think': [1.0, 2.0],
                'calls': [4, 4], 'errors': [0, 1], 'stats': [1, 0, 2, 0, 3, 0, 1, 3, 0, 2], 'trace': trace}

    def test_players_are_named_by_their_character(self):
        self.assertEqual(ai_league.spec_of('gambler'), 'GeniusPlayer@gambler')
        self.assertEqual(ai_league.spec_of('SmartPlayer'), 'SmartPlayer')
        self.assertEqual(ai_league.spec_of('main.player:AlphaPlayer'), 'main.player:AlphaPlayer')
        self.assertEqual(ai_league.short('GeniusPlayer@gambler'), 'gambler')
        self.assertEqual(ai_league.short('main.player:AlphaPlayer'), 'AlphaPlayer')
        default = [ai_league.spec_of(name) for name in ai_league.DEFAULT_PLAYERS.split(',')]
        self.assertEqual(sorted(default), sorted(['GeniusPlayer@' + s for s in STYLES] + ['SmartPlayer']))

    def test_every_pair_plays_the_same_teams_from_both_sides(self):
        jobs = ai_league.make_jobs(self.SPECS, 2, [3, 17, 42], 1)
        self.assertEqual(len(jobs), 3 * 2 * 2)                 # 3 pairs of players, 2 team pairs, both seats
        self.assertEqual(jobs, ai_league.make_jobs(self.SPECS, 2, [3, 17, 42], 1))
        for first, second in zip(jobs[::2], jobs[1::2]):
            a, b, _, ta, tb, _ = first
            self.assertEqual(second[:2], (b, a))
            self.assertEqual(second[3:5], (tb, ta))
        pairs = set(tuple(sorted((job[0], job[1]))) for job in jobs)
        self.assertEqual(len(pairs), 3)
        self.assertTrue(all(job[3] in (3, 17, 42) and job[4] in (3, 17, 42) for job in jobs))

    def test_the_table_counts_what_was_won_and_read(self):
        results = [
            self._game(self.GAMBLER, self.SMART, 0, ((2, 1), (0, 0))),     # the gambler won, and read twice
            self._game(self.SMART, self.GAMBLER, 1, ((0, 0), (1, 1))),     # the gambler won (side 1)
            self._game(self.GAMBLER, self.SMART, 0),                       # the gambler won
            self._game(self.SMART, self.GAMBLER, 0),                       # SmartPlayer won
            self._game(self.BALANCED, self.SMART, None, reason='timeout'),  # not finished
            self._game(self.SMART, self.BALANCED, 0),                      # SmartPlayer won
        ]
        summary = ai_league.summarize(self.SPECS, results)
        wins = summary['wins']
        self.assertEqual((wins[1][2], wins[2][1], wins[0][2], wins[2][0], wins[0][1], wins[1][0]),
                         (3, 1, 0, 1, 0, 0))
        self.assertEqual((summary['undecided'][0][2], summary['undecided'][2][0], summary['undecided'][1][2]),
                         (1, 1, 0))
        self.assertEqual(summary['reasons'], {'timeout': 1})
        gambler, smart = summary['per'][1], summary['per'][2]
        self.assertEqual((gambler['games'], gambler['switches'], gambler['failed'], gambler['kos']),
                         (4, 10, 2, 10))
        self.assertEqual((gambler['choices'], gambler['reads']), (5, 3))      # only its own decisions count
        self.assertEqual((smart['choices'], smart['reads']), (0, 0))          # the smart AI does not read
        self.assertEqual((smart['games'], smart['errors']), (6, 3))
        text = ai_league.render(self.SPECS, summary, 1, 1)
        standings = text[:text.index('Wins of the row')]          # by games won of those decided
        self.assertLess(standings.index('gambler'), standings.index('SmartPlayer'))
        self.assertLess(standings.index('SmartPlayer'), standings.index('balanced'))
        self.assertIn('75.0%', standings)
        self.assertIn('3/4', text)                                # the gambler against SmartPlayer
        self.assertIn('1/1', text)                                # SmartPlayer against the balanced player
        self.assertIn('balanced vs SmartPlayer: 1', text)
        self.assertIn('AI internal errors: 6', text)
        clean = ai_league.render(self.SPECS, ai_league.summarize(self.SPECS, results[:4]), 1, 1)
        self.assertIn('Unfinished games: none', clean)
        self.assertNotIn('AI internal errors: 6', clean)

    @quiet
    def test_the_games_are_played_and_the_progress_is_reported(self):
        seen = []
        jobs = ai_league.make_jobs(['RandomPlayer', 'AlphaPlayer'], 2, list(PRESETS[:2]), 1)
        results = ai_league.run_jobs(jobs, 1, lambda done, total: seen.append((done, total)))
        self.assertEqual(len(results), 4)
        self.assertEqual(seen, [(0, 4), (1, 4), (2, 4), (3, 4), (4, 4)])
        self.assertTrue(all(r['sides'] in (['RandomPlayer', 'AlphaPlayer'], ['AlphaPlayer', 'RandomPlayer'])
                            for r in results))

    @quiet
    def test_saved_games_are_not_played_again(self):
        """A league that was interrupted continues with the games that are missing."""
        jobs = ai_league.make_jobs(['RandomPlayer', 'AlphaPlayer'], 2, list(PRESETS[:2]), 1)
        with tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False) as handle:
            path = handle.name
        try:
            first = ai_league.run_jobs(jobs[:2], 1)
            with open(path, 'w', encoding='utf-8') as handle:
                for index, result in enumerate(first):
                    ai_league.save_result(handle, index, result)
                handle.write('{"cut short')                 # the league was killed while writing
            self.assertEqual(sorted(ai_league.load_results(path)), [0, 1])
            kept = []
            results = ai_league.run_jobs(jobs, 1, done=ai_league.load_results(path),
                                         keep=lambda index, result: kept.append(index))
            self.assertEqual([r['sides'] for r in results[:2]], [r['sides'] for r in first])
            self.assertEqual([r['seed'] for r in results[:2]], [r['seed'] for r in first])
            self.assertEqual(kept, [2, 3])
            everything = dict((i, r) for i, r in enumerate(results))
            self.assertEqual(ai_league.run_jobs(jobs, 1, done=everything), results)   # nothing left to play
        finally:
            os.remove(path)

    @quiet
    def test_a_game_whose_worker_died_is_played_again(self):
        """A dead worker takes its game with it: the pool would wait for it for ever."""
        marker = _marker(os.getpid())
        if os.path.exists(marker):               # left behind by an earlier process of this number
            os.remove(marker)
        jobs = ai_league.make_jobs(['RandomPlayer', 'AlphaPlayer'], 2, list(PRESETS[:2]), 1)
        notes, kept = [], []
        try:
            results = ai_league.run_jobs(jobs, 2, note=notes.append,
                                         keep=lambda index, result: kept.append(index), play=_play_or_die)
        finally:
            if os.path.exists(marker):
                os.remove(marker)
        self.assertEqual([r['index'] for r in results], [0, 1, 2, 3])     # in the order of the games
        self.assertEqual(sorted(kept), [0, 1, 2, 3])
        self.assertEqual(len(notes), 1)
        self.assertIn('its worker died (exit code 3)', notes[0])
        self.assertIn('is played again', notes[0])
        self.assertIn('game 3 of 4 (RandomPlayer vs AlphaPlayer', notes[0])

    def test_two_test_runs_at_once_each_lose_their_own_worker(self):
        """The marker had one fixed name in the temp dir.  Of two test processes on one machine (two checkouts,
        two sessions) one then found the other's marker: its worker never died, and its case failed."""
        command = [sys.executable, '-m', 'unittest',
                   'tests.test_genius_styles.LeagueTests.test_a_game_whose_worker_died_is_played_again']
        runs = [subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                for _ in range(2)]
        errors = [run.communicate()[1] for run in runs]
        self.assertEqual([run.returncode for run in runs], [0, 0], errors)

    def test_a_game_that_could_not_be_played_counts_as_unfinished(self):
        job = (self.GAMBLER, self.SMART, 5, 20, 19, None)
        given_up = ai_league._unfinished(job, 'crash: its worker died (exit code 3)')
        self.assertEqual((given_up['winner'], given_up['sides']), (None, [self.GAMBLER, self.SMART]))
        summary = ai_league.summarize(self.SPECS, [given_up])
        self.assertEqual((summary['reasons'], summary['undecided'][1][2]), ({'crash': 1}, 1))
        table = ai_league.render(self.SPECS, ai_league.summarize(self.SPECS, []), 12, 1, missing=360)
        self.assertIn('(360 games not played yet)', table)
        self.assertIn('Unfinished games: none', table)


if __name__ == '__main__':
    unittest.main()
