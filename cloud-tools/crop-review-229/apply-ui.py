#!/usr/bin/env python3
"""Scoped normal UI changes; preserve original OCR, canonical writer and existing actions."""
from pathlib import Path
import hashlib,re,shutil,sys
root=Path(sys.argv[1])
here=Path(__file__).resolve().parent
pkg=root/'app/src/main/java/com/example/hebrewcrossword'
testpkg=root/'app/src/test/java/com/example/hebrewcrossword'
activity=pkg/'AdminOcrRecropActivity.kt'
viewer=pkg/'AdminOcrSelectedCropView.kt'
for p,sha in [(activity,'b60fed59021cf1518e5dc5fa493bf0eeaf84a6871aa6ba9e254ebfc16e6e0a30'),
              (viewer,'7ae1fc086ff8672cf10252f9aca387e2a9de3d4990f43520e83a35cdf14c5e41')]:
    assert hashlib.sha256(p.read_bytes()).hexdigest()==sha,'SOURCE_DRIFT_'+p.name
def once(s,a,b,label):
    assert s.count(a)==1,'ANCHOR_'+label
    return s.replace(a,b,1)
def span(s,a,b,replacement):
    start=s.index(a);end=s.index(b,start)
    assert start<end
    return s[:start]+replacement+s[end:]

