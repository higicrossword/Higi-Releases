#!/usr/bin/env python3
"""v221, applied after the exact, verified v220 admin overlay.
Do not change puzzle content, cloud puzzle binding, answers or production OCR.
"""
from pathlib import Path
import re,sys,subprocess,json
root=Path(sys.argv[1]).resolve()
base=Path(__file__).resolve().parent
kt=root/"app/src/main/java/com/example/hebrewcrossword"
test=root/"app/src/test/java/com/example/hebrewcrossword"

def once(s,a,b):
    n=s.count(a)
    if n!=1:raise ValueError(f"expected one anchor, got {n}: {a[:160]!r}")
    return s.replace(a,b,1)

def edit(name,fn):
    p=kt/name
    s=p.read_text(encoding="utf-8")
    out=fn(s)
    assert out!=s,name
    p.write_text(out,encoding="utf-8",newline="\n")
    print("PATCHED",name)

src=(base/"CanonicalPrintedSourceV221.kt.txt").read_text(encoding="utf-8")
(kt/"CanonicalPrintedSource.kt").write_text(src,encoding="utf-8",newline="\n")
test.mkdir(parents=True,exist_ok=True)
(test/"CanonicalPrintedSourceV221Test.kt").write_text((base/"CanonicalPrintedSourceV221Test.kt.txt").read_text(encoding="utf-8"),encoding="utf-8",newline="\n")

