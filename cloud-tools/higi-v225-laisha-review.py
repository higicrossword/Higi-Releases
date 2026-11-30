"""Apply a DRY-only Laisha review adapter to the reconstructed v224 source."""
import pathlib, sys, re, hashlib
root=pathlib.Path(sys.argv[1])
tools=pathlib.Path(__file__).resolve().parent
kt=root/'app/src/main/java/com/example/hebrewcrossword'
test=root/'app/src/test/java/com/example/hebrewcrossword'
def once(s,old,new):
    assert s.count(old)==1, ('Unexpected v224 source anchor',old)
    return s.replace(old,new,1)
def write(p,s):
    p.write_text(s,encoding='utf-8',newline='\n')
core=(tools/'LaishaPrintedCropsV225.kt.txt').read_text(encoding='utf-8')
raw=core.encode('utf-8')
assert hashlib.sha1(('blob %d\0'%len(raw)).encode()+raw).hexdigest()=='e076f566518dc612e959cdde986a9068e6ffcdca'
adapter=r'''package com.example.hebrewcrossword

import android.graphics.Bitmap
import android.graphics.PointF
import android.os.SystemClock
import kotlin.math.roundToInt

/** Admin review only: never return trusted geometry or write to storage. */
internal object LaishaReviewV225 {
    fun matchesKey(key:String):Boolean =
        CrosswordCatalog.issueKeyFromSourceKey(key)?.matches(Regex("LAISHA_DEKEL:[0-9]{8}"))==true

    fun template():Crossword = Crossword(11,11,
        LaishaPrintedCropsV225.mask.map { row ->
            row.map { Cell(blocked=it=='#') }.toMutableList()
        }.toMutableList()).also { it.assignNumbers() }

    fun matchesGrid(c:Crossword):Boolean =
        c.rows==11 && c.cols==11 &&
        (0..10).all { r -> (0..10).all { col ->
            c.cell(r,col).blocked==(LaishaPrintedCropsV225.mask[r][col]=='#')
        } } &&
        c.startNumbers(Direction.HORIZONTAL)==LaishaPrintedCropsV225.across.toSet() &&
        c.startNumbers(Direction.VERTICAL)==LaishaPrintedCropsV225.down.toSet()

    fun run(source:Bitmap,crossword:Crossword,points:List<PointF>,key:String):LocalOcrCropPass.Result? {
        if(!BuildConfig.HIGI_DRY_BUILD || !matchesKey(key))return null
        val began=SystemClock.elapsedRealtime()
        val expected=Direction.entries.flatMap { dir ->
            crossword.startNumbers(dir).map { ClueEditorModel.Key(it,dir) }
        }.toSet()
        fun rejected(reason:String)=LocalOcrCropPass.Result(
            trusted=emptyMap(),review=expected.associateWith { reason },wrapped=emptySet(),
            ocrLineCount=0,elapsedMs=SystemClock.elapsedRealtime()-began,attempted=true)
        if(!matchesGrid(crossword))return rejected("Laisha v225: grid identity mismatch")
        val w=1000
        val h=(source.height.toDouble()*w/source.width).roundToInt()
        if(h !in 1200..2400)return rejected("Laisha v225: unsupported source proportions")
        val scaled=if(source.width==w && source.height==h)source else Bitmap.createScaledBitmap(source,w,h,true)
        val gray=try {
            val pixels=IntArray(w*h)
            scaled.getPixels(pixels,0,w,0,0,w,h)
            ByteArray(pixels.size){i->
                val p=pixels[i]
                ((299*(p shr 16 and 255)+587*(p shr 8 and 255)+114*(p and 255)+500)/1000).toByte()
            }
        } finally { if(scaled!==source)scaled.recycle() }
        fun rect(b:BoxF)=LaishaPrintedCropsV225.Rect(
            (b.left*w/source.width).toInt(),(b.top*h/source.height).toInt(),
            (b.right*w/source.width).toInt(),(b.bottom*h/source.height).toInt())
        val saved=points.takeIf{it.size==4 && it.all{p->p.x.isFinite()&&p.y.isFinite()}}?.let{
            BoxF(it.minOf{p->p.x},it.minOf{p->p.y},it.maxOf{p->p.x},it.maxOf{p->p.y})
        }?.let(::rect)
        // Stored corners are accepted only after independent source-pixel proof.
        val grid=saved?.takeIf{LaishaPrintedCropsV225.verifyMask(gray,w,h,it)}
            ?: GridDetector.locateMatching(source,template())?.takeIf{matchesGrid(it.result.crossword)}
                ?.bounds?.let(::rect)?.takeIf{LaishaPrintedCropsV225.verifyMask(gray,w,h,it)}
            ?: return rejected("Laisha v225: physical grid proof failed")
        val outcome=LaishaPrintedCropsV225.locate(LaishaPrintedCropsV225.SERIES,gray,w,h,grid)
            ?: return rejected("Laisha v225: incomplete printed marker proof")
        val preview=linkedMapOf<ClueEditorModel.Key,ClueGeometry>()
        val reasons=linkedMapOf<ClueEditorModel.Key,String>()
        for((wire,crop) in outcome.crops){
            val dir=if(wire.startsWith("H"))Direction.HORIZONTAL else Direction.VERTICAL
            val k=ClueEditorModel.Key(wire.drop(1).toInt(),dir)
            if(k !in expected)return rejected("Laisha v225: unexpected clue identity")
            val parts=crop.parts.map{BoxF(it.l.toFloat()/w,it.t.toFloat()/h,it.r.toFloat()/w,it.b.toFloat()/h)}
            val union=BoxF(parts.minOf{it.left},parts.minOf{it.top},parts.maxOf{it.right},parts.maxOf{it.bottom})
            // UNVERIFIED is deliberate. The DRY preview cannot be published.
            preview[k]=ClueGeometry(union=union,lines=parts,evidence=ClueGeometryEvidence.UNVERIFIED)
            reasons[k]="Laisha v225: printed marker review only"
        }
        if(preview.keys!=expected || preview.size!=24)return rejected("Laisha v225: incomplete clue coverage")
        return LocalOcrCropPass.Result(trusted=emptyMap(),review=reasons,
            wrapped=preview.filterValues{it.lines.size>1}.keys,ocrLineCount=outcome.lineCount,
            elapsedMs=SystemClock.elapsedRealtime()-began,attempted=true,
            previewOnly=preview,previewReasons=reasons)
    }
}
'''
tests=r'''package com.example.hebrewcrossword

import org.junit.Assert.*
import org.junit.Test

class LaishaReviewV225Test {
    @Test fun exactIdentityAndGrid() {
        assertTrue(LaishaReviewV225.matchesKey("LAISHA_DEKEL:20261130"))
        assertTrue(LaishaReviewV225.matchesKey("LAISHA_DEKEL:20261130:v:abc"))
        assertFalse(LaishaReviewV225.matchesKey("DEKEL_MONDAY:20261130"))
        assertFalse(LaishaReviewV225.matchesKey("LAISHA_DEKEL_OTHER:20261130"))
        assertFalse(LaishaReviewV225.matchesKey("LAISHA_DEKEL"))
        val grid=LaishaReviewV225.template()
        assertTrue(LaishaReviewV225.matchesGrid(grid))
        assertEquals(37,grid.cells.flatten().count{it.blocked})
        assertEquals(12,grid.startNumbers(Direction.HORIZONTAL).size)
        assertEquals(12,grid.startNumbers(Direction.VERTICAL).size)
        grid.cell(0,0).blocked=true
        assertFalse(LaishaReviewV225.matchesGrid(grid))
    }
    @Test fun physicalMaskAndFailClosed() {
        val w=1000;val h=1728
        val a=ByteArray(w*h){255.toByte()}
        val grid=LaishaPrintedCropsV225.Rect(60,100,940,980)
        for(r in 0..10)for(c in 0..10)if(LaishaPrintedCropsV225.mask[r][c]=='#')
            for(y in 100+r*80 until 100+(r+1)*80)
                for(x in 60+c*80 until 60+(c+1)*80)a[y*w+x]=0
        assertTrue(LaishaPrintedCropsV225.verifyMask(a,w,h,grid))
        assertNull(LaishaPrintedCropsV225.locate("DEKEL_MONDAY",a,w,h,grid))
        assertNull(LaishaPrintedCropsV225.locate("LAISHA_DEKEL",a,w,h,grid))
        for(y in 100 until 180)for(x in 60 until 140)a[y*w+x]=0
        assertFalse(LaishaPrintedCropsV225.verifyMask(a,w,h,grid))
    }
}
'''
p=kt/'AdminOcrRecropActivity.kt'
s=p.read_text(encoding='utf-8')
s=once(s,'val hafuchLayout=HafuchGridTemplate.forSeries(series.id)',
'''val hafuchLayout=if(BuildConfig.HIGI_DRY_BUILD && LaishaReviewV225.matchesKey(key))
                    LaishaReviewV225.template() else HafuchGridTemplate.forSeries(series.id)''')
