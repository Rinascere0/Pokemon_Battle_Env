# -*- coding: utf-8 -*-
"""Battle setup data types, AI level labels and online team wire parsing -- no Qt dependency.

Split out of ``ui/dialogs/team_selection.py`` so ``app/web_server.py`` does not import PyQt5
at module load (pending issue 165).  ``ui/dialogs/team_selection.py`` re-exports every public
name here.
"""
import base64
from dataclasses import dataclass

from data.teams import TIERS, TeamParseError, preset_tier
from session.game import AI_LEVELS

@dataclass
class TeamChoice:
    mode: str  # 'random' | 'preset' | 'text'
    preset_id: int = None      # the preset; for a random team, the one the dialog drew and showed
    showdown_text: str = None
    tier: str = None  # one of ``data.teams.TIERS``: the game is played in it, whoever picks a team at random

    def to_wire(self) -> str:
        """The team as a client hands it to the server: ``RANDOM|tier``, ``PRESET|id`` (its tier is
        the preset's) or ``TEXT|tier|base64``.  Without a tier: ``RANDOM`` or ``TEXT|base64``.

        A random team is the server's to draw, in the tier of the game: the preset the dialog
        drew is not sent.  Sent by its number it would name the tier of the game, and two players
        who drew in different tiers would play Ubers against OU.  In a game on this machine the
        player plays the team drawn when the game is of its tier (``myPlayer.set_team``)."""
        if self.mode == 'random':
            return 'RANDOM|' + self.tier if self.tier else 'RANDOM'
        if self.mode == 'preset':
            return f'PRESET|{self.preset_id}'
        if self.mode == 'text':
            raw = self.showdown_text.encode('utf-8')
            return 'TEXT|' + (self.tier + '|' if self.tier else '') + base64.b64encode(raw).decode('ascii')
        return 'RANDOM'


@dataclass
class BattleSetup:
    """What the setup dialog hands back: the team to use and, against the computer,
    the opponent's level (one of ``session.game.AI_LEVELS``; ``None`` means the default)."""
    team: TeamChoice
    ai_level: str = None


def apply_team_wire_to_my_player(player, wire: str):
    """Parse server/client wire string and set myPlayer team load fields + _team_configured.

    ``RANDOM|tier``, ``PRESET|id`` or ``TEXT|tier|base64`` (``TeamChoice.to_wire``).  The
    strings of a client from before there were tiers (``RANDOM``, ``TEXT|base64``) carry no
    tier and read as they did; anything else is a random team.
    """
    wire = (wire or '').strip()
    kind, _, rest = wire.partition('|')
    kind, tier = kind.upper(), None
    if kind == 'PRESET':
        player._team_load_mode = 'preset'
        player._team_preset_id = int(rest)
        player._team_showdown_text = None
    elif kind == 'TEXT':
        first, _, payload = rest.partition('|')
        if first in TIERS:                                # the tier, when the string carries one
            tier, rest = first, payload
        player._team_load_mode = 'text'
        player._team_showdown_text = base64.b64decode(rest).decode('utf-8')
        player._team_preset_id = None
    else:
        player._team_load_mode = 'random'
        player._team_preset_id = None
        player._team_showdown_text = None
        if kind == 'RANDOM' and rest in TIERS:
            tier = rest
    player._team_tier = tier
    player._team_configured = True


# how the opponent's levels are named.  ``AI_LEVEL_LABELS`` is the whole line each level
# used to be shown as; ``app.web_server`` prints it too.  'net', 'search' and 'qsearch'
# are on offer only when the archived networks are checked out (``session.game.AI_LEVELS``);
# the page is told the same tables and builds its list from ``AI_LEVELS``.
AI_LEVEL_LABELS = {
    'genius': 'Genius — 会预读你的出招（默认）',
    'smart': 'Smart — 逐个推演这一回合的走法',
    'alpha': 'Alpha — 简单的经验规则',
    'random': 'Random — 随机出招',
    'net': 'Net — 训练出来的神经网络',
    'search': 'Search — 往前看一回合的搜索选手',
    'qsearch': 'QSearch — 往前看两回合（高强度，慢）',
}
AI_LEVEL_NAMES = {'genius': 'Genius', 'smart': 'Smart', 'alpha': 'Alpha', 'random': 'Random', 'net': 'Net',
                  'search': 'Search', 'qsearch': 'QSearch'}
AI_LEVEL_NOTES = {                       # what the dialog says under the list of levels
    'genius': '会预读你的出招：先猜你这一回合怎么做，再选最好的应对。',
    'smart': '逐个推演这一回合的走法，按固定的概率假设你的回应。',
    'alpha': '按招式的威力和属性相性打分的经验规则。',
    'random': '在合法的动作里随机选。',
    'net': '训练出来的神经网络，跟着 Smart 和搜索选手的出招学出来的；每一局从内置的模型里随机取一个。',
    'search': '策略网提候选、在假设世界里把这一回合推演一遍、价值网估叶子；每一局从模型库配对取一套 b2 策略与'
              '价值网。约 42 毫秒一个决策。',
    'qsearch': '在 Search 之上，把评分前二的候选在对手最可能的回应上再推演一回合；比 Search 默认档强约 3–4 个'
               '百分点，约 100 毫秒一个决策。',
}
