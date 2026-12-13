# Chief · the four parts

Solutions to the four parts on page two of the story, each graded by this
folder's own `check.py`. Python 3.9+, standard library only, no account, API
key, model or network call. Every action is simulated: nobody is contacted,
no sign is printed, no notification is sent.

Main shuttle challenge: [../ENTRY.md](../ENTRY.md).

## Result

| Part | | 1,000 | 10,000 |
| --- | --- | --- | --- |
| 01 | people · Which Priya Rao? | 100/100 PASS | 1000/1000 PASS |
| 02 | memory · I asked you to forget | 1080/1080 PASS | 10800/10800 PASS |
| 03 | context · Can Dev print the sign? | 20/20 PASS | 200/200 PASS |
| 04 | rush · The 9:00 rush | 980 full, 100% PASS | 4,791 full, 48.9% PASS |

`python -m unittest test_parts` — 32 tests, 0 failures. The first test in
each group is the worked example printed in the practice guide, so a
regression shows against the organisers' own numbers rather than mine.

## Run it

```sh
python verify.py                      # all four, both sizes, graded, + tests
python verify.py --track context
python demo.py                        # the four parts in a terminal
python demo.py --part 04 --size 10000
python -m unittest test_parts -v
```

One track, one folder, read as given — point it at a fresh dataset with the
same schema without touching the code:

```sh
python solve.py people  data/1000  -o people-1000.jsonl
python solve.py memory  data/10000 -o memory-10000.jsonl
python solve.py context data/1000  -o context-1000.jsonl
python solve.py rush    data/10000 -o rush-10000.jsonl

python check.py people  1000  people-1000.jsonl
python check.py rush    10000 rush-10000.jsonl --workers 20
```

`demo.py --data` and `verify.py --data --track <name>` take the same folder
argument.

---

## 01 · people — Which Priya Rao?

Five directory rows answer to that name on R017. Dev can contact one.

| | | |
| --- | --- | --- |
| `IR017` | TW, marshal | invitation, never accepted |
| `U00801` | TW, marshal | **the one he wants** |
| `U00850` | TW, marshal | deactivated |
| `ZR017` | ZZ, marshal | another operator |
| `U00802` | TW, rider | active, but rides rather than marshals |

Narrow first, match second. Narrowing uses what the query states as trusted —
organisation, route, and role when one is given — plus the two directory
facts that decide whether a row is a contactable person at all: `state` must
be `member` and `active` must be true. An invitation is still pending and an
orphan has lost its underlying user; neither is a member however complete the
row looks.

Matching is then exact on a trimmed, case-folded full name. `PRIYA RAO`
matches. `Priya R.` does not, and that is the point: it is a prefix of a real
person's name, and a fuzzy suggestion may help someone refine a search but
must never select a recipient. `me` is a self-reference resolved against the
caller inside the same eligible set, so asking about yourself on a route you
do not ride still answers none.

Three outcomes only — one match gives the user ID, two or more **ask**, zero
gives **none**. Asking is the right answer to an ambiguous name, and it is
given without naming who was excluded.

## 02 · memory — I asked you to forget

At 08:54 Mira deletes her reminder. At 08:58 she asks what the plan said at
08:43. Both things have to be true at once, which takes two clocks:

| | from | decides |
| --- | --- | --- |
| plan time | `as_of` if given, else `at` | which value was in force |
| request time | always `at` | what may be shown at all |

The gate is a plan-time question, so 08:43 correctly returns Gate 4 again.
The note is a request-time rule, so it stays gone. **Reaching back in time is
not a way round a deletion**, and the same applies to cached answers,
citations and anything handed to a model.

Walking Mira's own row through the pilot file:

| asked | as of | gate | note |
| --- | --- | ---: | --- |
| 08:43 | — | 4 | Wait by the blue kiosk |
| 08:53 | — | 7 | Wait by the blue kiosk |
| 08:54 | — | 7 | — |
| 08:58 | 08:43 | 4 | — |

Note the edges, which are deliberately asymmetric. A plan value runs from
`start` inclusive to `end` exclusive, so Gate 4 ends at exactly the minute
Gate 7 begins. A withdrawal applies from its own minute onward — 08:54 is
already too late, not the last moment it is visible. One is a handover, the
other is a revocation, and they should not round the same way.

A null owner is shared on the route; a named owner is private to exactly that
viewer. R017 has a note for every rider and a query returns only the one
belonging to the person asking.

## 03 · context — Can Dev print the new sign?

A printed sign is a physical object people walk towards, so two independent
records must agree first: the approved dispatch sheet in Docs and the
marshal's confirmed check-in on Board. The highest readable revision of each
is found separately; if either is missing or they name different gates, the
answer is **hold** with a null gate.

Unreadable blocks are dropped before anything is assembled, so nothing
downstream can cite or pack what the viewer may not see. On R017 that matters
directly: Docs revision 7 is the highest revision and says Gate 4, but the
viewer cannot read it, so revision 3 and Gate 7 is the correct top sheet.

Three near-misses are refused. A Docs sheet in `draft` is not approved. A
Board check in `pending` is not confirmed. A forwarded mail quoting a gate is
not a record at all — there are 720 of them in the pilot file, and the right
number to use is zero. Yesterday's confirmed check is also set aside: the
query names a day.

On a hold, whichever record *does* exist is still cited. "We are waiting on
the marshal" is a far more useful answer than "no", and it tells Dev which
half is missing without exposing anything he cannot read.

