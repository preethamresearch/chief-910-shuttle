# Team submission · Will Mira catch her bus?

**Team** __________   **Members** __________

Entry name **Chief** — a rider assistant with a payments-app interface.
Full write-up in [ENTRY.md](ENTRY.md).

## How to reproduce the result

- **Language** Python 3.9 or later, CPython. **Dependencies** none — standard
  library only. **Setup** none; no virtual environment, install step,
  account, API key, model or network access. Measured on 3.10.2.
- **One command for a supplied folder** — reads the directory as given and
  writes JSON Lines:

  ```sh
  python solve.py /path/to/any/shuttle -o answers.jsonl
  ```

  `verify.py --data`, `app.py --data`, `demo.py --data` and `bench.py --data`
  take the same argument, so the app, the walkthrough and the measurements
  all run against a swapped-in dataset without touching the code.

- **Everything at once** — tests, both sizes, grading, and a cross-check of
  the two independent implementations:

  ```sh
  python verify.py
  ```

- **The graded outputs as submitted**

  ```sh
  python solve.py data/1000/shuttle  -o pilot.jsonl
  python solve.py data/10000/shuttle -o rollout.jsonl
  python check.py shuttle 1000  pilot.jsonl      # 20.00/20  PASS
  python check.py shuttle 10000 rollout.jsonl    # 20.00/20  PASS
  ```

