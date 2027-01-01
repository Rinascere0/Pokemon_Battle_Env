"""What a seat is told of the battle: ``observe`` under the information contract (stage 3, the close-out).

``observe(game, pid)`` (``engine/observe.py``) is the truth as the engine keeps it, cut to what a game shows of the
other side.  ``project(game, pid)`` is that answer under the contract (``docs/INFORMATION_CONTRACT.md``,
section 5): of the other side and of the field, only what the announcements, the visible effects and the public
history determine.  It is ``observe``'s dictionary with some of its values written otherwise -- the same keys, in
the same order, nothing added and nothing taken out.  Of the seat's own side, the lengths drawn in the dark are
hidden too (pending issue 136); the rest is told whole, as before.

Of a Pokemon of the other side:

* ``status_turn``: asleep, 0 (how long it sleeps was drawn at random); the rest as before (the count of a bad
  poison is counted in the open).
* ``vstatus``: a flag, 1 or 0, where the count is drawn at random or is the engine's own arithmetic (confusion, a
  trap, the blood of a substitute) and where the engine never counts the status down (magnet rise, telekinesis,
  laser focus: the value stays what it was set to until the Pokemon switches out).  The count where the engine
  counts the status down from the duration its move fixes (taunt and encore 3; disable, heal block and embargo 5):
  the duration less the rounds since it was announced, never below 0 nor above the truth.  A flinch from its
  announcement (``+flinch``, when the Pokemon is about to act) on, not from the hit that wrote it.
* ``weight``: the dex weight unless the ability was announced (Light Metal and Heavy Metal would tell it).
* ``item``: ``'unrevealed'``; the name once an event that makes text named it (``use_item``, ``obtain``,
  ``knockoff``, ``leftovers``, ...: ``Told.note``); ``None`` once an event said it is gone.
* Under an Illusion: the type, the gender and the weight of the Pokemon it shows itself as.
* ``moves``: ``pp`` never below 0.

Of a Pokemon of the seat's own side (the same hiding, what its sleeper cannot count): ``status_turn`` asleep, 0;
``vstatus`` a flag where the count is drawn or the engine's own arithmetic and a flinch from its announcement;
everything else -- items, ability, moves, weight, forms, the counted statuses of ``LEFT`` -- the truth.

Of the field: what is left of a weather, a terrain or a screen of the other side is told as at most five less
the rounds since it was announced, until five rounds are over -- whether the item that makes it last eight was
there is not told before then -- and what is left after (it outlasted five rounds: so the item is public).  The
seat's own screens are told as they are (its Pokemon's items are told whole), and the number the other side's
Wish will heal is not told (the seat's own Wish is told whole).  Everything else is as ``observe`` gives it: a
side condition other than the three screens and a pseudo-weather last what their move or the engine fixes and
are announced when they are set, so what is left of them is public.

The public history
------------------
What is counted is counted from the announcements, not read off the engine: ``Told`` is a ledger of what the seats
were told, as far as the projection reads it.  A log that keeps events holds one (``log.announced``: ``BattleLog``,
``EventLog``) and ``emit`` (``engine/events.py``) tells it of every event it hands the log, as the log is given it;
the field tells it when a round is counted down (``Env.step``), which is the ledger's clock.  A copy of a battle
holds a copy of it (``engine.turn.TurnFlow.clone``).  A log that keeps nothing (a battle the strategy AI simulates)
holds none, and the projection then tells a status as a flag, a flinch as not happened, an item as
``'unrevealed'`` and a weather, a terrain or a screen as at most five: never more than it could know.

Nothing here changes the battle, draws a number or tells the log; what is handed back is a dictionary of new
containers, as ``observe`` hands back.
"""
from data.moves import Moves
from data.pokedex import pokedex
from engine import queries
from engine.observe import UNREVEALED, observe

from engine.ids import logType, vstatus_turn
from engine.rules.items import MEGA_STONES as mega_stones


# What a weather, a terrain or a screen lasts without the item that makes it last longer (eight with it).
FIVE = 5
WEATHERS = (frozenset(move['weather'] for move in Moves.values() if move.get('weather'))
            | frozenset(('desolateland', 'primordialsea', 'deltastream')))
