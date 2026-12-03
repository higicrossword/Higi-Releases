package com.example.hebrewcrossword

import kotlin.math.min

/** Review display only. One reference row height per source, never per word. */
internal object AdminCropReviewScaleV229 {
    fun referenceHeight(heights: List<Float>): Float? {
        val valid=heights.filter{it.isFinite() && it>0f}.sorted()
        if(valid.isEmpty())return null
        val m=valid.size/2
        return if(valid.size%2==1)valid[m] else (valid[m-1]+valid[m])/2f
    }
    fun baseScale(fit:Float,referencePx:Float,targetPx:Float,fitToWidth:Boolean):Float {
        val boundedFit=fit.takeIf{it.isFinite() && it>0f}?:.0001f
        if(fitToWidth)return boundedFit
        val readable=(targetPx/referencePx).takeIf{it.isFinite()&&it>0f}?.coerceAtMost(8f)?:boundedFit
        return min(boundedFit,readable)
    }
}
