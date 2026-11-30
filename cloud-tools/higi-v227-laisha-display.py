from pathlib import Path
import sys,re
root=Path(sys.argv[1])
p=root/'app/src/main/java/com/example/hebrewcrossword/MainActivity.kt'
s=p.read_text(encoding='utf-8')
old='val dekelSegments=DekelReviewIdentity.seriesForTitle(activePuzzleTitle)!=null'
new=old+' || LaishaReviewV225.matchesKey(canonicalIndex.issueKey(cw.puzzleId).orEmpty())'
assert s.count(old)==1
s=s.replace(old,new)
p.write_text(s,encoding='utf-8',newline='\n')
p=root/'app/build.gradle.kts'
s=p.read_text(encoding='utf-8')
s,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)376[ \t]*$',r'\g<1>377',s);assert n==1
s,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.226"[ \t]*$',r'\g<1>"0.15.227"',s);assert n==1
p.write_text(s,encoding='utf-8',newline='\n')
print('v227: exact Laisha issue uses existing physical segment display; no persistence changes')
