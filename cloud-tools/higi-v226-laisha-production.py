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
        if(isProven(source,ordinary,key))return ordinary
        val recovered=runCatching{GridDetector.locate(source,template())}.getOrNull()
        if(isProven(source,recovered,key)){
            DebugLog.i("LAISHA_GRID_V226","physical-template-fallback verified")
            return recovered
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
