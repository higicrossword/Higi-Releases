package com.example.hebrewcrossword

/** Review selection is independent of canonical occupancy. Bulk upload never replaces
 * an existing canonical region, evidence, manual edit, or explicit approval. */
internal object AdminCropBulkApprovalV230 {
    fun <K> reviewKeys(
        expected: List<K>,
        approved: Set<K>,
        eligible: Set<K>
    ): Set<K> = expected.filterTo(linkedSetOf()) { it !in approved && it in eligible }

    fun <K> publishKeys(
        approved: Set<K>,
        bulkApproved: Set<K>,
        occupiedCanonical: Set<K>
    ): Set<K> = approved.filterTo(linkedSetOf()) {
        it !in bulkApproved || it !in occupiedCanonical
    }

    fun canReview(
        trusted: Boolean,
        manuallyEdited: Boolean,
        valid: Boolean,
        hardBlocked: Boolean,
        previewOnly: Boolean,
        needsReview: Boolean,
        uncertain: Boolean
    ): Boolean = valid && !hardBlocked &&
        (trusted || manuallyEdited) &&
        (!previewOnly || manuallyEdited) &&
        (!needsReview || (manuallyEdited && uncertain))
}
