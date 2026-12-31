"""The strong test of stage 3 (the information contract, section 8.1): a hidden truth does not reach a seat -- of the
other side by the contract's first batch, and of the seat's own side the drawn lengths since pending issue 136 was
closed.

Run from the repository root::

    python -m unittest tests.test_information_boundary -v

For every kind of stop -- the leads, a turn, a replacement after a faint, a switch inside the turn -- and every hidden
truth of the contract's list: a battle and two copies of it made at the stop (``TurnFlow.clone()``), the truth written
one way in one copy and another way in the other, everything else equal.  Three things must then be the same for the
seat, value for value: what it is told (``engine.project.project``), what the log was told so far, and what the
simulation factory is given (``ai.smart_ai``: the side the engine copies for the seat, the field as the observation
tells of it, and the world of a decision made of the two -- the foe's estimate included).  For the truths written on
the seat's own side the last of the three is skipped: the factory is given ``side_of``, the engine's copy of the
seat's own side, and the contract sanctions it whole.

Each truth is there to be changed (the observation of the truth, ``engine.observe.observe``, differs between the two
copies: the test cannot pass for having nothing to hide), and what the seat is told is not what the truth says (it is
the projection that keeps it, not the truth being the same).

The list: the rounds left of a sleep; the counts of confusion and of a trap; the blood of a substitute; the item, one
that nothing announced and one announced otherwise than it is; an ability not announced, with Light Metal's weight; a
flinch not yet happened; a weather, a terrain and a screen with and without what makes them last eight, on the round
they were set and rounds later; the number a Wish will heal.  The drawn ones (the sleep, a confusion, a trap, the
blood of a substitute, a flinch not yet happened) run again written on the seat's own side.
"""
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.neural.env import since                                                                  # noqa: E402
from ai.smart_ai.brain import SmartAI                                                            # noqa: E402
from ai.smart_ai.sim import Sandbox                                                              # noqa: E402
from engine import observe, project, queries                                                       # noqa: E402
from engine.events import emit                                                                   # noqa: E402
from engine.turn import field_like, side_of                                                      # noqa: E402
import tests.test_engine_turn as flow_tests                                                      # noqa: E402
from tests.fixtures import quiet                                                                 # noqa: E402

WAIT = ['Splash', 'Tackle', 'Growl', 'Rest']
FODDER = flow_tests._sheet('Magikarp', 'Leftovers', 'Swift Swim', WAIT)
TACKLER = flow_tests._sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Tackle', 'Splash', 'Growl', 'Rest'])
ATOMS = (str, bytes, int, float, bool, complex, type(None))


# ------------------------------------------------------------------ how each hidden truth is written
def _sleep(pkm, env, seat, value):
    pkm.status, pkm.status_turn = 'slp', value


def _sleeping(pkm, env, seat):
    return pkm.status, pkm.status_turn


def _confusion(pkm, env, seat, value):
    pkm.vstatus['confusion'] = value


def _trap(pkm, env, seat, value):
    pkm.vstatus['partiallytrapped'] = value
    pkm.trap_move = 'Fire Spin'


def _substitute(pkm, env, seat, value):
    pkm.vstatus['substitute'] = value


def _item(pkm, env, seat, value):
    pkm.item = pkm.base_item = value


def _ability(pkm, env, seat, value):
    pkm.current_ability = pkm.ability = pkm.base_ability = value


def _weighed(pkm, env, seat):
    return pkm.current_ability, queries.weight_of(pkm, queries.ability_in_force(pkm))


def _flinch(pkm, env, seat, value):
    pkm.vstatus['flinch'] = value


def _weather(pkm, env, seat, value):
    env.weather = env.real_weather = 'RainDance'
    env.weather_turn = value


def _terrain(pkm, env, seat, value):
    env.terrain, env.terrain_turn = 'grassyterrain', value


def _screen(pkm, env, seat, value):
    env.side_condition[seat]['reflect'] = value


def _wish(pkm, env, seat, value):
    env.slot_condition[seat]['Wish'] = {'turn': 2, 'val': value}


class Truth(object):
    """One hidden truth.  ``told`` is what the log was told of it: ``(who: ``'pkm'``, ``'seat'`` or ``'none'``; the
    event; what it carries)``, and ``rounds`` how many rounds passed since.  ``write`` sets it on the copy and ``read``
    reads it back: of the Pokemon, the field and the seat it is on.  ``one`` and ``other`` are the two ways it is
    written.  ``hides``: the projection tells otherwise than the observation of the truth does.  ``on_field``: it is of
    the field or of a Pokemon on the field, so there is none of it before the leads are chosen."""

    def __init__(self, name, told, write, read, one, other, rounds=0, hides=True, on_field=True):
        self.name, self.told, self.write, self.read = name, told, write, read
        self.one, self.other, self.rounds, self.hides, self.on_field = one, other, rounds, hides, on_field


