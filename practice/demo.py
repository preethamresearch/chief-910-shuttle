#!/usr/bin/env python3
"""Walk through the four practice parts. Python 3.9+, standard library only.

    python demo.py                 # all four, pilot data
    python demo.py --part 02
    python demo.py --size 10000

Every action is simulated. Nothing is sent, nobody is contacted, no sign is
printed and no notification is produced; part 04 schedules in integer
milliseconds rather than waiting.
"""

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Parent first, then this folder, so this folder ends up at index 0.
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from chief.console import plain, setup                        # noqa: E402
from parts import load, read                                 # noqa: E402
from parts import context as ctx_part                         # noqa: E402
from parts import memory as mem_part                          # noqa: E402
from parts import people as ppl_part                          # noqa: E402
from parts import rush as rush_part                           # noqa: E402

BAR = "─" * 70
RICH = setup()


def say(text=""):
    print(plain(text, RICH))


def scene(number, title, detail=""):
    say("")
    say(BAR)
    say("%s · %s" % (number, title))
    if detail:
        say("     %s" % detail)
    say(BAR)


def find(folder, table, **want):
    for row in read(folder, table):
        if all(row.get(key) == value for key, value in want.items()):
            yield row


# ------------------------------------------------------------- 01 people


def part_people(folder):
    scene("01", "Who should Dev contact?",
          "Dev needs the Priya Rao who manages boarding on R017.")
    built = ppl_part.index({"directory": list(read(folder, "directory"))})
    counts = ppl_part.shape(built)
    say("  Directory for %s: %d rows" % (counts["org"], counts["rows"]))
    say("    %d members, of which %d active and %d deactivated"
        % (counts["members"], counts["active_members"],
           counts["deactivated_members"]))
    say("    %d invitations and %d orphans — neither is a member"
        % (counts["invites"], counts["orphans"]))
    say("    %d rows belong to another operator" % counts["elsewhere"])

    say("")
    say("  Five rows answer to the name “Priya Rao”:")
    for row in find(folder, "directory"):
        if (row["name"] or "").strip().casefold() != "priya rao":
            continue
        verdict = (
            "another operator" if row["org"] != "TW"
            else "invitation, never accepted" if row["state"] == "invite"
            else "orphaned row" if row["state"] == "orphan"
            else "deactivated" if not row["active"]
            else "active %s" % row["role"]
        )
        say("    %-7s %-6s %-12s %s" % (row["id"], row["org"], row["role"], verdict))

    say("")
    say("  What Dev gets back, depending on how he asks:")
    for row in read(folder, "people_queries"):
        if row["route"] != "R017":
            continue
        found = ppl_part.answer(built, row)
        asked = "role=%s" % (row["role"] or "any")
        say("    %-11s %-9s -> %-6s %s"
            % ('"%s"' % row["name"], asked, found["action"], found["user"] or "—"))
    say("")
    say("  Only the exact name plus the stated role picks one person. A")
    say("  partial name selects nobody, and two matches ask rather than guess.")


# ------------------------------------------------------------- 02 memory


def part_memory(folder):
    scene("02", "What should Chief remember?",
          "Mira deletes a reminder at 08:54, then asks about 08:43.")
    built = load(folder, "memory")
    say("  %-20s %-6s %-7s %-5s %s" % ("question", "asked", "as of", "gate", "note"))
    for row in read(folder, "memory_queries"):
        if row["route"] != "R017" or row["viewer"] != "U00803":
            continue
        found = mem_part.trace(built, row)
        say("  %-20s %-6s %-7s %-5s %s"
            % (row["q"], row["at"], row["as_of"] or "—",
               found["gate"], found["note"] or "—"))
        say("      sources %s%s"
            % (", ".join(found["sources"]) or "none",
               "   (historical)" if found["historical"] else ""))
    say("")
    say("  Two clocks, kept apart. The gate comes from plan time, so asking")
    say("  at 08:58 about 08:43 correctly shows Gate 4 again. The note is")
    say("  governed by request time, so once it is deleted it stays deleted —")
    say("  reaching back in time is not a way round a deletion. The withheld")
    say("  text appears nowhere above, not even as a reason.")


# ------------------------------------------------------------ 03 context


def part_context(folder):
    scene("03", "Can Dev print the new sign?",
          "Two independent records must name the same gate.")
    built = load(folder, "context")
    blocks = {row["id"]: row for row in read(folder, "blocks")}

    shown = 0
    for row in read(folder, "context_queries"):
        found = ctx_part._resolve(built, row)
        if found["action"] != "print":
            continue
        say("  %s · %s" % (row["route"], row["q"]))
        for label, part in (("sheet", found["sheet"]), ("marshal", found["board"])):
            say("    %-8s %s  rev %-3s Gate %-3s %s units"
                % (label, part["id"], part["rev"], part["gate"], part["cost"]))
        say("    -> PRINT Gate %s" % found["gate"])
        say("       guides packed: %s"
            % ", ".join("%s (%s, %d)" % (one["topic"], one["id"], one["cost"])
                        for one in found["extras"]))
        say("       %d of %d units spent" % (found["spent"], found["budget"]))
        say("    set aside: %s"
            % "; ".join("%d %s" % (one["count"], one["why"])
                        for one in found["ignored"]))
        shown += 1
        break

    for row in read(folder, "context_queries"):
        found = ctx_part._resolve(built, row)
        if found["action"] != "hold":
            continue
        say("")
        say("  %s · %s" % (row["route"], row["q"]))
        for label, part in (("sheet", found["sheet"]), ("marshal", found["board"])):
            say("    %-8s %s" % (label, "%s  rev %s  Gate %s"
                                 % (part["id"], part["rev"], part["gate"])
                                 if part else "nothing readable"))
        say("    -> HOLD — %s" % found["reason"])
        say("       Dev waits. The record that does exist is still cited, so")
        say("       he knows which half is missing.")
        shown += 1
        break

    if shown < 2:
        say("")
        say("  (Every route at this size resolves the same way; run the other")
        say("   size to see both outcomes.)")


