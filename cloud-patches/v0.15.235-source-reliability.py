from pathlib import Path
import hashlib,re,sys
root=Path(sys.argv[1])
base=root/'app/src/main/java/com/example/hebrewcrossword'
def pinned(name,digest):
    p=base/name
    data=p.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(data).hexdigest()==digest,name
    return p,data.decode()
def once(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b,1)
def write(p,s):
    p.write_text(s,encoding='utf-8',newline='\n')

# Reuse the same tested retry policy for the discovery phase; no new auth,
# redirects, token retention, validation relaxation or mutation.
p,s=pinned('IsraelHayomDirectSource.kt','5139a890d493443fbc61db3ea3ed31278d3534a4390ab2bf814e8b978329b076')
s=once(s,'fun discover(date:String):Offer = withToken(date) { token ->','''fun discover(date:String):Offer {
        val started=System.nanoTime()
        DebugLog.i("IH_DIRECT","DISCOVER_BEGIN date=$date")
        try {
            return PressReaderReadRetryV232.run(onRetry={
                DebugLog.w("IH_DIRECT","DISCOVER_RETRY date=$date kind=SocketTimeoutException attempt=2")
            }) { discoverOnce(date) }
        } finally {
            DebugLog.i("IH_DIRECT","DISCOVER_END date=$date elapsedMs=${(System.nanoTime()-started)/1_000_000}")
        }
    }

    private fun discoverOnce(date:String):Offer = withToken(date) { token ->''')
write(p,s)

# Keep the original diagnostic read-only. Snapshot only the fully verified
# digital source, and only if it matches the single existing local grid.
p,s=pinned('RecentCrosswordsActivity.kt','f9aeaf2f26dbb2bf935d7f6673feb77f9278fe4c94e5ca945207dbac75a72f80')
s=once(s,'    private fun runPressReaderDiagnosticV233(','''    private val pressReaderVerifiedCacheV235=PressReaderVerifiedCacheV235<ClueEditorModel.Key>()

    private fun runPressReaderDiagnosticV233(''')
s=once(s,'        val savedClues=saved?.let{clueSnapshot(it.crossword)}','''        val savedClues=saved?.let{clueSnapshot(it.crossword)}
        if(review){
            val now=android.os.SystemClock.elapsedRealtime()
            val cached=pressReaderVerifiedCacheV235.get(date,saved?.id,savedSignature,now)
            if(cached!=null){
                DebugLog.i("IH_DIAGNOSTIC","CACHE_HIT date=$date ageMs=${now-cached.verifiedAtMs} mutation=none aiCalls=0")
                showPressReaderReviewV234(raw,cached.puzzleId,cached.signature,cached.clues)
                return
            }
        }
        // A fresh read supersedes an earlier result even if the new request fails.
        pressReaderVerifiedCacheV235.clear()''')
s=once(s,'val cw=source.crossword\n      val expected=Direction.values()', '''val cw=source.crossword
      val sourceSignature=AnswerChecking.signature(cw)
      val expected=Direction.values()''') if 'val cw=source.crossword\n      val expected=Direction.values()' in s else s
# Avoid dependence on Kotlin indentation produced by earlier source overlays.
if 'val sourceSignature=AnswerChecking.signature(cw)' not in s:
    start=s.index('    private fun runPressReaderDiagnosticV233(')
    end=s.index('    private fun showPressReaderReviewV234(',start)
    part=s[start:end]
    part,n=re.subn(r'(?m)^([ \t]*)val cw=source\.crossword$',r'\g<1>val cw=source.crossword\n\g<1>val sourceSignature=AnswerChecking.signature(cw)',part)
    assert n==1
    s=s[:start]+part+s[end:]
