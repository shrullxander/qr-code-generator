#!/usr/bin/env python3
"""qr-code-generator — generate a QR code PNG or SVG from text, a URL, or WiFi credentials.

Usage:
    python qr_generator.py --text "Hello, world!" --out hello.png
    python qr_generator.py --url https://example.com --out site.png
    python qr_generator.py --wifi "My Network" --password "s3cr3t!" --auth WPA --out wifi.png
    python qr_generator.py --email hello@example.com --email-subject "Hi" --email-body "Hello!" --out mail.png
    python qr_generator.py --sms "+62 813-8284-2626" --sms-body "Hello!" --out sms.png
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

Requires Python 3.10+ and the packages in requirements.txt (qrcode, Pillow).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime
from urllib.parse import quote

import qrcode
from PIL import Image, ImageColor
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q
from qrcode.exceptions import DataOverflowError
from qrcode.image.svg import SvgImage

__version__ = "1.11.0"

# Quiet-zone (margin) width around the code, in modules. The QR spec
# recommends 4; 0 is allowed for tight layouts (the surrounding page
# then has to supply the margin), and 32 is a generous ceiling — a
# wider margin than the smallest code itself is never useful and an
# unbounded value would just allocate a huge image.
DEFAULT_QUIET_ZONE = 4
MAX_QUIET_ZONE = 32

ERROR_CORRECTION_LEVELS = {
    "L": ERROR_CORRECT_L,  # ~7% of codewords can be restored
    "M": ERROR_CORRECT_M,  # ~15% (default)
    "Q": ERROR_CORRECT_Q,  # ~25%
    "H": ERROR_CORRECT_H,  # ~30%
}

AUTH_TYPES = ("WPA", "WEP", "NOPASS")

# A colour is a hex value (#RGB or #RRGGBB) or a colour name Pillow
# knows ("red", "darkblue", ...). Names are validated through
# Pillow so a typo fails here with a clear message instead of
# surfacing as a Pillow error (PNG) or silently landing verbatim in
# the file (SVG, which never validates colour strings itself).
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
    try:
        ImageColor.getrgb(value)
    except ValueError:
        raise ValueError(
            f"{flag} must be a hex colour like #1a2b3c (or #abc) or a "
            f"colour name like 'red' (got {value!r})"
        ) from None
    return value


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


def build_wifi_payload(ssid: str, password: str | None, auth: str) -> str:
    """Build a ``WIFI:T:...;S:...;P:...;;`` payload for a WiFi QR code."""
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
             f"DTSTART:{start_dt.strftime('%Y%m%dT%H%M%S')}"]
    if end_dt is not None:
        lines.append(f"DTEND:{end_dt.strftime('%Y%m%dT%H%M%S')}")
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
        description="Generate a QR code PNG or SVG from text, a URL, WiFi credentials, an email address, an SMS number, a map location, a vCard contact, or a calendar event.",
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
    source.add_argument("--geo", metavar="LAT,LON",
                        help="map location to encode as a geo: link "
                             "(e.g. --geo \"37.7749,-122.4194\"; add a "
                             "place name with --geo-label)")
    source.add_argument("--vcard", metavar="NAME",
                        help="contact name to encode as a vCard (scans "
                             "straight into the phone's contacts; add "
                             "details with --vcard-phone/--vcard-email/ "
                             "--vcard-org/--vcard-title/--vcard-url)")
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
                             "cannot be combined with --text/--url/--wifi/--email/--sms/--geo/--vcard/--calendar "
                             "or --out")
    parser.add_argument("--out-dir", metavar="DIR", default=None,
                        help="output directory for --batch mode "
                             "(default: qr-batch); only applies with --batch")

    parser.add_argument("--password", metavar="PASSWORD", default=None,
                        help="WiFi password (required with --wifi unless --auth nopass)")
    parser.add_argument("--auth", metavar="TYPE", default=None, type=str.upper,
                        choices=AUTH_TYPES,
                        help="WiFi security type: WPA, WEP or nopass (default: WPA)")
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
    parser.add_argument("--logo", metavar="FILE", default=None,
                        help="image file to overlay at the centre of the QR "
                             "code (PNG output only; a white backing is added "
                             "so the logo stays readable, and error correction "
                             "is raised to H unless already H)")
    parser.add_argument("--logo-size", metavar="PCT", type=int, default=20,
                        help="logo size as a percentage of the QR code's side "
                             "(5-30, default: 20; larger logos can make the "
                             "code unscannable)")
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
    if args.geo is not None:
        return build_geo_payload(args.geo, args.geo_label)
    if args.vcard is not None:
        return build_vcard_payload(args.vcard, phones=args.vcard_phone,
                                   email=args.vcard_email,
                                   org=args.vcard_org,
                                   title=args.vcard_title,
                                   url=args.vcard_url)
    if args.calendar is not None:
        return build_calendar_payload(args.calendar, args.cal_start,
                                      end=args.cal_end,
                                      location=args.cal_location,
                                      description=args.cal_description)
    # --wifi
    return build_wifi_payload(args.wifi, args.password, args.auth or "WPA")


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


def generate_qr(payload: str, out_path: str, box_size: int, border: int,
                error_correction: str, fmt: str = "png",
                logo_path: str | None = None,
                logo_size_pct: int = 20,
                fill_color: str = "black",
                back_color: str = "white",
                quiet_zone: int | None = None) -> tuple[int, str, str]:
    """Render *payload* as a QR code in PNG or SVG format.

    Returns ``(version, resolved_output_path, size_description)`` where the
    size is ``"<px>x<px> px"`` for PNG and ``"<n>x<n> modules"`` for SVG.
    ``fill_color``/``back_color`` are a hex colour (``#RGB``/``#RRGGBB``)
    or a colour name Pillow knows; both are validated here (including
    that they differ) so a bad colour fails before any file is written.
    ``quiet_zone`` is the margin width in modules (0-32); when given it
    takes precedence over the legacy ``border`` argument, which is the
    same setting under its old name.
    """
    if box_size < 1:
        raise ValueError("--box-size/--size must be at least 1")
    border = validate_quiet_zone(
        quiet_zone if quiet_zone is not None else border)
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
        img = qr.make_image(fill_color=fill_color, back_color=back_color,
                            image_factory=SvgImage)
        img.save(out_path)
        side = qr.modules_count + 2 * border
        return qr.version, out_path, f"{side}x{side} modules"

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
              quiet_zone: int | None = None) -> int:
    """Batch mode: one QR code per payload line in *batch_path*.

    Blank lines and lines starting with ``#`` (comments) are skipped;
    every other line is stripped and becomes one QR code named
    ``qr-001.png``, ``qr-002.png``, ... inside *out_dir* (created if
    needed; numbering is zero-padded to the number of payloads).
    The file is read as UTF-8 with a BOM stripped (``utf-8-sig``), so a
    file saved by an editor that writes a byte-order mark does not
    smuggle U+FEFF into the first payload.
    --format/--box-size/--border/--quiet-zone/--error-correction/--logo
    apply to every code. Stops at the first line that fails, naming its line
    number; codes already written stay on disk. Returns an exit code.
    """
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
            version, resolved, size = generate_qr(
                payload, out_path, box_size, border, error_correction, fmt,
                logo_path=logo_path, logo_size_pct=logo_size_pct,
                fill_color=fill_color, back_color=back_color,
                quiet_zone=quiet_zone)
        except ValueError as exc:
            print(f"error: line {lineno}: {exc}", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"error: cannot write {out_path!r}: {exc.strerror or exc}",
                  file=sys.stderr)
            return 1
        print(f"QR code written to {resolved} "
              f"(version {version}, {size}, {fmt.upper()}, "
              f"error correction {error_correction})")
    noun = "QR code" if len(payloads) == 1 else "QR codes"
    print(f"# {len(payloads)} {noun} written to {out_dir}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    has_source = (args.text is not None or args.url is not None
                  or args.wifi is not None or args.email is not None
                  or args.sms is not None
                  or args.geo is not None or args.vcard is not None
                  or args.calendar is not None)
    if args.batch is not None:
        if has_source:
            print("error: --batch cannot be combined with "
                  "--text/--url/--wifi/--email/--sms/--geo/--vcard/--calendar", file=sys.stderr)
            return 2
        if args.out is not None:
            print("error: --batch writes into a directory; use --out-dir "
                  "instead of --out", file=sys.stderr)
            return 2
    elif not has_source:
        print("error: one of --text, --url, --wifi, --email, --sms, --geo, --vcard, --calendar or "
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
    if args.email is None and (args.email_subject is not None
                               or args.email_body is not None):
        print("error: --email-subject/--email-body only apply with --email",
              file=sys.stderr)
        return 2
    if args.sms is None and args.sms_body is not None:
        print("error: --sms-body only applies with --sms",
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
        quiet_zone = resolve_quiet_zone(args.border, args.quiet_zone)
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
                         back_color=args.back_color)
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
        # A bad --calendar input (missing/unparseable --cal-start, an
        # end before the start, ...) is an argument error, exit 2 like
        # the other --cal-* misuse errors above; other payload errors
        # keep their existing exit 1.
        return 2 if args.calendar is not None else 1
    try:
        version, out_path, size = generate_qr(
            payload, args.out or "qr.png", args.box_size, quiet_zone,
            error_correction, args.format,
            logo_path=args.logo, logo_size_pct=args.logo_size,
            fill_color=args.fill_color, back_color=args.back_color,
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
