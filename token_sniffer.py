import base64
import json
import os
import time
from mitmproxy import http

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SESSION_FILE = os.environ.get(
    "TFT_SESSION_FILE",
    os.path.join(BASE_DIR, "current_session.json"),
)
SESSIONS_DIR = os.path.join(BASE_DIR, "sessions")
PENGU_RECORD_FLAG = os.path.join(BASE_DIR, "pengu_record.flag")
PENGU_RECORD_RAW = os.path.join(BASE_DIR, "pengu_record_raw.jsonl")

PENGU_IGNORE_PATH_PARTS = (
    "/parties-ledge/",
    "/team-builder-ledge/",
    "/missions/tags",
    "/profiles-sgp/",
    "/gsm/v1/loadouts/",
    "/telemetry",
    "/metrics",
    "/logs",
)


def _templatize_pengu_str(text: str, puuid: str, account_id, region: str) -> str:
    if not text:
        return text
    out = text
    if puuid:
        out = out.replace(puuid, "{puuid}")
    act = str(account_id or "").strip()
    if len(act) >= 6:
        out = out.replace(act, "{account_id}")
    if region:
        out = out.replace(f"/{region}/", "/{region}/")
        out = out.replace(f"region={region}", "region={region}")
    return out


def decode_jwt_payload(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return {}
        pad = "=" * (-len(parts[1]) % 4)
        raw = base64.urlsafe_b64decode(parts[1] + pad)
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}


def read_json_safe(path: str) -> dict:
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def write_json_atomic(path: str, data: dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


class TokenSniffer:
    def __init__(self):
        self.last_exp_by_sub = {}
        self.last_pp_exp_by_sub = {}

    def request(self, flow: http.HTTPFlow):
        host = flow.request.pretty_host
        is_lol = "lol.sgp.pvp.net" in host
        is_pp = "pp.sgp.pvp.net" in host
        if not is_lol and not is_pp:
            return

        auth = flow.request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return
        token = auth[7:].strip()
        payload = decode_jwt_payload(token)
        sub = payload.get("sub", "")
        exp = int(payload.get("exp", 0))
        if not sub or exp <= 0:
            return

        sub_path = os.path.join(SESSIONS_DIR, f"{sub}.json")

        if is_pp:
            if exp <= self.last_pp_exp_by_sub.get(sub, 0):
                return
            self.last_pp_exp_by_sub[sub] = exp
            prev = read_json_safe(sub_path)
            if prev.get("puuid") and prev.get("puuid") != sub:
                prev = {}
            prev["puuid"] = sub
            prev["pp_bearer"] = token
            prev["pp_exp"] = exp
            prev["pp_host"] = f"https://{host}"
            prev["pp_updated_at"] = int(time.time())
            write_json_atomic(sub_path, prev)
            cur_def = read_json_safe(DEFAULT_SESSION_FILE)
            if prev.get("bearer") or cur_def.get("puuid") in ("", None, sub):
                write_json_atomic(DEFAULT_SESSION_FILE, prev)
            print(f"[token_sniffer] saved pp_bearer puuid={sub} exp_in={exp - int(time.time())}s")
            return

        extra = {}
        p = flow.request.path.split("?")[0]
        if flow.request.method == "PUT" and "/parties-ledge/v1/players/" in p:
            try:
                body = json.loads(flow.request.get_text(strict=False) or "{}")
                mpr = body.get("multiProductRegistration", {})
                pt = mpr.get("playerTokens", {})
                if pt.get("userInfoToken"):
                    extra["user_info_token"] = pt["userInfoToken"]
                if pt.get("leaguesToken"):
                    extra["leagues_token"] = pt["leaguesToken"]
                if mpr.get("productRegistrations"):
                    extra["product_registrations"] = mpr["productRegistrations"]
            except Exception:
                pass

        if exp <= self.last_exp_by_sub.get(sub, 0) and not extra:
            return

        self.last_exp_by_sub[sub] = exp
        prev = read_json_safe(sub_path)

        data = {
            "bearer": token,
            "puuid": sub,
            "account_id": payload.get("actid"),
            "region": payload.get("reg", "VN2"),
            "exp": exp,
            "iat": payload.get("iat", int(time.time())),
            "user_agent": flow.request.headers.get(
                "user-agent",
                "TFT/Shipping.rls-19.1.0.6045507 (http-eventloop) Android/14",
            ),
            "host": f"https://{host}",
            "updated_at": int(time.time()),
            "user_info_token": extra.get("user_info_token", prev.get("user_info_token", "")),
            "leagues_token": extra.get("leagues_token", prev.get("leagues_token", "")),
            "product_registrations": extra.get("product_registrations", prev.get("product_registrations", {})),
            "pp_bearer": prev.get("pp_bearer", ""),
            "pp_exp": prev.get("pp_exp", 0),
            "pp_host": prev.get("pp_host", "https://apse1-red.pp.sgp.pvp.net"),
        }
        write_json_atomic(DEFAULT_SESSION_FILE, data)
        write_json_atomic(sub_path, data)
        print(f"[token_sniffer] saved puuid={sub} exp_in={exp - int(time.time())}s has_uit={bool(data['user_info_token'])}")

    def response(self, flow: http.HTTPFlow):
        if not os.path.exists(PENGU_RECORD_FLAG):
            return
        if not flow.response or not (200 <= flow.response.status_code < 300):
            return
        method = (flow.request.method or "").upper()
        if method not in ("POST", "PUT", "PATCH", "DELETE"):
            return

        host = flow.request.pretty_host
        is_lol = "lol.sgp.pvp.net" in host
        is_pp = "pp.sgp.pvp.net" in host
        if not is_lol and not is_pp:
            return

        path = flow.request.path
        if any(ig in path for ig in PENGU_IGNORE_PATH_PARTS):
            return

        auth = flow.request.headers.get("authorization", "")
        payload = decode_jwt_payload(auth[7:].strip()) if auth.startswith("Bearer ") else {}
        cur_def = read_json_safe(DEFAULT_SESSION_FILE)
        puuid = payload.get("sub") or cur_def.get("puuid", "")
        account_id = payload.get("actid") or cur_def.get("account_id", "")
        region = payload.get("reg") or cur_def.get("region", "VN2")

        raw_body = flow.request.get_text(strict=False) or ""
        rec = {
            "ts": time.time(),
            "method": method,
            "host_type": "pp" if is_pp else "lol",
            "path": _templatize_pengu_str(path, puuid, account_id, region),
            "content_type": flow.request.headers.get("content-type", "application/json"),
            "body": _templatize_pengu_str(raw_body, puuid, account_id, region),
            "status": flow.response.status_code,
        }
        try:
            with open(PENGU_RECORD_RAW, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"[token_sniffer] recorded pengu API: {method} {rec['host_type']} {rec['path']} -> {rec['status']}")
        except Exception:
            pass


addons = [TokenSniffer()]
