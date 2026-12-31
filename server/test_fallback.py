import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock

import decode
import fallback as f


def fixture():
    issue = "MAKOR_RISHON:20261225"
    target = f.Target(
        issue, issue + ":v:" + "1" * 24, "f" * 64, ("legacy", "match"), True
    )
    rows = ["." * 7] * 7
    lengths = decode.slots(rows)
    result = {
        "issue": issue,
        "hash": target.image_hash,
        "grid": {"rows": rows},
        "manual": [],
        "review": False,
        "grid_only": False,
        "missing": [],
        "segments": {k: [[0, n * 10, 40, n * 10 + 9]] for n, k in enumerate(lengths)},
    }
    c = decode.payload(result, {k: "בדיקה (7)" for k in lengths})
    draft = {
        "hash": target.image_hash,
        "issue": issue,
        "identity": {
            "status": "catalog",
            "issueKey": issue,
            "sourceKey": target.source,
        },
        "candidate": c,
        "review": False,
        "warnings": {},
        "partial": {},
        "missing": [],
    }
    return target, (draft, result)


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.target, self.outcome = fixture()
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.store = f.OfflineStore(self.db)
        self.node = f.digest(self.target.source.encode())

    def nodes(self):
        return self.db.execute("select * from qa_nodes order by branch,node").fetchall()

    def run_handoff(self):
        return f.handoff(self.target, self.outcome, self.store)

    def test_missing_and_inflight(self):
        store = Mock()
        self.assertEqual(f.handoff(self.target, None, store), "regular")
        draft, result = self.outcome
        for state in (
            "missing",
            "partial",
            "warnings",
            "review",
            "length_review",
            "selection",
        ):
            self.assertEqual(
                f.handoff(self.target, (draft | {state: True}, result), store),
                "regular",
            )
        store.create_if_clear.assert_not_called()

    def test_provider_failure(self):
        def offline(model, request):
            raise TimeoutError

        values, attempts = decode.chain(
            {"H": ["H1"], "V": ["V1"]}, b"test", offline, {"H1": 3, "V1": 3}
        )
        self.assertEqual(len(attempts), 4)
        self.assertEqual(values, {})
        self.assertEqual(f.handoff(self.target, None, self.store), "regular")
        self.assertEqual(self.nodes(), [])

    def test_reject_bad_content(self):
        for field, value in [
            ("clues", {}),
            ("gridSignature", "bad"),
            ("issueKey", "other"),
            ("clueEdits", {"H_1": 1}),
            ("revision", 2),
        ]:
            draft, result = deepcopy(self.outcome)
            draft["candidate"][field] = value
            self.assertEqual(
                f.handoff(self.target, (draft, result), self.store), "regular"
            )
        for text in ["א (5)", "א", "ראה 1 מאוזן"]:
            draft, result = deepcopy(self.outcome)
            draft["candidate"]["clues"]["H_1"] = text
            self.assertEqual(
                f.handoff(self.target, (draft, result), self.store), "regular"
            )
        self.assertFalse(self.nodes())

    def test_manual_or_conflicting_crop(self):
        draft, result = self.outcome
        for key, val in [("manual", ["H1"]), ("review", True), ("missing", ["H1"])]:
            self.assertEqual(
                f.handoff(self.target, (draft, result | {key: val}), self.store),
                "regular",
            )
        result["segments"]["H1"] = result["segments"]["V1"]
        self.assertEqual(self.run_handoff(), "regular")
        self.assertFalse(self.nodes())

    def test_missing_identity_and_foreign_source(self):
        for target in [
            replace(self.target, resolved=False),
            replace(self.target, image_hash="0" * 64),
            replace(self.target, source=self.target.issue),
        ]:
            self.assertEqual(f.handoff(target, self.outcome, self.store), "regular")
        self.assertFalse(self.nodes())

    def test_phone_active_or_already_attempted(self):
        for branch in (
            "canonicalAiAttempts",
            "canonicalProcessing",
            "decodeFailures",
            "withdrawnWeekly",
            "weeklyOverrides",
        ):
            with self.db:
                self.db.execute("delete from qa_nodes")
                self.db.execute(
                    "insert into qa_nodes values(?,?,?)",
                    (branch, self.node, '{"uid":"phone"}'),
                )
            before = self.nodes()
            self.assertEqual(self.run_handoff(), "phone_state")
            self.assertEqual(before, self.nodes())

    def test_preserve_phone_edits_and_historical_keys(self):
        for node, issue in [
            (self.node, "other"),
            ("old", self.target.source),
            ("legacyNode", "legacy"),
            (f.digest(b"match"), "other"),
        ]:
            with self.db:
                self.db.execute("delete from qa_nodes")
                self.db.execute(
                    "insert into qa_nodes values(?,?,?)",
                    (
                        "canonicalPuzzles",
                        node,
                        json.dumps(
                            {
                                "issueKey": issue,
                                "clueEdits": {"H_1": 2},
                                "clueRegionLines": {"H_1": "manual"},
                            }
                        ),
                    ),
                )
            before = self.nodes()
            self.assertEqual(self.run_handoff(), "preserved")
            self.assertEqual(before, self.nodes())

    def test_single_commit_and_retry(self):
        self.assertEqual(self.run_handoff(), "created")
        before = self.nodes()
        self.assertEqual(self.run_handoff(), "preserved")
        self.assertEqual(self.nodes(), before)
        self.assertEqual(len(before), 1)
        self.assertEqual(before[0][:2], ("canonicalPuzzles", self.node))
        self.assertEqual(json.loads(before[0][2])["issueKey"], self.target.source)

    def test_drop_before_and_after_commit(self):
        store = Mock()
        store.create_if_clear.side_effect = TimeoutError
        self.assertEqual(f.handoff(self.target, self.outcome, store), "unconfirmed")
        self.assertFalse(self.nodes())

        def dropped(*args):
            self.store.create_if_clear(*args)
            raise TimeoutError

        store.create_if_clear.side_effect = dropped
        self.assertEqual(f.handoff(self.target, self.outcome, store), "unconfirmed")
        self.assertEqual(self.run_handoff(), "preserved")

    def test_rollback(self):
        self.db.execute(
            "CREATE TRIGGER crash AFTER INSERT ON qa_nodes BEGIN SELECT RAISE(ABORT,'crash'); END"
        )
        self.assertEqual(self.run_handoff(), "unconfirmed")
        self.assertFalse(self.nodes())

    def test_simultaneous_writers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.db"
            barrier = Barrier(2)

            def publish():
                with closing(sqlite3.connect(path)) as db:
                    store = f.OfflineStore(db)
                    barrier.wait(timeout=5)
                    return f.handoff(self.target, self.outcome, store)

            with ThreadPoolExecutor(2) as pool:
                jobs = [pool.submit(publish) for _ in range(2)]
                self.assertEqual(
                    sorted(job.result() for job in jobs), ["created", "preserved"]
                )

    def test_phone_claim_during_cloud_decode(self):
        # Phone wins after the cloud has started but before its final transaction.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "phone.db"
            with closing(sqlite3.connect(path)) as phone:
                f.OfflineStore(phone)
                ready = Barrier(2)

                def finish():
                    with closing(sqlite3.connect(path)) as db:
                        store = f.OfflineStore(db)
                        ready.wait(timeout=5)
                        return f.handoff(self.target, self.outcome, store)

                with ThreadPoolExecutor(1) as pool:
                    future = pool.submit(finish)
                    with phone:
                        phone.execute("BEGIN IMMEDIATE")
                        phone.execute(
                            "insert into qa_nodes values(?,?,?)",
                            ("canonicalProcessing", self.node, '{"uid":"phone"}'),
                        )
                        ready.wait(timeout=5)
                    self.assertEqual(future.result(), "phone_state")
                self.assertEqual(
                    phone.execute("select branch from qa_nodes").fetchall(),
                    [("canonicalProcessing",)],
                )

    def test_private_job_outage(self):
        work = Mock(side_effect=OSError("offline"))
        self.assertEqual(f.finish(self.target, work, self.store), "regular")
        self.assertFalse(self.nodes())

    def test_torn_response(self):
        self.assertEqual(
            f.finish(self.target, lambda: ({}, {}), self.store), "unconfirmed"
        )
        self.assertFalse(self.nodes())

    def test_private_to_shared_gate(self):
        from private_job import bind, init, packed

        with closing(sqlite3.connect(":memory:")) as db:
            init(db)
            issue = "OTHER:synthetic"
            canonical = "GROUP_1234567890123456:20261225"
            target = replace(
                self.target, issue=canonical, source=canonical + ":v:" + "2" * 24
            )

            def deliver():
                return f.deliver(db, issue, "group", target, self.store)

            self.assertEqual(deliver(), "regular")
            draft, result = self.outcome
            draft["issue"] = result["issue"] = issue
            result["route"] = "group"
            db.execute(
                "insert into identities values(?,?,?,?)",
                (issue, target.image_hash, canonical, target.source),
            )
            draft["identity"] = bind(db, issue, target.image_hash)
            draft["candidate"].update(issueKey=canonical, title=issue)
            db.execute("insert into grids values(?,?)", ("grid", packed(result)))
            for revision in ["review", "approved"]:
                draft["review"] = revision == "review"
                db.execute(
                    "insert into versions(id,issue,route,hash,draft,analysis) values(?,?,?,?,?,?)",
                    (
                        revision,
                        issue,
                        "group",
                        target.image_hash,
                        packed(draft),
                        "grid",
                    ),
                )
                self.assertEqual(deliver(), "regular" if draft["review"] else "created")
            self.assertEqual(deliver(), "preserved")
            self.assertEqual(len(self.nodes()), 1)
