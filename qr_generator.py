#!/usr/bin/env python3
"""qr-code-generator — generate a QR code PNG or SVG from text, a URL, or WiFi credentials.

Usage:
    python qr_generator.py --text "Hello, world!" --out hello.png
    python qr_generator.py --url https://example.com --out site.png
    python qr_generator.py --wifi "My Network" --password "s3cr3t!" --auth WPA --out wifi.png
    python qr_generator.py --wifi "Hidden Net" --password "s3cr3t!" --wifi-hidden --out wifi-hidden.png
    python qr_generator.py --contact "Ada Lovelace" --contact-phone "+44 20 7946 0958" --contact-email ada@example.com --out ada-mecard.png
    python qr_generator.py --email hello@example.com --email-subject "Hi" --email-body "Hello!" --out mail.png
    python qr_generator.py --sms "+1 555-010-2030" --sms-body "Hello!" --out sms.png
    python qr_generator.py --phone "+1 555-010-2030" --out call.png
    python qr_generator.py --whatsapp "+1 555-010-2030" --whatsapp-text "Hello!" --out wa.png
    python qr_generator.py --bitcoin bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4 --btc-amount 0.001 --btc-label "Coffee" --out btc.png
    python qr_generator.py --ethereum 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 --eth-amount 0.01 --out eth.png
    python qr_generator.py --ethereum 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 --eth-token 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48 --eth-token-decimals 6 --eth-amount 25 --out usdc.png
    python qr_generator.py --geo "37.7749,-122.4194" --out sf.png
    python qr_generator.py --geo "37.7749,-122.4194" --geo-label "San Francisco" --out sf.png
    python qr_generator.py --vcard "Ada Lovelace" --vcard-phone "+44 20 7946 0958" --vcard-email ada@example.com --vcard-org "Analytical Engines" --out ada.png
    python qr_generator.py --calendar "Team standup" --cal-start 2026-12-25T10:00 --cal-end 2026-12-25T10:30 --cal-location "Room 3" --out standup.png
    python qr_generator.py --text "Hello, world!" --format svg --out hello.svg
    python qr_generator.py --url https://example.com --error-correction H --out sturdy.png
    python qr_generator.py --text "Hello, world!" --ec h --out hello.png  # --ec, lowercase ok
    python qr_generator.py --text "Hello, world!" --logo logo.png --out branded.png
    python qr_generator.py --url https://example.com --logo logo.png --logo-size 25 --out site.png
    python qr_generator.py --text "Hello, world!" --fill-color "#1a2b3c" --back-color "#f5f0e6" --out navy.png
    python qr_generator.py --text "Hello, world!" --quiet-zone 8 --out padded.png
    python qr_generator.py --batch payloads.txt --out-dir codes/
    python qr_generator.py --batch payloads.txt --format svg --out-dir codes/
    python qr_generator.py --text "Hello, world!" --qr-version 5 --out hello.png
    python qr_generator.py --url https://example.com --ecc-boost --out site.png
    python qr_generator.py --text "Hello, world!" --border-radius 0.5 --out rounded.png
    python qr_generator.py --text "Hello, world!" --border-radius 0.3 --format svg --out rounded.svg

Requires Python 3.10+ and the packages in requirements.txt (qrcode, Pillow).
"""

from __future__ import annotations

import argparse
import hashlib
import math
import os
import re
import sys
from datetime import datetime
from urllib.parse import quote

import qrcode
from PIL import Image, ImageColor, ImageDraw
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q
from qrcode.exceptions import DataOverflowError

__version__ = "1.16.0"

# Quiet-zone (margin) width around the code, in modules. The QR spec
# recommends 4; 0 is allowed for tight layouts (the surrounding page
# then has to supply the margin), and 32 is a generous ceiling — a
# wider margin than the smallest code itself is never useful and an
# unbounded value would just allocate a huge image.
DEFAULT_QUIET_ZONE = 4
MAX_QUIET_ZONE = 32

# --border-radius is the corner radius of each dark module, as a
# fraction of the module size: 0 (the default) is the classic square
# module, 0.5 makes an isolated module a circle. Only corners where
# both neighbouring modules are light are rounded, so connected
# modules (the finder patterns included) keep their shared edges and
# the code stays structurally intact.
MAX_BORDER_RADIUS = 0.5

ERROR_CORRECTION_LEVELS = {
    "L": ERROR_CORRECT_L,  # ~7% of codewords can be restored
    "M": ERROR_CORRECT_M,  # ~15% (default)
    "Q": ERROR_CORRECT_Q,  # ~25%
    "H": ERROR_CORRECT_H,  # ~30%
}

# Error-correction levels weakest to strongest, for --ecc-boost.
ERROR_CORRECTION_ORDER = ("L", "M", "Q", "H")

# Largest PNG side this tool will render, in pixels. --box-size used
# to be unbounded above, so --box-size 100000 tried to allocate a
# ~2.9-million-pixel-side image and hung/OOMed instead of failing.
# 10000x10000 is already far beyond print needs (a version-40 code at
# box-size 40); SVG output is vector and has no such cap.
MAX_PNG_SIDE = 10000

AUTH_TYPES = ("WPA", "WEP", "NOPASS")

# A colour is a hex value (#RGB or #RRGGBB) or a colour name Pillow
# knows ("red", "darkblue", ...). Names are checked against
# Pillow's colour map so a typo fails here with a clear message
# instead of surfacing as a Pillow error (PNG) or silently landing
# verbatim in the file (SVG, which never validates colour strings
# itself). Deliberately NOT "whatever ImageColor.getrgb accepts":
# getrgb also parses alpha forms (#RGBA, #RRGGBBAA, rgba(...)), and
# --fill-color "#00000000" used to pass validation, then render
# fully transparent (invisible, unscannable) modules in SVG while
# PNG dropped the alpha and rendered black.
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

# URI schemes that never take "//" after the colon: tel:+1, mailto:a@b,
# sms:, magnet:?xt=..., geo:.., bitcoin:.., ... normalise_url() leaves
# these alone instead of prepending https:// (see there for the
# host:port rule that keeps example.com:8080 getting https://).
_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):(.*)$", re.DOTALL)
_BARE_SCHEMES = frozenset({
    "tel", "sms", "smsto", "mailto", "magnet", "bitcoin", "ethereum",
    "geo", "facetime", "sip", "skype",
})


def validate_color(value: str, flag: str) -> str:
    """Check *value* is a usable QR colour; return it unchanged.

    Raises ValueError with a plain-language message for anything that
    is neither a hex colour nor a colour name Pillow recognises.
    """
    if _HEX_COLOR_RE.match(value):
        return value
    if value.lower() in ImageColor.colormap:
        return value
    raise ValueError(
        f"{flag} must be a hex colour like #1a2b3c (or #abc) or a "
        f"colour name like 'red' (got {value!r})"
    )


def _color_rgb(value: str) -> tuple[int, int, int]:
    """Normalise a validated colour to an (r, g, b) tuple, so
    equivalent spellings ("white", "#fff", "#ffffff") compare equal."""
    if _HEX_COLOR_RE.match(value):
        digits = value[1:]
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        return (int(digits[0:2], 16), int(digits[2:4], 16),
                int(digits[4:6], 16))
    return ImageColor.getrgb(value)[:3]


def validate_colors(fill_color: str, back_color: str) -> None:
    """Validate the colour pair: each colour on its own, and that the
    two actually differ. Identical fill/background colours (including
    equivalent spellings like "white" vs "#fff") used to render a
    solid, invisible, unscannable square with no error."""
    validate_color(fill_color, "--fill-color")
    validate_color(back_color, "--back-color")
    if _color_rgb(fill_color) == _color_rgb(back_color):
        raise ValueError(
            f"--fill-color and --back-color must differ (both are "
            f"{fill_color!r} / {back_color!r}); identical colours "
            "produce an invisible, unscannable code"
        )


def validate_quiet_zone(value: int) -> int:
    """Check a quiet-zone width; return it unchanged.

    0..MAX_QUIET_ZONE modules (the QR spec recommends 4). Raises
    ValueError naming both spellings of the flag.
    """
    if not 0 <= value <= MAX_QUIET_ZONE:
        raise ValueError(
            f"--quiet-zone/--border must be between 0 and "
            f"{MAX_QUIET_ZONE} modules (got {value}); the QR spec "
            "recommends 4"
        )
    return value


def resolve_quiet_zone(border: int | None,
                       quiet_zone: int | None) -> int:
    """Effective quiet-zone width from --border / --quiet-zone.

    The two flags are spellings of the same setting: either may be
    given, both may be given if they agree, and neither means the
    default of 4 modules (the pre---quiet-zone behaviour).
    """
    if border is not None and quiet_zone is not None and border != quiet_zone:
        raise ValueError(
            f"--quiet-zone {quiet_zone} and --border {border} disagree; "
            "they set the same margin — pass only one"
        )
    value = quiet_zone if quiet_zone is not None else border
    if value is None:
        value = DEFAULT_QUIET_ZONE
    return validate_quiet_zone(value)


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


def build_wifi_payload(ssid: str, password: str | None, auth: str,
                       hidden: bool = False) -> str:
    """Build a ``WIFI:T:...;S:...;P:...;;`` payload for a WiFi QR code.

    With *hidden* the payload carries ``H:true`` (the de-facto
    hidden-SSID field), so the phone probes for the network by name
    instead of waiting to see it broadcast; without it the payload
    is byte-for-byte the historical one.
    """
    auth = auth.upper()
    if auth not in AUTH_TYPES:
        raise ValueError(f"invalid auth type {auth!r}; expected one of: {', '.join(AUTH_TYPES)}")
    if not ssid or not ssid.strip():
        raise ValueError("WiFi SSID must not be empty")
    # The WiFi limit is 32 *bytes* (octets), not 32 characters: a
    # multibyte SSID (e.g. emoji) can exceed it while len(ssid) stays
    # small. Counting characters used to accept a 17-emoji SSID (68
    # bytes) that no access point will broadcast.
    if len(ssid.encode("utf-8")) > 32:
        raise ValueError(
            f"WiFi SSID must be at most 32 bytes in UTF-8 "
            f"(got {len(ssid.encode('utf-8'))} bytes for "
            f"{len(ssid)} characters)"
        )
    _reject_control_chars(ssid, "WiFi SSID")
    hidden_field = "H:true;" if hidden else ""
    if auth == "NOPASS":
        # No password field for open networks; ignore any --password given.
        return f"WIFI:T:nopass;S:{escape_wifi_value(ssid)};{hidden_field};"
    if password is None or password == "":
        raise ValueError(f"--password is required for auth type {auth!r}")
    _reject_control_chars(password, "WiFi password")
    validate_wifi_password(password, auth)
    return (
        f"WIFI:T:{auth};S:{escape_wifi_value(ssid)};"
        f"P:{escape_wifi_value(password)};{hidden_field};"
    )