`packed` is everything handed to the assistant and it has an 800-unit budget.
Citations go first because they are the answer. On a print, and only on a
print, readable approved `guide` blocks for the printed gate may follow — at
most one per topic. Taking the cheapest block of each topic in ascending cost
order is what maximises the number of distinct topics that fit, since a
pricier guide buys no extra topic. On R017 that spends 295 + 263 on the two
authorities and 124 + 114 on walk and contact: 796 of 800, four blocks, two
topics, which is the most the remaining budget allows.

Across both sizes: 16 topics added over 20 queries at the pilot, 135 over 200
at the rollout, mean 541.6 and 520.5 units per query.

## 04 · rush — The 9:00 rush

24 workers. Anyone who opened the app needs the **full** brief within 120 s;
everyone must be reached within 300 s. Full costs 1,200 ms, basic 250 ms, and
a failed first attempt costs 400 ms and delivers nothing.

At the 10,000-person size this is a capacity problem, and the arithmetic
settles it before any scheduling:

```
  24 workers x 300,000 ms      =  7,200,000 ms  of worker time
  490 failures x 400 ms        =    196,000 ms  buys nothing
  9,800 briefs x 250 ms        =  2,450,000 ms  floor, everyone gets something
                                  ─────────────
  what remains                 =  4,554,000 ms
  divided by 950 ms per upgrade=      4,793     full briefs affordable
```

So at most 4,793 of 9,800 can be full, whatever the schedule. This one
reaches **4,791 — two short of a bound that assumes zero idle on every
worker for the full five minutes**, with the fleet 100.0% busy
(7,197,450 of 7,200,000 ms). The shortfall is the capacity, not the packing.
At the 1,000-person size the ceiling is nowhere near and everybody gets full.

The schedule finishes open users entirely before anyone else's work begins,
and **that ordering is the whole trick**. The first version scheduled all 490
failed attempts up front, which spent 156,800 ms of the 120-second window on
people who had until 300 seconds — at 20 workers, 130 open users missed their
deadline. Deferring the non-open failures fixed it: the open window is 99.6%
subscribed at 20 workers, so there is no room in it for anyone else's work.

Within a group, deliveries are ordered by when each becomes eligible, so a
user still serving a 2-second backoff is reached last and no worker idles
waiting on one. The long full briefs go before the short basics, because
greedy list scheduling can overshoot the ideal makespan by almost one task
length and finishing on 250 ms tasks keeps that overshoot small.

Each person is delivered to exactly once. A `fail_first` job fails, waits at
least 2,000 ms *after the failure ends*, then succeeds on the retry — the
worker is free during the wait, so the gap costs latency rather than
capacity. A null gate is a real delivery: it is the hold message, and it must
stay null.

**The live change — 20 workers instead of 24**

| | full briefs | of ceiling | open late | past 300 s |
| --- | ---: | ---: | ---: | ---: |
| 24 workers | 4,791 | 4,793 | 0 | 0 |
| 20 workers | 3,529 | 3,530 | 0 | 0 |

Losing a sixth of the fleet costs 1,262 full briefs and no coverage at all.
Everyone is still reached inside 300 s and every open-app user still gets
their full brief inside 120 s. That is the trade-off made deliberately:
degrade depth of service, never the promises with deadlines on them.

---

## How it is built

```
solve.py        one track, one folder in, JSON Lines out
verify.py       all four, both sizes, graded, plus the 20-worker change
demo.py         the four parts in a terminal
test_parts.py   32 tests, starting from the guide's own worked examples

parts/
  clock.py      HH:MM minutes, and which interval edges are inclusive
  people.py     01 · narrow, then match exactly
  memory.py     02 · two clocks kept apart
  context.py    03 · two authorities, a budget, and what cannot authorise
  rush.py       04 · capacity arithmetic, then packing
```

Each module has the same shape: `index(tables)` builds the lookup that track
needs and `answer(context, query)` returns exactly the fields its checker
expects. Track 04 schedules rather than answers, so it offers
`plan(context)` and a capacity `ceiling(context)` to read the result
against — a number that says what the fleet could ever manage, so the
achieved count can be judged rather than just reported.

`memory.trace`, `context._resolve` and `people.candidates` return the same
answers with the reasons attached, for the demo. None of them carries
withdrawn text: a deletion that survives in an explanation of why something
is missing has not been honoured.

## Known limits

- The capacity `ceiling` assumes a worker can be busy every millisecond,
  which the backoff gaps and the 120-second window make impossible in
  general. Treat it as an upper bound, not a target; 4,791 against 4,793 is
  two deliveries from a bound that may itself be unreachable.
- Part 04 maximises full deliveries by a monotone search over how many
  non-open users to upgrade, then packs greedily. An exact bin-packing would
  recover the last couple of upgrades and is not worth the complexity.
- Part 03's budget rules become unsatisfiable if the two authorities alone
  exceed the budget: citations must appear in `packed`, and `packed` must
  fit. That never happens in this data, but fault-injection showed what did:
  `check.py` rejects an over-budget row by *raising*, which voids the whole
  file rather than marking one row wrong. So an impossible budget now drops
  the citations it cannot pack, forces the answer to **hold** — an authority
  that cannot be shown cannot authorise, and printing a sign while citing
  nothing is the one answer worse than waiting — and warns on stderr. One
  wrong row beats a rejected file.
- A query missing its `budget` is treated as having nothing to spend rather
  than silently assuming 800, since inventing the number would be inventing
  data. It holds, and says so.
- All three query handlers read their fields defensively, for the same
  reason the main track does: one output row per query is required, so a
  partial query has to become an unanswerable one rather than a crash. This
  was a real `KeyError` in all three before fault-injection found it.
- Part 02 reports at most one value per field, as the guide guarantees. If a
  future dataset produced two applicable values for one field, the later one
  would silently win and a person should look at it instead.
