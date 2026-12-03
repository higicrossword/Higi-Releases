package com.example.hebrewcrossword

import org.junit.Assert.*
import org.junit.Test

class ClueEditorZoomPolicyV230Test {
    private fun viewport(w:Float,h:Float,cap:Float?=2f)=ImageViewport(w,h).apply {
        cluePreviewScaleLimit=cap
        configure(600f,700f,24f)
    }
    @Test fun representativeHeightIgnoresInvalidAndLargeBlocks(){
        assertEquals(25f,ClueEditorZoomPolicyV230.referenceHeight(1000f,listOf(24f,25f,26f,1000f,Float.NaN)),.0001f)
    }
    @Test fun oneWordAndShortMultiwordClueHaveEqualScale(){
        val short=viewport(80f,80f);val long=viewport(180f,80f)
        short.fitReadableClue(BoxF(6f,8f,74f,70f),10f,true)
        long.fitReadableClue(BoxF(6f,8f,174f,70f),10f,true)
        assertEquals(2f,short.scale,.0001f);assertEquals(short.scale,long.scale,.0001f)
    }
    @Test fun longClueShrinksToFit(){
        val v=viewport(600f,100f)
        v.fitReadableClue(BoxF(6f,8f,594f,90f),10f,true)
        assertTrue(v.scale<2f);assertTrue(v.scale*600f<=552.001f)
    }
    @Test fun explicitZoomCanExceedDefaultCap(){
        val v=viewport(80f,80f)
        v.fitReadableClue(BoxF(6f,8f,74f,70f),10f,true)
        v.zoomAt(1.5f,Vec2(300f,350f))
        assertEquals(3f,v.scale,.0001f)
    }
    @Test fun restoringSmallCropDoesNotExpandItToFullWidth(){
        val v=viewport(80f,80f)
        v.fitReadableClue(BoxF(6f,8f,74f,70f),10f,true)
        val state=v.snapshot()
        v.configure(580f,680f,24f);v.restore(state)
        assertEquals(2f,v.scale,.0001f)
    }
    @Test fun unrelatedViewerRetainsOriginalFitAndGeometry(){
        val v=viewport(80f,80f,null)
        val box=BoxF(6f,8f,74f,70f)
        v.fitWithinImageWidth(box,10f)
        assertTrue(v.scale>2f)
        val g=CropGeometry(80f,80f,box);val before=g.points.toList()
        v.zoomAt(1.2f,Vec2(300f,350f))
        assertEquals(before,g.points)
    }
}
