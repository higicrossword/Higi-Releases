#!/usr/bin/env python3
"""Scoped follow-up to exact v229 review overlay. No canonical writer or OCR changes."""
from pathlib import Path
import shutil,sys
root=Path(sys.argv[1]); here=Path(__file__).resolve().parent
pkg=root/'app/src/main/java/com/example/hebrewcrossword'
testpkg=root/'app/src/test/java/com/example/hebrewcrossword'
p=pkg/'AdminOcrRecropActivity.kt'
s=p.read_text(encoding='utf-8')
def once(old,new,label):
    global s
    assert s.count(old)==1,'ANCHOR_'+label
    s=s.replace(old,new,1)
once('private val approved=linkedSetOf<ClueEditorModel.Key>()',
     'private val approved=linkedSetOf<ClueEditorModel.Key>()\n    private val bulkApproved=linkedSetOf<ClueEditorModel.Key>()',
     'TRACK_BULK_SELECTION')
once('        if(!::saveButton.isInitialized)return',
     '        if(!::saveButton.isInitialized)return\n        bulkApproved.retainAll(approved)\n        val pending=canonicalPublishKeys()',
     'SYNC_BULK_SELECTION')
once('else "העלה לקנוני ("+approved.size+")"',
     'else "העלה לקנוני ("+pending.size+")"','UPLOAD_COUNT')
once('saveButton.isEnabled=ready && approved.isNotEmpty() &&\n            approved.none{hasV201FinalGeometryBlock(it)}',
     'saveButton.isEnabled=ready && pending.isNotEmpty() &&\n            pending.none{hasV201FinalGeometryBlock(it)}','UPLOAD_ONLY_PENDING')
once('approveAllButton.isEnabled=!loading && !saving && candidateMode && missingBulkKeys().isNotEmpty()',
     'approveAllButton.isEnabled=!loading && !saving && candidateMode && keys.isNotEmpty() && original!=null',
     'EXPLAIN_NO_ELIGIBLE_INSTEAD_OF_DISABLED')
a=s.index('    private fun missingBulkKeys():List<ClueEditorModel.Key>{')
b=s.index('    private fun confirmCommit() {',a)
assert 'k !in occupied && k !in existing' in s[a:b]
s=s[:a]+'''    private fun canonicalOccupiedKeys():Set<ClueEditorModel.Key>{
        return baseline?.let{it.clueRegions.keys+it.clueRegionLines.keys+
            it.clueRegionEvidence.keys+it.clueRegionEditRevisions.keys+it.approvedClueKeys}.orEmpty()
    }

    private fun canonicalPublishKeys():Set<ClueEditorModel.Key> =
        AdminCropBulkApprovalV230.publishKeys(approved,bulkApproved,canonicalOccupiedKeys())

    private fun reviewBulkKeys():Set<ClueEditorModel.Key>{
        val image=original?:return emptySet()
        val eligible=keys.filterTo(linkedSetOf()){k->
            val g=candidates[k]?:return@filterTo false
            AdminCropBulkApprovalV230.canReview(
                trusted=g.evidence==ClueGeometryEvidence.LOCAL_OCR_ANCHORED,
                manuallyEdited=g.evidence==ClueGeometryEvidence.MANUAL,
                valid=AdminOcrRecropPolicy.valid(g,image.width,image.height,gridPoints),
                hardBlocked=hasV201FinalGeometryBlock(k),
                previewOnly=k in previewOnly,
                needsReview=k in geometryNeedsReview,
                uncertain=geometryStates[k]==OcrCandidateBoundaryReviewV165.State.UNCERTAIN)
        }
        return AdminCropBulkApprovalV230.reviewKeys(keys.toList(),approved,eligible)
    }

    private fun confirmApproveMissing(){
        if(loading||saving||!candidateMode)return
        val eligible=reviewBulkKeys()
        if(eligible.isEmpty()){
            val remaining=keys.count{it !in approved}
            toast(if(remaining==0)"כל החיתוכים כבר אושרו" else
                "אין חיתוכים נוספים הכשירים לאישור מרוכז. נותרו "+remaining+" לבדיקה או לתיקון פרטני.")
            return
        }
        val missing=eligible.count{it !in canonicalOccupiedKeys()}
        AlertDialog.Builder(this).setTitle("אישור כל החיתוכים התקינים")
            .setMessage("יש לבדוק חזותית את "+eligible.size+" החיתוכים לפני האישור. "+
                (if(baseline!=null) missing.toString()+" חסרים בקנוני. " else "טרם אומת מצב הקנוני. ")+
                "חיתוכים שכבר קיימים בקנוני לא יידרסו באישור מרוכז. חיתוכים הדורשים תיקון לא ייכללו.")
            .setNegativeButton("ביטול",null)
            .setPositiveButton("בדקתי, אשר"){_,_->
                if(!loading&&!saving&&candidateMode){
                    val selected=reviewBulkKeys().intersect(eligible)
                    bulkApproved.addAll(selected)
                    approved.addAll(selected)
                    renderSelection()
                    toast("אושרו "+approved.size+"/"+keys.size+" חיתוכים. ממתינים להעלאה: "+
                        (if(baseline==null)"טרם אומת הקנוני" else canonicalPublishKeys().size.toString()))
                }
            }.show()
    }

'''+s[b:]
once('        val chosen=approved.mapNotNull{k->candidates[k]?.let{k to it}}.toMap()',
     '        val pending=canonicalPublishKeys()\n        if(pending.isEmpty()){toast("אין חיתוכים חדשים להעלאה לקנוני");return}\n        val chosen=pending.mapNotNull{k->candidates[k]?.let{k to it}}.toMap()',
     'COMMIT_ONLY_PUBLISHABLE')
once('if(chosen.size!=approved.size || chosen.any',
     'if(chosen.size!=pending.size || chosen.any','VALIDATE_PENDING')
# A prior individual approval is deliberately not reclassified by a bulk operation.
# Individual unmarking is reconciled before the next action by refreshButtons.
assert 'cloud.publishAdminReviewedOcrCrops(base,base.gridSignature,sourceUrl,chosen)' in s
assert 'k !in existing && k !in approved' not in s
assert 'bulkApproved.retainAll(approved)' in s
p.write_text(s,encoding='utf-8',newline='\n')
for name,dest in [('AdminCropBulkApprovalV230.kt',pkg),('AdminCropBulkApprovalV230Test.kt',testpkg)]:
    assert not (dest/name).exists()
    shutil.copyfile(here/name,dest/name)
print('QA_V230_BULK_REVIEW_INDEPENDENT_OF_CANONICAL_OCCUPANCY')
print('QA_V230_BULK_UPLOAD_ONLY_MISSING_IN_CANONICAL')
print('QA_V230_EXISTING_INDIVIDUAL_CORRECTION_AND_TRANSACTION_UNCHANGED')
