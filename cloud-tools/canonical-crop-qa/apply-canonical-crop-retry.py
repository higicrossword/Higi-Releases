#!/usr/bin/env python3
"""Apply a scoped, pinned candidate to disposable v0.15.228 source.

No release, network call, Firebase access, or production modification.
Do not apply to an unrecognized source revision.
"""
from pathlib import Path
import hashlib
import re
import shutil
import sys

root=Path(sys.argv[1])
here=Path(__file__).resolve().parent
pkg=root/'app/src/main/java/com/example/hebrewcrossword'
testpkg=root/'app/src/test/java/com/example/hebrewcrossword'
main=pkg/'MainActivity.kt'
cloud=pkg/'CanonicalPuzzleCloud.kt'
pins={
    main:'a82872e2cc84c8fdceb7d19d82e630e71b6325edc21942fa32fb42b406cb5ac2',
    cloud:'9ab202b7f92260b8c83c787342e39cf45f5f009b9a4bf63938834db242ce9fc4'
}
for p,expected in pins.items():
    assert hashlib.sha256(p.read_bytes()).hexdigest()==expected, 'UNRECOGNIZED_SOURCE_'+p.name

def once(s,old,new,label):
    assert s.count(old)==1,'ANCHOR_MISMATCH_'+label
    return s.replace(old,new,1)

def method_span(s,name):
    m=re.search(r'(?m)^    (?:(?:private|internal|public|override|suspend)\s+)*fun\s+'+name+r'\s*\(',s)
    assert m,'METHOD_MISSING_'+name
    n=re.search(r'(?m)^    (?:(?:private|internal|public|override|suspend)\s+)*fun\s+\w+\s*\(',s[m.end():])
    end=m.end()+n.start() if n else len(s)
    return m.start(),end

s=main.read_text(encoding='utf-8')
a,b=method_span(s,'enqueueMissingCanonicalCrops')
body=s[a:b]
body=once(body,'private fun enqueueMissingCanonicalCrops(record:SavedPuzzle) {',
          'private fun enqueueMissingCanonicalCrops(record:SavedPuzzle,canonicalSnapshot:CanonicalPuzzleCloud.CachedPuzzle?=null) {','BACKFILL_SIGNATURE')
old=(
    '        val missing=CanonicalCropBackfillPolicy.missing(expected,manual,verified)\n'
    '        if(missing.isEmpty())return\n'
    '        val sourceUrl=canonicalIndex.sourceImageUrl(record.id)\n'
    '        val issueKey=canonicalIndex.issueKey(record.id).orEmpty()\n'
    '        val signature=AnswerChecking.signature(cw)\n'
    '        val sourceKey=LocalOcrGeometryAuthority.sourceIdentity(sourceUrl)\n'
)
new=(
    '        val localMissing=CanonicalCropBackfillPolicy.missing(expected,manual,verified)\n'
    '        val sourceUrl=canonicalIndex.sourceImageUrl(record.id)\n'
    '        val issueKey=canonicalIndex.issueKey(record.id).orEmpty()\n'
    '        val signature=AnswerChecking.signature(cw)\n'
    '        val sourceKey=LocalOcrGeometryAuthority.sourceIdentity(sourceUrl)\n'
    '        // Local verified geometry can survive an unsuccessful canonical write.\n'
    '        // Never infer remote completeness from the local store.\n'
    '        val matchedSnapshot=canonicalSnapshot?.takeIf { cached ->\n'
    '            issueKey.isNotBlank() && cached.issueKey==issueKey &&\n'
    '                cached.gridSignature==signature && sourceKey.isNotBlank() &&\n'
    '                cached.sourceImageUrl.trim()==sourceUrl.trim() &&\n'
    '                (cached.clueRegionSchema==CanonicalPuzzleCloud.CLUE_REGION_SCHEMA ||\n'
    '                    (cached.clueRegionSchema.isBlank() && cached.clueRegions.isEmpty() && cached.clueRegionLines.isEmpty()))\n'
    '        }\n'
    '        val canonicalMissing=matchedSnapshot?.let { cached ->\n'
    '            val occupied=cached.clueRegions.keys+cached.clueRegionLines.keys+\n'
    '                cached.clueRegionEvidence.keys+cached.clueRegionEditRevisions.keys+cached.approvedClueKeys\n'
    '            CanonicalCropPublicationRetryPolicy.missingCanonical(expected,manual,occupied)\n'
    '        }\n'
    '        val plan=CanonicalCropPublicationRetryPolicy.plan(localMissing,canonicalMissing)\n'
    '        val missing=plan.work\n'
    '        if(missing.isEmpty())return\n'
)
body=once(body,old,new,'SEPARATE_LOCAL_CANONICAL_MISSING')
body=once(body,'in 0..21_600_000L)return','in 0..plan.cooldownMs)return','RETRY_COOLDOWN')

