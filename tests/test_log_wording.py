"""The battle log's English wording (pending issue 143).

``BattleLog.translate`` composes every line of the battle report; its possessive used to come out as
``"Satoshi 's Entei"`` and four lines said ``it's`` for the possessive ``its``.  These tests call the
compositions directly (a log needs no game to speak: the recipes of the entry ask ``translate`` on a
bare object) and pin the corrected lines.  The opening line's ``Pokémon:`` is pinned by the opening
fixture of ``tests/test_web_server.py`` (``OPENED``), which drives the real path.
"""
import unittest

from engine.events import EventMon, EventSeat
from engine.ids import logType
from session.log import BattleLog

SATOSHI = EventMon(EventSeat(0, 'Satoshi'), 0, 'Entei')


def _line(event, val=0, actor=SATOSHI, logtype=logType.common):
    return BattleLog.translate(object.__new__(BattleLog),
                               {'actor': actor, 'event': event, 'target': None,
                                'val': val, 'logType': logtype})


class TheTrainerOwnsThePokemon(unittest.TestCase):
    """The trainer's possessive is ``Satoshi's Entei`` -- no space before ``'s``, on every line kind."""

    def test_the_possessive_is_attached(self):
        self.assertEqual(_line('lost', 100.0), "(Satoshi's Entei lost 100.0% of its health!)")
        self.assertEqual(_line('heal', 50.0), "(Satoshi's Entei was healed 50.0% of its health!)")
        self.assertEqual(_line('use', 'Ember'), "Satoshi's Entei used Ember!")

    def test_the_possessive_branches_of_the_log_join_the_name(self):
        """Branches whose line begins with the possessive (``'s type changed``) attach to the name too."""
        self.assertEqual(_line('change_type', 'Flying'), "Satoshi's Entei's type changed to Flying!")
        self.assertEqual(_line('+illusion', 0, logtype=logType.ability), "[Satoshi's Entei's +illusion]")

    def test_a_bare_seat_is_named_the_same_way(self):
        line = _line('--reflect', 'Reflect', actor=EventSeat(0, 'Bob'), logtype=logType.env)
        self.assertIn("Bob's", line)
        self.assertNotIn(" 's", line)
        self.assertIn('was destroyed!', line)


class ThePronounIsIts(unittest.TestCase):
    """The possessive pronoun is ``its`` -- ``it's`` is ``it is`` and never meant that."""

    def test_the_lines_that_say_it(self):
        self.assertIn('its poison!', _line('+psn', 0))
        self.assertIn('its burn!', _line('+brn', 0))
        self.assertNotIn("it's", _line('+psn', 0))
        self.assertNotIn('posion', _line('+psn', 0))


class ThawingIsSaidInEnglish(unittest.TestCase):
    def test_thawed_out(self):
        self.assertEqual(_line('-frz', 0).strip(), "Satoshi's Entei thawed out!")


class UnnerveIsSaidInEnglish(unittest.TestCase):
    """One line of the same function the entry had not listed, fixed in passing and disclosed."""

    def test_too_nervous_for_berries(self):
        self.assertEqual(_line('+unnerve', 0).strip(),
                         "Satoshi's Entei makes the Pokémon on the field too nervous to eat berries!")


class BurnUpRemovesTypeInEnglish(unittest.TestCase):
    """Pending issue 144: ``remove_type`` had no wording branch (a duplicate ``add_type`` shadowed it)."""

    def test_remove_type_reads_in_english(self):
        self.assertEqual(_line('remove_type', 'Fire'), "Satoshi's Entei lost its Fire type!")

    def test_burn_up_in_a_real_turn_says_it_lost_its_fire_type(self):
        import contextlib, io, random
        from data.teams import parse_team_sheet
        from engine.ids import ActionType
        from session.log import BattleLog
        from tests.fixtures import _one_turn, _send_leads, _two_teams

        moltres = ("Moltres @ Leftovers\nAbility: Pressure\nEVs: 252 SpA\nTimid Nature\n"
                   "- Burn Up\n- Air Slash\n- Roost\n- Protect")
        blissey = ("Blissey @ Leftovers\nAbility: Natural Cure\nEVs: 252 HP\nBold Nature\n"
                   "- Splash\n- Growl\n- Tail Whip\n- Celebrate")
        game = _two_teams('\n\n'.join([moltres] * 6), '\n\n'.join([blissey] * 6))
        game.g.log.reset(game.g.players)
        random.seed(1)
        with contextlib.redirect_stdout(io.StringIO()):
            _one_turn(game, (0, 0))
        said = '\n'.join(game.g.log.log_text)
        self.assertIn("lost its Fire type!", said)
        self.assertNotIn('Fire', game.g.players[0].get_pivot().attr)


if __name__ == '__main__':
    unittest.main()
