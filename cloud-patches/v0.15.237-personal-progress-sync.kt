package com.example.hebrewcrossword

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.database.*
import org.json.JSONObject

/**
 * Opt-in, Google-linked user's canonical solo puzzle. Existing per-UID,
 * physical canonical node and revision schema; no rule changes. Only verified
 * absent cells are sent, and the durable queue survives disconnects/stops.
 * Entry points, Firebase callbacks and timers run on the main thread.
 */
internal class PersonalProgressSync(
    context: Context,
    private val stillEnabled: (PersonalProgressPolicy.Scope)->Boolean,
    private val applyRemote: (PersonalProgressPolicy.Scope,Map<String,String>)->Boolean,
    private val report: (String)->Unit
) {
    private val prefs=context.applicationContext.getSharedPreferences("higi_personal_progress_queue_v1",Context.MODE_PRIVATE)
    private val timer=Handler(Looper.getMainLooper())
    private val warningGate=PersonalSyncDiagnosticsV237.WarningGate()
    private var scope:PersonalProgressPolicy.Scope?=null
    private var signature=""
    private var generation=0
    private var verifyToken=0L
    private var retryCount=0
    private var queueReady=false
    private var cells:DatabaseReference?=null
    private var canonical:DatabaseReference?=null
    private var connection:DatabaseReference?=null
    private var cellListener:ValueEventListener?=null
    private var connectionListener:ValueEventListener?=null
    private var connected=false
    private var loaded=false
    private var checking=false
    private var blocked=false
    private var known=emptyMap<String,String>()
    private var pending=emptyMap<String,String>()
    private var inFlight=emptyMap<String,String>()

    private fun trace(event:String,s:PersonalProgressPolicy.Scope,details:String="",warning:Boolean=false){
        // Only a compact canonical node, revision, fixed event codes, counts
        // and durations. Never log UID, queue key, path, letters or raw errors.
        val line="$event node=${DebugLog.compactId(s.puzzleKey)} revision=${s.revision} $details".trimEnd()
        if(warning)DebugLog.w("PERSONAL_SYNC",line) else DebugLog.i("PERSONAL_SYNC",line)
    }
    private fun signatureTag(value:String?):String=
        value?.takeIf{it.isNotBlank()}?.let{DebugLog.compactId(CanonicalNodeRoute.hash(it))}?:"missing"

    fun activate(next:PersonalProgressPolicy.Scope, gridSignature:String) {
        if(scope==next && signature==gridSignature) return
        stop()
        if(!stillEnabled(next))return
        scope=next;signature=gridSignature
        val restored=loadQueue(next)
        if(restored==null){
            fail(next,"QUEUE_READ_FAILED","שמירת ההתקדמות בענן אינה זמינה; התשבץ נשאר שמור במכשיר.")
            return
        }
        pending=restored;queueReady=true
        trace("ACTIVATE",next,"grid=${signatureTag(signature)} queued=${pending.size}")
        val g=generation
        val db=FirebaseDatabase.getInstance("https://higi-8b169-default-rtdb.europe-west1.firebasedatabase.app")
        cells=db.getReference(next.path)
        canonical=db.getReference("canonicalPuzzles/${next.puzzleKey}")
        val info=db.getReference(".info/connected")
        connection=info
        val listener=object:ValueEventListener{
            override fun onDataChange(s:DataSnapshot){
                if(!current(g,next))return
                val online=s.getValue(Boolean::class.java)==true
                val changed=online!=connected
                connected=online
                if(changed)trace("CONNECTION",next,"connected=$online queued=${pending.size} inFlight=${inFlight.size}")
                if(!connected){
                    verifyToken++;timer.removeCallbacksAndMessages(null)
                    loaded=false;checking=false;blocked=false;retryCount=0
                    detachCells()
                    return
                }
                if(changed){blocked=false;retryCount=0}
                if(!checking&&!loaded&&!blocked&&cellListener==null)verify(g,next) else flush()
            }
            override fun onCancelled(error:DatabaseError){
                if(current(g,next))fail(next,"CONNECTION_LISTENER_CANCELLED","הסנכרון אינו זמין; ההתקדמות נשמרת מקומית.","firebaseCode=${error.code}")
            }
        }
        connectionListener=listener
        info.addValueEventListener(listener)
    }

    private fun verify(g:Int,s:PersonalProgressPolicy.Scope){
        val target=canonical?:return
        if(!current(g,s)||!connected||checking||loaded||blocked||cellListener!=null)return
        checking=true
        val token=++verifyToken
        val started=SystemClock.elapsedRealtime()
        trace("VERIFY_BEGIN",s,"attempt=${retryCount+1} grid=${signatureTag(signature)}")
        fun complete(result:PersonalSyncDiagnosticsV237.Check,details:String){
            if(!current(g,s)||!connected||!checking||token!=verifyToken)return
            checking=false;timer.removeCallbacksAndMessages(null)
            val elapsed=SystemClock.elapsedRealtime()-started
            trace("VERIFY_RESULT",s,"status=${result.name} attempt=${retryCount+1} elapsedMs=$elapsed $details",
                result!=PersonalSyncDiagnosticsV237.Check.VERIFIED)
            if(result==PersonalSyncDiagnosticsV237.Check.VERIFIED){
                retryCount=0;blocked=false;attachCells(g,s);return
            }
            val delay=PersonalSyncDiagnosticsV237.retryDelay(result,retryCount)
            if(delay!=null){
                retryCount++;blocked=true
                trace("RETRY_SCHEDULED",s,"reason=${result.name} nextAttempt=${retryCount+1} delayMs=$delay")
                timer.postDelayed({
                    if(current(g,s)&&connected&&token==verifyToken){
                        blocked=false;verify(g,s)
                    }
                },delay)
                return
            }
            val message=when(result){
                PersonalSyncDiagnosticsV237.Check.PERMISSION_DENIED ->
                    "אין הרשאה לסנכרון התשבץ; ההתקדמות נשמרת מקומית."
                PersonalSyncDiagnosticsV237.Check.GRID_MISMATCH ->
                    "רשת התשבץ בענן שונה; ההתקדמות נשמרת מקומית."
                PersonalSyncDiagnosticsV237.Check.REVISION_MISMATCH ->
                    "גרסת התשבץ בענן השתנתה; ההתקדמות נשמרת מקומית."
                else -> "לא ניתן לאמת את התשבץ מול הענן; ההתקדמות נשמרת מקומית."
            }
            fail(s,result.name,message)
        }
        // Bound every verification, including an SDK task that never calls back.
        timer.postDelayed({complete(PersonalSyncDiagnosticsV237.Check.READ_TIMEOUT,"watchdog=true")},25_000L)
        // One snapshot: both signature AND revision must agree with the
        // authoritative physical canonical node previously resolved by the watch.
        target.get().addOnCompleteListener{task->
            if(!current(g,s)||!connected||!checking||token!=verifyToken)return@addOnCompleteListener
            if(!task.isSuccessful){
                val error=task.exception
                // Inspect error text only to classify it; never put it in logs.
                val message=error?.message.orEmpty().lowercase(java.util.Locale.ROOT)
                val permission=message.contains("permission denied")||message.contains("permission_denied")||message.contains("permission-denied")
                val timeout=error is java.net.SocketTimeoutException||message.contains("timeout")||message.contains("timed out")
                complete(PersonalSyncDiagnosticsV237.readFailure(permission,timeout),
                    "kind=${error?.javaClass?.simpleName?:"unknown"}")
                return@addOnCompleteListener
            }
            val snapshot=task.result
            val remoteSignature=snapshot?.child("gridSignature")?.value as? String
            val remoteRevision=(snapshot?.child("revision")?.value as? Number)?.toLong()
            val status=PersonalSyncDiagnosticsV237.check(snapshot?.exists()==true,remoteSignature,remoteRevision,signature,s.revision)
            complete(status,"remoteGrid=${signatureTag(remoteSignature)} remoteRevision=${remoteRevision?:"missing"}")
        }
    }

    fun offerVerified(verified:Map<String,String>){
        val s=scope?:return
        if(!stillEnabled(s)||!queueReady)return
        val next=PersonalProgressPolicy.mergePending(pending,verified,known)
        if(next!=pending){
            val before=pending.size
            pending=next
            if(!saveQueue(s))return
            trace("QUEUE_UPDATED",s,"before=$before queued=${pending.size} known=${known.size}")
        }
        flush()
    }

    fun stop(){
        scope?.let{trace("STOP",it,"queued=${pending.size} inFlight=${inFlight.size}")}
        generation++;verifyToken++;timer.removeCallbacksAndMessages(null)
        detachCells()
        connectionListener?.let{connection?.removeEventListener(it)}
        connectionListener=null;connection=null;cells=null;canonical=null;scope=null
        signature="";connected=false;loaded=false;checking=false;blocked=false;retryCount=0;queueReady=false
        known=emptyMap();pending=emptyMap();inFlight=emptyMap()
        // Never purge global Firebase writes or old revision queues.
    }

    private fun current(g:Int,s:PersonalProgressPolicy.Scope)=generation==g&&scope==s&&stillEnabled(s)
    private fun detachCells(){cellListener?.let{cells?.removeEventListener(it)};cellListener=null}
    private fun attachCells(g:Int,s:PersonalProgressPolicy.Scope){
        if(cellListener!=null)return
        val target=cells?:return
        trace("CELLS_LISTEN",s)
        val listener=object:ValueEventListener{
            override fun onDataChange(snapshot:DataSnapshot){
                if(!current(g,s)||!connected||cellListener!==this)return
                val observed=linkedMapOf<String,String>()
                var rejected=0
                for(child in snapshot.children){
                    val id=child.key
                    val l=child.value as? String
                    if(id!=null&&l!=null&&PersonalProgressPolicy.validCell(id,l))observed[id]=l
                    else rejected++
                }
                // Firebase may emit optimistic local changes before write acknowledgement.
                val confirmed=observed.filterKeys{it !in inFlight}
                val changed=confirmed.filter{(id,value)->known[id]!=value}
                if(!loaded||changed.isNotEmpty()||rejected>0)
                    trace("CELLS_READ",s,"observed=${observed.size} changed=${changed.size} rejected=$rejected optimistic=${observed.size-confirmed.size}")
                // A local disk failure must not mark remote cells as applied.
                if(changed.isNotEmpty()){
                    val applied=applyRemote(s,changed)
                    trace("APPLY_RESULT",s,"count=${changed.size} ok=$applied",!applied)
                    if(!applied){
                        fail(s,"LOCAL_APPLY_FAILED","לא ניתן לשמור את ההתקדמות שהתקבלה מהענן; התשבץ נשאר שמור במכשיר.")
                        return
                    }
                }
                known=known+confirmed
                val next=PersonalProgressPolicy.mergePending(pending,emptyMap(),known)
                if(next!=pending){pending=next;if(!saveQueue(s))return}
                loaded=true
                flush()
            }
            override fun onCancelled(error:DatabaseError){
                if(current(g,s)&&cellListener===this)
                    fail(s,"CELLS_LISTENER_CANCELLED","אין הרשאה לסנכרון התשבץ; ההתקדמות נשמרת מקומית.","firebaseCode=${error.code}")
            }
        }
        cellListener=listener
        target.addValueEventListener(listener)
    }

    private fun flush(){
        val s=scope?:return
        val target=cells?:return
        if(!queueReady||!connected||!loaded||blocked||inFlight.isNotEmpty()||!stillEnabled(s))return
        val uid=runCatching{FirebaseAuth.getInstance().currentUser?.uid}.getOrNull()
        if(uid!=s.uid){
            fail(s,"ACCOUNT_CHANGED","חשבון הסנכרון השתנה; ההתקדמות נשמרת מקומית.")
            return
        }
        val delta=PersonalProgressPolicy.delta(pending,known)
        if(delta.isEmpty())return
        if(!saveQueue(s))return
        inFlight=delta
        val g=generation
        val started=SystemClock.elapsedRealtime()
        trace("WRITE_BEGIN",s,"count=${delta.size} queued=${pending.size}")
        target.updateChildren(delta.mapValues{it.value as Any}).addOnCompleteListener{task->
            if(!current(g,s))return@addOnCompleteListener
            val sent=inFlight;inFlight=emptyMap()
            val elapsed=SystemClock.elapsedRealtime()-started
            if(task.isSuccessful){
                known=known+sent
                pending=PersonalProgressPolicy.mergePending(pending,emptyMap(),known)
                trace("WRITE_ACK",s,"count=${sent.size} queued=${pending.size} known=${known.size} elapsedMs=$elapsed")
                if(saveQueue(s))flush()
            }else{
                // Never auto-repeat a conflicting write. Retain the durable
                // queue and reconcile with the server on next verified reconnect.
                val error=task.exception
                val message=error?.message.orEmpty().lowercase(java.util.Locale.ROOT)
                val reason=when{
                    message.contains("permission denied")||message.contains("permission_denied")||message.contains("permission-denied")->"WRITE_PERMISSION_DENIED"
                    message.contains("timeout")||message.contains("timed out")->"WRITE_TIMEOUT"
                    else->"WRITE_FAILED"
                }
                fail(s,reason,"הסנכרון לא אושר בענן; ההתקדמות נשמרת מקומית.",
                    "count=${sent.size} elapsedMs=$elapsed kind=${error?.javaClass?.simpleName?:"unknown"}")
            }
        }
    }

    private fun loadQueue(s:PersonalProgressPolicy.Scope):Map<String,String>? =
        runCatching{
            val j=JSONObject(prefs.getString(s.queueKey,"{}")?:"{}")
            j.keys().asSequence().mapNotNull{id->
                val value=j.optString(id)
                if(PersonalProgressPolicy.validCell(id,value))id to value else null
            }.toMap()
        }.onFailure{trace("QUEUE_READ_FAILED",s,"kind=${it.javaClass.simpleName}",true)}.getOrNull()

    private fun saveQueue(s:PersonalProgressPolicy.Scope):Boolean{
        val e=prefs.edit()
        if(pending.isEmpty())e.remove(s.queueKey) else e.putString(s.queueKey,JSONObject(pending).toString())
        val ok=e.commit()
        if(!ok)fail(s,"QUEUE_COMMIT_FAILED","שמירת תור הסנכרון נכשלה; התשבץ נשאר שמור במכשיר.")
        return ok
    }

    private fun fail(s:PersonalProgressPolicy.Scope,reason:String,message:String,details:String=""){
        blocked=true;loaded=false;checking=false
        verifyToken++;timer.removeCallbacksAndMessages(null);detachCells()
        val notify=warningGate.allow(s.puzzleKey,SystemClock.elapsedRealtime())
        trace("BLOCKED",s,"reason=$reason queued=${pending.size} inFlight=${inFlight.size} notify=$notify $details",true)
        if(notify)report(message)
    }
}
