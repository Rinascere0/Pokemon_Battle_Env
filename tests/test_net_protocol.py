# -*- coding: utf-8 -*-
"""The online protocol, version 2 (``net/protocol.py``): the frames, how they are read and written, checked and
limited; what the server keeps of what it sent a seat; and the messages a client makes of the frames -- the stream the
window was always given, which is what the acceptance of the batch holds the wire to
(``docs/plans/STAGE4_SESSION.md``, 4g; ``docs/ONLINE_PROTOCOL.md``).

The server itself is in ``tests/test_server.py`` and ``tests/test_server_session.py``, the page's gateway in
``tests/test_web_server.py``.  Nothing here needs Qt, Redis or a socket.

    python -m unittest tests.test_net_protocol -v
"""
import unittest


from net.ids import Signal

from net import protocol
from session import Outcome

END, MOVE, LEAD, FORCED = Signal.End, Signal.Move, Signal.Switch, Signal.Switch_in_turn


class _Choice(object):
    def __init__(self, may, why):
        self.may, self.why = may, why


class _Legal(object):
    """What ``engine.legality.legal`` answers, as a stand-in: its fields are what ``legal_json`` reads."""

    def __init__(self):
        self.moves = (_Choice(True, None), _Choice(False, 'no pp'), _Choice(True, None), _Choice(False, 'no move'))
        self.mega, self.z, self.struggle = True, (False, True, False, False), False
        self.switch = _Choice(False, 'trapped')
        self.bench = (_Choice(True, None), _Choice(False, 'fainted'))


def _last_ask(messages):
    """What a window is asked for after ``messages``: the last ask among them -- a message that asks for nothing
    (``action_required`` None) leaves the ask before it standing (``Client_UI.present``, the page's ``update``)."""
    return next((message['action_required'] for message in reversed(messages)
                 if message['action_required'] is not None), None)


class FramesTests(unittest.TestCase):
    """A frame is JSON on one line; nothing else is one."""

    def test_a_frame_goes_on_the_wire_as_one_line_and_comes_back_the_same(self):
        frame = {'type': 'events', 'seq': 3, 'log': 'Pikachu used Thunderbolt! 战斗', 'state': {'round': 2, 'hp': 0.5}}
        cell = protocol.encode(frame)
        self.assertTrue(cell.endswith(b'\n'))
        self.assertEqual(cell.count(b'\n'), 1)
        self.assertEqual(protocol.decode(cell[:-1]), frame)
        self.assertEqual(protocol.decode(cell[:-1].decode('utf-8')), frame)
        self.assertIn('战斗'.encode('utf-8'), cell)              # UTF-8 as it is, not escaped

    def test_what_is_no_frame(self):
        for bad, why in ((b'', 'json'), (b'not json', 'json'), (b'[1, 2]', 'object'), (b'null', 'object'),
                         (b'{"type": "no-such-frame"}', 'type'), (b'{"seq": 1}', 'type'), (b'\xff\xfe', 'utf-8'),
                         (b'{"type": "events", "state": {"hp": NaN}}', 'json'),
                         (b'{"type": "events", "state": {"hp": Infinity}}', 'json'),
                         (b'{"type": "events"}\n{"type": "end"}', 'json')):
            with self.assertRaises(protocol.BadFrame) as caught:
                protocol.decode(bad)
            self.assertEqual(caught.exception.args[0], why, bad)

    def test_nothing_evaluates_what_comes_in(self):
        """What the protocol before this one did on both sides (former PENDING_ISSUES 72)."""
        bomb = b'{"type": "events", "log": "__import__(\\"os\\").system(\\"true\\")", "state": {}}'
        frame = protocol.decode(bomb)                          # a string is a string
        self.assertEqual(frame['log'], '__import__("os").system("true")')
        for not_json in (b"__import__('os').system('true')", b"{'type': 'login', 'version': 2}", b'{"type": [1]}'):
            with self.assertRaises(protocol.BadFrame):
                protocol.decode(not_json)

    def test_a_frame_with_a_nan_is_not_written(self):
        with self.assertRaises(ValueError):
            protocol.encode({'type': 'events', 'state': {'hp': float('nan')}})
        with self.assertRaises(ValueError):
            protocol.encode({'type': 'events', 'state': {'hp': float('inf')}})
        with self.assertRaises(TypeError):                     # a set: JSON has no such thing
            protocol.encode({'type': 'events', 'state': {'types': {'Fire'}}})