TERRAINS = frozenset(move['terrain'] for move in Moves.values() if move.get('terrain'))
# The three screens, as ``Env.add_sidecond`` names them in its announcement (the seat is the actor) and as a
# condition of a side is keyed.  Every other condition of a side, and every pseudo-weather, lasts what its move or
# the engine fixes: announced when it is set, so what is left of it is public.
SCREENS = ('reflect', 'lightscreen', 'auroraveil')

# The volatile statuses whose remaining turns the information contract projects to the other side
# (docs/INFORMATION_CONTRACT.md, ai/neural/encode.py MAPPING=1, ui/format.py _VSTATUS_TOLD):
# counted down every round in ``end_turn`` from a fixed duration.  Short move-internal volatiles
# (``bide``, ``charge``, ``laserfocus``) are counted down by the engine (pending issue 138) but
# kept as flags in the projection so the information contract and neural MAPPING=1 stay intact.
_SHORT_VOLATILES = frozenset(('bide', 'charge', 'laserfocus'))
LEFT = {}
for _move in Moves.values():
    _status, _condition = _move.get('volatileStatus'), _move.get('condition') or {}
    if _status in vstatus_turn and _status not in _SHORT_VOLATILES and _condition.get('duration', 0) > 1:
        LEFT.setdefault(_status, set()).add(_condition['duration'])
LEFT = dict((status, min(turns)) for status, turns in LEFT.items())

# The events that make text naming an item (``BattleLog.translate``): of the actor, who holds it from then on ...
HELD = {'leftovers': 'Leftovers', '+blacksludge': 'Black Sludge', '-blacksludge': 'Black Sludge',
        'shellbell': 'Shell Bell', 'balloon': 'Air Balloon', 'toxicorb': 'Toxic Orb', 'flameorb': 'Flame Orb'}
# ... or no longer holds it ...
GONE = {'-balloon': 'Air Balloon'}
# ... and of another Pokemon, the one the event names as its target: the holder of what hurt the actor.
HURTS = {'rockyhelmet': 'Rocky Helmet'}
# A Mega Evolution names the form it makes, not the stone: the stone is the one that makes that form.
STONE = dict((species + '-Mega' + ('-' + stone[-1] if stone.endswith((' X', ' Y')) else ''), stone)
             for stone, species in mega_stones.items())


