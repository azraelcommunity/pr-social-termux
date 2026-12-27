#!/usr/bin/env python3
"""
PR Social helper untuk Termux.

Login memakai cookies milik pengguna sendiri yang dimasukkan lokal di
Termux (file chmod 600 di luar repo, tidak pernah di-commit). Script ini
TIDAK menyimpan password/OTP dan TIDAK menghardcode kredensial atau alamat
wallet siapa pun.

Seberapa otomatis?
- Script membaca halaman resmi PR Social dengan cookies pengguna, menemukan
  form tugas (mulai/konfirmasi/batal) dan form withdraw langsung dari HTML
  saat runtime, lalu men-submit form itu hanya bila pemeriksaan keamanan
  lolos. Ini sedekat mungkin dengan cara kerja manual di browser.
- Aksi sosialnya sendiri (follow/like/subscribe/join di Instagram/X/dll.)
  tetap dilakukan pengguna secara manual dan jujur: script membuka target,
  pengguna mengerjakan, lalu script men-submit konfirmasi resmi di PR.
  Script tidak login ke akun sosial dan tidak memalsukan aksi/bukti.
- Auto-WD hanya jalan bila form wallet resmi terverifikasi aman saat itu
  juga (domain pr.social, POST, metode USDT BEP20 jelas, alamat tujuan
  sudah terisi/terdaftar, fee tidak mengejutkan, jumlah = saldo dibulatkan
  ke bawah ke sen). Bila satu saja tidak jelas, script berhenti dan
  mengarahkan verifikasi manual. Submit WD hanya SATU KALI, tanpa retry
  bila hasilnya ambigu.

Aturan Kim yang diterapkan:
- batch maksimal 50, tanpa Surfing, non-watch dulu, semua platform ready
- tugas penuh/selesai langsung ke tugas berikutnya; refresh tiap putaran
- skip deposit/aplikasi/komentar/Google Review/screenshot
- akun target privat/menunggu persetujuan -> batalkan resmi, jangan klaim
- berhenti saat checkpoint/pembatasan/sesi paralel terdeteksi
- saldo di atas $0.1 -> WD semua (bila form terverifikasi aman)
"""
from __future__ import annotations

import argparse
import getpass
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://pr.social"
CONFIG_DIR = Path.home() / ".config" / "pr-social"
COOKIE_PATH = CONFIG_DIR / "cookies.txt"
CONFIG_PATH = CONFIG_DIR / "config.json"
LOG_PATH = CONFIG_DIR / "run.log"
BATCH_MAX = 50
WD_THRESHOLD = 0.10
USER_AGENT = "Mozilla/5.0 (Linux; Android) PRSocialTermuxHelper/2.0"

SKIP_WORDS = (
    "surfing", "comment", "komentar", "reply", "google review",
    "screenshot", "tangkapan layar", "install", "aplikasi", "app install",
    "deposit", "purchase", "register paid", "paid registration",
)
WATCH_WORDS = ("watch", "view", "tonton", "lihat video")
RESTRICT_WORDS = (
    "akun anda dibatasi", "account restricted", "your account is restricted",
    "penghasilan dan penarikan dijeda", "earning and withdrawals are paused",
    "earnings and withdrawals are paused", "checkpoint",
    "confirm you are human", "verifikasi identitas",
)
PARALLEL_WORDS = (
    "browser lain", "another browser", "sesi lain", "another session",
    "sedang digunakan oleh", "being used by another",
)
SLOT_FULL_WORDS = (
    "slot penuh", "semua slot", "slot sudah terisi", "slots are full",
    "no slots", "slot terakhir baru saja diambil", "task is full",
    "tugas penuh", "kuota penuh",
)
PLATFORMS = ("instagram", "x.com", "twitter", "youtube", "telegram",
             "github", "linkedin", "tiktok", "max")
START_WORDS = ("start", "mulai", "ambil tugas", "kerjakan")
CONFIRM_WORDS = ("confirm", "konfirmasi", "complete", "selesai",
                 "check", "periksa", "submit", "kirim bukti", "verify")
