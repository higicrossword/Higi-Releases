package com.example.hebrewcrossword
import org.junit.Assert.*
import org.junit.Test

class AdminCropReviewScaleV229Test {
    @Test fun singleWordAndLongerClueUseSameScaleWhenBothFit() {
        assertEquals(AdminCropReviewScaleV229.baseScale(10f,25f,60f,false),
            AdminCropReviewScaleV229.baseScale(3f,25f,60f,false),.0001f)
    }
    @Test fun onlyLongCluesShrinkToFit() {
        assertEquals(1.2f,AdminCropReviewScaleV229.baseScale(1.2f,25f,60f,false),.0001f)
    }
    @Test fun explicitFitWidthStillWorks() {
        assertEquals(10f,AdminCropReviewScaleV229.baseScale(10f,25f,60f,true),.0001f)
    }
    @Test fun referenceMedianIgnoresTallCombinedBox() {
        assertEquals(25f,AdminCropReviewScaleV229.referenceHeight(listOf(24f,25f,26f,100f,25f))!!,.0001f)
    }
    @Test fun invalidHeightsAreIgnored() {
        assertNull(AdminCropReviewScaleV229.referenceHeight(listOf(Float.NaN,0f,-2f)))
        assertEquals(24f,AdminCropReviewScaleV229.referenceHeight(listOf(23f,25f))!!,.0001f)
    }
}
