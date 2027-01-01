// Only the QA deployment uses this wrapper. No production identity, database,
// user endpoints or Firebase access. Paid inference is disabled by default.
const gateVersion = "higi-server-qa-v1";
const geminiModels = new Map([["gemini-3.8-flash",16000],["gemini-3.5-flash-lite",8192]]);
const maxBody = 19_000_000;
const answer = (data,status=200) => new Response(JSON.stringify(data),{
  status,headers:{"Content-Type":"application/json","Cache-Control":"no-store"}
});
const err = (error,status) => answer({ok:false,error},status);
const configured = env => /^[a-f0-9]{64}$/.test(env.QA_AUTH_SHA256 || "");
async function authorized(request, env) {
  if (!configured(env)) return false;
  const token = /^Bearer ([A-Za-z0-9_-]{43})$/.exec(request.headers.get("Authorization") || "");
  if (!token) return false;
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token[1])));
  const hex = Array.from(hash, v=>v.toString(16).padStart(2,"0")).join("");
  let different=0;
  for(let i=0;i<64;i++) different |= hex.charCodeAt(i)^env.QA_AUTH_SHA256.charCodeAt(i);
  return different===0;
}
// Proof of possession of the permanent token, without transmitting the token.
// Only read-only, explicitly allowlisted preflight GETs accept a short-lived signature.
// No paid request can use this authentication mechanism, even if replayed.
const readOnlyPaths = new Set(["/ready", "/models/gemini-3.8-flash", "/models/gemini-3.5-flash-lite",
  "/models/openai", "/models/anthropic", "/transport/key"]);
