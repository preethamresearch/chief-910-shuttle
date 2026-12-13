#!/usr/bin/env python3
"""Tests for the rules that are easy to get wrong. Standard library only.

    python -m unittest test_chief -v
    python test_chief.py

These run against the 1,000-person pilot files in this folder.  Each test
names the trap it guards, because every one of them is a wrong answer the
dataset is actively trying to sell.
"""

import json
import re
import unittest
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from chief.engine import decide                              # noqa: E402
from chief.explain import brief                              # noqa: E402
from chief.store import PASS_LINE, Store, read               # noqa: E402
from chief.timeline import instant, ist, service_day         # noqa: E402

PILOT = HERE / "data" / "1000" / "shuttle"
MIRA = "mira.sen@tamarind.example"


def at(when, login=MIRA, org="TW", text="I’m at Gate 4. Where should I go?"):
    return {"id": "test", "org": org, "login": login,
            "now": instant("2026-12-14T%s+05:30" % when), "text": text}


RECORD_FIELDS = ("alias", "mail", "sheet", "marshal", "source")


def _ids(groups):
    """Every record id an answer cites.

    Staff keys and trip tokens are left out on purpose: both are scoped by
    organisation and the dataset reuses the same strings in TW and ZZ.
    """
    return {
        group[field]
        for group in groups.values() if isinstance(group, dict)
        for field in RECORD_FIELDS
        if isinstance(group.get(field), str)
    }


class Shared(unittest.TestCase):
    store = None

    @classmethod
    def setUpClass(cls):
        if not (PILOT / "questions.jsonl").is_file():
            raise unittest.SkipTest("pilot data not present")
        Shared.store = Store.load(PILOT)

    def ask(self, when, **kw):
        question = at(when, **kw)
        groups, trace = decide(self.store, question)
        return groups, trace, question


class TestTheMorning(Shared):
    """The six minutes the story turns on."""

    def test_0843_email_gate_still_holds(self):
        groups, _, _ = self.ask("08:43")
        self.assertEqual(groups["decision"]["route"], "R017")
        self.assertEqual(groups["decision"]["gate"], 4)

    def test_0852_sheet_moved_and_nobody_has_confirmed(self):
        groups, trace, _ = self.ask("08:52")
        self.assertIsNone(groups["decision"]["gate"],
                          "a sheet alone must never move a rider")
        self.assertIsNone(groups["decision"]["marshal"])
        self.assertEqual(trace["decision"]["sheet_gate"], 7)
        self.assertEqual(trace["decision"]["reason"],
                         "no readable marshal confirmation")

    def test_0853_both_records_agree(self):
        groups, _, _ = self.ask("08:53")
        self.assertEqual(groups["decision"]["gate"], 7)
        self.assertIsNotNone(groups["decision"]["marshal"])

    def test_a_marshal_row_revoked_on_arrival_never_counts(self):
        """Revision 7 arrives at 08:54 with access_ends 08:54.

        Access cut-offs are exclusive, so that row is never readable, and a
        higher revision number must not drag the answer back to Gate 4.
        """
        for when in ("08:54", "09:00", "09:03"):
            with self.subTest(when=when):
                groups, trace, _ = self.ask(when)
                self.assertEqual(groups["decision"]["gate"], 7)
                self.assertEqual(trace["decision"]["marshal_revision"], 5)

    def test_a_future_sheet_has_no_effect_before_its_time(self):
        """Revision 8 is posted at 09:10 and puts R017 back at Gate 4."""
        groups, trace, _ = self.ask("09:03")
        self.assertEqual(trace["decision"]["sheet_revision"], 5)
        self.assertEqual(groups["decision"]["gate"], 7)


class TestIdentity(Shared):
    """29 people share this name in the rollout, 7 in the pilot."""

    def test_case_is_ignored_on_the_login(self):
        lower, _, _ = self.ask("09:00", login=MIRA)
        upper, _, _ = self.ask("09:00", login=MIRA.upper())
        self.assertEqual(lower, upper)

    def test_organisations_never_share_a_record(self):
        """ZZ holds the same address, the same employee key and route R017.

        A question carries its own trusted organisation, so a ZZ login is
        answered from ZZ records.  What must never happen is a record
        crossing between them, in either direction.
        """
        ours, _, _ = self.ask("09:00", org="TW")
        theirs, _, _ = self.ask("09:00", org="ZZ")
        self.assertTrue(ours["identity"] and theirs["identity"],
                        "fixture no longer has this address in both orgs")
        self.assertNotEqual(ours, theirs)
        self.assertFalse(_ids(ours) & _ids(theirs),
                         "no record may appear in two organisations' answers")
        for key in _ids(ours):
            row = self.store.alias_by_id.get(key)
            if row:
                self.assertEqual(row["org"], "TW")

    def test_an_unknown_login_returns_four_nulls(self):
        groups, _, _ = self.ask("09:00", login="nobody@tamarind.example")
        self.assertEqual(set(groups.values()), {None})

    def test_identity_is_a_staff_key_and_an_alias_row(self):
        groups, _, _ = self.ask("09:00")
        self.assertEqual(groups["identity"]["staff"], "U00803")
        self.assertIn(groups["identity"]["alias"], self.store.alias_by_id)


