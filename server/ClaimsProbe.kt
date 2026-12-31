package com.example.hebrewcrossword

// Synchronous in-memory Firebase double. No SDK, network or credentials.
object BuildConfig {
    const val VERSION_CODE = 1
    const val VERSION_NAME = "offline"
}
class DatabaseError { fun toException() = IllegalStateException() }
class MutableData(var value: Any?) {
    fun child(name: String) = MutableData((value as? Map<*, *>)?.get(name))
    @Suppress("UNCHECKED_CAST")
    fun <T> getValue(type: Class<T>): T? = value as? T
}
typealias DataSnapshot = MutableData

object Transaction {
    class Result(val ok: Boolean)
    fun success(data: MutableData) = Result(true)
    fun abort() = Result(false)
    interface Handler {
        fun doTransaction(data: MutableData): Result
        fun onComplete(error: DatabaseError?, committed: Boolean, snapshot: DataSnapshot?)
    }
}

class Memory {
    val nodes = mutableMapOf<String,Any?>()
    fun getReference(path: String) = Ref(path)
    inner class Ref(private val path: String) {
        fun runTransaction(handler: Transaction.Handler) {
            val data = MutableData(nodes[path])
            val ok = handler.doTransaction(data).ok
            if (ok) {
                if (data.value == null) nodes.remove(path) else nodes[path] = data.value
            }
            handler.onComplete(null, ok, MutableData(nodes[path]))
        }
    }
}
class Phone(val db: Memory, val user: String) {
    private fun authenticated(ok: (String,Memory)->Unit, fail: (Throwable)->Unit) = ok(user,db)
    // INSERT_PRIVATE_METHODS
    fun lock(key: String): Boolean {
        var result: Boolean? = null
        claimDecode(key) { result = it.getOrThrow().owned }
        return requireNotNull(result)
    }
    fun first(key: String): Boolean {
        var result: Boolean? = null
        claimFirstAiAttempt(key) { result = it.getOrThrow().owned }
        return requireNotNull(result)
    }
}

fun main() {
    for (line in System.`in`.bufferedReader().lineSequence()) {
        val (key, state) = line.split(" ")
        val suffix = CanonicalNodeRoute.hash(key)
        val processing = "canonicalProcessing/$suffix"
        val permanent = "canonicalAiAttempts/$suffix"
        val db = Memory()
        val phone = Phone(db, "phone")
        val other = Phone(db, "other")
        when (state) {
            "fresh" -> {
                check(phone.lock(key) && phone.first(key))
                check(!other.lock(key))
                other.releaseDecodeClaim(key)
                check(processing in db.nodes)
                phone.releaseDecodeClaim(key)
                check(processing !in db.nodes && permanent in db.nodes)
                check(!other.first(key))
            }
            "attempt" -> {
                db.nodes[permanent] = mapOf("uid" to "prior")
                check(!phone.first(key))
            }
            "locked", "expired" -> {
                val age = if (state == "expired") 121000L else 0L
                db.nodes[processing] = mapOf("uid" to "other","at" to System.currentTimeMillis()-age)
                check(phone.lock(key) == (state == "expired"))
            }
            else -> error("unknown test")
        }
        println("ok $suffix")
    }
}
