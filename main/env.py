import random

from data.moves import Moves
from engine.events import emit
from engine.mon import heal


class Env:
    """The field of one battle, and the two outlets of the engine.

    The engine draws its random numbers from ``rng`` and reports through ``outlet`` what it used to
    print.  A driver that wants a battle to own its generator (``BattleEnv`` does, so that a battle
    is replayed by its seed whatever else runs in the process) or to run silently sets the two on
    the env of that battle.  A battle without them has the defaults of the class: the module's
    ``random`` and the builtin ``print``, which is what every battle had before.

    A simulated battle (the Smart AI) gets a copy of the field with a generator of its own
    (``ai.smart_ai.sim.clone_env``); a copy never shares the generator of the battle it was
    copied from.

    The field also says who lost the battle (``loser``): the engine writes it when the first loss
    is reported (``engine/events.py``).
    """

    default_rng = random
    default_outlet = print

    def __init__(self, rng=None, outlet=None):
        self._rng = rng
        self._outlet = outlet
        self.reset()

    @property
    def rng(self):
        return self._rng if self._rng is not None else Env.default_rng

    @rng.setter
    def rng(self, rng):
        self._rng = rng

    @property
    def outlet(self):
        return self._outlet if self._outlet is not None else Env.default_outlet

    @outlet.setter
    def outlet(self, outlet):
        self._outlet = outlet

    def reset(self):
        self.side_condition = []
        # player1 side
        self.side_condition.append({'auroraveil': 0, 'craftyshield': 0, 'lightscreen': 0,
                                    'luckychant': 0, 'matblock': 0,
                                    'mist': 0, 'quickguard': 0, 'reflect': 0, 'safeguard': 0,
                                    'spikes': 0, 'stealthrock': 0,
                                    'stickyweb': 0, 'tailwind': 0, 'toxicspikes': 0,
                                    'wideguard': 0})
        # player2 side
        self.side_condition.append({'auroraveil': 0, 'craftyshield': 0, 'lightscreen': 0,
                                    'luckychant': 0, 'matblock': 0,
                                    'mist': 0, 'quickguard': 0, 'reflect': 0, 'safeguard': 0,
                                    'spikes': 0, 'stealthrock': 0,
                                    'stickyweb': 0, 'tailwind': 0, 'toxicspikes': 0,
                                    'wideguard': 0})

        self.slot_condition = [{'healingwish': 0, 'Wish': None, 'lunardance': 0, 'heal': 0},
                               {'healingwish': 0, 'Wish': None, 'lunardance': 0, 'heal': 0}]
        # real weather
        self.real_weather = None
        # effect weather (effected by air lock)
        self.weather = None
        self.weather_turn = 0
        # {'hail': 0, 'RainDance': 0, 'Sandstorm': 0, 'sunnyday': 0}

        self.pseudo_weather = {'fairylock': 0, 'gravity': 0, 'iondeluge': 0, 'magicroom': 0, 'mudsport': 0,
                               'trickroom': 0, 'watersport': 0, 'wonderroom': 0}

        self.terrain = None
        self.terrain_turn = 0
        # {'electricterrain': 0, 'grassyterrain': 0, 'mistyterrain': 0, 'psychicterrain': 0}
        self.air_lock = False

        # How many times in this battle damage marked a Pokemon with Emergency Exit (``damage``, engine/mon.py).
        # The turn flow compares it with what it saw last and looks for a Pokemon that has to give way
        # only when it moved.
        self.marks = 0

        # The side that lost this battle (the name of its seat), None until one did: written when the
        # first ``lose`` or ``surrender`` is reported (``engine.events.emit``).  The logs take nothing
        # after it; who lost is asked of the field (the drivers and the records read ``log.loser``).
        self.loser = None

    def set_weather(self, weather, item, log):
        if weather == 'hail' and item == 'Icy Rock' or weather == 'sunnyday' and item == 'Heat Rock' or weather == 'Sandstorm' and item == 'Smooth Rock' or weather == 'RainDance' and item == 'Damp Rock':
            turn = 8
        else:
            turn = 5
        if self.real_weather == weather:
            return False
        else:
            self.real_weather = weather
            self.weather_turn = turn
            emit(log, event=weather)
        if not self.air_lock:
            self.weather = weather

        return True

    def set_terrain(self, terrain, item, log):
        if item == 'Terrain Extender':
            turn = 8
        else:
            turn = 5
        if self.terrain == terrain:
            return False
        else:
            self.terrain = terrain
            self.terrain_turn = turn
            emit(log, event=terrain)
        return True

    def get_sidecond(self, pkm):
        return self.side_condition[pkm.pid]

    def get_slotcond(self, pkm):
        return self.slot_condition[pkm.pid]

    def add_slotcond(self, slotcond, pkm):
        mySlotcond = self.get_slotcond(pkm)
        if mySlotcond[slotcond]:
            return False
        if slotcond == 'Wish':
            mySlotcond['Wish'] = {'turn': 2, 'val': pkm.maxHP / 2}
        else:
            mySlotcond[slotcond] = 1
        return True

    def add_sidecond(self, sidecond, pkm, cond, log, players):
        my_sidecond = self.get_sidecond(pkm)
        if sidecond == 'toxicspikes' and my_sidecond[sidecond] > 1 \
                or sidecond == 'spikes' and my_sidecond[sidecond] > 2 \
                or 'spikes' not in sidecond and my_sidecond[sidecond] > 0:
            return False
        if sidecond == 'auroraveil' and self.weather != 'hail':
            return False

        turn = 1
        if cond:
            turn = cond['duration']
            if sidecond in ['lightscreen', 'reflect', 'auroraveil'] and pkm.item == 'Light Clay':
                turn = 8

        my_sidecond[sidecond] += turn
        emit(log, actor=players[pkm.pid], event=sidecond)
        return True

    def step_pseudo_weather(self, log):
        for pd in self.pseudo_weather:
            if self.pseudo_weather[pd] > 0:
                self.pseudo_weather[pd] -= 1
                if self.pseudo_weather[pd] == 0:
                    emit(log, event='-' + pd)

    def set_air_lock(self, flag):
        self.air_lock += flag
        if self.air_lock > 0:
            self.weather = None
        else:
            self.weather = self.real_weather

    def step(self, players, log):
        """The end of a round: what is left of the conditions of both sides, of a Wish, of the weather and of the
        terrain is counted down where it stands, and what is over is told.  The ledger of what was announced
        (``log.announced``, ``engine.project``) is told that a round was counted down: what is told from here on --
        a replacement's entry, the round's own event -- is the next round's."""
        announced = getattr(log, 'announced', None)
        if announced is not None:
            announced.over()
        for player in players:
            pid = player.pid
            sidecond = self.side_condition[pid]
            for cond in ['auroraveil', 'craftyshield', 'lightscreen', 'luckychant', 'matblock', 'mist', 'quickguard',
                         'reflect', 'safeguard', 'tailwind', 'wideguard']:
                if sidecond[cond] > 0:
                    sidecond[cond] -= 1
                    if sidecond[cond] == 0:
                        emit(log, actor=player, event='-' + cond)

            slotcond = self.slot_condition[pid]
            if slotcond['Wish']:
                slotcond['Wish']['turn'] -= 1
                if slotcond['Wish']['turn'] == 0:
                    emit(log, actor=player.get_pivot(), event='+wish', players=players)
                    heal(log, player.get_pivot(), self, players, slotcond['Wish']['val'])
                    slotcond['Wish'] = None

        if self.weather_turn > 0:
            self.weather_turn -= 1
            if self.weather_turn == 0:
                emit(log, event='-' + self.real_weather)
                self.real_weather = None
                self.weather = None
            else:
                emit(log, event='=' + self.real_weather)

        if self.terrain_turn > 0:
            self.terrain_turn -= 1
            if self.terrain_turn == 0:
                emit(log, event='-' + self.terrain)
                self.terrain = None

        self.step_pseudo_weather(log)

    def set_pseudo_weather(self, pseudo_weather, log):
        if self.pseudo_weather[pseudo_weather]:
            if 'room' in pseudo_weather:
                emit(log, event='-' + pseudo_weather)
                self.pseudo_weather[pseudo_weather] = 0
            else:
                emit(log, event='fail')
                return
        else:
            emit(log, event=pseudo_weather)
            if pseudo_weather in ['fairylock', 'iondeluge']:
                self.pseudo_weather[pseudo_weather] = 1
            else:
                self.pseudo_weather[pseudo_weather] = 5

    def clear_field(self, player, type, log):
        pid = player.pid
        if type == 'spike':
            sideconds = ['stealthrock', 'toxicspikes', 'spikes', 'stickyweb']
        if type == 'wall':
            sideconds = ['reflect', 'lightscreen', 'auroraveil', 'safeguard', 'mist']
        for sidecond in sideconds:
            if self.side_condition[pid][sidecond] > 0:
                emit(log, actor=player, event='clear', val=Moves[sidecond]['name'])
                self.side_condition[pid][sidecond] = 0
