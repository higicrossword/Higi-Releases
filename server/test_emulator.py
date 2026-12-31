import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from unittest.mock import patch

import fallback as f
from firebase_qa import EmulatorStore
from test_fallback import fixture


class Isolation(unittest.TestCase):
    def test_no_endpoint_override(self):
        for port, name in [
            ("https://example.org", None),
            (443, None),
            (9000, "../other"),
        ]:
            with self.assertRaises(ValueError):
                EmulatorStore(port, name)


@unittest.skipUnless(os.getenv("HIGI_EMULATOR_PORT"), "local RTDB emulator required")
class FirebaseTests(unittest.TestCase):
    def setUp(self):
        self.store = EmulatorStore(int(os.environ["HIGI_EMULATOR_PORT"]))
        self.target, self.outcome = fixture()
        self.target = replace(self.target, thread="thread", physical=("historical",))
        self.node = f.digest(self.target.source.encode())
        self.base = {"rooms": {"other": {"value": 17}}}
        self.write(self.base)

    def read(self):
        return self.store._request("GET")[0]

    def write(self, value):
        _, tag = self.store._request("GET")
        self.assertIsNotNone(self.store._request("PUT", value, tag))

    def submit(self):
        return f.handoff(self.target, self.outcome, self.store)

    def test_roundtrip(self):
        self.assertEqual(self.submit(), "created")
        data = self.read()
        record = f.validated(self.target, *self.outcome)
        del record["answers"]  # RTDB omits empty maps
        self.assertEqual(data, self.base | {"canonicalPuzzles": {self.node: record}})
        self.assertEqual(self.submit(), "preserved")
        self.assertEqual(self.read(), data)

    def test_phone_paths(self):
        for branch in f.PHONE:
            key = (
                f.digest((self.target.issue + "\nthread").encode())
                if branch == "weeklyOverrides"
                else self.node
            )
            data = self.base | {branch: {key: {"uid": "phone"}}}
            self.write(data)
            self.assertEqual(self.submit(), "phone_state", branch)
            self.assertEqual(self.read(), data)
        for key, value in [
            ("old", "legacy"),
            ("historical", "other"),
            ("old", self.target.issue + ":v:" + "2" * 24),
        ]:
            data = {
                "canonicalPuzzles": {
                    key: {"issueKey": value, "clueEdits": {"H_1": "ידני"}}
                }
            }
            self.write(data)
            self.assertEqual(self.submit(), "preserved")
            self.assertEqual(self.read(), data)

    def test_concurrent(self):
        first = Barrier(4)
        request = self.store._request

        def race(method, *args):
            result = request(method, *args)
            if method == "GET" and result[0] == self.base:
                first.wait(timeout=10)
            return result

        with patch.object(self.store, "_request", race), ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.submit(), range(4)))
        self.assertCountEqual(results, ["created"] + ["preserved"] * 3)

    def test_phone_wins_between_read_and_commit(self):
        request = self.store._request
        changed = self.base | {"canonicalProcessing": {self.node: {"owner": "phone"}}}

        def race(method, *args):
            if method == "PUT":
                self.assertIsNotNone(request("PUT", changed, args[-1]))
            return request(method, *args)

        with patch.object(self.store, "_request", race):
            self.assertEqual(self.submit(), "phone_state")
        self.assertEqual(self.read(), changed)

    def test_lost_ack(self):
        request = self.store._request

        def timeout(method, *args):
            result = request(method, *args)
            if method == "PUT":
                raise TimeoutError
            return result

        with patch.object(self.store, "_request", timeout):
            self.assertEqual(self.submit(), "unconfirmed")
        self.assertEqual(self.submit(), "preserved")

    def test_unavailable_or_malformed(self):
        with patch.object(self.store, "_request", side_effect=ConnectionRefusedError):
            self.assertEqual(self.submit(), "unconfirmed")
        self.assertEqual(self.read(), self.base)
        self.write({"canonicalPuzzles": "broken"})
        self.assertEqual(self.submit(), "unknown_state")
        self.assertEqual(self.read(), {"canonicalPuzzles": "broken"})

    def test_empty_fixture(self):
        self.store = EmulatorStore(self.store.port)
        self.assertIsNone(self.read())
        self.assertEqual(self.submit(), "created")
        self.assertEqual(list(self.read()["canonicalPuzzles"]), [self.node])

    def test_failed_decode_never_reserves(self):
        self.assertEqual(f.handoff(self.target, None, self.store), "regular")
        draft, result = self.outcome
        self.assertEqual(
            f.handoff(self.target, (draft | {"review": True}, result), self.store),
            "regular",
        )
        self.assertEqual(self.read(), self.base)
        phone = self.base | {"canonicalProcessing": {self.node: {"owner": "phone"}}}
        self.write(phone)
        self.assertEqual(self.submit(), "phone_state")
        self.assertEqual(self.read(), phone)

    def test_replay_never_takes_a_phone_slot(self):
        draft, result = self.outcome
        for selection in ({"index": 0}, {"index": 1, "missing": ["H1"]}):
            replay = draft | {"source": "replay", "selection": selection}
            self.assertEqual(
                f.handoff(self.target, (replay, result), self.store), "regular"
            )
            self.assertEqual(self.read(), self.base)
        self.assertEqual(self.submit(), "created")
