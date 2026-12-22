from pathlib import Path
import sys,re
root=Path(sys.argv[1])
base=root/'app/src/main/java/com/example/hebrewcrossword'
tests=root/'app/src/test/java/com/example/hebrewcrossword'
def change(name,a,b,n=1):
    p=base/(name+'.kt')
    s=p.read_text()
    assert s.count(a)==n,(name,a,s.count(a))
    p.write_text(s.replace(a,b))
def new(p,s):
    assert not p.exists()
    p.write_text('package com.example.hebrewcrossword\n\n'+s)

new(base/'CrossDirection.kt',r'''internal object CrossDirection {
    private val ref=ClueAnnotationSemantics.printedLink
    private val joint=Regex("""^\s*(\d{1,3})\s*\+\s*(\d{1,3})\s*(אופקי|מאוזן|אנכי|מאונך)\s*[.:：]?""")
    private fun dir(s:String)=if(s=="אופקי"||s=="מאוזן") Direction.HORIZONTAL else Direction.VERTICAL
    fun target(text:String):ClueEditorModel.Key? {
        val m=ref.matchEntire(text)?:return null
        return ClueEditorModel.Key(m.groupValues[1].toInt(),dir(m.groupValues[2]))
    }
    fun combined(primary:Int,d:Direction,text:String,own:Int?,other:Map<Int,String>,length:(Int)->Int?):Int? {
        if(own==null || own<=0)return null
        val key=ClueEditorModel.Key(primary,d)
        val linked=other.filterValues { target(it)==key }.keys.singleOrNull()?:return null
        val m=joint.find(text)
        if(m!=null && (dir(m.groupValues[3])==d ||
            setOf(m.groupValues[1].toInt(),m.groupValues[2].toInt())!=setOf(primary,linked)))return null
        return own+(length(linked)?.takeIf{it>0}?:return null)
    }
    fun resolve(cw:Crossword,d:Direction,a:Int,b:Int,text:String,here:Map<Int,String>,other:Map<Int,String>):Int {
        val od=if(d==Direction.HORIZONTAL)Direction.VERTICAL else Direction.HORIZONTAL
        val total=AnswerLengths.last(text)?.total
        return listOf(a,b).distinct().singleOrNull { n ->
            val linked=if(n==a)b else a
            n !in here && target(other[linked].orEmpty())==ClueEditorModel.Key(n,d) &&
                total!=null && total==combined(n,d,text,cw.wordLengthForNumber(n,d),other){cw.wordLengthForNumber(it,od)}
        }?:throw IllegalArgumentException("הפניה או אורך שגויים בהגדרה משולבת $a+$b")
    }
    fun expected(cw:Crossword,p:ClueParser.Parsed,d:Direction,n:Int,text:String):Int? {
        val h=d==Direction.HORIZONTAL
        val od=if(h)Direction.VERTICAL else Direction.HORIZONTAL
        return combined(n,d,text,cw.wordLengthForNumber(n,d),if(h)p.vertical else p.horizontal){cw.wordLengthForNumber(it,od)}
    }
    fun validate(cw:Crossword,p:ClueParser.Parsed){
        fun check(d:Direction,rows:Map<Int,String>,other:Map<Int,String>){
            for((n,text) in rows){
                val t=target(text)
                if(t!=null && t.direction==d && (t.number==n || AnswerLengths.last(rows[t.number].orEmpty())==null))
                    throw InvalidDecodeException("ENUMERATION_MISMATCH","הפניה חסרה $n")
                if(t!=null && t.direction!=d){
                    val main=other[t.number].orEmpty()
                    val total=AnswerLengths.last(main)?.total
                    if(total==null || total!=expected(cw,p,t.direction,t.number,main))
                        throw InvalidDecodeException("ENUMERATION_MISMATCH","הפניה משולבת לא תקינה $n")
                }
                val m=joint.find(text)?:continue
                if(dir(m.groupValues[3])!=d && expected(cw,p,d,n,text)==null)
                    throw InvalidDecodeException("ENUMERATION_MISMATCH","חסרה הפניה תואמת $n")
            }
        }
        check(Direction.HORIZONTAL,p.horizontal,p.vertical)
        check(Direction.VERTICAL,p.vertical,p.horizontal)
    }
}
''')
change('StructuredSourceParser','data class JoinedSourceClue(val direction:Direction,','data class JoinedSourceClue(val direction:Direction,val linkedDir:Direction,')
change('StructuredSourceParser','''                    require(jointDirection==direction){"כיוון הגדרה משולבת אינו תואם לכותרת: $value"}
                    joinedClues+=JoinedSourceClue(direction,number,joint.toInt(),value)''','''                    joinedClues+=JoinedSourceClue(direction,jointDirection,number,joint.toInt(),value)''')