class LinesTests(unittest.TestCase):
    """What comes over a connection, cut into the lines frames are."""

    def test_what_comes_in_pieces_and_in_lumps(self):
        lines = protocol.Lines(100)
        self.assertEqual(lines.feed(b'{"type":"even'), [])
        self.assertEqual(lines.feed(b'ts"}\n{"type":"end"}\n{"ty'), [b'{"type":"events"}', b'{"type":"end"}'])
        self.assertEqual(lines.feed(b'pe":"notice"}\r\n'), [b'{"type":"notice"}'])      # a carriage return before the end
        self.assertEqual(lines.buf, b'')

    def test_a_frame_longer_than_the_limit_ends_the_waiting(self):
        lines = protocol.Lines(10)
        self.assertEqual(lines.feed(b'12345\n' + b'x' * 10), [b'12345'])              # exactly the limit: waited for
        with self.assertRaises(protocol.TooLong):
            lines.feed(b'x')
        self.assertEqual(lines.buf, b'')

    def test_how_the_protocol_before_this_one_began(self):
        lines = protocol.Lines(100)
        self.assertFalse(lines.starts_with_old_login())
        lines.feed(b'{"type":"log')
        self.assertFalse(lines.starts_with_old_login())
        lines.feed(b'in"}\n$alice$pw|TEAM|PRESET|1')
        self.assertTrue(lines.starts_with_old_login())


class WhatAClientSendsTests(unittest.TestCase):

    def test_the_login_frame(self):
        self.assertEqual(protocol.login(2, 'alice', 'pw', 'PRESET|3'),
                         {'type': 'login', 'version': 2, 'user': 'alice', 'password': 'pw', 'team': 'PRESET|3'})
        self.assertEqual(protocol.login(2, 'alice', 'pw', 'RANDOM', 4, 17)['game'], 4)
        self.assertEqual(protocol.login(2, 'alice', 'pw', 'RANDOM', 4, 17)['seq'], 17)
        self.assertEqual(protocol.read_login(protocol.login(2, 'alice', 'pw', 'PRESET|3')),
                         (2, 'alice', 'pw', 'PRESET|3', None, None))
        self.assertEqual(protocol.read_login(protocol.login(2, 'a', '', 'RANDOM', 4, 0)), (2, 'a', '', 'RANDOM', 4, 0))
        self.assertEqual(protocol.read_login(protocol.login(1, 'a', 'p', 'RANDOM'))[0], 1)      # said as it is

    def test_what_is_no_login_frame(self):
        good = protocol.login(2, 'alice', 'pw', 'PRESET|3')
        for odd in ({'type': 'answer'}, dict(good, version=True), dict(good, version='2'), dict(good, version=2.0),
                    dict(good, user=''), dict(good, user=None), dict(good, user='a' * 257), dict(good, password=None),
                    dict(good, password='p' * 1025), dict(good, team=None), dict(good, team=1), dict(good, team=['x']),
                    dict(good, game=4), dict(good, seq=3), dict(good, game='4', seq=3), dict(good, game=-1, seq=0),
                    dict(good, game=4, seq=True)):
            with self.assertRaises(protocol.BadFrame) as caught:
                protocol.read_login(odd)
            self.assertEqual(caught.exception.args[0], 'login', odd)
        with self.assertRaises(protocol.BadFrame):
            protocol.read_login('login')

    def test_an_answer_names_its_battle_and_its_request(self):
        frame = {'type': 'answer', 'game': 1, 'request': 3, 'action': {'type': 0, 'item': 2}}
        self.assertEqual(protocol.read_answer(frame), (1, 3, {'type': 0, 'item': 2}))
        for odd in ({'type': 'surrender'}, dict(frame, game=None), dict(frame, request=1.5), dict(frame, request=True),
                    dict(frame, action=[0, 2]), dict(frame, action={'type': 0}),
                    dict(frame, action={'type': 0, 'item': 2, 'kind': 'action'}),
                    dict(frame, action={'type': True, 'item': 0}), dict(frame, action={'type': 5, 'item': 0}),
                    dict(frame, action={'type': 0, 'item': 6}), dict(frame, action={'type': -1, 'item': 0}),
                    dict(frame, action={'type': 0, 'item': '__import__("os").system("true")'})):
            self.assertIsNone(protocol.read_answer(odd), odd)
        self.assertEqual(protocol.read_answer(dict(frame, action={'type': 4, 'item': 5}))[2], {'type': 4, 'item': 5})

    def test_a_surrender_and_a_rematch_name_their_battle(self):
        self.assertEqual(protocol.read_surrender({'type': 'surrender', 'game': 2}), 2)
        for odd in ({'type': 'surrender'}, {'type': 'surrender', 'game': '2'}, {'type': 'surrender', 'game': -1},
                    {'type': 'answer', 'game': 2}):
            self.assertIsNone(protocol.read_surrender(odd), odd)
        self.assertEqual(protocol.read_rematch({'type': 'rematch', 'game': 2}), (2, None))
        self.assertEqual(protocol.read_rematch({'type': 'rematch', 'game': 2, 'team': 'PRESET|7'}), (2, 'PRESET|7'))
        for odd in ({'type': 'rematch'}, dict(type='rematch', game=2, team=3), {'type': 'surrender', 'game': 2}):
            self.assertIsNone(protocol.read_rematch(odd), odd)


