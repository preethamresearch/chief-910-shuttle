#!/usr/bin/env python3
"""Terminal walkthrough of the 9:10 shuttle. Python 3.9+, standard library only.

    python demo.py                       # the whole story, pilot data
    python demo.py --size 10000          # Mira and Robin side by side
    python demo.py --login someone@... --at 2026-12-14T09:00+05:30

Six scenes, each one answered by the same engine that writes the graded
output. Nothing is sent and no reminder is created; every action is
simulated against the local files.
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from chief import prepare                                      # noqa: E402
from chief.console import plain, setup                          # noqa: E402
from chief.engine import decide                                 # noqa: E402
from chief.explain import brief                                 # noqa: E402
from chief.store import Store, read                            # noqa: E402
from chief.timeline import instant                             # noqa: E402

CLOCKS = ["2026-12-14T08:43+05:30", "2026-12-14T08:52+05:30",
          "2026-12-14T08:53+05:30", "2026-12-14T08:54+05:30",
          "2026-12-14T09:00+05:30", "2026-12-14T09:03+05:30"]

AT_GATE_4 = "I’m at Gate 4. Where should I go?"

BAR = "─" * 68
MARK = {"board": "✓", "hold": "…", "cancelled": "✕", "unknown": "?"}

RICH = setup()


def say(text=""):
    print(plain(text, RICH))


def ask(store, login, when, text=AT_GATE_4, org="TW"):
    question = {"id": "demo", "org": org, "login": login,
                "now": instant(when), "text": text}
    groups, trace = decide(store, question)
    return groups, brief(store, question, groups, trace)


def show(store, login, when, text=AT_GATE_4, raw=False):
    groups, told = ask(store, login, when, text)
    say("  %s %s" % (MARK.get(told["status"], "?"), told["headline"]))
    for line in told["lines"]:
        say("     %s" % line)
    if told["note"]:
        say("     your note: %s  [%s]" % (told["note"]["text"], told["note"]["id"]))
    for item in told["evidence"]:
        say("     · %-8s %s  [%s]" % (item["kind"], item["proves"], item["id"]))
    for item in told["ignored"]:
        say("     ✕ %d %s — %s" % (item["count"], item["what"], item["why"]))
    if raw:
        say("     %s" % json.dumps(groups, ensure_ascii=False))
    return groups, told


def scene(number, title, detail=""):
    say("\n%s\nScene %d · %s" % (BAR, number, title))
    if detail:
        say("           %s" % detail)
    say(BAR)


def find(store, questions, want, route=None, at="2026-12-14T09:00+05:30"):
    """A login from the question file, by address or by name and route."""
    for question in questions:
        if question["login"].lower() == want.lower():
            return question["login"]
    for question in questions:
        if question["at"] != at:
            continue
        groups, _ = decide(store, prepare(question))
        if not groups["identity"]:
            continue
        name = store.names.get((question["org"], groups["identity"]["staff"]))
        if name != want:
            continue
        if route and (groups["decision"] or {}).get("route") != route:
            continue
        return question["login"]
    return None


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--size", choices=["1000", "10000"], default="1000")
    cli.add_argument("--data", type=Path)
    cli.add_argument("--login", help="answer one rider and stop")
    cli.add_argument("--at", default="2026-12-14T09:00+05:30")
    cli.add_argument("--raw", action="store_true", help="print the graded JSON too")
    args = cli.parse_args()

    folder = args.data or HERE / "data" / args.size / "shuttle"
    store = Store.load(folder)
    questions = list(read(folder, "questions"))
    say("Chief · %s" % folder)
    say("  " + "  ".join("%s %d" % item for item in store.counts.items()))

    if args.login:
        scene(1, "One rider, one minute", "%s at %s" % (args.login, args.at))
        show(store, args.login, args.at, raw=True)
        return

    mira = find(store, questions, "mira.sen@tamarind.example")
    if not mira:
        mira = find(store, questions, "Mira Sen", route="R017")

    # ---------------------------------------------------------- the story
    scene(1, "8:43 · the gate on her email",
          "Her inbox says Gate 4, and at this minute the records agree.")
    show(store, mira, CLOCKS[0], raw=args.raw)

    scene(2, "8:52 · the sheet moves, nobody has confirmed",
          "One minute of honest uncertainty. This is the whole challenge.")
    show(store, mira, CLOCKS[1], raw=args.raw)

    scene(3, "8:53 · the boarding staff catch up",
          "Two independent records now name the same gate.")
    show(store, mira, CLOCKS[2], raw=args.raw)

    scene(4, "8:54 · “forget my note”",
          "Same gate, same proof. The personal note is simply gone.")
    show(store, mira, CLOCKS[3], raw=args.raw)

    # -------------------------------------------------- two riders, 9:00
    robin = find(store, questions, "robin.kaur.f8a80e2@tamarind.example") \
        or find(store, questions, "Robin Kaur", route="R070")
    scene(5, "9:00 · “the bus has moved!”",
          "Same shout, same gate, two routes, opposite advice.")
    if mira:
        say("  Mira")
        show(store, mira, CLOCKS[4], raw=args.raw)
    if robin:
        say("\n  Robin")
        show(store, robin, CLOCKS[4], raw=args.raw)
    else:
        say("  Robin on R070 is only in the 10,000-person rollout.")

    # ------------------------------------------------------- the wrong Mira
    scene(6, "The tempting mistake",
          "Other people answer to this name. Only the login decides.")
    others = []
    for (org, staffkey), name in store.names.items():
        if name == "Mira Sen" and store.is_active(org, staffkey) and org == "TW":
            others.append(staffkey)
    say("  %d active employees in TW are called Mira Sen." % len(others))
    say("  Chief never matches on a name, a filename, a subject line or a")
    say("  quoted reply. It matches the trusted login against the address")
    say("  records live at that exact minute, and reports nothing if two")
    say("  of them qualify.")

    groups, _ = ask(store, mira, CLOCKS[4])
    say("\n  This rider resolved to %s via alias row %s."
          % (groups["identity"]["staff"], groups["identity"]["alias"]))
    say("  The boarding pass was addressed to %s, which was hers when it"
          % _addressed(store, groups))
    say("  was sent. A later email to the same mailbox, after it changed")
    say("  hands, would belong to someone else.")
    say("\n%s" % BAR)


def _addressed(store, groups):
    row = store.alias_by_id.get((groups.get("passage") or {}).get("alias"))
    return row["email"] if row else "her work address"


if __name__ == "__main__":
    main()
