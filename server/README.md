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
