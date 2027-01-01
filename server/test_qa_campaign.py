import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image
import decode
from qa_campaign import select, sources
from qa_meter import CAP, Client, Ledger, Stop, CLAUDE, FLASH, SOL, LITE, measure

ENV = dict(HIGI_WORKER_URL="https://higi-openai.fixture.workers.dev",
           HIGI_APP_CHECK="test", HIGI_ID_TOKEN="test", HIGI_GEMINI_KEY="test")


class Campaign(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name)/"test.db"
        self.ledger = Ledger(self.path)
        self.addCleanup(self.ledger.db.close)
        img = io.BytesIO()
        Image.new("RGB",(16,16)).save(img,"PNG")
        self.page = img.getvalue()
        self.keys = {"H":["H1"], "V":["V1"]}

    def body(self, model):
        return decode.request(model,self.keys,self.page)

    def test_families(self):
        rows = [(s+":20261231","groups","png","abc") for s in sources.REQUIRED]
        self.assertEqual(len(select(rows)),12)
        self.assertEqual(select(rows+[(rows[0][0],"pressreader","png","q"),
                                      ("OTHER:abc","groups","png","q")]),select(rows))

    def test_restart(self):
        client = Client(self.ledger,ENV,lambda *a: (502,{}))
        with self.assertRaises(Stop):
            client.call("x",CLAUDE,self.body(CLAUDE))
        other = Ledger(self.path)
        self.addCleanup(other.db.close)
        self.assertGreater(other.report()["pending"],0)
        with self.assertRaises(Stop):
            other.reserve("y",FLASH)

    def test_budget(self):
        calls = []
        def http(*args):
            calls.append(1)
            return 200,dict(ok=True,model=CLAUDE,usage=dict(input_tokens=128000,output_tokens=10000))
        client=Client(self.ledger,ENV,http)
        with self.assertRaises(Stop):
            for n in range(12):
                client.call(str(n),CLAUDE,self.body(CLAUDE))
        self.assertEqual(len(calls),5)
        self.assertEqual(self.ledger.report()["measured"],1780000000)
        self.assertLess(self.ledger.report()["measured"],CAP)

    def test_google(self):
        reply=dict(usageMetadata=dict(promptTokenCount=1000,candidatesTokenCount=400,
                   thoughtsTokenCount=100,totalTokenCount=1500))
        self.assertEqual(measure(FLASH,reply,"2027-01-01"),(1000,500,5250000))
        self.assertEqual(measure(FLASH,reply,"2026-12-31"),(1000,500,2625000))
        self.assertEqual(measure(LITE,reply,"2027-01-01"),(1000,500,1550000))
        def http(url,headers,data):
            self.assertEqual(set(headers),{"Content-Type","x-goog-api-key"})
            return 200,reply
        c=Client(self.ledger,ENV,http)
        for _ in range(2):
            c.call("a",FLASH,self.body(FLASH))
        with self.assertRaises(Stop):
            c.call("a",FLASH,self.body(FLASH))

    def test_fallback(self):
        def http(url,headers,data):
            if "googleapis" in url:
                return 200,dict(usageMetadata=dict(promptTokenCount=100,totalTokenCount=200),
                                candidates=[])
            model=json.loads(data)["model"]
            row=dict(number=1,clue="בדיקה",length="3",lengthRtl="3")
            return (422 if model==CLAUDE else 200),dict(model=model,ok=model==SOL,
                usage=dict(input_tokens=50,output_tokens=100),across=[row],down=[row])
        client=Client(self.ledger,ENV,http)
        values, attempts=decode.chain(self.keys,self.page,lambda m,b:client.call("a",m,b),
                                      {"H1":3,"V1":3})
        self.assertEqual(attempts[-1],[SOL,"accepted"])
        self.assertEqual(len(self.ledger.report()["calls"]),3)

    @unittest.skipUnless(os.getenv("HIGI_WORKER_SOURCE"),"private Worker source required")
    def test_contract(self):
        payload=[]
        def record(url,headers,data=None):
            payload.append([urlsplit(url).path,headers,data.decode() if data else None])
            return 200,dict(ok=True,model=json.loads(data)["model"],
                            usage=dict(input_tokens=1,output_tokens=1))
        client=Client(self.ledger,ENV,record)
        payload.append(["/health",{},None])
        for m in (CLAUDE,SOL):
            client.call("sample",m,self.body(m))
        out=subprocess.check_output(["node",str(Path(__file__).with_name("worker_contract.mjs")),
            os.environ["HIGI_WORKER_SOURCE"]],input=json.dumps(payload),text=True)
        results=iter(map(json.loads,out.splitlines()))
        client.http=lambda *a:next(results)
        client.health()
        for m in (CLAUDE,SOL):
            reply=client.call("fixture",m,self.body(m))
            self.assertEqual(reply["decodeSchema"],"exact-clue-keys-v1")
            self.assertEqual(len(decode.parse_response(m,self.keys,reply)),2)

    def test_all_sources_offline(self):
        import sqlite3
        from contextlib import closing, redirect_stdout
        from types import SimpleNamespace
        from unittest.mock import patch
        import qa_campaign as q

        root=self.path.parent
        args=SimpleNamespace(private=root,state=root,engine=root/"engine.jar",tessdata=root,
                             locks=None,scans=None,report=False,live=False)
        rows=["..."]*3
        keys=q.analyze.keys(rows)
        h=q.job.digest(self.page)
        with closing(sqlite3.connect(root/"sources.db")) as db:
            db.executescript("create table files(issue,route,kind,hash);create table blobs(hash,data);")
            db.execute("insert into blobs values(?,?)",(h,self.page))
            for family in sources.REQUIRED:
                issue=family+":20261231"
                db.execute("insert into files values(?,?,?,?)",(issue,"groups","png",h))
                if family in ("SECHEL","ISRAEL_HAYOM_BIRMAN"):
                    db.execute("insert into files values(?,?,?,?)",
                        (issue,"publisher","html" if family=="SECHEL" else "json",h))
            db.commit()

        def fake_grid(issue,route,kind,data,folder,*args):
            (folder/"page.png").write_bytes(data)
            return dict(issue=issue,grid_only=False,keys=keys,grid=dict(rows=rows),segments={})

        def reply(url,headers,data):
            self.assertTrue(url.endswith("/decode/claude"))
            def items(d):
                return [dict(number=int(k[1:]),clue="בדיקה",length="3",lengthRtl="3")
                        for k in keys[d]]
            return 200,dict(ok=True,model=CLAUDE,usage=dict(input_tokens=5000,output_tokens=2000),
                            selectedSource=1,across=items("H"),down=items("V"))

        official={k:"דוגמה (3)" for k in keys["H"]+keys["V"]}
        with (patch.object(q.analyze,"analyze",fake_grid),patch.object(q.job,"publisher",return_value=official),
              patch("check_drafts.java",return_value=["lengths_right_to_left"]),
              patch.object(q.decode,"logical_check",return_value=(set(),set(),[])),
              patch.object(q.subprocess,"run",return_value=SimpleNamespace(stdout=b"")),
              patch.object(q,"EncryptedClient",side_effect=lambda l,e:Client(l,ENV,reply)) as factory,
              patch.object(Client,"health"),patch.dict(os.environ,{"HIGI_QA_APPROVAL":"ALLOW_ONE_USD2_CAMPAIGN"}),
              redirect_stdout(io.StringIO())):
            self.assertEqual(q.run(args),0)
            factory.assert_not_called()
            args.live=True
            self.assertEqual(q.run(args),0)
            with self.assertRaises(Stop):
                q.run(args)
        folder=root/"qa-two-usd"
        self.assertEqual(len(list(folder.glob("*.json"))),12)
        meter=Ledger(folder/"ledger.sqlite")
        self.addCleanup(meter.db.close)
        self.assertEqual(len(meter.report()["calls"]),10)
        self.assertEqual(meter.report()["measured"],300000000)