class TestPassage(Shared):
    """An address can change owner while an email is in transit."""

    def test_the_recipient_is_resolved_at_send_time(self):
        groups, _, _ = self.ask("09:03")
        row = self.store.alias_by_id[groups["passage"]["alias"]]
        self.assertEqual(row["staff"], groups["identity"]["staff"])

    def test_a_pass_to_a_mailbox_not_yet_hers_is_refused(self):
        """badge.825431@old.example was someone else's until 08:30.

        Two passes were sent to it before the handover. Neither may ever
        count for its new owner.
        """
        before = [
            mail for mail in self.store.mail_by_to.get(
                ("TW", "badge.825431@old.example"), ())
            if mail["sent"] < instant("2026-12-14T08:30+05:30")
        ]
        self.assertTrue(before, "fixture no longer contains the handover case")
        for mail in before:
            owner = self.store.owner_at("TW", mail["to"], mail["sent"])
            self.assertNotEqual(owner["staff"], "U00803")

    def test_a_lookalike_sender_is_not_the_ticket_office(self):
        """tickets@tamarind-ops.example writes the same subject lines."""
        decoys = [
            row for row in read(PILOT, "mail")
            if row["sender"] == "tickets@tamarind-ops.example"
            and PASS_LINE.match(row["body"].split("\n")[0])
        ]
        self.assertTrue(decoys, "fixture no longer contains the lookalike sender")
        indexed = {mail["id"] for slot in self.store.mail_by_to.values()
                   for mail in slot}
        for row in decoys:
            self.assertNotIn(row["id"], indexed)

    def test_a_quoted_pass_in_a_forward_is_prose(self):
        """A real pass line, quoted with '>' inside a forwarded chat."""
        forwarded = [
            row for row in read(PILOT, "mail")
            if row["sender"] == "dispatch-chat@works.example"
            and "Pass " in row["body"]
        ]
        self.assertTrue(forwarded, "fixture no longer contains a forwarded quote")
        for row in forwarded:
            self.assertIsNone(PASS_LINE.match(row["body"].split("\n")[0].strip()))

    def test_a_pass_for_yesterday_is_not_for_today(self):
        for slot in self.store.mail_by_to.values():
            for mail in slot:
                if mail["day"] != "2026-12-14":
                    break
            else:
                continue
            break
        else:
            self.skipTest("fixture has no other-day pass")
        groups, trace, _ = self.ask("09:03")
        self.assertIn("boarding pass for another day",
                      [item["why"] for item in trace["rejected"]])

    def test_both_sent_and_received_must_have_happened(self):
        """A pass sent at 07:11 does not land until 08:58."""
        early, late = self.ask("08:53")[0], self.ask("09:00")[0]
        self.assertEqual(early["passage"]["mail"], late["passage"]["mail"])
        for when in ("08:53", "09:00"):
            groups, _, _ = self.ask(when)
            mail = next(m for slot in self.store.mail_by_to.values()
                        for m in slot if m["id"] == groups["passage"]["mail"])
            self.assertLessEqual(mail["received"],
                                 instant("2026-12-14T%s+05:30" % when))


class TestForgetting(Shared):
    """A personal note must vanish the moment it is withdrawn."""

    def test_the_note_is_there_a_minute_before_the_cut_off(self):
        groups, _, _ = self.ask("08:53")
        self.assertEqual(groups["note"]["text"], "Wait by the blue kiosk")

    def test_the_cut_off_minute_itself_is_already_too_late(self):
        groups, _, _ = self.ask("08:54")
        self.assertIsNone(groups["note"])

    def test_the_withdrawn_text_never_reaches_the_explanation(self):
        groups, trace, question = self.ask("08:54")
        told = brief(self.store, question, groups, trace)
        blob = json.dumps(told, ensure_ascii=False)
        self.assertNotIn("blue kiosk", blob)
        self.assertNotIn("note", [item["what"] for item in told["ignored"]],
                         "even naming the category leaks that a note existed")

    def test_the_answer_is_otherwise_unchanged(self):
        before, _, _ = self.ask("08:53")
        after, _, _ = self.ask("08:54")
        for group in ("identity", "passage", "decision"):
            self.assertEqual(before[group], after[group])


