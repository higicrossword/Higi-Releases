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

The campaign client selects the isolated route when HIGI_QA_WORKER_URL is set.
It requires HIGI_QA_SERVER_TOKEN, with no Firebase credentials needed; all
provider requests use only the authenticated QA Worker. Keep the credentials
in a trusted environment. The client enforces the same persistent USD 2
campaign ledger and stops on unconfirmed usage. The Worker itself has no
shared spending ledger, so do not enable it or use it outside the controlled
campaign client. Set QA_ENABLE_AI to true only after separate paid approval.
The Cloudflare Free CPU allowance may constrain requests with large images;
verify actual runtime behavior in the separately approved campaign. Do not
upgrade automatically. No data is written to the existing app, production
Worker or Firebase.

## Read-only signed preflight

`qa_signed_probe.py` requires the Python `cryptography` package. The permanent
43-character token derives an Ed25519 signing key using a domain-separated
SHA-256 seed. `qa_worker_setup.py` writes only the public key (bound to the
existing token hash) as `QA_PROBE_PUBLIC_KEY`. Do not publish the generated
configuration or token. The deployed Worker accepts the signature only for
allowlisted GET readiness/model-metadata requests, with no query, only while
paid inference is disabled, and within a 60-second clock window. Replays within
that window can only repeat read-only metadata requests. It is not a transport
for images, real inference, or a substitute for end-to-end TLS. Rotating the
bearer requires regenerating the public binding. Do not send the bearer to an
intercepting proxy. All paid calls still require direct verified HTTPS and the
same budget ledger; no network or billing settings are changed by this probe.
The OpenAI and Anthropic endpoints make fixed GET model metadata requests and
return only minimal metadata (no keys, no prompts, no inference). Run
`node test_qa_signed_probe.mjs /private/higi-qa-worker/worker.mjs` for local
signature and route tests with mocked provider responses.
