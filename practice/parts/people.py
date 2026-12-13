"""01 · people — Which Priya Rao?

Dev needs the Priya Rao who manages boarding on R017. Five directory rows
answer to that name: an invitation that was never accepted, a deactivated
member, someone at another operator, a rider, and the one marshal he
actually wants. Only one of them can be handed a job.

The rule is to narrow first and match second. Narrowing is on things the
query states as trusted — organisation, route, and role when given — plus
the two directory facts that decide whether a row is a person at all.
Matching is then an exact comparison on a trimmed, case-folded full name,
and the only three outcomes are one, many, or none.
"""

from collections import Counter

# A row is a person who can be contacted only if both hold.  An invitation
# is still pending and an orphan has lost its underlying user; neither is a
# member, however complete the row looks.
MEMBER = "member"

SELF = "me"


def index(tables):
    """Group the directory by the narrowing key a query arrives with."""
    by_route = {}
    for row in tables["directory"]:
        if row["state"] != MEMBER or not row["active"]:
            continue
        by_route.setdefault((row["org"], row["route"]), []).append(row)
    return {"by_route": by_route, "directory": tables["directory"]}


def answer(context, query):
    # Read defensively. One output row per query is required, so a query
    # missing a field becomes an unanswerable query rather than a crash
    # that costs every other row in the file.
    pool = context["by_route"].get((query.get("org"), query.get("route")), ())
    if query.get("role") is not None:
        pool = [row for row in pool if row["role"] == query["role"]]

    want = (query.get("name") or "").strip()
    if want.casefold() == SELF:
        # "me" is a self-reference, not a name. The caller still has to be
        # in the eligible set: asking about yourself on a route you are not
        # an active member of answers none.
        hits = [row for row in pool if row["id"] == query.get("caller")]
    else:
        key = want.casefold()
        # Exact full name only. "Priya R." is a prefix of a real person's
        # name and must never select them; a fuzzy suggestion can help
        # someone refine a search but cannot pick a recipient.
        hits = [row for row in pool if (row["name"] or "").strip().casefold() == key]

    if len(hits) == 1:
        return {"action": "match", "user": hits[0]["id"]}
    if hits:
        return {"action": "ask", "user": None}
    return {"action": "none", "user": None}


def shape(context, org="TW"):
    """The directory counts worth showing in a demo, for one organisation."""
    rows = [row for row in context["directory"] if row["org"] == org]
    states = Counter(row["state"] for row in rows)
    return {
        "org": org,
        "rows": len(rows),
        "members": states[MEMBER],
        "active_members": sum(1 for row in rows
                              if row["state"] == MEMBER and row["active"]),
        "deactivated_members": sum(1 for row in rows
                                   if row["state"] == MEMBER and not row["active"]),
        "invites": states["invite"],
        "orphans": states["orphan"],
        "elsewhere": sum(1 for row in context["directory"] if row["org"] != org),
    }


def candidates(context, query):
    """Who the narrowing left, for an explanation. Never shown to the asker."""
    pool = context["by_route"].get((query.get("org"), query.get("route")), ())
    if query.get("role") is not None:
        pool = [row for row in pool if row["role"] == query["role"]]
    return list(pool)