change('StructuredSourceParser','for(joined in joinedClues){','''for(joined in joinedClues){
            if(joined.linkedDir!=joined.direction){
                val here=sections.getOrPut(joined.direction){linkedMapOf()}
                val n=CrossDirection.resolve(scratch,joined.direction,joined.first,joined.second,joined.value,
                    here,sections[joined.linkedDir].orEmpty())
                here[n]=joined.value
                continue
            }''')
change('ClueAnnotationSemantics','    fun hasRequiredLength',r'''    internal val printedLink=Regex("""^\s*(?:ראה|ראו|ר\s*['׳״])\s*(\d{1,3})\s*(אופקי|מאוזן|אנכי|מאונך)\s*[.!?]?\s*$""")

    fun hasRequiredLength''')
change('ClueAnnotationSemantics','hasNumericLength(text) || isCrossReference(text)','hasNumericLength(text) || isCrossReference(text) || printedLink.matches(text)')
change('ClueAnnotationSemantics','        - סוגריים של קיצורי','''        - בהגדרה משולבת שמור את הכותרת המלאה עם שני המספרים, סימן הפלוס והכיוון בתוך text. שייך אותה למספר שאליו מפנה שורת ההפניה. החזר גם את ההפניה בשורה נפרדת עם מספרה וכיוונה המקוריים ואורכים ריקים. ספור כל שורה פעם אחת בטור שלה.
        - סוגריים של קיצורי''')
change('DecodeValidation','val lengths=GridConsistency','CrossDirection.validate(crossword,parsed)\n        val lengths=GridConsistency')
change('GridConsistency','val actual=cw.wordLengthForNumber(number,direction)?:continue','val actual=CrossDirection.expected(cw,parsed,direction,number,text)?:cw.wordLengthForNumber(number,direction)?:continue')
change('CompoundClues','it.number == number && it.direction == dir','it.number == number && (it.direction == dir || it == logical.primary)')
change('GeminiSmartOcr','''        expectedLengths: Map<Int,Int> = emptyMap(),
        verifyPrintedLengths: Boolean = false''','''        expectedLengths: Map<Int,Int> = emptyMap(),
        verifyPrintedLengths: Boolean = false,
        oppositeLengths: Map<Int,Int> = emptyMap()''')
for side,op in [('Horizontal','Vertical'),('Vertical','Horizontal')]:
    for end,count in [(',true)',1),(', verifyPrintedLengths)',2)]:
        a='expected'+side+'Lengths'+end
        change('GeminiSmartOcr',a,a[:-1]+',expected'+op+'Lengths)',count)
change('GeminiSmartOcr','val expected = expectedLengths[number]?.takeIf { it > 0 }','''val own = expectedLengths[number]?.takeIf { it > 0 }
                    val across=key=="horizontal"
                    val other=root.optJSONArray(if(across)"vertical" else "horizontal")
                    val refs=mutableMapOf<Int,String>()
                    if(other!=null)for(j in 0 until other.length()){
                        val item=other.optJSONObject(j)?:continue
                        val num=item.optInt("number",-1)
                        if(num in oppositeLengths)refs[num]=ClueParser.cleanClueText(item.optString("text",""))
                    }
                    val combined=CrossDirection.combined(number,if(across)Direction.HORIZONTAL else Direction.VERTICAL,
                        text,own,refs){oppositeLengths[it]}
                    val expected=combined?:own''')
change('GeminiSmartOcr','skipGridSumCheck = ClueAnnotationSemantics.isCrossReference(text)','skipGridSumCheck = combined==null && ClueAnnotationSemantics.isCrossReference(text)')