# Retain the exact existing download, original OCR and post-OCR identity guard.
# Move publication outside the conditional local-store write. Existing node route
# and URL guard remain unchanged. Nothing is published from cached local boxes.
assert 'LocalOcrCropPass.runForSource(applicationContext,image,cw,grid,record.title,issueKey)' in body
assert 'if(sourceUrl!=canonicalIndex.sourceImageUrl(record.id) ||' in body
assert body.count('canonicalCloud.publishMissingOcrCrops(issueKey,nodeKey,signature,sourceUrl,additions)')==1
pattern=re.compile(
    r'(?m)^(?P<indent>[ \t]+)(?P<guard>if\(issueKey\.isNotBlank\(\) && sourceUrl\.startsWith\("[^"\n]+"\)\)\{)\n'
    r'(?P<inner>(?:(?!^(?P=indent)\}[ \t]*$)[^\n]*\n)*?)'
    r'^(?P=indent)\}[ \t]*\n'
)
matches=[m for m in pattern.finditer(body) if 'canonicalCloud.publishMissingOcrCrops(' in m.group('inner')]
assert len(matches)==1,'PUBLICATION_BLOCK_NOT_UNIQUE'
m=matches[0]
guard=m.group('guard')
assert 'additions){ outcome ->' in m.group('inner'),'PUBLICATION_CALLBACK_ANCHOR'
# Preserve the original node route declaration. If it was inside the local
# additions branch, make it available in the independent publication block.
node_lines=list(re.finditer(r'(?m)^[ \t]+val nodeKey\s*=[^\n]+$',body))
assert len(node_lines)==1,'NODE_ROUTE_NOT_UNIQUE'
node_line=node_lines[0].group().strip()
assert 'val nodeKey=' in node_line or 'val nodeKey =' in node_line
assert node_lines[0].start()<m.start(),'NODE_ROUTE_DECLARATION_UNEXPECTED'
# It is safe to keep an outer declaration and shadow it within the publication
# block. The right hand side is the original route lookup.
body=body[:m.start()]+body[m.end():]
stamp=re.search(r'(?m)^(?P<indent>[ \t]+)if\(result\.attempted\)attemptPrefs\.edit\(\)\.putString\(stampKey,[^\n]+\n',body)
assert stamp,'ATTEMPT_STAMP_MISSING'
ind=stamp.group('indent')
lines=[
    '// Publication is independent of whether local geometry needed a write.',
    'val manualNow=expected.filterTo(linkedSetOf()){ clueRegionStore.hasManualOverride(record.id,it) }',
    'val uploadKeys=plan.uploadKeys(additions.keys,result.trusted.keys,manualNow)',
    'val uploadCandidates=result.trusted.filterKeys{it in uploadKeys}',
    guard.replace('if(','if(uploadCandidates.isNotEmpty() && ',1),
    '    '+node_line,
    '    canonicalCloud.publishMissingOcrCrops(issueKey,nodeKey,signature,sourceUrl,uploadCandidates){ outcome ->',
    '        outcome.onSuccess { n ->',
    '            if(n>0) DebugLog.i("CLUE_REGION","canonical crop upload committed count=$n")',
    '            else DebugLog.i("CLUE_REGION","canonical crop upload no commit; check next canonical snapshot")',
    '        }.onFailure { err ->',
    '            DebugLog.w("CLUE_REGION","canonical crop upload failed; retry on sync: "+err.javaClass.simpleName)',
    '            if(matchedSnapshot!=null && canonicalMissing?.isNotEmpty()==true){',
    '                board.postDelayed({',
    '                    if(!isFinishing && !isDestroyed && board.crossword?.puzzleId==record.id &&',
    '                        board.crossword?.let{AnswerChecking.signature(it)}==signature &&',
    '                        canonicalIndex.issueKey(record.id).orEmpty()==issueKey &&',
    '                        canonicalIndex.sourceImageUrl(record.id)==sourceUrl){',
    '                        enqueueMissingCanonicalCrops(record,matchedSnapshot)',
    '                    }',
    '                },plan.cooldownMs+1_000L)',
    '            }',
    '        }',
    '    }',
    '}'
]
# No public code or credential output; exact original guard stays in source.
insert=''.join(ind+l+'\n' for l in lines)
body=body[:stamp.start()]+insert+body[stamp.start():]
assert body.count('canonicalCloud.publishMissingOcrCrops(')==1
assert body.count('LocalOcrCropPass.runForSource(')==1
assert 'uploadCandidates){ outcome ->' in body
assert 'if(additions.isNotEmpty()){' in body
s=s[:a]+body+s[b:]

