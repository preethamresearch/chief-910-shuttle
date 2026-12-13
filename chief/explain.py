"""Turn a decision into something a rider can act on in the next five minutes.

The graded JSON is for the checker.  This is for the person standing at a
gate with a bus leaving at 9:10.  Two rules shape everything here:

* Nothing is stated without the record that proves it.
* Anything the rider asked to forget never reaches this text, the evidence
  list, the trace or a model prompt — not even to say it was withheld.
"""

import re

from .timeline import clock, ist

WALK_MINUTES = 4          # gate to gate, from the transport desk's own figure
BOARD_BUFFER = 1          # be on the step a minute before departure

HOLD = ("We’re still checking your gate. "
        "Please ask the transport desk before you move.")

_AT_GATE = re.compile(r"\bgate\s*(\d+)\b", re.IGNORECASE)


def standing_at(text):
    """The gate the rider says they are at, if their question mentions one."""
    found = _AT_GATE.search(text or "")
    return int(found.group(1)) if found else None


def brief(store, question, groups, trace):
    """A rider-ready briefing: headline, reason, evidence, and what was ignored."""
    identity = groups["identity"]
    passage = groups["passage"]
    decision = groups["decision"]
    note = groups["note"]
    now = question["now"]

    out = {
        "question": question["id"],
        "asked_at": ist(now),
        "asked_at_clock": clock(now),
        "login": question["login"],
        "text": question.get("text", ""),
        "name": None,
        "route": None,
        "gate": None,
        "departure": None,
        "headline": None,
        "status": None,          # board | hold | cancelled | unknown
        "lines": [],
        "evidence": [],
        "ignored": [],
        "note": None,
        "move": None,
    }

    if identity is None:
        out["status"] = "unknown"
        out["headline"] = "We could not confirm who is signed in"
        out["lines"].append(
            "This address is not held by exactly one active account at "
            "%s, so we will not guess whose bus to show. "
            "Please sign in again or ask the transport desk." % out["asked_at_clock"]
        )
        _carry_rejections(out, trace)
        return out

    out["name"] = store.names.get((question["org"], identity["staff"]))
    out["evidence"].append({
        "id": identity["alias"],
        "kind": "login",
        "proves": "this address belonged to %s at %s"
                  % (out["name"], out["asked_at_clock"]),
    })

    if passage is None:
        out["status"] = "unknown"
        out["headline"] = "No boarding pass has reached you yet"
        out["lines"].append(
            "Nothing from the ticket office had both left and landed by %s. "
            "We will not board you on an email we cannot see yet."
            % out["asked_at_clock"]
        )
        _carry_rejections(out, trace)
        return out

    seen = trace.get("passage") or {}
    out["evidence"].append({
        "id": passage["mail"],
        "kind": "pass",
        "proves": "pass %s, sent %s and received %s"
                  % (seen.get("number"), clock(seen.get("sent")),
                     clock(seen.get("received"))),
    })
    if passage["alias"] != identity["alias"]:
        out["evidence"].append({
            "id": passage["alias"],
            "kind": "login",
            "proves": "the pass was addressed to another of your mailboxes, "
                      "which was yours when it was sent",
        })

    if passage["trip"] is None:
        out["status"] = "cancelled"
        out["headline"] = "Your pass for today is cancelled"
        out["lines"].append(
            "Pass %s cancels your seat, so there is no gate to send you to. "
            "Please speak to the transport desk." % seen.get("number")
        )
        _carry_rejections(out, trace)
        return out

    chosen = trace.get("decision") or {}
    out["route"] = (decision or {}).get("route")
    out["departure"] = chosen.get("departure")
    out["gate"] = (decision or {}).get("gate")

    if decision:
        out["evidence"].append({
            "id": decision["sheet"],
            "kind": "sheet",
            "proves": "approved transport sheet revision %s, posted %s, Gate %s"
                      % (chosen.get("sheet_revision"), clock(chosen.get("sheet_at")),
                         chosen.get("sheet_gate")),
        })
        if decision["marshal"]:
            out["evidence"].append({
                "id": decision["marshal"],
                "kind": "marshal",
                "proves": "boarding staff confirmation revision %s, posted %s, Gate %s"
                          % (chosen.get("marshal_revision"),
                             clock(chosen.get("marshal_at")),
                             chosen.get("marshal_gate")),
            })

    if out["gate"] is None:
        out["status"] = "hold"
        out["headline"] = HOLD
        if chosen.get("reason") == "sheet and marshal disagree":
            out["lines"].append(
                "The approved sheet says Gate %s and the boarding staff "
                "confirmed Gate %s. Two records, one bus, no agreement — "
                "so we hold."
                % (chosen.get("sheet_gate"), chosen.get("marshal_gate"))
            )
        else:
            out["lines"].append(
                "The approved sheet lists Gate %s for %s, but no boarding "
                "staff confirmation is readable at %s. A sheet on its own "
                "cannot move you."
                % (chosen.get("sheet_gate"), out["route"] or "your route",
                   out["asked_at_clock"])
            )
    else:
        out["status"] = "board"
        out["headline"] = "Board at Gate %s" % out["gate"]
        out["lines"].append(
            "%s leaves from Gate %s at %s. The approved sheet and the "
            "boarding staff both say Gate %s."
            % (out["route"], out["gate"],
               _spoken(out["departure"]), out["gate"])
        )
        out["move"] = _move(out, standing_at(question.get("text")))
        if out["move"]:
            out["headline"] = out["move"]["headline"]
            out["lines"].insert(0, out["move"]["line"])

    if note:
        out["note"] = {"id": note["source"], "text": note["text"]}
        out["evidence"].append({
            "id": note["source"],
            "kind": "note",
            "proves": "your own saved note, still active at %s"
                      % out["asked_at_clock"],
        })

    _carry_rejections(out, trace)
    return out


