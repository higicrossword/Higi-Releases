import json
import os
import subprocess
import unittest
from urllib.parse import urlsplit

from qa_probe import check, REQUIRED
from qa_meter import FLASH, LITE, OUTPUT, CLAUDE, SOL

ENV = dict(zip(REQUIRED, ("https://higi-openai.test.workers.dev", "test", "test", "test")))
HEALTH = {"ok": True, "service": "higi-openai", "claudeAutoVersion": "0.15.241",
          "claudeAutoModel": CLAUDE, "claudeAutoEffort": "low", "model": SOL,
          "workerVersion": "boxes-v10-unreleased-rtl-length-order-check"}


class ProbeTests(unittest.TestCase):
    def test_empty_env_no_requests(self):
        def unexpected(*args):
            self.fail("network called")
        self.assertEqual(check({}, unexpected)["missing"], list(REQUIRED))

    def test_exact_requests(self):
        seen = []
        def fake(url, headers, data=None):
            seen.append(urlsplit(url).path)
            if url.endswith("/health"):
                self.assertIsNone(data)
                return 200, HEALTH
            if url.endswith("/decode") or url.endswith("/decode/claude"):
                self.assertEqual(data, b"{")
                self.assertEqual(headers["X-Firebase-AppCheck"], "test")
                if url.endswith("/claude"):
                    self.assertEqual(headers["Authorization"], "Bearer test")
                return 400, {"ok": False, "error": "Invalid JSON" if url.endswith("/claude") else "Invalid JSON body"}
            self.assertIsNone(data)
            self.assertEqual(headers, {"x-goog-api-key": "test"})
            model = url.split("/")[-1]
            return 200, {"name": "models/" + model, "supportedGenerationMethods": ["generateContent"],
                         "outputTokenLimit": OUTPUT[model]}
        self.assertTrue(check(ENV, fake)["ready"])
        self.assertEqual(seen, ["/health", "/decode", "/decode/claude",
                                "/v1beta/models/" + FLASH, "/v1beta/models/" + LITE])

    def test_changed_worker_skips_posts(self):
        seen = []
        def fake(url, headers, data=None):
            seen.append(data)
            return 200, {"ok": True}
        self.assertFalse(check(ENV, fake)["ready"])
        self.assertEqual(seen, [None, None, None])

    def test_denied_credentials(self):
        def fake(url, headers, data=None):
            if url.endswith("/health"):
                return 200, HEALTH
            return 401, {"error": "private error must not be logged"}
        report = check(ENV, fake)
        self.assertFalse(report["ready"])
        self.assertNotIn("private error", json.dumps(report))
        self.assertFalse(report["checks"]["worker_app_check"])
        self.assertNotIn("worker_firebase_id", report["checks"])

    @unittest.skipUnless(os.getenv("HIGI_WORKER_SOURCE"), "private Worker source required")
    def test_pinned_worker_rejects_payload(self):
        inputs = [["/decode", {"X-Firebase-AppCheck": "test"}, "{"],
                  ["/decode/claude", {"X-Firebase-AppCheck": "test", "Authorization": "Bearer test"}, "{"]]
        p = subprocess.run(["node", "worker_contract.mjs", os.environ["HIGI_WORKER_SOURCE"]],
                           input=json.dumps(inputs), text=True, capture_output=True, check=True)
        self.assertEqual([json.loads(line) for line in p.stdout.splitlines()],
                         [[400, {"ok": False, "error": "Invalid JSON body"}],
                          [400, {"ok": False, "error": "Invalid JSON"}]])