s=once(s,'''                if(series.id==OcrSeriesProfilesV197.WEEKLY.id && DekelReviewIdentity.seriesForTitle(reviewTitle)!=null)''',
'''                if(BuildConfig.HIGI_DRY_BUILD && LaishaReviewV225.matchesKey(key))
                    LaishaReviewV225.run(bitmap,crossword,corners,key)
                else if(series.id==OcrSeriesProfilesV197.WEEKLY.id && DekelReviewIdentity.seriesForTitle(reviewTitle)!=null)''')
result=(kt/'LocalOcrCropPass.kt').read_text(encoding='utf-8')
assert 'previewOnly:' in result and 'previewReasons:' in result
assert 'HIGI_DRY_BUILD' in s and 'previewOnly' in s
assert not (kt/'LaishaPrintedCropsV225.kt').exists()
assert not (kt/'LaishaReviewV225.kt').exists()
write(kt/'LaishaPrintedCropsV225.kt',core)
write(kt/'LaishaReviewV225.kt',adapter)
test.mkdir(parents=True,exist_ok=True)
write(test/'LaishaReviewV225Test.kt',tests)
write(p,s)
p=root/'app/build.gradle.kts'
s=p.read_text(encoding='utf-8')
s,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)374[ \t]*$',r'\g<1>375',s);assert n==1
s,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.224"[ \t]*$',r'\g<1>"0.15.225"',s);assert n==1
write(p,s)
print("Applied exact Laisha core and DRY admin-only preview adapter; v225/375")
