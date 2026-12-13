"""Chief — the shuttle assistant behind the WorkElate rider app.

``chief.store`` indexes one company size, ``chief.engine`` decides the four
result groups for one question, ``chief.explain`` turns a decision into
something a rider can act on, and ``chief.server`` serves the rider app.
"""

from .engine import decide
from .store import Store

__all__ = ["Store", "decide", "answers"]


def answers(folder):
    """Yield one graded row per question in a data folder, in file order."""
    from .store import read

    store = Store.load(folder)
    for question in read(folder, "questions"):
        groups, _ = decide(store, prepare(question))
        yield dict(groups, q=question["id"])


def prepare(question):
    """Normalise a raw question row into what the engine expects.

    Read defensively. The checker wants one output row per question, so a
    question missing a field has to become an unanswerable question rather
    than a crash — losing one row's four groups beats losing the file.
    """
    from .timeline import instant

    return {
        "id": question.get("id"),
        "org": question.get("org"),
        "login": question.get("login"),
        "now": instant(question.get("at")),
        "text": question.get("text") or "",
    }