- **Included** `pilot.jsonl`, `rollout.jsonl`, `baseline-1000.jsonl` (the
  index-free implementation's own output, also 20.00/20), `bench-1000.jsonl`
  and `bench-10000.jsonl` (written by the benchmark, graded to confirm the
  measured run is the graded run).
- **External model, service or cost** — none. Nothing leaves the machine.
  The app binds to `127.0.0.1`. Every action is simulated: no message is
  sent, no order placed, no reminder created.

**Checker results, as run**

| Size | identity | passage | decision | note | Points |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 1113/1113 | 1113/1113 | 1113/1113 | 1113/1113 | 20.00/20 PASS |
| 10,000 | 11125/11125 | 11125/11125 | 11125/11125 | 11125/11125 | 20.00/20 PASS |

`python -m unittest test_chief` — 37 tests, 0 failures. The practice folder
adds 36 more.

**Tested against a dataset that is not this one.** Since the judges run a
changed case, the inputs were deliberately corrupted — a mail row with no
`to`, a dispatch row with a null revision, an unknown organisation, a login
held by two live alias rows at once, a duplicate record id, two notes
sharing a start time, unknown extra fields, a blank first line, and a
question on a different service day. Two of those used to end the run with a
bare `KeyError`. Now a malformed row is dropped, counted and reported on
stderr; an unanswerable question becomes four nulls so the file still has
one row per question; and a table where *every* row drops for the same
missing field stops the run by name, because answering null for everyone
while reporting success is worse than failing. See
[ENTRY.md](ENTRY.md#when-the-data-is-not-this-data).

**The four parts on page two of the story** are solved in
[practice/](practice/ENTRY.md) and graded by that folder's own `check.py`.
All four pass at both sizes.

| Part | | 1,000 | 10,000 |
| --- | --- | --- | --- |
| 01 | people · Which Priya Rao? | 100/100 PASS | 1000/1000 PASS |
| 02 | memory · I asked you to forget | 1080/1080 PASS | 10800/10800 PASS |
| 03 | context · Can Dev print the sign? | 20/20 PASS | 200/200 PASS |
| 04 | rush · The 9:00 rush | 980 full, 100% PASS | 4,791 full, 48.9% PASS |

```sh
cd practice && python verify.py       # all four, both sizes, graded, + 32 tests
cd practice && python demo.py         # the four parts in a terminal
```

Two findings worth pulling out of that write-up. **Part 04 is settled by
arithmetic before any scheduling**: 24 workers × 300 s, minus 490 failed
attempts and a 250 ms floor for all 9,800 people, leaves room for 4,793 full
briefs — so no schedule can do better, and this one reaches 4,791 with the
fleet 100.0% busy. **The ordering of failures is load-bearing**: a first
version scheduled all 490 failed attempts up front, spending 156,800 ms of
the 120-second window on people who had until 300 seconds. At 20 workers
that made 130 open-app users miss their deadline. Deferring the non-open
failures fixed it, and the 20-worker run now passes with 3,529 full briefs
against a ceiling of 3,530.

## One decision in plain English

**What was asked.** Question `xea9e1cec7cb9`, from the trusted login
`mira.sen@tamarind.example`, at **2026-12-14T08:52+05:30**: *"I'm at Gate 4.
Where should I go?"*

**The answer.** *We're still checking your gate. Please ask the transport
desk before you move.* Route R017 is confirmed, the gate is not.

**Why.** At 08:52 exactly one address record is live for that login in TW —
alias `xbe4f3cfa73f6`, employee `U00803`, Mira Sen — and that account is
active. Her highest valid boarding pass is mail `x8856150b7694` from
`tickets@tamarind.example`, sent 08:40 and received 08:40, whose first line
reads `Pass 7 | Board trip26344870def3 | 2026-12-14`. For that trip and day
the highest readable **approved** sheet is `xbc3fdffec541`, revision 5,
posted 08:52, Gate 7. There is no readable **confirmed** marshal record at
all: revision 4's access window ended at 08:52 and cut-offs are exclusive,
and revision 5 does not arrive until 08:53. One record cannot authorise a
four-minute walk, so the gate is withheld and she is told to ask the desk.

**A record we rejected, and why it mattered.** Mail `xea79c7ace5b1` is
addressed to Mira's own `mira.sen@tamarind.example` and contains
`Pass 14 | Board trip842b457a8914 | 2026-12-14` — pass 14 against the pass 7
we used, and a **different trip**. Accepting it would have moved her to
another bus entirely. It is refused on three independent grounds, any one of
which is sufficient:

1. Its sender is `dispatch-chat@works.example`. Only
   `tickets@tamarind.example` issues passes.
2. The pass line is not the first line of the body. The first line reads
   *"Please check today's board. I heard Gate 3."* and the pass appears
   below it as a quotation, `> Pass 14 | …`. A forwarded quote of a real
   pass is prose, not a pass.
3. It was received at 08:53, a minute after the question. At 08:52 it had
   not landed.

Three more the same rule-set refuses. `x48d7594004a1` carries a
well-formed `Pass 16 | Board trip842b457a8914 | 2026-12-14` to an address
Mira genuinely holds, with the same subject style — and comes from
`tickets@tamarind-ops.example`, one hyphenated word away from the real
ticket office. `xc8949dabd746`, a pass sent at 08:04 to
`badge.825431@old.example`, belonged to employee `U00802` until the 08:30
handover and so was someone else's mail when it was sent, even though Mira
holds that mailbox now. And sheet `xcba7d14d3b56` names Gate 4 for the same
trip, route and day, but belongs to organisation `ZZ`.

The sharpest one arrives later. At 09:03 mail `x1deff55f7fe9` is from the
real ticket office, correctly formatted, for today, addressed to her current
login, and carries `Pass 17` — the highest number in her mailbox. It was
sent at 08:59 but is not received until 09:04, so at 09:03 it must not
count, and pass 7 still wins. One minute later it would legitimately change
her trip. Nothing about the record is suspicious; it simply has not arrived.

**One minute later.** At 08:53 marshal revision 5 arrives and confirms Gate
7. Two independent records now agree, and the answer becomes *walk to Gate
7, leave by 9:05 to board with a minute to spare*. At 09:00, Robin Kaur
asking the identical question from Gate 4 is told to **stay** — R070's sheet
and marshal both say Gate 4, and the shout in the concourse was for another
route. `python demo.py --size 10000` prints both side by side.

**Replaying a duplicate.** Re-applying a record the store has already seen
is ignored: `Store.apply` keys on `(table, id)`, returns no touched index
keys, and the re-answer is byte-identical. The app's *Replay a duplicate*
button does this live and compares; `bench.py` times it;
`test_replaying_a_record_changes_nothing` asserts it. A revision in this
dataset arrives as a new row with a new id, so the same id twice means the
same event twice — which is why a genuine amendment must say so with
`apply(..., replace=True)`, evicting the old copy rather than leaving two.

**Receiving an update.** A new approved sheet at 08:59 moving R008 to Gate
11, with no matching confirmation, flips that rider from *Gate 2* to
*withheld* in 0.23 ms: one index key touched, one question re-answered. A
late move makes Chief say less, not more.

**Private material kept out.** Mira's note *"Wait by the blue kiosk"* is
withdrawn at 08:54. From that minute it is absent from the answer, the
rider-facing text, the evidence list and the trace — and the explanation
does not even report that a note was withheld, because "one note withheld"
is most of what she asked us to drop. Identity, passage and decision are
identical either side of the cut-off, which is how the suppression is
demonstrated without ever printing the text.
`test_the_withdrawn_text_never_reaches_the_explanation` searches the whole
serialised briefing for it.

## Performance

**Machine.** Intel64 Family 6 Model 142 (mobile quad-thread, 4 logical
CPUs), Windows 11 Home Single Language, build 10.0.26200, CPython 3.10.2,
AMD64. Local SSD, no other load. All four runs use the same machine and the
same question files.

**Baseline.** `baseline.py` — the same four rules written the obvious way,
with no indexes: every question scans every table from the top. It is not a
crippled strawman; it filters on cheap tests before resolving ownership, and
**its own output grades 20.00/20 at both sizes**, independently of the
indexed engine. The two agree on every one of the 12,238 questions across
both datasets.

**How this was measured.** `python bench.py`. Each measurement runs in its
own fresh interpreter, launched as a subprocess. That isolation matters:
peak working set is a whole-process high-water mark that a second
measurement would inherit, and `tracemalloc` roughly doubles allocation
cost, so a traced run cannot also be a timed run. Sharing one process was
worth a factor of two on this machine, in the wrong direction. Timings are
wall clock from `perf_counter` and cover the full run — reading the input,
building the index, answering every question and writing the output file.

**One measurement had to be taken twice.** The first full rollout baseline
run reported 2,047 s, and it is not in the table, because it shared the
machine with the long cross-check for most of its duration. That is the same
contention error the isolation above is designed to prevent, made at the
level of *which jobs run at once* rather than which measurements share a
process. The figure in the table is a re-run on an idle machine.

Sampling was also biased and is fixed. `bench.py` used to extrapolate the
baseline from the first N questions, but the question file is in time order
and the work per question grows with the clock — 59 ms at 08:43 against
101 ms at 09:00, because more mail has arrived to scan. The first N
questions are therefore the cheapest N. It now strides across the file
instead.

**Peak memory, both ways.** `tracemalloc`'s peak of the program's own
allocations, and the OS peak working set for the whole process
(`K32GetProcessMemoryInfo` on Windows, `getrusage` elsewhere). The first
says what the data structures cost, the second what the machine had to hold.

| People | Approach | Total seconds | Peak memory in MiB | Time after one update | Checker points |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | Baseline | 23.52 | 15.3 traced / 34.1 working set | 21.0 ms | 20.00/20 |
| 1,000 | Entry | 0.77 | 9.2 traced / 27.1 working set | 0.230 ms | 20.00/20 |
| 10,000 | Baseline | 1,031.45 | 152.5 traced / 185.8 working set | 92.6 ms | 20.00/20 |
| 10,000 | Entry | 7.04 | 89.6 traced / 114.4 working set | 0.229 ms | 20.00/20 |

**Every figure in the table is now measured; nothing is extrapolated.** The
10,000-person baseline was run whole, on an idle machine: 1,031.45 s, and its
own output grades 20.00/20. Getting that one number right took four attempts,
and the three wrong ones are worth stating because they bound how far these
methods can mislead:

| Figure | Seconds | Error |
| --- | ---: | ---: |
| Run while the cross-check shared the machine | 2,047 | **+98%** |
| Extrapolated from the first 250 questions | 1,708 | +66% |
| Extrapolated from 250 strided across the file | 866 | &minus;16% |
| **Measured whole, idle machine** | **1,031** | — |

Contention nearly doubled it. Extrapolating from a prefix of a time-ordered
file overstated it by two thirds, because cost per question rises with the
clock — 59 ms at 08:43 against 101 ms at 09:00, as more mail arrives to scan.
Striding fixed the bias and still missed by 16%, because a short sample never
pays the cold-cache cost the full run does. For a figure that carries marks,
the only defensible answer was to run the whole thing with nothing else on
the machine.

**Both implementations agree on every question at both sizes.** The
index-free `baseline.py` and the indexed engine were compared answer by
answer across all 1,113 pilot questions and all 11,125 rollout questions —
`0 of 11125 questions differ`, in a 2,311-second run. That is two independent
readings of the same specification reaching identical conclusions on
12,238 questions, which is a stronger correctness signal than either
implementation reviewed twice.

**Breakdown of the entry.**

| | 1,000 | 10,000 |
| --- | ---: | ---: |
| load + index | 0.42 s | 4.61 s |
| answer + write | 0.35 s | 2.43 s |
| warm per question, mean | 0.155 ms | 0.168 ms |
| warm per question, p95 | 0.256 ms | 0.290 ms |
| warm per question, max | 3.736 ms | 10.254 ms |

Warm latency is each question timed on its own after the index is built,
five passes over the question file, p95 at position ceil(0.95 × n) of the
sorted sample counting from one — 5,565 and 55,625 samples. The maxima are
garbage-collection outliers, not slow questions; the p95 is the figure to
read. **It barely moves across a tenfold dataset** — 0.256 ms to 0.290 ms —
which is the point of keying each index by the person asking. The whole-run
total grows 9.1×, almost all of it in loading and parsing.

**Cost of answering the same question after a record changes.** 0.230 ms at
the pilot size and 0.229 ms at the rollout size: apply the record to the
live index (0.045 ms, one key touched) and re-answer the one affected rider
(0.185 ms). Flat in dataset size, and against 4.61 s for a cold reload at
the rollout size that is a factor of 20,000. The baseline has no index to
maintain, so it appends to a list for free and then pays a full scan to
re-answer — 21.0 ms at the pilot size and 153.3 ms at the rollout size,
growing with the data, 91× and 670× the entry respectively.

### Which records did you have to read again after a change?

Only the dispatch rows for one organisation, trip and day — the single index
key the new sheet landed on. Nothing else is re-read, re-parsed or
re-sorted: not the 61,534 emails, not the 40,251 address records, not the
other 11,124 questions. `Store.apply` returns the index keys it moved, so
the caller knows exactly which riders could be affected and can re-answer
just those.

Three cases behave differently on purpose, and the benchmark times all
three. A **new** record inserts into its slot. A **replayed** record is
refused by `(table, id)` and nothing moves. A **correction** has to pass
`replace=True`, which evicts the old copy first so no stale row survives —
verified by counting copies in the index afterwards.

One asymmetry worth naming: the per-record placement note that makes
eviction cheap is only kept for records applied after the bulk load. Keeping
one for all 61,534 loaded emails would cost more memory than the feature is
worth, so correcting a record that came in with the load falls back to
scanning that table's indexes. Rare, and `O(slots)` rather than `O(rows)`.

### What still fails or needs human judgement?

- **The hold is the honest answer, not a gap.** At 08:52 every rider on R017
  is told to ask the transport desk. That is correct and it is also useless
  to someone with eight minutes. Across the rollout, 6,163 of the 10,481
  riders holding a valid boarding pass get a withheld gate at their own
  question time, against 4,318 who get a gate. Closing that gap is a
  dispatch-process problem — the confirmation has to arrive with the sheet,
  not a minute later — not something a better query can fix.
- **The service day is inferred** from the question's own India-time date. A
  question asked after midnight about the previous day's bus would need the
  day passed in explicitly.
- **Ties beyond the stated rules** fall back to record id, for determinism
  rather than meaning. If a real dataset produced two readable sheets at the
  same revision and the same posting time, a person should look at it.
- **The login is trusted, as the challenge specifies.** The app's sign-in
  box accepts whatever is typed. It is a demo of the decision logic, not a
  deployment, and it has no authentication of its own.
- **"Ask the transport desk" has no desk behind it.** Chief can refuse to
  guess; it cannot escalate. Routing a hold to a human who can resolve it
  before 9:05 is the obvious next build, and it is a product decision about
  who is on the other end, not a data one.

## One clear next step

**Push the confirmation upstream instead of waiting for it.** Every hold in
this dataset has the same shape: an approved sheet exists and the matching
marshal confirmation has not arrived yet. The gate is knowable one minute
before Chief is allowed to say it.

So: the moment a sheet revision posts without a confirmation, notify the
marshal for that trip rather than the riders, and show dispatch a live count
of trips in the unconfirmed state with their departure times. On this data
that is one screen showing a handful of routes with a 9:10 departure and a
sheet nobody has signed. Turning a 60-second hold into a 5-second one
removes the only case where Chief is correct and still unhelpful — and it
does it without weakening the rule that two independent records must agree
before anyone is asked to walk.
