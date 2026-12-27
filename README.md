# PR Social Termux Helper

Script bantu tugas PR Social di Termux dengan login memakai **cookies milik
sendiri** yang dimasukkan lokal di HP. Tidak ada password, OTP, token, atau
alamat wallet di repo ini.

> Penting: cookies adalah kunci sesi login. Jangan kirim cookies ke siapa
> pun, jangan commit ke GitHub, dan ganti/logout sesi bila cookies bocor.
> Aksi sosial (follow/like/subscribe/join) dilakukan manual dan jujur oleh
> pengguna; script hanya membantu antrean, filter, dan cek status.

## Aturan yang diterapkan

- Batch maksimal 50 tugas, tanpa Surfing, non-watch dulu, semua platform ready.
- Tugas penuh/selesai langsung ke tugas berikutnya; refresh daftar tiap putaran.
- Skip deposit, aplikasi/install, komentar/reply, Google Review, screenshot.
- Akun target privat/menunggu persetujuan: batalkan resmi di PR, jangan klaim.
- Berhenti saat checkpoint, pembatasan, atau sesi paralel terdeteksi.
- Saldo di atas $0.1: WD semua hanya sesudah verifikasi manual metode USDT
  BEP20, fee, jumlah diterima, dan alamat terdaftar di wallet resmi.
  Script tidak submit WD otomatis.

## Install di Termux

```bash
pkg update && pkg install -y python git
git clone https://github.com/azraelcommunity/pr-social-termux.git
cd pr-social-termux
chmod +x pr_social.py install.sh
./install.sh
```

Nama repo di atas contoh; sesuaikan dengan repo GitHub tujuanmu.

## Isi cookies lokal

1. Login PR Social sendiri di browser HP.
2. Ambil Cookie header untuk `pr.social` dari browser milikmu sendiri
   (mis. menu developer/ekstensi cookie viewer yang kamu percaya).
   Formatnya seperti `nama=nilai; nama2=nilai2`.
3. Di Termux jalankan:

```bash
python pr_social.py setup-cookies
```

4. Paste cookies saat diminta. Input tersembunyi dan tersimpan di
   `~/.config/pr-social/cookies.txt` dengan izin `600`, di luar repo.

Alternatif sementara satu sesi shell:

```bash
export PR_COOKIES='nama=nilai; nama2=nilai2'
```

Jangan tulis cookies di file repo, README, screenshot, atau chat.

## Pakai

```bash
python pr_social.py status     # saldo + on review
python pr_social.py tasks      # tugas eligible, non-watch dulu
python pr_social.py run        # batch maks 50, manual-assisted
python pr_social.py run --batch 20
python pr_social.py wd-check   # cek WD bila saldo > $0.1
```

Saat `run`, script membuka target (Termux:API `termux-open-url` bila ada,
kalau tidak URL dicetak). Kerjakan tugasnya manual, konfirmasi di tab PR,
lalu tekan Enter untuk lanjut. Pilih `p` bila akun privat/menunggu
persetujuan supaya diarahkan membatalkan resmi, `s` bila slot penuh/skip,
`q` untuk berhenti.

## Catatan jujur

Halaman PR Social bisa berubah; parsing saldo/tugas bersifat best-effort dari
HTML resmi dengan cookies pengguna. Bila angka tidak terbaca, dashboard resmi
yang jadi patokan. Script berhenti bila halaman login, checkpoint, atau
pembatasan terdeteksi, dan tidak memaksa limit.
