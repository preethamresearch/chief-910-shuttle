"""The four practice parts of the 9:10 shuttle.

Each module takes the same shape: ``index(tables)`` builds whatever lookup
the track needs, and ``answer(context, query)`` returns exactly the fields
that track's checker expects. Track 04 schedules instead of answering, so it
offers ``plan(context)`` and a capacity ``ceiling(context)`` to read the
result against.

    01 people   Which Priya Rao?            directory, people_queries
    02 memory   I asked you to forget        facts, memory_queries
    03 context  Can Dev print the sign?      blocks, context_queries
    04 rush     The 9:00 rush                jobs, events
"""

import json
from pathlib import Path

from . import context, memory, people, rush

# What each track reads, and what it writes one row per.
TRACKS = {
    "people": {"module": people, "tables": ("directory",),
               "queries": "people_queries",
               "fields": ("action", "user"),
               "title": "Which Priya Rao?"},
    "memory": {"module": memory, "tables": ("facts",),
               "queries": "memory_queries",
               "fields": ("gate", "note", "sources"),
               "title": "I asked you to forget"},
    "context": {"module": context, "tables": ("blocks",),
                "queries": "context_queries",
                "fields": ("action", "gate", "citations", "packed"),
                "title": "Can Dev print the sign?"},
    "rush": {"module": rush, "tables": ("jobs", "events"),
             "queries": None,
             "fields": ("user", "worker", "start_ms", "mode", "gate"),
             "title": "The 9:00 rush"},
}

__all__ = ["TRACKS", "read", "load", "rows", "people", "memory", "context", "rush"]


def read(folder, name):
    path = Path(folder) / (name + ".jsonl")
    with path.open(encoding="utf-8") as records:
        for line in records:
            if line.strip():
                yield json.loads(line)


def load(folder, track):
    """Read a track's input tables and build its lookup."""
    spec = TRACKS[track]
    tables = {name: list(read(folder, name)) for name in spec["tables"]}
    return spec["module"].index(tables)


def rows(folder, track, warn=None):
    """Yield the output rows for a track, ready to serialise.

    ``warn`` is called with a one-line message whenever a query could not
    be answered to the letter of the rules — never silently.
    """
    spec = TRACKS[track]
    built = load(folder, track)
    if track == "rush":
        plan = spec["module"].plan(built)
        if warn and not plan["feasible"]:
            warn("no schedule meets both deadlines: %d open users late, "
                 "%d past %d ms"
                 % (plan["open_late"], plan["over_deadline"],
                    spec["module"].DEADLINE_MS))
        for row in plan["rows"]:
            yield row
        return
    for query in read(folder, spec["queries"]):
        if track == "context":
            found = spec["module"]._resolve(built, query)
            if warn and found["squeezed"]:
                tight = found["squeezed"]
                warn("%s: the authorities cost %d against a budget of %d, so "
                     "%d citation(s) were dropped to keep the output valid"
                     % (query["q"], tight["wanted"], tight["budget"],
                        len(tight["dropped"])))
            answer = {field: found[field] for field in spec["fields"]}
        else:
            answer = spec["module"].answer(built, query)
        line = {"q": query["q"]}
        line.update({field: answer[field] for field in spec["fields"]})
        yield line
