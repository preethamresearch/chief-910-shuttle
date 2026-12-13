"""Load the shuttle records once and index them for repeated questions.

The expensive part of this challenge is not any single question, it is
asking eleven thousand of them against sixty thousand emails.  Each index
below is keyed so that a question touches only the rows that could
possibly belong to the person asking.

Nothing is resolved at load time that depends on another table, because a
late alias row can change who an older email was addressed to.  Ownership
is settled when the question is asked, against the records visible then.

Indexes are incremental: ``apply`` folds a single new or corrected record
into the same structures, so a late transport sheet costs one insert
rather than a reload.  Re-applying a record already seen is a no-op, which
is what makes a duplicate event safe to replay.
"""

import json
import re
from pathlib import Path

from .timeline import instant

TABLES = ("staff", "aliases", "mail", "dispatch", "notes")

# A boarding pass is only a boarding pass when the first line says so.
# Anything quoted, forwarded or paraphrased further down the body is prose.
PASS_LINE = re.compile(
    r"^Pass (\d+) \| (?:Board ([^|\s]+)|Cancel) \| (\d{4}-\d{2}-\d{2})$"
)

# The one sender whose passes count.  tickets@tamarind-ops.example is a
# different mailbox that writes the same subject lines.
TICKETS = "tickets@tamarind.example"

# The fields each table needs before a row can be placed in an index at all.
# A row missing one of these cannot be used, and guessing a default would
# invent data, so it is dropped and counted.
REQUIRED = {
    "staff": ("org", "staff"),
    "aliases": ("org", "staff", "email"),
    "mail": ("org", "to", "sent", "received"),
    "dispatch": ("org", "trip", "day"),
    "notes": ("org", "owner", "text"),
}

_INDEXES = {
    "staff": (),
    "aliases": ("alias_by_email", "alias_by_staff"),
    "mail": ("mail_by_to",),
    "dispatch": ("dispatch",),
    "notes": ("notes",),
}

_ORDER = {
    "alias_by_email": lambda a: (a["start"] or 0, a["id"]),
    "alias_by_staff": lambda a: (a["start"] or 0, a["id"]),
    "mail_by_to": lambda m: (-m["number"], -(m["sent"] or 0), m["id"]),
    "dispatch": lambda d: (-(d["revision"] or 0), -(d["at"] or 0), d["id"]),
    "notes": lambda n: (-(n["start"] or 0), n["id"]),
}


def read(folder, name):
    path = Path(folder) / (name + ".jsonl")
    with path.open(encoding="utf-8") as records:
        for line in records:
            if line.strip():
                yield json.loads(line)


