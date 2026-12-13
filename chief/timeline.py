"""Clock handling for the 9:10 shuttle.

Every record in the dataset carries an ISO timestamp with an explicit UTC
offset, and the same instant shows up written both ways (``+05:30`` and
``+00:00``).  Arrival order in a file proves nothing, so the only safe
comparison is on absolute instants.  Everything here converts to integer
seconds since the epoch and back to India time for display.
"""

from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")

# Interval edges, stated once so the rest of the code can read plainly.
#   start times are inclusive            -> start <= t
#   end / forgot / access_ends exclusive -> t < end
STARTS_INCLUSIVE = True
ENDS_EXCLUSIVE = True

_cache = {}


def instant(text):
    """Parse an ISO timestamp with offset into integer epoch seconds.

    Returns None for a null timestamp, which the dataset uses to mean
    "open ended" on an interval and "still readable" on an access window.
    """
    if text is None:
        return None
    got = _cache.get(text)
    if got is None:
        got = int(datetime.fromisoformat(text).timestamp())
        _cache[text] = got
    return got


def ist(epoch):
    """Format epoch seconds as India time to the minute, e.g. 2026-12-14T13:45+05:30."""
    if epoch is None:
        return None
    return datetime.fromtimestamp(epoch, IST).strftime("%Y-%m-%dT%H:%M+05:30")


def clock(epoch):
    """Short India-time clock face, e.g. 8:52 am."""
    if epoch is None:
        return None
    moment = datetime.fromtimestamp(epoch, IST)
    hour = moment.hour % 12 or 12
    return "%d:%02d %s" % (hour, moment.minute, "am" if moment.hour < 12 else "pm")


def service_day(epoch):
    """The India-time calendar date an instant falls on, as YYYY-MM-DD.

    The shift, the pass line and the dispatch rows all key off the local
    day rather than the UTC day, so a 03:10+00:00 send time still belongs
    to 14 December.
    """
    return datetime.fromtimestamp(epoch, IST).strftime("%Y-%m-%d")


def live(at, start, end, now):
    """True when an interval covers ``now``: start inclusive, end exclusive."""
    if start is not None and start > now:
        return False
    if end is not None and now >= end:
        return False
    if at is not None and at > now:
        return False
    return True
