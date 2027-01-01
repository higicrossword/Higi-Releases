// Isolated QA only. No image, prompt or response is persisted in D1.
const QA_CAP=2_000_000_000, QA_INPUT=128000;
const QA_RATES=new Map([["claude-sonnet-5-6",[2000,10000,10000]],["gpt-6-sol",[2000,10000,10000]],
 ["gemini-3.8-flash",[1500,7500,16000]],["gemini-3.5-flash-lite",[300,2500,8192]]]);
const utf8=new TextEncoder();
const hexOf=x=>Array.from(new Uint8Array(x),v=>v.toString(16).padStart(2,'0')).join('');
const shaHex=async x=>hexOf(await crypto.subtle.digest('SHA-256',x));
const b64dec=s=>{if(Uint8Array.fromBase64)return Uint8Array.fromBase64(s);const raw=atob(s),out=new Uint8Array(raw.length);for(let i=0;i<raw.length;i++)out[i]=raw.charCodeAt(i);return out;};
function b64enc(bytes){if(bytes.toBase64)return bytes.toBase64();let s='';for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.slice(i,i+8192));return btoa(s);}
const qaSchema=[
 'CREATE TABLE IF NOT EXISTS qa_transport_keys(id INTEGER PRIMARY KEY CHECK(id=1), public_hex TEXT NOT NULL, private_jwk TEXT NOT NULL)',
 'CREATE TABLE IF NOT EXISTS qa_seen(id TEXT PRIMARY KEY, at INTEGER NOT NULL)',
 'CREATE TABLE IF NOT EXISTS qa_calls(id TEXT PRIMARY KEY, model TEXT NOT NULL, hold INTEGER NOT NULL, cost INTEGER, at INTEGER NOT NULL)'];
