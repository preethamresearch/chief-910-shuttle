"""Clock handling for the practice tracks.

These files use bare ``HH:MM`` strings on a single known day, so the only
thing that needs saying is which edge of an interval is inclusive.

    start      inclusive   ->  start <= t
    end        exclusive   ->  t < end
    forgot_at  inclusive   ->  suppressed from that minute onward
    revoked_at inclusive   ->  suppressed from that minute onward

The asymmetry is deliberate and it is the whole of track 02: a plan value
stops applying the minute its replacement starts, but a withdrawal takes
effect *during* the minute it is made, not after it.
"""


def minutes(text):
    """``"08:52"`` to 532. None stays None."""
    if text is None:
        return None
    hour, minute = text.split(":")
    return int(hour) * 60 + int(minute)


def face(total):
    """532 back to ``"08:52"``."""
    if total is None:
        return None
    return "%02d:%02d" % divmod(total, 60)


def applies(start, end, when):
    """Is a value in force at plan time? start inclusive, end exclusive."""
    if start is not None and when < start:
        return False
    return end is None or when < end


def withdrawn(forgot_at, revoked_at, when):
    """Has the owner or the org pulled this by request time, that minute included?"""
    for edge in (forgot_at, revoked_at):
        if edge is not None and edge <= when:
            return True
    return False
