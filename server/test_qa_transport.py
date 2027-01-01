import hashlib, io, json, subprocess, unittest, os
from pathlib import Path
from PIL import Image
from qa_transport import envelope
from qa_signed_probe import binding, proof
from qa_meter import CAP
URL='https://higi-server-qa.fixture.workers.dev'
TOKEN=b'A'*43
class Transport(unittest.TestCase):
    def setUp(self):
        self.p=subprocess.Popen(['node','--disable-warning=ExperimentalWarning','test_qa_transport.mjs',os.environ.get('QA_TEST_WORKER','local-private/isolated-worker/worker-transport.mjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        self.msg(init=binding(TOKEN))
        k=self.msg(path='/transport/key',headers={'X-Higi-QA-Proof':proof(TOKEN,'/transport/key',URL)})
        self.assertEqual(k['status'],200,k)
        self.pin=k['reply']['publicKey']
    def tearDown(self):
        self.p.stdin.close();self.p.wait(timeout=10);self.p.stdout.close()
    def msg(self,**x):
        self.p.stdin.write(json.dumps(x)+'\n');self.p.stdin.flush()
        line=self.p.stdout.readline()
        self.assertTrue(line)
        return json.loads(line)
    def exchange(self,p,mode='probe',**kw):
        e,unseal=envelope(URL,TOKEN,self.pin,p,mode)
        r=self.msg(path='/transport',body=e,**kw)
        return r,unseal,e
    def test_image_and_replay(self):
        im=Image.effect_noise((1200,1600),80).convert('RGB')
        b=io.BytesIO();im.save(b,format='PNG');data=b.getvalue()
        r,u,e=self.exchange(data)
        self.assertEqual(r['status'],200,r)
        info=u(r['reply'])
        self.assertEqual(info['sha256'],hashlib.sha256(data).hexdigest())
        self.assertEqual(info['bytes'],len(data))
        self.assertEqual(info['budget'],dict(cap=CAP,measured=0,pending=0))
        self.assertFalse(info['paidEnabled']);self.assertEqual(r['calls'],0)
        self.assertEqual(self.msg(path='/transport',body=e)['status'],409)
        e['signature']='0'*128
        self.assertEqual(self.msg(path='/transport',body=e)['status'],401)
        r,u,e=self.exchange(b'{}','decode')
        self.assertEqual(r['status'],503);self.assertEqual(r['calls'],0)
    def payload(self):
        return json.dumps({'model':'gemini-3.8-flash','body':{'contents':[{'parts':[{'inline_data':{'mime_type':'image/png','data':'AA=='}}]}],'generationConfig':{'responseMimeType':'application/json','maxOutputTokens':16000}}}).encode()
    def test_budget_and_failure(self):
        r,u,e=self.exchange(self.payload(),'decode',enable=True)
        self.assertEqual(r['status'],200,r);self.assertEqual(u(r['reply'])['status'],200);self.assertEqual(r['calls'],1)
        self.assertEqual(self.msg(path='/transport',body=e)['status'],409)
        r,u,_=self.exchange(b'health');self.assertEqual(u(r['reply'])['budget']['measured'],300000)
        r,u,_=self.exchange(self.payload(),'decode',fail=True)
        self.assertEqual(u(r['reply'])['status'],502)
        r,u,_=self.exchange(self.payload(),'decode')
        self.assertEqual(r['status'],409);self.assertEqual(r['calls'],2)
    def test_all_models(self):
        from decode import request
        from qa_meter import CLAUDE,SOL,FLASH,LITE,wire
        b=io.BytesIO();Image.new("RGB",(10,10)).save(b,format="PNG")
        for model in (CLAUDE,SOL,FLASH,LITE):
            body=request(model,{"H":["H1"],"V":["V1"]},[b.getvalue()],"SECHEL",None)
            payload=json.dumps({"model":model,"body":json.loads(wire(model,body))}).encode()
            r,u,e=self.exchange(payload,"decode",enable=True)
            self.assertEqual(r["status"],200,r)
            self.assertEqual(u(r["reply"])["status"],200)
        self.assertEqual(r["calls"],4)
    def test_cap(self):
        self.msg(seed=CAP-1)
        r,u,_=self.exchange(self.payload(),'decode',enable=True)
        self.assertEqual(r['status'],409);self.assertEqual(r['calls'],0)
if __name__=='__main__':unittest.main()
