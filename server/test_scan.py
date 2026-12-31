import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scan
import sources as s


class TestDiscovery(unittest.TestCase):
    def test_active(self):
        for t, k in [
            ("דקל בנו 30/12/26", "YEDIOTH_WEDNESDAY_DEKEL"),
            ("ידיעות דקל בנו 28.12.26", "YEDIOTH_MONDAY_DEKEL"),
            ("תרתי משמע 2243 דקל בנו 25/12/26", "TARTEY_DEKEL"),
            ("מעריב תשבצי אורח 25/12/26", "GUEST_AVISHAI"),
            ("מעריב אורח 25/12/26", "GUEST_AVISHAI"),
            ("הארץ גלריה 25/12/2026", "GALLERY"),
            ("הארץ יורם הרועה 25/12/26", "HAARETZ_YORAM"),
        ]:
            self.assertEqual(s.classify(t, "thread")[0], k)
        self.assertEqual(
            s.classify("שכל 1962 יורם הרועה 29/12/26", "x"), ("SECHEL", "1962")
        )

    def test_retired(self):
        for t in [
            "צפנת פענח",
            "ברוך שפתרנו",
            "ברוך שפטרנו",
            "הגיון פשוט",
            "היגיון פשוט",
            "אינטל",
            "Intel",
            "איציק בלול",
            "יוסי קאופמן",
            "אלון לוזובסקי",
            "אלון לזובסקי",
        ]:
            self.assertIsNone(s.classify("תשבץ היגיון " + t + " 25/12/26", "id"))

    def test_kesher_ayin_exclusion(self):
        for name in ("קשר עין", "קשר־עין", "קשר_עין"):
            title = f"תשבץ היגיון {name} דקל בנו 28/12/26"
            self.assertIsNone(s.classify(title, "future"))
        self.assertIsNone(s.classify("תשבץ היגיון", "GLwbfpPofJ4"))
        monday = "YEDIOTH_MONDAY_DEKEL:20261228"
        self.assertEqual(
            s.classify("דקל בנו 28/12/26", "new"), tuple(monday.split(":"))
        )
        rows = [("OTHER:GLwbfpPofJ4",), (monday,), ("OTHER:aQ2LHmsqCt8",)]
        self.assertEqual(list(s.active_rows(rows)), rows[1:])

    def test_subject_not_reply(self):
        rows = s.listing(
            '<a href="/g/tartey_mashma/c/abc"><span class="o1DPKc">צפנת פענח</span>מעריב 2/2/26</a>'
        )
        self.assertEqual(rows, {"abc": "צפנת פענח"})

    def test_media(self):
        with self.assertRaises(OSError):
            s.media(b"<html>200 OK</html>")
        b = io.BytesIO()
        s.Image.new("RGB", (300, 300)).save(b, "PNG")
        self.assertEqual(s.media(b.getvalue()), "png")

    def test_attachment(self):
        base = "https://groups.google.com/group/tartey_mashma/attach/xyz/"
        urls = list(
            s.attachments(
                " ".join(
                    base + n
                    for n in (
                        "a.jpg?part=0.1&v=1",
                        "a.jpg?part=0.1",
                        "פתרון.jpg?part=0.2",
                    )
                )
            )
        )
        self.assertEqual(urls, [base + "a.jpg?part=0.1"])

    def test_destinations(self):
        for u in [
            "http://groups.google.com",
            "https://groups.google.com.evil.test",
            "https://localhost",
            "https://t.prcdn.co:8080",
            "https://foo@t.prcdn.co",
        ]:
            self.assertFalse(s.allowed(u))
        with self.assertRaises(s.Invalid):
            s.get(s.GROUP, token="no")

    def test_wrong_paper(self):
        with (
            patch.object(
                s,
                "get",
                side_effect=[
                    b'{"bearerToken":"aaaaaaaaaaaaaaaaaaaa"}',
                    json.dumps({"Issue": {"Issue": "wrong"}}).encode(),
                ],
            ),
            self.assertRaises(s.Invalid),
        ):
            s.israel("20261225")

    def test_durable_state_and_retry(self):
        with tempfile.TemporaryDirectory() as d:
            x = scan.Store(Path(d))

            def fail():
                raise OSError()

            with self.assertRaises(OSError):
                x.ingest("a", "group", fail)
            self.assertEqual(x.ingest("a", "group", lambda: {"jpeg": b"test"}), "new")
            x.db.close()
            x = scan.Store(Path(d))
            self.assertEqual(x.ingest("a", "group", fail), "cached")
            self.assertEqual(
                x.ingest("a", "direct", lambda: {"jpeg": b"test"}), "supplement"
            )
            self.assertEqual(
                x.db.execute("select count(*) from blobs").fetchone()[0], 1
            )
            x.db.close()

    def test_reject_other_issue(self):
        page = "https://groups.google.com/group/tartey_mashma/attach/xyz/מעריב-18-12-26.jpg?part=0.1"
        with (
            patch.object(s, "get", return_value=page.encode()) as get,
            self.assertRaises(s.Invalid),
        ):
            s.group_file("a", ("MAARIV_ODED_ROZEN", "20261225"))
        self.assertEqual(get.call_count, 1)

    def test_gallery_date(self):
        page = "/gallery/xword/2026-12-22/ty-article/x https://img.haarets.co.il/bs/a/b/2512.jpg"
        with patch.object(s, "get", return_value=page.encode()):
            self.assertEqual(s.gallery()[0].isoformat(), "2026-12-25")

    def test_partial_route_is_atomic(self):
        with tempfile.TemporaryDirectory() as path:
            store = scan.Store(Path(path))
            try:
                with self.assertRaises(s.Invalid):
                    store.ingest(
                        "a", "pressreader", lambda: {"json": b"{}", "jpeg": b""}
                    )
                self.assertFalse(store.db.execute("SELECT * FROM files").fetchall())
            finally:
                store.db.close()


class TestServer(unittest.TestCase):
    def test_loopback_guard(self):
        import secrets
        import threading
        from http.client import HTTPConnection

        token = secrets.token_hex(32)
        with (
            scan.local_server(None, 0, token) as server,
            patch.object(scan, "run", return_value={"new": 0}) as run,
        ):
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                for credential, expected in [("invalid", 401), (token, 200)]:
                    client = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                    client.request(
                        "POST",
                        "/scan",
                        headers={"Authorization": "Bearer " + credential},
                    )
                    response = client.getresponse()
                    self.assertEqual(response.status, expected)
                    response.read()
                    client.close()
                run.assert_called_once()
            finally:
                server.shutdown()
                thread.join()
