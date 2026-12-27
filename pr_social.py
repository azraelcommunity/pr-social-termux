#!/usr/bin/env python3
"""
PR Social helper untuk Termux.

Login memakai Cookie header milik pengguna sendiri yang dimasukkan lokal
di Termux (file chmod 600, tidak pernah di-commit). Script ini TIDAK
menyimpan password/OTP/token, TIDAK melakukan aksi sosial otomatis
(follow/like/dll. dilakukan manual dan jujur oleh pengguna), dan TIDAK
submit withdraw otomatis karena form/CSRF resmi harus diverifikasi
langsung di halaman wallet.

Aturan Kim yang diterapkan:
- batch maksimal 50, tanpa Surfing, non-watch dulu, semua platform ready
- tugas penuh/selesai langsung ke tugas berikutnya
- skip deposit/aplikasi/komentar/Google Review/screenshot
- akun target privat/menunggu persetujuan -> batalkan resmi di PR
- berhenti saat checkpoint/pembatasan/sesi paralel terdeteksi
- saldo > $0.1 -> WD semua, hanya sesudah verifikasi manual di wallet resmi
"""
from __future__ import annotations

import argparse
import getpass
import html
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://pr.social"
COOKIE_PATH = Path.home() / ".config" / "pr-social" / "cookies.txt"
BATCH_MAX = 50
WD_THRESHOLD = 0.10

SKIP_WORDS = (
    "surfing", "surf", "comment", "komentar", "reply", "review",
    "screenshot", "tangkapan layar", "install", "aplikasi", "app install",
    "deposit", "purchase", "buy", "beli", "register paid", "google review",
)
WATCH_WORDS = ("watch", "view", "tonton", "lihat video")
RESTRICT_WORDS = (
    "akun anda dibatasi", "account restricted", "restricted",
    "penghasilan dan penarikan dijeda", "earning and withdrawals are paused",
    "checkpoint", "confirm you are human", "verifikasi identitas",
)
PLATFORMS = ("instagram", "x.com", "twitter", "youtube", "telegram",
             "github", "linkedin", "tiktok", "max")


@dataclass
class Task:
    title: str
    url: str
    watch: bool = False


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            text = " ".join("".join(self._text).split())
            self.links.append((text, self._href))
            self._href = None


def load_cookies() -> str:
    env = os.environ.get("PR_COOKIES", "").strip()
    if env:
        return env
    if COOKIE_PATH.exists():
        value = COOKIE_PATH.read_text(encoding="utf-8").strip()
        if value:
            return value
    raise SystemExit(
        "Cookies belum diisi. Jalankan: python pr_social.py setup-cookies\n"
        "Isi hanya di Termux kamu sendiri, jangan kirim ke siapa pun."
    )


