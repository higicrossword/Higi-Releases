#!/usr/bin/env python3
"""Exact v0.15.227 source overlay; QA only. No release publishing or cloud changes."""
import hashlib
import pathlib
import re
import shutil
import sys
from configure_google import configure_file

root=pathlib.Path(sys.argv[1]).resolve()
here=pathlib.Path(__file__).resolve().parent
src=root/"app/src/main/java/com/example/hebrewcrossword"
test=root/"app/src/test/java/com/example/hebrewcrossword"
expected={
    "MainActivity.kt":"06630383d625abcda13ed2038763f475a4f000098cb5f6ae4463e4f20f955c9c",
    "AppSettings.kt":"7d2279d9c9a8bac412a9f2f48d388c33e46019b0b9a7361c29eeeb0c92ece100",
    "SettingsDialog.kt":"b4d0eeef099aba4eda6c6e0a9e5c51b5bb115ec8dc388705e14880a0f0896d65",
}
for filename,sha in expected.items():
    p=src/filename
    if hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
        raise RuntimeError("Unexpected reconstructed source: "+filename)

def once(text,old,new,label):
    if text.count(old)!=1:
        raise RuntimeError("Missing or ambiguous anchor: "+label)
    return text.replace(old,new,1)
def write(p,text):
    p.write_text(text,encoding="utf-8",newline="\n")

settings=src/"AppSettings.kt"
s=settings.read_text(encoding="utf-8")
s=once(s,'    private val prefs = context.getSharedPreferences("higi-settings", Context.MODE_PRIVATE)',
'''    private val prefs = context.getSharedPreferences("higi-settings", Context.MODE_PRIVATE)

    var personalSyncEnabled:Boolean
        get()=prefs.getBoolean("personalSyncEnabled",false)
        set(value){prefs.edit().putBoolean("personalSyncEnabled",value).apply()}
''',"opt-in settings")
dialog=src/"SettingsDialog.kt"
d=dialog.read_text(encoding="utf-8")
d=once(d,'    private val onChanged: () -> Unit',
'''    private val personalProgressSection: ((LinearLayout)->Unit)? = null,
    private val onChanged: () -> Unit''',"settings callback")
d=once(d,'        val check = CheckBox(context).apply {',
'''        personalProgressSection?.invoke(root)
        val check = CheckBox(context).apply {''',"account section")
main=src/"MainActivity.kt"
m=main.read_text(encoding="utf-8")
m=once(m,'val d=SettingsDialog(this,settings) {',
'''val d=SettingsDialog(this,settings,{ root ->
            PersonalProgressAccount.addSection(this,root,settings){refreshPersonalProgressSafely()}
        }) {''',"settings integration")
m=once(m,'        return try { library.saveSession(session); saveErrorShown=false; true }',
'''        return try { library.saveSession(session); saveErrorShown=false; refreshPersonalProgressSafely(); true }''',"immediate solo save")
m=once(m,'    private fun updateAnswerColors(){\n        updateSolutionsBadge()\n        val cw=board.crossword?:return',
'''    private fun updateAnswerColors(){
        updateSolutionsBadge()
        val cw=board.crossword?:return
        refreshPersonalProgressSafely()''',"open/reference refresh")