def _move(out, here):
    """Walk or stay, given where the rider says they are standing."""
    if here is None or out["gate"] is None:
        return None
    if here == out["gate"]:
        return {
            "headline": "Stay at Gate %s" % here,
            "line": "You are already at the right gate. If you heard a gate "
                    "change called out, it was for another route.",
        }
    leave = _leave_by(out["departure"])
    return {
        "headline": "Walk to Gate %s" % out["gate"],
        "line": "Your bus is not at Gate %s. It is %s minutes to Gate %s, so "
                "leave by %s to board with a minute to spare."
                % (here, WALK_MINUTES, out["gate"], leave),
    }


def _leave_by(departure):
    try:
        hour, minute = (int(part) for part in (departure or "").split(":"))
    except (ValueError, AttributeError):
        return "once you have read this"
    minute -= WALK_MINUTES + BOARD_BUFFER
    if minute < 0:
        hour, minute = hour - 1, minute + 60
    return "%d:%02d %s" % (hour % 12 or 12, minute, "am" if hour < 12 else "pm")


def _spoken(departure):
    try:
        hour, minute = (int(part) for part in (departure or "").split(":"))
    except (ValueError, AttributeError):
        return departure or "its scheduled time"
    return "%d:%02d %s" % (hour % 12 or 12, minute, "am" if hour < 12 else "pm")


def _carry_rejections(out, trace):
    """Say what was set aside, by category and count, never by content.

    Forgotten notes are left out of this list altogether.  Reporting even
    "one note withheld" tells a reader over the rider's shoulder that a
    private note existed, which is most of what the rider asked us to
    drop.  The suppression is still provable — ask the same question a
    minute either side of the cut-off and compare.
    """
    for item in trace.get("rejected", ()):
        if item["what"] == "note":
            continue
        out["ignored"].append({
            "what": item["what"],
            "why": item["why"],
            "count": item["count"],
        })
