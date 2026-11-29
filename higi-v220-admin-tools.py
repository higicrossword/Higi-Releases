#!/usr/bin/env python3
"""Reconstruct v219 then apply scoped v220 admin-only UI and diagnostic changes.
Fail closed on unexpected source. No Firebase deployment or Canonical mutation.
"""
from pathlib import Path
import re
import sys
import subprocess

root=Path(sys.argv[1]).resolve()
kt=root/"app/src/main/java/com/example/hebrewcrossword"
def edit(file,func):
    p=kt/file
    before=p.read_text(encoding="utf-8")
    after=func(before)
    if after==before: raise ValueError(f"no change: {file}")
    p.write_text(after,encoding="utf-8",newline="\n")
    print(f"PATCHED {file}")
def once(s,a,b):
    n=s.count(a)
    if n!=1: raise ValueError(f"expected one match, found {n}: {a[:100]!r}")
    return s.replace(a,b,1)
def count_replace(s,a,b,n):
    if s.count(a)!=n: raise ValueError(f"expected {n} matches, found {s.count(a)}: {a[:100]!r}")
    return s.replace(a,b)
def regex_once(s,pattern,replacement,flags=0):
    s2,n=re.subn(pattern,replacement,s,flags=flags)
    if n!=1: raise ValueError(f"expected one regex match, got {n}: {pattern}")
    return s2

def hub(s):
    start=s.index("    override fun onCreate(savedInstanceState:Bundle?)")
    end=s.index("    private fun refreshAdmins()",start)
    replacement="""    override fun onCreate(savedInstanceState:Bundle?) {
        super.onCreate(savedInstanceState)
        access=AdminAccess(this)
        dryUpdateManager=HigiDryUpdateManager(this)
        val scroll=ScrollView(this).apply {
            isFillViewport=true
            layoutDirection=View.LAYOUT_DIRECTION_RTL
            setPadding(dp(12),dp(8),dp(12),dp(8))
            AppBackground.apply(this,AppBackground.Family.FOCUS,AppBackground.Accent.TECHNICAL)
        }
        val root=LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL
            layoutDirection=View.LAYOUT_DIRECTION_RTL
        }
        scroll.addView(root,ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(TextView(this).apply {
            text="ניהול";textSize=24f;gravity=Gravity.CENTER
            setTextColor(UiKit.primaryText());setPadding(0,dp(8),0,dp(4))
        })
        status=TextView(this).apply {
            text="בודק הרשאות…";textSize=14f;gravity=Gravity.RIGHT
            setTextColor(UiKit.secondaryText());setPadding(0,dp(4),0,dp(6))
        }
        root.addView(status)
        val tools=LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL
            layoutDirection=View.LAYOUT_DIRECTION_RTL
            visibility=View.GONE
        }
        root.addView(tools)
        fun section(label:String) {
            tools.addView(TextView(this).apply {
                text=label;textSize=17f;gravity=Gravity.RIGHT
                setTextColor(UiKit.primaryText());setPadding(0,dp(10),0,dp(3))
            })
        }
        fun command(label:String,action:()->Unit):View {
            val b=UiKit.adminButton(this,label,primary=true){
                if(role!=AdminAccess.Role.NONE)action()
            }
            tools.addView(b,LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin=dp(5)
            })
            return b
        }
        section("מערכת ועדכונים")
        command("מצב המערכת"){startActivity(Intent(this,SystemStatusActivity::class.java))}
        dryUpdatesButton=command("בדיקת עדכוני DRY"){dryUpdateManager.checkForUpdates(manual=true)}
        section("בדיקות ופיתוח")
        sourceTestsButton=command("בדיקת מקורות תשבצים"){startActivity(Intent(this,SourceDiagnosticsActivity::class.java))}
        batchOcrButton=command("בדיקת OCR לפי סדרה · ZIP"){startActivity(Intent(this,AdminOcrSeriesBatchActivity::class.java))}
        section("בדיקות ארכיון ייעודיות")
        hafuchAiBatchButton=command("הפוך על הפוך · ארכיון 20 · תמלול AI"){
            startActivity(Intent(this,AdminHafuchAiBatchActivity::class.java))
        }
        section("ניהול הרשאות")
        addButton=command("הוסף מנהל לפי UID"){if(role==AdminAccess.Role.SUPERADMIN)showAddAdmin()}
        addButton.visibility=View.GONE
        adminsBox=LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL;layoutDirection=View.LAYOUT_DIRECTION_RTL
            setPadding(0,dp(4),0,dp(8))
        }
        tools.addView(adminsBox)
        setContentView(scroll);ScreenUi.insets(window,scroll,true)
        access.loadRole { r -> runOnUiThread {
            if(isDestroyed || isFinishing)return@runOnUiThread
            role=r
            if(r==AdminAccess.Role.NONE){
                status.text="אין הרשאת מנהל למשתמש הנוכחי"
                tools.visibility=View.GONE;adminsBox.removeAllViews()
                return@runOnUiThread
            }
            status.text=if(r==AdminAccess.Role.SUPERADMIN)"מנהל ראשי" else "מנהל"
            tools.visibility=View.VISIBLE
            addButton.visibility=if(r==AdminAccess.Role.SUPERADMIN)View.VISIBLE else View.GONE
            refreshAdmins()
        }}
    }

"""
    s=s[:start]+replacement+s[end:]
    s=once(s,'UiKit.button(this,"הסר הרשאת מנהל"){confirmRemove(entry.uid)},LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,dp(46))','UiKit.adminButton(this,"הסר הרשאת מנהל"){confirmRemove(entry.uid)},LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.WRAP_CONTENT)')
    return s
