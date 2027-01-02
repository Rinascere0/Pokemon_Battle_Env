# -*- coding: utf-8 -*-
"""Battle setup data types, AI level labels and online team wire parsing -- no Qt dependency.

Split out of ``ui/dialogs/team_selection.py`` so ``app/web_server.py`` does not import PyQt5
at module load (pending issue 165).  ``ui/dialogs/team_selection.py`` re-exports every public
name here.
"""
import base64
import binascii
from dataclasses import dataclass, replace

from data.teams import (
    TIERS, TIER_LABELS, TIER_ORDER, TIER_RANK, TeamParseError,
    allowed_match_tiers, can_play_in_tier, preset_tier, tier_mismatch_notice,
)
from session.game import AI_LEVELS


def tier_mismatch_notice_zh(team_tier, match_tier):
    """Chinese recommendation notice shown in desktop and web UI when playing up (pending issue 89)."""
    if team_tier in TIER_RANK and match_tier in TIER_RANK and TIER_RANK[match_tier] > TIER_RANK[team_tier]:
        return ('当前队伍为 %s 分级，跨分级进入 %s：推荐选择更低分级（%s）。'
                % (TIER_LABELS[team_tier], TIER_LABELS[match_tier], TIER_LABELS[team_tier]))
    return ''


def tier_down_message(team_tier, match_tier):
    """Error text when a team attempts to enter a lower matchmaking tier than its own."""
    return ('%s team cannot play in %s tier (lowest allowed: %s)'
            % (TIER_LABELS[team_tier], TIER_LABELS[match_tier], TIER_LABELS[team_tier]))


@dataclass
class TeamChoice:
    mode: str  # 'random' | 'preset' | 'text'
    preset_id: int = None      # the preset; for a random team, the one the dialog drew and showed
    showdown_text: str = None
    tier: str = None  # one of ``data.teams.TIERS``: the game is played in it, whoever picks a team at random
    match_tier: str = None  # online matchmaking tier when different from the team's own tier (None = same)

    def effective_team_tier(self):
        """The tier of this team itself: preset's tier for presets, else ``tier`` if valid, else None."""
        if self.mode == 'preset' and self.preset_id is not None:
            return preset_tier(self.preset_id)
        return self.tier if self.tier in TIERS else None

    def effective_match_tier(self):
        """The online matchmaking tier this choice queues for (explicit ``match_tier`` if valid,
        else the team's own tier)."""
        if self.match_tier in TIERS:
            return self.match_tier
        return self.effective_team_tier()

    def with_match_tier(self, match_tier):
        """Return a copy with ``match_tier`` normalized to ``None`` when equal to the team's own tier
        or lower than it (higher-tier teams may never play down)."""
        own = self.effective_team_tier()
        allowed = match_tier in TIERS and match_tier != own and can_play_in_tier(own, match_tier)
        return replace(self, match_tier=match_tier if allowed else None)

    def to_wire(self) -> str:
        """The team as a client hands it to the server: ``RANDOM|tier``, ``PRESET|id`` (its tier is
        the preset's) or ``TEXT|tier|base64``.  Without a tier: ``RANDOM`` or ``TEXT|base64``.
        When playing up in a higher matchmaking tier (``match_tier`` differs from the team's own
        tier and is allowed), a trailing ``|<match_tier>`` segment is appended (pending issue 89).

        A random team is the server's to draw, in the tier of the game: the preset the dialog
        drew is not sent.  Sent by its number it would name the tier of the game, and two players
        who drew in different tiers would play Ubers against OU.  In a game on this machine the
        player plays the team drawn when the game is of its tier (``myPlayer.set_team``)."""
        own = self.effective_team_tier()
        match_tier = (self.match_tier if self.match_tier in TIERS
                      and self.match_tier != own and can_play_in_tier(own, self.match_tier) else None)
        extra = '|' + match_tier if match_tier else ''
        if self.mode == 'random':
            base = 'RANDOM|' + own if own else 'RANDOM'
            if extra:
                return (base if own else 'RANDOM|') + extra
            return base
        if self.mode == 'preset':
            return f'PRESET|{self.preset_id}{extra}'
        if self.mode == 'text':
            raw = self.showdown_text.encode('utf-8')
            b64 = base64.b64encode(raw).decode('ascii')
            return 'TEXT|' + (own + '|' if own else '') + b64 + extra
        return 'RANDOM'


