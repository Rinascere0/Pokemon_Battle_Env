"""The archived networks and the names they go by (``ai/gallery.py``, 2026-12-11).

Run from the repository root::

    python -m unittest tests.test_rl_gallery -v

The archive is a submodule (``ai/models``, Rinascere0/PBE_models).  Where it is not checked out the tests that
need it are skipped; the others hold everywhere: a clone without it answers "not here" and goes on (the level
``net`` is not on offer, a name asked for is an error that says why), and a path is never taken for a name.
With it: every model ``models.json`` names is the file it says (the SHA-256), loads with today's network and
is the training it names; a name stands for the checkpoint wherever a path is taken (``NetPlayer``, the variable
``POKE_RL_MODEL``, the seat ``net:<name>``); the computer levels ``net`` and ``net-<name>`` play one; and the
level is on offer, named by the tables the dialog and the page are built from.  The last of these needs PyQt5
for the dialog's module, the rest of the archive's need torch.
"""
import contextlib
import hashlib
import importlib.util
import io
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai import gallery                                                   # noqa: E402
import session.game as game # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
QT = importlib.util.find_spec('PyQt5') is not None
THE_FOUR = ('genius', 'smart', 'alpha', 'random')                        # the levels that need nothing but the code


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def named_one():
    """A model of the default series that is not the first seed: read from the manifest, where the archive is."""
    found = gallery.manifest()
    return sorted(model['name'] for model in found['models']
                  if model['series'] == found['default']['series'] and model['seed'] == max(found['default']['seeds']))[0]


