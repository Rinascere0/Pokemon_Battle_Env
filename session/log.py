from engine.events import EventMon
from engine.project import Told
from engine.ids import full_status, logType
from engine.rules.items import ATTR_BERRIES as attr_berry
import time
import os
import threading

# text of the event '-status', by code of the cured status (full_status has adjectives)
CURED_STATUS = {
    'brn': '\'s burn was cured!',
    'psn': '\'s poison was cured!',
    'tox': '\'s poison was cured!',
    'par': '\'s paralysis was cured!',
    'slp': 'woke up!',
    'frz': 'thawed out!',
}


class _Beats(object):
    """What the log keeps while a seat animates the battle: the director the events go to, and the lock the
    thread of the battle and the seat's take turns by.  A copy of the battle gets none (a copy is shown to nobody)."""

    __slots__ = ('director', 'lock')

    def __init__(self, director):
        self.director = director
        self.lock = threading.RLock()

    def __deepcopy__(self, memo):
        return None


class BattleLog:
    """What the engine reports, made into the text of the battle log: the events are recorded
    (``log``: those of the turn being played; ``total_logs``: those of the turns before), printed,
    and pushed to the game (``send_log``).  The log changes nothing of the game: the two
    facts that used to be made in its text (an announced ability is revealed; the first loss names
    the loser) are the engine's now (``engine/events.py``).

    The log waits for nothing (stage 4, batch 4j): a step is played in one go, and the pace at which a seat is
    shown the battle is the seat's own (``session/play.py``).  Until that batch ``add`` slept ``latency`` after
    every line and, with a seat that animated the battle, waited until the seat had shown a beat.

    A seat that animates the battle takes the events in beats (``ui/beats.py``): while one does
    (``watch``, and ``beats`` is what is kept for it), what the engine tells is kept by a
    ``Director`` and sent as a beat when the next event starts something else (``send_beat``).
    A copy of the battle shares the events (``engine/turn.py``); it is shown to nobody.

    The log keeps a ledger of what it was told (``announced``, an ``engine.project.Told``), told by the
    engine's door with every event it takes: what a seat may be told of the other side is counted from
    it (``engine.project``).  It is made anew for every battle (``reset``).

    A battle a server has on a session (stage 4, batch 4d) is looked at by that session between two events: once an
    event was told, ``game.between_events`` is called if the game has it (what the session does there
    is its own, ``session/session.py``).
    """

    def __init__(self, game, save_log=False, mode='train'):
        self.total_logs = []
        self.log = []
        self.total_log_texts = []
        self.log_text = []
        self.save_log = save_log
        self.print_log = mode == 'test'
        self.game = game
        self.loss_taken = False      # the loss (``lose`` or ``surrender``) is the last event taken (``add``)
        self.announced = Told()      # what was told so far, as far as the projection reads it

        # the pace of the seats of this battle: how long a line is on show before the next comes.  The log itself
        # waits for nothing; the director counts it for lines of no step (``ui/beats.py``) and the seats' play
        # queues are given it (``session/play.py``)
        self.latency = 0.2
        self.beats = None            # a _Beats while a seat animates the battle: see ``watch``
        self.asked = False           # what a seat asked of ``watch`` while a beat was in the making: nothing (False),
                                     # one by one (None), or the beats of a director (``_Beats``)

    @property
    def loser(self):
        """The name of the side that lost, ``None`` until one did: read off the field of the game
        (``Env.loser``), where the engine names it before the loss is told."""
        return self.game.env.loser

    def step(self):
        self.total_logs.append(self.log)
        self.log = []

    def reset(self, players):
        self.total_log_texts = []
        self.log_text = []
        self.total_logs = []
        self.log = []
        self.loss_taken = False
        self.asked = False
        self.announced = Told()      # nothing of the battle before is told any more
        if self.beats is not None:
            self.beats.director.flush()          # nothing of the battle before is kept for a seat

        if self.save_log:
            if not os.path.exists('../log'):
                os.mkdir('../log')
            self.log_file = 'log/' + str(time.asctime()).replace(':', '-') + '.txt'

        self.log_text.append('The game between ' + players[0].name + ' and ' + players[1].name + ' started!')
        for player in players:
            pkm_str = ""
            for pkm in player.pkms:
                pkm_str += pkm.name + '/'
            self.log_text.append(player.name + '\'s Pokémon: ' + pkm_str[:-1])

        for log in self.log_text:
            self.game.send_log(log)

        self.step_print()

    def step_print(self):
        if not self.print_log:
            return
        self.total_logs.append(self.log)
        self.total_log_texts.append(self.log_text)
        if self.save_log:
            with open(self.log_file, 'a') as f:
                for log in self.log_text:
                    if log:
                        f.write(log + '\n')
                    if log and 'lost!' in log:
                        break
                f.write('\n')
        else:
            for log in self.log_text:
               # if log:
               #     print(log)
                if log and 'lost!' in log:
                    break
            print()

        self.log = []
        self.log_text = []

    def translate(self, raw_log):
        actor = raw_log['actor']
        event = raw_log['event']
        target = raw_log['target']
        val = raw_log['val']
        logtype = raw_log['logType']

        def trans(actor, event, target, val, logtype):
            log = None
            if actor:
                if isinstance(actor, EventMon):                    # a Pokemon as an event tells of it
                    actor = actor.player.name + "'s " + actor.name + ' '
                else:
                    actor = actor.name + ' '

            if target:
                if isinstance(target, EventMon):
                    target = target.player.name + "'s " + target.name
                else:
                    target = target.name

            # ability
            if logtype == logType.ability:
                log = '[' + actor + '\'s ' + event + ']'

            if log:
                return log

            # common
            if event == 'mega':
                log = 'evolved into ' + val + '!'

            if event == 'use':
                if 'Hidden Power' in val:
                    val = 'Hidden Power'
                log = 'used ' + str(val) + '!'

            elif event == 'zmove':
                log = 'was surrounded by Z-Power!'

            elif event == 'use_item':
                log = 'used ' + val + '!'

            elif event == 'lost':
                log = 'lost ' + str(val) + '% of its health!'

            elif event == 'substitute':
                log = 'made a substitute!'

            elif event == '+substitute':
                log = '\'s substitute took damage instead!'

            elif event == 'heal':
                log = 'was healed ' + str(val) + '% of its health!'

            elif event == '0heal':
                log = '\'s HP is already full!'

            elif event == 'burnitem':
                log = '\'s ' + val + ' was burned!'

            elif event == '-substitute':
                log = '\'s substitute faded...'

            elif event == 'protect':
                log = 'protected itself!'

            elif event == 'kingsshield':
                log = 'protected itself with King\'s Shield!'

            elif event == '+protect':
                log = 'protected itself from attack!'

            elif event == 'change_type':
                log = '\'s type changed to ' + val + '!'


            elif event == 'add_type':
                log = '\'s type was added ' + val + '!'

            elif event == 'add_type':
                log = 'was removed ' + val + ' types!'

            elif event == 'change_ability':
                log = '\'s ability was suppressed!' if val is None else '\'s ability was changed to ' + val + '!'

            elif event == 'lose':
                log = 'lost!'

            elif event == 'surrender':
                log = 'surrendered!'

            elif event == 'withdraw':
                log = 'withdrew ' + str(val) + '!'

            elif event == 'switch':
                log = 'sent out ' + str(val) + '!'

            elif event == 'faint':
                log = 'fainted!'

            elif event == 'avoid':
                log = 'avoided the attack!'

            elif event == 'pursuit':
                log = 'was going to withdraw '+str(val)+'...'

            # stat_lv
            elif event == '+1':
                log = '\'s ' + str(val) + ' rose!'
            elif event == '+2':
                log = '\'s ' + str(val) + ' rose rapidly!'
            elif event == '+3':
                log = '\'s ' + str(val) + ' rose drastically!'
            elif event == '+6':
                log = '\'s ' + str(val) + ' rose to maximum!'
            elif event == '+7':
                log = '\'s ' + str(val) + ' won\'t go any higher!'

            elif event == '-0':
                log = '\'s ' + str(val) + ' couldn\'t be lowered!'
            elif event == '-1':
                log = '\'s ' + str(val) + ' fell!'
            elif event == '-2':
                log = '\'s ' + str(val) + ' fell harshly!'
            elif event == '-3':
                log = '\'s ' + str(val) + ' fell severely!'
            elif event == '-7':
                log = '\'s ' + str(val) + ' won\'t go any lower!'

            # item event
            elif event == 'rockyhelmet':
                log = 'was hurt by Rocky Helmet!'

            elif event == 'balloon':
                log = 'is floating with Air Balloon!'

            elif event == '-balloon':
                log = '\'s Air Balloon popped!'

            elif event == 'leftovers':
                log = 'restored HP with Leftovers.'

            elif event == '+blacksludge':
                log = 'restored HP with Black Sludge.'

            elif event == '-blacksludge':
                log = 'lost HP with Black Sludge!'

            elif event == 'ejectbutton':
                log = 'switched out using its Eject Button!'

            elif event == 'toxicorb':
                log = '\'s Toxic Orb activated!'

            elif event == 'flameorb':
                log = '\'s Flame Orb activated!'

            elif event == 'shellbell':
                log = 'restored a little HP using its Shell Bell!'

            # status event
            elif event == '+psn':
                log = 'was hurt by its poison!'

            elif event == '+brn':
                log = 'was hurt by its burn!'

            elif event == '+slp':
                log = 'is fast asleep.'

            elif event == '+par':
                log = 'is paralysed and could not move!'

            elif event == 'confusion':
                log = 'is confused!'

            elif event == '+confusion':
                log = 'hit itself in confusion!'

            elif event == '-confusion':
                log = 'snapped out of its confusion!'

            elif event == 'yawn':
                log = 'grew drowsy!'

            elif event == '++yawn':
                log = 'is already drowsy!'

            elif event == 'encore':
                log = 'received an encore!'

            elif event == '-encore':
                log = '\'s encore ended!'

            elif event == 'torment':
                log = 'was subjected to torment!'

            elif event == '++torment':
                log = 'is already tormented!'

            elif event == 'attract':
                log = 'fell in love!'

            elif event == '+attract':
                log = 'is immobilized by love!'

            elif event == '++attract':
                log = 'is already infatuated!'

            elif event == '+mustrecharge':
                log = 'must recharge!'

            elif event == 'magnetrise':
                log = 'levitated with electromagnetism!'

            elif event == '-magnetrise':
                log = '\'s electromagnetism wore off!'

            elif event == 'telekinesis':
                log = 'was hurled into the air!'

            elif event == '-telekinesis':
                log = 'was freed from the telekinesis!'

            elif event == 'destinybond':
                log = ('took ' + target + ' down with it!') if target else 'is trying to take its foe down with it!'

            elif event == 'lockon':
                log = 'was locked onto!'

            elif event == '+nightmare':
                log = 'was tortured by nightmare!'

            elif event == '+flinch':
                log = 'flinched and could not move!'

            elif event == 'magiccoat':
                log = 'shrouded itself with Magic Coat!'

            elif event == '+magiccoat':
                log = 'bounced the ' + val + ' back!'

            elif event == '+frz':
                log = 'is frozen solid!'

            elif event == '-frz':
                log = 'thawed out!'

            elif event == '-slp':
                log = 'woke up!'

            elif event == 'taunt':
                log = 'was taunted!'

            elif event == '-taunt':
                log = '\'s taunt ended!'

            elif event == '+taunt':
                log = 'can\'t use ' + val + ' after the Taunt!'

            elif event == '++taunt':
                log = 'is already taunted!'

            elif event == 'partiallytrapped':
                log = 'is trapped by ' + val + '!'

            elif event == '+partiallytrapped':
                log = 'was hurt by ' + val + '!'

            # TODO: maybe not need?
            elif event == '++partiallytrapped':
                log = 'was already trapped!'

            elif event == '-partiallytrapped':
                log = 'is no longer trapped!'

            elif event == 'status':
                log = 'was ' + str(val) + '!'
                if val == 'paralysed':
                    log += ' It may be unable to move!'

            elif event == '++status':
                log = 'is already ' + str(val) + '!'

            elif event == '-status':
                # val is the code of the cured status
                log = CURED_STATUS.get(val, '\'s status was cured!')

            elif event == '-vstatus':
                log = '\'s ' + val + ' was cured!'

            elif event == '++substitute':
                log = 'already has a substitute!'

            elif event == '--substitute':
                log = 'doesn\'t have enough HP to make a substitute...'

            # weather event
            elif event == '+mistyterrain':
                log = 'was protected by Misty Terrain!'

            elif event == '+grassyterrain':
                log = 'was healed by Grassy Terrain!'

            elif event == '+electricterrain':
                log = 'was protected by Electric Terrain!'

            elif event == '+psychicterrain':
                log = 'was protected by Psychic Terrain!'

            elif event == '+uproar':
                log = 'is kept awake by the uproar!'

            elif event == '+hail':
                log = "was buffeted by hail!"

            elif event == '+Sandstorm':
                log = "was buffeted by sandstorm!"

            if log:
                return actor + log

            if event == 'healbell':
                log = 'A bell chimed.'

            if event == 'aromatherapy':
                log = 'A soothing aroma wafted through the area!'

            if event == 'haze':
                log = 'All the stat changes on field were removed.'

            if event == 'mistyterrain':
                log = 'Mist swirled around the battlefield!'

            elif event == 'grassyterrain':
                log = 'Grass grew to cover the battlefield!'

            elif event == 'electricterrain':
                log = 'An electric current ran across the battlefield!'

            elif event == 'psychicterrain':
                log = 'The battlefield got weird!'

            elif event == '-mistyterrain':
                log = 'The mist disappeared from the battlefield.'

            elif event == '-grassyterrain':
                log = 'The grass disappeared from the battlefield.'

            elif event == '-electricterrain':
                log = 'The electric disappeared from the battlefield.'

            elif event == '-psychicterrain':
                log = 'The weirdness disappeared from the battlefield.'

            elif event == 'sunnyday':
                log = "The sunlight turned harsh!"

            elif event == 'RainDance':
                log = "It started to rain!"

            elif event == 'hail':
                log = "It started to hail!"

            elif event == 'Sandstorm':
                log = "A sandstorm kicked up!"

            elif event == '=RainDance':
                log = 'Rain continues to fall.'

            elif event == '=Sandstorm':
                log = 'The sandstorm is raging.'

            elif event == '=sunnyday':
                log = 'The sunlight is strong.'

            elif event == '=hail':
                log = 'The hail is crashing down.'

            elif event == '-sunnyday':
                log = "The sunlight faded."

            elif event == '-RainDance':
                log = "The rain stopped."

            elif event == '-hail':
                log = "The hail stopped."

            elif event == '-Sandstorm':
                log = "The sandstorm subsided."

            elif event == 'desolateland':
                log = "The sunlight turned extremely harsh!"

            elif event == '-desolateland':
                log = "The harsh sunlight faded."

            elif event == 'primordialsea':
                log = "A heavy rain began to fall!"

            elif event == '-primordialsea':
                log = "The heavy rain has lifted!"

            elif event == 'deltastream':
                log = "Mysterious strong winds are protecting Flying-type Pokemon!"

            elif event == '-deltastream':
                log = "The mysterious strong winds have dissipated!"

            elif event == 'evaporate':
                log = "The Water-type attack evaporated in the harsh sunlight!"

            elif event == 'fizzle':
                log = "The Fire-type attack fizzled out in the heavy rain!"

            elif event == '-neutralizinggas':
                log = "The effects of the neutralizing gas wore off!"

            elif event == 'trickroom':
                log = 'It twisted the dimensions!'

            elif event == '-trickroom':
                log = 'The twisted dimensions returned to normal!'

            elif event == 'magicroom':
                log = 'It created a bizarre area in which Pokémon\'s held items lose their effects!'

            elif event == '-magicroom':
                log = 'Magic Room wore off, and held items\' effects returned to normal!'

            elif event == 'wonderroom':
                log = 'It created a bizarre area in which Defense and Sp. Def stats are swapped!'

            elif event == '-wonderroom':
                log = 'Wonder Room wore off, and Defense and Sp. Def stats returned to normal!'

            elif event == 'fairylock':
                log = 'No one will be able to run away during the next turn!'

            elif event == 'iondeluge':
                log = 'A deluge of ions showers the battlefield!'

            elif event == 'gravity':
                log = 'Gravity intensified!'

            elif event == 'mudsport':
                log = 'Electricity\'s power was weakened!'

            elif event == 'watersport':
                log = 'Fire\'s power was weakened!'

            # field event
            elif event == '+stealthrock':
                log = 'Pointed stone stuck into ' + actor + '\'s body.'
                actor = None

            elif event == 'stealthrock':
                log = 'Pointed stone floated on ' + actor + '\'s field.'
                actor = None

            elif event == 'toxicspikes':
                log = 'Toxic Spikes were scattered on ' + actor + '\'s field.'
                actor = None

            elif event == 'spikes':
                log = 'Spikes were scattered on ' + actor + '\'s field.'
                actor = None

            elif event == 'clear':
                log = val + ' on ' + actor + '\'s field was cleared.'

            elif event in ['-auroraveil', '-craftyshield', '-lightscreen', '-luckychant', '-matblock', '-mist',
                           '-quickguard',
                           '-reflect', '-safeguard', '-tailwind', '-wideguard']:
                log = event + ' on ' + actor + '\'s team ended.'

            elif event == 'tailwind':
                log = 'The Tailwind blew from behind ' + actor + '\'s team!'

            elif event == 'auroraveil':
                log = 'Aurora Veil made ' + actor + '\'s team stronger against physical and special moves!'

            elif event == 'safeguard':
                log = actor + '\'s steam cloaked itself in a mystical veil!'

            elif event == 'wideguard':
                log = 'Wide Guard protected ' + actor + '\'s team!'

            elif event == 'mist':
                log = actor + '\'s team became shrouded in mist!'

            elif event == 'lightscreen':
                log = 'Light Screen made ' + actor + '\'s team stronger against special moves!'

            elif event == 'reflect':
                log = 'Reflect made ' + actor + '\'s team stronger against physical moves!'

            elif event == 'luckychant':
                log = 'Lucky Chant shielded ' + actor + '\'s team from critical hits!'

            elif event in ['quickguard', 'matblock', 'craftyshield']:
                log = actor + '\'s team was protected by ' + event + '!'

            elif event in ['--auroraveil', '--craftyshield', '--lightscreen', '--reflect']:
                log = event + ' on ' + actor + '\'s field was destroyed!'

            if log:
                return log

            elif event == '+toxicspikes':
                log = 'was influenced by Toxic Spikes!'

            elif event == '-toxicspikes':
                log = 'absorbed the Toxic Spikes!'

            elif event == '+spikes':
                log = 'was hurt by Spikes!'

            if log:
                return actor + log

            # no actor
            elif event == 'ct':
                log = 'A critical hit!'

            elif event == 'effect':
                log = 'It\'s super effective!'

            elif event == 'neffect':
                log = 'It\'s not very effective...'

            elif event == '0effect':
                log = 'It didn\'t effect ' + actor + '...'

            elif event == 'splash':
                log = 'But nothing happened...'

            elif event == 'perishsong':
                log = 'All Pokémon that heard the song will faint in three turns!'

            elif event == 'fail':
                log = 'But it failed!'

            elif event == 'round':
                log = '\nRound ' + str(val)

            # attr berry
            elif event in attr_berry:
                log = 'The ' + event + ' weakened the damage to ' + actor + '!'

            elif event == '+healingwish':
                log = 'A healing wish came true for ' + actor + '!'

            elif event == '+wish':
                log = 'A wish came true for ' + actor + '!'

            elif event == '+lunardance':
                log = actor + 'became cloaked in mystical moonlight!'
            if log:
                return log

            # skill
            elif event == '+substitute_block':
                log = '\'s substitute prevented ' + target + '\'s ' + val + ' from being lowered!'

            elif event == 'transform':
                log = 'transformed into ' + target + '!'

            elif event == 'self_transform':
                log = 'transformed into ' + val + '!'

            elif event == 'knockoff':
                log = 'knocked off ' + target + '\'s ' + val + '!'

            elif event == 'steal':
                log = 'stole ' + target + '\'s ' + val + '!'

            elif event == 'trick':
                log = 'switched its item with ' + target + '!'

            elif event == 'heartswap':
                log = 'swapped its stat changes with ' + target + '!'

            elif event == 'powerswap':
                log = 'swapped its Atk. and Spa. stat changes with ' + target + '!'

            elif event == 'guardswap':
                log = 'swapped its Def. and Spd. stat changes with ' + target + '!'

            elif event == 'speedswap':
                log = 'swapped its Spd. stat with ' + target + '!'

            elif event == 'obtain':
                log = 'obtained ' + val + '!'

            elif event == 'painsplit':
                log = 'split the pain with ' + target + '!'

            elif event == 'leechseed':
                log = 'was seeded!'

            elif event == '+leechseed':
                log = '\'s health was sapped by leech seed!'

            elif event == '++leechseed':
                log = 'is already seeded!'

            elif event == 'predict':
                log = 'predicted an attack!'

            elif event == '+future':
                log = 'took the ' + str(val) + ' attack!'

            elif event == 'focuspunch':
                log = 'is tightening its focus!'

            elif event == 'lost_focus':
                log = 'lost its focus and couldn\'t move!'

            elif event == 'solar':
                log = 'absorbed the light!'

            elif event == 'belly_fail_hp':
                log = 'does not have enough HP!'

            elif event == 'belly_fail_atk':
                log = '\'s Attack is already maximum!'

            elif event == 'drop':
                log = 'dropped to the ground!'

            elif event == 'recoil':
                log = 'was hurt by the recoil!'

            # +ability
            elif event == '-forceswitch':
                log = 'cannot be forced to switch!'

            elif event == '+moldbreaker':
                log = 'is breaking the mold!'

            elif event == '+pressure':
                log = 'is exerting pressure!'

            elif event == '+unnerve':
                log = 'makes the Pokémon on the field too nervous to eat berries!'

            elif event == '+anticipate':
                log = 'anticipated danger!'

            elif event == '+frisk':
                log = 'discovered the opponent\'s ' + val + '!'

            elif event == '+trace':
                log = ('traced the opponent\'s ' + val + '!') if val else 'traced the opponent\'s ability, but it is suppressed!'

            elif event == '+raindish':
                log = 'was healed by Rain Dish!'

            elif event == '+dryskin':
                log = 'was healed by Dry Skin!'

            elif event == '-dryskin':
                log = 'was hurt by Dry Skin!'

            elif event == '+icebody':
                log = 'was healed by Ice Body!'

            elif event == '+ironbarbs':
                log = 'was hurt by Iron Barbs!'

            elif event == '+roughskin':
                log = 'was hurt by Rough Skin!'

            elif event == '+illusion':
                log = '\'s illusion disappeared!'

            elif event == '+truant':
                log = 'is loafing around!'

            elif event == 'sturdy':
                log = 'endured the hit!'

            elif event == '+baddreams':
                log = 'is tormented by Bad Dreams!'

            elif event == 'symbiosis':
                log = 'passed its ' + str(val) + ' to ' + str(target) + '!'

            elif event == '+whiteherb':
                log = 'prevented the ability decrease!'

            elif event == '+powerherb':
                log = 'became fully charged due to its Power Herb!'

            elif event == '+safeguard':
                log = 'was protected by Safeguard!'

            elif event == '+matblock':
                log = 'was protected by Mat Block!'

            elif event == '+mist':
                log = 'is protected by the mist!'

            elif event == '+wideguard':
                log = 'was protected by Wide Guard!'

            elif event == '+curse':
                log = 'is afflicted by the curse!'

            elif event == '+ingrain':
                log = 'absorbed nutrients with its roots!'

            elif event == '+ingrain_anchor':
                log = 'anchored itself with its roots!'

            elif event == '+aquaring':
                log = 'restored HP with Aqua Ring!'

            elif event == 'perish_count':
                log = '\'s perish count fell to ' + str(val) + '!'

            elif event == '+healblock':
                log = 'can\'t use ' + str(val) + ' because of Heal Block!'

            elif event == '+healblock_heal':
                log = 'was prevented from healing by Heal Block!'

            elif event == '+powder':
                log = 'exploded in the powder!'

            elif event == '+snatch':
                log = 'snatched ' + str(target) + '\'s move!'

            elif event in ('bide', '+bide'):
                log = 'is storing energy!'

            elif event == 'powersplit':
                log = 'shared its power with ' + str(target) + '!'

            elif event == 'guardsplit':
                log = 'shared its guard with ' + str(target) + '!'

            elif event == 'bestow':
                log = 'passed ' + str(val) + ' to ' + str(target) + '!'

            elif event == 'mimic':
                log = 'learned ' + str(val) + '!'

            elif event == 'recycle':
                log = 'found one ' + str(val) + '!'

            elif event == 'reflecttype':
                log = 'copied ' + str(target) + '\'s type!'

            elif event == 'spite':
                log = 'lost ' + str(val) + ' PP due to Spite!'

            if log:
                return actor + log

            return ''

        log = trans(actor, event, target, val, logtype)
        if event in ['lost', 'heal', 'use_item']:
            log = '(' + log + ')'

        # the possessive branches begin with "'s" and the actor carries one trailing space; pull the stray
        # space before every "'s" (pending issue 143: the trainer's possessive came out as " 's")
        return log.replace(" 's", "'s")

    def set_latency(self, latency):
        """The pace of the seats of this battle: how long a line is on show before the next comes.  The log itself
        waits for nothing (``add``); a seat's play queue is given it with each message (``session/play.py``), and
        the director counts it for lines of no step."""
        self.latency = latency

    def add(self, actor=None, event=None, target=None, val=0, type=logType.common):
        """One event as the engine reports it (``engine.events.emit`` hands it in).  The loss is the
        last event taken: nothing is taken once it was (the loser is already named on the field when
        the loss arrives, so the log keeps its own count).  The event is told to the seats at once (a
        seat that animates the battle gets it with its beat: ``_beat``) and the thread goes back to
        the engine: the pace at which a seat shows what it was told is the seat's own."""
        if self.loss_taken:
            return
        log = {'actor': actor, 'event': event, 'target': target, 'val': val, 'logType': type}
        self.log.append(log)                     # appended, and never changed from then on (a copy of the battle
                                                 # shares it: ``engine.turn.TurnFlow.clone``)
        trans_log = self.translate(log)
        print('org_log:',log)
        print('trans_log:',trans_log)
        self.log_text.append(trans_log)
        if event == 'lose' or event == 'surrender':
            self.loss_taken = True            # the loss is the last event taken
        if self.asked is not False:
            self._change()
        beats = self.beats
        if beats is not None and not self._beat(beats, log, trans_log):
            beats = None                     # the seat stopped watching as the event came: one by one, as then
        if beats is None:
            self.game.send_log(trans_log)
        between = getattr(self.game, 'between_events', None)   # a server's game: its session looks between two events,
        if between is not None:                                # once the event was told (session/session.py)
            between()

    def beat_seconds(self, beat):
        """How long a seat takes to show ``beat`` (``ui/beats.py``): what a seat's play queue waits for it to say
        the beat was shown, and the moment more.  None when the battle has no director (no seat animates it)."""
        beats = self.beats
        return None if beats is None else beats.director.seconds(beat)

    # ---- beats: what a seat that animates the battle takes (ui/beats.py) ---------------------------
    # The thread of the battle alone feeds the director and sends the beats; ``watch`` is asked for from
    # the seat's side (``Game.watch``, by the thread of the server that serves that seat).  Both take the lock
    # of the beats.  A beat in the making is the battle's to send (it alone may read the game): what the seat
    # asked for while one was is seen to by its next event (``_change``).  Nothing here waits for a seat: a beat
    # is sent and the thread goes back to the engine (the seat shows it at its own pace, ``session/play.py``).

    def watch(self, director):
        """From now on the events go to ``director`` and reach the seats in beats, or -- ``None`` -- one
        by one again; what is kept of a beat is sent first, as it was kept.  ``Game.watch`` makes
        the director."""
        wanted = None if director is None else _Beats(director)
        beats = self.beats
        if beats is None:
            self.beats = wanted
            return
        with beats.lock:
            if beats.director.beat is None and self.asked is False:
                self.beats = wanted           # nothing is kept: it changes over now
            else:
                self.asked = wanted           # a beat is in the making: with its next event (``_change``)

    def _change(self):
        """What the seat asked for while a beat was in the making (``watch``), by the thread of the battle
        as it tells the next event: the beat is sent as it was kept.  (A copy of the battle's log, as
        the AIs make one, keeps no beats: nothing is asked of it either.)"""
        asked, self.asked = self.asked, False
        if self.beats is None:
            return
        with self.beats.lock:
            self._send(self.beats, self.beats.director.flush())
            self.beats = asked

    def flush(self):
        """Send what is kept of the battle, if anything: before the seats are asked for something."""
        if self.asked is not False:
            self._change()
        beats = self.beats
        if beats is None:
            return
        with beats.lock:
            if self.beats is not beats:      # the seat asked for a change-over as this was come to (``watch``)
                return
            self._send(beats, beats.director.flush())

    def _beat(self, beats, log, text):
        """One event to the director; the beat it ended is sent.  False when the seat asked for a
        change-over before the event came to the director: the event is to go one by one."""
        with beats.lock:
            if self.beats is not beats:
                return False
            self._send(beats, beats.director.feed(log, text))
        return True

    def _send(self, beats, beat):
        """A beat to the seats, while the lock of ``beats`` is held and it is still what the log watches
        (``Game.send_beat`` reads its director's clips)."""
        if beat is not None:
            self.game.send_beat(beat)

