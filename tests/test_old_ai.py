"""Tests of the old AIs: ``ai/legacy/tool.py`` (``AlphaPlayer``) and ``ai/legacy/tool2.py`` (``BetaPlayer``).

Run from the repository root::

    python -m unittest tests.test_old_ai -v

What they guard against: both AIs scored only the moves the engine's mask allowed, but when
nothing was worth choosing they played move slot 0 without looking at the mask.  A Garchomp
locked into Outrage with a Fairy in front of it (Outrage cannot touch a Fairy) played Stealth
Rock, the engine rejected the action (``Garchomp cannot use Stealth Rock now!``) and the game
was aborted.  The same happened under Taunt, with the other moves out of PP, and after a Choice
item locked the user into a move that had nothing left to do.

And: AlphaPlayer, asked for a switch with no counter on its bench, used to name place 0 whatever
its state (pending issue 83).  When that one had fainted -- it is the one that just went down,
as a rule -- the engine refused, and the game was aborted.
"""
import copy
import os
import random
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.legacy import tool                                  # noqa: E402
from ai.legacy import tool2                                 # noqa: E402

from engine.ids import ActionType, SwitchType


from engine.legality import allowed_move


from data.teams import parse_team_sheet

from ai.players import AlphaPlayer, BetaPlayer, RandomPlayer # noqa: E402
from ai.arena import SyncGame                                      # noqa: E402
from tests.fixtures import _Pinned, _block, _mon, _pivot, _turn                   # noqa: E402
from tests.fixtures import _send_leads, quiet                      # noqa: E402

# the Garchomp of preset team 40: Outrage is its third move, the one it could not keep to
GARCHOMP = _mon('Garchomp', 'Yache Berry', 'Rough Skin',
                ['Stealth Rock', 'Earthquake', 'Outrage', 'Swords Dance'], evs='4 HP / 252 Atk / 252 Spe', nature='Jolly')
# frail enough for that Outrage to knock it out, so the lock is set and the foe sends in another Pokemon
BLACEPHALON = _block('Blacephalon', 'Choice Scarf', 'Beast Boost', ['Mind Blown', 'Fire Blast', 'Shadow Ball', 'Calm Mind'])
TAPU_FINI = _block('Tapu Fini', 'Leftovers', 'Misty Surge', ['Taunt', "Nature's Madness", 'Moonblast', 'Defog'])
FOES = '\n\n'.join([BLACEPHALON] + [TAPU_FINI] * 5)


def _game(player_cls):
    """A battle of hand written teams, leads on the field, round 1 open; side 0 is played by ``player_cls``."""
    players = [player_cls(), RandomPlayer()]
    game = SyncGame(players)
    for player, text in zip(players, (GARCHOMP, FOES)):
        player.load_team(parse_team_sheet(text))
        for pkm in player.pkms:
            pkm.calc_stat(game.g.env)
    _send_leads(game)
    return game.g


def _locked_garchomp_and_a_fairy(player_cls):
    """Round 2 of a battle in which Garchomp's first Outrage knocked Blacephalon out and the foe
    answered with Tapu Fini."""
    g = _game(player_cls)
    with _Pinned():
        _turn(g, 'Outrage', 'Calm Mind')
    g.utils.check_switch(g.env, [g.players[1], g.players[0]], [{'type': ActionType.Switch, 'item': 1}, None])
    return g


class LockedMoveTests(unittest.TestCase):
    """Garchomp is locked into Outrage and a Fairy is out: the one move it may use is worth nothing,
    and it has to use it anyway."""

    def _decision(self, player_cls):
        g = _locked_garchomp_and_a_fairy(player_cls)
        me = _pivot(g, 0)
        # what the engine says: locked, only Outrage, no switching out of it
        self.assertEqual((me.lock_move, list(me.move_mask), me.can_switch), ('Outrage', [False, False, True, False], False))
        self.assertEqual(_pivot(g, 1).name, 'Tapu Fini')
        return g, g.players[0].gen_valid_action()

    @quiet
    def test_alpha_player_keeps_to_outrage(self):
        g, action = self._decision(AlphaPlayer)
        self.assertIsNotNone(action, 'the engine ended the game on an invalid action of AlphaPlayer')
        self.assertEqual((action['type'], action['item']['name']), (ActionType.Common, 'Outrage'))
        self.assertFalse(g.end)

    @quiet
    def test_beta_player_keeps_to_outrage(self):
        g, action = self._decision(BetaPlayer)
        self.assertIsNotNone(action, 'the engine ended the game on an invalid action of BetaPlayer')
        self.assertEqual((action['type'], action['item']['name']), (ActionType.Common, 'Outrage'))
        self.assertFalse(g.end)

    @quiet
    def test_this_state_leaves_alpha_player_nothing_to_choose(self):
        """The fixture keeps what made the old code fall back to slot 0: no allowed move is worth
        choosing against the Pokemon that is out, nor against the one it expects next."""
        state = _locked_garchomp_and_a_fairy(AlphaPlayer).get_state(0)
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        mask, pivot, out = mine['masks']['move'], mine['pkms'][mine['pivot']], foes['pkms'][foes['pivot']]
        expected_next, _ = tool.find_best_foe(pivot, foes['pkms'], env)
        self.assertEqual(expected_next['name'], 'Tapu Fini')
        for target in (out, expected_next):
            self.assertIsNone(tool.find_best_move(pivot, target, env, mask)[0], target['name'])
            self.assertEqual(tool.find_status_move(pivot, target, env, mask), [], target['name'])
            self.assertIsNone(tool.check_utvs(pivot, target, env, mask), target['name'])


