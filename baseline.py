#!/usr/bin/env python3
"""The obvious implementation, kept honest as a comparison.

Same four rules, no indexes: every question scans every table from the top.
This is what the challenge looks like before you think about it, and it is
the number the indexed engine has to beat.  It is also a second opinion —
``--agree`` checks that the fast path and the slow path give identical
answers, which is a cheaper correctness signal than reading both twice.

    python baseline.py data/1000/shuttle -o baseline.jsonl
    python baseline.py data/10000/shuttle --sample 200
    python baseline.py data/1000/shuttle --agree
"""

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from chief.console import setup                          # noqa: E402
from chief.store import PASS_LINE, TICKETS, read         # noqa: E402
from chief.timeline import instant, service_day          # noqa: E402

GROUPS = ("identity", "passage", "decision", "note")


def answer(tables, question):
    org = question["org"]
    now = instant(question["at"])
    login = question["login"].lower()
    day = service_day(now)

    # 1 identity --------------------------------------------------------
    live = [
        row for row in tables["aliases"]
        if row["org"] == org and row["email"].lower() == login
        and _covers(row.get("start"), row.get("end"), now)
        and _active(tables, org, row["staff"])
    ]
    if len(live) != 1:
        return {name: None for name in GROUPS}
    me = live[0]
    out = {"identity": {"staff": me["staff"], "alias": me["id"]},
           "passage": None, "decision": None, "note": None}

    # Every address this person has ever held, so the mail scan below can
    # skip the overwhelming majority of the inbox on a string compare.
    mine = {
        row["email"].lower() for row in tables["aliases"]
        if row["org"] == org and row["staff"] == me["staff"]
    }

    # 2 passage ---------------------------------------------------------
    # Cheap tests first, then resolve ownership only for the few messages
    # that survive them.  Resolving every message against every address
    # row is the one shortcut this baseline will not take, because it
    # would be slower than anybody would actually ship.
    candidates = []
    for mail in tables["mail"]:
        if mail["org"] != org or mail["to"].lower() not in mine:
            continue
        if (mail.get("sender") or "").lower() != TICKETS:
            continue
        sent, got = instant(mail["sent"]), instant(mail["received"])
        if sent is None or got is None or sent > now or got > now:
            continue
        found = PASS_LINE.match((mail.get("body") or "").split("\n", 1)[0].strip())
        if not found or found.group(3) != day:
            continue
        candidates.append((mail, sent, found))

    candidates.sort(key=lambda c: (int(c[2].group(1)), c[1], c[0]["id"]), reverse=True)
    best = None
    for mail, sent, found in candidates:
        owners = [
            row for row in tables["aliases"]
            if row["org"] == org and row["email"].lower() == mail["to"].lower()
            and _covers(row.get("start"), row.get("end"), sent)
        ]
        if len(owners) != 1 or owners[0]["staff"] != me["staff"]:
            continue
        best = (mail, owners[0], found.group(2))
        break
    if best is None:
        return out
    mail, owner, trip = best
    out["passage"] = {"mail": mail["id"], "alias": owner["id"], "trip": trip}
    if trip is None:
        return out

    # 3 decision --------------------------------------------------------
    sheet = _top(tables["dispatch"], org, trip, day, now, "sheet", "approved")
    marshal = _top(tables["dispatch"], org, trip, day, now, "marshal", "confirmed")
    if sheet is not None:
        agreed = marshal is not None and marshal["gate"] == sheet["gate"]
        out["decision"] = {
            "route": sheet["route"],
            "gate": sheet["gate"] if agreed else None,
            "sheet": sheet["id"],
            "marshal": marshal["id"] if marshal else None,
        }

    # 4 note ------------------------------------------------------------
    mine = [
        row for row in tables["notes"]
        if row["org"] == org and row["owner"] == me["staff"]
        and _covers(row.get("start"), row.get("forgot"), now)
    ]
    if mine:
        pick = max(mine, key=lambda n: (instant(n.get("start")) or 0, n["id"]))
        out["note"] = {"source": pick["id"], "text": pick["text"]}
    return out


def _covers(start, end, now):
    begins, ends = instant(start), instant(end)
    return (begins is None or begins <= now) and (ends is None or now < ends)


def _active(tables, org, staff):
    for row in tables["staff"]:
        if row["org"] == org and row["staff"] == staff:
            return bool(row.get("active"))
    return False


def _top(rows, org, trip, day, now, kind, status):
    best = None
    for row in rows:
        if (row["org"], row["trip"], row["day"]) != (org, trip, day):
            continue
        if row["kind"] != kind or row["status"] != status:
            continue
        at, closes = instant(row.get("at")), instant(row.get("access_ends"))
        if at is None or at > now or (closes is not None and now >= closes):
            continue
        rank = (row["revision"] or 0, at, row["id"])
        if best is None or rank > best[0]:
            best = (rank, row)
    return best[1] if best else None


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("folder", type=Path)
    cli.add_argument("-o", "--out", type=Path)
    cli.add_argument("--sample", type=int, help="answer only the first N questions")
    cli.add_argument("--agree", action="store_true",
                     help="compare against the indexed engine instead of writing")
    args = cli.parse_args()
    setup()

    began = time.perf_counter()
    tables = {name: list(read(args.folder, name))
              for name in ("staff", "aliases", "mail", "dispatch", "notes")}
    questions = list(read(args.folder, "questions"))
    if args.sample:
        questions = questions[:args.sample]
    loaded = time.perf_counter()

    if args.agree:
        return _agree(args.folder, tables, questions, began)

    handle = args.out.open("w", encoding="utf-8", newline="\n") if args.out else sys.stdout
    try:
        for question in questions:
            row = answer(tables, question)
            handle.write(json.dumps(dict(row, q=question["id"]),
                                    allow_nan=False, ensure_ascii=False) + "\n")
    finally:
        if args.out:
            handle.close()
    done = time.perf_counter()
    print("baseline: load %.2fs, answer %d questions in %.2fs, total %.2fs"
          % (loaded - began, len(questions), done - loaded, done - began),
          file=sys.stderr)


def _agree(folder, tables, questions, began):
    from chief import prepare
    from chief.engine import decide
    from chief.store import Store

    store = Store.load(folder)
    differ = 0
    for question in questions:
        slow = answer(tables, question)
        fast, _ = decide(store, prepare(question))
        if {name: slow[name] for name in GROUPS} != {name: fast[name] for name in GROUPS}:
            differ += 1
            if differ <= 5:
                print("differs on %s" % question["id"])
                print("  baseline %s" % json.dumps(slow, ensure_ascii=False))
                print("  indexed  %s" % json.dumps(fast, ensure_ascii=False))
    print("%d of %d questions differ (%.2fs)"
          % (differ, len(questions), time.perf_counter() - began))
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main() or 0)