def main(s):
    s=once(s,'val expectedGrid:String,val oldUrl:String,val threadUrl:String\n    )','val expectedGrid:String,val oldUrl:String,val threadUrl:String,\n        val printedOnly:Boolean=false\n    )')
    s=once(s,'    private var canonicalImageUploadInFlight=false','    private var canonicalImageUploadInFlight=false\n    private val printedSyncInFlight=mutableSetOf<String>()')
    s=once(s,'        val sharedRoom=sharingState.roomForPuzzle(record.id)\n        if(sharedRoom!=null) connectShared','        refreshCanonicalPrintedSource(record.crossword)\n        val sharedRoom=sharingState.roomForPuzzle(record.id)\n        if(sharedRoom!=null) connectShared')
    s=once(s,'        super.onResume();resumeBackgroundWork()\n        if (::updateManager.isInitialized)', '        super.onResume();resumeBackgroundWork()\n        if(::board.isInitialized && libraryReady && !atHome)board.crossword?.let(::refreshCanonicalPrintedSource)\n        if (::updateManager.isInitialized)')
    s=once(s,'    private fun showSourceImage() {', '''    private fun refreshCanonicalPrintedSource(cw:Crossword) {
        val key=structuredDisplayKey(cw.puzzleId)
        if(!CanonicalPrintedSource.eligible(key,cw) || !printedSyncInFlight.add(cw.puzzleId))return
        CanonicalPrintedSource.sync(applicationContext,key,cw){result->
            runOnUiThread{
                printedSyncInFlight.remove(cw.puzzleId)
                if(isDestroyed || isFinishing || atHome || board.crossword!==cw)return@runOnUiThread
                if(result.getOrDefault(false)){
                    val changed=CanonicalPrintedSource.adoptForDisplay(applicationContext,key,cw)
                    if(changed){
                        // Do not touch the saved crossword, the room or its canonical binding.
                        if(isLocalStructuredSource(cw.puzzleId))source=null
                        sourceClueCropStore.clear(cw.puzzleId)
                        sourceViewportStore.clear(cw.puzzleId)
                        if(settings.showCluesBelow && settings.clueBelowMode==ClueBelowMode.SOURCE)loadClueSourceBelow()
                        if(activeDialog is SourceImageDialog && activeDialog?.isShowing==true)
                            showLocalSourceImage(cw)
                    }
                    val normalized=CanonicalPrintedSource.identity(key)?:return@runOnUiThread
                    if(PrintedSourceIssueMatcher.from(normalized,activePuzzleTitle)!=null){
                        if(printedSourceListenerId!=cw.puzzleId){
                            printedSourceListenerId?.let{PrintedStructuredSource.removeListener(it,printedSourceListener)}
                            printedSourceListenerId=cw.puzzleId
                            PrintedStructuredSource.addListener(cw.puzzleId,printedSourceListener)
                        }
                        PrintedStructuredSource.enqueue(applicationContext,cw.puzzleId,normalized,activePuzzleTitle,cw)
                    }
                }
            }
        }
    }

    private fun beginPrintedImageReplacement(cw:Crossword,key:String) {
        if(board.crossword!==cw || canonicalImageUploadInFlight || !CanonicalPrintedSource.eligible(key,cw))return
        AdminAccess(applicationContext).loadRole{role->runOnUiThread{
            if(isDestroyed || isFinishing || board.crossword!==cw)return@runOnUiThread
            if(role==AdminAccess.Role.NONE){toast("נדרשת הרשאת מנהל");return@runOnUiThread}
            pendingCanonicalImage=PendingCanonicalImage(cw.puzzleId,key,"",
                AnswerChecking.signature(cw),"","",printedOnly=true)
            canonicalImagePicker.launch("image/*")
        }}
    }

    private fun showSourceImage() {''')
    s=once(s,'        if(isLocalStructuredSource(cw.puzzleId) || issue.isNullOrBlank()){\n            showLocalSourceImage(cw)', '        val printKey=structuredDisplayKey(cw.puzzleId)\n        if(CanonicalPrintedSource.eligible(printKey,cw)){\n            refreshCanonicalPrintedSource(cw)\n            showLocalSourceImage(cw)\n            return\n        }\n        if(isLocalStructuredSource(cw.puzzleId) || issue.isNullOrBlank()){\n            showLocalSourceImage(cw)')
    a=s.index('    private fun showLocalSourceImage(cw:Crossword,')
    b=s.index('    private fun previewCanonicalImageReplacement',a)
    s=s[:a]+'''    private fun showLocalSourceImage(cw:Crossword,notice:String="תמונה מקומית — לא אומתה מול Canonical"){
        val key=structuredDisplayKey(cw.puzzleId)
        val eligible=CanonicalPrintedSource.eligible(key,cw)
        withSource(displayOnly=true){bitmap->
            if(board.crossword!==cw)return@withSource
            if(bitmap==null){
                if(!eligible){toast("תמונת מקור לא זמינה");return@withSource}
                AdminAccess(applicationContext).loadRole{role->runOnUiThread{
                    if(isDestroyed || isFinishing || board.crossword!==cw)return@runOnUiThread
                    val builder=AlertDialog.Builder(this)
                        .setTitle("תמונת המקור אינה זמינה")
                        .setMessage("לא נמצאה תמונה מלאה הכוללת את ההגדרות. אפשר להמשיך לפתור בעזרת ההגדרות כטקסט.")
                        .setNegativeButton("סגור",null)
                    if(role!=AdminAccess.Role.NONE)builder.setPositiveButton("החלף תמונה בקנוני"){_,_->beginPrintedImageReplacement(cw,key)}
                    show(builder.create())
                }}
                return@withSource
            }
            val confirmed=CanonicalPrintedSource.cachedFile(applicationContext,key,cw)!=null
            val dialog=SourceImageDialog(this,bitmap,sourceStatus=if(confirmed)
                "תמונת מקור קנונית מאומתת במטמון" else notice)
            show(dialog)
            if(eligible)AdminAccess(applicationContext).loadRole{role->runOnUiThread{
                if(role!=AdminAccess.Role.NONE && dialog.isShowing && board.crossword===cw && !isDestroyed && !isFinishing)
                    dialog.enableCanonicalReplacement{beginPrintedImageReplacement(cw,key)}
            }}
        }
    }

'''+s[b:]
    # Only the pre-existing explicit canonical image action is made channel-independent.
    s=once(s,'                    if(BuildConfig.HIGI_DRY_BUILD){\n                        AdminAccess(applicationContext).loadRole{role->runOnUiThread{','                    run {\n                        AdminAccess(applicationContext).loadRole{role->runOnUiThread{')
    s=once(s,'        if(canonicalImageUploadInFlight || !BuildConfig.HIGI_DRY_BUILD ||\n            board.crossword?.puzzleId!=target.puzzleId){','        if(canonicalImageUploadInFlight || board.crossword?.puzzleId!=target.puzzleId){')
    s=once(s,'        canonicalImageUploadInFlight=true\n        busy(true,"מעלה תמונה קנונית...")','''        val cw=board.crossword?:run{bitmap.recycle();return}
        if(target.printedOnly){
            if(AnswerChecking.signature(cw)!=target.expectedGrid){bitmap.recycle();toast("הרשת השתנתה");return}
            canonicalImageUploadInFlight=true
            busy(true,"מאמת ומעלה תמונת מקור מלאה...")
            CanonicalPrintedSource.publish(applicationContext,target.issue,cw,bitmap){result->
                bitmap.recycle()
                runOnUiThread{
                    canonicalImageUploadInFlight=false
                    if(!isDestroyed && !isFinishing){
                        busy(false)
                        result.fold(onSuccess={revision->
                            toast("תמונת המקור פורסמה בקנוני • גרסה "+revision)
                            if(board.crossword===cw)refreshCanonicalPrintedSource(cw)
                        },onFailure={error->
                            toast("תמונת המקור לא פורסמה: "+error.message.orEmpty().take(150))
                        })
                    }
                }
            }
            return
        }
        canonicalImageUploadInFlight=true
        busy(true,"מעלה תמונה קנונית...")''')
    # For an existing Groups/legacy copy of an Israel Hayom issue, use only
    # fingerprint-bound printed geometry when showing the independent image.
    s=once(s,'        if(isLocalStructuredSource(cw.puzzleId)){\n            val identity=LocalOcrImageIdentity.fingerprint(bitmap)\n            val rows=printedClueCropStore.all','        if(isLocalStructuredSource(cw.puzzleId) || CanonicalPrintedSource.cachedFile(applicationContext,structuredDisplayKey(cw.puzzleId),cw)!=null){\n            val identity=LocalOcrImageIdentity.fingerprint(bitmap)\n            val rows=printedClueCropStore.all')
    s=once(s,'            if(bitmap==null){\n                clueSourceHost.addView(TextView(this).apply{text=if(isLocalStructuredSource(cw.puzzleId))','''            if(bitmap==null){
                if(CanonicalPrintedSource.isIsrael(structuredDisplayKey(cw.puzzleId))){
                    val fallback=ScrollView(this).apply{
                        addView(TextView(this@MainActivity).apply{
                            textDirection=View.TEXT_DIRECTION_RTL
                            gravity=Gravity.RIGHT
                            textSize=16f
                            setPadding(dp(12),dp(8),dp(12),dp(12))
                            text=buildString{
                                append("תמונת המקור המלאה אינה זמינה. הגדרות התשבץ:\\n")
                                Direction.entries.forEach{direction->
                                    append("\\n").append(ClueEditorDialog.label(direction)).append("\\n")
                                    ClueDisplay.rows(cw,direction).forEach{row->append(clueBaseText(row)).append("\\n")}
                                }
                            }
                        })
                    }
                    clueSourceHost.addView(fallback,FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.MATCH_PARENT))
                    return@withSource
                }
                clueSourceHost.addView(TextView(this).apply{text=if(isLocalStructuredSource(cw.puzzleId))''')
    s=once(s,'        val manualPrint=isStructured && getSharedPreferences("higi-source-display",MODE_PRIVATE)','        val israelPrint=displayOnly && CanonicalPrintedSource.isIsrael(structuredKey)\n        val printedOverride=displayOnly && CanonicalPrintedSource.eligible(structuredKey,cw)\n        val manualPrint=isStructured && getSharedPreferences("higi-source-display",MODE_PRIVATE)')
    s=once(s,'        if(!isStructured && !preferPrinted && !GalleryPublisherPolicy.isGallery(activePuzzleTitle))','        if(!isStructured && !preferPrinted && !printedOverride && !GalleryPublisherPolicy.isGallery(activePuzzleTitle))')
    s=once(s,'        val backgroundDisplay=(isStructured || GalleryPublisherPolicy.isGallery(activePuzzleTitle)) && displayOnly','        val backgroundDisplay=(isStructured || printedOverride || GalleryPublisherPolicy.isGallery(activePuzzleTitle)) && displayOnly')
    s=once(s,'''            var bitmap=if(preferPrinted)library.printedCompanionFiles(cw.puzzleId)
                .firstNotNullOfOrNull{file->runCatching{ImageLoader.load(file)}.getOrNull()}
                else null''','''            val canonicalPrint=if(printedOverride)CanonicalPrintedSource.cachedFile(applicationContext,structuredKey,cw) else null
            if(canonicalPrint!=null)CanonicalPrintedSource.adoptForDisplay(applicationContext,structuredKey,cw)
            fun localDisplay(file:File):Bitmap? = runCatching{
                if(israelPrint && !CanonicalPrintedSource.localFullPage(file,cw))null
                else ImageLoader.load(file)
            }.getOrNull()
            var bitmap=canonicalPrint?.let{runCatching{ImageLoader.load(it)}.getOrNull()}
            if(bitmap==null && preferPrinted)bitmap=library.printedCompanionFiles(cw.puzzleId)
                .firstNotNullOfOrNull(::localDisplay)''')
    s=once(s,'''            if(bitmap==null)bitmap=library.sourceFiles(cw.puzzleId)
                .firstNotNullOfOrNull{file->runCatching{ImageLoader.load(file)}.getOrNull()}
            if(bitmap==null && !isStructured){''','''            if(bitmap==null)bitmap=library.sourceFiles(cw.puzzleId)
                .firstNotNullOfOrNull(::localDisplay)
            if(bitmap==null && !isStructured){''')
    s=once(s,'            if(backgroundDisplay)runOnUiThread {\n                if(!isFinishing && !isDestroyed && board.crossword===cw){','''            if(israelPrint && bitmap!=null && canonicalPrint==null &&
                !runCatching{CanonicalPrintedSource.hasOutsideGridSpace(bitmap!!,cw)}.getOrDefault(false)){
                bitmap?.recycle();bitmap=null
            }
            if(backgroundDisplay)runOnUiThread {
                if(!isFinishing && !isDestroyed && board.crossword===cw){
                    val latest=if(printedOverride)CanonicalPrintedSource.cachedFile(applicationContext,structuredKey,cw) else null
                    if(latest?.absolutePath!=canonicalPrint?.absolutePath){
                        bitmap?.recycle()
                        withSource(displayOnly,done)
                        return@runOnUiThread
                    }''')
    s=once(s,'                    if(!galleryPublisher)source=bitmap\n                    done(bitmap)','                    if(!galleryPublisher && (canonicalPrint==null || isStructured))source=bitmap\n                    done(bitmap)')
    return s