class AllowedMoveTests(unittest.TestCase):
    """``allowed_move``: the first move the mask still allows, slot 0 when it allows none."""

    MOVES = [{'move_id': i, 'name': name}
             for i, name in enumerate(['Stealth Rock', 'Earthquake', 'Outrage', 'Swords Dance'])]

    def test_it_is_the_first_move_the_mask_allows(self):
        for mask, move_id in (([False, False, True, False], 2),        # locked into Outrage
                              ([False, True, False, False], 1),        # Taunt left one attacking move
                              ([False, False, False, True], 3),        # the others are out of PP
                              ([True] * 4, 0)):
            self.assertEqual(allowed_move(self.MOVES, mask), {'type': ActionType.Common, 'item': move_id}, mask)

    def test_it_is_slot_0_when_nothing_is_allowed(self):
        # the engine turns that into Struggle (Player.check_valid_action)
        self.assertEqual(allowed_move(self.MOVES, [False] * 4), {'type': ActionType.Common, 'item': 0})


DITTO = _block('Ditto', 'Choice Scarf', 'Imposter', ['Transform'] * 4)          # as in preset team 172
LEAD = _block('Garchomp', 'Yache Berry', 'Rough Skin', ['Stealth Rock', 'Earthquake', 'Outrage', 'Swords Dance'])
ONE_ATTACKER = '\n\n'.join([LEAD] + [DITTO] * 5)         # the lead attacks; the other five have nothing but Transform
TAPU_FINI_TEAM = '\n\n'.join([TAPU_FINI] * 6)
GHOSTS = '\n\n'.join([_block('Gengar', 'Leftovers', 'Cursed Body', ['Shadow Ball', 'Sludge Bomb', 'Focus Blast', 'Taunt'])] * 6)


def _state_of_alpha(sheet=ONE_ATTACKER):
    """What AlphaPlayer sees in a battle of hand written teams (round 1 open, the leads on the field): a deep copy
    to change as a test needs.  The foe is a Ghost: Transform, the Ditto's only move, is worth nothing against it."""
    players = [AlphaPlayer(), RandomPlayer()]
    game = SyncGame(players)
    for player, text in zip(players, (sheet, GHOSTS)):
        player.load_team(parse_team_sheet(text))
        for pkm in player.pkms:
            pkm.calc_stat(game.g.env)
    _send_leads(game)
    return copy.deepcopy(game.g.get_state(0))