def fetch(path: str, cookies: str) -> str:
    url = path if path.startswith("http") else BASE + path
    req = urllib.request.Request(url, headers={
        "Cookie": cookies,
        "User-Agent": "Mozilla/5.0 (Linux; Android) PRSocialTermuxHelper/1.0",
        "Accept-Language": "id,en;q=0.8",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise SystemExit(
                f"HTTP {e.code} dari {url}. Sesi/cookies mungkin kedaluwarsa "
                "atau kena checkpoint. Berhenti, login ulang sendiri di browser, "
                "lalu isi cookies baru lokal."
            ) from e
        raise SystemExit(f"HTTP {e.code} dari {url}") from e
    except urllib.error.URLError as e:
        raise SystemExit(f"Gagal konek ke {url}: {e.reason}") from e


def plain_text(page: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", page)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return " ".join(html.unescape(text).split())


def check_blocked(text: str) -> None:
    low = text.lower()
    if "sign in" in low and "password" in low and "voltrax" not in low:
        raise SystemExit("Terlihat halaman login: cookies tidak valid/kedaluwarsa. Berhenti.")
    for word in RESTRICT_WORDS:
        if word in low:
            raise SystemExit(
                f"STOP: terdeteksi '{word}' (checkpoint/pembatasan). "
                "Jangan lanjut tugas/WD, cek dashboard resmi."
            )


def parse_balance(text: str) -> float | None:
    m = re.search(r"(?:saldo|balance)[^$]{0,40}\$\s*([0-9]+(?:[.,][0-9]+)?)",
                  text, re.I)
    if not m:
        m = re.search(r"\$\s*([0-9]+(?:[.,][0-9]+)?)", text)
    return float(m.group(1).replace(",", ".")) if m else None


def parse_tasks(page: str) -> list[Task]:
    parser = LinkParser()
    parser.feed(page)
    tasks: list[Task] = []
    seen: set[str] = set()
    for text, href in parser.links:
        url = href if href.startswith("http") else BASE + href
        blob = f"{text} {url}".lower()
        if any(w in blob for w in SKIP_WORDS):
            continue
        if not any(p in blob for p in PLATFORMS):
            continue
        if url in seen or url.rstrip("/") == BASE:
            continue
        seen.add(url)
        tasks.append(Task(title=text or url, url=url,
                          watch=any(w in blob for w in WATCH_WORDS)))
    # Non-watch dulu, watch/view terakhir.
    return sorted(tasks, key=lambda t: t.watch)


def open_url(url: str) -> None:
    opener = shutil.which("termux-open-url") or shutil.which("xdg-open")
    if opener:
        subprocess.run([opener, url], check=False)
    print(url)


def cmd_setup_cookies(_args) -> int:
    print("Paste Cookie header PR Social milikmu sendiri (input tersembunyi).")
    print("Jangan kirim cookies ini ke siapa pun; cookies = kunci sesi login.")
    value = getpass.getpass("Cookies: ").strip()
    if "=" not in value or len(value) < 20:
        print("Format cookies tidak valid (harus seperti nama=nilai; nama2=nilai2).")
        return 2
    COOKIE_PATH.parent.mkdir(parents=True, exist_ok=True)
    COOKIE_PATH.write_text(value + "\n", encoding="utf-8")
    COOKIE_PATH.chmod(0o600)
    print(f"Tersimpan lokal di {COOKIE_PATH} (chmod 600, di luar repo).")
    return 0


def snapshot(cookies: str) -> tuple[float | None, int]:
    dash = plain_text(fetch("/dashboard", cookies))
    check_blocked(dash)
    mine = plain_text(fetch("/my-tasks", cookies))
    m = re.search(r"(?:ditinjau|on review|in review)\D{0,20}(\d+)", mine, re.I)
    return parse_balance(dash), int(m.group(1)) if m else 0


def cmd_status(_args) -> int:
    cookies = load_cookies()
    balance, review = snapshot(cookies)
    print(f"Saldo tersedia: {('$%.4f' % balance) if balance is not None else 'tidak terbaca'}")
    print(f"On review: {review} tugas")
    if balance is not None and balance > WD_THRESHOLD:
        print("Saldo di atas $0.1: siap WD semua sesudah verifikasi wallet resmi "
              "(jalankan: python pr_social.py wd-check).")
    return 0


def cmd_tasks(_args) -> int:
    cookies = load_cookies()
    page = fetch("/tasks", cookies)
    check_blocked(plain_text(page))
    tasks = parse_tasks(page)
    if not tasks:
        print("Tidak ada tugas eligible terbaca. Refresh browser/cek platform ready lain.")
        return 0
    for i, t in enumerate(tasks[:BATCH_MAX], 1):
        print(f"{i}. [{'watch' if t.watch else 'non-watch'}] {t.title}\n   {t.url}")
    return 0


def cmd_run(args) -> int:
    cookies = load_cookies()
    # Deteksi sesi paralel sederhana: angka on-review berubah sendiri saat idle.
    _, review_before = snapshot(cookies)
    print("Cek sesi paralel 5 detik...")
    time.sleep(5)
    _, review_after = snapshot(cookies)
    if review_after != review_before:
        print("STOP: on-review berubah sendiri, diduga sesi paralel aktif. "
              "Jangan bersaing; cek lagi nanti.")
        return 3

    done = 0
    while done < min(args.batch, BATCH_MAX):
        page = fetch("/tasks", cookies)  # refresh tiap putaran
        check_blocked(plain_text(page))
        tasks = parse_tasks(page)
        if not tasks:
            print("Tugas eligible habis. Refresh selesai, istirahat lalu cek lagi.")
            break
        task = tasks[0]
        print(f"\n[{done + 1}/{min(args.batch, BATCH_MAX)}] {task.title}")
        print("Buka target, kerjakan manual & jujur, lalu konfirmasi di tab PR.")
        open_url(task.url)
        choice = input(
            "[Enter]=selesai & lanjut  p=privat/menunggu persetujuan (batalkan di PR)  "
            "s=skip/penuh  q=berhenti: "
        ).strip().lower()
        if choice == "q":
            break
        if choice == "p":
            print("Batalkan resmi tugas ini di PR (jangan klaim), lalu lanjut berikutnya.")
            open_url(BASE + "/my-tasks")
            input("Tekan Enter sesudah dibatalkan...")
            continue
        if choice == "s":
            print("Skip/penuh: langsung tugas berikutnya.")
            continue
        done += 1  # selesai: langsung berikutnya, tanpa jeda tambahan
    print(f"Selesai run ini: {done} tugas dikonfirmasi manual.")
    return cmd_status(args)


def cmd_wd_check(_args) -> int:
    cookies = load_cookies()
    page = fetch("/wallet", cookies)
    text = plain_text(page)
    check_blocked(text)
    balance = parse_balance(text)
    print(f"Saldo wallet terbaca: {('$%.4f' % balance) if balance is not None else 'tidak terbaca'}")
    if balance is None or balance <= WD_THRESHOLD:
        print("Belum di atas $0.1, WD belum dilakukan.")
        return 0
    print(
        "Saldo di atas $0.1. Verifikasi manual di wallet resmi sebelum submit SATU KALI:\n"
        "- metode USDT, jaringan BEP20/BNB Smart Chain\n"
        "- fee dan jumlah diterima sesuai\n"
        "- alamat tujuan sama dengan yang terdaftar (jangan tampilkan lengkap)\n"
        "Script tidak submit otomatis karena form/CSRF harus terverifikasi di halaman resmi."
    )
    open_url(BASE + "/wallet")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="PR Social helper Termux (cookies lokal)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup-cookies", help="isi cookies lokal (tersembunyi)")
    sub.add_parser("status", help="cek saldo/on-review dashboard")
    sub.add_parser("tasks", help="daftar tugas eligible (non-watch dulu)")
    run = sub.add_parser("run", help="batch tugas manual-assisted")
    run.add_argument("--batch", type=int, default=BATCH_MAX)
    sub.add_parser("wd-check", help="cek kesiapan WD > $0.1")
    args = ap.parse_args()
    return {
        "setup-cookies": cmd_setup_cookies,
        "status": cmd_status,
        "tasks": cmd_tasks,
        "run": cmd_run,
        "wd-check": cmd_wd_check,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