class Store:
    """Indexed view over one company size.  Never mixes two datasets."""

    def __init__(self):
        self.active = {}          # (org, staff)       -> bool
        self.names = {}           # (org, staff)       -> display name
        self.alias_by_email = {}  # (org, email_lower) -> [alias rows]
        self.alias_by_staff = {}  # (org, staff)       -> [alias rows]
        self.alias_by_id = {}     # alias id           -> alias row
        self.mail_by_to = {}      # (org, to_lower)    -> [pass rows]
        self.dispatch = {}        # (org, trip, day)   -> [dispatch rows]
        self.notes = {}           # (org, owner)       -> [note rows]
        self.seen = set()         # (table, id) already folded in
        self.placed = {}          # (table, id) -> [(index name, key)]
        self.counts = dict.fromkeys(TABLES, 0)
        self.read = dict.fromkeys(TABLES, 0)      # rows seen on disk
        self.dropped = {}         # table -> {field: count} for unusable rows
        self.skipped = 0          # mail without a usable pass line
        self._sorted = False      # load sorts in bulk; updates sort in place
        self._filing = None       # (table, id) currently being indexed

    # ----------------------------------------------------------------- load

    @classmethod
    def load(cls, folder):
        store = cls()
        for name in TABLES:
            for row in read(folder, name):
                store.apply(name, row)
        store.finish()
        store.audit()
        return store

    def audit(self):
        """Refuse to run on a table that is present but entirely unusable.

        Dropping a stray malformed row is right — a judge's dataset may
        carry one, and one bad row should not cost every answer. Dropping
        *every* row of a table is a different thing: it means a field was
        renamed, and carrying on would quietly answer null for everyone
        while reporting success. That failure is far more expensive than a
        crash, so it is named out loud instead.
        """
        for table, reasons in self.dropped.items():
            if self.read.get(table) and self.counts.get(table) == 0:
                field, count = max(reasons.items(), key=lambda pair: pair[1])
                raise ValueError(
                    "every one of the %d rows in %s.jsonl is missing %r — "
                    "the schema does not match what this engine expects, so "
                    "no answer would be trustworthy"
                    % (count, table, field))

    def apply(self, table, row, replace=False):
        """Fold one record in and name the index keys it could have moved.

        A record id already seen is ignored by default, so replaying a
        duplicate event leaves every answer byte-identical.  That is the
        right reading of this dataset: a revision arrives as a new row with
        a new id, so the same id twice means the same event twice.

        A genuine correction to an existing row has to say so with
        ``replace=True``, which evicts the old copy first.  Making that
        explicit is the point — a correction and a replay look identical on
        the wire, and only the caller knows which one it meant.
        """
        self.read[table] = self.read.get(table, 0) + 1
        missing = next((field for field in REQUIRED[table] if row.get(field) is None),
                       None)
        if missing is not None:
            self.dropped.setdefault(table, {})
            self.dropped[table][missing] = self.dropped[table].get(missing, 0) + 1
            return ()

        mark = (table, row.get("id"))
        if mark in self.seen:
            if not replace:
                return ()
            self._evict(mark)
        self.seen.add(mark)
        self.counts[table] = self.counts.get(table, 0) + 1
        self._filing = mark
        try:
            return getattr(self, "_add_" + table)(row)
        finally:
            self._filing = None

    def _evict(self, mark):
        """Remove every copy of a record from the indexes holding it.

        Live updates record where they were filed, so evicting one is a
        couple of list operations.  A row that came in with the bulk load
        has no such note — keeping one for all sixty thousand would cost
        more memory than the feature is worth — so it is found by scanning
        that table's indexes, which is fine for something this rare.
        """
        table, key = mark
        placed = self.placed.pop(mark, None)
        if placed is None:
            placed = [(name, slot_key)
                      for name in _INDEXES[table]
                      for slot_key, slot in getattr(self, name).items()
                      if any(row["id"] == key for row in slot)]
        for name, slot_key in placed:
            slot = getattr(self, name).get(slot_key)
            if slot:
                slot[:] = [row for row in slot if row["id"] != key]
        if table == "aliases":
            self.alias_by_id.pop(key, None)
        self.counts[table] = max(0, self.counts.get(table, 0) - 1)
        self.seen.discard(mark)

    def finish(self):
        """Sort every index once, after a bulk load."""
        for name, order in _ORDER.items():
            for slot in getattr(self, name).values():
                slot.sort(key=order)
        self._sorted = True

    def _file(self, name, key, row):
        slot = getattr(self, name).setdefault(key, [])
        slot.append(row)
        if self._sorted:
            slot.sort(key=_ORDER[name])
        # Only live updates get a placement note; see _evict for why.
        if self._filing is not None and self._sorted:
            self.placed.setdefault(self._filing, []).append((name, key))

    # --------------------------------------------------------------- tables

    def _add_staff(self, row):
        who = (row["org"], row["staff"])
        self.active[who] = bool(row.get("active"))
        self.names[who] = row.get("name")
        return (("staff", who),)

    def _add_aliases(self, row):
        packed = {
            "id": row["id"],
            "org": row["org"],
            "staff": row["staff"],
            "email": row["email"],
            "start": instant(row.get("start")),
            "end": instant(row.get("end")),
        }
        self.alias_by_id[row["id"]] = packed
        self._file("alias_by_email", (row["org"], row["email"].lower()), packed)
        self._file("alias_by_staff", (row["org"], row["staff"]), packed)
        return (
            ("alias", (row["org"], row["email"].lower())),
            ("staff", (row["org"], row["staff"])),
        )

    def _add_mail(self, row):
        if (row.get("sender") or "").lower() != TICKETS:
            self.skipped += 1
            return ()
        head = (row.get("body") or "").split("\n", 1)[0].strip()
        found = PASS_LINE.match(head)
        if not found:
            self.skipped += 1
            return ()
        number, trip, day = found.groups()
        packed = {
            "id": row["id"],
            "org": row["org"],
            "to": row["to"],
            "sent": instant(row["sent"]),
            "received": instant(row["received"]),
            "number": int(number),
            "trip": trip,            # None on a cancellation
            "day": day,
            "subject": row.get("subject"),
            "thread": row.get("thread"),
        }
        key = (row["org"], row["to"].lower())
        self._file("mail_by_to", key, packed)
        return (("mail", key),)

    def _add_dispatch(self, row):
        packed = {
            "id": row["id"],
            "org": row["org"],
            "trip": row["trip"],
            "route": row.get("route"),
            "day": row["day"],
            "at": instant(row.get("at")),
            "revision": row.get("revision"),
            "kind": row.get("kind"),
            "status": row.get("status"),
            "gate": row.get("gate"),
            "access_ends": instant(row.get("access_ends")),
            "departure": row.get("departure"),
        }
        key = (row["org"], row["trip"], row["day"])
        self._file("dispatch", key, packed)
        return (("dispatch", key),)

    def _add_notes(self, row):
        packed = {
            "id": row["id"],
            "org": row["org"],
            "owner": row["owner"],
            "text": row["text"],
            "start": instant(row.get("start")),
            "forgot": instant(row.get("forgot")),
        }
        key = (row["org"], row["owner"])
        self._file("notes", key, packed)
        return (("notes", key),)

    # --------------------------------------------------------------- lookup

    def owner_at(self, org, email, when):
        """The single alias row holding this address in this org at ``when``.

        An address can change hands while an email is in flight, and two
        rows can cover the same instant.  Either case means the address
        does not identify one person, so this returns None rather than
        guess.
        """
        if when is None:
            return None
        hits = [
            row
            for row in self.alias_by_email.get((org, email.lower()), ())
            if (row["start"] is None or row["start"] <= when)
            and (row["end"] is None or when < row["end"])
        ]
        return hits[0] if len(hits) == 1 else None

    def addresses_of(self, org, staff):
        """Every address this employee has held, past or present."""
        return self.alias_by_staff.get((org, staff), ())

    def is_active(self, org, staff):
        return self.active.get((org, staff), False)