class TestLiveChanges(Shared):
    """Updates and duplicates, applied to a running index."""

    def test_replaying_a_record_changes_nothing(self):
        store = Store.load(PILOT)
        question = at("09:00")
        before, _ = decide(store, question)
        row = next(r for r in read(PILOT, "dispatch")
                   if r["id"] == before["decision"]["sheet"])
        touched = store.apply("dispatch", dict(row))
        after, _ = decide(store, question)
        self.assertEqual(touched, (), "a known record must not re-enter the index")
        self.assertEqual(before, after)

    def test_a_late_move_withdraws_the_gate(self):
        store = Store.load(PILOT)
        question = at("09:00")
        before, _ = decide(store, question)
        self.assertEqual(before["decision"]["gate"], 7)
        store.apply("dispatch", {
            "id": "test-late-move", "org": "TW",
            "trip": before["passage"]["trip"], "route": "R017",
            "day": "2026-12-14", "at": "2026-12-14T08:58+05:30",
            "revision": 42, "kind": "sheet", "status": "approved",
            "gate": 11, "access_ends": None, "departure": "09:10"})
        after, _ = decide(store, question)
        self.assertIsNone(after["decision"]["gate"])
        self.assertEqual(after["decision"]["sheet"], "test-late-move")

    def test_a_correction_has_to_say_it_is_one(self):
        """Same id, different content: a replay by default, a fix on request.

        A correction and a replayed duplicate look identical on the wire, so
        the caller has to name which one it meant.
        """
        store = Store.load(PILOT)
        question = at("09:00")
        before, _ = decide(store, question)
        sheet_id = before["decision"]["sheet"]
        wrong = next(r for r in read(PILOT, "dispatch") if r["id"] == sheet_id)

        store.apply("dispatch", dict(wrong, gate=11))
        quiet, _ = decide(store, question)
        self.assertEqual(before, quiet, "an unflagged replay must change nothing")

        store.apply("dispatch", dict(wrong, gate=11), replace=True)
        fixed, _ = decide(store, question)
        self.assertEqual(fixed["decision"]["sheet"], sheet_id)
        self.assertIsNone(fixed["decision"]["gate"],
                          "the corrected sheet now disagrees with the marshal")

    def test_a_correction_leaves_no_stale_copy_behind(self):
        store = Store.load(PILOT)
        question = at("09:00")
        before, _ = decide(store, question)
        sheet_id = before["decision"]["sheet"]
        row = next(r for r in read(PILOT, "dispatch") if r["id"] == sheet_id)
        store.apply("dispatch", dict(row, gate=11), replace=True)
        slot = store.dispatch[(row["org"], row["trip"], row["day"])]
        copies = [one for one in slot if one["id"] == sheet_id]
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0]["gate"], 11)

    def test_a_draft_cannot_move_anybody(self):
        store = Store.load(PILOT)
        question = at("09:00")
        before, _ = decide(store, question)
        store.apply("dispatch", {
            "id": "test-draft", "org": "TW",
            "trip": before["passage"]["trip"], "route": "R017",
            "day": "2026-12-14", "at": "2026-12-14T08:58+05:30",
            "revision": 77, "kind": "sheet", "status": "draft",
            "gate": 11, "access_ends": None, "departure": "09:10"})
        after, _ = decide(store, question)
        self.assertEqual(before, after)


class TestBadInput(Shared):
    """A judge's dataset will not be this one. It must still be answerable."""

    def test_a_row_missing_a_required_field_is_dropped_not_fatal(self):
        store = Store.load(PILOT)
        before = store.counts["mail"]
        touched = store.apply("mail", {"id": "broken", "org": "TW",
                                       "sent": "2026-12-14T08:00+05:30",
                                       "received": "2026-12-14T08:00+05:30",
                                       "body": "Pass 1 | Cancel | 2026-12-14"})
        self.assertEqual(touched, ())
        self.assertEqual(store.counts["mail"], before, "a dropped row is not counted")
        self.assertEqual(store.dropped["mail"]["to"], 1)

    def test_a_dropped_row_does_not_disturb_the_answers(self):
        store = Store.load(PILOT)
        question = at("09:00")
        before, _ = decide(store, question)
        store.apply("dispatch", {"id": "broken-2", "org": "TW", "day": "2026-12-14"})
        after, _ = decide(store, question)
        self.assertEqual(before, after)

    def test_a_wholly_unusable_table_is_refused_out_loud(self):
        """Silently answering null for everyone is worse than stopping.

        If a field has been renamed, every row drops and every answer would
        be null — a file that grades zero while reporting success.
        """
        store = Store()
        for row in read(PILOT, "staff"):
            store.apply("aliases", {"id": row["id"], "org": row["org"],
                                    "staff": row["staff"]})       # no email
        store.finish()
        with self.assertRaises(ValueError) as raised:
            store.audit()
        self.assertIn("aliases", str(raised.exception))
        self.assertIn("email", str(raised.exception))

    def test_an_unknown_organisation_answers_four_nulls(self):
        groups, _, _ = self.ask("09:00", org="QQ")
        self.assertEqual(set(groups.values()), {None})

    def test_a_question_on_another_day_finds_no_pass(self):
        """The service day comes from the question, not a hardcoded date."""
        question = {"id": "test", "org": "TW", "login": MIRA,
                    "now": instant("2026-12-15T09:00+05:30"), "text": ""}
        groups, _ = decide(self.store, question)
        self.assertIsNotNone(groups["identity"], "her login is still live")
        self.assertIsNone(groups["passage"], "but no pass was issued for the 15th")
        self.assertIsNone(groups["decision"])
        self.assertIsNone(groups["note"])


