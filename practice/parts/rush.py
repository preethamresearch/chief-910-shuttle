"""04 · rush — The 9:00 rush

At 09:00 every active account is due a personal brief and one in five also
opens the app. There are 24 workers and two hard deadlines: anyone who
opened the app needs the **full** brief within 120 s, and everyone must be
reached within 300 s. Full costs 1,200 ms, basic costs 250 ms, and the goal
is to maximise full deliveries without missing either deadline.

It is a bin-packing problem with a capacity ceiling, and at the 10,000
person size the ceiling binds. Total worker time is 24 x 300,000 ms. Spend
it on the failures you cannot avoid, then on the full briefs the open users
are owed, then buy as many upgrades as the remainder affords:

    196,000            490 first attempts that fail, 400 ms each
  + 9,800 x 250        everyone gets at least a basic brief
  + 950 x upgrades     the extra cost of full over basic
  <= 7,200,000

which leaves room for about 4,793 full briefs out of 9,800. The schedule
below lands within a few of that bound, so the shortfall is the capacity,
not the packing. At the 1,000-person size the ceiling is nowhere near, and
everybody gets full.

A job marked ``fail_first`` fails once for 400 ms, delivering nothing and
reporting no gate, then waits at least 2,000 ms *after that failure ends*
before retrying. The worker is free during the wait, so the gap costs
latency rather than capacity. Each person is delivered to exactly once.
"""

import heapq

WORKERS = 24
FAILURE_MS = 400
BACKOFF_MS = 2000
FULL_MS = 1200
BASIC_MS = 250
OPEN_DEADLINE_MS = 120000
DEADLINE_MS = 300000


def index(tables):
    jobs = {row["user"]: row for row in tables["jobs"]}
    opens = {row["user"] for row in tables["events"] if row["trigger"] == "open"}
    return {"jobs": jobs, "opens": opens, "order": sorted(jobs)}


def plan(context, workers=WORKERS,
         open_deadline=OPEN_DEADLINE_MS, deadline=DEADLINE_MS):
    """Schedule every brief, with as many full ones as the deadlines allow."""
    opens = [user for user in context["order"] if user in context["opens"]]
    others = [user for user in context["order"] if user not in context["opens"]]

    # Opens must be full, so the only choice is how many of the others to
    # upgrade. More upgrades is strictly more work, so feasibility is
    # monotonic and the largest affordable count can be found by halving.
    low, high, best = 0, len(others), None
    while low <= high:
        middle = (low + high) // 2
        built = _build(context, opens, others, middle, workers,
                       open_deadline, deadline)
        if built["feasible"]:
            best = built
            low = middle + 1
        else:
            high = middle - 1

    if best is None:
        # Not even all-basic fits. Return it anyway so the report says so
        # out loud rather than quietly dropping people.
        best = _build(context, opens, others, 0, workers,
                      open_deadline, deadline)
    return best


def _build(context, opens, others, upgrades, workers, open_deadline, deadline):
    jobs = context["jobs"]
    full = set(opens) | set(others[:upgrades])

    free = [(0, worker) for worker in range(workers)]
    heapq.heapify(free)
    rows = []
    ready = {}

    def mode_of(user):
        return "full" if user in full else "basic"

    # Failures first, and open users' failures before anyone else's, so
    # their 2-second backoff is already spent by the time the full briefs
    # start competing for workers.
    busy = 0
    finished = []
    open_late = 0

    # Open users are finished entirely before anyone else's work starts.
    # Their 120-second window is the binding constraint, and at 20 workers
    # it is binding to within half a second: letting the other 392 failed
    # attempts run first would spend 156,800 ms of that window on people
    # who have until 300 seconds, and 130 open users would miss.
    for group in (opens, others):
        for user in group:
            if not jobs[user]["fail_first"]:
                continue
            when, worker = heapq.heappop(free)
            rows.append({"user": user, "worker": worker, "start_ms": when,
                         "mode": mode_of(user), "gate": None})
            heapq.heappush(free, (when + FAILURE_MS, worker))
            ready[user] = when + FAILURE_MS + BACKOFF_MS
            busy += FAILURE_MS

        # Deliveries in order of when each becomes eligible, so the ones
        # still serving their backoff are reached last and the workers
        # never idle waiting on one. Within the same release, the long full
        # briefs go first and the 250 ms basics fill the tail: greedy list
        # scheduling can overshoot the ideal makespan by almost one task
        # length, and finishing on short tasks keeps that overshoot small
        # enough to buy back the last upgrades.
        for user in sorted(group, key=lambda name: (ready.get(name, 0),
                                                    name not in full, name)):
            span = FULL_MS if user in full else BASIC_MS
            when, worker = heapq.heappop(free)
            start = max(when, ready.get(user, 0))
            end = start + span
            rows.append({"user": user, "worker": worker, "start_ms": start,
                         "mode": mode_of(user), "gate": jobs[user]["gate"]})
            heapq.heappush(free, (end, worker))
            finished.append(end)
            busy += span
            if user in context["opens"] and (user not in full or end > open_deadline):
                open_late += 1

    finished.sort()
    spot = -(-len(finished) * 95 // 100)      # ceil, 1-based
    return {
        "rows": rows,
        "feasible": open_late == 0 and finished[-1] <= deadline,
        "workers": workers,
        "full": len(full),
        "jobs": len(jobs),
        "upgrades": upgrades,
        "opens": len(opens),
        "failures": sum(1 for job in jobs.values() if job["fail_first"]),
        "open_late": open_late,
        "over_deadline": sum(1 for end in finished if end > deadline),
        "p95_ms": finished[spot - 1],
        "last_ms": finished[-1],
        "busy_ms": busy,
        "capacity_ms": workers * deadline,
    }


def ceiling(context, workers=WORKERS, deadline=DEADLINE_MS):
    """The most full briefs the capacity could ever allow, ignoring packing.

    Every job costs at least a basic brief, every failure costs its 400 ms,
    and each upgrade from basic to full costs the 950 ms difference. What is
    left of the worker-time budget after the first two divides by the third.
    This is an upper bound on any schedule, so it is what the achieved count
    should be read against.
    """
    jobs = context["jobs"]
    failures = sum(1 for job in jobs.values() if job["fail_first"])
    floor = failures * FAILURE_MS + len(jobs) * BASIC_MS
    spare = workers * deadline - floor
    affordable = 0 if spare < 0 else min(len(jobs), spare // (FULL_MS - BASIC_MS))
    return {
        "failures": failures,
        "floor_ms": floor,
        "capacity_ms": workers * deadline,
        "max_full": int(affordable),
    }
