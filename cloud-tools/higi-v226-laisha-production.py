"""v226: promote the phone-reviewed Laisha printed-marker algorithm only after complete physical proof."""
from pathlib import Path
import sys,re
root=Path(sys.argv[1])
kt=root/'app/src/main/java/com/example/hebrewcrossword'
def once(s,a,b):
    assert s.count(a)==1,('v225 anchor mismatch',a,s.count(a))
    return s.replace(a,b,1)
def edit(name,fn):
    p=kt/name
    s=p.read_text(encoding='utf-8')
    n=fn(s)
    assert n!=s,name
    p.write_text(n,encoding='utf-8',newline='\n')
def adapter(s):
    s=once(s,'/** Admin review only: never return trusted geometry or write to storage. */','/** Exact Laisha grid and printed-marker proof. No AI, network or persistence. */')
    s=once(s,'    fun run(source:Bitmap,crossword:Crossword,points:List<PointF>,key:String):LocalOcrCropPass.Result? {\n        if(!BuildConfig.HIGI_DRY_BUILD || !matchesKey(key))return null', '''    private data class Pixels(val gray:ByteArray,val w:Int,val h:Int)
    private fun pixels(source:Bitmap):Pixels? {
        val w=1000
        val h=(source.height.toDouble()*w/source.width).roundToInt()
        if(h !in 1200..2400)return null
        val scaled=if(source.width==w && source.height==h)source else Bitmap.createScaledBitmap(source,w,h,true)
        val gray=try {
            val argb=IntArray(w*h)
            scaled.getPixels(argb,0,w,0,0,w,h)
            ByteArray(argb.size){i->
                val p=argb[i]
                ((299*(p shr 16 and 255)+587*(p shr 8 and 255)+114*(p and 255)+500)/1000).toByte()
            }
        } finally { if(scaled!==source)scaled.recycle() }
        return Pixels(gray,w,h)
    }
    private fun rect(source:Bitmap,p:Pixels,b:BoxF)=LaishaPrintedCropsV225.Rect(
        (b.left*p.w/source.width).toInt(),(b.top*p.h/source.height).toInt(),
        (b.right*p.w/source.width).toInt(),(b.bottom*p.h/source.height).toInt())

    fun isProven(source:Bitmap,located:GridDetector.LocatedResult?,key:String):Boolean {
        if(!matchesKey(key) || located==null || !matchesGrid(located.result.crossword))return false
        val p=pixels(source)?:return false
        return LaishaPrintedCropsV225.verifyMask(p.gray,p.w,p.h,rect(source,p,located.bounds))
    }

    /** Ordinary detection first. Template recovery must prove all cells on the actual source.
     * If neither candidate is proved, keep the ordinary result, never manufacture a grid. */
    fun locateForSource(source:Bitmap,key:String,ordinary:GridDetector.LocatedResult?):GridDetector.LocatedResult? {
        if(!matchesKey(key))return ordinary
        if(isProven(source,ordinary,key))return ordinary?.copy(variant="template-laisha-ordinary-verified")
        val recovered=runCatching{GridDetector.locate(source,template())}.getOrNull()
        if(isProven(source,recovered,key)){
            DebugLog.i("LAISHA_GRID_V226","physical-template-fallback verified")
            return recovered?.copy(variant="template-laisha-fallback-verified")
        }
        DebugLog.w("LAISHA_GRID_V226","template not proven; ordinary grid retained")
        return ordinary
    }

    fun run(source:Bitmap,crossword:Crossword,points:List<PointF>,key:String,reviewOnly:Boolean=true):LocalOcrCropPass.Result? {
        if(!matchesKey(key))return null''')
    s=once(s,'        val grid=saved?.takeIf{LaishaPrintedCropsV225.verifyMask(gray,w,h,it)}', '''        if(!reviewOnly && (saved==null || !LaishaPrintedCropsV225.verifyMask(gray,w,h,saved)))
            return rejected("Laisha v226: imported grid bounds not physically proved")
        val grid=saved?.takeIf{LaishaPrintedCropsV225.verifyMask(gray,w,h,it)}''')
    s=once(s,'            // UNVERIFIED is deliberate. The DRY preview cannot be published.\n            preview[k]=ClueGeometry(union=union,lines=parts,evidence=ClueGeometryEvidence.UNVERIFIED)', '''            val geometry=ClueGeometry(union=union,lines=parts,evidence=
                if(reviewOnly)ClueGeometryEvidence.UNVERIFIED else ClueGeometryEvidence.LOCAL_OCR_ANCHORED)
            if(!reviewOnly && (!ClueRegionValidation.validateGeometryNormalized(geometry,source.width,source.height,points).usable ||
                !ClueGeometryEvidencePolicy.canPublish(geometry)))
                return rejected("Laisha v226: physical segment validation failed")
            preview[k]=geometry''')
    s=once(s,'        return LocalOcrCropPass.Result(trusted=emptyMap(),review=reasons,', '''        if(!reviewOnly){
            DebugLog.i("LOCAL_OCR_LAISHA_V226","physical marker proof accepted 24/24")
            return LocalOcrCropPass.Result(trusted=preview,review=emptyMap(),
                wrapped=preview.filterValues{it.lines.size>1}.keys,ocrLineCount=outcome.lineCount,
                elapsedMs=SystemClock.elapsedRealtime()-began,attempted=true,
                geometryNoDetectedConflict=preview.keys)
        }
        return LocalOcrCropPass.Result(trusted=emptyMap(),review=reasons,''')
    return s
