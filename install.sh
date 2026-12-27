#!/data/data/com.termux/files/usr/bin/sh
# Install helper di Termux: hanya stdlib Python, tanpa pip package.
set -eu
chmod +x pr_social.py
python3 -m py_compile pr_social.py
echo "OK. Lanjut: python pr_social.py setup-cookies"
echo "Lalu:     python pr_social.py status"
