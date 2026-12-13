#!/usr/bin/env python3
"""Answer one practice track. Python 3.9+, standard library only.

    python solve.py people  data/1000  -o people-1000.jsonl
    python solve.py memory  data/10000 -o memory-10000.jsonl
    python solve.py context data/1000  -o context-1000.jsonl
    python solve.py rush    data/10000 -o rush-10000.jsonl

The folder is read as given, so a judge can point this at a fresh dataset
with the same schema without touching the code. Nothing is sent and no
notification is produced; track 04 simulates its schedule in integer
milliseconds rather than waiting.
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Parent first, then this folder, so that after both inserts this
# folder sits at index 0. Mira/ has its own solve.py and check.py and
# they must not shadow the practice ones.
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from chief.console import setup          # noqa: E402
from parts import TRACKS, rows           # noqa: E402


def write(folder, track, out, warn=None):
    if warn is None:
        def warn(text):
            print("warning: " + text, file=sys.stderr)
    count = 0
    for row in rows(folder, track, warn=warn):
        out.write(json.dumps(row, allow_nan=False, ensure_ascii=False) + "\n")
        count += 1
    return count


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("track", choices=sorted(TRACKS))
    cli.add_argument("folder", type=Path, help="a practice data directory")
    cli.add_argument("-o", "--out", type=Path, help="write here instead of stdout")
    cli.add_argument("-q", "--quiet", action="store_true")
    args = cli.parse_args()
    setup()

    if args.out:
        with args.out.open("w", encoding="utf-8", newline="\n") as handle:
            count = write(args.folder, args.track, handle)
    else:
        count = write(args.folder, args.track, sys.stdout)
    if not args.quiet:
        print("%s: %d rows" % (args.track, count), file=sys.stderr)


if __name__ == "__main__":
    main()
