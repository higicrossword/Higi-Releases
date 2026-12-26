from pathlib import Path
import sys,re
root=Path(sys.argv[1])
base=root/'app/src/main/java/com/example/hebrewcrossword'
tests=root/'app/src/test/java/com/example/hebrewcrossword'
(base/'AuthRecovery240.kt').write_text(r'''package com.example.hebrewcrossword

import com.google.android.gms.tasks.Task
import com.google.android.gms.tasks.Tasks
import com.google.firebase.auth.AuthResult
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.FirebaseAuthException
import com.google.firebase.auth.GetTokenResult
import com.google.firebase.database.DatabaseException
import android.os.SystemClock

internal class Flight240<T>(private val finished:(T)->Boolean) {
    private var active:T?=null
    @Synchronized fun get(start:()->T):T {
        active?.let { if(!finished(it))return it }
        return start().also { active=it }
    }
    @Synchronized fun clear(value:T){ if(active===value)active=null }
}

internal object AuthRecovery240 {
    private val login=Flight240<Task<AuthResult>>{it.isComplete}
    private val tokens=mutableMapOf<String,Task<GetTokenResult>>()
    private val forcedAt=mutableMapOf<String,Long>()
    fun mayRetry(denied:Boolean,attempt:Int,expected:String,current:String?)=
        denied && attempt==0 && expected.isNotBlank() && current==expected
    private fun detail(e:Exception?)= (e?.javaClass?.simpleName?:"none")+" code="+
        ((e as? FirebaseAuthException)?.errorCode ?: if(denied(e))"PERMISSION_DENIED" else "other")
    private fun denied(e:Exception?)=e!=null && (
        (e is DatabaseException && e.message?.contains("permission denied",true)==true) ||
        e.message?.trim()?.equals("Permission denied",true)==true
    )
    fun signIn(auth:FirebaseAuth):Task<AuthResult> = login.get {
        if(auth.currentUser!=null) Tasks.forException<AuthResult>(IllegalStateException("Identity changed during sign-in"))
        else {
            DebugLog.i("AUTH240","anonymous start")
            auth.signInAnonymously().addOnCompleteListener { t->
                login.clear(t)
                DebugLog.i("AUTH240","anonymous ok="+t.isSuccessful+" uid="+DebugLog.compactId(auth.currentUser?.uid)+" "+detail(t.exception))
            }
        }
    }
    @Synchronized private fun refresh(auth:FirebaseAuth,uid:String):Task<GetTokenResult>{
        val user=auth.currentUser
        if(user==null||user.uid!=uid)return Tasks.forException(IllegalStateException("Identity changed"))
        tokens[uid]?.let{return it}
        val now=SystemClock.elapsedRealtime()
        val force=now-(forcedAt[uid]?:-60000L)>=30000L
        if(force)forcedAt[uid]=now
        DebugLog.i("AUTH240","token uid="+DebugLog.compactId(uid)+" force="+force+" anonymous="+user.isAnonymous)
        val task=user.getIdToken(force)
        tokens[uid]=task
        task.addOnCompleteListener { t->
            synchronized(this){if(tokens[uid]===t)tokens.remove(uid)}
            DebugLog.i("AUTH240","token ok="+t.isSuccessful+" sameUid="+(auth.currentUser?.uid==uid)+" "+detail(t.exception))
        }
        return task
    }
    fun <T> run(auth:FirebaseAuth?,uid:String,op:String,action:()->Task<T>):Task<T>{
        val trace=DebugLog.newTraceId("fb")
        val id=DebugLog.compactId(uid)
        fun fail():Task<T> = Tasks.forException(IllegalStateException("זהות המשתמש השתנתה. יש לפתוח מחדש את החדר."))
        if(auth==null || uid.isBlank())return fail()
        fun attempt(n:Int):Task<T>{
            val user=auth.currentUser
            if(user==null||user.uid!=uid)return fail()
            val label="op=$op trace=$trace uid=$id attempt=$n anonymous="+user.isAnonymous
            val start=SystemClock.elapsedRealtime()
            DebugLog.i("AUTH240","begin $label")
            return action().continueWithTask<T> { result ->
                val current=auth.currentUser?.uid
                val error=result.exception
                DebugLog.i("AUTH240","end $label ok="+result.isSuccessful+" sameUid="+(uid==current)+" ms="+(SystemClock.elapsedRealtime()-start)+" "+detail(error))
                if(current!=uid)fail()
                else if(!mayRetry(denied(error),n,uid,current))result
                else refresh(auth,uid).continueWithTask<T> { token ->
                    if(!token.isSuccessful || token.result.token.isNullOrBlank())result
                    else if(auth.currentUser?.uid!=uid)fail()
                    else attempt(n+1)
                }
            }
        }
        return attempt(0)
    }
}
''')
(tests/'AuthRecovery240Test.kt').write_text(r'''package com.example.hebrewcrossword
import org.junit.Assert.*
import org.junit.Test

class AuthRecovery240Test {
    private fun allow(n:Int=0,id:String?="a",denied:Boolean=true)=AuthRecovery240.mayRetry(denied,n,"a",id)
    @Test fun firstDenied(){assertTrue(allow())}
    @Test fun secondDenied(){assertFalse(allow(1))}
    @Test fun changedAccount(){assertFalse(allow(id="b"))}
    @Test fun lostAccount(){assertFalse(allow(id=null))}
    @Test fun otherFailure(){assertFalse(allow(denied=false))}
    @Test fun emptyAccount(){assertFalse(AuthRecovery240.mayRetry(true,0,"",""))}
    @Test fun concurrentFirstUse(){
        val gate=Flight240<Any>{false}
        val pool=java.util.concurrent.Executors.newFixedThreadPool(8)
        try {
            val values=(1..40).map{pool.submit<Any>{gate.get{Any()}}}.map{it.get()}
            assertEquals(1,values.distinct().size)
            gate.clear(values.first())
            assertNotSame(values.first(),gate.get{Any()})
        } finally {pool.shutdownNow()}
    }
    @Test fun oldCompletionDoesNotClearNewLogin(){
        var done=false
        val gate=Flight240<Any>{done}
        val a=gate.get{Any()}
        done=true
        val b=gate.get{Any()}
        done=false
        gate.clear(a)
        assertNotSame(a,b)
        assertSame(b,gate.get{Any()})
    }
}
''')
def replace(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b)
count=0
for p in base.glob('*.kt'):
    if p.name=='AuthRecovery240.kt':continue
    s=p.read_text()
    if p.name=='AppPresenceTracker.kt':
        s=s[:s.index('        fun attach')] + r"""
        var attached:String?=null
        val connection=db.getReference(".info/connected")
        var watcher:com.google.firebase.database.ValueEventListener?=null
        fun attach(uid:String?) {
            if(attached==uid)return
            watcher?.let{connection.removeEventListener(it)}
            attached=uid
            if(uid==null)return
            val ref=db.getReference("appPresence/$uid")
            val listener=object:com.google.firebase.database.ValueEventListener{
                var epoch=0
                override fun onDataChange(snapshot:com.google.firebase.database.DataSnapshot) {
                    val current=++epoch
                    val online=snapshot.getValue(Boolean::class.java)==true
                    DebugLog.i("AUTH240","connected=$online uid="+DebugLog.compactId(uid))
                    if(!online||attached!=uid)return
                    val values=mapOf<String,Any?>(
                        "online" to false,"lastSeen" to ServerValue.TIMESTAMP,
                        "versionCode" to BuildConfig.VERSION_CODE,"versionName" to BuildConfig.VERSION_NAME)
                    AuthRecovery240.run(auth,uid,"presence.disconnect"){
                        ref.onDisconnect().setValue(values)
                    }.addOnCompleteListener {
                        if(epoch==current && attached==uid && watcher===this){
                            AuthRecovery240.run(auth,uid,"presence.online"){
                                ref.updateChildren(values+mapOf("online" to true,"connectedAt" to ServerValue.TIMESTAMP))
                            }
                        }
                    }
                }
                override fun onCancelled(error:com.google.firebase.database.DatabaseError){
                    DebugLog.w("AUTH240","connection cancelled code="+error.code)
                }
            }
            watcher=listener
            connection.addValueEventListener(listener)
        }
        DebugLog.i("AUTH240","startup cachedUser="+(auth.currentUser!=null))
        auth.currentUser?.let { user ->
            user.getIdToken(false).addOnCompleteListener { task ->
                DebugLog.i("AUTH240","startup tokenAvailable="+(task.isSuccessful && !task.result.token.isNullOrBlank())+" anonymous="+user.isAnonymous+" sameUid="+(auth.currentUser?.uid==user.uid)+" error="+(task.exception?.javaClass?.simpleName?:"none"))
            }
        }
        auth.addAuthStateListener { a -> attach(a.currentUser?.uid) }
        if(auth.currentUser==null)auth.signInAnonymously()
    }
}
"""
    s,n=re.subn(r'\b(a|auth)\.signInAnonymously\(\)',r'AuthRecovery240.signIn(\1)',s)
    count+=n
    if 'auth?.signInAnonymously()' in s:
        count+=1
        s=s.replace('auth?.signInAnonymously()','auth?.let { AuthRecovery240.signIn(it) }')
    if p.name=='FirebaseSharing.kt':
        a=s.index('    fun createRoom(')
        b=s.index('    private fun decodePuzzle',a)
        t=s[a:b].replace('authenticated({ _, db ->','authenticated({ uid, db ->')
        for op in ['create.shared','create.race']:
            key='db.getReference("rooms/$room").setValue(payload)'
            t=t.replace(key,'AuthRecovery240.run(authOrNull(),uid,"'+op+'"){ db.getReference("rooms/$room").setValue( payload ) }',1)
        for op,expr in [('invite.meta','db.getReference("rooms/$room/meta").get()'),('join.meta','roomRef.child("meta").get()'),('join.read','roomRef.get()'),('join.phase','roomRef.child("race/phase").get()')]:
            assert expr in t
            t=t.replace(expr,'AuthRecovery240.run(authOrNull(),uid,"'+op+'"){ '+expr+' }')
        t=replace(t,'val write = if (returning)','val write = AuthRecovery240.run(authOrNull(),uid,"join.member"){ if (returning)')
        t=replace(t,'else memberRef.setValue(member)','else memberRef.setValue(member) }')
        assert t.count('AuthRecovery240.run(')==8
        s=s[:a]+t+s[b:]
    if p.name=='ClueRaceFirebase.kt':
        s=replace(s,'db.getReference("rooms/$room/members/$uid").updateChildren(mapOf(', 'AuthRecovery240.run(authOrNull(),uid,"race.connect"){ db.getReference("rooms/$room/members/$uid").updateChildren(mapOf(')
        s=replace(s,')).addOnFailureListener{listener.onError(it.message?:"לא ניתן לעדכן את המשתתף")}', ')) }.addOnFailureListener{listener.onError(it.message?:"לא ניתן לעדכן את המשתתף")}')
    if n or 'AuthRecovery240.' in s:p.write_text(s)
assert count>=8,count
assert not any('signInAnonymously(' in p.read_text() for p in base.glob('*.kt') if p.name!='AuthRecovery240.kt')
p=root/'app/build.gradle.kts'
p.write_text(replace(replace(p.read_text(),'versionCode = 389','versionCode = 390'),'versionName = "0.15.239"','versionName = "0.15.240"'))
print('QA_AUTH240_APPLIED sites=',count)