# The actual canonical sync already has the current cached record. Pass it
# through at both existing backfill sites; leave all other call sites intact.
a,b=method_span(s,'syncCanonicalPuzzle')
sync=s[a:b]
assert sync.count('enqueueMissingCanonicalCrops(record)')==2,'SYNC_BACKFILL_CALLS_CHANGED'
assert re.search(r'\bcached\b',sync)
sync=sync.replace('enqueueMissingCanonicalCrops(record)','enqueueMissingCanonicalCrops(record,cached)')
s=s[:a]+sync+s[b:]
assert s.count('enqueueMissingCanonicalCrops(record,cached)')==2

# Protect approvals even if an unusual server record contains approval metadata
# without a region. Other transaction guards and all write fields are unchanged.
c=cloud.read_text(encoding='utf-8')
a,b=method_span(c,'publishMissingOcrCrops')
part=c[a:b]
old='data.child("clueRegionEdits").child(label).value!=null) return@forEach'
new='data.child("clueApprovals").child(label).value!=null ||\n                            '+old
part=once(part,old,new,'APPROVAL_PROTECTION')
assert 'runTransaction' in part and 'Transaction.success(data)' in part
assert 'LocalOcrGeometryAuthority.sourceIdentity(data.child("sourceImageUrl")' in part
c=c[:a]+part+c[b:]

for filename,destination in [
    ('CanonicalCropPublicationRetryPolicy.kt',pkg),
    ('CanonicalCropPublicationRetryPolicyTest.kt',testpkg)
]:
    destination.mkdir(parents=True,exist_ok=True)
    assert not (destination/filename).exists(),'FILE_ALREADY_EXISTS'
    shutil.copyfile(here/filename,destination/filename)
main.write_text(s,encoding='utf-8',newline='\n')
cloud.write_text(c,encoding='utf-8',newline='\n')
print('QA_CANONICAL_RETRY_PATCH_APPLIED_TO_PINNED_SOURCE_ONLY')
print('QA_PATCH_SCOPE MainActivity.kt CanonicalPuzzleCloud.kt CanonicalCropPublicationRetryPolicy.kt CanonicalCropPublicationRetryPolicyTest.kt')
print('QA_SYNC_BACKFILL_SNAPSHOT_CALLS 2')
print('QA_APPROVAL_GUARD_ADDED')
