package com.example.hebrewcrossword

internal object ClueEditorZoomPolicyV230 {
    fun referenceHeight(sourceWidth:Float, rowHeights:List<Float>):Float {
        val w=sourceWidth.takeIf{it.isFinite()&&it>0f}?:1000f
        val rows=rowHeights.filter{it.isFinite() && it>=w*.004f && it<=w*.08f}.sorted()
        return if(rows.isNotEmpty()) rows[rows.size/2] else (w*.025f).coerceAtLeast(1f)
    }
    fun readableScale(referencePx:Float,targetPx:Float):Float =
        (targetPx.coerceAtLeast(1f)/referencePx.coerceAtLeast(1f)).coerceIn(.0001f,8f)
}
