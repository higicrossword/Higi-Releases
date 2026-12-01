package com.example.hebrewcrossword

import android.content.Context
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.database.*
import org.json.JSONObject

/**
 * Active only for an opted-in, Google-linked user's currently open canonical solo puzzle.
 * Queued verified cells are persisted locally before sending; only absent children are patched.
 * All entry points and Firebase callbacks run on the activity/main thread.
 */
internal class PersonalProgressSync(
    context: Context,
    private val stillEnabled: (PersonalProgressPolicy.Scope)->Boolean,
    private val applyRemote: (PersonalProgressPolicy.Scope,Map<String,String>)->Boolean,
    private val report: (String)->Unit
) {
    private val prefs=context.applicationContext.getSharedPreferences("higi_personal_progress_queue_v1",Context.MODE_PRIVATE)
    private var scope:PersonalProgressPolicy.Scope?=null
    private var signature=""
    private var generation=0
    private var cells:DatabaseReference?=null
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
    private var warned=false

    fun activate(next:PersonalProgressPolicy.Scope, gridSignature:String) {
        if(scope==next && signature==gridSignature) return
        stop()
        if(!stillEnabled(next))return
        scope=next;signature=gridSignature
        pending=loadQueue(next)
        val g=generation
        val db=FirebaseDatabase.getInstance("https://higi-8b169-default-rtdb.europe-west1.firebasedatabase.app")
        cells=db.getReference(next.path)
        val info=db.getReference(".info/connected")
        connection=info
        val listener=object:ValueEventListener{
            override fun onDataChange(s:DataSnapshot){
                if(!current(g,next))return
                connected=s.getValue(Boolean::class.java)==true
                if(!connected){loaded=false;blocked=false;warned=false;detachCells();return}
                if(!checking&&!loaded){
                    checking=true
                    // A legacy/ambiguous physical node or different grid must fail closed.
                    db.getReference("canonicalPuzzles/${next.puzzleKey}/gridSignature").get()
                        .addOnCompleteListener{task->
                            if(!current(g,next))return@addOnCompleteListener
                            checking=false
                            if(!connected)return@addOnCompleteListener
                            if(!task.isSuccessful||task.result?.getValue(String::class.java)!=signature){
                                fail("לא ניתן לאמת את רשת התשבץ מול הענן; ההתקדמות נשמרת מקומית.")
                                return@addOnCompleteListener
                            }
                            attachCells(g,next)
                        }
                }else flush()
            }
            override fun onCancelled(error:DatabaseError){if(current(g,next))fail("הסנכרון אינו זמין; ההתקדמות נשמרת מקומית.")}
        }
        connectionListener=listener
        info.addValueEventListener(listener)
    }

    fun offerVerified(verified:Map<String,String>){
        val s=scope?:return
        if(!stillEnabled(s))return
        val next=PersonalProgressPolicy.mergePending(pending,verified,known)
        if(next!=pending){
            pending=next
            if(!saveQueue(s))return
        }
        flush()
    }

    fun stop(){
        generation++
        detachCells()
        connectionListener?.let{connection?.removeEventListener(it)}
        connectionListener=null;connection=null;cells=null;scope=null
        signature="";connected=false;loaded=false;checking=false;blocked=false
        known=emptyMap();pending=emptyMap();inFlight=emptyMap();warned=false
        // Do not purge Firebase's global pending writes: other Higi features use them.
        // A previously submitted write may complete; no new sync is started after stop().
    }

    private fun current(g:Int,s:PersonalProgressPolicy.Scope)=generation==g&&scope==s&&stillEnabled(s)
    private fun detachCells(){cellListener?.let{cells?.removeEventListener(it)};cellListener=null}
    private fun attachCells(g:Int,s:PersonalProgressPolicy.Scope){
        if(cellListener!=null)return
        val target=cells?:return
        val listener=object:ValueEventListener{
            override fun onDataChange(snapshot:DataSnapshot){
                if(!current(g,s))return
                val observed=linkedMapOf<String,String>()
                for(child in snapshot.children){
                    val id=child.key?:continue
                    val l=child.getValue(String::class.java)?:continue
                    if(PersonalProgressPolicy.validCell(id,l))observed[id]=l
                }
                // Firebase may emit optimistic local changes before the write is acknowledged.
                val confirmed=observed.filterKeys{it !in inFlight}
                val changed=confirmed.filter{(id,value)->known[id]!=value}
                known=known+confirmed
                val next=PersonalProgressPolicy.mergePending(pending,emptyMap(),known)
                if(next!=pending){pending=next;if(!saveQueue(s))return}
                loaded=true
                if(changed.isNotEmpty())applyRemote(s,changed)
                flush()
            }
            override fun onCancelled(error:DatabaseError){if(current(g,s))fail("אין הרשאה לסנכרון התשבץ; ההתקדמות נשמרת מקומית.")}
        }
        cellListener=listener
        target.addValueEventListener(listener)
    }

    private fun flush(){
        val s=scope?:return
        val target=cells?:return
        if(!connected||!loaded||blocked||inFlight.isNotEmpty()||!stillEnabled(s))return
        val uid=runCatching{FirebaseAuth.getInstance().currentUser?.uid}.getOrNull()
        if(uid!=s.uid)return
        val delta=PersonalProgressPolicy.delta(pending,known)
        if(delta.isEmpty())return
        if(!saveQueue(s))return
        inFlight=delta
        val g=generation
        target.updateChildren(delta.mapValues{it.value as Any}).addOnCompleteListener{task->
            if(!current(g,s))return@addOnCompleteListener
            val sent=inFlight;inFlight=emptyMap()
            if(task.isSuccessful){
                known=known+sent
                pending=PersonalProgressPolicy.mergePending(pending,emptyMap(),known)
                if(saveQueue(s))flush()
            }else{
                // Avoid retry storms or overwriting a conflicting verified value.
                // Keep the durable queue for the next explicit re-open/reconnect.
                fail("הסנכרון לא אושר בענן; ההתקדמות נשמרת מקומית.")
            }
        }
    }

    private fun loadQueue(s:PersonalProgressPolicy.Scope):Map<String,String> =
        runCatching{
            val j=JSONObject(prefs.getString(s.queueKey,"{}")?:"{}")
            j.keys().asSequence().mapNotNull{id->
                val value=j.optString(id)
                if(PersonalProgressPolicy.validCell(id,value))id to value else null
            }.toMap()
        }.getOrDefault(emptyMap())

    private fun saveQueue(s:PersonalProgressPolicy.Scope):Boolean{
        val e=prefs.edit()
        if(pending.isEmpty())e.remove(s.queueKey) else e.putString(s.queueKey,JSONObject(pending).toString())
        val ok=e.commit()
        if(!ok)fail("שמירת תור הסנכרון נכשלה; התשבץ נשאר שמור במכשיר.")
        return ok
    }

    private fun fail(message:String){
        blocked=true;loaded=false;detachCells()
        if(!warned){warned=true;report(message)}
    }
}
