#!/usr/bin/env python3
"""Only clue-assist initial/reset zoom, opt-in viewport cap; no crop coordinate writes."""
from pathlib import Path
import hashlib,re,shutil,sys
root=Path(sys.argv[1]); here=Path(__file__).resolve().parent
pkg=root/'app/src/main/java/com/example/hebrewcrossword'
testpkg=root/'app/src/test/java/com/example/hebrewcrossword'
pins={'ClueEditorDialog.kt':'16f9621114f4266e4c554123341a086dd125f0e8904435c4779713d99125f578',
      'CropOverlayView.kt':'51e46e5e27ea39ac14eac0f97ca8dcf549efad8efcbf7d30ae9ff7c45dc1bc18',
      'CropGeometry.kt':'db8f1ee5e4a952ea16f8b024cfb7f0b4a326b5f835efc3fd717ea558d92736b5'}
for name,sha in pins.items():
    assert hashlib.sha256((pkg/name).read_bytes()).hexdigest()==sha,'SOURCE_DRIFT_'+name

def once(s,a,b,label):
    assert s.count(a)==1,'ANCHOR_'+label
    return s.replace(a,b,1)

def append_arg(s,start,arg):
    # Match a call/declaration's balanced parentheses while skipping quoted
    # strings, character literals and comments; leave all old arguments intact.
    i=s.index('(',start); depth=0
    while i<len(s):
        if s.startswith('//',i):
            end=s.find('\n',i);i=len(s) if end<0 else end+1;continue
        if s.startswith('/*',i):
            end=s.find('*/',i+2);assert end>=0;i=end+2;continue
        if s.startswith('"""',i):
            end=s.find('"""',i+3);assert end>=0;i=end+3;continue
        ch=s[i]
        if ch in ('"',"'"):
            q=ch;i+=1
            while i<len(s):
                if s[i]=='\\':i+=2;continue
                if s[i]==q:i+=1;break
                i+=1
            continue
        if ch=='(':depth+=1
        elif ch==')':
            depth-=1
            if depth==0:
                prev=i
                while prev>start and s[prev-1].isspace():prev-=1
                sep='' if s[prev-1]==',' else ','
                return s[:prev]+sep+'\n            '+arg+s[prev:]
        i+=1
    raise AssertionError('unclosed argument list')

p=pkg/'CropGeometry.kt';s=p.read_text(encoding='utf-8')
s=once(s,'    val minScale get() = min((width - padding * 2).coerceAtLeast(1f) / imageWidth, (height - padding * 2).coerceAtLeast(1f) / imageHeight)',
'''    // Null for all existing image/crop viewers; set only by ClueAssistDialog.
    var cluePreviewScaleLimit:Float?=null
    val minScale get() = min(
        min((width - padding * 2).coerceAtLeast(1f) / imageWidth, (height - padding * 2).coerceAtLeast(1f) / imageHeight),
        cluePreviewScaleLimit?.takeIf{it.isFinite()&&it>0f}?:Float.POSITIVE_INFINITY)''','OPT_IN_MINIMUM')
s=once(s,'    fun fit(box: BoxF, maxZoom: Float = 20f) {',
'''    /** Fit the printed clue at a representative, source-pixel scale. Only
     * the starting/reset scale is capped; explicit pan and pinch remain available. */
    fun fitReadableClue(box:BoxF,maxZoom:Float=20f,widthSafe:Boolean=false){
        val cap=cluePreviewScaleLimit?.takeIf{it.isFinite()&&it>0f}
        if(cap==null){
            if(widthSafe)fitWithinImageWidth(box,maxZoom) else fit(box,maxZoom)
            return
        }
        val zoomLimit=maxZoom.takeIf{it.isFinite()&&it>=1f}?.coerceAtMost(20f)?:20f
        val usableWidth=(width-padding*2).coerceAtLeast(1f)
        val usableHeight=(height-padding*2).coerceAtLeast(1f)
        val targetWidth=if(widthSafe)max(imageWidth,box.width) else box.width
        val wanted=min(usableWidth/targetWidth.coerceAtLeast(1f),usableHeight/box.height.coerceAtLeast(1f))
        scale=min(wanted,cap).coerceIn(minScale,minScale*zoomLimit)
        offset=Vec2(width/2-box.center.x*scale,height/2-box.center.y*scale)
        clamp()
    }

    fun fit(box: BoxF, maxZoom: Float = 20f) {''','READABLE_CLUE_FIT')
p.write_text(s,encoding='utf-8',newline='\n')

p=pkg/'CropOverlayView.kt';s=p.read_text(encoding='utf-8')
s=once(s,'    var fitClueWidthOnLayout = false',
'''    var fitClueWidthOnLayout = false
    fun setClueReadableReference(referenceHeightPx:Float){
        viewport.cluePreviewScaleLimit=ClueEditorZoomPolicyV230.readableScale(referenceHeightPx,dp(30f))
    }''','VIEWER_OPT_IN')
