"""Where the game is started.

Without arguments the lobby opens (``ui/lobby.py``): a battle against the computer, and the
replay, are started from it.  ``--menu`` keeps the menu in the terminal, as before the lobby:
0 AI vs AI (on the terminal), 1 PVE, 2 PVP online, 3 Replay (playback only).
"""
import sys

from main.client import run_client_test, run_client_1p, run_client_online, run_client_replay, run_client_lobby

valid_modes = {'0': 'test', '1': '1p', '2': 'ol', '3': 'replay'}
runners = {'test': run_client_test, '1p': run_client_1p, 'ol': run_client_online, 'replay': run_client_replay}
USAGE = ('usage: python run.py [--menu]\n'
         '\n'
         '  (no argument)  the lobby: a battle against the computer and the replay are started from it\n'
         '  --menu         the menu in the terminal: 0 AI vs AI, 1 PVE, 2 PVP online, 3 replay\n')


def ask_mode():
    """The menu in the terminal: the key of a mode, until one of them is typed."""
    game_mode = -1
    while game_mode not in valid_modes:
        game_mode = input(
            '0: AI vs AI\n'
            '1: PVE\n'
            '2: PVP Online\n'
            '3: Replay (playback only)\n'
            'Select game Mode: '
        )
    return valid_modes[game_mode]


def run_mode(mode):
    """Start the mode ``mode`` ('test', '1p', 'ol' or 'replay')."""
    runners[mode]()


def main(argv=None):
    """The entry point.  Returns the exit status: 0, or 2 for arguments it does not understand."""
    args = sys.argv[1:] if argv is None else list(argv)
    if not args:
        run_client_lobby()
    elif args == ['--menu']:
        run_mode(ask_mode())
    elif args in (['--help'], ['-h']):
        print(USAGE, end='')
        return 0
    else:
        print('python run.py: unknown arguments: %s\n' % ' '.join(args), file=sys.stderr)
        print(USAGE, end='', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
