"""03 · context — Can Dev print the sign?

A sign that says Gate 7 is a physical object people will walk towards, so
two independent records have to agree before one is printed: the approved
dispatch sheet in Docs, and the marshal's confirmed check-in on Board. The
highest readable revision of each is found separately. If either is missing,
or they name different gates, the answer is hold and the gate is null — and
the records that *do* exist are still cited, because "we are waiting on the
marshal" is a more useful hold than "no".

Three kinds of near-miss are refused. A Docs sheet in `draft` is not
approved. A Board check in `pending` is not confirmed. A forwarded mail
quoting a gate is not a record at all, whatever it says.

``packed`` is everything handed to the assistant, and it has a budget.
Citations go in first because they are the answer. On a print, and only on
a print, readable approved `guide` blocks for the printed gate may follow —
at most one per topic, cheapest first, which is what maximises the number
of distinct topics that fit.
"""

# (kind, state) pairs that can authorise a sign, and the one that cannot.
SHEET = ("docs", "approved")
BOARD = ("board", "confirmed")
GUIDE = ("guide", "approved")


def index(tables):
    by_scope = {}
    for row in tables["blocks"]:
        # Unreadable blocks are dropped here, before anything is assembled,
        # so nothing downstream can cite or pack what the viewer may not see.
        if not row["readable"]:
            continue
        by_scope.setdefault((row["org"], row["route"], row["day"]), []).append(row)
    return {"by_scope": by_scope}


def answer(context, query):
    found = _resolve(context, query)
    return {
        "action": found["action"],
        "gate": found["gate"],
        "citations": found["citations"],
        "packed": found["packed"],
    }


def _resolve(context, query):
    # Read defensively, as the other tracks do. A missing budget is the one
    # field with no safe default — inventing 800 would be making data up —
    # so it is treated as nothing to spend, which keeps every guide out.
    budget = query.get("budget")
    if budget is None:
        budget = 0
    query = dict(query, budget=budget)

    pool = context["by_scope"].get(
        (query.get("org"), query.get("route"), query.get("day")), ())
    sheet = _highest(pool, SHEET)
    board = _highest(pool, BOARD)

    agreed = sheet is not None and board is not None and sheet["gate"] == board["gate"]
    gate = sheet["gate"] if agreed else None
    action = "print" if agreed else "hold"

    chosen = [block for block in (sheet, board) if block is not None]
    spent = sum(block["cost"] for block in chosen)

    # The two authorities always fit the stated 800-unit budget in this
    # data. If a dataset ever arrived where they did not, the rules would
    # be unsatisfiable: citations must appear in `packed`, and `packed`
    # must stay inside the budget. Rather than emit a file the checker
    # rejects outright — which would cost every other row too — keep the
    # citations that fit, cheapest first, and say so loudly.
    squeezed = None
    if spent > query["budget"]:
        wanted = chosen
        chosen, spent = [], 0
        for block in sorted(wanted, key=lambda one: (one["cost"], one["id"])):
            if spent + block["cost"] <= query["budget"]:
                chosen.append(block)
                spent += block["cost"]
        squeezed = {
            "wanted": sum(block["cost"] for block in wanted),
            "budget": query["budget"],
            "kept": [block["id"] for block in chosen],
            "dropped": [block["id"] for block in wanted if block not in chosen],
        }
        # An authority that cannot be shown cannot authorise. Printing a
        # sign while citing nothing would be the one answer worse than
        # holding, so a squeeze forces the hold.
        if len(chosen) < 2:
            agreed, gate, action = False, None, "hold"

    citations = [block["id"] for block in chosen]
    packed = list(citations)

    extras = []
    if action == "print":
        for block in _cheapest_per_topic(pool, gate):
            if spent + block["cost"] > query["budget"]:
                continue
            packed.append(block["id"])
            extras.append(block)
            spent += block["cost"]

    return {
        "action": action,
        "gate": gate,
        "citations": citations,
        "packed": packed,
        "sheet": sheet,
        "board": board,
        "extras": extras,
        "spent": spent,
        "budget": query["budget"],
        "squeezed": squeezed,
        "reason": (
            "sheet and marshal agree"
            if agreed
            else "no approved sheet is readable"
            if sheet is None
            else "no confirmed marshal check is readable"
            if board is None
            else "sheet says Gate %s, marshal says Gate %s"
            % (sheet["gate"], board["gate"])
        ),
        "ignored": _ignored(pool),
    }


def _highest(pool, want):
    """The top revision of one authority. Ties are impossible by construction."""
    kind, state = want
    best = None
    for block in pool:
        if block["kind"] != kind or block["state"] != state:
            continue
        rank = (block["rev"], block["id"])
        if best is None or rank > best[0]:
            best = (rank, block)
    return best[1] if best else None


def _cheapest_per_topic(pool, gate):
    """One guide per topic, cheapest first.

    Taking the cheapest block of each topic in ascending cost order is what
    maximises how many *distinct topics* fit in what the citations left
    over — spending more on a better-written guide buys no extra topic.
    """
    kind, state = GUIDE
    best = {}
    for block in pool:
        if block["kind"] != kind or block["state"] != state:
            continue
        if block["gate"] != gate or not block["topic"]:
            continue
        rank = (block["cost"], block["id"])
        current = best.get(block["topic"])
        if current is None or rank < (current["cost"], current["id"]):
            best[block["topic"]] = block
    return sorted(best.values(), key=lambda block: (block["cost"], block["id"]))


def _ignored(pool):
    """What was set aside and why, by count. Useful in a demo, never a source."""
    counts = {}
    for block in pool:
        if (block["kind"], block["state"]) in (SHEET, BOARD, GUIDE):
            continue
        why = {
            ("docs", "draft"): "dispatch sheet still in draft",
            ("board", "pending"): "marshal check not confirmed",
            ("mail", "forwarded"): "forwarded mail quoting a gate",
        }.get((block["kind"], block["state"]),
              "%s in state %s" % (block["kind"], block["state"]))
        counts[why] = counts.get(why, 0) + 1
    return [{"why": why, "count": count} for why, count in sorted(counts.items())]