class WhatTheServerSendsTests(unittest.TestCase):

    def test_a_client_is_turned_away_with_a_reason_and_a_sentence(self):
        version = protocol.refused('version')
        self.assertEqual((version['type'], version['reason']), ('refused', 'version'))
        self.assertIn('version %d' % protocol.VERSION, version['text'])
        self.assertEqual(protocol.refused('name', 'alice')['text'], 'User: alice is already online!')
        self.assertEqual(protocol.refused('password', 'alice')['text'], 'Wrong Password for user: alice!')
        self.assertEqual(protocol.refused('login')['reason'], 'login')
        self.assertEqual(protocol.refused('tier')['text'],
                         'Team tier is not allowed in the requested matchmaking tier')
        self.assertEqual(protocol.refused('tier', 'alice', 'OU team cannot enter UU'),
                         {'type': 'refused', 'reason': 'tier', 'text': 'OU team cannot enter UU'})
        self.assertIn('tier', protocol.REASONS)
        self.assertTrue(protocol.old_client_line('version').startswith(b'~'))      # what a window of before shows as it is
        self.assertFalse(protocol.old_client_line('version').endswith(b'\n'))

    def test_what_a_seat_may_hand_in_as_data(self):
        self.assertEqual(protocol.legal_json(_Legal()), {
            'moves': [{'may': True, 'why': None}, {'may': False, 'why': 'no pp'}, {'may': True, 'why': None},
                      {'may': False, 'why': 'no move'}],
            'mega': True, 'z': [False, True, False, False], 'struggle': False,
            'switch': {'may': False, 'why': 'trapped'},
            'bench': [{'may': True, 'why': None}, {'may': False, 'why': 'fainted'}]})

    def test_how_a_game_ended_as_data(self):
        outcome = Outcome('surrender', 0, 1, 12, 1, None)
        self.assertEqual(protocol.outcome_json(outcome), {'kind': 'surrender', 'winner': 0, 'loser': 1, 'by': 1})
        self.assertEqual(protocol.outcome_json({'kind': 'decided'}), {'kind': 'decided'})

    def test_the_frame_of_a_message_of_the_game(self):
        state = {'round': 1}
        events = protocol.frame_of({'state': state, 'log': 'Round 1', 'action_required': None})
        self.assertEqual(events, {'type': 'events', 'log': 'Round 1', 'state': state})
        beat = {'lines': [1, 2]}
        self.assertEqual(protocol.frame_of({'state': state, 'log': 'x', 'action_required': None, 'beat': beat})['beat'],
                         beat)
        self.assertNotIn('beat', events)
        asked = protocol.frame_of({'state': state, 'log': '', 'action_required': MOVE}, request=7, legal={'moves': []})
        self.assertEqual(asked, {'type': 'request', 'request': {'id': 7, 'kind': 'move'}, 'legal': {'moves': []},
                                 'state': state})
        self.assertEqual(protocol.frame_of({'state': state, 'log': '', 'action_required': LEAD}, 1, None)['request'],
                         {'id': 1, 'kind': 'lead'})
        self.assertEqual(protocol.frame_of({'state': state, 'log': '', 'action_required': FORCED}, 5, None)['request'],
                         {'id': 5, 'kind': 'switch'})
        over = Outcome('decided', 1, 0, 30, None, None)
        end = protocol.frame_of({'state': state, 'log': '', 'action_required': END}, outcome=over)
        self.assertEqual((end['type'], end['state'], end['outcome']), ('end', state, protocol.outcome_json(over)))
        self.assertIsNone(protocol.frame_of({'state': state, 'log': '', 'action_required': END})['outcome'])
        self.assertEqual(protocol.frame_of({'state': state, 'log': '', 'action_required': Signal.Wait})['type'],
                         'events')

    def test_the_resume_frame(self):
        ask = {'id': 3, 'kind': 'move', 'legal': {'moves': []}}
        frame = protocol.resume(1, 0, 12, ask, True, {'round': 4})
        self.assertEqual(frame, {'type': 'resume', 'game': 1, 'seat': 0, 'seq': 12, 'request': ask, 'answered': True,
                                 'state': {'round': 4}})
        bare = protocol.resume(1, 0, 12, None, 0, None)
        self.assertEqual((bare['request'], bare['answered'], bare['state'], bare['seq']), (None, False, None, 12))

    def test_which_ask_a_client_that_comes_back_is_given_again(self):
        """``waited_for``: the request of the ``resume`` when the seat did not answer it -- the one ``request`` frame
        given again to the client --; none when it answered, and none when it is asked for nothing."""
        ask = {'id': 3, 'kind': 'move', 'legal': {}}
        self.assertEqual(protocol.waited_for(protocol.resume(1, 0, 12, ask, False, {'round': 4})), 3)
        self.assertIsNone(protocol.waited_for(protocol.resume(1, 0, 12, ask, True, {'round': 4})))
        self.assertIsNone(protocol.waited_for(protocol.resume(1, 0, 12, None, False, None)))