class Told(object):
    """What the seats were told, as far as ``project`` reads it: told by ``emit`` of every event a log takes, as
    the log is given it (``note``).  It holds values only: a Pokemon is ``(its seat, its place in the team)``.

    ``rounds``: how many rounds were counted down since the battle began -- the field tells it at every
    ``Env.step``, where what is left of everything is counted, so that what a replacement announces as it comes in
    at the end of a round is of the round it takes effect in (0 while the first round is on).  ``told_of``: how
    many events it was told.  ``weather`` and ``terrain``: the round each was announced in, ``None`` while none is
    on.  ``sides``: ``(seat, screen)`` -> the round it was announced in.  ``counts``: ``(seat, place, status)`` ->
    the round a counted status was announced in.  ``flinched``: ``(seat, place)`` -> the round its flinch was
    announced in.  ``items``: ``(seat, place)`` -> ``(held, the name)``.
    """

    def over(self):
        """A round was counted down (``Env.step``): what is told from now on is the next round's."""
        self.rounds += 1
        self.acted.clear()

    def __eq__(self, other):
        """Two ledgers told the same, in the same rounds, are the same."""
        return isinstance(other, Told) and vars(self) == vars(other)

    def __init__(self):
        self.rounds = 0
        self.told_of = 0
        self.weather = None
        self.terrain = None
        self.sides = {}
        self.counts = {}
        self.flinched = {}
        self.items = {}
        self.acted = set()

    def note(self, actor, event, target, val=0, type=logType.common):
        """One event as the log is given it: the records ``emit`` made (``EventSeat``, ``EventMon``), or the engine's
        object in the place of one (a reader handed both, as the memory of the neural player is, reads them the same:
        ``_seated``).  Nothing of either is kept: only where it sat."""
        self.told_of += 1
        if type == logType.ability or not isinstance(event, str):
            return
        now = self.rounds
        ended = event[0] == '-' and event[1:]
        actor, target = _seated(actor), _seated(target)
        if actor is None:
            if event in WEATHERS:
                self.weather = now
            elif event in TERRAINS:
                self.terrain = now
            elif ended in WEATHERS:
                self.weather = None
            elif ended in TERRAINS:
                self.terrain = None
        elif isinstance(actor, int):                # a seat
            if event in SCREENS:
                self.sides[(actor, event)] = now
            elif ended in SCREENS:
                self.sides.pop((actor, ended), None)
        else:
            key = actor
            if event in ('use', '+flinch', '+slp', '+par', '+frz', '+confusion', '+taunt', '+attract', '+mustrecharge', '+truant'):
                self.acted.add(key)
            if event in HELD:
                self.items[key] = (True, HELD[event])
            elif event in GONE:
                self.items[key] = (False, GONE[event])
            elif event == 'use_item':
                self.items[key] = (False, val)
            elif event == 'burnitem':
                self.items[key] = (False, val)
            elif event == 'obtain':
                self.items[key] = (True, val)
            elif event == 'mega' and val in STONE:
                self.items[key] = (True, STONE[val])
            elif event == '+flinch':
                self.flinched[key] = now
            elif event in LEFT:
                self.counts[key + (event,)] = now + (1 if event in ('taunt', 'encore') and key in self.acted else 0)
            elif ended in LEFT or event == '-vstatus':
                self.counts.pop(key + (val if event == '-vstatus' else ended,), None)
            elif isinstance(target, tuple):       # a Pokemon
                where = target
                if event in HURTS:
                    self.items[where] = (True, HURTS[event])
                elif event in ('knockoff', 'steal'):
                    self.items[where] = (False, val)
                elif event == '+frisk':
                    self.items[where] = (True, val)
                elif event == 'trick':
                    self.items[where] = (False, None)      # what it held went to the actor; what it got is told after


def _seated(who):
    """A player or a Pokemon an event tells of it, as the ledger keys it: the seat's ``pid``, a Pokemon ``(pid, its
    place in the team)``; ``None`` for nothing.  A record as the log keeps it (``EventMon.player.pid``, ``pkm_id``) and
    the engine's object it stands for (a Pokemon of the engine knows its seat as ``pid``) read the same."""
    if who is None:
        return None
    place = getattr(who, 'pkm_id', None)
    owner = getattr(who, 'player', None)
    pid = who.pid if owner is None else owner.pid
    return pid if place is None else (pid, place)


def _left_of_field(value, since, now):
    """What is told of what is left of a weather, a terrain or a screen: the truth is ``value``, the round it was
    announced in ``since`` and ``now`` the round the ledger stands in.  While fewer than five rounds passed it is at
    most five less the rounds that passed (what makes it eight is not told before then); after that, what is left.
    When nothing was announced, at most five.  Never more than the truth."""
    if value <= 0:
        return value
    if since is None:
        return min(value, FIVE)
    elapsed = now - since
    return min(value, FIVE - elapsed) if elapsed < FIVE else value


def _left_of_status(value, length, since, now):
    """What is told of what is left of a status the engine counts down from ``length``: the duration less the
    rounds since it was announced, never below 0 and never above the truth.  (What the engine keeps can outlast
    what the announcement leaves: a counted status it leaves on a Pokemon that fainted, where it counts nothing
    down.  What the public history says is over is over, though the engine still has it.)  When nothing was
    announced, a flag."""
    if value <= 0 or since is None:
        return int(value > 0)
    return min(value, max(0, length - (now - since)))