s=activity.read_text(encoding='utf-8')
s=once(s,'private lateinit var approveButton:Button','private lateinit var approveButton:Button\n    private lateinit var approveAllButton:Button','APPROVAL_FIELD')
s=once(s,'text="בדיקת חיתוכי OCR מחדש"','text="בדיקת חיתוכי OCR"','TITLE')
# Retain status row and original details; move diagnostics into a single menu.
s=span(s,'        val diagnosticsButton=button("אבחון ▾") {','        root.addView(diagnosticRow)',
'''        val diagnosticsButton=compactButton("עוד"){showCompactReviewMenu()}
        diagnosticRow.addView(diagnosticsButton,LinearLayout.LayoutParams(dp(64),dp(44)))
''')
s=span(s,'        val zoom=LinearLayout(this).apply {','        val viewer=FrameLayout(this)',
'''        val viewRow=LinearLayout(this).apply { layoutDirection=View.LAYOUT_DIRECTION_RTL }
        viewRow.addView(compactButton("חיתוך"){showSource(false);selectedCrop.fitReadable()},
            LinearLayout.LayoutParams(0,dp(46),1f))
        viewRow.addView(compactButton("מקור"){showSource(true)},
            LinearLayout.LayoutParams(0,dp(46),1f))
        viewButton=compactButton("השווה"){
            candidateMode=!candidateMode
            renderSelection()
        }
        viewRow.addView(viewButton,LinearLayout.LayoutParams(0,dp(46),1f))
        // Keep the existing enabled-state and raw OCR action, accessible from the menu.
        rawOcrButton=button("טקסט OCR"){showRawOcr()}
        root.addView(viewRow,LinearLayout.LayoutParams(-1,ViewGroup.LayoutParams.WRAP_CONTENT))

''')
# Remove only the scrolling wrapper for lower actions; preserve the details TextView
# and its full-details dialog listener. The primary action strip is now fixed.
s=span(s,'        val lowerScroll=ScrollView(this).apply {','        details=TextView(this).apply {','')
s=span(s,'        lowerPanel.addView(details,','        setContentView(root)',
'''        details.maxLines=1
        details.ellipsize=android.text.TextUtils.TruncateAt.END
        root.addView(details,LinearLayout.LayoutParams(-1,dp(24)))
        val approvalRow=LinearLayout(this).apply{layoutDirection=View.LAYOUT_DIRECTION_RTL}
        approvalRow.addView(compactButton("ערוך"){showCompactEditMenu()},
            LinearLayout.LayoutParams(0,dp(48),1f))
        approveButton=compactButton("אשר"){toggleApproval()}
        approvalRow.addView(approveButton,LinearLayout.LayoutParams(0,dp(48),1f))
        approveAllButton=compactButton("אשר הכל"){confirmApproveMissing()}
        approvalRow.addView(approveAllButton,LinearLayout.LayoutParams(0,dp(48),1f))
        root.addView(approvalRow,LinearLayout.LayoutParams(-1,dp(48)))
        saveButton=compactButton("העלה לקנוני"){confirmCommit()}
        root.addView(saveButton,LinearLayout.LayoutParams(-1,dp(48)))
''')
s=once(s,'viewButton.text=if(candidateMode)"השווה לקיים" else "חזור למוצע"','viewButton.text=if(candidateMode)"השווה" else "מוצע"','COMPARE_LABEL')
s=once(s,'selectedCrop.setData(original,geometry)','selectedCrop.setReferenceGeometry(original,candidates.values.ifEmpty{existing.values})\n        selectedCrop.setData(original,geometry)','GLOBAL_SCALE_REFERENCE')
s=once(s,'saveButton.text=if(BuildConfig.HIGI_DRY_BUILD)"DRY: אין שמירה" else "שמור מאושרים"','saveButton.text=if(BuildConfig.HIGI_DRY_BUILD)"DRY: אין שמירה" else "העלה לקנוני ("+approved.size+")"','SAVE_LABEL')
s=once(s,'approveButton.text=if(key in approved)"בטל סימון" else "סמן לאישור"','approveButton.text=if(key in approved)"בטל אישור" else "אשר"\n        approveAllButton.isEnabled=!loading && !saving && candidateMode && missingBulkKeys().isNotEmpty()','APPROVE_LABEL')
# Keep all old controls accessible. Bulk approval is limited to *absent* trusted
# candidates. Existing individual explicit correction remains available.
helpers='''
    private fun compactButton(title:String,action:()->Unit):Button=
        button(title,action).apply {
            isAllCaps=false
            setSingleLine(true)
            minWidth=0; minimumWidth=0
            setPadding(dp(4),0,dp(4),0)
            if(android.os.Build.VERSION.SDK_INT>=26)
                setAutoSizeTextTypeUniformWithConfiguration(10,14,1,android.util.TypedValue.COMPLEX_UNIT_SP)
            else textSize=12f
        }

    private fun showCompactReviewMenu(){
        val options=arrayOf("פרטי אבחון","טקסט OCR","העתק את כל פלט ה-OCR",
            "כל החיתוכים על התמונה","שמור ZIP חיתוכים","שמור דוח",
            "התאם לרוחב","אפס גודל","הגדל","הקטן","ביטול")
        AlertDialog.Builder(this).setTitle("פעולות נוספות").setItems(options){_,i->
            when(i){
                0 -> AlertDialog.Builder(this).setTitle("אבחון")
                    .setMessage(status.text).setPositiveButton("סגור",null).show()
                1 -> if(rawOcrButton.isEnabled)showRawOcr()
                2 -> copyAllRawOcr()
                3 -> showAllCropsV206()
                4 -> saveCropsZipV206()
                5 -> saveReport()
                6 -> {showSource(false);selectedCrop.fitWidth()}
                7 -> if(sourceMode)preview.fitImage() else selectedCrop.fitReadable()
                8 -> if(sourceMode)preview.zoomBy(1.22f) else selectedCrop.zoomBy(1.22f)
                9 -> if(sourceMode)preview.zoomBy(.82f) else selectedCrop.zoomBy(.82f)
                10 -> finish()
            }
        }.setNegativeButton("סגור",null).show()
    }

    private fun showCompactEditMenu(){
        if(loading||saving||selectedKey()==null)return
        AlertDialog.Builder(this).setTitle("עריכת חיתוך")
            .setItems(arrayOf("ערוך מקטע","הוסף מקטע","הסר מקטע")){_,i->
                when(i){0->editExistingPiece();1->editPiece(-1);2->removePiece()}
            }.setNegativeButton("סגור",null).show()
    }

    private fun missingBulkKeys():List<ClueEditorModel.Key>{
        val image=original?:return emptyList()
        val base=baseline
        val occupied=base?.let{it.clueRegions.keys+it.clueRegionLines.keys+
            it.clueRegionEvidence.keys+it.clueRegionEditRevisions.keys+it.approvedClueKeys}.orEmpty()
        return keys.filter{k->
            val g=candidates[k]
            k !in occupied && k !in existing && k !in approved &&
                g!=null && g.evidence==ClueGeometryEvidence.LOCAL_OCR_ANCHORED &&
                k !in previewOnly && k !in geometryNeedsReview &&
                !hasV201FinalGeometryBlock(k) &&
                AdminOcrRecropPolicy.valid(g,image.width,image.height,gridPoints)
        }
    }

    private fun confirmApproveMissing(){
        if(loading||saving||!candidateMode)return
        val eligible=missingBulkKeys()
        if(eligible.isEmpty()){toast("אין חיתוכים חסרים כשירים לאישור");return}
        AlertDialog.Builder(this).setTitle("אישור כל החיתוכים החסרים")
            .setMessage("יש לבדוק חזותית את "+eligible.size+" החיתוכים לפני האישור. חיתוכים קיימים ומקרים הדורשים תיקון לא ייכללו.")
            .setNegativeButton("ביטול",null)
            .setPositiveButton("בדקתי, אשר"){_,_->
                if(!loading&&!saving&&candidateMode){
                    approved.addAll(missingBulkKeys().filter{it in eligible})
                    renderSelection()
                }
            }.show()
    }

'''
s=once(s,'    private fun confirmCommit() {',helpers+'    private fun confirmCommit() {','HELPERS')
assert 'cloud.publishAdminReviewedOcrCrops(base,base.gridSignature,sourceUrl,chosen)' in s
assert 'root.addView(lowerScroll' not in s and 'lowerPanel.addView' not in s
assert s.count('root.addView(saveButton')==1