s=once(s,'savedSignature?.let{it==AnswerChecking.signature(cw)})','savedSignature?.let{it==sourceSignature})')
s=once(s,'detail to cw.clues.associate{ClueEditorModel.Key(it.number,it.direction) to it.text}','Triple(detail,cw.clues.associate{ClueEditorModel.Key(it.number,it.direction) to it.text},sourceSignature)')
s=once(s,'result.onSuccess{(detail,digital)->','result.onSuccess{(detail,digital,sourceSignature)->')
s=once(s,'''if(review){showPressReaderReviewV234(raw,saved?.id,savedSignature,digital);return@onSuccess}''','''val ready=pressReaderVerifiedCacheV235.put(date,saved?.id,savedSignature,sourceSignature,
              true,digital,android.os.SystemClock.elapsedRealtime())
          if(review && ready){
              showPressReaderReviewV234(raw,saved?.id,sourceSignature,digital);return@onSuccess
          }
          if(review && !ready){
              DebugLog.w("IH_DIAGNOSTIC","REVIEW_BLOCKED date=$date reason=no-single-matching-grid mutation=none")
          }''')
s=once(s,'''AlertDialog.Builder(this).setTitle("בדיקת PressReader")
              .setMessage(detail).setPositiveButton("סגור",null).show()''','''val dialog=AlertDialog.Builder(this).setTitle("בדיקת PressReader")
              .setMessage(detail).setPositiveButton("סגור",null)
          if(ready)dialog.setNeutralButton("השווה הגדרות"){_,_->runPressReaderDiagnosticV233(raw,true)}
          dialog.show()''') if '''AlertDialog.Builder(this).setTitle("בדיקת PressReader")
              .setMessage(detail).setPositiveButton("סגור",null).show()''' in s else s
if 'dialog.setNeutralButton("השווה הגדרות")' not in s:
    pattern=r'AlertDialog\.Builder\(this\)\.setTitle\("בדיקת PressReader"\)\s*\.setMessage\(detail\)\.setPositiveButton\("סגור",null\)\.show\(\)'
    replacement='''val dialog=AlertDialog.Builder(this).setTitle("בדיקת PressReader")
              .setMessage(detail).setPositiveButton("סגור",null)
          if(ready)dialog.setNeutralButton("השווה הגדרות"){_,_->runPressReaderDiagnosticV233(raw,true)}
          dialog.show()'''
    s,n=re.subn(pattern,lambda m:replacement,s);assert n==1
# No cached source may bypass the current local-grid, manual/approved and
# canonical transaction checks already in the review/commit path.
assert s.count('showPressReaderReviewV234(raw,')==2
assert 'showPressReaderReviewV234(raw,saved?.id,savedSignature,digital)' not in s
write(p,s)

# Diagnose the exact failure stage without logging clue text, tokens, URLs,
# or bypassing any existing local/canonical validation.
p,s=pinned('MainActivity.kt','29c47c931721efcdd061f1647f53198c3fca6f0b2476952f6e193b2680d3ab45')
a=s.index('    private fun saveSingleClueCanonical(')
b=s.index('    private fun approveClueAndCrop(',a)
part=s[a:b]
part=part.replace('done(', 'report(')
head='''        var diagnosticStage="local-preflight"
        fun report(result:Result<Unit>){
            if(result.isFailure)DebugLog.w("CLUE_SAVE_DIAGNOSTIC",
                "stage=$diagnosticStage puzzle=${DebugLog.compactId(cw.puzzleId)} key=${key.direction.name}:${key.number} kind=${result.exceptionOrNull()?.javaClass?.simpleName}")
            done(result)
        }
'''
part=once(part,'\n        if(board.crossword!==cw)','\n'+head+'        if(board.crossword!==cw)')
for anchor,stage in [
    ('        if(baseline.clueRevision==null || baseline.regionRevision==null){','missing-editor-baseline'),
    ('        canonicalForLocalEdit(issue,record){ published ->','canonical-lookup'),
    ('            if(canonical.gridSignature!=AnswerChecking.signature(record.crossword)){','grid-check'),
    ('            if(baseline.physicalNodeKey!=null && canonical.storageNodeKey!=baseline.physicalNodeKey){','physical-node-check'),
    ('            if(canonicalRegion!=null){\n                val localImage=','source-image-check'),
    ('            canonicalCloud.updateClueAndRegion(','canonical-transaction'),
    ('                if(save()){\n                    canonicalIndex.setRevision','local-disk-save'),
]:
    indent=anchor[:len(anchor)-len(anchor.lstrip())]
    part=once(part,anchor,indent+'diagnosticStage="'+stage+'"\n'+anchor)
