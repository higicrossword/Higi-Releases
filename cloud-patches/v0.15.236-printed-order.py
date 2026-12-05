from pathlib import Path
import hashlib,re,sys
root=Path(sys.argv[1])
base=root/'app/src/main/java/com/example/hebrewcrossword/pressreaderengine'
tests=root/'app/src/test/java/com/example/hebrewcrossword'
def read(name,digest):
    p=base/name
    data=p.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(data).hexdigest()==digest,(name,hashlib.sha256(data).hexdigest())
    return p,data.decode()
def once(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b,1)
def write(p,s):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(s,encoding='utf-8',newline='\n')

# Preserve the exact v235 engine in TEST sources only for differential tests.
legacy=tests/'pressreaderlegacyv235'
assert not legacy.exists()
for name in ['PressReaderClueText.kt','PressReaderClueAudit.kt','PressReaderBidiFallback.kt',
             'PressReaderGeneralParser.kt','PressReaderClueConsistency.kt','PressReaderParagraphAudit.kt']:
    source=(base/name).read_text(encoding='utf-8')
    assert source.startswith('package com.example.hebrewcrossword.pressreaderengine')
    write(legacy/name,source.replace('com.example.hebrewcrossword.pressreaderengine',
                                    'com.example.hebrewcrossword.pressreaderlegacyv235'))

# Only these observed publisher spellings are handled. A literal member of
# parliament in the clue body must never be silently rewritten.
helper=base/'PressReaderPrintOrderV236.kt'
assert not helper.exists()
write(helper,r'''
package com.example.hebrewcrossword.pressreaderengine

internal object PressReaderPrintOrderV236 {
    private val mirroredSpellingNote=Regex("""\)\s*כ(["״])ח\s*\(\s*$""")
    private val postEnumerationSpellingNote=Regex("""\(\s*ח(["״])כ\s*\)""")
    fun terminalBody(text:String):String = mirroredSpellingNote.replace(text){
        "(כ"+it.groupValues[1]+"ח)"
    }
    fun afterEnumeration(annotation:String):String = postEnumerationSpellingNote.replace(annotation){
        "(כ"+it.groupValues[1]+"ח)"
    }
    fun legacyMirroredTuple(raw:String):String =
        raw.split(',').map{it.trim()}.reversed().joinToString(",")
}
'''.lstrip())

p,s=read('PressReaderClueText.kt','8f68f28f198e37d9830ff580e391b31dd71f4d04c293015c63f312058b312798')
s=once(s,''' * The (3,2,5) tuple belongs to clue 1, visually printed (5,2,3).''',
         ''' * The (3,2,5) tuple belongs to clue 1. A fully formed numeric tuple
 * already has the publisher's printed left-to-right digit order. Preserve it.
 * Incomplete split-prefix sequences keep the historical recovery order until
 * that specific structure is independently verified against a printed issue.''')
s=once(s,'val cleanText=clue.replace(Regex("\\\\s+"), " ").trim()',
         'val cleanText=PressReaderPrintOrderV236.terminalBody(clue.replace(Regex("\\\\s+"), " ").trim())')
s=once(s,'''            // Numeric tuples in the publisher's logical text are stored right-to-left.
            // The printed visual tuple has the reversed part order. Single words are unchanged.
            val printed=parts.reversed()''',
         '''            // Ordinary complete tuples are already in printed order. The
            // legacy partial-prefix reconstruction is a different, ambiguous shape.
            val printed=if(next!=null && next.previousTuple?.endsWith(')')==false)
                parts.reversed() else parts''')
write(p,s)

p,s=read('PressReaderClueAudit.kt','5f3cd145a9d5b2b49c43a6ded8af6b2cda111668947241b881139924c1004dac')
s=once(s,'val annotation = boundary.groupValues[2].trim()',
         'val annotation = PressReaderPrintOrderV236.afterEnumeration(boundary.groupValues[2].trim())')
s=once(s,'''                // The raw inline tuple belongs to the previous clue. PressReader
                // stores multi-part tuples in inverse (logical vs visual) order.
                val printed = parts.reversed()''',
         '''                // A complete inline tuple has the same printed digit order
                // as an ordinary marked tuple. Do not reverse it.
                val printed = parts''')