edit("MainActivity.kt",main)

def printed(s):
    s=once(s,'        if(repository.printedCompanionFiles(puzzleId).isEmpty() &&\n            manualImage(repository,context,puzzleId,key)==null && cooldown>0L){',
        '        if(CanonicalPrintedSource.cachedFile(context,key,crossword)==null && repository.printedCompanionFiles(puzzleId).isEmpty() &&\n            manualImage(repository,context,puzzleId,key)==null && cooldown>0L){')
    s=once(s,'''        val attached=manualImage(repository,context,id,key)
        val found=attached!=null || repository.printedCompanionFiles(id).isNotEmpty() ||
            findAndStore(context,id,key,title,cw)
        if(!found)return false
        val photo=attached ?: repository.printedCompanionFiles(id).firstOrNull() ?: return false''','''        val canonicalPrint=CanonicalPrintedSource.cachedFile(context,key,cw)
        val attached=manualImage(repository,context,id,key)?.takeIf{
            !CanonicalPrintedSource.isIsrael(key) || CanonicalPrintedSource.localFullPage(it,cw)
        }
        val found=canonicalPrint!=null || attached!=null || repository.printedCompanionFiles(id).isNotEmpty() ||
            findAndStore(context,id,key,title,cw)
        if(!found)return false
        val photo=canonicalPrint ?: attached ?: repository.printedCompanionFiles(id).firstOrNull{
            !CanonicalPrintedSource.isIsrael(key) || CanonicalPrintedSource.localFullPage(it,cw)
        } ?: return false''')
    s=once(s,'                    val matched=detected!=null && detected.result.confidence>=.56f &&\n                        exactGrid(cw,detected.result.crossword)','''                    val matched=detected!=null && detected.result.confidence>=.56f &&
                        exactGrid(cw,detected.result.crossword) &&
                        (!CanonicalPrintedSource.isIsrael(key) || CanonicalPrintedSource.hasOutsideGridSpace(candidateBitmap,cw))''')
    return s
