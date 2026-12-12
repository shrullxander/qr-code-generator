# qr-code-generator

A small, dependency-light command-line tool that generates a QR code **PNG
or SVG** from plain text, a URL, WiFi credentials, an email address, an SMS
number, a map location, a vCard contact, or a calendar event. Offline, no accounts, no keys.

## Install

Requires **Python 3.10+**.

```bash
pip install -r requirements.txt
```

## Usage

```bash
# Plain text
python qr_generator.py --text "Hello, world!" --out hello.png

# URL (a missing scheme is assumed to be https://)
python qr_generator.py --url https://example.com --out site.png

# WiFi credentials — scanning the code joins the network
python qr_generator.py --wifi "My Network" --password "s3cr3t!" --auth WPA --out wifi.png

# Open network (no password)
python qr_generator.py --wifi "Coffee Shop" --auth nopass --out wifi-open.png

# Email — scanning the code opens a pre-addressed compose window
python qr_generator.py --email hello@example.com --out mail.png
python qr_generator.py --email hello@example.com --email-subject "Say hi" --email-body "Hello!" --out mail.png

# SMS — scanning the code opens the SMS composer addressed to the number
python qr_generator.py --sms "+62 813-8284-2626" --out sms.png
python qr_generator.py --sms "+62 813-8284-2626" --sms-body "Hello, this is me!" --out sms.png

# vCard contact — scanning the code adds the contact to the phone
python qr_generator.py --vcard "Ada Lovelace" --vcard-phone "+44 20 7946 0958" --vcard-email ada@example.com --vcard-org "Analytical Engines" --out ada.png

# Map location — scanning the code opens the pin in the phone's maps app
python qr_generator.py --geo "37.7749,-122.4194" --out sf.png
python qr_generator.py --geo "37.7749,-122.4194" --geo-label "San Francisco" --out sf.png

# Calendar event — scanning the code offers to add the event to the phone's calendar
python qr_generator.py --calendar "Team standup" --cal-start 2026-12-25T10:00 --out standup.png
python qr_generator.py --calendar "Team standup" --cal-start 2026-12-25T10:00 --cal-end 2026-12-25T10:30 --cal-location "Room 3" --cal-description "Weekly sync" --out standup.png

# SVG output — scalable vector, ideal for print (use --svg as shorthand)
python qr_generator.py --url https://example.com --format svg --out site.svg
python qr_generator.py --text "Hello, world!" --svg --out hello.svg

# Batch mode — one QR code per line of a text file, into qr-batch/
printf 'Table 1\nTable 2\nTable 3\n' > tables.txt
python qr_generator.py --batch tables.txt
# -> qr-batch/qr-001.png, qr-002.png, qr-003.png
python qr_generator.py --batch tables.txt --format svg --out-dir codes/

# Custom colours — a hex colour (#RGB or #RRGGBB) or a colour name,
# for the dark modules and the background (PNG and SVG)
python qr_generator.py --text "Hello, world!" --fill-color "#1a2b3c" --back-color "#f5f0e6" --out navy.png

# Quiet zone — margin width around the code, in modules (0-32, default 4;
# --border is the same setting under its older name)
python qr_generator.py --text "Hello, world!" --quiet-zone 8 --out padded.png
python qr_generator.py --text "Hello, world!" --quiet-zone 0 --out tight.png
```

> If the `--out` name ends in `.png` but you asked for SVG (or vice versa),
> the extension is swapped automatically so the filename always matches the
> file contents — e.g. `--format svg --out site.png` writes `site.svg`.

### Options

