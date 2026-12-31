# Higi source collector

This is an independent, local first-stage service for QA. It discovers and validates source files. It makes no model calls, uses no Android components, and has no Firebase credentials, publishing endpoint, infrastructure provisioning or scheduler. It does not solve puzzles or check clue accuracy.

## Local use

Run from this directory on Linux with Python 3.12, system timezone data, and Poppler's pdftoppm. Install the Python dependency in a virtual environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python scan.py --state "$HOME/.local/state/higi-collector"
```

A single scan exits 0 for full coverage and 1 for degraded coverage. Read the final JSON summary even on a nonzero exit. The tests use local fixtures and loopback only.

For the local HTTP service, use the same shell for the server and client, or securely supply the same token to both.

```sh
export HIGI_SCAN_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python scan.py --listen 8787 --state "$HOME/.local/state/higi-collector" &
pid=$!
# Wait for the listening event.
curl -X POST -H "Authorization: Bearer $HIGI_SCAN_TOKEN" http://127.0.0.1:8787/scan
kill "$pid"
unset HIGI_SCAN_TOKEN
```

The server binds only to loopback. POST /scan takes no input, runs synchronously and returns counts. Unauthorized requests receive 401 and simultaneous scans receive 409. A completed scan can report HTTP 200 with degraded=true. Use one process per state directory. Capture stdout as JSON Lines in a private log. No secrets, source payloads or raw publisher URLs are logged.

## Scope and interpretation

- Read the public tartey_mashma listing and its visible threads. This is a current-window scan, with no historical pagination. Monday and Wednesday Dekel issues use the date in the title. Anonymous extra cryptic puzzles are keyed by thread and require review. Retired sources are filtered before download.
- Download one usable attachment per issue from Groups. Prefer a valid image over PDF within a thread. Reject obvious solution files, HTML error pages, unrelated issue labels and malformed media. PDF validation renders the first page. Store originals privately.
- Fetch the latest Sechel HTML and Israel Hayom issue metadata, article and grid independently. The PressReader session is transient. An image from Groups is supplemental to structured data and does not trigger any fallback to AI.
- Check the Haaretz Gallery index separately. A blocked publisher index is reported even when the same puzzle is available from Groups. An ambiguous match is skipped. Gallery artwork is a candidate for later grid verification.
- A new issue counts once. Additional source routes count as supplements. Each successful issue and route pair is cached atomically in SQLite with content-addressed blobs. Failed routes are retried on the next scan. A cached route is not polled for editorial corrections. The collector does not infer the publication date from the device clock when a group title is unclear.
- Missing lists the fixed series absent from the current results. Absence can mean a publication gap. Discovery errors concern indexes and failed routes concern individual downloads. A candidate error may be followed by a successful alternate. Treat outputs as untrusted source data. Never serve stored HTML directly.

## Operational boundary

Keep state private and outside the repository. Local SQLite persists between restarts on one host. Before running in a managed service, replace local state with durable shared storage and atomic issue claims, configure retention, authenticated invocation and bounded retries, and test publisher access from the chosen region. No deployment is configured by this directory.

## Offline grid and segment QA

Run this second stage explicitly after a scan. It opens the collector database read-only.
The HTTP handler never invokes it. It requires local Tesseract 5 with Hebrew data,
a JDK (tested with 21), Kotlin CLI and the private 0.15.175 source ZIP.
The build checks the ZIP digest and extracts the Kotlin grid code and the segment
ownership logic from the checked-out QA workflow. Only use trusted build inputs.
The workflow is read as text. No workflow, Android build or model API is invoked.

```sh
python build_engine.py "$PRIVATE_SOURCE_ZIP" ../.github/workflows/higi-v240-claude-admin.yml --series-patch ../cloud-patches/v240-series-prompts.py
state="$HOME/.local/state/higi-collector"
out="$HOME/.local/state/higi-review-$(date +%s)"
python analyze.py --state "$state" --output "$out" --engine engine.jar --tessdata "$TESSDATA_DIR"
python audit.py --state "$state" --output "$out"
```

The tessdata directory must contain heb.traineddata. The local test used the 0.15.253
Hebrew file with SHA-256 `11f9e43ab227f786352a50f75c94c2e9906f1baba86d93276da19da7ce0904db`.
Alternatively pass `--compiler /path/to/kotlin/lib` to the build script with the
compiler jars and kotlin-stdlib.jar. Keep the jar, ZIP, training data, phone logs,
database and all output outside version control. The jar contains private code.

Each run requires a fresh output directory. Keep the scan snapshot unchanged until
the audit finishes. For each visual input the analyzer saves an oriented grayscale
page, result.json and one PNG per segment in reading order. Coordinates refer
to page.png, in pixels with exclusive right and bottom bounds. PDF pages use
the first page rendered with a longest side of 1800 pixels. Keys use Hebrew
right-to-left numbering. H is across and V is down. The PressReader image
contains only the grid. Its empty crop set is excluded from coverage.

An optional `--locks /private/locks.json` takes an object keyed by the full source
blob SHA-256, with entries like `{"H1":[[40,20,180,50]],"V3":[[45,90,230,113]]}`.
Supply only coordinates from the same normalized page. No phone state is read.
Manual entries override inferred segments and are preserved even if they conflict
with each other. The audit flags such conflicts for manual resolution.

The JVM adapter uses GridAnalysis and Unique253. Initial regions come from local
Hebrew word boxes, layout heuristics and ordered matching against grid numbers.
This does not run the Android UI or its model-assisted clue text and repair paths.
The server checks rectangle intersections even for weekly layouts. Every result
requires review. Matching counts do not establish word accuracy, correct reading
order, complete boundaries or identity of two puzzles with the same layout.
In particular, watch references to other clues, skipped tens and column changes.

The analyzer prints issue, route, number of candidates and number without crops.
It returns nonzero on processing errors. The audit checks inventory, intersections,
PNG presence, cross-route grids and publisher numbering where available.
Add `--phone /private/log.txt` to audit to compare dimensions and clue counts
for matching successful SERIES_QA records. Missing candidates are reported
separately from structural failures. A zero exit status is not publication approval.
Neither command writes to the source database or distributes results.

## Private text drafts

Rebuild the helper with the updated build_engine.py first. Use the same scan snapshot
and review directory as above. Pick a fresh private directory for drafts.

```sh
drafts="$HOME/.local/state/higi-drafts-$(date +%s)"
python decode.py --review "$out" --tessdata "$TESSDATA_DIR" --output "$drafts" --state "$state" --engine engine.jar
python check_drafts.py --review "$out" --drafts "$drafts" --state "$state" --engine engine.jar
```

The optional state and engine pair enables publisher text on matching Sechel
HTML and PressReader articles. Run audit.py first to check coverage. The Kotlin
PressReaderGeneralParser handles section layout, BiDi fallback and annotated
boundaries. GridVerification must independently verify the publisher image
and agree with every cell in the Groups grid. Ambiguity goes to review. The remaining pages use local Hebrew Tesseract. A grid-only
image is a cross-check of the corresponding page and has no independent crops.
Without that page this stage cannot generate an article-only draft.

For flagged local Hebrew OCR lengths, install English Tesseract data in the
default search path. The last automatic segment is read at three scales.
Two identical complete tuples, no conflicting complete read and a matching
slot sum are required. The grid never supplies digits. Ambiguous suffixes
stay flagged. Missing English OCR leaves the warnings in place. Review the
private length_review records for the original text, physical LTR parts and
edit status. Any such record blocks handoff, even after clearing warnings.
Use a fresh QA directory after changing Tesseract or its English data.

The series patch argument above is required for full-page Gemini replay
with a JVM helper. It extracts the pinned SeriesPrompt source without
executing the patch. Rebuild older jars before replay. Without an engine
the request is only a fixture stub. The JVM helper extracts the initial,
multi-image and focused reread templates and compiles the original Kotlin
target selector and detail tile planner. Pixel dimensions are preserved.
Worker JPEG quality is 92. Encoded bytes may differ from Android.
When supplied, printed counts must match both grid directions. Multi-part
RTL arrays require independent printed order confirmation. Legacy inline
fixtures remain readable. An inconsistent count rejects the whole response.

Only the primary Gemini attempt can request one focused reread of one or
two rejected or absent keys. Use gemini-3.8-flash.repair.json alongside the
initial fixture. The reread uses the selected full image and up to three
overlapping panels. It contains no previous text or grid answers. A duplicate,
foreign key, incomplete recovery or invalid final grid/link check discards
the attempt. The next model gets the original candidates and every key.
Local Gallery placeholders and forced admin edits stay on the phone.

For multiple preselected scans, add sources.json in the replay case directory.
Supply issue and hash from result.json and a pages array of one to five distinct
SHA-256 hex digests in order. Page one is the review folder's page.png. Store
page-2.png through page-5.png beside the manifest as needed. Only use verified
alternate scans of the same issue. Hashes bind files to the manifest but
cannot prove semantic equivalence. The review grid is already authoritative.
Workers receive up to three candidates, Gemini up to five. Optional line
evidence for the second scan is page-lines-2.txt, etc. Provider selection
is one-based and clamped. Draft selection.index is zero-based. Alternate
bounds and segments belong only to selection.sha256. The reference page
and its manual coordinates are never replaced. A locked multi-image case,
broken manifest or unreadable selected grid returns to local review.
Replay drafts with selection metadata cannot enter canonical handoff.

To exercise every eligible latest snapshot in an isolated temporary folder,
run the following with a rebuilt helper. This creates grayscale alternatives,
simulates two omitted clues and supplies synthetic answers to protocol checks.
It measures routing and segment coverage only. It cannot measure provider
accuracy, actual scan choice, network timeouts or end-to-end Android behavior.

```sh
OMP_THREAD_LIMIT=1 python audit_replay.py --private "$private" --engine engine.jar --tessdata "$TESSDATA_DIR"
```

For offline simulation, supply `--replay /private/responses` with a subdirectory
named after each review input directory and UTF-8 files named MODEL.json.
Replay accepts the Worker across/down clue arrays or a Gemini STOP candidate
containing JSON horizontal/vertical text arrays. The chain tries Claude Low,
Gemini Flash, GPT Sol and Gemini Lite in application order. Unusable or missing
fixtures advance to the next step. Exhaustion returns to local OCR. The transport
has no live client, credentials or API activation. Request builders are unverified
against live endpoints. Tests exercise fixtures only.

The SQLite drafts table stores one JSON document per visual input. Every record
is for review. Check missing, warnings, source and attempts. Linked clues use the QA workflow's validatedLinkedEntries with a rebuilt
helper. Inspect links and warnings separately. A valid sum does not prove
that the text, individual word order or printed reference is correct. Candidate fields follow the canonical grid and text
subset. Unresolved issue keys stay null. The local title is a placeholder.
No edit revisions, trusted crop evidence, attribution or publication state are
manufactured. Keep the original review folder alongside drafts for geometry.
The checker uses Kotlin start numbers, key codec and grid signature methods.
It does not emulate Firebase, test an Android import or certify text accuracy.
The publisher comparison only measures Hebrew letters and is independent only
when the tested text came from another source. To measure raw OCR omit both
state and engine from decode.py and still pass them to check_drafts.py.

## Incremental private QA job

Rebuild engine.jar with this revision. Use a persistent local directory outside the
checkout, owned by the service account with mode 0700. Run scan.py first. The
following commands work offline against its snapshot.

```sh
private="$HOME/.local/state/higi-private"
python private_job.py --state "$state" --private "$private" --engine engine.jar --tessdata "$TESSDATA_DIR"
python audit_private.py --state "$state" --private "$private" --engine engine.jar
```

Pass --resolve-groups to private_job.py to enable a public Groups lookup for
unresolved non-catalogue sources. It reads the visible listing, thread and
attachments and requires an exact SHA-256 match to a stored source. This can
redownload files. It uses the Kotlin catalogue and weekly parser with the JVM
HTTP function disabled. The helper runs with Israel time. It derives a date from
the listing only when the app parser needs a hint. Do not replay relative date
labels with a different clock. Ambiguous results stay unresolved. Resolved
bindings are cached by issue and source digest. The helper uses baseline
catalogue routines. The collector applies the active-source filter separately.

A non-catalogue puzzle that computes a known series key, or two distinct
collector issues computing one dynamic key, are held for review with a null
issueKey. Never merge by date, grid shape or computed title. Inspect identity
in the draft for the computed value and variant key. Cached identities can be
used offline on subsequent runs. No changes are made to the mobile catalogue.

The private.db SQLite file contains source pages, grid and crop coordinates,
identity records and append-only draft versions. Each successful page is
committed independently under a SQLite write lock. Run one job per local
directory. A failed transaction leaves earlier versions intact. Supply --locks
on each invocation using the same manual coordinate format as analyze.py.
Changed source bytes, lock entries, helper, Hebrew data, processing code or
binding can cause a new version. Keep the same jar across restarts. New
metadata can reuse saved geometry. Existing review folders are separate.
Run audit_private.py against the current snapshot to check the newest rows
per source, overlaps, IDs and JVM compatibility. A clean integrity check
does not clear text warnings or authorize publication.

A standalone HTML article or grid-only route still needs its matching visual
page. The job returns nonzero for unpaired issues or failed processing.
Text and images in SQLite are private local data in plaintext. Protect the
volume and backups. This is a single-host QA store with no cloud deployment,
scheduler, network listener, paid inference, Firebase writes or distribution.

## Phone fallback contract and offline checks

The phone does not need the private worker to be online. Its normal canonical
lookup is the only handoff. Never create a pending canonical record. The server
must never claim or release canonicalProcessing, consume canonicalAiAttempts,
mark decodeFailures, or clear existing phone state. Those operations can block
normal decoding. On a miss the unchanged phone follows its own checks immediately.
No cloud wait or app-side timeout was added. Existing device restrictions and
loss of Firebase connectivity still apply. Concurrent inference can duplicate
cost even if there is only one committed result.

Run from server with a private snapshot and the trusted source archive.

```sh
python -m unittest -q
python probe_claims.py "$PRIVATE_SOURCE_ZIP"
python fallback.py --state "$state" --private "$private"
```

The claims probe also accepts --compiler /path/to/kotlin/lib. It compiles the
original reservation, attempt and release methods with an in-memory transaction
double. It does not run the Android UI or Firebase emulator. The fallback CLI
reads private snapshots read-only. All current drafts are review-only and must
leave the simulated shared database empty. Only tests construct approved fixtures.

The deliver function looks up an exact stored version by issue, route and image
digest. Only independently resolved source variants with matching identities
and validated, complete, approved data may reach create_if_clear. Never infer a
source key from a dated series alone. A trusted resolver must supply matching
historical, source-match and moderation aliases. No automated approval exists.
The local SQLite double checks those keys, processing state, existing records
and edits inside its insert transaction. A live adapter must provide equivalent
atomic guarantees or leave the result private. A separate read followed by an
unconditional set is unsafe. On uncertain commit never delete or overwrite.
An existing result wins on retry. Local tests cannot guarantee the behaviour
of a future Firebase adapter, permissions or network. No live writer is installed.

## Realtime Database emulator

Use a fresh disposable Firebase Realtime Database emulator (tested with
4.11.2, Java 21). Start it separately and wait for the listening message.

```sh
java -jar "$DATABASE_EMULATOR_JAR" --host 127.0.0.1 --port 19452
```

From server, run these offline checks with a matching rebuilt helper.

```sh
export HIGI_EMULATOR_PORT=19452
export HIGI_QA_ENGINE="$PWD/engine.jar"
python -m unittest -q
python firebase_qa.py --port "$HIGI_EMULATOR_PORT" --state "$state" --private "$private"
python audit_private.py --state "$state" --private "$private" --engine engine.jar
```

The REST adapter accepts only a loopback port and a random hex fixture in
demo-higi-fallback. It uses neither credentials nor redirects. The emulator
tests use anonymous access and synthetic approved puzzles. The private
snapshot command expects all review drafts to take the regular route and
checks that the isolated emulator branch is empty. Discard the emulator
after testing. No phone or live database rules are exercised.

Each fixture contains the six sibling collections in one JSON tree.
Conditional PUT with If-Match protects against changes after GET. A stale
ETag forces another collision check, with at most four attempts. A lost
response leaves the commit unconfirmed. Retrying preserves existing data.
The caller must supply normalized thread identity, aliases and discovered
physical keys before declaring a target resolved. Unknown historical mappings
must stay private. A production design still needs an atomic guard across
paths with appropriate authorization. Never redirect this test adapter at a
live root. A whole-tree write is unsuitable for production, in particular
for large data, priorities and concurrent edits.

## Family checks

* The JVM helper compiles GridDetector.locate and the Makor template from
  the verified archive. The Hafuch mask comes from HafuchGridTemplate in
  the 218 patch. Only the matching series enables recovery. Makor also
  requires its original Dekel title. New group downloads preserve the
  successful loader's title and thread. Legacy snapshots without a title
  keep generic detection. Android scaling is approximated with Java2D.
  The extra server scans at 800 and 1000 and conservative rejection of
  small grids remain QA-specific.
* audit_private checks each slot against Kotlin wordLengthForNumber,
  in addition to topology signature, start numbers and directions.
  This proves consistency with the supplied grid. Comparing the actual
  printed lengths and identifying joint clues remain separate review steps.
* Replay follows Claude, Gemini Flash, Sol and Gemini Lite in order.
  Only Claude on MAARIV_ODED_ROZEN adapts printed tuples for board order.
  A sibling page-lines.txt can provide OCR line breaks in replay. Absent
  evidence uses the direct reading unless the length field itself wraps.
  Replay tests cannot establish provider quality or live timeout behavior.
* The private job compares verified publisher output with the independent
  Groups scan before creating a PressReader draft. The Kotlin helper runs
  border, lattice and minimal structural repair on the publisher image only.
  The source bitmap, local cuts and stored phone data are never rewritten.
  A mismatch or optional gray cell prevents automatic handoff. The phone
  can handle interactive ambiguity. The server still needs a matching page
  for crops. Local Tesseract, page scaling and segment heuristics may differ
  from Android. Review gating remains in effect.
* Rebuild the helper with the current QA workflow before running this suite.
  test_parity uses synthetic grid images and provider replies. The two
  environment variables above enable both emulator and JVM tests. The audit
  recomputes logical links and rechecks PressReader against archived data
  without overwriting older drafts. Legacy warning totals may therefore
  differ from their stored values.
