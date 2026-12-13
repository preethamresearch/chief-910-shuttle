# Chief · the 9:10 shuttle

An offline rider assistant for the WorkElate challenge *Will Mira catch her
bus?*  Python 3.9+, standard library only, no account, API key, model or
network call.  Every action is simulated: nothing is sent, ordered or
scheduled.

Two riders stand at Gate 4 at 9:00. One has four minutes of walking between
them and a bus that leaves at 9:10, and there is no time to walk back. The
whole job is to tell each of them the right thing, and to say nothing at all
when the records do not support an answer.

```
8:43  Mira · R017   Gate 4      the sheet and the boarding staff agree
8:52  Mira · R017   —           the sheet moved, nobody has confirmed it
8:53  Mira · R017   Gate 7      the boarding staff caught up
9:00  Mira · R017   Gate 7      walk, leave by 9:05
9:00  Robin · R070  Gate 4      stay, the shout was for another route
```

---

## Run it

```sh
# everything at once: tests, both sizes, graded, both implementations compared
python verify.py

# answer every question in a folder, for the checker
python solve.py data/1000/shuttle  -o pilot.jsonl
python solve.py data/10000/shuttle -o rollout.jsonl
python check.py shuttle 1000  pilot.jsonl      # 20.00/20  PASS
python check.py shuttle 10000 rollout.jsonl    # 20.00/20  PASS

# the rider app, in a payments-app interface
python app.py --size 1000            # http://127.0.0.1:8710
python app.py --size 10000

# the story in a terminal, six scenes
python demo.py
python demo.py --size 10000          # Mira and Robin side by side

# measurements, and the same rules without indexes for comparison
python bench.py
python baseline.py data/1000/shuttle --agree

# the rules that are easy to get wrong
python -m unittest test_chief -v
```

**One command for a fresh data folder.** `solve.py` takes a directory path
and reads it as given. Point it at any folder holding `questions.jsonl` plus
the five input tables and it writes JSON Lines to stdout or to `-o`:

```sh
python solve.py /path/to/any/shuttle -o answers.jsonl
```

`verify.py --data` does the same and then checks the output's shape, since a
supplied folder has no fingerprints to grade against:

```sh
python verify.py --data /path/to/any/shuttle -o answers.jsonl
```

`app.py --data`, `demo.py --data` and `bench.py --data` take the same
argument, so the app, the walkthrough and the measurements all run against a
swapped-in dataset without touching the code.

---

## What it decides

Four groups per question, each answered only from records visible at the
instant the question was asked.

| Group | The question it answers | When it reports nothing |
| --- | --- | --- |
| `identity` | which active employee holds this login right now | no single live alias row, or the account is deactivated — then all four groups are null |
| `passage` | the rider's highest valid boarding pass | no pass from the ticket office has both left and landed |
| `decision` | the gate, and the two records that authorise it | no readable confirmation, or the two records disagree |
| `note` | the rider's own latest note | none active, or they asked to forget it |

A cancelled pass keeps its proof and reports no trip; with no trip there is
nothing to look a gate or a note up against, so both are null.

## The traps, and the rule that refuses each

The dataset is built so the obvious answer is wrong. Each of these is a
wrong answer it actively offers:

| What it offers | Why it is refused |
| --- | --- |
| 29 active employees named Mira Sen (7 in the pilot) | names never match anything; only the trusted login does |
| `MIRA.SEN@TAMARIND.EXAMPLE` | addresses compare case-insensitively |
| `badge.825431@old.example`, which changed owner at 8:30 | the recipient is resolved at the **sent** time, so passes sent before the handover belong to the previous owner |
| `tickets@tamarind-ops.example`, same subject lines | one sender issues passes, and it is not that one |
| `> Pass 14 \| Board …` quoted in a forwarded chat | a pass is only a pass on the first line of the body |
| `Pass 8 \| Board … \| 2026-12-13` | the pass line's date must be the service day |
| a pass sent at 7:11 that lands at 8:58 | both sent and received must be at or before the question |
| organisation `ZZ`, same addresses, same employee keys, same route codes | every lookup is keyed by the question's own organisation |
| sheet revision 6, `status: draft` | only an **approved** sheet and a **confirmed** marshal authorise a gate |
| sheet revision 8, posted at 9:10, back to Gate 4 | a record posted in the future has no effect before its own time |
| marshal revision 7, posted 8:54, `access_ends` 8:54 | cut-offs are exclusive, so that row is never readable, whatever its revision number |
| the gate written in the rider's own email | an email's gate cannot authorise movement |