TRUTHS = (
    Truth('the rounds left of a sleep', (('pkm', 'slp', 0),), _sleep, _sleeping, 1, 3),
    Truth('the count of a confusion', (('pkm', 'confusion', 0),), _confusion,
          lambda pkm, env, seat: pkm.vstatus['confusion'], 1, 4),
    Truth('the count of a trap', (('pkm', 'partiallytrapped', 'Fire Spin'),), _trap,
          lambda pkm, env, seat: pkm.vstatus['partiallytrapped'], 4, 5),
    Truth('the blood of a substitute', (('pkm', 'substitute', 0),), _substitute,
          lambda pkm, env, seat: pkm.vstatus['substitute'], 10.0, 60.0),
    Truth('an item that nothing announced', (), _item, lambda pkm, env, seat: pkm.item, 'Leftovers', 'Choice Band',
          hides=False, on_field=False),
    Truth('the item, announced otherwise than it is', (('pkm', 'leftovers', 0),), _item, lambda pkm, env, seat: pkm.item,
          'Leftovers', 'Choice Scarf', on_field=False),
    Truth("an ability not announced, with Light Metal's weight", (), _ability, _weighed, 'Swift Swim', 'Light Metal',
          on_field=False),
    Truth('a flinch that has not happened', (), _flinch, lambda pkm, env, seat: pkm.vstatus['flinch'], 0, 1),
    Truth('what makes a weather last eight', (('none', 'RainDance', 0),), _weather,
          lambda pkm, env, seat: env.weather_turn, 5, 8),
    Truth('what makes a weather last eight, two rounds on', (('none', 'RainDance', 0),), _weather,
          lambda pkm, env, seat: env.weather_turn, 3, 6, rounds=2),
    Truth('what makes a terrain last eight', (('none', 'grassyterrain', 0),), _terrain,
          lambda pkm, env, seat: env.terrain_turn, 5, 8),
    Truth('what makes a terrain last eight, three rounds on', (('none', 'grassyterrain', 0),), _terrain,
          lambda pkm, env, seat: env.terrain_turn, 2, 5, rounds=3),
    Truth('what makes a screen last eight', (('seat', 'reflect', 0),), _screen,
          lambda pkm, env, seat: env.side_condition[seat]['reflect'], 5, 8),
    Truth('what makes a screen last eight, four rounds on', (('seat', 'reflect', 0),), _screen,
          lambda pkm, env, seat: env.side_condition[seat]['reflect'], 1, 4, rounds=4),
    Truth('the number a Wish will heal', (), _wish, lambda pkm, env, seat: env.slot_condition[seat]['Wish'],
          100.0, 300.0),
)
BY_NAME = dict((truth.name, truth) for truth in TRUTHS)


def _stops():
    """A battle waiting at each kind of stop: ``(the stop's name, the flow)``."""
    lead = flow_tests._battle(TACKLER, TACKLER).flow
    lead.env.rng = flow_tests.Steady()
    out = [('the leads', lead)]
    flow = flow_tests._battle(TACKLER, TACKLER).flow
    flow.env.rng = flow_tests.Steady()
    flow_tests._reach(flow, flow_tests.Plan({0: ['Tackle'], 1: ['Tackle']}), 'turn', 1)
    out.append(('a turn', flow))
    flow = flow_tests._battle(flow_tests.SWEEPER, FODDER).flow
    flow.env.rng = flow_tests.Steady()
    flow_tests._reach(flow, flow_tests.Plan({0: ['Earthquake'], 1: ['Splash']}), 'switch')
    out.append(('a replacement', flow))
    flow = flow_tests._battle(flow_tests.TURNER, FODDER).flow
    flow.env.rng = flow_tests.Steady()
    flow_tests._reach(flow, flow_tests.Plan({0: ['U-turn'], 1: ['Splash']}), 'in_turn')
    out.append(('a switch inside the turn', flow))
    return out


def _hidden_of(copy, viewer):
    """The Pokemon of the other side whose hidden truth is written, and the seat it sits in: the one on the field, or
    else the first of the team that lives (before the leads, after a faint)."""
    player = copy.players[1 - viewer]
    place = player.pivot if player.pivot >= 0 and player.alive[player.pivot] else player.alive.index(1)
    return player.pkms[place], 1 - viewer


