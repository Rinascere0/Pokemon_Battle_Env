# -*- coding: utf-8 -*-
"""Tiers: a game is between two teams of one tier.

Every preset belongs to a tier by its number (``data/teams.py``).  Before the teams are
dealt a game deals its tier (``Game.give_tier``), and every random team is drawn from it.  The
tools that pair random teams pair teams of one tier; on a pool of one tier they deal the games
they always did.

Run from the repository root::

    python -m unittest tests.test_tiers -v
"""
import base64
import contextlib
import importlib.util
import io
import os
import random
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai import gallery                                                   # noqa: E402
from data import teams as read_team# noqa: E402

from data.teams import TeamParseError, preset_team_path

import session.game as game_mod # noqa: E402
import ai.players as player_mod # noqa: E402
from ai.players import AlphaPlayer, RandomPlayer # noqa: E402
from ui.dialogs.team_selection import TeamChoice, apply_team_wire_to_my_player   # noqa: E402
from ui.ui_player import myPlayer                                 # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
# two presets of every tier
MIXED = [3, 17, 161, 200, 392, 500]


def quiet(fn):
    """The engine prints whatever it builds; keep that out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def signature(pkms):
    """What tells one team from another: its six Pokemon with item, ability, nature and moves."""
    return tuple((p.name, p.item, p.ability, p.nature, tuple(p.moves)) for p in pkms)


_TIERS_OF = {}


def tiers_of(pkms):
    """The tiers of the presets a loaded team is one of (``[]`` when it is none of them).

    No preset of one tier has the team of another, so a team names its tier.
    """
    if not _TIERS_OF:
        for tid in read_team.list_preset_team_ids():
            with contextlib.redirect_stdout(io.StringIO()):
                key = signature(read_team.read_team_by_id(tid))
            tiers = _TIERS_OF.setdefault(key, [])
            if read_team.preset_tier(tid) not in tiers:
                tiers.append(read_team.preset_tier(tid))
    return _TIERS_OF.get(signature(pkms), [])


def tier_of_random_team(**kwargs):
    """The tier of the team ``read_team(tid=0, **kwargs)`` draws: it prints the preset's number."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        read_team.read_team(tid=0, **kwargs)
    return read_team.preset_tier(int(said.getvalue().splitlines()[1]))


def pin_random_tier(other_than):
    """Makes the draw of a random tier (``Game.give_tier`` with nothing asked for) come out as a
    tier other than ``other_than``, and leaves every other draw alone: a test that expects
    ``other_than`` then fails for sure when the game falls back to the draw."""
    real = random.choice
    drawn = next(tier for tier in read_team.TIERS if tier != other_than)
    return patch.object(random, 'choice', lambda seq: drawn if tuple(seq) == tuple(read_team.TIERS) else real(seq))


class NoRandom(object):
    """A generator that must not be used: a pool of one tier costs no random number."""

    def choice(self, *args, **kwargs):
        raise AssertionError('a random number was drawn for a pool of one tier')


