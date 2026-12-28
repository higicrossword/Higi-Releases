"""Run with Python 3 on a disposable v240 tree AFTER v240-series-prompts.py.
Usage: python3 higi-claude-android-qa.py ROOT. Requires higi-worker-claude-qa.js.
QA only. No keys, deployment, APK signing, or Firebase writes.
"""
import sys
from pathlib import Path
src=Path(sys.argv[1])/'app/src/main/java/com/example/hebrewcrossword'
W='OpenAiWorkerClient'
D='AdminAiPromptDiagnostic'
R='RecentCrosswordsActivity'
files={k:(src/(k+'.kt')).read_text(encoding='utf8') for k in [W,D,R]}
def change(k,old,new):
    if files[k].count(old)!=1: raise ValueError((k,old,files[k].count(old)))
    files[k]=files[k].replace(old,new)
assert 'seriesPrompt:SeriesPrompt' in files[W] and 'SeriesPrompt.resolve' in files[D]
change(D,'enum class Provider { GEMINI, OPENAI }','enum class Provider { GEMINI, OPENAI, ANTHROPIC }')
change(D,'OpenAiWorkerClient.ReasoningEffort.HIGH\n        );','''OpenAiWorkerClient.ReasoningEffort.HIGH
        ),
        CLAUDE_LOW("claude-sonnet-5-6-low","Claude Sonnet 5.6 Low · QA",Provider.ANTHROPIC,
            OpenAiWorkerClient.CLAUDE_QA,OpenAiWorkerClient.ReasoningEffort.LOW),
        CLAUDE_MEDIUM("claude-sonnet-5-6-medium","Claude Sonnet 5.6 Medium · QA",Provider.ANTHROPIC,
            OpenAiWorkerClient.CLAUDE_QA,OpenAiWorkerClient.ReasoningEffort.MEDIUM);''')
change(D,'Provider.OPENAI -> {','Provider.OPENAI, Provider.ANTHROPIC -> {')
change(D,'profiles.map { profile -> model to profile }','''if(model.provider==Provider.ANTHROPIC) listOf(model to AiPromptProfile.CURRENT)
                else profiles.map { profile -> model to profile }''')
change(D,'clueGeometries=result.clueGeometries','''clueGeometries=result.clueGeometries,
                adminTokenUsage=result.usage?.let { u ->
                    GeminiSmartOcr.TokenUsage(u.inputTokens,u.outputTokens,u.thinkingTokens,u.totalTokens)
                }''')
change(R,'val total=models.size*(if(mode==AdminAiPromptDiagnostic.TestMode.WORD_LENGTHS)3 else 2)','''val total=models.size*(if(mode==AdminAiPromptDiagnostic.TestMode.WORD_LENGTHS)3 else 2) -
            models.count { it.provider==AdminAiPromptDiagnostic.Provider.ANTHROPIC }''')
change(R,'הרץ נוכחית + חדשה','הרץ בדיקה (Claude פעם אחת לכל רמה)')
change(W,'    const val PROVIDER = "OpenAI"','''    const val PROVIDER = "OpenAI"
    const val CLAUDE_QA = "claude-sonnet-5-6"''')
change(W,'require(model==MODEL || model==ADMIN_MODEL){"Unsupported admin OpenAI model: $model"}','''require(model==MODEL || model==ADMIN_MODEL || model==CLAUDE_QA){"Unsupported diagnostic model"}
        if(model==CLAUDE_QA) require(effort==ReasoningEffort.LOW || effort==ReasoningEffort.MEDIUM)''')
change(W,'val limitedImages = images.take(3)','''val claude = model==CLAUDE_QA
        val providerLabel=if(claude) "Anthropic" else PROVIDER
        val providerId=if(claude) "anthropic" else "openai"
        val limitedImages = images.take(3)''')
change(W,'put("decodeFormat", "exact-clue-keys-text-v1")','''put("decodeFormat", if(claude) "exact-clue-keys-v1" else "exact-clue-keys-text-v1")
            if(claude && seriesPrompt==SeriesPrompt.MAARIV) put("seriesId","MAARIV_ODED_ROZEN")''')
change(W,'AiNetworkResilience.withSingleReconnectRetry("openai:$model") {','''if(claude) {
                // Do not retry paid QA calls after an ambiguous network failure.
                val endpoint=BuildConfig.OPENAI_WORKER_URL
                val checked=URL(endpoint)
                require(checked.protocol=="https" && checked.path=="/decode" &&
                    checked.host=="higi-openai.rechtman2.workers.dev" && checked.port == -1 &&
                    checked.userInfo==null && checked.query==null && checked.ref==null)
                val idToken=qaFirebaseIdToken()
                val checkToken=appCheckToken()
                networkAttempts++
                post(payload.toString(),checkToken,endpoint.removeSuffix("/decode")+"/qa/claude",idToken=idToken)
            } else AiNetworkResilience.withSingleReconnectRetry("openai:$model") {''')
change(W,'val returnedModel=root.optString("model","").ifBlank{model}','''if(claude && (root.optString("provider")!="anthropic" || root.optString("model")!=CLAUDE_QA ||
            root.optString("reasoningEffort")!=effort.wireValue || root.optString("decodeSchema")!="exact-clue-keys-v1"))
            throw WorkerException(409,"CLAUDE_QA_MISMATCH","Unexpected Claude QA response")
        val returnedModel=root.optString("model","").ifBlank{model}''')
