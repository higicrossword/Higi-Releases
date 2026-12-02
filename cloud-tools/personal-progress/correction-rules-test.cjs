'use strict';
const fs = require('fs');
const assert = require('node:assert/strict');
const {initializeTestEnvironment, assertSucceeds, assertFails} = require('@firebase/rules-unit-testing');
const {ref, set, update, get, remove} = require('firebase/database');
const baseline = JSON.parse(fs.readFileSync(process.env.BASELINE_JSON,'utf8'));
const candidate = JSON.parse(fs.readFileSync(process.env.RULES_JSON,'utf8'));
const restored = JSON.parse(JSON.stringify(candidate));
delete restored.rules.userProgress;
assert.deepEqual(restored,baseline,'Unrelated RTDB rules must not change');
const projectId='demo-higi-personal-progress';
const key='a'.repeat(64), otherKey='b'.repeat(64);
const path=(uid='alice',revision='5',puzzle=key)=>'userProgress/'+uid+'/'+puzzle+'/'+revision+'/cells';
const googleClaims={email_verified:true,firebase:{sign_in_provider:'google.com',identities:{'google.com':['test-google-id']}}};
const linkedClaims={email_verified:true,firebase:{sign_in_provider:'anonymous',identities:{'google.com':['test-google-id']}}};
(async()=>{
 const env=await initializeTestEnvironment({projectId,database:{rules:JSON.stringify(candidate)}});
 try {
  const alice=env.authenticatedContext('alice',googleClaims).database();
  const linked=env.authenticatedContext('alice',linkedClaims).database();
  const bob=env.authenticatedContext('bob',{...googleClaims,firebase:{sign_in_provider:'google.com',identities:{'google.com':['other-google-id']}}}).database();
  const anon=env.authenticatedContext('alice',{firebase:{sign_in_provider:'anonymous',identities:{}}}).database();
  const unauth=env.unauthenticatedContext().database();
  await env.clearDatabase();
  await env.withSecurityRulesDisabled(async x=>{
   await set(ref(x.database(),'canonicalPuzzles/'+key),{revision:5,rows:13,cols:13,gridSignature:'test-grid'});
   await set(ref(x.database(),'canonicalPuzzles/'+otherKey),{revision:8,rows:13,cols:13,gridSignature:'other-grid'});
  });
  let n=0;
  async function t(name,fn){await fn();console.log('PASS',++n,name);}
  const p=path();
  await t('linked existing UID may write',()=>assertSucceeds(update(ref(linked,p),{'0_0':'א','0_1':'ב'})));
  await t('same Google-linked UID reads same progress',async()=>{
   assert.deepEqual((await assertSucceeds(get(ref(alice,p)))).val(),{'0_0':'א','0_1':'ב'});
  });
  await t('one-cell delta preserves previously saved cells',async()=>{
   await assertSucceeds(update(ref(alice,p),{'1_1':'ג'}));
   assert.deepEqual((await get(ref(alice,p))).val(),{'0_0':'א','0_1':'ב','1_1':'ג'});
  });
  await t('idempotent repeat is allowed',()=>assertSucceeds(update(ref(alice,p),{'0_0':'א'})));
  await t('different value cannot overwrite verified cell',()=>assertFails(set(ref(alice,p+'/0_0'),'ד')));
  await t('deleting verified cell denied',()=>assertFails(remove(ref(alice,p+'/0_0'))));
  await t('whole cells object replacement denied',()=>assertFails(set(ref(alice,p),{'0_0':'א'})));
  await t('whole user branch replacement denied',()=>assertFails(set(ref(alice,'userProgress/alice'),{})));
  await t('anonymous matching UID cannot read',()=>assertFails(get(ref(anon,p))));
  await t('anonymous matching UID cannot write',()=>assertFails(set(ref(anon,p+'/2_2'),'א')));
  await t('unauthenticated access denied',()=>assertFails(get(ref(unauth,p))));
  await t('other UID cannot read',()=>assertFails(get(ref(bob,p))));
  await t('other UID cannot write',()=>assertFails(set(ref(bob,p+'/2_2'),'א')));
  await t('own progress is independent',async()=>{
   await assertSucceeds(set(ref(bob,path('bob')+'/0_0'),'ד'));
   assert.equal((await get(ref(alice,p+'/0_0'))).val(),'א');
  });
  await t('root personal-progress listing denied',()=>assertFails(get(ref(alice,'userProgress'))));
  await t('non-Hebrew letter denied',()=>assertFails(set(ref(alice,p+'/2_2'),'x')));
  await t('multi-character value denied',()=>assertFails(set(ref(alice,p+'/2_2'),'אב')));
  await t('object payload denied',()=>assertFails(set(ref(alice,p+'/2_2'),{letter:'א'})));
  await t('invalid coordinate denied',()=>assertFails(set(ref(alice,p+'/40_0'),'א')));
  await t('unknown puzzle denied',()=>assertFails(set(ref(alice,path('alice','5','c'.repeat(64))+'/0_0'),'א')));
  await t('wrong revision denied',()=>assertFails(set(ref(alice,path('alice','4')+'/0_0'),'א')));
  await t('stale revision after canonical update denied',async()=>{
   await env.withSecurityRulesDisabled(x=>set(ref(x.database(),'canonicalPuzzles/'+key+'/revision'),6));
   await assertFails(set(ref(alice,p+'/2_2'),'א'));
   await assertSucceeds(set(ref(alice,path('alice','6')+'/2_2'),'א'));
  });
  await env.withSecurityRulesDisabled(x=>set(ref(x.database(),'canonicalPuzzles/'+key+'/revision'),5));
  const revisionPath=p.slice(0,-'/cells'.length);
  function correction(id,from,to,seq){return {['cells/'+id]:to,['corrections/'+id]:{seq,from,to}};}
  const revisionRef=ref(alice,revisionPath);
  await t('paired first correction changes only the intended cell',async()=>{
   await assertSucceeds(update(revisionRef,correction('0_0','א','ד',1)));
   assert.deepEqual((await get(ref(alice,p))).val(),{'0_0':'ד','0_1':'ב','1_1':'ג'});
  });
  await t('old client cannot overwrite corrected cell',()=>assertFails(set(ref(alice,p+'/0_0'),'א')));
  await t('standalone proof cannot be created',()=>assertFails(set(ref(alice,revisionPath+'/corrections/0_0'),{seq:2,from:'ד',to:'א'})));
  await t('old proof cannot be replayed',()=>assertFails(update(revisionRef,correction('0_0','א','ד',1))));
  await t('stale previous value denied',()=>assertFails(update(revisionRef,correction('0_0','א','ה',2))));
  await t('stale sequence denied',()=>assertFails(update(revisionRef,correction('0_0','ד','ה',1))));
  await t('sequence skipping denied',()=>assertFails(update(revisionRef,correction('0_0','ד','ה',3))));
  await t('second intentional correction permitted',()=>assertSucceeds(update(revisionRef,correction('0_0','ד','ה',2))));
  await t('ABA stale correction denied',async()=>{
    await assertSucceeds(update(revisionRef,correction('0_0','ה','ד',3)));
    await assertFails(update(revisionRef,correction('0_0','ד','ה',2)));
  });
  await t('extra metadata fields denied',()=>assertFails(update(revisionRef,{'cells/0_0':'ה','corrections/0_0':{seq:4,from:'ד',to:'ה',extra:true}})));
  await t('proof deletion denied',()=>assertFails(remove(ref(alice,revisionPath+'/corrections/0_0'))));
  await t('correction on nonexistent cell denied',()=>assertFails(update(revisionRef,correction('2_2','א','ג',1))));
  await t('other UID cannot correct',()=>assertFails(update(ref(bob,revisionPath),correction('0_0','ד','ה',4))));
  await t('anonymous owner cannot correct',()=>assertFails(update(ref(anon,revisionPath),correction('0_0','ד','ה',4))));
  await t('wrong letter denied',()=>assertFails(update(revisionRef,correction('0_0','ד','x',4))));
  await t('bad multi-cell correction is all or nothing',async()=>{
    await assertFails(update(revisionRef,{...correction('0_0','ד','ה',4),...correction('0_1','ג','ז',1)}));
    assert.equal((await get(ref(alice,p+'/0_0'))).val(),'ד');
    assert.equal((await get(ref(alice,p+'/0_1'))).val(),'ב');
  });
  await t('old revision cannot be corrected',async()=>{
    await env.withSecurityRulesDisabled(x=>set(ref(x.database(),'canonicalPuzzles/'+key+'/revision'),6));
    await assertFails(update(revisionRef,correction('0_0','ד','ה',4)));
  });
  console.log('PASSED',n,'personal progress isolation/delta checks; emulator only');
 } finally {await env.cleanup();}
})().catch(e=>{console.error('FAIL',e);process.exitCode=1;});
