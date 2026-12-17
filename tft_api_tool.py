import argparse
import base64
import difflib
import hashlib
import json
import os
import re
import shutil
import smtplib
import socket
import struct
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

import cv2
import numpy as np
import pytesseract
from curl_cffi import requests

if getattr(sys, "frozen", False):
    CURRENT_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
else:
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))

SESSION_FILE = os.path.join(CURRENT_DIR, "current_session.json")
PENGU_RECORD_FLAG = os.path.join(CURRENT_DIR, "pengu_record.flag")
PENGU_RECORD_RAW = os.path.join(CURRENT_DIR, "pengu_record_raw.jsonl")
PENGU_TEMPLATE_FILE = os.path.join(CURRENT_DIR, "pengu_skip_template.json")
PENGU_SKIPPED_PUUIDS: set[str] = set()
FILE_ACCOUNTS = os.path.join(CURRENT_DIR, "danh_sach_acc_web.txt")
FILE_DONE_1 = os.path.join(CURRENT_DIR, "acc_mode1_hoan_thanh.txt")
FILE_DONE_20 = os.path.join(CURRENT_DIR, "acc_hoan_thanh_20.txt")
FILE_WIN = os.path.join(CURRENT_DIR, "acc_trung.txt")
FILE_LOG = os.path.join(CURRENT_DIR, "acc_da_lam.txt")
NOTIFY_CONFIG_FILE = os.path.join(CURRENT_DIR, "notify_config.json")
NOTIFY_ENABLED = True
IMG_PATH = os.path.join(CURRENT_DIR, "img_data")
USED_ACCS_MEM = set()


def _find_ldplayer_adb_candidates() -> list[str]:
    cands = [
        os.path.join(CURRENT_DIR, "adb", "adb.exe"),
        os.path.join(CURRENT_DIR, "adb.exe"),
    ]
    if os.name == "nt":
        try:
            import winreg
            for root_h in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                for sub in (
                    r"Software\leidian\LDPlayer9",
                    r"Software\XuanZhi\LDPlayer9",
                    r"Software\leidian\LDPlayer",
                ):
                    try:
                        with winreg.OpenKey(root_h, sub) as k:
                            inst, _ = winreg.QueryValueEx(k, "InstallDir")
                            if inst:
                                cands.append(os.path.join(inst, "adb.exe"))
                    except OSError:
                        pass
        except Exception:
            pass
    for drive in ("C", "D", "E", "F"):
        cands.extend([
            rf"{drive}:\LDPlayer\LDPlayer9\adb.exe",
            rf"{drive}:\LDPlayer\adb.exe",
            rf"{drive}:\XuanZhi\LDPlayer9\adb.exe",
        ])
    return cands


def _find_tesseract_exec() -> str:
    cands = [
        os.path.join(CURRENT_DIR, "tesseract", "tesseract.exe"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for p in cands:
        if os.path.exists(p):
            return p
    return shutil.which("tesseract") or "tesseract"


pytesseract.pytesseract.tesseract_cmd = _find_tesseract_exec()

CATALOG_PRODUCT_ID = "388c3f86-0aa2-4840-b644-91f3a9d77ad0"
MISSIONS_PRODUCT_ID = "d1c2664a-5938-4c41-8d1b-61fd51052c22"
DEFAULT_STORE_ID = "beb18611-ad1f-46b1-9c26-cd69979d83e2"
DEFAULT_CATALOG_ENTRY_ID = "844b99e8-8780-4c3f-a0f4-fd6f8d378e2d"

KEYWORDS_VIP = (
    "chibi",
    "ti ni",
    "hang hieu",
    "dac cap",
    "dang cap",
    "prestige",
    "unbound",
    "arena",
    "san dau",
    "mythic",
)
KEYWORDS_MEDALLION = ("mythic medallion", "medallion", "huy chuong")
BANNER_STOPWORDS = {
    "drop", "table", "price", "with", "the", "and", "for", "set", "tft",
    "treasure", "realm", "realms", "store", "banner", "default", "fallback",
    "chibi", "prestige", "unbound", "arena", "standard", "highlight", "reward",
}

# Pixel-measured 1280x720 in-game coordinates (LD14)
POS_BUY_XP = (75, 650)
POS_SHOP_TOGGLE = (1195, 645)
POS_SHOP_SLOTS = [(357, 150), (561, 150), (765, 150), (969, 150), (1173, 150)]
POS_CLOSE_SHOP = (640, 420)
POS_SETTINGS = (1085, 42)
POS_LOBBY_SETTINGS = (1170, 42)
POS_LOGIN_WEBVIEW_CLOSE = (1222, 70)
POS_SURRENDER = (466, 584)
POS_CONFIRM_SURRENDER = (732, 420)
POS_CONFIRM_PENGU_SKIP = (732, 460)

ROUND_OCR_BOX = (330, 0, 530, 34)  # x1, y1, x2, y2 (fallback wide)
ROUND_OCR_BOXES = (
    (455, 2, 515, 34),  # shop closed (e.g. 3-6)
    (408, 0, 475, 32),  # shop open (e.g. 3-5)
    (330, 0, 530, 34),  # wide fallback
)
GOLD_OCR_BOX = (1200, 636, 1245, 670)
POS_NHIEM_VU_TRI_AN = (1125, 455)
POS_CUA_HANG = (180, 360)
POS_TRO_VE = (115, 42)

POPUP_TEMPLATES = (
    ("nut_doi_anr.png", 0.80),
    ("nut_dong_ung_dung.png", 0.80),
    ("nut_ok_opengl.png", 0.80),
    ("nutok.png", 0.80),
    ("nut_ket_noi_lai.png", 0.80),
    ("tich.png", 0.78),
    ("pengu_tiep_tuc.png", 0.78),
    ("nut_tiep_tuc.png", 0.80),
    ("popup_nhan_qua.png", 0.80),
    ("pengu_bo_qua.png", 0.76),
)

QUEUE_SAFE_POPUPS = {
    "nut_doi_anr.png",
    "nut_dong_ung_dung.png",
    "nut_ok_opengl.png",
    "nutok.png",
    "nut_ket_noi_lai.png",
    "tich.png",
}

LDCONSOLE_PATHS = (
    r"E:\LDPlayer\ldconsole.exe",
    r"E:\LDPlayer\LDPlayer9\ldconsole.exe",
    r"D:\LDPlayer\ldconsole.exe",
    r"D:\LDPlayer\LDPlayer9\ldconsole.exe",
    r"C:\LDPlayer\ldconsole.exe",
    r"C:\LDPlayer\LDPlayer9\ldconsole.exe",
)

READY_START_TEMPLATES = ("nut_bat_dau.png", "nut_san_sang.png")
ACCEPT_TEMPLATES = ("chapnhan.png", "accept.png")


def get_adb_exec() -> str:
    for p in _find_ldplayer_adb_candidates():
        if os.path.exists(p):
            return p
    return shutil.which("adb") or "adb"


ADB_EXEC = get_adb_exec()
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
FILE_LOCK = threading.RLock()
DEVICE_PROXY_MAP: dict[str, str] = {}
PROXY_DIRECT_UNTIL: dict[str, float] = {}
PROXY_ENSURE_CALLBACK = None
RECOVERING_DEVICES: set[str] = set()
REBOOTING_DEVICES: set[str] = set()
DEVICE_CRASH_TIMESTAMPS: dict[str, list[float]] = {}
DEVICE_ANR_TIMESTAMPS: dict[str, list[float]] = {}
CERT_CHECKED_DEVICES: set[str] = set()
VULKAN_CHECKED_DEVICES: set[str] = set()
DEVICE_LOGIN_LOCKS: dict[str, threading.Lock] = {}
DEVICE_LOGIN_LOCKS_GUARD = threading.Lock()
DEVICE_LOGIN_FAIL_STREAK: dict[str, list[str]] = {}
DEVICE_CAPTCHA_ALERT_AT: dict[str, float] = {}
DEVICE_LAST_LOGIN_USER: dict[str, str] = {}
_ACCOUNTS_NAMES_CACHE: dict[str, tuple[float, list[str]]] = {}


def register_proxy_ensure_callback(cb):
    global PROXY_ENSURE_CALLBACK
    PROXY_ENSURE_CALLBACK = cb


def clear_proxy_direct_cooldown(device_id: str | None = None):
    if device_id is None:
        PROXY_DIRECT_UNTIL.clear()
    else:
        PROXY_DIRECT_UNTIL.pop(device_id, None)


def is_proxy_direct_cooldown(device_id: str) -> bool:
    until = PROXY_DIRECT_UNTIL.get(device_id, 0.0)
    if until and time.time() < until:
        return True
    PROXY_DIRECT_UNTIL.pop(device_id, None)
    return False


def is_proxy_reachable(proxy_addr: str, timeout: float = 0.6) -> bool:
    if not proxy_addr or proxy_addr in (":0", "null", "None"):
        return False
    try:
        host, port_s = proxy_addr.rsplit(":", 1)
        port = int(port_s)
    except Exception:
        return False
    for target_host in ("127.0.0.1", host):
        try:
            with socket.create_connection((target_host, port), timeout=timeout):
                return True
        except Exception:
            continue
    return False


def _get_device_login_lock(device_id: str) -> threading.Lock:
    with DEVICE_LOGIN_LOCKS_GUARD:
        lk = DEVICE_LOGIN_LOCKS.get(device_id)
        if lk is None:
            lk = threading.Lock()
            DEVICE_LOGIN_LOCKS[device_id] = lk
        return lk


def register_device_proxy(device_id: str, proxy_addr: str):
    if proxy_addr and proxy_addr not in (":0", "null", "None"):
        DEVICE_PROXY_MAP[device_id] = proxy_addr


def get_device_proxy(device_id: str) -> str:
    try:
        res = subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "settings", "get", "global", "http_proxy"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
            timeout=5,
        )
        val = (res.stdout or "").strip()
        if val and val not in (":0", "null", "None"):
            return val
    except Exception:
        pass
    return ""


def set_device_proxy(device_id: str, proxy_addr: str):
    try:
        cur = get_device_proxy(device_id)
        if proxy_addr == ":0" and not cur:
            return
        if cur == proxy_addr:
            return
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "settings", "put", "global", "http_proxy", proxy_addr],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=5,
        )
    except Exception:
        pass


def disable_anr_dialog(device_id: str):
    """Clear any debug_app flag (which blocks TFT startup) and hide background ANR popups."""
    cmds = (
        ["shell", "am", "clear-debug-app"],
        ["shell", "settings", "put", "secure", "anr_show_background", "0"],
    )
    for args in cmds:
        try:
            subprocess.run(
                [ADB_EXEC, "-s", device_id, *args],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
                timeout=5,
            )
        except Exception:
            pass


def _prepare_mitm_android_cert() -> tuple[str, str] | tuple[None, None]:
    """Generate Android system CA filename (<md5_old_hash>.0) dynamically from the local
    user's ~/.mitmproxy/mitmproxy-ca-cert.pem so no private CA cert needs to be shipped.
    """
    pem_path = os.path.join(os.path.expanduser("~"), ".mitmproxy", "mitmproxy-ca-cert.pem")
    if os.path.exists(pem_path):
        try:
            from cryptography import x509

            with open(pem_path, "rb") as f:
                pem_bytes = f.read()
            cert = x509.load_pem_x509_certificate(pem_bytes)
            h_old = struct.unpack("<I", hashlib.md5(cert.subject.public_bytes()).digest()[:4])[0]
            cert_name = f"{h_old:08x}.0"
            out_dir = os.path.join(CURRENT_DIR, "sessions")
            os.makedirs(out_dir, exist_ok=True)
            out_path = os.path.join(out_dir, cert_name)
            with open(out_path, "wb") as f:
                f.write(pem_bytes)
            return out_path, cert_name
        except Exception:
            pass

    for fn in os.listdir(CURRENT_DIR):
        if re.fullmatch(r"[0-9a-f]{8}\.0", fn):
            return os.path.join(CURRENT_DIR, fn), fn
    return None, None


def ensure_system_ca_cert(device_id: str, log_fn=print, force: bool = False):
    """Ensure local mitmproxy System CA cert (<hash>.0) is bind-mounted in pid 1 + zygote/zygote64 on Android 14 LDPlayer."""
    if not force and device_id in CERT_CHECKED_DEVICES:
        return
    disable_anr_dialog(device_id)
    cert_local, cert_name = _prepare_mitm_android_cert()
    if not cert_local or not cert_name:
        CERT_CHECKED_DEVICES.add(device_id)
        return
    try:
        pids_res = subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "pidof", "zygote", "zygote64"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
            timeout=10,
        )
        pids = ["1"] + [p for p in pids_res.stdout.strip().split() if p.isdigit()]

        missing_pids = []
        for p in pids:
            chk = subprocess.run(
                [
                    ADB_EXEC, "-s", device_id, "shell",
                    f"su -c 'nsenter --mount=/proc/{p}/ns/mnt -- ls /apex/com.android.conscrypt/cacerts/{cert_name}'",
                ],
                capture_output=True,
                text=True,
                creationflags=NO_WINDOW,
                timeout=10,
            )
            if chk.returncode != 0 or cert_name not in chk.stdout:
                missing_pids.append(p)

        if not missing_pids and not force:
            CERT_CHECKED_DEVICES.add(device_id)
            return

        if missing_pids:
            log_fn(fmt_log("CERT", f"Đang tự cài chứng chỉ mitmproxy ({cert_name}) vào {device_id} (pids={','.join(missing_pids)})..."))
        else:
            log_fn(fmt_log("CERT", f"Đang làm mới file chứng chỉ mitmproxy ({cert_name}) trên {device_id}..."))

        subprocess.run(
            [ADB_EXEC, "-s", device_id, "push", cert_local, f"/data/local/tmp/{cert_name}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=15,
        )
        if missing_pids:
            setup_cmd = (
                "su -c 'setenforce 0; mkdir -p /data/local/tmp/cacerts "
                "&& cp -a /apex/com.android.conscrypt/cacerts/. /data/local/tmp/cacerts/ "
                f"&& cp /data/local/tmp/{cert_name} /data/local/tmp/cacerts/ "
                "&& chmod 644 /data/local/tmp/cacerts/* && chown root:root /data/local/tmp/cacerts/* "
                "&& chcon u:object_r:system_file:s0 /data/local/tmp/cacerts /data/local/tmp/cacerts/*'"
            )
        else:
            setup_cmd = (
                "su -c 'setenforce 0; mkdir -p /data/local/tmp/cacerts "
                f"&& cp /data/local/tmp/{cert_name} /data/local/tmp/cacerts/ "
                f"&& chmod 644 /data/local/tmp/cacerts/{cert_name} && chown root:root /data/local/tmp/cacerts/{cert_name} "
                f"&& chcon u:object_r:system_file:s0 /data/local/tmp/cacerts/{cert_name}'"
            )
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", setup_cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=15,
        )
        for p in missing_pids:
            for target in ("/apex/com.android.conscrypt/cacerts", "/system/etc/security/cacerts"):
                subprocess.run(
                    [
                        ADB_EXEC, "-s", device_id, "shell",
                        f"su -c 'nsenter --mount=/proc/{p}/ns/mnt -- mount --bind /data/local/tmp/cacerts {target}'",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                    timeout=10,
                )
        CERT_CHECKED_DEVICES.add(device_id)
        if missing_pids:
            log_fn(fmt_log("CERT", f"Đã mount xong chứng chỉ vào {device_id}!"))
    except Exception as e:
        log_fn(fmt_log("CERT", f"Lỗi mount chứng chỉ {device_id}: {e}"))


def fmt_log(tag: str, msg: str) -> str:
    now = datetime.now().strftime("%H:%M:%S")
    return f"[{now}] [{tag}] {msg}"


def list_adb_devices() -> list[str]:
    try:
        res = subprocess.run(
            [ADB_EXEC, "devices"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
            timeout=10,
        )
        devs = []
        for line in res.stdout.splitlines()[1:]:
            parts = line.strip().split()
            if len(parts) >= 2 and parts[1] == "device":
                devs.append(parts[0])
        return devs
    except Exception:
        return []


def adb_input_text(device_id: str, text: str):
    safe = text.replace(" ", "%s")
    try:
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "input", "text", safe],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=15,
        )
    except Exception:
        pass


def adb_clear_input_field(device_id: str, max_chars: int = 32):
    """Xoa sach text cu trong o input WebView truoc khi nhap tk/mk moi (tranh ghep 2 acc vao nhau)."""
    try:
        dels = " ".join(["67"] * max_chars)
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", f"input keyevent 123; input keyevent {dels}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=15,
        )
    except Exception:
        pass


def is_riot_login_webview(screen) -> bool:
    """Nhan dien dung cua so WebView dang nhap nen trang cua Riot (tranh nhan nham Home LD / sanh game)."""
    if screen is None or screen.size == 0:
        return False
    try:
        h, w = screen.shape[:2]
        top_bg = screen[int(h * 0.04):int(h * 0.14), int(w * 0.45):int(w * 0.80)]
        if top_bg.size == 0 or float(np.mean(top_bg)) < 200.0:
            return False
        left_bg = screen[int(h * 0.25):int(h * 0.55), int(w * 0.03):int(w * 0.12)]
        return left_bg.size > 0 and float(np.mean(left_bg)) >= 190.0
    except Exception:
        return False


def detect_wrong_credentials_banner(screen) -> bool:
    """Phat hien thong bao mau tim 'Ten tai khoan hoac mat khau cua ban co the khong dung' tren form Riot."""
    if not is_riot_login_webview(screen):
        return False
    try:
        h, w = screen.shape[:2]
        roi = screen[int(h * 0.30):int(h * 0.48), int(w * 0.04):int(w * 0.96)]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        purple = cv2.inRange(hsv, (130, 85, 110), (165, 255, 255))
        return cv2.countNonZero(purple) >= 450
    except Exception:
        return False


def release_unused_account(username: str):
    """Tra acc ve hang doi neu chua kip nhap ten TK (tranh dot acc khi game crash/treo man hinh)."""
    if not username:
        return
    with FILE_LOCK:
        USED_ACCS_MEM.discard(username)


def pick_next_account(
    accounts_file: str = FILE_ACCOUNTS,
    done_file: str = FILE_DONE_20,
) -> tuple[str, str] | None:
    """Thread-safe pick of next unused 'Thành công' account from accounts_file (skips done_file)."""
    if not accounts_file or not os.path.exists(accounts_file):
        return None
    with FILE_LOCK:
        done = set(USED_ACCS_MEM)
        if done_file and os.path.exists(done_file):
            try:
                with open(done_file, "r", encoding="utf-8") as f:
                    for line in f:
                        u = line.split("|")[0].strip()
                        if u:
                            done.add(u)
            except Exception:
                pass
        try:
            with open(accounts_file, "r", encoding="utf-8") as f:
                for line in f:
                    parts = [p.strip() for p in line.strip().split("|")]
                    if len(parts) < 2:
                        continue
                    user, pwd = parts[0], parts[1]
                    if not user or not pwd:
                        continue
                    if len(parts) >= 4:
                        status = parts[3]
                        if "Thành công" not in status:
                            continue
                    if user not in done:
                        USED_ACCS_MEM.add(user)
                        return user, pwd
        except Exception:
            pass
    return None


def lookup_account_password(username: str, accounts_file: str = FILE_ACCOUNTS) -> str:
    """Tra mat khau theo ten dang nhap (khong phan biet hoa/thuong) tu file danh sach acc."""
    if not username or not accounts_file or not os.path.exists(accounts_file):
        return ""
    u_low = username.strip().lower()
    try:
        with open(accounts_file, "r", encoding="utf-8") as f:
            for line in f:
                parts = [p.strip() for p in line.strip().split("|")]
                if len(parts) >= 2 and parts[0].lower() == u_low:
                    return parts[1]
    except Exception:
        pass
    return ""


def load_account_usernames(accounts_file: str = FILE_ACCOUNTS) -> list[str]:
    """Doc danh sach username tu file acc (co cache theo mtime de so khop Riot ID)."""
    if not accounts_file or not os.path.exists(accounts_file):
        return []
    try:
        mt = os.path.getmtime(accounts_file)
        cached = _ACCOUNTS_NAMES_CACHE.get(accounts_file)
        if cached and cached[0] == mt:
            return cached[1]
        names: list[str] = []
        seen: set[str] = set()
        with open(accounts_file, "r", encoding="utf-8") as f:
            for line in f:
                parts = [p.strip() for p in line.strip().split("|")]
                if len(parts) >= 2 and parts[0]:
                    low = parts[0].lower()
                    if low not in seen:
                        seen.add(low)
                        names.append(parts[0])
        _ACCOUNTS_NAMES_CACHE[accounts_file] = (mt, names)
        return names
    except Exception:
        return []


def is_account_in_done_file(username: str, done_file: str = FILE_DONE_20) -> bool:
    if not username or not done_file or not os.path.exists(done_file):
        return False
    u_low = username.strip().lower()
    try:
        with open(done_file, "r", encoding="utf-8") as f:
            for line in f:
                u = line.split("|")[0].strip().lower()
                if u and u == u_low:
                    return True
    except Exception:
        pass
    return False


def match_account_name(name_a: str, name_b: str) -> bool:
    """So khop ten acc / Riot ID (khong phan biet hoa thuong, cho phep sai so OCR 1 ky tu neu dai >=5)."""
    a = (name_a or "").strip().split("#")[0].strip().lower()
    b = (name_b or "").strip().split("#")[0].strip().lower()
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) >= 5 and len(b) >= 5 and abs(len(a) - len(b)) <= 1:
        return difflib.SequenceMatcher(None, a, b).ratio() >= 0.82
    return False


