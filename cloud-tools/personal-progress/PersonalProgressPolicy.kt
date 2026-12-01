package com.example.hebrewcrossword

/** Immutable, per-UID, per-canonical-revision verified progress. No network access. */
internal object PersonalProgressPolicy {
    private val keyPattern = Regex("^[0-9a-f]{64}$")
    private val cellPattern = Regex("^([0-9]|[1-3][0-9])_([0-9]|[1-3][0-9])$")
    data class Scope(val uid: String, val puzzleKey: String, val revision: Long) {
        init {
            require(uid.isNotBlank() && uid.none { it in ".#$[]/" })
            require(keyPattern.matches(puzzleKey))
            require(revision in 1..999999999999999L)
        }
        val path: String get() = "userProgress/$uid/$puzzleKey/$revision/cells"
        val queueKey: String get() = "$uid:$puzzleKey:$revision"
    }

    fun letter(s: String): String? {
        if (s.length != 1 || s[0] !in 'א'..'ת') return null
        return when(s[0]) {
            'ך' -> "כ"; 'ם' -> "מ"; 'ן' -> "נ"; 'ף' -> "פ"; 'ץ' -> "צ"; else -> s
        }
    }

    fun validCell(id: String, value: String): Boolean =
        cellPattern.matches(id) && letter(value) == value

    /** Input must be the exact logical entry in physical cell order. */
    fun verifiedEntry(cells: List<Pair<String,String>>, normalizedExpected: String?): Map<String,String> {
        if (normalizedExpected.isNullOrEmpty() || cells.isEmpty() || cells.size != normalizedExpected.length) return emptyMap()
        val result=linkedMapOf<String,String>()
        for ((id,value) in cells) {
            val l=letter(value) ?: return emptyMap()
            if (!validCell(id,l) || result.put(id,l)!=null) return emptyMap()
        }
        return if (result.values.joinToString("") == normalizedExpected) result else emptyMap()
    }

    /** Only absent cells, never overwrite an acknowledged or currently submitted cell. */
    fun delta(verified: Map<String,String>, acknowledged: Map<String,String>, inFlight: Map<String,String> = emptyMap()): Map<String,String> =
        verified.filter { (id,value) -> validCell(id,value) && id !in acknowledged && id !in inFlight }

    /** Keep a queued verified value immutable until acknowledged by the cloud. */
    fun mergePending(pending: Map<String,String>, verified: Map<String,String>, acknowledged: Map<String,String>): Map<String,String> {
        val result=linkedMapOf<String,String>()
        for ((id,value) in pending) if (validCell(id,value) && id !in acknowledged) result[id]=value
        for ((id,value) in delta(verified,acknowledged,result)) result[id]=value
        return result
    }
}
