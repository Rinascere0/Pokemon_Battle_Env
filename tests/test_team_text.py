# -*- coding: utf-8 -*-
"""Team text as people and editors actually hand it over: an extra blank line between
two sets, blank lines around the team, spaces at the end of a line, Windows line
endings.  Each of them used to make ``parse_team_sheet`` fail, with a message that
did not say why ("构建宝可梦失败: '\\nserperior'").  Found while the setup dialog of
PR #8 was built.
"""
import contextlib
import io
import os
import random
import unittest

from lib import read_team
from lib.read_team import TeamParseError, list_preset_team_ids, parse_team_sheet

SET = (
    'Landorus-Therian @ Choice Scarf\n'
    'Ability: Intimidate\n'
    'EVs: 4 HP / 252 Atk / 252 Spe\n'
    'Jolly Nature\n'
    '- Earthquake\n'
    '- U-turn\n'
    '- Stone Edge\n'
    '- Stealth Rock'
)
TEAM = '\n\n'.join([SET] * 6)


def quiet(fn):
    """The engine prints whatever it builds; keep that out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def facts(pkms):
    """What a parsed team comes down to."""
    return [(p.name, p.gender, p.item, p.ability, p.nature, getattr(p, 'evs', None),
             getattr(p, 'ivs', None), list(p.moves), p.lv) for p in pkms]


def mess_up(text):
    """The same team as a careless copy would bring it: Windows line endings, two blank
    lines between the sets, spaces at the end of every line, blank lines around it all."""
    text = text.replace('\r\n', '\n').strip().replace('\n\n', '\n\n\n')
    text = '\n'.join(line + '   ' for line in text.split('\n'))
    return '\n\n' + text + '\n\n'


class MessyTeamTextTests(unittest.TestCase):
    @quiet
    def test_an_extra_blank_line_between_two_sets(self):
        for newlines in ('\n\n\n', '\n\n\n\n\n'):        # one blank line too many, or three
            messy = TEAM.replace('- Stealth Rock\n\nLandorus-Therian @', '- Stealth Rock' + newlines + 'Landorus-Therian @', 1)
            self.assertEqual(facts(parse_team_sheet(messy)), facts(parse_team_sheet(TEAM)), repr(newlines))

    @quiet
    def test_blank_lines_before_and_after_the_team(self):
        for messy in ('\n' + TEAM, '\n\n' + TEAM, TEAM + '\n', TEAM + '\n\n', '\n\n' + TEAM + '\n\n'):
            self.assertEqual(facts(parse_team_sheet(messy)), facts(parse_team_sheet(TEAM)), repr(messy[:20]))

    @quiet
    def test_spaces_at_the_end_of_lines(self):
        messy = '\n'.join(line + '   ' for line in TEAM.split('\n'))
        self.assertEqual(facts(parse_team_sheet(messy)), facts(parse_team_sheet(TEAM)))

    @quiet
    def test_windows_line_endings(self):
        self.assertEqual(facts(parse_team_sheet(TEAM.replace('\n', '\r\n'))), facts(parse_team_sheet(TEAM)))

    @quiet
    def test_text_that_is_not_a_team_still_fails(self):
        for bad in ('this is not a team', TEAM + '\n\n' + SET + '\n\n' + SET):
            with self.assertRaises(TeamParseError):
                parse_team_sheet(bad)
        with self.assertRaisesRegex(TeamParseError, '6'):           # five sets are not a team
            parse_team_sheet('\n\n'.join([SET] * 5))
        for empty in ('', '   ', '\n\n\n', '\r\n'):
            with self.assertRaises(TeamParseError):
                parse_team_sheet(empty)

    @quiet
    def test_a_move_does_not_keep_the_blanks_after_it(self):
        """Preset 36 ends its last line with two blanks, so Gyarados' fourth move used to be
        loaded under the name 'Substitute  '."""
        with open(os.path.join(read_team.path, 'team', '36'), 'r', encoding='utf-8', errors='replace') as f:
            text = f.read().rstrip('\n')
        if not text.endswith(' '):           # the same text even once the preset itself is tidied
            text += '  '
        pkms = parse_team_sheet(text)
        for pkm in pkms:
            for move in pkm.moves:
                self.assertEqual(move, move.strip(), (pkm.name, move))
        self.assertEqual(pkms[5].name, 'Gyarados')
        self.assertEqual(pkms[5].moves[3], 'Substitute')

    @quiet
    def test_the_presets_parse_the_same_however_messy_they_get(self):
        checked = 0
        for tid in list_preset_team_ids():
            with open(os.path.join(read_team.path, 'team', str(tid)), 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
            try:
                random.seed(20261130)        # a Pokémon whose gender the text does not give gets it by lot
                tidy = parse_team_sheet(text)
            except TeamParseError:
                continue                    # team 41 cannot be loaded at all (pending issue 4)
            random.seed(20261130)
            self.assertEqual(facts(parse_team_sheet(mess_up(text))), facts(tidy), tid)
            checked += 1
        self.assertGreater(checked, 40)     # most of the presets took part


if __name__ == '__main__':
    unittest.main()