def _tell_mon(info, pkm, key, foe, told):
    """Rewrite in ``info`` (``observe.foe_mon`` of ``pkm``) what the contract tells otherwise; ``key`` is
    ``(the seat of pkm, its place in the team)`` and ``told`` the ledger of the log, or ``None``."""
    if pkm.status == 'slp':
        info['status_turn'] = 0
    if pkm.ability == 'Illusion' and pkm.name != pkm.base_name:
        shown = pokedex.get(pkm.name.replace(' ', '').replace('-', '').lower())
        if shown:                                         # as it shows itself: the types and the weight of that one ...
            info['type'] = list(shown['types'])
            info['weight'] = shown['weightkg']
        for other in reversed(foe.pkms):                  # ... and the gender of the last of its team of that name
            if other is not pkm and other.name == pkm.name:   # (the one whose name the engine gave it)
                info['gender'] = other.gender
                break
    else:
        info['weight'] = queries.weight_of(pkm, queries.ability_in_force(pkm) if pkm.ability_revealed else None)
    item = None if told is None else told.items.get(key)
    info['item'] = UNREVEALED if item is None else (item[1] if item[0] else None)
    now = 0 if told is None else told.rounds
    for name, value in info['vstatus'].items():
        if not value:
            continue
        if name in LEFT:
            info['vstatus'][name] = _left_of_status(
                value, LEFT[name], None if told is None else told.counts.get(key + (name,)), now)
        elif name == 'flinch':
            info['vstatus'][name] = int(told is not None and told.flinched.get(key) == now)
        else:
            info['vstatus'][name] = 1
    for slot in info['moves']:
        if 'pp' in slot and slot['pp'] < 0:
            slot['pp'] = 0


def _tell_field(field, told, pid):
    """Rewrite in ``field`` (``observe.field_of``) what the contract tells otherwise; ``pid`` is the seat asked: what
    is told otherwise is of the other side (its screens, its Wish) and of what both count in the open (the weather,
    the terrain).  The seat's own screens are its own to know -- the items of its Pokemon are told whole -- so they
    are told as they are."""
    now = 0 if told is None else told.rounds
    field['weather']['remain'] = _left_of_field(field['weather']['remain'], None if told is None else told.weather, now)
    field['terrain']['remain'] = _left_of_field(field['terrain']['remain'], None if told is None else told.terrain, now)
    other = field['sidecond'][1 - pid]
    for wall in SCREENS:
        other[wall] = _left_of_field(other[wall], None if told is None else told.sides.get((1 - pid, wall)), now)
    wish = field['slotcond'][1 - pid].get('Wish')
    if wish is not None:
        field['slotcond'][1 - pid]['Wish'] = {'turn': wish['turn']}   # what it will heal is the other side's to know


def _tell_mine(info, pkm, key, told):
    """Rewrite in ``info`` (``observe.own_mon`` of ``pkm``) what the contract hides of the seat's own side too
    (pending issue 136): the lengths drawn in the dark, symmetric with what the other side is told.  The sleep
    was drawn a length its sleeper never saw; a confusion, a trap and the blood of a substitute are counted
    where the seat cannot count; a flinch is told from its announcement, not from the hit that wrote it.  What
    is fixed and countable -- a taunt, an encore, the short move-internal volatiles of ``LEFT`` -- stays the
    truth, and so does everything else of the seat's own side: its items, its ability, its moves, its forms."""
    if pkm.status == 'slp':
        info['status_turn'] = 0
    now = 0 if told is None else told.rounds
    for name, value in info['vstatus'].items():
        if not value:
            continue
        if name == 'flinch':
            info['vstatus'][name] = int(told is not None and told.flinched.get(key) == now)
        elif name not in LEFT:
            info['vstatus'][name] = 1


def project(game, pid):
    """What seat ``pid`` is told of the battle ``game`` holds: ``observe(game, pid)`` under the information
    contract (the module's).  ``game`` is what holds a battle together, as for ``observe``: ``players``, ``env``,
    ``Round`` and the ``log`` -- whose ``announced`` is the ledger, when it keeps one."""
    seen = observe(game, pid)
    told = getattr(game.log, 'announced', None)
    player, foe = game.players[pid], game.players[1 - pid]
    for place, (info, pkm) in enumerate(zip(seen['my_team']['pkms'], player.pkms)):
        _tell_mine(info, pkm, (player.pid, place), told)
    for place, (info, pkm) in enumerate(zip(seen['foe_team']['pkms'], foe.pkms)):
        _tell_mon(info, pkm, (foe.pid, place), foe, told)
    _tell_field(seen['env'], told, pid)
    return seen