def _own_of(copy, viewer):
    """The seat's own Pokemon whose drawn truth is written, and the seat it sits in: the one on the field, or else
    the first of the team that lives."""
    player = copy.players[viewer]
    place = player.pivot if player.pivot >= 0 and player.alive[player.pivot] else player.alive.index(1)
    return player.pkms[place], viewer


def _tell(copy, pkm, truth):
    """What the log was told of the truth, then the rounds that passed since."""
    for who, event, val in truth.told:
        emit(copy.log, actor={'pkm': pkm, 'seat': copy.players[pkm.pid]}.get(who), event=event, val=val,
             players=copy.players)
    for _ in range(truth.rounds):                        # the field counts a round down: the ledger's clock
        copy.log.announced.over()


def _deep(x, memo):
    """Everything of a world, as data that compares: an atom as it is, a generator by its state, a container by what
    it holds, anything else by its class and what it holds.  What was met already is named and is not walked again;
    it is kept for as long as the walk lasts, so that nothing else takes its place in ``memo`` (by its id) meanwhile."""
    held = memo.get(id(x))
    if held is not None:
        return held[1]
    if isinstance(x, ATOMS):
        return x
    if callable(x):
        return ('callable', getattr(x, '__name__', repr(x)))
    held = memo[id(x)] = [x, ('again', type(x).__name__)]
    if isinstance(x, random.Random):
        out = ('Random', _deep(x.getstate(), memo))
    elif isinstance(x, dict):
        pairs = sorted(((_deep(key, memo), _deep(value, memo)) for key, value in x.items()), key=repr)
        out = ('dict', tuple(pairs))
    elif isinstance(x, (list, tuple)):
        out = ('seq', tuple(_deep(value, memo) for value in x))
    elif isinstance(x, (set, frozenset)):
        out = ('set', tuple(sorted(repr(_deep(value, memo)) for value in x)))
    elif hasattr(x, '__dict__'):
        out = (type(x).__name__, _deep(vars(x), memo))
    else:
        out = (type(x).__name__, _deep(dict((name, getattr(x, name)) for name in x.__slots__), memo))
    held[1] = out
    return out


def _world(flow, pid):
    """What the simulation factory is given for seat ``pid`` of ``flow``: the side the engine copies for it, the field
    as the observation tells of it, and the world of a decision made of the two -- the foe's estimate included."""
    obs = project.project(flow.game, pid)
    ai = SmartAI(seed=1)
    ai.on_team_loaded(flow.players[pid])
    with Sandbox() as box:
        ai.sandbox = box
        ctx = ai._new_context(side_of(flow.players[pid]), obs)
    return _deep((side_of(flow.players[pid]), field_like(obs['env']), ctx.env0, ctx.foe, ctx.me0, ctx.foe0,
                  ctx.round, ctx.foe_pivot, ctx.foe_weights), {})