edit('LaishaReviewV225.kt',adapter)
def crop(s):
    return once(s,'        if(DekelReviewIdentity.seriesForTitle(title)==null)return run(context,source,crossword,gridPoints,stage)', '''        if(LaishaReviewV225.matchesKey(issueKey)){
            stage("OCR: Laisha printed marker proof")
            return LaishaReviewV225.run(source,crossword,gridPoints,issueKey,reviewOnly=false)
                ?: error("Laisha exact identity unexpectedly rejected")
        }
        if(DekelReviewIdentity.seriesForTitle(title)==null)return run(context,source,crossword,gridPoints,stage)''')
edit('LocalOcrCropPass.kt',crop)
def recrop(s):
    s=once(s,'if(BuildConfig.HIGI_DRY_BUILD && LaishaReviewV225.matchesKey(key))','if(LaishaReviewV225.matchesKey(key))') if s.count('if(BuildConfig.HIGI_DRY_BUILD && LaishaReviewV225.matchesKey(key))')==1 else s.replace('if(BuildConfig.HIGI_DRY_BUILD && LaishaReviewV225.matchesKey(key))','if(LaishaReviewV225.matchesKey(key))')
    assert s.count('if(LaishaReviewV225.matchesKey(key))')==2
    return s
edit('AdminOcrRecropActivity.kt',recrop)
print('v226 exact-series production crop and physical grid fallback adapter staged')

