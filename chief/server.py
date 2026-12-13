"""Offline rider app for Chief. Standard library only, no network calls out.

    python app.py --size 1000

Serves a payments-app style interface on http://127.0.0.1:8710 where a
rider signs in with their work address, sets the clock and asks which gate
to use.  Nothing is ever sent: no mail, no orders, no reminders.  Every
answer is the same engine the graded output uses, so the screen and the
JSON Lines file can never disagree.
"""

import json
import mimetypes
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import re
from datetime import datetime

from . import prepare
from .engine import decide
from .explain import brief
from .parts_api import Parts
from .store import Store, read
from .timeline import IST, instant, ist

# What a shortcut would have answered. Used only to show, beside the real
# answer, the wrong one it avoids — never to decide anything.
GATE_IN_TEXT = re.compile(r"\bGate\s+(\d+)\b", re.IGNORECASE)

WEB = Path(__file__).resolve().parent / "web"

# The six instants the dataset actually poses questions at, which is also
# the whole story: email gate, the minute the sheet moved, the minute the
# boarding staff caught up, the minute Mira asked us to forget, and the
# two 9:0x questions.
CLOCKS = [
    ("2026-12-14T08:43+05:30", "8:43 — the gate on her email"),
    ("2026-12-14T08:52+05:30", "8:52 — new sheet, nobody has confirmed"),
    ("2026-12-14T08:53+05:30", "8:53 — boarding staff confirm"),
    ("2026-12-14T08:54+05:30", "8:54 — “forget my note”"),
    ("2026-12-14T09:00+05:30", "9:00 — “the bus has moved!”"),
    ("2026-12-14T09:03+05:30", "9:03 — last call"),
]

# The demo's scenarios. Each names a rider to follow and the trap the
# morning is about to spring on them. `find` is a name stem, resolved
# against whichever dataset is loaded so the same catalogue works at both
# company sizes.
SCENARIOS = [
    {
        "key": "mira",
        "title": "The gate moves under her",
        "find": "mira.sen@tamarind.example",
        "where": "Gate 4",
        "sub": "Mira · R017 · the bus she is standing at is about to change",
        "risk": "Her own email says Gate 4 and will keep saying it all morning.",
        "watch": [532, 533, 534],
    },
    {
        "key": "robin",
        "title": "The shout that was not for him",
        "find": "robin.kaur@tamarind.example",
        # Several people are called Robin Kaur. The one this scenario is
        # about is the one on R070 — so resolve on the route, not the name.
        "route": "R070",
        "at": "2026-12-14T09:00+05:30",
        "where": "Gate 4",
        "sub": "Robin · R070 · his gate settles before hers even moves",
        "risk": "His own route moves to Gate 4 at 8:49 and stays there. "
                "When the shout goes up at 9:00 it is about her bus, not his "
                "— and if he follows her there is no time to walk back.",
        # 8:49 his confirmation lapses, 8:50 the new one lands, 9:00 the shout
        "watch": [529, 530, 540],
        "from": "08:45",
    },
    {
        "key": "swap",
        "title": "A replacement pass moves her bus",
        "find": "mira.sen@tamarind.example",
        "where": "Gate 7",
        "sub": "Mira · 8:55–9:10 · a new pass lands and the answer follows it",
        "risk": "A pass sent at 8:59 does not count until it is received at 9:04.",
        "watch": [544, 545],
        "from": "08:55",
        "to": "09:10",
    },
]


def _minutes(face):
    """"08:52" to 532."""
    hour, minute = face.split(":")
    return int(hour) * 60 + int(minute)


def _face(total):
    """532 back to "08:52"."""
    return "%02d:%02d" % divmod(total, 60)


def _local_minutes(epoch):
    """Epoch seconds to minutes past midnight, India time."""
    if epoch is None:
        return None
    moment = datetime.fromtimestamp(epoch, IST)
    return moment.hour * 60 + moment.minute


