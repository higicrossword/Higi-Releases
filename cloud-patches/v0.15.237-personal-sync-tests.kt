package com.example.hebrewcrossword

import org.junit.Assert.*
import org.junit.Test

class PersonalSyncDiagnosticsV237Test {
    private val key="a".repeat(64)
    private val route=PersonalSyncDiagnosticsV237.Route("local",key,"grid",41)
    private val policy=PersonalSyncDiagnosticsV237
    @Test fun acceptsResolvedPhysicalNode(){assertTrue(policy.usable(route,"local","grid",41))}
    @Test fun noHashFallbackWithoutResolvedRoute(){assertFalse(policy.usable(null,"local","grid",41))}
    @Test fun rejectsAnotherLocalPuzzle(){assertFalse(policy.usable(route,"other","grid",41))}
    @Test fun rejectsWrongGrid(){assertFalse(policy.usable(route,"local","different",41))}
    @Test fun rejectsUnmergedRevision(){assertFalse(policy.usable(route,"local","grid",40))}
    @Test fun rejectsMalformedPhysicalNode(){assertFalse(policy.usable(route.copy(nodeKey="bad/path"),"local","grid",41))}
    @Test fun rejectsUnpublishedRevision(){assertFalse(policy.usable(route.copy(revision=0),"local","grid",0))}
    @Test fun checksExactRemoteGridAndRevision(){assertEquals(PersonalSyncDiagnosticsV237.Check.VERIFIED,policy.check(true,"grid",41,"grid",41))}
    @Test fun distinguishesMissingCanonical(){assertEquals(PersonalSyncDiagnosticsV237.Check.CANONICAL_MISSING,policy.check(false,null,null,"grid",41))}
    @Test fun distinguishesMissingSignature(){assertEquals(PersonalSyncDiagnosticsV237.Check.SIGNATURE_MISSING,policy.check(true,null,41,"grid",41))}
    @Test fun distinguishesGridMismatch(){assertEquals(PersonalSyncDiagnosticsV237.Check.GRID_MISMATCH,policy.check(true,"other",41,"grid",41))}
    @Test fun distinguishesMissingRevision(){assertEquals(PersonalSyncDiagnosticsV237.Check.REVISION_MISSING,policy.check(true,"grid",null,"grid",41))}
    @Test fun distinguishesRevisionMismatch(){assertEquals(PersonalSyncDiagnosticsV237.Check.REVISION_MISMATCH,policy.check(true,"grid",42,"grid",41))}
    @Test fun classifiesPermissionBeforeTimeout(){assertEquals(PersonalSyncDiagnosticsV237.Check.PERMISSION_DENIED,policy.readFailure(true,true))}
    @Test fun classifiesTransientTimeout(){assertEquals(PersonalSyncDiagnosticsV237.Check.READ_TIMEOUT,policy.readFailure(false,true))}
    @Test fun retryIsBoundedAndNeverForMismatchOrPermission(){
        for(reason in PersonalSyncDiagnosticsV237.Check.values()){
            if(reason==PersonalSyncDiagnosticsV237.Check.READ_FAILED||reason==PersonalSyncDiagnosticsV237.Check.READ_TIMEOUT){
                assertEquals(3000L,policy.retryDelay(reason,0))
                assertEquals(15000L,policy.retryDelay(reason,1))
                assertNull(policy.retryDelay(reason,2))
            }else assertNull(policy.retryDelay(reason,0))
        }
    }
    @Test fun repeatedNotificationSuppressedAcrossReconnect(){
        val gate=PersonalSyncDiagnosticsV237.WarningGate()
        assertTrue(gate.allow(key,100L))
        assertFalse(gate.allow(key,101L))
        assertFalse(gate.allow(key,300099L))
        assertTrue(gate.allow(key,300100L))
    }
    @Test fun separatePuzzleHasOwnWarning(){
        val gate=PersonalSyncDiagnosticsV237.WarningGate()
        assertTrue(gate.allow(key,100L))
        assertTrue(gate.allow("b".repeat(64),101L))
        assertFalse(gate.allow(key,102L))
    }
    @Test fun existingProgressSchemaUsesPhysicalNodeAndRevision(){
        val s=PersonalProgressPolicy.Scope("fake-test-user",route.nodeKey,route.revision)
        assertEquals("userProgress/fake-test-user/$key/41/cells",s.path)
        assertEquals("fake-test-user:$key:41",s.queueKey)
    }
}