def _validate_email_address(address: str, flag: str = "--email") -> str:
    """Check *address* looks like an email address; return it stripped.

    One ``@``, non-empty local and domain parts, a dot in the domain,
    no whitespace or control characters. Raises ValueError with a
    plain-language message naming *flag*. Shared by --email and the
    --vcard-email field so both reject the same bad addresses.
    """
    address = address.strip()
    if not address:
        raise ValueError(f"{flag} must not be empty")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in address):
        raise ValueError(f"{flag} must not contain control characters")
    local, sep, domain = address.partition("@")
    if not sep or not local or not domain or "@" in domain:
        raise ValueError(
            f"{flag} must be a valid email address (got {address!r}); "
            "expected something like name@example.com"
        )
    if any(ch.isspace() for ch in address) or "." not in domain:
        raise ValueError(
            f"{flag} must be a valid email address (got {address!r}); "
            "expected something like name@example.com"
        )
    return address


def build_mailto_payload(address: str, subject: str | None = None,
                         body: str | None = None) -> str:
    """Build a ``mailto:`` payload for an email QR code.

    The address must look like an email address (one ``@``, non-empty
    local and domain parts, a dot in the domain, no whitespace). The
    subject and body are percent-encoded so ``&``, ``?``, spaces and
    newlines survive as literal text instead of breaking the query
    string.
    """
    address = _validate_email_address(address)
    payload = f"mailto:{address}"
    params = []
    if subject:
        params.append(f"subject={quote(subject, safe='')}")
    if body:
        params.append(f"body={quote(body, safe='')}")
    if params:
        payload += "?" + "&".join(params)
    return payload


# An SMS number is digits with the separators people actually dial
# with: spaces, dashes and parentheses, plus a leading "+" for an
# international number. Anything else (letters, "*", "#", ":", ";",
# ".", ...) is rejected — ":" would break the SMSTO: parsing, and a
# letter in a dial string is never a phone number.
_SMS_NUMBER_RE = re.compile(r"^\+?[0-9 ()-]+$")


def build_sms_payload(number: str, body: str | None = None) -> str:
    """Build an ``SMSTO:number:body`` payload for an SMS QR code.

    Scanning the code opens the phone's SMS composer addressed to
    *number* with *body* pre-filled. The number must hold at least
    one digit and nothing but digits, spaces, dashes, parentheses
    and a leading ``+``; it is kept exactly as given (apart from
    surrounding whitespace) so what the user typed is what gets
    dialled. The body, when given, is percent-encoded so spaces,
    newlines, ``:``, ``&`` and ``?`` survive as literal text instead
    of breaking the payload (same treatment as --email-body).
    """
    number = number.strip()
    if not number:
        raise ValueError("--sms number must not be empty")
    if not _SMS_NUMBER_RE.match(number) or not any(ch.isdigit() for ch in number):
        raise ValueError(
            f"--sms number must be a phone number (digits, spaces, "
            f"dashes, parentheses and a leading '+'; got {number!r})"
        )
    if body is None:
        return f"SMSTO:{number}"
    return f"SMSTO:{number}:{quote(body, safe='')}"


# A phone/WhatsApp number is digits with the separators people
# actually write: spaces, dashes, parentheses and dots, plus a
# leading "+" for an international number. Anything else (letters,
# "*", "#", ":", ";", "/", an extension, ...) is rejected. Unlike
# --sms, which keeps the number verbatim, --phone/--whatsapp strip
# the separators: a tel: URI / wa.me link wants the bare digits
# (tel: keeps the leading "+"; wa.me takes digits only, so the "+"
# is dropped there too).
_PHONE_NUMBER_RE = re.compile(r"^\+?[0-9(][0-9 ().-]*[0-9)]$")
# E.164 caps a full international number at 15 digits. The floor
# differs by mode: tel: also dials short codes (112, 911, ...), so
# 3 digits suffice there, while a wa.me number is a full
# international number (country code + subscriber number), so
# anything under 7 digits cannot be one.
MAX_PHONE_DIGITS = 15
MIN_PHONE_DIGITS = 3
MIN_WHATSAPP_DIGITS = 7


def _normalise_phone_number(number: str, flag: str,
                            min_digits: int) -> tuple[bool, str]:
    """Validate *number* for --phone/--whatsapp.

    Returns ``(has_plus, digits)`` with every separator stripped.
    Raises ValueError naming *flag* for letters or other junk, an
    unbalanced parenthesis, or a digit count outside
    *min_digits*..MAX_PHONE_DIGITS.
    """
    number = number.strip()
    if not number:
        raise ValueError(f"{flag} number must not be empty")
    if not _PHONE_NUMBER_RE.match(number):
        raise ValueError(
            f"{flag} number must be a phone number (digits, spaces, "
            f"dashes, parentheses, dots and a leading '+'; "
            f"got {number!r})"
        )
    depth = 0
    for ch in number:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                break
    if depth != 0:
        raise ValueError(
            f"{flag} number has unbalanced parentheses (got {number!r})"
        )
    digits = "".join(ch for ch in number if ch.isdigit())
    if not min_digits <= len(digits) <= MAX_PHONE_DIGITS:
        raise ValueError(
            f"{flag} number must have {min_digits}-{MAX_PHONE_DIGITS} "
            f"digits (got {len(digits)} in {number!r})"
        )
    return number.startswith("+"), digits


def build_phone_payload(number: str) -> str:
    """Build a ``tel:`` payload for a call QR code.

    Scanning the code opens the phone's dialler with *number*
    ready to call. Separators (spaces, dashes, parentheses, dots)
    are stripped and a leading ``+`` is kept, so
    ``"+1 555-010-2030"`` becomes ``tel:+15550102030``.
    """
    has_plus, digits = _normalise_phone_number(
        number, "--phone", MIN_PHONE_DIGITS)
    return f"tel:{'+' if has_plus else ''}{digits}"


def build_whatsapp_payload(number: str, text: str | None = None) -> str:
    """Build a ``https://wa.me/<digits>`` payload for a WhatsApp QR code.

    Scanning the code opens a WhatsApp chat with *number*, which
    should be in full international format (country code first,
    e.g. ``62...`` for Indonesia): wa.me takes digits only, so
    separators and a leading ``+`` are stripped. With *text* the
    chat opens with the message pre-filled (``?text=``,
    percent-encoded so spaces, newlines, ``&`` and ``?`` survive
    as literal text).
    """
    _has_plus, digits = _normalise_phone_number(
        number, "--whatsapp", MIN_WHATSAPP_DIGITS)
    if digits.startswith("0"):
        # wa.me wants the full international number: a local number
        # with its trunk "0" (e.g. Indonesian 0812...) used to pass
        # validation and encode https://wa.me/0812..., which
        # WhatsApp rejects — the country code replaces the 0.
        raise ValueError(
            "--whatsapp number must be in full international format "
            f"(country code first, no leading '0'; got {number.strip()!r} "
            "— e.g. 62812... for Indonesia, not 0812...)")
    payload = f"https://wa.me/{digits}"
    if text:
        payload += f"?text={quote(text, safe='')}"
    return payload


# --- Crypto payment payloads: BIP21 (bitcoin:) and EIP-681 (ethereum:) ---
#
# Amounts are parsed as decimal strings, never floats: 0.1 BTC in
# binary floating point is not 0.1, and a payment QR must request
# exactly what was typed. The fractional-digit caps are the assets'
# own precision (BTC: 8, satoshis; ETH: 18, wei; an ERC-20 token:
# its --eth-token-decimals), so an amount that cannot be represented
# exactly is rejected instead of rounded.
_AMOUNT_RE = re.compile(r"^(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")
MAX_BTC_AMOUNT = 21_000_000  # the total BTC supply cap
MAX_TOKEN_DECIMALS = 36


def _parse_positive_amount(value: str, flag: str,
                           max_fraction_digits: int) -> str:
    """Validate a positive decimal amount; return it normalised.

    Normalised = trailing fractional zeros (and a then-bare dot)
    stripped, so "0.1000" encodes as "0.1". Zero, negatives, signs,
    exponents, thousands separators and more fractional digits than
    the asset supports are all rejected.
    """
    value = value.strip()
    if len(value) > 78 or not _AMOUNT_RE.match(value):
        raise ValueError(
            f"{flag} must be a positive decimal amount like 0.001 "
            f"(got {value!r})")
    whole, _, fraction = value.partition(".")
    if len(fraction) > max_fraction_digits:
        raise ValueError(
            f"{flag} supports at most {max_fraction_digits} decimal "
            f"places (got {value!r}); a smaller amount cannot be "
            "represented exactly")
    if int(whole) == 0 and not fraction.strip("0"):
        raise ValueError(f"{flag} must be greater than zero (got {value!r})")
    fraction = fraction.rstrip("0")
    return whole + (f".{fraction}" if fraction else "")


def _amount_to_base_units(normalised: str, decimals: int) -> int:
    """Exact integer base units (wei / token units) of a normalised
    decimal amount string from _parse_positive_amount."""
    whole, _, fraction = normalised.partition(".")
    return int(whole) * 10 ** decimals + int(fraction.ljust(decimals, "0") or 0)


# Base58Check (legacy P2PKH "1..." / P2SH "3...", testnet "m/n/2..."):
# 1 version byte + 20 payload bytes + 4 checksum bytes (first 4 of the
# double SHA-256). The checksum is verified, so a typo'd address is
# rejected instead of encoding a payment to nowhere.
_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BASE58_VERSIONS = frozenset({0x00, 0x05, 0x6F, 0xC4})


