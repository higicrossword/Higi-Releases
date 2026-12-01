package com.example.hebrewcrossword

import android.app.Activity
import android.os.CancellationSignal
import android.widget.Button
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.TextView
import androidx.credentials.CredentialManager
import androidx.credentials.CredentialManagerCallback
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.GetCredentialResponse
import androidx.credentials.exceptions.GetCredentialException
import com.google.android.libraries.identity.googleid.GetGoogleIdOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.FirebaseUser
import com.google.firebase.auth.GoogleAuthProvider
import java.util.concurrent.Executor

/** Account linking is explicit; never signs out or replaces a pre-existing UID. */
internal object PersonalProgressAccount {
    fun linkedUser():FirebaseUser?=runCatching{
        FirebaseAuth.getInstance().currentUser?.takeIf{u->u.providerData.any{it.providerId=="google.com"}}
    }.getOrNull()

    fun addSection(activity:Activity,root:LinearLayout,settings:AppSettings,onChanged:()->Unit){
        val title=TextView(activity).apply{text="חשבון וסנכרון לענן";textSize=18f}
        val status=TextView(activity).apply{textSize=14f}
        val linkButton=Button(activity).apply{text="חבר חשבון Google";isAllCaps=false}
        val check=CheckBox(activity).apply{text="סנכרן אוטומטית פתרונות נכונים";textSize=16f}
        root.addView(title);root.addView(status);root.addView(linkButton);root.addView(check)
        root.addView(TextView(activity).apply{
            text="רק פתרונות מלאים ונכונים מסונכרנים. תשובות חלקיות ושגויות נשמרות במכשיר בלבד. אין צורך בחדר משותף."
            textSize=13f
        })
        fun render(){
            val user=linkedUser()
            status.text=if(user==null)"לא מחובר לחשבון Google" else "מחובר: ${user.email.orEmpty()}"
            linkButton.isEnabled=user==null
            check.isEnabled=user!=null
            check.setOnCheckedChangeListener(null)
            check.isChecked=user!=null&&settings.personalSyncEnabled
            check.setOnCheckedChangeListener{_,value->
                settings.personalSyncEnabled=value&&linkedUser()!=null
                onChanged()
            }
        }
        render()
        linkButton.setOnClickListener{
            linkButton.isEnabled=false;status.text="מתחבר לחשבון Google…"
            link(activity){ok,message->
                render()
                if(!ok)status.text=message
                onChanged()
            }
        }
    }

    private fun link(activity:Activity,done:(Boolean,String)->Unit){
        val auth=runCatching{FirebaseAuth.getInstance()}.getOrNull()
        if(auth==null){done(false,"Firebase אינו זמין במכשיר.");return}
        val existing=auth.currentUser
        if(existing!=null&&existing.providerData.any{it.providerId=="google.com"}){
            done(true,"");return
        }
        val resource=activity.resources.getIdentifier("default_web_client_id","string",activity.packageName)
        if(resource==0){done(false,"חסר מזהה לקוח Google בהגדרות Firebase של האפליקציה.");return}
        val clientId=activity.getString(resource)
        fun request(user:FirebaseUser){
            val uid=user.uid
            if(auth.currentUser?.uid!=uid){done(false,"זהות המשתמש השתנתה; הקישור בוטל.");return}
            val option=GetGoogleIdOption.Builder().setServerClientId(clientId)
                .setFilterByAuthorizedAccounts(false).setAutoSelectEnabled(false).build()
            val req=GetCredentialRequest.Builder().addCredentialOption(option).build()
            val executor=Executor{r->activity.runOnUiThread(r)}
            runCatching{
                CredentialManager.create(activity).getCredentialAsync(activity,req,CancellationSignal(),executor,
                    object:CredentialManagerCallback<GetCredentialResponse,GetCredentialException>{
                        override fun onError(e:GetCredentialException){done(false,"חיבור חשבון Google בוטל או נכשל.")}
                        override fun onResult(result:GetCredentialResponse){
                            val credential=result.credential as? CustomCredential
                            if(credential==null||credential.type!=GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL){
                                done(false,"לא התקבל אישור Google מתאים.");return
                            }
                            val token=runCatching{GoogleIdTokenCredential.createFrom(credential.data).idToken}.getOrNull()
                            if(token.isNullOrBlank()||auth.currentUser?.uid!=uid){done(false,"לא ניתן לאמת את החשבון הקיים.");return}
                            user.linkWithCredential(GoogleAuthProvider.getCredential(token,null)).addOnCompleteListener{task->
                                if(!task.isSuccessful){
                                    // Collision is deliberately not resolved by sign-in to another UID.
                                    done(false,"החשבון לא קושר. אם חשבון Google כבר מחובר למשתמש אחר, אין להחליף או למזג את ה-UID אוטומטית.")
                                    return@addOnCompleteListener
                                }
                                val linked=auth.currentUser
                                if(linked?.uid!=uid){done(false,"מזהה המשתמש לא תואם; הסנכרון לא יופעל.");return@addOnCompleteListener}
                                linked.getIdToken(true).addOnCompleteListener{fresh->
                                    val ok=fresh.isSuccessful&&linkedUser()?.uid==uid
                                    done(ok,if(ok)"" else "החשבון קושר אך אימות הסנכרון עדיין לא הושלם.")
                                }
                            }
                        }
                    })
            }.onFailure{done(false,"לא ניתן לפתוח את חיבור Google.")}
        }
        if(existing!=null){request(existing);return}
        // Only this explicit user action may create an initial anonymous identity.
        auth.signInAnonymously().addOnCompleteListener{task->
            val user=if(task.isSuccessful)task.result?.user else null
            if(user==null){done(false,"לא ניתן ליצור מזהה משתמש ראשוני.");return@addOnCompleteListener}
            request(user)
        }
    }
}
