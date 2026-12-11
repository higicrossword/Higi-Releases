from pathlib import Path
import sys,re
root=Path(sys.argv[1])
patches=Path(sys.argv[2])
base=root/'app/src/main/java/com/example/hebrewcrossword/pressreaderengine'
tests=root/'app/src/test/java/com/example/hebrewcrossword/pressreaderengine'

def once(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b,1)
def write(p,s):
    p.write_text(s,encoding='utf-8',newline='\n')

# Preserve all v236 order policies: ordinary tuples retain order, mirrored
# tuples use the existing legacy normalization. Only add two fully matched
# mixed LRE shapes; no broad stripping of letters, digits or unknown spans.
p=base/'PressReaderBidiFallback.kt'
s=p.read_text(encoding='utf-8')
a='    private val backwardsOnly=Regex('
s=once(s,a,r'''    // In the 11 Dec structure a literal number after a mirrored tuple
    // belongs to the preceding clue, analogous to afterEnumerationNumber.
    private val trailingMirroredNumber=Regex("^\\.([1-9][0-9]{0,2})\\s+\\)\\s*($tupleContent)\\s*\\(\\s+([0-9]{1,5})$")
    // A single ASCII letter before the marker is retained as the next
    // clue's prefix, analogous to the existing prefixedDigit shape.
    private val leadingMirroredLetter=Regex("^([A-Za-z])\\s+\\.([1-9][0-9]{0,2})\\s+\\)\\s*($tupleContent)\\s*\\($")
'''+a)
s=once(s,'            val leading=prefixedDigit.matchEntire(value)',
         '''            val leading=prefixedDigit.matchEntire(value)
            val leadingLetter=leadingMirroredLetter.matchEntire(value)
            val trailingMirrored=trailingMirroredNumber.matchEntire(value)''')
s=once(s,'''                trailing!=null -> {''',r'''                leadingLetter!=null -> {
                    actions+="leading_text_ascii_letter"
                    "${LRE}.${leadingLetter.groupValues[2]} (${PressReaderPrintOrderV236.legacyMirroredTuple(leadingLetter.groupValues[3])})$PDF ${leadingLetter.groupValues[1]}"
                }
                trailingMirrored!=null -> {
                    actions+="trailing_text_number_mirrored_tuple"
                    "${trailingMirrored.groupValues[3]} ${LRE}.${trailingMirrored.groupValues[1]} (${PressReaderPrintOrderV236.legacyMirroredTuple(trailingMirrored.groupValues[2])})$PDF"
                }
                trailing!=null -> {''')
# The terminal dotted mirrored group is already accepted. Do not discard its
# punctuation or change the legacy orientation without printed-page evidence.
write(p,s)
p=tests/'PressReaderMixedSpanV238Test.kt'
assert not p.exists()
write(p,(patches/'v0.15.238-mixed-span-tests.kt').read_text(encoding='utf-8'))
p=root/'app/build.gradle.kts'
g=p.read_text(encoding='utf-8')
g,n=re.subn(r'(?m)^([ \t]*versionCode[ \t]*=[ \t]*)387[ \t]*$',r'\g<1>388',g);assert n==1
g,n=re.subn(r'(?m)^([ \t]*versionName[ \t]*=[ \t]*)"0\.15\.237"[ \t]*$',r'\g<1>"0.15.238"',g);assert n==1
write(p,g)
print('QA_PRESSREADER_V238_MIXED_SPAN_PATCHED')
