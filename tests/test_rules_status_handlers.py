"""Scripted turns recorded on the declaration-only engine at 7b3196d."""

import gzip
import hashlib
import json
from pathlib import Path
import unittest

from data.moves import Moves
from engine.rules.volatiles import COUNTED
from lib.const import ActionType
from main.utils import NoLog, Utils
from tests.test_engine_turn import Steady, Tape, _battle, _freeze, _sheet
from tests.test_rules_volatiles import _world


FIXTURE = Path(__file__).with_name('status_handler_turns.json.gz')
# Answers are recorded before moving the rules. The second and third rounds also show when a
# stopped move is skipped, a limit is set or cleared, or the original target leaves the field.
APPLICATIONS = {
    'taunt': ('Taunt', 'Splash', 0.2),
    'encore': ('Encore', 'Tackle', 0.2),
    'disable': ('Disable', 'Tackle', 0.2),
    'flinch': ('Bite', 'Tackle', 0.2),
    'confusion': ('Confuse Ray', 'Tackle', 0.2),
    'partiallytrapped': ('Bind', 'Tackle', 0.2),
    'slp': ('Spore', 'Tackle', 0.2),
    'frz': ('Ice Beam', 'Tackle', 0.05),
    'par': ('Glare', 'Tackle', 0.2),
    'protect': ('Protect', 'Tackle', 0.2),
    'kingsshield': ("King's Shield", 'Tackle', 0.2),
    'banefulbunker': ('Baneful Bunker', 'Tackle', 0.2),
    'spikyshield': ('Spiky Shield', 'Tackle', 0.2),
    'endure': ('Endure', 'Tackle', 0.2),
    'uproar': ('Uproar', 'Tackle', 0.2),
    'substitute': ('Substitute', 'Tackle', 0.2),
    'foresight': ('Foresight', 'Tackle', 0.2),
}


class RecordedRolls(Steady):
    def __init__(self, roll):
        super().__init__(roll)
        self.calls = []

    def uniform(self, a, b):
        result = super().uniform(a, b)
        self.calls.append(('uniform', (a, b), result))
        return result

    def randint(self, a, b):
        result = super().randint(a, b)
        self.calls.append(('randint', (a, b), result))
        return result

    def choice(self, seq):
        result = super().choice(seq)
        self.calls.append(('choice', len(seq), result))
        return result

    def choices(self, population, weights):
        result = super().choices(population, weights)
        self.calls.append(('choices', list(weights), population.index(result[0])))
        return result


def play(moves, response, roll=0.9, *, faster=True, initial=None, switch=False, status=None, after=None):
    species_a, species_b = ('Crobat', 'Snorlax') if faster else ('Snorlax', 'Crobat')
    ability_a, ability_b = ('Infiltrator', 'Thick Fat') if faster else ('Thick Fat', 'Infiltrator')
    sheet_a = _sheet(species_a, 'Leftovers', ability_a, [moves, 'Splash', 'Tackle', 'Feint'])
    fallback = 'Growl' if response == 'Splash' else 'Splash'
    backup = 'Growl' if response == 'Tackle' else 'Tackle'
    sheet_b = _sheet(species_b, 'Leftovers', ability_b, [response, fallback, backup, 'Spore'])
    arena = _battle(sheet_a, sheet_b)
    flow = arena.flow
    flow.env.rng = RecordedRolls(roll)
    lead = {'type': ActionType.Switch, 'item': 0}
    flow.submit({0: lead, 1: lead})
    tape = Tape(flow)
    original = [player.get_pivot() for player in flow.players]
    left, right = original
    if initial:
        right.vstatus[initial] = 1
        if initial == 'partiallytrapped':
            right.trap_user, right.trap_move = left, 'Bind'
        if initial == 'disable':
            right.disable_move = response
    if status:
        right.status, right.status_turn = status, 1

    records = []
    for left_slot, right_slot in ((1, 0), (0, 0), (after if after is not None else 2, 3 if moves == 'Uproar' else 0)):
        actions = {0: {'type': ActionType.Common, 'item': left_slot},
                   1: {'type': ActionType.Common, 'item': right_slot}}
        if switch and len(records) == 2:
            side = 1 if flow.players[1].get_pivot().can_switch else 0
            actions[side] = {'type': ActionType.Switch, 'item': 1}
        for side, action in actions.items():
            if action['type'] == ActionType.Common:
                player = flow.players[side]
                if not player.check_valid_action(action):
                    action['item'] = next(i for i, allowed in enumerate(player.get_pivot().move_mask) if allowed)
                    assert player.check_valid_action(action)
        flow.submit(actions)
        state = [
            (mon.HP, mon.status, mon.status_turn, mon.vstatus, mon.move_mask, mon.can_gen_action,
             mon.can_switch, mon.protect_turn, mon.protect_move, mon.last_move, mon.lock_move,
             mon.disable_move, mon.trap_move, mon.trap_user, mon.pp)
            for mon in original
        ]
        rng = hashlib.sha256(repr(flow.env.rng.getstate()).encode()).hexdigest()
        records.append((tape.read(), state, [player.pivot for player in flow.players], rng, flow.env.rng.calls))
        records[-1] = _freeze(records[-1])
        flow.env.rng.calls.clear()
    return json.loads(json.dumps(records))


def scenarios(group):
    if group in ('first', 'second', 'switch'):
        return {
            key: play(move, response, roll, faster=group != 'second', switch=group == 'switch')
            for key, (move, response, roll) in APPLICATIONS.items()
        }
    recorded = {key: play('Splash', 'Tackle', 0.2, initial=key) for key in COUNTED}
    recorded.update({key: play('Splash', 'Tackle', 0.2, status=key) for key in ('slp', 'frz', 'par')})
    recorded['confusion_can_move'] = play('Confuse Ray', 'Tackle', 0.9, initial='confusion')
    recorded['freeze_holds'] = play('Splash', 'Tackle', 0.9, status='frz')
    recorded['protect_then_feint'] = play('Splash', 'Protect', 0.2, after=3)
    recorded['sleep_talk'] = play('Splash', 'Sleep Talk', 0.2, status='slp')
    recorded['frozen_says_thaw_but_stays_frozen'] = play('Splash', 'Flame Wheel', 0.9, status='frz')
    return recorded


class StatusTurns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = json.loads(gzip.decompress(FIXTURE.read_bytes()))

    def compare_turns(self, group):
        for key, records in scenarios(group).items():
            with self.subTest(state=key):
                self.assertEqual(records, self.reference[group][key])

    def test_applied_by_the_faster_side(self):
        self.compare_turns('first')

    def test_applied_by_the_slower_side(self):
        self.compare_turns('second')

    def test_acts_or_is_stopped_at_the_next_action(self):
        self.compare_turns('action')

    def test_switches_out_with_a_status(self):
        self.compare_turns('switch')


    def test_contact_with_an_active_spiky_shield(self):
        # Pending issue 125 fixed in R1: spikyshield now sets protect_move normally; keep
        # this direct contact-path check as well.
        env, players, user, target, log, outlet = _world()
        target.protect_move = 'spikyshield'
        start_hp = user.HP
        result = Utils(log).check_useful(env, players, user, target, Moves['tackle'], False)
        self.assertEqual(result, NoLog)
        self.assertEqual(user.HP, start_hp - user.maxHP // 8)
        self.assertEqual(outlet, [(('move', 'spikyshield'), ())])