function probeConfigured(env) {
  const value = env.QA_PROBE_PUBLIC_KEY || "";
  return configured(env) && /^[a-f0-9]{64}:[a-f0-9]{64}$/.test(value) &&
    value.slice(0,64) === env.QA_AUTH_SHA256;
}
function fromHex(value) { return Uint8Array.from(value.match(/../g), x=>parseInt(x,16)); }
async function signedProbe(request,env,url) {
  if (!probeConfigured(env) || env.QA_ENABLE_AI === "true" || request.method !== "GET" ||
      url.search || !readOnlyPaths.has(url.pathname)) return false;
  const proof = /^(\d{10})\.([a-f0-9]{128})$/.exec(request.headers.get("X-Higi-QA-Proof") || "");
  if (!proof || Math.abs(Date.now()/1000 - Number(proof[1])) > 60) return false;
  const message = new TextEncoder().encode(`higi-qa-probe-v1\nGET\n${url.origin}${url.pathname}\n${proof[1]}`);
  try {
    const key = await crypto.subtle.importKey("raw",fromHex(env.QA_PROBE_PUBLIC_KEY.slice(65)),{name:"Ed25519"},false,["verify"]);
    return await crypto.subtle.verify({name:"Ed25519"},key,fromHex(proof[2]),message);
  } catch { return false; }
}
function keys(body) {
  return ["acrossNumbers","downNumbers"].every(k=>Array.isArray(body[k])&&body[k].length>0&&
    new Set(body[k]).size===body[k].length&&body[k].every(v=>Number.isInteger(v)&&v>0&&v<=999)) &&
    body.acrossNumbers.length+body.downNumbers.length<=100;
}
function image(value) {
  return typeof value==="string" && value.length<7_000_000 &&
    /^data:image\/(?:jpeg|jpg|png|webp);base64,[A-Za-z0-9+/]+={0,2}$/i.test(value);
}
async function bodyText(request,limit=maxBody) {
  // Stream with a hard byte count, independent of a client Content-Length.
  const reader=request.body?.getReader();
  if(!reader) throw new Error("missing");
  let n=0;
  const chunks=[];
  for(;;){
    const {value,done}=await reader.read();
    if(done)break;
    n+=value.byteLength;
    if(n>limit){await reader.cancel();throw new Error("size");}
    chunks.push(value);
  }
  const all=new Uint8Array(n);
  let offset=0;
  for(const c of chunks){all.set(c,offset);offset+=c.length;}
  return new TextDecoder("utf-8",{fatal:true,ignoreBOM:false}).decode(all);
}
function geminiBody(body,model){
  if(!body || !Array.isArray(body.contents)||body.contents.length!==1||
     !Array.isArray(body.contents[0]?.parts)||body.generationConfig?.maxOutputTokens!==geminiModels.get(model)) return false;
  const parts=body.contents[0].parts;
  let images=0,textBytes=0;
  for(const part of parts){
    if(part.inline_data && Object.keys(part).length===1 &&
       Object.keys(part.inline_data).every(k=>["mime_type","data"].includes(k)) &&
       typeof part.inline_data.data==="string" &&
       /^image\/(jpeg|png|webp)$/.test(part.inline_data.mime_type) &&
       /^[A-Za-z0-9+/]+={0,2}$/.test(part.inline_data.data)) images++;
    else if(Object.keys(part).length===1 && typeof part.text==="string") textBytes+=new TextEncoder().encode(part.text).length;
    else return false;
  }
  return images>0&&images<=5&&textBytes<=24000&&
    Object.keys(body).every(k=>["contents","generationConfig"].includes(k))&&
    Object.keys(body.contents[0]).every(k=>["role","parts"].includes(k))&&
    (!body.contents[0].role || body.contents[0].role==="user")&&
    body.generationConfig.responseMimeType==="application/json"&&
    Object.keys(body.generationConfig).every(k=>["responseMimeType","maxOutputTokens"].includes(k));
}
async function decodeRequest(request,env,url){
 const path=url.pathname;
 const geminiPath=/^\/decode\/gemini\/(gemini-3\.8-flash|gemini-3\.5-flash-lite)$/.exec(path);
   if(env.QA_ENABLE_AI!=="true")return err("Paid inference disabled",503);
   if(Number(request.headers.get("content-length")||0)>maxBody)return err("Body too large",413);
   let raw,body;
   try{raw=await bodyText(request);body=JSON.parse(raw);}catch{return err("Invalid or oversized body",400);}
   if(geminiPath){
     if(!env.GEMINI_API_KEY)return err("Provider not configured",503);
     if(!geminiBody(body,geminiPath[1]))return err("Invalid QA contract",400);
     const reply=await fetch("https://generativelanguage.googleapis.com/v1beta/models/"+geminiPath[1]+":generateContent",{
       method:"POST",redirect:"manual",headers:{"Content-Type":"application/json","x-goog-api-key":env.GEMINI_API_KEY},body:raw});
     if(!reply.ok)return err("Provider request failed",502);
     return answer(await reply.json());
   }
   const expected=path==="/decode/claude"?QA_MODEL:OPENAI_MODEL;
   if(!body||body.model!==expected||body.reasoningEffort!=="low"||
      body.geometry!==false||body.diagnosticModelOverride!==false||
      body.decodeFormat!==LEGACY_DECODE_SCHEMA_VERSION||!keys(body)||
      !Array.isArray(body.images)||body.images.length<1||body.images.length>3||
      !body.images.every(image))return err("Invalid QA contract",400);
   // Forward only the restricted transcription request. Never forward caller credentials.
   const inner=new Request(url.origin+path,{method:"POST",headers:{"Content-Type":"application/json"},body:raw});
   const reply=await upstream.fetch(inner,env);
   const data=await reply.json();
   return answer(data,reply.status);
}
export default {
 async fetch(request,env){
  try{
   const url=new URL(request.url),path=url.pathname;
   if(request.method==="POST"&&path==="/transport")return await qaSecure(request,env,url,decodeRequest);
   if(request.method==="GET"&&path==="/health")return answer({ok:true,service:"higi-server-qa",version:gateVersion,paidEnabled:env.QA_ENABLE_AI==="true",authConfigured:configured(env),probeConfigured:probeConfigured(env)});
   const modelPath=/^\/models\/(gemini-3\.8-flash|gemini-3\.5-flash-lite)$/.exec(path);
   const providerPath=path==="/models/openai"||path==="/models/anthropic";
   const geminiPath=/^\/decode\/gemini\/(gemini-3\.8-flash|gemini-3\.5-flash-lite)$/.exec(path);
   if(!(request.method==="GET"&&(path==="/ready"||path==="/transport/key"||modelPath||providerPath))&&
      !(request.method==="POST"&&(path==="/decode"||path==="/decode/claude"||geminiPath)))return err("Not found",404);
   if(!await authorized(request,env)&&!await signedProbe(request,env,url))return err("Unauthorized",401);
   if(request.method==="GET"&&path==="/transport/key"){if(env.QA_ENABLE_AI==="true")return err("Paid mode",503);return await qaTransportKey(env);}
   if(request.method==="GET"&&path==="/ready")return answer({ok:true,service:"higi-server-qa",version:gateVersion,
     paidEnabled:env.QA_ENABLE_AI==="true",providers:{claude:!!env.ANTHROPIC_API_KEY,openai:!!env.OPENAI_API_KEY,gemini:!!env.GEMINI_API_KEY}});
   if(request.method==="GET"&&providerPath){
     // These fixed GETs retrieve model metadata only, never inference or account data.
     const openai=path==="/models/openai", name=openai?OPENAI_MODEL:QA_MODEL;
     const key=openai?env.OPENAI_API_KEY:env.ANTHROPIC_API_KEY;
     if(!key)return err("Provider not configured",503);
     const reply=await fetch((openai?"https://api.openai.com/v1/models/":"https://api.anthropic.com/v1/models/")+encodeURIComponent(name),{
       method:"GET",redirect:"manual",headers:openai?{Authorization:"Bearer "+key}:{"x-api-key":key,"anthropic-version":"2023-06-01"}});
     if(!reply.ok)return answer({ok:false,error:"Metadata unavailable",providerStatus:reply.status},502);
     const v=await reply.json();
     if(typeof v.id!=="string")return err("Invalid metadata",502);
     return answer({ok:true,requested:name,id:v.id,shutdownDate:openai?(v.shutdown_date??null):null});
   }
   if(request.method==="GET"&&modelPath){
     if(!env.GEMINI_API_KEY)return err("Provider not configured",503);
     const reply=await fetch("https://generativelanguage.googleapis.com/v1beta/models/"+modelPath[1],{redirect:"manual",headers:{"x-goog-api-key":env.GEMINI_API_KEY}});
     if(!reply.ok)return err("Metadata unavailable",502);
     const v=await reply.json();
     return answer({name:v.name,outputTokenLimit:v.outputTokenLimit,supportedGenerationMethods:v.supportedGenerationMethods});
   }
   if(env.QA_ENABLE_AI!=="true")return err("Paid inference disabled",503);
   return err("Encrypted QA transport required",403);
  }catch{return err("QA Worker error",500);}
 }
};