@dataclass
class BattleSetup:
    """What the setup dialog hands back: the team to use and, against the computer,
    the opponent's level (one of ``session.game.AI_LEVELS``; ``None`` means the default)."""
    team: TeamChoice
    ai_level: str = None


def parse_team_wire(wire: str, *, strict: bool = True):
    """Parse a team wire string into ``{mode, preset_id, showdown_text, team_tier, match_tier, error}``.

    Supported forms (pending issue 89 extends the wire form with an optional trailing ``|match_tier``):
      - ``RANDOM``, ``RANDOM|tier``, ``RANDOM|tier|match_tier``, ``RANDOM||match_tier``
      - ``PRESET|id``, ``PRESET|id|match_tier``
      - ``TEXT|base64``, ``TEXT|tier|base64``, ``TEXT|tier|base64|match_tier``, ``TEXT|base64|match_tier``

    When ``strict`` is True, unknown tier names, invalid preset ids, malformed TEXT segments and
    tier-down attempts (e.g. OU team in UU) return a non-empty ``error`` string.  When ``strict``
    is False (tolerant legacy decoding), unrecognized strings fall back to untiered random.
    """
    raw = (wire or '').strip()
    kind, _, rest = raw.partition('|')
    kind_up = kind.upper()
    if kind_up == 'PRESET':
        parts = rest.split('|') if rest != '' else []
        if not parts or not parts[0].isdigit() or (strict and len(parts[0]) > 9):
            if strict:
                return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                        'team_tier': None, 'wire_tier': None, 'match_tier': None,
                        'error': 'the team is not in the wire form' if (parts and parts[0].isdigit()) else 'invalid preset id in team wire'}
            return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                    'team_tier': None, 'wire_tier': None, 'match_tier': None, 'error': None}
        if len(parts) > 2 or (len(parts) == 2 and parts[1] == ''):
            if strict:
                return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                        'team_tier': None, 'wire_tier': None, 'match_tier': None,
                        'error': 'the team is not in the wire form'}
            parts = parts[:1]
        pid = int(parts[0])
        team_tier = preset_tier(pid)
        match_tier = team_tier
        if len(parts) == 2:
            match_tier = parts[1]
            if match_tier not in TIERS:
                return {'mode': 'preset', 'preset_id': pid, 'showdown_text': None,
                        'team_tier': team_tier, 'wire_tier': None, 'match_tier': None,
                        'error': 'there is no such tier' if strict else None}
        error = None
        if team_tier in TIER_RANK and match_tier in TIER_RANK and not can_play_in_tier(team_tier, match_tier):
            error = tier_down_message(team_tier, match_tier)
        return {'mode': 'preset', 'preset_id': pid, 'showdown_text': None,
                'team_tier': team_tier, 'wire_tier': None, 'match_tier': match_tier,
                'error': error if strict else None}

    if kind_up == 'TEXT':
        parts = rest.split('|')
        if len(parts) == 1:
            team_tier, payload, explicit_match = None, parts[0], None
        elif len(parts) == 2:
            if parts[0] in TIERS:
                team_tier, payload, explicit_match = parts[0], parts[1], None
            elif parts[0] == '':
                team_tier, payload, explicit_match = None, parts[1], None
            elif parts[1] in TIERS:
                team_tier, payload, explicit_match = None, parts[0], parts[1]
            else:
                return {'mode': 'text', 'preset_id': None, 'showdown_text': None,
                        'team_tier': None, 'wire_tier': None, 'match_tier': None,
                        'error': 'there is no such tier' if strict else None}
        elif len(parts) == 3:
            if parts[0] in TIERS:
                team_tier, payload, explicit_match = parts[0], parts[1], parts[2]
            elif parts[0] == '':
                team_tier, payload, explicit_match = None, parts[1], parts[2]
            else:
                return {'mode': 'text', 'preset_id': None, 'showdown_text': None,
                        'team_tier': None, 'wire_tier': None, 'match_tier': None,
                        'error': 'there is no such tier'}
        elif len(parts) == 4 and parts[0] == '' and parts[1] in TIERS:
            team_tier, payload, explicit_match = parts[1], parts[2], parts[3]
        else:
            return {'mode': 'text', 'preset_id': None, 'showdown_text': None,
                    'team_tier': None, 'wire_tier': None, 'match_tier': None,
                    'error': 'the team is not in the wire form'}
        match_tier = explicit_match if explicit_match is not None else team_tier
        if match_tier is not None and match_tier not in TIERS:
            return {'mode': 'text', 'preset_id': None, 'showdown_text': None,
                    'team_tier': team_tier, 'wire_tier': team_tier, 'match_tier': None,
                    'error': 'there is no such tier'}
        if team_tier in TIER_RANK and match_tier in TIER_RANK and not can_play_in_tier(team_tier, match_tier):
            return {'mode': 'text', 'preset_id': None, 'showdown_text': None,
                    'team_tier': team_tier, 'wire_tier': team_tier, 'match_tier': match_tier,
                    'error': tier_down_message(team_tier, match_tier) if strict else None}
        if strict:
            try:
                text = base64.b64decode(payload, validate=True).decode('utf-8')
            except (binascii.Error, UnicodeDecodeError, ValueError):
                return {'mode': 'text', 'preset_id': None, 'showdown_text': None,
                        'team_tier': team_tier, 'wire_tier': team_tier, 'match_tier': match_tier,
                        'error': 'the team text is not valid'}
        else:
            try:
                text = base64.b64decode(payload).decode('utf-8')
            except (binascii.Error, UnicodeDecodeError, ValueError):
                return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                        'team_tier': None, 'wire_tier': None, 'match_tier': None, 'error': None}
        return {'mode': 'text', 'preset_id': None, 'showdown_text': text,
                'team_tier': team_tier, 'wire_tier': team_tier, 'match_tier': match_tier, 'error': None}

    if kind_up == 'RANDOM' or raw == '':
        parts = rest.split('|') if rest != '' else []
        if not parts:
            return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                    'team_tier': None, 'wire_tier': None, 'match_tier': None, 'error': None}
        if len(parts) == 1:
            tier = parts[0]
            if tier in TIERS:
                return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                        'team_tier': tier, 'wire_tier': tier, 'match_tier': tier, 'error': None}
            return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                    'team_tier': None, 'wire_tier': None, 'match_tier': None,
                    'error': 'there is no such tier' if strict else None}
        if len(parts) == 2:
            team_tier = parts[0] or None
            match_tier = parts[1] or None
            if team_tier is not None and team_tier not in TIERS:
                return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                        'team_tier': None, 'wire_tier': None, 'match_tier': None,
                        'error': 'there is no such tier' if strict else None}
            if match_tier is not None and match_tier not in TIERS:
                return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                        'team_tier': team_tier, 'wire_tier': team_tier, 'match_tier': None,
                        'error': 'there is no such tier' if strict else None}
            error = None
            if team_tier in TIER_RANK and match_tier in TIER_RANK and not can_play_in_tier(team_tier, match_tier):
                error = tier_down_message(team_tier, match_tier)
            return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                    'team_tier': team_tier, 'wire_tier': team_tier,
                    'match_tier': match_tier if match_tier else team_tier,
                    'error': error if strict else None}
        return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
                'team_tier': None, 'wire_tier': None, 'match_tier': None,
                'error': 'the team is not in the wire form' if strict else None}

    return {'mode': 'random', 'preset_id': None, 'showdown_text': None,
            'team_tier': None, 'wire_tier': None, 'match_tier': None,
            'error': 'the team is not in the wire form' if strict else None}


def apply_team_wire_to_my_player(player, wire: str):
    """Parse server/client wire string and set myPlayer team load fields + _team_configured.

    ``RANDOM|tier``, ``PRESET|id``, ``TEXT|tier|base64``, plus optional ``|match_tier`` suffix
    when playing up in a higher tier (``TeamChoice.to_wire``).  Strings from before there were
    tiers (``RANDOM``, ``TEXT|base64``) carry no tier and read as they did; anything unrecognized
    falls back to an untiered random team.
    """
    parsed = parse_team_wire(wire, strict=False)
    player._team_load_mode = parsed['mode']
    player._team_preset_id = parsed['preset_id']
    player._team_showdown_text = parsed['showdown_text']
    player._team_tier = parsed['wire_tier']
    explicit_match = parsed['match_tier']
    player._team_match_tier = (explicit_match if explicit_match in TIERS and explicit_match != parsed['team_tier']
                               else None)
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
