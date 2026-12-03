package com.example.hebrewcrossword

import org.junit.Assert.*
import org.junit.Test

class AdminCropBulkApprovalV230Test {
    private val p=AdminCropBulkApprovalV230
    private val all=(1..16).toList()
    @Test fun allSixteenCanBeApprovedWhenAlreadyStoredLocallyOrRemotely() {
        assertEquals(all.toSet(),p.reviewKeys(all,emptySet(),all.toSet()))
    }
    @Test fun localCompletenessDoesNotPreventMissingCanonicalUpload() {
        val marked=p.reviewKeys(all,emptySet(),all.toSet())
        assertEquals(all.toSet(),p.publishKeys(marked,marked,emptySet()))
    }
    @Test fun completeCanonicalAllowsReviewButNoBulkOverwrite() {
        val marked=p.reviewKeys(all,emptySet(),all.toSet())
        assertTrue(p.publishKeys(marked,marked,all.toSet()).isEmpty())
    }
    @Test fun partialCanonicalOnlyUploadsMissing() {
        val marked=all.toSet()
        assertEquals(setOf(13,14,15,16),p.publishKeys(marked,marked,(1..12).toSet()))
    }
    @Test fun explicitIndividualApprovalRetainsExistingCorrectionPath() {
        assertEquals(setOf(1,4),p.publishKeys(setOf(1,2,3,4),setOf(2,3,4),setOf(1,2,3)))
    }
    @Test fun alreadyApprovedAndIneligibleNotAddedAgain() {
        assertEquals(setOf(2,4),p.reviewKeys(all,setOf(1,3),setOf(1,2,3,4)))
    }
    @Test fun safeTrustedAndExplicitEditedAreEligible() {
        assertTrue(p.canReview(true,false,true,false,false,false,false))
        assertTrue(p.canReview(false,true,true,false,true,true,true))
    }
    @Test fun blockedInvalidUntrustedOrUnresolvedRemainExcluded() {
        assertFalse(p.canReview(true,false,true,true,false,false,false))
        assertFalse(p.canReview(true,false,false,false,false,false,false))
        assertFalse(p.canReview(false,false,true,false,false,false,false))
        assertFalse(p.canReview(true,false,true,false,true,false,false))
        assertFalse(p.canReview(true,false,true,false,false,true,false))
        assertFalse(p.canReview(false,true,true,false,false,true,false))
    }
}