class WhatTheServerKeepsTests(unittest.TestCase):
    """``Outgoing``: what a seat is sent, numbered and kept for a client that comes back."""

    def frames(self, wire, n):
        return [wire.add({'type': 'events', 'log': 'line %d' % i, 'state': {'round': i}}) for i in range(n)]

    def test_every_frame_is_numbered_and_kept(self):
        wire = protocol.Outgoing()
        self.assertEqual((wire.seq, wire.since(None), wire.last()), (0, [], None))
        cells = self.frames(wire, 3)
        self.assertEqual([protocol.decode(cell[:-1])['seq'] for cell in cells], [1, 2, 3])
        self.assertEqual([number for number, cell in wire.since(None)], [1, 2, 3])
        self.assertEqual([number for number, cell in wire.since(0)], [1, 2, 3])
        self.assertEqual([number for number, cell in wire.since(2)], [3])
        self.assertEqual(wire.since(3), [])
        self.assertEqual(wire.last(), {'type': 'events', 'log': 'line 2', 'state': {'round': 2}, 'seq': 3})
        self.assertEqual(wire.last_state(), {'round': 2})

    def test_what_it_is_asked_and_how_it_ended_are_at_hand(self):
        wire = protocol.Outgoing()
        self.assertIsNone(wire.ask)
        self.frames(wire, 1)
        wire.add({'type': 'request', 'request': {'id': 4, 'kind': 'lead'}, 'legal': {'moves': []}, 'state': {'round': 0}})
        self.assertEqual(wire.ask, {'id': 4, 'kind': 'lead', 'legal': {'moves': []}})
        self.assertIsNone(wire.outcome)
        wire.add(protocol.end(None, {'round': 9}))
        self.assertIsNone(wire.outcome)
        self.assertEqual(wire.last_state(), {'round': 9})
        wire.add(protocol.end(Outcome('surrender', 0, 1, 9, 1, None)))
        self.assertEqual(wire.outcome['kind'], 'surrender')
        self.assertEqual(wire.last_state(), {'round': 9})       # the frame with no state does not take it away

    def test_the_end_of_a_stream_fits_in_a_client_that_comes_back(self):
        """Kept: the last ``keep`` frames and no more than ``size`` bytes; the oldest go."""
        wire = protocol.Outgoing(keep=3)
        self.frames(wire, 5)
        self.assertEqual([number for number, cell in wire.since(0)], [3, 4, 5])
        self.assertEqual(wire.seq, 5)                            # numbered on: the number says what was dropped
        small = protocol.Outgoing(keep=100, size=120)
        for i in range(6):
            small.add({'type': 'events', 'log': 'x' * 10, 'state': {'round': i}})
        kept = small.since(0)
        self.assertLessEqual(small.size, 120)
        self.assertEqual([number for number, cell in kept], list(range(7 - len(kept), 7)))
        self.assertEqual(small.size, sum(len(cell) for number, cell in kept))

    def test_add_gives_back_the_frame_added_even_when_it_made_room(self):
        """Regression (2026-12-24): from the frame that made room in the window on, ``add`` gave back the frame it
        had just let go of -- the loop that trims the window took ``cell`` for its own -- so the server wrote a client
        its oldest kept frame instead of the new one, and a long online battle (the window holds 8 MiB, some 490
        frames) jumped back to its first lines.  What is let go is still let go; what comes back is the frame added."""
        def what(cell):
            frame = protocol.decode(cell[:-1])
            return frame['seq'], frame['log']

        wire = protocol.Outgoing(keep=3)
        self.assertEqual([what(cell) for cell in self.frames(wire, 6)], [(i + 1, 'line %d' % i) for i in range(6)])
        self.assertEqual([number for number, cell in wire.since(0)], [4, 5, 6])
        small = protocol.Outgoing(keep=100, size=120)
        given = [what(small.add({'type': 'events', 'log': 'x' * 10, 'state': {'round': i}})) for i in range(6)]
        self.assertEqual(given, [(i + 1, 'x' * 10) for i in range(6)])
        self.assertLess(len(small.since(0)), 6)                         # the window was trimmed along the way

    def test_a_frame_that_cannot_be_written_is_not_numbered_and_not_kept(self):
        wire = protocol.Outgoing()
        self.frames(wire, 2)
        with self.assertRaises(ValueError):
            wire.add({'type': 'events', 'log': '', 'state': {'hp': float('nan')}})
        self.assertEqual((wire.seq, len(wire.kept), wire.last_state()), (2, 2, {'round': 1}))
        cell = protocol.decode(wire.add({'type': 'events', 'log': 'after', 'state': {'round': 5}})[:-1])
        self.assertEqual(cell['seq'], 3)

    def test_the_frames_are_copies(self):
        wire = protocol.Outgoing()
        frame = {'type': 'notice', 'text': 'x'}
        wire.add(frame)
        self.assertNotIn('seq', frame)                          # the caller's frame is not written into

    def test_a_request_frame_is_given_again_only_for_the_ask_that_is_waited_for(self):
        """What a client that comes back is given again (``since``): a ``request`` frame only for the ask named, the
        one the client is still waited for.  The asks the seat was sent before are left out, whatever the frame the
        client dealt with last: a window keeps what it was asked last until a message says otherwise, and the
        ``resume`` of a seat that answered says nothing of an ask -- given the request frame it had answered, a page
        that was reloaded was asked again."""
        wire = protocol.Outgoing()
        state = {'round': 1}
        lead = wire.add({'type': 'request', 'request': {'id': 4, 'kind': 'lead'}, 'legal': {}, 'state': state})
        line = wire.add({'type': 'events', 'log': 'Round 1', 'state': state})
        move = wire.add({'type': 'request', 'request': {'id': 5, 'kind': 'move'}, 'legal': {}, 'state': state})
        self.assertEqual(wire.since(None), [(2, line)])             # asked for nothing, or it answered: no ask again
        self.assertEqual(wire.since(None, 4), [(1, lead), (2, line)])       # still waited for its lead: that one
        self.assertEqual(wire.since(None, 5), [(2, line), (3, move)])       # waited for its move: not the lead it answered
        self.assertEqual(wire.since(1, 5), [(2, line), (3, move)])
        self.assertEqual(wire.since(2, 5), [(3, move)])
        self.assertEqual((wire.since(2), wire.since(3, 5)), ([], []))
        self.assertEqual((wire.ask, wire.last_state(), wire.seq),       # what the seat was sent is as it was
                         ({'id': 5, 'kind': 'move', 'legal': {}}, state, 3))


