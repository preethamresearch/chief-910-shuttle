# Chief — will Mira catch her bus?

An offline rider assistant for the WorkElate **9:10 shuttle** challenge.
Python 3.9+, standard library only — no account, API key, model or network
call. Every action is simulated: nothing is sent, ordered or scheduled.

| | 1,000 people | 10,000 people |
| --- | --- | --- |
| **Shuttle challenge** | **20.00 / 20** PASS | **20.00 / 20** PASS |
| Part 01 · people | 100 / 100 PASS | 1000 / 1000 PASS |
| Part 02 · memory | 1080 / 1080 PASS | 10800 / 10800 PASS |
| Part 03 · context | 20 / 20 PASS | 200 / 200 PASS |
| Part 04 · rush | 980 full, 100% PASS | 4,791 full, 48.9% PASS |

73 tests, 0 failures. Two independent implementations agree on all **12,238**
questions. Full 10,000-person run: **7.0 s**, 0.29 ms per rider.

---

## The problem in thirty seconds

Two riders stand at Gate 4 at 9:00 and ask the same question. One must walk,
one must stay, and there is no time to get it wrong.

```
8:40   Mira's email says her bus, R017, leaves from Gate 4 at 9:10.
8:52   Transport move R017 to Gate 7. Her email still says Gate 4.
9:00   Someone shouts "the bus has moved to Gate 7!"
       Mira (R017) must walk.  Robin (R070) must stay.
```

Four minutes between the gates. If Mira leaves by 9:05 she makes it with a
minute to spare. **If Robin follows her there is no time to walk back.**

The story is simple; the data is not. In the larger company **29 active
employees share the name Mira Sen**, the inbox holds **61,534 messages**,
email addresses change owners while messages are in flight, a lookalike
ticket mailbox sends well-formed passes, a second company shares the same
route codes, and a rider deletes a private note mid-boarding.

Nearly every obvious shortcut is wrong on purpose.

---

## How one question is answered

Four groups, decided only from records visible at the instant the question
was asked. Every arrow is a dictionary lookup, and **every key starts with
the company**.

```mermaid
flowchart LR
  Q["question<br/>org · login · at"] --> I

  subgraph I["1 · identity"]
    I1["alias_by_email<br/>(org, email↓)<br/>live at 'at' · staff active"]
  end

  subgraph P["2 · passage"]
    P1["alias_by_staff → her mailboxes<br/>mail_by_to (org, to↓)<br/>owner resolved at SENT time"]
  end

  subgraph D["3 · decision"]
    D1["dispatch (org, trip, day)<br/>top approved sheet<br/>top confirmed marshal"]
  end

  subgraph N["4 · note"]
    N1["notes (org, owner)<br/>start ≤ at &lt; forgot"]
  end

  I -->|staff + alias row| P
  P -->|trip token| D
  I -.->|staff key only| N

  I --> X1["not exactly one live row<br/>→ all four groups null"]
  P --> X2["no valid pass<br/>→ passage, decision, note null"]
  D --> X3["records disagree, or one missing<br/>→ gate null · ask the desk"]
```

Each stage is a refusal as much as a lookup. **Reporting nothing is a
correct outcome**, not an error.

### Worked example — Mira at 8:43

| Step | Index | Key | Found |
| --- | --- | --- | --- |
| identity | `alias_by_email` | `("TW","mira.sen@tamarind.example")` live at 8:43 | `xbe4f3cfa73f6` → `U00803` |
| mailboxes | `alias_by_staff` | `("TW","U00803")` | 4 addresses |
| pass | `mail_by_to` | each address, sent **and** received ≤ 8:43 | `x8856150b7694` → `trip26344870def3` |
| owner | `alias_by_email` | recipient at **sent** time 8:40 | still `U00803` ✓ |
| sheet | `dispatch` | `("TW", trip, "2026-12-14")` approved | rev 4 · Gate 4 |
| marshal | `dispatch` | same key, confirmed | rev 4 · Gate 4 |
| note | `notes` | `("TW","U00803")` | "Wait by the blue kiosk" |