s=s[:a]+part+s[b:]
a=s.index('    private fun approveClueAndCrop(')
b=s.index('    private fun editClues()',a)
part=s[a:b].replace('done(','report(')
head='''        var diagnosticStage="local-preflight"
        fun report(result:Result<Boolean>){
            if(result.isFailure)DebugLog.w("CLUE_APPROVAL_DIAGNOSTIC",
                "stage=$diagnosticStage puzzle=${DebugLog.compactId(cw.puzzleId)} key=${key.direction.name}:${key.number} kind=${result.exceptionOrNull()?.javaClass?.simpleName}")
            done(result)
        }
'''
part=once(part,'\n        if(board.crossword!==cw)','\n'+head+'        if(board.crossword!==cw)')
part=once(part,'        canonicalCloud.fetchCompatible(issue,','        diagnosticStage="canonical-lookup"\n        canonicalCloud.fetchCompatible(issue,')
part=once(part,'                if(canonical==null || canonical.gridSignature!=AnswerChecking.signature(cw)){','                diagnosticStage=if(canonical==null)"canonical-unavailable" else "grid-check"\n                if(canonical==null || canonical.gridSignature!=AnswerChecking.signature(cw)){')
part=once(part,'                canonicalCloud.setClueAndCropApproval(','                diagnosticStage="canonical-approval-transaction"\n                canonicalCloud.setClueAndCropApproval(')
s=s[:a]+part+s[b:]
write(p,s)

# The screenshot toast may be from a separate personal-progress sync path.
# Identify its exact origin in the reconstructed source, without changing it.
for f in base.rglob('*.kt'):
    lines=f.read_text(encoding='utf-8').splitlines()
    for i,line in enumerate(lines):
        decoded=re.sub(r'\\u([0-9A-Fa-f]{4})',lambda m:chr(int(m.group(1),16)),line)
        if 'לא ניתן לאמת' in decoded and ('רשת' in decoded or 'ענן' in decoded):
            print('QA_GRID_WARNING_SOURCE',f.name,i+1)
            for j in range(max(0,i-3),min(len(lines),i+4)):
                if not re.search(r'(?i)password|secret|api.?key|bearer|authorization',lines[j]):
                    print(f'{j+1:05d}',lines[j])