change(W,'val totalTokens=usage.optInt("total_tokens",-1).takeIf{it>=0}','''val totalTokens=usage.optInt("total_tokens",-1).takeIf{it>=0}
                ?: if(claude && inputTokens!=null && outputTokens!=null) inputTokens+outputTokens else null''')
change(W,'model = returnedModel, reasoningEffort','model = returnedModel, provider = providerLabel, reasoningEffort')
change(W,'    private suspend fun appCheckToken()', '''    private suspend fun qaFirebaseIdToken():String {
        val user=requireNotNull(com.google.firebase.auth.FirebaseAuth.getInstance().currentUser) {
            "Sign in to Higi before running Claude QA"
        }
        return suspendCancellableCoroutine { continuation ->
            user.getIdToken(false).addOnCompleteListener { task ->
                val token=if(task.isSuccessful) task.result?.token else null
                if(continuation.isActive) {
                    if(token.isNullOrBlank()) continuation.resumeWithException(IllegalStateException("Firebase sign-in required"))
                    else continuation.resume(token)
                }
            }
        }
    }

    private suspend fun appCheckToken()''')
change(W,'readTimeoutMs:Int=120_000): Pair','readTimeoutMs:Int=120_000,idToken:String?=null): Pair')
change(W,'setRequestProperty("X-Firebase-AppCheck", appCheckToken)','''setRequestProperty("X-Firebase-AppCheck", appCheckToken)
            if(idToken!=null){
                instanceFollowRedirects=false
                setRequestProperty("Authorization","Bearer $idToken")
            }''')
for direction in ('Across','Down'):
    a='crossword, requested'+direction+')'
    change(W,a,a[:-1]+',providerId,model)')
change(W,'expected: Set<Int> = crossword.startNumbers(direction)','expected: Set<Int>, providerId:String, model:String')
start=files[W].index('val claude = model==CLAUDE_QA')
end=files[W].index('    suspend fun recoverGeometry')
a=files[W][start:end].replace('provider=openai','provider=$providerId').replace('"OpenAI Worker','"$providerLabel Worker').replace('"OpenAI request failed"','"$providerLabel request failed"')
files[W]=files[W][:start]+a+files[W][end:]
start=files[W].index('    private fun parseDirection')
end=files[W].index('    private fun parseSinglePassLayout')
files[W]=files[W][:start]+files[W][start:end].replace('provider=openai','provider=$providerId').replace('model=$MODEL','model=$model')+files[W][end:]
# Gate the QA control and transport independently. The deployed Worker also checks the UID.
change(R,'val models=AdminAiPromptDiagnostic.ModelChoice.entries.toList()', '''val claudeAdmin=BuildConfig.HIGI_DRY_BUILD && runCatching {
            com.google.firebase.auth.FirebaseAuth.getInstance().currentUser?.uid == AdminAccess.PRIMARY_SUPERADMIN_UID
        }.getOrDefault(false)
        val models=AdminAiPromptDiagnostic.ModelChoice.entries.filter {
            it.provider!=AdminAiPromptDiagnostic.Provider.ANTHROPIC || claudeAdmin
        }''')
change(R,'setPositiveButton("הרץ בדיקה (Claude פעם אחת לכל רמה)")','setPositiveButton(if(claudeAdmin) "הרץ בדיקה" else "הרץ נוכחית + חדשה")')
change(W,'return suspendCancellableCoroutine { continuation ->\n            user.getIdToken','''check(BuildConfig.HIGI_DRY_BUILD && user.uid==AdminAccess.PRIMARY_SUPERADMIN_UID) {
            "Claude QA requires primary administrator"
        }
        return suspendCancellableCoroutine<String> { continuation ->
            user.getIdToken''')
change(W,'if(model==CLAUDE_QA) require(effort==ReasoningEffort.LOW || effort==ReasoningEffort.MEDIUM)','if(model==CLAUDE_QA) require(ClaudeQaPolicy.allowed(BuildConfig.HIGI_DRY_BUILD,effort.wireValue))')
files["ClaudeQaPolicy"]='''package com.example.hebrewcrossword
internal object ClaudeQaPolicy {
    fun allowed(dry:Boolean,effort:String) = dry && (effort=="low" || effort=="medium")
}
'''
for k,s in files.items(): (src/(k+".kt")).write_text(s,encoding="utf8")
test=src.parents[4]/'test/java/com/example/hebrewcrossword/ClaudeQaTest.kt'
assert test.parent.is_dir(),test
test.write_text('''package com.example.hebrewcrossword
import org.junit.Test
import org.junit.Assert.*
class ClaudeQaTest {
    @Test fun noRegularChannel(){
        for(e in listOf("low","medium","none","high","")) assertFalse(ClaudeQaPolicy.allowed(false,e))
    }
    @Test fun effortAllowlist(){
        for(e in listOf("low","medium")) assertTrue(ClaudeQaPolicy.allowed(true,e))
        for(e in listOf("high","none","","LOW","max")) assertFalse(ClaudeQaPolicy.allowed(true,e))
    }
    @Test fun menuModelContract(){
        val choices=AdminAiPromptDiagnostic.ModelChoice.entries
        val qa=choices.filter{it.provider==AdminAiPromptDiagnostic.Provider.ANTHROPIC}
        assertEquals(listOf("low","medium"),qa.map{it.reasoning?.wireValue})
        assertTrue(qa.all{it.modelName=="claude-sonnet-5-6"})
        assertEquals(choices.size,choices.map{it.id}.distinct().size)
        assertEquals("gpt-6-sol",OpenAiWorkerClient.MODEL)
    }
}
''',encoding='utf8')
