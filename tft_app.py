import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

import tft_api_tool as core

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

SNIFFER_SCRIPT = os.path.join(APP_DIR, "token_sniffer.py")
UI_CONFIG_FILE = os.path.join(APP_DIR, "ui_config.json")


def find_mitmdump_exe() -> str:
    cands = [
        os.path.join(APP_DIR, "mitmproxy", "mitmdump.exe"),
        os.path.join(APP_DIR, "mitmdump.exe"),
        r"C:\Program Files\mitmproxy\bin\mitmdump.exe",
        r"C:\Program Files (x86)\mitmproxy\bin\mitmdump.exe",
    ]
    for p in cands:
        if os.path.exists(p):
            return p
    return shutil.which("mitmdump") or "mitmdump"


MITMDUMP_EXE = find_mitmdump_exe()

MODE_ONE = "1. Cay 1 tran -> Quay -> Out"
MODE_FARM = "2. Cay N tran -> Dung"
MODE_SPIN = "3. Chi Quay Kho Bau (API)"
MODE_CHECK = "4. Kiem tra Token & Vi (API)"
MODE_PASS = "5. Cay Pass den LV -> Dung"


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class TFTHybridApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("TFT Hybrid Tool (API + Multi-LD)")
        self.root.geometry("980x680")
        self.root.resizable(False, False)

        self.stop_requested = False
        self.login_mode_on = False
        self.pengu_recording = False
        self.banner_confirmed = False
        self.confirmed_banner_label = ""
        self.confirmed_banner_tuple = None
        self.worker_threads = []
        self.device_threads = {}  # device_id -> Thread
        self.mitm_procs = {}  # port -> Popen
        self.mitm_sessions = {}  # port -> session_path
        self.device_port_map = {}  # device_id -> (port, sess_path)
        self.mitm_lock = threading.Lock()
        self.banner_map = {}
        core.register_proxy_ensure_callback(self._ensure_mitm_for_device)

        self._build_ui()
        self._load_ui_config()
        self._check_environment()
        self.on_scan_adb()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        if "--autostart" in sys.argv[1:]:
            self.root.after(1500, self.on_start)

    def _load_ui_config(self):
        if not os.path.exists(UI_CONFIG_FILE):
            return
        try:
            with open(UI_CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if not isinstance(cfg, dict):
                return
            if cfg.get("devices"):
                self.devices_var.set(str(cfg["devices"]))
            if cfg.get("matches"):
                self.matches_var.set(str(cfg["matches"]))
            if cfg.get("pass_level"):
                self.pass_level_var.set(str(cfg["pass_level"]))
            if cfg.get("mode") in (MODE_ONE, MODE_FARM, MODE_PASS, MODE_SPIN, MODE_CHECK):
                self.mode_var.set(cfg["mode"])
            if "auto_login" in cfg:
                self.auto_login_var.set(bool(cfg["auto_login"]))
            if "auto_mitm" in cfg:
                self.auto_mitm_var.set(bool(cfg["auto_mitm"]))
            if cfg.get("accounts_file"):
                self.accounts_file_var.set(str(cfg["accounts_file"]))
            b_lbl = cfg.get("banner_label") or ""
            b_tup = cfg.get("confirmed_banner_tuple")
            if b_lbl:
                vals = list(self.banner_combo.cget("values") or [])
                if b_lbl not in vals:
                    vals.append(b_lbl)
                    self.banner_combo.configure(values=vals)
                self.banner_combo_var.set(b_lbl)
                if isinstance(b_tup, list) and len(b_tup) == 3:
                    self.banner_map[b_lbl] = tuple(b_tup)
                if cfg.get("banner_confirmed"):
                    self.banner_confirmed = True
                    self.confirmed_banner_label = b_lbl
                    self.confirmed_banner_tuple = tuple(b_tup) if isinstance(b_tup, list) and len(b_tup) == 3 else None
                    self.banner_status_var.set(f"Banner đã chốt: {b_lbl}")
                    self.banner_status_lbl.configure(fg="#15803d")
        except Exception:
            pass

    def _save_ui_config(self):
        try:
            data = {
                "devices": self.devices_var.get().strip(),
                "mode": self.mode_var.get(),
                "matches": self.matches_var.get().strip() or "20",
                "pass_level": self.pass_level_var.get().strip() or "43",
                "auto_login": bool(self.auto_login_var.get()),
                "auto_mitm": bool(self.auto_mitm_var.get()),
                "accounts_file": self.accounts_file_var.get().strip() or core.FILE_ACCOUNTS,
                "banner_label": self.confirmed_banner_label or self.banner_combo_var.get(),
                "banner_confirmed": bool(self.banner_confirmed),
                "confirmed_banner_tuple": list(self.confirmed_banner_tuple) if self.confirmed_banner_tuple else None,
            }
            with open(UI_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _check_environment(self):
        if not shutil.which(core.ADB_EXEC) and not os.path.exists(core.ADB_EXEC):
            self.log(core.fmt_log("CẢNH BÁO", "Chưa tìm thấy adb.exe! Đặt adb.exe vào thư mục tool hoặc cài LDPlayer."))
        if not shutil.which(MITMDUMP_EXE) and not os.path.exists(MITMDUMP_EXE):
            self.log(core.fmt_log("CẢNH BÁO", "Chưa tìm thấy mitmdump.exe! Cài mitmproxy hoặc đặt vào thư mục mitmproxy\\ cạnh tool."))
        tess = core.pytesseract.pytesseract.tesseract_cmd
        if not shutil.which(tess) and not os.path.exists(tess):
            self.log(core.fmt_log("CẢNH BÁO", "Chưa tìm thấy tesseract.exe! Cài Tesseract-OCR hoặc đặt vào thư mục tesseract\\ cạnh tool."))

    def _build_ui(self):
        frm = ttk.Frame(self.root, padding=10)
        frm.pack(fill=tk.BOTH, expand=True)

        cfg = ttk.LabelFrame(frm, text="Cấu hình", padding=8)
        cfg.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(cfg, text="Thiết bị ADB (cách nhau dấu phẩy):").grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        self.devices_var = tk.StringVar(value="emulator-5554")
        ttk.Entry(cfg, textvariable=self.devices_var, width=36).grid(row=0, column=1, columnspan=2, sticky=tk.W, padx=4)
        ttk.Button(cfg, text="Quét ADB", command=self.on_scan_adb, width=12).grid(row=0, column=3, sticky=tk.W, padx=4)

        ttk.Label(cfg, text="Số trận (Chế độ 2):").grid(row=0, column=4, sticky=tk.W, padx=8)
        self.matches_var = tk.StringVar(value="20")
        ttk.Entry(cfg, textvariable=self.matches_var, width=8).grid(row=0, column=5, sticky=tk.W, padx=4)

        ttk.Label(cfg, text="Chọn Banner quay:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=4)
        self.banner_combo_var = tk.StringVar(value="Tự động (từ khóa: chibi)")
        self.banner_combo = ttk.Combobox(
            cfg,
            textvariable=self.banner_combo_var,
            state="readonly",
            width=34,
            values=["Tự động (từ khóa: chibi)"],
        )
        self.banner_combo.grid(row=1, column=1, columnspan=2, sticky=tk.W, padx=4)
        self.banner_combo.bind("<<ComboboxSelected>>", self.on_banner_changed)
        ttk.Button(cfg, text="Tải Banner", command=self.on_load_banners, width=12).grid(row=1, column=3, sticky=tk.W, padx=4)
        ttk.Button(cfg, text="Xác nhận Banner", command=self.on_confirm_banner, width=16).grid(row=1, column=4, sticky=tk.W, padx=4)

        self.auto_login_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(cfg, text="Tự đổi acc (Xong CĐ1/CĐ2 -> Đăng xuất/Nhập)", variable=self.auto_login_var).grid(
            row=1, column=5, sticky=tk.W, padx=4
        )

        ttk.Label(cfg, text="Chức năng:").grid(row=2, column=0, sticky=tk.W, padx=4, pady=4)
        self.mode_var = tk.StringVar(value=MODE_ONE)
        mode_cb = ttk.Combobox(
            cfg,
            textvariable=self.mode_var,
            state="readonly",
            width=34,
            values=[MODE_ONE, MODE_FARM, MODE_PASS, MODE_SPIN, MODE_CHECK],
        )
        mode_cb.grid(row=2, column=1, columnspan=2, sticky=tk.W, padx=4)

        self.auto_mitm_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(cfg, text="Tự bật mitmdump (8080+)", variable=self.auto_mitm_var).grid(
            row=2, column=3, sticky=tk.W, padx=4
        )
        ttk.Label(cfg, text="LV Pass (CĐ 5):").grid(row=2, column=4, sticky=tk.W, padx=8)
        self.pass_level_var = tk.StringVar(value="43")
        ttk.Entry(cfg, textvariable=self.pass_level_var, width=8).grid(row=2, column=5, sticky=tk.W, padx=4)

        ttk.Label(cfg, text="File danh sách acc:").grid(row=3, column=0, sticky=tk.W, padx=4, pady=4)
        self.accounts_file_var = tk.StringVar(value=core.FILE_ACCOUNTS)
        ttk.Entry(cfg, textvariable=self.accounts_file_var, width=36).grid(row=3, column=1, columnspan=2, sticky=tk.W, padx=4)
        ttk.Button(cfg, text="Chọn file...", command=self.on_browse_accounts_file, width=12).grid(row=3, column=3, sticky=tk.W, padx=4)
        ttk.Button(cfg, text="Mở file acc", command=self.on_open_accounts_file, width=16).grid(row=3, column=4, sticky=tk.W, padx=4)
        ttk.Label(cfg, text="Lưu: acc_mode1_hoan_thanh / acc_hoan_thanh_20.txt", foreground="#4b5563").grid(row=3, column=5, sticky=tk.W, padx=4)

        self.banner_status_var = tk.StringVar(value="Banner: CHƯA XÁC NHẬN")
        self.banner_status_lbl = tk.Label(cfg, textvariable=self.banner_status_var, fg="#b45309", anchor="w")
        self.banner_status_lbl.grid(row=4, column=0, columnspan=4, sticky=tk.W, padx=4, pady=(2, 0))

        self.pengu_status_var = tk.StringVar(value="")
        self.pengu_status_lbl = tk.Label(cfg, textvariable=self.pengu_status_var, fg="#1d4ed8", anchor="w")
        self.pengu_status_lbl.grid(row=4, column=4, columnspan=2, sticky=tk.W, padx=4, pady=(2, 0))
        self._refresh_pengu_status()

        btns = ttk.Frame(frm)
        btns.pack(fill=tk.X, pady=(0, 6))
        self.start_btn = ttk.Button(btns, text="Bắt đầu", command=self.on_start, width=13)
        self.start_btn.pack(side=tk.LEFT, padx=(0, 6))
        self.stop_btn = ttk.Button(btns, text="Dừng", command=self.on_stop, width=11, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 6))
        self.rescan_btn = ttk.Button(btns, text="Quét Tri Ân & Chạy", command=self.on_rescan_and_run, width=19)
        self.rescan_btn.pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btns, text="Xóa Log", command=self.on_clear_log, width=10).pack(side=tk.LEFT, padx=(0, 6))
        self.login_mode_btn = ttk.Button(
            btns,
            text="Chế độ Đăng nhập: TẮT",
            command=self.on_toggle_login_mode,
            width=28,
        )
        self.login_mode_btn.pack(side=tk.LEFT)

        btns2 = ttk.Frame(frm)
        btns2.pack(fill=tk.X, pady=(0, 8))
        self.pengu_rec_btn = ttk.Button(
            btns2,
            text="Ghi mẫu Bỏ qua Pengu",
            command=self.on_toggle_pengu_record,
            width=24,
        )
        self.pengu_rec_btn.pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            btns2,
            text="Bỏ qua Pengu (API)",
            command=self.on_replay_pengu_all,
            width=20,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            btns2,
            text="Chụp & Cắt ảnh (LD)",
            command=self.on_capture_and_crop,
            width=21,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            btns2,
            text="Đăng nhập ngay",
            command=self.on_login_now,
            width=16,
        ).pack(side=tk.LEFT, padx=(0, 6))
        self.notify_rare_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            btns2,
            text="TB nổ hũ (Tím/Hàng hiệu)",
            variable=self.notify_rare_var,
            command=self._on_toggle_notify,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            btns2,
            text="Cài đặt Tele/TB",
            command=self.on_open_notify_settings,
            width=15,
        ).pack(side=tk.LEFT)

        self.log_box = scrolledtext.ScrolledText(frm, height=24, state=tk.DISABLED, font=("Consolas", 9))
        self.log_box.pack(fill=tk.BOTH, expand=True)

    def log(self, msg: str):
        try:
            log_path = os.path.join(APP_DIR, "tool_log.txt")
            with core.FILE_LOCK:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(msg + "\n")
        except Exception:
            pass

        def _append():
            self.log_box.configure(state=tk.NORMAL)
            self.log_box.insert(tk.END, msg + "\n")
            self.log_box.see(tk.END)
            self.log_box.configure(state=tk.DISABLED)

        self.root.after(0, _append)

    def on_clear_log(self):
        self.log_box.configure(state=tk.NORMAL)
        self.log_box.delete("1.0", tk.END)
        self.log_box.configure(state=tk.DISABLED)

    def on_browse_accounts_file(self):
        path = filedialog.askopenfilename(
            title="Chọn file danh sách tài khoản",
            initialdir=APP_DIR,
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            self.accounts_file_var.set(path)
            self.log(core.fmt_log("ACC", f"Đã chọn file danh sách acc: {path}"))

    def on_open_accounts_file(self):
        path = self.accounts_file_var.get().strip() or core.FILE_ACCOUNTS
        if not os.path.exists(path):
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("# Dinh dang: tai_khoan|mat_khau|ngay_gio|Thành công  (hoac tai_khoan|mat_khau)\n")
            except Exception as e:
                self.log(core.fmt_log("ACC", f"Không tạo được file {path}: {e}"))
                return
        try:
            os.startfile(path)
        except Exception as e:
            self.log(core.fmt_log("ACC", f"Không mở được file {path}: {e}"))

    def on_scan_adb(self):
        devs = core.list_adb_devices()
        if devs:
            self.devices_var.set(", ".join(devs))
            self.log(core.fmt_log("ADB", f"Tìm thấy {len(devs)} giả lập: {', '.join(devs)}"))
            self._ensure_mitm_for_current_devices()
        else:
            self.log(core.fmt_log("ADB", "Chưa thấy giả lập nào đang chạy."))

    def _refresh_pengu_status(self):
        steps = core.load_pengu_template()
        if steps:
            self.pengu_status_var.set(f"Mẫu Pengu: Đã lưu ({len(steps)} API)")
            self.pengu_status_lbl.configure(fg="#15803d")
        else:
            self.pengu_status_var.set("Mẫu Pengu: Chưa ghi")
            self.pengu_status_lbl.configure(fg="#6b7280")

    def on_banner_changed(self, _event=None):
        self.banner_confirmed = False
        self.confirmed_banner_label = ""
        self.confirmed_banner_tuple = None
        sel = self.banner_combo_var.get()
        self.banner_status_var.set(f"Banner: CHƯA XÁC NHẬN ({sel}) -> bấm 'Xác nhận Banner'")
        self.banner_status_lbl.configure(fg="#b45309")

    def on_confirm_banner(self):
        sel = self.banner_combo_var.get()
        self.confirmed_banner_label = sel
        self.confirmed_banner_tuple = self.banner_map.get(sel)
        self.banner_confirmed = True
        self.banner_status_var.set(f"Banner đã chốt: {sel}")
        self.banner_status_lbl.configure(fg="#15803d")
        self._save_ui_config()
        self.log(core.fmt_log("KHO BÁU", f"Đã XÁC NHẬN banner quay: {sel}"))

    def on_toggle_pengu_record(self):
        if not self.pengu_recording:
            self._ensure_mitm_for_current_devices()
            core.start_pengu_recording()
            self.pengu_recording = True
            self.pengu_rec_btn.configure(text="Dừng ghi mẫu Pengu")
            self.pengu_status_var.set("Mẫu Pengu: ĐANG GHI...")
            self.pengu_status_lbl.configure(fg="#dc2626")
            self.log(
                core.fmt_log(
                    "PENGU API",
                    "ĐANG GHI MẪU -> bấm nút 'BỎ QUA' Hành trình Pengu trên 1 giả lập mẫu, sau đó bấm 'Dừng ghi mẫu Pengu'!",
                )
            )
        else:
            self.pengu_recording = False
            self.pengu_rec_btn.configure(text="Ghi mẫu Bỏ qua Pengu")
            items = core.stop_pengu_recording()
            self._refresh_pengu_status()
            if items:
                self.log(core.fmt_log("PENGU API", f"Đã lưu mẫu Bỏ qua Pengu ({len(items)} API) vào pengu_skip_template.json:"))
                for idx, it in enumerate(items, 1):
                    self.log(core.fmt_log("PENGU API", f"  {idx}. {it['method']} [{it['host_type']}] {it['path'].split('?')[0]}"))
            else:
                self.log(
                    core.fmt_log(
                        "PENGU API",
                        "Chưa bắt được API nào. Kiểm tra mitmdump + Proxy đang bật và đã bấm 'BỎ QUA' trên giả lập mẫu.",
                    )
                )

    def on_replay_pengu_all(self):
        if not core.has_pengu_template():
            messagebox.showwarning(
                "Chưa có mẫu Pengu",
                "Chưa có mẫu API Bỏ qua Pengu.\nHãy bấm 'Ghi mẫu Bỏ qua Pengu', bấm 'BỎ QUA' trên 1 acc mẫu rồi bấm 'Dừng ghi mẫu Pengu' trước!",
            )
            return

        def _run():
            devices = [d.strip() for d in self.devices_var.get().split(",") if d.strip()]
            if not devices:
                devices = ["emulator-5554"]
            for dev in devices:
                sess_path = os.path.join(APP_DIR, "sessions", f"session_{dev}.json")
                if not os.path.exists(sess_path):
                    sess_path = core.SESSION_FILE
                if not os.path.exists(sess_path):
                    self.log(core.fmt_log(dev, "Chưa có session token -> bỏ qua replay Pengu."))
                    continue
                try:
                    sess = core.load_session_file(sess_path)
                    client = core.TFTApiClient(sess, session_file=sess_path)
                    ok = client.replay_skip_pengu(log_fn=self.log, force=True)
                    if ok:
                        self.log(core.fmt_log(dev, "Đã gửi API Bỏ qua Hành trình Pengu thành công!"))
                    else:
                        self.log(core.fmt_log(dev, "Gửi API Bỏ qua Pengu chưa thành công (kiểm tra token còn hạn)."))
                except Exception as e:
                    self.log(core.fmt_log(dev, f"Lỗi replay Pengu: {e}"))

        threading.Thread(target=_run, daemon=True).start()

    def _on_toggle_notify(self):
        core.NOTIFY_ENABLED = bool(self.notify_rare_var.get())
        st = "BẬT" if core.NOTIFY_ENABLED else "TẮT"
        self.log(core.fmt_log("THÔNG BÁO", f"Thông báo trúng Linh thú tím / Hàng hiệu (bỏ qua Huy chương): {st}"))

    def on_open_notify_settings(self):
        cfg = core.load_notify_config()
        win = tk.Toplevel(self.root)
        win.title("Cài đặt Thông báo (Telegram / Email)")
        win.resizable(False, False)

        f = ttk.Frame(win, padding=10)
        f.pack(fill=tk.BOTH, expand=True)

        en_tg = tk.BooleanVar(value=bool(cfg.get("enable_telegram", True)))
        tg_tok = tk.StringVar(value=cfg.get("telegram_bot_token", ""))
        tg_cid = tk.StringVar(value=str(cfg.get("telegram_chat_id", "")))
        en_em = tk.BooleanVar(value=bool(cfg.get("enable_email", False)))
        s_em = tk.StringVar(value=cfg.get("sender_email", ""))
        s_pw = tk.StringVar(value=cfg.get("sender_pass", ""))
        r_em = tk.StringVar(value=cfg.get("receiver_email", ""))
        hook = tk.StringVar(value=cfg.get("webhook_url", ""))

        ttk.Checkbutton(f, text="Bật gửi Telegram", variable=en_tg).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 4))
        ttk.Label(f, text="Telegram Bot Token (@BotFather):").grid(row=1, column=0, sticky=tk.W, pady=3)
        ttk.Entry(f, textvariable=tg_tok, width=44).grid(row=1, column=1, padx=6, pady=3)
        ttk.Label(f, text="Telegram Chat ID (@userinfobot):").grid(row=2, column=0, sticky=tk.W, pady=3)
        ttk.Entry(f, textvariable=tg_cid, width=44).grid(row=2, column=1, padx=6, pady=3)

        ttk.Separator(f, orient=tk.HORIZONTAL).grid(row=3, column=0, columnspan=2, sticky="ew", pady=8)
        ttk.Checkbutton(f, text="Bật gửi Gmail", variable=en_em).grid(row=4, column=0, columnspan=2, sticky=tk.W, pady=(0, 4))
        ttk.Label(f, text="Gmail gửi:").grid(row=5, column=0, sticky=tk.W, pady=3)
        ttk.Entry(f, textvariable=s_em, width=44).grid(row=5, column=1, padx=6, pady=3)
        ttk.Label(f, text="App Password Gmail:").grid(row=6, column=0, sticky=tk.W, pady=3)
        ttk.Entry(f, textvariable=s_pw, width=44, show="*").grid(row=6, column=1, padx=6, pady=3)
        ttk.Label(f, text="Gmail nhận:").grid(row=7, column=0, sticky=tk.W, pady=3)
        ttk.Entry(f, textvariable=r_em, width=44).grid(row=7, column=1, padx=6, pady=3)
        ttk.Label(f, text="Webhook URL (tùy chọn):").grid(row=8, column=0, sticky=tk.W, pady=3)
        ttk.Entry(f, textvariable=hook, width=44).grid(row=8, column=1, padx=6, pady=3)

        def _collect():
            return {
                "enable_telegram": bool(en_tg.get()),
                "telegram_bot_token": tg_tok.get().strip(),
                "telegram_chat_id": tg_cid.get().strip(),
                "enable_email": bool(en_em.get()),
                "sender_email": s_em.get().strip(),
                "sender_pass": s_pw.get().strip(),
                "receiver_email": r_em.get().strip(),
                "webhook_url": hook.get().strip(),
            }

        def _save():
            core.save_notify_config(_collect())
            self.log(core.fmt_log("THÔNG BÁO", "Đã lưu cấu hình Telegram / Email vào notify_config.json!"))
            win.destroy()

        def _test():
            core.save_notify_config(_collect())
            core.send_rare_notification(
                "test_acc",
                "test_pass",
                "00000000-test",
                "TEST Banner",
                ["Chibi Test (Hàng Hiệu)"],
                log_fn=self.log,
            )

        bf = ttk.Frame(f)
        bf.grid(row=9, column=0, columnspan=2, pady=(10, 0))
        ttk.Button(bf, text="Lưu cấu hình", command=_save, width=16).pack(side=tk.LEFT, padx=4)
        ttk.Button(bf, text="Gửi Test Tele/TB", command=_test, width=18).pack(side=tk.LEFT, padx=4)
        ttk.Button(bf, text="Đóng", command=win.destroy, width=10).pack(side=tk.LEFT, padx=4)

    def on_login_now(self):
        devices = [d.strip() for d in self.devices_var.get().split(",") if d.strip()]
        if not devices:
            self.log(core.fmt_log("LOGIN", "Chưa có thiết bị ADB."))
            return
        acc_file = self.accounts_file_var.get().strip() or core.FILE_ACCOUNTS
        self.stop_requested = False

        for dev in devices:
            cur_t = self.device_threads.get(dev)
            if cur_t and cur_t.is_alive():
                self.log(core.fmt_log(dev, "Đang có luồng chạy trên máy này -> bỏ qua Đăng nhập ngay để tránh gõ chồng 2 acc!"))
                continue

            def _do_one(d=dev):
                res = core.auto_fill_login_if_needed(
                    d,
                    accounts_file=acc_file,
                    done_file=core.FILE_DONE_20,
                    stop_flag=lambda: self.stop_requested,
                    log_fn=self.log,
                )
                if not res:
                    self.log(core.fmt_log(d, "Không thấy nút Đăng nhập (hoặc đã vào sảnh / hết acc)."))

            t = threading.Thread(target=_do_one, daemon=True)
            self.device_threads[dev] = t
            self.worker_threads.append(t)
            t.start()

    def on_capture_and_crop(self):
        devices = [d.strip() for d in self.devices_var.get().split(",") if d.strip()]
        if not devices:
            self.log(core.fmt_log("CHỤP ẢNH", "Chưa có thiết bị ADB."))
            return
        dev = devices[0]

        def _grab():
            sc = core.adb_screencap(dev)
            if sc is None:
                self.log(core.fmt_log("CHỤP ẢNH", f"Không chụp được màn hình từ {dev}."))
                return
            full_path = os.path.join(APP_DIR, "anh_goc_full.png")
            core.cv2.imwrite(full_path, sc)
            self.log(core.fmt_log("CHỤP ẢNH", f"Đã chụp {dev} ({sc.shape[1]}x{sc.shape[0]}) -> anh_goc_full.png"))
            self.root.after(0, lambda: self._open_crop_window(dev, sc, full_path))

        threading.Thread(target=_grab, daemon=True).start()

    def _open_crop_window(self, device_id: str, screen_bgr, full_path: str):
        win = tk.Toplevel(self.root)
        win.title(f"Cắt ảnh mẫu - {device_id} (kéo chuột khoanh vùng -> Lưu)")
        win.resizable(False, False)

        state = {"img": screen_bgr, "scale": 1.0, "rect": None, "start": None, "box": None, "photo": None}

        top = ttk.Frame(win, padding=6)
        top.pack(fill=tk.X)
        ttk.Label(top, text="Tên file lưu vào img_data/:").pack(side=tk.LEFT, padx=(0, 4))
        name_var = tk.StringVar(value="mau_moi.png")
        ttk.Entry(top, textvariable=name_var, width=26).pack(side=tk.LEFT, padx=(0, 6))
        coord_var = tk.StringVar(value="Kéo chuột trên ảnh để khoanh vùng cần cắt")

        canvas = tk.Canvas(win, width=960, height=540, cursor="cross", bg="#111")
        canvas.pack(padx=6, pady=(0, 4))

        def _render(img_bgr):
            h, w = img_bgr.shape[:2]
            sc_ratio = min(960.0 / w, 540.0 / h)
            nw, nh = max(1, int(w * sc_ratio)), max(1, int(h * sc_ratio))
            resized = core.cv2.resize(img_bgr, (nw, nh), interpolation=core.cv2.INTER_AREA)
            ok, buf = core.cv2.imencode(".png", resized)
            if not ok:
                return
            b64 = base64.b64encode(buf.tobytes()).decode("ascii")
            photo = tk.PhotoImage(data=b64)
            state["img"] = img_bgr
            state["scale"] = sc_ratio
            state["photo"] = photo
            state["box"] = None
            canvas.configure(width=nw, height=nh)
            canvas.delete("all")
            canvas.create_image(0, 0, anchor=tk.NW, image=photo)

        def _on_down(ev):
            state["start"] = (ev.x, ev.y)
            if state["rect"]:
                canvas.delete(state["rect"])
            state["rect"] = canvas.create_rectangle(ev.x, ev.y, ev.x, ev.y, outline="#ef4444", width=2)

        def _on_drag(ev):
            if not state["start"] or not state["rect"]:
                return
            x0, y0 = state["start"]
            canvas.coords(state["rect"], x0, y0, ev.x, ev.y)
            sc_r = state["scale"]
            ox1, oy1 = int(min(x0, ev.x) / sc_r), int(min(y0, ev.y) / sc_r)
            ox2, oy2 = int(max(x0, ev.x) / sc_r), int(max(y0, ev.y) / sc_r)
            coord_var.set(f"Vùng chọn gốc: ({ox1}, {oy1}) -> ({ox2}, {oy2}) | {ox2 - ox1}x{oy2 - oy1}px")

        def _on_up(ev):
            if not state["start"]:
                return
            x0, y0 = state["start"]
            sc_r = state["scale"]
            h, w = state["img"].shape[:2]
            ox1 = max(0, min(w, int(min(x0, ev.x) / sc_r)))
            oy1 = max(0, min(h, int(min(y0, ev.y) / sc_r)))
            ox2 = max(0, min(w, int(max(x0, ev.x) / sc_r)))
            oy2 = max(0, min(h, int(max(y0, ev.y) / sc_r)))
            if ox2 - ox1 >= 4 and oy2 - oy1 >= 4:
                state["box"] = (ox1, oy1, ox2, oy2)
                coord_var.set(f"Đã chọn: ({ox1}, {oy1}) -> ({ox2}, {oy2}) | {ox2 - ox1}x{oy2 - oy1}px")

        def _save_crop():
            if not state["box"]:
                messagebox.showwarning("Chưa khoanh vùng", "Hãy kéo chuột khoanh vùng cần cắt trước!", parent=win)
                return
            fname = name_var.get().strip()
            if not fname:
                messagebox.showwarning("Thiếu tên file", "Nhập tên file (VD: nut_login_main.png)!", parent=win)
                return
            if not fname.lower().endswith(".png"):
                fname += ".png"
            x1, y1, x2, y2 = state["box"]
            crop = state["img"][y1:y2, x1:x2]
            os.makedirs(core.IMG_PATH, exist_ok=True)
            out_path = os.path.join(core.IMG_PATH, fname)
            core.cv2.imwrite(out_path, crop)
            self.log(core.fmt_log("CẮT ẢNH", f"Đã lưu mẫu: img_data/{fname} ({x2 - x1}x{y2 - y1}px)"))
            coord_var.set(f"ĐÃ LƯU: img_data/{fname} ({x2 - x1}x{y2 - y1}px)")

        def _recapture():
            sc_new = core.adb_screencap(device_id)
            if sc_new is not None:
                core.cv2.imwrite(full_path, sc_new)
                _render(sc_new)
                coord_var.set("Đã chụp ảnh mới -> kéo chuột khoanh vùng!")

        ttk.Button(top, text="Lưu vào img_data", command=_save_crop, width=16).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top, text="Chụp lại", command=_recapture, width=10).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top, text="Mở ảnh gốc", command=lambda: os.startfile(full_path), width=12).pack(side=tk.LEFT)
        ttk.Label(win, textvariable=coord_var, foreground="#1d4ed8").pack(anchor=tk.W, padx=8, pady=(0, 6))

        canvas.bind("<ButtonPress-1>", _on_down)
        canvas.bind("<B1-Motion>", _on_drag)
        canvas.bind("<ButtonRelease-1>", _on_up)
        _render(screen_bgr)

    def on_load_banners(self):
        def _load():
            try:
                devices = [d.strip() for d in self.devices_var.get().split(",") if d.strip()]
                sess_path = os.path.join(APP_DIR, "sessions", f"session_{devices[0]}.json") if devices else core.SESSION_FILE
                if not os.path.exists(sess_path):
                    sess_path = core.SESSION_FILE
                sess = core.load_session_file(sess_path)
                client = core.TFTApiClient(sess)
                banners = client.list_treasure_banners()
                self.banner_map = {}
                names = ["Tự động (từ khóa: chibi)"]
                for b in banners:
                    label = b[2]
                    self.banner_map[label] = b
                    names.append(label)
                self.root.after(0, lambda: self.banner_combo.configure(values=names))
                self.root.after(0, self.on_banner_changed)
                self.log(core.fmt_log("KHO BÁU", f"Đã tải {len(banners)} banner đang mở -> hãy chọn banner và bấm 'Xác nhận Banner'."))
            except Exception as e:
                self.log(core.fmt_log("KHO BÁU", f"Lỗi tải banner: {e}"))

        threading.Thread(target=_load, daemon=True).start()

    def _is_port_open(self, port: int) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.4):
                return True
        except Exception:
            return False

    def _ensure_mitm_for_current_devices(self) -> dict[str, tuple[int, str]]:
        devices = [d.strip() for d in self.devices_var.get().split(",") if d.strip()]
        if not devices:
            devices = ["emulator-5554"]
        return self._start_mitm_for_devices(devices)

    def on_toggle_login_mode(self):
        devices = [d.strip() for d in self.devices_var.get().split(",") if d.strip()]
        if not devices:
            self.log(core.fmt_log("ĐĂNG NHẬP", "Chưa có thiết bị ADB."))
            return

        if not self.login_mode_on:
            self.login_mode_on = True
            self.login_mode_btn.configure(text="Chế độ Đăng nhập: BẬT (Tắt Proxy)")
            for dev in devices:
                subprocess.run(
                    [core.ADB_EXEC, "-s", dev, "shell", "settings", "put", "global", "http_proxy", ":0"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=core.NO_WINDOW,
                    timeout=5,
                )
            self.log(core.fmt_log("ĐĂNG NHẬP", f"Đã TẮT Proxy tạm trên {', '.join(devices)} -> anh đăng nhập bình thường. Vào tới sảnh thì bấm tắt nút này (hoặc bấm Bắt đầu)."))
        else:
            self.login_mode_on = False
            self.login_mode_btn.configure(text="Chế độ Đăng nhập: TẮT")
            self._start_mitm_for_devices(devices)
            self.log(core.fmt_log("ĐĂNG NHẬP", "Đã BẬT LẠI Proxy + Cert + mitmdump để lấy token."))

    def _spawn_mitm_port(self, dev: str, port: int, sess_path: str, force_restart: bool = False) -> bool:
        if not (self.auto_mitm_var.get() and os.path.exists(SNIFFER_SCRIPT)):
            return self._is_port_open(port)
        exe = MITMDUMP_EXE
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        with self.mitm_lock:
            existing = self.mitm_procs.get(port)
            if not force_restart and existing and existing.poll() is None and self.mitm_sessions.get(port) == sess_path and self._is_port_open(port):
                return True
            if existing and existing.poll() is None:
                try:
                    existing.terminate()
                    existing.wait(timeout=3)
                except Exception:
                    try:
                        existing.kill()
                    except Exception:
                        pass
                self.mitm_procs.pop(port, None)
                time.sleep(0.4)
            elif not force_restart and self._is_port_open(port):
                self.log(core.fmt_log("MITM", f"Cổng {port} đang mở sẵn -> dùng chung cho {dev}"))
                return True

            env = os.environ.copy()
            env["TFT_SESSION_FILE"] = sess_path
            try:
                proc = subprocess.Popen(
                    [
                        exe,
                        "-q",
                        "-p",
                        str(port),
                        "--allow-hosts",
                        r"(lol|pp)\.sgp\.pvp\.net",
                        "-s",
                        SNIFFER_SCRIPT,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=env,
                    creationflags=creationflags,
                )
                self.mitm_procs[port] = proc
                self.mitm_sessions[port] = sess_path
                for _ in range(12):
                    if self._is_port_open(port):
                        break
                    if proc.poll() is not None:
                        break
                    time.sleep(0.25)
                if self._is_port_open(port):
                    self.log(core.fmt_log("MITM", f"Đã bật port {port} -> {dev} ({os.path.basename(sess_path)})"))
                    return True
                self.log(core.fmt_log("MITM", f"Cảnh báo: port {port} cho {dev} chưa lắng nghe sau khi bật!"))
                return False
            except Exception as e:
                self.log(core.fmt_log("MITM", f"Lỗi mở port {port}: {e}"))
                return False

    def _ensure_mitm_for_device(self, device_id: str, force_restart: bool = False) -> bool:
        info = self.device_port_map.get(device_id)
        if not info:
            return False
        port, sess_path = info
        return self._spawn_mitm_port(device_id, port, sess_path, force_restart=force_restart)

    def _start_mitm_for_devices(self, devices: list[str]) -> dict[str, tuple[int, str]]:
        mapping = {}
        lan_ip = get_lan_ip()

        for idx, dev in enumerate(devices):
            port = 8080 + idx
            sess_path = os.path.join(APP_DIR, "sessions", f"session_{dev}.json")
            core.clear_proxy_direct_cooldown(dev)
            proxy_addr = f"{lan_ip}:{port}"
            core.register_device_proxy(dev, proxy_addr)
            mapping[dev] = (port, sess_path)
            self.device_port_map[dev] = (port, sess_path)

            mitm_ok = True
            if self.auto_mitm_var.get() and os.path.exists(SNIFFER_SCRIPT):
                existing = self.mitm_procs.get(port)
                if (existing is None or existing.poll() is not None) and self._is_port_open(port):
                    if port == 8080 and os.path.exists(core.SESSION_FILE):
                        mapping[dev] = (port, core.SESSION_FILE)
                        self.device_port_map[dev] = (port, core.SESSION_FILE)
                    self.log(core.fmt_log("MITM", f"Cổng {port} đang mở sẵn -> dùng chung cho {dev}"))
                else:
                    mitm_ok = self._spawn_mitm_port(dev, port, sess_path, force_restart=False)

            core.ensure_system_ca_cert(dev, log_fn=self.log)
            core.set_device_proxy(dev, proxy_addr if mitm_ok else ":0")
        return mapping

    def _stop_all_mitm(self):
        for p in self.mitm_procs.values():
            if p.poll() is None:
                p.terminate()
        self.mitm_procs.clear()

    def on_start(self):
        if any(t.is_alive() for t in self.worker_threads):
            return
        devices = [d.strip() for d in self.devices_var.get().split(",") if d.strip()]
        if not devices:
            self.log(core.fmt_log("CẢNH BÁO", "Nhập ít nhất 1 thiết bị ADB."))
            return

        mode = self.mode_var.get()
        if mode in (MODE_SPIN, MODE_ONE) and not self.banner_confirmed:
            self.log(core.fmt_log("CẢNH BÁO", "Chưa xác nhận Banner quay! Hãy chọn Banner và bấm 'Xác nhận Banner' trước."))
            messagebox.showwarning(
                "Chưa xác nhận Banner",
                "Hãy chọn đúng Banner muốn quay và bấm nút 'Xác nhận Banner' trước khi Bắt đầu!",
            )
            return

        self._save_ui_config()
        self.stop_requested = False
        if self.login_mode_on:
            self.login_mode_on = False
            self.login_mode_btn.configure(text="Chế độ Đăng nhập: TẮT")
        self.start_btn.configure(state=tk.DISABLED)
        self.stop_btn.configure(state=tk.NORMAL)
        dev_map = self._start_mitm_for_devices(devices)

        self.worker_threads = []
        self.device_threads = {}
        mode = self.mode_var.get()
        if mode == MODE_SPIN:
            t = threading.Thread(target=self._run_worker, args=(devices[0], dev_map[devices[0]][1]), daemon=True)
            self.worker_threads.append(t)
            self.device_threads[devices[0]] = t
            t.start()
        else:
            for dev in devices:
                t = threading.Thread(target=self._run_worker, args=(dev, dev_map[dev][1]), daemon=True)
                self.worker_threads.append(t)
                self.device_threads[dev] = t
                t.start()

    def on_rescan_and_run(self):
        """Sau khi đổi acc mới: quét lại tiến độ Nhiệm Vụ Tri Ân trên các giả lập đang rảnh; nếu != mục tiêu (20) thì tự chạy tiếp."""
        devices = [d.strip() for d in self.devices_var.get().split(",") if d.strip()]
        if not devices:
            devs = core.list_adb_devices()
            if devs:
                self.devices_var.set(", ".join(devs))
                devices = devs
            else:
                self.log(core.fmt_log("CẢNH BÁO", "Chưa thấy thiết bị ADB để quét lại."))
                return

        self._save_ui_config()
        self.stop_requested = False
        if self.login_mode_on:
            self.login_mode_on = False
            self.login_mode_btn.configure(text="Chế độ Đăng nhập: TẮT")
        self.start_btn.configure(state=tk.DISABLED)
        self.stop_btn.configure(state=tk.NORMAL)
        dev_map = self._start_mitm_for_devices(devices)

        started_any = False
        for dev in devices:
            cur_t = self.device_threads.get(dev)
            if cur_t and cur_t.is_alive():
                self.log(core.fmt_log(dev, "Đang có luồng chạy sẵn -> giữ nguyên, chỉ quét các máy đã dừng/đổi acc."))
                continue
            t = threading.Thread(target=self._run_rescan_worker, args=(dev, dev_map[dev][1]), daemon=True)
            self.worker_threads.append(t)
            self.device_threads[dev] = t
            t.start()
            started_any = True

        if not started_any and not any(t.is_alive() for t in self.worker_threads):
            self.start_btn.configure(state=tk.NORMAL)
            self.stop_btn.configure(state=tk.DISABLED)

    def _run_rescan_worker(self, device_id: str, session_path: str):
        try:
            acc_file = self.accounts_file_var.get().strip() or core.FILE_ACCOUNTS
            logged_acc = core.auto_fill_login_if_needed(
                device_id,
                accounts_file=acc_file,
                done_file=core.FILE_DONE_20,
                stop_flag=lambda: self.stop_requested,
                log_fn=self.log,
            )
            target = int(self.matches_var.get().strip() or "20")
            client, p20 = core.refresh_account_session_and_progress(
                device_id,
                session_path,
                stop_flag=lambda: self.stop_requested,
                log_fn=self.log,
            )
            if self.stop_requested:
                return
            if p20 is not None:
                cur, goal = p20
                if cur != target and cur < target:
                    self.log(
                        core.fmt_log(
                            device_id,
                            f"[QUÉT LẠI] Acc {client.display_account()} đang có {cur}/{goal} trận Tri Ân (khác {target}) -> tự động chạy tiếp {target - cur} trận!",
                        )
                    )
                    core.run_farm_loop(
                        client,
                        device_id=device_id,
                        max_matches=target,
                        auto_switch_acc=self.auto_login_var.get(),
                        accounts_file=acc_file,
                        done_file=core.FILE_DONE_20,
                        current_account=logged_acc,
                        stop_flag=lambda: self.stop_requested,
                        log_fn=self.log,
                    )
                else:
                    self.log(
                        core.fmt_log(
                            device_id,
                            f"[QUÉT LẠI] Acc {client.display_account()} đã đạt {cur}/{goal} trận Tri Ân -> đủ mục tiêu {target}, không chạy thêm.",
                        )
                    )
            else:
                self.log(
                    core.fmt_log(
                        device_id,
                        f"[QUÉT LẠI] Chưa đọc được Tri Ân từ API -> tự chạy Chế độ 2 ({target} trận).",
                    )
                )
                core.run_farm_loop(
                    client,
                    device_id=device_id,
                    max_matches=target,
                    auto_switch_acc=self.auto_login_var.get(),
                    accounts_file=acc_file,
                    done_file=core.FILE_DONE_20,
                    current_account=logged_acc,
                    stop_flag=lambda: self.stop_requested,
                    log_fn=self.log,
                )
        except Exception as e:
            self.log(core.fmt_log(device_id, f"LỖI QUÉT LẠI: {e}"))
        finally:
            if not any(t.is_alive() for t in self.worker_threads if t is not threading.current_thread()):
                self.root.after(0, lambda: self.start_btn.configure(state=tk.NORMAL))
                self.root.after(0, lambda: self.stop_btn.configure(state=tk.DISABLED))

    def on_stop(self):
        self.stop_requested = True
        self.log(core.fmt_log("APP", "Đang yêu cầu dừng tất cả luồng..."))

    def _run_worker(self, device_id: str, session_path: str):
        try:
            mode = self.mode_var.get()
            acc_file = self.accounts_file_var.get().strip() or core.FILE_ACCOUNTS
            done_file = core.FILE_DONE_1 if mode == MODE_ONE else core.FILE_DONE_20
            logged_acc = core.auto_fill_login_if_needed(
                device_id,
                accounts_file=acc_file,
                done_file=done_file,
                stop_flag=lambda: self.stop_requested,
                log_fn=self.log,
            )
            need_api_now = mode in (MODE_CHECK, MODE_SPIN)
            session_data = core.wait_for_session_file(
                session_path,
                device_id=device_id,
                stop_flag=lambda: self.stop_requested,
                log_fn=self.log,
                timeout=60 if need_api_now else 30,
                raise_on_timeout=need_api_now,
            )
            if not session_data:
                self.log(
                    core.fmt_log(
                        device_id,
                        "Chưa bắt được token API -> vẫn vào 1 trận bình thường (bấm CHẤP NHẬN!), hết trận sẽ quét lại token!",
                    )
                )
                session_data = {}
            client = core.TFTApiClient(session_data, session_file=session_path)
            sel_banner = self.confirmed_banner_label if self.banner_confirmed else self.banner_combo_var.get()
            explicit_banner = self.confirmed_banner_tuple if self.banner_confirmed else self.banner_map.get(sel_banner)

            if mode in (MODE_CHECK, MODE_SPIN):
                if not client.ensure_fresh_token(device_id=device_id, stop_flag=lambda: self.stop_requested, log_fn=self.log):
                    self.log(core.fmt_log(device_id, "Chưa có token hợp lệ. Hãy chạm 1 nút ở sảnh LDPlayer."))
                    return

            if mode == MODE_CHECK:
                tokens = client.get_treasure_tokens()
                _, _, bname = explicit_banner or client.find_treasure_banner("chibi")
                in_game = client.is_in_active_game()
                p20 = core.read_play20_progress_auto(client, device_id=device_id, trigger_ui_if_missing=True, log_fn=self.log)
                tri_an = f"{p20[0]}/{p20[1]}" if p20 is not None else "N/A"
                bp = client.get_battlepass_progress()
                pass_txt = f"LV{bp['level']} ({bp['points']} XP)" if bp else "N/A"
                self.log(
                    core.fmt_log(
                        device_id,
                        f"Acc={client.display_account()} | Token={tokens} | TriAn={tri_an} | Pass={pass_txt} | InGame={in_game} | Banner={bname}",
                    )
                )
            elif mode == MODE_SPIN:
                real_acc = core.resolve_real_account(client, accounts_file=acc_file)
                core.run_spin_flow(
                    client,
                    explicit_banner=explicit_banner,
                    account_info=real_acc if real_acc[0] else None,
                    log_fn=self.log,
                )
            elif mode == MODE_ONE:
                core.run_single_match_spin_out(
                    client,
                    device_id=device_id,
                    explicit_banner=explicit_banner,
                    auto_switch_acc=self.auto_login_var.get(),
                    accounts_file=acc_file,
                    done_file=core.FILE_DONE_1,
                    current_account=logged_acc,
                    stop_flag=lambda: self.stop_requested,
                    log_fn=self.log,
                )
            elif mode == MODE_PASS:
                target_lv = int(self.pass_level_var.get().strip() or "43")
                core.run_pass_level_loop(
                    client,
                    device_id=device_id,
                    target_level=target_lv,
                    stop_flag=lambda: self.stop_requested,
                    log_fn=self.log,
                )
            else:
                matches = int(self.matches_var.get().strip() or "20")
                core.run_farm_loop(
                    client,
                    device_id=device_id,
                    max_matches=matches,
                    auto_switch_acc=self.auto_login_var.get(),
                    accounts_file=acc_file,
                    done_file=core.FILE_DONE_20,
                    current_account=logged_acc,
                    stop_flag=lambda: self.stop_requested,
                    log_fn=self.log,
                )
        except Exception as e:
            self.log(core.fmt_log(device_id, f"LỖI: {e}"))
        finally:
            if not any(t.is_alive() for t in self.worker_threads if t is not threading.current_thread()):
                self.root.after(0, lambda: self.start_btn.configure(state=tk.NORMAL))
                self.root.after(0, lambda: self.stop_btn.configure(state=tk.DISABLED))

    def on_close(self):
        self._save_ui_config()
        self.stop_requested = True
        for dev in [d.strip() for d in self.devices_var.get().split(",") if d.strip()]:
            core.set_device_proxy(dev, ":0")
        self._stop_all_mitm()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = TFTHybridApp(root)
    root.mainloop()
