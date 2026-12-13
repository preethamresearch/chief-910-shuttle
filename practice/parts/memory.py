"""02 · memory — I asked you to forget

At 08:54 Mira deletes a private reminder. At 08:58 she asks what the plan
said at 08:43. Both are true at once: the old gate must come back, and the
reminder must not.

That takes two clocks, and keeping them apart is the whole exercise:

    plan time     ``as_of`` when given, otherwise the request time.
                  Decides which value was in force.
    request time  always ``at``. Decides what may be shown at all.

A withdrawal is applied at *request* time, never at plan time. Asking about
08:43 from 08:58 does not un-delete something deleted at 08:54 — the note
was real at 08:43 and is still gone now. Reaching back in time is not a way
round a deletion, and that includes cached answers, citations and anything
handed to a model.
"""

from .clock import applies, minutes, withdrawn

FIELDS = ("gate", "note")


def index(tables):
    """Group facts by the organisation and route a query names."""
    by_route = {}
    for row in tables["facts"]:
        by_route.setdefault((row["org"], row["route"]), []).append(
            {
                "id": row["id"],
                "owner": row["owner"],
                "field": row["field"],
                "value": row["value"],
                "start": minutes(row["start"]),
                "end": minutes(row["end"]),
                "forgot_at": minutes(row["forgot_at"]),
                "revoked_at": minutes(row["revoked_at"]),
            }
        )
    return {"by_route": by_route}


def answer(context, query):
    found = _resolve(context, query)
    return {
        "gate": found["gate"],
        "note": found["note"],
        "sources": found["sources"],
    }


def _resolve(context, query):
    # Read defensively: one output row per query is required, so a query
    # missing its clock becomes unanswerable rather than fatal.
    asked = minutes(query.get("at"))
    plan = minutes(query.get("as_of")) if query.get("as_of") else asked

    picked = {"gate": None, "note": None}
    sources = []
    held_back = 0
    not_mine = 0

    if asked is None:
        return {"gate": None, "note": None, "sources": [], "asked": None,
                "plan": None, "historical": False, "withheld": 0,
                "other_people": 0}

    for row in context["by_route"].get((query.get("org"), query.get("route")), ()):
        # A null owner is shared on the route. A named owner is private to
        # exactly that viewer.
        if row["owner"] is not None and row["owner"] != query.get("viewer"):
            not_mine += 1
            continue
        if withdrawn(row["forgot_at"], row["revoked_at"], asked):
            held_back += 1
            continue
        if not applies(row["start"], row["end"], plan):
            continue
        if row["field"] not in picked:
            continue
        picked[row["field"]] = row["value"]
        sources.append(row["id"])

    return {
        "gate": picked["gate"],
        "note": picked["note"],
        "sources": sources,
        "asked": asked,
        "plan": plan,
        "historical": plan != asked,
        "withheld": held_back,
        "other_people": not_mine,
    }


def trace(context, query):
    """The same answer with the reasons attached, for a demo.

    ``withheld`` is a count and never a value: the point of a deletion is
    that the text does not survive anywhere, including in an explanation of
    why it is missing.
    """
    return _resolve(context, query)