def _is_base58check_address(address: str) -> bool:
    if not 26 <= len(address) <= 35:
        return False
    number = 0
    for ch in address:
        digit = _BASE58_ALPHABET.find(ch)
        if digit == -1:
            return False
        number = number * 58 + digit
    raw = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    # Leading "1"s are leading zero bytes the integer form drops.
    raw = b"\x00" * (len(address) - len(address.lstrip("1"))) + raw
    if len(raw) != 25 or raw[0] not in _BASE58_VERSIONS:
        return False
    checksum = hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()[:4]
    return raw[21:] == checksum


# Bech32 / Bech32m SegWit addresses (BIP173 / BIP350): "bc1q..."
# (v0, bech32), "bc1p..." (v1 Taproot, bech32m), testnet "tb1...",
# regtest "bcrt1...". All-lower or all-upper case, never mixed.
_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_BECH32_HRPS = ("bc", "tb", "bcrt")


def _bech32_polymod(values: list[int]) -> int:
    generator = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ value
        for i in range(5):
            if (top >> i) & 1:
                chk ^= generator[i]
    return chk


def _is_bech32_address(address: str) -> bool:
    if address.lower() != address and address.upper() != address:
        return False  # mixed case is invalid (BIP173)
    lowered = address.lower()
    hrp, sep, data = lowered.rpartition("1")
    if not sep or hrp not in _BECH32_HRPS or len(data) < 6:
        return False
    try:
        values = [_BECH32_CHARSET.index(ch) for ch in data]
    except ValueError:
        return False
    witness_version = values[0]
    if witness_version > 16:
        return False
    expanded = [ord(ch) >> 5 for ch in hrp] + [0] \
        + [ord(ch) & 31 for ch in hrp]
    # v0 uses the bech32 constant, v1+ the bech32m constant (BIP350).
    expected = 1 if witness_version == 0 else 0x2BC830A3
    if _bech32_polymod(expanded + values) != expected:
        return False
    # Witness program: data minus version and 6 checksum chars,
    # regrouped 5-bit -> 8-bit with no padding allowed.
    program_bits = values[1:-6]
    acc = bits = 0
    program = bytearray()
    for value in program_bits:
        acc = (acc << 5) | value
        bits += 5
        while bits >= 8:
            bits -= 8
            program.append((acc >> bits) & 0xFF)
    if bits >= 5 or (acc << (8 - bits)) & 0xFF:
        return False
    if not 2 <= len(program) <= 40:
        return False
    if witness_version == 0:
        # P2WPKH (20 bytes) or P2WSH (32 bytes), 90-char cap (BIP173).
        return len(program) in (20, 32) and len(address) <= 90
    if witness_version == 1:
        return len(program) == 32  # Taproot P2TR
    return True


def _validate_bitcoin_address(address: str) -> str:
    address = address.strip()
    if not address:
        raise ValueError("--bitcoin address must not be empty")
    if _is_base58check_address(address) or _is_bech32_address(address):
        return address
    raise ValueError(
        f"--bitcoin must be a valid Bitcoin address (base58check "
        f"'1...'/'3...' or bech32 'bc1...', checksum verified; "
        f"got {address!r})")


def build_bitcoin_payload(address: str, amount: str | None = None,
                          label: str | None = None,
                          message: str | None = None) -> str:
    """Build a BIP21 ``bitcoin:`` payment payload.

    ``bitcoin:<address>[?amount=<BTC>&label=<label>&message=<msg>]``
    — scanning opens a wallet with the payment pre-filled. The
    address checksum is verified (base58check and bech32/bech32m),
    the amount is a positive decimal in BTC with at most 8 decimal
    places (satoshi precision) and no more than the 21M supply cap,
    and label/message are percent-encoded so ``&``/``?``/spaces
    survive as literal text.
    """
    address = _validate_bitcoin_address(address)
    params = []
    if amount is not None:
        normalised = _parse_positive_amount(amount, "--btc-amount", 8)
        if float(normalised) > MAX_BTC_AMOUNT:
            raise ValueError(
                f"--btc-amount must not exceed {MAX_BTC_AMOUNT} BTC "
                f"(the total supply; got {amount.strip()!r})")
        params.append(f"amount={normalised}")
    for flag, value in (("--btc-label", label), ("--btc-message", message)):
        if value is None:
            continue
        if not value.strip():
            raise ValueError(f"{flag} must not be empty")
        params.append(f"{flag[6:]}={quote(value, safe='')}")
    payload = f"bitcoin:{address}"
    if params:
        payload += "?" + "&".join(params)
    return payload


_ETH_ADDRESS_RE = re.compile(r"^0[xX][0-9a-fA-F]{40}$")


def _validate_ethereum_address(address: str, flag: str) -> str:
    """Check *address* is ``0x`` + 40 hex digits; return it with a
    lowercase ``0x`` prefix (hex case kept as given — an EIP-55
    checksummed address stays checksummed). The EIP-55 checksum
    itself is not verified (that needs Keccak-256, which the
    stdlib does not provide)."""
    address = address.strip()
    if not address:
        raise ValueError(f"{flag} address must not be empty")
    if not _ETH_ADDRESS_RE.match(address):
        raise ValueError(
            f"{flag} must be an Ethereum address (0x + 40 hex digits; "
            f"got {address!r})")
    return "0x" + address[2:]


def build_ethereum_payload(address: str, amount: str | None = None,
                           chain_id: str | None = None,
                           token: str | None = None,
                           token_decimals: int | None = None) -> str:
    """Build an EIP-681 ``ethereum:`` payment payload.

    Native ETH: ``ethereum:<address>[@<chainId>][?value=<wei>]`` —
    *amount* is in ETH (at most 18 decimal places) and is converted
    exactly to wei, the unit EIP-681's ``value`` is denominated in.
    ERC-20: with *token* (the token contract address) the payload is
    ``ethereum:<token>[@<chainId>]/transfer?address=<recipient>``
    plus ``&uint256=<base units>`` when *amount* is given, where
    *amount* is in whole tokens and *token_decimals* (default 18,
    e.g. 6 for USDC) sets the base-unit conversion. *chain_id* is
    the EIP-155 chain id (1 = mainnet, the default when omitted).
    """
    recipient = _validate_ethereum_address(address, "--ethereum")
    chain = ""
    if chain_id is not None:
        chain_id = chain_id.strip()
        if len(chain_id) > 19 or not chain_id.isdigit() \
                or int(chain_id) < 1:
            raise ValueError(
                f"--eth-chain-id must be a positive integer like 1 "
                f"(mainnet) or 137 (Polygon); got {chain_id!r}")
        chain = f"@{int(chain_id)}"
    if token is None:
        if token_decimals is not None:
            raise ValueError(
                "--eth-token-decimals only applies with --eth-token")
        payload = f"ethereum:{recipient}{chain}"
        if amount is not None:
            normalised = _parse_positive_amount(amount, "--eth-amount", 18)
            wei = _amount_to_base_units(normalised, 18)
            if wei >= 2 ** 256:
                raise ValueError("--eth-amount is too large (exceeds uint256 wei)")
            payload += f"?value={wei}"
        return payload
    token_address = _validate_ethereum_address(token, "--eth-token")
    decimals = 18 if token_decimals is None else token_decimals
    if not 0 <= decimals <= MAX_TOKEN_DECIMALS:
        raise ValueError(
            f"--eth-token-decimals must be between 0 and "
            f"{MAX_TOKEN_DECIMALS} (got {decimals}); it is the token's "
            "decimals() value, e.g. 6 for USDC, 18 for most tokens")
    payload = (f"ethereum:{token_address}{chain}"
               f"/transfer?address={recipient}")
    if amount is not None:
        normalised = _parse_positive_amount(
            amount, "--eth-amount", decimals)
        units = _amount_to_base_units(normalised, decimals)
        if units >= 2 ** 256:
            raise ValueError(
                "--eth-amount is too large (exceeds uint256 base units)")
        payload += f"&uint256={units}"
    return payload


def build_geo_payload(coords: str, label: str | None = None) -> str:
    """Build a ``geo:`` payload for a map-location QR code.

    ``coords`` is ``"LAT,LON"`` (e.g. ``"37.7749,-122.4194"``); the
    latitude must be -90..90 and the longitude -180..180, and both
    must parse as numbers. Phones open the location straight in their
    maps app. With ``label`` the payload becomes
    ``geo:LAT,LON?q=<label>`` (percent-encoded), so the map shows the
    place name as well as the pin.
    """
    parts = coords.split(",")
    if len(parts) != 2:
        raise ValueError(
            f"--geo needs LAT,LON (got {coords!r}); expected something "
            "like --geo \"37.7749,-122.4194\"")
    try:
        lat = float(parts[0].strip())
        lon = float(parts[1].strip())
    except ValueError:
        raise ValueError(
            f"--geo needs numeric LAT,LON (got {coords!r}); expected "
            "something like --geo \"37.7749,-122.4194\"") from None
    if not -90 <= lat <= 90:
        raise ValueError(
            f"--geo latitude must be between -90 and 90 (got {lat})")
    if not -180 <= lon <= 180:
        raise ValueError(
            f"--geo longitude must be between -180 and 180 (got {lon})")
    if label is not None:
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in label):
            raise ValueError("--geo-label must not contain control characters")
        return f"geo:{lat},{lon}?q={quote(label, safe='')}"
    return f"geo:{lat},{lon}"


