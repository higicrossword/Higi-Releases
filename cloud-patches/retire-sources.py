"""Apply to the assembled Android source, after the v253 overlays."""
from pathlib import Path
import re,sys
root=Path(sys.argv[1])
src=root/'app/src/main/java/com/example/hebrewcrossword'
tests=root/'app/src/test/java/com/example/hebrewcrossword'
def load(name):
    global file,s
    file=src/(name+'.kt')
    s=file.read_text()
def one(a,b):
    global s
    if s.count(a)!=1: raise ValueError((file,a,s.count(a)))
    s=s.replace(a,b)
def span(a,b,t=''):
    i=s.index(a)
    one(s[i:s.index(b,i+len(a))],t)
def save():
    file.write_text(s)

(src/'ActiveSources.kt').write_text(r'''package com.example.hebrewcrossword

/** Only new discovery and import. Never mutate stored keys, clues or progress. */
internal object ActiveSources {
    private val retiredIds = setOf("TZAFNAT_PAANEACH","BARUCH_LIOR")
    fun series(id:String) = id !in retiredIds
    fun accepts(key:String):Boolean {
        val family=key.substringBefore(':')
        return when(family) {
            "ACROSS14", "INTEL" -> false
            "HIGAYON" -> key.substringAfter(':',"").substringBefore(':') == "SECHEL"
            else -> series(family)
        }
    }
    private val punctuation = Regex("""[^\p{L}\p{N}]+""")
    private val retired = Regex(
        """(?<!\p{L})(?:אינטל|intel|איציק בלול|יוסי קאופמן|אלון לזובסקי|צפנת פענ[חל]|ברוך שפ[טת]רנו|הי?גיון פשוט)(?!\p{L})""",
        RegexOption.IGNORE_CASE)
    fun title(value:String) = !retired.containsMatchIn(punctuation.replace(value," "))
    fun weekly(item:WeeklyCrosswordsFetcher.Item) = title(item.title) && title(item.attachmentLabel)
}
''')

# Preserve stable identifiers for old records and canonical lookups.
load('CrosswordCatalog')
one('val all: List<Series> = listOf(', 'private val historical: List<Series> = listOf(')
one('private val byId = all.associateBy', '''val all = historical.filter { ActiveSources.series(it.id) }
    private val byId = historical.associateBy''')
one('private val byTitle = all.associateBy','private val byTitle = historical.associateBy')
save()
load('FavoriteCrosswordsStore')
if s.count('CrosswordCatalog.byId(it) != null')!=2: raise ValueError(file)
s=s.replace('CrosswordCatalog.byId(it) != null','ActiveSources.series(it) && CrosswordCatalog.byId(it) != null')
save()
load('WeeklyCrosswordsFetcher')
one('internal fun isExcludedFromWeekly(title:String):Boolean {','''internal fun isExcludedFromWeekly(title:String):Boolean {
        if(!ActiveSources.title(title)) return true''')
one('fun dedupe(items: List<Item>): List<Item> = items','''fun dedupe(items: List<Item>): List<Item> = items
        .filter(ActiveSources::weekly)''')
one('return out.entries.map { it.value to it.key }','return out.entries.filter { ActiveSources.title(it.value) }.map { it.value to it.key }')
s=re.sub(r'(?m)^ +(?:add\("(?:TZAFNAT_PAANEACH|BARUCH_LIOR)",.*|"after:\$after\$before (?:צפנת פענח|ברוך שפתרנו)",)\n','',s)
s=s.replace('require(offset>=0 && CrosswordCatalog.byId(id)!=null)','require(offset>=0 && ActiveSources.series(id) && CrosswordCatalog.byId(id)!=null)')
save()
load('WeeklyCrosswordsCache')
one('WeeklyCrosswordsFetcher.isRelevantTitle(item.title, item.dateMillis)', 'ActiveSources.weekly(item) && WeeklyCrosswordsFetcher.isRelevantTitle(item.title, item.dateMillis)')
save()
load('StructuredSourceDownload')
span('private val authors=listOf(', 'fun latest():','private val authors=listOf("SECHEL" to "יורם הרועה")\n    ')
save()
load('StructuredSourceImport')
one('val structured=loader()', '''require(ActiveSources.accepts(sourceCode)) { "המקור אינו פעיל" }
                val structured=loader()''')
