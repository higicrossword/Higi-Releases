from pathlib import Path
import sys
src=Path(sys.argv[1])/'app/src'
pkg='java/com/example/hebrewcrossword'
d=src/'main'/pkg
def change(name,old,new):
    p=d/(name+'.kt')
    s=p.read_text()
    assert s.count(old)==1,(name,old,s.count(old))
    p.write_text(s.replace(old,new))
c='OpenAiWorkerClient'
change(c,'val networkAttempts:Int = 1\n    )','val networkAttempts:Int = 1,\n        val claudeFields:Map<ClueEditorModel.Key,ClaudeFields> = emptyMap()\n    )')
change(c,'        val across = parseDirection(root.', '''        // Capture the two unmodified Worker strings before Android parsing.
        val qaFields = mutableMapOf<ClueEditorModel.Key,ClaudeFields>()
        if (claude) {
            for ((name,dir) in listOf("across" to Direction.HORIZONTAL,"down" to Direction.VERTICAL)) {
                val rows = root.optJSONArray(name) ?: continue
                for (i in 0 until rows.length()) {
                    val item = rows.optJSONObject(i) ?: continue
                    val key = ClueEditorModel.Key(item.optInt("number",-1),dir)
                    qaFields[key] = ClaudeFields(item.optString("length",""),item.optString("lengthRtl",""))
                }
            }
        }
        val across = parseDirection(root.''')
change(c,'usage = usageCounts, networkAttempts = networkAttempts.coerceAtLeast(1))','usage = usageCounts, networkAttempts = networkAttempts.coerceAtLeast(1), claudeFields = qaFields)')
change('GeminiSmartOcr','val aiUsage:AiDecodeUsage?=null\n    )\n    data class BestImageRecognition','''val aiUsage:AiDecodeUsage?=null,
        val claudeTrace:Map<ClueEditorModel.Key,ClaudeTrace> = emptyMap()
    )
    data class BestImageRecognition''')
(d/'ClaudeTrace.kt').write_text('''package com.example.hebrewcrossword

data class ClaudeFields(val length:String,val rtl:String)

data class ClaudeTrace(
    val raw:ClaudeFields, val printed:List<Int>, val typing:List<Int>,
    val offsets:List<Int>, val order:String, val source:String, val pairCheck:String
) {
    fun columns()=listOf(raw.length,raw.rtl,printed.joinToString(","),typing.joinToString(","),
        offsets.joinToString(","),order,source)
    companion object {
        val names=listOf("Claude_raw_length","Claude_raw_lengthRtl","Higi_printedParts",
            "Higi_typingParts","Higi_separatorOffsets","Higi_separatorPartOrder","Higi_separatorSource")
        fun collect(cw:Crossword,parsed:ClueParser.Parsed,fields:Map<ClueEditorModel.Key,ClaudeFields>):Map<ClueEditorModel.Key,ClaudeTrace>{
            if(fields.isEmpty())return emptyMap()
            val clues=mutableListOf<Clue>()
            parsed.horizontal.forEach { (n,t)->clues.add(Clue(n,Direction.HORIZONTAL,t)) }
            parsed.vertical.forEach { (n,t)->clues.add(Clue(n,Direction.VERTICAL,t)) }
            val board=cw.copy(clues=clues).also { it.separatorPartOrder=cw.separatorPartOrder }
            val compound=CompoundClues.compoundWordSeparators(board)
            return fields.mapValues { (key,raw) ->
                val clue=clues.firstOrNull { it.number==key.number && it.direction==key.direction }
                val parts=clue?.let { AnswerLengths.last(it.text) }
                val direct=clue?.let { board.separatorOffsets(it) }.orEmpty()
                val offsets=if(clue==null) emptyList() else direct.ifEmpty { compound[key].orEmpty() }
                val source=when {
                    clue==null -> "missing-clue"
                    direct.isNotEmpty() -> "entry"
                    offsets.isNotEmpty() -> "compound"
                    else -> "none"
                }
                val l=ClueAnnotationSemantics.normalizeNumericLength(raw.length)
                val r=ClueAnnotationSemantics.normalizeNumericLength(raw.rtl)
                val check=when {
                    raw.length.isBlank() && raw.rtl.isBlank() -> "not-applicable"
                    l==null || r==null -> "same-response-missing-field"
                    l.split(',').reversed()==r.split(',') -> "same-response-consistent"
                    else -> "same-response-conflict"
                }
                ClaudeTrace(raw,parts?.printedParts.orEmpty(),parts?.typingParts.orEmpty(),
                    offsets,board.separatorPartOrder.name,source,check)
            }
        }
    }
}
''')
a='AdminAiPromptDiagnostic'
change(a,'val localOcrClueGate:String="not-requested"','''val localOcrClueGate:String="not-requested",
        val trace:ClaudeTrace?=null''')
