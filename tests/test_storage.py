"""Exercise the real SQLite store in a new, isolated directory for every test."""

import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException

from backend import config
from backend.integrations.shortcuts import make_handoff
from backend.storage import actions, database, memory, usage


class StorageTests(IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = {"BUDDY_DATA_DIR": temp.name, "USD_INR": "100"}
        self.now = datetime(2027, 4, 6, 14, 30, tzinfo=database.IST)
        for edit in (
            patch.dict(os.environ, self.config),
            patch.object(database, "clock", side_effect=lambda: self.now),
        ):
            edit.start()
            self.addCleanup(edit.stop)
        self.assertEqual(config.folder(), Path(temp.name).resolve())
        database.init()
        self.today = self.now.date()
        self.sid = "alice"

    @contextmanager
    def error(self, code):
        with self.assertRaises(HTTPException) as outcome:
            yield
        self.assertEqual(outcome.exception.status_code, code)

    def put(self, name, kind="note", sid="alice", day=None, **options):
        with database.db() as c:
            return memory.upsert(c, sid, kind, name, day or self.today, **options)

    def test_linked_trip_retries_update_and_forget(self):
        arrival = self.today + timedelta(days=7)
        trip = self.put("Goa", "trip", day=arrival)
        args = {"related": [trip["id"]], "i": "item-1"}
        item = self.put("Sweatshirt", "shopping_item", **args)
        self.assertEqual(item, self.put("Sweatshirt", "shopping_item", **args))
        self.assertEqual(len(database.history(self.sid)), 2)
        self.assertEqual(memory.shopping_context(self.sid), [trip, item])
        self.assertEqual(
            memory.memories(self.sid, arrival, arrival, "GOA", "trip"), [trip]
        )
        changed = self.put(
            "Sweatshirt", "shopping_item", expected=1, details={"done": True}, **args
        )
        self.assertEqual(changed["version"], 2)
        replay = self.put(
            "Sweatshirt", "shopping_item", expected=1, details={"done": True}, **args
        )
        self.assertEqual(replay, changed)
        self.assertEqual(memory.shopping_context(self.sid), [trip])
        with self.error(409):
            self.put("Overwrite", "shopping_item", expected=1, **args)
        self.assertEqual(len(database.history(self.sid)), 3)
        with database.db() as c:
            memory.forget(c, self.sid, trip["id"])
            remaining = memory.one(c, self.sid, item["id"])
        self.assertEqual(remaining["related"], [])
        self.assertEqual(remaining["version"], 3)
        self.assertEqual(memory.shopping_context(self.sid), [])
        with self.error(404):
            self.put("Resurrect", i=trip["id"], expected=1)
        with self.error(422):
            self.put("Self", i="loop", related=["loop"])

    def test_session_boundaries(self):
        self.put("Private trip", "trip", i="trip-A")
        with self.error(404):
            self.put("Foreign link", sid="bob", related=["trip-A"])
        with self.error(404), database.db() as c:
            memory.forget(c, "bob", "trip-A")
        self.put("Separate record", sid="bob", i="trip-A")
        action = actions.propose(self.sid, "daily_reminder", {"time": "17:00"})
        with self.error(404):
            actions.transition("bob", action["id"], "approved", make_handoff)
        self.assertEqual(
            [r["title"] for r in memory.memories(self.sid)], ["Private trip"]
        )
        self.assertEqual(
            [r["title"] for r in memory.memories("bob")], ["Separate record"]
        )
        self.assertEqual(len(database.history("bob")), 1)
        self.assertEqual(memory.shopping_context("bob"), [])

    def test_approval_required_and_replay_does_not_repeat_handoff(self):
        make = Mock(wraps=make_handoff)
        action = actions.propose(
            self.sid, "daily_reminder", {"time": "17:00", "title": "Private"}
        )
        self.assertTrue(action["requires_confirmation"])
        self.assertNotIn("handoff", action)

        def step(status):
            return actions.transition(self.sid, action["id"], status, make)

        for invalid in ("opened", "verified"):
            with self.error(409):
                step(invalid)
        make.assert_not_called()
        approved = step("approved")
        self.assertTrue(approved["handoff"]["url"].startswith("shortcuts://"))
        self.assertNotIn("Private", approved["handoff"]["url"])
        self.assertTrue(step("approved")["replayed"])
        make.assert_called_once()
        self.assertEqual(memory.memories(self.sid), [])
        with self.error(409):
            step("verified")
        opened = step("opened")
        self.assertEqual(opened["chip"]["details"]["state"], "opened")
        self.assertTrue(step("opened")["replayed"])
        verified = step("verified")
        self.assertEqual(verified["chip"]["details"]["time"], "17:00")
        self.assertEqual(verified["chip"]["details"]["state"], "verified")
        self.assertEqual(verified["chip"]["version"], 2)
        self.assertEqual(memory.memories(self.sid), [verified["chip"]])
        self.assertTrue(step("verified")["replayed"])
        with self.error(409):
            step("cancelled")
        self.assertNotIn("Private", str(database.history(self.sid)))

    def test_superseded_cancelled_and_expired_actions(self):
        def propose():
            return actions.propose(self.sid, "daily_reminder", {"time": "17:00"})["id"]

        original, current = propose(), propose()
        with self.error(409):
            actions.transition(self.sid, original, "approved", make_handoff)
        actions.transition(self.sid, current, "cancelled", make_handoff)
        with self.error(409):
            actions.transition(self.sid, current, "approved", make_handoff)
        overdue = propose()
        self.now += timedelta(minutes=16)
        with self.error(409):
            actions.transition(self.sid, overdue, "approved", make_handoff)
        self.assertEqual(memory.memories(self.sid), [])

    def pair(self):
        a, b = self.put("Same fact"), self.put("Same fact")
        suggestion = {
            "keep_id": a["id"],
            "duplicate_id": b["id"],
            "reason": "Repeated fact",
        }
        return a, b, suggestion

    def test_review_relinks_once_only_on_acceptance(self):
        a, b, pair = self.pair()
        linked = self.put("Third record", related=[b["id"]])
        proposals = memory.review(self.sid, [a, b], [pair])
        self.assertEqual(memory.review(self.sid, [a, b], [pair]), proposals)
        review = proposals[0]["id"]
        self.assertEqual(len(memory.memories(self.sid)), 3)
        with self.error(409):
            memory.resolve("bob", review, True)
        self.assertEqual(memory.resolve(self.sid, review, True)["status"], "accepted")
        with database.db() as c:
            self.assertEqual(
                memory.one(c, self.sid, linked["id"])["related"], [a["id"]]
            )
            with self.error(404):
                memory.one(c, self.sid, b["id"])
        with self.error(409):
            memory.resolve(self.sid, review, True)

    def test_review_reject_stale_and_conflicting(self):
        a, b, pair = self.pair()
        rid = memory.review(self.sid, [a, b], [pair])[0]["id"]
        self.assertEqual(memory.resolve(self.sid, rid, False)["status"], "rejected")
        self.assertEqual(memory.review(self.sid, [a, b], [pair]), [])
        self.assertEqual(len(memory.memories(self.sid)), 2)
        c, d, second = self.pair()
        stale = memory.review(self.sid, [c, d], [second])[0]["id"]
        edited = self.put("Changed", i=d["id"], expected=1, details={"distinct": True})
        with self.error(409):
            memory.resolve(self.sid, stale, True)
        self.assertEqual(memory.review(self.sid, [c, edited], [second]), [])
        self.assertEqual(len(memory.memories(self.sid)), 4)

    async def test_call_ledger_tracks_failed_unknown_and_free_costs(self):
        async def call(rid, cost):
            meta = {
                "cost_usd": cost,
                "input_tokens": 50,
                "output_tokens": 5,
                "cached_input_tokens": 12,
            }
            return await usage.tracked(
                self.sid,
                rid,
                "plan",
                "mock",
                "model",
                AsyncMock(return_value=("unlogged answer", meta)),
            )

        _, first = await call("turn-1", 0.005)
        os.environ["USD_INR"] = "50"
        await call("turn-2", 0)
        ledger = usage.billing(self.sid)
        self.assertEqual(ledger["total_inr"], 0.5)
        self.assertTrue(ledger["under_one_rupee"])
        self.assertEqual(ledger["calls"][0]["id"], first["call_id"])
        await call("turn-3", 0.01)
        self.assertFalse(usage.billing(self.sid)["under_one_rupee"])
        await call("turn-4", None)

        async def failure():
            self.assertEqual(usage.billing(self.sid)["calls"][-1]["status"], "pending")
            raise RuntimeError("private upstream content")

        with self.assertRaises(RuntimeError):
            await usage.tracked(self.sid, "turn-5", "plan", "mock", "model", failure)
        ledger = usage.billing(self.sid)
        self.assertEqual(ledger["calls"][-1]["status"], "failed")
        self.assertEqual(ledger["cloud_calls"], 5)
        self.assertEqual(ledger["unknown_costs"], 2)
        self.assertEqual(ledger["known_inr"], 1.0)
        self.assertIsNone(ledger["total_inr"])
        self.assertIsNone(ledger["under_one_rupee"])
        self.assertNotIn("private upstream content", str(ledger))
        self.assertNotIn("unlogged answer", str(ledger))
        self.assertEqual(usage.billing("bob")["cloud_calls"], 0)