class SwitchWithoutACounterTests(unittest.TestCase):
    """AlphaPlayer is asked for a switch and nobody on its bench is a counter: the five behind its lead are Ditto."""

    def _switch(self, state, switch_type):
        mine, foes = state['my_team'], state['foe_team']
        return tool.find_best_switch(mine['pkms'], foes['pkms'], mine['pivot'], foes['pivot'], state['env'], switch_type)

    @staticmethod
    def _counters(first, second):
        """A ``find_best_counter`` for a switch that has ``first`` against the Pokemon the foe has out and ``second``
        against the one it expects next (``find_best_switch`` asks in that order)."""
        def counter(team, target, env, except_pivot=True):
            counter.calls += 1
            return first if counter.calls % 2 else second
        counter.calls = 0
        return counter

    def test_the_fixture_leaves_alpha_player_no_counter(self):
        state = _state_of_alpha()
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        self.assertEqual((mine['pivot'], [pkm['name'] for pkm in mine['pkms']]), (0, ['Garchomp'] + ['Ditto'] * 5))
        out = foes['pkms'][foes['pivot']]
        expected_next, _ = tool.find_best_foe(mine['pkms'][0], foes['pkms'], env)
        for target in (out, expected_next):
            self.assertIsNone(tool.find_best_counter(mine['pkms'], target, env), target['name'])

    def test_after_a_faint_it_sends_in_the_first_pokemon_that_can_come_in(self):
        """The lead (place 0) went down and its place is to be filled.  It used to be named again; the engine
        refused (``Cannot switch to exhausted pokemon!``) and the game was aborted."""
        state = _state_of_alpha()
        state['my_team']['pkms'][0]['alive'] = False
        self.assertEqual(self._switch(state, SwitchType.End_turn), {'type': ActionType.Switch, 'item': 1})

    def test_made_to_give_way_inside_a_turn_it_does_not_name_the_pokemon_on_the_field(self):
        """Roar, U-turn, the Eject Button: the lead is alive and has to give way.  It used to be named."""
        self.assertEqual(self._switch(_state_of_alpha(), SwitchType.In_turn), {'type': ActionType.Switch, 'item': 1})

    def test_when_nobody_can_come_in_it_names_the_pokemon_on_the_field(self):
        """Nobody left but the one on the field: there is nothing to hand in that the engine takes (a side with one
        Pokemon is not asked to switch), and, as RandomPlayer does then, that one is named."""
        state = _state_of_alpha()
        for pkm in state['my_team']['pkms'][1:]:
            pkm['alive'] = False
        self.assertEqual(self._switch(state, SwitchType.In_turn), {'type': ActionType.Switch, 'item': 0})

    def test_a_common_switch_with_no_counter_does_not_fail(self):
        """It used to fail on ``None['id']``."""
        self.assertEqual(self._switch(_state_of_alpha(), SwitchType.Common), {'type': ActionType.Switch, 'item': 1})

    def test_a_switch_with_both_candidates_keeps_its_shares(self):
        """With a candidate on both sides nothing changes: a common switch takes the counter to the Pokemon out
        with 0.7 and the counter to the one expected next with 0.3, a forced switch takes whichever there is."""
        state = _state_of_alpha()
        mine = state['my_team']['pkms']
        first, second, both = mine[1], mine[2], []
        with mock.patch.object(tool, 'find_best_counter', self._counters(first, second)):
            for seed in range(200):
                random.seed(seed)
                got = self._switch(state, SwitchType.Common)['item']
                random.seed(seed)
                self.assertEqual(got, random.choices([first, second], [0.7, 0.3])[0]['id'])
                both.append(got)
            for kind in (SwitchType.End_turn, SwitchType.In_turn):      # a forced switch takes the counter to the Pokemon out
                self.assertEqual(self._switch(state, kind), {'type': ActionType.Switch, 'item': 1})
        self.assertGreater(both.count(1), both.count(2))       # 0.7 against 0.3: each seed decided as above
        with mock.patch.object(tool, 'find_best_counter', self._counters(None, second)):
            self.assertEqual(self._switch(state, SwitchType.End_turn), {'type': ActionType.Switch, 'item': 2})
            self.assertEqual(self._switch(state, SwitchType.In_turn), {'type': ActionType.Switch, 'item': 2})

    def test_a_common_switch_with_one_candidate_takes_it(self):
        """Only one of the two counters is there.  It used to be drawn with its share against nothing, and to fail
        when nothing was drawn."""
        state = _state_of_alpha()
        first, second = state['my_team']['pkms'][1], state['my_team']['pkms'][2]
        for counters, place in ((self._counters(first, None), 1), (self._counters(None, second), 2)):
            with mock.patch.object(tool, 'find_best_counter', counters):
                for seed in range(20):
                    random.seed(seed)
                    self.assertEqual(self._switch(state, SwitchType.Common), {'type': ActionType.Switch, 'item': place})


