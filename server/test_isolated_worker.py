import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image
import decode
from qa_meter import IsolatedClient, Ledger, Stop, CLAUDE, FLASH, SOL, LITE
from qa_worker_setup import setup

ENV = {"HIGI_QA_WORKER_URL": "https://higi-server-qa.fixture.workers.dev",
       "HIGI_QA_SERVER_TOKEN": "A"*43}
HEALTH = {"ok":True,"service":"higi-server-qa","version":"higi-server-qa-v1",
          "authConfigured":True,"paidEnabled":False}
READY = {"ok":True,"service":"higi-server-qa","version":"higi-server-qa-v1",
         "providers":{"claude":False,"openai":False,"gemini":False},"paidEnabled":False}

class TestIsolatedWorker(unittest.TestCase):
    def test_health_disabled(self):
        def fake(url,headers,data=None):
            self.assertIsNone(data)
            if url.endswith("/health"):
                self.assertEqual(headers,{})
                return 200,HEALTH
            self.assertEqual(headers,{"Authorization":"Bearer "+"A"*43})
            return 200,READY
        client=IsolatedClient(None,ENV,fake)
        self.assertEqual(client.health(require_paid=False),READY)
        with self.assertRaises(Stop):
            client.health()

    def test_zero_cost_probe(self):
        from qa_probe import check
        seen=[]
        def fake(url, headers, data=None):
            self.assertIsNone(data)
            seen.append(url)
            if url.endswith("/health"):
                return 200,HEALTH
            self.assertEqual(headers,{"Authorization":"Bearer "+"A"*43})
            return 200,READY
        report=check(ENV,fake)
        self.assertTrue(report["ready"])
        self.assertFalse(report["checks"]["paidEnabled"])
        self.assertEqual(len(seen),2)

    def test_all_routes_budget(self):
        cases=[]
        with tempfile.TemporaryDirectory() as tmp:
            ledger=Ledger(Path(tmp)/"ledger.sqlite")
            try:
                def fake(url,headers,data=None):
                    cases.append(url)
                    self.assertTrue(url.startswith(ENV["HIGI_QA_WORKER_URL"]+"/decode"))
                    self.assertEqual(set(headers),{"Content-Type","Authorization"})
                    if "/gemini/" in url:
                        return 200,{"usageMetadata":{"promptTokenCount":10,"candidatesTokenCount":20,"totalTokenCount":30}}
                    model=CLAUDE if url.endswith("/claude") else SOL
                    return 200,{"ok":True,"model":model,"usage":{"input_tokens":10,"output_tokens":20}}
                client=IsolatedClient(ledger,ENV,fake)
                buf=io.BytesIO()
                Image.new("RGB",(10,10)).save(buf,format="PNG")
                for model in (CLAUDE,FLASH,SOL,LITE):
                    payload=decode.request(model,{"H":["H1"],"V":["V1"]},[buf.getvalue()],"SECHEL",None)
                    client.call("test",model,payload)
                self.assertEqual(len(ledger.report()["calls"]),4)
                self.assertEqual(ledger.report()["pending"],0)
                self.assertGreater(ledger.report()["measured"],0)
            finally:
                ledger.db.close()

    @unittest.skipUnless(os.getenv("HIGI_WORKER_SOURCE"),"private Worker source required")
    def test_generated_worker(self):
        old_umask=os.umask(0o077)
        try:
            with tempfile.TemporaryDirectory() as d:
                folder=setup(Path(os.environ["HIGI_WORKER_SOURCE"]),Path(d)/"private")
                self.assertIn('QA_ENABLE_AI = "false"',(folder/"wrangler.toml").read_text())
                self.assertNotIn((folder/"server-token").read_text(),(folder/"wrangler.toml").read_text())
                self.assertNotIn("identitytoolkit.googleapis.com",(folder/"worker.mjs").read_text())
                subprocess.run(["node","test_qa_worker.mjs",str(folder/"worker.mjs")],check=True,capture_output=True)
        finally:
            os.umask(old_umask)
