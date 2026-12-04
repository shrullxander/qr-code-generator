#!/usr/bin/env python3
"""qr-code-generator — generate a QR code PNG or SVG from text, a URL, or WiFi credentials.

Usage:
    python qr_generator.py --text "Hello, world!" --out hello.png
    python qr_generator.py --url https://example.com --out site.png
    python qr_generator.py --wifi "My Network" --password "s3cr3t!" --auth WPA --out wifi.png
    python qr_generator.py --text "Hello, world!" --format svg --out hello.svg
    python qr_generator.py --url https://example.com --error-correction H --out sturdy.png
    python qr_generator.py --text "Hello, world!" --ec h --out hello.png  # --ec, lowercase ok

Requires Python 3.10+ and the packages in requirements.txt (qrcode, Pillow).
"""

from __future__ import annotations

import argparse
import os
import sys

import qrcode
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q
from qrcode.exceptions import DataOverflowError
from qrcode.image.svg import SvgImage

__version__ = "1.2.0"

ERROR_CORRECTION_LEVELS = {
    "L": ERROR_CORRECT_L,  # ~7% of codewords can be restored
    "M": ERROR_CORRECT_M,  # ~15% (default)
    "Q": ERROR_CORRECT_Q,  # ~25%
    "H": ERROR_CORRECT_H,  # ~30%
}

AUTH_TYPES = ("WPA", "WEP", "NOPASS")

# WPA passphrases are 8-63 ASCII characters. A WEP key is 5 or 13 ASCII
# characters, or 10 or 26 hex digits (the 64-bit / 128-bit key forms).
WEP_ASCII_LENGTHS = (5, 13)
WEP_HEX_LENGTHS = (10, 26)


def _reject_control_chars(value: str, what: str) -> None:
    """Reject control characters: the WIFI: format has no escaping for them,
    so a newline (or similar) smuggled into an SSID/password would produce
    a malformed payload that scanners parse unpredictably."""
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValueError(f"{what} must not contain control characters")


def validate_wifi_password(password: str, auth: str) -> None:
    """Reject passwords the WiFi standard itself would reject, so the tool
    never emits a QR code a phone cannot join with."""
    if auth == "WPA":
        if not 8 <= len(password) <= 63:
            raise ValueError(
                "WPA password must be 8-63 characters "
                f"(got {len(password)}); a shorter passphrase cannot join "
                "a WPA network"
            )
    elif auth == "WEP":
        if len(password) in WEP_ASCII_LENGTHS:
            return
        if len(password) in WEP_HEX_LENGTHS and all(
            ch in "0123456789abcdefABCDEF" for ch in password
        ):
            return
        raise ValueError(
            "WEP password must be 5 or 13 ASCII characters, or 10 or 26 "
            f"hex digits (got {len(password)} characters)"
        )


def escape_wifi_value(value: str) -> str:
    """Escape characters that are special in the WiFi QR payload format.

    Per the de-facto WIFI: URI scheme, the characters ``\\ ; , : "`` inside
    the SSID or password must be backslash-escaped.
    """
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace(":", "\\:")
        .replace('"', '\\"')
    )


def build_wifi_payload(ssid: str, password: str | None, auth: str) -> str:
    """Build a ``WIFI:T:...;S:...;P:...;;`` payload for a WiFi QR code."""
    auth = auth.upper()
    if auth not in AUTH_TYPES:
        raise ValueError(f"invalid auth type {auth!r}; expected one of: {', '.join(AUTH_TYPES)}")
    if not ssid or not ssid.strip():
        raise ValueError("WiFi SSID must not be empty")
    if len(ssid) > 32:
        raise ValueError(f"WiFi SSID must be at most 32 characters (got {len(ssid)})")
    _reject_control_chars(ssid, "WiFi SSID")
    if auth == "NOPASS":
        # No password field for open networks; ignore any --password given.
        return f"WIFI:T:nopass;S:{escape_wifi_value(ssid)};;"
    if password is None or password == "":
        raise ValueError(f"--password is required for auth type {auth!r}")
    _reject_control_chars(password, "WiFi password")
    validate_wifi_password(password, auth)
    return (
        f"WIFI:T:{auth};S:{escape_wifi_value(ssid)};"
        f"P:{escape_wifi_value(password)};;"
    )