def escape_vcard_value(value: str) -> str:
    """Escape a vCard text value: backslash, newline, ';' and ','.

    A newline becomes the two characters ``\\n`` (the vCard line-fold
    escape), so a multi-line note stays one vCard line. Other control
    characters have no vCard escape and are rejected by
    build_vcard_payload, not silently dropped here.
    """
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def build_vcard_payload(name: str, phones: list[str] | None = None,
                        email: str | None = None, org: str | None = None,
                        title: str | None = None,
                        url: str | None = None) -> str:
    """Build a vCard 3.0 payload for a contact QR code.

    Phones scan straight into the phone's contacts: ``N`` (structured
    name, last word taken as the family name) and ``FN`` (the full name
    as given) are always present; ORG, TITLE, one TEL line per phone,
    EMAIL and URL are added only when given. Values are vCard-escaped
    (``\\``, newline, ``;``, ``,``); any other control character in a
    field is rejected, since the format has no escape for it. The
    email, when given, must look like an email address (same check as
    --email). The URL is kept verbatim — no ``https://`` is prepended,
    since it is the contact's site, not a bare host.
    """
    name = name.strip()
    if not name:
        raise ValueError("--vcard name must not be empty")
    fields: list[tuple[str, str | None]] = [
        ("--vcard", name),
        ("--vcard-org", org),
        ("--vcard-title", title),
        ("--vcard-url", url),
    ]
    fields += [("--vcard-phone", phone) for phone in phones or []]
    for flag, value in fields:
        if value is None:
            continue
        escaped = escape_vcard_value(value)
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in escaped):
            raise ValueError(f"{flag} must not contain control characters")
    parts = name.split()
    if len(parts) >= 2:
        structured = (f"{escape_vcard_value(parts[-1])};"
                      f"{escape_vcard_value(' '.join(parts[:-1]))};;;")
    else:
        structured = f"{escape_vcard_value(name)};;;;"
    lines = ["BEGIN:VCARD", "VERSION:3.0",
             f"N:{structured}", f"FN:{escape_vcard_value(name)}"]
    if org:
        lines.append(f"ORG:{escape_vcard_value(org)}")
    if title:
        lines.append(f"TITLE:{escape_vcard_value(title)}")
    for phone in phones or []:
        lines.append(f"TEL;TYPE=CELL:{escape_vcard_value(phone)}")
    if email:
        lines.append(
            f"EMAIL:{escape_vcard_value(_validate_email_address(email, '--vcard-email'))}")
    if url:
        lines.append(f"URL:{escape_vcard_value(url)}")
    lines.append("END:VCARD")
    return "\n".join(lines)


def escape_mecard_value(value: str) -> str:
    """Escape a MECARD field value: backslash, ';', ':' and ','.

    MECARD is a single line of ``KEY:value;`` fields, so those four
    characters are structural and must be backslash-escaped inside a
    value (a URL's colon included: ``URL:https\\://...``). Control
    characters have no MECARD escape and are rejected by
    build_mecard_payload, not silently dropped here.
    """
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(":", "\\:")
        .replace(",", "\\,")
    )