async function qaKey(env,create=false){
 const db=env.QA_DB;if(!db)throw Error('QA DB missing');
 if(create)await db.batch(qaSchema.map(s=>db.prepare(s)));
 let row=await db.prepare('SELECT public_hex,private_jwk FROM qa_transport_keys WHERE id=1').first();
 if(!row&&create){
  const pair=await crypto.subtle.generateKey({name:'ECDH',namedCurve:'P-256'},true,['deriveBits']);
  const pub=hexOf(await crypto.subtle.exportKey('raw',pair.publicKey));
  const priv=JSON.stringify(await crypto.subtle.exportKey('jwk',pair.privateKey));
  await db.prepare('INSERT OR IGNORE INTO qa_transport_keys(id,public_hex,private_jwk) VALUES(1,?,?)').bind(pub,priv).run();
  row=await db.prepare('SELECT public_hex,private_jwk FROM qa_transport_keys WHERE id=1').first();
 }
 if(!row||!/^04[a-f0-9]{128}$/.test(row.public_hex))throw Error('QA key missing');return row;
}
async function qaTransportKey(env){const row=await qaKey(env,true);return answer({ok:true,publicKey:row.public_hex,version:'higi-qa-transport-v1'});}
function qaCost(model,data){
 const [a,b,oMax]=QA_RATES.get(model);let i,o;
 const n=x=>{if(!Number.isSafeInteger(x)||x<0)throw Error('Invalid usage');return x;};
 if(model.startsWith('gemini-')){const u=data.usageMetadata;i=n(u.promptTokenCount);o=Math.max(n(u.candidatesTokenCount??0)+n(u.thoughtsTokenCount??0),n(u.totalTokenCount)-i);if(u.totalTokenCount<i||u.toolUsePromptTokenCount)throw Error('Invalid usage');if(data.modelVersion&&!data.modelVersion.startsWith(model))throw Error('Unexpected model');}
 else{const u=data.usage;i=n(u.input_tokens);o=n(u.output_tokens);if(data.model!==model||u.cache_creation_input_tokens||u.cache_read_input_tokens||![undefined,null,'standard','default'].includes(u.service_tier))throw Error('Unexpected usage');}
 if(!i||i>QA_INPUT||o>oMax)throw Error('Usage outside envelope');return i*a+o*b;
}
async function qaSecure(request,env,url,decodeRequest){
 if(!probeConfigured(env)||!env.QA_DB||url.search)return err('Unauthorized',401);
 let body;try{body=JSON.parse(await bodyText(request,26_000_000));}catch{return err('Invalid envelope',400);}
 const {id,stamp,mode,ephemeral,iv,cipher,signature}=body??{};
 if(!body||typeof body!=='object'||Array.isArray(body)||Object.keys(body).length!==7||!(/^[a-f0-9]{32}$/.test(id))||typeof stamp!=='string'||!/^\d{10}$/.test(stamp)||Math.abs(Date.now()/1000-Number(stamp))>60||!['probe','decode'].includes(mode)||!/^04[a-f0-9]{128}$/.test(ephemeral)||!(/^[a-f0-9]{24}$/.test(iv))||typeof cipher!=='string'||cipher.length>25_400_000||!(/^[A-Za-z0-9+/]+={0,2}$/.test(cipher))||!(/^[a-f0-9]{128}$/.test(signature)))return err('Invalid envelope',400);
 const aad=`higi-qa-transport-v1\n${url.origin}\n${id}\n${stamp}\n${mode}\n${ephemeral}`;
 const encrypted=b64dec(cipher);const sigInput=utf8.encode(`${aad}\n${iv}\n${await shaHex(encrypted)}`);
 const verifyKey=await crypto.subtle.importKey('raw',fromHex(env.QA_PROBE_PUBLIC_KEY.slice(65)),{name:'Ed25519'},false,['verify']);
 if(!await crypto.subtle.verify('Ed25519',verifyKey,fromHex(signature),sigInput))return err('Unauthorized',401);
 // Never even decrypt a paid request while disabled.
 if(mode==='decode'&&env.QA_ENABLE_AI!=='true')return err('Paid inference disabled',503);
 const row=await qaKey(env);const priv=await crypto.subtle.importKey('jwk',JSON.parse(row.private_jwk),{name:'ECDH',namedCurve:'P-256'},false,['deriveBits']);
 const pub=await crypto.subtle.importKey('raw',fromHex(ephemeral),{name:'ECDH',namedCurve:'P-256'},false,[]);
 const shared=await crypto.subtle.deriveBits({name:'ECDH',public:pub},priv,256);
 const hk=await crypto.subtle.importKey('raw',shared,'HKDF',false,['deriveBits']);
 const bits=new Uint8Array(await crypto.subtle.deriveBits({name:'HKDF',hash:'SHA-256',salt:fromHex(id),info:utf8.encode('higi-qa-transport-v1')},hk,512));
 const rk=await crypto.subtle.importKey('raw',bits.slice(0,32),'AES-GCM',false,['decrypt']);
 const sk=await crypto.subtle.importKey('raw',bits.slice(32),'AES-GCM',false,['encrypt']);
 let p;try{p=new Uint8Array(await crypto.subtle.decrypt({name:'AES-GCM',iv:fromHex(iv),additionalData:utf8.encode(aad)},rk,encrypted));}catch{return err('Invalid ciphertext',400);}
 if(p.length>maxBody)return err('Body too large',413);
 async function sealed(result){const n=crypto.getRandomValues(new Uint8Array(12));const c=await crypto.subtle.encrypt({name:'AES-GCM',iv:n,additionalData:utf8.encode(aad+'\nresponse')},sk,utf8.encode(JSON.stringify(result)));return answer({id,iv:hexOf(n),cipher:b64enc(new Uint8Array(c))});}
 if(mode==='probe'){
  const r=await env.QA_DB.prepare('INSERT OR IGNORE INTO qa_seen(id,at) VALUES(?,?)').bind(id,Number(stamp)).run();if(r.meta.changes!==1)return err('Replay rejected',409);
  const budget=await env.QA_DB.prepare('SELECT COALESCE(SUM(cost),0) AS measured, COALESCE(SUM(CASE WHEN cost IS NULL THEN hold ELSE 0 END),0) AS pending FROM qa_calls').first();
  return sealed({ok:true,bytes:p.length,sha256:await shaHex(p),paidEnabled:env.QA_ENABLE_AI==='true',providers:{claude:!!env.ANTHROPIC_API_KEY,openai:!!env.OPENAI_API_KEY,gemini:!!env.GEMINI_API_KEY},budget:{cap:QA_CAP,...budget}});
 }
 let payload;try{payload=JSON.parse(new TextDecoder('utf-8',{fatal:true,ignoreBOM:false}).decode(p));}catch{return err('Invalid payload',400);}
 if(!payload||typeof payload!=='object'||Array.isArray(payload))return err('Invalid payload',400);
 const model=payload.model;if(!QA_RATES.has(model)||Object.keys(payload).length!==2||!payload.body)return err('Invalid QA contract',400);
 const [a,b,o]=QA_RATES.get(model),hold=QA_INPUT*a+o*b;
 // One atomic write; no competing request or duplicate identifier can reserve.
 const r=await env.QA_DB.prepare('INSERT OR IGNORE INTO qa_calls(id,model,hold,at) SELECT ?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM qa_calls WHERE cost IS NULL) AND COALESCE((SELECT SUM(cost) FROM qa_calls),0)+?<=?').bind(id,model,hold,Number(stamp),hold,QA_CAP).run();
 if(r.meta.changes!==1)return err('Replay, unresolved charge or budget limit',409);
 const path=model==='claude-sonnet-5-6'?'/decode/claude':model==='gpt-6-sol'?'/decode':'/decode/gemini/'+model;
 try{
  const reply=await decodeRequest(new Request(url.origin+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload.body)}),env,new URL(url.origin+path));
  const result=await reply.json();const cost=qaCost(model,result);
  const settle=await env.QA_DB.prepare('UPDATE qa_calls SET cost=? WHERE id=? AND cost IS NULL AND hold>=?').bind(cost,id,cost).run();if(settle.meta.changes!==1)throw Error('Unconfirmed charge');
  return sealed({status:reply.status,reply:result});
 }catch{return sealed({status:502,reply:{ok:false,error:'Unconfirmed charge; further requests blocked'}});}
}