v=viewer.read_text(encoding='utf-8')
v=once(v,'private var fitToWidth=true','private var fitToWidth=false\n    private var referenceHeightPx:Float?=null','DEFAULT_UNIFORM')
v=once(v,'    fun setData(bitmap:Bitmap?,geometry:ClueGeometry?) {\n        source=bitmap','''    fun setReferenceGeometry(bitmap:Bitmap?,geometries:Collection<ClueGeometry>){
        val h=bitmap?.height?.toFloat()
        referenceHeightPx=if(h==null)null else AdminCropReviewScaleV229.referenceHeight(
            geometries.flatMap{g->g.lines.ifEmpty{listOf(g.union)}}
                .map{(it.bottom-it.top)*h})
    }
    fun setData(bitmap:Bitmap?,geometry:ClueGeometry?) {
        val sameSource=source===bitmap && bitmap!=null
        source=bitmap''','REFERENCE')
v=once(v,'        fitImage()\n    }\n    fun fitImage()=fitWidth()','''        if(sameSource){panX=0f;panY=0f;invalidate()}else fitReadable()
    }
    fun fitImage()=fitReadable()''','PRESERVE_ZOOM')
v=once(v,'val scale=(if(fitToWidth)fit else max(fit,readable))*zoom',
       'val scale=AdminCropReviewScaleV229.baseScale(fit,referenceHeightPx?:medianHeight,dp(30f),fitToWidth)*zoom','UNIFORM_SCALE')
# Remove obsolete per-clue readable scaling; leave all drawing and touch handling unchanged.
v=once(v,'        val readable=(dp(38f)/medianHeight).coerceAtMost(8f)\n','','OBSOLETE_SCALE')
assert 'MotionEvent.ACTION_POINTER_DOWN' in v and 'onHorizontalSwipe?.invoke' in v
activity.write_text(s,encoding='utf-8',newline='\n')
viewer.write_text(v,encoding='utf-8',newline='\n')
for filename,destination in [('AdminCropReviewScaleV229.kt',pkg),('AdminCropReviewScaleV229Test.kt',testpkg)]:
    assert not (destination/filename).exists()
    shutil.copyfile(here/filename,destination/filename)
print('QA_CROP_UI_V229_PATCH_APPLIED')
print('QA_FIXED_ACTION_STRIP_WITH_DIAGNOSTICS_MENU')
print('QA_UNIFORM_SOURCE_REFERENCE_SCALE_AND_PERSISTENT_ZOOM')
print('QA_BULK_APPROVAL_MISSING_ONLY_EXISTING_COMMIT_UNCHANGED')
