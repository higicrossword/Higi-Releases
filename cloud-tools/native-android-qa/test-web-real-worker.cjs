'use strict';
// Exact Higi Web 0.25.3 OCR bridge, with the actual Python/Android worker.
// The catalog is a disposable read-only fixture, not a live Firebase connection.
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const fs=require('node:fs');
const path=require('node:path');
const bridge=require('./ocr-bridge.cjs');
const sha=data=>crypto.createHash('sha256').update(data).digest('hex');
const fixtures=path.join(process.env.HIGI_ROOT,'app/src/androidTest/assets/native-android-qa');
const approved=JSON.parse(fs.readFileSync(path.join(__dirname,'approved-reference-20261203.json'),'utf8'));
const expectedBridgeSha='3febe2b3568ce40891ca4f45c9d7e0297a9314184ab4c3a2c9224f031378c4e9';
assert.equal(sha(fs.readFileSync(path.join(__dirname,'ocr-bridge.cjs'))),expectedBridgeSha);
process.env.HIGI_OCR_WORKER=path.join(__dirname,'worker.py');
process.env.HIGI_OCR_SERIAL=process.env.ANDROID_SERIAL||'emulator-5554';
const worker=bridge.createLocalWorker();
assert.equal(typeof worker,'function');

const realUrls={
 '20261202':'https://groups.google.com/group/tartey_mashma/attach/5b0e358d7e7ee/%D7%99%D7%93%D7%99%D7%A2%D7%95%D7%AA%20%D7%90%D7%97%D7%A8%D7%95%D7%A0%D7%95%D7%AA%20%D7%93%D7%A7%D7%9C%20%D7%91%D7%A0%D7%95%202-12-26.jpg?part=0.1',
 '20261104':'https://groups.google.com/group/tartey_mashma/attach/570b90809fdc6/%D7%99%D7%93%D7%99%D7%A2%D7%95%D7%AA%20%D7%90%D7%97%D7%A8%D7%95%D7%A0%D7%95%D7%AA%20%D7%93%D7%A7%D7%9C%20%D7%91%D7%A0%D7%95%204-11-26.jpg?part=0.1'
};
const entries=fs.readFileSync(path.join(fixtures,'manifest.tsv'),'utf8').trim().split('\n');
let calls=0,fetches=0,returned=0;
const normalized=(page,key)=>page.crops[key].map(b=>b.map((v,i)=>v/(i%2?page.height:page.width)));
const freeze=o=>{if(o&&typeof o==='object'){for(const v of Object.values(o))freeze(v);Object.freeze(o);}return o;};
async function main(){
 for(const row of entries){
  const [date,name,sourceSha,title,issueKey,blocked]=row.split('\t');
  const ref=approved.pages.find(p=>p.date===date);
  assert.ok(ref);assert.equal(ref.sourceSha256,sourceSha);
  const bytes=fs.readFileSync(path.join(fixtures,name));
  assert.equal(sha(bytes),sourceSha);
  const keys=Object.keys(ref.crops);
  assert.equal(keys.length,16);
  // For the first case the entire puzzle lacks crops, for the second case
  // one existing, independently approved manual crop must not be replaced.
  const existing=date==='20261104'?{'H_11':normalized(ref,'H_11')}:{};
  const p=freeze({issueKey,title,blocked,rows:9,cols:9,revision:7,
    clues:Object.fromEntries(keys.map(k=>[k,'QA '+k])),
    source:{image:realUrls[date],crops:existing}});
  const before=JSON.stringify(p);
  const service=bridge.createService({
    worker:async(req,data)=>{calls++;assert.equal(req.sourceSha256,sourceSha);assert.ok(data.equals(bytes));return worker(req,data);},
    // The actual Node downloader runs, and its response is checked against the
    // previously SHA-pinned fixture. No arbitrary URLs or live Firebase.
    imageFetch:async url=>{fetches++;assert.equal(url,realUrls[date]);const data=await bridge.fetchImage(url);assert.ok(data.equals(bytes),'SOURCE_CHANGED');return data;}
  });
  assert.equal(service.available(p),true);
  const result=await service.generate(p);
  assert.equal(result.status,'COMPLETE_REVIEW_ONLY');
  assert.equal(result.issueKey,issueKey);assert.equal(result.revision,7);
  assert.equal(result.sourceSha256,sourceSha);
  assert.equal(result.width,ref.width);assert.equal(result.height,ref.height);
  assert.ok(Buffer.from(result.imageBase64,'base64').equals(bytes));
  const missing=keys.filter(k=>!Object.hasOwn(existing,k));
  assert.deepEqual(Object.keys(result.crops).sort(),missing.sort());
  for(const k of missing)assert.deepEqual(result.crops[k],normalized(ref,k),'CROP_CHANGED '+k);
  for(const k of Object.keys(existing))assert.ok(!Object.hasOwn(result.crops,k));
  assert.equal(JSON.stringify(p),before);
  returned+=missing.length;
  const full=freeze({...p,source:{...p.source,crops:Object.fromEntries(keys.map(k=>[k,normalized(ref,k)]))}});
  assert.equal(service.available(full),false);
  const priorCalls=calls,priorFetches=fetches;
  await assert.rejects(()=>service.generate(full),/OCR_NOT_NEEDED_OR_UNSUPPORTED/);
  assert.equal(calls,priorCalls);assert.equal(fetches,priorFetches);
  console.log('QA_WEB_REAL_WORKER_EXACT',date,missing.length,'MISSING_ONLY',Object.keys(existing).length,'PRESERVED');
 }
 assert.equal(entries.length,2);assert.equal(calls,2);assert.equal(fetches,2);assert.equal(returned,31);
 console.log('QA_WEB_REAL_WORKER_OK 31/31 GENERATED 1/1 PRESERVED ZERO_WRITES');
}
main().catch(e=>{console.error('QA_WEB_REAL_WORKER_FAILED',e.code||e.message);process.exitCode=1;});
