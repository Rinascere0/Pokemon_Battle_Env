# -*- coding: utf-8 -*-
"""The presenter of the battle window: what each control of the window shows, computed from what the seat is told.

Pure Python (no PyQt5, no window, no network): the web server can import it on its own.  A message of the seat is
fed one at a time (``Presenter.feed``) and each answers a view model -- plain dicts, lists and tuples, so it can be
written as JSON: the words of the round badge and of the condition panel, what the four move buttons say, what the
switch slots say, the two Pokémon on the field, what can be clicked, the flags of the battle and the wording of the
turn prompt.  What is not in it, and each client works out for itself: geometry and font sizes (how wide an HP bar
is, where a row of badges stands), and animation (an HP bar walking from its old value to its new one, and to zero
and out when a Pokémon faints).  The desktop window (``ui/battle_window.py``) sets a view model onto its controls
(``Client_UI.apply``); until batch 4f-2 of the refactor (2026-12-09) all of this was computed in ``Client_UI.update``.

The presenter remembers two things between messages, which no single message can say: which Pokémon was on the
field for each side at the last message and whether it was alive (so it can tell that the one on the field has
just fainted, or that another came out), and the flags of the battle (started, over, who lost, stopped without a
result), kept as the window kept them: a live message sets them, a replayed one does not touch them.
"""
from data.moves import Moves

from net.ids import Signal
from ui.display import Color


from data.keys import icon_key, item_to_key, move_to_key, pkm_to_key

from ui.format import (
    _STATUS_BADGES,
    _field_tokens,
    _pivot_field_caption_parts,
    _pivot_tokens,
    _side_tokens,
    _tokens_tip,
    _turn_prompt,
    hp_rgb,
    move_to_tip,
    pkm_to_tip)

# how many move buttons a window has
MOVE_BUTTONS = 4
# a move button with nothing to show -- cleared -- and the same where the window leaves the tooltip the button had
NO_MOVE = {'text': '', 'tip': '', 'colour': None, 'enabled': False, 'info': None}
NO_MOVE_KEEPING_ITS_TIP = dict(NO_MOVE, tip=None)
# the move a Pokemon makes when none of its own may be chosen (its key in data/moves.py): it has no PP to count
STRUGGLE = 'struggle'


def struggle_button():
    """The move button of Struggle: the one move a seat may hand in while none of the moves of the Pokemon on the
    field may be chosen (the engine takes any slot as Struggle, ``engine/actions.py``).  It is not one of the
    Pokemon's moves and has no type of its own in the game (the data's is what the engine goes by), so its card
    carries no type's colour."""
    info = Moves[STRUGGLE]
    return {'text': info['name'] + '\n-/-', 'tip': move_to_tip(info), 'colour': None, 'enabled': True,
            'info': move_info_line(info)}


def _rgb_csv(rgb):
    return '%d,%d,%d' % rgb


def _switch_lock(pivot, masks, action_required, alive_others):
    """Why the one on the field cannot be switched out while a move is asked for (``''`` where it can, where
    nothing else is asked, or where there is nobody to send in).  The seat is told whether it may
    (``masks['switch']``) and not why: the reason is named where the Pokémon's own volatiles say it, and otherwise
    said in a word of the window's.  It is for the mark on the card of the one on the field (2026-12-12)."""
    if not alive_others or masks.get('switch') or action_required != Signal.Move:
        return ''
    vstatus = pivot.get('vstatus') or {}
    if vstatus.get('mustrecharge'):
        return 'It must recharge: it cannot switch out this turn'
    if vstatus.get('partiallytrapped'):
        return 'It is trapped: it cannot switch out this turn'
    return 'It cannot switch out this turn'


def move_info_line(move_info):
    """The smaller line of a move's card: its type and its category (``'Ground · Physical'``).  The PP are the
    second line of the button's text, as they always were; the card shows them after this (2026-12-12)."""
    return move_info['type'] + ' · ' + move_info['category']


def _prompt_shown(prompt):
    """``(kind, text)`` of a prompt as a view model carries it."""
    return {'kind': prompt[0], 'text': prompt[1]}


