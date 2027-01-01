"""Single private campaign. Integer nanodollars, no automatic retries."""
import base64
import io
import json
import re
import sqlite3
from datetime import datetime, timezone
from urllib import error, request

from PIL import Image
from decode import MODELS

CAP = 2_000_000_000
CLAUDE, FLASH, SOL, LITE = MODELS
# Standard rates per token. Reserve Flash at the higher January tariff.
RATES = {CLAUDE: (2000, 10000), SOL: (2000, 10000),
         FLASH: (1500, 7500), LITE: (300, 2500)}
OUTPUT = {CLAUDE: 10000, SOL: 10000, FLASH: 16000, LITE: 8192}
INPUT = 128000
GOOGLE = "https://generativelanguage.googleapis.com/v1beta/models/"


class Stop(RuntimeError):
    """Must escape decode.chain even if another model is available."""


def integer(n):
    if type(n) is not int or n < 0:
        raise Stop("invalid usage")
    return n


def measure(model, reply, day):
    a, b = RATES[model]
    if model in (FLASH, LITE):
        u = reply["usageMetadata"]
        i = integer(u["promptTokenCount"])
        o = integer(u.get("candidatesTokenCount", 0)) + integer(u.get("thoughtsTokenCount", 0))
        o = max(o, integer(u["totalTokenCount"]) - i)
        if u["totalTokenCount"] < i or u.get("toolUsePromptTokenCount"):
            raise Stop("unexpected usage")
        if model == FLASH and day <= "2026-12-31":
            a, b = 750, 3750
    else:
        u = reply["usage"]
        i, o = integer(u["input_tokens"]), integer(u["output_tokens"])
        if reply.get("model") != model or u.get("service_tier") not in (None, "standard", "default"):
            raise Stop("unexpected model or tier")
        if u.get("cache_creation_input_tokens") or u.get("cache_read_input_tokens"):
            raise Stop("unexpected cache tariff")
    if not i or i > INPUT or o > OUTPUT[model]:
        raise Stop("usage outside envelope")
    return i, o, i*a + o*b


class Ledger:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("""create table if not exists calls(
          issue text, model text, pass integer, at text default current_timestamp,
          hold integer, day text, input integer, output integer, cost integer,
          status integer, primary key(issue,model,pass))""")

    def reserve(self, issue, model):
        a, b = RATES[model]
        hold = INPUT*a + OUTPUT[model]*b
        self.db.execute("begin immediate")
        try:
            paid, pending = self.db.execute(
                "select coalesce(sum(cost),0),count(*)-count(cost) from calls"
            ).fetchone()
            if pending or paid + hold > CAP:
                raise Stop("unresolved charge or insufficient budget")
            n = self.db.execute("select count(*) from calls where issue=? and model=?",
                                (issue, model)).fetchone()[0]
            if n >= (2 if model == FLASH else 1):
                raise Stop("duplicate call")
            ticket = self.db.execute("insert into calls(issue,model,pass,hold) values(?,?,?,?)",
                                     (issue, model, n+1, hold)).lastrowid
            self.db.commit()
            return ticket
        except BaseException:
            self.db.rollback()
            raise

    def report(self):
        self.db.row_factory = sqlite3.Row
        rows = [dict(r) for r in self.db.execute("select * from calls order by rowid")]
        self.db.row_factory = None
        return dict(cap=CAP, unit="nanodollar", calls=rows,
                    measured=sum(r["cost"] or 0 for r in rows),
                    pending=sum(r["hold"] for r in rows if r["cost"] is None))


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Stop("redirect denied")


def send(url, headers, data=None):
    client = request.build_opener(request.ProxyHandler({}), NoRedirect())
    try:
        response = client.open(request.Request(url, data, headers), timeout=155)
    except error.HTTPError as exc:
        response = exc
    with response:
        return response.status, json.loads(response.read(4_000_000))


def wire(model, body):
    if model in (CLAUDE, SOL):
        body = dict(body, decodeFormat="exact-clue-keys-v1")
        numbers = body["acrossNumbers"] + body["downNumbers"]
        if (body["model"] != model or body["geometry"] is not False or
                body["diagnosticModelOverride"] is not False or body["reasoningEffort"] != "low"
                or len(numbers) > 100 or any(not 0 < integer(k) <= 999 for k in numbers)):
            raise Stop("worker contract")
        scans = [s.split(",", 1)[1] for s in body["images"]]
        if len(scans) > 3 or any(len(s) > 6990508 for s in scans):
            raise Stop("worker image limit")
    else:
        parts = body["contents"][0]["parts"]
        scans = [p["inline_data"]["data"] for p in parts if "inline_data" in p]
        if (len(scans) > 5 or body["generationConfig"]["maxOutputTokens"] != OUTPUT[model]
                or sum(len(p.get("text","").encode()) for p in parts) > 24000):
            raise Stop("Gemini envelope")
    data = json.dumps(body, ensure_ascii=False).encode()
    if not scans or len(data) > 19_000_000:
        raise Stop("payload size")
    for s in scans:
        with Image.open(io.BytesIO(base64.b64decode(s, validate=True))) as im:
            if max(im.size) > 6000 or im.width*im.height > 12_000_000:
                raise Stop("image dimensions")
    return data


