from pathlib import Path
import sys
src=Path(sys.argv[1])/'app/src'
pkg='java/com/example/hebrewcrossword'
d=src/'main'/pkg
def edit(file,old,new,count=1):
 p=d/(file+'.kt')
 t=p.read_text()
 assert t.count(old)==count,(file,old,t.count(old))
 p.write_text(t.replace(old,new))
(d/'ClaudeMaarivOrder.kt').write_text(r'''package com.example.hebrewcrossword

/** QA-only. Null page means out of scope. An empty page is unavailable OCR.
 * Never use the OCR digit values to replace the provider's values.
 */
internal object ClaudeMaarivOrder {
    fun enabled(dry:Boolean,anthropic:Boolean,series:SeriesPrompt)=
        dry && anthropic && series==SeriesPrompt.MAARIV
    private val controls=Regex("[\\u200e\\u200f\\u202a-\\u202e\\u2066-\\u2069]")
    private val letters=Regex("[^א-ת]")
    private val annotation=Regex("""\([א-ת"'׳״]{1,5}\)""")
    private fun prose(s:String)=s.replace(annotation,"").replace(letters,"")
    private val tail=Regex("""[()]\s*\d{1,2}(?:\s*[,;]\s*\d{1,2})*\s*[,;]\s*[^א-ת0-9()]*$""")
    private val head=Regex("""^[^א-ת0-9]*\d{1,2}(?:\s*[,;]\s*\d{1,2})*\s*[()]""")
    private val marker=Regex("""(?<!\d)(\d{1,2})\s*[.,:]\s*(?=[א-ת(])""")
    private val splitField=Regex("""(?:[,;.]\s*[\r\n]|[\r\n]\s*[,;.])""")
    private fun clean(s:String)=s.replace(controls,"").trim()
    fun decide(page:List<String>?,number:Int,clue:String,raw:ClaudeFields,next:Int?):String {
        if(page==null)return "legacy"
        val values=ClueAnnotationSemantics.normalizeNumericLength(raw.length) ?:return "no-length"
        if(',' !in values)return "single"
        if(AnswerLengths.last(clue)?.printedParts?.joinToString(",")!=values)return "unmatched"
        if(splitField.containsMatchIn(raw.length))return "wrapped-field"
        if(page.isEmpty())return "direct-ocr-unavailable"
        val text=prose(clue)
        for(i in 0 until page.lastIndex) {
            val end=clean(page[i])
            val start=clean(page[i+1])
            val at=tail.find(end) ?: (if(start.startsWith(",") || start.startsWith(";"))
                tail.find(end+",") else null) ?:continue
            val before=end.substring(0,at.range.first)
            val prefix=prose(before)
            val label=marker.findAll(before).lastOrNull()?.groupValues?.get(1)?.toIntOrNull()
            val n=minOf(12,text.length,prefix.length)
            if(n<4)continue
            val hits=text.takeLast(n).zip(prefix.takeLast(n)).count { it.first==it.second }
            if(hits<n-1 || (label!=number && (n<7 || hits!=n)))continue
            // The closing bracket may be read as a digit, e.g. "65 3. ...".
            val nextLabel=next!=null && Regex("""^[^א-ת0-9]*\d{1,3}\s+""" + next + """\s*[.:,]""").containsMatchIn(start)
            if(head.containsMatchIn(start) || nextLabel)return "wrapped-page"
        }
        return "direct-no-wrap-detected"
    }
}
''')
a='AdminAiPromptDiagnostic'
edit(a,'            val records=mutableListOf<RunRecord>()','''            val qaPage:List<String>?=if(ClaudeMaarivOrder.enabled(BuildConfig.HIGI_DRY_BUILD,
                cases.any { it.model.provider==Provider.ANTHROPIC },SeriesPrompt.resolve(sourceKey,sourceTitle)) && maarivOded) {
                if(localOcrContext==null) emptyList() else runCatching {
                    val start=(grid.bottom.toInt()+5).coerceIn(0,bitmap.height-1)
                    LocalHebrewOcrV031(localOcrContext).use { ocr ->
                        ocr.readFullPageLines(bitmap,startY=start,sparse=false)
                            .sortedWith(compareBy<OcrTextLocatorV032.Line>{it.box.top}.thenByDescending{it.box.right})
                            .map { it.text }.filter { it.isNotBlank() }
                    }
                }.getOrElse { emptyList() }
            } else null
            val records=mutableListOf<RunRecord>()''')
edit(a,'executeProbe(bitmap,crossword,grid,probe,SeriesPrompt.resolve(sourceKey,sourceTitle))','executeProbe(bitmap,crossword,grid,probe,SeriesPrompt.resolve(sourceKey,sourceTitle),qaPage)',2)
edit(a,'seriesPrompt:SeriesPrompt\n    ):ProbeOutput','seriesPrompt:SeriesPrompt,qaPage:List<String>?\n    ):ProbeOutput')
edit(a,'ClaudeTrace.collect(crossword,result.parsed,result.claudeFields)','''ClaudeTrace.collect(crossword,result.parsed,result.claudeFields,
                    if(probe.model.provider==Provider.ANTHROPIC && seriesPrompt==SeriesPrompt.MAARIV)qaPage else null)''')
edit(a,'put("Higi_separatorSource",trace.source)','''put("Higi_separatorSource",trace.source)
                    put("Higi_orderDecision",trace.decision)''')