def read_lobby_riot_id(screen, accounts_file: str = FILE_ACCOUNTS) -> str:
    """Doc Riot ID (phan truoc #tag) o goc tren ben trai sanh TFT bang OCR
    va doi chieu voi danh sach acc (vi ten dang nhap trung Riot ID)."""
    if screen is None or screen.size == 0:
        return ""
    try:
        h, w = screen.shape[:2]
        x1, y1 = int(w * (134 / 1280.0)), int(h * (36 / 720.0))
        x2, y2 = int(w * (455 / 1280.0)), int(h * (84 / 720.0))
        crop = screen[y1:y2, x1:x2]
        if crop.size == 0:
            return ""
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        up = cv2.resize(gray, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        cfg = "--psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789#_-."
        candidates: list[str] = []
        for thr in (200, 185, 165, 150):
            _, th = cv2.threshold(up, thr, 255, cv2.THRESH_BINARY_INV)
            raw = pytesseract.image_to_string(th, config=cfg).strip()
            if not raw:
                continue
            gn = raw.split("#")[0].strip()
            gn = re.sub(r"[^A-Za-z0-9_.-]", "", gn).strip("._-")
            if len(gn) >= 4 and gn not in candidates:
                candidates.append(gn)
        if not candidates:
            return ""
        known = load_account_usernames(accounts_file)
        if known:
            known_low = {k.lower(): k for k in known}
            for cand in candidates:
                if cand.lower() in known_low:
                    return known_low[cand.lower()]
            best_name = ""
            best_ratio = 0.0
            for cand in candidates:
                cl = cand.lower()
                for k in known:
                    kl = k.lower()
                    if abs(len(cl) - len(kl)) > 1:
                        continue
                    r = difflib.SequenceMatcher(None, cl, kl).ratio()
                    if r > best_ratio:
                        best_ratio = r
                        best_name = k
            if best_name and best_ratio >= 0.78:
                return best_name
        return candidates[0]
    except Exception:
        return ""


def resolve_real_account(
    client: "TFTApiClient",
    cur_user: str = "",
    cur_pass: str = "",
    accounts_file: str = FILE_ACCOUNTS,
    device_id: str | None = None,
) -> tuple[str, str]:
    """Lay dung ten dang nhap that tu JWT user_info_token / Riot ID cua Riot va tra lai mat khau tuong ung."""
    try:
        client.refresh_from_disk()
    except Exception:
        pass
    jwt_riot = (client.riot_id or "").split("#")[0].strip()
    real_u = (client.username or "").strip() or jwt_riot
    if not real_u and device_id:
        try:
            sc_id = adb_screencap(device_id)
            if sc_id is not None and is_at_lobby(sc_id):
                real_u = read_lobby_riot_id(sc_id, accounts_file=accounts_file)
        except Exception:
            pass
    real_u = real_u or (cur_user or "").strip()
    if not real_u:
        return "", ""
    if cur_pass and cur_user and real_u.lower() == cur_user.strip().lower():
        real_p = cur_pass
    else:
        real_p = lookup_account_password(real_u, accounts_file=accounts_file) or (cur_pass if not client.username else "")
    return real_u, real_p


def save_completed_20_account(
    username: str,
    password: str,
    puuid: str,
    completed: int,
    max_matches: int,
    done_file: str = FILE_DONE_20,
    log_fn=print,
):
    ts = datetime.now().strftime("%H:%M:%S %d/%m/%Y")
    u_label = username or (puuid[:12] if puuid else "unknown")
    with FILE_LOCK:
        if username:
            USED_ACCS_MEM.add(username)
        with open(done_file, "a", encoding="utf-8") as f:
            f.write(f"{u_label} | {password} | {puuid} | {completed}/{max_matches} | {ts}\n")
    log_fn(fmt_log("LƯU ACC", f"Đã lưu acc xong {completed}/{max_matches} vào {os.path.basename(done_file)}: {u_label}"))
    cred_line = f"{u_label}|{password}" if password else u_label
    tg_msg = (
        f"✅ XONG ACC {completed}/{max_matches} TRẬN\n"
        f"{cred_line}\n"
        f"PUUID: {puuid}\n"
        f"Lúc: {ts}"
    )
    send_telegram_text(tg_msg, log_fn=log_fn, async_mode=True)


def save_completed_mode1_account(
    username: str,
    password: str,
    puuid: str,
    banner_name: str,
    rewards: list[dict],
    done_file: str = FILE_DONE_1,
    log_fn=print,
):
    ts = datetime.now().strftime("%H:%M:%S %d/%m/%Y")
    u_label = username or (puuid[:12] if puuid else "unknown")
    items = [f"{r['name']} x{r['delta']}" for r in rewards if classify_reward(r["name"]) != "SKIP"]
    summary = ", ".join(items) or "Chỉ ra Pha Lê / Không có vật phẩm"
    with FILE_LOCK:
        if username:
            USED_ACCS_MEM.add(username)
        with open(done_file, "a", encoding="utf-8") as f:
            f.write(f"{u_label} | {password} | {puuid} | {banner_name} | {summary} | {ts}\n")
    log_fn(fmt_log("LƯU CĐ1", f"Đã lưu vào {os.path.basename(done_file)}: {u_label} -> {summary}"))
    cred_line = f"{u_label}|{password}" if password else u_label
    tg_msg = (
        f"✅ XONG ACC CHẾ ĐỘ 1\n"
        f"{cred_line}\n"
        f"Banner: {banner_name}\n"
        f"Vật phẩm: {summary}\n"
        f"Lúc: {ts}"
    )
    send_telegram_text(tg_msg, log_fn=log_fn, async_mode=True)


def find_login_submit_arrow(screen) -> tuple[int, int] | None:
    """Tim nut mui ten do/cam dang nhap Riot (ho tro multi-scale template + nhan dien mau do/cam HSV)."""
    if screen is None or screen.size == 0:
        return None
    tpl_path = os.path.join(IMG_PATH, "nut_mui_ten.png")
    if os.path.exists(tpl_path):
        tpl = cv2.imread(tpl_path)
        if tpl is not None:
            for sc_f in (1.0, 0.75, 0.60, 0.50, 0.40):
                th = max(12, int(tpl.shape[0] * sc_f))
                tw = max(12, int(tpl.shape[1] * sc_f))
                if screen.shape[0] < th or screen.shape[1] < tw:
                    continue
                resized = tpl if sc_f == 1.0 else cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_AREA)
                res = cv2.matchTemplate(screen, resized, cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = cv2.minMaxLoc(res)
                if max_val >= 0.72:
                    return (max_loc[0] + tw // 2, max_loc[1] + th // 2)

    if not is_riot_login_webview(screen):
        return None

    try:
        h, w = screen.shape[:2]
        y_start = int(h * 0.38)
        roi = screen[y_start:int(h * 0.96), int(w * 0.12):int(w * 0.88)]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        m1 = cv2.inRange(hsv, (0, 120, 135), (20, 255, 255))
        m2 = cv2.inRange(hsv, (165, 120, 135), (180, 255, 255))
        mask = cv2.bitwise_or(m1, m2)
        kernel = np.ones((5, 5), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best = None
        best_area = 0
        for c in cnts:
            x, y, bw, bh = cv2.boundingRect(c)
            if bw < 36 or bh < 36 or bw > 180 or bh > 180:
                continue
            ratio = bw / float(bh)
            if not (0.72 <= ratio <= 1.38):
                continue
            area = cv2.contourArea(c)
            if area / float(bw * bh) < 0.62:
                continue
            pad_x, pad_y = max(2, bw // 5), max(2, bh // 5)
            inner = hsv[y + pad_y:y + bh - pad_y, x + pad_x:x + bw - pad_x]
            if inner.size == 0:
                continue
            white_px = cv2.countNonZero(cv2.inRange(inner, (0, 0, 195), (180, 55, 255)))
            if white_px / float(inner.shape[0] * inner.shape[1]) < 0.03:
                continue
            if area > best_area:
                best_area = area
                best = (int(w * 0.12) + x + bw // 2, y_start + y + bh // 2)
        return best
    except Exception:
        return None


def skip_tutorial_ui(device_id: str, client: "TFTApiClient | None" = None, log_fn=print):
    """Bo qua tran Huan luyen acc moi: Dong cua hang -> Cai dat -> NHAY TRAN -> Dau tich (tich.png)."""
    if client is not None:
        try:
            if client.leave_active_game():
                log_fn(fmt_log(device_id, "[HUẤN LUYỆN] Đã gửi API DELETE GSM thoát trận huấn luyện!"))
        except Exception:
            pass

    log_fn(fmt_log(device_id, "[HUẤN LUYỆN] Đóng cửa hàng -> Cài đặt -> Nhảy trận -> Tích ✓..."))
    pos_cfg = None
    for _ in range(3):
        sc = adb_screencap(device_id)
        if sc is None:
            time.sleep(0.5)
            continue
        pos_tich = find_template(sc, "tich.png", threshold=0.75)
        if pos_tich:
            adb_tap(device_id, *pos_tich)
            return
        pos_nt = find_template(sc, "nhay_tran.png", threshold=0.75)
        if pos_nt:
            adb_tap(device_id, *pos_nt)
            time.sleep(1.2)
            sc_cf = adb_screencap(device_id)
            p_ok = find_template(sc_cf, "tich.png", threshold=0.75) or POS_CONFIRM_SURRENDER
            adb_tap(device_id, *p_ok)
            return
        pos_cfg = find_template(sc, "nut_cai_dat.png", threshold=0.75)
        if pos_cfg:
            break
        adb_tap(device_id, *POS_CLOSE_SHOP)
        time.sleep(0.6)

    adb_tap(device_id, *(pos_cfg or POS_SETTINGS))
    time.sleep(1.2)
    sc_set = adb_screencap(device_id)
    pos_nt = find_template(sc_set, "nhay_tran.png", threshold=0.75) or POS_SURRENDER
    adb_tap(device_id, *pos_nt)
    time.sleep(1.2)
    sc_cf = adb_screencap(device_id)
    pos_ok = find_template(sc_cf, "tich.png", threshold=0.75) or POS_CONFIRM_SURRENDER
    adb_tap(device_id, *pos_ok)


def check_and_skip_tutorial_if_nhay_tran(device_id: str, client: "TFTApiClient | None" = None, log_fn=print) -> bool:
    """Kiem tra xem tran hien tai (VD treo o 1-2) co phai tran Huong dan Pengu khong bang cach mo Cai dat
    va tim nut nhay_tran.png. Neu co -> bam NHAY TRAN + tich.png (+ API DELETE GSM) va tra True.
    Neu khong phai (tran Dau Thuong that) -> dong bang Cai dat va tra False.
    """
    log_fn(fmt_log(device_id, "[HUẤN LUYỆN] Vòng 1-2 đứng yên -> mở Cài đặt kiểm tra nút NHẢY TRẬN..."))
    pos_cfg = None
    for _ in range(3):
        sc = adb_screencap(device_id)
        if sc is None:
            time.sleep(0.5)
            continue
        if find_template(sc, "nhay_tran.png", threshold=0.72):
            break
        pos_cfg = find_template(sc, "nut_cai_dat.png", threshold=0.74)
        if pos_cfg:
            adb_tap(device_id, *pos_cfg)
            time.sleep(1.3)
            break
        adb_tap(device_id, *POS_CLOSE_SHOP)
        time.sleep(0.6)
    else:
        adb_tap(device_id, *POS_SETTINGS)
        time.sleep(1.3)

    sc_set = adb_screencap(device_id)
    pos_nt = find_template(sc_set, "nhay_tran.png", threshold=0.72)
    if pos_nt:
        log_fn(fmt_log(device_id, "[HUẤN LUYỆN] Xác nhận đúng trận Hướng dẫn Pengu -> bấm NHẢY TRẬN + tích ✓!"))
        if client is not None:
            try:
                client.leave_active_game()
            except Exception:
                pass
        adb_tap(device_id, *pos_nt)
        for _ in range(4):
            time.sleep(1.1)
            sc_cf = adb_screencap(device_id)
            p_ok = find_template(sc_cf, "tich.png", threshold=0.72)
            if p_ok:
                adb_tap(device_id, *p_ok)
                return True
        adb_tap(device_id, *POS_CONFIRM_SURRENDER)
        return True

    log_fn(fmt_log(device_id, "[HUẤN LUYỆN] Không thấy nút NHẢY TRẬN (là trận thường) -> đóng Cài đặt tiếp tục trận."))
    adb_tap(device_id, 1082, 130)
    time.sleep(0.6)
    return False


def dismiss_pengu_journey_if_present(device_id: str, screen, log_fn=print) -> str | None:
    """Tu dong thoat Hanh trinh Pengu bang UI: pengu_tiep_tuc -> pengu_skip_icon -> pengu_bo_qua -> tich (✓) -> xpengumoitao (X)."""
    if screen is None:
        return None
    # KHONG bam xpengumoitao.png neu tren man hinh dang co nut tich.png hoac nut o nua duoi man hinh (tranh bam nham nut X Huy tim tran!)
    has_tich = find_template(screen, "tich.png", threshold=0.70) is not None
    if not has_tich:
        pos_x = find_template(screen, "xpengumoitao.png", threshold=0.80)
        if pos_x and pos_x[1] < int(screen.shape[0] * 0.50):
            log_fn(fmt_log(device_id, "[PENGU] Bấm dấu X (xpengumoitao.png) tắt popup để hiện sảnh..."))
            adb_tap(device_id, *pos_x)
            time.sleep(1.5)
            return "xpengumoitao"

    def _finish_bo_qua_and_close():
        clicked_tich = False
        for _ in range(5):
            time.sleep(1.2)
            sc_t = adb_screencap(device_id)
            pos_ok = find_template(sc_t, "tich.png", threshold=0.70)
            if pos_ok:
                log_fn(fmt_log(device_id, "[PENGU] Bấm dấu tích ✓ xác nhận bỏ qua Pengu..."))
                adb_tap(device_id, *pos_ok)
                clicked_tich = True
                break
        if not clicked_tich:
            adb_tap(device_id, *POS_CONFIRM_PENGU_SKIP)

        for _ in range(6):
            time.sleep(1.4)
            sc_x = adb_screencap(device_id)
            if find_template(sc_x, "tich.png", threshold=0.70):
                p_ok2 = find_template(sc_x, "tich.png", threshold=0.70)
                if p_ok2:
                    adb_tap(device_id, *p_ok2)
                continue
            pos_x2 = find_template(sc_x, "xpengumoitao.png", threshold=0.80)
            if pos_x2 and pos_x2[1] < int(sc_x.shape[0] * 0.50):
                log_fn(fmt_log(device_id, "[PENGU] Tắt popup sau skip bằng xpengumoitao.png để hiện sảnh..."))
                adb_tap(device_id, *pos_x2)
                time.sleep(1.5)
                break
            if is_at_lobby(sc_x) and not find_template(sc_x, "pengu_skip_icon.png", threshold=0.74):
                break

    pos_bq = find_template(screen, "pengu_bo_qua.png", threshold=0.75)
    if pos_bq:
        log_fn(fmt_log(device_id, "[PENGU] Bấm BỎ QUA -> chờ dấu tích ✓..."))
        adb_tap(device_id, *pos_bq)
        _finish_bo_qua_and_close()
        return "pengu_bo_qua"

    pos_skip = find_template(screen, "pengu_skip_icon.png", threshold=0.74)
    if pos_skip:
        log_fn(fmt_log(device_id, "[PENGU] Phát hiện màn hình Hành trình Pengu -> bấm icon Bỏ qua (⏭)..."))
        adb_tap(device_id, *pos_skip)
        for _ in range(5):
            time.sleep(1.2)
            sc2 = adb_screencap(device_id)
            pos_bq2 = find_template(sc2, "pengu_bo_qua.png", threshold=0.72)
            if pos_bq2:
                log_fn(fmt_log(device_id, "[PENGU] Hiện bảng BỎ QUA -> bấm BỎ QUA..."))
                adb_tap(device_id, *pos_bq2)
                _finish_bo_qua_and_close()
                break
        return "pengu_skip_icon"

    pos_tt = find_template(screen, "pengu_tiep_tuc.png", threshold=0.78)
    if pos_tt:
        log_fn(fmt_log(device_id, "[PENGU] Bấm TIẾP TỤC..."))
        adb_tap(device_id, *pos_tt)
        time.sleep(1.5)
        return "pengu_tiep_tuc"

    return None


def try_open_pengu_banner_and_skip(device_id: str, screen, log_fn=print) -> bool:
    """Khi gap truc trac chua skip duoc Pengu -> bam anh hanhtrinhpengu.png de mo lai man hinh Pengu va bam nut skip."""
    pos_hp = find_template(screen, "hanhtrinhpengu.png", threshold=0.75)
    if not pos_hp:
        return False
    log_fn(fmt_log(device_id, "[PENGU] Gặp trục trặc -> bấm hanhtrinhpengu.png để mở lại & bấm nút Bỏ qua Pengu..."))
    adb_tap(device_id, *pos_hp)
    time.sleep(2.5)
    did_skip = False
    for _ in range(6):
        sc2 = adb_screencap(device_id)
        if sc2 is None:
            time.sleep(1.0)
            continue
        res = dismiss_pengu_journey_if_present(device_id, sc2, log_fn=log_fn)
        if res:
            did_skip = True
            time.sleep(2.0)
            continue
        if did_skip and is_at_lobby(sc2):
            break
        if not did_skip:
            adb_tap(device_id, *POS_TRO_VE)
            time.sleep(1.5)
            break
        time.sleep(1.5)
    return did_skip


def logout_current_account(device_id: str, stop_flag=None, log_fn=print) -> bool:
    """Dang xuat acc hien tai bang nut caidatsanh.png (hoac toa do banh rang sanh) -> nut_dang_xuat.png."""
    log_fn(fmt_log(device_id, "[ĐỔI ACC] Đang đăng xuất tài khoản hiện tại (caidatsanh -> Đăng xuất)..."))
    start_t = time.time()
    lobby_no_gear_hits = 0
    while time.time() - start_t < 110:
        if stop_flag and stop_flag():
            return False
        sc = adb_screencap(device_id)
        if sc is None:
            time.sleep(1.5)
            continue
        if is_at_login_screen(sc):
            log_fn(fmt_log(device_id, "[ĐỔI ACC] Đã đăng xuất về màn hình Đăng nhập!"))
            return True

        pos_out = find_template(sc, "nut_dang_xuat.png", threshold=0.72)
        if pos_out:
            log_fn(fmt_log(device_id, "[ĐỔI ACC] Bấm nút ĐĂNG XUẤT..."))
            adb_tap(device_id, *pos_out)
            time.sleep(1.4)
            sc2 = adb_screencap(device_id)
            p_tich = find_template(sc2, "tich.png", threshold=0.72)
            if p_tich:
                adb_tap(device_id, *p_tich)
            else:
                p_out2 = find_template(sc2, "nut_dang_xuat.png", threshold=0.72)
                if p_out2:
                    adb_tap(device_id, *p_out2)
            time.sleep(3.5)
            continue

        popup = dismiss_known_popup(device_id, sc, log_fn=log_fn, stop_flag=stop_flag)
        if popup:
            time.sleep(1.5)
            continue

        pos_set = find_template(sc, "caidatsanh.png", threshold=0.68) or find_template(sc, "nut_cai_dat.png", threshold=0.72)
        if pos_set:
            lobby_no_gear_hits = 0
            adb_tap(device_id, *pos_set)
            time.sleep(2.0)
            continue

        if find_template(sc, "nut_choi_lai.png") or find_template(sc, "nut_dau_thuong.png") or find_ready_or_start_button(sc):
            adb_tap(device_id, *POS_TRO_VE)
            time.sleep(1.5)
            continue

        if find_template(sc, "nut_choi.png", threshold=0.75):
            lobby_no_gear_hits += 1
            if lobby_no_gear_hits >= 2:
                log_fn(fmt_log(device_id, "[ĐỔI ACC] Ở sảnh chính -> bấm tọa độ bánh răng Cài đặt (1170, 42)..."))
                adb_tap(device_id, *POS_LOBBY_SETTINGS)
                lobby_no_gear_hits = 0
                time.sleep(2.0)
                continue

        ensure_tft_foreground(device_id)
        time.sleep(2.0)

    log_fn(fmt_log(device_id, "[ĐỔI ACC] Chưa đăng xuất được sau 110s -> thử reset game!"))
    restart_tft_game(device_id, stop_flag=stop_flag, log_fn=log_fn)
    return False


def login_account(
    device_id: str,
    username: str,
    password: str,
    require_fresh_login: bool = False,
    old_username: str = "",
    accounts_file: str = FILE_ACCOUNTS,
    done_file: str = FILE_DONE_20,
    stop_flag=None,
    log_fn=print,
) -> bool:
    """Dang nhap 1 acc cu the (tam tat Proxy ':0' de tranh loi TLS login):
    - Co khoa theo tung device (tranh 2 luong cung go 2 acc vao 1 o input).
    - Luon xoa sach o input truoc khi go; neu bao sai TK/MK (chu tim) -> bam X dong form de reset trang.
    - Xac thuc bang Riot ID tren sanh (do ten dang nhap trung Riot ID) va KHONG bao loi khi da vao Pengu/Huan luyen.
    """
    dev_lock = _get_device_login_lock(device_id)
    if not dev_lock.acquire(blocking=False):
        log_fn(fmt_log(device_id, f"[LOGIN] Máy đang có luồng đăng nhập khác chạy -> bỏ qua gọi trùng cho {username}."))
        return False

    saved_proxy = DEVICE_PROXY_MAP.get(device_id) or get_device_proxy(device_id)
    if saved_proxy:
        DEVICE_PROXY_MAP[device_id] = saved_proxy
        set_device_proxy(device_id, ":0")

    log_fn(fmt_log(device_id, f"[LOGIN] Bắt đầu đăng nhập acc: {username} (tắt Proxy tạm, chờ tối đa 7 phút cho acc mới)..."))
    typed_user = False
    typed_pass = False
    submitted_at = 0.0
    submit_clicks = 0
    wrong_pass_retries = 0
    saw_login_submit = not require_fresh_login
    entered_pengu = False
    logged_in = False
    actual_logged_user = ""
    start_t = time.time()
    deadline = start_t + 420
    last_fg_check = 0.0
    last_login_ui_at = start_t
    dirty_form_hits = 0
    stuck_resets = 0
    unexpected_lobby_hits = 0
    exited_tutorial = False
    pengu_banner_tried = False

    try:
        while time.time() < deadline:
            if stop_flag and stop_flag():
                return False

            now_t = time.time()
            if now_t - last_fg_check >= 10.0:
                last_fg_check = now_t
                if not is_tft_foreground(device_id):
                    log_fn(fmt_log(device_id, "[LOGIN] TFT đang bị thoát ra màn hình chính LD -> tự mở lại game TFT!"))
                    ensure_tft_foreground(device_id)
                    dirty_form_hits = 0
                    time.sleep(6.0)
                    continue

            sc = adb_screencap(device_id)
            if sc is None:
                time.sleep(1.5)
                continue

            if find_template(sc, "bao_loi_login.png"):
                log_fn(fmt_log(device_id, f"[LOGIN] Acc {username} báo lỗi đăng nhập!"))
                return False

            pos_ok_sys = find_template(sc, "nutok.png", threshold=0.80)
            if pos_ok_sys:
                log_fn(fmt_log(device_id, "[LOGIN] Phát hiện hộp thoại nút OK (nutok.png) -> bấm OK & kiểm tra khóa Vulkan..."))
                ensure_tft_vulkan_config(device_id, log_fn=log_fn, force=True)
                adb_tap(device_id, *pos_ok_sys)
                last_login_ui_at = time.time()
                time.sleep(1.8)
                continue

            pos_anr = find_template(sc, "nut_doi_anr.png", threshold=0.80)
            if pos_anr:
                log_fn(fmt_log(device_id, "[LOGIN] Phát hiện bảng Không phản hồi (ANR) -> bấm Đợi..."))
                adb_tap(device_id, *pos_anr)
                last_login_ui_at = time.time()
                time.sleep(2.0)
                continue

            pos_stopped = find_template(sc, "nut_dong_ung_dung.png", threshold=0.80)
            if pos_stopped:
                log_fn(fmt_log(device_id, "[LOGIN] Phát hiện bảng 'Ứng dụng đã dừng' -> đóng & tự mở lại TFT..."))
                adb_tap(device_id, *pos_stopped)
                last_login_ui_at = time.time()
                time.sleep(2.0)
                ensure_tft_foreground(device_id)
                time.sleep(4.0)
                continue

            if detect_wrong_credentials_banner(sc):
                last_login_ui_at = time.time()
                if not typed_user:
                    log_fn(
                        fmt_log(
                            device_id,
                            f"[LOGIN] Màn hình cũ còn bảng báo sai TK/MK -> thoát game mở lại cho sạch form trước khi nhập {username}...",
                        )
                    )
                    relaunch_tft_process(device_id)
                    dirty_form_hits = 0
                    time.sleep(10.0)
                    continue
                wrong_pass_retries += 1
                log_fn(
                    fmt_log(
                        device_id,
                        f"[LOGIN] Báo sai TK/MK cho {username} (lần {wrong_pass_retries}/2) -> thoát game mở lại cho sạch form!",
                    )
                )
                relaunch_tft_process(device_id)
                if wrong_pass_retries >= 2:
                    time.sleep(6.0)
                    return False
                typed_user = False
                typed_pass = False
                submitted_at = 0.0
                submit_clicks = 0
                dirty_form_hits = 0
                time.sleep(10.0)
                continue

            stage_now = read_round_stage(sc)
            in_match_gear = (
                not is_at_lobby(sc)
                and not is_at_login_screen(sc)
                and not is_riot_login_webview(sc)
                and find_template(sc, "nut_cai_dat.png", threshold=0.76) is not None
            )
            if (stage_now is not None and stage_now <= (1, 3)) or find_template(sc, "nhay_tran.png", threshold=0.75) or in_match_gear:
                log_fn(
                    fmt_log(
                        device_id,
                        "[HUẤN LUYỆN] Phát hiện đang trong trận (vòng 1-2 / thấy nút Cài đặt) -> vào Cài đặt kiểm tra NHẢY TRẬN -> ✓!",
                    )
                )
                if check_and_skip_tutorial_if_nhay_tran(device_id, client=None, log_fn=log_fn):
                    saw_login_submit = True
                    exited_tutorial = True
                    last_login_ui_at = time.time()
                    deadline = max(deadline, time.time() + 180)
                    time.sleep(5.0)
                    continue
                if stage_now is not None:
                    saw_login_submit = True
                    last_login_ui_at = time.time()
                    deadline = max(deadline, time.time() + 180)
                time.sleep(3.0)
                continue

            if not is_at_login_screen(sc) and dismiss_pengu_journey_if_present(device_id, sc, log_fn=log_fn):
                entered_pengu = True
                saw_login_submit = True
                last_login_ui_at = time.time()
                deadline = min(start_t + 960, max(deadline, time.time() + 240))
                time.sleep(2.0)
                continue

            if not is_at_login_screen(sc) and exited_tutorial and not pengu_banner_tried:
                if find_template(sc, "hanhtrinhpengu.png", threshold=0.75):
                    pengu_banner_tried = True
                    entered_pengu = True
                    saw_login_submit = True
                    last_login_ui_at = time.time()
                    deadline = min(start_t + 960, max(deadline, time.time() + 240))
                    try_open_pengu_banner_and_skip(device_id, sc, log_fn=log_fn)
                    time.sleep(2.0)
                    continue

            if not is_at_login_screen(sc):
                popup = dismiss_known_popup(device_id, sc, log_fn=log_fn, stop_flag=stop_flag)
                if popup:
                    last_login_ui_at = time.time()
                    if popup == "nut_ket_noi_lai.png":
                        deadline = max(deadline, time.time() + 300)
                    time.sleep(1.5)
                    continue

            if is_at_lobby(sc):
                if (exited_tutorial or entered_pengu) and not pengu_banner_tried and find_template(sc, "hanhtrinhpengu.png", threshold=0.75):
                    pengu_banner_tried = True
                    try_open_pengu_banner_and_skip(device_id, sc, log_fn=log_fn)
                    time.sleep(2.0)
                    continue

                lobby_id = read_lobby_riot_id(sc, accounts_file=accounts_file)
                if lobby_id:
                    if old_username and match_account_name(lobby_id, old_username):
                        unexpected_lobby_hits += 1
                        if unexpected_lobby_hits >= 2:
                            log_fn(
                                fmt_log(
                                    device_id,
                                    f"[LOGIN] Đọc Riot ID sảnh = '{lobby_id}' vẫn trùng acc cũ '{old_username}' -> tự đăng xuất trước khi nhập {username}!",
                                )
                            )
                            logout_current_account(device_id, stop_flag=stop_flag, log_fn=log_fn)
                            unexpected_lobby_hits = 0
                            last_login_ui_at = time.time()
                            dirty_form_hits = 0
                            time.sleep(2.0)
                            continue
                        time.sleep(2.0)
                        continue

                    if match_account_name(lobby_id, username):
                        actual_logged_user = username
                        log_fn(
                            fmt_log(
                                device_id,
                                f"[LOGIN] Xác nhận Riot ID sảnh '{lobby_id}' khớp acc '{username}' -> vào sảnh thành công!",
                            )
                        )
                        logged_in = True
                        break

                    if is_account_in_done_file(lobby_id, done_file=done_file):
                        unexpected_lobby_hits += 1
                        if unexpected_lobby_hits >= 2:
                            log_fn(
                                fmt_log(
                                    device_id,
                                    f"[LOGIN] Đọc Riot ID sảnh = '{lobby_id}' đã hoàn thành trước đó -> tự đăng xuất trước khi nhập {username}!",
                                )
                            )
                            logout_current_account(device_id, stop_flag=stop_flag, log_fn=log_fn)
                            unexpected_lobby_hits = 0
                            last_login_ui_at = time.time()
                            dirty_form_hits = 0
                            time.sleep(2.0)
                            continue
                        time.sleep(2.0)
                        continue

                    known_pwd = lookup_account_password(lobby_id, accounts_file=accounts_file)
                    if known_pwd or entered_pengu or exited_tutorial:
                        actual_logged_user = lobby_id
                        if not typed_user:
                            release_unused_account(username)
                        with FILE_LOCK:
                            USED_ACCS_MEM.add(lobby_id)
                        log_fn(
                            fmt_log(
                                device_id,
                                f"[LOGIN] Đọc Riot ID sảnh = '{lobby_id}' (acc hợp lệ chưa làm, khác '{username}') -> giữ nguyên '{lobby_id}' để cày & trả '{username}' về hàng đợi!",
                            )
                        )
                        logged_in = True
                        break

                if saw_login_submit or entered_pengu or exited_tutorial:
                    actual_logged_user = lobby_id or username
                    log_fn(
                        fmt_log(
                            device_id,
                            f"[LOGIN] {actual_logged_user} đã vào sảnh thành công (đã qua huấn luyện/Pengu)!",
                        )
                    )
                    logged_in = True
                    break

                unexpected_lobby_hits += 1
                if unexpected_lobby_hits >= 2:
                    log_fn(
                        fmt_log(
                            device_id,
                            f"[LOGIN] Đang ở trong sảnh acc khác (Riot ID='{lobby_id or '?'}') -> tự đăng xuất trước khi nhập {username}!",
                        )
                    )
                    logout_current_account(device_id, stop_flag=stop_flag, log_fn=log_fn)
                    unexpected_lobby_hits = 0
                    last_login_ui_at = time.time()
                    dirty_form_hits = 0
                    time.sleep(2.0)
                    continue
                time.sleep(2.0)
                continue
            unexpected_lobby_hits = 0

            handled_onboarding = False
            for tpl in ("popup_tan_thu.png", "nut_chap_nhan.png", "checkbox_terms.png", "nut_checkbox.png"):
                pos = find_template(sc, tpl, threshold=0.80)
                if pos:
                    adb_tap(device_id, *pos)
                    last_login_ui_at = time.time()
                    time.sleep(1.5)
                    handled_onboarding = True
                    break
            if handled_onboarding:
                continue

            pos_btn = find_template(sc, "nut_login_main.png", threshold=0.75)
            if pos_btn:
                adb_tap(device_id, *pos_btn)
                typed_user = False
                typed_pass = False
                submitted_at = 0.0
                submit_clicks = 0
                dirty_form_hits = 0
                last_login_ui_at = time.time()
                time.sleep(2.5)
                continue

            pos_arrow = find_login_submit_arrow(sc)
            if pos_arrow and typed_user and typed_pass:
                last_login_ui_at = time.time()
                if submit_clicks == 0 or (time.time() - submitted_at >= 10.0 and submit_clicks < 2):
                    adb_tap(device_id, *pos_arrow)
                    submitted_at = time.time()
                    deadline = max(deadline, submitted_at + 300)
                    submit_clicks += 1
                    saw_login_submit = True
                    log_fn(
                        fmt_log(
                            device_id,
                            f"[LOGIN] Đã bấm nút mũi tên đỏ (lần {submit_clicks}) cho {username} -> đang chờ vào game/huấn luyện...",
                        )
                    )
                    time.sleep(3.5)
                    continue

            if not (typed_user and typed_pass):
                pos_u = find_template(sc, "input_username.png", threshold=0.75)
                pos_p = find_template(sc, "input_password.png", threshold=0.75)

                if pos_u is None and pos_p is None and pos_arrow is not None and is_riot_login_webview(sc):
                    dirty_form_hits += 1
                    last_login_ui_at = time.time()
                    if dirty_form_hits >= 2:
                        log_fn(fmt_log(device_id, "[LOGIN] Form đăng nhập đang dính chữ cũ -> thoát game mở lại để làm sạch form!"))
                        relaunch_tft_process(device_id)
                        dirty_form_hits = 0
                        time.sleep(10.0)
                        continue
                    time.sleep(2.5)
                    continue
                dirty_form_hits = 0

                if pos_u and not typed_user:
                    last_login_ui_at = time.time()
                    adb_tap(device_id, pos_u[0] + 20, pos_u[1] + 10)
                    time.sleep(0.75)
                    adb_clear_input_field(device_id, max_chars=28)
                    time.sleep(0.25)
                    adb_input_text(device_id, username)
                    typed_user = True
                    time.sleep(0.6)

                if pos_p and not typed_pass:
                    last_login_ui_at = time.time()
                    adb_tap(device_id, pos_p[0] + 20, pos_p[1] + 10)
                    time.sleep(0.75)
                    adb_clear_input_field(device_id, max_chars=28)
                    time.sleep(0.25)
                    adb_input_text(device_id, password)
                    typed_pass = True
                    time.sleep(0.7)

                if typed_user and typed_pass:
                    if pos_u:
                        adb_tap(device_id, max(40, pos_u[0] - 80), max(30, pos_u[1] - 60))
                        time.sleep(0.7)
                    sc2 = adb_screencap(device_id)
                    pos_arrow2 = find_login_submit_arrow(sc2)
                    if pos_arrow2:
                        adb_tap(device_id, *pos_arrow2)
                        submitted_at = time.time()
                        deadline = max(deadline, submitted_at + 420)
                        submit_clicks = 1
                        saw_login_submit = True
                        last_login_ui_at = submitted_at
                        log_fn(
                            fmt_log(
                                device_id,
                                f"[LOGIN] Đã điền sạch {username} & bấm nút mũi tên đỏ -> đang chờ vào game/huấn luyện...",
                            )
                        )
                        time.sleep(3.5)
                        continue

                in_wv_stuck = is_riot_login_webview(sc)
                stuck_wait_sec = 45 if in_wv_stuck else 90
                if not typed_user and not typed_pass and (time.time() - last_login_ui_at > stuck_wait_sec):
                    if not in_wv_stuck and is_tft_foreground(device_id) and is_tft_actively_loading(device_id) and (time.time() - start_t < 300):
                        log_fn(fmt_log(device_id, "[LOGIN] Game đang tải tài nguyên / vào sảnh -> tiếp tục chờ (không reset ngang)..."))
                        last_login_ui_at = time.time()
                        time.sleep(5.0)
                        continue
                    stuck_resets += 1
                    last_login_ui_at = time.time()
                    if stuck_resets == 1:
                        if in_wv_stuck:
                            log_fn(fmt_log(device_id, "[LOGIN] Màn hình WebView đăng nhập treo >45s -> thoát game mở lại cho sạch form!"))
                            relaunch_tft_process(device_id)
                            time.sleep(10.0)
                            continue
                        else:
                            log_fn(fmt_log(device_id, "[LOGIN] Quá 90s chưa thấy nút Đăng nhập -> đưa TFT lên màn hình chính..."))
                            ensure_tft_foreground(device_id)
                        time.sleep(3.0)
                        continue
                    elif stuck_resets == 2:
                        log_fn(fmt_log(device_id, "[LOGIN] Quá 180s chưa vào được form đăng nhập -> khởi động lại TFT (tắt Proxy ':0')!"))
                        relaunch_tft_process(device_id)
                        time.sleep(12.0)
                        continue
                    else:
                        log_fn(fmt_log(device_id, f"[LOGIN] Không mở được màn hình đăng nhập sau khi reset TFT -> dừng thử {username}."))
                        return False

            time.sleep(2.0)
    finally:
        dev_lock.release()
        if logged_in:
            with DEVICE_LOGIN_LOCKS_GUARD:
                DEVICE_LOGIN_FAIL_STREAK.pop(device_id, None)
                DEVICE_CAPTCHA_ALERT_AT.pop(device_id, None)
                DEVICE_LAST_LOGIN_USER[device_id] = actual_logged_user or username
        elif not (stop_flag and stop_flag()):
            if entered_pengu or exited_tutorial:
                with DEVICE_LOGIN_LOCKS_GUARD:
                    DEVICE_LOGIN_FAIL_STREAK.pop(device_id, None)
            else:
                relaunch_tft_process(device_id)
                should_count = typed_user or (time.time() - start_t >= 60.0)
                streak_len = 0
                recent_fails = ""
                if should_count:
                    with DEVICE_LOGIN_LOCKS_GUARD:
                        st_list = DEVICE_LOGIN_FAIL_STREAK.setdefault(device_id, [])
                        if not st_list or st_list[-1].lower() != username.lower():
                            st_list.append(username)
                        streak_len = len(st_list)
                        last_alert = DEVICE_CAPTCHA_ALERT_AT.get(device_id, 0.0)
                        if streak_len >= 2 and (time.time() - last_alert >= 600.0):
                            recent_fails = ", ".join(st_list[-2:])
                            DEVICE_CAPTCHA_ALERT_AT[device_id] = time.time()
                            st_list.clear()
                if recent_fails:
                    ts_now = datetime.now().strftime("%H:%M:%S %d/%m/%Y")
                    tg_warn = (
                        f"⚠️ ĐĂNG NHẬP THẤT BẠI LIÊN TIẾP ({streak_len} acc)\n"
                        f"- Giả lập: {device_id}\n"
                        f"- 2 acc vừa lỗi: {recent_fails}\n"
                        f"- Anh kiểm tra xem có bị dính CAPTCHA không để tự giải nhé!\n"
                        f"- Lúc: {ts_now}"
                    )
                    log_fn(
                        fmt_log(
                            device_id,
                            f"[LOGIN] Thất bại {streak_len} acc liên tiếp ({recent_fails}) -> đã gửi 1 cảnh báo kiểm tra CAPTCHA qua Telegram (chờ 10p mới nhắc lại)!",
                        )
                    )
                    send_telegram_text(tg_warn, log_fn=log_fn, async_mode=True)
        if not logged_in and not typed_user:
            release_unused_account(username)
            log_fn(fmt_log(device_id, f"[LOGIN] Chưa kịp điền {username} -> trả lại hàng đợi để không bỏ phí acc."))
        if not logged_in and saved_proxy and not is_proxy_direct_cooldown(device_id):
            ensure_system_ca_cert(device_id, log_fn=log_fn)
            set_device_proxy(device_id, saved_proxy)

    if logged_in and saved_proxy and not (stop_flag and stop_flag()):
        _restart_with_proxy_or_fallback(device_id, saved_proxy, stop_flag=stop_flag, log_fn=log_fn)
    return logged_in


def is_at_login_screen(screen) -> bool:
    """Chi nhan dien dung man hinh Dang nhap Riot (KHONG dung find_login_submit_arrow de tranh nhan nham o sanh)."""
    if screen is None:
        return False
    if is_at_lobby(screen) or read_round_stage(screen) is not None:
        return False
    return bool(
        find_template(screen, "nut_login_main.png", threshold=0.78)
        or find_template(screen, "input_username.png", threshold=0.78)
        or find_template(screen, "input_password.png", threshold=0.78)
        or detect_wrong_credentials_banner(screen)
    )


def auto_fill_login_if_needed(
    device_id: str,
    accounts_file: str = FILE_ACCOUNTS,
    done_file: str = FILE_DONE_20,
    stop_flag=None,
    log_fn=print,
) -> tuple[str, str] | None:
    """If emulator is at Riot/VNG login screen, pick next 'Thành công' account and log in.
    Returns (username, password) if logged in, else None.
    """
    sc = adb_screencap(device_id)
    if sc is None:
        return None
    if is_at_lobby(sc) or read_round_stage(sc) is not None:
        return None

    if not is_at_login_screen(sc):
        return None

    acc = pick_next_account(accounts_file=accounts_file, done_file=done_file)
    if not acc:
        log_fn(fmt_log(device_id, f"Phát hiện màn hình Đăng nhập nhưng hết acc 'Thành công' trong {os.path.basename(accounts_file)}!"))
        return None
    username, password = acc
    log_fn(fmt_log(device_id, f"[LOGIN] Phát hiện nút Đăng nhập -> tự đăng nhập acc: {username}"))
    ok = login_account(
        device_id,
        username,
        password,
        accounts_file=accounts_file,
        done_file=done_file,
        stop_flag=stop_flag,
        log_fn=log_fn,
    )
    if not ok:
        return None
    real_u = DEVICE_LAST_LOGIN_USER.get(device_id) or username
    real_p = password if real_u.lower() == username.lower() else (lookup_account_password(real_u, accounts_file=accounts_file) or password)
    return (real_u, real_p)


def adb_tap(device_id: str, x: int, y: int):
    try:
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "input", "tap", str(x), str(y)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=15,
        )
    except Exception:
        pass


def adb_screencap(device_id: str):
    try:
        res = subprocess.run(
            [ADB_EXEC, "-s", device_id, "exec-out", "screencap", "-p"],
            capture_output=True,
            creationflags=NO_WINDOW,
            timeout=10,
        )
        if not res.stdout:
            return None
        arr = np.frombuffer(res.stdout, np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)
    except Exception:
        return None


def find_template(screen, template_name: str, threshold: float = 0.80):
    tpl_path = os.path.join(IMG_PATH, template_name)
    if screen is None or not os.path.exists(tpl_path):
        return None
    tpl = cv2.imread(tpl_path)
    if tpl is None:
        return None
    if screen.shape[0] < tpl.shape[0] or screen.shape[1] < tpl.shape[1]:
        return None
    res = cv2.matchTemplate(screen, tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    if max_val >= threshold:
        h, w = tpl.shape[:2]
        return (max_loc[0] + w // 2, max_loc[1] + h // 2)
    return None


def find_ready_or_start_button(screen):
    for tpl in READY_START_TEMPLATES:
        pos = find_template(screen, tpl)
        if pos:
            return pos
    return None


def _clean_ocr_word(text: str) -> str:
    text = text.replace("Đ", "D").replace("đ", "d")
    norm = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(ch for ch in norm if not unicodedata.combining(ch))
    return re.sub(r"[^A-Z0-9]", "", ascii_only.upper())


def find_da_hieu_ocr(screen) -> tuple[int, int] | None:
    """Fallback tim nut 'DA HIEU' bang OCR trong vung popup (khong kich hoat khi dang o trong ban co)."""
    if screen is None or screen.size == 0:
        return None
    if read_round_stage(screen) is not None:
        return None
    try:
        h, w = screen.shape[:2]
        x1, y1 = int(w * 0.33), int(h * 0.58)
        x2, y2 = int(w * 0.72), int(h * 0.88)
        crop = screen[y1:y2, x1:x2]
        gray = cv2.resize(
            cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY),
            None,
            fx=2,
            fy=2,
            interpolation=cv2.INTER_CUBIC,
        )
        _, th_inv = cv2.threshold(gray, 155, 255, cv2.THRESH_BINARY_INV)
        data = pytesseract.image_to_data(
            th_inv,
            config="--psm 6",
            output_type=pytesseract.Output.DICT,
        )
        n = len(data["text"])
        prev_word = ""
        prev_line = (-1, -1, -1)
        for i in range(n):
            raw = (data["text"][i] or "").strip()
            if not raw:
                continue
            word = _clean_ocr_word(raw)
            if not word:
                continue
            line_key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            is_hieu = bool(re.fullmatch(r"H[I1L]EU", word)) or ("HIEU" in word)
            is_da_hieu_pair = (
                line_key == prev_line
                and bool(re.fullmatch(r"[DBOPG0][A4]", prev_word))
                and bool(re.match(r"^H[I1L]E", word))
            )
            if is_hieu or is_da_hieu_pair:
                cx = x1 + int((data["left"][i] + data["width"][i] / 2) / 2)
                cy = y1 + int((data["top"][i] + data["height"][i] / 2) / 2)
                return (cx, cy)
            prev_word = word
            prev_line = line_key
    except Exception:
        return None
    return None


def _get_ld_index_from_device_id(device_id: str) -> int | None:
    m = re.fullmatch(r"emulator-(\d+)", device_id.strip())
    if m:
        port = int(m.group(1))
        if port >= 5554 and (port - 5554) % 2 == 0:
            return (port - 5554) // 2
    m2 = re.fullmatch(r"127\.0\.0\.1:(\d+)", device_id.strip())
    if m2:
        port = int(m2.group(1))
        if port >= 5555 and (port - 5555) % 2 == 0:
            return (port - 5555) // 2
    return None


def _find_ldconsole_for_index(idx: int | None) -> str | None:
    cands = []
    adb_dir = os.path.dirname(ADB_EXEC)
    if adb_dir:
        cands.append(os.path.join(adb_dir, "ldconsole.exe"))
    cands.extend(LDCONSOLE_PATHS)
    seen = set()
    existing = []
    for p in cands:
        norm = os.path.normcase(os.path.abspath(p))
        if norm not in seen and os.path.exists(p):
            seen.add(norm)
            existing.append(p)
    if not existing:
        return None
    if idx is None:
        return existing[0]

    fallback = None
    for exe in existing:
        try:
            res = subprocess.run(
                [exe, "list2"],
                capture_output=True,
                text=True,
                creationflags=NO_WINDOW,
                timeout=8,
            )
            for line in (res.stdout or "").splitlines():
                cols = [c.strip() for c in line.split(",")]
                if len(cols) >= 5 and cols[0] == str(idx):
                    if cols[4] == "1":
                        return exe
                    if len(cols) >= 9 and cols[7] == "1280" and cols[8] == "720":
                        fallback = exe
                    elif fallback is None:
                        fallback = exe
        except Exception:
            continue
    return fallback or existing[0]


def reboot_emulator_and_relaunch_tft(
    device_id: str,
    stop_flag=None,
    log_fn=print,
) -> bool:
    """Reset han gia lap LDPlayer khi bi loi 'Ung dung da dung' / ANR lien tuc,
    doi boot xong, cai lai Cert + Proxy, va tu mo lai game TFT.
    """
    if device_id in REBOOTING_DEVICES:
        return False
    REBOOTING_DEVICES.add(device_id)
    DEVICE_CRASH_TIMESTAMPS.pop(device_id, None)
    DEVICE_ANR_TIMESTAMPS.pop(device_id, None)
    try:
        idx = _get_ld_index_from_device_id(device_id)
        ldc = _find_ldconsole_for_index(idx)
        if ldc and idx is not None:
            log_fn(
                fmt_log(
                    device_id,
                    f"[REBOOT LD] Lỗi 'Ứng dụng đã dừng' / ANR liên tục -> đang RESET GIẢ LẬP index={idx} ({os.path.basename(os.path.dirname(ldc))})...",
                )
            )
            try:
                subprocess.run(
                    [ldc, "reboot", "--index", str(idx)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                    timeout=20,
                )
            except Exception as e:
                log_fn(fmt_log(device_id, f"[REBOOT LD] Lỗi gọi ldconsole reboot ({e}) -> chuyển sang adb reboot..."))
                subprocess.run(
                    [ADB_EXEC, "-s", device_id, "reboot"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                    timeout=15,
                )
        else:
            log_fn(fmt_log(device_id, "[REBOOT LD] Lỗi 'Ứng dụng đã dừng' / ANR liên tục -> đang gửi adb reboot giả lập..."))
            try:
                subprocess.run(
                    [ADB_EXEC, "-s", device_id, "reboot"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                    timeout=15,
                )
            except Exception:
                pass

        for _ in range(15):
            if stop_flag and stop_flag():
                return False
            time.sleep(1)

        boot_ok = False
        boot_start = time.time()
        while time.time() - boot_start < 180:
            if stop_flag and stop_flag():
                return False
            try:
                st = subprocess.run(
                    [ADB_EXEC, "-s", device_id, "shell", "getprop", "sys.boot_completed"],
                    capture_output=True,
                    text=True,
                    creationflags=NO_WINDOW,
                    timeout=8,
                )
                if st.returncode == 0 and (st.stdout or "").strip() == "1":
                    boot_ok = True
                    break
            except Exception:
                pass
            time.sleep(3)

        if not boot_ok:
            log_fn(fmt_log(device_id, "[REBOOT LD] Quá 3 phút chưa thấy giả lập boot xong!"))
            return False

        for _ in range(8):
            if stop_flag and stop_flag():
                return False
            time.sleep(1)

        CERT_CHECKED_DEVICES.discard(device_id)
        VULKAN_CHECKED_DEVICES.discard(device_id)
        clear_proxy_direct_cooldown(device_id)
        disable_anr_dialog(device_id)
        ensure_tft_vulkan_config(device_id, log_fn=log_fn, force=True)
        if PROXY_ENSURE_CALLBACK is not None:
            try:
                PROXY_ENSURE_CALLBACK(device_id, force_restart=False)
            except Exception:
                pass
        ensure_system_ca_cert(device_id, log_fn=log_fn, force=True)
        saved_proxy = DEVICE_PROXY_MAP.get(device_id)
        if saved_proxy and is_proxy_reachable(saved_proxy):
            set_device_proxy(device_id, saved_proxy)

        log_fn(fmt_log(device_id, "[REBOOT LD] Giả lập đã khởi động xong -> kiểm tra hộp thoại OK & tự mở lại game TFT!"))
        sc_boot = adb_screencap(device_id)
        pos_boot_ok = find_template(sc_boot, "nutok.png", threshold=0.80)
        if pos_boot_ok:
            log_fn(fmt_log(device_id, "[REBOOT LD] Phát hiện nút OK sau khi khởi động máy (nutok.png) -> bấm OK..."))
            adb_tap(device_id, *pos_boot_ok)
            time.sleep(1.5)
        restart_tft_game(device_id, stop_flag=stop_flag, log_fn=log_fn, allow_login_recovery=True)
        return True
    finally:
        REBOOTING_DEVICES.discard(device_id)


def dismiss_known_popup(
    device_id: str,
    screen,
    log_fn=print,
    stop_flag=None,
    in_queue: bool = False,
) -> str | None:
    """Tu dong bam cac popup he thong / cap nhat (tich.png) truoc khi thao tac sanh.
    - in_queue=True: chi xu ly popup he thong/crash/ket noi lai, KHONG bam bat ky nut X/popup nao trong hang cho!
    - Tu dong RESET GIA LAP (reboot LDPlayer) neu 'Ung dung da dung' lap >=3 lan hoac ANR+Crash >=8 lan trong 3-4 phut!
    """
    if screen is None:
        return None
    for tpl, thr in POPUP_TEMPLATES:
        if in_queue and tpl not in QUEUE_SAFE_POPUPS:
            continue
        pos = find_template(screen, tpl, threshold=thr)
        if pos:
            if tpl == "nut_ket_noi_lai.png":
                if device_id not in RECOVERING_DEVICES:
                    recover_login_error_with_login_mode(
                        device_id,
                        stop_flag=stop_flag,
                        log_fn=log_fn,
                    )
                    return tpl
                cur_px = get_device_proxy(device_id)
                mode_lbl = f"Proxy BẬT ({cur_px})" if cur_px else "Chế độ Đăng nhập (Proxy TẮT)"
                log_fn(fmt_log(device_id, f"Đang khởi động lại [{mode_lbl}] -> bấm KẾT NỐI LẠI..."))
                adb_tap(device_id, *pos)
                return tpl
            adb_tap(device_id, *pos)
            now_t = time.time()
            if tpl == "nut_doi_anr.png":
                log_fn(fmt_log(device_id, "Phát hiện bảng Không phản hồi (ANR) -> bấm Đợi..."))
                anrs = [t for t in DEVICE_ANR_TIMESTAMPS.get(device_id, []) if now_t - t <= 240]
                anrs.append(now_t)
                DEVICE_ANR_TIMESTAMPS[device_id] = anrs
                crashes = [t for t in DEVICE_CRASH_TIMESTAMPS.get(device_id, []) if now_t - t <= 180]
                if len(anrs) + len(crashes) >= 8 and device_id not in REBOOTING_DEVICES:
                    log_fn(fmt_log(device_id, f"[REBOOT LD] ANR/Crash lặp {len(anrs) + len(crashes)} lần liên tục -> tự reset giả lập!"))
                    reboot_emulator_and_relaunch_tft(device_id, stop_flag=stop_flag, log_fn=log_fn)
                    return "rebooted_emulator"
            elif tpl == "nut_dong_ung_dung.png":
                crashes = [t for t in DEVICE_CRASH_TIMESTAMPS.get(device_id, []) if now_t - t <= 180]
                crashes.append(now_t)
                DEVICE_CRASH_TIMESTAMPS[device_id] = crashes
                log_fn(
                    fmt_log(
                        device_id,
                        f"Phát hiện 'Ứng dụng đã dừng' (lần {len(crashes)}/3 trong 3 phút) -> đóng bảng & tự mở lại TFT...",
                    )
                )
                if len(crashes) >= 3 and device_id not in REBOOTING_DEVICES:
                    reboot_emulator_and_relaunch_tft(device_id, stop_flag=stop_flag, log_fn=log_fn)
                    return "rebooted_emulator"
                time.sleep(1.5)
                ensure_tft_foreground(device_id)
            elif tpl == "nut_ok_opengl.png":
                ensure_tft_vulkan_config(device_id, log_fn=log_fn, force=True)
                crashes = [t for t in DEVICE_CRASH_TIMESTAMPS.get(device_id, []) if now_t - t <= 180]
                crashes.append(now_t)
                DEVICE_CRASH_TIMESTAMPS[device_id] = crashes
                log_fn(fmt_log(device_id, f"Phát hiện lỗi OpenGL ({len(crashes)}/3) -> đã khóa Vulkan & bấm OK..."))
                if len(crashes) >= 3 and device_id not in REBOOTING_DEVICES:
                    reboot_emulator_and_relaunch_tft(device_id, stop_flag=stop_flag, log_fn=log_fn)
                    return "rebooted_emulator"
            elif tpl == "nutok.png":
                ensure_tft_vulkan_config(device_id, log_fn=log_fn, force=True)
                log_fn(fmt_log(device_id, "Phát hiện hộp thoại nút OK (nutok.png) -> bấm OK..."))
            elif tpl in ("nut_bo_qua.png", "pengu_bo_qua.png"):
                log_fn(fmt_log(device_id, "Phát hiện 'BỎ QUA HÀNH TRÌNH PENGU?' -> bấm BỎ QUA + xác nhận ✓..."))
                time.sleep(1.4)
                sc_cf = adb_screencap(device_id)
                p_ok = find_template(sc_cf, "tich.png", threshold=0.75) or POS_CONFIRM_PENGU_SKIP
                adb_tap(device_id, *p_ok)
            elif tpl == "tich.png":
                log_fn(fmt_log(device_id, "Phát hiện cập nhật -> bấm nút tích (tich.png)..."))
            return tpl

    return None


def recover_login_error_with_login_mode(
    device_id: str,
    stop_flag=None,
    log_fn=print,
    max_rounds: int = 3,
    wait_sec: int = 420,
) -> bool:
    """Khi gặp nút KẾT NỐI LẠI (Lỗi dịch vụ đăng nhập):
    1) Bật Chế độ Đăng nhập (tắt Proxy tạm ':0')
    2) Reset game TFT & đợi tối đa 3 phút (180s) vào sảnh/trận
    3) Nếu quá 3 phút chưa vào được -> reset tiếp (lặp lại)
    4) Vào được sảnh/trận -> tự cài lại cert & bật lại Proxy cũ để lấy token.
    """
    pkg = "com.riotgames.league.teamfighttacticsvn"
    act = f"{pkg}/com.epicgames.unreal.SplashActivity"
    saved_proxy = DEVICE_PROXY_MAP.get(device_id) or get_device_proxy(device_id)
    if saved_proxy:
        DEVICE_PROXY_MAP[device_id] = saved_proxy

    RECOVERING_DEVICES.add(device_id)
    recovered = False
    try:
        set_device_proxy(device_id, ":0")
        log_fn(
            fmt_log(
                device_id,
                f"Phát hiện nút KẾT NỐI LẠI -> BẬT Chế độ Đăng nhập (tắt Proxy tạm) & reset game (đợi tối đa {wait_sec // 60} phút)...",
            )
        )
        for r_idx in range(1, max_rounds + 1):
            if stop_flag and stop_flag():
                return False
            try:
                subprocess.run(
                    [ADB_EXEC, "-s", device_id, "shell", "am", "force-stop", pkg],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                    timeout=15,
                )
            except Exception:
                pass
            time.sleep(2)
            ensure_tft_vulkan_config(device_id, log_fn=log_fn)
            try:
                subprocess.run(
                    [ADB_EXEC, "-s", device_id, "shell", "am", "start", "-n", act],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW,
                    timeout=15,
                )
            except Exception:
                pass

            wait_start = time.time()
            anr_hits = 0
            login_screen_hits = 0
            hit_login_screen = False
            while time.time() - wait_start < wait_sec:
                if stop_flag and stop_flag():
                    return False
                sc = adb_screencap(device_id)
                if is_at_login_screen(sc):
                    login_screen_hits += 1
                    if login_screen_hits >= 2:
                        hit_login_screen = True
                        log_fn(fmt_log(device_id, "[LOGIN] Game đang ở màn hình Đăng nhập (chưa đăng nhập acc) -> dừng reset để tự đăng nhập!"))
                        break
                    time.sleep(2.0)
                    continue
                login_screen_hits = 0
                if is_at_lobby(sc) or is_in_match_by_ui(sc):
                    recovered = True
                    log_fn(fmt_log(device_id, "Đã vào sảnh/trận bằng Chế độ Đăng nhập (Proxy TẮT)!"))
                    break
                if dismiss_pengu_journey_if_present(device_id, sc, log_fn=log_fn):
                    anr_hits = 0
                    time.sleep(2.0)
                    continue
                popup = dismiss_known_popup(device_id, sc, log_fn=log_fn, stop_flag=stop_flag)
                if popup:
                    if popup == "nut_doi_anr.png":
                        anr_hits += 1
                        if anr_hits >= 5:
                            log_fn(fmt_log(device_id, "ANR lặp 5 lần khi khôi phục -> chuyển sang reset game ngay!"))
                            break
                    else:
                        anr_hits = 0
                    time.sleep(3.0 if popup == "tich.png" else 2.0)
                    continue
                anr_hits = 0
                time.sleep(2.5)

            if recovered or hit_login_screen:
                break

            if r_idx < max_rounds:
                log_fn(
                    fmt_log(
                        device_id,
                        f"Đợi {wait_sec // 60} phút (lần {r_idx}/{max_rounds}) chưa vào được sảnh -> reset game tiếp!",
                    )
                )
    finally:
        RECOVERING_DEVICES.discard(device_id)
        if not recovered and saved_proxy and not is_proxy_direct_cooldown(device_id):
            ensure_system_ca_cert(device_id, log_fn=log_fn)
            set_device_proxy(device_id, saved_proxy)
            log_fn(fmt_log(device_id, f"Đã bật lại Proxy {saved_proxy} sau khi kết thúc thử khôi phục đăng nhập."))

    # TFT chi doc http_proxy luc khoi dong process: sau khi dang nhap xong o che do ':0',
    # thu khoi dong lai TFT voi Proxy DANG BAT de mitmdump bat token moi.
    # Neu bat Proxy ma bi KET NOI LAI -> tu restart mitmdump + remount Cert thu lai 1 lan;
    # neu van KET NOI LAI -> tu tat Proxy (':0') chay truc tiep 20 phut de KHONG BAO GIO treo vong lap!
    if recovered and saved_proxy and not (stop_flag and stop_flag()):
        if is_proxy_direct_cooldown(device_id):
            log_fn(fmt_log(device_id, "[PROXY] Đang trong chế độ chạy trực tiếp (':0') -> giữ nguyên trong sảnh, không bật lại Proxy gây lỗi!"))
        else:
            _restart_with_proxy_or_fallback(device_id, saved_proxy, stop_flag=stop_flag, log_fn=log_fn)
    return recovered


def _restart_with_proxy_or_fallback(
    device_id: str,
    saved_proxy: str,
    stop_flag=None,
    log_fn=print,
) -> bool:
    """Khoi dong lai TFT voi Proxy DANG BAT de bat token moi.
    - Kiem tra mitmdump + remount Cert vao zygote/zygote64 truoc khi mo game.
    - Neu bi KET NOI LAI (toi da 2 lan, ~30s) -> tu restart mitmdump + remount Cert va thu lai 1 lan.
    - Neu van KET NOI LAI -> tu tat Proxy (':0') + cooldown 20 phut + mo lai game truc tiep vao sanh!
    Tra True neu vao sanh voi Proxy BAT thanh cong, False neu da chuyen sang chay truc tiep (':0').
    """
    if stop_flag and stop_flag():
        return False

    if PROXY_ENSURE_CALLBACK is not None:
        try:
            PROXY_ENSURE_CALLBACK(device_id, force_restart=False)
        except Exception:
            pass

    if is_proxy_reachable(saved_proxy):
        ensure_system_ca_cert(device_id, log_fn=log_fn, force=True)
        set_device_proxy(device_id, saved_proxy)
        log_fn(fmt_log(device_id, f"Khởi động lại TFT 1 lần với Proxy ĐANG BẬT ({saved_proxy}) để bắt token mới..."))
        if restart_tft_game(
            device_id,
            stop_flag=stop_flag,
            log_fn=log_fn,
            allow_login_recovery=False,
            use_proxy=True,
            max_reconnect_hits=2,
        ):
            return True

        if stop_flag and stop_flag():
            return False

        # Tu sua 1 lan: khoi dong lai mitmdump + cai lai Cert vao zygote/zygote64 roi thu lai 1 lan duy nhat
        log_fn(
            fmt_log(
                device_id,
                "[PROXY] Out ra bật Proxy bị lỗi KẾT NỐI LẠI -> tự bật lại mitmdump + cài lại Cert và thử lại 1 lần...",
            )
        )
        if PROXY_ENSURE_CALLBACK is not None:
            try:
                PROXY_ENSURE_CALLBACK(device_id, force_restart=True)
            except Exception:
                pass
        ensure_system_ca_cert(device_id, log_fn=log_fn, force=True)
        if is_proxy_reachable(saved_proxy):
            set_device_proxy(device_id, saved_proxy)
            if restart_tft_game(
                device_id,
                stop_flag=stop_flag,
                log_fn=log_fn,
                allow_login_recovery=False,
                use_proxy=True,
                max_reconnect_hits=2,
            ):
                return True
    else:
        log_fn(fmt_log(device_id, f"[PROXY] Cổng Proxy {saved_proxy} không phản hồi -> chuyển sang chạy trực tiếp (':0')!"))

    if stop_flag and stop_flag():
        return False

    # Fallback an toan: KHONG lap vo tan -> tat Proxy (':0'), dat cooldown 20 phut va vao sanh truc tiep
    PROXY_DIRECT_UNTIL[device_id] = time.time() + 1200
    set_device_proxy(device_id, ":0")
    log_fn(
        fmt_log(
            device_id,
            "[PROXY] Bật Proxy vẫn lỗi KẾT NỐI LẠI -> tự TẮT Proxy (':0') chạy trực tiếp 20 phút để vào sảnh cày tiếp không bị treo!",
        )
    )
    restart_tft_game(
        device_id,
        stop_flag=stop_flag,
        log_fn=log_fn,
        allow_login_recovery=False,
        use_proxy=False,
        max_reconnect_hits=4,
    )
    return False


def is_at_lobby(screen) -> bool:
    if screen is None:
        return False
    for tpl in ("nut_choi.png", "nut_bat_dau.png", "nut_san_sang.png", "nut_dau_thuong.png", "nut_choi_lai.png"):
        if find_template(screen, tpl):
            return True
    return False


def is_in_match_by_ui(screen) -> bool:
    """Nhan dien dang trong tran/huan luyen ke ca khi OCR bo sot so vong 1-2:
    nut_cai_dat.png (banh rang vien vang tron) CHI co trong ban co/tran dau, KHONG co o sanh hay man login.
    """
    if screen is None or is_at_lobby(screen) or is_riot_login_webview(screen):
        return False
    return (
        read_round_stage(screen) is not None
        or find_template(screen, "nut_cai_dat.png", threshold=0.76) is not None
        or find_template(screen, "nhay_tran.png", threshold=0.75) is not None
    )


def restart_tft_game(
    device_id: str,
    stop_flag=None,
    log_fn=print,
    allow_login_recovery: bool = True,
    use_proxy: bool = True,
    max_reconnect_hits: int = 3,
) -> bool:
    pkg = "com.riotgames.league.teamfighttacticsvn"
    act = f"{pkg}/com.epicgames.unreal.SplashActivity"
    saved_proxy = DEVICE_PROXY_MAP.get(device_id) or get_device_proxy(device_id)
    if saved_proxy:
        DEVICE_PROXY_MAP[device_id] = saved_proxy

    effective_proxy = use_proxy and bool(saved_proxy) and not is_proxy_direct_cooldown(device_id)
    if effective_proxy:
        if PROXY_ENSURE_CALLBACK is not None:
            try:
                PROXY_ENSURE_CALLBACK(device_id, force_restart=False)
            except Exception:
                pass
        if is_proxy_reachable(saved_proxy):
            ensure_system_ca_cert(device_id, log_fn=log_fn, force=not allow_login_recovery)
            set_device_proxy(device_id, saved_proxy)
            log_fn(fmt_log(device_id, "Đang reset lại game TFT (giữ Proxy & Cert để bắt token mới)..."))
        else:
            effective_proxy = False
            set_device_proxy(device_id, ":0")
            log_fn(fmt_log(device_id, f"Cổng Proxy {saved_proxy} chưa mở -> reset TFT ở chế độ trực tiếp (':0')..."))
    else:
        set_device_proxy(device_id, ":0")
        log_fn(fmt_log(device_id, "Đang reset lại game TFT (chạy trực tiếp không Proxy ':0')..."))

    def _launch_tft():
        try:
            subprocess.run(
                [ADB_EXEC, "-s", device_id, "shell", "am", "force-stop", pkg],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
                timeout=15,
            )
        except Exception:
            pass
        time.sleep(2)
        ensure_tft_vulkan_config(device_id, log_fn=log_fn)
        try:
            subprocess.run(
                [ADB_EXEC, "-s", device_id, "shell", "am", "start", "-n", act],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
                timeout=15,
            )
        except Exception:
            pass

    if not allow_login_recovery:
        RECOVERING_DEVICES.add(device_id)
    try:
        _launch_tft()
        wait_start = time.time()
        max_wait = 180 if (not allow_login_recovery and effective_proxy) else 420
        reconnect_hits = 0
        anr_hits = 0
        anr_restarts = 0
        login_screen_hits = 0
        while time.time() - wait_start < max_wait:
            if stop_flag and stop_flag():
                return False
            sc = adb_screencap(device_id)
            if is_at_login_screen(sc):
                login_screen_hits += 1
                if login_screen_hits >= 2:
                    log_fn(fmt_log(device_id, "[LOGIN] Game mở ra màn hình Đăng nhập (chưa có acc) -> dừng chờ reset để tự đăng nhập!"))
                    return False
                time.sleep(2.0)
                continue
            login_screen_hits = 0
            if dismiss_pengu_journey_if_present(device_id, sc, log_fn=log_fn):
                anr_hits = 0
                time.sleep(2.0)
                continue
            popup = dismiss_known_popup(device_id, sc, log_fn=log_fn, stop_flag=stop_flag)
            if popup:
                if popup == "tich.png":
                    # Dang tai ban cap nhat -> gia han them thoi gian cho toi da 480s
                    max_wait = min(max_wait + 60, 480)
                    anr_hits = 0
                    time.sleep(4.0)
                elif popup == "nut_ket_noi_lai.png":
                    anr_hits = 0
                    if allow_login_recovery:
                        return True
                    reconnect_hits += 1
                    if reconnect_hits >= max_reconnect_hits:
                        log_fn(
                            fmt_log(
                                device_id,
                                f"Gặp KẾT NỐI LẠI {reconnect_hits}/{max_reconnect_hits} lần khi khởi động TFT -> dừng chờ để xử lý ngay!",
                            )
                        )
                        return False
                    time.sleep(10.0)
                elif popup == "nut_doi_anr.png":
                    anr_hits += 1
                    if anr_hits >= 5 and anr_restarts < 2:
                        anr_restarts += 1
                        anr_hits = 0
                        log_fn(fmt_log(device_id, f"ANR lặp 5 lần khi khởi động TFT -> ép mở lại game (lần {anr_restarts}/2)!"))
                        _launch_tft()
                        continue
                    time.sleep(2.5)
                else:
                    anr_hits = 0
                    time.sleep(2.0)
                continue
            anr_hits = 0
            if is_at_lobby(sc) or is_in_match_by_ui(sc):
                log_fn(fmt_log(device_id, "Game đã khởi động lại xong."))
                return True
            time.sleep(2.5)
        return False
    finally:
        if not allow_login_recovery:
            RECOVERING_DEVICES.discard(device_id)


def adb_keyevent(device_id: str, keycode: int):
    try:
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "input", "keyevent", str(keycode)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=10,
        )
    except Exception:
        pass


def is_tft_foreground(device_id: str) -> bool:
    """Kiem tra TFT (hoac WebView dang nhap / bang ANR cua TFT) co dang o foreground khong."""
    try:
        res = subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "dumpsys", "window"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
            timeout=8,
        )
        txt = res.stdout or ""
        focus_line = ""
        app_line = ""
        for line in txt.splitlines():
            if "mCurrentFocus=" in line:
                focus_line = line
            elif "mFocusedApp=" in line:
                app_line = line
        if not focus_line and not app_line:
            return True
        low_f = focus_line.lower()
        low_a = app_line.lower()
        if "launcher" in low_f:
            return False
        for tok in ("teamfighttactics", "riotgames", "chrome", "webview", "application not responding"):
            if tok in low_f or tok in low_a:
                return True
        return False
    except Exception:
        return True


def ensure_tft_vulkan_config(device_id: str, log_fn=None, force: bool = False) -> bool:
    """Khoa file DeviceProfiles.ini (chattr +i) de TFT 19.2+ tren LDPlayer 14 luon dung VulkanRHI,
    tranh loi 'This device only supports OpenGL ES 2/3/3.1' va bi Unreal xoa mat file sau moi lan chay."""
    if not force and device_id in VULKAN_CHECKED_DEVICES:
        return True
    cfg_dir = "/data/data/com.riotgames.league.teamfighttacticsvn/files/UnrealGame/TFT/TFT/Saved/Config/Android"
    dp_path = f"{cfg_dir}/DeviceProfiles.ini"
    dp_content = (
        ";METADATA=(Diff=true, UseCommands=true)\n"
        "[Android_Atom DeviceProfile]\n"
        "BaseProfileName=Mobile\n"
        "!CVars=ClearArray\n"
        "+CVars=r.Android.DisableVulkanSupport=0\n"
    )
    b64 = base64.b64encode(dp_content.encode("utf-8")).decode("ascii")
    try:
        chk = subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", f"su 0 lsattr {dp_path} 2>/dev/null"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
            timeout=6,
        )
        out_chk = (chk.stdout or "").strip()
        if out_chk and "i" in out_chk.split()[0]:
            VULKAN_CHECKED_DEVICES.add(device_id)
            return True
    except Exception:
        pass
    cmd = (
        f"su 0 sh -c 'mkdir -p {cfg_dir} && "
        f"UIDGID=$(stat -c %u:%g {cfg_dir} 2>/dev/null || echo 0:0) && "
        f"chattr -i {dp_path} 2>/dev/null; "
        f"echo {b64} | base64 -d > {dp_path} && "
        f"chown $UIDGID {dp_path} && chmod 444 {dp_path} && "
        f"chattr +i {dp_path} 2>/dev/null; true'"
    )
    try:
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=10,
        )
        VULKAN_CHECKED_DEVICES.add(device_id)
        if log_fn:
            log_fn(fmt_log(device_id, "[VULKAN] Đã khóa DeviceProfiles.ini (chattr +i) để chạy VulkanRHI trên LD14!"))
        return True
    except Exception:
        return False


def is_tft_actively_loading(device_id: str) -> bool:
    """Kiem tra TFT.log co dang cap nhat tai tai nguyen/load map trong 20s gan day khong
    de tranh reset ngang khi acc moi dang tai vao sanh/tran huan luyen."""
    log_path = "/sdcard/Android/data/com.riotgames.league.teamfighttacticsvn/files/UnrealGame/TFT/TFT/Saved/Logs/TFT.log"
    try:
        res = subprocess.run(
            [
                ADB_EXEC,
                "-s",
                device_id,
                "shell",
                f"su 0 sh -c 'NOW=$(date +%s); MT=$(stat -c %Y {log_path} 2>/dev/null || echo 0); echo $((NOW-MT)); tail -n 12 {log_path} 2>/dev/null'",
            ],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
            timeout=6,
        )
        lines = (res.stdout or "").splitlines()
        if not lines:
            return False
        age = int(lines[0].strip())
        if age < 0 or age > 20:
            return False
        tail_txt = "\n".join(lines[1:])
        for marker in (
            "LoadingAssets",
            "TFTLoadingSubsystem",
            "LoadMap",
            "Compiling",
            "ShaderPipelineCache",
            "PakFile",
            "Bootstrap",
            "Frontend",
            "Patching",
            "PreInit",
            "AsyncLoading",
            "VulkanPSO",
        ):
            if marker in tail_txt:
                return True
        return False
    except Exception:
        return False


def relaunch_tft_process(device_id: str):
    """Force-stop va mo lai TFT (giu nguyen trang thai proxy hien tai)."""
    pkg = "com.riotgames.league.teamfighttacticsvn"
    ensure_tft_vulkan_config(device_id)
    try:
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "am", "force-stop", pkg],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=15,
        )
    except Exception:
        pass
    time.sleep(2.0)
    ensure_tft_foreground(device_id)


def ensure_tft_foreground(device_id: str):
    pkg = "com.riotgames.league.teamfighttacticsvn"
    act = f"{pkg}/com.epicgames.unreal.SplashActivity"
    ensure_tft_vulkan_config(device_id)
    try:
        subprocess.run(
            [ADB_EXEC, "-s", device_id, "shell", "am", "start", "-n", act],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=15,
        )
    except Exception:
        pass


def clear_post_match_and_refresh_ui(device_id: str, log_fn=print, stop_flag=None) -> str | None:
    """Dismiss post-match/update/Da-Hieu popups and tap lobby Play/Mode buttons (never Treasure Realms)."""
    sc = adb_screencap(device_id)
    popup = dismiss_known_popup(device_id, sc, log_fn=log_fn, stop_flag=stop_flag)
    if popup:
        return popup
    pos_cl = find_template(sc, "nut_choi_lai.png")
    if pos_cl:
        adb_tap(device_id, *pos_cl)
        return None
    pos_dt = find_template(sc, "nut_dau_thuong.png")
    if pos_dt:
        adb_tap(device_id, pos_dt[0], pos_dt[1] - 80)
        return None
    pos_choi = find_template(sc, "nut_choi.png")
    if pos_choi:
        adb_tap(device_id, *pos_choi)
        return None
    pos_bd = find_ready_or_start_button(sc)
    if pos_bd:
        adb_tap(device_id, *pos_bd)
        return None
    ensure_tft_foreground(device_id)
    return None


def wait_for_session_file(
    path: str = SESSION_FILE,
    device_id: str | None = None,
    stop_flag=None,
    log_fn=print,
    timeout: int = 90,
    raise_on_timeout: bool = True,
) -> dict | None:
    if device_id:
        sc0 = adb_screencap(device_id)
        if is_at_login_screen(sc0):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass
            log_fn(fmt_log(device_id, "[LOGIN] Đang ở màn hình Đăng nhập -> bỏ qua session cũ để chuyển sang tự đăng nhập!"))
            return None
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("bearer"):
                return data
        except Exception:
            pass
    tag = device_id or "TOKEN"
    log_fn(fmt_log(tag, "Chưa có session -> tự thao tác sảnh để lấy token..."))
    start_t = time.time()
    while time.time() - start_t < timeout:
        if stop_flag and stop_flag():
            raise RuntimeError("Đã dừng khi chờ lấy session.")
        if device_id:
            sc_chk = adb_screencap(device_id)
            if is_at_login_screen(sc_chk):
                log_fn(fmt_log(device_id, "[LOGIN] Xuất hiện màn hình Đăng nhập khi đang chờ token -> thoát để tự đăng nhập!"))
                return None
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("bearer"):
                    return data
            except Exception:
                pass
        if device_id:
            popup = clear_post_match_and_refresh_ui(device_id, log_fn=log_fn, stop_flag=stop_flag)
            if popup == "nut_ket_noi_lai.png":
                start_t = time.time()
                continue
        time.sleep(2.5)
    if raise_on_timeout:
        raise FileNotFoundError(f"Chưa có {path}. Hãy kiểm tra proxy/mitmdump.")
    return None


def read_round_stage(screen) -> tuple[int, int] | None:
    if screen is None:
        return None
    for x1, y1, x2, y2 in ROUND_OCR_BOXES:
        crop = screen[y1:y2, x1:x2]
        if crop is None or crop.size == 0:
            continue
        gray = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        _, th_inv = cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY_INV)
        txt = pytesseract.image_to_string(
            th_inv,
            config="--psm 7 -c tessedit_char_whitelist=0123456789-",
        ).strip()
        m = re.search(r"([1-6])-([1-7])", txt)
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def read_gold(screen) -> int | None:
    if screen is None:
        return None
    x1, y1, x2, y2 = GOLD_OCR_BOX
    crop = screen[y1:y2, x1:x2]
    gray = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    _, th_inv = cv2.threshold(gray, 185, 255, cv2.THRESH_BINARY_INV)
    txt = pytesseract.image_to_string(th_inv, config="--psm 7 -c tessedit_char_whitelist=0123456789").strip()
    if txt.isdigit():
        val = int(txt)
        if val <= 200:
            return val
    return None


def load_pengu_template() -> list[dict]:
    if not os.path.exists(PENGU_TEMPLATE_FILE):
        return []
    try:
        with open(PENGU_TEMPLATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def has_pengu_template() -> bool:
    return bool(load_pengu_template())


def start_pengu_recording():
    with FILE_LOCK:
        for p in (PENGU_RECORD_RAW,):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass
        with open(PENGU_RECORD_FLAG, "w", encoding="utf-8") as f:
            f.write(str(int(time.time())))


def stop_pengu_recording() -> list[dict]:
    with FILE_LOCK:
        try:
            if os.path.exists(PENGU_RECORD_FLAG):
                os.remove(PENGU_RECORD_FLAG)
        except Exception:
            pass

        items: list[dict] = []
        seen = set()
        if os.path.exists(PENGU_RECORD_RAW):
            try:
                with open(PENGU_RECORD_RAW, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                        except Exception:
                            continue
                        key = (
                            rec.get("method", ""),
                            rec.get("host_type", "lol"),
                            rec.get("path", ""),
                            rec.get("body", ""),
                        )
                        if key in seen:
                            continue
                        seen.add(key)
                        items.append(
                            {
                                "method": rec.get("method", "POST"),
                                "host_type": rec.get("host_type", "lol"),
                                "path": rec.get("path", ""),
                                "content_type": rec.get("content_type", "application/json"),
                                "body": rec.get("body", ""),
                            }
                        )
            except Exception:
                pass
        if items:
            with open(PENGU_TEMPLATE_FILE, "w", encoding="utf-8") as f:
                json.dump(items, f, indent=2, ensure_ascii=False)
            PENGU_SKIPPED_PUUIDS.clear()
        return items


def decode_jwt_payload(token: str) -> dict:
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    pad = "=" * (-len(parts[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(parts[1] + pad).decode("utf-8"))


class TFTApiClient:
    def __init__(self, session_data: dict | None = None, session_file: str = SESSION_FILE):
        session_data = session_data or {}
        self.session_file = session_file
        self.bearer = session_data.get("bearer", "")
        self.puuid = session_data.get("puuid", "")
        self.account_id = session_data.get("account_id", 0)
        self.region = session_data.get("region", "VN2")
        self.exp = int(session_data.get("exp", 0) or 0)
        self.updated_at = int(session_data.get("updated_at", 0) or 0)
        self.host = session_data.get("host", "https://vn2-red.lol.sgp.pvp.net")
        self.user_agent = session_data.get(
            "user_agent",
            "TFT/Shipping.rls-19.1.0.6045507 (http-eventloop) Android/14",
        )
        self.user_info_token = session_data.get("user_info_token", "")
        self.username = ""
        self.riot_id = ""
        self._parse_user_info_token()
        self.leagues_token = session_data.get("leagues_token", "")
        self.pp_bearer = session_data.get("pp_bearer", "")
        self.pp_exp = int(session_data.get("pp_exp", 0) or 0)
        self.pp_host = session_data.get("pp_host", "https://apse1-red.pp.sgp.pvp.net")
        self.product_registrations = session_data.get("product_registrations") or {
            "tft": {
                "gameClientVersion": "rls-19.1.0.6064718.Set19.Shipping.live",
                "meetsMinSpec": True,
                "mobileClient": True,
            }
        }
        self.http = requests.Session(impersonate="chrome124")

    def _parse_user_info_token(self):
        if not self.user_info_token:
            return
        try:
            payload = decode_jwt_payload(self.user_info_token)
            u = (payload.get("username") or payload.get("preferred_username") or "").strip()
            acct = payload.get("acct") or {}
            gn = (acct.get("game_name") or "").strip()
            tl = (acct.get("tag_line") or "").strip()
            if u:
                self.username = u
            elif gn:
                self.username = gn
            if gn:
                self.riot_id = f"{gn}#{tl}" if tl else gn
        except Exception:
            pass

    def display_account(self) -> str:
        return self.username or (self.puuid[:12] if self.puuid else "unknown")

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.bearer}",
            "Content-Type": "application/json",
            "User-Agent": self.user_agent,
        }

    def _raise_with_body(self, resp):
        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code} ({resp.url.split('?')[0]}): {resp.text[:300]}")

    def refresh_from_disk(self) -> bool:
        candidates = [
            self.session_file,
            os.path.join(CURRENT_DIR, "sessions", f"{self.puuid}.json") if self.puuid else "",
        ]
        for path in candidates:
            if not path or not os.path.exists(path):
                continue
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                new_puuid = data.get("puuid", "")
                new_exp = int(data.get("exp", 0) or 0)
                new_upd = int(data.get("updated_at", 0) or 0)
                # Tu dong chuyen sang acc moi neu session_file ghi puuid khac moi hon
                if path == self.session_file and new_puuid and new_puuid != self.puuid:
                    if not self.puuid or new_upd > self.updated_at or new_exp > self.exp:
                        self.puuid = new_puuid
                        self.bearer = data.get("bearer", "")
                        self.account_id = data.get("account_id", 0)
                        self.region = data.get("region", self.region)
                        self.exp = new_exp
                        self.updated_at = new_upd
                        self.host = data.get("host", self.host)
                        self.user_info_token = data.get("user_info_token", "")
                        self.username = ""
                        self.riot_id = ""
                        self._parse_user_info_token()
                        self.leagues_token = data.get("leagues_token", "")
                        self.pp_bearer = data.get("pp_bearer", "")
                        self.pp_exp = int(data.get("pp_exp", 0) or 0)
                        self.pp_host = data.get("pp_host", self.pp_host)
                        if data.get("product_registrations"):
                            self.product_registrations = data["product_registrations"]
                        return True
                if self.puuid and new_puuid == self.puuid:
                    updated = False
                    if new_exp > self.exp and data.get("bearer"):
                        self.bearer = data["bearer"]
                        self.account_id = data.get("account_id", self.account_id)
                        self.exp = new_exp
                        self.updated_at = max(self.updated_at, new_upd)
                        self.host = data.get("host", self.host)
                        updated = True
                    if data.get("user_info_token") and data["user_info_token"] != self.user_info_token:
                        self.user_info_token = data["user_info_token"]
                        self._parse_user_info_token()
                        updated = True
                    if data.get("leagues_token") and not self.leagues_token:
                        self.leagues_token = data["leagues_token"]
                        updated = True
                    if data.get("product_registrations"):
                        self.product_registrations = data["product_registrations"]
                    if data.get("pp_bearer") and int(data.get("pp_exp", 0) or 0) >= self.pp_exp:
                        self.pp_bearer = data["pp_bearer"]
                        self.pp_exp = int(data.get("pp_exp", 0) or 0)
                        self.pp_host = data.get("pp_host", self.pp_host)
                        updated = True
                    if updated:
                        return True
            except Exception:
                continue
        return False

    def is_expired(self, buffer_sec: int = 15) -> bool:
        return time.time() >= (self.exp - buffer_sec)

    def ensure_fresh_token(self, device_id: str | None = None, stop_flag=None, log_fn=print) -> bool:
        self.refresh_from_disk()
        if not self.is_expired():
            return True
        tag = device_id or "TOKEN"
        log_fn(fmt_log(tag, "Token sắp/đã hết hạn -> tự thao tác sảnh để lấy token mới..."))
        wait_t = time.time()
        step = 0
        while time.time() - wait_t < 90:
            if stop_flag and stop_flag():
                return False
            if self.refresh_from_disk() and not self.is_expired():
                log_fn(fmt_log(tag, "Đã nhận token mới!"))
                return True
            if device_id and step % 2 == 0:
                clear_post_match_and_refresh_ui(device_id, log_fn=log_fn)
            step += 1
            time.sleep(2)
        return False

    def get_treasure_tokens(self) -> int:
        url = (
            f"{self.host}/lolinventoryservice-ledge/v1/walletsbalances"
            f"?puuid={self.puuid}&accountId={self.account_id}&signed=true"
            f"&currencyTypes=TFT_TREASURE_TROVE_TOKEN"
        )
        resp = self.http.get(url, headers=self._headers(), timeout=15)
        self._raise_with_body(resp)
        jwt_str = resp.json().get("data", {}).get("balancesJwt", "")
        if not jwt_str:
            return 0
        balances = decode_jwt_payload(jwt_str).get("balances", {})
        return int(balances.get("TFT_TREASURE_TROVE_TOKEN", 0))

    def list_treasure_banners(self) -> list[tuple[str, str, str]]:
        url = f"{self.host}/catalog/v1/products/{CATALOG_PRODUCT_ID}/stores"
        resp = self.http.get(url, headers=self._headers(), timeout=15)
        if resp.status_code != 200:
            return [(DEFAULT_STORE_ID, DEFAULT_CATALOG_ENTRY_ID, "default-fallback")]
        banners = []
        seen = set()
        for store in resp.json().get("data", []):
            store_id = store.get("id", "")
            for entry in store.get("catalogEntries", []):
                entry_id = entry.get("id", "")
                name = entry.get("name", "")
                for u in entry.get("purchaseUnits", []):
                    for opt in u.get("paymentOptions", []):
                        if opt.get("key") == "0-Treasure Tokens" and entry_id not in seen:
                            seen.add(entry_id)
                            banners.append((store_id, entry_id, name))
        return banners or [(DEFAULT_STORE_ID, DEFAULT_CATALOG_ENTRY_ID, "default-fallback")]

    def find_treasure_banner(self, keyword: str = "chibi") -> tuple[str, str, str]:
        banners = self.list_treasure_banners()
        for store_id, entry_id, name in banners:
            if keyword.lower() in name.lower():
                return store_id, entry_id, name
        return banners[0]

    def spin_treasure_realm(self, quantity: int, store_id: str, catalog_entry_id: str) -> list[dict]:
        url = f"{self.host}/catalog/v1/products/{CATALOG_PRODUCT_ID}/purchases"
        body = {
            "storeId": store_id,
            "catalogEntryId": catalog_entry_id,
            "idempotencyId": str(uuid.uuid4()),
            "paymentOptionsKeys": ["0-Treasure Tokens"],
            "quantity": quantity,
            "source": "tft.mobile.store",
        }
        resp = self.http.post(url, headers=self._headers(), json=body, timeout=20)
        self._raise_with_body(resp)
        data = resp.json().get("data", {})
        rewards = []
        for unit in data.get("purchaseUnits", []):
            rolls = unit.get("fulfillment", {}).get("results", {}).get("rolls", [])
            for roll in rolls:
                for rf in roll.get("rolledFulfillments", []):
                    node_name = rf.get("nodeName", "")
                    if not node_name:
                        continue
                    low = node_name.lower()
                    if any(ig in low for ig in ("counter", "progression update")):
                        continue
                    delta = rf.get("fulfillment", {}).get("delta", 1)
                    rewards.append({"name": node_name, "delta": delta})
        return rewards

    def get_summoner_jwt(self) -> str:
        url = f"{self.host}/summoner-ledge/v1/regions/{self.region}/summoners/puuid/{self.puuid}/jwt"
        resp = self.http.get(url, headers=self._headers(), timeout=15)
        self._raise_with_body(resp)
        txt = resp.text.strip()
        if txt.startswith('"') and txt.endswith('"'):
            return json.loads(txt)
        return txt

    def get_leagues_jwt(self) -> str:
        if self.leagues_token:
            return self.leagues_token
        url = f"{self.host}/leagues-ledge/v2/signedRankedStats"
        resp = self.http.get(url, headers=self._headers(), timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict) and data.get("jwt"):
                return data["jwt"]
        return ""

    def get_existing_party_info(self) -> dict:
        url = f"{self.host}/parties-ledge/v1/players/{self.puuid}"
        resp = self.http.get(url, headers=self._headers(), timeout=15)
        if resp.status_code == 200:
            return resp.json().get("currentParty") or {}
        return {}

    def get_existing_party(self) -> str:
        return self.get_existing_party_info().get("partyId", "")

    def leave_party(self, party_id: str) -> str:
        if not party_id:
            return ""
        url = f"{self.host}/parties-ledge/v1/parties/{party_id}/members/{self.puuid}/role"
        resp = self.http.put(url, headers=self._headers(), json="DECLINED", timeout=15)
        if resp.status_code == 200:
            return (resp.json().get("currentParty") or {}).get("partyId", "")
        return ""

    def register_party(self) -> str:
        existing = self.get_existing_party()
        if existing:
            return existing

        self.refresh_from_disk()
        if not self.user_info_token:
            raise RuntimeError(
                "Chưa có userInfoToken — hãy bấm nút Chơi / mở lại game trên LDPlayer 1 lần để mitmdump bắt token!"
            )

        summ_tok = self.get_summoner_jwt()
        leagues_tok = self.get_leagues_jwt()
        player_tokens = {
            "summonerToken": summ_tok,
            "userInfoToken": self.user_info_token,
        }
        if leagues_tok:
            player_tokens["leaguesToken"] = leagues_tok

        url = f"{self.host}/parties-ledge/v1/players/{self.puuid}"
        body = {
            "accountId": int(self.account_id),
            "blockedSummoners": [],
            "createdAt": 0,
            "currentParty": {
                "activeRestrictions": {"gatekeeperRestrictions": []},
                "activityLocked": False,
                "activityResumeUtcMillis": 0,
                "activityStartedUtcMillis": 0,
                "chat": {"jid": "", "mucJwtDto": {"jwt": "", "channelClaim": "", "domain": "", "targetRegion": ""}},
                "eligibilityHash": 0,
                "eligibilityRestrictions": [],
                "eligibilityWarnings": [],
                "gameMode": {"queueId": 0, "maxPartySize": 0, "gameCustomization": {}, "gameType": ""},
                "maxPartySize": 0,
                "partyId": "",
                "partyType": "",
                "platformId": "",
                "players": [],
                "version": 0,
            },
            "eligibilityHash": 0,
            "parties": [],
            "platformId": self.region,
            "puuid": self.puuid,
            "registration": {
                "gameClientVersion": "",
                "inventoryToken": "",
                "inventoryTokens": [],
                "leaguesTierRankToken": "",
                "mobileClient": False,
                "rankedOverviewToken": "",
                "simpleInventoryToken": "",
                "summonerToken": "",
                "playerTokens": {},
            },
            "multiProductRegistration": {
                "simpleInventoryToken": "",
                "inventoryTokens": [],
                "playerTokens": player_tokens,
                "productRegistrations": self.product_registrations,
            },
        }
        resp = self.http.put(url, headers=self._headers(), json=body, timeout=15)
        self._raise_with_body(resp)
        return resp.json().get("currentParty", {}).get("partyId", "")

    def set_gamemode(self, party_id: str, queue_id: int = 1090) -> dict:
        url = f"{self.host}/parties-ledge/v1/parties/{party_id}/gamemode"
        body = {"queueId": queue_id, "maxPartySize": 8, "gameCustomization": {}, "gameType": ""}
        resp = self.http.put(url, headers=self._headers(), json=body, timeout=15)
        self._raise_with_body(resp)
        return resp.json()

    def set_ready(self, party_id: str, ready: bool = True):
        url = f"{self.host}/parties-ledge/v1/parties/{party_id}/members/{self.puuid}/ready"
        resp = self.http.put(url, headers=self._headers(), json=ready, timeout=15)
        self._raise_with_body(resp)

    def start_matchmaking(self, party_id: str) -> dict:
        url = f"{self.host}/parties-ledge/v1/parties/{party_id}/members/{self.puuid}/startAction"
        resp = self.http.post(url, headers=self._headers(), json={}, timeout=15)
        self._raise_with_body(resp)
        return resp.json()

    def accept_match(self) -> bool:
        try:
            url = f"{self.host}/team-builder-ledge/v3/indicateAfkReadiness"
            body = {
                "additionalInventoryJWT": "",
                "afkReady": True,
                "initialSpellIds": [],
                "lastSelectedSkinIdByChampionId": {},
                "simplifiedInventoryJWT": "",
            }
            resp = self.http.post(url, headers=self._headers(), json=body, timeout=15)
            if resp.status_code != 200:
                return False
            phase = (resp.json().get("payload") or {}).get("phaseName", "")
            return phase == "AFK_CHECK"
        except Exception:
            return False

    def is_in_active_game(self) -> bool | None:
        self.refresh_from_disk()
        if self.is_expired(buffer_sec=5):
            return None
        try:
            url = f"{self.host}/gsm/v1/ledge/region/{self.region}/puuid/{self.puuid}"
            resp = self.http.get(url, headers=self._headers(), timeout=15)
            if resp.status_code == 401:
                return None
            return resp.status_code == 200
        except Exception:
            return None

    def leave_active_game(self) -> bool:
        """Leave/skip tutorial or active GSM session via DELETE /gsm/v1/ledge/region/{region}/puuid/{puuid}."""
        self.refresh_from_disk()
        if not self.bearer or not self.puuid or self.is_expired(buffer_sec=5):
            return False
        try:
            url = f"{self.host}/gsm/v1/ledge/region/{self.region}/puuid/{self.puuid}"
            resp = self.http.delete(url, headers=self._headers(), timeout=15)
            return 200 <= resp.status_code < 300
        except Exception:
            return False

    def unregister_party(self) -> int:
        try:
            url = f"{self.host}/parties-ledge/v1/players/{self.puuid}/unregister"
            resp = self.http.post(url, headers=self._headers(), timeout=15)
            return resp.status_code
        except Exception:
            return 0

    def get_battlepass_progress(self) -> dict | None:
        """Read current TFT Battlepass level (1-based, matches in-game display) via Riot API."""
        self.refresh_from_disk()
        if not self.bearer or self.is_expired(buffer_sec=5):
            return None
        try:
            url = f"{self.host}/v2/tftpass-player/tftpass?active=true"
            resp = self.http.get(url, headers=self._headers(), timeout=15)
            if resp.status_code != 200:
                return None
            for ps in resp.json():
                if ps.get("type") == "kBattlepass":
                    return {
                        "name": ps.get("internalName", "Battlepass"),
                        "level": int(ps.get("currentLevel", 0) or 0),
                        "points": int(ps.get("totalPointsEarned", 0) or 0),
                        "max_level": len(ps.get("milestones", [])),
                    }
            return None
        except Exception:
            return None

    def get_appreciation_progress(self) -> dict | None:
        """Read exact Appreciation Missions progress via Riot PP API (WelcomeBack_Play1Game / WelcomeBack_Play20Games)."""
        self.refresh_from_disk()
        if not self.pp_bearer or time.time() >= (self.pp_exp - 10):
            return None
        try:
            url = f"{self.pp_host}/missions/public/v1/product/{MISSIONS_PRODUCT_ID}/missions/tags?includeRewards=true"
            hdr = {
                "Authorization": f"Bearer {self.pp_bearer}",
                "Content-Type": "application/json",
                "User-Agent": self.user_agent,
            }
            resp = self.http.post(url, headers=hdr, json={"tags": ["TFT"]}, timeout=15)
            if resp.status_code != 200:
                return None
            data = resp.json()
            res = {}
            for ser in data.get("series", []):
                for m in ser.get("missions", []):
                    st = m.get("status", "")
                    for o in m.get("objectives", []):
                        sid = o.get("statId", "")
                        if sid == "WelcomeBack_Play20Games":
                            res["play20"] = (int(o.get("currentValue", 0)), int(o.get("goal", 20)), st)
                        elif sid == "WelcomeBack_Play1Game":
                            res["play1"] = (int(o.get("currentValue", 0)), int(o.get("goal", 1)), st)
            return res or None
        except Exception:
            return None

    def replay_skip_pengu(self, log_fn=print, force: bool = False) -> bool:
        """Replay recorded 'Skip Pengu's Journey' API requests for the current account."""
        steps = load_pengu_template()
        if not steps:
            return False
        self.refresh_from_disk()
        if not self.puuid:
            return False
        if not force and self.puuid in PENGU_SKIPPED_PUUIDS:
            return True

        def _render(text: str) -> str:
            if not text:
                return ""
            return (
                text.replace("{puuid}", self.puuid)
                .replace("{account_id}", str(self.account_id or ""))
                .replace("{region}", self.region or "VN2")
            )

        ok_count = 0
        for idx, st in enumerate(steps, 1):
            method = (st.get("method") or "POST").upper()
            host_type = st.get("host_type", "lol")
            path = _render(st.get("path", ""))
            body = _render(st.get("body", ""))
            ctype = st.get("content_type") or "application/json"

            if host_type == "pp":
                if not self.pp_bearer or time.time() >= (self.pp_exp - 10):
                    log_fn(fmt_log("PENGU API", f"Bước {idx}/{len(steps)} cần pp_bearer chưa có -> bỏ qua."))
                    continue
                base_host = self.pp_host
                token = self.pp_bearer
            else:
                if not self.bearer or self.is_expired(buffer_sec=5):
                    log_fn(fmt_log("PENGU API", f"Bước {idx}/{len(steps)} cần bearer chưa có/hết hạn -> bỏ qua."))
                    continue
                base_host = self.host
                token = self.bearer

            url = f"{base_host}{path}"
            hdr = {
                "Authorization": f"Bearer {token}",
                "Content-Type": ctype,
                "User-Agent": self.user_agent,
            }
            try:
                resp = self.http.request(
                    method,
                    url,
                    headers=hdr,
                    data=body.encode("utf-8") if body else None,
                    timeout=15,
                )
                short_p = path.split("?")[0]
                log_fn(fmt_log("PENGU API", f"[{self.puuid[:8]}] {method} {short_p} -> HTTP {resp.status_code}"))
                if 200 <= resp.status_code < 300:
                    ok_count += 1
            except Exception as e:
                log_fn(fmt_log("PENGU API", f"Lỗi gọi bước {idx}/{len(steps)}: {e}"))

        if ok_count > 0:
            PENGU_SKIPPED_PUUIDS.add(self.puuid)
            return True
        return False


def _strip_vn(text: str) -> str:
    text = text.replace("Đ", "D").replace("đ", "d")
    norm = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()


def _extract_banner_featured_tokens(banner_name: str) -> list[str]:
    if not banner_name:
        return []
    cleaned = re.sub(r"[^a-z0-9\s]", " ", _strip_vn(banner_name))
    toks = []
    for w in cleaned.split():
        if len(w) < 4 or w.isdigit() or w in BANNER_STOPWORDS:
            continue
        toks.append(w)
    return toks


def classify_reward(name: str, banner_name: str = "") -> str:
    low = _strip_vn(name)
    if "realm crystal" in low or "fallback reward" in low:
        return "SKIP"
    # Kiem tra Huy chuong TRUOC (tranh trung tu khoa 'mythic' cua 'Mythic Medallion')
    if any(k in low for k in KEYWORDS_MEDALLION):
        return "HUYCHUONG"
    if any(k in low for k in KEYWORDS_VIP):
        return "HIEM"
    # Linh thu tim noi bat trong banner (ten trung tu khoa banner va khong phai linh thu 1 Star thuong)
    if banner_name and "1 star" not in low:
        btoks = _extract_banner_featured_tokens(banner_name)
        if btoks and any(re.search(rf"\b{re.escape(t)}\b", low) for t in btoks):
            return "HIEM"
    return "LINHTHU"


def load_notify_config() -> dict:
    if not os.path.exists(NOTIFY_CONFIG_FILE):
        return {}
    try:
        with open(NOTIFY_CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_notify_config(cfg: dict):
    with FILE_LOCK:
        with open(NOTIFY_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)


def send_telegram_text(text: str, log_fn=print, async_mode: bool = True) -> bool:
    """Gui tin nhan text qua Telegram Bot da cau hinh trong notify_config.json (tu tach neu >3800 ky tu)."""
    if not NOTIFY_ENABLED or not text:
        return False

    def _send() -> bool:
        cfg = load_notify_config()
        tg_token = (cfg.get("telegram_bot_token") or "").strip()
        tg_chat = str(cfg.get("telegram_chat_id") or "").strip()
        if not (cfg.get("enable_telegram", True) and tg_token and tg_chat):
            return False
        tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
        chunks = []
        cur = ""
        for line in text.splitlines(keepends=True):
            if len(cur) + len(line) > 3800 and cur:
                chunks.append(cur)
                cur = line
            else:
                cur += line
        if cur:
            chunks.append(cur)
        ok_all = True
        for chunk in chunks:
            try:
                r_tg = requests.post(tg_url, json={"chat_id": tg_chat, "text": chunk}, timeout=15)
                if r_tg.status_code != 200:
                    ok_all = False
                    log_fn(fmt_log("THÔNG BÁO", f"Lỗi gửi Telegram (HTTP {r_tg.status_code}): {r_tg.text[:160]}"))
            except Exception as e:
                ok_all = False
                log_fn(fmt_log("THÔNG BÁO", f"Lỗi gửi Telegram: {e}"))
        if ok_all:
            log_fn(fmt_log("THÔNG BÁO", f"Đã gửi Telegram tới chat_id={tg_chat}!"))
        return ok_all

    if async_mode:
        threading.Thread(target=_send, daemon=True).start()
        return True
    return _send()


def send_rare_notification(
    acc_label: str,
    password: str,
    puuid: str,
    banner_name: str,
    rare_items: list[str],
    log_fn=print,
):
    """Gui thong bao (am thanh Windows + Email/Webhook trong notify_config.json) chi khi trung
    linh thu tim trong banner / hang hieu (HIEM). KHONG thong bao khi ra Huy chuong.
    """
    if not NOTIFY_ENABLED or not rare_items:
        return
    items_str = ", ".join(rare_items)
    ts = datetime.now().strftime("%H:%M:%S %d/%m/%Y")
    log_fn(fmt_log("NỔ HŨ!", f"TRÚNG HIẾM/HÀNG HIỆU: {acc_label} -> {items_str} (Banner: {banner_name})"))

    def _notify_worker():
        if os.name == "nt":
            try:
                import winsound
                for freq in (880, 1175, 1568):
                    winsound.Beep(freq, 180)
                    time.sleep(0.06)
            except Exception:
                pass

        cfg = load_notify_config()
        if cfg.get("enable_email") and cfg.get("sender_email") and cfg.get("sender_pass") and cfg.get("receiver_email"):
            try:
                msg = MIMEMultipart()
                msg["Subject"] = f"NỔ HŨ TFT: {acc_label} trúng {items_str}!"
                msg["From"] = formataddr(("TFT Hybrid Tool", cfg["sender_email"]))
                msg["To"] = cfg["receiver_email"]
                body = (
                    f"Tool vừa quay trúng LINH THÚ TÍM / HÀNG HIỆU:\n"
                    f"- Tài khoản: {acc_label}\n"
                    f"- Mật khẩu: {password or '(không có)'}\n"
                    f"- PUUID: {puuid}\n"
                    f"- Banner: {banner_name or 'N/A'}\n"
                    f"- Vật phẩm trúng: {items_str}\n"
                    f"- Thời gian: {ts}\n"
                )
                msg.attach(MIMEText(body, "plain", "utf-8"))
                server = smtplib.SMTP("smtp.gmail.com", 587, timeout=15)
                server.starttls()
                server.login(cfg["sender_email"], cfg["sender_pass"])
                server.sendmail(cfg["sender_email"], cfg["receiver_email"], msg.as_string())
                server.quit()
                log_fn(fmt_log("THÔNG BÁO", f"Đã gửi Email nổ hũ tới {cfg['receiver_email']}!"))
            except Exception as e:
                log_fn(fmt_log("THÔNG BÁO", f"Lỗi gửi Email: {e}"))

        tg_token = (cfg.get("telegram_bot_token") or "").strip()
        tg_chat = str(cfg.get("telegram_chat_id") or "").strip()
        if cfg.get("enable_telegram", True) and tg_token and tg_chat:
            try:
                tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
                tg_text = (
                    f"NỔ HŨ TFT (LINH THÚ TÍM / HÀNG HIỆU)\n"
                    f"- Acc: {acc_label}\n"
                    f"- Pass: {password or '(không có)'}\n"
                    f"- PUUID: {puuid}\n"
                    f"- Banner: {banner_name or 'N/A'}\n"
                    f"- Trúng: {items_str}\n"
                    f"- Lúc: {ts}"
                )
                r_tg = requests.post(tg_url, json={"chat_id": tg_chat, "text": tg_text}, timeout=15)
                if r_tg.status_code == 200:
                    log_fn(fmt_log("THÔNG BÁO", f"Đã gửi Telegram tới chat_id={tg_chat}!"))
                else:
                    log_fn(fmt_log("THÔNG BÁO", f"Lỗi gửi Telegram (HTTP {r_tg.status_code}): {r_tg.text[:160]}"))
            except Exception as e:
                log_fn(fmt_log("THÔNG BÁO", f"Lỗi gửi Telegram: {e}"))

        hook = (cfg.get("webhook_url") or "").strip()
        if hook.startswith("http"):
            try:
                if "discord.com/api/webhooks" in hook or "discordapp.com/api/webhooks" in hook:
                    payload = {
                        "content": f"**NỔ HŨ TFT** | Acc: `{acc_label}` | Trúng: **{items_str}** | Banner: `{banner_name}` | {ts}"
                    }
                else:
                    payload = {
                        "username": acc_label,
                        "password": password,
                        "reward": items_str,
                        "banner": banner_name,
                        "puuid": puuid,
                    }
                requests.post(hook, json=payload, timeout=10)
                log_fn(fmt_log("THÔNG BÁO", "Đã gửi thông báo Webhook!"))
            except Exception as e:
                log_fn(fmt_log("THÔNG BÁO", f"Lỗi gửi Webhook: {e}"))

    threading.Thread(target=_notify_worker, daemon=True).start()


def log_results(
    puuid: str,
    rewards: list[dict],
    account_info: tuple[str, str] | None = None,
    banner_name: str = "",
    log_fn=print,
):
    ts = datetime.now().strftime("%H:%M:%S %d/%m/%Y")
    u_name, u_pwd = account_info or ("", "")
    acc_prefix = f"{u_name} | {u_pwd} | {puuid}" if u_name else puuid
    summary = ", ".join(f"{r['name']} x{r['delta']}" for r in rewards) or "Không có vật phẩm"
    with FILE_LOCK:
        with open(FILE_LOG, "a", encoding="utf-8") as f:
            f.write(f"{acc_prefix} | API_SPIN | {summary} | {ts}\n")

        hiem_hits = [r["name"] for r in rewards if classify_reward(r["name"], banner_name) == "HIEM"]
        vip_hits = [r["name"] for r in rewards if classify_reward(r["name"], banner_name) in ("HIEM", "HUYCHUONG")]
        if vip_hits:
            with open(FILE_WIN, "a", encoding="utf-8") as f:
                f.write(f"{acc_prefix} | {', '.join(vip_hits)} | {ts}\n")

    if vip_hits:
        log_fn(fmt_log("TRÚNG HIẾM", f"Đã lưu vào acc_trung.txt: {u_name or puuid[:8]} -> {', '.join(vip_hits)}"))

    if hiem_hits:
        send_rare_notification(
            u_name or puuid[:12],
            u_pwd,
            puuid,
            banner_name,
            hiem_hits,
            log_fn=log_fn,
        )


def run_spin_flow(
    client: TFTApiClient,
    banner_keyword: str = "chibi",
    explicit_banner: tuple[str, str, str] | None = None,
    account_info: tuple[str, str] | None = None,
    wait_for_500: bool = False,
    log_fn=print,
) -> tuple[str, list[dict]]:
    tokens = client.get_treasure_tokens()
    if wait_for_500 and tokens < 500:
        for _ in range(4):
            log_fn(fmt_log("KHO BÁU", f"Hiện có {tokens} Token (<500) -> chờ 5s kiểm tra lại thưởng 500 Token..."))
            time.sleep(5)
            tokens = client.get_treasure_tokens()
            if tokens >= 500:
                break

    if explicit_banner:
        store_id, entry_id, banner_name = explicit_banner
    else:
        store_id, entry_id, banner_name = client.find_treasure_banner(banner_keyword)

    p20 = read_play20_progress_auto(client, device_id=None, trigger_ui_if_missing=False, log_fn=log_fn)
    tri_an = f"{p20[0]}/{p20[1]}" if p20 is not None else "N/A"
    bp = client.get_battlepass_progress()
    pass_txt = f"LV{bp['level']} ({bp['points']} XP)" if bp else "N/A"
    log_fn(
        fmt_log(
            "KHO BÁU",
            f"Token={tokens} | TriAn={tri_an} | Pass={pass_txt} | Banner={banner_name}",
        )
    )
    if tokens < 50:
        log_fn(fmt_log("KHO BÁU", "Không đủ 50 Token -> bỏ qua quay."))
        return banner_name, []

    all_rewards = []
    while tokens >= 50:
        qty = 10 if tokens >= 500 else 1
        log_fn(fmt_log("KHO BÁU", f"Đang quay x{qty} (còn {tokens} Token)..."))
        rewards = client.spin_treasure_realm(qty, store_id, entry_id)
        all_rewards.extend(rewards)
        for r in rewards:
            tag = classify_reward(r["name"], banner_name)
            if tag != "SKIP":
                log_fn(fmt_log("KHO BÁU", f"  + [{tag}] {r['name']} x{r['delta']}"))
        tokens = client.get_treasure_tokens()
        time.sleep(0.5)

    log_results(client.puuid, all_rewards, account_info=account_info, banner_name=banner_name, log_fn=log_fn)
    return banner_name, all_rewards


def buy_5_champs_and_xp_until_broke(device_id: str, log_fn=print):
    """At round 2-7+: ensure shop is OPEN (never toggle-close an already open shop!) -> buy 5 cards -> spam Mua XP until gold < 4."""
    log_fn(fmt_log(device_id, "Mở shop & mua 5 ô tướng..."))
    for _ in range(2):
        sc = adb_screencap(device_id)
        if find_template(sc, "nut_cai_dat.png", threshold=0.78) is None:
            # Icon Cai dat bi cua hang che -> shop dang MO san, khong bam POS_SHOP_TOGGLE
            break
        adb_tap(device_id, *POS_SHOP_TOGGLE)
        time.sleep(0.7)

    for sx, sy in POS_SHOP_SLOTS:
        adb_tap(device_id, sx, sy)
        time.sleep(0.28)

    time.sleep(0.5)
    none_hits = 0
    for _ in range(15):
        sc = adb_screencap(device_id)
        gold = read_gold(sc)
        if gold is not None and gold < 4:
            log_fn(fmt_log(device_id, f"Còn {gold} vàng (<4) -> dừng mua XP."))
            break
        if gold is None:
            none_hits += 1
            for _ in range(3):
                adb_tap(device_id, *POS_BUY_XP)
                time.sleep(0.22)
            if none_hits >= 2:
                break
            time.sleep(0.5)
            continue
        none_hits = 0
        taps = min(gold // 4, 12)
        log_fn(fmt_log(device_id, f"Còn {gold} vàng -> bấm Mua XP x{taps}..."))
        for _ in range(taps):
            adb_tap(device_id, *POS_BUY_XP)
            time.sleep(0.22)
        time.sleep(0.4)


def trigger_surrender(device_id: str, log_fn=print):
    log_fn(fmt_log(device_id, "Đóng shop -> Cài đặt -> Đầu hàng -> Xác nhận..."))
    pos_cfg = None
    for _ in range(3):
        sc = adb_screencap(device_id)
        pos_cfg = find_template(sc, "nut_cai_dat.png", threshold=0.78)
        if pos_cfg:
            break
        adb_tap(device_id, *POS_CLOSE_SHOP)
        time.sleep(0.5)
    adb_tap(device_id, *(pos_cfg or POS_SETTINGS))
    time.sleep(1.0)
    adb_tap(device_id, *POS_SURRENDER)
    time.sleep(1.0)
    adb_tap(device_id, *POS_CONFIRM_SURRENDER)


def play_match_until_gg(
    device_id: str,
    client: TFTApiClient,
    stop_flag=None,
    log_fn=print,
) -> bool:
    """Return True ONLY if the match reached target round, bought champs + XP,
    triggered surrender, and exited cleanly before the 15-minute timeout.
    """
    log_fn(fmt_log(device_id, "Đã vào trận -> AFK chờ tới vòng 2-7..."))
    acted = False
    completed_valid = False
    last_stage = None
    last_stage_changed_at = time.time()
    target_stage_hits = 0
    inactive_hits = 0
    anr_hits = 0
    ocr_popup_hits = 0
    last_gg_try = 0.0
    restarted_once = False
    tutorial_checked_12 = False
    match_start = time.time()

    while True:
        if stop_flag and stop_flag():
            return False

        screen = adb_screencap(device_id)
        if is_at_login_screen(screen):
            log_fn(fmt_log(device_id, "[LOGIN] Phát hiện bị văng về màn hình Đăng nhập trong trận -> thoát để tự đăng nhập lại!"))
            completed_valid = False
            break
        if find_template(screen, "nut_dong_ung_dung.png") or find_template(screen, "nutok.png"):
            dismiss_known_popup(device_id, screen, log_fn=log_fn, stop_flag=stop_flag)
            time.sleep(2)
            continue
        if find_template(screen, "nut_doi_anr.png"):
            anr_hits += 1
            if anr_hits >= 5:
                log_fn(fmt_log(device_id, "ANR lặp 5 lần liên tiếp -> khởi động lại game TFT!"))
                anr_hits = 0
                restart_tft_game(device_id, stop_flag=stop_flag, log_fn=log_fn)
                continue
            dismiss_known_popup(device_id, screen, log_fn=log_fn, stop_flag=stop_flag)
            time.sleep(2)
            continue
        anr_hits = 0

        # Tranh thoat som sai khi API tra False thoang qua
        game_state = client.is_in_active_game()
        if game_state is False:
            inactive_hits += 1
            if acted and inactive_hits >= 2:
                completed_valid = True
                break
            if not acted and (time.time() - match_start > 240) and inactive_hits >= 3:
                log_fn(fmt_log(device_id, "Trận không còn hoạt động (chưa mua tướng/XP) -> về sảnh, không tính trận."))
                break
        elif game_state is True:
            inactive_hits = 0

        if acted and dismiss_known_popup(device_id, screen, log_fn=log_fn):
            time.sleep(2)
            continue

        if is_at_lobby(screen) and (acted or time.time() - match_start > 60):
            if acted:
                completed_valid = True
            log_fn(fmt_log(device_id, "Đã về sảnh chờ."))
            break

        if not acted:
            # Doc so vong truc tiep (ho tro ca khi shop dang mo lan dong)
            stage_info = read_round_stage(screen)
            if stage_info is None:
                # Neu chua thay so vong va co popup cap nhat/Da hieu chen ngang -> bam bo qua
                if last_stage is None and (time.time() - match_start > 30) and ocr_popup_hits < 3:
                    popup = dismiss_known_popup(device_id, screen, log_fn=log_fn)
                    if popup:
                        if popup == "ocr_da_hieu":
                            ocr_popup_hits += 1
                        time.sleep(2)
                        continue

                adb_tap(device_id, *POS_CLOSE_SHOP)
                time.sleep(0.4)
                screen = adb_screencap(device_id)
                if find_template(screen, "nut_doi_anr.png"):
                    anr_hits += 1
                    dismiss_known_popup(device_id, screen, log_fn=log_fn)
                    time.sleep(2)
                    continue
                stage_info = read_round_stage(screen)

            if stage_info:
                if stage_info != last_stage:
                    last_stage = stage_info
                    last_stage_changed_at = time.time()
                    log_fn(fmt_log(device_id, f"Vòng đấu hiện tại: {stage_info[0]}-{stage_info[1]}"))
                if stage_info >= (2, 7):
                    target_stage_hits += 1
                    if target_stage_hits >= 2:
                        buy_5_champs_and_xp_until_broke(device_id, log_fn=log_fn)
                        log_fn(fmt_log(device_id, "Chờ hết giao tranh (30s)..."))
                        for _ in range(30):
                            if stop_flag and stop_flag():
                                return False
                            time.sleep(1)
                        trigger_surrender(device_id, log_fn=log_fn)
                        acted = True
                        last_gg_try = time.time()
                        time.sleep(2)
                        continue
                else:
                    target_stage_hits = 0
            elif last_stage is None and not restarted_once and (time.time() - match_start > 600):
                log_fn(fmt_log(device_id, "Vào trận quá 10 phút chưa thấy số vòng -> reset game!"))
                restarted_once = True
                restart_tft_game(device_id, stop_flag=stop_flag, log_fn=log_fn)
                match_start = time.time()
                last_stage_changed_at = time.time()
                continue

            # Neu vong 1-2 dung yen qua 35s HOAC OCR khong doc duoc vong nhung thay nut Cai dat trong tran qua 35s -> kiem tra nut NHAY TRAN
            if not tutorial_checked_12 and (
                (last_stage == (1, 2) and (time.time() - last_stage_changed_at > 35))
                or (
                    last_stage is None
                    and (time.time() - match_start > 35)
                    and find_template(screen, "nut_cai_dat.png", threshold=0.75) is not None
                )
            ):
                tutorial_checked_12 = True
                if check_and_skip_tutorial_if_nhay_tran(device_id, client=client, log_fn=log_fn):
                    log_fn(fmt_log(device_id, "[HUẤN LUYỆN] Đã nhảy trận hướng dẫn Pengu -> thoát về sảnh (không tính trận)!"))
                    completed_valid = False
                    time.sleep(4)
                    break

            # Neu man hinh LD bi treo mai 1 vong (VD 1-4 hay 2-1) qua 5 phut -> reset game vao lai tran
            if last_stage is not None and (time.time() - last_stage_changed_at > 300):
                log_fn(
                    fmt_log(
                        device_id,
                        f"Màn hình treo ở vòng {last_stage[0]}-{last_stage[1]} quá 5 phút -> reset game vào lại trận!",
                    )
                )
                restart_tft_game(device_id, stop_flag=stop_flag, log_fn=log_fn)
                last_stage_changed_at = time.time()
                target_stage_hits = 0
                inactive_hits = 0
                continue
        else:
            # Kiem tra moi 2 giay de dau hang nhanh sau khi da mua tuong + mua XP (acted=True)
            if time.time() - last_gg_try >= 2.0 and read_round_stage(screen) is not None:
                log_fn(fmt_log(device_id, "Vẫn còn trong bàn cờ -> đóng shop & bấm lại Đầu hàng..."))
                trigger_surrender(device_id, log_fn=log_fn)
                last_gg_try = time.time()

        if time.time() - match_start > 900:
            log_fn(fmt_log(device_id, "Quá 15 phút trong trận -> ép Đầu hàng (KHÔNG tính trận này)..."))
            trigger_surrender(device_id, log_fn=log_fn)
            completed_valid = False
            break

        time.sleep(2 if acted else 4)

    # Cho thoat han tran & ve sanh truoc khi tra ve (tranh vao nham lai tran cu)
    for _ in range(22):
        if stop_flag and stop_flag():
            return False
        sc = adb_screencap(device_id)
        if dismiss_pengu_journey_if_present(device_id, sc, log_fn=log_fn):
            time.sleep(2)
            continue
        if dismiss_known_popup(device_id, sc, log_fn=log_fn):
            time.sleep(2)
            continue
        if is_at_lobby(sc) and (client.is_in_active_game() is not True):
            break
        time.sleep(2)

    return completed_valid


def queue_and_enter_match(
    device_id: str,
    client: TFTApiClient,
    match_label: str,
    queue_id: int = 1090,
    accounts_file: str = FILE_ACCOUNTS,
    done_file: str = FILE_DONE_20,
    stop_flag=None,
    log_fn=print,
) -> bool:
    """Create Normal TFT lobby & start matchmaking via UI taps (CHƠI -> ĐẤU THƯỜNG -> BẮT ĐẦU/SẴN SÀNG)
    so the game client automatically refreshes Bearer + userInfoToken every match.
    """
    for attempt in range(1, 6):
        if stop_flag and stop_flag():
            return False

        log_fn(fmt_log(device_id, f"[{match_label}] Tự bấm CHƠI -> ĐẤU THƯỜNG -> BẮT ĐẦU..."))
        started_queue = False
        ui_start = time.time()
        ui_timeout = 150
        unknown_hits = 0
        choi_stuck_hits = 0
        anr_hits = 0
        login_screen_hits = 0
        pengu_banner_tried = False

        while time.time() - ui_start < ui_timeout:
            if stop_flag and stop_flag():
                return False
            client.refresh_from_disk()
            if client.is_in_active_game() is True:
                return True

            sc = adb_screencap(device_id)

            if is_at_login_screen(sc):
                login_screen_hits += 1
                if login_screen_hits >= 2:
                    log_fn(
                        fmt_log(
                            device_id,
                            f"[{match_label}] [LOGIN] Phát hiện màn hình Đăng nhập (chưa đăng nhập / bị đăng xuất) -> tự đăng nhập acc mới (KHÔNG reset game)!",
                        )
                    )
                    try:
                        if client.session_file and os.path.exists(client.session_file):
                            os.remove(client.session_file)
                    except Exception:
                        pass
                    client.bearer = ""
                    client.puuid = ""
                    client.username = ""
                    client.riot_id = ""
                    auto_fill_login_if_needed(
                        device_id,
                        accounts_file=accounts_file,
                        done_file=done_file,
                        stop_flag=stop_flag,
                        log_fn=log_fn,
                    )
                    login_screen_hits = 0
                    unknown_hits = 0
                    choi_stuck_hits = 0
                    ui_start = time.time()
                    time.sleep(2.5)
                    continue
                time.sleep(1.8)
                continue
            login_screen_hits = 0

            if dismiss_pengu_journey_if_present(device_id, sc, log_fn=log_fn):
                unknown_hits = 0
                choi_stuck_hits = 0
                time.sleep(1.8)
                continue

            if find_template(sc, "nhay_tran.png", threshold=0.75):
                skip_tutorial_ui(device_id, client=client, log_fn=log_fn)
                time.sleep(4.0)
                continue

            # Neu thuc te dang o trong ban co (thay so vong HOAC thay nut Cai dat trong tran nut_cai_dat.png)
            if is_in_match_by_ui(sc):
                st_cur = read_round_stage(sc)
                if st_cur is None or st_cur <= (1, 2):
                    if check_and_skip_tutorial_if_nhay_tran(device_id, client=client, log_fn=log_fn):
                        log_fn(fmt_log(device_id, "[HUẤN LUYỆN] Đã nhảy trận hướng dẫn Pengu từ sảnh chờ -> tiếp tục tìm trận!"))
                        time.sleep(4.0)
                        continue
                return True

            # Uu tien tat popup he thong / cap nhat (tich.png) / DA HIEU truoc nut CHOI
            popup = dismiss_known_popup(device_id, sc, log_fn=log_fn, stop_flag=stop_flag)
            if popup:
                unknown_hits = 0
                choi_stuck_hits = 0
                if popup == "nut_ket_noi_lai.png":
                    ui_start = time.time()
                    time.sleep(2.0)
                    continue
                if popup == "nut_doi_anr.png":
                    anr_hits += 1
                    if anr_hits >= 5:
                        log_fn(fmt_log(device_id, f"[{match_label}] ANR lặp 5 lần ở sảnh -> khởi động lại game TFT!"))
                        anr_hits = 0
                        restart_tft_game(device_id, stop_flag=stop_flag, log_fn=log_fn)
                        continue
                else:
                    anr_hits = 0
                if popup == "tich.png":
                    ui_timeout = min(ui_timeout + 90, 210)
                    time.sleep(4.0)
                else:
                    time.sleep(1.8)
                continue
            anr_hits = 0

            pos_cl = find_template(sc, "nut_choi_lai.png")
            if pos_cl:
                unknown_hits = 0
                choi_stuck_hits = 0
                if find_template(sc, "label_dau_thuong.png"):
                    adb_tap(device_id, *pos_cl)
                else:
                    adb_tap(device_id, 85, 36)
                time.sleep(2.0)
                continue

            pos_dt = find_template(sc, "nut_dau_thuong.png")
            if pos_dt:
                unknown_hits = 0
                choi_stuck_hits = 0
                adb_tap(device_id, pos_dt[0], pos_dt[1] - 80)
                time.sleep(1.8)
                continue

            pos_choi = find_template(sc, "nut_choi.png")
            if pos_choi:
                unknown_hits = 0
                choi_stuck_hits += 1
                if choi_stuck_hits >= 3 and not pengu_banner_tried and find_template(sc, "hanhtrinhpengu.png", threshold=0.75):
                    pengu_banner_tried = True
                    if try_open_pengu_banner_and_skip(device_id, sc, log_fn=log_fn):
                        choi_stuck_hits = 0
                        continue
                adb_tap(device_id, *pos_choi)
                time.sleep(1.8)
                if choi_stuck_hits >= 6:
                    log_fn(fmt_log(device_id, f"[{match_label}] Bấm CHƠI lặp {choi_stuck_hits} lần không chuyển -> kẹt sảnh!"))
                    break
                continue

            pos_bd = find_ready_or_start_button(sc)
            if pos_bd:
                unknown_hits = 0
                choi_stuck_hits = 0
                if not find_template(sc, "label_dau_thuong.png"):
                    log_fn(fmt_log(device_id, f"[{match_label}] Nhầm sang chế độ khác -> quay lại chọn ĐẤU THƯỜNG..."))
                    adb_tap(device_id, 85, 36)
                    time.sleep(1.5)
                    continue
                adb_tap(device_id, *pos_bd)
                started_queue = True
                time.sleep(3.5)
                sc2 = adb_screencap(device_id)
                if not find_ready_or_start_button(sc2):
                    break
                continue

            # No recognized button yet -> kiem tra hanhtrinhpengu.png hoac dua TFT len foreground
            unknown_hits += 1
            if unknown_hits == 3 and not pengu_banner_tried and find_template(sc, "hanhtrinhpengu.png", threshold=0.75):
                pengu_banner_tried = True
                if try_open_pengu_banner_and_skip(device_id, sc, log_fn=log_fn):
                    unknown_hits = 0
                    continue
            if unknown_hits % 3 == 0:
                ensure_tft_foreground(device_id)
            time.sleep(2.0)

        if not started_queue and client.is_in_active_game() is not True:
            sc_end = adb_screencap(device_id)
            if is_at_login_screen(sc_end):
                log_fn(fmt_log(device_id, f"[{match_label}] Đang ở màn hình Đăng nhập -> chuyển sang tự đăng nhập (KHÔNG reset game)!"))
                auto_fill_login_if_needed(
                    device_id,
                    accounts_file=accounts_file,
                    done_file=done_file,
                    stop_flag=stop_flag,
                    log_fn=log_fn,
                )
                continue
            log_fn(fmt_log(device_id, f"[{match_label}] Không thấy nút Sẵn sàng / Bắt đầu (lần {attempt}/5)..."))
            if attempt in (3, 5):
                restart_tft_game(device_id, stop_flag=stop_flag, log_fn=log_fn)
            continue

        log_fn(fmt_log(device_id, f"[{match_label}] Đã vào hàng chờ, đang đợi trận..."))
        wait_start = time.time()
        accepted_logged = False
        accepted_at = 0.0
        q_tick = 0
        while time.time() - wait_start < 180:
            if stop_flag and stop_flag():
                return False
            q_tick += 1
            sc = adb_screencap(device_id)

            # Uu tien bam CHẤP NHẬN! / accept.png ngay lap tuc truoc moi thao tac khac
            pos_acc = None
            for acc_tpl in ACCEPT_TEMPLATES:
                pos_acc = find_template(sc, acc_tpl, threshold=0.72)
                if pos_acc:
                    break
            if pos_acc:
                adb_tap(device_id, *pos_acc)
                if not accepted_logged:
                    accepted_logged = True
                    accepted_at = time.time()
                    log_fn(fmt_log(device_id, f"[{match_label}] Đã bấm CHẤP NHẬN trận!"))
                time.sleep(0.8)
                continue

            q_popup = dismiss_known_popup(device_id, sc, log_fn=log_fn, stop_flag=stop_flag, in_queue=True)
            if q_popup:
                if q_popup == "rebooted_emulator":
                    started_queue = False
                    break
                time.sleep(1.2)
                continue

            # API accept & active-game check chay moi 2-3 nhip de tranh block screencap nut chap nhan
            if q_tick % 2 == 0:
                client.refresh_from_disk()
                if not accepted_logged and client.bearer and not client.is_expired(buffer_sec=5) and client.accept_match():
                    accepted_logged = True
                    accepted_at = time.time()
                    log_fn(fmt_log(device_id, f"[{match_label}] Đã chấp nhận trận (API)!"))
                if client.is_in_active_game() is True:
                    return True

            if not is_at_lobby(sc) and read_round_stage(sc) is not None:
                return True

            # Neu da accept qua 75s ma van khong vao tran -> game bi treo/desync -> reset luon
            if accepted_logged and (time.time() - accepted_at > 75):
                log_fn(fmt_log(device_id, f"[{match_label}] Chấp nhận trận quá 75s chưa vào -> tắt game mở lại!"))
                break

            # Chi bam lai BAT DAU neu khop chat (>=0.85) de tranh bam nham nut X Huy tim tran khi may lag
            if not accepted_logged and (time.time() - wait_start) > 12 and q_tick % 6 == 0:
                pos_bd = None
                for tpl_bd in READY_START_TEMPLATES:
                    pos_bd = find_template(sc, tpl_bd, threshold=0.85)
                    if pos_bd:
                        break
                if pos_bd:
                    adb_tap(device_id, *pos_bd)
                    time.sleep(3.0)
            time.sleep(0.6 if not accepted_logged else 1.5)

        if not started_queue:
            continue
        log_fn(fmt_log(device_id, f"[{match_label}] Hết thời gian chờ / kẹt tìm trận -> tắt game mở lại!"))
        restart_tft_game(device_id, stop_flag=stop_flag, log_fn=log_fn)
    return False


def run_single_match_spin_out(
    client: TFTApiClient,
    device_id: str = "emulator-5554",
    queue_id: int = 1090,
    banner_keyword: str = "chibi",
    explicit_banner: tuple[str, str, str] | None = None,
    auto_switch_acc: bool = False,
    accounts_file: str = FILE_ACCOUNTS,
    done_file: str = FILE_DONE_1,
    current_account: tuple[str, str] | None = None,
    stop_flag=None,
    log_fn=print,
):
    """Chuc nang 1: Cay 1 tran hop le -> Cho du 500 Token & Quay Banner da chot -> Luu ket qua (ten acc + vat pham).
    Neu auto_switch_acc=True: tu dong Dang xuat (caidatsanh -> nut_dang_xuat) -> Dang nhap acc 'Thanh cong' tiep theo -> lap lai.
    """
    cur_acc_user, cur_acc_pass = current_account or ("", "")
    log_fn(fmt_log(device_id, "CHẾ ĐỘ 1: Cày 1 trận -> Quay Banner đã chọn -> Lưu kết quả" + (" -> Tự đổi acc" if auto_switch_acc else " -> Out")))

    while True:
        if stop_flag and stop_flag():
            return
        if has_pengu_template():
            client.replay_skip_pengu(log_fn=log_fn)

        match_ok = False
        for attempt in range(1, 4):
            if stop_flag and stop_flag():
                return
            if not queue_and_enter_match(
                device_id,
                client,
                "1/1",
                queue_id=queue_id,
                accounts_file=accounts_file,
                done_file=done_file,
                stop_flag=stop_flag,
                log_fn=log_fn,
            ):
                break
            ok = play_match_until_gg(device_id, client, stop_flag=stop_flag, log_fn=log_fn)
            if stop_flag and stop_flag():
                return
            if ok:
                match_ok = True
                break
            log_fn(fmt_log(device_id, f"Trận chưa đạt điều kiện (lần {attempt}/3) -> tìm lại trận mới..."))

        if not match_ok:
            log_fn(fmt_log(device_id, "Không hoàn thành được trận hợp lệ sau 3 lần -> dừng chế độ 1."))
            return

        log_fn(fmt_log(device_id, "Xong trận -> Kiểm tra 500 Token & Quay Banner đã chốt..."))
        time.sleep(4)
        if client.ensure_fresh_token(device_id=device_id, stop_flag=stop_flag, log_fn=log_fn):
            cur_acc_user, cur_acc_pass = resolve_real_account(
                client, cur_acc_user, cur_acc_pass, accounts_file=accounts_file
            )
            banner_name, rewards = run_spin_flow(
                client,
                banner_keyword=banner_keyword,
                explicit_banner=explicit_banner,
                account_info=(cur_acc_user, cur_acc_pass) if cur_acc_user else None,
                wait_for_500=True,
                log_fn=log_fn,
            )
            save_completed_mode1_account(
                cur_acc_user,
                cur_acc_pass,
                client.puuid,
                banner_name,
                rewards,
                done_file=done_file,
                log_fn=log_fn,
            )
            client.unregister_party()
            log_fn(fmt_log(device_id, f"Đã hoàn tất Chế độ 1 cho acc {cur_acc_user or client.display_account()}."))

        if not auto_switch_acc:
            return

        log_fn(fmt_log(device_id, "[CĐ1 ĐỔI ACC] Tự động ĐĂNG XUẤT & đăng nhập acc 'Thành công' tiếp theo..."))
        old_puuid = client.puuid
        logged_out = False
        for _ in range(3):
            if stop_flag and stop_flag():
                return
            if logout_current_account(device_id, stop_flag=stop_flag, log_fn=log_fn):
                logged_out = True
                break
        if not logged_out:
            log_fn(fmt_log(device_id, "[CĐ1 ĐỔI ACC] Không đăng xuất được acc cũ sau 3 lần -> DỪNG để tránh đốt acc!"))
            return

        switched = False
        while not switched:
            if stop_flag and stop_flag():
                return
            nxt = pick_next_account(accounts_file=accounts_file, done_file=done_file)
            if not nxt:
                log_fn(
                    fmt_log(
                        device_id,
                        f"Đã hoàn thành Chế độ 1 cho toàn bộ acc 'Thành công' trong {os.path.basename(accounts_file)} -> DỪNG!",
                    )
                )
                return
            nxt_user, nxt_pass = nxt
            ok_login = login_account(
                device_id,
                nxt_user,
                nxt_pass,
                require_fresh_login=True,
                old_username=cur_acc_user,
                accounts_file=accounts_file,
                done_file=done_file,
                stop_flag=stop_flag,
                log_fn=log_fn,
            )
            if stop_flag and stop_flag():
                return
            if not ok_login:
                log_fn(fmt_log(device_id, f"[CĐ1 ĐỔI ACC] Đăng nhập {nxt_user} thất bại -> thử acc tiếp theo..."))
                continue
            logged_u = DEVICE_LAST_LOGIN_USER.get(device_id) or nxt_user
            if logged_u.lower() != nxt_user.lower():
                nxt_user = logged_u
                nxt_pass = lookup_account_password(logged_u, accounts_file=accounts_file) or nxt_pass
            cur_acc_user, cur_acc_pass = nxt_user, nxt_pass
            new_client, _ = refresh_account_session_and_progress(
                device_id,
                client.session_file,
                stop_flag=stop_flag,
                log_fn=log_fn,
            )
            if stop_flag and stop_flag():
                return
            if old_puuid and new_client.puuid == old_puuid:
                log_fn(fmt_log(device_id, "[CĐ1 ĐỔI ACC] PUUID vẫn trùng acc cũ -> đăng xuất lại rồi thử tiếp!"))
                logout_current_account(device_id, stop_flag=stop_flag, log_fn=log_fn)
                continue
            client = new_client
            real_u, real_p = resolve_real_account(client, nxt_user, nxt_pass, accounts_file=accounts_file, device_id=device_id)
            if client.username and client.username.lower() != nxt_user.lower():
                log_fn(
                    fmt_log(
                        device_id,
                        f"[CĐ1 ĐỔI ACC] Cảnh báo: game đang đăng nhập acc thật '{client.username}' (khác '{nxt_user}') -> đồng bộ theo đúng '{client.username}'!",
                    )
                )
                release_unused_account(nxt_user)
            cur_acc_user, cur_acc_pass = real_u, real_p
            log_fn(
                fmt_log(
                    device_id,
                    f"[CĐ1 ĐỔI ACC] Xác thực acc {cur_acc_user or client.display_account()} ({client.puuid[:8]}...) -> bắt đầu cày 1 trận & quay!",
                )
            )
            switched = True


def read_play20_progress_auto(
    client: TFTApiClient,
    device_id: str | None = None,
    trigger_ui_if_missing: bool = False,
    log_fn=print,
) -> tuple[int, int] | None:
    """Return (current, goal) for Appreciation 20-match mission via Riot PP API.
    If pp_bearer is not yet captured and emulator is on main lobby, optionally tap
    'Nhiệm Vụ Tri Ân' -> 'TRỞ VỀ' once so mitmdump sniffs pp_bearer.
    """
    prog = client.get_appreciation_progress()
    if prog and "play20" in prog:
        cur, goal, _ = prog["play20"]
        return cur, goal

    if trigger_ui_if_missing and device_id:
        sc = adb_screencap(device_id)
        if find_template(sc, "nut_choi.png"):
            adb_tap(device_id, *POS_NHIEM_VU_TRI_AN)
            time.sleep(3.0)
            adb_tap(device_id, *POS_TRO_VE)
            time.sleep(1.5)
            prog = client.get_appreciation_progress()
            if prog and "play20" in prog:
                cur, goal, _ = prog["play20"]
                return cur, goal
    return None


def refresh_account_session_and_progress(
    device_id: str,
    session_path: str,
    stop_flag=None,
    log_fn=print,
) -> tuple[TFTApiClient, tuple[int, int] | None]:
    """Clear stale per-device session after an account switch, trigger fresh lol + pp tokens
    from lobby, and read the new account's Appreciation 20-match progress.
    """
    try:
        if os.path.exists(session_path):
            os.remove(session_path)
    except Exception:
        pass

    log_fn(fmt_log(device_id, "Đang quét token acc mới & kiểm tra Nhiệm Vụ Tri Ân..."))
    start_t = time.time()
    step = 0
    session_data = None
    while time.time() - start_t < 60:
        if stop_flag and stop_flag():
            raise RuntimeError("Đã dừng khi quét acc mới.")

        sc = adb_screencap(device_id)
        if is_at_login_screen(sc):
            log_fn(fmt_log(device_id, "[LOGIN] Phát hiện màn hình Đăng nhập khi quét token -> dừng quét để tự đăng nhập!"))
            break
        popup = dismiss_known_popup(device_id, sc, log_fn=log_fn, stop_flag=stop_flag)
        if popup:
            if popup == "nut_ket_noi_lai.png":
                start_t = time.time()
            time.sleep(1.5)
            continue

        if os.path.exists(session_path):
            try:
                with open(session_path, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if d.get("bearer"):
                    session_data = d
                    if d.get("pp_bearer"):
                        break
            except Exception:
                pass

        if find_template(sc, "nut_choi.png"):
            if step % 2 == 0:
                adb_tap(device_id, *POS_NHIEM_VU_TRI_AN)
                time.sleep(2.8)
                adb_tap(device_id, *POS_TRO_VE)
                time.sleep(1.2)
            else:
                adb_tap(device_id, *POS_CUA_HANG)
                time.sleep(2.5)
                adb_tap(device_id, *POS_TRO_VE)
                time.sleep(1.2)
        else:
            clear_post_match_and_refresh_ui(device_id, log_fn=log_fn)
            time.sleep(2.0)
        step += 1

    if not session_data:
        session_data = wait_for_session_file(
            session_path,
            device_id=device_id,
            stop_flag=stop_flag,
            log_fn=log_fn,
            timeout=30,
            raise_on_timeout=False,
        ) or {}

    client = TFTApiClient(session_data, session_file=session_path)
    if has_pengu_template():
        client.replay_skip_pengu(log_fn=log_fn)
    p20 = read_play20_progress_auto(client, device_id=device_id, trigger_ui_if_missing=True, log_fn=log_fn)
    return client, p20


def run_farm_loop(
    client: TFTApiClient,
    device_id: str = "emulator-5554",
    max_matches: int = 20,
    queue_id: int = 1090,
    auto_switch_acc: bool = False,
    accounts_file: str = FILE_ACCOUNTS,
    done_file: str = FILE_DONE_20,
    current_account: tuple[str, str] | None = None,
    stop_flag=None,
    log_fn=print,
):
    """Chuc nang 2: Tu doc tien do Nhiem Vu Tri An (VD 2/20) va cay du so tran con thieu.
    Khi da du 20/20:
      - Luu acc xong vao file rieng (acc_hoan_thanh_20.txt).
      - Neu auto_switch_acc=True: tu dong Dang xuat -> Dang nhap acc 'Thanh cong' tiep theo trong accounts_file -> cay tiep 20 tran.
      - Neu auto_switch_acc=False: moi 10 phut quet lai API xem co acc/tien do moi khong.
    """
    cur_acc_user, cur_acc_pass = resolve_real_account(
        client,
        (current_account or ("", ""))[0],
        (current_account or ("", ""))[1],
        accounts_file=accounts_file,
    )
    completed = 0
    api_synced = False
    if has_pengu_template():
        client.replay_skip_pengu(log_fn=log_fn)
    p20 = read_play20_progress_auto(client, device_id=device_id, trigger_ui_if_missing=True, log_fn=log_fn)
    cur_acc_user, cur_acc_pass = resolve_real_account(client, cur_acc_user, cur_acc_pass, accounts_file=accounts_file)
    acc_tag = f" [{cur_acc_user}]" if cur_acc_user else ""
    if p20 is not None:
        cur, goal = p20
        completed = cur
        api_synced = True
        remaining = max(0, max_matches - completed)
        log_fn(
            fmt_log(
                device_id,
                f"CHẾ ĐỘ 2{acc_tag}: Đọc từ game hiện có {cur}/{goal} trận Tri Ân -> tự chạy tiếp {remaining} trận (mục tiêu {max_matches}).",
            )
        )
    else:
        log_fn(fmt_log(device_id, f"CHẾ ĐỘ 2{acc_tag}: Cày {max_matches} trận hợp lệ -> Dừng"))

    while True:
        while completed < max_matches:
            if stop_flag and stop_flag():
                log_fn(fmt_log(device_id, f"Đã dừng theo yêu cầu ({completed}/{max_matches} trận)."))
                return
            prev_loop_puuid = client.puuid
            if client.refresh_from_disk() and client.puuid and client.puuid != prev_loop_puuid:
                cur_acc_user, cur_acc_pass = resolve_real_account(client, "", "", accounts_file=accounts_file)
                if has_pengu_template():
                    client.replay_skip_pengu(log_fn=log_fn)
                p_sw = read_play20_progress_auto(client, device_id=device_id, trigger_ui_if_missing=True, log_fn=log_fn)
                if p_sw is not None:
                    completed = p_sw[0]
                    log_fn(fmt_log(device_id, f"Phát hiện đổi sang acc mới {cur_acc_user or client.display_account()} ({client.puuid[:8]}...) -> Tri Ân {p_sw[0]}/{p_sw[1]}!"))
                    if completed >= max_matches:
                        break
            label = f"{completed + 1}/{max_matches}"
            if not queue_and_enter_match(
                device_id,
                client,
                label,
                queue_id=queue_id,
                accounts_file=accounts_file,
                done_file=done_file,
                stop_flag=stop_flag,
                log_fn=log_fn,
            ):
                if stop_flag and stop_flag():
                    log_fn(fmt_log(device_id, f"Đã dừng theo yêu cầu ({completed}/{max_matches} trận)."))
                    return
                log_fn(fmt_log(device_id, f"Chưa vào được trận {label} -> đợi 20s rồi tự thử lại (không dừng tool)."))
                for _ in range(10):
                    if stop_flag and stop_flag():
                        return
                    time.sleep(2)
                continue

            before_api = read_play20_progress_auto(client, device_id=None, trigger_ui_if_missing=False, log_fn=log_fn)
            ok = play_match_until_gg(device_id, client, stop_flag=stop_flag, log_fn=log_fn)
            if stop_flag and stop_flag():
                log_fn(fmt_log(device_id, f"Đã dừng theo yêu cầu ({completed}/{max_matches} trận)."))
                return

            # Kiem tra tien do thuc te tu server Riot sau tran (quet lai token neu chua co)
            time.sleep(4)
            client.refresh_from_disk()
            cur_acc_user, cur_acc_pass = resolve_real_account(client, cur_acc_user, cur_acc_pass, accounts_file=accounts_file)
            after_api = read_play20_progress_auto(client, device_id=device_id, trigger_ui_if_missing=True, log_fn=log_fn)
            prev_cur = before_api[0] if before_api is not None else completed
            if ok and after_api is not None and after_api[0] <= prev_cur:
                for _ in range(2):
                    if stop_flag and stop_flag():
                        log_fn(fmt_log(device_id, f"Đã dừng theo yêu cầu ({completed}/{max_matches} trận)."))
                        return
                    time.sleep(6)
                    retry_api = read_play20_progress_auto(client, device_id=None, trigger_ui_if_missing=False, log_fn=log_fn)
                    if retry_api is not None:
                        after_api = retry_api
                        if after_api[0] > prev_cur:
                            break
            acc_lbl = f"[{cur_acc_user}] " if cur_acc_user else ""
            if after_api is not None:
                api_synced = True
                cur, goal = after_api
                completed = cur
                if cur > prev_cur:
                    log_fn(fmt_log(device_id, f"{acc_lbl}Game đã cộng trận hợp lệ -> tiến độ Tri Ân: {cur}/{goal} (mục tiêu {max_matches})!"))
                else:
                    log_fn(
                        fmt_log(
                            device_id,
                            f"{acc_lbl}Game CHƯA cộng tiến độ ({cur}/{goal}, có thể AFK/quá 15p) -> KHÔNG tính, tự tìm trận bù!",
                        )
                    )
            else:
                if ok:
                    completed += 1
                    log_fn(fmt_log(device_id, f"{acc_lbl}Hoàn tất trận hợp lệ {completed}/{max_matches}!"))
                else:
                    log_fn(
                        fmt_log(
                            device_id,
                            f"{acc_lbl}Trận chưa đạt điều kiện (quá 15p hoặc chưa mua tướng/XP & đầu hàng) -> KHÔNG tính, giữ {completed}/{max_matches} và tìm trận mới!",
                        )
                    )
            time.sleep(3)

        # Da du max_matches (20/20): doi chieu lai dung ten acc that tu user_info_token truoc khi luu!
        cur_acc_user, cur_acc_pass = resolve_real_account(client, cur_acc_user, cur_acc_pass, accounts_file=accounts_file)
        save_completed_20_account(
            cur_acc_user,
            cur_acc_pass,
            client.puuid,
            completed,
            max_matches,
            done_file=done_file,
            log_fn=log_fn,
        )

        if auto_switch_acc:
            log_fn(
                fmt_log(
                    device_id,
                    f"Đã đủ {completed}/{max_matches} trận -> Tự động ĐĂNG XUẤT & đổi sang acc 'Thành công' tiếp theo...",
                )
            )
            old_puuid = client.puuid
            logged_out = False
            for _ in range(3):
                if stop_flag and stop_flag():
                    return
                if logout_current_account(device_id, stop_flag=stop_flag, log_fn=log_fn):
                    logged_out = True
                    break
            if not logged_out:
                log_fn(fmt_log(device_id, "[ĐỔI ACC] Không đăng xuất được acc cũ sau 3 lần -> DỪNG để tránh đốt acc!"))
                return

            switched = False
            while not switched:
                if stop_flag and stop_flag():
                    return
                nxt = pick_next_account(accounts_file=accounts_file, done_file=done_file)
                if not nxt:
                    log_fn(
                        fmt_log(
                            device_id,
                            f"Đã cày hết toàn bộ acc 'Thành công' trong {os.path.basename(accounts_file)} -> DỪNG!",
                        )
                    )
                    return
                nxt_user, nxt_pass = nxt
                ok_login = login_account(
                    device_id,
                    nxt_user,
                    nxt_pass,
                    require_fresh_login=True,
                    old_username=cur_acc_user,
                    accounts_file=accounts_file,
                    done_file=done_file,
                    stop_flag=stop_flag,
                    log_fn=log_fn,
                )
                if stop_flag and stop_flag():
                    return
                if not ok_login:
                    log_fn(fmt_log(device_id, f"[ĐỔI ACC] Đăng nhập {nxt_user} thất bại -> thử acc tiếp theo..."))
                    continue

                logged_u = DEVICE_LAST_LOGIN_USER.get(device_id) or nxt_user
                if logged_u.lower() != nxt_user.lower():
                    nxt_user = logged_u
                    nxt_pass = lookup_account_password(logged_u, accounts_file=accounts_file) or nxt_pass
                cur_acc_user, cur_acc_pass = nxt_user, nxt_pass
                new_client, p20_new = refresh_account_session_and_progress(
                    device_id,
                    client.session_file,
                    stop_flag=stop_flag,
                    log_fn=log_fn,
                )
                if stop_flag and stop_flag():
                    return
                if old_puuid and new_client.puuid == old_puuid:
                    log_fn(fmt_log(device_id, "[ĐỔI ACC] PUUID vẫn trùng acc cũ -> đăng xuất lại rồi thử tiếp!"))
                    logout_current_account(device_id, stop_flag=stop_flag, log_fn=log_fn)
                    continue
                client = new_client
                real_u, real_p = resolve_real_account(client, nxt_user, nxt_pass, accounts_file=accounts_file, device_id=device_id)
                if client.username and client.username.lower() != nxt_user.lower():
                    log_fn(
                        fmt_log(
                            device_id,
                            f"[ĐỔI ACC] Cảnh báo: game đang chạy acc thật '{client.username}' (khác '{nxt_user}') -> đồng bộ lưu theo đúng '{client.username}'!",
                        )
                    )
                    release_unused_account(nxt_user)
                cur_acc_user, cur_acc_pass = real_u, real_p
                completed = p20_new[0] if p20_new is not None else 0
                log_fn(
                    fmt_log(
                        device_id,
                        f"[ĐỔI ACC] Xác thực khớp acc {cur_acc_user or client.display_account()} (RiotID={client.riot_id or cur_acc_user}, PUUID={client.puuid[:8]}...) -> Tri Ân {completed}/{max_matches}, bắt đầu cày tiếp!",
                    )
                )
                switched = True
            continue

        # auto_switch_acc=False: moi 10 phut quet xem co API/acc moi khong; neu khong thi chay thu 1 tran kiem tra
        log_fn(
            fmt_log(
                device_id,
                f"Đã đủ {completed}/{max_matches} trận! Chờ 10 phút rồi quét lại API (nếu không đổi sẽ chạy thử 1 trận).",
            )
        )
        for _ in range(300):  # 300 * 2s = 600s (10 phut)
            if stop_flag and stop_flag():
                log_fn(fmt_log(device_id, f"Đã dừng theo yêu cầu ({completed}/{max_matches} trận)."))
                return
            time.sleep(2)

        log_fn(fmt_log(device_id, "Đã qua 10 phút -> quét lại API & tiến độ Tri Ân..."))
        prev_puuid = client.puuid
        new_client, p20_new = refresh_account_session_and_progress(
            device_id,
            client.session_file,
            stop_flag=stop_flag,
            log_fn=log_fn,
        )
        if stop_flag and stop_flag():
            return
        client = new_client
        if p20_new is not None and (p20_new[0] < max_matches or (prev_puuid and client.puuid and client.puuid != prev_puuid and p20_new[0] < max_matches)):
            completed = p20_new[0]
            log_fn(
                fmt_log(
                    device_id,
                    f"Phát hiện API/acc mới ({p20_new[0]}/{p20_new[1]} < {max_matches}) -> tự động chạy tiếp!",
                )
            )
            continue

        log_fn(fmt_log(device_id, "Chưa thấy API/acc mới (< 20) -> chạy thử 1 trận kiểm tra xem có thay đổi không..."))
        if queue_and_enter_match(device_id, client, "THỬ", queue_id=queue_id, stop_flag=stop_flag, log_fn=log_fn):
            play_match_until_gg(device_id, client, stop_flag=stop_flag, log_fn=log_fn)
        if stop_flag and stop_flag():
            return
        time.sleep(4)
        client.refresh_from_disk()
        p20_after = read_play20_progress_auto(client, device_id=device_id, trigger_ui_if_missing=True, log_fn=log_fn)
        if p20_after is not None and p20_after[0] < max_matches:
            completed = p20_after[0]
            log_fn(fmt_log(device_id, f"Sau trận thử phát hiện tiến độ {p20_after[0]}/{p20_after[1]} -> tự động chạy tiếp!"))
        else:
            log_fn(fmt_log(device_id, "Sau trận thử vẫn chưa thấy thay đổi (< 20) -> tiếp tục đợi 10 phút."))


def read_battlepass_auto(
    client: TFTApiClient,
    device_id: str | None = None,
    trigger_ui_if_missing: bool = False,
) -> dict | None:
    """Read current Battlepass level/points via API; if token expired and at lobby, tap Store -> Back once to refresh."""
    bp = client.get_battlepass_progress()
    if bp is not None:
        return bp
    if trigger_ui_if_missing and device_id:
        sc = adb_screencap(device_id)
        if find_template(sc, "nut_choi.png"):
            adb_tap(device_id, *POS_CUA_HANG)
            time.sleep(2.5)
            adb_tap(device_id, *POS_TRO_VE)
            time.sleep(1.5)
            return client.get_battlepass_progress()
    return None


def run_pass_level_loop(
    client: TFTApiClient,
    device_id: str = "emulator-5554",
    target_level: int = 43,
    queue_id: int = 1090,
    stop_flag=None,
    log_fn=print,
):
    """Chuc nang 5: Cay Pass (kBattlepass) lien tuc cho den khi dat target_level (mac dinh LV 43) thi dung."""
    if has_pengu_template():
        client.replay_skip_pengu(log_fn=log_fn)
    bp = read_battlepass_auto(client, device_id=device_id, trigger_ui_if_missing=True)
    cur_lvl = bp["level"] if bp else 0
    if bp:
        log_fn(
            fmt_log(
                device_id,
                f"CHẾ ĐỘ 5: Cày Pass tới LV {target_level} -> Dừng (hiện tại: LV {bp['level']}/{bp['max_level']}, {bp['points']} XP - {bp['name']}).",
            )
        )
        if cur_lvl >= target_level:
            log_fn(fmt_log(device_id, f"Tài khoản đã đạt Pass LV {cur_lvl} >= {target_level} -> dừng luôn!"))
            return
    else:
        log_fn(fmt_log(device_id, f"CHẾ ĐỘ 5: Cày Pass tới LV {target_level} -> Dừng (chưa đọc được LV, sẽ đánh trận rồi quét lại)."))

    match_no = 0
    while True:
        if stop_flag and stop_flag():
            log_fn(fmt_log(device_id, f"Đã dừng theo yêu cầu (Pass LV {cur_lvl}/{target_level})."))
            return

        bp_now = read_battlepass_auto(client, device_id=None, trigger_ui_if_missing=False)
        if bp_now:
            cur_lvl = bp_now["level"]
            if cur_lvl >= target_level:
                log_fn(
                    fmt_log(
                        device_id,
                        f"ĐÃ ĐẠT PASS LV {cur_lvl}/{bp_now['max_level']} ({bp_now['points']} XP) >= LV {target_level} -> DỪNG!",
                    )
                )
                return

        match_no += 1
        label = f"Pass LV{cur_lvl}->{target_level} (#{match_no})"
        if not queue_and_enter_match(device_id, client, label, queue_id=queue_id, stop_flag=stop_flag, log_fn=log_fn):
            if stop_flag and stop_flag():
                log_fn(fmt_log(device_id, f"Đã dừng theo yêu cầu (Pass LV {cur_lvl}/{target_level})."))
                return
            log_fn(fmt_log(device_id, f"Chưa vào được trận {label} -> đợi 20s rồi tự thử lại."))
            for _ in range(10):
                if stop_flag and stop_flag():
                    return
                time.sleep(2)
            continue

        prev_pts = bp_now["points"] if bp_now else -1
        play_match_until_gg(device_id, client, stop_flag=stop_flag, log_fn=log_fn)
        if stop_flag and stop_flag():
            log_fn(fmt_log(device_id, f"Đã dừng theo yêu cầu (Pass LV {cur_lvl}/{target_level})."))
            return

        time.sleep(4)
        bp_after = read_battlepass_auto(client, device_id=device_id, trigger_ui_if_missing=True)
        if bp_after and prev_pts >= 0 and bp_after["points"] <= prev_pts:
            time.sleep(6)
            bp_retry = read_battlepass_auto(client, device_id=None, trigger_ui_if_missing=False)
            if bp_retry:
                bp_after = bp_retry

        if bp_after:
            cur_lvl = bp_after["level"]
            log_fn(
                fmt_log(
                    device_id,
                    f"Tiến độ Pass hiện tại: LV {cur_lvl}/{bp_after['max_level']} ({bp_after['points']} XP) / mục tiêu LV {target_level}.",
                )
            )
            if cur_lvl >= target_level:
                log_fn(
                    fmt_log(
                        device_id,
                        f"HOÀN THÀNH: Đã cày đạt Pass LV {cur_lvl}/{bp_after['max_level']} ({bp_after['points']} XP) -> DỪNG!",
                    )
                )
                return
        else:
            log_fn(fmt_log(device_id, f"Chưa đọc được LV Pass từ API sau trận #{match_no} -> tiếp tục đánh trận kế tiếp."))
        time.sleep(3)


def load_session_file(path: str = SESSION_FILE) -> dict:
    if not os.path.exists(path):
        raise FileNotFoundError(f"Chưa có {path}. Hãy bật mitmdump và thao tác 1 nút ở sảnh LDPlayer.")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(description="TFT Hybrid API Tool")
    parser.add_argument("--mode", choices=["check", "spin", "one", "farm", "pass"], default="check")
    parser.add_argument("--device", type=str, default="emulator-5554")
    parser.add_argument("--matches", type=int, default=20)
    parser.add_argument("--target-level", type=int, default=43)
    parser.add_argument("--banner", type=str, default="chibi")
    args = parser.parse_args()

    session_data = load_session_file()
    client = TFTApiClient(session_data)

    if client.is_expired(buffer_sec=0):
        print(fmt_log("TOKEN", f"Token đã hết hạn lúc {datetime.fromtimestamp(client.exp)}"))
        return

    if args.mode == "check":
        tokens = client.get_treasure_tokens()
        _, entry_id, banner_name = client.find_treasure_banner(args.banner)
        in_game = client.is_in_active_game()
        bp = client.get_battlepass_progress()
        bp_txt = f"LV{bp['level']} ({bp['points']} XP)" if bp else "N/A"
        print(fmt_log("CHECK", f"puuid={client.puuid} | Token={tokens} | Pass={bp_txt} | InGame={in_game} | Banner={banner_name}"))
    elif args.mode == "spin":
        run_spin_flow(client, banner_keyword=args.banner)
    elif args.mode == "one":
        run_single_match_spin_out(client, device_id=args.device, banner_keyword=args.banner)
    elif args.mode == "farm":
        run_farm_loop(client, device_id=args.device, max_matches=args.matches)
    elif args.mode == "pass":
        run_pass_level_loop(client, device_id=args.device, target_level=args.target_level)


if __name__ == "__main__":
    main()