class Presenter:
    """One seat's view models.  ``online``: the seat plays a person on a server (it is what the prompt says while
    the seat waits for one)."""

    def __init__(self, online=False):
        self.online = online
        self.reset()

    def reset(self):
        """Another battle (the window's ``flush_ui``): nothing was seen yet."""
        self.reset_field()
        self.started = False
        self.over = False
        self.loser = None
        self.aborted = False

    def reset_field(self):
        """Nothing was on the field at the last message (the window shows a replay from its start)."""
        self._on_field = {'my': (None, False), 'foe': (None, False)}

    def on_field(self, side):
        """Which Pokémon of ``side`` was on the field at the last message (its ``field``), or ``None``."""
        return self._on_field[side][0]

    # ---- what the messages say of the battle and of the prompt -----------------------------------------------

    def prompt_kind(self, action_required, replaying=False, replay_done=False, me=None):
        """Which wording of the turn prompt fits: by the replay, the result, what is asked.  ``me`` is the seat's
        own name where it has one (a result is whose loss it is)."""
        if replaying:
            return 'replay'
        if replay_done:
            return 'replay_done'
        if self.over:
            loser = self.loser
            if loser is None or not me:
                return 'over'
            return 'lost' if loser == me else 'won'
        if self.aborted:
            return 'ended'
        if action_required == Signal.Move:
            return 'move'
        if action_required in (Signal.Switch, Signal.Switch_in_turn):
            return 'switch'
        if self.started:
            return 'waiting'
        return 'matchmaking' if self.online else 'idle'

    def prompt(self, action_required, replaying=False, replay_done=False, me=None, round_no=None):
        """``(kind, text)`` of the turn prompt as things stand -- also between two messages: after an answer was
        sent, when a replay ended, when the window was cleared for another battle."""
        kind = self.prompt_kind(action_required, replaying, replay_done, me)
        return _turn_prompt(kind, self.online, round_no)

    def prompts(self, action_required=None, me=None, round_no=None):
        """The turn prompt at the moments no message of the seat comes with one, as the desktop window works it out
        between two messages (``Client_UI._refresh_prompt``): ``{'sent', 'replay', 'replay_done'}``, each ``{'kind',
        'text'}`` as a view model's ``prompt`` is.  ``sent``: the seat answered and nothing new was said yet (it is
        asked for nothing: it waits); ``replay``: a message of this round is being replayed; ``replay_done``: the
        replay just ended.  As things stand: after ``feed`` gave the message these are the prompts of.  For a window
        that has no presenter of its own -- the page, whose wording comes with each message from the server."""
        return {
            'sent': _prompt_shown(self.prompt(None, me=me, round_no=round_no)),
            'replay': _prompt_shown(self.prompt(action_required, replaying=True, me=me, round_no=round_no)),
            'replay_done': _prompt_shown(self.prompt(action_required, replay_done=True, me=me, round_no=round_no)),
        }

    @staticmethod
    def conditions(state):
        """The three rows of the condition panel as lists of tokens: field-wide effects, then each side's own."""
        env = (state or {}).get('env') or {}
        pkms = ((state or {}).get('my_team') or {}).get('pkms') or []
        my_pid = pkms[0].get('belong') if pkms else 0
        sides = env.get('sidecond') or []
        slots = env.get('slotcond') or []
        if not (type(my_pid) is int and 0 <= my_pid < len(sides)):
            my_pid = 0
        foe_pid = 1 - my_pid
        return [
            _field_tokens(env),
            _side_tokens(sides[my_pid] if my_pid < len(sides) else {},
                         slots[my_pid] if my_pid < len(slots) else None),
            _side_tokens(sides[foe_pid] if foe_pid < len(sides) else {},
                         slots[foe_pid] if foe_pid < len(slots) else None),
        ]

    def on_the_field(self, side, team, foe=False):
        """The Pokémon of one side that is on the field, as this message tells of it, and remembers it for the
        next one.  ``field`` is which one (its place in the team and its name; nothing on the field: ``None``);
        ``fainted``: it was on the field and alive at the last message and is not alive now; ``changed``: it is not
        the one that was on the field at the last message.  ``caption`` is the name tag in two parts (the name, and
        the gender sign and the level that follow it) and ``badges`` the tokens above it -- only where something is
        on the field."""
        index = team['pivot']
        pkm = team['pkms'][index]
        field = (index, pkm['name']) if index != -1 else None
        alive = bool(field and pkm['alive'])
        was_field, was_alive = self._on_field[side]
        fainted = bool(field and not alive and was_alive and was_field == field)
        changed = field != was_field
        self._on_field[side] = (field, alive)
        return {
            'field': field,
            'alive': alive,
            'fainted': fainted,
            'changed': changed,
            'hp': pkm['hp_perc'],
            'sprite': None if field is None else ('substitute' if pkm['vstatus']['substitute'] else pkm['name']),
            'tip': pkm_to_tip(pkm) if field is not None else '',
            'caption': _pivot_field_caption_parts(pkm) if field is not None else None,
            'badges': _pivot_tokens(pkm, foe) if field is not None else [],
        }

    # ---- a message ---------------------------------------------------------------------------------------------

    def feed(self, state, action_required=None, replay_only=False, replaying=False, replay_done=False, me=None):
        """The view model of one message of the seat.  ``state`` is what the seat is told of the battle
        (``Game.get_state``); ``action_required`` is what it is asked for, as the window keeps it (what it was
        asked lasts until it is told otherwise).  ``replay_only``: a window that shows replays and nothing else,
        which shows a move it is not told of by whatever name the state has for it.  ``replaying``: the message is
        one a replay was saved with, not one of the battle -- the flags of the battle stay as the battle left them
        and ``buttons`` is ``None`` (the window keeps its lock of the replay).  ``replay_done`` and ``me`` are for
        the prompt.

        ``moves[i]['enabled']`` is ``None`` where the message does not say whether the button can be clicked
        (nothing is asked: it stays as it was), and ``moves[i]['tip']`` is ``None`` where the button shows no move
        and the window leaves the tooltip it had.  Where a move is asked for and none of the Pokemon's moves may
        be chosen, the first button is Struggle, the only move the seat may hand in, and the other three are
        cleared.  ``buttons`` says whether Surrender, Rematch and Replay can be
        clicked; at the end of a battle Replay can be where the client has a replay to show.
        """
        Round = state['round']
        game_over = state.get('loser') is not None

        my_team = state['my_team']
        my_pkms = my_team['pkms']
        foe_team = state['foe_team']

        masks = my_team['masks']
        switch_mask = masks['switch']
        move_mask = masks['move']
        mega_mask = masks['mega']
        z_mask = masks['z']

        my = self.on_the_field('my', my_team)
        foe = self.on_the_field('foe', foe_team, foe=True)
        pivot = my_pkms[my_team['pivot']]

        # a live message says how the battle stands; one that is replayed does not touch what the battle said
        live = not replay_only and not replaying
        if live:
            self.started = True
            self.over = game_over
            self.loser = state.get('loser')
            self.aborted = not game_over and action_required == Signal.End
        # the inputs stay locked once the battle is over, or was stopped before a result
        ended = game_over or (self.aborted and live)
        # A battle that has decided is not done on show yet: while the last lines are still playing
        # and the battle has not asked its End, the buttons keep their lock (pending issue 118) --
        # clicking Replay there cut the beat being played short.  Everything else of the window keys
        # on ``ended``; only the buttons wait for the End.
        done = (game_over and (action_required == Signal.End or not live)) or (self.aborted and live)
        # Whether the seat is asked for something now.  ``None`` and ``False`` both say no: ``False`` is a window's
        # first value and ``None`` what it has after an answer, before the next ask.  A window that comes to a battle
        # in its middle (a client that was restarted, a page that was reloaded after it answered) was asked for nothing
        # yet; by "not None" its buttons were lit by the masks, as if it were asked (PR #92).
        asked = bool(action_required)

        moves = []
        choosing = False                    # the Pokemon's own moves are what the seat may choose among
        for i, move in enumerate(pivot['moves']):
            if replay_only:
                name = move.get('name') or ''
                if not name or name == 'unrevealed':
                    moves.append(dict(NO_MOVE))
                    continue
                try:
                    move_info = Moves[move_to_key(name)]
                except KeyError:
                    moves.append({'text': name + '\n' + str(move.get('pp', '')) + '/' + str(move.get('maxpp', '')),
                                  'tip': '', 'colour': None, 'enabled': False, 'info': None})
                    continue
                attr_key = move_info['type'].lower()
                moves.append({'text': name + '\n' + str(move['pp']) + '/' + str(move['maxpp']),
                              'tip': move_to_tip(move_info), 'colour': Color[attr_key], 'enabled': False,
                              'info': move_info_line(move_info)})
                continue
            if ended or action_required in [Signal.Switch, Signal.Switch_in_turn] or not foe['alive']:
                moves.append(dict(NO_MOVE_KEEPING_ITS_TIP))
            else:
                choosing = True
                move_info = Moves[move_to_key(move['name'])]
                attr_key = move_info['type'].lower()
                moves.append({'text': move['name'] + '\n' + str(move['pp']) + '/' + str(move['maxpp']),
                              'tip': move_to_tip(move_info), 'colour': Color[attr_key],
                              'enabled': move_mask[i] if asked else None, 'info': move_info_line(move_info)})
        # No move of the Pokemon on the field may be chosen while a move is asked for -- none of them has PP, or
        # the one it is locked into (by a Choice item, by Encore) cannot be used and the others are locked -- so it
        # struggles, and that is the one move the seat may hand in (the engine takes any slot as Struggle).  The
        # window offers it alone (until 2026-12-13 the four buttons were grey and a person could not move at all).
        struggling = choosing and asked and not any(move_mask)
        if struggling:
            moves = [struggle_button()] + [dict(NO_MOVE) for _ in range(MOVE_BUTTONS - 1)]
        moves.extend(dict(NO_MOVE) for _ in range(MOVE_BUTTONS - len(moves)))

        # The powers can be used while a move is asked and the one on the field can take it.  (While the turn
        # is being played -- a state comes with every beat and nothing is asked -- they stay grey, as the moves
        # stay disabled; they used to come back enabled between the beats, which nobody saw in a tick box and
        # is plain in a button that turns blue.)  The Pokemon may still Mega Evolve as it struggles; a Z move is
        # made of one of its own moves, not of Struggle.
        powers_asked = not replay_only and not ended and asked and my['alive']

        # The six slots are cards (2026-12-12): beside what they always said -- whether they can be clicked, their
        # hover text, the line of their HP and the colour of their HP bar -- which of them is on the field, how full
        # its bar is, its status condition as a tag (BRN, PAR ...; of a Pokémon that is alive), and for the one on
        # the field why it cannot be switched out where it cannot (``lock``).
        on_field = my_team['pivot']
        lock = '' if replay_only or replaying or ended else _switch_lock(
            pivot, masks, action_required, any(pkm['alive'] for i, pkm in enumerate(my_pkms) if i != on_field))
        switch = []
        for index, pkm in enumerate(my_pkms):
            hp_perc = pkm['hp'] / pkm['maxhp'] if 'hp' in pkm else pkm['hp_perc']
            badge = _STATUS_BADGES.get(str(pkm['status']).lower()) if pkm.get('status') else None
            mine = index == on_field and on_field != -1
            switch.append({
                'enabled': (not replay_only and not ended
                            and asked and (switch_mask or action_required in [Signal.Switch, Signal.Switch_in_turn])
                            and pkm['alive']),
                'tip': pkm_to_tip(pkm),
                'colour': _rgb_csv(hp_rgb(hp_perc)),
                'picture': icon_key(pkm['name']) + '.png',
                'name': pkm['name'],
                'hp_line': str(pkm['hp']) + '/' + str(pkm['maxhp']),
                'faint': not pkm['alive'],
                'on_field': mine,
                'hp': hp_perc,
                'status': (badge[0] if badge else str(pkm['status']).upper()) if pkm.get('status') and pkm['alive'] else '',
                'lock': lock if mine else '',
            })
        if my['alive'] and not ended:
            switch[my_team['pivot']]['enabled'] = False       # the one on the field cannot be switched to

        # The stone the one on the field holds is the mark of the powers it can be given: a Mega Stone that of
        # Mega, a Z-Crystal that of Z-Move (the picture is powers/<power>/<the stone's key>.png).
        held = pivot.get('item') if my['field'] else None
        stone = item_to_key(held) if isinstance(held, str) else None

        if replaying:
            buttons = None
        elif done:
            buttons = {'surrender': False, 'rematch': not replay_only, 'replay': True}
        elif ended:
            # decided, but the battle has not said it is done yet (pending issue 118)
            buttons = {'surrender': False, 'rematch': False, 'replay': False}
        else:
            buttons = {'surrender': not replay_only, 'rematch': False, 'replay': False}

        prompt = self.prompt(action_required, replaying=replaying, replay_done=False if live else replay_done,
                             me=me, round_no=Round)
        return {
            'round': Round,
            'round_tip': _tokens_tip(_field_tokens(state['env'])),
            'cond': self.conditions(state),
            'my': dict(my, item=held),
            'foe': foe,
            'moves': moves,
            # ``masks.mega`` says whether the one on the field can take a Mega Evolution at all (it holds the stone and has not
            # already evolved), ``masks.z`` the same for each move: the window shows the way to a power only where the
            # power can be had (2026-12-12), as it says so before anything is asked.
            'masks': ({'move': move_mask, 'z': z_mask, 'mega': mega_mask} if my['alive']
                      else {'move': [False] * 4, 'z': [False] * 4, 'mega': False}),
            'powers': {'mega': powers_asked and bool(mega_mask), 'z': powers_asked and any(z_mask) and not struggling,
                       'stone': stone},
            'switch': switch,
            'team': [{'picture': pkm['name'].replace(' ', '-').lower() + '.gif', 'faint': not pkm['alive'],
                      'tip': pkm_to_tip(pkm), 'name': pkm['name'], 'hp_line': str(pkm['hp']) + '/' + str(pkm['maxhp'])}
                     for pkm in my_pkms],
            'foe_team': [{'picture': pkm['name'].replace(' ', '-').lower() + '.gif', 'faint': not pkm['alive'],
                          'tip': pkm_to_tip(pkm)} for pkm in foe_team['pkms']],
            'ended': ended,
            'flags': {'started': self.started, 'over': self.over, 'loser': self.loser, 'aborted': self.aborted},
            'buttons': buttons,
            'prompt': _prompt_shown(prompt),
        }