edit(a,'out+=row("higi-normalized","printed",printed,','''val selected=trace?.takeIf { it.decision.startsWith("direct-") || it.decision.startsWith("wrapped-") }
                        out+=row("higi-normalized",if(selected!=null)"typing" else "printed",selected?.typing ?: printed,''')
c='ClaudeTrace'
edit(c,'val pairCheck:String','val pairCheck:String,val decision:String="legacy"')
edit(c,'offsets.joinToString(","),order,source)','offsets.joinToString(","),order,source,decision)')
edit(c,'"Higi_separatorSource")','"Higi_separatorSource","Higi_orderDecision")')
edit(c,'fields:Map<ClueEditorModel.Key,ClaudeFields>)','fields:Map<ClueEditorModel.Key,ClaudeFields>,page:List<String>?=null)')
edit(c,'            val compound=','''            // Two QA views over the same immutable snapshot, never alter the saved board.
            val directBoard=board.copy().also { it.separatorPartOrder=SeparatorPartOrder.SOURCE_TEXT_ORDER }
            val compound=''')
edit(c,'                val direct=clue?.let { board.separatorOffsets(it) }.orEmpty()','''                val next=fields.keys.filter { it.direction==key.direction && it.number>key.number }.minOfOrNull { it.number }
                val decision=ClaudeMaarivOrder.decide(page,key.number,clue?.text.orEmpty(),raw,next)
                val selected=if(decision.startsWith("direct-"))directBoard else board
                val direct=clue?.let { selected.separatorOffsets(it) }.orEmpty()
                val typing=if(selected.separatorPartOrder==SeparatorPartOrder.SOURCE_TEXT_ORDER)
                    parts?.printedParts.orEmpty() else parts?.typingParts.orEmpty()''')
edit(c,'parts?.printedParts.orEmpty(),parts?.typingParts.orEmpty(),\n                    offsets,board.separatorPartOrder.name,source,check)','parts?.printedParts.orEmpty(),typing,\n                    offsets,selected.separatorPartOrder.name,source,check,decision)')
edit('AdminAiWordLengthsDialog','"higi-normalized"->"Higi"','''"higi-normalized"->when {
                        r.trace?.decision?.startsWith("wrapped-")==true -> "הקלדה · שבירה"
                        r.trace?.decision=="direct-ocr-unavailable" -> "הקלדה · ללא OCR"
                        r.trace?.decision=="direct-no-wrap-detected" -> "הקלדה · ישיר"
                        else -> "Higi"
                    }''')
p=src/'test'/pkg/'ClaudeQaTest.kt'
p.write_text(p.read_text().rstrip()[:-1]+r'''
    @Test fun onlyClaudeOdedDry(){
        assertTrue(ClaudeMaarivOrder.enabled(true,true,SeriesPrompt.MAARIV))
        assertFalse(ClaudeMaarivOrder.enabled(true,false,SeriesPrompt.MAARIV))
        assertFalse(ClaudeMaarivOrder.enabled(false,true,SeriesPrompt.MAARIV))
        assertFalse(ClaudeMaarivOrder.enabled(true,true,SeriesPrompt.resolve("MAARIV_GUEST:issue","מעריב עודד רוזן")))
    }
    @Test fun perEntryOrder(){
        val board=Crossword(7,2,MutableList(7){MutableList(2){Cell()}})
        board.assignNumbers()
        val k1=ClueEditorModel.Key(1,Direction.VERTICAL)
        val k2=ClueEditorModel.Key(2,Direction.VERTICAL)
        val fields=mapOf(k1 to ClaudeFields("4, 3","3,4"), k2 to ClaudeFields("5,2","2,5"))
        val parsed=ClueParser.Parsed(emptyMap(),mapOf(1 to "הגדרה ארוכה (4,3)",2 to "משפט מפוצל (5,2)"),emptySet(),emptySet())
        val trace=ClaudeTrace.collect(board,parsed,fields,listOf("1. הגדרה","ארוכה (4, 3) 2. משפט מפוצל (2,","5)"))
        assertEquals(listOf(4,3),trace.getValue(k1).typing)
        assertEquals(listOf(4),trace.getValue(k1).offsets)
        assertEquals(listOf(2,5),trace.getValue(k2).typing)
        assertEquals(listOf(2),trace.getValue(k2).offsets)
        assertEquals("wrapped-page",trace.getValue(k2).decision)
        assertEquals(listOf(3),ClaudeTrace.collect(board,parsed,fields).getValue(k1).offsets)
        assertEquals(SeparatorPartOrder.REVERSE_PRINTED,board.separatorPartOrder)
        assertTrue(board.clues.isEmpty())
    }
    @Test fun brokenBracketAndFallback(){
        val raw=ClaudeFields("5,2","2,5")
        val clue="בדיקת אורך לדוגמה (מ) (5,2)"
        val page=listOf("2. בדיקת אורך לדוגמה (מ) (2, = :","65 3. אחר")
        assertEquals("wrapped-page",ClaudeMaarivOrder.decide(page,2,clue,raw,3))
        assertEquals("direct-no-wrap-detected",ClaudeMaarivOrder.decide(page,3,"הגדרה אחרת (5,2)",raw,4))
        assertEquals("direct-ocr-unavailable",ClaudeMaarivOrder.decide(emptyList(),2,clue,raw,3))
        assertEquals("wrapped-field",ClaudeMaarivOrder.decide(emptyList(),2,clue,ClaudeFields("5,\n2","2,5"),3))
        assertEquals("legacy",ClaudeMaarivOrder.decide(null,2,clue,raw,3))
    }
}
''')
