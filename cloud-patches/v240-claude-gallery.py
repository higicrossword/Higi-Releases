from pathlib import Path
import sys
root=Path(sys.argv[1])/'app/src/main/java/com/example/hebrewcrossword'
def edit(name, pairs):
 p=root/(name+'.kt')
 s=p.read_text()
 for a,b in pairs:
  assert s.count(a)==1,a
  s=s.replace(a,b)
 p.write_text(s)
picker="""
    private lateinit var galleryQaButton:MaterialButton
    private fun galleryQaAllowed()=BuildConfig.HIGI_DRY_BUILD && weeklyBatchUiAllowed() &&
        runCatching { com.google.firebase.auth.FirebaseAuth.getInstance().currentUser?.uid ==
            AdminAccess.PRIMARY_SUPERADMIN_UID }.getOrDefault(false)

    private val galleryQaPicker=registerForActivityResult(ActivityResultContracts.GetContent()){ uri ->
        if(uri!=null && galleryQaAllowed() && !adminAiTestRunning){
            val date=java.util.Calendar.getInstance()
            android.app.DatePickerDialog(this,{ _,year,month,day ->
                date.set(year,month,day,12,0,0)
                if(galleryQaAllowed()) chooseGalleryQa(uri,date.timeInMillis)
            },date.get(java.util.Calendar.YEAR),date.get(java.util.Calendar.MONTH),
                date.get(java.util.Calendar.DAY_OF_MONTH)).apply {
                setTitle("תאריך התשבץ במעריב")
                show()
            }
        }
    }
    private fun chooseGalleryQa(uri:android.net.Uri,issue:Long){
        val local="qa-local-rosen"
        val item=WeeklyCrosswordsFetcher.Item("מעריב - עודד רוזן",issue,local,local,"גלריה")
        val options=listOf(AdminAiPromptDiagnostic.ModelChoice.CLAUDE_LOW,
            AdminAiPromptDiagnostic.ModelChoice.CLAUDE_MEDIUM)
        val flags=BooleanArray(options.size)
        AlertDialog.Builder(this)
            .setTitle(WeeklyCrosswordsFetcher.displayTitle(item))
            .setMultiChoiceItems(options.map{it.displayName}.toTypedArray(),flags){_,i,v->flags[i]=v}
            .setNegativeButton("ביטול",null)
            .setPositiveButton("שלח לבדיקה ב־Claude"){_,_->
                val chosen=options.filterIndexed{i,_->flags[i]}
                if(chosen.isEmpty()) toastAdmin("לא נבחר מודל. התמונה לא נשלחה")
                else if(galleryQaAllowed()) startAdminAiPromptDiagnostic(item,item,chosen,
                    AdminAiPromptDiagnostic.TestMode.CURRENT_VS_GRID,uri)
            }.show()
    }
"""
edit('RecentCrosswordsActivity',[
 ('    private val adminPhoneImagePicker=',picker+'    private val adminPhoneImagePicker='),
 ('        root.addView(modeRow)','''        root.addView(modeRow)
        galleryQaButton=UiKit.button(this,"בדיקת Claude מהגלריה · מעריב"){
            if(adminAiTestRunning || batchRunning) toastAdmin("בדיקה כבר מתבצעת")
            else if(galleryQaAllowed()) galleryQaPicker.launch("image/*")
        }.apply { visibility=View.GONE; textSize=15f }
        root.addView(galleryQaButton,LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,dp(48)))'''),
 ('        style(adminModeTab,adminMode)','''        style(adminModeTab,adminMode)
        galleryQaButton.visibility=if(galleryQaAllowed()) View.VISIBLE else View.GONE'''),
 ('        mode:AdminAiPromptDiagnostic.TestMode\n    ){','''        mode:AdminAiPromptDiagnostic.TestMode,
        galleryUri:android.net.Uri?=null
    ){
        if(galleryUri!=null && (!galleryQaAllowed() || batchRunning))return'''),
 ('        val record=runCatching{findAdminRecord(raw,effective)}.getOrNull()\n        DebugLog.i(\n            "AI_AB_TEST"', '''        val record=if(galleryUri!=null)null else runCatching{findAdminRecord(raw,effective)}.getOrNull()
        DebugLog.i(
            "AI_AB_TEST"'''),
 ('record?.crossword,models,mode,applicationContext){','record?.crossword,models,mode,applicationContext,galleryUri){')])
edit('AdminAiPromptDiagnostic',[
 ('        localOcrContext:Context?=null,','        localOcrContext:Context?=null,\n        galleryUri:android.net.Uri?=null,'),
 ('''        val loaded=WeeklyImageSelector.loadCandidates(single,cacheDir)
        val candidate=loaded.first()
        val bitmap=candidate.bitmap''','''        val loaded=if(galleryUri==null)WeeklyImageSelector.loadCandidates(single,cacheDir) else emptyList()
        val bitmap=if(galleryUri==null) loaded.first().bitmap else {
            require(BuildConfig.HIGI_DRY_BUILD && galleryUri.scheme=="content" &&
                com.google.firebase.auth.FirebaseAuth.getInstance().currentUser?.uid==AdminAccess.PRIMARY_SUPERADMIN_UID &&
                uniqueModels.all{it.provider==Provider.ANTHROPIC} && mode==TestMode.CURRENT_VS_GRID)
            try { ImageLoader.load(requireNotNull(localOcrContext),galleryUri) }
            catch(e:Exception){ error("לא ניתן לפתוח את התמונה. בחר תמונת תשבץ מלאה עד 32MB") }
        }'''),
 ('            WeeklyImageSelector.recycle(loaded)','            if(galleryUri!=null)bitmap.recycle() else WeeklyImageSelector.recycle(loaded)')])