class WhatAClientMakesOfTheFramesTests(unittest.TestCase):
    """``Messages``: the messages the window was always given, one by one."""

    def setUp(self):
        self.messages = protocol.Messages()
        self.wire = protocol.Outgoing()

    def through(self, frame):
        """``frame`` as the server sends it (numbered by ``Outgoing``) and the client takes it."""
        return self.messages.take(protocol.decode(self.wire.add(frame)[:-1]))

    def back(self, ask, answered, state):
        """The client comes back: the ``resume`` that ends what it is given again."""
        return self.messages.take(protocol.resume(1, 1, self.wire.seq, ask, answered, state))

    def test_hello_and_a_line_of_the_log(self):
        self.assertIsNone(self.messages.take(protocol.hello(1, 0)))
        self.assertEqual((self.messages.game, self.messages.seat), (1, 0))
        state = {'round': 1}
        self.assertEqual(self.through({'type': 'events', 'log': 'Round 1', 'state': state}),
                         {'state': state, 'log': 'Round 1', 'action_required': None})
        beat = {'lines': [1]}
        self.assertEqual(self.through({'type': 'events', 'log': 'x', 'state': state, 'beat': beat})['beat'], beat)
        self.assertEqual(self.messages.seq, 2)

    def test_an_ask(self):
        self.assertIsNone(self.messages.take(protocol.hello(1, 1)))
        state = {'round': 2}
        for kind, signal in (('lead', LEAD), ('move', MOVE), ('switch', FORCED)):
            self.assertEqual(self.through({'type': 'request', 'request': {'id': 9, 'kind': kind}, 'legal': {},
                                           'state': state}),
                             {'state': state, 'log': '', 'action_required': signal})
            self.assertEqual((self.messages.asked, self.messages.state), (9, state))

    def test_the_end_comes_once_as_the_signal_the_window_always_got(self):
        self.through({'type': 'events', 'log': 'Satoshi lost!', 'state': {'round': 9, 'loser': 'Satoshi'}})
        self.assertFalse(self.messages.over)
        self.assertEqual(self.through({'type': 'end', 'outcome': None, 'state': {'round': 10}}),
                         {'state': {'round': 10}, 'log': '', 'action_required': END})
        self.assertTrue(self.messages.over)
        self.assertIsNone(self.through(protocol.end(Outcome('surrender', 1, 0, 9, 0, None))))
        self.assertEqual(self.messages.outcome['kind'], 'surrender')     # told how, and that is all

    def test_the_next_battle_of_the_same_client_is_not_over_before_its_own_end(self):
        """A rematch: the client is told its new battle (``hello``); the end of the one before is not the end of it."""
        self.messages.take(protocol.hello(1, 0))
        self.through(protocol.end(Outcome('decided', 1, 0, 9, None, None), {'round': 9}))
        self.assertTrue(self.messages.over)
        self.assertIsNone(self.messages.take(protocol.hello(2, 1)))
        self.assertEqual((self.messages.game, self.messages.seat, self.messages.seq, self.messages.over,
                          self.messages.outcome), (2, 1, 0, False, None))
        self.assertEqual(self.through(protocol.end(None, {'round': 1})),
                         {'state': {'round': 1}, 'log': '', 'action_required': END})

    def test_the_end_when_the_state_could_not_be_written(self):
        """A NaN in the state: the frame of it is not sent, the end comes without one -- the last state the client had
        is the one the window is locked on."""
        self.through({'type': 'events', 'log': 'a line', 'state': {'round': 4}})
        with self.assertRaises(ValueError):
            self.wire.add({'type': 'events', 'log': 'a line that cannot be written', 'state': {'hp': float('nan')}})
        self.assertEqual(self.through(protocol.end(Outcome('crash', None, None, 4, None, None))),
                         {'state': {'round': 4}, 'log': '', 'action_required': END})
        fresh, wire = protocol.Messages(), protocol.Outgoing()
        self.assertIsNone(fresh.take(protocol.decode(wire.add(protocol.end(None, None))[:-1])))   # no state ever came
        self.assertTrue(fresh.over)

    def test_the_login_of_a_client_that_comes_back_says_where_it_stopped(self):
        self.assertEqual(self.messages.login('a', 'pw', 'RANDOM'), protocol.login(protocol.VERSION, 'a', 'pw', 'RANDOM'))
        self.messages.take(protocol.hello(3, 1))
        self.through({'type': 'events', 'log': 'x', 'state': {}})
        self.through({'type': 'events', 'log': 'y', 'state': {}})
        self.assertEqual(self.messages.login('a', 'pw', 'RANDOM'),
                         dict(protocol.login(protocol.VERSION, 'a', 'pw', 'RANDOM'), game=3, seq=2))

    def test_one_that_comes_back_before_it_answered_is_asked_again(self):
        """It was asked, its line went before it answered, the battle waits for it.  It is given its ask again (as the
        server before gave the last state again)."""
        state = {'round': 2}
        self.messages.take(protocol.hello(1, 1))
        ask = {'id': 4, 'kind': 'move', 'legal': {}}
        self.through({'type': 'request', 'request': ask, 'legal': {}, 'state': state})
        self.messages.forget()                                   # the line went: the window shows none of it
        self.assertEqual((self.messages.asked, self.messages.state), (None, None))
        self.assertEqual(self.back(ask, False, state), {'state': state, 'log': '', 'action_required': MOVE})
        self.assertEqual((self.messages.asked, self.messages.seq), (4, 1))

    def test_one_that_comes_back_after_it_answered_is_told_to_wait(self):
        """former PENDING_ISSUES 95: asked, it answered, its line went, and the battle still waits for the other seat.  It is
        not asked again: it is given the state and nothing is asked of it (the window says it waits for the opponent)."""
        state = {'round': 2}
        self.messages.take(protocol.hello(1, 1))
        ask = {'id': 4, 'kind': 'move', 'legal': {}}
        self.through({'type': 'request', 'request': ask, 'legal': {}, 'state': state})
        self.messages.forget()
        self.assertEqual(self.back(ask, True, state), {'state': state, 'log': '', 'action_required': None})
        self.assertEqual((self.messages.asked, self.messages.state), (None, state))

    def test_one_that_missed_the_ask_itself(self):
        """It answered, its line went and the battle played on while it was away: what it missed comes first -- the
        lines and the next ask among them -- and the ``resume`` after it adds nothing."""
        state = {'round': 3}
        self.messages.take(protocol.hello(1, 1))
        self.messages.forget()                                   # the line went: the window shows none of it
        self.through({'type': 'events', 'log': 'Round 3', 'state': state})
        ask = {'id': 6, 'kind': 'move', 'legal': {}}
        self.assertEqual(self.through({'type': 'request', 'request': ask, 'legal': {}, 'state': state}),
                         {'state': state, 'log': '', 'action_required': MOVE})
        self.assertIsNone(self.back(ask, False, state))
        self.assertEqual((self.messages.asked, self.messages.seq), (6, self.wire.seq))
        # a page that was reloaded (a new gateway) after it answered that ask: given what its seat was sent with the
        # request frame left out (as the server gives it, ``Outgoing.since``), no message asks and the ``resume`` tells
        # it to wait -- the window, which keeps the last ask it was shown, asks for nothing
        page = protocol.Messages()
        page.take(protocol.hello(1, 1))
        shown = [page.take(protocol.decode(cell[:-1])) for number, cell in self.wire.since(0)]
        self.assertEqual(shown, [{'state': state, 'log': 'Round 3', 'action_required': None}])
        shown.append(page.take(protocol.resume(1, 1, self.wire.seq, ask, True, state)))
        self.assertEqual((shown[-1], page.asked, page.seq), (
            {'state': state, 'log': '', 'action_required': None}, None, self.wire.seq))
        self.assertEqual(_last_ask(shown), None)
        # given that request frame among what it missed (as the server did until PR #92), the page is asked again:
        # the frame asks, and the ``resume`` after it, which says nothing of an ask, does not take the ask away
        again = protocol.Messages()
        again.take(protocol.hello(1, 1))
        shown = [again.take(protocol.decode(cell[:-1])) for number, cell in self.wire.since(0, 6)]
        shown.append(again.take(protocol.resume(1, 1, self.wire.seq, ask, True, state)))
        self.assertEqual(_last_ask(shown), MOVE)

    def test_one_that_comes_back_while_nothing_is_asked(self):
        state = {'round': 5}
        self.messages.take(protocol.hello(1, 0))
        self.messages.forget()
        self.assertEqual(self.back(None, False, state), {'state': state, 'log': '', 'action_required': None})
        self.assertIsNone(self.back(None, False, state))          # it has the state still: nothing again
        self.messages.forget()
        self.assertIsNone(self.back(None, False, None))           # there is no state to show

    def test_one_that_comes_back_after_its_battle_ended(self):
        """The end came while it was away: it is given it in what it missed (the ``resume`` adds nothing).  It had the
        end before its line went: it is given the end again, as the last message of its seat went again before."""
        state = {'round': 9, 'loser': 'Satoshi'}
        self.messages.take(protocol.hello(1, 0))
        self.messages.forget()
        self.assertEqual(self.through(protocol.end(Outcome('decided', 1, 0, 9, None, None), state)),
                         {'state': state, 'log': '', 'action_required': END})
        self.assertIsNone(self.back(None, False, state))
        self.messages.forget()
        self.assertEqual(self.back(None, False, state), {'state': state, 'log': '', 'action_required': END})
        self.assertTrue(self.messages.over)

    def test_the_number_of_the_last_frame_of_the_stream(self):
        """``resume`` says where the stream of the seat stands: the client's ``seq`` is that afterwards (its ``login``
        names it)."""
        self.messages.take(protocol.hello(1, 0))
        self.messages.forget()
        self.assertEqual(self.messages.take(protocol.resume(1, 0, 40, None, False, {'round': 7})),
                         {'state': {'round': 7}, 'log': '', 'action_required': None})
        self.assertEqual(self.messages.login('a', 'pw', 'RANDOM')['seq'], 40)
        self.assertEqual((self.messages.game, self.messages.seat), (1, 0))

    def test_a_line_for_the_window(self):
        self.assertEqual(self.messages.take(protocol.notice('Server goes down in a minute')),
                         'Server goes down in a minute')
        self.assertEqual(self.messages.take(protocol.refused('password', 'alice')), 'Wrong Password for user: alice!')
        self.assertIsNone(self.messages.take(dict(protocol.refused('login'), text=5)))

    def test_what_is_not_a_frame_as_it_should_be_changes_nothing(self):
        before = dict(vars(self.messages))
        for odd in (None, 'events', {}, {'type': 'events'}, {'type': 'events', 'seq': True, 'log': 'x', 'state': {}},
                    {'type': 'events', 'seq': 1, 'log': 'x', 'state': None},
                    {'type': 'events', 'seq': 1.5, 'log': 'x', 'state': {}},
                    {'type': 'request', 'seq': 1, 'state': {}},
                    {'type': 'request', 'seq': 1, 'state': {}, 'request': {'id': 1}},
                    {'type': 'request', 'seq': 1, 'state': {}, 'request': {'id': 'x', 'kind': 'move'}},
                    {'type': 'request', 'seq': 1, 'state': {}, 'request': {'id': 1, 'kind': 'mega'}},
                    {'type': 'resume'}, {'type': 'resume', 'game': 1}, {'type': 'resume', 'game': 1, 'seat': 0},
                    {'type': 'resume', 'game': 1, 'seat': 0, 'seq': 3, 'request': 'x'},
                    {'type': 'resume', 'game': 1, 'seat': 0, 'seq': 3, 'request': {'id': 1}},
                    {'type': 'resume', 'game': 1, 'seat': 0, 'seq': 3, 'request': {'id': 1, 'kind': 'move'}},
                    {'type': 'hello', 'game': 'x'}, {'type': 'hello', 'seat': 0}, {'type': 'end'}, {'type': 'login'},
                    {'type': 'answer', 'seq': 3, 'state': {}}):
            self.assertIsNone(self.messages.take(odd), odd)
        self.assertEqual(vars(self.messages), before)


class WhatComesOverTheConnectionTests(unittest.TestCase):
    """``Reader``: the frames as they come off the socket."""

    def test_frames_come_whole_and_what_is_no_frame_is_left_out(self):
        reader = protocol.Reader()
        self.assertEqual(reader.feed(b'{"type":"hello","game":1,"seat":0}\ngarbage\n[1]\n{"type":"not'),
                         [{'type': 'hello', 'game': 1, 'seat': 0}])
        self.assertEqual(reader.left(), b'{"type":"not')
        self.assertEqual(reader.feed(b'ice","text":"hi"}\n'), [{'type': 'notice', 'text': 'hi'}])
        self.assertEqual(reader.left(), b'')

    def test_a_frame_too_long(self):
        with self.assertRaises(protocol.TooLong):
            protocol.Reader(limit=20).feed(b'{"type":"notice","text":"' + b'x' * 30)
        self.assertEqual(protocol.Reader().feed(b'x' * protocol.MAX_SERVER_FRAME + b'\n'), [])


if __name__ == '__main__':
    unittest.main()