edit("PrintedStructuredSource.kt",printed)

def dialog(s):
    s=once(s,'            text="החלף תמונה קנונית"\n            isAllCaps=false','            text="החלף תמונה קנונית"\n            isAllCaps=false\n            setSingleLine(false)\n            maxLines=4\n            minHeight=dp(50)')
    return once(s,'        },LinearLayout.LayoutParams(0,dp(50),1f))\n    }\n    init {','        },LinearLayout.LayoutParams(0,ViewGroup.LayoutParams.WRAP_CONTENT,1f))\n    }\n    init {')
edit("SourceImageDialog.kt",dialog)

# No deployment of local Firebase rules. Confirm the exact existing rule scope,
# and never allow a normal player to write an image-only record.
rules=json.loads((root/"firebase/database.rules.json").read_text(encoding="utf-8"))["rules"]["weeklyOverrides"]
assert rules[".read"]=="auth != null"
rule=rules["$issueHash"][".write"]
assert "auth != null" in rule and "adminUsers" in rule and "superadmin" in rule
assert 'updatedBy' in rules["$issueHash"][".validate"] and 'updatedAt' in rules["$issueHash"][".validate"]

p=root/"app/build.gradle.kts"
s=p.read_text(encoding="utf-8")
s,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)370[ \t]*$',r'\g<1>371',s);assert n==1
s,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.220"[ \t]*$',r'\g<1>"0.15.221"',s);assert n==1
p.write_text(s,encoding="utf-8",newline="\n")
subprocess.run([sys.executable,str(root/"tools/sync-release-version.py"),"--write"],check=True)
subprocess.run([sys.executable,str(root/"tools/sync-release-version.py"),"--check"],check=True)
print("PASS v221 source and staged-rule invariants; runtime Firebase deployment unchanged")
