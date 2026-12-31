import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {pathToFileURL} from "node:url";
const worker=(await import(pathToFileURL(process.argv[2]).href)).default;
const token="A".repeat(43);
const env={QA_AUTH_SHA256:createHash("sha256").update(token).digest("hex"),
  ANTHROPIC_API_KEY:"test",OPENAI_API_KEY:"test",GEMINI_API_KEY:"test"};
const auth={Authorization:"Bearer "+token, "Content-Type":"application/json"};
let upstreamCalls=0;
const value={clue:"בדיקה",length:"3",lengthRtl:"3"};
const payload=JSON.stringify({selectedSource:1,across:{1:value},down:{1:value}});
const usage={input_tokens:5000,output_tokens:2000};
globalThis.fetch=async(url,opts)=>{
 upstreamCalls++;
 const u=new URL(url);
 assert.equal(opts.redirect,"manual");
 assert.ok(!JSON.stringify(opts.headers).includes(token));
 if(u.hostname==="api.anthropic.com"){assert.equal(JSON.parse(opts.body).model,"claude-sonnet-5-6");return Response.json({usage,stop_reason:"end_turn",content:[{type:"text",text:payload}]});}
 if(u.hostname==="api.openai.com"){assert.equal(JSON.parse(opts.body).model,"gpt-6-sol");return Response.json({usage,output:[{content:[{type:"output_text",text:payload}]}]});}
 assert.equal(u.hostname,"generativelanguage.googleapis.com");
 if(opts.method==="POST")return Response.json({candidates:[],usageMetadata:{totalTokenCount:200}});
 return Response.json({name:"models/gemini-3.8-flash",outputTokenLimit:16000,supportedGenerationMethods:["generateContent"]});
};
async function request(path,{headers=auth,body,config=env}={}){
 const r=await worker.fetch(new Request("https://fixture.invalid"+path,{method:body===undefined?"GET":"POST",headers,body:body===undefined?undefined:JSON.stringify(body)}),config);
 return [r.status,await r.json()];
}
let [status,info]=await request("/health",{headers:{}});
assert.equal(status,200);assert.equal(info.paidEnabled,false);
assert.equal((await request("/ready",{headers:{}}))[0],401);
assert.equal((await request("/ready",{headers:{Authorization:"Bearer "+"B".repeat(43)}}))[0],401);
assert.equal((await request("/ready",{config:{}}))[0],401);
assert.equal((await request("/ready"))[0],200);
for(const route of ["/decode","/decode/claude","/decode/gemini/gemini-3.8-flash"]){
 assert.equal((await request(route,{body:{}}))[0],503);
}
assert.equal((await request("/geometry",{body:{}}))[0],404);
assert.equal((await request("/qa/claude",{body:{}}))[0],404);
assert.equal(upstreamCalls,0);
let enabled={...env,QA_ENABLE_AI:"true"};
const onePixel="data:image/png;base64,AA==";
const contract={model:"claude-sonnet-5-6",geometry:false,diagnosticModelOverride:false,reasoningEffort:"low",decodeFormat:"exact-clue-keys-v1",acrossNumbers:[1],downNumbers:[1],images:[onePixel]};
assert.equal((await request("/decode/claude",{body:{...contract,reasoningEffort:"high"},config:enabled}))[0],400);
assert.equal((await request("/decode",{body:{...contract,model:"gpt-6.1-sol"},config:enabled}))[0],400);
assert.equal(upstreamCalls,0);
for (const [route,model] of [["/decode/claude","claude-sonnet-5-6"],["/decode","gpt-6-sol"]]){
 let result=await request(route,{body:{...contract,model},config:enabled});
 assert.equal(result[0],200,JSON.stringify(result));
 assert.equal(result[1].model,model);
 assert.deepEqual(result[1].usage,usage);
}
let gem={contents:[{parts:[{text:"test"},{inline_data:{mime_type:"image/png",data:"AA=="}}]}],generationConfig:{responseMimeType:"application/json",maxOutputTokens:16000}};
assert.equal((await request("/decode/gemini/gemini-3.8-flash",{body:gem,config:enabled}))[0],200);
assert.equal((await request("/decode/gemini/gemini-3.8-flash",{body:{...gem,tools:[{}]},config:enabled}))[0],400);
assert.equal((await request("/models/gemini-3.8-flash"))[0],200);
assert.equal(upstreamCalls,4);
console.log("Isolated Worker contracts passed with mocked providers; disabled by default.");
