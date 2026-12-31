// Local contract fixture. No external fetch, production tokens or provider keys.
import fs from "node:fs";
import {createHash,generateKeyPairSync,sign} from "node:crypto";
import assert from "node:assert/strict";
const source=fs.readFileSync(process.argv[2]);
assert.equal(createHash("sha256").update(source).digest("hex"),
  "90017fd53b11fb20e5c52ea6d7f63c8ed9caaaf55f6c21143a38d6a0a25f3333");
const {privateKey,publicKey}=generateKeyPairSync("rsa",{modulusLength:2048});
const encode=x=>Buffer.from(JSON.stringify(x)).toString("base64url");
const project=source.toString().match(/const FIREBASE_PROJECT_NUMBER\s*=\s*"([^"]+)"/)[1];
const app=source.toString().match(/const FIREBASE_APP_ID\s*=\s*"([^"]+)"/)[1];
const data=encode({alg:"RS256",typ:"JWT",kid:"fixture"})+"."+encode({
  aud:"projects/"+project, sub:app,
  iss:"https://firebaseappcheck.googleapis.com/"+project,exp:Date.now()/1000+60});
const token=data+"."+sign("sha256",Buffer.from(data),privateKey).toString("base64url");
const usage={input_tokens:5000,output_tokens:2000};
const value={clue:"הגדרה לבדיקה",length:"3",lengthRtl:"3"};
const answer=JSON.stringify({selectedSource:1,across:{1:value},down:{1:value}});
globalThis.fetch=async (url,opts)=>{
  const host=new URL(url).hostname;
  if(host==="firebaseappcheck.googleapis.com")
    return Response.json({keys:[{...publicKey.export({format:"jwk"}),kid:"fixture"}]});
  if(host==="identitytoolkit.googleapis.com"){
    assert.equal(JSON.parse(opts.body).idToken,"test");
    return Response.json({users:[{localId:"test"}]});
  }
  const body=JSON.parse(opts.body);
  assert.equal(body.max_tokens??body.max_output_tokens,10000);
  if(host==="api.anthropic.com") return Response.json({usage,stop_reason:"end_turn",
    content:[{type:"text",text:answer}]});
  assert.equal(host,"api.openai.com");
  return Response.json({usage,output:[{content:[{type:"output_text",text:answer}]}]});
};
const worker=(await import("data:text/javascript;base64,"+source.toString("base64"))).default;
const env={ANTHROPIC_API_KEY:"test",FIREBASE_WEB_API_KEY:"test",OPENAI_API_KEY:"test"};
for(const [path,headers,body] of JSON.parse(fs.readFileSync(0,"utf8"))){
  if(headers["X-Firebase-AppCheck"]==="test") headers["X-Firebase-AppCheck"]=token;
  const response=await worker.fetch(new Request("https://fixture.invalid"+path,
    {method:body?"POST":"GET",headers,body}),env);
  console.log(JSON.stringify([response.status,await response.json()]));
}
