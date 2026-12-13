#!/usr/bin/env python3
"""Measure the entry, the baseline, and the cost of one live change.

    python bench.py                       # both sizes, entry and baseline
    python bench.py --size 1000
    python bench.py --skip-baseline
    python bench.py --data path/to/shuttle

Each measurement runs in its own fresh interpreter, launched as a subprocess
of this one.  That matters for two reasons: peak working set is a
whole-process figure, so a second measurement in the same process inherits
the first one's high-water mark; and ``tracemalloc`` roughly doubles the
cost of every allocation, so a traced run cannot also be a timed run.
Sharing a process between measurements was good for a factor of two on this
machine, in the wrong direction.

What comes out, per size:

  total seconds      wall clock for load + index + answer + write, end to end
  peak memory        two figures, because they answer different questions:
                     tracemalloc's peak of this program's own allocations,
                     and the OS peak working set for the whole process
  warm latency       per-question cost once the index is built, with p95
  update cost        apply one new record to the live index and re-answer
  duplicate cost     replay a record already seen; the answer must not move
  correction cost    amend a record in place, leaving no stale copy

The baseline is ``baseline.py``: the same four rules with no indexes.  At
the 10,000-person size it is sampled rather than run whole, and the sampled
figure is labelled as an estimate rather than quietly scaled.
"""

import argparse
import json
import statistics
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from chief import prepare                                  # noqa: E402
from chief.console import plain, setup                     # noqa: E402
from chief.engine import decide                            # noqa: E402
from chief.store import Store, read                        # noqa: E402

GROUPS = ("identity", "passage", "decision", "note")
BASELINE_SAMPLE = 250
WARM_PASSES = 5
RICH = setup()


def say(text=""):
    print(plain(text, RICH))


# ------------------------------------------------------------- memory

def peak_rss_mib():
    """Operating-system peak working set for this process, or None.

    Reported separately from tracemalloc because the two measure different
    things: tracemalloc counts bytes this program asked for, the working set
    counts what the OS actually held, interpreter included.
    """
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD),
                            ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            counters = Counters()
            counters.cb = ctypes.sizeof(counters)

            # GetCurrentProcess returns a pseudo handle of -1. Without an
            # explicit restype ctypes hands it over as a 32-bit int and the
            # call fails on a 64-bit build.
            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            handle = kernel32.GetCurrentProcess()

            # The export lives in kernel32 on current Windows and in psapi
            # on older builds; try both before giving up.
            for library, name in ((kernel32, "K32GetProcessMemoryInfo"),
                                  (ctypes.WinDLL("psapi"), "GetProcessMemoryInfo")):
                probe = getattr(library, name, None)
                if probe is None:
                    continue
                probe.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters),
                                  wintypes.DWORD]
                probe.restype = wintypes.BOOL
                if probe(handle, ctypes.byref(counters), counters.cb):
                    return counters.PeakWorkingSetSize / 1048576
            return None
        except Exception:
            return None
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux reports KiB, macOS reports bytes.
        return peak / 1024 if sys.platform.startswith("linux") else peak / 1048576
    except Exception:
        return None


# ------------------------------------------------- measurements (workers)

def _full_pass(folder, out):
    """One complete run: load, index, answer every question, write the file."""
    began = time.perf_counter()
    store = Store.load(folder)
    indexed = time.perf_counter()

    rows = 0
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        for question in read(folder, "questions"):
            groups, _ = decide(store, prepare(question))
            line = {"q": question["id"]}
            line.update({name: groups[name] for name in GROUPS})
            handle.write(json.dumps(line, allow_nan=False, ensure_ascii=False) + "\n")
            rows += 1
    done = time.perf_counter()
    return store, rows, began, indexed, done


def work_entry_time(folder, out, _sample):
    _, rows, began, indexed, done = _full_pass(folder, out)
    return {"rows": rows, "load": indexed - began,
            "answer": done - indexed, "total": done - began,
            "rss_mib": peak_rss_mib()}