edit("AdminActivity.kt",hub)

edit("UiKit.kt",lambda s:once(s,"    fun rounded(color:", """    /** Compact admin buttons: preserve the complete label and system font scaling.
     * Admin containers use WRAP_CONTENT; ordinary player buttons are unchanged. */
    fun adminButton(context:Context,text:String,primary:Boolean=false,danger:Boolean=false,action:()->Unit):MaterialButton =
        button(context,text,primary,danger,action).apply {
            setSingleLine(false)
            maxLines=Int.MAX_VALUE
            ellipsize=null
            textSize=14f
            minHeight=dp(context,48);minimumHeight=dp(context,48)
            gravity=android.view.Gravity.CENTER
            setPadding(dp(context,8),dp(context,5),dp(context,8),dp(context,5))
        }

    fun rounded(color:"""))

def hafuch(s):
    s=once(s,"        if(!BuildConfig.HIGI_DRY_BUILD) { finish(); return }\n","")
    s=once(s,"allowed=role!=AdminAccess.Role.NONE && BuildConfig.HIGI_DRY_BUILD","allowed=role!=AdminAccess.Role.NONE")
    s=once(s,"נדרשת הרשאת מנהל בגרסת DRY","נדרשת הרשאת מנהל")
    s=s.replace("UiKit.button(","UiKit.adminButton(")
    s=re.sub(r"(root\.addView\((?:runButton|exportButton|retryButton|stopButton),LinearLayout\.LayoutParams\(-1,)dp\(\d+\)",r"\g<1>-2",s)
    s=s.replace("},LinearLayout.LayoutParams(-1,dp(55)))","},LinearLayout.LayoutParams(-1,-2))")
    return s
edit("AdminHafuchAiBatchActivity.kt",hafuch)
def series(s):
    s=once(s,"        if(!BuildConfig.HIGI_DRY_BUILD){finish();return}\n","")
    s=once(s,"if(!allowed || running || !BuildConfig.HIGI_DRY_BUILD)return","if(!allowed || running)return")
    s=once(s,"require(BuildConfig.HIGI_DRY_BUILD && results.isNotEmpty())","require(allowed && results.isNotEmpty())")
    s=s.replace("UiKit.button(","UiKit.adminButton(")
    s=s.replace("LinearLayout.LayoutParams(0,dp(52),","LinearLayout.LayoutParams(0,-2,")
    s=s.replace("},LinearLayout.LayoutParams(-1,dp(54)))","},LinearLayout.LayoutParams(-1,-2))")
    return s
edit("AdminOcrSeriesBatchActivity.kt",series)
# This local ZIP utility is reached only after verified role checks in the admin
# activities (and by offline instrumentation tests). It performs no cloud writes.
edit("AdminOcrBatchExportV206.kt",lambda s:count_replace(s,'        require(BuildConfig.HIGI_DRY_BUILD) {"DRY build required"}\n',"",2))

