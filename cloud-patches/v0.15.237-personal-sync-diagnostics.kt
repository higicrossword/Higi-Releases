package com.example.hebrewcrossword

/** Pure routing, verification and notification policy. Never contains solution text. */
internal object PersonalSyncDiagnosticsV237 {
    private val nodePattern=Regex("^[0-9a-f]{64}$")
    data class Route(val puzzleId:String,val nodeKey:String,val signature:String,val revision:Long)
    enum class Check {
        VERIFIED, READ_FAILED, PERMISSION_DENIED, READ_TIMEOUT, CANONICAL_MISSING,
        SIGNATURE_MISSING, GRID_MISMATCH, REVISION_MISSING, REVISION_MISMATCH
    }
    fun usable(route:Route?,id:String,signature:String,revision:Long):Boolean =
        route!=null && route.puzzleId==id && nodePattern.matches(route.nodeKey) &&
            signature.isNotBlank() && route.signature==signature &&
            revision in 1..999999999999999L && route.revision==revision

    fun check(exists:Boolean,remoteSignature:String?,remoteRevision:Long?,
              signature:String,revision:Long):Check = when {
        !exists -> Check.CANONICAL_MISSING
        remoteSignature.isNullOrBlank() -> Check.SIGNATURE_MISSING
        remoteSignature!=signature -> Check.GRID_MISMATCH
        remoteRevision==null || remoteRevision<=0L -> Check.REVISION_MISSING
        remoteRevision!=revision -> Check.REVISION_MISMATCH
        else -> Check.VERIFIED
    }

    fun readFailure(permission:Boolean,timeout:Boolean):Check = when{
        permission -> Check.PERMISSION_DENIED
        timeout -> Check.READ_TIMEOUT
        else -> Check.READ_FAILED
    }
    fun retryDelay(reason:Check,used:Int):Long? {
        if(reason!=Check.READ_FAILED && reason!=Check.READ_TIMEOUT)return null
        return when(used){0->3_000L;1->15_000L;else->null}
    }

    /** Survives reconnect, scope revision changes and activity onStop/onStart. */
    class WarningGate(private val intervalMs:Long=300_000L){
        private val last=linkedMapOf<String,Long>()
        init{require(intervalMs>0)}
        fun allow(puzzleKey:String,nowMs:Long):Boolean{
            val previous=last[puzzleKey]
            if(previous!=null && nowMs>=previous && nowMs-previous<intervalMs)return false
            last.remove(puzzleKey)
            last[puzzleKey]=nowMs
            while(last.size>64)last.remove(last.keys.first())
            return true
        }
    }
}
