#!/usr/bin/env python3
"""Tests for the four practice parts. Standard library only.

    python -m unittest test_parts -v
    python test_parts.py

The first test in each group is the worked example printed in the practice
guide, so a regression shows up against the organisers' own numbers rather
than against mine. The rest guard the traps each track is built around.
Everything runs against the 1,000-person files in this folder.
"""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Parent first, then this folder, so that after both inserts this
# folder sits at index 0. Mira/ has its own solve.py and check.py and
# they must not shadow the practice ones.
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from parts import load, read                                  # noqa: E402
from parts import context as ctx_part                         # noqa: E402
from parts import memory as mem_part                          # noqa: E402
from parts import people as ppl_part                          # noqa: E402
from parts import rush as rush_part                           # noqa: E402

PILOT = HERE / "data" / "1000"


def query(folder, table, want):
    for row in read(folder, table):
        if row["q"] == want:
            return row
    raise AssertionError("no query %s in %s" % (want, table))


class Pilot(unittest.TestCase):
    track = None
    context = None

    @classmethod
    def setUpClass(cls):
        if not (PILOT / "directory.jsonl").is_file():
            raise unittest.SkipTest("practice data not present")
        if cls.track:
            cls.context = load(PILOT, cls.track)


# --------------------------------------------------------------- 01 people


class TestPeople(Pilot):
    track = "people"

    def ask(self, want):
        return ppl_part.answer(self.context, query(PILOT, "people_queries", want))

    def test_the_guides_two_worked_examples(self):
        self.assertEqual(self.ask("qcd2edbbb2871"), {"action": "ask", "user": None})
        self.assertEqual(self.ask("q03bf792a3d31"),
                         {"action": "match", "user": "U00801"})

    def test_case_and_padding_are_ignored_on_a_name(self):
        """The matching query spells it PRIYA RAO."""
        self.assertEqual(self.ask("q03bf792a3d31")["user"], "U00801")

    def test_a_partial_name_never_qualifies(self):
        """"Priya R." is a prefix of a real person and must select nobody."""
        self.assertEqual(self.ask("q181b0a4ac446"), {"action": "none", "user": None})

    def test_a_role_nobody_holds_answers_none(self):
        self.assertEqual(self.ask("q6499e8e03c9e"), {"action": "none", "user": None})

    def test_me_resolves_to_the_caller(self):
        row = query(PILOT, "people_queries", "q392fd6176fe6")
        self.assertEqual(self.ask("q392fd6176fe6"),
                         {"action": "match", "user": row["caller"]})

    def test_five_rows_answer_to_priya_rao_and_only_one_can_be_contacted(self):
        rows = [row for row in read(PILOT, "directory")
                if (row["name"] or "").strip().casefold() == "priya rao"]
        self.assertEqual(len(rows), 5)
        usable = [row for row in rows
                  if row["org"] == "TW" and row["route"] == "R017"
                  and row["state"] == "member" and row["active"]
                  and row["role"] == "marshal"]
        self.assertEqual([row["id"] for row in usable], ["U00801"])

    def test_an_invite_or_an_orphan_is_not_a_member(self):
        counts = ppl_part.shape(self.context)
        self.assertEqual(counts["members"], 1000)
        self.assertEqual(counts["active_members"], 980)
        self.assertEqual(counts["deactivated_members"], 20)
        self.assertEqual(counts["invites"], 20)
        self.assertEqual(counts["orphans"], 20)

    def test_another_operator_is_never_in_the_pool(self):
        pool = ppl_part.candidates(
            self.context, query(PILOT, "people_queries", "qcd2edbbb2871"))
        self.assertTrue(pool)
        for row in pool:
            self.assertEqual(row["org"], "TW")


# --------------------------------------------------------------- 02 memory