def normalise_url(url: str) -> str:
    """Ensure a URL carries a scheme so scanners open it as a web link."""
    if "://" not in url:
        print("note: no scheme in URL, assuming https://", file=sys.stderr)
        return "https://" + url
    return url


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qr_generator.py",
        description="Generate a QR code PNG or SVG from text, a URL, or WiFi credentials.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--text", metavar="TEXT", help="plain text to encode")
    source.add_argument("--url", metavar="URL", help="URL to encode")
    source.add_argument("--wifi", metavar="SSID", help="WiFi network name (SSID) to encode")

    parser.add_argument("--password", metavar="PASSWORD", default=None,
                        help="WiFi password (required with --wifi unless --auth nopass)")
    parser.add_argument("--auth", metavar="TYPE", default="WPA", type=str.upper,
                        choices=AUTH_TYPES,
                        help="WiFi security type: WPA, WEP or nopass (default: WPA)")
    parser.add_argument("--out", metavar="PATH", default="qr.png",
                        help="output path (default: qr.png; extension is adjusted to "
                             "match --format when it does not already)")
    parser.add_argument("--format", metavar="FORMAT", default="png",
                        choices=("png", "svg"),
                        help="output format: png (default) or svg (scalable vector)")
    parser.add_argument("--svg", action="store_const", const="svg", dest="format",
                        help="shorthand for --format svg")
    parser.add_argument("--box-size", "--size", dest="box_size", metavar="PX",
                        type=int, default=10,
                        help="pixels per QR module for PNG output (default: 10; "
                             "ignored for SVG, which scales freely)")
    parser.add_argument("--border", metavar="MODULES", type=int, default=4,
                        help="quiet-zone width in modules, minimum 4 recommended (default: 4)")
    parser.add_argument("--error-correction", "--ec", metavar="LEVEL", default="M",
                        type=str.upper, choices=list(ERROR_CORRECTION_LEVELS),
                        help="error correction level: L, M, Q or H "
                             "(default: M; lowercase accepted)")
    return parser


def resolve_payload(args: argparse.Namespace) -> str:
    if args.text is not None:
        if not args.text:
            raise ValueError("--text must not be empty")
        return args.text
    if args.url is not None:
        if not args.url.strip():
            raise ValueError("--url must not be empty")
        return normalise_url(args.url.strip())
    # --wifi
    return build_wifi_payload(args.wifi, args.password, args.auth)


def resolve_output_path(out_path: str, fmt: str) -> str:
    """Make the output filename match the requested format.

    If the user asked for SVG but gave a ``.png`` name (or the default
    ``qr.png``), swap the extension to ``.svg`` so the file contents and
    the filename agree. An explicitly ``.svg`` name is left untouched.
    """
    if fmt == "svg" and not out_path.lower().endswith(".svg"):
        return os.path.splitext(out_path)[0] + ".svg"
    if fmt == "png" and out_path.lower().endswith(".svg"):
        return os.path.splitext(out_path)[0] + ".png"
    return out_path


def generate_qr(payload: str, out_path: str, box_size: int, border: int,
                error_correction: str, fmt: str = "png") -> tuple[int, str, str]:
    """Render *payload* as a QR code in PNG or SVG format.

    Returns ``(version, resolved_output_path, size_description)`` where the
    size is ``"<px>x<px> px"`` for PNG and ``"<n>x<n> modules"`` for SVG.
    """
    if box_size < 1:
        raise ValueError("--box-size/--size must be at least 1")
    if border < 0:
        raise ValueError("--border must be 0 or greater")
    if fmt not in ("png", "svg"):
        raise ValueError(f"unsupported format {fmt!r}; expected 'png' or 'svg'")

    out_path = resolve_output_path(out_path, fmt)

    qr = qrcode.QRCode(
        version=None,  # auto-select the smallest version that fits
        error_correction=ERROR_CORRECTION_LEVELS[error_correction],
        box_size=box_size,
        border=border,
    )
    qr.add_data(payload)
    try:
        qr.make(fit=True)
    except DataOverflowError:
        raise ValueError(
            "data is too large to fit in a QR code "
            f"(error correction {error_correction}); shorten the input or "
            "use a lower error correction level"
        ) from None
    except ValueError:
        # qrcode 8.x raises plain ValueError ("Invalid version (was 41,
        # expected 1 to 40)") instead of DataOverflowError once the payload
        # exceeds even version 40; same situation, same friendly message.
        raise ValueError(
            "data is too large to fit in a QR code "
            f"(error correction {error_correction}); shorten the input or "
            "use a lower error correction level"
        ) from None

    parent = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(parent, exist_ok=True)
    if fmt == "svg":
        # Vector output: one <rect> per dark module, scalable to any size.
        # SvgImage ignores box_size (each module is 1 unit); --box-size
        # therefore only affects PNG.
        img = qr.make_image(fill_color="black", back_color="white",
                            image_factory=SvgImage)
        img.save(out_path)
        side = qr.modules_count + 2 * border
        return qr.version, out_path, f"{side}x{side} modules"

    img = qr.make_image(fill_color="black", back_color="white")
    img.save(out_path)
    return qr.version, out_path, f"{img.size[0]}x{img.size[1]} px"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        payload = resolve_payload(args)
        version, out_path, size = generate_qr(
            payload, args.out, args.box_size, args.border,
            args.error_correction, args.format,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write {args.out!r}: {exc.strerror or exc}", file=sys.stderr)
        return 1

    print(f"QR code written to {out_path} "
          f"(version {version}, {size}, {args.format.upper()}, "
          f"error correction {args.error_correction})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
