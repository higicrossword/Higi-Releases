package com.example.hebrewcrossword

import org.junit.Assert.*
import org.junit.Test

class PersonalProgressPolicyTest {
    private val p=PersonalProgressPolicy
    @Test fun fullCorrectEntryAndFinalLetters() {
        assertEquals(mapOf("0_0" to "מ","0_1" to "ל","0_2" to "כ"),
            p.verifiedEntry(listOf("0_0" to "מ","0_1" to "ל","0_2" to "ך"),"מלכ"))
    }
    @Test fun wrongPartialUnknownAndMalformedEntriesProduceNothing() {
        val cells=listOf("0_0" to "ב","0_1" to "ר","0_2" to "י")
        assertTrue(p.verifiedEntry(cells,null).isEmpty())
        assertTrue(p.verifiedEntry(cells,"ברע").isEmpty())
        assertTrue(p.verifiedEntry(cells.take(2),"ברי").isEmpty())
        assertTrue(p.verifiedEntry(listOf("0_0" to "ב","0_1" to "","0_2" to "י"),"ברי").isEmpty())
        assertTrue(p.verifiedEntry(listOf("40_0" to "ב","0_1" to "ר","0_2" to "י"),"ברי").isEmpty())
        assertTrue(p.verifiedEntry(listOf("0_0" to "ב","0_0" to "ר","0_2" to "י"),"ברי").isEmpty())
    }
    @Test fun crossingClueSendsOnlyNewCells() {
        val verified=mapOf("0_1" to "ר","1_1" to "ו","2_1" to "ת")
        assertEquals(mapOf("2_1" to "ת"),p.delta(verified,mapOf("0_1" to "ר"),mapOf("1_1" to "ו")))
        assertTrue(p.delta(verified,verified).isEmpty())
    }
    @Test fun pendingSurvivesAndNeverRewritesAnAcknowledgedCell() {
        assertEquals(mapOf("2_1" to "ת","3_1" to "ד"),
            p.mergePending(mapOf("0_1" to "ר","2_1" to "ת"),mapOf("2_1" to "ג","3_1" to "ד"),mapOf("0_1" to "ר")))
    }
    @Test fun scopesAreIsolatedByUidPuzzleAndRevision() {
        val key="a".repeat(64)
        val s=PersonalProgressPolicy.Scope("uid1",key,5)
        assertEquals("userProgress/uid1/$key/5/cells",s.path)
        assertNotEquals(s.queueKey,PersonalProgressPolicy.Scope("uid2",key,5).queueKey)
        assertNotEquals(s.queueKey,PersonalProgressPolicy.Scope("uid1",key,6).queueKey)
    }
}
