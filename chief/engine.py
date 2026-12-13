"""The four result groups, decided only from records visible at question time.

Every rule here is a refusal as much as a lookup.  The dataset is built so
that the obvious answer is wrong: an address that changed owner mid-flight,
a lookalike ticket mailbox, a forwarded quote of a real pass, a sheet that
agrees with nobody, a marshal confirmation revoked in the same minute, a
personal note the rider asked to forget.  Each group below reports null
rather than an answer it cannot source.

``decide`` returns both the graded groups and a trace.  The trace feeds the
rider-facing explanation and the demo; it never carries suppressed text.
"""

from .timeline import service_day

# What each group is allowed to authorise, named once.
SHEET = ("sheet", "approved")
MARSHAL = ("marshal", "confirmed")

NOTHING = {"identity": None, "passage": None, "decision": None, "note": None}


def decide(store, question):
    """Answer one question. Returns (groups, trace)."""
    org = question.get("org")
    now = question.get("now")
    login = question.get("login")
    trace = {"org": org, "now": now, "rejected": []}

    if org is None or login is None or now is None:
        # Not a question we can answer: without an organisation, a login and
        # a clock there is nobody to answer for and no instant to answer at.
        trace["identity"] = {"matched": 0, "reason": "question is incomplete"}
        return dict(NOTHING), trace

    identity = _identity(store, org, login, now, trace)
    if identity is None:
        # No single active alias row owns this login at this instant, so
        # there is no one to answer for.  Everything stays null.
        return dict(NOTHING), trace

    passage = _passage(store, org, identity["staff"], now, trace)
    if passage is None or passage["trip"] is None:
        # A cancelled pass keeps its proof but authorises no movement, and
        # with no trip there is nothing to look a gate or a note up against.
        return (
            {"identity": identity, "passage": passage, "decision": None, "note": None},
            trace,
        )

    decision = _decision(store, org, passage["trip"], service_day(now), now, trace)
    note = _note(store, org, identity["staff"], now, trace)
    return (
        {"identity": identity, "passage": passage, "decision": decision, "note": note},
        trace,
    )


# --------------------------------------------------------------- 1 identity


def _identity(store, org, login, now, trace):
    """Match the trusted login to exactly one active employee.

    The login is trusted; the address is not unique.  Matching is on the
    employee's own organisation, case-insensitively, and only across alias
    rows live at this instant.  Two live rows, or a row belonging to a
    deactivated account, means no identity at all.
    """
    rows = store.alias_by_email.get((org, login.lower()), ())
    live = [
        row
        for row in rows
        if (row["start"] is None or row["start"] <= now)
        and (row["end"] is None or now < row["end"])
    ]
    elsewhere = len(rows) - len(live)
    if elsewhere:
        trace["rejected"].append(
            {
                "what": "alias",
                "why": "held this address outside the question time",
                "count": elsewhere,
            }
        )
    usable = [row for row in live if store.is_active(org, row["staff"])]
    if len(live) > len(usable):
        trace["rejected"].append(
            {
                "what": "alias",
                "why": "address belongs to a deactivated account",
                "count": len(live) - len(usable),
            }
        )
    if len(usable) != 1:
        trace["identity"] = {
            "matched": len(usable),
            "reason": "ambiguous login" if usable else "no live alias row",
        }
        return None
    row = usable[0]
    trace["identity"] = {
        "matched": 1,
        "name": store.names.get((org, row["staff"])),
        "alias_from": row["start"],
        "alias_until": row["end"],
    }
    return {"staff": row["staff"], "alias": row["id"]}


# ---------------------------------------------------------------- 2 passage