# --------------------------------------------------------------- 04 rush


def part_rush(folder):
    scene("04", "Can everyone get the update in time?",
          "24 workers, 120 s for anyone who opened the app, 300 s for all.")
    built = load(folder, "rush")
    bound = rush_part.ceiling(built)
    got = rush_part.plan(built)

    say("  %d briefs due, %d of them to people who opened the app"
        % (got["jobs"], got["opens"]))
    say("  %d jobs fail once and retry after a 2 s backoff" % got["failures"])
    say("")
    say("  The capacity arithmetic")
    say("    %-34s %9d ms   worker time available"
        % ("%d workers x %d ms" % (got["workers"], rush_part.DEADLINE_MS),
           bound["capacity_ms"]))
    say("    %-34s %9d ms   buys nothing"
        % ("%d failures x %d ms" % (bound["failures"], rush_part.FAILURE_MS),
           bound["failures"] * rush_part.FAILURE_MS))
    say("    %-34s %9d ms   floor, everyone gets something"
        % ("%d briefs x %d ms basic" % (got["jobs"], rush_part.BASIC_MS),
           got["jobs"] * rush_part.BASIC_MS))
    say("    %-34s %9d ms   left to spend on upgrades"
        % ("what remains", bound["capacity_ms"] - bound["floor_ms"]))
    say("    %-34s %9d      full briefs affordable"
        % ("divided by %d ms per upgrade" % (rush_part.FULL_MS - rush_part.BASIC_MS),
           bound["max_full"]))
    say("")
    say("  This schedule")
    say("    %d full of %d (%.1f%%), against a ceiling of %d"
        % (got["full"], got["jobs"], 100 * got["full"] / got["jobs"],
           bound["max_full"]))
    say("    p95 %d ms, last delivery %d ms" % (got["p95_ms"], got["last_ms"]))
    say("    %d open users late, %d deliveries past %d ms"
        % (got["open_late"], got["over_deadline"], rush_part.DEADLINE_MS))
    say("    workers busy %d of %d ms (%.1f%%)"
        % (got["busy_ms"], got["capacity_ms"],
           100 * got["busy_ms"] / got["capacity_ms"]))

    # Prefer someone whose brief actually carries a gate, so the failed
    # attempt's null is visibly different from the delivery's number.
    picked = next(
        (user for user, job in sorted(built["jobs"].items())
         if job["fail_first"] and user in built["opens"]
         and job["gate"] is not None),
        next((user for user, job in sorted(built["jobs"].items())
              if job["fail_first"]), None))
    if picked:
        say("")
        say("  %s opened the app and fails first — start to finish" % picked)
        rows = sorted((row for row in got["rows"] if row["user"] == picked),
                      key=lambda row: row["start_ms"])
        for index, row in enumerate(rows):
            span = (rush_part.FAILURE_MS if index == 0 else
                    rush_part.FULL_MS if row["mode"] == "full"
                    else rush_part.BASIC_MS)
            say("    worker %-2d  %6d-%-6d ms  %-5s gate %-4s %s"
                % (row["worker"], row["start_ms"], row["start_ms"] + span,
                   row["mode"], row["gate"] if row["gate"] is not None else "none",
                   "failed, delivers nothing"
                   if index == 0 else "delivered, exactly once"))
        gap = rows[1]["start_ms"] - (rows[0]["start_ms"] + rush_part.FAILURE_MS)
        say("    %d ms between them, against a %d ms minimum backoff."
            % (gap, rush_part.BACKOFF_MS))
        say("    The extra is queueing, not waiting: retries are deliberately")
        say("    served last within their group so no worker idles on one, and")
        say("    the worker was free throughout.")

    say("")
    small = rush_part.plan(built, workers=20)
    say("  The live change · 20 workers instead of 24")
    say("    %d full (%.1f%%) against a ceiling of %d — %d fewer full briefs"
        % (small["full"], 100 * small["full"] / small["jobs"],
           rush_part.ceiling(built, workers=20)["max_full"],
           got["full"] - small["full"]))
    say("    both deadlines still met: %d open late, %d past %d ms"
        % (small["open_late"], small["over_deadline"], rush_part.DEADLINE_MS))
    if got["full"] == small["full"]:
        say("    No difference at this size — there is far more worker time")
        say("    than work. Run --size 10000 to see the trade-off bite.")
    else:
        say("    Losing a sixth of the fleet costs depth of service, not")
        say("    coverage. Everyone is still reached; fewer get the long")
        say("    version. The open-app users keep their 120-second full brief,")
        say("    which is the promise worth protecting first.")


PARTS = {"01": part_people, "02": part_memory, "03": part_context, "04": part_rush}


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--part", choices=sorted(PARTS), action="append")
    cli.add_argument("--size", choices=["1000", "10000"], default="1000")
    cli.add_argument("--data", type=Path)
    args = cli.parse_args()

    folder = args.data or HERE / "data" / args.size
    say("Chief · practice parts · %s" % folder)
    for number in (args.part or sorted(PARTS)):
        PARTS[number](folder)
    say("")
    say(BAR)


if __name__ == "__main__":
    main()
