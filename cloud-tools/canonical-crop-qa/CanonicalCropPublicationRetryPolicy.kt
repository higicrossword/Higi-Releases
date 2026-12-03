package com.example.hebrewcrossword

/**
 * Local completeness is not proof of a committed canonical crop write.
 * The caller supplies canonical occupancy from a matching snapshot only.
 * Unknown snapshot preserves the legacy local backfill behavior.
 */
internal object CanonicalCropPublicationRetryPolicy {
    const val LOCAL_COOLDOWN_MS = 21_600_000L
    const val CANONICAL_COOLDOWN_MS = 300_000L

    data class Plan<K>(
        val localMissing: Set<K>,
        val canonicalMissing: Set<K>?
    ) {
        val work: Set<K> get() = localMissing + canonicalMissing.orEmpty()
        val cooldownMs: Long get() =
            if (canonicalMissing?.isNotEmpty() == true) CANONICAL_COOLDOWN_MS
            else LOCAL_COOLDOWN_MS

        fun uploadKeys(
            localAdditions: Set<K>,
            trustedOcr: Set<K>,
            manualNow: Set<K>
        ): Set<K> =
            (canonicalMissing ?: localAdditions).intersect(trustedOcr) - manualNow
    }

    fun <K> missingCanonical(
        expected: Set<K>, localManual: Set<K>, occupiedCanonical: Set<K>
    ): Set<K> = expected - localManual - occupiedCanonical

    fun <K> plan(localMissing: Set<K>, canonicalMissing: Set<K>?): Plan<K> =
        Plan(localMissing, canonicalMissing)
}
