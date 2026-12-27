"""Apply after the complete Higi v240 source reconstruction. No data or release mutations."""
import sys
from pathlib import Path
root=Path(sys.argv[1])
src=root/'app/src/main/java/com/example/hebrewcrossword'
tests=root/'app/src/test/java/com/example/hebrewcrossword'
files={}
def sub(name,old,new,count=1):
    p=src/(name+'.kt')
    s=files.get(p,p.read_text(encoding='utf8'))
    if s.count(old)!=count: raise ValueError((name,old,s.count(old)))
    files[p]=s.replace(old,new)

files[src/'SeriesPrompt.kt']=r'''package com.example.hebrewcrossword

/** Immutable per decode. The provider controls the JSON schema, the series controls layout. */
enum class SeriesPrompt(val revision:String) {
    DEFAULT("base"), MAARIV("maariv-edges-v1");

    companion object {
        fun resolve(key:String?, title:String?):SeriesPrompt {
            val source=key.orEmpty()
            val label=title.orEmpty()
            val id=if(source.isNotBlank()) source.substringBefore(':')
                else if("מעריב" in label && "עודד" in label && "רוזן" in label && "אורח" !in label)
                    "MAARIV_ODED_ROZEN" else null
            return when(id) {
                "MAARIV_ODED_ROZEN" -> MAARIV
                else -> DEFAULT
            }
        }
    }

    // Static context only. The existing text-only Worker accepts up to 200 characters.
    fun workerContext(prior:String):String {
        if(this==DEFAULT)return prior
        val hint="Maariv: length starts at the LEFT curved edge of each printed tuple. Scan toward its RIGHT edge. Ignore comma spacing. Join wrapped tuples only within the same clue."
        return if(prior.isBlank()) hint else "Maariv: read length from LEFT edge to RIGHT, ignoring comma spaces. "+prior.take(130)
    }

    fun render(base:String):String {
        if(this==DEFAULT)return base
        val rules=mutableListOf(
            "מעריב, עודד רוזן. בהגדרות רצופות הפרד בין מספרי ההגדרות ובין המספרים הכלואים בסוגריים. שמור הפניות עם הכיוון שלהן.",
            "התייחס לקבוצת אורכים בשורה אחת כרצועת תמונה. אתר את שתי הקשתות התוחמות את הקבוצה. התעלם ממיקום הפסיק והרווחים. שמור ספרות של מספר רב־ספרתי יחד.",
            "אם הקבוצה נשברת בקצה שורה, בדוק את המשך אותה הגדרה בתחילת השורה הבאה. שמור את סדר המקטעים מלמעלה למטה. אם הסדר אינו ודאי השתמש בערך החסר שהוגדר לכל שדה."
        )
        for(field in listOf("numbers_left_to_right","printed_lengths")) {
            if(field in base) rules.add("בשדה $field התחל במספר הצמוד לקשת שבקצה השמאלי של הרצועה והתקדם ימינה. בדוק את המיקום בתמונה בנפרד מתמלול המשפט.")
        }
        if("lengths_right_to_left" in base) rules.add("בשדה lengths_right_to_left התחל בקשת שבקצה הימני של הרצועה והתקדם שמאלה. בדוק ישירות בתמונה.")
        return base+"\n\n"+rules.joinToString("\n")
    }
}
'''
g='GeminiSmartOcr'
sub(g,'private val allowGallerySingleMissing: Boolean = false','private val allowGallerySingleMissing: Boolean = false,\n    private val seriesPrompt: SeriesPrompt = SeriesPrompt.DEFAULT')
sub(g,'text(prompt)','text(seriesPrompt.render(prompt))',8)
sub(g,'else runOptions) { attempts++ }','else runOptions, seriesPrompt=seriesPrompt) { attempts++ }')
sub(g,'else runOptions,onRequestAttempt={ attempts++ }','else runOptions,seriesPrompt=seriesPrompt,onRequestAttempt={ attempts++ }')
sub(g,'    private class AiAttemptTimeoutException','    init { if(seriesPrompt!=SeriesPrompt.DEFAULT) DebugLog.i("AI_SERIES","profile="+seriesPrompt.revision) }\n    private class AiAttemptTimeoutException')
w='OpenAiWorkerClient'
sub(w,'        onRequestAttempt:(()->Unit)?=null','        seriesPrompt:SeriesPrompt=SeriesPrompt.DEFAULT,\n        onRequestAttempt:(()->Unit)?=null',2)
sub(w,'gridBounds=gridBounds,runOptions=runOptions,onRequestAttempt=','gridBounds=gridBounds,runOptions=runOptions,seriesPrompt=seriesPrompt,onRequestAttempt=')
sub(w,'        gridBounds:BoxF?=null\n    ):Result','        gridBounds:BoxF?=null,\n        seriesPrompt:SeriesPrompt=SeriesPrompt.DEFAULT\n    ):Result')
sub(w,'promptProfile=promptProfile,gridBounds=gridBounds)','promptProfile=promptProfile,gridBounds=gridBounds,seriesPrompt=seriesPrompt)')
sub(w,'            put("diagnosticPromptVariant", promptProfile.wireValue)','''            put("diagnosticPromptVariant", promptProfile.wireValue)
            if(seriesPrompt!=SeriesPrompt.DEFAULT){
                put("title",seriesPrompt.workerContext(""))
                DebugLog.i("AI_SERIES","provider=openai profile="+seriesPrompt.revision)
            }''')