def recrop(s):
    s=once(s,"    private val executor=Executors.newSingleThreadExecutor()","    private var adminReviewAuthorized=false\n    private val batchReviewMode:Boolean get()=intent.hasExtra(EXTRA_BATCH_TOKEN)\n    private val executor=Executors.newSingleThreadExecutor()")
    s=once(s,"} else loadAndRecrop()","} else {adminReviewAuthorized=true;loadAndRecrop()}")
    s=once(s,"        if(BuildConfig.HIGI_DRY_BUILD){\n            val batchReviewRow","        run {\n            val batchReviewRow")
    s=once(s,'button(if(BuildConfig.HIGI_DRY_BUILD) "שמור דוח" else "העתק דוח"){saveReport()}','button("שמור דוח"){saveReport()}')
    s=once(s,"val remote=BuildConfig.HIGI_DRY_BUILD &&","val remote=adminReviewAuthorized &&")
    s=once(s,"if(BuildConfig.HIGI_DRY_BUILD && intent.hasExtra(EXTRA_BATCH_TOKEN))","if(adminReviewAuthorized && batchReviewMode)")
    s=once(s,'if(!BuildConfig.HIGI_DRY_BUILD || !token.matches','if(!adminReviewAuthorized || !token.matches')
    s=once(s,"refineSharedRows=true,layoutSeriesId=series.id,dekelReview=dekelEvidence","refineSharedRows=true,layoutSeriesId=series.id,dekelReview=dekelEvidence,adminDiagnosticReview=true")
    s=once(s,"val ready=!loading && !saving && !BuildConfig.HIGI_DRY_BUILD &&","val ready=adminReviewAuthorized && !batchReviewMode && !loading && !saving && !BuildConfig.HIGI_DRY_BUILD &&")
    # Defense in depth: batch exports MUST NOT be able to commit in either channel.
    s=once(s,"    private fun confirmCommit() {","    private fun confirmCommit() {\n        if(!adminReviewAuthorized || batchReviewMode)return")
    s=count_replace(s,"        if(!BuildConfig.HIGI_DRY_BUILD)return","        if(!adminReviewAuthorized)return",2)
    # Keep the original report/file format. Remove only the normal-channel clipboard fallback.
    s=regex_once(s,r'(?ms)^        if\(!BuildConfig\.HIGI_DRY_BUILD\)\{\n            val clipboard=.*?^        \}\n',"        if(!adminReviewAuthorized)return\n")
    s=regex_once(s,r'UiKit\.button\(this,title,action=action\)\.apply\{[^\n]*\}',"UiKit.adminButton(this,title,action=action).apply{textSize=13f}")
    # Auto-size all compact button rows, but preserve the weighted image viewer and lower scroll.
    s=re.sub(r"LinearLayout\.LayoutParams\(0,dp\((?:34|36|38|40|42|44|46|48)\),","LinearLayout.LayoutParams(0,ViewGroup.LayoutParams.WRAP_CONTENT,",s)
    s=re.sub(r"(root\.addView\(viewRow,LinearLayout\.LayoutParams\(-1,)dp\(\d+\)",r"\g<1>ViewGroup.LayoutParams.WRAP_CONTENT",s)
    s=s.replace("LinearLayout.LayoutParams(-1,dp(42)))","LinearLayout.LayoutParams(-1,ViewGroup.LayoutParams.WRAP_CONTENT))")
    s=s.replace("LinearLayout.LayoutParams(dp(110),dp(36))","LinearLayout.LayoutParams(dp(110),ViewGroup.LayoutParams.WRAP_CONTENT)")
    return s
edit("AdminOcrRecropActivity.kt",recrop)
# The other main admin diagnostic screen also used fixed-height text buttons.
def source_diagnostics(s):
    s=s.replace("UiKit.button(","UiKit.adminButton(")
    s=once(s,"private fun buttonParams() = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,dp(46))","private fun buttonParams() = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.WRAP_CONTENT)")
    return s
edit("SourceDiagnosticsActivity.kt",source_diagnostics)
# Admin review mode is explicit. The default production path is unchanged.
def crop_pass(s):
    s=once(s,"        dekelReview:DekelReviewEvidence?=null\n    ):Result {","        dekelReview:DekelReviewEvidence?=null,\n        adminDiagnosticReview:Boolean=false\n    ):Result {")
    s=once(s,"HigiLocalOcrCropEngine.locate(context,source,crossword,gridPoints,refineSharedRows,layoutSeriesId,dekelReview)","HigiLocalOcrCropEngine.locate(context,source,crossword,gridPoints,refineSharedRows,layoutSeriesId,dekelReview,adminDiagnosticReview)")
    s=once(s,"!verdict.usable && BuildConfig.HIGI_DRY_BUILD &&","!verdict.usable && (BuildConfig.HIGI_DRY_BUILD || adminDiagnosticReview) &&")
    s=once(s,"(key !in verified || (BuildConfig.HIGI_DRY_BUILD &&","(key !in verified || ((BuildConfig.HIGI_DRY_BUILD || adminDiagnosticReview) &&")
    s=once(s,"(BuildConfig.HIGI_DRY_BUILD || dekelReview?.usable(source,crossword,gridPoints)==true)","(BuildConfig.HIGI_DRY_BUILD || adminDiagnosticReview || dekelReview?.usable(source,crossword,gridPoints)==true)")
    return s