class BetaPlayerCrashTests(unittest.TestCase):
    """The five crash classes of pending issue 76: BetaPlayer went down in about 38.6% of 1,200 random
    games, here on the very calls that used to break."""

    @staticmethod
    def _state(player_cls=BetaPlayer, sheet=None):
        """What ``player_cls`` sees in a battle of hand written teams (round 1 open, leads on the field)."""
        import copy as _copy
        players = [player_cls(), RandomPlayer()]
        game = SyncGame(players)
        for player, text in zip(players, (sheet or ONE_ATTACKER, GHOSTS)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.g.env)
        _send_leads(game)
        return _copy.deepcopy(game.g.get_state(0))

    def _foe(self, state):
        return state['foe_team']['pkms'][state['foe_team']['pivot']]

    def _me(self, state):
        mine = state['my_team']
        return mine['pkms'][mine['pivot']]

    def test_a_fainted_target_is_no_matchup(self):
        """The foe's fielded one went down this turn (its U-turn, the foe's Explosion): the switch decision
        divided by its hp of 0 (241 of the 1,200 games)."""
        state = self._state()
        out = self._foe(state)
        out['alive'], out['hp'] = False, 0
        threatens, max_threat = tool2.find_threaten_move(self._me(state), out, state['env'])
        self.assertEqual((threatens, max_threat['move'], max_threat['dmg']), ({}, None, 0.0))

    def test_an_alive_target_whose_hp_rounds_to_zero(self):
        """1/304 rounds to hp_perc 0.0 (a Focus Sash survivor): the same division, and the same crash on
        46 of the 1,200 games.  Through the real path -- hp_perc into ``calc_stats`` -- alive means at
        least 1 hp, and nothing divides by zero."""
        state = self._state()
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        out = self._foe(state)
        out['hp_perc'] = 0.0                       # what get_state tells of a 1/304 survivor
        for pkm in foes['pkms']:
            tool2.calc_stats(pkm, tool2.get_moveset(tool2.pkm_to_key(pkm['name'])), env)
        self.assertEqual(out['hp'], 0)             # the belief machinery read the same zero ...
        threatens, max_threat = tool2.find_threaten_move(mine['pkms'][mine['pivot']], out, env)
        self.assertGreaterEqual(max_threat['dmg'], 0.0)     # ... and nothing divided by it

    def test_no_counter_and_no_check_read_as_none(self):
        """A Gengar out against a frail, slower bench: everything is threatened and outsped, nothing is
        a counter worth listing -- (None, 0) or a real mon, never the placeholder with a ten-millionth
        weight that the draw could still pick (88 of the 1,200 games crashed on exactly that draw)."""
        fragile = _block('Shedinja', 'Choice Scarf', 'Wonder Guard',
                         ['Shadow Ball', 'Confuse Ray', 'Will-O-Wisp', 'Silver Wind'])
        mine_sheet = '\n\n'.join([LEAD] + [fragile] * 5)
        players = [BetaPlayer(), RandomPlayer()]
        game = SyncGame(players)
        for player, text in zip(players, (mine_sheet, GHOSTS)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.g.env)
        _send_leads(game)
        import copy as _copy
        state = _copy.deepcopy(game.g.get_state(0))
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        for pkm in foes['pkms']:      # the real decisions do this first (find_best_action / _switch)
            tool2.calc_stats(pkm, tool2.get_moveset(tool2.pkm_to_key(pkm['name'])), env)
        out = foes['pkms'][foes['pivot']]
        counter = tool2.find_best_counter(mine['pkms'], out, env)
        check = tool2.find_best_check(mine['pkms'], out, env)
        self.assertEqual(check, (None, 0))                     # everything is threatened and outsped
        self.assertTrue(counter[0] is None or counter[0].get('name'), counter)   # never a placeholder

    def test_a_switch_with_nothing_worth_choosing_sends_a_real_one(self):
        """Every weight zero: the first one that can come in, not the placeholder's ['id'] (KeyError)."""
        state = self._state()
        mine, foes, env = state['my_team'], state['foe_team'], state['env']

        def nothing(team, target, env_, except_pivot=True):
            return None, 0

        with mock.patch.object(tool2, 'find_best_counter', nothing), \
                mock.patch.object(tool2, 'find_best_check', nothing):
            action = tool2.find_best_switch(mine['pkms'], foes['pkms'], mine['pivot'], foes['pivot'],
                                            env, SwitchType.Common)
        self.assertEqual(action['type'], ActionType.Switch)
        self.assertIn(action['item'], range(1, len(mine['pkms'])))     # a bench place, never the field

    def test_species_the_statistics_do_not_have(self):
        """Salazzle, Aegishlash and the other 355: get_moveset fell over on KeyError.  It now answers
        the generic set (a spread, a nature, moves) and every move it names is a real move."""
        for species in ('salazzle', 'aegislash', 'froslass', 'azelf'):
            moveset = tool2.get_moveset(species)
            with self.subTest(species=species):
                self.assertIn('nature', moveset)
                self.assertIn('spread', moveset)
                self.assertTrue(moveset['moves'])
                from data.moves import Moves as AllMoves
                from data.keys import move_to_key
                for move_name in moveset['moves']:
                    self.assertIn(move_to_key(move_name), AllMoves, move_name)

    def test_a_neutral_nature_modifies_nothing(self):
        """Ditto's statistics say Hardy: gen_stats used to raise KeyError 'Hardy' (40 of the 1,200
        games); the neutral natures raise and lower nothing."""
        from data.moveset import Moveset
        ditto = {'name': 'Ditto', 'lv': 50}
        stats = tool2.gen_stats(ditto, Moveset['ditto'])
        base = tool2.gen_stats({'name': 'Ditto', 'lv': 50}, dict(Moveset['ditto'], nature=None))
        self.assertEqual(stats, base)

    def test_the_seeds_of_the_record_are_played_to_their_end(self):
        """The entry's six repro games, each played out instead of crashing (each class above has its
        unit; this one is the record itself)."""
        from ai.neural.record import play_quietly
        state = random.getstate()
        try:
            for seed, team_a, team_b in ((80521324, 4, 38), (634621275, 2, 28), (303516320, 47, 30),
                                         (14939938, 14, 43), (135520872, 9, 37), (573258819, 49, 40)):
                game = play_quietly(('AlphaPlayer', 'BetaPlayer', seed, team_a, team_b, None))
                self.assertIsNone(game['aborted_by'], (seed, team_a, team_b, game['outcome']))
                self.assertEqual(game['outcome'], 'decided', (seed, team_a, team_b, game['outcome']))
        finally:
            random.setstate(state)