def work_entry_memory(folder, out, _sample):
    tracemalloc.start()
    _full_pass(folder, out)
    traced = tracemalloc.get_traced_memory()[1] / 1048576
    tracemalloc.stop()
    return {"traced_mib": traced}


def work_warm(folder, _out, _sample):
    """Per-question latency once the index is warm, and its p95.

    Each question is timed on its own, five passes over the file, p95 taken
    at position ceil(0.95 x n) of the sorted sample counting from one.
    """
    store = Store.load(folder)
    questions = [prepare(question) for question in read(folder, "questions")]
    samples = []
    for _ in range(WARM_PASSES):
        for question in questions:
            began = time.perf_counter()
            decide(store, question)
            samples.append(time.perf_counter() - began)
    samples.sort()
    spot = -(-len(samples) * 95 // 100)      # ceil, 1-based
    return {"n": len(samples),
            "mean_ms": statistics.fmean(samples) * 1000,
            "p95_ms": samples[spot - 1] * 1000,
            "max_ms": samples[-1] * 1000}


def work_update(folder, _out, _sample):
    """What one new record costs, what a replay costs, what a fix costs.

    The change is a real one from the story: the transport team moves a
    route again after the morning briefing has already gone out, and nobody
    has confirmed the new gate.
    """
    store = Store.load(folder)
    subject = None
    for question in read(folder, "questions"):
        if question["at"] < "2026-12-14T09:00+05:30":
            continue          # the change has to land before the rider asks
        ready = prepare(question)
        groups, _ = decide(store, ready)
        if groups["decision"] and groups["decision"]["gate"] is not None:
            subject = (ready, groups)
            break
    if subject is None:
        return None
    ready, before = subject

    fresh = {"id": "bench-sheet-move", "org": ready["org"],
             "trip": before["passage"]["trip"],
             "route": before["decision"]["route"], "day": "2026-12-14",
             "at": "2026-12-14T08:59+05:30", "revision": 99,
             "kind": "sheet", "status": "approved", "gate": 11,
             "access_ends": None, "departure": "09:10"}

    clock = time.perf_counter
    t0 = clock()
    touched = store.apply("dispatch", fresh)
    t1 = clock()
    after, _ = decide(store, ready)
    t2 = clock()

    t3 = clock()
    again = store.apply("dispatch", dict(fresh))
    t4 = clock()
    replayed, _ = decide(store, ready)
    t5 = clock()

    t6 = clock()
    store.apply("dispatch", dict(fresh, gate=12), replace=True)
    t7 = clock()
    fixed, _ = decide(store, ready)
    t8 = clock()
    copies = sum(1 for row in store.dispatch[(ready["org"], fresh["trip"],
                                              "2026-12-14")]
                 if row["id"] == "bench-sheet-move")

    return {
        "question": ready["id"], "route": before["decision"]["route"],
        "gate_before": before["decision"]["gate"],
        "gate_after": (after.get("decision") or {}).get("gate"),
        "keys_touched": len(touched),
        "apply_ms": (t1 - t0) * 1000,
        "reanswer_ms": (t2 - t1) * 1000,
        "update_total_ms": (t2 - t0) * 1000,
        "duplicate_ignored": not again,
        "duplicate_ms": (t4 - t3) * 1000,
        "duplicate_total_ms": (t5 - t3) * 1000,
        "duplicate_identical": json.dumps(after, sort_keys=True)
                               == json.dumps(replayed, sort_keys=True),
        "correct_ms": (t7 - t6) * 1000,
        "correct_total_ms": (t8 - t6) * 1000,
        "correct_copies": copies,
        "correct_sheet": (fixed.get("decision") or {}).get("sheet"),
    }


def work_baseline(folder, _out, sample):
    import baseline as slow

    began = time.perf_counter()
    tables = {name: list(read(folder, name))
              for name in ("staff", "aliases", "mail", "dispatch", "notes")}
    questions = list(read(folder, "questions"))
    total = len(questions)
    if sample and total > sample:
        # Stride across the file, never take a prefix. The questions are in
        # time order and the work per question grows with the clock — more
        # mail has arrived to scan by 9:00 than by 8:43 — so the first N
        # questions are the cheapest N. Sampling a prefix here understated
        # the measured rollout baseline by 17%.
        step = total / sample
        questions = [questions[int(index * step)] for index in range(sample)]
    loaded = time.perf_counter()

    for question in questions:
        row = slow.answer(tables, question)
        json.dumps(dict(row, q=question["id"]), allow_nan=False)
    done = time.perf_counter()

    answered = done - loaded
    whole = len(questions) == total
    each = answered / len(questions)
    return {
        "rows": len(questions), "of": total,
        "load": loaded - began, "answer": answered, "total": done - began,
        "each_ms": each * 1000,
        # No index to maintain: a new record is appended to a list, then the
        # next answer pays another full scan.
        "update_total_ms": each * 1000,
        "estimated_total": None if whole else (loaded - began) + each * total,
        "measured_whole": whole,
        "rss_mib": peak_rss_mib(),
    }


def work_baseline_memory(folder, _out, _sample):
    tracemalloc.start()
    tables = {name: list(read(folder, name))
              for name in ("staff", "aliases", "mail", "dispatch", "notes")}
    tables["questions"] = list(read(folder, "questions"))
    traced = tracemalloc.get_traced_memory()[1] / 1048576
    tracemalloc.stop()
    return {"traced_mib": traced}


WORKERS = {
    "entry-time": work_entry_time,
    "entry-memory": work_entry_memory,
    "warm": work_warm,
    "update": work_update,
    "baseline": work_baseline,
    "baseline-memory": work_baseline_memory,
}


# ----------------------------------------------------------------- driver

def measure(kind, folder, out, sample):
    """Run one measurement in a fresh interpreter and read back its JSON."""
    # Always pass --sample, with 0 meaning "the whole file". Leaving it off
    # would let the worker fall back to this module's default and sample a
    # run the parent asked to measure whole.
    argv = [sys.executable, str(HERE / "bench.py"), "--worker", kind,
            "--data", str(folder), "--out", str(out),
            "--sample", str(sample or 0)]
    done = subprocess.run(argv, capture_output=True, text=True,
                          encoding="utf-8", cwd=str(HERE))
    if done.returncode != 0:
        say("  measurement %s failed:" % kind)
        say((done.stderr or "").strip()[-800:])
        return None
    for line in reversed((done.stdout or "").splitlines()):
        if line.startswith("{") or line == "null":
            return json.loads(line)
    return None


def report(label, folder, skip_baseline, sample):
    say("")
    say("=" * 72)
    say(label)
    say("  %s" % folder)
    say("=" * 72)

    out = HERE / ("bench-%s.jsonl" % label.split("-")[0].strip().replace(" ", ""))
    timed = measure("entry-time", folder, out, None)
    memory = measure("entry-memory", folder, out, None)
    warm = measure("warm", folder, out, None)
    change = measure("update", folder, out, None)
    if timed is None:
        return

    counts = Store.load(folder).counts
    say("  input        " + "  ".join("%s %d" % item for item in counts.items()))
    say("  questions    %d" % timed["rows"])
    say("")
    say("  ENTRY (indexed)")
    say("    load + index      %7.2f s" % timed["load"])
    say("    answer + write    %7.2f s" % timed["answer"])
    say("    total             %7.2f s" % timed["total"])
    if memory:
        say("    peak traced       %7.1f MiB   (tracemalloc, own allocations)"
            % memory["traced_mib"])
    if timed.get("rss_mib"):
        say("    peak working set  %7.1f MiB   (OS, interpreter included)"
            % timed["rss_mib"])
    if warm:
        say("    warm per question %7.3f ms mean, %.3f ms p95, %.3f ms max  (%d samples)"
            % (warm["mean_ms"], warm["p95_ms"], warm["max_ms"], warm["n"]))

    if change:
        say("")
        say("  ONE LIVE CHANGE  (%s moved to Gate 11 at 8:59, unconfirmed;"
            % change["route"])
        say("                    the rider asks at 9:00 or later)")
        say("    apply to index    %7.3f ms   (%d index key(s) touched)"
            % (change["apply_ms"], change["keys_touched"]))
        say("    re-answer rider   %7.3f ms   gate %s -> %s"
            % (change["reanswer_ms"], change["gate_before"],
               "withheld" if change["gate_after"] is None else change["gate_after"]))
        say("    total             %7.3f ms   versus %.2f s for a cold reload"
            % (change["update_total_ms"], timed["load"]))
        say("    replay duplicate  %7.3f ms   %s, answer %s"
            % (change["duplicate_total_ms"],
               "ignored by the index" if change["duplicate_ignored"]
               else "APPLIED AGAIN",
               "byte-identical" if change["duplicate_identical"] else "CHANGED"))
        say("    correct in place  %7.3f ms   %d copy in the index afterwards"
            % (change["correct_total_ms"], change["correct_copies"]))

    if skip_baseline:
        say("")
        say("  BASELINE         skipped")
        return

    base = measure("baseline", folder, out, sample)
    base_memory = measure("baseline-memory", folder, out, None)
    if base is None:
        return
    say("")
    say("  BASELINE (no indexes, same rules)")
    say("    load              %7.2f s" % base["load"])
    if base["measured_whole"]:
        say("    answer %5d q    %7.2f s" % (base["rows"], base["answer"]))
        say("    total             %7.2f s   = %.0fx the entry"
            % (base["total"], base["total"] / timed["total"]))
    else:
        say("    answer %5d of %d %6.2f s   (sampled, not the whole file)"
            % (base["rows"], base["of"], base["answer"]))
        say("    estimated total   %7.0f s   EXTRAPOLATED, not measured"
            % base["estimated_total"])
        say("                                = about %.0fx the entry"
            % (base["estimated_total"] / timed["total"]))
    if base_memory:
        say("    peak traced       %7.1f MiB" % base_memory["traced_mib"])
    if base.get("rss_mib"):
        say("    peak working set  %7.1f MiB" % base["rss_mib"])
    if change:
        say("    after one change  %7.1f ms   append to a list, then a full "
            "scan to re-answer" % base["update_total_ms"])
        say("                                = %.0fx the entry's %.3f ms"
            % (base["update_total_ms"] / change["update_total_ms"],
               change["update_total_ms"]))


def main():
    cli = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--size", choices=["1000", "10000"], action="append")
    cli.add_argument("--data", type=Path, help="one folder, overriding --size")
    cli.add_argument("--out", type=Path, help="where a worker writes its answers")
    cli.add_argument("--skip-baseline", action="store_true")
    cli.add_argument("--sample", type=int, default=BASELINE_SAMPLE,
                     help="baseline questions at the 10,000 size (0 = all)")
    cli.add_argument("--worker", choices=sorted(WORKERS),
                     help=argparse.SUPPRESS)
    args = cli.parse_args()

    if args.worker:
        out = args.out or (HERE / "bench-worker.jsonl")
        print(json.dumps(WORKERS[args.worker](args.data, out, args.sample)))
        return

    say("Chief benchmark · python %s on %s" % (sys.version.split()[0], sys.platform))
    say("Each measurement runs in its own fresh interpreter.")

    if args.data:
        report("custom", args.data, args.skip_baseline, args.sample or None)
        return

    for size in (args.size or ["1000", "10000"]):
        report("%s-person %s" % (size, "pilot" if size == "1000" else "rollout"),
               HERE / "data" / size / "shuttle", args.skip_baseline,
               None if size == "1000" else (args.sample or None))

    say("")
    say("Written: %s — grade them with check.py"
        % ", ".join("bench-%s.jsonl" % size for size in (args.size or ["1000", "10000"])))


if __name__ == "__main__":
    main()