save()
load('RecentCrosswordsActivity')
span('val withoutIntel=', 'val merged=withoutIntel.', 'val withoutIntel=(range+withdrawnForAdmin).filter(ActiveSources::weekly)\n        ')
span('val intel=DigitalFirstSourceRouter.intelId(item.title,latestIntelIssue)', 'val matching=structuredOffers', 'if(!ActiveSources.weekly(item))return null\n        ')
one('private fun download(raw:WeeklyCrosswordsFetcher.Item,item:WeeklyCrosswordsFetcher.Item){','''private fun download(raw:WeeklyCrosswordsFetcher.Item,item:WeeklyCrosswordsFetcher.Item){
        if(!ActiveSources.weekly(raw) || !ActiveSources.weekly(item))return''')
one('val possibleHistory=UnifiedNewPuzzleCatalog.intelNumber(newPuzzleQuery,latestIntelIssue)','val possibleHistory:Int?=null')
one('newPuzzleQuery,if(batchSelectMode)null else possibleHistory)','''newPuzzleQuery,if(batchSelectMode)null else possibleHistory)
            .filterNot { it is UnifiedNewPuzzleRow.IntelArchive || it is UnifiedNewPuzzleRow.FourteenAcrossIssue }''')
span('val intel=runCatching{IntelStructuredParser.latestId','val higayon=runCatching')
span('val across14=runCatching{FourteenAcrossSource.latest()', 'val offers=mutableListOf<StructuredNewPuzzleOffer>()')
span('intel.getOrNull()?.let{id->offers+=','higayon.getOrNull().orEmpty().forEach')
span('across14.getOrNull().orEmpty().forEach','runOnUiThread {')
span('latestIntelIssue=intel.getOrNull()', 'if(higayon.isFailure)', '''rebuildUnifiedRows()
                DebugLog.i("STRUCTURED_INDEX","higayon=${higayon.isSuccess} structured=${offers.size} merged=${unifiedRows.size} firebaseWrites=0")
                ''')
one('if(structuredBusy||batchRunning||selectedImportKey!=null)return\n        structuredBusy=true','if(!ActiveSources.accepts(offer.key)||structuredBusy||batchRunning||selectedImportKey!=null)return\n        structuredBusy=true')
save()
load('StructuredSourcesActivity')
span('val intel=runCatching { IntelStructuredParser.latestId','val higayon=runCatching')
span('intel.onSuccess { latest ->','higayon.onSuccess')
span('if(links.size<4)', '\n', 'if(links.isEmpty())showIndexError("לא נמצא תשבץ של יורם הרועה")')
span('private fun promptIntelNumber(', 'private fun importHigayon(')
one('private var latestIntel:Int?=null','')
save()
load('SourceDiagnosticsPolicy')
s=re.sub(r'(?m)^ +Spec\("(?:[^"]+",\s*Source.INTEL,|B(?:07|08|09|14|15|16)",).*\n','',s)
one('גילוי כל ארבעת המקורות מדף הבית','גילוי תשבץ שכל מדף הבית')
save()
load('SourceDiagnosticsEngine')
one('listOf("sechel", "alon.html", "yossi51.html", "ib3.html")','listOf("sechel")')
one('setOf("SECHEL","ALON","YOSSI","ITZIK") - found','setOf("SECHEL") - found')
one('latest-higayon-links=4','latest-higayon-links=1')
one('expected=4 missing=$missing','expected=1 missing=$missing')
save()
load('UnifiedNewPuzzleCatalog')
one('val dedupedStructured=structured.distinctBy','val dedupedStructured=structured.filter { ActiveSources.accepts(it.key) }.distinctBy')
one('weekly.forEach{row->','weekly.filter { ActiveSources.title(it.title) }.forEach{row->')
span('val archive=archiveIntelId','val normalized=query.trim()', 'val rows=otherRows+grouped\n        ')
span('return if(normalized.isBlank() || "אינטל"', '\n    }', 'return sorted')
save()