helper=base/'PressReaderVerifiedCacheV235.kt'
assert not helper.exists()
write(helper,"package com.example.hebrewcrossword\n\n/** Activity-scoped, memory-only snapshot. Never reuse an unverified or unrelated grid. */\ninternal class PressReaderVerifiedCacheV235<K>(private val ttlMs:Long=300_000L) {\n    data class Snapshot<K>(val date:String,val puzzleId:String,val signature:String,\n        val verifiedAtMs:Long,val clues:Map<K,String>)\n    private var snapshot:Snapshot<K>?=null\n    init { require(ttlMs>0) }\n\n    @Synchronized fun clear(){snapshot=null}\n\n    @Synchronized fun put(date:String,puzzleId:String?,localSignature:String?,\n        sourceSignature:String,verified:Boolean,clues:Map<K,String>,nowMs:Long):Boolean {\n        snapshot=null\n        if(!verified || !date.matches(Regex(\"[0-9]{8}\")) || puzzleId.isNullOrBlank() ||\n            sourceSignature.isBlank() || localSignature!=sourceSignature || nowMs<0 ||\n            clues.isEmpty() || clues.values.any{it.isBlank()})return false\n        snapshot=Snapshot(date,puzzleId,sourceSignature,nowMs,clues.toMap())\n        return true\n    }\n\n    @Synchronized fun get(date:String,puzzleId:String?,signature:String?,nowMs:Long):Snapshot<K>? {\n        val value=snapshot?:return null\n        if(nowMs<value.verifiedAtMs || nowMs-value.verifiedAtMs>=ttlMs){\n            snapshot=null;return null\n        }\n        if(value.date!=date || value.puzzleId!=puzzleId || value.signature!=signature)return null\n        return value.copy(clues=value.clues.toMap())\n    }\n}\n")
t=root/'app/src/test/java/com/example/hebrewcrossword/PressReaderVerifiedCacheV235Test.kt'
assert not t.exists()
write(t,"package com.example.hebrewcrossword\n\nimport org.junit.Assert.*\nimport org.junit.Test\n\nclass PressReaderVerifiedCacheV235Test {\n    private val clues=mapOf(\"H15\" to \"digital\",\"V5\" to \"verified\")\n    private fun populated()=PressReaderVerifiedCacheV235<String>(300_000L).apply{\n        assertTrue(put(\"20261204\",\"local-id\",\"grid\",\"grid\",true,clues,1000L))\n    }\n    @Test fun sameVerifiedIssueAndGridReused(){\n        assertEquals(clues,populated().get(\"20261204\",\"local-id\",\"grid\",2000L)?.clues)\n    }\n    @Test fun otherIssueRejected(){\n        assertNull(populated().get(\"20261127\",\"local-id\",\"grid\",2000L))\n    }\n    @Test fun otherPuzzleRejected(){\n        assertNull(populated().get(\"20261204\",\"another-id\",\"grid\",2000L))\n    }\n    @Test fun otherGridRejected(){\n        assertNull(populated().get(\"20261204\",\"local-id\",\"different-grid\",2000L))\n    }\n    @Test fun expiresAtBound(){\n        val c=populated()\n        assertNotNull(c.get(\"20261204\",\"local-id\",\"grid\",300999L))\n        assertNull(c.get(\"20261204\",\"local-id\",\"grid\",301000L))\n    }\n    @Test fun reversedClockRejected(){\n        assertNull(populated().get(\"20261204\",\"local-id\",\"grid\",999L))\n    }\n    @Test fun unverifiedResultInvalidatesOldSnapshot(){\n        val c=populated()\n        assertFalse(c.put(\"20261204\",\"local-id\",\"grid\",\"grid\",false,clues,2000L))\n        assertNull(c.get(\"20261204\",\"local-id\",\"grid\",2001L))\n    }\n    @Test fun mismatchedSourceGridNeverCached(){\n        val c=populated()\n        assertFalse(c.put(\"20261204\",\"local-id\",\"grid\",\"another-grid\",true,clues,2000L))\n        assertNull(c.get(\"20261204\",\"local-id\",\"grid\",2001L))\n    }\n    @Test fun ambiguousLocalIdentityRejected(){\n        val c=populated()\n        assertFalse(c.put(\"20261204\",null,\"grid\",\"grid\",true,clues,2000L))\n        assertNull(c.get(\"20261204\",\"local-id\",\"grid\",2001L))\n    }\n    @Test fun emptyClueRejected(){\n        val c=populated()\n        assertFalse(c.put(\"20261204\",\"local-id\",\"grid\",\"grid\",true,mapOf(\"H15\" to \"\"),2000L))\n        assertNull(c.get(\"20261204\",\"local-id\",\"grid\",2001L))\n    }\n    @Test fun copiesMutableInput(){\n        val c=PressReaderVerifiedCacheV235<String>()\n        val source=clues.toMutableMap()\n        assertTrue(c.put(\"20261204\",\"local-id\",\"grid\",\"grid\",true,source,1000L))\n        source[\"H15\"]=\"changed\"\n        assertEquals(clues,c.get(\"20261204\",\"local-id\",\"grid\",2000L)?.clues)\n    }\n    @Test fun explicitFreshCheckInvalidatesPrevious(){\n        val c=populated()\n        c.clear()\n        assertNull(c.get(\"20261204\",\"local-id\",\"grid\",2000L))\n    }\n}\n")
p=root/'app/build.gradle.kts'
g=p.read_text(encoding='utf-8')
g,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)384[ \t]*$',r'\g<1>385',g);assert n==1
g,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.234"[ \t]*$',r'\g<1>"0.15.235"',g);assert n==1
write(p,g)
print('QA_PRESSREADER_V235_DISCOVERY_CACHE_DIAGNOSTICS_PATCHED')