sub(w,'put("title",gridHint.take(200))','put("title",seriesPrompt.workerContext(gridHint.take(200)))')
m='MainActivity'
for anchor in ['AiRunOptions.DEFAULT).recognizeBestFullImageDetailed','allowGallerySingleMissing).recognizeFullImageDetailed']:
    sub(m,anchor,anchor.replace(').recognize',',seriesPrompt=SeriesPrompt.resolve(pendingCanonicalIssueKey,cleanSuggested)).recognize'))
sub(m,'GeminiSmartOcr().recognizeFullImageDetailed(original,cw)','GeminiSmartOcr(seriesPrompt=SeriesPrompt.resolve(pendingCanonicalIssueKey,pendingImportedTitle)).recognizeFullImageDetailed(original,cw)')
sub('AdminLibraryRedecodeRunner','},mode,stage,options.effectiveFor(mode))','},mode,stage,options.effectiveFor(mode),seriesPrompt=SeriesPrompt.resolve(sourceKey,title))')
sub('RacePuzzleImport','GeminiSmartOcr().recognizeFullImageDetailed','GeminiSmartOcr(seriesPrompt=SeriesPrompt.resolve(null,cleanSuggested)).recognizeFullImageDetailed')
sub('AdminVerbatimClueDiagnostic','GeminiSmartOcr().transcribeCluesVerbatimForAdmin','GeminiSmartOcr(seriesPrompt=SeriesPrompt.resolve(CrosswordCatalog.sourceKey(item),item.title)).transcribeCluesVerbatimForAdmin')
d='AdminAiPromptDiagnostic'
sub(d,'executeProbe(bitmap,crossword,grid,probe)','executeProbe(bitmap,crossword,grid,probe,SeriesPrompt.resolve(sourceKey,sourceTitle))',2)
sub(d,'probe:ProbeCase\n    ):ProbeOutput','probe:ProbeCase,\n        seriesPrompt:SeriesPrompt\n    ):ProbeOutput')
sub(d,'GeminiSmartOcr().recognize','GeminiSmartOcr(seriesPrompt=seriesPrompt).recognize',3)
sub(d,'effort,probe.profile,grid','effort,probe.profile,grid,seriesPrompt=seriesPrompt')
sub('AdminCroppedClueDiagnostic','        onProgress:((Int,Int,String)->Unit)?=null','        seriesPrompt:SeriesPrompt=SeriesPrompt.DEFAULT,\n        onProgress:((Int,Int,String)->Unit)?=null')
sub('AdminCroppedClueDiagnostic','GeminiSmartOcr().recognizeCropped','GeminiSmartOcr(seriesPrompt=seriesPrompt).recognizeCropped')
sub('AdminClueRegionsActivity','AdminCroppedClueDiagnostic.run(cacheDir,crop,key,models)','AdminCroppedClueDiagnostic.run(cacheDir,crop,key,models,SeriesPrompt.resolve(intent.getStringExtra(EXTRA_SOURCE_KEY),null))')
files[tests/'SeriesPromptTest.kt']='''package com.example.hebrewcrossword
import org.junit.Assert.*
import org.junit.Test

class SeriesPromptTest {
    @Test fun isolation() {
        for(key in listOf("HAFUCH_DEKEL","YEDIOTH_MONDAY_DEKEL","YEDIOTH_WEDNESDAY_DEKEL","MAARIV_GUEST","MAARIV_ODED_ROZEN2","UNKNOWN","TARTEY_DEKEL")){
            val current=SeriesPrompt.resolve(key+":20261225","מעריב עודד רוזן")
            assertEquals("base",current.render("base"))
            assertEquals("prior",current.workerContext("prior"))
        }
        assertEquals(SeriesPrompt.DEFAULT,SeriesPrompt.resolve(null,null))
        assertEquals(SeriesPrompt.DEFAULT,SeriesPrompt.resolve(null,"מעריב אורח"))
    }
    @Test fun providerContracts(){
        val p=SeriesPrompt.resolve("MAARIV_ODED_ROZEN:20261225:src:1",null)
        assertEquals(SeriesPrompt.MAARIV,p)
        assertEquals(p,SeriesPrompt.resolve(null,"מעריב - עודד רוזן"))
        val a=p.render("numbers_left_to_right")
        assertTrue("השמאלי" in a && "lengths_right_to_left" !in a)
        val b=p.render("lengths_right_to_left printed_lengths")
        assertTrue("הימני" in b && "השמאלי" in b && "numbers_left_to_right" !in b)
        assertTrue(p.workerContext("").startsWith("Maariv:"))
        assertTrue(p.workerContext("prior").endsWith("prior"))
        assertEquals(SeriesPrompt.DEFAULT,SeriesPrompt.resolve("MAARIV_GUEST:20261225",null))
        assertTrue(p.workerContext("X".repeat(200)).length<=200)
    }
}
'''
for path,content in files.items():
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(content,encoding='utf8',newline='\n')
print('Series prompt overlay applied:',len(files),'files')
