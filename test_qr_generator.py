#!/usr/bin/env python3
"""Tests for qr_generator.py (stdlib unittest + qrcode/Pillow).

Run:  /tmp/qrvenv/bin/python -m unittest test_qr_generator -v
      (or any Python with qrcode[pil] installed)
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image  # noqa: E402

import qr_generator as qg  # noqa: E402


def run_cli(*argv):
    """Run the tool as a subprocess; return (exit_code, stdout, stderr)."""
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "qr_generator.py"),
         *argv],
        capture_output=True, text=True, timeout=60,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _make_logo(path, size=(120, 120), color=(255, 0, 0)):
    """A solid-colour logo PNG (opaque red by default)."""
    Image.new("RGB", size, color).save(path)


class WifiPayloadTests(unittest.TestCase):
    def test_wpa_payload(self):
        self.assertEqual(
            qg.build_wifi_payload("MyNet", "s3cr3t!!", "WPA"),
            "WIFI:T:WPA;S:MyNet;P:s3cr3t!!;;")

    def test_nopass_ignores_password(self):
        self.assertEqual(
            qg.build_wifi_payload("Open", "ignored", "nopass"),
            "WIFI:T:nopass;S:Open;;")

    def test_escaping(self):
        self.assertEqual(
            qg.build_wifi_payload("a;b,c:d", "p\\assword1", "WPA"),
            "WIFI:T:WPA;S:a\\;b\\,c\\:d;P:p\\\\assword1;;")

    def test_empty_ssid_rejected(self):
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            qg.build_wifi_payload("   ", "12345678", "WPA")

    def test_ssid_32_chars_ok(self):
        qg.build_wifi_payload("a" * 32, "12345678", "WPA")

    def test_ssid_33_chars_rejected(self):
        with self.assertRaisesRegex(ValueError, "32"):
            qg.build_wifi_payload("a" * 33, "12345678", "WPA")

    def test_ssid_32_bytes_multibyte_ok(self):
        # 8 emoji x 4 bytes = exactly 32 bytes: allowed.
        qg.build_wifi_payload("\U0001f600" * 8, "12345678", "WPA")

    def test_ssid_over_32_bytes_rejected(self):
        # 9 emoji = 36 bytes but only 9 characters: the old code counted
        # characters and accepted this; the limit is 32 bytes.
        with self.assertRaisesRegex(ValueError, "32 bytes"):
            qg.build_wifi_payload("\U0001f600" * 9, "12345678", "WPA")

    def test_ssid_17_emoji_rejected(self):
        # 17 emoji = 68 bytes, 17 chars: accepted before the byte fix.
        with self.assertRaisesRegex(ValueError, "32 bytes"):
            qg.build_wifi_payload("\U0001f600" * 17, "12345678", "WPA")

    def test_wpa_password_too_short(self):
        with self.assertRaisesRegex(ValueError, "8-63"):
            qg.build_wifi_payload("Net", "short", "WPA")

    def test_wep_ascii_lengths(self):
        qg.build_wifi_payload("Net", "abcde", "WEP")
        qg.build_wifi_payload("Net", "0123456789", "WEP")  # 10 hex digits
        with self.assertRaisesRegex(ValueError, "WEP password"):
            qg.build_wifi_payload("Net", "toolongpassword", "WEP")

    def test_control_chars_rejected(self):
        with self.assertRaisesRegex(ValueError, "control"):
            qg.build_wifi_payload("a\nb", "12345678", "WPA")


class UrlAndPathTests(unittest.TestCase):
    def test_url_gets_https(self):
        self.assertEqual(qg.normalise_url("example.com"), "https://example.com")

    def test_url_keeps_scheme(self):
        self.assertEqual(qg.normalise_url("http://example.com"),
                         "http://example.com")

    def test_bare_schemes_are_not_given_https(self):
        # tel:, mailto:, sms:, magnet: and friends never take "//",
        # so they used to be mangled into "https://tel:..." — a QR
        # code no phone would dial from.
        for url in ("tel:+628123456789", "tel:021123456",
                    "mailto:hello@example.com", "sms:+628123456789",
                    "magnet:?xt=urn:btih:abc123",
                    "geo:37.7749,-122.4194",
                    "bitcoin:1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"):
            with self.subTest(url=url):
                self.assertEqual(qg.normalise_url(url), url)

    def test_host_port_still_gets_https(self):
        # A host:port is not a scheme: the part before ":" holds a
        # dot (example.com:8080), or what follows is just digits
        # (localhost:8080) — both still get https:// prepended.
        self.assertEqual(qg.normalise_url("example.com:8080"),
                         "https://example.com:8080")
        self.assertEqual(qg.normalise_url("localhost:8080"),
                         "https://localhost:8080")

    def test_host_port_with_path_still_gets_https(self):
        # A port followed by a path (or a query) is still a host:port,
        # not a scheme: the old check only recognised a bare port, so
        # "localhost:8080/app" was returned unchanged and the QR code
        # encoded a URL no browser opens.
        self.assertEqual(qg.normalise_url("localhost:8080/app"),
                         "https://localhost:8080/app")
        self.assertEqual(qg.normalise_url("myhost:3000/api/v1"),
                         "https://myhost:3000/api/v1")
        self.assertEqual(qg.normalise_url("localhost:8080?x=1"),
                         "https://localhost:8080?x=1")

    def test_scheme_marker_in_query_or_fragment_is_not_a_scheme(self):
        # Regression: "://" anywhere in the string used to count as a
        # scheme, so a bare host whose query string or fragment held a
        # URL was returned unchanged — a QR code no browser opens.
        self.assertEqual(
            qg.normalise_url("example.com/?next=https://other.com"),
            "https://example.com/?next=https://other.com")
        self.assertEqual(qg.normalise_url("example.com?x=http://y"),
                         "https://example.com?x=http://y")
        self.assertEqual(qg.normalise_url("example.com#frag://x"),
                         "https://example.com#frag://x")
        # A real scheme up front is still left alone, even when the
        # query holds another URL.
        self.assertEqual(
            qg.normalise_url("https://example.com/?next=https://other.com"),
            "https://example.com/?next=https://other.com")

    def test_output_path_svg_swap(self):
        self.assertEqual(qg.resolve_output_path("qr.png", "svg"), "qr.svg")
        self.assertEqual(qg.resolve_output_path("qr.svg", "svg"), "qr.svg")
        self.assertEqual(qg.resolve_output_path("qr.svg", "png"), "qr.png")
        self.assertEqual(qg.resolve_output_path("qr.png", "png"), "qr.png")


class GenerateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_png_generates_and_decodes(self):
        out = str(self.dir / "hello.png")
        version, path, size = qg.generate_qr("Hello", out, 10, 4, "M")
        self.assertEqual(path, out)
        self.assertTrue(os.path.getsize(out) > 0)
        with Image.open(out) as img:
            self.assertEqual(img.format, "PNG")
            self.assertEqual(img.size[0], img.size[1])
        self.assertIn("px", size)
        self.assertGreaterEqual(version, 1)

    def test_svg_generates(self):
        out = str(self.dir / "hello.png")  # extension swapped to .svg
        version, path, size = qg.generate_qr("Hello", out, 10, 4, "M", "svg")
        self.assertTrue(path.endswith(".svg"))
        self.assertIn("modules", size)
        self.assertIn("<svg", Path(path).read_text(encoding="utf-8"))

    def test_overflow_friendly_error(self):
        with self.assertRaisesRegex(ValueError, "too large to fit"):
            qg.generate_qr("x" * 4000, str(self.dir / "big.png"), 10, 4, "H")

    def test_bad_box_size_and_border(self):
        with self.assertRaisesRegex(ValueError, "box-size"):
            qg.generate_qr("hi", str(self.dir / "x.png"), 0, 4, "M")
        with self.assertRaisesRegex(ValueError, "border"):
            qg.generate_qr("hi", str(self.dir / "x.png"), 10, -1, "M")

    def test_cli_basic(self):
        code, out, _ = run_cli("--text", "hello", "--out",
                              str(self.dir / "cli.png"))
        self.assertEqual(code, 0)
        self.assertIn("QR code written", out)
        self.assertTrue((self.dir / "cli.png").exists())

    def test_cli_empty_text_rejected(self):
        code, _, err = run_cli("--text", "", "--out",
                               str(self.dir / "empty.png"))
        self.assertEqual(code, 1)
        self.assertIn("must not be empty", err)


class LogoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.logo = self.dir / "logo.png"
        _make_logo(self.logo)  # solid red 120x120

    def tearDown(self):
        self.tmp.cleanup()

    def _centre_pixel(self, path):
        with Image.open(path) as img:
            img = img.convert("RGB")
            w, h = img.size
            return img.getpixel((w // 2, h // 2))

    def test_logo_overlay_centre_is_logo_colour(self):
        out = str(self.dir / "branded.png")
        qg.generate_qr("https://example.com", out, 10, 4, "H",
                       logo_path=str(self.logo))
        # Solid red logo: the exact centre pixel must be the logo colour.
        self.assertEqual(self._centre_pixel(out), (255, 0, 0))

    def test_logo_default_size_20_percent(self):
        out = str(self.dir / "branded.png")
        qg.generate_qr("hello", out, 10, 4, "H", logo_path=str(self.logo))
        with Image.open(out) as img:
            side = img.size[0]
        # Logo box = 20% of the side + white padding; the red area must
        # be well under half the width but clearly present.
        red_width = 0
        with Image.open(out) as img:
            img = img.convert("RGB")
            y = img.size[1] // 2
            for x in range(img.size[0]):
                if img.getpixel((x, y)) == (255, 0, 0):
                    red_width += 1
        self.assertGreater(red_width, side * 0.10)
        self.assertLess(red_width, side * 0.35)

    def test_logo_with_svg_rejected(self):
        with self.assertRaisesRegex(ValueError, "PNG output only"):
            qg.generate_qr("hello", str(self.dir / "x.svg"), 10, 4, "H",
                           fmt="svg", logo_path=str(self.logo))

    def test_logo_missing_file(self):
        with self.assertRaisesRegex(ValueError, "logo file not found"):
            qg.generate_qr("hello", str(self.dir / "x.png"), 10, 4, "H",
                           logo_path=str(self.dir / "nope.png"))

    def test_logo_not_an_image(self):
        bad = self.dir / "bad.png"
        bad.write_text("this is not an image", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "not a readable image"):
            qg.generate_qr("hello", str(self.dir / "x.png"), 10, 4, "H",
                           logo_path=str(bad))

    def test_logo_size_bounds(self):
        for bad_pct in (4, 31, 0, 100):
            with self.assertRaisesRegex(ValueError, "logo-size"):
                qg.generate_qr("hello", str(self.dir / "x.png"), 10, 4, "H",
                               logo_path=str(self.logo),
                               logo_size_pct=bad_pct)

    def test_error_correction_raised_to_h(self):
        level, raised = qg.resolve_error_correction("M", True)
        self.assertEqual((level, raised), ("H", True))
        self.assertEqual(qg.resolve_error_correction("H", True), ("H", False))
        self.assertEqual(qg.resolve_error_correction("L", False), ("L", False))

    def test_cli_logo_raises_ec_and_writes(self):
        out = str(self.dir / "cli-logo.png")
        code, stdout, stderr = run_cli(
            "--text", "hello", "--logo", str(self.logo), "--out", out)
        self.assertEqual(code, 0, msg=stderr)
        self.assertIn("raised to H", stderr)
        self.assertIn("error correction H", stdout)
        self.assertEqual(self._centre_pixel(out), (255, 0, 0))

    def test_cli_logo_with_svg_rejected(self):
        code, _, err = run_cli(
            "--text", "hello", "--format", "svg",
            "--logo", str(self.logo), "--out", str(self.dir / "x.svg"))
        self.assertEqual(code, 1)
        self.assertIn("PNG output only", err)

    def test_logo_size_validated_without_logo(self):
        # Regression: --logo-size outside 5-30 used to be checked only
        # inside apply_logo(), so without --logo an out-of-range value
        # was silently accepted and the code was written anyway.
        for bad_pct in (4, 31, 0, 100):
            code, _, err = run_cli(
                "--text", "hello", "--logo-size", str(bad_pct),
                "--out", str(self.dir / "x.png"))
            self.assertEqual(code, 1, msg=err)
            self.assertIn("--logo-size must be between 5 and 30", err)
        # In-range values still work with no logo.
        code, _, err = run_cli(
            "--text", "hello", "--logo-size", "30",
            "--out", str(self.dir / "ok.png"))
        self.assertEqual(code, 0, msg=err)


class TestBatchMode(unittest.TestCase):
    """--batch FILE (v1.4.0): one QR code per payload line."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write_batch(self, content, name="payloads.txt"):
        path = self.dir / name
        path.write_text(content, encoding="utf-8")
        return str(path)

    def test_batch_writes_one_file_per_line(self):
        batch = self._write_batch("hello\nhttps://example.com\nTable 12\n")
        out_dir = str(self.dir / "codes")
        code, out, err = run_cli("--batch", batch, "--out-dir", out_dir)
        self.assertEqual(code, 0, msg=err)
        files = sorted(Path(out_dir).glob("*.png"))
        self.assertEqual([f.name for f in files],
                         ["qr-001.png", "qr-002.png", "qr-003.png"])
        for f in files:
            with Image.open(f) as img:
                img.verify()  # each file is a real PNG
        self.assertIn("3 QR codes written to", err)
        # Different payloads -> different codes.
        sizes = {f.stat().st_size for f in files}
        self.assertGreater(len(sizes), 1)

    def test_batch_skips_blanks_and_comments(self):
        batch = self._write_batch(
            "# menu links\n\nhello\n   \n# another comment\nworld\n")
        out_dir = str(self.dir / "codes")
        code, _, err = run_cli("--batch", batch, "--out-dir", out_dir)
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(len(list(Path(out_dir).glob("*.png"))), 2)

    def test_batch_svg_format(self):
        batch = self._write_batch("hello\nworld\n")
        out_dir = str(self.dir / "codes")
        code, _, err = run_cli("--batch", batch, "--format", "svg",
                               "--out-dir", out_dir)
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(
            sorted(p.name for p in Path(out_dir).glob("*.svg")),
            ["qr-001.svg", "qr-002.svg"])

    def test_batch_missing_file(self):
        code, _, err = run_cli("--batch", str(self.dir / "nope.txt"),
                               "--out-dir", str(self.dir / "codes"))
        self.assertEqual(code, 1)
        self.assertIn("batch file not found", err)

    def test_batch_no_payloads(self):
        batch = self._write_batch("# only a comment\n\n   \n")
        code, _, err = run_cli("--batch", batch,
                               "--out-dir", str(self.dir / "codes"))
        self.assertEqual(code, 1)
        self.assertIn("contains no payloads", err)

    def test_batch_conflicts_with_text_and_out(self):
        batch = self._write_batch("hello\n")
        code, _, err = run_cli("--batch", batch, "--text", "hello")
        self.assertEqual(code, 2)
        self.assertIn("cannot be combined", err)
        code, _, err = run_cli("--batch", batch, "--out",
                               str(self.dir / "x.png"))
        self.assertEqual(code, 2)
        self.assertIn("--out-dir", err)

    def test_batch_strips_utf8_bom(self):
        # Regression (v1.10.0): a batch file saved with a UTF-8 BOM
        # (what Windows Notepad writes by default) used to smuggle
        # U+FEFF into the first payload, so the first QR encoded
        # "\ufeffhello" instead of "hello". The BOM run must now
        # produce byte-identical codes to a clean run (PNG output is
        # deterministic for the same payload).
        bom = self._write_batch("hello\nworld\n")
        with open(bom, "rb") as f:
            raw = f.read()
        bom_path = self.dir / "bom-payloads.txt"
        bom_path.write_bytes(b"\xef\xbb\xbf" + raw)
        bom_dir = str(self.dir / "bom-codes")
        clean_dir = str(self.dir / "clean-codes")
        code, _, err = run_cli("--batch", str(bom_path), "--out-dir", bom_dir)
        self.assertEqual(code, 0, msg=err)
        code, _, err = run_cli("--batch", bom, "--out-dir", clean_dir)
        self.assertEqual(code, 0, msg=err)
        for name in ("qr-001.png", "qr-002.png"):
            self.assertEqual(
                (Path(bom_dir) / name).read_bytes(),
                (Path(clean_dir) / name).read_bytes(),
                msg=f"{name} differs between BOM and clean batch files")

    def test_batch_oversize_line_names_its_line(self):
        batch = self._write_batch("hello\n" + "x" * 5000 + "\nworld\n")
        out_dir = str(self.dir / "codes")
        code, _, err = run_cli("--batch", batch, "--out-dir", out_dir)
        self.assertEqual(code, 1)
        self.assertIn("line 2", err)
        # The first code was written before the failure; the rest not.
        self.assertTrue((Path(out_dir) / "qr-001.png").exists())
        self.assertFalse((Path(out_dir) / "qr-003.png").exists())


