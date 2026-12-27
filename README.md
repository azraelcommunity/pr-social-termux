# PR Social Termux Helper

Script tugas PR Social di Termux dengan login memakai **cookies milik
sendiri** yang dimasukkan lokal di HP. Tidak ada password, OTP, token,
atau alamat wallet di repo ini.

> Penting: cookies adalah kunci sesi login. Jangan kirim cookies ke siapa
> pun, jangan commit ke GitHub, dan ganti/logout sesi bila cookies bocor.

## Seberapa otomatis?

Sedekat mungkin dengan kerja manual di browser, sejujur mungkin:

- Script membaca halaman resmi PR Social dengan cookies kamu dan
  menemukan **form resmi** (mulai tugas / konfirmasi / batal / withdraw)
  langsung dari HTML saat runtime, lalu men-submit form itu.
- **Aksi sosialnya tetap kamu kerjakan manual dan jujur** (follow/like/
  subscribe/join di akunmu sendiri). Script membuka target, kamu
  kerjakan, tekan Enter, script men-submit konfirmasi resmi di PR.
  Script tidak login ke Instagram/X/dll. dan tidak memalsukan aksi/bukti.
- **Auto-WD**: saldo di atas $0.1 ditarik semua (dibulatkan ke bawah ke
  sen, mis. $0.1116 -> $0.11) **hanya bila form wallet resmi terverifikasi
  aman saat itu juga**: domain `pr.social`, POST, metode USDT BEP20 jelas
  terpilih, alamat tujuan sudah terisi/terdaftar, fee nol. Satu saja
  tidak jelas -> script berhenti dan mengarahkan verifikasi manual.
  Submit hanya **satu kali**; hasil ambigu tidak di-retry.
- Berhenti saat checkpoint, pembatasan, atau sesi paralel terdeteksi
  (angka on-review/berlangsung berubah sendiri saat idle, atau situs
  bilang dipakai browser lain). Jangan jalankan bersamaan dengan sesi
  lain di akun yang sama.

## Aturan yang diterapkan

- Batch maksimal 50 tugas, tanpa Surfing, non-watch dulu, semua platform
  ready; refresh daftar tiap putaran, tugas penuh/selesai langsung lanjut.
- Skip deposit, aplikasi/install, komentar/reply, Google Review,
  screenshot.
- Akun target privat/menunggu persetujuan: pilih `p`, script membatalkan
  resmi lewat form PR (jangan klaim).
- Jeda antar-task default 5 detik (`--delay 0` untuk langsung lanjut).

## Install di Termux

```bash
pkg update && pkg install -y python git
git clone https://github.com/azraelcommunity/pr-social-termux.git
cd pr-social-termux
chmod +x pr_social.py install.sh
./install.sh
```

## Isi cookies lokal

1. Login PR Social sendiri di browser HP.
2. Ambil cookies untuk `pr.social` dari browser milikmu sendiri.
   Format diterima dua-duanya:
   - Cookie header: `nama=nilai; nama2=nilai2`
   - JSON ekspor cookies: `[{"name":"...","value":"..."}]` atau
     `{"nama":"nilai"}`
3. Di Termux jalankan:

```bash
python pr_social.py setup-cookies
```

4. Paste cookies saat diminta. Input tersembunyi, tersimpan di
   `~/.config/pr-social/cookies.txt` izin `600`, di luar repo.

Alternatif sementara satu sesi shell: `export PR_COOKIES='nama=nilai; ...'`

Jangan tulis cookies di file repo, README, screenshot, atau chat.

## Pakai

```bash
python pr_social.py status     # saldo + on review + berlangsung
python pr_social.py tasks      # tugas eligible, non-watch dulu
python pr_social.py discover   # form resmi yang terbaca, tanpa submit
python pr_social.py run        # batch maks 50
python pr_social.py run --batch 20 --delay 0
python pr_social.py wd         # cek WD (dry-run, tidak submit)
python pr_social.py wd --submit  # submit WD satu kali bila lolos cek
```

Saat `run`: script memulai tugas lewat form resmi bila terbaca, membuka
target, lalu menunggu kamu: **Enter** = sudah dikerjakan jujur (script
konfirmasi resmi), **p** = akun privat/menunggu persetujuan (script
batalkan resmi), **s** = skip/slot penuh, **q** = berhenti.

## Aktifkan auto-WD

1. Jalankan `python pr_social.py discover` dan
   `python pr_social.py wd` (dry-run) saat saldo di atas $0.1.
   Pastikan catatan ceknya masuk akal (jumlah, metode USDT BEP20,
   alamat terpotong sama dengan wallet kamu, fee nol).
2. Buat `~/.config/pr-social/config.json`:

```json
{"batch_max": 50, "delay_seconds": 5, "auto_wd": true}
```

3. Sesudah itu `python pr_social.py run` otomatis WD semua bila saldo
   di atas $0.1 dan verifikasi form lolos. Tanpa config itu, pakai
   `python pr_social.py run --auto-wd` per run.

## Tes (tanpa jaringan)

```bash
python -m unittest discover -s tests -v
```

## Catatan jujur

Halaman PR Social bisa berubah; parsing tugas/form bersifat best-effort
dari HTML resmi dengan cookies kamu. Bila form tidak terbaca, script
mengarahkan langkah manual di tab PR dan dashboard resmi tetap patokan.
Belum ada endpoint resmi terdokumentasi untuk menjalankan tugas/WD, jadi
script tidak menebak URL API: ia hanya men-submit form yang benar-benar
ditemukan di halaman resmi saat runtime, sesudah pemeriksaan di atas.
