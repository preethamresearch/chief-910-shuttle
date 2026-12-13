#!/usr/bin/env python3
"""Reproduce the whole result in one command. Python 3.9+, standard library only.

    python verify.py                  # tests, both sizes, graded
    python verify.py --size 1000
    python verify.py --data path/to/shuttle -o answers.jsonl

Runs the test suite, answers every question at each size, grades the output
with the challenge's own ``check.py``, and confirms the two independent
implementations agree on a sample.  Exit code 0 means everything passed.

With ``--data`` it answers a folder the judges supply.  There is no
``checks.jsonl`` to grade against in that case, so it reports what it wrote
and verifies the output's shape instead.
"""

import argparse
import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from chief.console import plain, setup                    # noqa: E402
from chief.store import read                              # noqa: E402

RICH = setup()
GROUPS = ("identity", "passage", "decision", "note")
SAMPLE = 200


def say(text=""):
    print(plain(text, RICH))


def rule(title):
    say("")
    say("=" * 70)
    say(title)
    say("=" * 70)


def run_tests():
    rule("1 · tests")
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName("test_chief")
    result = unittest.TextTestRunner(verbosity=0, stream=sys.stdout).run(suite)
    say("%d tests, %d failures, %d errors"
        % (result.testsRun, len(result.failures), len(result.errors)))
    return result.wasSuccessful()


def solve(folder, out):
    import solve as entry

    began = time.perf_counter()
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        rows = entry.run(folder, handle)
    return rows, time.perf_counter() - began


def grade(size, folder, out):
    import check as grader

    say("")
    code = grader.check(folder, out)
    return code == 0


def agree(folder, sample):
    """Confirm the indexed engine and the index-free baseline still match."""
    import baseline as slow
    from chief import prepare
    from chief.engine import decide
    from chief.store import Store

    tables = {name: list(read(folder, name))
              for name in ("staff", "aliases", "mail", "dispatch", "notes")}
    questions = list(read(folder, "questions"))[:sample]
    store = Store.load(folder)
    differ = 0
    for question in questions:
        one = slow.answer(tables, question)
        two, _ = decide(store, prepare(question))
        if {k: one[k] for k in GROUPS} != {k: two[k] for k in GROUPS}:
            differ += 1
    say("  two implementations agree on %d of %d questions"
        % (len(questions) - differ, len(questions)))
    return differ == 0


def shape(out):
    """A supplied dataset has no fingerprints, so check the output's shape."""
    seen = set()
    rows = 0
    with out.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row.get("q"), str):
                say("  line %d has no string q" % number)
                return False
            if row["q"] in seen:
                say("  line %d repeats q %s" % (number, row["q"]))
                return False
            if set(row) != {"q", *GROUPS}:
                say("  line %d has fields %s" % (number, sorted(row)))
                return False
            seen.add(row["q"])
            rows += 1
    say("  %d rows, one per question, four groups each, no repeats" % rows)
    return rows > 0


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--size", choices=["1000", "10000"], action="append")
    cli.add_argument("--data", type=Path, help="answer a supplied folder instead")
    cli.add_argument("-o", "--out", type=Path, help="output file for --data")
    cli.add_argument("--skip-tests", action="store_true")
    args = cli.parse_args()

    say("Chief · verify  (python %s)" % sys.version.split()[0])
    passed = True

    if args.data:
        rule("answering a supplied folder")
        out = args.out or HERE / "answers.jsonl"
        rows, spent = solve(args.data, out)
        say("  %d questions answered in %.2f s -> %s" % (rows, spent, out))
        passed &= shape(out)
        say("")
        say("PASS" if passed else "FAILED")
        return 0 if passed else 1

    if not args.skip_tests:
        passed &= run_tests()

    step = 1
    for size in (args.size or ["1000", "10000"]):
        step += 1
        folder = HERE / "data" / size / "shuttle"
        name = "pilot" if size == "1000" else "rollout"
        out = HERE / ("%s.jsonl" % name)
        rule("%d · %s-person %s" % (step, size, name))
        if not (folder / "questions.jsonl").is_file():
            say("  no data at %s — skipped" % folder)
            continue
        rows, spent = solve(folder, out)
        say("  %d questions answered in %.2f s -> %s" % (rows, spent, out.name))
        passed &= grade(size, folder, out)
        passed &= agree(folder, SAMPLE)

    say("")
    say("=" * 70)
    say("PASS — every check above succeeded" if passed
        else "FAILED — see the output above")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