class AccuracyAndOhkoPolicyTests(unittest.TestCase):
    """Pending issues 116 and 117: Alpha and Beta weight accuracy when on-hit damage does not cross a
    qualitative threshold (< 50% HP), ignore accuracy when it does (>= 50% / KO), and pick OHKO moves
    only when necessary (no sure >= 50% plan and no reliable non-OHKO KO)."""

    @staticmethod
    def _obs(my_moves, foe_species='Blissey', foe_item='Leftovers', foe_ability='Natural Cure',
             *, for_beta=False, evs='4 HP / 252 SpA / 252 Spe', nature='Modest',
             species='Alakazam'):
        lead = ('%s @ Leftovers\nAbility: Rough Skin\nEVs: %s\n%s Nature\n'
                % (species, evs, nature)) + '\n'.join('- ' + m for m in my_moves)
        my_sheet = '\n\n'.join([lead] + [DITTO] * 5)
        foe_lead = _block(foe_species, foe_item, foe_ability, ['Splash', 'Growl', 'Tail Whip', 'Celebrate'])
        foe_sheet = '\n\n'.join([foe_lead] * 6)
        players = [BetaPlayer() if for_beta else AlphaPlayer(), RandomPlayer()]
        game = SyncGame(players)
        for player, text in zip(players, (my_sheet, foe_sheet)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.g.env)
        _send_leads(game)
        state = copy.deepcopy(game.g.get_state(0))
        if for_beta:
            mine, foes, env = state['my_team'], state['foe_team'], state['env']
            for pkm in foes['pkms']:
                tool2.calc_stats(pkm, tool2.get_moveset(tool2.pkm_to_key(pkm['name'])), env)
        return state

    @staticmethod
    def _best_alpha(state):
        mine = state['my_team']
        foes = state['foe_team']
        mv, score = tool.find_best_move(mine['pkms'][mine['pivot']], foes['pkms'][foes['pivot']],
                                        state['env'], mine['masks']['move'])
        return mv['name'] if mv else None, score

    @staticmethod
    def _best_beta(state):
        mine = state['my_team']
        foes = state['foe_team']
        _, threat = tool2.find_threaten_move(mine['pkms'][mine['pivot']], foes['pkms'][foes['pivot']],
                                             state['env'], mine['masks']['move'])
        return threat['move']['name'] if threat.get('move') else None, threat['dmg']

    def test_below_half_hp_weights_by_accuracy(self):
        """Sub-50% moves have no qualitative change: Thunderbolt @ 100% beats the same move @ 30%,
        and the score scales by queries.accuracy (pending issue 116)."""
        from data.moves import Moves
        state = self._obs(['Thunderbolt', 'Tackle', 'Growl', 'Tail Whip'], foe_species='Blissey')
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        me, foe = mine['pkms'][mine['pivot']], foes['pkms'][foes['pivot']]
        tb = Moves['thunderbolt']
        weak_acc = dict(tb, accuracy=30)
        self.assertAlmostEqual(tool.hit_chance(me, foe, weak_acc, env), 0.3)
        raw = tool.calc_dmg(me, foe, tb, env)
        hp = tool.gen_stats(foe)['hp'] * foe['hp_perc']
        self.assertLess(raw, 0.5 * hp)                       # confirm non-qualitative regime (< 50%)
        self.assertAlmostEqual(tool.rate_move(me, foe, weak_acc, env, raw), raw * 0.3)
        self.assertAlmostEqual(tool.rate_move(me, foe, tb, env, raw), raw)

        # Same damage, 100% vs 30% accuracy, in BOTH Alpha and Beta
        with mock.patch.dict(Moves['tackle'], {'accuracy': 30, 'basePower': 90, 'type': 'Electric', 'category': 'Special'}):
            self.assertEqual(self._best_alpha(state)[0], 'Thunderbolt')
            state_b = self._obs(['Thunderbolt', 'Tackle', 'Growl', 'Tail Whip'],
                                foe_species='Blissey', for_beta=True)
            self.assertEqual(self._best_beta(state_b)[0], 'Thunderbolt')

        # 100% Thunderbolt vs 70% Thunder when both stay < 50% and Thunderbolt has higher expectation
        state_cmp = self._obs(['Thunderbolt', 'Thunder', 'Growl', 'Tail Whip'], foe_species='Blissey')
        me_c, foe_c = state_cmp['my_team']['pkms'][0], state_cmp['foe_team']['pkms'][0]
        tb_raw = tool.calc_dmg(me_c, foe_c, Moves['thunderbolt'], state_cmp['env'])
        th_raw = tool.calc_dmg(me_c, foe_c, Moves['thunder'], state_cmp['env'])
        hp_c = tool.gen_stats(foe_c)['hp']
        self.assertLess(th_raw, 0.5 * hp_c)
        self.assertGreater(tb_raw, th_raw * 0.7)
        self.assertEqual(self._best_alpha(state_cmp)[0], 'Thunderbolt')
        state_cmp_b = self._obs(['Thunderbolt', 'Thunder', 'Growl', 'Tail Whip'],
                                foe_species='Blissey', for_beta=True)
        self.assertEqual(self._best_beta(state_cmp_b)[0], 'Thunderbolt')

    def test_qualitative_half_hp_and_ko_ignore_accuracy(self):
        """When raw damage crosses >= 50% (过半) or >= 100% (秒杀), raw damage is used without
        discounting by accuracy (pending issue 116)."""
        from data.moves import Moves
        # Against frail Abra: Thunder (70%, special) crosses KO -> rated at raw damage, not 0.7x
        state = self._obs(['Thunderbolt', 'Thunder', 'Quick Attack', 'Tackle'], foe_species='Abra')
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        me, foe = mine['pkms'][mine['pivot']], foes['pkms'][foes['pivot']]
        th = Moves['thunder']
        raw_th = tool.calc_dmg(me, foe, th, env)
        hp = tool.gen_stats(foe)['hp'] * foe['hp_perc']
        self.assertGreaterEqual(raw_th, hp)
        self.assertAlmostEqual(tool.rate_move(me, foe, th, env, raw_th), raw_th)
        # Thunder (110 BP, 70%) deals more raw than Thunderbolt (90 BP, 100%): both KO -> raw wins
        self.assertGreater(raw_th, tool.calc_dmg(me, foe, Moves['thunderbolt'], env))
        self.assertEqual(self._best_alpha(state)[0], 'Thunder')
        state_b = self._obs(['Thunderbolt', 'Thunder', 'Quick Attack', 'Tackle'],
                            foe_species='Abra', for_beta=True)
        self.assertEqual(self._best_beta(state_b)[0], 'Thunder')

        # Crossing 50% with an inaccurate move (70% Thunder) beats an accurate move staying < 50%
        # (Thunder Shock: 40 BP, 100% acc vs Thunder: 110 BP, 70% acc)
        state_half = self._obs(['Thunder Shock', 'Thunder', 'Growl', 'Tail Whip'], foe_species='Blissey')
        foe_h = state_half['foe_team']['pkms'][0]
        me_h = state_half['my_team']['pkms'][0]
        ts_raw = tool.calc_dmg(me_h, foe_h, Moves['thundershock'], state_half['env'])
        th_raw = tool.calc_dmg(me_h, foe_h, Moves['thunder'], state_half['env'])
        hp_h = tool.gen_stats(foe_h)['hp']
        target_cur_hp = th_raw                               # th_raw == 100% (KO), ts_raw ~36% (< 50%)
        self.assertLess(ts_raw, 0.5 * target_cur_hp)
        self.assertGreaterEqual(th_raw, target_cur_hp)
        self.assertLess(target_cur_hp, hp_h)
        foe_h['hp_perc'] = target_cur_hp / hp_h
        self.assertEqual(self._best_alpha(state_half)[0], 'Thunder')

        state_half_b = self._obs(['Thunder Shock', 'Thunder', 'Growl', 'Tail Whip'],
                                 foe_species='Blissey', for_beta=True)
        foe_hb = state_half_b['foe_team']['pkms'][0]
        foe_hb['hp_perc'] = target_cur_hp / foe_hb['maxhp']
        foe_hb['hp'] = target_cur_hp
        self.assertEqual(self._best_beta(state_half_b)[0], 'Thunder')

    def test_hit_chance_reads_weather_and_never_miss_moves(self):
        """queries.accuracy integration: Thunder in rain = 1.0, sun = 0.5; Aerial Ace = 1.0."""
        from data.moves import Moves
        state = self._obs(['Thunder', 'Aerial Ace', 'Stone Edge', 'Fissure'])
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        me, foe = mine['pkms'][mine['pivot']], foes['pkms'][foes['pivot']]
        self.assertEqual(tool.hit_chance(me, foe, Moves['aerialace'], env), 1.0)
        self.assertAlmostEqual(tool.hit_chance(me, foe, Moves['stoneedge'], env), 0.8)
        self.assertAlmostEqual(tool.hit_chance(me, foe, Moves['fissure'], env), 0.3)
        env_rain = dict(env, weather={'name': 'RainDance', 'remain': 5})
        env_sun = dict(env, weather={'name': 'sunnyday', 'remain': 5})
        self.assertEqual(tool.hit_chance(me, foe, Moves['thunder'], env_rain), 1.0)
        self.assertAlmostEqual(tool.hit_chance(me, foe, Moves['thunder'], env_sun), 0.5)

    def test_ohko_is_suppressed_when_a_sure_or_reliable_plan_exists(self):
        """OHKO moves are not picked when a 100%-accurate KO, a 100%-accurate >= 50% hit, or a
        reliable (>= 80%) non-OHKO KO exists (pending issue 117)."""
        from data.moves import Moves
        # 1) 100%-accurate KO (Earthquake vs frail Abra): Fissure suppressed in both AIs
        state_ko_a = self._obs(['Fissure', 'Earthquake', 'Tackle', 'Quick Attack'],
                               foe_species='Abra', evs='4 HP / 252 Atk / 252 Spe', nature='Jolly')
        state_ko_b = self._obs(['Fissure', 'Earthquake', 'Tackle', 'Quick Attack'],
                               foe_species='Abra', for_beta=True,
                               evs='4 HP / 252 Atk / 252 Spe', nature='Jolly')
        self.assertEqual(self._best_alpha(state_ko_a)[0], 'Earthquake')
        self.assertEqual(self._best_beta(state_ko_b)[0], 'Earthquake')

        # 2) 100%-accurate >= 50% (2HKO, not KO) against bulky target: Fissure still suppressed
        state_half = self._obs(['Fissure', 'Earthquake', 'Tackle', 'Quick Attack'],
                               foe_species='Blissey', evs='4 HP / 252 Atk / 252 Spe', nature='Jolly')
        foe_h = state_half['foe_team']['pkms'][0]
        eq_raw = tool.calc_dmg(state_half['my_team']['pkms'][0], foe_h, Moves['earthquake'], state_half['env'])
        hp_h = tool.gen_stats(foe_h)['hp']
        foe_h['hp_perc'] = min(1.0, (eq_raw / 0.7) / hp_h)   # Earthquake deals ~70% (必中过半)
        self.assertGreater(eq_raw, 0.5 * foe_h['hp_perc'] * hp_h)
        self.assertEqual(self._best_alpha(state_half)[0], 'Earthquake')

        state_half_b = self._obs(['Fissure', 'Earthquake', 'Tackle', 'Quick Attack'],
                                 foe_species='Blissey', for_beta=True,
                                 evs='4 HP / 252 Atk / 252 Spe', nature='Jolly')
        foe_hb = state_half_b['foe_team']['pkms'][0]
        eq_raw_b = tool.calc_dmg(state_half_b['my_team']['pkms'][0], foe_hb,
                                 Moves['earthquake'], state_half_b['env'])
        cur_hp_b = eq_raw_b / 0.7
        foe_hb['hp_perc'] = min(1.0, cur_hp_b / foe_hb['maxhp'])
        foe_hb['hp'] = min(foe_hb['maxhp'], cur_hp_b)
        self.assertEqual(self._best_beta(state_half_b)[0], 'Earthquake')

        # 3) Reliable non-OHKO KO (85% Ice move vs Gengar) suppresses 30% Sheer Cold even when
        #    every other move is immune (Normal moves vs Ghost)
        state_rel_a = self._obs(['Sheer Cold', 'Tackle', 'Quick Attack', 'Growl'], foe_species='Gengar')
        state_rel_b = self._obs(['Sheer Cold', 'Tackle', 'Quick Attack', 'Growl'],
                                foe_species='Gengar', for_beta=True)
        with mock.patch.dict(Moves['growl'], {'category': 'Special', 'type': 'Ice', 'basePower': 120, 'accuracy': 85}):
            self.assertEqual(self._best_alpha(state_rel_a)[0], 'Growl')
            self.assertEqual(self._best_beta(state_rel_b)[0], 'Growl')

    def test_ohko_is_chosen_when_necessary_and_rated_by_expectation(self):
        """When walled (no sure >= 50% plan and no reliable KO), OHKO IS chosen -- and rated at its
        expected value (30% of target HP), not 100%, so it does not falsely trigger Beta's >= 50%
        threat tier (pending issue 117)."""
        from data.moves import Moves
        # Blissey walls weak chip moves (< 30% HP): Fissure is necessary and wins
        moves = ['Fissure', 'Constrict', 'Wrap', 'Growl']
        state = self._obs(moves, foe_species='Blissey')
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        me, foe = mine['pkms'][0], foes['pkms'][0]
        hp = tool.gen_stats(foe)['hp']
        self.assertLess(tool.calc_dmg(me, foe, Moves['constrict'], env), 0.3 * hp)
        self.assertEqual(self._best_alpha(state)[0], 'Fissure')

        state_b = self._obs(moves, foe_species='Blissey', for_beta=True)
        name_b, perc_b = self._best_beta(state_b)
        self.assertEqual(name_b, 'Fissure')
        self.assertAlmostEqual(perc_b, 0.3, places=2)
        threatens, _ = tool2.find_threaten_move(state_b['my_team']['pkms'][0],
                                                state_b['foe_team']['pkms'][0],
                                                state_b['env'], state_b['my_team']['masks']['move'])
        self.assertNotIn('fissure', threatens)

    def test_ohko_is_chosen_when_no_other_move_can_hit(self):
        """Against Gengar, Normal moves are immune: if Sheer Cold is the ONLY move that can hit,
        it is necessary and gets chosen."""
        moves = ['Sheer Cold', 'Tackle', 'Quick Attack', 'Growl']
        self.assertEqual(self._best_alpha(self._obs(moves, foe_species='Gengar'))[0], 'Sheer Cold')
        self.assertEqual(self._best_beta(self._obs(moves, foe_species='Gengar', for_beta=True))[0], 'Sheer Cold')

    def test_sturdy_still_blocks_ohko(self):
        """check_useful asks queries.turned_away: once Sturdy is known on the target, OHKO is blocked
        and never chosen even when walled."""
        moves = ['Fissure', 'Constrict', 'Wrap', 'Growl']
        for for_beta, fn in ((False, self._best_alpha), (True, self._best_beta)):
            state = self._obs(moves, foe_species='Aggron', foe_ability='Sturdy', for_beta=for_beta)
            state['foe_team']['pkms'][0]['ability'] = 'Sturdy'      # revealed in the observation
            self.assertNotEqual(fn(state)[0], 'Fissure')


