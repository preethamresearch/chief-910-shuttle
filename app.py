#!/usr/bin/env python3
"""Run the Chief rider app locally. Python 3.9+, standard library only.

    python app.py                     # 1,000-person pilot
    python app.py --size 10000        # 10,000-person rollout
    python app.py --data path/to/shuttle

Opens a payments-app style interface on http://127.0.0.1:8710. Every answer
on screen comes from the same engine that writes the graded output, so the
app and the JSON Lines file can never disagree. Nothing is sent anywhere:
no mail, no orders, no reminders, no network calls out.
"""

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from chief.server import serve           # noqa: E402


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--size", choices=["1000", "10000"], default="1000")
    cli.add_argument("--data", type=Path, help="a shuttle folder, overriding --size")
    cli.add_argument("--port", type=int, default=8710)
    cli.add_argument("--host", default="127.0.0.1")
    args = cli.parse_args()

    folder = args.data or HERE / "data" / args.size / "shuttle"
    if not (folder / "questions.jsonl").is_file():
        cli.error("no questions.jsonl in %s" % folder)
    serve(folder, args.host, args.port)


if __name__ == "__main__":
    main()
