from pathlib import Path
import sys
root=Path(sys.argv[1])/'app/src'
src=root/'main/java/com/example/hebrewcrossword'
def edit(name,*pairs):
 p=src/(name+'.kt')
 s=p.read_text()
 for a,b,n in pairs:
  assert s.count(a)==n,(a,s.count(a))
  s=s.replace(a,b)
 p.write_text(s)
edit('OpenAiWorkerClient',
('    private suspend fun recognizeOnce(','''    suspend fun autoClaude(images:List<Bitmap>,crossword:Crossword,series:SeriesPrompt,
        attempt:()->Unit):Result {
        val result=recognizeOnce(images,crossword,ReasoningEffort.LOW,model=CLAUDE_QA,
            seriesPrompt=series,regularClaude=true,onRequestAttempt=attempt)
        if(series!=SeriesPrompt.MAARIV)return result
        val image=images[result.selectedIndex]
        val page=try {
            val context=com.google.firebase.FirebaseApp.getInstance().applicationContext
            val bottom=GridDetector.locate(image)?.bounds?.bottom?.toInt()
            val start=if(bottom==null)0 else (bottom+5).coerceIn(0,image.height-1)
            LocalHebrewOcrV031(context).use { ocr ->
                ocr.readFullPageLines(image,startY=start,sparse=false)
                    .sortedWith(compareBy<OcrTextLocatorV032.Line>{it.box.top}.thenByDescending{it.box.right})
                    .map { it.text }.filter { it.isNotBlank() }
            }
        } catch(e:kotlinx.coroutines.CancellationException){throw e}
          catch(e:Exception){DebugLog.w("AI_LENGTH","Claude local lines unavailable"); emptyList<String>()}
        return result.copy(parsed=ClaudeAuto.forBoard(result.parsed,result.claudeFields,series,
            crossword.separatorPartOrder,page))
    }

    private suspend fun recognizeOnce(
''',1),
('        selectedIndexOverride: Int? = null,','        regularClaude:Boolean=false,\n        selectedIndexOverride: Int? = null,',1),
('put("diagnosticModelOverride", model != MODEL)','put("diagnosticModelOverride", model != MODEL && !regularClaude)',1),
('val idToken=qaFirebaseIdToken()','val idToken=claudeFirebaseIdToken(regularClaude)',1),
('post(payload.toString(),checkToken,endpoint.removeSuffix("/decode")+"/qa/claude",idToken=idToken)','''onRequestAttempt?.invoke()
                val path=if(regularClaude) "/decode/claude" else "/qa/claude"
                post(payload.toString(),checkToken,endpoint.removeSuffix("/decode")+path,
                    readTimeoutMs=if(regularClaude)135000 else 120000,idToken=idToken)''',1),
('private suspend fun qaFirebaseIdToken()','private suspend fun claudeFirebaseIdToken(regular:Boolean)',1),
('check(BuildConfig.HIGI_DRY_BUILD && user.uid==AdminAccess.PRIMARY_SUPERADMIN_UID)','check(regular || (BuildConfig.HIGI_DRY_BUILD && user.uid==AdminAccess.PRIMARY_SUPERADMIN_UID))',1),
('Sign in to Higi before running Claude QA','Firebase sign-in required for Claude',1))
(src/'ClaudeAuto.kt').write_text('''package com.example.hebrewcrossword

internal object ClaudeAuto {
    fun <T> chain(claude:suspend ()->T,gemini:suspend ()->T,sol:suspend ()->T,lite:suspend ()->T)
        :List<Pair<String,suspend ()->T>> = listOf(OpenAiWorkerClient.CLAUDE_QA to claude,
        GeminiSmartOcr.PRIMARY_MODEL to gemini,OpenAiWorkerClient.MODEL to sol,GeminiSmartOcr.FALLBACK_MODEL to lite)

    // Serialize the QA typing order in the existing board convention, once.
    fun forBoard(parsed:ClueParser.Parsed,fields:Map<ClueEditorModel.Key,ClaudeFields>,
        series:SeriesPrompt,order:SeparatorPartOrder,page:List<String>):ClueParser.Parsed {
        if(series!=SeriesPrompt.MAARIV)return parsed
        fun mapRows(rows:Map<Int,String>,dir:Direction)=rows.mapValues { (n,text) ->
            val raw=fields[ClueEditorModel.Key(n,dir)] ?: return@mapValues text
            val next=fields.keys.filter{it.direction==dir && it.number>n}.minOfOrNull{it.number}
            val decision=ClaudeMaarivOrder.decide(page,n,text,raw,next)
            val direct=decision.startsWith("direct-")
            if(!direct && !decision.startsWith("wrapped-"))return@mapValues text
            if(direct==(order==SeparatorPartOrder.SOURCE_TEXT_ORDER))text
            else AnswerLengths.reverseLastPrintedEnumeration(text) ?: text
        }
        return parsed.copy(horizontal=mapRows(parsed.horizontal,Direction.HORIZONTAL),
            vertical=mapRows(parsed.vertical,Direction.VERTICAL))
    }
}
''')
edit('GeminiSmartOcr',
('sequential provider fallback (Gemini','sequential provider fallback (Claude Low -> Gemini',1),
('            PRIMARY_MODEL -> "Gemini 3.8 Flash"','            OpenAiWorkerClient.CLAUDE_QA -> "Claude Sonnet 5.6 Low"\n            PRIMARY_MODEL -> "Gemini 3.8 Flash"',1),
('suspend fun openAi(fallback:Boolean):','suspend fun openAi(fallback:Boolean,claude:Boolean=false):',2),
('attemptStatus?.invoke(OpenAiWorkerClient.MODEL,','val modelId=if(claude)OpenAiWorkerClient.CLAUDE_QA else OpenAiWorkerClient.MODEL\n            attemptStatus?.invoke(modelId,',2),
('val result = OpenAiWorkerClient.recognize(listOf(full),','val result = if(claude)OpenAiWorkerClient.autoClaude(listOf(full),crossword,seriesPrompt){attempts++} else OpenAiWorkerClient.recognize(listOf(full),',1),
('val result=OpenAiWorkerClient.recognize(images,','val result=if(claude)OpenAiWorkerClient.autoClaude(images,crossword,seriesPrompt){attempts++} else OpenAiWorkerClient.recognize(images,',1),
('"OpenAI selected source','"${result.provider} selected source',1),
('Call("decode-openai",returned?.model?:OpenAiWorkerClient.MODEL,','Call(if(claude)"decode-claude" else "decode-openai",returned?.model?:modelId,',2),
('''>> = listOf(
            PRIMARY_MODEL to { gemini(PRIMARY_MODEL,false) },
            OpenAiWorkerClient.MODEL to { openAi(true) },
            FALLBACK_MODEL to { gemini(FALLBACK_MODEL,true) }
        )''','''>> = ClaudeAuto.chain(
            { openAi(false,claude=true) }, { gemini(PRIMARY_MODEL,true) },
            { openAi(true) }, { gemini(FALLBACK_MODEL,true) }
        )''',2),
('val usingFallback=decodeMode==AiDecodeMode.AUTO && model!=PRIMARY_MODEL','val usingFallback=decodeMode==AiDecodeMode.AUTO',1))
edit('AiRunOptions',('AiDecodeMode.AUTO,AiDecodeMode.GEMINI_PRIMARY->270_000L','AiDecodeMode.AUTO->420_000L\n            AiDecodeMode.GEMINI_PRIMARY->270_000L',1),('if(mode==AiDecodeMode.AUTO)return 270_000L','if(mode==AiDecodeMode.AUTO)return 420_000L',1))
edit('HelpUi',('עד לפענוח תקין: Gemini 3.8','עד לפענוח תקין: Claude Sonnet 5.6 Low, אחריו Gemini 3.8',1))
p=root/'test/java/com/example/hebrewcrossword/ClaudeQaTest.kt'
s=p.read_text()
assert s.count('class ClaudeQaTest {')==1
p.write_text(s.replace('class ClaudeQaTest {','''class ClaudeQaTest {
    @Test fun regularChain(){
        val calls=mutableListOf<Int>()
        val steps=ClaudeAuto.chain({calls.add(1)},{calls.add(2)},{calls.add(3)},{calls.add(4)})
        assertEquals(listOf("claude-sonnet-5-6","gemini-3.8-flash","gpt-6-sol","gemini-3.5-flash-lite"),steps.map{it.first})
        assertTrue(calls.isEmpty())
        kotlinx.coroutines.runBlocking { steps.forEach{it.second.invoke()} }
        assertEquals(listOf(1,2,3,4),calls)
    }
    @Test fun productionSeparators(){
        val parsed=ClueParser.Parsed(emptyMap(),mapOf(1 to "הגדרה ארוכה (4,3)",2 to "משפט מפוצל (5,2)"),emptySet(),emptySet())
        val fields=mapOf(ClueEditorModel.Key(1,Direction.VERTICAL) to ClaudeFields("4,3","3,4"),
            ClueEditorModel.Key(2,Direction.VERTICAL) to ClaudeFields("5,2","2,5"))
        val page=listOf("1. הגדרה ארוכה (4,3) 2. משפט מפוצל (2,","5)")
        for(order in SeparatorPartOrder.values()){
            val board=Crossword(7,2,MutableList(7){MutableList(2){Cell()}})
            board.assignNumbers()
            board.separatorPartOrder=order
            assertSame(parsed,ClaudeAuto.forBoard(parsed,fields,SeriesPrompt.DEFAULT,order,page))
            val normalized=ClaudeAuto.forBoard(parsed,fields,SeriesPrompt.MAARIV,order,page)
            assertEquals(listOf(4),board.separatorOffsets(Clue(1,Direction.VERTICAL,normalized.vertical.getValue(1))))
            assertEquals(listOf(2),board.separatorOffsets(Clue(2,Direction.VERTICAL,normalized.vertical.getValue(2))))
        }
    }
    @Test fun linkedTyping(){
        val board=Crossword(11,11,OcrMaarivOdedLayoutV216.BLOCK_ROWS.map{line->
            line.map{Cell(blocked=it=='#')}.toMutableList()}.toMutableList())
        board.assignNumbers()
        val key=ClueEditorModel.Key(4,Direction.HORIZONTAL)
        val parsed=ClueParser.Parsed(mapOf(4 to "(עם 12 מאוזן) דוגמה (6,5)",12 to "ר' 4 מאוזן"),emptyMap(),emptySet(),emptySet())
        val normalized=ClaudeAuto.forBoard(parsed,mapOf(key to ClaudeFields("6,5","5,6")),SeriesPrompt.MAARIV,board.separatorPartOrder,emptyList())
        normalized.horizontal.forEach{(n,s)->board.clues.add(Clue(n,Direction.HORIZONTAL,s))}
        val session=CrosswordSession(board)
        session.setWordOverride(CompoundClues.cells(board,CompoundClues.logicalFor(board,key)!!))
        session.commit("דניאל אורטגה")
        fun read(n:Int)=CompoundClues.segmentCells(board,ClueEditorModel.Key(n,Direction.HORIZONTAL)).joinToString(""){board.cell(it.first,it.second).letter}
        assertEquals("דניאל",read(4))
        assertEquals("אורטגה",read(12))
    }
'''))