write(p,s)

p,s=read('PressReaderBidiFallback.kt','73027f140dc7770f8a4bc06649e69f0e7d82b1342d00137cba3309e567966b0b')
# Normalize each exceptional shape exactly once. Retain v235 behavior for
# mirrored parentheses and legacy split-prefix fragments not visually verified.
s=once(s,'${previousParts.joinToString(",")}','${previousParts.reversed().joinToString(",")}')
s=once(s,'" ${LRE}(${parts.joinToString(",")})$PDF"','" ${LRE}(${parts.reversed().joinToString(",")})$PDF"')
for expression in ['leading.groupValues[3].replace(" ", "")','reversed.groupValues[2].replace(" ", "")','standalone.groupValues[1].replace(" ", "")']:
    s=once(s,expression,'PressReaderPrintOrderV236.legacyMirroredTuple('+expression.split('.replace(')[0]+')')
s=once(s,'''            val rawParts=m.groupValues[1].ifEmpty { m.groupValues[2] }
            "${LRE}.${m.groupValues[3]} (${rawParts.replace(" ", "")})$PDF"''',
         '''            val rawParts=m.groupValues[1].ifEmpty { m.groupValues[2] }
            val printed=if(m.groupValues[1].isEmpty())
                PressReaderPrintOrderV236.legacyMirroredTuple(rawParts)
            else rawParts.replace(" ", "")
            "${LRE}.${m.groupValues[3]} ($printed)$PDF"''')
s=once(s,'''                val suffix=trailingTuple.find(body)?:reversedTrailingTuple.find(body)''',
         '''                val ordinarySuffix=trailingTuple.find(body)
                val suffix=ordinarySuffix?:reversedTrailingTuple.find(body)''')
s=once(s,'''                        suffix.groupValues[1].split(',').map{it.trim().toInt()}.reversed()''',
         '''                        val parts=suffix.groupValues[1].split(',').map{it.trim().toInt()}
                        if(ordinarySuffix==null)parts.reversed() else parts''')
s=once(s,'next.previousParts?.reversed()?:run {','next.previousParts?:run {')
s=once(s,'body=body.replace(Regex("\\\\s+")," ").trim()',
         'body=PressReaderPrintOrderV236.terminalBody(body.replace(Regex("\\\\s+")," ").trim())')
write(p,s)

# Correct only old assertions that encoded the now-proven defect.
p=tests/'pressreaderengine/PressReaderAnnotatedBoundaryV231Test.kt'
s=p.read_text(encoding='utf-8')
s=once(s,r'assertEquals("מילים לבדיקה (ח\"כ) (4)",audit.experimental.first().text)',
         r'assertEquals("מילים לבדיקה (כ\"ח) (4)",audit.experimental.first().text)')
s=once(s,'assertEquals(listOf(3,4),a.experimental[0].printedParts)',
         'assertEquals(listOf(4,3),a.experimental[0].printedParts)')
s=once(s,'assertEquals("מילים לדוגמה (כ״ח) (דו״ש) (3,4)",a.experimental[0].text)',
         'assertEquals("מילים לדוגמה (כ״ח) (דו״ש) (4,3)",a.experimental[0].text)')
s=once(s,'assertEquals(listOf(3,2,2,4),a.experimental.first().printedParts)',
         'assertEquals(listOf(4,2,2,3),a.experimental.first().printedParts)')
s=once(s,'assertEquals(listOf(3,3,5),a.experimental.last().printedParts)',
         'assertEquals(listOf(5,3,3),a.experimental.last().printedParts)')
write(p,s)

p=tests/'pressreaderengine/PressReaderPrintedOrderV236Test.kt'
assert not p.exists()
write(p,Path(sys.argv[2]).read_text(encoding='utf-8'))
p=root/'app/build.gradle.kts'
g=p.read_text(encoding='utf-8')
g,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)385[ \t]*$',r'\g<1>386',g);assert n==1
g,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.235"[ \t]*$',r'\g<1>"0.15.236"',g);assert n==1
write(p,g)
print('QA_PRESSREADER_V236_PRINTED_ORDER_PATCHED')
