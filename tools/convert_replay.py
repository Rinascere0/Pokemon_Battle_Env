#!/usr/bin/env python3
"""Convert a replay of the old format (a pickle, ``.pkl``: what both clients saved until stage 4 of the refactor, batch
4i) into the format of ``session/replay.py``.

This script alone reads pickle, and only for a file of your own: a pickle runs what is in it when it is read.  It
reads with an unpickler that refuses every class and every persistent id (as the page's server did until the batch),
counts what the file holds before anything is written (a pickle may say "the same list" a thousand times), and keeps
of each snapshot only what a message of a seat holds -- ``state``, ``log``, ``action_required`` and ``beat`` --
whatever else a file put there.  Of an old file two things cannot be known: the header says no seat unless ``--seat``
names one, and for the program "converted from <the old file's name>".

    python tools/convert_replay.py <old.pkl> [<new.pbr.gz>] [--seat NAME] [--force]

Without the second name the new file is beside the old one, its extension changed to ``.pbr.gz``.  An existing file is
never overwritten unless ``--force``.  Prints the two sizes and the header.  Exit 1 when the old file cannot be read.
"""
import argparse
import io
import os
import pickle
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from session import replay  # noqa: E402


class PlainDataOnly(pickle.Unpickler):
    """Reads a pickle without running anything in it: a replay holds plain data only (dicts, lists, strings, numbers).
    A file that asks for a class is not a replay but code."""

    def find_class(self, module, name):
        raise pickle.UnpicklingError('the file asks for the class %s.%s: a replay holds plain data only' % (module, name))

    def persistent_load(self, pid):
        raise pickle.UnpicklingError('the file holds a persistent id: a replay holds plain data only')


def read_old(path, limit=None):
    """The messages of a replay of the old format: of each snapshot what a message of a seat holds, in their order.
    The old file may be gzipped (told by its bytes, as a file of the new format is).  ``replay.ReplayError`` when the
    file cannot be read or is no replay; the file is not read past ``replay.MAX_BYTES`` bytes (unfolded where it is
    gzipped), and its values are not more than ``limit`` (``replay.MAX_NODES``)."""
    bound = replay.MAX_BYTES
    try:
        with open(path, 'rb') as handle:
            data = handle.read(bound + 1)
        if replay.is_gzipped(data):
            data = zlib.decompressobj(zlib.MAX_WBITS | 16).decompress(data, bound + 1)
        if len(data) > bound:
            raise replay.ReplayError('the old file holds more than %d bytes' % bound)
        data = PlainDataOnly(io.BytesIO(data)).load()
    except replay.ReplayError:
        raise
    except Exception as e:                        # a damaged file fails in many ways
        raise replay.ReplayError('the old file could not be read (%s: %s)' % (type(e).__name__, e))
    if not replay.valid_replay_snapshots(data):
        raise replay.ReplayError('the old file is no replay (expected a non-empty list of snapshot dicts with a '
                                 '"state" key)')
    messages = [replay.line_of(snap) for snap in data]
    try:
        replay.count_nodes(messages, limit)
    except ValueError as e:                        # a pickle may say "the same list" a thousand times
        raise replay.ReplayError(str(e))
    return messages


def convert(old, new=None, seat=None, force=False):
    """Write the replay of the old file ``old`` as ``new`` (a name ending in ``.pbr`` or ``.pbr.gz``): ``(the header,
    how many messages)``.  The new file is beside the old one by default, ``.pbr.gz``."""
    new = new or os.path.splitext(old)[0] + replay.SAVE_SUFFIX
    if os.path.abspath(new) == os.path.abspath(old):
        raise replay.ReplayError('the new file would be the old one: give another name')
    if os.path.exists(new) and not force:
        raise replay.ReplayError('%s is there already (a file is never overwritten without --force)' % new)
    messages = read_old(old)
    return replay.write(new, messages, seat, 'converted from %s' % os.path.basename(old)), len(messages)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Convert a replay of the old format (a pickle) into the new one.')
    parser.add_argument('old', help='the replay of the old format (.pkl)')
    parser.add_argument('new', nargs='?', help='the new file (.pbr or .pbr.gz; default: beside the old one, .pbr.gz)')
    parser.add_argument('--seat', default=None, help='the name of the seat whose replay it is (the header says it)')
    parser.add_argument('--force', action='store_true', help='overwrite the new file if it is there')
    args = parser.parse_args(argv)
    new = args.new or os.path.splitext(args.old)[0] + replay.SAVE_SUFFIX
    try:
        header, count = convert(args.old, new, args.seat, args.force)
    except replay.ReplayError as e:
        print('not converted: %s' % (e,), file=sys.stderr)
        return 1
    print('%s: %d bytes (a pickle) -> %s: %d bytes, %d messages' % (
        args.old, os.path.getsize(args.old), new, os.path.getsize(new), count))
    for key in ('format', 'version', 'seat', 'program', 'messages'):
        print('  %s: %s' % (key, header[key]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