def main(s):
    s=once(s,'        val normalLocated=GridDetector.locate(original, knownLayout)', '''        val normalLocated=LaishaReviewV225.locateForSource(original,pendingCanonicalIssueKey.orEmpty(),
            GridDetector.locate(original, knownLayout))''')
    s=once(s,'        val reference=WeeklyImageSelector.gridReference(candidates)', '''        val ordinaryReference=WeeklyImageSelector.gridReference(candidates)
        val laishaKey=pendingCanonicalIssueKey.orEmpty()
        val laishaReference=if(LaishaReviewV225.matchesKey(laishaKey))
            (listOf(ordinaryReference)+candidates.filter{it!==ordinaryReference}).firstNotNullOfOrNull{c->
                val located=LaishaReviewV225.locateForSource(c.bitmap,laishaKey,c.located)
                if(LaishaReviewV225.isProven(c.bitmap,located,laishaKey))c to located!! else null
            } else null
        val reference=laishaReference?.first ?: ordinaryReference''')
    s=once(s,'        val referenceLocated=(if(hafuchLayout!=null)', '        val referenceLocated=laishaReference?.second ?: (if(hafuchLayout!=null)')
    s=once(s,'        val referenceRefined=if(hafuchProven || dekelProven) null else {','''        val laishaProven=LaishaReviewV225.isProven(reference.bitmap,referenceLocated,laishaKey)
        val referenceRefined=if(hafuchProven || dekelProven || laishaProven) null else {''')
    s=once(s,'        val referenceDecision=if(hafuchProven)','''        val referenceDecision=if(laishaProven)
            GridRefinement.Choice(referenceLocated.result.crossword,"full-page","laisha-pixel-proven-template-preserved")
        else if(hafuchProven)''')
    s=once(s,'        val selectedLocated=(if(hafuchProven || dekelProven)','''        val selectedLaisha=if(laishaProven)
            LaishaReviewV225.locateForSource(selected.bitmap,laishaKey,selected.located)
                ?.takeIf{LaishaReviewV225.isProven(selected.bitmap,it,laishaKey)} else null
        val selectedLocated=selectedLaisha ?: (if(hafuchProven || dekelProven)''')
    s=once(s,'        if(DekelReviewIdentity.seriesForTitle(prepared.title)!=null){\n            val protected=cached.approvedClueKeys','''        if(DekelReviewIdentity.seriesForTitle(prepared.title)!=null || LaishaReviewV225.matchesKey(issue)){
            val protected=cached.approvedClueKeys''')
    s=once(s,'            if(DekelReviewIdentity.seriesForTitle(prepared.title)!=null)putAll(oldTrusted)','''            if(DekelReviewIdentity.seriesForTitle(prepared.title)!=null ||
                LaishaReviewV225.matchesKey(pendingCanonicalIssueKey.orEmpty()))putAll(oldTrusted)''')
    s=once(s,'        val millis=local.elapsedMs\n        val count=local.ocrLineCount','''        if(prepared.forcedRedecode && LaishaReviewV225.matchesKey(pendingCanonicalIssueKey.orEmpty()) &&
            (expected.size!=24 || current.keys!=expected || !approved.keys.containsAll(expected)))
            throw IllegalStateException("Laisha: complete 24-clue physical proof required; existing canonical unchanged")
        val millis=local.elapsedMs
        val count=local.ocrLineCount''')
    s=once(s,'''                    val replaceDekelAutomatic=DekelReviewIdentity.resolve(record.title,cached.issueKey)!=null &&
                        regionKeys.size==16 && cached.trustedClueRegionLines().keys.containsAll(regionKeys)''','''                    val replaceDekelAutomatic=((DekelReviewIdentity.resolve(record.title,cached.issueKey)!=null && regionKeys.size==16) ||
                        (LaishaReviewV225.matchesKey(cached.issueKey) && regionKeys.size==24)) &&
                        cached.trustedClueRegionLines().keys.containsAll(regionKeys)''')
    return s
