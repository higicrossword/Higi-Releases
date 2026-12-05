from pathlib import Path
import hashlib,re,sys
root=Path(sys.argv[1])
patches=Path(sys.argv[2])
base=root/'app/src/main/java/com/example/hebrewcrossword'
tests=root/'app/src/test/java/com/example/hebrewcrossword'

def pinned(name,digest):
    p=base/name
    data=p.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(data).hexdigest()==digest,(name,hashlib.sha256(data).hexdigest())
    return p,data.decode()
def once(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b,1)
def write(p,s):
    p.write_text(s,encoding='utf-8',newline='\n')
def install(p,name):
    write(p,(patches/name).read_text(encoding='utf-8'))

# Keep the existing queue keys, Google-linked UID, verified-cell policy,
# Firebase rules, write semantics and all other puzzle modes.
p,_=pinned('PersonalProgressSync.kt','2b77c4b4fca4180c0cc5094f66ae3d83e65fd92d6e6e76fb3d6eae8d3fc37778')
install(p,'v0.15.237-personal-progress-sync.kt')
p=base/'PersonalSyncDiagnosticsV237.kt'
assert not p.exists()
install(p,'v0.15.237-personal-sync-diagnostics.kt')
p=tests/'PersonalSyncDiagnosticsV237Test.kt'
assert not p.exists()
install(p,'v0.15.237-personal-sync-tests.kt')

p,s=pinned('MainActivity.kt','77930467b150f9be0e91178eb224ba4bd83d6f3d86a55ae6dcd0b0b9dd304518')
a=s.index('    private fun personalProgressScope():PersonalProgressPolicy.Scope?{')
b=s.index('    private fun refreshPersonalProgressSafely()',a)
s=s[:a]+r'''    private var personalProgressRouteV237:PersonalSyncDiagnosticsV237.Route?=null
    private var personalProgressStatusV237=""
    private var personalProgressReferenceStatusV237=""

    private fun tracePersonalProgressV237(status:String,details:String=""){
        val line="$status $details".trimEnd()
        if(line==personalProgressStatusV237)return
        personalProgressStatusV237=line
        DebugLog.i("PERSONAL_SYNC","SCOPE $line")
    }

    private fun personalProgressScope(log:Boolean=false):PersonalProgressPolicy.Scope?{
        fun skip(reason:String,details:String=""):PersonalProgressPolicy.Scope?{
            if(log)tracePersonalProgressV237(reason,details)
            return null
        }
        if(!personalProgressStarted || !libraryReady || !::board.isInitialized)return skip("INACTIVE")
        if(!settings.personalSyncEnabled)return skip("DISABLED")
        val cw=board.crossword?:return skip("NO_PUZZLE")
        val puzzle=DebugLog.compactId(cw.puzzleId)
        if(activeDuelMode||sharing.roomForPuzzle(cw.puzzleId)!=null)
            return skip("SHARED_OR_DUEL","puzzle=$puzzle")
        if(isLocalStructuredSource(cw.puzzleId))
            return skip("LOCAL_ONLY_SOURCE","puzzle=$puzzle")
        val issue=canonicalIndex.issueKey(cw.puzzleId)?.takeIf{it.isNotBlank()}
            ?:return skip("NO_CANONICAL_BINDING","puzzle=$puzzle")
        val revision=canonicalIndex.revision(cw.puzzleId)
        if(revision<=0L)return skip("NOT_PUBLISHED","puzzle=$puzzle revision=$revision")
        val user=PersonalProgressAccount.linkedUser()
            ?:return skip("NO_LINKED_ACCOUNT","puzzle=$puzzle")
        val route=personalProgressRouteV237
            ?:return skip("WAIT_CANONICAL_ROUTE","puzzle=$puzzle revision=$revision")
        if(!PersonalSyncDiagnosticsV237.usable(route,cw.puzzleId,AnswerChecking.signature(cw),revision)){
            val reason=when{
                route.puzzleId!=cw.puzzleId -> "WRONG_ROUTE_PUZZLE"
                route.signature!=AnswerChecking.signature(cw) -> "ROUTE_GRID_MISMATCH"
                route.revision!=revision -> "ROUTE_REVISION_MISMATCH"
                else -> "INVALID_PHYSICAL_ROUTE"
            }
            return skip(reason,"puzzle=$puzzle localRevision=$revision resolvedRevision=${route.revision}")
        }
        // The real compatible watch snapshot is authoritative; never invent a
        // hash-based fallback for personal progress. The Web uses the same key.
        val historical=route.nodeKey!=CanonicalNodeRoute.hash(issue)
        if(log)tracePersonalProgressV237("READY","puzzle=$puzzle node=${DebugLog.compactId(route.nodeKey)} historical=$historical revision=$revision")
        return PersonalProgressPolicy.Scope(user.uid,route.nodeKey,revision)
    }

'''+s[b:]
s=once(s,'            val scope=personalProgressScope()\n            if(scope==null){personalProgress?.stop();return}',
         '            val scope=personalProgressScope(log=true)\n            if(scope==null){personalProgress?.stop();return}')