def build_mecard_payload(name: str, phones: list[str] | None = None,
                         email: str | None = None, org: str | None = None,
                         title: str | None = None,
                         url: str | None = None,
                         address: str | None = None,
                         note: str | None = None) -> str:
    """Build a MECARD payload for a contact QR code.

    The compact one-line cousin of --vcard:
    ``MECARD:N:Family,Given;TEL:...;EMAIL:...;;`` scans straight
    into the phone's contacts. ``N`` (last word taken as the family
    name, a single-word name kept as-is) is always present; ORG,
    TITLE, one TEL per phone, EMAIL, URL, ADR and NOTE are added
    only when given (blank values are skipped). Values are
    MECARD-escaped (``\\``, ``;``, ``:``, ``,``); control characters
    are rejected, since the format has no escape for them. Phones
    must look like phone numbers (same check as --sms) and the
    email like an email address (same check as --email), so a typo
    fails here instead of saving a broken contact. The URL is kept
    verbatim apart from escaping — no ``https://`` is prepended.
    """
    name = name.strip()
    if not name:
        raise ValueError("--contact name must not be empty")
    cleaned: dict[str, str | None] = {}
    for flag, value in (("--contact", name),
                        ("--contact-org", org),
                        ("--contact-title", title),
                        ("--contact-url", url),
                        ("--contact-address", address),
                        ("--contact-note", note)):
        if value is not None:
            value = value.strip() or None
        if value is not None and any(
                ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
            raise ValueError(f"{flag} must not contain control characters")
        cleaned[flag] = value
    clean_phones = []
    for phone in phones or []:
        phone = phone.strip()
        if not phone:
            continue
        if not _SMS_NUMBER_RE.match(phone) \
                or not any(ch.isdigit() for ch in phone):
            raise ValueError(
                f"--contact-phone must be a phone number (digits, "
                f"spaces, dashes, parentheses and a leading '+'; "
                f"got {phone!r})")
        clean_phones.append(phone)
    parts = name.split()
    if len(parts) >= 2:
        structured = (f"{escape_mecard_value(parts[-1])},"
                      f"{escape_mecard_value(' '.join(parts[:-1]))}")
    else:
        structured = escape_mecard_value(name)
    fields = [f"N:{structured}"]
    if cleaned["--contact-org"]:
        fields.append(f"ORG:{escape_mecard_value(cleaned['--contact-org'])}")
    if cleaned["--contact-title"]:
        fields.append(
            f"TITLE:{escape_mecard_value(cleaned['--contact-title'])}")
    for phone in clean_phones:
        fields.append(f"TEL:{escape_mecard_value(phone)}")
    if email:
        fields.append(
            f"EMAIL:{escape_mecard_value(_validate_email_address(email, '--contact-email'))}")
    if cleaned["--contact-url"]:
        fields.append(f"URL:{escape_mecard_value(cleaned['--contact-url'])}")
    if cleaned["--contact-address"]:
        fields.append(
            f"ADR:{escape_mecard_value(cleaned['--contact-address'])}")
    if cleaned["--contact-note"]:
        fields.append(f"NOTE:{escape_mecard_value(cleaned['--contact-note'])}")
    return "MECARD:" + ";".join(fields) + ";;"


# Datetimes for --calendar: "2026-12-25T10:00", with a space instead
# of "T", with optional seconds, or a bare date (midnight). No timezone
# suffix: the event is floating local time, as most phone calendars
# import it, and silently dropping a "Z" would change its meaning.
_CAL_DATETIME_FORMATS = (
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
)


def _parse_calendar_datetime(value: str, flag: str) -> datetime:
    """Parse a --cal-start/--cal-end value; raise ValueError naming *flag*.

    datetime.strptime rejects impossible dates (month 13, 25:00, 30 Feb)
    on its own, so a bad value fails here with a plain-language message
    instead of landing verbatim in the payload.
    """
    for fmt in _CAL_DATETIME_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(
        f"{flag} must be a date/time like 2026-12-25T10:00 "
        f"(got {value!r}); accepted forms: YYYY-MM-DDTHH:MM, "
        "YYYY-MM-DD HH:MM, with optional :SS, or YYYY-MM-DD"
    )


def _format_ical_datetime(value: datetime) -> str:
    """Format *value* as iCalendar ``YYYYMMDDTHHMMSS``.

    Formatted by hand, not strftime("%Y..."): %Y is not zero-padded
    for years below 1000 on common platforms, so a start like
    0999-01-02 used to land in the payload as the invalid 7-digit
    date ``9990102`` instead of ``09990102``.
    """
    return (f"{value.year:04d}{value.month:02d}{value.day:02d}"
            f"T{value.hour:02d}{value.minute:02d}{value.second:02d}")


def escape_ical_text(value: str) -> str:
    """Escape an iCalendar TEXT value: backslash, newline, ';' and ','.

    A newline becomes the two characters ``\\n`` (the iCalendar line
    escape), so a multi-line description stays one property line. Other
    control characters have no iCalendar escape and are rejected by
    build_calendar_payload, not silently dropped here.
    """
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def build_calendar_payload(summary: str, start: str | None,
                           end: str | None = None,
                           location: str | None = None,
                           description: str | None = None) -> str:
    """Build a VCALENDAR/VEVENT payload for a calendar-event QR code.

    Phones offer to add the event straight to the calendar: ``DTSTART``
    is required, ``DTEND`` must be after it when given, and SUMMARY,
    LOCATION and DESCRIPTION are iCalendar-escaped text. A bare date
    for --cal-start means midnight; times are floating local time (no
    timezone suffix is accepted, so none can be silently dropped).
    """
    summary = (summary or "").strip()
    if not summary:
        raise ValueError("--calendar summary must not be empty")
    if start is None:
        raise ValueError("--cal-start is required with --calendar")
    start_dt = _parse_calendar_datetime(start, "--cal-start")
    end_dt = None
    if end is not None:
        end_dt = _parse_calendar_datetime(end, "--cal-end")
        if end_dt <= start_dt:
            raise ValueError(
                "--cal-end must be after --cal-start "
                f"(got start {start!r}, end {end!r})"
            )
    for flag, value in (("--calendar", summary),
                        ("--cal-location", location),
                        ("--cal-description", description)):
        if value is None:
            continue
        escaped = escape_ical_text(value)
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in escaped):
            raise ValueError(f"{flag} must not contain control characters")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0",
             "PRODID:-//qr-code-generator//EN", "BEGIN:VEVENT",
             f"DTSTART:{_format_ical_datetime(start_dt)}"]
    if end_dt is not None:
        lines.append(f"DTEND:{_format_ical_datetime(end_dt)}")
    lines.append(f"SUMMARY:{escape_ical_text(summary)}")
    if location:
        lines.append(f"LOCATION:{escape_ical_text(location)}")
    if description:
        lines.append(f"DESCRIPTION:{escape_ical_text(description)}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\n".join(lines)


def normalise_url(url: str) -> str:
    """Ensure a URL carries a scheme so scanners open it as a web link.

    A URL that already has a scheme is left alone — including schemes
    that never take ``//`` (``tel:``, ``mailto:``, ``sms:``, ``magnet:``,
    ...), which the old ``"://"`` check mangled into
    ``https://tel:...``. A host:port like ``example.com:8080`` or
    ``localhost:8080`` is NOT a scheme (the part before ``:`` holds a
    dot, or what follows it is just digits), so it still gets
    ``https://`` prepended like any other bare host — and so does a
    host:port with a path (``localhost:8080/app``): what follows the
    colon is a port number and then a path, not a scheme's payload.
    ``"://"`` only counts as a scheme marker when it appears before
    the first ``/``, ``?`` or ``#``: a bare host whose query string or
    fragment happens to contain a URL (``example.com/?next=https://
    other.com``) has no scheme of its own, so it still gets
    ``https://`` — the old check saw the ``"://"`` anywhere in the
    string and returned the host unchanged, encoding a URL no
    browser opens.
    """
    marker = url.find("://")
    if marker != -1:
        first_delim = len(url)
        for delim in ("/", "?", "#"):
            idx = url.find(delim)
            if idx != -1:
                first_delim = min(first_delim, idx)
        if marker < first_delim:
            return url
    match = _SCHEME_RE.match(url)
    if match:
        scheme, rest = match.group(1).lower(), match.group(2)
        if scheme in _BARE_SCHEMES:
            return url
        if "." not in scheme and rest and not rest.isdigit():
            # A port number followed by a path ("8080/app") is still a
            # host:port, not a scheme: the old check only recognised a
            # bare port ("8080"), so "localhost:8080/app" was returned
            # unchanged and the QR code encoded a URL no browser opens.
            if re.match(r"^\d+([/?].*)?$", rest):
                print("note: no scheme in URL, assuming https://",
                      file=sys.stderr)
                return "https://" + url
            return url
    print("note: no scheme in URL, assuming https://", file=sys.stderr)
    return "https://" + url


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qr_generator.py",
        description="Generate a QR code PNG or SVG from text, a URL, WiFi credentials, an email address, an SMS number, a phone or WhatsApp number, a Bitcoin or Ethereum payment request, a map location, a vCard or MECARD contact, or a calendar event.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    source = parser.add_mutually_exclusive_group(required=False)
    source.add_argument("--text", metavar="TEXT", help="plain text to encode")
    source.add_argument("--url", metavar="URL", help="URL to encode")
    source.add_argument("--wifi", metavar="SSID", help="WiFi network name (SSID) to encode")
    source.add_argument("--email", metavar="ADDRESS",
                        help="email address to encode as a mailto: link")
    source.add_argument("--sms", metavar="NUMBER",
                        help="phone number to encode as an SMSTO: link "
                             "(scanning opens the SMS composer; add a "
                             "pre-filled message with --sms-body)")
    source.add_argument("--phone", metavar="NUMBER",
                        help="phone number to encode as a tel: link "
                             "(scanning opens the dialler; separators "
                             "are stripped, a leading '+' is kept)")
    source.add_argument("--whatsapp", metavar="NUMBER",
                        help="WhatsApp number in full international "
                             "format to encode as a https://wa.me/ "
                             "link (scanning opens the chat; add a "
                             "pre-filled message with --whatsapp-text)")
    source.add_argument("--bitcoin", metavar="ADDRESS",
                        help="Bitcoin address to encode as a BIP21 "
                             "bitcoin: payment request (scanning opens "
                             "a wallet pre-filled; add --btc-amount/ "
                             "--btc-label/--btc-message)")
    source.add_argument("--ethereum", metavar="ADDRESS",
                        help="Ethereum address to encode as an EIP-681 "
                             "ethereum: payment request (scanning opens "
                             "a wallet pre-filled; add --eth-amount, "
                             "--eth-chain-id, or --eth-token for an "
                             "ERC-20 transfer)")
    source.add_argument("--geo", metavar="LAT,LON",
                        help="map location to encode as a geo: link "
                             "(e.g. --geo \"37.7749,-122.4194\"; add a "
                             "place name with --geo-label)")
    source.add_argument("--vcard", metavar="NAME",
                        help="contact name to encode as a vCard (scans "
                             "straight into the phone's contacts; add "
                             "details with --vcard-phone/--vcard-email/ "
                             "--vcard-org/--vcard-title/--vcard-url)")
    source.add_argument("--contact", metavar="NAME",
                        help="contact name to encode as a MECARD (the "
                             "compact one-line contact card; scans "
                             "straight into the phone's contacts; add "
                             "details with --contact-phone/ "
                             "--contact-email/--contact-org/ "
                             "--contact-title/--contact-url/ "
                             "--contact-address/--contact-note)")
    source.add_argument("--calendar", metavar="SUMMARY",
                        help="event title to encode as a calendar event "
                             "(scanning offers to add it to the phone's "
                             "calendar; --cal-start is required, add an "
                             "end time and details with --cal-end/ "
                             "--cal-location/--cal-description)")
    parser.add_argument("--batch", metavar="FILE", default=None,
                        help="batch mode: read one payload per line from "
                             "FILE (blank lines and #-comments skipped) and "
                             "write one QR code per line into --out-dir; "
                             "cannot be combined with --text/--url/--wifi/--email/--sms/--phone/--whatsapp/--bitcoin/--ethereum/--geo/--vcard/--contact/--calendar "
                             "or --out")
    parser.add_argument("--out-dir", metavar="DIR", default=None,
                        help="output directory for --batch mode "
                             "(default: qr-batch); only applies with --batch")

    parser.add_argument("--password", metavar="PASSWORD", default=None,
                        help="WiFi password (required with --wifi unless --auth nopass)")
    parser.add_argument("--auth", metavar="TYPE", default=None, type=str.upper,
                        choices=AUTH_TYPES,
                        help="WiFi security type: WPA, WEP or nopass (default: WPA)")
    parser.add_argument("--wifi-hidden", action="store_true",
                        help="mark the --wifi network as a hidden SSID "
                             "(adds H:true to the payload, so the phone "
                             "probes for it by name); only applies "
                             "with --wifi")
    parser.add_argument("--email-subject", metavar="SUBJECT", default=None,
                        help="subject line for --email (percent-encoded into "
                             "the mailto: link)")
    parser.add_argument("--email-body", metavar="BODY", default=None,
                        help="body text for --email (percent-encoded into "
                             "the mailto: link)")
    parser.add_argument("--sms-body", metavar="TEXT", default=None,
                        help="message text for --sms (percent-encoded into "
                             "the SMSTO: link, so spaces, newlines and ':' "
                             "survive as literal text)")
    parser.add_argument("--whatsapp-text", metavar="TEXT", default=None,
                        help="message text for --whatsapp (percent-encoded "
                             "into the wa.me link as ?text=, so spaces, "
                             "newlines and '&' survive as literal text)")
    parser.add_argument("--btc-amount", metavar="BTC", default=None,
                        help="amount in BTC for --bitcoin (positive "
                             "decimal, at most 8 decimal places)")
    parser.add_argument("--btc-label", metavar="TEXT", default=None,
                        help="label for --bitcoin (the recipient name "
                             "wallets show; percent-encoded)")
    parser.add_argument("--btc-message", metavar="TEXT", default=None,
                        help="message for --bitcoin (what the payment "
                             "is for; percent-encoded)")
    parser.add_argument("--eth-amount", metavar="AMOUNT", default=None,
                        help="amount for --ethereum: in ETH (converted "
                             "to wei for EIP-681), or in whole tokens "
                             "with --eth-token (converted to base "
                             "units via --eth-token-decimals)")
    parser.add_argument("--eth-chain-id", metavar="ID", default=None,
                        help="EIP-155 chain id for --ethereum, e.g. 1 "
                             "(mainnet, the default when omitted), "
                             "137 (Polygon), 8453 (Base)")
    parser.add_argument("--eth-token", metavar="CONTRACT", default=None,
                        help="ERC-20 token contract address for "
                             "--ethereum: encodes a transfer of that "
                             "token to the --ethereum address instead "
                             "of native ETH")
    parser.add_argument("--eth-token-decimals", metavar="N", type=int,
                        default=None,
                        help="decimals of the --eth-token token, 0-36 "
                             "(default: 18; USDC/USDT use 6) — sets "
                             "how --eth-amount converts to base units")
    parser.add_argument("--geo-label", metavar="TEXT", default=None,
                        help="place name for --geo (percent-encoded into "
                             "the geo: link as ?q=, so the map shows the "
                             "name as well as the pin)")
    parser.add_argument("--vcard-phone", metavar="PHONE", default=None,
                        action="append",
                        help="phone number for --vcard (repeatable; one "
                             "TEL line per number)")
    parser.add_argument("--vcard-email", metavar="EMAIL", default=None,
                        help="email address for --vcard")
    parser.add_argument("--vcard-org", metavar="ORG", default=None,
                        help="organization / company for --vcard")
    parser.add_argument("--vcard-title", metavar="TITLE", default=None,
                        help="job title for --vcard")
    parser.add_argument("--vcard-url", metavar="URL", default=None,
                        help="website for --vcard (kept verbatim)")
    parser.add_argument("--contact-phone", metavar="PHONE", default=None,
                        action="append",
                        help="phone number for --contact (repeatable; "
                             "one TEL field per number)")
    parser.add_argument("--contact-email", metavar="EMAIL", default=None,
                        help="email address for --contact")
    parser.add_argument("--contact-org", metavar="ORG", default=None,
                        help="organization / company for --contact")
    parser.add_argument("--contact-title", metavar="TITLE", default=None,
                        help="job title for --contact")
    parser.add_argument("--contact-url", metavar="URL", default=None,
                        help="website for --contact (kept verbatim)")
    parser.add_argument("--contact-address", metavar="ADDRESS", default=None,
                        help="postal address for --contact")
    parser.add_argument("--contact-note", metavar="TEXT", default=None,
                        help="note for --contact")
    parser.add_argument("--cal-start", metavar="DATETIME", default=None,
                        help="start date/time for --calendar, e.g. "
                             "2026-12-25T10:00 (a space may replace the T; "
                             "seconds optional; a bare date means midnight)")
    parser.add_argument("--cal-end", metavar="DATETIME", default=None,
                        help="end date/time for --calendar (same format; "
                             "must be after --cal-start)")
    parser.add_argument("--cal-location", metavar="TEXT", default=None,
                        help="location for --calendar")
    parser.add_argument("--cal-description", metavar="TEXT", default=None,
                        help="description for --calendar")
    parser.add_argument("--out", metavar="PATH", default=None,
                        help="output path (default: qr.png; extension is adjusted to "
                             "match --format when it does not already); "
                             "not used with --batch (see --out-dir)")
    parser.add_argument("--format", metavar="FORMAT", default="png",
                        choices=("png", "svg"),
                        help="output format: png (default) or svg (scalable vector)")
    parser.add_argument("--svg", action="store_const", const="svg", dest="format",
                        help="shorthand for --format svg")
    parser.add_argument("--box-size", "--size", dest="box_size", metavar="PX",
                        type=int, default=10,
                        help="pixels per QR module for PNG output (default: 10; "
                             "ignored for SVG, which scales freely)")
    parser.add_argument("--border", metavar="MODULES", type=int, default=None,
                        help="quiet-zone (margin) width in modules, 0-32, "
                             "4 recommended (default: 4; same setting as "
                             "--quiet-zone)")
    parser.add_argument("--quiet-zone", metavar="MODULES", type=int, default=None,
                        help="quiet-zone (margin) width around the code in "
                             "modules, 0-32, 4 recommended (default: 4; "
                             "same setting as --border — passing both is "
                             "an error unless they agree)")
    parser.add_argument("--error-correction", "--ec", metavar="LEVEL", default="M",
                        type=str.upper, choices=list(ERROR_CORRECTION_LEVELS),
                        help="error correction level: L, M, Q or H "
                             "(default: M; lowercase accepted)")
    parser.add_argument("--qr-version", metavar="N", type=int, default=None,
                        help="QR version (code size) 1-40, from 21x21 to "
                             "177x177 modules (default: smallest version "
                             "that fits); spelled --qr-version because "
                             "--version prints this tool's version. A "
                             "version too small for the data at the chosen "
                             "error correction is an error, not a silent "
                             "resize")
    parser.add_argument("--ecc-boost", action="store_true",
                        help="raise error correction to the highest level "
                             "that still fits in the same QR version "
                             "(auto-selected, or --qr-version) instead of "
                             "growing the code — more redundancy, same "
                             "size; no-op when already H or nothing "
                             "higher fits (a --logo already raises to H)")
    parser.add_argument("--logo", metavar="FILE", default=None,
                        help="image file to overlay at the centre of the QR "
                             "code (PNG output only; a white backing is added "
                             "so the logo stays readable, and error correction "
                             "is raised to H unless already H)")
    parser.add_argument("--logo-size", metavar="PCT", type=int, default=20,
                        help="logo size as a percentage of the QR code's side "
                             "(5-30, default: 20; larger logos can make the "
                             "code unscannable)")
    parser.add_argument("--border-radius", metavar="FRACTION", type=float,
                        default=0.0,
                        help="corner radius of the dark modules as a "
                             "fraction of one module, 0-0.5 (default: 0, "
                             "square modules; 0.5 fully rounded). Only "
                             "exposed corners are rounded, so finder "
                             "patterns keep their structure. Applies to "
                             "PNG and SVG and composes with colours, "
                             "--quiet-zone, --box-size, --batch and "
                             "--logo. (Not the margin: that is "
                             "--border/--quiet-zone.)")
    parser.add_argument("--fill-color", metavar="COLOR", default="black",
                        help="colour of the dark modules: a hex colour like "
                             "#1a2b3c (or #abc) or a colour name like 'red' "
                             "(default: black)")
    parser.add_argument("--back-color", metavar="COLOR", default="white",
                        help="background (quiet-zone) colour: a hex colour "
                             "or a colour name (default: white)")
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
    if args.email is not None:
        return build_mailto_payload(args.email, args.email_subject,
                                    args.email_body)
    if args.sms is not None:
        return build_sms_payload(args.sms, args.sms_body)
    if args.phone is not None:
        return build_phone_payload(args.phone)
    if args.whatsapp is not None:
        return build_whatsapp_payload(args.whatsapp, args.whatsapp_text)
    if args.bitcoin is not None:
        return build_bitcoin_payload(args.bitcoin, amount=args.btc_amount,
                                     label=args.btc_label,
                                     message=args.btc_message)
    if args.ethereum is not None:
        return build_ethereum_payload(
            args.ethereum, amount=args.eth_amount,
            chain_id=args.eth_chain_id, token=args.eth_token,
            token_decimals=args.eth_token_decimals)
    if args.geo is not None:
        return build_geo_payload(args.geo, args.geo_label)
    if args.vcard is not None:
        return build_vcard_payload(args.vcard, phones=args.vcard_phone,
                                   email=args.vcard_email,
                                   org=args.vcard_org,
                                   title=args.vcard_title,
                                   url=args.vcard_url)
    if args.contact is not None:
        return build_mecard_payload(args.contact, phones=args.contact_phone,
                                    email=args.contact_email,
                                    org=args.contact_org,
                                    title=args.contact_title,
                                    url=args.contact_url,
                                    address=args.contact_address,
                                    note=args.contact_note)
    if args.calendar is not None:
        return build_calendar_payload(args.calendar, args.cal_start,
                                      end=args.cal_end,
                                      location=args.cal_location,
                                      description=args.cal_description)
    # --wifi
    return build_wifi_payload(args.wifi, args.password, args.auth or "WPA",
                              hidden=args.wifi_hidden)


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


def resolve_error_correction(level: str, has_logo: bool) -> tuple[str, bool]:
    """Effective error-correction level for a render.

    A centre logo covers up to ~30% of the code, so anything below H
    (~30% restorable) risks an unscannable code. With a logo, raise the
    level to H unless the user already asked for H; returns
    (effective_level, was_raised).
    """
    if has_logo and level != "H":
        return "H", True
    return level, False


def validate_qr_version(value: int | None) -> int | None:
    """Check a --qr-version value; return it unchanged (None = auto).

    QR versions run 1 (21x21 modules) to 40 (177x177). The flag is
    spelled --qr-version because --version already prints this
    tool's own version.
    """
    if value is not None and not 1 <= value <= 40:
        raise ValueError(
            f"--qr-version must be between 1 and 40 (got {value}); "
            "omit it to auto-select the smallest version that fits"
        )
    return value


def _fits_at(payload: str, level: str, version: int) -> bool:
    """True when *payload* fits in QR *version* at error correction *level*."""
    qr = qrcode.QRCode(version=version,
                       error_correction=ERROR_CORRECTION_LEVELS[level])
    qr.add_data(payload)
    try:
        qr.make(fit=False)
    except (DataOverflowError, ValueError):
        return False
    return True


def resolve_version_and_ec(payload: str, level: str,
                           qr_version: int | None = None,
                           ecc_boost: bool = False) -> tuple[int, str]:
    """Effective (QR version, error-correction level) for *payload*.

    Without *qr_version* the smallest version that fits at *level*
    is chosen (the historical behaviour); with one, that exact
    version is used and a payload that does not fit there at *level*
    is a ValueError naming the version, instead of silently growing
    the code. With *ecc_boost*, the level is then raised to the
    highest one that still fits in that same version — more
    redundancy for free, same printed size; already-H and
    nothing-higher-fits are no-ops. A payload too large for even
    version 40 raises the usual too-large ValueError.
    """
    validate_qr_version(qr_version)
    if qr_version is None:
        qr = qrcode.QRCode(
            version=None,
            error_correction=ERROR_CORRECTION_LEVELS[level])
        qr.add_data(payload)
        try:
            qr.make(fit=True)
        except (DataOverflowError, ValueError):
            raise ValueError(
                "data is too large to fit in a QR code "
                f"(error correction {level}); shorten the input or "
                "use a lower error correction level"
            ) from None
        version = qr.version
    else:
        version = qr_version
        if not _fits_at(payload, level, version):
            raise ValueError(
                f"data does not fit in QR version {version} at error "
                f"correction {level}; use a larger --qr-version, a "
                "lower --error-correction, or shorten the input"
            )
    effective = level
    if ecc_boost:
        for candidate in reversed(ERROR_CORRECTION_ORDER):
            if ERROR_CORRECTION_ORDER.index(candidate) \
                    <= ERROR_CORRECTION_ORDER.index(level):
                break
            if _fits_at(payload, candidate, version):
                effective = candidate
                break
    return version, effective


def apply_logo(img: Image.Image, logo_path: str,
               logo_size_pct: int) -> Image.Image:
    """Paste *logo_path* centred on the QR image *img* (a Pillow image).

    The logo is scaled to fit inside ``logo_size_pct``% of the QR side,
    keeping its aspect ratio, and pasted over a white backing slightly
    larger than the logo so dark logo pixels cannot be mistaken for QR
    modules. The QR image is converted to RGB (qrcode renders bilevel)
    so the logo's colours survive.
    """
    if not 5 <= logo_size_pct <= 30:
        raise ValueError(
            f"--logo-size must be between 5 and 30 (got {logo_size_pct}); "
            "a larger logo covers too much of the code to scan reliably"
        )
    try:
        logo = Image.open(logo_path)
    except FileNotFoundError:
        raise ValueError(f"logo file not found: {logo_path}") from None
    except Image.UnidentifiedImageError:
        raise ValueError(
            f"logo file is not a readable image: {logo_path}") from None
    except OSError as exc:
        raise ValueError(
            f"cannot read logo file {logo_path}: {exc.strerror or exc}") from None
    logo = logo.convert("RGBA")

    side = min(img.size)
    target = max(1, int(side * logo_size_pct / 100))
    logo.thumbnail((target, target), Image.LANCZOS)

    # White backing with a small margin, so the logo reads as a badge
    # rather than blending into the modules.
    pad = max(4, target // 12)
    backing = Image.new("RGBA", (logo.width + 2 * pad,
                                 logo.height + 2 * pad), (255, 255, 255, 255))
    backing.paste(logo, (pad, pad), logo)

    base = img.convert("RGB")
    x = (base.width - backing.width) // 2
    y = (base.height - backing.height) // 2
    base.paste(backing, (x, y))
    return base


def validate_border_radius(value: float) -> float:
    """Check a --border-radius value; return it unchanged.

    A fraction of one module, 0..0.5: 0 is square modules (the
    historical rendering), 0.5 fully rounded. Raises ValueError for
    anything outside, including nan/inf.
    """
    if not math.isfinite(value) or not 0 <= value <= MAX_BORDER_RADIUS:
        raise ValueError(
            f"--border-radius must be between 0 and "
            f"{MAX_BORDER_RADIUS} (a fraction of one module; got "
            f"{value}); 0 is square modules, 0.5 fully rounded")
    return value


def _rounded_corners(modules: list[list[bool]], row: int,
                     col: int) -> tuple[bool, bool, bool, bool]:
    """Which corners of a dark module to round: (TL, TR, BR, BL).

    A corner is rounded only when both orthogonal neighbours across
    it are light (or off the code). A corner touching a dark
    neighbour stays square, so runs of modules keep straight shared
    edges and the finder patterns keep their structure — only the
    exposed outline of each dark region is softened.
    """
    n = len(modules)

    def dark(r: int, c: int) -> bool:
        return 0 <= r < n and 0 <= c < n and modules[r][c]

    above, below = dark(row - 1, col), dark(row + 1, col)
    left, right = dark(row, col - 1), dark(row, col + 1)
    return (not above and not left, not above and not right,
            not below and not right, not below and not left)


def _render_png_rounded(modules: list[list[bool]], box_size: int,
                        border: int, radius: float,
                        fill_rgb: tuple[int, int, int],
                        back_rgb: tuple[int, int, int]) -> Image.Image:
    """PNG image with rounded dark modules (radius > 0).

    Drawn supersampled (up to 4x, less for huge images) and
    downscaled, so the curves are antialiased instead of jagged at
    small --box-size values.
    """
    side_px = (len(modules) + 2 * border) * box_size
    supersample = 4 if side_px <= 2500 else 2 if side_px <= 5000 else 1
    img = Image.new("RGB", (side_px * supersample,) * 2, back_rgb)
    draw = ImageDraw.Draw(img)
    cell = box_size * supersample
    # Drawn by hand (cross + corner quadrants), not with
    # ImageDraw.rounded_rectangle: Pillow's version raises
    # "y1 must be greater than or equal to y0" for radii near half
    # the cell when only some corners are rounded, which is exactly
    # the exposed-corner shapes a QR code needs at radius 0.5.
    r = int(round(radius * cell))
    for row, line in enumerate(modules):
        for col, is_dark in enumerate(line):
            if not is_dark:
                continue
            x0 = (col + border) * cell
            y0 = (row + border) * cell
            x1, y1 = x0 + cell - 1, y0 + cell - 1
            if r == 0:
                draw.rectangle([x0, y0, x1, y1], fill=fill_rgb)
                continue
            if x0 + r <= x1 - r:
                draw.rectangle([x0 + r, y0, x1 - r, y1], fill=fill_rgb)
            if y0 + r <= y1 - r:
                draw.rectangle([x0, y0 + r, x1, y1 - r], fill=fill_rgb)
            corners = _rounded_corners(modules, row, col)
            # (corner box, pieslice start/end) per corner TL TR BR BL.
            boxes = [
                ([x0, y0, x0 + 2 * r - 1, y0 + 2 * r - 1], 180, 270),
                ([x1 - 2 * r + 1, y0, x1, y0 + 2 * r - 1], 270, 360),
                ([x1 - 2 * r + 1, y1 - 2 * r + 1, x1, y1], 0, 90),
                ([x0, y1 - 2 * r + 1, x0 + 2 * r - 1, y1], 90, 180),
            ]
            quadrants = [(x0, y0), (x1 - r + 1, y0),
                         (x1 - r + 1, y1 - r + 1), (x0, y1 - r + 1)]
            for rounded, (box, start, end), (qx0, qy0) in zip(
                    corners, boxes, quadrants):
                if rounded:
                    draw.pieslice(box, start, end, fill=fill_rgb)
                else:
                    draw.rectangle([qx0, qy0, qx0 + r - 1, qy0 + r - 1],
                                   fill=fill_rgb)
    if supersample > 1:
        img = img.resize((side_px, side_px), Image.LANCZOS)
    return img


def _svg_number(value: float) -> str:
    return f"{value:.6g}"


def _render_svg(modules: list[list[bool]], box_size: int, border: int,
                radius: float, fill_color: str,
                back_color: str) -> str:
    """SVG document for the module matrix, in module units.

    The background is a real <rect> in back_color and the dark
    modules carry fill_color as their fill — fixed in v1.13.0:
    qrcode's SvgImage was handed fill_color/back_color as keyword
    arguments it does not understand, so they landed as invalid
    attributes on the root element and every SVG rendered black on
    transparent whatever colours were asked for (the old test only
    checked the colour strings appeared in the file). With
    radius > 0 the modules are one <path> of rounded-corner shapes
    (exposed corners only, see _rounded_corners); radius 0 keeps
    one square <rect> per dark module. The physical size keeps the
    historical scale (box_size 10 = 1mm per module) and a viewBox
    in module units is included so the file scales cleanly.
    """
    side = len(modules) + 2 * border
    width_mm = _svg_number(side * box_size / 10)
    parts = [
        "<?xml version='1.0' encoding='UTF-8'?>",
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{width_mm}mm" height="{width_mm}mm" '
        f'viewBox="0 0 {side} {side}">',
        f'<rect x="0" y="0" width="{side}" height="{side}" '
        f'fill="{back_color}"/>',
    ]
    if radius == 0:
        for row, line in enumerate(modules):
            for col, is_dark in enumerate(line):
                if is_dark:
                    parts.append(
                        f'<rect x="{col + border}" y="{row + border}" '
                        f'width="1" height="1" fill="{fill_color}"/>')
    else:
        r = radius
        subpaths = []
        for row, line in enumerate(modules):
            for col, is_dark in enumerate(line):
                if not is_dark:
                    continue
                x, y = col + border, row + border
                tl, tr, br, bl = _rounded_corners(modules, row, col)
                d = [f"M{_svg_number(x + (r if tl else 0))} {y}"]
                d.append(f"H{_svg_number(x + 1 - (r if tr else 0))}")
                if tr:
                    d.append(f"A{_svg_number(r)} {_svg_number(r)} 0 0 1 "
                             f"{x + 1} {_svg_number(y + r)}")
                d.append(f"V{_svg_number(y + 1 - (r if br else 0))}")
                if br:
                    d.append(f"A{_svg_number(r)} {_svg_number(r)} 0 0 1 "
                             f"{_svg_number(x + 1 - r)} {y + 1}")
                d.append(f"H{_svg_number(x + (r if bl else 0))}")
                if bl:
                    d.append(f"A{_svg_number(r)} {_svg_number(r)} 0 0 1 "
                             f"{x} {_svg_number(y + 1 - r)}")
                d.append(f"V{_svg_number(y + (r if tl else 0))}")
                if tl:
                    d.append(f"A{_svg_number(r)} {_svg_number(r)} 0 0 1 "
                             f"{_svg_number(x + r)} {y}")
                d.append("Z")
                subpaths.append("".join(d))
        parts.append(f'<path d="{"".join(subpaths)}" '
                     f'fill="{fill_color}"/>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def generate_qr(payload: str, out_path: str, box_size: int, border: int,
                error_correction: str, fmt: str = "png",
                logo_path: str | None = None,
                logo_size_pct: int = 20,
                fill_color: str = "black",
                back_color: str = "white",
                quiet_zone: int | None = None,
                qr_version: int | None = None,
                ecc_boost: bool = False,
                border_radius: float = 0.0) -> tuple[int, str, str]:
    """Render *payload* as a QR code in PNG or SVG format.

    Returns ``(version, resolved_output_path, size_description)`` where the
    size is ``"<px>x<px> px"`` for PNG and ``"<n>x<n> modules"`` for SVG.
    ``fill_color``/``back_color`` are a hex colour (``#RGB``/``#RRGGBB``)
    or a colour name Pillow knows; both are validated here (including
    that they differ) so a bad colour fails before any file is written.
    ``quiet_zone`` is the margin width in modules (0-32); when given it
    takes precedence over the legacy ``border`` argument, which is the
    same setting under its old name. ``qr_version`` (1-40) fixes the
    code size instead of auto-selecting the smallest that fits, and
    ``ecc_boost`` raises error correction to the highest level that
    still fits in that version (see resolve_version_and_ec, which
    callers can use to learn the effective level). A PNG side over
    MAX_PNG_SIDE pixels is refused before rendering instead of
    allocating an unbounded image for a huge --box-size.
    ``border_radius`` (0..0.5, a fraction of one module) rounds the
    exposed corners of the dark modules in both PNG and SVG; 0 is
    the classic square rendering. It composes with colours, the
    quiet zone, --box-size, batch mode and (PNG) a centre logo.
    """
    if box_size < 1:
        raise ValueError("--box-size/--size must be at least 1")
    border = validate_quiet_zone(
        quiet_zone if quiet_zone is not None else border)
    border_radius = validate_border_radius(border_radius)
    validate_colors(fill_color, back_color)
    if not 5 <= logo_size_pct <= 30:
        # Validated here, not only inside apply_logo(): without a logo
        # the check never ran, so `--logo-size 31` on its own was
        # silently accepted and the user never learned the value was
        # out of range. (apply_logo keeps its own check as well.)
        raise ValueError(
            f"--logo-size must be between 5 and 30 (got {logo_size_pct}); "
            "a larger logo covers too much of the code to scan reliably"
        )
    if fmt not in ("png", "svg"):
        raise ValueError(f"unsupported format {fmt!r}; expected 'png' or 'svg'")
    if logo_path is not None and fmt == "svg":
        raise ValueError(
            "--logo works with PNG output only (an SVG has no pixels to "
            "paste a logo onto); use --format png"
        )

    validate_qr_version(qr_version)
    out_path = resolve_output_path(out_path, fmt)

    # Resolve size/level first: a fixed version that cannot hold the
    # payload, and a payload too large for version 40, both fail here
    # with a plain-language message before any file is touched.
    version, effective_ec = resolve_version_and_ec(
        payload, error_correction, qr_version, ecc_boost)
    qr = qrcode.QRCode(
        version=version,
        error_correction=ERROR_CORRECTION_LEVELS[effective_ec],
        box_size=box_size,
        border=border,
    )
    qr.add_data(payload)
    qr.make(fit=False)

    if fmt == "png":
        side_px = (qr.modules_count + 2 * border) * box_size
        if side_px > MAX_PNG_SIDE:
            raise ValueError(
                f"--box-size {box_size} would make a {side_px}x{side_px} "
                f"px PNG (max {MAX_PNG_SIDE}x{MAX_PNG_SIDE}); use a "
                "smaller --box-size or --quiet-zone, or --format svg, "
                "which scales freely"
            )

    parent = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(parent, exist_ok=True)
    if fmt == "svg":
        # Vector output in module units (see _render_svg: real fill
        # and background colours, square rects or a rounded path).
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(_render_svg(qr.modules, box_size, border,
                                border_radius, fill_color, back_color))
        side = qr.modules_count + 2 * border
        return qr.version, out_path, f"{side}x{side} modules"

    if border_radius > 0:
        img = _render_png_rounded(qr.modules, box_size, border,
                                  border_radius,
                                  _color_rgb(fill_color),
                                  _color_rgb(back_color))
    else:
        img = qr.make_image(fill_color=fill_color, back_color=back_color)
    if logo_path is not None:
        img = apply_logo(img, logo_path, logo_size_pct)
    img.save(out_path)
    return qr.version, out_path, f"{img.size[0]}x{img.size[1]} px"


def run_batch(batch_path: str, out_dir: str, box_size: int, border: int,
              error_correction: str, fmt: str = "png",
              logo_path: str | None = None,
              logo_size_pct: int = 20,
              fill_color: str = "black",
              back_color: str = "white",
              quiet_zone: int | None = None,
              qr_version: int | None = None,
              ecc_boost: bool = False,
              border_radius: float = 0.0) -> int:
    """Batch mode: one QR code per payload line in *batch_path*.

    Blank lines and lines starting with ``#`` (comments) are skipped;
    every other line is stripped and becomes one QR code named
    ``qr-001.png``, ``qr-002.png``, ... inside *out_dir* (created if
    needed; numbering is zero-padded to the number of payloads).
    The file is read as UTF-8 with a BOM stripped (``utf-8-sig``), so a
    file saved by an editor that writes a byte-order mark does not
    smuggle U+FEFF into the first payload.
    --format/--box-size/--border/--quiet-zone/--error-correction/--logo,
    --qr-version/--ecc-boost and --border-radius apply to every code (boosting is
    resolved per payload, so lines may end up at different levels).
    Stops at the first line that fails, naming its line
    number; codes already written stay on disk. Returns an exit code.
    """
    try:
        validate_qr_version(qr_version)
        validate_border_radius(border_radius)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        with open(batch_path, encoding="utf-8-sig") as f:
            raw_lines = f.read().splitlines()
    except FileNotFoundError:
        print(f"error: batch file not found: {batch_path}", file=sys.stderr)
        return 1
    except IsADirectoryError:
        print(f"error: batch path is a directory, not a file: {batch_path}",
              file=sys.stderr)
        return 1
    except UnicodeDecodeError:
        print(f"error: batch file is not valid UTF-8 text: {batch_path}",
              file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot read batch file {batch_path}: "
              f"{exc.strerror or exc}", file=sys.stderr)
        return 1
    payloads: list[tuple[int, str]] = []
    for lineno, line in enumerate(raw_lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        payloads.append((lineno, stripped))
    if not payloads:
        print(f"error: batch file {batch_path} contains no payloads "
              "(blank lines and #-comments only)", file=sys.stderr)
        return 1
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as exc:
        print(f"error: cannot create output directory {out_dir!r}: "
              f"{exc.strerror or exc}", file=sys.stderr)
        return 1
    width = max(3, len(str(len(payloads))))
    for index, (lineno, payload) in enumerate(payloads, start=1):
        name = f"qr-{index:0{width}d}.{fmt}"
        out_path = os.path.join(out_dir, name)
        try:
            version, effective_ec = resolve_version_and_ec(
                payload, error_correction, qr_version, ecc_boost)
            version, resolved, size = generate_qr(
                payload, out_path, box_size, border, effective_ec, fmt,
                logo_path=logo_path, logo_size_pct=logo_size_pct,
                fill_color=fill_color, back_color=back_color,
                quiet_zone=quiet_zone, qr_version=version,
                border_radius=border_radius)
        except ValueError as exc:
            print(f"error: line {lineno}: {exc}", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"error: cannot write {out_path!r}: {exc.strerror or exc}",
                  file=sys.stderr)
            return 1
        print(f"QR code written to {resolved} "
              f"(version {version}, {size}, {fmt.upper()}, "
              f"error correction {effective_ec})")
    noun = "QR code" if len(payloads) == 1 else "QR codes"
    print(f"# {len(payloads)} {noun} written to {out_dir}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    has_source = (args.text is not None or args.url is not None
                  or args.wifi is not None or args.email is not None
                  or args.sms is not None
                  or args.phone is not None or args.whatsapp is not None
                  or args.bitcoin is not None or args.ethereum is not None
                  or args.geo is not None or args.vcard is not None
                  or args.contact is not None
                  or args.calendar is not None)
    if args.batch is not None:
        if has_source:
            print("error: --batch cannot be combined with "
                  "--text/--url/--wifi/--email/--sms/--phone/--whatsapp/--bitcoin/--ethereum/--geo/--vcard/--contact/--calendar", file=sys.stderr)
            return 2
        if args.out is not None:
            print("error: --batch writes into a directory; use --out-dir "
                  "instead of --out", file=sys.stderr)
            return 2
    elif not has_source:
        print("error: one of --text, --url, --wifi, --email, --sms, --phone, --whatsapp, --bitcoin, --ethereum, --geo, --vcard, --contact, --calendar or "
              "--batch is required",
              file=sys.stderr)
        return 2
    if args.wifi is None and (args.password is not None or args.auth is not None):
        # --password/--auth only apply with --wifi; they used to be
        # silently ignored otherwise, so a typo'd --password looked
        # like it did something while the code encoded something else.
        print("error: --password/--auth only apply with --wifi",
              file=sys.stderr)
        return 2
    if args.wifi is None and args.wifi_hidden:
        print("error: --wifi-hidden only applies with --wifi",
              file=sys.stderr)
        return 2
    if args.email is None and (args.email_subject is not None
                               or args.email_body is not None):
        print("error: --email-subject/--email-body only apply with --email",
              file=sys.stderr)
        return 2
    if args.sms is None and args.sms_body is not None:
        print("error: --sms-body only applies with --sms",
              file=sys.stderr)
        return 2
    if args.whatsapp is None and args.whatsapp_text is not None:
        print("error: --whatsapp-text only applies with --whatsapp",
              file=sys.stderr)
        return 2
    if args.bitcoin is None and (args.btc_amount is not None
                                 or args.btc_label is not None
                                 or args.btc_message is not None):
        print("error: --btc-amount/--btc-label/--btc-message only "
              "apply with --bitcoin", file=sys.stderr)
        return 2
    if args.ethereum is None and (args.eth_amount is not None
                                  or args.eth_chain_id is not None
                                  or args.eth_token is not None
                                  or args.eth_token_decimals is not None):
        print("error: --eth-amount/--eth-chain-id/--eth-token/"
              "--eth-token-decimals only apply with --ethereum",
              file=sys.stderr)
        return 2
    if args.geo is None and args.geo_label is not None:
        # --geo-label only applies with --geo; it used to be silently
        # ignored otherwise, so a typo'd --geo-label looked like it
        # did something while the code encoded something else.
        print("error: --geo-label only applies with --geo",
              file=sys.stderr)
        return 2
    if args.vcard is None and (args.vcard_phone is not None
                               or args.vcard_email is not None
                               or args.vcard_org is not None
                               or args.vcard_title is not None
                               or args.vcard_url is not None):
        print("error: --vcard-phone/--vcard-email/--vcard-org/"
              "--vcard-title/--vcard-url only apply with --vcard",
              file=sys.stderr)
        return 2
    if args.contact is None and (args.contact_phone is not None
                                 or args.contact_email is not None
                                 or args.contact_org is not None
                                 or args.contact_title is not None
                                 or args.contact_url is not None
                                 or args.contact_address is not None
                                 or args.contact_note is not None):
        print("error: --contact-phone/--contact-email/--contact-org/"
              "--contact-title/--contact-url/--contact-address/"
              "--contact-note only apply with --contact",
              file=sys.stderr)
        return 2
    if args.calendar is None and (args.cal_start is not None
                                  or args.cal_end is not None
                                  or args.cal_location is not None
                                  or args.cal_description is not None):
        print("error: --cal-start/--cal-end/--cal-location/"
              "--cal-description only apply with --calendar",
              file=sys.stderr)
        return 2
    if (args.border is not None and args.quiet_zone is not None
            and args.border != args.quiet_zone):
        # --border and --quiet-zone are the same margin under two
        # names; disagreeing values are a usage error, not a coin flip.
        print(f"error: --quiet-zone {args.quiet_zone} and --border "
              f"{args.border} disagree; they set the same margin — "
              "pass only one", file=sys.stderr)
        return 2
    try:
        validate_border_radius(args.border_radius)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        quiet_zone = resolve_quiet_zone(args.border, args.quiet_zone)
        validate_qr_version(args.qr_version)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    error_correction, raised = resolve_error_correction(
        args.error_correction, args.logo is not None)
    if raised:
        print("note: logo overlay covers part of the code — error "
              "correction raised to H so it still scans", file=sys.stderr)
    try:
        validate_colors(args.fill_color, args.back_color)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.batch is not None:
        return run_batch(args.batch, args.out_dir or "qr-batch",
                         args.box_size,
                         quiet_zone, error_correction, args.format,
                         logo_path=args.logo,
                         logo_size_pct=args.logo_size,
                         fill_color=args.fill_color,
                         back_color=args.back_color,
                         qr_version=args.qr_version,
                         ecc_boost=args.ecc_boost,
                         border_radius=args.border_radius)
    if args.out_dir is not None:
        # --out-dir only applies to --batch; it used to be silently
        # ignored for a single code, so a typo'd --out-dir looked like
        # it did something while the file landed in the default place.
        print("error: --out-dir only applies with --batch; a single QR "
              "code goes to --out", file=sys.stderr)
        return 2
    try:
        payload = resolve_payload(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        # A bad --calendar/--phone/--whatsapp input (missing or
        # unparseable --cal-start, an end before the start, a number
        # with letters or the wrong digit count, ...) is an argument
        # error, exit 2 like the other misuse errors above; other
        # payload errors keep their existing exit 1.
        return 2 if (args.calendar is not None or args.phone is not None
                     or args.whatsapp is not None
                     or args.bitcoin is not None
                     or args.ethereum is not None) else 1
    try:
        version, effective_ec = resolve_version_and_ec(
            payload, error_correction, args.qr_version, args.ecc_boost)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if effective_ec != error_correction:
        print(f"note: --ecc-boost raised error correction "
              f"{error_correction} -> {effective_ec} within QR version "
              f"{version} (same size, more redundancy)", file=sys.stderr)
        error_correction = effective_ec
    try:
        version, out_path, size = generate_qr(
            payload, args.out or "qr.png", args.box_size, quiet_zone,
            error_correction, args.format,
            logo_path=args.logo, logo_size_pct=args.logo_size,
            fill_color=args.fill_color, back_color=args.back_color,
            qr_version=version, border_radius=args.border_radius,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write {args.out or 'qr.png'!r}: {exc.strerror or exc}", file=sys.stderr)
        return 1

    print(f"QR code written to {out_path} "
          f"(version {version}, {size}, {args.format.upper()}, "
          f"error correction {error_correction})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