class PresetTierTests(unittest.TestCase):
    """Which tier a preset is of, and what a random draw gets to choose from."""

    def test_the_tiers_and_what_belongs_to_them(self):
        self.assertEqual(read_team.TIERS, ('ou', 'ubers', 'uu'))
        self.assertEqual(read_team.TIER_LABELS, {'ou': 'OU', 'ubers': 'Ubers', 'uu': 'UU'})
        for tid, tier in ((1, 'ou'), (152, 'ou'), (153, 'ubers'), (391, 'ubers'), (392, 'uu'), (501, 'uu')):
            self.assertEqual(read_team.preset_tier(tid), tier, tid)
        self.assertEqual(read_team.preset_tier('161'), 'ubers')
        self.assertEqual([read_team.preset_tier(tid) for tid in (0, 502, 900, -5)], [None] * 4)

    def test_every_preset_is_on_the_list_of_exactly_one_tier(self):
        all_ids = read_team.list_preset_team_ids()
        self.assertEqual(all_ids, sorted(set(all_ids)))
        listed = []
        for tier in read_team.TIERS:
            mine = read_team.list_preset_team_ids(tier)
            first, last = read_team.PRESET_TIERS[tier]
            self.assertEqual(mine, [tid for tid in all_ids if first <= tid <= last], tier)
            self.assertEqual((mine[0], mine[-1]), (first, last), tier)        # whole at both ends
            listed += mine
        self.assertEqual(sorted(listed), all_ids)

    @quiet
    def test_a_random_team_is_drawn_from_the_tier_asked_for(self):
        random.seed(2026)
        for tier in read_team.TIERS:
            for _ in range(12):
                self.assertEqual(tier_of_random_team(tier=tier), tier)
        self.assertIn(tier_of_random_team(), read_team.TIERS)      # no tier asked for: any preset, as before

    def test_a_tier_that_does_not_exist_is_refused(self):
        with self.assertRaises(TeamParseError):
            read_team.list_preset_team_ids('nu')
        with self.assertRaises(TeamParseError):
            tier_of_random_team(tier='nu')

    @quiet
    def test_a_tier_without_presets_says_which_one(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(read_team, 'path', folder):
            with self.assertRaisesRegex(TeamParseError, 'UU'):
                read_team.read_team(tid=0, tier='uu')

    @quiet
    def test_a_preset_given_by_its_number_is_loaded_whatever_the_tier(self):
        """The tier decides the random draw only: a team asked for by number is never refused."""
        for tid in (392, 161):
            with contextlib.redirect_stdout(io.StringIO()):
                by_number = read_team.read_team(tid, tier='ou')
                plain = read_team.read_team_by_id(tid)
            self.assertEqual(signature(by_number), signature(plain))


class PoolOfOneTierTests(unittest.TestCase):
    """``pool_of_one_tier``: what the tools draw a pair of teams from."""

    def test_a_pool_of_one_tier_is_left_as_it_is(self):
        for ids in ([3, 17], (3, 17), [392, 500], [], [1, 2, 3]):
            self.assertIs(read_team.pool_of_one_tier(NoRandom(), ids), ids)

    def test_two_teams_of_a_mixed_pool_are_of_one_tier(self):
        seen = set()
        for seed in range(300):
            rng = random.Random(seed)
            pool = read_team.pool_of_one_tier(rng, MIXED)
            self.assertEqual(len({read_team.preset_tier(tid) for tid in pool}), 1, seed)
            seen |= {read_team.preset_tier(tid) for tid in pool}
            for _ in range(20):
                a, b = rng.choice(pool), rng.choice(pool)
                self.assertEqual(read_team.preset_tier(a), read_team.preset_tier(b))
        self.assertEqual(seen, set(read_team.TIERS))

    def test_a_preset_of_no_tier_meets_no_other_team(self):
        rng = random.Random(1)
        for _ in range(200):
            self.assertNotIn(900, read_team.pool_of_one_tier(rng, [3, 17, 900]))
        self.assertEqual(read_team.pool_of_one_tier(rng, [900, 901]), [900, 901])    # among themselves when only them


class DealtTierTests(unittest.TestCase):
    """``Game.give_tier``: the tier a game deals its seats before they take their teams."""

    @staticmethod
    def game_with(*players):
        """A game whose seats are ``players``; no thread is started."""
        with contextlib.redirect_stdout(io.StringIO()):
            game = game_mod.Game(mode='test', ai_level='random')
        game.players = []
        for uid, player in enumerate(players):
            player.set_game(game, uid, game.env, game.log)
            game.players.append(player)
        return game

    @staticmethod
    def human(choice):
        player = myPlayer()
        player.apply_team_choice(choice)
        return player

    def test_two_seats_that_ask_for_nothing_get_one_random_tier(self):
        game = self.game_with(RandomPlayer(), RandomPlayer())
        self.assertEqual([player.team_tiers() for player in game.players], [(None, None)] * 2)
        with patch.object(game_mod.random, 'choice', return_value='ubers') as choice:
            game.give_tier()
        self.assertEqual(tuple(choice.call_args[0][0]), read_team.TIERS)     # the tiers are what is drawn from
        self.assertEqual((game.match_tier, game.players[0].team_tier, game.players[1].team_tier),
                         ('ubers',) * 3)

    @quiet
    def test_every_computer_player_takes_its_team_from_the_tier_dealt(self):
        for level in ('random', 'beta', 'alpha', 'smart', 'genius'):
            players = [game_mod.build_ai(level), game_mod.build_ai(level)]
            game = self.game_with(*players)
            for tier in read_team.TIERS:
                with patch.object(game_mod.random, 'choice', return_value=tier):
                    game.give_tier()
                for player in players:
                    player.set_team()
                    self.assertEqual(tiers_of(player.pkms), [tier], (level, tier))

    @unittest.skipUnless(TORCH, 'torch is not installed')
    @quiet
    def test_the_network_player_takes_its_team_from_the_tier_dealt_too(self):
        import torch
        from ai.neural.player import NetPlayer
        self.addCleanup(torch.set_num_threads, torch.get_num_threads())   # a NetPlayer sets them to one
        for tier in read_team.TIERS:
            player = NetPlayer(net=object())                 # no checkpoint to load: the net is of no use here
            game = self.game_with(player)
            with patch.object(game_mod.random, 'choice', return_value=tier):
                game.give_tier()
            player.set_team()
            self.assertEqual(tiers_of(player.pkms), [tier])

    @unittest.skipUnless(TORCH, 'torch is not installed')
    @unittest.skipUnless(gallery.available(), gallery.NOT_HERE)
    @quiet
    def test_the_search_levels_take_their_team_from_the_tier_dealt_too(self):
        """The archive's search levels: real networks, the pair drawn at the build (so outside the draw of the
        tier, which patches the same ``random.choice``)."""
        import torch
        self.addCleanup(torch.set_num_threads, torch.get_num_threads())
        for level in ('search', 'qsearch'):
            player = game_mod.build_ai(level)                # the seed pair is drawn here, unpatched
            game = self.game_with(player)
            for tier in read_team.TIERS:
                with patch.object(game_mod.random, 'choice', return_value=tier):
                    game.give_tier()
                player.set_team()
                self.assertEqual(tiers_of(player.pkms), [tier], (level, tier))

    @quiet
    def test_what_the_human_chose_decides_the_tier_of_the_game(self):
        """A preset names its tier; a random team and a custom one ask for the tier chosen in the
        dialog.  The computer's random team follows.  The draw of a random tier is pinned to
        another tier, so that nothing here passes by luck."""
        with open(preset_team_path(3), encoding='utf-8') as f:
            ou_team = f.read()
        for choice, tier in ((TeamChoice(mode='preset', preset_id=392, tier='uu'), 'uu'),
                             (TeamChoice(mode='preset', preset_id=161, tier='ubers'), 'ubers'),
                             (TeamChoice(mode='random', tier='ou'), 'ou'),
                             (TeamChoice(mode='random', tier='uu'), 'uu'),
                             (TeamChoice(mode='text', showdown_text=ou_team, tier='ubers'), 'ubers')):
            computer, human = RandomPlayer(), self.human(choice)
            game = self.game_with(computer, human)
            with pin_random_tier(other_than=tier):
                game.give_tier()
            self.assertEqual((game.match_tier, computer.team_tier, human.team_tier), (tier,) * 3, choice)
            computer.set_team()
            human.set_team()
            self.assertEqual(tiers_of(computer.pkms), [tier], choice)
            if choice.mode == 'preset':                      # the human plays the team chosen, not a random one
                self.assertEqual(signature(human.pkms), signature(read_team.read_team_by_id(choice.preset_id)))
            elif choice.mode == 'random':                    # and a random one comes from the tier chosen
                self.assertEqual(tiers_of(human.pkms), [tier], choice)
            else:                                           # a custom team is played as it was given
                self.assertEqual(signature(human.pkms), signature(read_team.parse_team_sheet(ou_team)))

    @quiet
    def test_a_choice_without_a_tier_still_plays_one_tier(self):
        """A caller that hands no tier: the game draws one, and both sides draw their teams from it."""
        game = self.game_with(RandomPlayer(), self.human(TeamChoice(mode='random')))
        game.give_tier()
        self.assertIn(game.match_tier, read_team.TIERS)
        for player in game.players:
            player.set_team()
        self.assertEqual([tiers_of(player.pkms) for player in game.players], [[game.match_tier]] * 2)

    @quiet
    def test_a_random_team_follows_a_preset_the_other_seat_plays(self):
        """Two humans, one of whom plays preset 392 while the other asked for a random OU team:
        the game is of the preset's tier, and the random team follows it."""
        game = self.game_with(self.human(TeamChoice(mode='preset', preset_id=392, tier='uu')),
                              self.human(TeamChoice(mode='random', tier='ou')))
        with pin_random_tier(other_than='uu'):
            game.give_tier()
        self.assertEqual(game.match_tier, 'uu')
        game.players[1].set_team()
        self.assertEqual(tiers_of(game.players[1].pkms), ['uu'])

    @quiet
    def test_two_presets_of_different_tiers_are_played_as_chosen(self):
        """A team named by its number cannot change: of two such, the first seat's names the
        game's tier, and the other is played all the same."""
        game = self.game_with(self.human(TeamChoice(mode='preset', preset_id=392, tier='uu')),
                              self.human(TeamChoice(mode='preset', preset_id=3, tier='ou')))
        with pin_random_tier(other_than='uu'):
            game.give_tier()
        self.assertEqual(game.match_tier, 'uu')
        for player in game.players:
            player.set_team()
        self.assertEqual([tiers_of(player.pkms) for player in game.players], [['uu'], ['ou']])

    @quiet
    def test_the_fixed_team_of_the_old_ai_decides_the_tier_and_is_always_played(self):
        """``ai.players.test_team`` is the team a user sets AlphaPlayer to: it is played whatever
        tier the game dealt, and it is its tier the game takes."""
        with patch.object(player_mod, 'test_team', 7):
            alpha = AlphaPlayer()
            self.assertEqual(alpha.team_tiers(), ('ou', None))
            game = self.game_with(alpha, self.human(TeamChoice(mode='random', tier='uu')))
            with pin_random_tier(other_than='ou'):
                game.give_tier()
            self.assertEqual(game.match_tier, 'ou')                   # the fixed team's, not the one chosen
            game.players[1].set_team()
            self.assertEqual(tiers_of(game.players[1].pkms), ['ou'])
            alpha.team_tier = 'uu'
            alpha.set_team()
            self.assertEqual(tiers_of(alpha.pkms), ['ou'])
        with patch.object(player_mod, 'test_team', 900):
            self.assertEqual(AlphaPlayer().team_tiers(), (None, None))


class TeamWireTests(unittest.TestCase):
    """The team string a client hands to the server (``TeamChoice.to_wire``, read back by
    ``apply_team_wire_to_my_player``): the tier travels with the team, a string from before there
    were tiers still reads, and two seats of an online game play teams of one tier."""

    @staticmethod
    def read(wire):
        player = myPlayer()
        apply_team_wire_to_my_player(player, wire)
        return player

    @staticmethod
    def what(player):
        return (player._team_load_mode, player._team_preset_id, player._team_showdown_text, player._team_tier)

    def test_the_tier_travels_with_the_team(self):
        for choice in (TeamChoice(mode='random', tier='uu'),
                       TeamChoice(mode='preset', preset_id=392, tier='uu'),
                       TeamChoice(mode='text', showdown_text='a team', tier='ubers')):
            player = self.read(choice.to_wire())
            self.assertTrue(player._team_configured)
            self.assertEqual((player._team_load_mode, player._team_preset_id, player._team_showdown_text),
                             (choice.mode, choice.preset_id, choice.showdown_text), choice)
            named, chosen = player.team_tiers()
            self.assertEqual(named or chosen, choice.tier)
        self.assertEqual(TeamChoice(mode='random', tier='uu').to_wire(), 'RANDOM|uu')
        self.assertEqual(TeamChoice(mode='text', showdown_text='a team', tier='ubers').to_wire(), 'TEXT|ubers|YSB0ZWFt')
        self.assertEqual(TeamChoice(mode='preset', preset_id=392, tier='uu').to_wire(), 'PRESET|392')

    def test_the_strings_of_a_client_from_before_tiers_still_read(self):
        self.assertEqual(self.what(self.read('RANDOM')), ('random', None, None, None))
        self.assertEqual(self.what(self.read('')), ('random', None, None, None))
        self.assertEqual(self.what(self.read('PRESET|3')), ('preset', 3, None, None))
        self.assertEqual(self.what(self.read('TEXT|YSB0ZWFt')), ('text', None, 'a team', None))
        self.assertEqual(self.what(self.read('RANDOM|no such tier')), ('random', None, None, None))
        self.assertEqual(self.what(self.read('whatever|12')), ('random', None, None, None))

    @quiet
    def test_the_seats_of_an_online_game_play_teams_of_one_tier(self):
        """What the server does with the two strings: the game is of the tier a preset names,
        else of the tier the first seat chose, else of one drawn; a random team follows it."""
        with open(preset_team_path(3), encoding='utf-8') as f:
            ou_team = f.read()
        custom = 'TEXT|ubers|' + base64.b64encode(ou_team.encode('utf-8')).decode('ascii')
        for wires, tier, played in ((('RANDOM|uu', 'RANDOM|ou'), 'uu', ['uu', 'uu']),      # the first seat's choice
                                    (('RANDOM|ou', 'PRESET|392'), 'uu', ['uu', 'uu']),      # the named preset's
                                    ((custom, 'RANDOM|ou'), 'ubers', ['ou', 'ubers']),      # the custom team as given
                                    (('PRESET|3', 'PRESET|392'), 'ou', ['ou', 'uu']),       # two named: as chosen
                                    (('RANDOM', 'RANDOM|ou'), 'ou', ['ou', 'ou'])):         # one chose, one did not
            with contextlib.redirect_stdout(io.StringIO()):
                game = game_mod.Game(1, 'online')
                for wire in wires:
                    apply_team_wire_to_my_player(game.get_player(game.add_player()), wire)
            with pin_random_tier(other_than=tier):
                game.give_tier()
            for player in game.players:
                player.set_team()
            self.assertEqual(game.match_tier, tier, wires)
            self.assertEqual([tiers_of(player.pkms) for player in game.players], [[t] for t in played], wires)

    def test_online_tier_hierarchy_and_play_up_wire_roundtrip(self):
        """Pending issue 89: UU may play up into OU/Ubers (with a lower-tier recommendation notice);
        OU may play up into Ubers but never down into UU; Ubers may not play down into OU or UU."""
        from data.teams import (TIER_LABELS, TIER_ORDER, TIER_RANK,
                                allowed_match_tiers, can_play_in_tier, tier_mismatch_notice)
        from ui.setup_choices import parse_team_wire, tier_down_message, tier_mismatch_notice_zh

        self.assertEqual(TIER_ORDER, ('uu', 'ou', 'ubers'))
        self.assertEqual(TIER_RANK, {'uu': 0, 'ou': 1, 'ubers': 2})
        self.assertEqual(allowed_match_tiers('uu'), ('uu', 'ou', 'ubers'))
        self.assertEqual(allowed_match_tiers('ou'), ('ou', 'ubers'))
        self.assertEqual(allowed_match_tiers('ubers'), ('ubers',))

        for own in TIER_ORDER:
            for target in TIER_ORDER:
                allowed = TIER_RANK[own] <= TIER_RANK[target]
                self.assertEqual(can_play_in_tier(own, target), allowed, (own, target))
                notice_en = tier_mismatch_notice(own, target)
                notice_zh = tier_mismatch_notice_zh(own, target)
                if target == own or not allowed:
                    self.assertEqual((notice_en, notice_zh), ('', ''), (own, target))
                else:
                    self.assertIn(TIER_LABELS[own], notice_en)
                    self.assertIn(TIER_LABELS[target], notice_en)
                    self.assertIn(TIER_LABELS[own], notice_zh)
                    self.assertIn(TIER_LABELS[target], notice_zh)

        # Same-tier wire format is unchanged; play-up appends |match_tier.
        self.assertEqual(TeamChoice(mode='random', tier='uu').to_wire(), 'RANDOM|uu')
        self.assertEqual(TeamChoice(mode='random', tier='uu', match_tier='ou').to_wire(), 'RANDOM|uu|ou')
        self.assertEqual(TeamChoice(mode='random', match_tier='ou').to_wire(), 'RANDOM||ou')
        self.assertEqual(TeamChoice(mode='preset', preset_id=3).to_wire(), 'PRESET|3')
        self.assertEqual(TeamChoice(mode='preset', preset_id=3, match_tier='uu').to_wire(), 'PRESET|3')
        self.assertEqual(TeamChoice(mode='preset', preset_id=392, match_tier='ou').to_wire(), 'PRESET|392|ou')
        self.assertEqual(TeamChoice(mode='preset', preset_id=392, match_tier='uu').to_wire(), 'PRESET|392')
        self.assertEqual(TeamChoice(mode='text', showdown_text='a team', tier='uu', match_tier='ubers').to_wire(),
                         'TEXT|uu|YSB0ZWFt|ubers')
        self.assertEqual(TeamChoice(mode='text', showdown_text='a team', match_tier='ou').to_wire(),
                         'TEXT|YSB0ZWFt|ou')

        # Strict parsing accepts play-up and rejects play-down; tolerant parsing ignores play-down.
        for wire, own, target in (('PRESET|392|ou', 'uu', 'ou'),
                                  ('RANDOM|uu|ubers', 'uu', 'ubers'),
                                  ('RANDOM||ou', None, 'ou'),
                                  ('TEXT|uu|YSB0ZWFt|ou', 'uu', 'ou')):
            parsed = parse_team_wire(wire, strict=True)
            self.assertIsNone(parsed['error'], wire)
            self.assertEqual((parsed['team_tier'], parsed['match_tier']), (own, target), wire)
            player = self.read(wire)
            self.assertEqual(player._team_match_tier, target, wire)

        for wire, own, target in (('PRESET|3|uu', 'ou', 'uu'),
                                  ('PRESET|153|ou', 'ubers', 'ou'),
                                  ('PRESET|153|uu', 'ubers', 'uu'),
                                  ('RANDOM|ou|uu', 'ou', 'uu'),
                                  ('RANDOM|ubers|ou', 'ubers', 'ou'),
                                  ('TEXT|ou|YSB0ZWFt|uu', 'ou', 'uu')):
            parsed = parse_team_wire(wire, strict=True)
            self.assertEqual(parsed['error'], tier_down_message(own, target), wire)
            self.assertIsNone(parse_team_wire(wire, strict=False)['error'], wire)

    @quiet
    def test_deal_tier_preserves_explicit_match_tier_when_playing_up(self):
        """When online matchmaking fixes the queue tier to OU, a UU preset playing up against a
        random opponent keeps game.match_tier == 'ou' so the random side draws OU, not UU."""
        from session.match import deal_tier
        with contextlib.redirect_stdout(io.StringIO()):
            game = game_mod.Game(1, 'online')
            p0 = game.get_player(game.add_player())
            p1 = game.get_player(game.add_player())
            apply_team_wire_to_my_player(p0, 'PRESET|392|ou')
            apply_team_wire_to_my_player(p1, 'RANDOM|ou')
            game._fixed_match_tier = 'ou'
        with pin_random_tier(other_than='ou'):
            game.give_tier()
        for player in game.players:
            player.set_team()
        self.assertEqual((game.match_tier, p0.team_tier, p1.team_tier), ('ou', 'ou', 'ou'))
        self.assertEqual((tiers_of(p0.pkms), tiers_of(p1.pkms)), (['uu'], ['ou']))
        self.assertEqual(deal_tier([p0, p1], match_tier='ubers'), 'ubers')


class Dealt(Exception):
    """Raised by a test to stop a ``SyncGame`` right after its teams were dealt: a battle
    changes them (items are used up, Pokemon mega evolve), and it is the dealt teams that
    are being checked."""


class ArenaTierTests(unittest.TestCase):
    """``SyncGame`` (``ai/arena.py``): the tier is dealt only when a seat picks its own team."""

    @quiet
    def test_a_match_of_given_teams_deals_no_tier(self):
        """Both teams are the match's: no random number is spent, so a recorded game replays."""
        from ai.arena import SyncGame, load_player
        players = [load_player('RandomPlayer', 1, 3, None), load_player('AlphaPlayer', 2, 17, None)]
        game = SyncGame(players)

        def after_the_teams(*args, **kwargs):               # ``log.reset`` comes right after ``set_team``
            self.assertEqual([tiers_of(player.pkms) for player in players], [['ou'], ['ou']])
            raise Dealt()

        with patch.object(game_mod.Game, 'give_tier', side_effect=AssertionError('a tier was dealt')), \
                patch.object(game.g.log, 'reset', after_the_teams):
            with self.assertRaises(Dealt):
                game.run()
        self.assertEqual([player.team_tier for player in players], [None, None])

    @quiet
    def test_seats_that_pick_their_own_teams_play_teams_of_one_tier(self):
        from ai.arena import SyncGame
        random.seed(1)
        for _ in range(6):
            players = [RandomPlayer(), RandomPlayer()]
            game = SyncGame(players)

            def after_the_teams(*args, **kwargs):
                self.assertIn(game.g.match_tier, read_team.TIERS)
                self.assertEqual([player.team_tier for player in players], [game.g.match_tier] * 2)
                self.assertEqual([tiers_of(player.pkms) for player in players], [[game.g.match_tier]] * 2)
                raise Dealt()

            with patch.object(game.g.log, 'reset', after_the_teams):
                with self.assertRaises(Dealt):
                    game.run()


class ToolTierTests(unittest.TestCase):
    """The tools that pair random teams pair teams of one tier, and deal as before on one tier."""

    def assert_one_tier(self, pairs):
        for ta, tb in pairs:
            self.assertEqual(read_team.preset_tier(ta), read_team.preset_tier(tb), (ta, tb))

    def test_the_league_and_the_collection_pair_teams_of_one_tier(self):
        from ai import league
        from ai.neural import collect
        jobs = league.make_jobs(['RandomPlayer', 'AlphaPlayer'], 300, MIXED, 1)
        self.assertEqual(len(jobs), 600)
        self.assert_one_tier([(job[3], job[4]) for job in jobs])
        self.assertEqual({read_team.preset_tier(job[3]) for job in jobs}, set(read_team.TIERS))
        jobs = collect.make_jobs(('RandomPlayer', 'AlphaPlayer'), 300, MIXED, 1, mirror=True)
        self.assertEqual(len(jobs), 600)
        self.assert_one_tier([(job[3], job[4]) for job in jobs])

    def test_a_pool_of_one_tier_deals_the_games_it_always_did(self):
        """No random number is spent on a tier: the jobs are those of before there were tiers."""
        from ai import league
        from ai.neural import collect, compare_runs
        ids = [3, 17, 42]
        rng = random.Random(1)
        old = []
        for _ in range(50):                                  # the league: a pair from both seats
            ta, tb = rng.choice(ids), rng.choice(ids)
            old.append(('RandomPlayer', 'AlphaPlayer', rng.randrange(1 << 30), ta, tb, None))
            old.append(('AlphaPlayer', 'RandomPlayer', rng.randrange(1 << 30), tb, ta, None))
        self.assertEqual(league.make_jobs(['RandomPlayer', 'AlphaPlayer'], 50, ids, 1), old)
        old = []
        rng = random.Random(1)                              # the collection: one seat, the seed drawn first
        for _ in range(50):
            seed, ta, tb = rng.randrange(1 << 30), rng.choice(ids), rng.choice(ids)
            old.append(('RandomPlayer', 'AlphaPlayer', seed, ta, tb, None))
        self.assertEqual(collect.make_jobs(('RandomPlayer', 'AlphaPlayer'), 50, ids, 1), old)
        rng = random.Random(7)
        self.assertEqual(compare_runs.team_pairs(ids, 3, 7),
                         [(rng.sample(ids, 2), rng.randrange(1 << 30)) for _ in range(3)])
        pairs = compare_runs.team_pairs(MIXED, 300, 918273645)
        self.assertEqual(len(pairs), 300)
        self.assert_one_tier([teams for teams, _ in pairs])

    def test_the_arenas_random_games_are_between_teams_of_one_tier(self):
        from ai import arena, league
        jobs = []

        def run_jobs(them, workers):
            jobs.extend(them)
            return []

        def arena_run(*arguments):
            """``python ai/arena.py`` up to its games, on the mixed pool; the jobs land in ``jobs``."""
            del jobs[:]
            argv = ['arena.py', '--a', 'RandomPlayer', '--b', 'AlphaPlayer', '--seed', '4'] + list(arguments)
            with patch.object(sys, 'argv', argv), patch.object(arena, 'usable_team_ids', return_value=MIXED), \
                    patch.object(league, 'run_jobs', run_jobs), contextlib.redirect_stdout(io.StringIO()):
                arena.main()

        arena_run('--games', '100')
        self.assertEqual(len(jobs), 200)                              # every pair from both sides
        self.assert_one_tier([(job[3], job[4]) for job in jobs])
        self.assertEqual([(job[3], job[4]) for job in jobs[1::2]],      # the same two teams, seats swapped
                         [(job[4], job[3]) for job in jobs[0::2]])
        arena_run('--games', '2', '--teams', '3,392')
        self.assertEqual([(job[3], job[4]) for job in jobs], [(3, 392), (392, 3)] * 2)   # given teams are the caller's

    def test_a_preset_of_no_tier_is_left_out_of_the_tools(self):
        from ai import arena
        said = io.StringIO()
        parts = (None, None, None, lambda tid: None, lambda: [3, 900])
        with patch.object(arena, 'engine_parts', return_value=parts), contextlib.redirect_stdout(said):
            self.assertEqual(arena.usable_team_ids(), [3])
        self.assertIn('preset team 900', said.getvalue())

    @unittest.skipUnless(TORCH, 'torch is not installed')
    def test_the_games_of_a_training_batch_pair_teams_of_one_tier(self):
        from ai.neural import rollout
        played = []

        def play_one(job, encoder=None, nets=None):
            played.append(tuple(job['teams']))
            return {'trajectories': [], 'games': []}

        job = {'seats': (('alpha', None), ('alpha', None)), 'learn': (False, False), 'games': 6, 'seed': 5}
        with patch.object(rollout, 'play_one', play_one):
            rollout.play_games(dict(job, teams=MIXED), encoder=object(), nets=object())
        self.assertEqual(len(played), 6)
        self.assert_one_tier(played)
        rng = random.Random(5 ^ 0x5EED)                              # one pool, one tier: the pairs of before
        expected = []
        for _ in range(3):
            a, b = rng.sample((3, 17), 2)
            expected += [(a, b), (b, a)]
        del played[:]
        with patch.object(rollout, 'play_one', play_one):
            rollout.play_games(dict(job, teams=(3, 17)), encoder=object(), nets=object())
        self.assertEqual(played, expected)

    @unittest.skipUnless(TORCH, 'torch is not installed')
    @quiet
    def test_the_games_of_an_evaluation_pair_teams_of_one_tier(self):
        import torch
        from ai.neural import selfplay
        from ai.neural.encode import Encoder
        from ai.neural.model import Net
        played = []

        def play_one(job):
            played.append((job[3], job[4]))
            return {'winner': 0, 'reason': 'Foe fainted'}

        with tempfile.TemporaryDirectory() as folder:
            torch.manual_seed(0)
            init = os.path.join(folder, 'init.pt')
            Net.from_tables(Encoder(), hidden=32, blocks=1).save(init, {'note': 'init'})
            args = types.SimpleNamespace(seed=0, eval_games=5, workers=1, start=0)
            old = os.environ.get('POKE_RL_MODEL')
            try:
                with patch('ai.arena.play_one', play_one):
                    rates = selfplay.evaluate(init, folder, MIXED, args, random.Random(3))
            finally:
                if old is None:
                    os.environ.pop('POKE_RL_MODEL', None)
                else:
                    os.environ['POKE_RL_MODEL'] = old
        self.assertEqual(rates, ['random 100%', 'alpha 100%'])
        self.assertEqual(len(played), 20)
        self.assert_one_tier(played)


if __name__ == '__main__':
    unittest.main()
