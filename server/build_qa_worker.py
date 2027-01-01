"""Generate private standalone QA Worker using the pinned transcription implementation."""
import argparse
import hashlib
from pathlib import Path

SHA = "90017fd53b11fb20e5c52ea6d7f63c8ed9caaaf55f6c21143a38d6a0a25f3333"
def build(original, output):
    raw = original.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Unexpected Worker source")
    src = raw.decode()
    # Exclude the production Firebase app identity and all token-verification glue.
    src = src[src.index("const OPENAI_MODEL"):].replace("export default {", "const upstream = {", 1)
    start = src.index("      // Require Firebase App Check")
    end = src.index("      if (url.pathname === \"/qa/claude\")", start)
    src = src[:start] + src[end:]
    start = src.index("// ---------- Firebase App Check verification ----------")
    end = src.index("const QA_MODEL =", start)
    src = src[:start] + src[end:]
    start = src.index("  if (!env.ANTHROPIC_API_KEY", src.index("async function claudeDecode"))
    end = src.index("  let body;", start)
    src = src[:start] + '  if (!env.ANTHROPIC_API_KEY) return json({ok:false,error:"Claude disabled"},503);\n' + src[end:]
    # Do not follow redirects containing upstream provider credentials.
    src = src.replace('method: "POST",\n          headers:', 'method: "POST",\n          redirect: "manual",\n          headers:')
    src = src.replace('method: "POST",\n      headers:', 'method: "POST",\n      redirect: "manual",\n      headers:')
    assert "verifyAppCheckToken(" not in src and "identitytoolkit.googleapis.com" not in src
    template = Path(__file__).with_name("qa_worker_gate.mjs").read_text()
    transport = Path(__file__).with_name("qa_transport_gate.mjs").read_text()
    output.write_text(src + "\n" + transport + "\n" + template)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    build(a.original, a.output)
