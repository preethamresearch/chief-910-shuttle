#!/usr/bin/env python3
"""Answer every question in a data folder. Python 3.9+, standard library only.

    python solve.py data/1000/shuttle > pilot.jsonl
    python solve.py <any folder containing questions.jsonl> -o out.jsonl

The folder is read as given, so a judge can point this at a fresh dataset
with the same schema without touching the code.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from chief import prepare                      # noqa: E402
from chief.console import setup                 # noqa: E402
from chief.engine import decide                 # noqa: E402
from chief.store import Store, read            # noqa: E402

GROUPS = ("identity", "passage", "decision", "note")


def run(folder, out, progress=None):
    store = Store.load(folder)
    if progress:
        progress("loaded %s" % ", ".join(
            "%s %d" % (name, count) for name, count in store.counts.items()
        ))
        # Never silent: a dropped row is a row that could have changed an
        # answer, so say so even though the run continues.
        for table, reasons in sorted(store.dropped.items()):
            for field, count in sorted(reasons.items()):
                progress("dropped %d %s row(s) with no %s"
                         % (count, table, field))
    rows = 0
    for question in read(folder, "questions"):
        groups, _ = decide(store, prepare(question))
        line = {"q": question["id"]}
        line.update({name: groups[name] for name in GROUPS})
        out.write(json.dumps(line, allow_nan=False, ensure_ascii=False))
        out.write("\n")
        rows += 1
    if progress:
        progress("answered %d questions" % rows)
    return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("folder", type=Path, help="directory containing questions.jsonl")
    cli.add_argument("-o", "--out", type=Path, help="write here instead of stdout")
    cli.add_argument("-q", "--quiet", action="store_true", help="no progress on stderr")
    args = cli.parse_args()
    setup()

    say = None if args.quiet else (lambda text: print(text, file=sys.stderr))
    if args.out:
        with args.out.open("w", encoding="utf-8", newline="\n") as handle:
            run(args.folder, handle, say)
    else:
        run(args.folder, sys.stdout, say)


if __name__ == "__main__":
    main()