class TestCustomColors(unittest.TestCase):
    """--fill-color / --back-color (v1.5.0)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_validate_color_accepts_hex_and_names(self):
        self.assertEqual(qg.validate_color("#1a2b3c", "--fill-color"),
                         "#1a2b3c")
        self.assertEqual(qg.validate_color("#abc", "--fill-color"), "#abc")
        self.assertEqual(qg.validate_color("red", "--fill-color"), "red")
        self.assertEqual(qg.validate_color("black", "--fill-color"), "black")

    def test_validate_color_rejects_garbage(self):
        for bad in ("notacolor", "#12", "#12345g", "123456", ""):
            with self.assertRaisesRegex(ValueError, "must be a hex colour"):
                qg.validate_color(bad, "--fill-color")

    def test_png_uses_custom_colors(self):
        out = str(self.dir / "navy.png")
        qg.generate_qr("https://example.com", out, 10, 4, "M", "png",
                       fill_color="#1a2b3c", back_color="#f5f0e6")
        img = Image.open(out).convert("RGB")
        # Top-left finder pattern's outer module is dark -> fill colour.
        self.assertEqual(img.getpixel((45, 45)), (26, 43, 60))
        # Quiet zone corner -> back colour.
        self.assertEqual(img.getpixel((2, 2)), (245, 240, 230))

    def test_svg_carries_custom_colors(self):
        out = str(self.dir / "navy.svg")
        qg.generate_qr("https://example.com", out, 10, 4, "M", "svg",
                       fill_color="#1a2b3c", back_color="#f5f0e6")
        text = Path(out).read_text(encoding="utf-8").lower()
        self.assertIn("#1a2b3c", text)
        self.assertIn("#f5f0e6", text)

    def test_cli_bad_color_is_clean_error(self):
        out = str(self.dir / "x.png")
        code, _, err = run_cli("--text", "hi", "--fill-color", "nope",
                               "--out", out)
        self.assertEqual(code, 1)
        self.assertIn("--fill-color must be a hex colour", err)
        self.assertFalse(Path(out).exists())

    def test_cli_colors_end_to_end(self):
        out = str(self.dir / "brand.png")
        code, stdout, _ = run_cli("--text", "hi",
                                  "--fill-color", "#112233",
                                  "--back-color", "#ffeecc",
                                  "--out", out)
        self.assertEqual(code, 0)
        self.assertIn("QR code written", stdout)
        img = Image.open(out).convert("RGB")
        self.assertEqual(img.getpixel((45, 45)), (17, 34, 51))
        self.assertEqual(img.getpixel((2, 2)), (255, 238, 204))


class TestOutDirRejected(unittest.TestCase):
    """--out-dir without --batch used to be silently ignored (v1.5.0 fix)."""

    def test_out_dir_rejected_for_single_code(self):
        code, _, err = run_cli("--text", "hi", "--out-dir", "codes")
        self.assertEqual(code, 2)
        self.assertIn("--out-dir only applies with --batch", err)


class TestEmailPayload(unittest.TestCase):
    """--email ADDRESS [--email-subject S] [--email-body B] (v1.6.0)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bare_address(self):
        self.assertEqual(
            qg.build_mailto_payload("hello@example.com"),
            "mailto:hello@example.com")

    def test_subject_and_body_encoded(self):
        self.assertEqual(
            qg.build_mailto_payload("hello@example.com",
                                    subject="Hi there",
                                    body="Hello & welcome?"),
            "mailto:hello@example.com?subject=Hi%20there"
            "&body=Hello%20%26%20welcome%3F")

    def test_body_only(self):
        self.assertEqual(
            qg.build_mailto_payload("a@b.co", body="line1\nline2"),
            "mailto:a@b.co?body=line1%0Aline2")

    def test_address_validation(self):
        for bad in ("", "   ", "no-at-sign", "@example.com",
                    "user@", "user@exam ple.com", "a@b@c.com",
                    "user@localhost", "user@exam\nple.com"):
            with self.assertRaisesRegex(ValueError, "valid email address|must not be empty|control characters",
                                       msg=bad):
                qg.build_mailto_payload(bad)

    def test_cli_email_end_to_end(self):
        out = str(self.dir / "mail.png")
        code, stdout, err = run_cli(
            "--email", "hello@example.com",
            "--email-subject", "Say hi",
            "--email-body", "Hello!",
            "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        with Image.open(out) as img:
            img.verify()

    def test_cli_email_rejects_bad_address(self):
        code, _, err = run_cli("--email", "not-an-email",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 1)
        self.assertIn("valid email address", err)
        self.assertFalse((self.dir / "x.png").exists())

    def test_cli_subject_body_need_email(self):
        for extra in (["--email-subject", "Hi"], ["--email-body", "Hi"]):
            code, _, err = run_cli("--text", "hi", *extra,
                                   "--out", str(self.dir / "x.png"))
            self.assertEqual(code, 2, msg=err)
            self.assertIn("only apply with --email", err)

    def test_cli_email_conflicts_with_text(self):
        code, _, err = run_cli("--email", "a@b.co", "--text", "hi",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2)
        self.assertIn("not allowed with", err)


class TestSmsPayload(unittest.TestCase):
    """--sms NUMBER [--sms-body TEXT] (v1.9.0)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.logo = self.dir / "logo.png"
        _make_logo(self.logo)

    def tearDown(self):
        self.tmp.cleanup()

    def test_number_only(self):
        self.assertEqual(qg.build_sms_payload("+15550102030"),
                         "SMSTO:+15550102030")

    def test_number_kept_verbatim(self):
        # Spaces, dashes and parentheses are dialling separators: the
        # number is kept as given, so what is typed is what is dialled.
        self.assertEqual(qg.build_sms_payload("+1 555-010-2030"),
                         "SMSTO:+1 555-010-2030")
        self.assertEqual(qg.build_sms_payload("(021) 123-4567"),
                         "SMSTO:(021) 123-4567")

    def test_body_is_percent_encoded(self):
        self.assertEqual(
            qg.build_sms_payload("+1 555-010-2030", "Hello!"),
            "SMSTO:+1 555-010-2030:Hello%21")
        # ":", "&", "?" and newlines must not break the payload.
        self.assertEqual(
            qg.build_sms_payload("+1", "Meet at 5:30 & bring snacks?"),
            "SMSTO:+1:Meet%20at%205%3A30%20%26%20bring%20snacks%3F")
        self.assertEqual(
            qg.build_sms_payload("+1", "line1\nline2"),
            "SMSTO:+1:line1%0Aline2")

    def test_number_validation(self):
        for bad in ("", "   ", "abc", "+62abc", "123*456", "123#456",
                    "123:456", "123;456", "123.456", "123/456", "+",
                    "   +   ", "++62", "62+813"):
            with self.subTest(number=bad):
                with self.assertRaisesRegex(
                        ValueError, "must be a phone number|must not be empty"):
                    qg.build_sms_payload(bad)

    def test_body_control_chars_are_encoded(self):
        # Like --email-body, a stray control character is percent-encoded
        # rather than breaking the payload.
        self.assertEqual(qg.build_sms_payload("+1", "bad\x01body"),
                         "SMSTO:+1:bad%01body")

    def test_cli_sms_end_to_end(self):
        out = str(self.dir / "sms.png")
        code, stdout, err = run_cli(
            "--sms", "+1 555-010-2030", "--sms-body", "Hello!",
            "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        with Image.open(out) as img:
            img.verify()

    def test_cli_sms_svg_with_colours_and_ec(self):
        # The payload must compose with --format svg, --error-correction
        # and --fill-color/--back-color.
        out = str(self.dir / "sms.svg")
        code, stdout, err = run_cli(
            "--sms", "+1 555-010-2030", "--sms-body", "Hi",
            "--format", "svg", "--error-correction", "H",
            "--fill-color", "#1a2b3c", "--back-color", "#f5f0e6",
            "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        text = Path(out).read_text(encoding="utf-8").lower()
        self.assertIn("<svg", text)
        self.assertIn("#1a2b3c", text)
        self.assertIn("#f5f0e6", text)

    def test_cli_sms_with_logo(self):
        out = str(self.dir / "sms-logo.png")
        code, stdout, err = run_cli(
            "--sms", "+1 555-010-2030", "--sms-body", "Hi",
            "--logo", str(self.logo), "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("raised to H", err)
        with Image.open(out) as img:
            img.verify()

    def test_cli_sms_rejects_bad_number(self):
        code, _, err = run_cli("--sms", "not-a-number",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 1)
        self.assertIn("must be a phone number", err)
        self.assertFalse((self.dir / "x.png").exists())

    def test_cli_sms_body_needs_sms(self):
        code, _, err = run_cli("--text", "hi", "--sms-body", "Hello",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2)
        self.assertIn("--sms-body only applies with --sms", err)

    def test_cli_sms_conflicts_with_text(self):
        code, _, err = run_cli("--sms", "+1", "--text", "hi",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2)
        self.assertIn("not allowed with", err)

    def test_cli_sms_conflicts_with_batch(self):
        batch = self.dir / "payloads.txt"
        batch.write_text("hello\n", encoding="utf-8")
        code, _, err = run_cli("--batch", str(batch), "--sms", "+1")
        self.assertEqual(code, 2)
        self.assertIn("cannot be combined", err)


class TestStrayWifiFlags(unittest.TestCase):
    """--password/--auth without --wifi used to be silently ignored (v1.6.0 fix)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_password_without_wifi_rejected(self):
        code, _, err = run_cli("--text", "hi", "--password", "s3cr3t!!",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2)
        self.assertIn("--password/--auth only apply with --wifi", err)

    def test_auth_without_wifi_rejected(self):
        code, _, err = run_cli("--url", "https://example.com",
                               "--auth", "WEP",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2)
        self.assertIn("--password/--auth only apply with --wifi", err)

    def test_wifi_without_auth_still_defaults_to_wpa(self):
        # --auth's default moved to None so a stray --auth can be
        # detected; a plain --wifi run must still default to WPA.
        out = str(self.dir / "wifi.png")
        code, stdout, err = run_cli(
            "--wifi", "MyNet", "--password", "s3cr3t!!", "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        with Image.open(out) as img:
            img.verify()


class TestVCardPayload(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_name_only(self):
        self.assertEqual(
            qg.build_vcard_payload("Ada Lovelace"),
            "BEGIN:VCARD\nVERSION:3.0\nN:Lovelace;Ada;;;\n"
            "FN:Ada Lovelace\nEND:VCARD")

    def test_single_word_name(self):
        payload = qg.build_vcard_payload("Madonna")
        self.assertIn("N:Madonna;;;;\nFN:Madonna\n", payload)

    def test_full_contact(self):
        payload = qg.build_vcard_payload(
            "Ada Lovelace", phones=["+44 20 7946 0958", "+44 7700 900123"],
            email="ada@example.com", org="Analytical Engines",
            title="Mathematician", url="https://example.com")
        self.assertIn("ORG:Analytical Engines\n", payload)
        self.assertIn("TITLE:Mathematician\n", payload)
        self.assertIn("TEL;TYPE=CELL:+44 20 7946 0958\n", payload)
        self.assertIn("TEL;TYPE=CELL:+44 7700 900123\n", payload)
        self.assertIn("EMAIL:ada@example.com\n", payload)
        self.assertIn("URL:https://example.com\n", payload)
        self.assertTrue(payload.startswith("BEGIN:VCARD\nVERSION:3.0\n"))
        self.assertTrue(payload.endswith("END:VCARD"))

    def test_values_are_vcard_escaped(self):
        payload = qg.build_vcard_payload(
            "Doe, John; Jr.", org="Acme, Inc.\nSecond line",
            title="Boss; Founder")
        self.assertIn("N:Jr.;Doe\\, John\\;;;;\n", payload)
        self.assertIn("FN:Doe\\, John\\; Jr.\n", payload)
        self.assertIn("ORG:Acme\\, Inc.\\nSecond line\n", payload)
        self.assertIn("TITLE:Boss\\; Founder\n", payload)

    def test_empty_name_rejected(self):
        for bad in ("", "   "):
            with self.assertRaisesRegex(ValueError, "must not be empty"):
                qg.build_vcard_payload(bad)

    def test_bad_vcard_email_rejected(self):
        with self.assertRaisesRegex(ValueError, "valid email address"):
            qg.build_vcard_payload("Ada", email="not-an-email")

    def test_control_chars_rejected(self):
        with self.assertRaisesRegex(ValueError, "control"):
            qg.build_vcard_payload("Ada\x01Lovelace")
        with self.assertRaisesRegex(ValueError, "control"):
            qg.build_vcard_payload("Ada", org="Acme\x7f")

    def test_cli_vcard_end_to_end(self):
        out = str(self.dir / "ada.png")
        code, stdout, err = run_cli(
            "--vcard", "Ada Lovelace",
            "--vcard-phone", "+44 20 7946 0958",
            "--vcard-email", "ada@example.com",
            "--vcard-org", "Analytical Engines",
            "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        with Image.open(out) as img:
            img.verify()

    def test_cli_vcard_fields_need_vcard(self):
        for extra in (["--vcard-phone", "+1"], ["--vcard-email", "a@b.co"],
                      ["--vcard-org", "Acme"], ["--vcard-title", "Boss"],
                      ["--vcard-url", "https://example.com"]):
            code, _, err = run_cli("--text", "hi", *extra,
                                   "--out", str(self.dir / "x.png"))
            self.assertEqual(code, 2, msg=err)
            self.assertIn("only apply with --vcard", err)

    def test_cli_vcard_conflicts_with_text(self):
        code, _, err = run_cli("--vcard", "Ada", "--text", "hi",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2, msg=err)


class GeoPayloadTests(unittest.TestCase):
    """--geo (v1.8.0): a map-location QR code from LAT,LON."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_basic_geo(self):
        self.assertEqual(qg.build_geo_payload("37.7749,-122.4194"),
                         "geo:37.7749,-122.4194")

    def test_geo_with_label(self):
        self.assertEqual(
            qg.build_geo_payload("37.7749,-122.4194", "San Francisco"),
            "geo:37.7749,-122.4194?q=San%20Francisco")

    def test_geo_label_is_percent_encoded(self):
        # "&" and "?" in a label must not break the query string.
        self.assertEqual(
            qg.build_geo_payload("0,0", "Café & Bar?"),
            "geo:0.0,0.0?q=Caf%C3%A9%20%26%20Bar%3F")

    def test_geo_rejects_bad_coords(self):
        for bad in ("37.7749", "37.7749,-122.4194,0", "abc,def",
                    "37.7749,", ",-122.4194", ""):
            with self.subTest(coords=bad):
                with self.assertRaisesRegex(ValueError, "--geo needs"):
                    qg.build_geo_payload(bad)

    def test_geo_rejects_out_of_range(self):
        for bad, what in (("91,0", "latitude"), ("-91,0", "latitude"),
                          ("0,181", "longitude"), ("0,-181", "longitude")):
            with self.subTest(coords=bad):
                with self.assertRaisesRegex(ValueError, what):
                    qg.build_geo_payload(bad)
        # The boundaries themselves are valid.
        self.assertEqual(qg.build_geo_payload("90,180"),
                         "geo:90.0,180.0")
        self.assertEqual(qg.build_geo_payload("-90,-180"),
                         "geo:-90.0,-180.0")

    def test_geo_rejects_nan_and_inf(self):
        # float("nan") parses, so the range check is what catches it.
        for bad in ("nan,0", "0,inf", "inf,0", "0,-inf"):
            with self.subTest(coords=bad):
                with self.assertRaises(ValueError):
                    qg.build_geo_payload(bad)

    def test_geo_label_rejects_control_chars(self):
        with self.assertRaisesRegex(ValueError, "control"):
            qg.build_geo_payload("0,0", "bad\nlabel")

    def test_cli_geo_end_to_end(self):
        out = str(self.dir / "sf.png")
        code, stdout, err = run_cli(
            "--geo", "37.7749,-122.4194", "--geo-label", "San Francisco",
            "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        with Image.open(out) as img:
            img.verify()

    def test_cli_geo_rejects_bad_coords(self):
        code, _, err = run_cli("--geo", "91,0",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 1)
        self.assertIn("latitude", err)
        self.assertFalse((self.dir / "x.png").exists())

    def test_cli_geo_label_needs_geo(self):
        code, _, err = run_cli("--text", "hi", "--geo-label", "SF",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2)
        self.assertIn("--geo-label only applies with --geo", err)

    def test_cli_geo_conflicts_with_text(self):
        code, _, err = run_cli("--geo", "0,0", "--text", "hi",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2, msg=err)




class TestWifiHiddenAndContact(unittest.TestCase):
    """--wifi-hidden / --contact MECARD (v1.14.0), plus the
    alpha-colour regression fix."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_hidden_wifi_payloads(self):
        self.assertEqual(
            qg.build_wifi_payload("Net", "12345678", "WPA", hidden=True),
            "WIFI:T:WPA;S:Net;P:12345678;H:true;;")
        self.assertEqual(
            qg.build_wifi_payload("Open", None, "nopass", hidden=True),
            "WIFI:T:nopass;S:Open;H:true;;")
        # Default (not hidden) is byte-for-byte the old payload.
        self.assertEqual(
            qg.build_wifi_payload("Net", "12345678", "WPA"),
            "WIFI:T:WPA;S:Net;P:12345678;;")

    def test_cli_wifi_hidden_end_to_end_and_stray(self):
        out = str(self.dir / "hidden.png")
        code, stdout, err = run_cli(
            "--wifi", "Net", "--password", "12345678",
            "--wifi-hidden", "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        with Image.open(out) as img:
            img.verify()
        # Without --wifi it is a usage error, not silently ignored.
        for extra in (["--text", "hi"], ["--contact", "Ada"]):
            code, _, err = run_cli(*extra, "--wifi-hidden",
                                   "--out", str(self.dir / "x.png"))
            self.assertEqual(code, 2, msg=err)
            self.assertIn("--wifi-hidden only applies with --wifi", err)

    def test_mecard_name_only_and_single_word(self):
        self.assertEqual(qg.build_mecard_payload("Ada Lovelace"),
                         "MECARD:N:Lovelace,Ada;;")
        self.assertEqual(qg.build_mecard_payload("Madonna"),
                         "MECARD:N:Madonna;;")

    def test_mecard_full_contact(self):
        self.assertEqual(
            qg.build_mecard_payload(
                "Ada Lovelace",
                phones=["+44 20 7946 0958", "+44 7700 900123"],
                email="ada@example.com", org="Analytical Engines",
                title="Mathematician", url="https://example.com",
                address="12 Square, London", note="First programmer"),
            "MECARD:N:Lovelace,Ada;ORG:Analytical Engines;"
            "TITLE:Mathematician;TEL:+44 20 7946 0958;"
            "TEL:+44 7700 900123;EMAIL:ada@example.com;"
            "URL:https\\://example.com;ADR:12 Square\\, London;"
            "NOTE:First programmer;;")

    def test_mecard_values_are_escaped(self):
        payload = qg.build_mecard_payload(
            "Doe, John; Jr.", org="Acme: Inc.", note="a;b:c,d\\e")
        self.assertIn("N:Jr.,Doe\\, John\\;;", payload)
        self.assertIn("ORG:Acme\\: Inc.;", payload)
        self.assertIn("NOTE:a\\;b\\:c\\,d\\\\e;;", payload)

    def test_mecard_validation(self):
        for bad in ("", "   "):
            with self.assertRaisesRegex(ValueError, "must not be empty"):
                qg.build_mecard_payload(bad)
        with self.assertRaisesRegex(ValueError, "valid email address"):
            qg.build_mecard_payload("Ada", email="not-an-email")
        for bad_phone in ("call-me", "123:456", "+"):
            with self.assertRaisesRegex(ValueError, "must be a phone number"):
                qg.build_mecard_payload("Ada", phones=[bad_phone])
        with self.assertRaisesRegex(ValueError, "control"):
            qg.build_mecard_payload("Ada", note="line1\nline2")
        # Blank optional fields are skipped, not emitted empty.
        self.assertEqual(
            qg.build_mecard_payload("Ada", phones=["", "  "], org=" "),
            "MECARD:N:Ada;;")

    def test_cli_contact_end_to_end(self):
        out = str(self.dir / "ada.png")
        code, stdout, err = run_cli(
            "--contact", "Ada Lovelace",
            "--contact-phone", "+44 20 7946 0958",
            "--contact-email", "ada@example.com",
            "--contact-org", "Analytical Engines",
            "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        with Image.open(out) as img:
            img.verify()

    def test_cli_contact_bad_input_exits_1(self):
        code, _, err = run_cli("--contact", "Ada",
                               "--contact-email", "not-an-email",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 1)
        self.assertIn("valid email address", err)
        self.assertFalse((self.dir / "x.png").exists())

    def test_cli_contact_fields_need_contact(self):
        for extra in (["--contact-phone", "+1"],
                      ["--contact-email", "a@b.co"],
                      ["--contact-org", "Acme"],
                      ["--contact-title", "Boss"],
                      ["--contact-url", "https://example.com"],
                      ["--contact-address", "1 Main St"],
                      ["--contact-note", "Hi"]):
            code, _, err = run_cli("--text", "hi", *extra,
                                   "--out", str(self.dir / "x.png"))
            self.assertEqual(code, 2, msg=err)
            self.assertIn("only apply with --contact", err)

    def test_cli_contact_conflicts_with_other_modes(self):
        for extra in (["--text", "hi"], ["--vcard", "Ada"],
                      ["--wifi", "Net", "--password", "12345678"]):
            code, _, err = run_cli("--contact", "Ada", *extra,
                                   "--out", str(self.dir / "x.png"))
            self.assertEqual(code, 2, msg=err)
            self.assertIn("not allowed with", err)
        batch = self.dir / "payloads.txt"
        batch.write_text("hello\n", encoding="utf-8")
        code, _, err = run_cli("--batch", str(batch), "--contact", "Ada")
        self.assertEqual(code, 2, msg=err)
        self.assertIn("cannot be combined", err)

    def test_alpha_colours_rejected(self):
        # Regression: ImageColor.getrgb parses alpha forms, so
        # --fill-color "#00000000" passed validation and rendered
        # fully transparent (invisible) modules in SVG while PNG
        # dropped the alpha and rendered black. Only the documented
        # #RGB/#RRGGBB and colour names are accepted now.
        for bad in ("#00000000", "#abcd", "rgba(0,0,0,0)",
                    "rgb(255,0,0)", "hsl(0,100%,50%)"):
            with self.assertRaisesRegex(ValueError, "must be a hex colour"):
                qg.validate_color(bad, "--fill-color")
        self.assertEqual(qg.validate_color("DarkBlue", "--fill-color"),
                         "DarkBlue")
        out = self.dir / "invisible.svg"
        code, _, err = run_cli("--text", "hello", "--format", "svg",
                               "--fill-color", "#00000000",
                               "--out", str(out))
        self.assertEqual(code, 1, msg=err)
        self.assertIn("--fill-color must be a hex colour", err)
        self.assertFalse(out.exists())


class TestQrVersionAndEccBoost(unittest.TestCase):
    """--qr-version N / --ecc-boost (v1.12.0): QR size + EC control.

    --qr-version (not --version, which prints the tool version) fixes
    the code size 1-40; --ecc-boost raises error correction to the
    highest level that still fits in that same version.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_resolve_auto_and_boost(self):
        # https://example.com at M is version 2; Q still fits in
        # version 2, H would need version 3 — so boost lands on Q.
        self.assertEqual(
            qg.resolve_version_and_ec("https://example.com", "M"),
            (2, "M"))
        self.assertEqual(
            qg.resolve_version_and_ec("https://example.com", "M",
                                      ecc_boost=True),
            (2, "Q"))
        self.assertEqual(
            qg.resolve_version_and_ec("hello", "L", ecc_boost=True),
            (1, "H"))

    def test_resolve_fixed_version_boosts_within_it(self):
        self.assertEqual(
            qg.resolve_version_and_ec("hello", "L", qr_version=10,
                                      ecc_boost=True),
            (10, "H"))
        self.assertEqual(
            qg.resolve_version_and_ec("hello", "M", qr_version=5),
            (5, "M"))

    def test_boost_noop_at_h(self):
        self.assertEqual(
            qg.resolve_version_and_ec("hello", "H", ecc_boost=True),
            (1, "H"))

    def test_fixed_version_too_small_is_error(self):
        with self.assertRaisesRegex(ValueError, "does not fit in QR version 1"):
            qg.resolve_version_and_ec("x" * 100, "H", qr_version=1)
        out = self.dir / "small.png"
        with self.assertRaisesRegex(ValueError, "does not fit"):
            qg.generate_qr("x" * 100, str(out), 10, 4, "H", qr_version=1)
        self.assertFalse(out.exists())

    def test_qr_version_range_validated(self):
        for bad in (0, 41, -1, 1000):
            with self.assertRaisesRegex(ValueError, "between 1 and 40"):
                qg.validate_qr_version(bad)
            with self.assertRaisesRegex(ValueError, "between 1 and 40"):
                qg.generate_qr("hello", str(self.dir / "x.png"),
                               10, 4, "M", qr_version=bad)
        self.assertIsNone(qg.validate_qr_version(None))
        self.assertEqual(qg.validate_qr_version(40), 40)

    def test_generate_fixed_version_size(self):
        out = self.dir / "v5.png"
        version, _, size = qg.generate_qr(
            "hello", str(out), 10, 4, "M", qr_version=5)
        self.assertEqual(version, 5)
        # version 5 = 37 modules; (37 + 2*4) * 10 = 450 px
        self.assertEqual(size, "450x450 px")
        with Image.open(out) as img:
            self.assertEqual(img.size, (450, 450))

    def test_generate_ecc_boost_keeps_version(self):
        out = self.dir / "boost.png"
        version, _, size = qg.generate_qr(
            "https://example.com", str(out), 10, 4, "M", ecc_boost=True)
        self.assertEqual(version, 2)
        self.assertEqual(size, "330x330 px")

    def test_cli_ecc_boost_reports_raised_level(self):
        out = self.dir / "site.png"
        code, stdout, stderr = run_cli(
            "--url", "https://example.com", "--ecc-boost",
            "--out", str(out))
        self.assertEqual(code, 0)
        self.assertIn("version 2", stdout)
        self.assertIn("error correction Q", stdout)
        self.assertIn("M -> Q", stderr)
        self.assertTrue(out.exists())

    def test_cli_qr_version_and_range_error(self):
        out = self.dir / "v5.png"
        code, stdout, _ = run_cli("--text", "hello", "--qr-version", "5",
                                  "--out", str(out))
        self.assertEqual(code, 0)
        self.assertIn("version 5", stdout)
        code, _, stderr = run_cli("--text", "hello", "--qr-version", "41",
                                  "--out", str(self.dir / "bad.png"))
        self.assertEqual(code, 1)
        self.assertIn("--qr-version must be between 1 and 40", stderr)
        self.assertFalse((self.dir / "bad.png").exists())

    def test_cli_version_still_prints_tool_version(self):
        code, stdout, _ = run_cli("--version")
        self.assertEqual(code, 0)
        self.assertIn(qg.__version__, stdout)

    def test_cli_svg_qr_version(self):
        out = self.dir / "v5.svg"
        code, stdout, _ = run_cli("--text", "hello", "--qr-version", "5",
                                  "--format", "svg", "--out", str(out))
        self.assertEqual(code, 0)
        self.assertIn("45x45 modules", stdout)

    def test_batch_qr_version_and_boost_per_line(self):
        batch = self.dir / "batch.txt"
        batch.write_text("hello\nhttps://example.com\n", encoding="utf-8")
        out_dir = self.dir / "codes"
        code, stdout, _ = run_cli(
            "--batch", str(batch), "--out-dir", str(out_dir),
            "--qr-version", "2", "--ecc-boost")
        self.assertEqual(code, 0)
        lines = stdout.splitlines()
        self.assertEqual(len(lines), 2)
        # hello boosts M -> H in version 2; the URL only reaches Q.
        self.assertIn("error correction H", lines[0])
        self.assertIn("error correction Q", lines[1])
        self.assertTrue((out_dir / "qr-001.png").exists())
        self.assertTrue((out_dir / "qr-002.png").exists())

    def test_logo_with_ecc_boost_stays_h(self):
        logo = self.dir / "logo.png"
        _make_logo(logo)
        out = self.dir / "branded.png"
        code, stdout, _ = run_cli(
            "--text", "hello", "--logo", str(logo), "--ecc-boost",
            "--out", str(out))
        self.assertEqual(code, 0)
        self.assertIn("error correction H", stdout)


class TestPngSizeCap(unittest.TestCase):
    """Regression (v1.12.0): --box-size had no upper bound, so
    --box-size 100000 tried to allocate a ~2.9M-pixel-side image and
    hung instead of failing. PNG sides are now capped at
    MAX_PNG_SIDE; SVG (vector) is unaffected."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_huge_box_size_rejected_no_file(self):
        out = self.dir / "big.png"
        with self.assertRaisesRegex(ValueError, "max 10000x10000"):
            qg.generate_qr("hello", str(out), 100000, 4, "M")
        self.assertFalse(out.exists())

    def test_cli_huge_box_size_clean_error(self):
        out = self.dir / "big.png"
        code, _, stderr = run_cli("--text", "hello", "--box-size",
                                  "100000", "--out", str(out))
        self.assertEqual(code, 1)
        self.assertIn("would make a 2900000x2900000 px PNG", stderr)
        self.assertFalse(out.exists())

    def test_large_but_under_cap_still_works(self):
        out = self.dir / "poster.png"
        version, _, size = qg.generate_qr("hello", str(out), 100, 4, "M")
        self.assertEqual(size, "2900x2900 px")
        self.assertTrue(out.exists())

    def test_version_border_box_combo_over_cap_rejected(self):
        out = self.dir / "combo.png"
        with self.assertRaisesRegex(ValueError, "max 10000x10000"):
            qg.generate_qr("hello", str(out), 100, 32, "M",
                           qr_version=40)
        self.assertFalse(out.exists())

    def test_svg_ignores_box_size_cap(self):
        out = self.dir / "big.svg"
        version, _, size = qg.generate_qr(
            "hello", str(out), 100000, 4, "M", "svg")
        self.assertEqual(size, "29x29 modules")
        self.assertTrue(out.exists())


if __name__ == "__main__":
    unittest.main()


class TestCalendarPayload(unittest.TestCase):
    """--calendar SUMMARY --cal-start DT [--cal-end DT] ... (v1.10.0)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.logo = self.dir / "logo.png"
        _make_logo(self.logo)

    def tearDown(self):
        self.tmp.cleanup()

    def test_minimal_event(self):
        self.assertEqual(
            qg.build_calendar_payload("Team standup", "2026-12-25T10:00"),
            "BEGIN:VCALENDAR\nVERSION:2.0\n"
            "PRODID:-//qr-code-generator//EN\nBEGIN:VEVENT\n"
            "DTSTART:20261225T100000\nSUMMARY:Team standup\n"
            "END:VEVENT\nEND:VCALENDAR")

    def test_full_event(self):
        payload = qg.build_calendar_payload(
            "Team standup", "2026-12-25T10:00", end="2026-12-25T10:30",
            location="Room 3", description="Weekly sync, bring notes")
        self.assertIn("DTSTART:20261225T100000\n", payload)
        self.assertIn("DTEND:20261225T103000\n", payload)
        self.assertIn("SUMMARY:Team standup\n", payload)
        self.assertIn("LOCATION:Room 3\n", payload)
        self.assertIn("DESCRIPTION:Weekly sync\\, bring notes\n", payload)
        self.assertTrue(payload.startswith("BEGIN:VCALENDAR\nVERSION:2.0\n"))
        self.assertTrue(payload.endswith("END:VEVENT\nEND:VCALENDAR"))

    def test_datetime_forms(self):
        # Space instead of T, seconds, and a bare date (midnight).
        self.assertIn("DTSTART:20261225T100000\n",
                      qg.build_calendar_payload("E", "2026-12-25 10:00"))
        self.assertIn("DTSTART:20261225T100530\n",
                      qg.build_calendar_payload("E", "2026-12-25T10:05:30"))
        self.assertIn("DTSTART:20261225T000000\n",
                      qg.build_calendar_payload("E", "2026-12-25"))

    def test_values_are_ical_escaped(self):
        payload = qg.build_calendar_payload(
            "Party; bring cake, hats", "2026-12-25T10:00",
            location="Café; back room", description="Line one\nLine two")
        self.assertIn("SUMMARY:Party\\; bring cake\\, hats\n", payload)
        self.assertIn("LOCATION:Café\\; back room\n", payload)
        self.assertIn("DESCRIPTION:Line one\\nLine two\n", payload)

    def test_missing_start_rejected(self):
        with self.assertRaisesRegex(ValueError, "--cal-start is required"):
            qg.build_calendar_payload("Event", None)

    def test_bad_datetimes_rejected(self):
        for bad in ("tomorrow", "2026-13-25T10:00", "2026-12-25T25:00",
                    "2026-02-30T10:00", "2026-12-25T10:00Z", "10:00",
                    "2026/12/25 10:00", ""):
            with self.subTest(start=bad):
                with self.assertRaisesRegex(ValueError, "--cal-start"):
                    qg.build_calendar_payload("Event", bad)
        with self.assertRaisesRegex(ValueError, "--cal-end"):
            qg.build_calendar_payload("Event", "2026-12-25T10:00",
                                      end="not-a-date")

    def test_end_must_be_after_start(self):
        for bad_end in ("2026-12-25T10:00", "2026-12-25T09:59",
                        "2026-12-24T10:00"):
            with self.subTest(end=bad_end):
                with self.assertRaisesRegex(ValueError, "must be after"):
                    qg.build_calendar_payload("Event", "2026-12-25T10:00",
                                              end=bad_end)

    def test_empty_summary_rejected(self):
        for bad in ("", "   "):
            with self.assertRaisesRegex(ValueError, "must not be empty"):
                qg.build_calendar_payload(bad, "2026-12-25T10:00")

    def test_control_chars_rejected(self):
        with self.assertRaisesRegex(ValueError, "control"):
            qg.build_calendar_payload("Event\x01", "2026-12-25T10:00")
        with self.assertRaisesRegex(ValueError, "control"):
            qg.build_calendar_payload("Event", "2026-12-25T10:00",
                                      location="Room\x7f")

    def test_cli_calendar_end_to_end(self):
        out = str(self.dir / "standup.png")
        code, stdout, err = run_cli(
            "--calendar", "Team standup",
            "--cal-start", "2026-12-25T10:00",
            "--cal-end", "2026-12-25T10:30",
            "--cal-location", "Room 3",
            "--cal-description", "Weekly sync",
            "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        with Image.open(out) as img:
            img.verify()

    def test_cli_calendar_composes_with_svg_ec_and_colours(self):
        out = str(self.dir / "event.svg")
        code, stdout, err = run_cli(
            "--calendar", "Launch day",
            "--cal-start", "2026-12-25 09:00",
            "--format", "svg", "--error-correction", "H",
            "--fill-color", "#1a2b3c", "--back-color", "#f5f0e6",
            "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("QR code written", stdout)
        text = Path(out).read_text(encoding="utf-8").lower()
        self.assertIn("<svg", text)
        self.assertIn("#1a2b3c", text)
        self.assertIn("#f5f0e6", text)

    def test_cli_calendar_with_logo(self):
        out = str(self.dir / "event-logo.png")
        code, stdout, err = run_cli(
            "--calendar", "Launch day",
            "--cal-start", "2026-12-25T09:00",
            "--logo", str(self.logo), "--out", out)
        self.assertEqual(code, 0, msg=err)
        self.assertIn("raised to H", err)
        with Image.open(out) as img:
            img.verify()

    def test_cli_calendar_bad_input_exits_2(self):
        # Bad calendar input is an argument error (exit 2), not a
        # payload error (exit 1).
        cases = [
            (["--calendar", "Event"], "missing --cal-start"),
            (["--calendar", "Event", "--cal-start", "tomorrow"],
             "unparseable --cal-start"),
            (["--calendar", "Event", "--cal-start", "2026-12-25T10:00",
              "--cal-end", "2026-12-25T09:00"], "end before start"),
            (["--calendar", "   ", "--cal-start", "2026-12-25T10:00"],
             "empty summary"),
        ]
        for extra, what in cases:
            with self.subTest(what=what):
                code, _, err = run_cli(
                    *extra, "--out", str(self.dir / "x.png"))
                self.assertEqual(code, 2, msg=err)
                self.assertIn("error:", err)
                self.assertFalse((self.dir / "x.png").exists())

    def test_cli_cal_flags_need_calendar(self):
        for extra in (["--cal-start", "2026-12-25T10:00"],
                      ["--cal-end", "2026-12-25T10:00"],
                      ["--cal-location", "Room 3"],
                      ["--cal-description", "Notes"]):
            code, _, err = run_cli("--text", "hi", *extra,
                                   "--out", str(self.dir / "x.png"))
            self.assertEqual(code, 2, msg=err)
            self.assertIn("only apply with --calendar", err)

    def test_cli_calendar_conflicts_with_text_and_batch(self):
        code, _, err = run_cli("--calendar", "Event",
                               "--cal-start", "2026-12-25T10:00",
                               "--text", "hi",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2, msg=err)
        batch = self.dir / "payloads.txt"
        batch.write_text("hello\n", encoding="utf-8")
        code, _, err = run_cli("--batch", str(batch),
                               "--calendar", "Event",
                               "--cal-start", "2026-12-25T10:00")
        self.assertEqual(code, 2)
        self.assertIn("cannot be combined", err)


class TestQuietZone(unittest.TestCase):
    """--quiet-zone MODULES (v1.11.0): margin width around the code.

    Same setting as the older --border; default stays 4 modules.
    "hello" is a version-1 code (21 modules), so at the default
    box size 10 the PNG side is (21 + 2*quiet_zone) * 10 px.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.logo = self.dir / "logo.png"
        _make_logo(self.logo)

    def tearDown(self):
        self.tmp.cleanup()

    def test_resolve_quiet_zone(self):
        self.assertEqual(qg.resolve_quiet_zone(None, None), 4)
        self.assertEqual(qg.resolve_quiet_zone(2, None), 2)
        self.assertEqual(qg.resolve_quiet_zone(None, 8), 8)
        self.assertEqual(qg.resolve_quiet_zone(8, 8), 8)
        self.assertEqual(qg.resolve_quiet_zone(None, 0), 0)
        self.assertEqual(qg.resolve_quiet_zone(None, 32), 32)
        with self.assertRaisesRegex(ValueError, "disagree"):
            qg.resolve_quiet_zone(2, 8)
        for bad in (-1, 33, 1000):
            with self.assertRaisesRegex(ValueError, "between 0 and 32"):
                qg.resolve_quiet_zone(None, bad)

    def test_default_unchanged_and_matches_border_4(self):
        # No flag, --quiet-zone 4 and --border 4 must all produce the
        # exact same file as before --quiet-zone existed.
        outputs = []
        for name, extra in (("default.png", []),
                            ("qz4.png", ["--quiet-zone", "4"]),
                            ("border4.png", ["--border", "4"])):
            out = str(self.dir / name)
            code, _, err = run_cli("--text", "hello", *extra, "--out", out)
            self.assertEqual(code, 0, msg=err)
            outputs.append(Path(out).read_bytes())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[0], outputs[2])
        with Image.open(self.dir / "default.png") as img:
            self.assertEqual(img.size, (290, 290))

    def test_png_quiet_zone_widths(self):
        for qz, side in ((0, 210), (2, 250), (8, 370), (32, 850)):
            out = str(self.dir / f"qz{qz}.png")
            code, stdout, err = run_cli(
                "--text", "hello", "--quiet-zone", str(qz), "--out", out)
            self.assertEqual(code, 0, msg=err)
            self.assertIn(f"{side}x{side} px", stdout)
            with Image.open(out) as img:
                self.assertEqual(img.size, (side, side))
        # The finder pattern starts after the margin: with qz=8 the
        # corner is background and the first dark module sits at 8*10.
        img = Image.open(self.dir / "qz8.png").convert("RGB")
        self.assertEqual(img.getpixel((5, 5)), (255, 255, 255))
        self.assertEqual(img.getpixel((85, 85)), (0, 0, 0))
        # With qz=0 the finder pattern touches the edge.
        img = Image.open(self.dir / "qz0.png").convert("RGB")
        self.assertEqual(img.getpixel((5, 5)), (0, 0, 0))

    def test_svg_quiet_zone(self):
        out = str(self.dir / "qz8.svg")
        version, path, size = qg.generate_qr(
            "hello", out, 10, 4, "M", "svg", quiet_zone=8)
        self.assertEqual(size, "37x37 modules")  # 21 + 2*8
        self.assertIn("<svg", Path(path).read_text(encoding="utf-8"))
        code, stdout, err = run_cli(
            "--text", "hello", "--quiet-zone", "0", "--format", "svg",
            "--out", str(self.dir / "qz0.svg"))
        self.assertEqual(code, 0, msg=err)
        self.assertIn("21x21 modules", stdout)

    def test_batch_quiet_zone(self):
        batch = self.dir / "payloads.txt"
        batch.write_text("hello\nworld\n", encoding="utf-8")
        out_dir = str(self.dir / "codes")
        code, _, err = run_cli("--batch", str(batch), "--out-dir", out_dir,
                               "--quiet-zone", "0")
        self.assertEqual(code, 0, msg=err)
        for name in ("qr-001.png", "qr-002.png"):
            with Image.open(Path(out_dir) / name) as img:
                self.assertEqual(img.size, (210, 210))

    def test_quiet_zone_with_logo(self):
        out = str(self.dir / "branded.png")
        code, _, err = run_cli(
            "--text", "hello", "--quiet-zone", "8",
            "--logo", str(self.logo), "--out", out)
        self.assertEqual(code, 0, msg=err)
        with Image.open(out) as img:
            self.assertEqual(img.size, (370, 370))
            centre = img.convert("RGB").getpixel((185, 185))
        self.assertEqual(centre, (255, 0, 0))

    def test_quiet_zone_range_validated(self):
        for bad in ("-1", "33", "1000"):
            out = self.dir / "x.png"
            code, _, err = run_cli(
                "--text", "hello", "--quiet-zone", bad, "--out", str(out))
            self.assertEqual(code, 1, msg=err)
            self.assertIn("--quiet-zone/--border must be between 0 and 32",
                          err)
            self.assertFalse(out.exists())
        # --border gets the same ceiling (it was unbounded before).
        code, _, err = run_cli(
            "--text", "hello", "--border", "33",
            "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 1, msg=err)
        self.assertIn("between 0 and 32", err)
        with self.assertRaisesRegex(ValueError, "between 0 and 32"):
            qg.generate_qr("hello", str(self.dir / "x.png"), 10, 4, "M",
                           quiet_zone=33)

    def test_quiet_zone_and_border_must_agree(self):
        code, _, err = run_cli(
            "--text", "hello", "--border", "2", "--quiet-zone", "8",
            "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2, msg=err)
        self.assertIn("disagree", err)
        self.assertFalse((self.dir / "x.png").exists())
        # Agreeing values are fine.
        code, _, err = run_cli(
            "--text", "hello", "--border", "8", "--quiet-zone", "8",
            "--out", str(self.dir / "ok.png"))
        self.assertEqual(code, 0, msg=err)
        with Image.open(self.dir / "ok.png") as img:
            self.assertEqual(img.size, (370, 370))


class TestSameFillAndBackColor(unittest.TestCase):
    """Regression (v1.11.0): identical --fill-color/--back-color used
    to render a solid, invisible, unscannable square with exit 0 —
    including equivalent spellings like "white" vs "#fff"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_equivalent_spellings_rejected(self):
        for fill, back in (("white", "#fff"), ("#ffffff", "white"),
                           ("red", "#ff0000"), ("#abc", "#aabbcc"),
                           ("black", "black")):
            with self.subTest(fill=fill, back=back):
                with self.assertRaisesRegex(ValueError, "must differ"):
                    qg.validate_colors(fill, back)
                with self.assertRaisesRegex(ValueError, "must differ"):
                    qg.generate_qr("hello", str(self.dir / "x.png"),
                                   10, 4, "M", fill_color=fill,
                                   back_color=back)
        self.assertFalse((self.dir / "x.png").exists())

    def test_cli_same_colors_clean_error_no_file(self):
        out = self.dir / "invisible.png"
        code, _, err = run_cli(
            "--text", "hello", "--fill-color", "white",
            "--back-color", "#fff", "--out", str(out))
        self.assertEqual(code, 1, msg=err)
        self.assertIn("must differ", err)
        self.assertFalse(out.exists())

    def test_batch_same_colors_writes_nothing(self):
        batch = self.dir / "payloads.txt"
        batch.write_text("hello\nworld\n", encoding="utf-8")
        out_dir = self.dir / "codes"
        code, _, err = run_cli(
            "--batch", str(batch), "--out-dir", str(out_dir),
            "--fill-color", "#112233", "--back-color", "#112233")
        self.assertEqual(code, 1, msg=err)
        self.assertIn("must differ", err)
        self.assertFalse(out_dir.exists() and list(out_dir.glob("*.png")))

    def test_different_colors_still_ok(self):
        qg.validate_colors("#1a2b3c", "#f5f0e6")
        qg.validate_colors("black", "white")
        code, _, err = run_cli(
            "--text", "hello", "--fill-color", "#000",
            "--back-color", "#fff", "--out", str(self.dir / "ok.png"))
        self.assertEqual(code, 0, msg=err)


class TestBorderRadius(unittest.TestCase):
    """--border-radius FRACTION (v1.13.0): rounded dark modules in
    PNG and SVG, exposed corners only; 0 = square (the old output).
    Also regression: SVG colours used to land as invalid
    fill_color=/back_color= attributes, so every SVG rendered black
    on transparent whatever was asked for."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.logo = self.dir / "logo.png"
        _make_logo(self.logo)

    def tearDown(self):
        self.tmp.cleanup()

    def test_validate_range(self):
        for good in (0, 0.0, 0.25, 0.5):
            self.assertEqual(qg.validate_border_radius(good), good)
        for bad in (-0.1, 0.51, 1, float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "--border-radius"):
                qg.validate_border_radius(bad)

    def test_cli_out_of_range_exits_2_no_file(self):
        out = self.dir / "x.png"
        code, _, err = run_cli("--text", "hello", "--border-radius",
                               "0.6", "--out", str(out))
        self.assertEqual(code, 2, msg=err)
        self.assertIn("--border-radius must be between 0 and 0.5", err)
        self.assertFalse(out.exists())

    def test_rounded_corners_only_exposed(self):
        block = [[True, True], [True, True]]
        # Top-left module of a 2x2 block: only its outer corner rounds.
        self.assertEqual(qg._rounded_corners(block, 0, 0),
                         (True, False, False, False))
        self.assertEqual(qg._rounded_corners(block, 1, 1),
                         (False, False, True, False))
        self.assertEqual(qg._rounded_corners([[True]], 0, 0),
                         (True, True, True, True))

    def test_png_rounded_finder_corner(self):
        out = str(self.dir / "rounded.png")
        qg.generate_qr("hello", out, 10, 4, "M", border_radius=0.5)
        with Image.open(out) as img:
            img = img.convert("RGB")
            self.assertEqual(img.size, (290, 290))
            # Finder module (0,0) spans x/y 40..49: rounded corner is
            # background, centre stays dark, quiet zone untouched.
            # (near-white: the curve is antialiased)
            self.assertGreater(img.getpixel((40, 40))[0], 240)
            self.assertEqual(img.getpixel((45, 45)), (0, 0, 0))
            self.assertEqual(img.getpixel((5, 5)), (255, 255, 255))

    def test_png_default_is_square(self):
        out = str(self.dir / "square.png")
        qg.generate_qr("hello", out, 10, 4, "M")
        with Image.open(out) as img:
            self.assertEqual(img.convert("RGB").getpixel((40, 40)),
                             (0, 0, 0))

    def test_png_rounded_composes_colours_quiet_box_logo(self):
        out = str(self.dir / "branded.png")
        qg.generate_qr("hello", out, 20, 2, "M", border_radius=0.4,
                       fill_color="#1a2b3c", back_color="#f5f0e6",
                       logo_path=str(self.logo))
        with Image.open(out) as img:
            img = img.convert("RGB")
            self.assertEqual(img.size, (500, 500))  # (21+4)*20
            # Finder module at x/y 40..59, centre fill, corner back.
            self.assertEqual(img.getpixel((50, 50)), (26, 43, 60))
            corner = img.getpixel((40, 40))
            self.assertTrue(all(abs(a - b) <= 4 for a, b in
                                zip(corner, (245, 240, 230))), corner)
            self.assertEqual(img.getpixel((250, 250)), (255, 0, 0))

    def test_svg_rounded_path_and_colours(self):
        out = str(self.dir / "rounded.svg")
        qg.generate_qr("hello", out, 10, 4, "M", "svg",
                       border_radius=0.5, fill_color="#1a2b3c",
                       back_color="#f5f0e6")
        text = Path(out).read_text(encoding="utf-8")
        self.assertIn('<rect x="0" y="0" width="29" height="29" '
                      'fill="#f5f0e6"/>', text)
        self.assertIn("<path ", text)
        self.assertIn("A0.5 0.5", text)  # arc segments
        self.assertIn('fill="#1a2b3c"', text)
        self.assertNotIn("fill_color=", text)

    def test_svg_square_colours_actually_applied(self):
        # Regression: colours were invalid root attributes and the
        # modules rendered default black with no background at all.
        out = str(self.dir / "navy.svg")
        qg.generate_qr("hello", out, 10, 4, "M", "svg",
                       fill_color="#1a2b3c", back_color="#f5f0e6")
        text = Path(out).read_text(encoding="utf-8")
        self.assertIn('fill="#f5f0e6"', text)   # background rect
        self.assertIn('width="1" height="1" fill="#1a2b3c"', text)
        self.assertNotIn("fill_color=", text)
        self.assertNotIn("back_color=", text)
        self.assertNotIn("<path", text)  # radius 0: square rects

    def test_batch_rounded(self):
        batch = self.dir / "payloads.txt"
        batch.write_text("hello\nworld\n", encoding="utf-8")
        out_dir = self.dir / "codes"
        code, _, err = run_cli("--batch", str(batch), "--out-dir",
                               str(out_dir), "--format", "svg",
                               "--border-radius", "0.3")
        self.assertEqual(code, 0, msg=err)
        for name in ("qr-001.svg", "qr-002.svg"):
            text = (out_dir / name).read_text(encoding="utf-8")
            self.assertIn("<path ", text)
            self.assertIn("A0.3 0.3", text)


class TestPhoneAndWhatsappPayload(unittest.TestCase):
    """--phone / --whatsapp [--whatsapp-text] (v1.15.0)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_phone_payload_strips_separators_keeps_plus(self):
        self.assertEqual(qg.build_phone_payload("+1 555-010-2030"),
                         "tel:+15550102030")
        self.assertEqual(qg.build_phone_payload("(021) 123.4567"),
                         "tel:0211234567")
        # Short codes dial fine over tel:.
        self.assertEqual(qg.build_phone_payload("112"), "tel:112")

    def test_whatsapp_payload_digits_only(self):
        self.assertEqual(qg.build_whatsapp_payload("+1 555-010-2030"),
                         "https://wa.me/15550102030")
        self.assertEqual(
            qg.build_whatsapp_payload("+1 (555) 010.2030"),
            "https://wa.me/15550102030")

    def test_whatsapp_text_is_percent_encoded(self):
        self.assertEqual(
            qg.build_whatsapp_payload("+1 555-010-2030", "Hello!"),
            "https://wa.me/15550102030?text=Hello%21")
        # "&", "?", spaces and newlines must not break the link.
        self.assertEqual(
            qg.build_whatsapp_payload("15550102030",
                                      "Halo & apa kabar?\nBaik"),
            "https://wa.me/15550102030"
            "?text=Halo%20%26%20apa%20kabar%3F%0ABaik")
        # An empty text is no text, not a bare "?text=".
        self.assertEqual(qg.build_whatsapp_payload("15550102030", ""),
                         "https://wa.me/15550102030")

    def test_number_validation(self):
        for builder, flag in ((qg.build_phone_payload, "--phone"),
                              (qg.build_whatsapp_payload, "--whatsapp")):
            for bad in ("", "   ", "abc", "+62abc", "123*456", "123#456",
                        "123:456", "123;456", "123/456", "+", "++62",
                        "62+813", "-15550102030", "(62 813",
                        "62) 813(", "1" * 16):
                with self.subTest(flag=flag, number=bad):
                    with self.assertRaisesRegex(
                            ValueError,
                            "must be a phone number|must not be empty|"
                            "unbalanced|digits"):
                        builder(bad)

    def test_digit_count_bounds(self):
        # tel: floor is a 3-digit short code; wa.me needs a full
        # international number, so under 7 digits is rejected there
        # even though the same digits are fine for --phone.
        with self.assertRaisesRegex(ValueError, "3-15 digits"):
            qg.build_phone_payload("12")
        with self.assertRaisesRegex(ValueError, "7-15 digits"):
            qg.build_whatsapp_payload("123456")
        self.assertEqual(qg.build_whatsapp_payload("1234567"),
                         "https://wa.me/1234567")
        # E.164 ceiling: 15 digits ok, 16 rejected (both modes).
        self.assertEqual(qg.build_phone_payload("+" + "1" * 15),
                         "tel:+" + "1" * 15)
        with self.assertRaisesRegex(ValueError, "digits"):
            qg.build_whatsapp_payload("1" * 16)

    def test_cli_phone_and_whatsapp_end_to_end(self):
        for argv, name in (
                (("--phone", "+1 555-010-2030"), "call.png"),
                (("--whatsapp", "+1 555-010-2030",
                  "--whatsapp-text", "Hello!"), "wa.png")):
            out = str(self.dir / name)
            code, stdout, err = run_cli(*argv, "--out", out)
            self.assertEqual(code, 0, msg=err)
            self.assertIn("QR code written", stdout)
            with Image.open(out) as img:
                img.verify()

    def test_cli_bad_number_exits_2_no_file(self):
        for argv in (("--phone", "not-a-number"),
                     ("--phone", "12"),
                     ("--whatsapp", "+62-abc-defg"),
                     ("--whatsapp", "123")):
            with self.subTest(argv=argv):
                out = self.dir / "x.png"
                code, _, err = run_cli(*argv, "--out", str(out))
                self.assertEqual(code, 2, msg=err)
                self.assertIn("error:", err)
                self.assertFalse(out.exists())

    def test_cli_whatsapp_text_needs_whatsapp(self):
        for argv in (("--text", "hi", "--whatsapp-text", "Hello"),
                     ("--phone", "+15550102030",
                      "--whatsapp-text", "Hello")):
            with self.subTest(argv=argv):
                code, _, err = run_cli(*argv, "--out",
                                       str(self.dir / "x.png"))
                self.assertEqual(code, 2)
                self.assertIn(
                    "--whatsapp-text only applies with --whatsapp", err)

    def test_cli_phone_whatsapp_conflict_with_other_modes(self):
        for argv in (("--phone", "+15550102030", "--text", "hi"),
                     ("--whatsapp", "15550102030",
                      "--phone", "+15550102030"),
                     ("--whatsapp", "15550102030", "--sms", "+62")):
            with self.subTest(argv=argv):
                code, _, err = run_cli(*argv, "--out",
                                       str(self.dir / "x.png"))
                self.assertEqual(code, 2)
                self.assertIn("not allowed with", err)
        batch = self.dir / "payloads.txt"
        batch.write_text("hello\n", encoding="utf-8")
        for flag in ("--phone", "--whatsapp"):
            code, _, err = run_cli("--batch", str(batch),
                                   flag, "+15550102030")
            self.assertEqual(code, 2)
            self.assertIn("cannot be combined", err)


class TestCalendarYearZeroPadding(unittest.TestCase):
    """Regression (v1.15.0): strftime %Y is not zero-padded below
    year 1000, so DTSTART for 0999-01-02 came out as the invalid
    7-digit date 9990102 instead of 09990102."""

    def test_year_below_1000_is_zero_padded(self):
        payload = qg.build_calendar_payload(
            "Old", "0999-01-02T03:04", end="0999-01-02T04:05:06")
        self.assertIn("DTSTART:09990102T030400", payload)
        self.assertIn("DTEND:09990102T040506", payload)

    def test_modern_year_unchanged(self):
        payload = qg.build_calendar_payload("Now", "2026-12-25T10:00")
        self.assertIn("DTSTART:20261225T100000", payload)


class TestCryptoPaymentPayload(unittest.TestCase):
    """--bitcoin (BIP21) / --ethereum (EIP-681) (v1.16.0), plus the
    WhatsApp leading-zero regression fix."""

    BTC_LEGACY = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
    BTC_P2SH = "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"
    BTC_BECH32 = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
    BTC_TAPROOT = "bc1p5d7rjq7g6rdk2yhzks9smlaqtedr4dekq08ge8ztwac72sfr9rusxg3297"
    ETH = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
    USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bitcoin_bare_and_full(self):
        self.assertEqual(qg.build_bitcoin_payload(self.BTC_LEGACY),
                         f"bitcoin:{self.BTC_LEGACY}")
        self.assertEqual(
            qg.build_bitcoin_payload(self.BTC_P2SH, amount="0.1000",
                                     label="Coffee & Co",
                                     message="Table 5?"),
            f"bitcoin:{self.BTC_P2SH}?amount=0.1"
            "&label=Coffee%20%26%20Co&message=Table%205%3F")

    def test_bitcoin_address_forms(self):
        for addr in (self.BTC_BECH32, self.BTC_TAPROOT,
                     "tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx",
                     self.BTC_BECH32.upper()):
            with self.subTest(addr=addr):
                self.assertEqual(qg.build_bitcoin_payload(addr),
                                 f"bitcoin:{addr}")

    def test_bitcoin_bad_addresses_rejected(self):
        for bad in ("", "  ", "not-an-address",
                    # One character off: checksum must catch it.
                    "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNb",
                    "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t5",
                    # Mixed-case bech32 is invalid (BIP173).
                    "bc1Qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",
                    # Base58 excludes 0, O, I, l.
                    "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfN0"):
            with self.subTest(addr=bad):
                with self.assertRaisesRegex(ValueError, "--bitcoin"):
                    qg.build_bitcoin_payload(bad)

    def test_bitcoin_amount_validation(self):
        self.assertIn("amount=0.00000001", qg.build_bitcoin_payload(
            self.BTC_BECH32, amount="0.00000001"))  # 1 satoshi
        for bad in ("0", "0.0", "-1", "+1", "1e-3", "1,000", ".5",
                    "0.000000001",  # below satoshi precision
                    "21000001", "abc", ""):
            with self.subTest(amount=bad):
                with self.assertRaisesRegex(ValueError, "--btc-amount"):
                    qg.build_bitcoin_payload(self.BTC_BECH32, amount=bad)
        with self.assertRaisesRegex(ValueError, "--btc-label"):
            qg.build_bitcoin_payload(self.BTC_BECH32, label="  ")

    def test_ethereum_native(self):
        self.assertEqual(qg.build_ethereum_payload(self.ETH),
                         f"ethereum:{self.ETH}")
        # 0.01 ETH = 10^16 wei, converted exactly (no float).
        self.assertEqual(
            qg.build_ethereum_payload(self.ETH, amount="0.01"),
            f"ethereum:{self.ETH}?value=10000000000000000")
        self.assertEqual(
            qg.build_ethereum_payload(self.ETH, amount="1.5",
                                      chain_id="8453"),
            f"ethereum:{self.ETH}@8453?value=1500000000000000000")

    def test_ethereum_erc20_transfer(self):
        self.assertEqual(
            qg.build_ethereum_payload(self.ETH, amount="25",
                                      chain_id="137", token=self.USDC,
                                      token_decimals=6),
            f"ethereum:{self.USDC}@137/transfer?address={self.ETH}"
            "&uint256=25000000")
        # No amount: wallet prompts for it. Default decimals = 18.
        self.assertEqual(
            qg.build_ethereum_payload(self.ETH, token=self.USDC),
            f"ethereum:{self.USDC}/transfer?address={self.ETH}")
        self.assertIn("uint256=2000000000000000000",
                      qg.build_ethereum_payload(self.ETH, amount="2",
                                                token=self.USDC))

    def test_ethereum_validation(self):
        for bad in ("", "d8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
                    "0x1234", "0x" + "g" * 40, self.ETH + "00"):
            with self.subTest(addr=bad):
                with self.assertRaisesRegex(ValueError, "--ethereum"):
                    qg.build_ethereum_payload(bad)
        for kwargs, flag in (
                ({"amount": "0"}, "--eth-amount"),
                ({"amount": "0.0000000000000000001"}, "--eth-amount"),
                ({"chain_id": "0"}, "--eth-chain-id"),
                ({"chain_id": "-1"}, "--eth-chain-id"),
                ({"chain_id": "mainnet"}, "--eth-chain-id"),
                ({"token": "0x1234"}, "--eth-token"),
                ({"token": self.USDC, "token_decimals": 37},
                 "--eth-token-decimals"),
                ({"token_decimals": 6}, "--eth-token-decimals")):
            with self.subTest(kwargs=kwargs):
                with self.assertRaisesRegex(ValueError, flag):
                    qg.build_ethereum_payload(self.ETH, **kwargs)

    def test_cli_crypto_end_to_end(self):
        for argv, name in (
                (("--bitcoin", self.BTC_BECH32, "--btc-amount", "0.001",
                  "--btc-label", "Coffee"), "btc.png"),
                (("--ethereum", self.ETH, "--eth-amount", "0.01"),
                 "eth.png")):
            out = str(self.dir / name)
            code, stdout, err = run_cli(*argv, "--out", out)
            self.assertEqual(code, 0, msg=err)
            self.assertIn("QR code written", stdout)
            with Image.open(out) as img:
                img.verify()

    def test_cli_crypto_bad_input_exits_2(self):
        for argv in (("--bitcoin", "not-an-address"),
                     ("--bitcoin", self.BTC_BECH32,
                      "--btc-amount", "-1"),
                     ("--ethereum", "0x1234"),
                     ("--ethereum", self.ETH, "--eth-chain-id", "0")):
            with self.subTest(argv=argv):
                code, _, err = run_cli(*argv, "--out",
                                       str(self.dir / "x.png"))
                self.assertEqual(code, 2, msg=err)
                self.assertFalse((self.dir / "x.png").exists())

    def test_cli_crypto_flags_need_their_source(self):
        for argv, needle in (
                (("--text", "hi", "--btc-amount", "0.1"),
                 "only apply with --bitcoin"),
                (("--ethereum", self.ETH, "--btc-label", "x"),
                 "only apply with --bitcoin"),
                (("--text", "hi", "--eth-amount", "0.1"),
                 "only apply with --ethereum"),
                (("--bitcoin", self.BTC_BECH32, "--eth-token", self.USDC),
                 "only apply with --ethereum"),
                (("--text", "hi", "--eth-token-decimals", "6"),
                 "only apply with --ethereum")):
            with self.subTest(argv=argv):
                code, _, err = run_cli(*argv, "--out",
                                       str(self.dir / "x.png"))
                self.assertEqual(code, 2, msg=err)
                self.assertIn(needle, err)

    def test_cli_crypto_conflicts_with_other_modes(self):
        for argv in (("--bitcoin", self.BTC_BECH32, "--text", "hi"),
                     ("--ethereum", self.ETH, "--bitcoin", self.BTC_BECH32)):
            code, _, err = run_cli(*argv, "--out", str(self.dir / "x.png"))
            self.assertEqual(code, 2, msg=err)
            self.assertIn("not allowed with", err)
        batch = self.dir / "payloads.txt"
        batch.write_text("hello\n", encoding="utf-8")
        for flag, value in (("--bitcoin", self.BTC_BECH32),
                            ("--ethereum", self.ETH)):
            code, _, err = run_cli("--batch", str(batch), flag, value)
            self.assertEqual(code, 2, msg=err)
            self.assertIn("cannot be combined", err)

    def test_whatsapp_leading_zero_rejected(self):
        # Regression: a local number with its trunk 0 (0812...) used
        # to encode https://wa.me/0812..., which WhatsApp rejects;
        # wa.me needs the country code instead of the 0.
        for bad in ("081234567890", "+081234567890", "0 812-3456-7890"):
            with self.subTest(number=bad):
                with self.assertRaisesRegex(ValueError, "country code"):
                    qg.build_whatsapp_payload(bad)
        self.assertEqual(qg.build_whatsapp_payload("6281234567890"),
                         "https://wa.me/6281234567890")
        code, _, err = run_cli("--whatsapp", "081234567890",
                               "--out", str(self.dir / "x.png"))
        self.assertEqual(code, 2)
        self.assertIn("country code", err)
