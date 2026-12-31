"""Validate credentials without inference, database writes or spend ledger changes."""
import argparse
import json
import os
from qa_meter import Client, Stop, FLASH, LITE, GOOGLE, OUTPUT

REQUIRED = ("HIGI_WORKER_URL", "HIGI_APP_CHECK", "HIGI_ID_TOKEN", "HIGI_GEMINI_KEY")


def check(env, http=None):
    missing = [k for k in REQUIRED if not env.get(k, "").strip()]
    if missing:
        return {"ready": False, "missing": missing, "checks": {}}
    checks = {}

    def result(name, operation):
        try:
            checks[name] = bool(operation())
        except Exception:
            checks[name] = False

    try:
        client = Client(None, env, **({"http": http} if http is not None else {}))
    except (ValueError, KeyError, Stop):
        return {"ready": False, "missing": [], "checks": {"configuration": False}}

    def health():
        client.health()
        return True

    result("worker_health", health)
    if checks["worker_health"]:
        # The pinned Worker verifies App Check and, for Claude, the active Firebase
        # account BEFORE parsing JSON. Malformed JSON must be rejected before any
        # inference call. Do not send valid JSON, a model request or images here.
        def worker(path, expected, authenticated=False):
            headers = {"Content-Type": "application/json", "X-Firebase-AppCheck": client.app}
            if authenticated:
                headers["Authorization"] = "Bearer " + client.uid
            status, reply = client.http(client.url + path, headers, b"{")
            return status == 400 and reply.get("ok") is False and reply.get("error") == expected

        result("worker_app_check", lambda: worker("/decode", "Invalid JSON body"))
        if checks["worker_app_check"]:
            result("worker_firebase_id", lambda: worker("/decode/claude", "Invalid JSON", True))

    # Gemini models.get returns metadata only, without invoking generateContent.
    def model_available(model):
        status, reply = client.http(GOOGLE + model, {"x-goog-api-key": client.key})
        return (status == 200 and reply.get("name") == "models/" + model
                and "generateContent" in reply.get("supportedGenerationMethods", [])
                and reply.get("outputTokenLimit", 0) >= OUTPUT[model])

    for model in FLASH, LITE:
        result(model, lambda m=model: model_available(m))
    names = ("worker_health", "worker_app_check", "worker_firebase_id", FLASH, LITE)
    return {"ready": all(checks.get(n) for n in names), "missing": [], "checks": checks}


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    report = check(os.environ)
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report["ready"] else 1)
