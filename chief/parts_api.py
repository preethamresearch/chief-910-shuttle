"""The four parts of the story, shaped for the demo screen.

The practice folder already solves these and is graded by its own checker.
This module does not re-solve anything: it calls the same functions and
adds only what a viewer needs to see *why* each answer is what it is —
which rows were in the running, and which were set aside.

Loaded lazily, so the shuttle app starts even when the practice data is
absent.
"""

import sys
from pathlib import Path

PRIYA = "priya rao"
STORY_ROUTE = "R017"


def _practice_root(shuttle_folder):
    """data/<size>/shuttle  ->  practice/data/<size>"""
    folder = Path(shuttle_folder).resolve()
    size = folder.parent.name
    return folder.parent.parent.parent / "practice" / "data" / size


class Parts:
    """One company size of the practice data, loaded once."""

    def __init__(self, shuttle_folder):
        self.root = _practice_root(shuttle_folder)
        self.ready = (self.root / "directory.jsonl").is_file()
        self._built = {}
        if self.ready:
            here = self.root.parent.parent          # .../practice
            if str(here) not in sys.path:
                sys.path.insert(0, str(here))

    def _parts(self):
        import parts as pack
        return pack

    def _ctx(self, track):
        if track not in self._built:
            self._built[track] = self._parts().load(self.root, track)
        return self._built[track]

    def rows(self, name):
        return list(self._parts().read(self.root, name))

    # ───────────────────────────── 01 people

    def people(self):
        """Who should Dev contact? Five rows answer to the same name."""
        from parts import people as track

        built = self._ctx("people")
        everyone = self.rows("directory")
        named = [row for row in everyone
                 if (row["name"] or "").strip().casefold() == PRIYA]

        def verdict(row):
            if row["org"] != "TW":
                return ("another operator", False)
            if row["state"] == "invite":
                return ("invitation, never accepted", False)
            if row["state"] == "orphan":
                return ("orphaned row, no user behind it", False)
            if not row["active"]:
                return ("deactivated account", False)
            if row["route"] != STORY_ROUTE:
                return ("active, but on %s" % row["route"], False)
            return ("active %s on %s" % (row["role"], row["route"]), True)

        candidates = []
        for row in sorted(named, key=lambda r: (r["org"], r["id"])):
            why, usable = verdict(row)
            candidates.append({
                "id": row["id"], "org": row["org"], "route": row["route"],
                "role": row["role"], "state": row["state"],
                "active": row["active"], "why": why, "usable": usable,
            })

        asks = []
        for query in self.rows("people_queries"):
            if query["route"] != STORY_ROUTE:
                continue
            found = track.answer(built, query)
            asks.append({
                "q": query["q"], "asked": query["name"],
                "role": query["role"], "caller": query["caller"],
                "action": found["action"], "user": found["user"],
                "reads": {
                    "match": "exactly one person qualified",
                    "ask": "more than one qualified — Chief asks rather than guesses",
                    "none": "nobody qualified",
                }[found["action"]],
            })

        shape = track.shape(built)
        return {"candidates": candidates, "asks": asks, "shape": shape,
                "route": STORY_ROUTE}

    # ───────────────────────────── 02 memory

    def memory(self):
        """Two clocks: what the plan said, and what may be shown now."""
        from parts import memory as track

        built = self._ctx("memory")
        rows = []
        for query in self.rows("memory_queries"):
            if query["route"] != STORY_ROUTE:
                continue
            found = track.trace(built, query)
            rows.append({
                "q": query["q"], "viewer": query["viewer"],
                "at": query["at"], "as_of": query["as_of"],
                "historical": found["historical"],
                "gate": found["gate"], "note": found["note"],
                "sources": found["sources"], "withheld": found["withheld"],
            })
        rows.sort(key=lambda row: (row["at"], row["as_of"] or ""))

        gates = [
            {"id": row["id"], "value": row["value"],
             "start": row["start"], "end": row["end"]}
            for row in self.rows("facts")
            if row["org"] == "TW" and row["route"] == STORY_ROUTE
            and row["field"] == "gate"
        ]
        gates.sort(key=lambda row: row["start"] or "")
        return {"rows": rows[:12], "gates": gates, "route": STORY_ROUTE}

    # ───────────────────────────── 03 context

    def context(self):
        """Two independent records must agree before a sign is printed."""
        from parts import context as track

        built = self._ctx("context")
        blocks = {row["id"]: row for row in self.rows("blocks")}

        out = []
        for query in self.rows("context_queries"):
            found = track._resolve(built, query)
            if query["route"] != STORY_ROUTE and len(out) >= 2:
                continue
            out.append({
                "q": query["q"], "route": query["route"],
                "action": found["action"], "gate": found["gate"],
                "reason": found["reason"],
                "budget": found["budget"], "spent": found["spent"],
                "sheet": _block(found["sheet"]),
                "board": _block(found["board"]),
                "extras": [_block(one) for one in found["extras"]],
                "ignored": found["ignored"],
            })
            if query["route"] == STORY_ROUTE:
                out.insert(0, out.pop())
        return {"cases": out[:3], "route": STORY_ROUTE,
                "blocks_total": len(blocks)}

    # ───────────────────────────── 04 rush

    def rush(self, workers=24):
        """9,800 briefings, 24 workers, two deadlines."""
        from parts import rush as track

        built = self._ctx("rush")
        plan = track.plan(built, workers=workers)
        bound = track.ceiling(built, workers=workers)

        # A readable slice of the schedule: the first few workers, early on.
        jobs = built["jobs"]
        seen = {}
        lanes = {}
        for row in plan["rows"]:
            seen[row["user"]] = seen.get(row["user"], 0) + 1
            failed = jobs[row["user"]]["fail_first"] and seen[row["user"]] == 1
            span = (track.FAILURE_MS if failed else
                    track.FULL_MS if row["mode"] == "full" else track.BASIC_MS)
            if row["worker"] >= 6 or row["start_ms"] > 26000:
                continue
            lanes.setdefault(row["worker"], []).append({
                "start": row["start_ms"], "span": span,
                "mode": row["mode"], "failed": failed,
                "open": row["user"] in built["opens"],
            })
        for lane in lanes.values():
            lane.sort(key=lambda one: one["start"])

        return {
            "workers": workers,
            "jobs": plan["jobs"], "opens": plan["opens"],
            "failures": plan["failures"],
            "full": plan["full"], "ceiling": bound["max_full"],
            "p95_ms": plan["p95_ms"], "last_ms": plan["last_ms"],
            "open_late": plan["open_late"], "over": plan["over_deadline"],
            "busy_ms": plan["busy_ms"], "capacity_ms": plan["capacity_ms"],
            "full_ms": track.FULL_MS, "basic_ms": track.BASIC_MS,
            "failure_ms": track.FAILURE_MS,
            "open_deadline": track.OPEN_DEADLINE_MS,
            "deadline": track.DEADLINE_MS,
            "lanes": [{"worker": key, "runs": value}
                      for key, value in sorted(lanes.items())],
        }


def _block(row):
    if row is None:
        return None
    return {"id": row["id"], "kind": row["kind"], "state": row["state"],
            "rev": row["rev"], "gate": row["gate"], "cost": row["cost"],
            "topic": row.get("topic"), "excerpt": row.get("excerpt")}
