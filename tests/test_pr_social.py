"""Tes mock tanpa jaringan untuk pr_social.py. Jalankan:
python -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pr_social as ps  # noqa: E402

WALLET_HTML = """
<html><body>
<p>Saldo tersedia $0.1116</p>
<form method="post" action="/wallet/withdraw">
  <input type="hidden" name="_token" value="tok123">
  <select name="method">
    <option value="usdt_trc20">USDT TRC20</option>
    <option value="usdt_bep20">USDT BEP20 (BNB Smart Chain)</option>
  </select>
  <input name="amount" type="number" max="0.11">
  <input name="address" value="0x1234567890abcdef1234567890abcdef12345678">
  <p>Fee $0</p>
  <button type="submit">Withdraw</button>
</form>
</body></html>
"""

TASKS_HTML = """
<html><body>
<a href="https://instagram.com/someone">Follow Instagram someone</a>
<a href="https://youtube.com/watch?v=x">Watch YouTube video</a>
<a href="/tasks/surf">Surfing task</a>
<a href="https://x.com/someone">Comment on X post</a>
<form method="post" action="/tasks/42/start">
  <input type="hidden" name="_token" value="t">
  <button>Start Follow GitHub azraelcommunity</button>
</form>
</body></html>
"""


class TestCookies(unittest.TestCase):
    def test_header(self):
        self.assertEqual(ps.normalize_cookies("Cookie: a=1; b=2"),
                         "a=1; b=2")

    def test_json_list(self):
        raw = '[{"name":"a","value":"1"},{"name":"b","value":"2"}]'
        self.assertEqual(ps.normalize_cookies(raw), "a=1; b=2")

    def test_json_dict(self):
        self.assertEqual(ps.normalize_cookies('{"a":"1"}'), "a=1")


class TestTasks(unittest.TestCase):
    def test_filter_and_order(self):
        tasks = ps.parse_tasks(TASKS_HTML)
        titles = [t.title for t in tasks]
        self.assertTrue(any("Instagram" in t for t in titles))
        self.assertFalse(any("Surfing" in t for t in titles))
        self.assertFalse(any("Comment" in t for t in titles))
        # Watch terakhir.
        self.assertTrue(tasks[-1].watch)
        # Form mulai terbaca.
        self.assertTrue(any(t.start_form is not None for t in tasks))


class TestWd(unittest.TestCase):
    def test_verify_ok(self):
        parsed = ps.parse_page(WALLET_HTML, ps.BASE + "/wallet")
        form, data, amount, notes = ps.verify_wd_form(
            parsed.forms, ps.plain_text(WALLET_HTML), 0.1116)
        self.assertEqual(amount, 0.11)
        self.assertEqual(data["amount"], "0.11")
        self.assertEqual(data["method"], "usdt_bep20")
        self.assertEqual(data["_token"], "tok123")
        # Alamat hanya tampil terpotong di catatan.
        self.assertFalse(any("1234567890abcdef" in n for n in notes))

    def test_below_threshold_aborts(self):
        parsed = ps.parse_page(WALLET_HTML, ps.BASE + "/wallet")
        with self.assertRaises(ps.WdAbort):
            ps.verify_wd_form(parsed.forms, ps.plain_text(WALLET_HTML),
                              0.05)

    def test_empty_address_aborts(self):
        html = WALLET_HTML.replace(
            'value="0x1234567890abcdef1234567890abcdef12345678"', 'value=""')
        parsed = ps.parse_page(html, ps.BASE + "/wallet")
        with self.assertRaises(ps.WdAbort):
            ps.verify_wd_form(parsed.forms, ps.plain_text(html), 0.20)

    def test_no_bep20_aborts(self):
        html = WALLET_HTML.replace(
            '<option value="usdt_bep20">USDT BEP20 (BNB Smart Chain)</option>',
            '<option value="usdt_erc20">USDT ERC20</option>')
        parsed = ps.parse_page(html, ps.BASE + "/wallet")
        with self.assertRaises(ps.WdAbort):
            ps.verify_wd_form(parsed.forms, ps.plain_text(html), 0.20)

    def test_fee_aborts(self):
        html = WALLET_HTML.replace("Fee $0", "Fee $0.01")
        parsed = ps.parse_page(html, ps.BASE + "/wallet")
        with self.assertRaises(ps.WdAbort):
            ps.verify_wd_form(parsed.forms, ps.plain_text(html), 0.20)


class TestBlocked(unittest.TestCase):
    def test_restricted_stops(self):
        with self.assertRaises(SystemExit):
            ps.check_blocked("Akun Anda dibatasi")

    def test_balance(self):
        self.assertEqual(ps.parse_balance("Saldo tersedia $0.1116"),
                         0.1116)


if __name__ == "__main__":
    unittest.main()