CANCEL_WORDS = ("cancel", "batalkan", "batal", "decline", "tolak tugas")
WD_WORDS = ("withdraw", "penarikan", "tarik dana", "payout", "cairkan")


def log(msg: str) -> None:
    print(msg)
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- cookies
def cookies_from_json(raw: str) -> str | None:
    """Terima ekspor cookies JSON (list {name,value} / dict) -> header."""
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if isinstance(data, dict) and isinstance(data.get("cookies"), list):
        data = data["cookies"]
    pairs: list[str] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and item.get("name") and "value" in item:
                pairs.append(f"{item['name']}={item['value']}")
    elif isinstance(data, dict):
        pairs = [f"{k}={v}" for k, v in data.items()
                 if isinstance(v, (str, int, float))]
    return "; ".join(pairs) if pairs else None


def normalize_cookies(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith(("[", "{")):
        converted = cookies_from_json(raw)
        if converted:
            return converted
    # Buang awalan "Cookie:" bila ikut ter-paste.
    if raw.lower().startswith("cookie:"):
        raw = raw.split(":", 1)[1].strip()
    return raw


def load_cookies() -> str:
    env = os.environ.get("PR_COOKIES", "").strip()
    if env:
        return normalize_cookies(env)
    if COOKIE_PATH.exists():
        value = COOKIE_PATH.read_text(encoding="utf-8").strip()
        if value:
            return normalize_cookies(value)
    raise SystemExit(
        "Cookies belum diisi. Jalankan: python pr_social.py setup-cookies\n"
        "Isi hanya di Termux kamu sendiri, jangan kirim ke siapa pun."
    )


def load_config() -> dict:
    cfg = {"batch_max": BATCH_MAX, "delay_seconds": 5, "auto_wd": False}
    try:
        if CONFIG_PATH.exists():
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return cfg


# ------------------------------------------------------------------- HTTP
def request(method: str, path: str, cookies: str,
            data: dict | None = None, referer: str | None = None,
            ) -> tuple[int, str, str]:
    url = path if path.startswith("http") else BASE + path
    body = None
    headers = {
        "Cookie": cookies,
        "User-Agent": USER_AGENT,
        "Accept-Language": "id,en;q=0.8",
    }
    if referer:
        headers["Referer"] = referer
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=headers,
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.geturl(), resp.read().decode(
                "utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, url, e.read().decode("utf-8", "replace")
    except urllib.error.URLError as e:
        raise SystemExit(f"Gagal konek ke {url}: {e.reason}") from e


def fetch(path: str, cookies: str) -> str:
    code, url, body = request("GET", path, cookies)
    if code in (401, 403):
        raise SystemExit(
            f"HTTP {code} dari {url}. Sesi/cookies mungkin kedaluwarsa "
            "atau kena checkpoint. Berhenti, login ulang sendiri di "
            "browser, lalu isi cookies baru lokal.")
    if code >= 400:
        raise SystemExit(f"HTTP {code} dari {url}")
    return body


# ---------------------------------------------------------------- parsing
def plain_text(page: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", page)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return " ".join(html.unescape(text).split())


def check_blocked(text: str) -> None:
    low = text.lower()
    if "sign in" in low and "password" in low and "voltrax" not in low:
        raise SystemExit(
            "Terlihat halaman login: cookies tidak valid/kedaluwarsa. "
            "Berhenti.")
    for word in RESTRICT_WORDS:
        if word in low:
            raise SystemExit(
                f"STOP: terdeteksi '{word}' (checkpoint/pembatasan). "
                "Jangan lanjut tugas/WD, cek dashboard resmi.")
    for word in PARALLEL_WORDS:
        if word in low:
            raise SystemExit(
                f"STOP: terdeteksi '{word}' (sesi paralel). "
                "Jangan bersaing; cek lagi nanti.")


def parse_balance(text: str) -> float | None:
    for pat in (
        r"(?:saldo tersedia|available balance|saldo|balance)"
        r"[^$]{0,40}\$\s*([0-9]+(?:[.,][0-9]+)?)",
        r"\$\s*([0-9]+(?:[.,][0-9]+)?)",
    ):
        m = re.search(pat, text, re.I)
        if m:
            return float(m.group(1).replace(",", "."))
    return None


def parse_count(text: str, words: tuple[str, ...]) -> int:
    for w in words:
        m = re.search(re.escape(w) + r"\D{0,25}(\d+)", text, re.I)
        if m:
            return int(m.group(1))
    return 0


@dataclass
class Form:
    action: str
    method: str = "GET"
    inputs: list[dict] = field(default_factory=list)
    selects: list[dict] = field(default_factory=list)
    text: str = ""

    @property
    def blob(self) -> str:
        return f"{self.action} {self.text}".lower()

    def fields(self) -> dict[str, str]:
        data: dict[str, str] = {}
        for inp in self.inputs:
            name, typ = inp.get("name"), (inp.get("type") or "text").lower()
            if not name or typ in ("button", "file", "image", "reset"):
                continue
            if typ in ("checkbox", "radio") and "checked" not in inp:
                continue
            if typ == "submit" and name in data:
                continue
            data[name] = inp.get("value", "")
        for sel in self.selects:
            if not sel.get("name"):
                continue
            chosen = next((o for o in sel["options"] if o.get("selected")),
                          sel["options"][0] if sel["options"] else None)
            if chosen is not None:
                data[sel["name"]] = chosen.get("value", "")
        return data

    def describe(self) -> str:
        names = [i.get("name", "?") for i in self.inputs]
        names += [s.get("name", "?") for s in self.selects]
        return (f"{self.method} {self.action} fields={names} "
                f"text='{self.text[:80]}'")


class PageParser(HTMLParser):
    """Kumpulkan link dan form (dengan input/select) dari satu halaman."""

    def __init__(self, base_url: str = BASE) -> None:
        super().__init__()
        self.base_url = base_url
        self.links: list[tuple[str, str]] = []
        self.forms: list[Form] = []
        self._href: str | None = None
        self._link_text: list[str] = []
        self._form: Form | None = None
        self._form_text: list[str] = []
        self._select: dict | None = None
        self._option: dict | None = None

    def _abs(self, url: str) -> str:
        return urllib.parse.urljoin(self.base_url, url)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self._href = a.get("href")
            self._link_text = []
        elif tag == "form":
            self._form = Form(
                action=self._abs(a.get("action") or self.base_url),
                method=(a.get("method") or "GET").upper())
            self._form_text = []
        elif tag == "input" and self._form is not None:
            self._form.inputs.append(a)
        elif tag == "select" and self._form is not None:
            self._select = {"name": a.get("name"), "options": []}
        elif tag == "option" and self._select is not None:
            self._option = {"value": a.get("value", ""),
                            "selected": "selected" in a, "text": []}
        elif tag == "button" and self._form is not None:
            self._form.inputs.append(
                {"name": a.get("name"), "type": a.get("type") or "submit",
                 "value": a.get("value", "")})

    def handle_data(self, data):
        if self._href:
            self._link_text.append(data)
        if self._form is not None:
            self._form_text.append(data)
        if self._option is not None:
            self._option["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            text = " ".join("".join(self._link_text).split())
            self.links.append((text, self._abs(self._href)))
            self._href = None
        elif tag == "option" and self._option is not None \
                and self._select is not None:
            self._option["text"] = " ".join(
                "".join(self._option["text"]).split())
            if not self._option["value"]:
                self._option["value"] = self._option["text"]
            self._select["options"].append(self._option)
            self._option = None
        elif tag == "select" and self._select is not None \
                and self._form is not None:
            self._form.selects.append(self._select)
            self._select = None
        elif tag == "form" and self._form is not None:
            self._form.text = " ".join("".join(self._form_text).split())
            self.forms.append(self._form)
            self._form = None


def parse_page(page: str, base_url: str = BASE) -> PageParser:
    parser = PageParser(base_url)
    parser.feed(page)
    return parser


def find_form(forms: list[Form], words: tuple[str, ...],
              exclude: tuple[str, ...] = ()) -> Form | None:
    for form in forms:
        if form.method != "POST":
            continue
        if any(w in form.blob for w in words) and \
                not any(w in form.blob for w in exclude):
            return form
    return None


def submit_form(form: Form, cookies: str, referer: str,
                overrides: dict | None = None) -> tuple[int, str, str]:
    if urllib.parse.urlparse(form.action).netloc not in (
            "pr.social", "www.pr.social"):
        raise SystemExit(
            f"STOP: form mengarah ke domain asing {form.action}. "
            "Tidak di-submit.")
    data = form.fields()
    if overrides:
        data.update(overrides)
    return request(form.method, form.action, cookies, data=data,
                   referer=referer)


# ------------------------------------------------------------------ tasks
@dataclass
class Task:
    title: str
    url: str
    watch: bool = False
    start_form: Form | None = None


def _eligible(blob: str) -> bool:
    if any(w in blob for w in SKIP_WORDS):
        return False
    return any(p in blob for p in PLATFORMS) or "/task" in blob


def parse_tasks(page: str) -> list[Task]:
    parsed = parse_page(page, BASE + "/tasks")
    tasks: list[Task] = []
    seen: set[str] = set()
    for text, url in parsed.links:
        blob = f"{text} {url}".lower()
        if not _eligible(blob) or url in seen or url.rstrip("/") == BASE:
            continue
        if urllib.parse.urlparse(url).netloc in ("pr.social",
                                                 "www.pr.social") \
                and "/task" not in url:
            continue
        seen.add(url)
        tasks.append(Task(title=text or url, url=url,
                          watch=any(w in blob for w in WATCH_WORDS)))
    for form in parsed.forms:
        if form.method != "POST" or not _eligible(form.blob):
            continue
        if not any(w in form.blob for w in START_WORDS):
            continue
        key = form.action + form.text[:60]
        if key in seen:
            continue
        seen.add(key)
        tasks.append(Task(title=form.text[:90] or form.action,
                          url=form.action,
                          watch=any(w in form.blob for w in WATCH_WORDS),
                          start_form=form))
    return sorted(tasks, key=lambda t: t.watch)  # non-watch dulu


def external_target(parsed: PageParser) -> str | None:
    for text, url in parsed.links:
        host = urllib.parse.urlparse(url).netloc.lower()
        if host in ("pr.social", "www.pr.social", ""):
            continue
        if any(p in host or p in url.lower() for p in PLATFORMS):
            if "login" not in url.lower() and "share" not in url.lower():
                return url
    return None


def open_url(url: str) -> None:
    opener = shutil.which("termux-open-url") or shutil.which("xdg-open")
    if opener:
        subprocess.run([opener, url], check=False)
    print(url)


def snapshot(cookies: str) -> tuple[float | None, int, int]:
    dash = plain_text(fetch("/dashboard", cookies))
    check_blocked(dash)
    mine = plain_text(fetch("/my-tasks", cookies))
    review = parse_count(mine, ("ditinjau", "on review", "in review"))
    progress = parse_count(mine, ("berlangsung", "in progress", "sedang"))
    return parse_balance(dash), review, progress


# --------------------------------------------------------------------- WD
class WdAbort(Exception):
    pass


def truncate_addr(value: str) -> str:
    return value if len(value) <= 12 else f"{value[:6]}…{value[-4:]}"


def verify_wd_form(forms: list[Form], page_text: str,
                   balance: float) -> tuple[Form, dict, float, list[str]]:
    """Pemeriksaan keamanan form WD. Lolos -> siap submit satu kali."""
    notes: list[str] = []
    if balance <= WD_THRESHOLD:
        raise WdAbort(f"saldo ${balance:.4f} belum di atas $0.10")
    amount = math.floor(balance * 100 + 1e-9) / 100
    if amount < 0.10:
        raise WdAbort("jumlah sesudah dibulatkan ke sen di bawah $0.10")

    candidates = [f for f in forms if f.method == "POST"
                  and any(w in f.blob for w in WD_WORDS)]
    if not candidates:
        raise WdAbort("form withdraw POST tidak ditemukan di halaman wallet")
    form = candidates[0]
    host = urllib.parse.urlparse(form.action).netloc
    if host not in ("pr.social", "www.pr.social"):
        raise WdAbort(f"form WD mengarah ke domain asing: {host}")
    notes.append(f"form POST {form.action}")

    data = form.fields()

    # Jumlah
    amount_field = next(
        (i for i in form.inputs
         if i.get("name") and any(k in i["name"].lower()
                                  for k in ("amount", "jumlah", "nominal"))),
        None)
    if amount_field is None:
        raise WdAbort("field jumlah tidak ditemukan; verifikasi manual")
    max_attr = amount_field.get("max")
    if max_attr:
        try:
            if float(max_attr) < amount:
                amount = math.floor(float(max_attr) * 100) / 100
                notes.append(f"jumlah dibatasi max form: ${amount:.2f}")
        except ValueError:
            pass
    if amount < 0.10:
        raise WdAbort("jumlah akhir di bawah minimum $0.10")
    data[amount_field["name"]] = f"{amount:.2f}"
    notes.append(f"jumlah ${amount:.2f} (saldo ${balance:.4f})")

    # Metode/jaringan: harus jelas USDT BEP20/BNB Smart Chain.
    method_ok = False
    network_seen = False
    for sel in form.selects:
        opts = sel["options"]
        blob_opts = [" ".join([o.get("value", ""), o.get("text", "")]).lower()
                     for o in opts]
        if any("bep20" in b or "bnb" in b or "trc20" in b or "erc20" in b
               for b in blob_opts):
            network_seen = True
        for opt, blob in zip(opts, blob_opts):
            if "usdt" in blob and ("bep20" in blob or "bnb" in blob):
                data[sel["name"]] = opt["value"]
                method_ok = True
                notes.append(f"metode dipilih: {opt.get('text') or opt['value']}")
    # Radio metode terpisah.
    for inp in form.inputs:
        if (inp.get("type") or "").lower() == "radio" and inp.get("name"):
            val = (inp.get("value") or "").lower()
            if "usdt" in val and ("bep20" in val or "bnb" in val):
                data[inp["name"]] = inp["value"]
                method_ok = True
                notes.append("metode radio USDT BEP20 dipilih")
    if not method_ok:
        low = page_text.lower()
        if network_seen:
            raise WdAbort("pilihan jaringan ada tapi USDT BEP20 tidak "
                          "teridentifikasi jelas; verifikasi manual")
        if "usdt" in low and ("bep20" in low or "bnb smart chain" in low):
            method_ok = True
            notes.append("metode USDT BEP20 terbaca di halaman wallet "
                         "(tanpa pilihan jaringan lain)")
    if not method_ok:
        raise WdAbort("metode USDT BEP20 tidak terverifikasi; "
                      "verifikasi manual di wallet resmi")

    # Alamat tujuan: harus sudah terisi/terdaftar, jangan mengarang.
    addr_field = next(
        (i for i in form.inputs
         if i.get("name") and any(k in i["name"].lower() for k in
                                  ("address", "wallet", "destination",
                                   "tujuan", "alamat"))),
        None)
    if addr_field is not None:
        value = (addr_field.get("value") or "").strip()
        if not value:
            raise WdAbort("field alamat tujuan kosong; isi/daftarkan "
                          "sendiri di wallet resmi, script tidak mengarang")
        notes.append(f"alamat tujuan terdaftar: {truncate_addr(value)}")
    else:
        notes.append("tidak ada field alamat (memakai alamat terdaftar)")

    # Fee mengejutkan -> berhenti.
    m = re.search(r"(?:fee|biaya)[^$0-9]{0,20}\$?\s*([0-9]+(?:[.,][0-9]+)?)",
                  page_text, re.I)
    if m:
        fee = float(m.group(1).replace(",", "."))
        notes.append(f"fee terbaca ${fee:.4f}")
        if fee > 0:
            raise WdAbort(f"fee ${fee:.4f} tidak nol; verifikasi manual "
                          "sebelum WD")
    else:
        notes.append("fee tidak terbaca (FAQ: USDT BEP20 tanpa fee)")

    if any((i.get("type") or "").lower() == "hidden" for i in form.inputs):
        notes.append("token form (CSRF) ikut terkirim apa adanya")
    return form, data, amount, notes


def do_wd(cookies: str, submit: bool) -> int:
    page = fetch("/wallet", cookies)
    text = plain_text(page)
    check_blocked(text)
    balance = parse_balance(text)
    log(f"Saldo wallet terbaca: "
        f"{('$%.4f' % balance) if balance is not None else 'tidak terbaca'}")
    if balance is None:
        log("Saldo tidak terbaca; dashboard resmi jadi patokan. WD batal.")
        return 0
    try:
        form, data, amount, notes = verify_wd_form(
            parse_page(page, BASE + "/wallet").forms, text, balance)
    except WdAbort as e:
        log(f"WD tidak di-submit otomatis: {e}")
        if balance > WD_THRESHOLD:
            log("Verifikasi manual di wallet resmi:")
            open_url(BASE + "/wallet")
        return 0
    for note in notes:
        log(f"  cek WD: {note}")
    if not submit:
        log(f"DRY-RUN lolos: siap WD ${amount:.2f} USDT BEP20. "
            "Jalankan 'python pr_social.py wd --submit' untuk submit "
            "satu kali, atau aktifkan auto_wd di config.")
        return 0
    code, _url, body = request("POST", form.action, cookies, data=data,
                               referer=BASE + "/wallet")
    result = plain_text(body)
    check_blocked(result)
    low = result.lower()
    if any(w in low for w in ("antrean", "queue", "berhasil", "success",
                              "permintaan penarikan", "withdrawal request",
                              "dijeda", "security hold", "ditahan")):
        log(f"WD ${amount:.2f} terkirim satu kali (HTTP {code}). "
            "Status antrean/hold cek di wallet; belum disebut cair "
            "sebelum Paid.")
    else:
        log(f"WD di-submit satu kali (HTTP {code}) tapi hasil tidak "
            "jelas terbaca. JANGAN submit ulang; cek wallet resmi.")
    return 0


# ---------------------------------------------------------------- commands
def cmd_setup_cookies(_args) -> int:
    print("Paste cookies PR Social milikmu sendiri (input tersembunyi).")
    print("Format diterima: Cookie header (nama=nilai; ...) ATAU JSON "
          "ekspor cookies ([{\"name\":...,\"value\":...}] / {nama:nilai}).")
    print("Jangan kirim cookies ini ke siapa pun; cookies = kunci sesi.")
    value = normalize_cookies(getpass.getpass("Cookies: "))
    if "=" not in value or len(value) < 20:
        print("Format cookies tidak valid.")
        return 2
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    COOKIE_PATH.write_text(value + "\n", encoding="utf-8")
    COOKIE_PATH.chmod(0o600)
    print(f"Tersimpan lokal di {COOKIE_PATH} (chmod 600, di luar repo).")
    return 0


def cmd_status(_args) -> int:
    cookies = load_cookies()
    balance, review, progress = snapshot(cookies)
    print(f"Saldo tersedia: "
          f"{('$%.4f' % balance) if balance is not None else 'tidak terbaca'}")
    print(f"On review: {review} tugas; berlangsung: {progress}")
    if balance is not None and balance > WD_THRESHOLD:
        print("Saldo di atas $0.1: jalankan 'python pr_social.py wd' "
              "(dry-run) lalu 'wd --submit', atau aktifkan auto_wd.")
    return 0


def cmd_tasks(_args) -> int:
    cookies = load_cookies()
    page = fetch("/tasks", cookies)
    check_blocked(plain_text(page))
    tasks = parse_tasks(page)
    if not tasks:
        print("Tidak ada tugas eligible terbaca. Refresh/cek platform "
              "ready lain.")
        return 0
    for i, t in enumerate(tasks[:BATCH_MAX], 1):
        kind = "watch" if t.watch else "non-watch"
        auto = "form-mulai" if t.start_form else "link"
        print(f"{i}. [{kind}/{auto}] {t.title}\n   {t.url}")
    return 0


def cmd_discover(_args) -> int:
    """Tampilkan form resmi yang ditemukan, tanpa men-submit apa pun."""
    cookies = load_cookies()
    for path in ("/tasks", "/my-tasks", "/wallet"):
        page = fetch(path, cookies)
        check_blocked(plain_text(page))
        parsed = parse_page(page, BASE + path)
        print(f"\n{path}: {len(parsed.forms)} form, "
              f"{len(parsed.links)} link")
        for form in parsed.forms:
            print("  " + form.describe())
    print("\nNilai token/alamat tidak ditampilkan. Pakai ini untuk "
          "memastikan form mulai/konfirmasi/WD terbaca sebelum auto.")
    return 0


def cmd_wd(args) -> int:
    return do_wd(load_cookies(), submit=args.submit)


def _confirm_or_cancel(cookies: str, page_html: str, base_url: str,
                       action: str) -> bool:
    """Submit form konfirmasi/batal resmi bila ditemukan. True bila terkirim."""
    parsed = parse_page(page_html, base_url)
    if action == "confirm":
        form = find_form(parsed.forms, CONFIRM_WORDS, exclude=CANCEL_WORDS)
    else:
        form = find_form(parsed.forms, CANCEL_WORDS)
    if form is None:
        # Cari di halaman tugas saya.
        mine = fetch("/my-tasks", cookies)
        check_blocked(plain_text(mine))
        parsed = parse_page(mine, BASE + "/my-tasks")
        form = find_form(parsed.forms,
                         CONFIRM_WORDS if action == "confirm" else CANCEL_WORDS,
                         exclude=CANCEL_WORDS if action == "confirm" else ())
    if form is None:
        return False
    code, _url, body = submit_form(form, cookies, referer=base_url)
    text = plain_text(body)
    check_blocked(text)
    log(f"  form {action} terkirim (HTTP {code}): {text[:160]}")
    return True


def cmd_run(args) -> int:
    cookies = load_cookies()
    cfg = load_config()
    batch = min(args.batch or cfg.get("batch_max", BATCH_MAX), BATCH_MAX)
    delay = args.delay if args.delay is not None \
        else cfg.get("delay_seconds", 5)
    auto_wd = args.auto_wd if args.auto_wd is not None \
        else bool(cfg.get("auto_wd", False))

    # Deteksi sesi paralel: angka berubah sendiri saat idle.
    _, review_before, prog_before = snapshot(cookies)
    print("Cek sesi paralel 5 detik...")
    time.sleep(5)
    _, review_after, prog_after = snapshot(cookies)
    if (review_after, prog_after) != (review_before, prog_before):
        log("STOP: on-review/berlangsung berubah sendiri, diduga sesi "
            "paralel aktif. Jangan bersaing; cek lagi nanti.")
        return 3

    done = 0
    attempted: set[str] = set()
    while done < batch:
        page = fetch("/tasks", cookies)  # refresh tiap putaran
        check_blocked(plain_text(page))
        tasks = [t for t in parse_tasks(page)
                 if (t.url + t.title) not in attempted]
        if not tasks:
            log("Tugas eligible habis sesudah refresh. Istirahat, "
                "cek lagi nanti.")
            break
        task = tasks[0]
        attempted.add(task.url + task.title)
        log(f"\n[{done + 1}/{batch}] {task.title}")

        result_page, result_url = page, BASE + "/tasks"
        target = task.url
        if task.start_form is not None:
            code, result_url, result_page = submit_form(
                task.start_form, cookies, referer=BASE + "/tasks")
            text = plain_text(result_page)
            check_blocked(text)
            if any(w in text.lower() for w in SLOT_FULL_WORDS):
                log("  slot penuh: langsung tugas berikutnya.")
                continue
            log(f"  tugas dimulai via form resmi (HTTP {code}).")
            target = external_target(parse_page(result_page, result_url)) \
                or target
        print("Buka target, kerjakan manual & jujur di akunmu sendiri:")
        open_url(target)
        choice = input(
            "[Enter]=sudah dikerjakan, konfirmasi resmi  "
            "p=privat/menunggu persetujuan (batalkan)  "
            "s=skip/penuh  q=berhenti: ").strip().lower()
        if choice == "q":
            break
        if choice == "s":
            log("  skip/penuh: langsung tugas berikutnya.")
            continue
        if choice == "p":
            if _confirm_or_cancel(cookies, result_page, result_url,
                                  "cancel"):
                log("  tugas dibatalkan resmi (akun privat).")
            else:
                log("  form batal tidak terbaca; batalkan manual di PR:")
                open_url(BASE + "/my-tasks")
                input("Tekan Enter sesudah dibatalkan...")
            continue
        # Selesai dikerjakan manual -> konfirmasi resmi otomatis.
        if _confirm_or_cancel(cookies, result_page, result_url, "confirm"):
            done += 1
        else:
            log("  form konfirmasi tidak terbaca; konfirmasi manual "
                "di tab PR, lalu Enter.")
            open_url(BASE + "/my-tasks")
            input("Tekan Enter sesudah konfirmasi manual...")
            done += 1
        if delay and done < batch:
            time.sleep(delay)  # jeda antar-task; 0 = langsung berikutnya

    log(f"Selesai run ini: {done} tugas dikonfirmasi.")
    balance, review, _ = snapshot(cookies)
    log(f"Saldo: {('$%.4f' % balance) if balance is not None else '?'}; "
        f"on review {review}.")
    if balance is not None and balance > WD_THRESHOLD:
        if auto_wd:
            log("Saldo di atas $0.1 dan auto_wd aktif: verifikasi form "
                "WD lalu submit satu kali bila lolos.")
            return do_wd(cookies, submit=True)
        log("Saldo di atas $0.1. Aktifkan auto_wd di "
            f"{CONFIG_PATH} atau jalankan 'wd --submit' sesudah "
            "dry-run lolos.")
        return do_wd(cookies, submit=False)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="PR Social helper Termux (cookies lokal)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup-cookies",
                   help="isi cookies lokal (header atau JSON, tersembunyi)")
    sub.add_parser("status", help="cek saldo/on-review")
    sub.add_parser("tasks", help="tugas eligible, non-watch dulu")
    sub.add_parser("discover",
                   help="lihat form resmi terbaca, tanpa submit")
    run = sub.add_parser("run", help="batch tugas (form resmi otomatis, "
                                     "aksi sosial manual jujur)")
    run.add_argument("--batch", type=int, default=None)
    run.add_argument("--delay", type=float, default=None,
                     help="jeda antar-task detik (default config/5, 0=langsung)")
    run.add_argument("--auto-wd", dest="auto_wd", action="store_true",
                     default=None, help="WD otomatis bila saldo > $0.1 "
                                        "dan form terverifikasi aman")
    run.add_argument("--no-auto-wd", dest="auto_wd", action="store_false",
                     help="matikan auto-WD untuk run ini")
    wd = sub.add_parser("wd", help="WD semua bila saldo > $0.1 "
                                   "(default dry-run)")
    wd.add_argument("--submit", action="store_true",
                    help="submit satu kali bila verifikasi form lolos")
    sub.add_parser("wd-check", help="alias wd dry-run")
    args = ap.parse_args()
    if args.cmd == "wd-check":
        return do_wd(load_cookies(), submit=False)
    return {
        "setup-cookies": cmd_setup_cookies,
        "status": cmd_status,
        "tasks": cmd_tasks,
        "discover": cmd_discover,
        "run": cmd_run,
        "wd": cmd_wd,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