class TestMemory(Pilot):
    track = "memory"

    def ask(self, want):
        return mem_part.answer(self.context, query(PILOT, "memory_queries", want))

    def test_the_guides_three_worked_examples(self):
        first = self.ask("q742f6e8d433c")
        self.assertEqual(first["gate"], 7)
        self.assertEqual(first["note"], "Wait by the blue kiosk")
        self.assertEqual(sorted(first["sources"]),
                         sorted(["f3168f840d554", "fc80b648acaf3"]))
        self.assertEqual(self.ask("qaccfbc3901fb"),
                         {"gate": 7, "note": None, "sources": ["f3168f840d554"]})
        self.assertEqual(self.ask("q27f2c7a9660a"),
                         {"gate": 4, "note": None, "sources": ["fc8d8dcb7fca9"]})

    def test_the_deletion_takes_effect_during_its_own_minute(self):
        """Deleted at 08:54: present at 08:53, gone at 08:54."""
        self.assertIsNotNone(self.ask("q742f6e8d433c")["note"])   # 08:53
        self.assertIsNone(self.ask("qaccfbc3901fb")["note"])      # 08:54

    def test_asking_about_the_past_does_not_undelete(self):
        """At 08:58, asking what the plan said at 08:43.

        The old gate comes back because that is a plan-time question. The
        note does not, because deletion is a request-time rule — reaching
        back in time is not a way round it.
        """
        row = query(PILOT, "memory_queries", "q27f2c7a9660a")
        self.assertEqual((row["at"], row["as_of"]), ("08:58", "08:43"))
        found = self.ask("q27f2c7a9660a")
        self.assertEqual(found["gate"], 4)
        self.assertIsNone(found["note"])

    def test_the_withdrawn_text_is_not_in_the_trace_either(self):
        trace = mem_part.trace(
            self.context, query(PILOT, "memory_queries", "q27f2c7a9660a"))
        self.assertGreaterEqual(trace["withheld"], 1)
        self.assertNotIn("blue kiosk", repr(trace))

    def test_a_private_note_belongs_to_one_viewer(self):
        """R017 has a note per rider; a query returns only the viewer's."""
        row = query(PILOT, "memory_queries", "q742f6e8d433c")
        mine = [fact for fact in self.context["by_route"][("TW", "R017")]
                if fact["field"] == "note"]
        self.assertGreater(len(mine), 1)
        self.assertEqual(len(self.ask("q742f6e8d433c")["sources"]), 2)
        self.assertEqual(row["viewer"], "U00803")

    def test_the_gate_interval_closes_the_minute_the_next_one_opens(self):
        """Gate 4 runs 08:40 to 08:52 exclusive; Gate 7 starts at 08:52."""
        facts = {fact["id"]: fact
                 for fact in self.context["by_route"][("TW", "R017")]
                 if fact["field"] == "gate"}
        old, new = facts["fc8d8dcb7fca9"], facts["f3168f840d554"]
        self.assertEqual(old["end"], new["start"])
        self.assertEqual((old["value"], new["value"]), (4, 7))

    def test_a_future_plan_value_has_no_effect_yet(self):
        """R017 goes back to Gate 4 at 09:30, long after every question."""
        for want in ("q742f6e8d433c", "qaccfbc3901fb"):
            self.assertEqual(self.ask(want)["gate"], 7)


# -------------------------------------------------------------- 03 context


