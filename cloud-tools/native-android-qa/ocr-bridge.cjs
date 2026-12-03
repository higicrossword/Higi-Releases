'use strict';
// Read-only server-side OCR bridge. No Firebase, credentials, or user-supplied URLs.
const fs=require('node:fs');
const fsp=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const crypto=require('node:crypto');
const {execFile}=require('node:child_process');
const {promisify}=require('node:util');
const execute=promisify(execFile);
const LIMIT=5000000;
const failure=(status,message)=>Object.assign(new Error(message),{status});
function sourceUrl(raw){
  try{
    const u=new URL(raw);
    if(u.protocol!=='https:'||u.username||u.password||u.port||u.hash||u.hostname!=='groups.google.com'||!/^\/group\/tartey_mashma\/attach\/[A-Za-z0-9_-]+\/[^/]+$/.test(u.pathname))return null;
    return u;
  }catch{return null;}
}
function redirectedUrl(raw){
  try{
    const u=new URL(raw);
    if(u.protocol!=='https:'||u.username||u.password||u.port||u.hash)return null;
    if(u.hostname==='groups.googleusercontent.com')return u;
    // Observed and verified for both source attachments in the read-only redirect audit.
    if(u.hostname==='13734057617616971302.googlegroups.com'&&/^\/attach\/[A-Za-z0-9_-]+\/[^/]+$/.test(u.pathname))return u;
    return null;
  }catch{return null;}
}
function eligibility(p){
  const m=/^YEDIOTH_WEDNESDAY_DEKEL:(\d{8})(?::v:[a-f0-9]{24})?$/.exec(p?.issueKey||'');
  if(!m||p.rows!==9||p.cols!==9||!/^[.#]{81}$/.test(p.blocked||'')||!Number.isSafeInteger(p.revision)||p.revision<1||typeof p.title!=='string'||p.title.length<1||p.title.length>500||!sourceUrl(p.source?.image))return null;
  const keys=Object.keys(p.clues||{});
  if(keys.length!==16||keys.some(k=>!/^[HV]_[1-9]\d*$/.test(k)))return null;
  const missing=keys.filter(k=>!Array.isArray(p.source.crops?.[k])||!p.source.crops[k].length);
  return missing.length?{date:m[1],keys,missing}:null;
}
async function fetchImage(raw,request=fetch){
  let u=sourceUrl(raw);if(!u)throw failure(422,'OCR_SOURCE_UNSUPPORTED');
  let res;
  const signal=AbortSignal.timeout(25000);
  for(let n=0;n<4;n++){
    try{res=await request(u,{method:'GET',redirect:'manual',signal,cache:'no-store',headers:{'User-Agent':'Mozilla/5.0','Accept':'image/jpeg'}});}catch{throw failure(502,'OCR_SOURCE_UNAVAILABLE');}
    if([301,302,303,307,308].includes(res.status)){
      const target=res.headers.get('location');await res.body?.cancel().catch(()=>{});
      let absolute;try{absolute=new URL(target||'',u).href;}catch{throw failure(502,'OCR_SOURCE_REDIRECT_REJECTED');}
      u=target&&(sourceUrl(absolute)||redirectedUrl(absolute));
      if(!u||n===3)throw failure(502,'OCR_SOURCE_REDIRECT_REJECTED');
      continue;
    }
    break;
  }
  if(!res?.ok||!res.body)throw failure(502,'OCR_SOURCE_UNAVAILABLE');
  const length=Number(res.headers.get('content-length')||0);
  if(length>LIMIT){await res.body.cancel().catch(()=>{});throw failure(413,'OCR_SOURCE_TOO_LARGE');}
  const chunks=[];let bytes=0;
  try{for await(const chunk of res.body){bytes+=chunk.byteLength;if(bytes>LIMIT)throw failure(413,'OCR_SOURCE_TOO_LARGE');chunks.push(Buffer.from(chunk));}}
  catch(e){throw e.status?e:failure(502,'OCR_SOURCE_UNAVAILABLE');}
  const data=Buffer.concat(chunks);
  if(data.length<3||data[0]!==255||data[1]!==216||data[2]!==255)throw failure(422,'OCR_JPEG_REQUIRED');
  return data;
}
function createLocalWorker(){
  const file=process.env.HIGI_OCR_WORKER,serial=process.env.HIGI_OCR_SERIAL;
  if(process.platform!=='linux'||!file||!path.isAbsolute(file)||!/^emulator-\d{4,5}$/.test(serial||''))return null;
  try{if(!fs.statSync(file).isFile())return null;}catch{return null;}
  return async(req,data)=>{
    const dir=await fsp.mkdtemp(path.join(os.tmpdir(),'higi-web-ocr-'));
    try{
      const metadata=path.join(dir,'request.json'),image=path.join(dir,'source.jpg'),output=path.join(dir,'result.json');
      await fsp.writeFile(metadata,JSON.stringify(req),{flag:'wx',mode:0o600});
      await fsp.writeFile(image,data,{flag:'wx',mode:0o600});
      // The Python worker runs with a server-configured path and emulator serial only.
      // Its own instrumentation and ADB calls are separately timeout-bounded.
      await execute('python3',[file,'--request',metadata,'--image',image,'--serial',serial,'--output',output],{timeout:300000,maxBuffer:65536,windowsHide:true});
      const stat=await fsp.stat(output);if(stat.size<1||stat.size>65536)throw Error('INVALID_RESULT');
      return JSON.parse(await fsp.readFile(output,'utf8'));
    }catch{throw failure(502,'OCR_WORKER_FAILED');}
    finally{await fsp.rm(dir,{recursive:true,force:true});}
  };
}
function validateResult(result,req,keys){
  if(!result||result.schema!=='higi.server-ocr.v1'||result.status!=='COMPLETE_REVIEW_ONLY'||result.engine!=='LocalOcrCropPass.runForSource'||result.issueKey!==req.issueKey||result.date!==req.date||result.sourceSha256!==req.sourceSha256)throw failure(502,'OCR_RESULT_IDENTITY_MISMATCH');
  const {width:w,height:h,crops}=result;
  if(!Number.isInteger(w)||!Number.isInteger(h)||w<1||h<1||w>6000||h>6000||w*h>20000000||!crops||typeof crops!=='object'||Array.isArray(crops)||Object.keys(crops).length!==keys.length||keys.some(k=>!Object.hasOwn(crops,k)))throw failure(502,'OCR_RESULT_INCOMPLETE');
  const normalized={},all=[];
  for(const k of keys){
    const boxes=crops[k];if(!Array.isArray(boxes)||boxes.length<1||boxes.length>30)throw failure(502,'OCR_INVALID_GEOMETRY');
    normalized[k]=boxes.map(b=>{
      if(!Array.isArray(b)||b.length!==4||!b.every(Number.isInteger))throw failure(502,'OCR_INVALID_GEOMETRY');
      const [l,t,r,bottom]=b;
      if(l<0||t<0||r>w||bottom>h||l>=r||t>=bottom)throw failure(502,'OCR_INVALID_GEOMETRY');
      for(const [other,a] of all)if(other!==k&&Math.max(l,a[0])<Math.min(r,a[2])&&Math.max(t,a[1])<Math.min(bottom,a[3]))throw failure(502,'OCR_OVERLAPPING_CLUES');
      all.push([k,b]);return [l/w,t/h,r/w,bottom/h];
    });
  }
  return normalized;
}
function createService({worker=createLocalWorker(),imageFetch=fetchImage,clock=Date.now}={}){
  let active=false;const requests=[];
  async function generate(p){
    if(!worker)throw failure(503,'OCR_DISABLED');
    const candidate=eligibility(p);if(!candidate)throw failure(409,'OCR_NOT_NEEDED_OR_UNSUPPORTED');
    const now=clock();while(requests.length&&now-requests[0]>=60000)requests.shift();
    if(active||requests.length>=6)throw failure(429,'OCR_BUSY');
    active=true;requests.push(now);
    try{
      const data=await imageFetch(p.source.image);
      if(!Buffer.isBuffer(data)||data.length<3||data.length>LIMIT||data[0]!==255||data[1]!==216||data[2]!==255)throw failure(422,'OCR_JPEG_REQUIRED');
      const req={date:candidate.date,sourceSha256:crypto.createHash('sha256').update(data).digest('hex'),title:p.title,issueKey:p.issueKey,blocked:p.blocked};
      const result=await worker(req,data);
      const all=validateResult(result,req,candidate.keys);
      // Only missing keys are returned. Existing canonical or manual geometry is untouched.
      // Return the actual analyzed JPEG so a later URL change cannot misalign crops.
      return {ok:true,status:'COMPLETE_REVIEW_ONLY',issueKey:p.issueKey,revision:p.revision,sourceSha256:req.sourceSha256,width:result.width,height:result.height,imageBase64:data.toString('base64'),crops:Object.fromEntries(candidate.missing.map(k=>[k,all[k]]))};
    }finally{active=false;}
  }
  return {available:p=>!!worker&&!!eligibility(p),generate};
}
module.exports={sourceUrl,eligibility,fetchImage,createLocalWorker,validateResult,createService};