helper='''
    // Personal progress is deliberately separate from room and canonical writes.
    private var personalProgress:PersonalProgressSync?=null
    private var personalProgressStarted=false
    private var applyingPersonalProgress=false

    private fun personalProgressScope():PersonalProgressPolicy.Scope?{
        if(!personalProgressStarted || !libraryReady || !::board.isInitialized || !settings.personalSyncEnabled)return null
        val cw=board.crossword?:return null
        if(activeDuelMode||sharing.roomForPuzzle(cw.puzzleId)!=null)return null
        val issue=canonicalIndex.issueKey(cw.puzzleId)?.takeIf{it.isNotBlank()}?:return null
        val revision=canonicalIndex.revision(cw.puzzleId)
        if(revision<=0L)return null
        val user=PersonalProgressAccount.linkedUser()?:return null
        return PersonalProgressPolicy.Scope(user.uid,CanonicalNodeRoute.hash(issue),revision)
    }

    private fun refreshPersonalProgressSafely(){
        if(applyingPersonalProgress)return
        runCatching{
            val scope=personalProgressScope()
            if(scope==null){personalProgress?.stop();return}
            val cw=board.crossword?:return
            val signature=AnswerChecking.signature(cw)
            val sync=personalProgress?:PersonalProgressSync(this,
                {s->personalProgressScope()==s},
                {s,cells->applyPersonalProgress(s,cells)},
                {message->toast(message)}).also{personalProgress=it}
            sync.activate(scope,signature)
            val valid=reference?.takeIf{it.puzzleId==cw.puzzleId&&it.gridSignature==signature}?:return
            val verified=linkedMapOf<String,String>()
            for(logical in CompoundClues.logicalClues(cw)){
                val expected=CompoundClues.answer(cw,valid,logical)?:continue
                val entered=CompoundClues.cells(cw,logical).map{(r,c)->"\${r}_\${c}" to cw.cell(r,c).letter}
                val cells=PersonalProgressPolicy.verifiedEntry(entered,CrosswordSession.normalize(expected))
                for((id,letter) in cells){
                    val previous=verified[id]
                    // Conflicting references must never generate a conflicting cloud write.
                    if(previous!=null&&previous!=letter)return
                    verified[id]=letter
                }
            }
            sync.offerVerified(verified)
        }.onFailure{error->DebugLog.w("PERSONAL_SYNC","sync skipped reason=\${error.javaClass.simpleName}")}
    }

    private fun applyPersonalProgress(scope:PersonalProgressPolicy.Scope,cells:Map<String,String>):Boolean{
        if(personalProgressScope()!=scope||applyingPersonalProgress)return false
        val cw=board.crossword?:return false
        val previous=linkedMapOf<Pair<Int,Int>,String>()
        applyingPersonalProgress=true
        try{
            for((id,letter) in cells){
                if(!PersonalProgressPolicy.validCell(id,letter))continue
                val parts=id.split('_')
                val r=parts[0].toInt();val c=parts[1].toInt()
                if(r !in 0 until cw.rows||c !in 0 until cw.cols||cw.cell(r,c).blocked)continue
                val cell=cw.cell(r,c)
                if(CrosswordSession.normalize(cell.letter)==letter)continue
                previous[r to c]=cell.letter
                cell.letter=letter
            }
            if(previous.isEmpty())return true
            if(!save()){
                for((pos,value) in previous)cw.cell(pos.first,pos.second).letter=value
                board.refresh()
                return false
            }
            updateAnswerColors();board.refresh();rebuildCluesBelowIfNeeded()
            return true
        }finally{applyingPersonalProgress=false}
    }

'''
# Remove the escaping used only for this Python template's JavaScript transport.
helper=helper.replace("\\$", "$")
anchor='    private fun save(): Boolean {'
m=once(m,anchor,helper+anchor,"progress hooks")
# Respect existing lifecycle overrides, and insert only into verified Kotlin methods.
for name,action in [
    ("onStart","personalProgressStarted=true;refreshPersonalProgressSafely()"),
    ("onStop","personalProgressStarted=false;personalProgress?.stop()"),
    ("onDestroy","personalProgressStarted=false;personalProgress?.stop()")]:
    pat=r"(?m)^([ \t]*override\s+fun\s+"+name+r"\s*\(\s*\)\s*(?::\s*Unit\s*)?\{)"
    hits=list(re.finditer(pat,m))
    if len(hits)>1:raise RuntimeError("Ambiguous lifecycle "+name)
    if hits:
        h=hits[0]
        m=m[:h.end()]+"\n        "+action+m[h.end():]
    else:
        if re.search(r"\bfun\s+"+name+r"\s*\(",m):raise RuntimeError("Unsupported lifecycle "+name)
        method="    override fun "+name+"(){\n        super."+name+"()\n        "+action+"\n    }\n\n"
        m=once(m,anchor,method+anchor,"new "+name)
# Credential Manager dependencies are only used by the explicit account button.
gradle=root/"app/build.gradle.kts"
g=gradle.read_text(encoding="utf-8")
if "androidx.credentials:credentials" in g or "com.google.android.libraries.identity.googleid:googleid" in g:
    raise RuntimeError("Existing credential dependencies require review")
g=once(g,"dependencies {",'''dependencies {
    implementation("androidx.credentials:credentials:1.3.0")
    implementation("androidx.credentials:credentials-play-services-auth:1.3.0")
    implementation("com.google.android.libraries.identity.googleid:googleid:1.1.1")
''',"credential dependencies")
# Configure only Higi Android OAuth metadata verified against the uploaded config.
configure_file(root/"app/google-services.json")
# No version bump, signing change, app update, canonical or production deployment.
for p,text in [(settings,s),(dialog,d),(main,m),(gradle,g)]:write(p,text)
for name in ("PersonalProgressPolicy.kt","PersonalProgressSync.kt","PersonalProgressAccount.kt"):
    target=src/name
    if target.exists():raise RuntimeError("Existing source "+name)
    shutil.copyfile(here/name,target)
test.mkdir(parents=True,exist_ok=True)
shutil.copyfile(here/"PersonalProgressPolicyTest.kt",test/"PersonalProgressPolicyTest.kt")
print("PASS exact source overlay applied: opt-in settings, UID-preserving link, solo correct-entry delta hooks")
