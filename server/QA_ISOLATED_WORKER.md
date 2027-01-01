# Isolated, default-disabled QA Worker

The dedicated service is higi-server-qa. It has no dependence on Firebase
credentials or on the production Worker deployment. It uses the pinned private
0.15.241 transcription code to preserve the prompt and response contracts.
The generator checks the original SHA-256. It removes Firebase-specific
authentication and wraps the private copy in an independent authorization gate.
Do not commit the generated Worker, its configuration or server-token to Git.
No secrets, images or puzzle data belong in public logs.

Prepare locally in a persistent owner-only directory:

    python qa_worker_setup.py /private/higi-worker-0.15.241.js /private/higi-qa-worker
    node test_qa_worker.mjs /private/higi-qa-worker/worker.mjs

This creates a randomly generated 256-bit bearer credential (stored in
server-token, mode 0600), its SHA-256 verifier in wrangler.toml, and worker.mjs.
It leaves any existing token intact. QA_ENABLE_AI is false. No API keys are
included. The test replaces all upstream fetches with mock responses.
The default Worker responds to /health; /ready requires the credential and
only reports provider-key presence and inference status. The three paid routes
reject requests even with valid authorization until deliberately enabled.

## Deployment and future separate paid approval

Use the existing Free Workers account. Deploy the generated private module and
configuration directly as a **new** Worker, with an authenticated Cloudflare
deployment session scoped to the intended account. Do not deploy the default
template, link the public Git repository to Cloudflare, change higi-openai,
enable previews or upgrade the account. Check that /health reports
higi-server-qa-v1, authConfigured true, paidEnabled false, and that /ready
rejects an unauthorized request. Use the private credential for /ready.
Never enter provider keys into source control. Future authorized configuration
uses secret bindings ANTHROPIC_API_KEY, OPENAI_API_KEY and GEMINI_API_KEY for
the QA Worker only. A key presence flag does not verify the provider account.

The campaign requires the isolated encrypted route (no production fallback).
It requires HIGI_QA_WORKER_URL, HIGI_QA_SERVER_TOKEN and the independently
verified HIGI_QA_SERVER_PUBLIC_KEY; no Firebase credentials are needed.
Set QA_ENABLE_AI to true only after separate paid approval.
No data is written to the existing app, production Worker or Firebase.

## Read-only signed preflight

`qa_signed_probe.py` requires the Python `cryptography` package. The permanent
43-character token derives an Ed25519 signing key using a domain-separated
SHA-256 seed. `qa_worker_setup.py` writes only the public key (bound to the
existing token hash) as `QA_PROBE_PUBLIC_KEY`. Do not publish the generated
configuration or token. The deployed Worker accepts the signature only for
allowlisted GET readiness/model-metadata requests, with no query, only while
paid inference is disabled, and within a 60-second clock window. Replays within
that window can only repeat read-only metadata requests. The GET proof is not itself a transport for images or inference. Rotating the
bearer requires regenerating the public binding. Do not send the bearer to an
intercepting proxy. The separate encrypted POST protocol below uses the same
proof-of-possession key with a distinct message format.
The OpenAI and Anthropic endpoints make fixed GET model metadata requests and
return only minimal metadata (no keys, no prompts, no inference). Run
`node test_qa_signed_probe.mjs /private/higi-qa-worker/worker.mjs` for local
signature and route tests with mocked provider responses.

## Encrypted transport and server budget

Bind a dedicated, empty D1 Free database to QA_DB on the isolated QA Worker
only; never bind a production database. No preview binding. GET /transport/key
while disabled initializes the ECDH key and tables if absent; independently
verify the returned public_hex via the authenticated Cloudflare D1 console:
`SELECT public_hex FROM qa_transport_keys WHERE id=1;`. Never select or export
the private_jwk. Pin the exact verified public key locally (untrusted transport
metadata alone cannot establish trust). Disable logs and traces. Use HTTPS
plus ECDH P-256, HKDF-SHA256, separate AES-256-GCM directional keys and Ed25519
request signatures. IDs and timestamps bind each request and response. Do not
send the permanent bearer or plaintext images via the proxy. The probe mode
returns only the byte count and digest, provider presence and current budget.
No images, prompts or decoded responses are persisted by the Worker in D1.
The server-held private key is accessible to authorized Cloudflare account
administrators; this design does not claim forward secrecy against subsequent
compromise of that key.

Both the local ledger and D1 count integer nanodollars. The server atomically
reserves a conservative per-request amount against the 2 USD campaign cap,
blocks replay and simultaneous/unresolved paid calls, and settles using actual
reported token usage. Unknown/invalid usage remains pending and blocks further
paid requests. Direct paid routes are denied even with the bearer. Pricing
and token ceilings must be revalidated before enabling inference; the cap is
an application guard, not a guaranteed provider invoice ceiling. Unexpected
provider pricing or usage, delayed reporting and supplier-side charges are
not controlled by D1. No auto retries or automatic upgrades.

Run the campaign without flags for offline preparation, or with
`--transport-preflight` (and the three private environment values) to test
actual image transfer without invoking provider models. Do not combine with
`--live`. Run `python -m unittest test_qa_transport` with QA_TEST_WORKER set to
the generated private Worker for cross-language cryptography and SQLite-backed
mock D1 tests. The Cloudflare Free CPU cap may constrain large images; test
representative sizes with the probe before enabling paid mode.