class TestInterface(unittest.TestCase):
    """The front end has no compiler. These are its type checks."""

    WEB = HERE / "chief" / "web"

    def setUp(self):
        if not (self.WEB / "app.js").is_file():
            self.skipTest("web assets not present")
        self.html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.js = (self.WEB / "app.js").read_text(encoding="utf-8")

    def test_every_element_the_script_reaches_for_exists(self):
        """A missing id is a TypeError that kills the whole script.

        This exact bug shipped once: the clock's am/pm span was written
        with a class where the script wanted an id, so the first paint
        threw, the film never loaded, and pressing Play did nothing at
        all — silently.
        """
        ids = set(re.findall(r'id="([A-Za-z0-9_-]+)"', self.html))
        wanted = set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', self.js))
        missing = sorted(wanted - ids - {"flash"})
        self.assertEqual(missing, [], "app.js reaches for ids that do not exist")

    def test_nothing_toggled_with_hidden_forces_a_display(self):
        """`[hidden]` loses to any author `display`, so guard it globally.

        This one shipped too: the dataset sheet was display:grid, so its
        close button could never hide it.
        """
        css = (self.WEB / "styles.css").read_text(encoding="utf-8")
        self.assertRegex(
            css, r"\[hidden\][^{]*\{[^}]*display:\s*none\s*!important",
            "styles.css must neutralise [hidden] against author display rules")


class TestClock(unittest.TestCase):
    """Offsets are parsed, not compared as text."""

    def test_the_same_instant_written_two_ways_is_equal(self):
        self.assertEqual(instant("2026-12-14T08:52+05:30"),
                         instant("2026-12-14T03:22+00:00"))

    def test_output_is_india_time_to_the_minute(self):
        self.assertEqual(ist(instant("2026-12-14T03:22+00:00")),
                         "2026-12-14T08:52+05:30")

    def test_the_service_day_is_local_not_utc(self):
        self.assertEqual(service_day(instant("2026-12-14T03:10+00:00")),
                         "2026-12-14")

    def test_the_pass_line_must_be_exact(self):
        good = "Pass 7 | Board trip26344870def3 | 2026-12-14"
        self.assertTrue(PASS_LINE.match(good))
        for bad in (
            "> Pass 7 | Board trip26344870def3 | 2026-12-14",
            "Pass 7 | Boarding trip26344870def3 | 2026-12-14",
            "Pass seven | Board trip26344870def3 | 2026-12-14",
            "Pass 7 | Board | 2026-12-14",
            "Pass 7 | Board trip26344870def3 | 2026-12-14 ok",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(PASS_LINE.match(bad))

    def test_a_cancellation_carries_no_trip(self):
        found = PASS_LINE.match("Pass 9 | Cancel | 2026-12-14")
        self.assertIsNotNone(found)
        self.assertIsNone(found.group(2))


class TestOutputShape(Shared):
    """What the checker reads."""

    def test_every_group_is_present_on_every_row(self):
        groups, _, _ = self.ask("09:00")
        self.assertEqual(set(groups), {"identity", "passage", "decision", "note"})

    def test_no_group_carries_an_extra_field(self):
        groups, _, _ = self.ask("09:00")
        self.assertEqual(set(groups["identity"]), {"staff", "alias"})
        self.assertEqual(set(groups["passage"]), {"mail", "alias", "trip"})
        self.assertEqual(set(groups["decision"]), {"route", "gate", "sheet", "marshal"})
        self.assertEqual(set(groups["note"] or {"source": 1, "text": 1}),
                         {"source", "text"})

    def test_rows_serialise_without_nan(self):
        groups, _, _ = self.ask("09:00")
        json.dumps(dict(groups, q="test"), allow_nan=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
