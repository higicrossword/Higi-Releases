package com.example.hebrewcrossword

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class CanonicalCropPublicationRetryPolicyTest {
    private val expected = setOf("H_1", "H_5", "V_1", "V_2")
    private val policy = CanonicalCropPublicationRetryPolicy

    @Test fun locallyCompleteButCanonicalEmptyStillDoesWork() {
        val remote = policy.missingCanonical(expected, emptySet(), emptySet())
        val p = policy.plan(emptySet(), remote)
        assertEquals(expected, p.work)
        assertEquals(expected, p.uploadKeys(emptySet(), expected, emptySet()))
        assertEquals(policy.CANONICAL_COOLDOWN_MS, p.cooldownMs)
    }

    @Test fun failedUploadCanRetryAfterLocalSave() {
        val initial = policy.plan(expected, expected)
        assertEquals(expected, initial.uploadKeys(expected, expected, emptySet()))
        val retry = policy.plan(emptySet(), expected)
        assertEquals(expected, retry.work)
        assertEquals(expected, retry.uploadKeys(emptySet(), expected, emptySet()))
    }

    @Test fun preservesOccupiedAndLocalManualKeys() {
        val remote = policy.missingCanonical(expected, setOf("H_1"), setOf("V_1"))
        val p = policy.plan(emptySet(), remote)
        assertEquals(setOf("H_5", "V_2"), p.work)
        assertEquals(setOf("V_2"), p.uploadKeys(emptySet(), expected, setOf("H_5")))
    }

    @Test fun existingCanonicalPreventsUnnecessaryUpload() {
        val p = policy.plan(setOf("H_1"), emptySet())
        assertEquals(setOf("H_1"), p.work)
        assertTrue(p.uploadKeys(setOf("H_1"), expected, emptySet()).isEmpty())
        assertEquals(policy.LOCAL_COOLDOWN_MS, p.cooldownMs)
    }

    @Test fun unknownSnapshotKeepsLegacyLocalBackfill() {
        val p = policy.plan(setOf("H_1", "H_5"), null)
        assertEquals(setOf("H_1", "H_5"), p.work)
        assertEquals(setOf("H_5"), p.uploadKeys(setOf("H_5"), expected, emptySet()))
        assertEquals(policy.LOCAL_COOLDOWN_MS, p.cooldownMs)
    }

    @Test fun neverUploadsUntrustedOcr() {
        val p = policy.plan(emptySet(), expected)
        assertEquals(setOf("V_1"), p.uploadKeys(emptySet(), setOf("V_1"), emptySet()))
    }

    @Test fun completeLocalAndCanonicalRequireNoWork() {
        val p = policy.plan(emptySet<String>(), emptySet())
        assertTrue(p.work.isEmpty())
        assertTrue(p.uploadKeys(emptySet(), expected, emptySet()).isEmpty())
    }

    @Test fun newCanonicalSnapshotAfterConcurrentWriteSkipsThatKey() {
        val before = policy.plan(emptySet(), expected)
        val after = policy.plan(emptySet(), policy.missingCanonical(expected, emptySet(), setOf("H_1")))
        assertEquals(expected, before.work)
        assertEquals(expected - "H_1", after.uploadKeys(emptySet(), expected, emptySet()))
    }
}