| Flag | Description | Default |
| --- | --- | --- |
| `--text TEXT` | Plain text to encode | — |
| `--url URL` | URL to encode | — |
| `--wifi SSID` | WiFi network name (SSID) to encode | — |
| `--password PASSWORD` | WiFi password (required unless `--auth nopass`) | — |
| `--auth {WPA,WEP,nopass}` | WiFi security type | `WPA` |
| `--email ADDRESS` | Email address to encode as a `mailto:` link | — |
| `--email-subject SUBJECT` | Subject line for `--email` (percent-encoded into the link) | — |
| `--email-body BODY` | Body text for `--email` (percent-encoded into the link) | — |
| `--sms NUMBER` | Phone number to encode as an `SMSTO:` link (digits, spaces, dashes, parentheses, leading `+`) | — |
| `--sms-body TEXT` | Message text for `--sms` (percent-encoded into the link) | — |
| `--geo LAT,LON` | Map location to encode as a `geo:` link (latitude -90..90, longitude -180..180) | — |
| `--geo-label TEXT` | Place name for `--geo` (percent-encoded as `?q=`, so the map shows the name as well as the pin) | — |
| `--vcard NAME` | Contact name to encode as a vCard 3.0 contact card | — |
| `--vcard-phone PHONE` | Phone number for `--vcard` (repeatable; one `TEL` line each) | — |
| `--vcard-email EMAIL` | Email address for `--vcard` | — |
| `--vcard-org ORG` | Organization / company for `--vcard` | — |
| `--vcard-title TITLE` | Job title for `--vcard` | — |
| `--vcard-url URL` | Website for `--vcard` (kept verbatim) | — |
| `--calendar SUMMARY` | Event title to encode as a calendar event (`VCALENDAR`/`VEVENT`; scanning offers to add it to the phone's calendar) | — |
| `--cal-start DATETIME` | Start date/time for `--calendar`, e.g. `2026-12-25T10:00` (a space may replace the `T`; seconds optional; a bare date means midnight) | — |
| `--cal-end DATETIME` | End date/time for `--calendar` (same format; must be after `--cal-start`) | — |
| `--cal-location TEXT` | Location for `--calendar` | — |
| `--cal-description TEXT` | Description for `--calendar` | — |
| `--out PATH` | Output path (extension adjusted to match `--format`) | `qr.png` |
| `--format {png,svg}` | Output format: `png` (raster) or `svg` (vector) | `png` |
| `--svg` | Shorthand for `--format svg` | — |
| `--box-size, --size PX` | Pixels per QR module (PNG only; SVG scales freely) | `10` |
| `--quiet-zone MODULES` | Quiet-zone (margin) width around the code in modules (0–32; the QR spec recommends 4). Applies to PNG, SVG, batch and logo output | `4` |
| `--border MODULES` | Same setting as `--quiet-zone` (older name; passing both is an error unless they agree) | `4` |
| `--error-correction, --ec {L,M,Q,H}` | Error correction level (L ~7%, M ~15%, Q ~25%, H ~30%); lowercase accepted | `M` |
| `--logo FILE` | Image file to overlay at the centre of the code (PNG only) | — |
| `--logo-size PCT` | Logo size as a percentage of the code's side (5–30; validated even without `--logo`) | `20` |
| `--fill-color COLOR` | Colour of the dark modules: a hex colour like `#1a2b3c` (or `#abc`) or a colour name like `red` (must differ from `--back-color`) | `black` |
| `--back-color COLOR` | Background (quiet-zone) colour: a hex colour or a colour name (must differ from `--fill-color`) | `white` |
| `--batch FILE` | Batch mode: one QR code per payload line of FILE (blank lines and `#`-comments skipped) into `--out-dir` | — |
| `--out-dir DIR` | Output directory for `--batch` mode (created if needed) | `qr-batch` |
| `--version` | Print version and exit | — |

Exactly one of `--text`, `--url`, `--wifi`, `--email`, `--sms`, `--geo`, `--vcard`, `--calendar`, or `--batch` is required.
`--batch` cannot be combined with `--text`/`--url`/`--wifi`/`--email`/`--sms`/`--geo`/`--vcard`/`--calendar` or with
`--out` (use `--out-dir` instead). `--password`/`--auth` only apply with
`--wifi`, `--email-subject`/`--email-body` only with `--email`, `--sms-body`
only with `--sms`, `--geo-label`
only with `--geo`, the
`--vcard-*` fields only with `--vcard`, and the
`--cal-*` fields only with `--calendar` — passing
them without their source flag is now an error instead of being silently
ignored (v1.6.0). Bad `--calendar` input (a missing or unparseable
`--cal-start`, an end that is not after the start, an empty summary) is
an argument error and exits 2.

### Examples

```bash
# Large, high-redundancy code for a printed poster
python qr_generator.py --url https://example.com/menu --error-correction H --box-size 16 --out menu.png

# Same thing, shorter: --ec accepts lowercase too
python qr_generator.py --url https://example.com/menu --ec h --box-size 16 --out menu.png

# Small code for a screen
python qr_generator.py --text "Table 12" --box-size 6 --border 2 --out table12.png

# Wide margin for a poster layout (quiet zone in modules)
python qr_generator.py --url https://example.com/menu --quiet-zone 8 --out menu-padded.png

# Crisp vector code for a poster or logo sheet (scales to any size)
python qr_generator.py --url https://example.com/menu --error-correction H --svg --out menu.svg

# Branded code with a centre logo (PNG only; error correction is
# raised to H automatically so it still scans)
python qr_generator.py --url https://example.com --logo logo.png --out branded.png

# Smaller logo (15% of the code's side)
python qr_generator.py --url https://example.com --logo logo.png --logo-size 15 --out branded.png

# Batch: one code per line, named qr-001.png, qr-002.png, ...
# (blank lines and lines starting with # are skipped; a line that is
# too large stops the batch with its line number — codes written
# before the failure stay on disk)
printf '# table codes\nTable 1\nTable 2\n' > tables.txt
python qr_generator.py --batch tables.txt --out-dir codes/
```

## Honest limits

- **PNG or SVG only.** No EPS, PDF, or other output formats.
- **SVG output is one `<rect>` per dark module** (via `qrcode`'s
  `SvgImage`), black on white. `--box-size` has no effect on SVG —
  the vector scales freely, so size it in your layout instead.
- **Quiet zone.** `--quiet-zone` (alias `--border`) sets the margin
  around the code in modules, 0–32, default 4 — for PNG, SVG, batch
  and logo output alike. The QR spec recommends 4 modules; below that
  the surrounding page or label has to supply the margin or scanners
  may fail to find the code. Passing both flags with different values
  is an error.
- **Custom colours.** `--fill-color`/`--back-color` take a hex colour
  (`#RGB`/`#RRGGBB`) or a colour name for the dark modules and the
  background, in PNG and SVG. The two must differ — identical colours
  (including equivalent spellings like `white` vs `#fff`) are rejected
  instead of producing an invisible, unscannable square. A centre
  logo is supported with `--logo FILE` (PNG output only): the logo is
  scaled to 5–30% of the code's side (default 20%), pasted over a white
  backing, and error correction is raised to H automatically unless
  already H — a logo covers part of the code, so the extra redundancy
  keeps it scannable. Keep the logo small (≤20%) for the most reliable
  scans, and test the result with a phone before printing.
- **Data capacity is finite.** A QR code holds at most ~2,953 bytes of binary
  data (less at higher error-correction levels). Very long inputs fail with a
  clear error instead of producing a broken image.
- **Email payloads follow the `mailto:` format.** The address is
  validated (one `@`, non-empty local and domain parts, a dot in the
  domain, no whitespace or control characters) and the subject/body are
  percent-encoded, so `&`, `?`, spaces and newlines survive as literal
  text instead of breaking the link.
- **SMS payloads follow the de-facto `SMSTO:number:body` format.**
  The number must hold at least one digit and nothing but digits,
  spaces, dashes, parentheses and a leading `+` (letters and other
  characters are rejected — `:` would break the payload); it is kept
  exactly as given, so what is typed is what gets dialled. The body
  is percent-encoded, so spaces, newlines, `:` and `&` survive as
  literal text.
- **vCard payloads follow vCard 3.0.** `--vcard NAME` writes `N` (last
  word as family name) and `FN`, plus `ORG`, `TITLE`, one `TEL;TYPE=CELL`
  line per `--vcard-phone`, `EMAIL` and `URL` when given. Values are
  vCard-escaped (`\`, newline, `;`, `,`); other control characters are
  rejected, and the email gets the same validation as `--email`.
- **Calendar payloads follow iCalendar (`VCALENDAR`/`VEVENT`).**
  `--calendar SUMMARY` needs `--cal-start` (e.g. `2026-12-25T10:00`; a
  space may replace the `T`, seconds are optional, a bare date means
  midnight); `--cal-end` must be after the start when given. Times are
  floating local time — no timezone suffix is accepted, so none can be
  silently dropped. Summary, location and description are iCalendar-
  escaped (`\`, newline, `;`, `,`); other control characters are
  rejected. Bad calendar input exits 2 with a plain-language message.
- **A URL keeps any scheme it already has.** `tel:`, `mailto:`, `sms:`,
  `magnet:` and other schemes that never take `//` are left alone
  (they used to be mangled into `https://tel:...`); a bare host — or a
  host:port like `example.com:8080` — still gets `https://` prepended.
- **WiFi payloads follow the de-facto `WIFI:T:...;S:...;P:...;;` format.**
  It works on Android and iOS, but it is not an official standard, so a
  rare scanner app may not recognise it. Passwords are validated before
  encoding: WPA needs 8–63 characters, WEP needs 5/13 ASCII characters or
  10/26 hex digits, SSIDs are at most 32 bytes in UTF-8 (multibyte
  characters count for more than one), and control characters
  (e.g. newlines) are rejected — a code that cannot join the network is
  refused instead of printed.
- **No validation that a URL exists or is reachable.** The tool encodes the
  string you give it; a typo'd URL still produces a valid QR code that
  points at the typo'd URL.
- **Scanning depends on the reader.** A code printed too small, on a glossy
  surface, or with too little contrast may not scan even though the PNG is
  valid. Use `--error-correction H` and a larger `--box-size` for print.
- **Batch files are read as UTF-8 with a BOM stripped.** A file saved
  with a byte-order mark (the Windows Notepad default) no longer smuggles
  U+FEFF into the first payload.

## Changelog

- **v1.11.0** — `--quiet-zone MODULES` (margin width 0–32, default 4;
  `--border` is the same setting and now shares the range check);
  identical `--fill-color`/`--back-color` are rejected instead of
  rendering an invisible code.
- **v1.10.0** — `--calendar` (calendar-event QR codes: `--cal-start`,
  `--cal-end`, `--cal-location`, `--cal-description`); batch files with a
  UTF-8 BOM no longer corrupt the first payload.
- **v1.9.0** — `--sms` / `--sms-body` (`SMSTO:` payloads).
- **v1.8.0** — `--geo` / `--geo-label` (map-location QR codes).
- **v1.7.0** — `--vcard` contact cards.
- **v1.6.0** — `--email` / `--email-subject` / `--email-body`; stray
  source-specific flags are errors instead of being silently ignored.
- **v1.5.0** — `--fill-color` / `--back-color`.
- **v1.4.0** — `--batch` mode.

## License

MIT — see [LICENSE](LICENSE).