class AHiddenTruthDoesNotReachASeat(unittest.TestCase):
    """The contract's 8.1, truth by truth, at every stop it can be at, for both seats."""

    def _apart(self, truth, own=False):
        checked = 0
        for stop, flow in _stops():
            for viewer in (0, 1):
                if truth.on_field and stop == 'the leads':
                    continue
                where = (truth.name, stop, viewer, 'own' if own else 'foe')
                a, b = flow.clone(), flow.clone()
                for copy, value in ((a, truth.one), (b, truth.other)):
                    pkm, seat = _own_of(copy, viewer) if own else _hidden_of(copy, viewer)
                    _tell(copy, pkm, truth)
                    truth.write(pkm, copy.env, seat, value)
                hidden = [_own_of(copy, viewer) if own else _hidden_of(copy, viewer) for copy in (a, b)]
                self.assertNotEqual(truth.read(hidden[0][0], a.env, hidden[0][1]),
                                    truth.read(hidden[1][0], b.env, hidden[1][1]), where)   # the truth is there to be changed
                truth_b = observe.observe(b.game, viewer)
                told_a, told_b = project.project(a.game, viewer), project.project(b.game, viewer)
                self.assertEqual(told_a, told_b, where)                      # what the seat is told ...
                if truth.hides:
                    self.assertNotEqual(told_b, truth_b, where)              # ... by the projection, not by luck
                self.assertEqual(since(a.log, (0, 0))[0], since(b.log, (0, 0))[0], where)   # what the log was told
                if not own:     # the factory is given the engine's own side whole (side_of): the truth is sanctioned there
                    self.assertEqual(_world(a, viewer), _world(b, viewer), where)   # what the factory is given
                checked += 1
        return checked

    @quiet
    def test_the_rounds_left_of_a_sleep(self):
        self.assertEqual(self._apart(BY_NAME['the rounds left of a sleep']), 6)

    @quiet
    def test_the_count_of_a_confusion(self):
        self.assertEqual(self._apart(BY_NAME['the count of a confusion']), 6)

    @quiet
    def test_the_count_of_a_trap(self):
        self.assertEqual(self._apart(BY_NAME['the count of a trap']), 6)

    @quiet
    def test_the_blood_of_a_substitute(self):
        self.assertEqual(self._apart(BY_NAME['the blood of a substitute']), 6)

    @quiet
    def test_an_item_that_nothing_announced(self):
        self.assertEqual(self._apart(BY_NAME['an item that nothing announced']), 8)

    @quiet
    def test_the_item_announced_otherwise_than_it_is(self):
        self.assertEqual(self._apart(BY_NAME['the item, announced otherwise than it is']), 8)

    @quiet
    def test_an_ability_not_announced_with_light_metal_s_weight(self):
        self.assertEqual(self._apart(BY_NAME["an ability not announced, with Light Metal's weight"]), 8)

    @quiet
    def test_a_flinch_that_has_not_happened(self):
        self.assertEqual(self._apart(BY_NAME['a flinch that has not happened']), 6)

    # the same drawn truths, written on the seat's own side (pending issue 136): the projection hides them there too
    @quiet
    def test_the_rounds_left_of_my_own_sleep(self):
        self.assertEqual(self._apart(BY_NAME['the rounds left of a sleep'], own=True), 6)

    @quiet
    def test_the_count_of_my_own_confusion(self):
        self.assertEqual(self._apart(BY_NAME['the count of a confusion'], own=True), 6)

    @quiet
    def test_the_count_of_my_own_trap(self):
        self.assertEqual(self._apart(BY_NAME['the count of a trap'], own=True), 6)

    @quiet
    def test_the_blood_of_my_own_substitute(self):
        self.assertEqual(self._apart(BY_NAME['the blood of a substitute'], own=True), 6)

    @quiet
    def test_a_flinch_that_has_not_happened_to_me(self):
        self.assertEqual(self._apart(BY_NAME['a flinch that has not happened'], own=True), 6)

    @quiet
    def test_what_makes_a_weather_last_eight(self):
        self.assertEqual(self._apart(BY_NAME['what makes a weather last eight']), 6)

    @quiet
    def test_what_makes_a_weather_last_eight_rounds_later(self):
        self.assertEqual(self._apart(BY_NAME['what makes a weather last eight, two rounds on']), 6)

    @quiet
    def test_what_makes_a_terrain_last_eight(self):
        self.assertEqual(self._apart(BY_NAME['what makes a terrain last eight']), 6)

    @quiet
    def test_what_makes_a_terrain_last_eight_rounds_later(self):
        self.assertEqual(self._apart(BY_NAME['what makes a terrain last eight, three rounds on']), 6)

    @quiet
    def test_what_makes_a_screen_last_eight(self):
        self.assertEqual(self._apart(BY_NAME['what makes a screen last eight']), 6)

    @quiet
    def test_what_makes_a_screen_last_eight_rounds_later(self):
        self.assertEqual(self._apart(BY_NAME['what makes a screen last eight, four rounds on']), 6)

    @quiet
    def test_the_number_a_wish_will_heal(self):
        self.assertEqual(self._apart(BY_NAME['the number a Wish will heal']), 6)

    @quiet
    def test_the_stops_are_the_four_kinds_and_the_pokemon_is_the_other_side_s(self):
        self.assertEqual([flow.pending.kind for _, flow in _stops()], ['lead', 'turn', 'switch', 'in_turn'])
        for _, flow in _stops():
            for viewer in (0, 1):
                pkm, seat = _hidden_of(flow, viewer)
                self.assertEqual(seat, 1 - viewer)
                self.assertIs(pkm, flow.players[1 - viewer].pkms[pkm.pkm_id])

    def test_the_world_is_made_of_the_observation_and_changes_when_it_does(self):
        """The comparison of the worlds is not vacuous: a world made of another observation is another world (the foe's
        estimate holds what the observation says of the foe's HP)."""
        flow = _stops()[1][1]
        a, b = flow.clone(), flow.clone()
        pkm, seat = _hidden_of(b, 0)
        pkm.HP = pkm.HP // 2
        self.assertNotEqual(_world(a, 0), _world(b, 0))
        self.assertEqual(_world(a, 0), _world(flow.clone(), 0))
        self.assertNotEqual(_world(a, 1), _world(b, 1))            # the other seat's own side: whole, so it differs


if __name__ == '__main__':
    unittest.main()