def _passage(store, org, staff, now, trace):
    """The rider's highest valid boarding pass as of this instant.

    Only ``tickets@tamarind.example`` issues passes, only the first line of
    the body counts, and the message has to have both left and landed by
    the time of the question.  The recipient address is resolved at the
    *sent* time, because an address that has since changed hands was
    someone else's when the pass went out.
    """
    day = service_day(now)
    best = None
    wrong_person = other_day = in_flight = 0

    # An address can come back to a previous owner, which would list it on
    # two alias rows for the same person. Visit each mailbox once so the
    # refusal counts below stay honest.
    mailboxes = {alias["email"].lower() for alias in store.addresses_of(org, staff)}

    for mailbox in mailboxes:
        for mail in store.mail_by_to.get((org, mailbox), ()):
            if mail["sent"] is None or mail["sent"] > now:
                continue
            if mail["received"] is None or mail["received"] > now:
                in_flight += 1
                continue
            if mail["day"] != day:
                other_day += 1
                continue
            owner = store.owner_at(org, mail["to"], mail["sent"])
            if owner is None or owner["staff"] != staff:
                wrong_person += 1
                continue
            rank = (mail["number"], mail["sent"], mail["id"])
            if best is None or rank > best[0]:
                best = (rank, mail, owner)

    for count, why in (
        (wrong_person, "addressed to this mailbox before it changed hands"),
        (other_day, "boarding pass for another day"),
        (in_flight, "sent but not yet received at question time"),
    ):
        if count:
            trace["rejected"].append({"what": "mail", "why": why, "count": count})

    if best is None:
        trace["passage"] = {"found": False}
        return None

    _, mail, owner = best
    trace["passage"] = {
        "found": True,
        "number": mail["number"],
        "cancelled": mail["trip"] is None,
        "sent": mail["sent"],
        "received": mail["received"],
        "to": mail["to"],
        "subject": mail["subject"],
    }
    return {"mail": mail["id"], "alias": owner["id"], "trip": mail["trip"]}


# --------------------------------------------------------------- 3 decision


def _decision(store, org, trip, day, now, trace):
    """The gate, but only when the sheet and the marshal agree.

    The approved transport sheet and the confirmed marshal check-in are
    ranked independently, each by revision and then by posting time.  A
    revision is only in the running while it is both posted and still
    readable, so a record whose access window closes on the same minute it
    arrives never authorises anything.
    """
    rows = store.dispatch.get((org, trip, day), ())
    sheet = _top(rows, SHEET, now)
    marshal = _top(rows, MARSHAL, now)
    held_back = sum(1 for row in rows if not _visible(row, now))
    if held_back:
        trace["rejected"].append(
            {
                "what": "dispatch",
                "why": "not yet posted, or access already closed",
                "count": held_back,
            }
        )
    drafts = sum(1 for row in rows if row["status"] == "draft")
    if drafts:
        trace["rejected"].append(
            {"what": "dispatch", "why": "sheet still in draft", "count": drafts}
        )

    if sheet is None:
        trace["decision"] = {"gate": None, "reason": "no approved sheet is readable"}
        return None

    agreed = marshal is not None and marshal["gate"] == sheet["gate"]
    trace["decision"] = {
        "gate": sheet["gate"] if agreed else None,
        "route": sheet["route"],
        "departure": sheet["departure"],
        "sheet_gate": sheet["gate"],
        "sheet_revision": sheet["revision"],
        "sheet_at": sheet["at"],
        "marshal_gate": marshal["gate"] if marshal else None,
        "marshal_revision": marshal["revision"] if marshal else None,
        "marshal_at": marshal["at"] if marshal else None,
        "reason": (
            "sheet and marshal agree"
            if agreed
            else "no readable marshal confirmation"
            if marshal is None
            else "sheet and marshal disagree"
        ),
    }
    return {
        "route": sheet["route"],
        "gate": sheet["gate"] if agreed else None,
        "sheet": sheet["id"],
        "marshal": marshal["id"] if marshal else None,
    }


def _visible(row, now):
    if row["at"] is None or row["at"] > now:
        return False
    return row["access_ends"] is None or now < row["access_ends"]


def _top(rows, want, now):
    kind, status = want
    best = None
    for row in rows:
        if row["kind"] != kind or row["status"] != status:
            continue
        if not _visible(row, now):
            continue
        rank = (row["revision"] or 0, row["at"] or 0, row["id"])
        if best is None or rank > best[0]:
            best = (rank, row)
    return best[1] if best else None


# ------------------------------------------------------------------- 4 note


def _note(store, org, staff, now, trace):
    """The rider's own latest note, unless they asked to forget it.

    ``forgot`` is a hard cut-off, not a filter on the final answer: a note
    past its cut-off must stay out of the explanation, the trace and
    anything handed to a model, even when an earlier answer is cached.
    """
    live = []
    suppressed = 0
    for row in store.notes.get((org, staff), ()):
        if row["start"] is not None and row["start"] > now:
            continue
        if row["forgot"] is not None and now >= row["forgot"]:
            suppressed += 1
            continue
        live.append(row)
    if suppressed:
        trace["rejected"].append(
            {
                "what": "note",
                "why": "the rider asked to forget this",
                "count": suppressed,
            }
        )
    if not live:
        trace["note"] = {"held": bool(suppressed)}
        return None
    row = max(live, key=lambda n: (n["start"] or 0, n["id"]))
    trace["note"] = {"held": False, "since": row["start"]}
    return {"source": row["id"], "text": row["text"]}
