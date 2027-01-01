"""Align legacy discovery regressions with the explicitly retired sources.
Keep equivalent positive discovery/date/cache tests for a retained family.
"""
from pathlib import Path
import sys
root=Path(sys.argv[1])
p=root/'app/src/test/java/com/example/hebrewcrossword/RegressionSuite.kt'
s=p.read_text()
def case(name,fn):
    global s
    marker='        case("'+name+'") {'
    assert s.count(marker)==1,name
    a=s.index(marker)
    b=s.index('\n        case("',a+len(marker))
    orig=s[a:b]
    new=fn(orig)
    assert new!=orig,name
    s=s[:a]+new+s[b:]
def rep(t,a,b):
    assert t.count(a)==1,(a,t.count(a))
    return t.replace(a,b)
def sender(t):
    t=rep(t,'eq(1,rows.size)\n            check(rows.single().first.contains("צפנת פענח 649"))','''eq(0,rows.size)
            val active="תרתי משמע 2229 דקל בנו"
            val live=WeeklyCrosswordsFetcher.recentThreadLinks(html.replace(subject,active))
            eq(1,live.size)
            check(live.single().first.contains(active))''')
    t=rep(t,'check(WeeklyCrosswordsFetcher.isRelevantTitle(rows.single().first,date))','''check(!WeeklyCrosswordsFetcher.isRelevantTitle(subject,date))
            check(WeeklyCrosswordsFetcher.isRelevantTitle(live.single().first,date))''')
    t=rep(t,'rows.single().second','"https://groups.google.com/g/tartey_mashma/c/tsafnat649"')
    return t.replace('Tsafnat Paneach 649 is discovered from a sender-link card','retired Tsafnat card is excluded; active card and historical identity are preserved')
case('Tsafnat Paneach 649 is discovered from a sender-link card',sender)
def jpg(t):
    t=rep(t,'eq(1,found.size)\n            check(found.single().imageUrl.contains("opaque649"))\n            eq(subject,found.single().title)\n            eq("TZAFNAT_PAANEACH:20261008",CrosswordCatalog.issueKey(found.single()))','''eq(0,found.size)
            val active="תרתי משמע 2229 דקל בנו"
            val live=WeeklyCrosswordsFetcher.parseThreadItems(html.replace(subject,active),
                "https://groups.google.com/g/tartey_mashma/c/active",active)
            eq(1,live.size)
            check(live.single().imageUrl.contains("opaque649"))
            eq(active,live.single().title)
            eq("TARTEY_DEKEL:20261008",CrosswordCatalog.issueKey(live.single()))''')
    return t.replace('Tsafnat Paneach 649 JPG in undated subject becomes weekly candidate','retired JPG rejected and active undated subject uses post timestamp')
case('Tsafnat Paneach 649 JPG in undated subject becomes weekly candidate',jpg)
def timestamp(t):
    t=rep(t,'eq(1,found.size)\n            eq("TZAFNAT_PAANEACH:20261008",CrosswordCatalog.issueKey(found.single()))','''eq(0,found.size)
            val active="תרתי משמע 2229 דקל בנו"
            val live=WeeklyCrosswordsFetcher.parseThreadItems(html.replace(subject,active),
                "https://groups.google.com/g/tartey_mashma/c/active",active)
            eq(1,live.size)
            eq("TARTEY_DEKEL:20261008",CrosswordCatalog.issueKey(live.single()))''')
    t=rep(t,'eq(1,WeeklyCrosswordsFetcher.parseThreadItems(fullMonth,\n                "https://groups.google.com/g/tartey_mashma/c/tsafnat649",subject).size)','''eq(0,WeeklyCrosswordsFetcher.parseThreadItems(fullMonth,
                "https://groups.google.com/g/tartey_mashma/c/tsafnat649",subject).size)
            eq(1,WeeklyCrosswordsFetcher.parseThreadItems(fullMonth.replace(subject,active),
                "https://groups.google.com/g/tartey_mashma/c/active",active).size)''')
    return t.replace('Tsafnat 649 gets issue date from Google Groups written message timestamp','written message timestamp works for active source and cannot reopen retired source')
