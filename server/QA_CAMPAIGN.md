# Private Higi QA campaign

Runs one issue per family from sources.REQUIRED. Scope is a single campaign in
one persistent private directory. Never put its contents or credentials in git,
CI artifacts, public logs or Firebase. No server deployment or Android changes.
The CLI does not scan, publish, schedule, or write back to the snapshot.

## Offline

Follow README.md to build the current Kotlin engine including the SeriesPrompt
patch, install Hebrew and English Tesseract data and prepare a fresh sources.db.
Review the scanner coverage and snapshot dates. Use a private account and an
existing fixed, owner-only private directory outside the checkout.

    python qa_campaign.py --state "$state" --private "$private" --engine engine.jar --tessdata "$TESSDATA_DIR"
    python qa_campaign.py --private "$private" --report

Pass --locks with the same source-hash lock file as private_job if present.
Locked primary pages are blocked. With locks present, multi-page bundles are
blocked because alternate PNG hashes cannot reliably identify original locks.
Optional --scans DIR reads DIR/FAMILY/sources.json and page-2.png etc. following
the replay convention. Only supply manually verified alternate scans of the same issue.
A missing family, invalid grid, unusable model request or missing publisher match
blocks the whole paid run. Selection uses the highest numbered or dated page per
family in the snapshot. OTHER is an unclassified review queue outside REQUIRED.
The two structured families require matched publisher evidence. No AI substitution.
The remaining cases exercise decode.process, including the focused Flash repair,
fallback order, linked clues, selected page handling and local OCR. The Maariv
line evidence is local Tesseract output and still needs review.

For a network-free contract test set HIGI_WORKER_SOURCE to the private, unmodified
higi-worker-0.15.241.js file and run python -m unittest test_qa_campaign with Node 22+
on PATH. The fixture pins its SHA-256, uses a temporary local issuer and replaces
all outgoing fetch calls with synthetic responses. It cannot check deployed secrets.

## Separate future authorized run

Use the original Worker origin from Cloudflare, verified independently before
setting HIGI_WORKER_URL (https://higi-openai.<account>.workers.dev). Supply a
legitimately issued active Firebase App Check token for Higi in HIGI_APP_CHECK,
an active Firebase user ID token in HIGI_ID_TOKEN and a dedicated Gemini project
API key in HIGI_GEMINI_KEY via a private environment. Never paste them in chat.
An Admin SDK service account alone does not supply these client credentials.
If fresh credentials are unavailable leave the run disabled. No token refresh,
App Check bypass, or production rule changes. The deployed Worker must already
have its Anthropic, OpenAI and Firebase lookup secrets. Check credential lifetime,
provider model access, current standard tariffs, credit availability and Worker
quota before enabling. A health response only checks version labels.

Optional credential check before any paid approval:

    python qa_probe.py

The probe prints only booleans and the names of missing environment variables.
It checks the pinned Worker health contract and then sends deliberately invalid
JSON to its two authenticated decode routes. The reviewed Worker must reject
this before inference. Gemini checks use only the models.get metadata endpoint.
The probe never sends puzzle data, invokes a model or writes to Firebase.
It checks access to the authentication routes, not the provider billing account
or upstream API key status. The transport requires direct HTTPS with verified
TLS; a successful browser or proxy health check alone does not establish
connectivity from the campaign runtime. Keep credentials in a trusted runtime,
never in command arguments, source files, chat or logs.

Only after separate paid approval, set HIGI_QA_APPROVAL to ALLOW_ONE_USD2_CAMPAIGN
and add --live to the preflight command. Both switches are necessary. The command
rebuilds the plan, checks /health and creates an exclusive started marker.
Use only one persistent private directory. Do not delete, copy or reset the marker,
ledger or campaign folder to retry. Inspect private per-family JSON and the report
even on failure. Report output includes issue identifiers. Review printed text,
links, ordering and segment placement against originals before any downstream use.

## Spending policy

The local limit is USD 2.00 for this campaign's model requests. Ledger values
are integer nanodollars (divide by 1,000,000,000). Each call, including repairs
and fallbacks, commits a reservation before transmission. Under the checked
payload envelope we reserve 128,000 input tokens plus the provider output maximum
(10,000 Worker, 16,000 Flash, 8,192 Lite). At most one outstanding request.
A refusal can occur below USD 2.00. Unknown charges remain held and block
further calls. Do not retry timeouts. Reconcile with provider billing separately.
The reserve is a conservative input allowance, not a provider-enforced token cap.
Unexpected prices, provider behavior, taxes, unrelated traffic and infrastructure
charges cannot be controlled by this client. Use isolated provider billing controls
if an invoice-level guarantee is required.

Standard USD per million input/output tokens used for estimates from reported
usage, including reasoning. No cache discounts or free-tier credits assumed.

* Claude Sonnet 5.6 and GPT-6 Sol each 2/10.
* Gemini 3.8 Flash 0.75/3.75 through 2026-12-31 UTC, then 1.50/7.50.
  Reservations always use the higher tariff.
* Gemini 3.5 Flash-Lite 0.30/2.50.

Recheck https://platform.claude.com/docs/en/models/sonnet-5-6/overview ,
https://developers.openai.com/api/docs/models/gpt-6-sol and
https://aistudio.google.com/docs/pricing before use.