The 8:52 minute is the whole challenge in one row. The approved sheet has
moved R017 to Gate 7, the previous marshal confirmation's access ended at
8:52, and the new one does not arrive until 8:53. For sixty seconds there is
an approved sheet and no confirmation, and the only correct answer is *we
are still checking — ask the transport desk*. A sheet on its own never moves
anybody.

## Privacy

`forgot` is a cut-off, not a filter on the final answer. Past it, the note is
gone from the answer, from the rider-facing explanation, from the evidence
list and from the trace — and the explanation does not even report that a
note was withheld, because "one note withheld" is most of what the rider
asked us to drop. `test_the_withdrawn_text_never_reaches_the_explanation`
pins this by searching the whole serialised brief for the text.

The suppression is still provable: ask the same rider at 8:53 and at 8:54
and compare. Identity, passage and decision are identical; the note is there
in one and absent in the other.

Nothing crosses an organisation boundary in either direction, including into
an explanation. No record is used that is not readable at question time, so
a future event cannot leak backwards through a cached answer.

---

## How it is built

```
solve.py        one command: a data folder in, JSON Lines out
verify.py       tests + both sizes + grading + cross-check, one command
app.py          the rider app  (chief/server.py + chief/web/)
demo.py         six-scene terminal walkthrough
bench.py        timing, peak memory, cost of one live change
baseline.py     the same rules with no indexes — comparison and second opinion
test_chief.py   32 tests over the pilot data

chief/
  timeline.py   instants, India-time output, inclusive/exclusive edges
  store.py      loading and the five indexes; incremental apply
  engine.py     the four result groups
  explain.py    rider-facing briefing, evidence, and what was refused
  server.py     offline HTTP app, no outbound calls
  console.py    keeps the terminal demo readable on a cp1252 console
  web/          the interface
```

**Time.** Every timestamp becomes integer epoch seconds on the way in, so
`2026-12-14T08:52+05:30` and `2026-12-14T03:22+00:00` compare equal instead
of sorting as text. Output is formatted back to India time to the minute.
Start edges are inclusive, end and `forgot` and `access_ends` edges are
exclusive, stated once in `timeline.live` and used everywhere.

**Indexes.** Five dictionaries, each keyed so a question touches only rows
that could belong to the person asking: addresses by organisation and
lowercased email, addresses by employee, ticket-office mail by recipient,
dispatch by organisation, trip and day, and notes by owner. Mail that is not
from the ticket office or has no pass line on its first line is dropped at
load; of the rollout's 61,534 messages, 41,933 carry a usable pass line.

Nothing that depends on another table is resolved at load time. A late
address record can change who an older email was addressed to, so ownership
is settled when the question is asked, against the records visible then.

**Updates.** `Store.apply` folds a single record into the same indexes and
returns the index keys it moved, so a late transport sheet costs one insert
and one re-answer rather than a reload. A record id the store has already
seen is ignored, which is what makes a duplicate event safe: the index
refuses it and the answer is byte-identical. That is the right reading of
this dataset, where a revision arrives as a new row with a new id, so the
same id twice means the same event twice.

A correction and a replay look identical on the wire, and only the caller
knows which it meant, so amending an existing row has to say so with
`apply(..., replace=True)`. That evicts the old copy first and leaves no
stale row behind. All three paths — new record, replayed duplicate,
correction in place — are measured in `bench.py`, asserted in
`test_chief.py`, and available as buttons in the app.

**Two implementations.** `baseline.py` applies the same four rules with no
indexes at all. `--agree` runs both over the same questions and compares,
which is a cheaper correctness signal than reading one implementation twice.
They agree on **every question at both sizes** — all 1,113 pilot questions,
and all 11,125 rollout questions in a 2,311-second run. `baseline.py` also
grades 20.00/20 at the pilot size on its own output.

## What it measures

From `python bench.py` on an Intel64 Family 6 Model 142 laptop (4 logical
CPUs), Windows 11, CPython 3.10.2. Each measurement runs in its own fresh
interpreter — peak working set is a whole-process figure, and `tracemalloc`
roughly doubles allocation cost, so a traced run cannot also be a timed one.