s=once(s,'            val valid=reference?.takeIf{it.puzzleId==cw.puzzleId&&it.gridSignature==signature}?:return',
         '''            val valid=reference?.takeIf{it.puzzleId==cw.puzzleId&&it.gridSignature==signature}
            val referenceStatus="node=${DebugLog.compactId(scope.puzzleKey)} revision=${scope.revision} ready=${valid!=null}"
            if(referenceStatus!=personalProgressReferenceStatusV237){
                personalProgressReferenceStatusV237=referenceStatus
                DebugLog.i("PERSONAL_SYNC","REFERENCE $referenceStatus")
            }
            if(valid==null)return''')
s=once(s,'                    if(previous!=null&&previous!=letter)return',
         '''                    if(previous!=null&&previous!=letter){
                        DebugLog.w("PERSONAL_SYNC","REFERENCE_CONFLICT node=${DebugLog.compactId(scope.puzzleKey)} revision=${scope.revision}")
                        return
                    }''')

# Attach to the existing canonical watcher rather than running a competing
# resolver. The posted refresh happens after the canonical update/merge.
s=once(s,'        val epoch=++canonicalWatchEpoch\n        canonicalWatch?.close(); canonicalWatch=null',
         '''        val epoch=++canonicalWatchEpoch
        canonicalWatch?.close(); canonicalWatch=null
        personalProgressRouteV237=null
        personalProgress?.stop()''')
s=once(s,'''            if(cached==null){
                if(result.isFailure) DebugLog.w("CANONICAL","live-watch-failed''',
         '''            if(cached==null){
                runOnUiThread personalRoute@{
                    if(isFinishing||isDestroyed||canonicalWatchEpoch!=epoch||
                        board.crossword?.puzzleId!=record.id)return@personalRoute
                    personalProgressRouteV237=null
                    personalProgress?.stop()
                    if(settings.personalSyncEnabled){
                        val reason=if(result.isFailure)"CANONICAL_LOOKUP_FAILED" else "CANONICAL_MISSING"
                        tracePersonalProgressV237(reason,"puzzle=${DebugLog.compactId(record.id)} kind=${result.exceptionOrNull()?.javaClass?.simpleName?:"none"}")
                    }
                }
                if(result.isFailure) DebugLog.w("CANONICAL","live-watch-failed''')
s=once(s,'''                    if(previous==null || cached.revision>=previous.revision)canonicalForEditor=record.id to cached
                }''',
         '''                    if(previous==null || cached.revision>=previous.revision)canonicalForEditor=record.id to cached
                    val route=PersonalSyncDiagnosticsV237.Route(record.id,cached.storageNodeKey,cached.gridSignature,cached.revision)
                    val oldRoute=personalProgressRouteV237
                    if(oldRoute==null || oldRoute.puzzleId!=record.id || route.revision>=oldRoute.revision){
                        personalProgressRouteV237=route
                        if(oldRoute!=route){
                            board.post{
                                if(!isFinishing&&!isDestroyed&&canonicalWatchEpoch==epoch&&
                                    board.crossword?.puzzleId==record.id)refreshPersonalProgressSafely()
                            }
                        }
                    }
                }''')
s=once(s,'''                    val attemptKey="${record.id}:${cached.revision}"
                    if(opened && !isBusy''',
         '''                    personalProgressRouteV237=null
                    personalProgress?.stop()
                    if(settings.personalSyncEnabled)
                        tracePersonalProgressV237("CANONICAL_GRID_CHANGED","puzzle=${DebugLog.compactId(record.id)} localRevision=$localRevision remoteRevision=${cached.revision}")
                    val attemptKey="${record.id}:${cached.revision}"
                    if(opened && !isBusy''')
write(p,s)
p=root/'app/build.gradle.kts'
g=p.read_text(encoding='utf-8')
g,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)386[ \t]*$',r'\g<1>387',g);assert n==1
g,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.236"[ \t]*$',r'\g<1>"0.15.237"',g);assert n==1
write(p,g)
print('QA_PERSONAL_SYNC_V237_PHYSICAL_ROUTE_AND_DIAGNOSTICS_PATCHED')