class GamesThatWereAbortedTests(unittest.TestCase):
    """Games AlphaPlayer against itself through the training environment (preset teams) that were aborted on ``master``
    before the fix of pending issue 83: AlphaPlayer had to send in a Pokemon, had no counter on its bench, and named a
    place that could not come in -- three times the one that had just gone down, once the one on the field.  The engine
    refused, and the game was aborted at the round named here.  Four are of a record of 2,000 such games; the other two
    were the fixed scenarios ``aborted`` and ``aborted_replacement`` of the equivalence tool.  Now each is played to
    its end.

    The games take other paths since Alpha rates a move through the engine's queries (stage 3 of the architecture
    refactor), and other paths again since a seat is told of the other side only what the information contract leaves
    (the close-out of stage 3), so each is only checked to be played to its end without an abort."""

    JOBS = ((602309627, 463, 488, 0, 23), (73104308, 289, 273, 0, 35), (73104308, 273, 289, 1, 63), (484965265, 315, 330, 1, 23),
            (1, 321, 351, 0, 20), (786918579, 330, 179, 0, 47))
    # (the seed of the game, the two preset teams, the side that was aborted, the round it was)
    def test_they_are_played_to_their_end(self):
        from ai.neural.record import play_quietly
        state = random.getstate()
        try:
            for seed, team_a, team_b, side, aborted_in in self.JOBS:
                game = play_quietly(('AlphaPlayer', 'AlphaPlayer', seed, team_a, team_b, None))
                self.assertIn(game['outcome'], ('decided', 'timeout'), (seed, team_a, team_b, game['outcome'], game['rounds']))
                self.assertIsNone(game['aborted_by'], (seed, team_a, team_b, side, aborted_in))
        finally:
            random.setstate(state)


if __name__ == '__main__':
    unittest.main()