class TestContext(Pilot):
    track = "context"

    def ask(self, want):
        return ctx_part.answer(self.context, query(PILOT, "context_queries", want))

    def resolve(self, want):
        return ctx_part._resolve(self.context,
                                 query(PILOT, "context_queries", want))

    def test_the_guides_worked_example(self):
        found = self.ask("q3cab0b320ca3")
        self.assertEqual(found["action"], "print")
        self.assertEqual(found["gate"], 7)
        self.assertEqual(sorted(found["citations"]),
                         sorted(["sd225aeab9f88", "sbbb1925555b9"]))
        self.assertEqual(self.resolve("q3cab0b320ca3")["spent"], 796)

    def test_an_unreadable_higher_revision_is_not_the_top_one(self):
        """Docs rev 7 says Gate 4 but the viewer may not read it."""
        blocks = {block["id"]: block
                  for block in read(PILOT, "blocks")}
        self.assertFalse(blocks["s3c17809a0d60"]["readable"])
        self.assertEqual(blocks["s3c17809a0d60"]["rev"], 7)
        self.assertEqual(self.resolve("q3cab0b320ca3")["sheet"]["rev"], 3)

    def test_a_draft_sheet_and_a_pending_check_authorise_nothing(self):
        chosen = self.resolve("q3cab0b320ca3")
        self.assertEqual(chosen["sheet"]["state"], "approved")
        self.assertEqual(chosen["board"]["state"], "confirmed")
        whys = [item["why"] for item in chosen["ignored"]]
        self.assertIn("dispatch sheet still in draft", whys)
        self.assertIn("marshal check not confirmed", whys)

    def test_a_forwarded_mail_is_never_a_source(self):
        chosen = self.resolve("q3cab0b320ca3")
        self.assertIn("forwarded mail quoting a gate",
                      [item["why"] for item in chosen["ignored"]])
        for block_id in chosen["packed"]:
            kind = next(block["kind"] for block in read(PILOT, "blocks")
                        if block["id"] == block_id)
            self.assertIn(kind, ("docs", "board", "guide"))

    def test_yesterdays_confirmed_check_is_not_todays(self):
        chosen = self.resolve("q3cab0b320ca3")
        self.assertNotEqual(chosen["board"]["id"], "se969416845a1")
        self.assertEqual(chosen["board"]["day"], "2026-12-14")

    def test_extras_are_guides_for_the_printed_gate_only(self):
        chosen = self.resolve("q3cab0b320ca3")
        self.assertTrue(chosen["extras"])
        topics = [block["topic"] for block in chosen["extras"]]
        self.assertEqual(len(topics), len(set(topics)))
        for block in chosen["extras"]:
            self.assertEqual(block["kind"], "guide")
            self.assertEqual(block["state"], "approved")
            self.assertEqual(block["gate"], chosen["gate"])

    def test_nothing_ever_goes_over_budget(self):
        for row in read(PILOT, "context_queries"):
            chosen = ctx_part._resolve(self.context, row)
            with self.subTest(q=row["q"]):
                self.assertLessEqual(chosen["spent"], row["budget"])
                self.assertEqual(len(chosen["packed"]), len(set(chosen["packed"])))
                self.assertLessEqual(set(chosen["citations"]), set(chosen["packed"]))

    def test_an_impossible_budget_degrades_instead_of_voiding_the_file(self):
        """Citations must be packed, and packed must fit the budget.

        A budget too small for the two authorities makes those rules
        unsatisfiable. The checker rejects an over-budget row by raising,
        which costs every other row in the file, so the smaller loss is to
        drop citations from that one row and report it.
        """
        row = dict(query(PILOT, "context_queries", "q3cab0b320ca3"), budget=1)
        found = ctx_part._resolve(self.context, row)
        self.assertIsNotNone(found["squeezed"])
        self.assertLessEqual(found["spent"], 1)
        self.assertEqual(found["packed"], [])
        self.assertGreater(found["squeezed"]["wanted"], 1)
        self.assertEqual(found["action"], "hold",
                         "an authority that cannot be shown cannot authorise")
        self.assertIsNone(found["gate"])

    def test_a_query_missing_its_budget_holds_rather_than_inventing_one(self):
        row = {key: value
               for key, value in query(PILOT, "context_queries",
                                       "q3cab0b320ca3").items()
               if key != "budget"}
        found = ctx_part.answer(self.context, row)
        self.assertEqual(found["action"], "hold")
        self.assertEqual(found["packed"], [])

    def test_a_query_missing_everything_does_not_crash(self):
        for part, built in (("people", ppl_part), ("context", ctx_part)):
            with self.subTest(part=part):
                built.answer(load(PILOT, part), {"q": "bare"})
        mem_part.answer(load(PILOT, "memory"), {"q": "bare"})

    def test_a_normal_budget_is_never_squeezed(self):
        for row in read(PILOT, "context_queries"):
            self.assertIsNone(ctx_part._resolve(self.context, row)["squeezed"],
                              row["q"])

    def test_a_hold_still_cites_what_exists(self):
        holds = [ctx_part._resolve(self.context, row)
                 for row in read(PILOT, "context_queries")]
        holds = [one for one in holds if one["action"] == "hold"]
        if not holds:
            self.skipTest("every route agrees at this size")
        for one in holds:
            self.assertIsNone(one["gate"])
            self.assertEqual(one["extras"], [], "a hold adds no guides")
            self.assertEqual(len(one["citations"]),
                             sum(1 for part in (one["sheet"], one["board"])
                                 if part is not None))