---

## The minute the whole thing turns on

```
             8:43        8:52        8:53        9:00
sheet     ──Gate 4────┬──Gate 7──────────────────────▶
marshal   ──Gate 4────┘            ┌──Gate 7─────────▶
                      ↑            ↑
             access window      confirmation
             closes 8:52         lands 8:53

Chief       Gate 4      ???        Gate 7      Gate 7
```

At **8:52** the approved sheet has moved to Gate 7 and the previous marshal
confirmation stops being readable in the same minute. For sixty seconds
there is an approved sheet and nothing confirming it — and the only correct
answer is *"we're still checking your gate, please ask the transport desk."*

A sheet on its own never moves anybody.

---

## Why an email address proves nothing

| Question | Answer in the 10,000-person data |
| --- | --- |
| Addresses per employee | **four** for 9,750 people, five for 250 — never one |
| Owners per address | one for 20,001, **two for 10,125** — a third change hands |
| So is any email unique? | No. Not *to* a person, and not *per* person. |

The only unique handle is the **alias row id** — 40,251 rows, 40,251 distinct
ids. Across all five tables and both companies: 115,908 records, **zero id
collisions**. The employee key `staff` is unique only *within* a company,
which is why the answer needs both fields: `staff` says **who**, `alias` says
**which address-claim proved it at that minute**.

### Two companies, one set of files

```mermaid
flowchart TD
  ORG["org — TW · ZZ<br/>the tenant boundary"]
  ORG --> S["staff (org, staff)<br/>U00803 exists in BOTH"]
  ORG --> A["aliases (org, email↓) + time window"]
  ORG --> M["mail (org, to↓)<br/>resolved at SENT time"]
  ORG --> D["dispatch (org, trip, day)"]
  ORG --> N["notes (org, owner)"]
```

Both companies arrive **interleaved in the same files** — the second
company's employee row sits at line 4,024 of `staff.jsonl`. All 200 route
codes and all 200 trip tokens exist in both. Splitting into two stores would
move the bug from *"forgot the filter"* to *"consulted the wrong store"*, so
the company is **half of every key** instead. A lookup without it returns
nothing rather than the wrong row.

---

## The four parts on page two

| | | Approach |
| --- | --- | --- |
| **01** | Who should Dev contact? | Narrow on org, route, role and membership; then match the **exact** trimmed, case-folded name. One result matches, two or more **ask**, zero gives none. |
| **02** | What should Chief remember? | **Two clocks.** `as_of` decides which value was in force; `at` decides what may be shown. Reaching back in time is not a way round a deletion. |
| **03** | Can Dev print the new sign? | Highest readable **approved** sheet and **confirmed** marshal, ranked apart. Agree → print. Otherwise hold, and still cite whichever exists. |
| **04** | Can everyone get the update in time? | A capacity problem, settled by arithmetic before any scheduling. |

Part 04's ceiling, computed rather than guessed:

```
  24 workers × 300,000 ms   =  7,200,000 ms  of worker time
  490 failures × 400 ms     =    196,000 ms  buys nothing
  9,800 briefs × 250 ms     =  2,450,000 ms  floor, everyone gets something
                               ─────────────
  what remains              =  4,554,000 ms
  ÷ 950 ms per upgrade      =      4,793     full briefings affordable
```

So at most **4,793 of 9,800** can be full, whatever the schedule. This one
reaches **4,791** with the fleet 100.0% busy — the shortfall is the capacity,
not the packing.

---

## Architecture

```mermaid
flowchart LR
  F[("staff · aliases · mail<br/>dispatch · notes")] -->|load once| ST

  ST["Indexed store<br/>5 dictionaries, company-first keys<br/>apply() folds in one live record"]
  ST --> DEC["decide()<br/>one question in<br/>four groups out"]

  DEC --> O1["solve.py → graded JSON Lines"]
  DEC --> O2["app.py → device simulator"]
  DEC --> O3["demo.py → terminal walkthrough"]
  DEC --> O4["bench.py → measurements"]

  BL["baseline.py<br/>same rules, no indexes"] -.->|compared answer by answer| DEC
  BL --- AG["0 of 12,238 differ"]
```