class Client:
    def __init__(self, ledger, env, http=send):
        self.ledger, self.http = ledger, http
        self.url = env["HIGI_WORKER_URL"].rstrip("/")
        if not re.fullmatch(r"https://higi-openai\.[a-z0-9-]+\.workers\.dev", self.url):
            raise Stop("invalid Worker origin")
        self.app, self.uid, self.key = (env[k] for k in
            ("HIGI_APP_CHECK", "HIGI_ID_TOKEN", "HIGI_GEMINI_KEY"))
        if not all(v.strip() for v in (self.app, self.uid, self.key)):
            raise Stop("missing credentials")

    def health(self):
        status, info = self.http(self.url+"/health", {})
        if status != 200 or not info.get("ok") or any(info.get(k) != v for k,v in {
            "service":"higi-openai", "claudeAutoVersion":"0.15.241",
            "claudeAutoModel":CLAUDE, "claudeAutoEffort":"low", "model":SOL,
            "workerVersion":"boxes-v10-unreleased-rtl-length-order-check"
        }.items()):
            raise Stop("unexpected Worker")

    def destination(self, model):
        headers = {"Content-Type":"application/json"}
        if model in (CLAUDE, SOL):
            url = self.url + ("/decode/claude" if model == CLAUDE else "/decode")
            headers["X-Firebase-AppCheck"] = self.app
            if model == CLAUDE:
                headers["Authorization"] = "Bearer " + self.uid
        else:
            url = GOOGLE + model + ":generateContent"
            headers["x-goog-api-key"] = self.key
        return url, headers

    def exchange(self, model, data):
        url, headers = self.destination(model)
        return self.http(url, headers, data)

    def call(self, issue, model, body):
        data = wire(model, body)
        ticket = self.ledger.reserve(issue, model)
        try:
            status, reply = self.exchange(model, data)
            day = datetime.now(timezone.utc).date().isoformat()
            i, o, cost = measure(model, reply, day)
            updated = self.ledger.db.execute("""update calls set day=?,input=?,output=?,cost=?,status=?
              where rowid=? and cost is null and hold>=?""", (day,i,o,cost,status,ticket,cost))
            if updated.rowcount != 1:
                raise Stop("reservation mismatch")
        except Exception:
            raise Stop("unconfirmed usage, reservation retained") from None
        if model in (FLASH, LITE) and not reply.get("modelVersion",model).startswith(model):
            raise Stop("unexpected Gemini version")
        if status in (401,403,429):
            raise Stop("auth or quota")
        if status != 200 or (model in (CLAUDE,SOL) and reply.get("ok") is not True):
            raise ValueError("metered rejection")
        return reply


class IsolatedClient(Client):
    """Only the separate QA Worker gets the server credential; no Firebase tokens."""
    def __init__(self, ledger, env, http=send):
        self.ledger, self.http = ledger, http
        self.url = env["HIGI_QA_WORKER_URL"].rstrip("/")
        if not re.fullmatch(r"https://higi-server-qa\.[a-z0-9-]+\.workers\.dev", self.url):
            raise Stop("invalid QA Worker origin")
        self.token = env["HIGI_QA_SERVER_TOKEN"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", self.token):
            raise Stop("invalid server credential")

    def health(self, require_paid=True):
        status, info = self.http(self.url + "/health", {})
        if (status != 200 or info.get("ok") is not True or
                info.get("service") != "higi-server-qa" or
                info.get("version") != "higi-server-qa-v1" or
                info.get("authConfigured") is not True):
            raise Stop("unexpected QA Worker")
        status, ready = self.http(self.url + "/ready", self.auth())
        if status != 200 or ready.get("ok") is not True or ready.get("version") != info["version"]:
            raise Stop("QA authentication failed")
        if require_paid and (ready.get("paidEnabled") is not True or
                             ready.get("providers") != {"claude":True,"openai":True,"gemini":True}):
            raise Stop("QA inference not enabled or provider not configured")
        return ready

    def auth(self):
        return {"Authorization":"Bearer " + self.token}

    def destination(self, model):
        path = "/decode/claude" if model == CLAUDE else "/decode" if model == SOL else "/decode/gemini/" + model
        return self.url + path, {"Content-Type":"application/json", **self.auth()}


class EncryptedClient(IsolatedClient):
    def __init__(self, ledger, env, http=None):
        super().__init__(ledger, env)
        from qa_transport import exchange, post
        self.pin = env["HIGI_QA_SERVER_PUBLIC_KEY"]
        if not re.fullmatch(r"04[a-f0-9]{128}", self.pin):
            raise Stop("missing independently verified public key")
        self.secure = lambda data, mode: exchange(self.url, self.token.encode(), self.pin, data, mode, http or post)

    def health(self, require_paid=True):
        import hashlib
        value = b"higi QA health"
        info = self.secure(value, "probe")
        if (info.get("ok") is not True or info.get("sha256") != hashlib.sha256(value).hexdigest()
                or info.get("bytes") != len(value) or info.get("budget", {}).get("cap") != CAP
                or info["budget"].get("pending") != 0 or info["budget"].get("measured") != 0):
            raise Stop("QA transport or campaign budget unavailable")
        if require_paid and (info.get("paidEnabled") is not True or info.get("providers") != {"claude":True,"openai":True,"gemini":True}):
            raise Stop("QA inference not enabled or provider not configured")
        return info

    def exchange(self, model, data):
        payload = json.dumps({"model":model,"body":json.loads(data)},ensure_ascii=False).encode()
        reply = self.secure(payload,"decode")
        return reply["status"], reply["reply"]