class WithoutTheArchiveTests(unittest.TestCase):
    """``gallery.ROOT`` sent to a folder that holds no archive: what a clone without the submodule gets."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patch = mock.patch.object(gallery, 'ROOT', self.folder.name)
        patch.start()
        self.addCleanup(patch.stop)

    def test_it_says_the_networks_are_not_here(self):
        self.assertFalse(gallery.available())
        self.assertIsNone(gallery.manifest())
        self.assertEqual(gallery.names(), [])
        for asked in (gallery.default, lambda: gallery.path('newx16_s0'), lambda: gallery.checkpoint_of('newx16_s0')):
            with self.assertRaises(ValueError) as caught:
                asked()
            self.assertIn(gallery.NOT_HERE, str(caught.exception))

    def test_a_file_that_lists_nothing_is_no_archive(self):
        for text in ('[]', '{"models": {}}', 'not json'):
            with open(os.path.join(self.folder.name, gallery.MANIFEST), 'w', encoding='utf-8') as stream:
                stream.write(text)
            self.assertFalse(gallery.available(), text)
        os.remove(os.path.join(self.folder.name, gallery.MANIFEST))
        self.assertFalse(gallery.available())

    def test_a_path_is_never_taken_for_a_name(self):
        elsewhere = os.path.join(tempfile.gettempdir(), 'genius.pt')
        self.assertEqual(gallery.checkpoint_of(elsewhere), elsewhere)
        self.assertEqual(gallery.checkpoint_of('genius.pt'), 'genius.pt')       # ends like a checkpoint
        with mock.patch.object(os.path, 'isfile', return_value=True):
            self.assertEqual(gallery.checkpoint_of('newx16_s0'), 'newx16_s0')   # a file of the working folder
        with mock.patch.object(os.path, 'isfile', return_value=False):
            with self.assertRaises(ValueError):
                gallery.checkpoint_of('newx16_s0')                              # no file, and no archive

    def test_the_level_net_is_not_built_and_the_others_are(self):
        with self.assertRaises(ValueError) as caught:
            game.build_ai('net')
        self.assertIn(gallery.NOT_HERE, str(caught.exception))
        for level, kind in zip(THE_FOUR, (game.GeniusPlayer, game.SmartPlayer, game.AlphaPlayer, game.RandomPlayer)):
            self.assertIs(type(game.build_ai(level)), kind, level)
        for level in ('search', 'qsearch'):                      # they ask the archive for their pair of nets
            with self.assertRaises(ValueError) as caught:
                game.build_ai(level)
            self.assertIn(gallery.NOT_HERE, str(caught.exception))
        for level in ('net-', 'wizard'):
            with self.assertRaises(ValueError) as caught:
                game.build_ai(level)
            self.assertTrue(str(caught.exception).startswith('unknown AI level: %r' % level), str(caught.exception))
        self.assertEqual(str(caught.exception), "unknown AI level: 'wizard' (genius, genius-<character>, smart, alpha, beta, "
                                                 "random, net, net-<model>, search, qsearch)")


class OfferedLevelsTests(unittest.TestCase):
    """Read where the archive really is or is not in this checkout: the list was made when the game was imported."""

    def test_the_level_is_on_offer_exactly_when_the_networks_are_here(self):
        self.assertEqual(game.AI_LEVELS, THE_FOUR + (('net', 'search', 'qsearch') if gallery.available() else ()))


@unittest.skipUnless(TORCH, 'needs torch')
@unittest.skipUnless(gallery.available(), gallery.NOT_HERE)
class ArchivedTests(unittest.TestCase):
    """With the archive checked out."""

    @classmethod
    def setUpClass(cls):
        import torch
        from ai.neural.model import Net
        cls.torch, cls.Net = torch, Net
        cls.manifest = gallery.manifest()
        cls.models = {model['name']: model for model in cls.manifest['models']}
        cls.named = named_one()

    def test_the_manifest_names_models_and_files_once(self):
        names = [model['name'] for model in self.manifest['models']]
        self.assertEqual(len(names), len(set(names)))
        files = [model['file'] for model in self.manifest['models']]
        self.assertEqual(len(files), len(set(files)))
        for model in self.manifest['models']:
            for key in ('file', 'series', 'seed', 'epoch', 'sha256', 'bytes'):
                self.assertIn(key, model)
            self.assertFalse(os.sep in model['file'] or '/' in model['file'], model['file'])
        self.assertEqual(gallery.names(), sorted((model['name'], model['file']) for model in self.manifest['models']))
        self.assertEqual(sorted(gallery.default()), sorted(
            name for name, model in self.models.items()
            if model['series'] == self.manifest['default']['series'] and model['seed'] in self.manifest['default']['seeds']))
        self.assertTrue(gallery.default())
        self.assertIn(self.named, gallery.default())

    def test_every_model_is_the_file_it_says(self):
        """The bytes are the ones recorded, and they are the training the entry names -- the seed, the epoch, the
        architecture -- and the network of today is the one whose weights are in the file."""
        for name, model in sorted(self.models.items()):
            with self.subTest(model=name):
                path = gallery.path(name)
                self.assertEqual(os.path.normpath(gallery.checkpoint_of(name)), os.path.normpath(path))
                self.assertEqual(os.path.getsize(path), model['bytes'])
                self.assertEqual(sha256(path), model['sha256'])
                blob = self.torch.load(path, map_location='cpu')
                self.assertEqual(blob['meta']['epoch'], model['epoch'])
                self.assertEqual(blob['meta']['args']['seed'], model['seed'])
                self.assertEqual(blob['config']['arch'], self.manifest['architecture'])
                self.assertEqual(os.path.basename(path), '%s_structured_s%d.ep%d.pt' % (model['series'], model['seed'], model['epoch']))
                net, _meta = self.Net.load(path)
                for table, had in zip(('species', 'move', 'item', 'ability'), blob['config']['sizes']):
                    self.assertTrue(self.torch.equal(getattr(net, table).weight[:had], blob['state'][table + '.weight']), (name, table))

    def test_a_name_stands_for_the_checkpoint_where_a_path_is_taken(self):
        from ai.neural import record
        from ai.neural.player import NetPlayer
        where = os.path.normpath(gallery.path(self.named))
        player = NetPlayer.load(self.named)
        self.assertIsInstance(player, NetPlayer)
        self.assertEqual(os.path.normpath(player.checkpoint), where)
        self.assertEqual(player.meta['args']['seed'], self.models[self.named]['seed'])
        seated = record.build_seat('net:' + self.named, 0)
        self.assertIs(type(seated), NetPlayer)
        self.assertEqual(os.path.normpath(seated.checkpoint), where)
        with mock.patch.dict(os.environ, {'POKE_RL_MODEL': self.named}):
            self.assertEqual(os.path.normpath(NetPlayer().checkpoint), where)
        with mock.patch.dict(os.environ, {'POKE_RL_MODEL': 'no_such_model'}):
            with self.assertRaises(ValueError) as caught:
                NetPlayer()
        self.assertIn("no archived network named 'no_such_model'", str(caught.exception))
        self.assertNotIn(gallery.NOT_HERE, str(caught.exception))
        self.assertIn(self.named, str(caught.exception))                      # the message says what the names are

    def test_the_computer_levels_play_a_network(self):
        from ai.neural.player import NetPlayer
        where = os.path.normpath(gallery.path(self.named))
        self.assertEqual(os.path.normpath(game.build_ai('net-' + self.named).checkpoint), where)
        self.assertIs(type(game.build_ai('net-' + self.named)), NetPlayer)
        self.assertEqual(os.path.normpath(game.build_ai(' Net-' + self.named.upper() + ' ').checkpoint), where)
        default = {os.path.normpath(gallery.path(name)) for name in gallery.default()}
        drawn = {os.path.normpath(game.build_ai('net').checkpoint) for _ in range(60)}
        self.assertTrue(drawn <= default and len(drawn) > 1, drawn)          # one of the default series, not always the same
        for level in ('net-', 'net-no_such_model'):
            with self.assertRaises(ValueError) as caught:
                game.build_ai(level)
            self.assertNotIn(gallery.NOT_HERE, str(caught.exception))
        with contextlib.redirect_stdout(io.StringIO()):                   # the game says whom it seats
            players = game.Game(mode='test', ai_level='net-' + self.named).players
        self.assertEqual([type(player) for player in players], [NetPlayer, NetPlayer])
        self.assertEqual([os.path.normpath(player.checkpoint) for player in players], [where, where])

    def test_the_search_levels_play_the_line_tiers(self):
        """``search`` is the confirmed deployment default k4s2_b2, ``qsearch`` the high-strength q2ply; both play
        the archive's b2 policy with the value net of the same seed, one pair drawn per player."""
        from ai.neural.player import NetPlayer
        from ai.neural.search import SearchPlayer
        from ai.neural.search2 import TwoPlySearchPlayer
        pairs = set()
        for level, kind, knobs in (('search', SearchPlayer, (4, 2)), ('qsearch', TwoPlySearchPlayer, (4, 2, 2, 2, 1))):
            for _ in range(24):
                player = game.build_ai(level)
                self.assertIs(type(player), kind, level)
                self.assertIsInstance(player, NetPlayer)
                self.assertEqual((player.search.candidates, player.search.samples), knobs[:2], level)
                if kind is TwoPlySearchPlayer:
                    self.assertEqual((player.search.top2, player.search.k2, player.search.s2), knobs[2:], level)
                policy = os.path.normpath(player.checkpoint)
                self.assertTrue(os.path.dirname(policy).startswith(os.path.normpath(gallery.ROOT)), policy)
                self.assertIn(os.path.basename(policy),
                              tuple('b2_structured_s%d.ep3.pt' % seed for seed in range(5)))
                pairs.add((policy, os.path.normpath(player.value_checkpoint)))
        self.assertGreater(len(pairs), 1)                    # not always the same seed
        for policy, value in pairs:                          # policy and value of the same seed, both of the archive
            pseed = re.search(r'_s(\d+)\.ep\d+\.pt$', os.path.basename(policy)).group(1)
            self.assertEqual(os.path.basename(value), 'value_structured_s%s.ep1.pt' % pseed)
        spaced = game.build_ai(' Search '.upper())
        self.assertIs(type(spaced), SearchPlayer)            # case and blanks do not matter, as for the other levels

    @unittest.skipUnless(QT, 'needs PyQt5')
    def test_the_level_is_on_offer_and_named(self):
        from ui.dialogs.team_selection import AI_LEVELS, AI_LEVEL_LABELS, AI_LEVEL_NAMES, AI_LEVEL_NOTES
        self.assertEqual(game.AI_LEVELS, THE_FOUR + ('net', 'search', 'qsearch'))
        self.assertIs(AI_LEVELS, game.AI_LEVELS)                             # the dialog builds its list from it
        self.assertEqual(set(AI_LEVEL_LABELS), set(game.AI_LEVELS))
        for table in (AI_LEVEL_LABELS, AI_LEVEL_NAMES, AI_LEVEL_NOTES):      # what the page is told, too
            self.assertTrue(table['net'])
            for level in THE_FOUR + ('search', 'qsearch'):
                self.assertTrue(table[level], level)


if __name__ == '__main__':
    unittest.main()