| | 1,000 | 10,000 |
| --- | ---: | ---: |
| total, load to written file | 0.77 s | 7.04 s |
| peak memory, own allocations | 9.2 MiB | 89.6 MiB |
| peak memory, OS working set | 27.1 MiB | 114.4 MiB |
| warm per question, p95 | 0.256 ms | 0.290 ms |
| after one live change | 0.230 ms | 0.229 ms |
| baseline total | 23.52 s | 1,031.45 s |

The p95 per question barely moves across a tenfold dataset, and the cost of
re-answering after a change is flat — against 4.61 s for a cold reload at
the rollout size. Full numbers, method and what was *not* measured are in
[SUBMISSION.md](SUBMISSION.md).

---

## The interface

`app.py` serves a rider app in the idiom of an Indian payments app: a deep
navy gradient header, white rounded cards over it, one bright action colour,
a bottom tab bar. WorkElate and Tamarind Works are the fictional brands in
this challenge; nothing in the app belongs to or claims to be a real
payments company.

- **Sign in** with any work address from the question file, with
  case-insensitive autocomplete.
- **Set the clock** to any of the six instants the dataset poses questions
  at. The answer changes with it.
- **Board / Checking / Cancelled** as a status pill, with the gate, route
  and departure on a ticket strip.
- **Why we can say that** lists every record behind the answer with what it
  proves, and *what we refused to use* with the count and reason per
  category.
- **Replay the morning** answers the same rider at all six clocks at once —
  the 8:52 hold and the 8:54 disappearance of the note are both visible in
  one screen.
- **Replay a duplicate** re-applies a record the index has already seen and
  shows the answer is unchanged.
- The **⋯ sheet** shows the loaded counts and applies live changes: a late
  confirmation, a second route move, a correction to a record already
  posted, a new personal note. Each reports how many index keys it touched
  and whether it was applied, corrected in place, or ignored as a replay.
- The **JSON tab** shows the graded output for the question on screen. The
  app and `pilot.jsonl` come from the same `decide()` call, so they cannot
  disagree.

## When the data is not this data

The judges run a changed case, so the engine is built to survive one. The
policy has three steps, and the middle one is the important one.

**A malformed row is dropped, counted and reported.** Each table has a set
of fields a row needs before it can be indexed at all; a row missing one is
unusable, and inventing a default would be inventing data. It is dropped,
tallied by field, and named on stderr — never silently. One bad row should
not cost 11,124 good answers.

**A wholly unusable table stops the run.** If every row of a table drops for
the same missing field, that is not a stray bad record, it is a renamed
field. Carrying on would answer null for everyone while reporting success —
a file that grades zero and looks like it worked. That is far more expensive
than stopping, so `Store.audit` raises and names the table and the field.

**An unanswerable question becomes four nulls, not a crash.** The checker
wants one row per question. A question missing its organisation, login or
clock has nobody to answer for and no instant to answer at, so it reports
four nulls and the run continues. Losing one row's groups beats losing the
file.

All three were found by fault-injection rather than by reasoning: a mail row
with no `to` field used to end the run with a bare `KeyError`, and so did a
question with no `login`. Both are now tests.

The same pass also confirmed three behaviours that were already right: an
unknown organisation answers four nulls, a login held by two live alias rows
answers four nulls, and a question on a different service day resolves the
identity but finds no pass — which is how you can tell the date is derived
from the question rather than hardcoded.

---

## The four parts on page two

The story's four numbered parts are solved separately in
[practice/](practice/ENTRY.md), graded by that folder's own checker. All four
pass at both sizes.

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

Part 04 is a capacity problem rather than a scheduling one: at the
10,000-person size the arithmetic caps full briefs at 4,793 of 9,800
whatever the schedule, and this one reaches 4,791 with the fleet 100.0%
busy. Dropping to 20 workers costs 1,262 full briefs and no coverage —
everyone is still reached, and every open-app user still gets their full
brief inside 120 seconds.

---

## Known limits

- The service day comes from the question's own India-time date. A question
  asked after midnight about the previous day's bus would need the day
  passed in explicitly.
- Ranking ties beyond the stated rules fall back to record id, for
  determinism rather than meaning.
- Every performance figure is measured whole on an idle machine; none is
  extrapolated. Getting the 10,000-person baseline right took four attempts —
  a contended run was 98% high, a prefix sample 66% high, a strided sample
  16% low. See SUBMISSION.md for the comparison.
- The app binds to `127.0.0.1` and has no authentication. The login box
  trusts whatever is typed, exactly as the challenge's trusted-login model
  assumes. It is a demo, not a deployment.