(tests/'ActiveSourcesTest.kt').write_text('''package com.example.hebrewcrossword
import org.junit.Assert.*
import org.junit.Test

class ActiveSourcesTest {
    @Test fun groupAndArchive(){
        val titles=listOf("אינטל 711","INTEL:711","יוסי קאופמן","איציק בלול","אלון לזובסקי","צפנת-פענח 660","צפנת פענל 657","ברוך שפתרנו מספר 662","ברוך שפטרנו","היגיון פשוט 73","הגיון פשוט")
        for (title in titles) {
            assertTrue(title,WeeklyCrosswordsFetcher.isExcludedFromWeekly("תשבץ היגיון · $title"))
            assertFalse(title,ActiveSources.weekly(WeeklyCrosswordsFetcher.Item("תשבץ היגיון",1L,"t","i",title+".jpg")))
        }
        val old=StructuredNewPuzzleOffer("INTEL:711","אינטל 711","JSON",intelId=711)
        val weekly=listOf(UnifiedNewPuzzleRow.Weekly(0,"צפנת פענח 660",1L),UnifiedNewPuzzleRow.Weekly(1,"תרתי משמע",2L))
        val rows=UnifiedNewPuzzleCatalog.merge(weekly,listOf(old),"",711)
        assertEquals(1,(rows.single() as UnifiedNewPuzzleRow.Weekly).weeklyIndex)
        assertTrue(UnifiedNewPuzzleCatalog.merge(weekly,listOf(old),"711",711).isEmpty())
    }
    @Test fun structured(){
        val html=listOf("sechel1962","alon","ib3","yossi5").joinToString(""){"<a href='/tash/$it.html'>$it</a>"}
        assertEquals("SECHEL", HigayonSourceIndex.parseLinks(html).single().source.code)
        for(key in listOf("INTEL:711","HIGAYON:ALON","HIGAYON:YOSSI","HIGAYON:ITZIK","ACROSS14:BARUCH:662","ACROSS14:PASHUT:73","ACROSS14:TZAFNAT:660"))assertFalse(key,ActiveSources.accepts(key))
        assertTrue(ActiveSources.accepts("ISRAEL_HAYOM:20261225"))
        assertTrue(ActiveSources.accepts("HIGAYON:SECHEL:1962"))
    }
    @Test fun noRetiredDiagnosticsOrCachedRows(){
        val rows=listOf("צפנת פענח 660","ברוך שפתרנו 662","תרתי משמע").mapIndexed{i,t->
            WeeklyCrosswordsFetcher.Item(t,1800000000000L,"https://groups.google.com/g/tartey_mashma/c/t$i","https://example.org/$i.jpg")
        }
        assertEquals("תרתי משמע",WeeklyCrosswordsFetcher.dedupe(rows).single().title)
        assertTrue(SourceDiagnosticsPolicy.cases.none { it.source==SourceDiagnosticsPolicy.Source.INTEL ||
            it.id in setOf("B07","B08","B09","B14","B15","B16") })
        assertTrue(SourceDiagnosticsPolicy.cases.any { it.id=="B13" })
    }
    @Test fun retained(){
        for (id in listOf("TZAFNAT_PAANEACH","BARUCH_LIOR")){
            assertFalse(CrosswordCatalog.all.any{it.id==id})
            assertNotNull(CrosswordCatalog.byId(id))
        }
        for(t in listOf("תרתי משמע","ישראל היום","הארץ גלריה","יורם הרועה","מקור ראשון","דקל בנו","מעריב אורח","אינטליגנציה","הפוך על הפוך","לאשה")) assertTrue(t,ActiveSources.title(t))
    }
}
''')