Everything downstream of `decide()` is a presentation choice, so the screen
and the graded file cannot disagree. The second implementation exists to
disagree — and does not.

### Nothing depends on another table at load time

A late address record changes who an *older* email was addressed to, so
ownership is settled when the question is asked, never cached at load.
Invalidation is where this class of bug lives.

---

## Run it

```bash
# everything: tests, both sizes, graded, both implementations compared
python verify.py

# one command, any folder — reads the directory as given
python solve.py data/10000/shuttle -o rollout.jsonl
python check.py shuttle 10000 rollout.jsonl        # 20.00/20  PASS

# the demo
python app.py --size 10000      # device simulator on 127.0.0.1:8710
python demo.py --size 10000     # six scenes in a terminal

# measurements, and the same rules without indexes
python bench.py
python baseline.py data/1000/shuttle --agree

# the four parts
cd practice && python verify.py
cd practice && python demo.py
```

> **The `data/` folders are not in this repo** — they are organiser-supplied
> and about 41 MB. Drop the original `data/` and `practice/data/` back in
> beside the code and everything above runs.

---

## The demo app

`app.py` serves a device simulator at `127.0.0.1:8710`. Pick a case; the
rider's phone boots; the morning plays minute by minute while the right-hand
panel narrates what the system is doing as it happens.

- **Three cases** — the gate moving under Mira, the shout that was not for
  Robin, and a replacement pass that changes her bus entirely at 9:04.
- **The platform** below the phone — the rider walks, stays, or waits with a
  question mark while both buses dim.
- **What a shortcut would have said**, computed live from the same records:
  her own email says Gate 4 at *every* minute; the highest revision points at
  a record posted at 9:10; 29 people share her name.
- **The four parts** in their own tab, with a Gantt of the 9:00 rush and a
  24 ⇄ 20 worker toggle.
- **How the index is built** — a real, timed rebuild.

---

## Performance

Measured on an idle machine, each measurement in its own fresh interpreter.

| | 1,000 | 10,000 |
| --- | ---: | ---: |
| Whole run, load to written file | 0.77 s | **7.04 s** |
| Per question, warm p95 | 0.256 ms | **0.290 ms** |
| Peak memory, OS working set | 27.1 MiB | 114.4 MiB |
| Re-answer after one live change | 0.230 ms | 0.229 ms |
| Same rules without indexes | 23.5 s | 1,031.5 s |

The p95 barely moves across a tenfold dataset, because each index is keyed by
the person asking. What grows is the one-off cost of reading the files.

Getting the last number right took four attempts, and the three wrong ones
bound how far these methods can mislead: a **contended** run read +98%, a
**prefix sample** +66%, a **strided sample** −16%. Details in
[SUBMISSION.md](SUBMISSION.md).

---

## Layout

```
chief/            the engine
  store.py        loading and the five indexes; incremental apply
  engine.py       the four result groups
  explain.py      rider-facing briefing, evidence, and what was refused
  timeline.py     instants, India time, inclusive/exclusive edges
  server.py       the offline demo server
  parts_api.py    the four parts, shaped for the screen
  web/            the device simulator
practice/
  parts/          01 people · 02 memory · 03 context · 04 rush
  solve.py verify.py demo.py test_parts.py
solve.py          one command: a folder in, JSON Lines out
verify.py         tests + both sizes + grading + cross-check
baseline.py       the same rules with no indexes
bench.py          timing, peak memory, cost of one live change
test_chief.py     39 tests
docs/             the organisers' original briefs, for reference
```

Full write-up: **[ENTRY.md](ENTRY.md)** · submission note:
**[SUBMISSION.md](SUBMISSION.md)** · the four parts:
**[practice/ENTRY.md](practice/ENTRY.md)**

---

All companies, people and records in the dataset are fictional. The interface
is laid out in the idiom of an Indian payments app; WorkElate and Tamarind
Works are the challenge's fictional brands, and nothing here belongs to or
claims to be a real payments company.
