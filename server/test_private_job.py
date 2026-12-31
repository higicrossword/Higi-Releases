import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import private_job as job


class PrivateTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        job.init(self.db)

    def add(self, issue, canonical):
        self.db.execute(
            "insert into identities values(?,?,?,?)",
            (issue, "digest", canonical, canonical + ":v:" + "0" * 24),
        )

    def test_monday_collision(self):
        name = "YEDIOTH_MONDAY_DEKEL:20261228"
        self.add("OTHER:x", name)
        self.assertIsNone(job.bind(self.db, "OTHER:x", "digest")["issueKey"])
        self.assertEqual(job.bind(self.db, name, "other")["issueKey"], name)

    def test_same_dynamic_id(self):
        for i in ["OTHER:x", "OTHER:y"]:
            self.add(i, "GROUP_test:20261228")
        for i in ["OTHER:x", "OTHER:y"]:
            self.assertEqual(job.bind(self.db, i, "digest")["status"], "conflict")

    def test_exact_attachment(self):
        record = ("OTHER:x", "group", "jpeg", job.digest(b"image"))
        with (
            patch.object(job.sources, "listing", return_value={"x": "תשבץ היגיון"}),
            patch.object(job.sources, "attachments", return_value=["file"]),
            patch.object(
                job.sources,
                "get",
                side_effect=[
                    b"listing",
                    b"page",
                    b"wrong",
                    b"listing",
                    b"page",
                    b"image",
                ],
            ),
            patch.object(
                job, "identify", return_value=("GROUP_test:20261228", "source")
            ) as resolver,
        ):
            job.resolve(self.db, None, [record])
            resolver.assert_not_called()
            job.resolve(self.db, None, [record])
            job.resolve(self.db, None, [record])
            resolver.assert_called_once()
        self.assertEqual(job.bind(self.db, "OTHER:x", record[-1])["status"], "matched")
        self.assertEqual(job.bind(self.db, "OTHER:x", "other")["status"], "unresolved")

    def test_offline_repeat_and_failed_retry(self):
        with tempfile.TemporaryDirectory() as t:
            state = Path(t)
            (state / "heb.traineddata").write_bytes(b"x")
            with sqlite3.connect(state / "sources.db") as src:
                src.executescript(
                    "create table files(issue,route,kind,hash); create table blobs(hash,data);"
                )
                src.execute(
                    "insert into files values(?,?,?,?)",
                    ("OTHER:x", "group", "jpeg", job.digest(b"x")),
                )
                src.execute("insert into blobs values(?,?)", (job.digest(b"x"), b"x"))
            private = state / "private"

            def run():
                return job.run(state, private, state / "heb.traineddata", state)

            def fake(issue, route, kind, data, folder, *args):
                (folder / "page.png").write_bytes(b"png")
                return {"grid_only": False}

            with (
                patch.object(job.analyze, "analyze", side_effect=fake) as analyze,
                patch.object(
                    job.decode,
                    "process",
                    side_effect=[
                        ValueError("invalid"),
                        {"candidate": {}, "missing": []},
                    ],
                ) as process,
                patch.object(job.sources, "get") as net,
            ):
                self.assertEqual(run(), 1)
                with sqlite3.connect(private / "private.db") as db:
                    for table in ("versions", "grids", "pages"):
                        self.assertEqual(
                            db.execute("select count(*) from " + table).fetchone()[0], 0
                        )
                self.assertEqual(run(), 0)
                self.assertEqual(run(), 0)
                self.assertEqual(analyze.call_count, 2)
                self.assertEqual(process.call_count, 2)
                net.assert_not_called()