new(tests/'CrossDirectionV239Test.kt',r'''import org.junit.Test
import org.junit.Assert.*

class CrossDirectionV239Test {
    private val h=Direction.HORIZONTAL
    private val v=Direction.VERTICAL
    private val mask=listOf("#..........",".#.#.#.#.#.",".......#...",".#.#.#.#.#.","...#.......",
        ".#.#.#.#.##","......#....",".###...###.","....#......","##.#.#.#.#.",
        ".......#...",".#.#.#.#.#.","...#.......",".#.#.#.#.#.","..........#")
    private val cw=Crossword(15,11,MutableList(15){r->MutableList(11){c->Cell(blocked=mask[r][c]=='#')}}).apply{assignNumbers()}
    private fun rows(d:Direction)=cw.startNumbers(d).associateWith{"בדיקה ("+cw.wordLengthForNumber(it,d)+")"}
    private fun parsed(main:String="13+11 אנכי. בדיקה (8,4)",link:String="ר' 11 אופקי")=
        ClueParser.Parsed(rows(h)+(11 to main),rows(v)+(13 to link),emptySet(),emptySet())
    private fun validate(p:ClueParser.Parsed)=DecodeValidation.requireValid(cw,p,GeminiSmartOcr.PrintedClueCounts(15,13))
    private fun html(label:String,link:String="ר' 11 אופקי"):Crossword {
        val raw=buildString {
            append("<table>")
            for(r in mask.indices){
                append("<tr>")
                for(c in mask[r].indices){
                    if(mask[r][c]=='#')append("<td bgcolor=000000></td>")
                    else append("<td>"+(cw.cell(r,c).number?.toString()?:"")+"</td>")
                }
                append("</tr>")
            }
            append("</table><table><tr><td>אופקי:<br>")
            for((n,t) in rows(h))append((if(n==11)label else "$n. $t")+"<br>")
            append("אנכי:<br>")
            for((n,t) in rows(v))append("$n. "+(if(n==13)link else t)+"<br>")
            append("</td></tr></table>")
        }
        return HigayonStructuredParser.parse(raw,HigayonStructuredParser.Source("SECHEL","בדיקה","https://www.higayon.co.il/tash/sechel1961.html"),"בדיקה").crossword
    }
    @Test fun sourceBothOrders(){
        for(a in listOf("13+11","11+13")){
            val x=html("$a אנכי. בדיקה (8,4)")
            assertTrue(StructuredCrosswordValidator.isComplete(x))
            val k=ClueEditorModel.Key(11,h)
            assertEquals(listOf(k,ClueEditorModel.Key(13,v)),CompoundClues.logicalFor(x,k)?.segments)
        }
    }
    @Test fun sourceRejectsInvalidLink(){
        assertTrue(runCatching{html("13+11 אנכי. בדיקה (8,4)","ר' 11 אנכי")}.isFailure)
    }
    @Test fun sourceRejectsWrongTotal(){
        assertTrue(runCatching{html("13+11 אנכי. בדיקה (7,4)")}.isFailure)
    }
    @Test fun fullDecode(){
        validate(parsed())
        assertEquals(0,GridConsistency.checkEnumerations(cw,parsed()).mismatches)
    }
    @Test fun aiWithoutHeading(){ validate(parsed("בדיקה (8,4)","ר׳ 11 אופקי")) }
    @Test fun invalidTotal(){
        assertTrue(runCatching{validate(parsed("בדיקה (7,4)"))}.exceptionOrNull() is InvalidDecodeException)
    }
    @Test fun noReference(){
        assertTrue(runCatching{validate(parsed(link="בדיקה (8)"))}.exceptionOrNull() is InvalidDecodeException)
    }
    @Test fun ordinaryMissingLength(){
        assertTrue(runCatching{validate(parsed().copy(horizontal=parsed().horizontal+(7 to "בדיקה")))}.exceptionOrNull() is InvalidDecodeException)
    }
}
''')
p=root/'app/build.gradle.kts'
s=p.read_text()
for a,b in [('versionCode = 388','versionCode = 389'),('versionName = "0.15.238"','versionName = "0.15.239"')]:
    assert s.count(a)==1
    s=s.replace(a,b)
p.write_text(s)
print('QA_CROSS_DIRECTION_239_APPLIED')