case('Tsafnat 649 gets issue date from Google Groups written message timestamp',timestamp)
def hint(t):
    t=rep(t,'check(withHint.isNotEmpty())','''check(withHint.isEmpty())
            val active="תרתי משמע 2229 דקל בנו"
            val activeThread=thread.replace("צפנת פענח 649 מאת יוסי אילן",active)
            check(WeeklyCrosswordsFetcher.parseThreadItems(activeThread,"https://groups.google.com/g/tartey_mashma/c/new",active,date).isNotEmpty())
            check(WeeklyCrosswordsFetcher.parseThreadItems(activeThread,"https://groups.google.com/g/tartey_mashma/c/new",active).isEmpty())''')
    return t.replace('Tsafnat newest Google Groups listing time belongs to its own thread','listing timestamp never enables retired source; active thread uses own hint')
case('Tsafnat newest Google Groups listing time belongs to its own thread',hint)
def mixed(t):
    t=rep(t,'eq(2,rows.size)\n            val newTitle=rows.last().first\n            check(newTitle.contains(subject))\n            check(!WeeklyCrosswordsFetcher.isExcludedFromWeekly(newTitle))','''eq(1,rows.size)
            check(rows.single().second.endsWith("/mixed"))
            check(!WeeklyCrosswordsFetcher.isExcludedFromWeekly(rows.single().first))
            val active="תרתי משמע 2229 דקל בנו"
            val activeRows=WeeklyCrosswordsFetcher.recentThreadLinks(prefix+
                "<div><a href='/g/tartey_mashma/c/active'>Eldad Sagy</a><span>$active</span></div>")
            eq(2,activeRows.size)
            check(activeRows.last().first.contains(active))
            check(!WeeklyCrosswordsFetcher.isExcludedFromWeekly(activeRows.last().first))''')
    return t.replace('Tsafnat listing card is not contaminated by preceding mixed tashbatz post','mixed listing retains active cards and excludes retired card without contamination')
case('Tsafnat listing card is not contaminated by preceding mixed tashbatz post',mixed)
def refresh(t):
    old="תשבץ היגיון גלובס היגיון פשוט 61 01/10/26"
    assert t.count(old)==2
    t=t.replace(old,"תרתי משמע 2229 דקל בנו 01/10/26")
    anchor='            check(WeeklyCrosswordsFetcher.shouldInspectConversation(\n                "https://groups.google.com/g/tartey_mashma/c/new",'
    return rep(t,anchor,'''            for(refresh in listOf(false,true))check(!WeeklyCrosswordsFetcher.shouldInspectConversation(
                "https://groups.google.com/g/tartey_mashma/c/known?new=2",
                "תשבץ היגיון גלובס היגיון פשוט 61 01/10/26",known,refresh))
'''+anchor)
case('weekly fast refresh skips cached conversations but explicit refresh reopens them',refresh)
# Historical title and canonical identities remain accessible, but the alternate
# spelling found in the old test must also be excluded from new discovery.
s=rep(s,'check(WeeklyCrosswordsFetcher.isRelevantTitle("תשבץ היגיון אלון לוזובסקי 01/10/26",d))','''check(!WeeklyCrosswordsFetcher.isRelevantTitle("תשבץ היגיון אלון לוזובסקי 01/10/26",d))
            check(!WeeklyCrosswordsFetcher.isRelevantTitle("תשבץ היגיון אלון לזובסקי 01/10/26",d))''')
p.write_text(s)
q=root/'app/src/main/java/com/example/hebrewcrossword/ActiveSources.kt'
a=q.read_text()
q.write_text(rep(a,'אלון לזובסקי','אלון לו?זובסקי'))
print('QA255: six legacy cases updated with active-source coverage; historical identifiers unchanged; spelling alias excluded')
