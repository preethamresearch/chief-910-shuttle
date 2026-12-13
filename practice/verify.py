#!/usr/bin/env python3
"""Run all four practice parts at both sizes and grade them. Python 3.9+.

    python verify.py                     # everything
    python verify.py --track context
    python verify.py --size 1000
    python verify.py --data path/to/folder --track people -o out.jsonl

Writes one output file per track and size, grades each with this folder's
own ``check.py``, and runs the rush track a second time at 20 workers, which
is the live change the practice guide asks for. Exit code 0 means every
check passed.
"""

import argparse
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Parent first, then this folder, so that after both inserts this
# folder sits at index 0. Mira/ has its own solve.py and check.py and
# they must not shadow the practice ones.
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from chief.console import plain, setup                        # noqa: E402
from parts import TRACKS, load                                # noqa: E402
from parts.rush import ceiling, plan                          # noqa: E402
from solve import write                                       # noqa: E402

RICH = setup()


def say(text=""):
    print(plain(text, RICH))


def rule(title):
    say("")
    say("=" * 70)
    say(title)
    say("=" * 70)


def run_tests():
    rule("tests")
    result = unittest.TextTestRunner(verbosity=0, stream=sys.stdout).run(
        unittest.TestLoader().loadTestsFromName("test_parts"))
    say("%d tests, %d failures, %d errors"
        % (result.testsRun, len(result.failures), len(result.errors)))
    return result.wasSuccessful()


def grade(track, size, folder, out, workers=24):
    import check as grader

    say("")
    try:
        ok = (grader.schedule(folder, out, workers) if track == "rush"
              else grader.metrics_cases(folder, track, out))
    except (ValueError, KeyError, TypeError, OSError) as problem:
        say("  check failed: %s" % problem)
        return False
    say("  PASS" if ok else "  KEEP GOING")
    return ok


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--track", choices=sorted(TRACKS), action="append")
    cli.add_argument("--size", choices=["1000", "10000"], action="append")
    cli.add_argument("--data", type=Path, help="a supplied folder")
    cli.add_argument("-o", "--out", type=Path, help="output file for --data")
    cli.add_argument("--skip-tests", action="store_true")
    args = cli.parse_args()

    say("Practice parts · verify  (python %s)" % sys.version.split()[0])
    tracks = args.track or ["people", "memory", "context", "rush"]
    passed = True

    if args.data:
        if len(tracks) != 1:
            cli.error("--data needs exactly one --track")
        track = tracks[0]
        out = args.out or HERE / ("%s-supplied.jsonl" % track)
        rule("%s · %s · supplied folder" % (track, TRACKS[track]["title"]))
        with out.open("w", encoding="utf-8", newline="\n") as handle:
            count = write(args.data, track, handle)
        say("  %d rows -> %s" % (count, out))
        say("")
        say("No fingerprints in a supplied folder, so nothing is graded here.")
        return 0

    if not args.skip_tests:
        passed &= run_tests()

    for track in tracks:
        for size in (args.size or ["1000", "10000"]):
            folder = HERE / "data" / size
            out = HERE / ("%s-%s.jsonl" % (track, size))
            rule("%s · %s · %s people" % (track, TRACKS[track]["title"], size))
            if not (folder / "jobs.jsonl").is_file():
                say("  no data at %s — skipped" % folder)
                continue
            with out.open("w", encoding="utf-8", newline="\n") as handle:
                count = write(folder, track, handle)
            say("  %d rows -> %s" % (count, out.name))
            passed &= grade(track, size, folder, out)

            if track == "rush":
                built = load(folder, track)
                bound = ceiling(built)
                got = plan(built)
                say("  capacity ceiling %d full of %d; this schedule reaches %d"
                    % (bound["max_full"], got["jobs"], got["full"]))

                # The live change the guide asks for: four workers fewer.
                small = plan(built, workers=20)
                spare = HERE / ("rush-%s-workers20.jsonl" % size)
                with spare.open("w", encoding="utf-8", newline="\n") as handle:
                    import json
                    for row in small["rows"]:
                        handle.write(json.dumps(row) + "\n")
                say("")
                say("  live change · 20 workers -> %s" % spare.name)
                passed &= grade(track, size, folder, spare, workers=20)
                say("  ceiling at 20 workers %d full; this schedule reaches %d"
                    % (ceiling(built, workers=20)["max_full"], small["full"]))

    say("")
    say("=" * 70)
    say("PASS — every check above succeeded" if passed
        else "FAILED — see the output above")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