# ----------------------------------------------------------------- 04 rush


class TestRush(Pilot):
    track = "rush"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.built = rush_part.plan(cls.context)

    def test_everyone_is_delivered_to_exactly_once(self):
        """One delivery each: the last attempt. A null gate is a real one.

        A hold message carries no gate, so for a job that both holds and
        fails first, every row it owns has a null gate. The delivery is the
        final attempt, not the one that happens to carry a number.
        """
        attempts = {}
        for row in self.built["rows"]:
            attempts.setdefault(row["user"], []).append(row)
        self.assertEqual(set(attempts), set(self.context["jobs"]))
        for user, job in self.context["jobs"].items():
            self.assertEqual(len(attempts[user]), 1 + int(job["fail_first"]), user)
            last = max(attempts[user], key=lambda row: row["start_ms"])
            self.assertEqual(last["gate"], job["gate"], user)

    def test_a_hold_message_keeps_its_null_gate(self):
        for row in self.built["rows"]:
            job = self.context["jobs"][row["user"]]
            if row["gate"] is not None:
                self.assertEqual(row["gate"], job["gate"])

    def test_a_failed_attempt_delivers_nothing(self):
        failing = {user for user, job in self.context["jobs"].items()
                   if job["fail_first"]}
        self.assertTrue(failing)
        for user in failing:
            rows = sorted((row for row in self.built["rows"]
                           if row["user"] == user),
                          key=lambda row: row["start_ms"])
            self.assertEqual(len(rows), 2)
            self.assertIsNone(rows[0]["gate"])

    def test_a_retry_waits_two_seconds_after_the_failure_ends(self):
        for user, job in self.context["jobs"].items():
            if not job["fail_first"]:
                continue
            first, second = sorted((row for row in self.built["rows"]
                                    if row["user"] == user),
                                   key=lambda row: row["start_ms"])
            ends = first["start_ms"] + rush_part.FAILURE_MS
            self.assertGreaterEqual(second["start_ms"],
                                    ends + rush_part.BACKOFF_MS)

    def test_no_two_attempts_overlap_on_one_worker(self):
        lanes = {}
        for row in self.built["rows"]:
            job = self.context["jobs"][row["user"]]
            same = sorted((one for one in self.built["rows"]
                           if one["user"] == row["user"]),
                          key=lambda one: one["start_ms"])
            failed = job["fail_first"] and row is same[0]
            span = (rush_part.FAILURE_MS if failed else
                    rush_part.FULL_MS if row["mode"] == "full"
                    else rush_part.BASIC_MS)
            lanes.setdefault(row["worker"], []).append(
                (row["start_ms"], row["start_ms"] + span))
        for worker, spans in lanes.items():
            tail = 0
            for start, end in sorted(spans):
                self.assertGreaterEqual(start, tail, "worker %d overlaps" % worker)
                tail = end

    def test_every_worker_number_is_in_range(self):
        for row in self.built["rows"]:
            self.assertIsInstance(row["worker"], int)
            self.assertTrue(0 <= row["worker"] < rush_part.WORKERS)
            self.assertIsInstance(row["start_ms"], int)
            self.assertGreaterEqual(row["start_ms"], 0)

    def test_both_deadlines_are_met(self):
        self.assertEqual(self.built["open_late"], 0)
        self.assertEqual(self.built["over_deadline"], 0)
        self.assertLessEqual(self.built["last_ms"], rush_part.DEADLINE_MS)

    def test_the_pilot_affords_a_full_brief_for_everyone(self):
        self.assertEqual(self.built["full"], self.built["jobs"])

    def test_the_schedule_lands_on_the_capacity_ceiling(self):
        bound = rush_part.ceiling(self.context)
        self.assertLessEqual(self.built["full"], max(bound["max_full"],
                                                     self.built["opens"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
