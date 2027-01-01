import {DatabaseSync} from 'node:sqlite';
import {createInterface} from 'node:readline';
import {pathToFileURL} from 'node:url';
const worker=(await import(pathToFileURL(process.argv[2]).href)).default;
const db=new DatabaseSync(':memory:');
class Query{constructor(sql,args=[]){this.sql=sql;this.args=args}bind(...args){return new Query(this.sql,args)}async first(){return db.prepare(this.sql).get(...this.args)||null}async run(){return {meta:{changes:Number(db.prepare(this.sql).run(...this.args).changes)}}}}
const adapter={prepare:s=>new Query(s),batch:async qs=>{db.exec('BEGIN');try{for(const q of qs)await q.run();db.exec('COMMIT')}catch(e){db.exec('ROLLBACK');throw e}}};
let calls=0, fail=false;
globalThis.fetch=async(url,opts)=>{calls++;if(fail)return Response.json({}, {status:500});const u=new URL(url);
const value={clue:"בדיקה",length:"3",lengthRtl:"3"};
const text=JSON.stringify({selectedSource:1,across:{1:value},down:{1:value}});
const usage={input_tokens:5000,output_tokens:2000};
if(u.hostname==="api.anthropic.com")return Response.json({usage,stop_reason:"end_turn",content:[{type:"text",text}]});
if(u.hostname==="api.openai.com")return Response.json({usage,output:[{content:[{type:"output_text",text}]}]});
const model=u.pathname.split('/').at(-1).split(':')[0];return Response.json({modelVersion:model,usageMetadata:{promptTokenCount:100,candidatesTokenCount:20,totalTokenCount:120}})};
let env;
for await (const line of createInterface({input:process.stdin})){
 try{
 const x=JSON.parse(line);
 if(x.init){env={QA_DB:adapter,QA_AUTH_SHA256:x.init.split(':')[0],QA_PROBE_PUBLIC_KEY:x.init,QA_ENABLE_AI:'false',ANTHROPIC_API_KEY:'fixture',OPENAI_API_KEY:'fixture',GEMINI_API_KEY:'fixture'};console.log('{}');continue}
 if(x.seed){db.prepare('INSERT INTO qa_calls(id,model,hold,cost,at) VALUES(?,?,?,?,?)').run('seed','test',x.seed,x.seed,0);console.log('{}');continue}
 if(x.enable)env.QA_ENABLE_AI='true';
 if(x.fail)fail=true;
 const r=await worker.fetch(new Request('https://higi-server-qa.fixture.workers.dev'+x.path,{method:x.body?'POST':'GET',headers:x.headers||{},...(x.body?{body:JSON.stringify(x.body)}:{})}),env);
 console.log(JSON.stringify({status:r.status,reply:await r.json(),calls}));
 }catch(e){console.log(JSON.stringify({error:String(e)}))}
}
