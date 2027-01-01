"""Prepare a private deployment directory; does not deploy or invoke providers."""
import argparse
import hashlib
import os
import secrets
from pathlib import Path
from build_qa_worker import build
from qa_signed_probe import binding

def setup(original, private):
    os.umask(0o077)
    private.mkdir(parents=True, mode=0o700, exist_ok=True)
    if private.is_symlink() or private.stat().st_mode & 0o077:
        raise ValueError("private directory required")
    token_file = private / "server-token"
    if not token_file.exists():
        with token_file.open("x") as fp:
            fp.write(secrets.token_urlsafe(32))
    if token_file.is_symlink() or token_file.stat().st_mode & 0o077:
        raise ValueError("private token file required")
    token = token_file.read_bytes()
    if len(token) != 43:
        raise ValueError("unexpected token")
    digest = hashlib.sha256(token).hexdigest()
    build(original, private / "worker.mjs")
    (private / "wrangler.toml").write_text(
        'name = "higi-server-qa"\nmain = "worker.mjs"\ncompatibility_date = "2026-12-31"\n'
        'workers_dev = true\npreview_urls = false\n\n[observability]\nenabled = false\n'
        '\n[vars]\nQA_ENABLE_AI = "false"\nQA_AUTH_SHA256 = "' + digest + '"\nQA_PROBE_PUBLIC_KEY = "' + binding(token) + '"\n')
    return private

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original", type=Path)
    p.add_argument("private", type=Path)
    args = p.parse_args()
    setup(args.original, args.private)
    print("Private Worker deployment files ready. No credential printed; paid inference disabled.")
