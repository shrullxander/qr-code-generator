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
        self.assertEqual(qg.build_sms_payload("+6281382842626"),
                         "SMSTO:+6281382842626")

    def test_number_kept_verbatim(self):
        # Spaces, dashes and parentheses are dialling separators: the
        # number is kept as given, so what is typed is what is dialled.
        self.assertEqual(qg.build_sms_payload("+62 813-8284-2626"),
                         "SMSTO:+62 813-8284-2626")
        self.assertEqual(qg.build_sms_payload("(021) 123-4567"),
                         "SMSTO:(021) 123-4567")

    def test_body_is_percent_encoded(self):
        self.assertEqual(
            qg.build_sms_payload("+62 813-8284-2626", "Hello!"),
            "SMSTO:+62 813-8284-2626:Hello%21")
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
            "--sms", "+62 813-8284-2626", "--sms-body", "Hello!",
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
            "--sms", "+62 813-8284-2626", "--sms-body", "Hi",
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
            "--sms", "+62 813-8284-2626", "--sms-body", "Hi",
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