edit("LocalOcrCropPass.kt",crop_pass)
def engine(s):
    s=once(s,"dekelReview:DekelReviewEvidence?=null):Outcome {","dekelReview:DekelReviewEvidence?=null,adminDiagnosticReview:Boolean=false):Outcome {")
    return count_replace(s,"(BuildConfig.HIGI_DRY_BUILD || dekelReview?.usable(source,crossword,gridPoints)==true)","(BuildConfig.HIGI_DRY_BUILD || adminDiagnosticReview || dekelReview?.usable(source,crossword,gridPoints)==true)",2)
edit("HigiLocalOcrCropEngine.kt",engine)

def library(s):
    s=once(s,"val filterPermitted=BuildConfig.HIGI_DRY_BUILD && allowed","val filterPermitted=allowed")
    s=once(s,"if(BuildConfig.HIGI_DRY_BUILD && adminEnabled)","if(adminEnabled)")
    s=once(s,"        if(BuildConfig.HIGI_DRY_BUILD){\n            adminFilterRow","        run {\n            adminFilterRow")
    return s
edit("PuzzleLibraryDialog.kt",library)
def main(s):
    s=once(s,"if(BuildConfig.HIGI_DRY_BUILD && result.resultCode==RESULT_OK &&","if(result.resultCode==RESULT_OK &&")
    s=once(s,"if(BuildConfig.HIGI_DRY_BUILD)adminLibrarySeriesFilterId=","adminLibrarySeriesFilterId=")
    s=once(s,"                if(BuildConfig.HIGI_DRY_BUILD)\n                    adminLibrarySeriesFilterId=","                adminLibrarySeriesFilterId=")
    s=once(s,'        if(BuildConfig.HIGI_DRY_BUILD)\n            outState.putString("adminLibrarySeriesFilterId",adminLibrarySeriesFilterId)','        outState.putString("adminLibrarySeriesFilterId",adminLibrarySeriesFilterId)')
    return s
edit("MainActivity.kt",main)
edit("RecentCrosswordsActivity.kt",lambda s:count_replace(s,"if(BuildConfig.HIGI_DRY_BUILD && savedAdminId.isNotBlank() && savedAdminAction==9)","if(savedAdminId.isNotBlank() && savedAdminAction==9)",2))

# Version, never deploy staged Firebase metadata.
build=root/"app/build.gradle.kts"
s=build.read_text(encoding="utf-8")
s=regex_once(s,r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)369[ \t]*$',r'\g<1>370')
s=regex_once(s,r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.219"[ \t]*$',r'\g<1>"0.15.220"')
build.write_text(s,encoding="utf-8",newline="\n")
subprocess.run([sys.executable,str(root/"tools/sync-release-version.py"),"--write"],check=True)
subprocess.run([sys.executable,str(root/"tools/sync-release-version.py"),"--check"],check=True)

# Static regression gate; no production decode or canonical transaction edits.
for name in ("AdminActivity.kt","AdminHafuchAiBatchActivity.kt","AdminOcrSeriesBatchActivity.kt","AdminOcrBatchExportV206.kt","PuzzleLibraryDialog.kt"):
    assert "BuildConfig.HIGI_DRY_BUILD" not in (kt/name).read_text(encoding="utf-8"),name
review=(kt/"AdminOcrRecropActivity.kt").read_text(encoding="utf-8")
assert "if(!adminReviewAuthorized || batchReviewMode)return" in review
assert "val ready=adminReviewAuthorized && !batchReviewMode && !loading && !saving && !BuildConfig.HIGI_DRY_BUILD &&" in review
assert "if(BuildConfig.HIGI_DRY_BUILD){toast(" in review
assert "adminDiagnosticReview=true" in review
assert "loadRole" in (kt/"AdminOcrSeriesBatchActivity.kt").read_text(encoding="utf-8")
assert "loadRole" in (kt/"AdminHafuchAiBatchActivity.kt").read_text(encoding="utf-8")
print("PASS v220 scoped source checks; Canonical/Firebase policies untouched; both channel builds still required")