s=once(s,'        if(fitClueWidthOnLayout)viewport.fitWithinImageWidth(focus,initialMaxZoom)',
'''        if(viewport.cluePreviewScaleLimit!=null)
            viewport.fitReadableClue(focus,initialMaxZoom,fitClueWidthOnLayout)
        else if(fitClueWidthOnLayout)viewport.fitWithinImageWidth(focus,initialMaxZoom)''','INITIAL_FOCUS')
s=once(s,'if(fitClueWidthOnLayout && !userAdjustedPreview && pendingViewportState==null)',
       'if((fitClueWidthOnLayout || viewport.cluePreviewScaleLimit!=null) && !userAdjustedPreview && pendingViewportState==null)','LAYOUT')
s=once(s,'        viewport.fitWithinImageWidth(box,maxZoom)\n        changed()',
'''        if(viewport.cluePreviewScaleLimit!=null)
            viewport.fitReadableClue(box,maxZoom,fitClueWidthOnLayout)
        else viewport.fitWithinImageWidth(box,maxZoom)
        changed()''','RESET_FOCUS')
p.write_text(s,encoding='utf-8',newline='\n')

p=pkg/'ClueEditorDialog.kt';s=p.read_text(encoding='utf-8')
s=once(s,'            val physical=if(verified)physicalRows(key) else emptyList()',
'''            val physical=if(verified)physicalRows(key) else emptyList()
            val readableReferenceHeight=ClueEditorZoomPolicyV230.referenceHeight(bitmap.width.toFloat(),
                allRows.flatMap{physicalRows(it.key)}.map{it.height})''','PUZZLE_REFERENCE')
s=append_arg(s,s.index('child=ClueAssistDialog(context,bitmap,'),'readableClueReferenceHeightPx=readableReferenceHeight')
s=append_arg(s,s.index('class ClueAssistDialog('),'private val readableClueReferenceHeightPx:Float?=null')
s=once(s,'    private val rowPairMode = physicalRows.isNotEmpty() || (focus.width >= bitmap.width*.10f && focus.height <= bitmap.height*.12f)',
'''    private val rowPairMode = physicalRows.isNotEmpty() || (focus.width >= bitmap.width*.10f && focus.height <= bitmap.height*.12f)
    private val readableReferenceHeight=readableClueReferenceHeightPx?:
        ClueEditorZoomPolicyV230.referenceHeight(bitmap.width.toFloat(),physicalRows.map{it.height})''','REFERENCE_FALLBACK')
s=once(s,'                fitClueWidthOnLayout=true\n                contentDescription="שורות ההגדרה במקור',
'''                fitClueWidthOnLayout=true
                setClueReadableReference(readableReferenceHeight)
                contentDescription="שורות ההגדרה במקור''','INITIAL_PREPARED_VIEWER')
# Match indentation independently for the rebuilt preview after manual selection.
a='fitClueWidthOnLayout=true\n                    contentDescription="ההגדרה שסומנה ידנית במקור"'
if a not in s:
    pattern=r'(?m)^([ \t]*)fitClueWidthOnLayout=true\n\1contentDescription="ההגדרה שסומנה ידנית במקור"'
    s,n=re.subn(pattern,lambda m:m.group(1)+'fitClueWidthOnLayout=true\n'+m.group(1)+'setClueReadableReference(readableReferenceHeight)\n'+m.group(1)+'contentDescription="ההגדרה שסומנה ידנית במקור"',s)
    assert n==1,'ANCHOR_REBUILT_VIEWER'
else:
    s=once(s,a,'fitClueWidthOnLayout=true\n                    setClueReadableReference(readableReferenceHeight)\n                    contentDescription="ההגדרה שסומנה ידנית במקור"','REBUILT_VIEWER')
s=once(s,'val image=CropOverlayView(context, bitmap, initial, focus, CLUE_MAX_INITIAL_ZOOM).apply { panOnly = true; showSelection = false }',
'''val image=CropOverlayView(context, bitmap, initial, focus, CLUE_MAX_INITIAL_ZOOM).apply {
                panOnly = true; showSelection = false
                setClueReadableReference(readableReferenceHeight)
            }''','DIRECT_SOURCE_VIEWER')
assert s.count('setClueReadableReference(readableReferenceHeight)')==3
assert 'SourceImageDialog(context,bitmap)' in s
assert 'child=CropDialog(context,bitmap,initial,' in s
p.write_text(s,encoding='utf-8',newline='\n')
for name,dest in [('ClueEditorZoomPolicyV230.kt',pkg),('ClueEditorZoomPolicyV230Test.kt',testpkg)]:
    assert not (dest/name).exists()
    shutil.copyfile(here/name,dest/name)
print('QA_V230_EDITOR_INITIAL_AND_RESET_ZOOM_UNIFORM_REFERENCE')
print('QA_V230_EDITOR_ONLY_VIEWPORT_OPT_IN_NO_CROP_GEOMETRY_OR_OCR_CHANGE')