edit('MainActivity.kt',main)
def runner(s):
    s=once(s,'            val normalLocated=GridDetector.locate(bitmap,hafuchLayout)','''            val normalLocated=LaishaReviewV225.locateForSource(bitmap,sourceKey.orEmpty(),
                GridDetector.locate(bitmap,hafuchLayout))''')
    s=once(s,'            val refined=try{if(templateProven || dekelProven)null else GridDetector.detect(corrected)}','''            val laishaProven=LaishaReviewV225.isProven(bitmap,located,sourceKey.orEmpty())
            val refined=try{if(templateProven || dekelProven || laishaProven)null else GridDetector.detect(corrected)}''')
    s=once(s,'            val decision=if(templateProven)','''            val decision=if(laishaProven)
                GridRefinement.Choice(located.result.crossword,"full-page","laisha-pixel-proven-template-preserved")
                else if(templateProven)''')
    s=once(s,'            val exactDekel=DekelReviewIdentity.seriesForTitle(dekelTitle)!=null','''            val exactLaisha=LaishaReviewV225.matchesKey(sourceKey.orEmpty())
            if(exactLaisha && (expected.size!=24 || !safeGeometry.keys.containsAll(expected)))
                return Outcome(false,"Laisha: complete 24-clue physical proof required; existing puzzle unchanged",
                    recognized.providerUsed,recognized.modelUsed,false)
            val exactDekel=DekelReviewIdentity.seriesForTitle(dekelTitle)!=null''')
    s=once(s,'            if(exactDekel && cached!=null && cached.clueRegionSchema==CanonicalPuzzleCloud.CLUE_REGION_SCHEMA &&','            if((exactDekel || exactLaisha) && cached!=null && cached.clueRegionSchema==CanonicalPuzzleCloud.CLUE_REGION_SCHEMA &&')
    return s
edit('AdminLibraryRedecodeRunner.kt',runner)
# Offline instrumentation exercises the real grid detector with the ordinary
# result deliberately absent or wrong, and rejects a conflicting physical mask.
p=root/'app/src/androidTest/java/com/example/hebrewcrossword/LaishaGridFallbackAndroidV226Test.kt'
p.parent.mkdir(parents=True,exist_ok=True)
p.write_text(r'''package com.example.hebrewcrossword

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class LaishaGridFallbackAndroidV226Test {
    @Test fun forcedFallbackAndExactScope() {
        val key="LAISHA_DEKEL:20261130"
        val source=Bitmap.createBitmap(1000,1728,Bitmap.Config.ARGB_8888)
        try {
            source.eraseColor(Color.WHITE)
            val canvas=Canvas(source)
            val ink=Paint().apply{color=Color.BLACK;strokeWidth=3f;isAntiAlias=false}
            for(r in 0..10)for(c in 0..10)if(LaishaPrintedCropsV225.mask[r][c]=='#')
                canvas.drawRect(60f+c*80,100f+r*80,60f+(c+1)*80,100f+(r+1)*80,ink)
            for(i in 0..11){
                canvas.drawLine(60f+i*80,100f,60f+i*80,980f,ink)
                canvas.drawLine(60f,100f+i*80,940f,100f+i*80,ink)
            }
            val recovered=LaishaReviewV225.locateForSource(source,key,null)
            assertNotNull("Forced missing ordinary grid",recovered)
            assertTrue(LaishaReviewV225.isProven(source,recovered,key))
            assertTrue(recovered!!.variant.startsWith("template-laisha-fallback"))
            val wrong=LaishaReviewV225.template().also{it.cell(0,0).blocked=true;it.assignNumbers()}
            val wrongLocated=GridDetector.LocatedResult(GridDetector.Result(wrong,1f),recovered.bounds,"test-wrong")
            val repaired=LaishaReviewV225.locateForSource(source,key,wrongLocated)
            assertTrue(LaishaReviewV225.isProven(source,repaired,key))
            assertSame(wrongLocated,LaishaReviewV225.locateForSource(source,"YEDIOTH_MONDAY_DEKEL:20261130",wrongLocated))
            canvas.drawRect(60f,100f,140f,180f,ink)
            assertFalse(LaishaReviewV225.isProven(source,recovered,key))
            assertFalse(LaishaReviewV225.isProven(source,LaishaReviewV225.locateForSource(source,key,null),key))
        } finally {source.recycle()}
    }
}
''',encoding='utf-8',newline='\n')
p=root/'app/build.gradle.kts'
s=p.read_text(encoding='utf-8')
s,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)375[ \t]*$',r'\g<1>376',s);assert n==1
s,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.225"[ \t]*$',r'\g<1>"0.15.226"',s);assert n==1
p.write_text(s,encoding='utf-8',newline='\n')
print("v226 normal candidate source integrated; no release or canonical writes")