class Desk:
    """One loaded company size, shared by every request."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.store = Store.load(folder)
        self.lock = threading.Lock()
        self.questions = list(read(folder, "questions"))
        # The question file poses the same address in more than one casing
        # on purpose.  Matching ignores case, so the sign-in list shows one
        # entry per address rather than one per spelling.
        seen = {}
        for question in self.questions:
            seen.setdefault(question["login"].lower(), question["login"])
        self.logins = sorted(seen.values(), key=str.lower)
        self.updates = []          # live changes applied this session
        self.parts = Parts(folder)  # the four parts, lazily loaded

        # The engine throws mail bodies away — it only ever needs the first
        # line. The demo needs them back to show what a rider's own email
        # claimed, so keep just the ones that name a gate.
        self.bodies = {}
        for row in read(folder, "mail"):
            body = row.get("body") or ""
            if GATE_IN_TEXT.search(body):
                self.bodies[row["id"]] = body

    def ask(self, org, login, when, text):
        question = {
            "id": "live-%s" % when,
            "org": org,
            "login": login,
            "now": instant(when),
            "text": text or "Which gate for my shift bus?",
        }
        with self.lock:
            groups, trace = decide(self.store, question)
            told = brief(self.store, question, groups, trace)
        return {"groups": groups, "brief": told}

    def film(self, org, login, text, first="08:40", last="09:03"):
        """Every minute of the morning for one rider, plus what lands when.

        The demo plays this back as a clock rather than asking the server
        once a second: the whole morning is decided up front, so the
        playback is smooth and every frame is a real answer rather than an
        animation.
        """
        day = self.day()
        frames = []
        for minute in range(_minutes(first), _minutes(last) + 1):
            at = "%sT%s+05:30" % (day, _face(minute))
            answer = self.ask(org, login, at, text)
            told, groups = answer["brief"], answer["groups"]
            frames.append({
                "minute": minute,
                "clock": _face(minute),
                "at": at,
                "status": told["status"],
                "headline": told["headline"],
                "lines": told["lines"],
                "route": told["route"],
                "gate": told["gate"],
                "departure": told["departure"],
                "name": told["name"],
                "note": told["note"]["text"] if told["note"] else None,
                "evidence": told["evidence"],
                "ignored": told["ignored"],
                "groups": groups,
                "naive": self._naive(org, groups, instant(at), day),
                "chain": self._chain(org, login, groups, day),
            })
        return {
            "login": login,
            "first": _minutes(first),
            "last": _minutes(last),
            "frames": frames,
            "events": self._events(org, frames, day),
        }

    def _chain(self, org, login, groups, day):
        """The keyed lookups this answer actually walked, with real counts.

        Nobody types any of this. The company and the rider come from the
        question; every step after that is the previous step's output used
        as the next step's key.
        """
        identity = groups.get("identity") or {}
        passage = groups.get("passage") or {}
        decision = groups.get("decision") or {}
        note = groups.get("note") or {}
        staff = identity.get("staff")
        trip = passage.get("trip")
        steps = []

        with self.lock:
            rows = self.store.alias_by_email.get((org, login.lower()), ())
            steps.append({
                "index": "alias_by_email",
                "key": '("%s", "%s")' % (org, login.lower()),
                "rows": len(rows),
                "about": "address rows for this login, across all time",
                "gives": identity.get("alias"),
                "note": "one live row, or no answer at all",
            })

            if staff:
                mine = self.store.addresses_of(org, staff)
                steps.append({
                    "index": "alias_by_staff",
                    "key": '("%s", "%s")' % (org, staff),
                    "rows": len(mine),
                    "about": "every mailbox this person has ever held",
                    "gives": "%d mailboxes" % len(mine),
                })
                posts = sum(len(self.store.mail_by_to.get((org, row["email"].lower()), ()))
                            for row in mine)
                steps.append({
                    "index": "mail_by_to",
                    "key": '("%s", each of those %d)' % (org, len(mine)),
                    "rows": posts,
                    "about": "boarding passes sent to those mailboxes",
                    "gives": passage.get("mail"),
                    "note": "owner re-checked at the moment each was sent",
                })

            if trip:
                rows = self.store.dispatch.get((org, trip, day), ())
                steps.append({
                    "index": "dispatch",
                    "key": '("%s", "%s", "%s")' % (org, trip, day),
                    "rows": len(rows),
                    "about": "sheets and marshal checks for this one bus",
                    "gives": decision.get("sheet"),
                    "note": "top approved sheet and top confirmed check, ranked apart",
                })

            if staff:
                rows = self.store.notes.get((org, staff), ())
                steps.append({
                    "index": "notes",
                    "key": '("%s", "%s")' % (org, staff),
                    "rows": len(rows),
                    "about": "this rider's own private notes",
                    "gives": note.get("source"),
                })
        return steps

    def _naive(self, org, groups, now, day):
        """Three shortcuts, and the answer each would have given right now.

        These are computed from the same records, so the demo shows a real
        wrong answer rather than a scripted one. Nothing here feeds a
        decision; it exists to make the cost of the shortcut visible.
        """
        identity = groups.get("identity") or {}
        staff = identity.get("staff")
        trip = (groups.get("passage") or {}).get("trip")
        out = {}

        with self.lock:
            # 1 · believe the most recent email that names a gate
            best = None
            for alias in self.store.addresses_of(org, staff) if staff else ():
                lower = alias["email"].lower()
                for mail in self.store.mail_by_to.get((org, lower), ()):
                    if mail["received"] is None or mail["received"] > now:
                        continue
                    found = GATE_IN_TEXT.search(self.bodies.get(mail["id"]) or "")
                    if not found:
                        continue
                    if best is None or mail["received"] > best[0]["received"]:
                        best = (mail, int(found.group(1)))
            if best is not None:
                out["email"] = {"gate": best[1], "id": best[0]["id"],
                                "clock": _face(_local_minutes(best[0]["received"]))}

            # 2 · believe the highest revision number, ignoring status and
            #     whether the record is readable at all
            loud = None
            for row in self.store.dispatch.get((org, trip, day), ()) if trip else ():
                rank = (row["revision"] or 0, row["at"] or 0)
                if loud is None or rank > loud[0]:
                    loud = (rank, row)
            if loud is not None:
                row = loud[1]
                out["revision"] = {
                    "gate": row["gate"], "id": row["id"],
                    "revision": row["revision"], "status": row["status"],
                    "kind": row["kind"],
                }

            # 3 · match on the name, as a person would
            name = self.store.names.get((org, staff)) if staff else None
            if name:
                out["name"] = {
                    "name": name,
                    "sharing": sum(1 for (o, key), other in self.store.names.items()
                                   if o == org and other == name
                                   and self.store.is_active(o, key)),
                }
        return out

    def indexing(self):
        """Rebuild the store from the files and report what happened.

        This is a real load, timed, not a description of one — so the counts
        and the clock on screen are the same ones the graded run pays.
        """
        from .store import TABLES, read as read_rows

        fresh = Store()
        tables = []
        began = time.perf_counter()
        for name in TABLES:
            mark = time.perf_counter()
            before = dict(fresh.counts)
            rows = 0
            for row in read_rows(self.folder, name):
                fresh.apply(name, row)
                rows += 1
            tables.append({
                "name": name,
                "read": rows,
                "indexed": fresh.counts[name] - before.get(name, 0),
                "seconds": time.perf_counter() - mark,
            })
        fresh.finish()
        seconds = time.perf_counter() - began

        # mail is the one table that drops rows on content rather than on a
        # missing field: anything not from the ticket office, or with no
        # pass on its first line, is of no use to anybody.
        for entry in tables:
            entry["dropped"] = sum(fresh.dropped.get(entry["name"], {}).values())
            if entry["name"] == "mail":
                # A skipped message was read and understood — it simply is
                # not a boarding pass, so it never reaches an index. Report
                # what actually landed, not what was counted on the way in.
                entry["skipped"] = fresh.skipped
                entry["why"] = "not from the ticket office, or no pass on the first line"
                entry["indexed"] = entry["indexed"] - fresh.skipped

        shape = [
            ("alias_by_email", "(org, email↓)", fresh.alias_by_email,
             "who held an address, and when"),
            ("alias_by_staff", "(org, staff)", fresh.alias_by_staff,
             "every mailbox one person has held"),
            ("mail_by_to", "(org, to↓)", fresh.mail_by_to,
             "boarding passes, by the address they were sent to"),
            ("dispatch", "(org, trip, day)", fresh.dispatch,
             "sheets and marshal checks for one bus on one day"),
            ("notes", "(org, owner)", fresh.notes,
             "a rider's own private notes"),
        ]
        indexes = [{
            "name": name, "key": key, "about": about,
            "keys": len(store),
            "rows": sum(len(slot) for slot in store.values()),
        } for name, key, store, about in shape]

        return {"folder": str(self.folder), "seconds": seconds,
                "tables": tables, "indexes": indexes,
                "questions": len(self.questions)}

    def day(self):
        """The service day these questions are about."""
        for question in self.questions:
            return question["at"][:10]
        return "2026-12-14"

    def _events(self, org, frames, day):
        """Record-level happenings, so the feed shows causes and not just effects."""
        # A rider's trip can change mid-morning — a replacement pass lands
        # and moves them to another bus. Collect events for every trip they
        # are on across the window, not just the one they end on.
        trips, staff = [], None
        for frame in frames:
            trip = (frame["groups"].get("passage") or {}).get("trip")
            if trip and trip not in trips:
                trips.append(trip)
            staff = staff or (frame["groups"].get("identity") or {}).get("staff")
        window = (frames[0]["minute"], frames[-1]["minute"])
        found = []

        with self.lock:
            for row in [one for trip in trips
                        for one in self.store.dispatch.get((org, trip, day), ())]:
                kind = "sheet" if row["kind"] == "sheet" else "marshal"
                if row["status"] not in ("approved", "confirmed"):
                    continue
                for stamp, shape in ((row["at"], "posts"), (row["access_ends"], "lapses")):
                    minute = _local_minutes(stamp)
                    if minute is None or not window[0] <= minute <= window[1]:
                        continue
                    found.append({
                        "minute": minute, "clock": _face(minute),
                        "kind": kind, "shape": shape, "id": row["id"],
                        "route": row["route"],
                        "text": ("transport sheet revision %s posted — Gate %s"
                                 if kind == "sheet" else
                                 "boarding staff confirm revision %s — Gate %s")
                                % (row["revision"], row["gate"])
                        if shape == "posts" else
                        "%s revision %s stops being readable"
                        % ("sheet" if kind == "sheet" else "marshal confirmation",
                           row["revision"]),
                    })
            for row in self.store.notes.get((org, staff), ()) if staff else ():
                for stamp, shape, label in (
                        (row["start"], "posts", "rider saves a private note"),
                        (row["forgot"], "lapses", "rider asks to forget their note")):
                    minute = _local_minutes(stamp)
                    if minute is None or not window[0] <= minute <= window[1]:
                        continue
                    found.append({"minute": minute, "clock": _face(minute),
                                  "kind": "note", "shape": shape,
                                  "id": row["id"], "text": label})

        found.sort(key=lambda one: (one["minute"], one["kind"], one["id"]))
        return found

    def apply(self, table, row, replace=False):
        """Fold in one live record and report what it cost."""
        with self.lock:
            known = (table, row.get("id")) in self.store.seen
            touched = self.store.apply(table, row, replace=replace)
        entry = {
            "table": table,
            "id": row.get("id"),
            "duplicate": known and not replace,
            "corrected": known and replace,
            "touched": [list(key) for key in touched],
        }
        self.updates.append(entry)
        return entry

    def summary(self):
        return {
            "folder": str(self.folder),
            "day": self.day(),
            "counts": self.store.counts,
            "mail_without_pass": self.store.skipped,
            "questions": len(self.questions),
            "clocks": [{"at": at, "label": label} for at, label in CLOCKS],
            "updates": self.updates[-20:],
            "parts_ready": self.parts.ready,
        }


class Handler(BaseHTTPRequestHandler):
    desk = None
    server_version = "Chief/1.0"

    def log_message(self, *_):
        pass                      # the terminal belongs to the demo

    # ------------------------------------------------------------------ GET

    def do_GET(self):
        route = urlparse(self.path)
        if route.path in ("/", "/index.html"):
            return self._file("index.html")
        if route.path.startswith("/static/"):
            return self._file(route.path[len("/static/"):])
        if route.path == "/api/desk":
            return self._json(self.desk.summary())
        if route.path == "/api/logins":
            return self._json(self._logins(parse_qs(route.query)))
        if route.path == "/api/ask":
            query = parse_qs(route.query)
            return self._json(self.desk.ask(
                query.get("org", ["TW"])[0],
                query.get("login", [""])[0],
                query.get("at", [CLOCKS[-2][0]])[0],
                query.get("text", [""])[0],
            ))
        if route.path == "/api/replay":
            return self._json(self._replay(parse_qs(route.query)))
        if route.path.startswith("/api/part/"):
            which = route.path.rsplit("/", 1)[-1]
            if not self.desk.parts.ready:
                return self._json({"error": "practice data not present"}, 404)
            if which not in ("people", "memory", "context", "rush"):
                return self._json({"error": "no such part"}, 404)
            if which == "rush":
                workers = int(parse_qs(route.query).get("workers", ["24"])[0])
                return self._json(self.desk.parts.rush(
                    24 if workers not in (20, 24) else workers))
            return self._json(getattr(self.desk.parts, which)())
        if route.path == "/api/indexing":
            return self._json(self.desk.indexing())
        if route.path == "/api/scenarios":
            return self._json({"scenarios": self._scenarios()})
        if route.path == "/api/film":
            query = parse_qs(route.query)
            return self._json(self.desk.film(
                query.get("org", ["TW"])[0],
                query.get("login", [""])[0],
                query.get("text", ["I’m at Gate 4. Where should I go?"])[0],
                query.get("from", ["08:40"])[0],
                query.get("to", ["09:03"])[0],
            ))
        return self._json({"error": "no such endpoint"}, 404)

    # ----------------------------------------------------------------- POST

    def do_POST(self):
        route = urlparse(self.path)
        size = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            return self._json({"error": "expected JSON"}, 400)
        if route.path == "/api/update":
            table = body.get("table")
            row = body.get("row") or {}
            if table not in ("staff", "aliases", "mail", "dispatch", "notes"):
                return self._json({"error": "unknown table"}, 400)
            return self._json(self.desk.apply(table, row,
                                              replace=bool(body.get("replace"))))
        return self._json({"error": "no such endpoint"}, 404)

    # ---------------------------------------------------------------- parts

    def _scenarios(self):
        """The catalogue, with each rider resolved against this dataset.

        A scenario whose rider does not exist at this company size is
        returned with login null, so the interface can say why rather than
        offering a button that does nothing.
        """
        out = []
        for one in SCENARIOS:
            stem = ".".join(one["find"].split("@")[0].split(".")[:2])
            exact = next((name for name in self.desk.logins
                          if name.lower() == one["find"].lower()), None)
            same_name = [name for name in self.desk.logins
                         if name.lower().startswith(stem)]

            if one.get("route"):
                # Several people can share a name. Pick the one actually
                # riding the route this scenario is about, by asking.
                hit = None
                for name in ([exact] if exact else []) + same_name:
                    if name is None:
                        continue
                    answer = self.desk.ask(one.get("org", "TW"), name,
                                           one["at"], one.get("text", ""))
                    if (answer["brief"].get("route")) == one["route"]:
                        hit = name
                        break
            else:
                hit = exact or (same_name[0] if same_name else None)

            out.append(dict(one, login=hit))
        return out

    def _logins(self, query):
        want = (query.get("q", [""])[0] or "").lower()
        hits = [name for name in self.desk.logins if want in name.lower()]
        return {"total": len(hits), "logins": hits[:40]}

    def _replay(self, query):
        """The same rider at every clock, which is the whole demo in one call."""
        org = query.get("org", ["TW"])[0]
        login = query.get("login", [""])[0]
        text = query.get("text", ["I’m at Gate 4. Where should I go?"])[0]
        frames = []
        for at, label in CLOCKS:
            answer = self.desk.ask(org, login, at, text)
            frames.append({
                "at": at,
                "label": label,
                "clock": answer["brief"]["asked_at_clock"],
                "status": answer["brief"]["status"],
                "headline": answer["brief"]["headline"],
                "gate": answer["brief"]["gate"],
                "route": answer["brief"]["route"],
                "note": bool(answer["brief"]["note"]),
                "groups": answer["groups"],
            })
        return {"login": login, "frames": frames}

    def _file(self, name):
        path = (WEB / name).resolve()
        if WEB not in path.parents or not path.is_file():
            return self._json({"error": "not found"}, 404)
        kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", kind + ("; charset=utf-8"
                                                 if kind.startswith("text/")
                                                 or "javascript" in kind else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, payload, code=200):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


class Server(ThreadingHTTPServer):
    # Windows lets a second socket bind a port that is already serving, and
    # the first one keeps the traffic.  A second `python app.py` would then
    # look healthy while answering from the other size's data, which is
    # exactly the mix-up this challenge is about.  Refuse the bind instead.
    allow_reuse_address = False
    daemon_threads = True


def serve(folder, host="127.0.0.1", port=8710):
    Handler.desk = Desk(folder)
    try:
        httpd = Server((host, port), Handler)
    except OSError as problem:
        raise SystemExit(
            "Could not listen on %s:%d — %s\n"
            "Something is already serving that port. Stop it, or pass "
            "--port with a free one." % (host, port, problem))
    counts = Handler.desk.store.counts
    # Flushed so the banner still appears when a judge redirects the output.
    print("Chief is reading %s" % folder, flush=True)
    print("  " + "  ".join("%s %d" % item for item in counts.items()), flush=True)
    print("  rider app on http://%s:%d  (ctrl-c to stop)" % (host, port), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