change(a,'parsed=result.parsed,','''parsed=result.parsed,
                claudeTrace=ClaudeTrace.collect(crossword,result.parsed,result.claudeFields),''')
change(a,'recognized.adminLengthEvidence[key]?.let { raw ->','''recognized.claudeTrace[key]?.let { trace ->
                    put("Claude_raw_length",trace.raw.length)
                    put("Claude_raw_lengthRtl",trace.raw.rtl)
                    put("Higi_printedParts",intJson(trace.printed))
                    put("Higi_typingParts",intJson(trace.typing))
                    put("Higi_separatorOffsets",intJson(trace.offsets))
                    put("Higi_separatorPartOrder",trace.order)
                    put("Higi_separatorSource",trace.source)
                    put("same_ai_response_check",trace.pairCheck)
                }
                recognized.adminLengthEvidence[key]?.let { raw ->''')
change(a,'val sameResponse=if(recognition!=null)','''val trace=recognition?.claudeTrace?.get(key)
                    val sameResponse=trace?.pairCheck ?: if(recognition!=null)''')
change(a,'sameAiResponseCheck=sameResponse,localOcrRunStatus=', 'sameAiResponseCheck=sameResponse,trace=trace,localOcrRunStatus=')
change(a,'val lengthCsv=wordLengthCsv(lengthRows)','val lengthCsv=wordLengthCsv(lengthRows,WeeklyCrosswordsFetcher.displayTitle(item))')
change(a,'fun wordLengthCsv(rows:List<WordLengthRow>):String {','''fun wordLengthCsv(rows:List<WordLengthRow>,title:String):String {
        val traceEnabled=rows.any { it.trace!=null }
        fun safeCell(v:String)=if((v.trimStart().firstOrNull() ?: ' ') in listOf('=','+','-','@')) "'"+v else v''')
change(a,'"local_ocr_clue_gate")','''"local_ocr_clue_gate")+
                (if(traceEnabled) ClaudeTrace.names+"puzzle_title" else emptyList())''')
change(a,'row.localOcrGateStats,row.localOcrClueGate)','''row.localOcrGateStats,row.localOcrClueGate)+
                    (if(traceEnabled) (row.trace?.columns() ?: ClaudeTrace.names.map{""}).map{safeCell(it)}+safeCell(title) else emptyList())''')
test=src/'test'/pkg/'ClaudeQaTest.kt'
s=test.read_text().rstrip()
assert s.endswith('}')
test.write_text(s[:-1]+r'''
    @Test fun verifyRawOrderAndBoard(){
        val board=Crossword(7,1,MutableList(7){mutableListOf(Cell())})
        board.assignNumbers()
        val key=ClueEditorModel.Key(1,Direction.VERTICAL)
        val parsed=ClueParser.Parsed(emptyMap(),mapOf(1 to "דוגמה (5,2)"),emptySet(),emptySet())
        val fields=mapOf(key to ClaudeFields("5,\n 2","2,5"))
        val t=ClaudeTrace.collect(board,parsed,fields).getValue(key)
        assertEquals("5,\n 2",t.raw.length)
        assertEquals("2,5",t.raw.rtl)
        assertEquals(listOf(5,2),t.printed)
        assertEquals(listOf(2,5),t.typing)
        assertEquals(listOf(2),t.offsets)
        assertEquals("entry",t.source)
        assertEquals("same-response-consistent",t.pairCheck)
        assertEquals(ClaudeTrace.names.size,t.columns().size)
        assertTrue(board.clues.isEmpty())
        board.separatorPartOrder=SeparatorPartOrder.SOURCE_TEXT_ORDER
        assertEquals(listOf(5),ClaudeTrace.collect(board,parsed,fields).getValue(key).offsets)
        assertTrue(ClaudeTrace.collect(board,parsed,emptyMap()).isEmpty())
    }
    @Test fun horizontalAndMissing(){
        val board=Crossword(1,9,mutableListOf(MutableList(9){Cell()}))
        board.assignNumbers()
        val key=ClueEditorModel.Key(1,Direction.HORIZONTAL)
        val parsed=ClueParser.Parsed(mapOf(1 to "דוגמה (2,3,4)"),emptyMap(),emptySet(),emptySet())
        val fields=mapOf(key to ClaudeFields("2,3,4","4,3,2"))
        val t=ClaudeTrace.collect(board,parsed,fields).getValue(key)
        assertEquals(listOf(4,7),t.offsets)
        val missing=ClaudeTrace.collect(board,parsed.copy(horizontal=emptyMap()),fields).getValue(key)
        assertEquals("missing-clue",missing.source)
        assertEquals("2,3,4",missing.raw.length)
        assertTrue(missing.offsets.isEmpty())
    }
}
''')
