# qr-code-generator

A small, dependency-light command-line tool that generates a QR code **PNG
or SVG** from plain text, a URL, WiFi credentials, an email address, an SMS
number, a phone or WhatsApp number, a Bitcoin or Ethereum payment request, a map location, a vCard or MECARD contact, or a calendar event. Offline, no accounts, no keys.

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

# Hidden SSID (new in v1.14.0) — the phone probes for the network by name
python qr_generator.py --wifi "Hidden Net" --password "s3cr3t!" --wifi-hidden --out wifi-hidden.png

# Email — scanning the code opens a pre-addressed compose window
python qr_generator.py --email hello@example.com --out mail.png
python qr_generator.py --email hello@example.com --email-subject "Say hi" --email-body "Hello!" --out mail.png

# SMS — scanning the code opens the SMS composer addressed to the number
python qr_generator.py --sms "+1 555-010-2030" --out sms.png
python qr_generator.py --sms "+1 555-010-2030" --sms-body "Hello, this is me!" --out sms.png

# Phone / WhatsApp (new in v1.15.0) — scanning opens the dialler / a WhatsApp chat
# (separators are stripped; WhatsApp needs the full international number)
python qr_generator.py --phone "+1 555-010-2030" --out call.png
python qr_generator.py --whatsapp "+1 555-010-2030" --out wa.png
python qr_generator.py --whatsapp "+1 555-010-2030" --whatsapp-text "Hello, this is me!" --out wa.png

# Bitcoin / Ethereum payment requests (new in v1.16.0) — scanning opens a
# wallet pre-filled (BIP21 / EIP-681; addresses are checksum/shape checked,
# amounts are exact decimals, never floats)
python qr_generator.py --bitcoin bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4 --btc-amount 0.001 --btc-label "Coffee" --btc-message "Table 5" --out btc.png
python qr_generator.py --ethereum 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 --eth-amount 0.01 --out eth.png
# ERC-20 transfer instead of native ETH (USDC: 6 decimals; --eth-chain-id
# picks the network, 1 = mainnet when omitted)
python qr_generator.py --ethereum 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 --eth-token 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48 --eth-token-decimals 6 --eth-amount 25 --out usdc.png

# vCard contact — scanning the code adds the contact to the phone
python qr_generator.py --vcard "Ada Lovelace" --vcard-phone "+44 20 7946 0958" --vcard-email ada@example.com --vcard-org "Analytical Engines" --out ada.png

# MECARD contact (new in v1.14.0) — the compact one-line contact card
python qr_generator.py --contact "Ada Lovelace" --contact-phone "+44 20 7946 0958" --contact-email ada@example.com --contact-org "Analytical Engines" --out ada-mecard.png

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

# QR version (code size 1-40) and error-correction boost (new in v1.12.0):
# fix the size, and/or raise error correction to the highest level that
# still fits in that same version instead of growing the code
python qr_generator.py --text "Hello, world!" --qr-version 5 --out hello.png
python qr_generator.py --url https://example.com --ecc-boost --out site.png

# Rounded modules (new in v1.13.0): corner radius as a fraction of one
# module, 0 = square (default), 0.5 = fully rounded; PNG and SVG
python qr_generator.py --text "Hello, world!" --border-radius 0.5 --out rounded.png
python qr_generator.py --text "Hello, world!" --border-radius 0.3 --format svg --out rounded.svg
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
| `--wifi-hidden` | Mark the `--wifi` network as a hidden SSID (adds `H:true` to the payload; only applies with `--wifi`) | off |
| `--email ADDRESS` | Email address to encode as a `mailto:` link | — |
| `--email-subject SUBJECT` | Subject line for `--email` (percent-encoded into the link) | — |
| `--email-body BODY` | Body text for `--email` (percent-encoded into the link) | — |
| `--sms NUMBER` | Phone number to encode as an `SMSTO:` link (digits, spaces, dashes, parentheses, leading `+`) | — |
| `--sms-body TEXT` | Message text for `--sms` (percent-encoded into the link) | — |
| `--phone NUMBER` | Phone number to encode as a `tel:` link (separators stripped, leading `+` kept; 3–15 digits, so short codes work) | — |
| `--whatsapp NUMBER` | WhatsApp number in full international format to encode as a `https://wa.me/<digits>` link (separators and leading `+` stripped; 7–15 digits) | — |
| `--whatsapp-text TEXT` | Message text for `--whatsapp` (percent-encoded into the link as `?text=`) | — |
| `--bitcoin ADDRESS` | Bitcoin address to encode as a BIP21 `bitcoin:` payment request (base58check `1...`/`3...` or bech32 `bc1...`, checksum verified) | — |
| `--btc-amount BTC` | Amount in BTC for `--bitcoin` (positive decimal, at most 8 decimal places, max 21,000,000) | — |
| `--btc-label TEXT` | Label for `--bitcoin` (recipient name wallets show; percent-encoded) | — |
| `--btc-message TEXT` | Message for `--bitcoin` (what the payment is for; percent-encoded) | — |
| `--ethereum ADDRESS` | Ethereum address (`0x` + 40 hex) to encode as an EIP-681 `ethereum:` payment request | — |
| `--eth-amount AMOUNT` | Amount for `--ethereum`: in ETH (converted exactly to wei), or in whole tokens with `--eth-token` | — |
| `--eth-chain-id ID` | EIP-155 chain id for `--ethereum` (e.g. `137` Polygon, `8453` Base) | mainnet (omitted) |
| `--eth-token CONTRACT` | ERC-20 token contract for `--ethereum`: encodes `transfer` of that token to the address instead of native ETH | — |
| `--eth-token-decimals N` | Decimals of the `--eth-token` token, 0–36 (USDC/USDT use 6) | `18` |
| `--geo LAT,LON` | Map location to encode as a `geo:` link (latitude -90..90, longitude -180..180) | — |
| `--geo-label TEXT` | Place name for `--geo` (percent-encoded as `?q=`, so the map shows the name as well as the pin) | — |
| `--vcard NAME` | Contact name to encode as a vCard 3.0 contact card | — |
| `--vcard-phone PHONE` | Phone number for `--vcard` (repeatable; one `TEL` line each) | — |
| `--vcard-email EMAIL` | Email address for `--vcard` | — |
| `--vcard-org ORG` | Organization / company for `--vcard` | — |
| `--vcard-title TITLE` | Job title for `--vcard` | — |
| `--vcard-url URL` | Website for `--vcard` (kept verbatim) | — |
| `--contact NAME` | Contact name to encode as a MECARD contact card | — |
| `--contact-phone PHONE` | Phone number for `--contact` (repeatable; one `TEL` field each) | — |
| `--contact-email EMAIL` | Email address for `--contact` | — |
| `--contact-org ORG` | Organization / company for `--contact` | — |
| `--contact-title TITLE` | Job title for `--contact` | — |
| `--contact-url URL` | Website for `--contact` (kept verbatim) | — |
| `--contact-address ADDRESS` | Postal address for `--contact` (`ADR`) | — |
| `--contact-note TEXT` | Note for `--contact` (`NOTE`) | — |
| `--calendar SUMMARY` | Event title to encode as a calendar event (`VCALENDAR`/`VEVENT`; scanning offers to add it to the phone's calendar) | — |
| `--cal-start DATETIME` | Start date/time for `--calendar`, e.g. `2026-12-25T10:00` (a space may replace the `T`; seconds optional; a bare date means midnight) | — |
| `--cal-end DATETIME` | End date/time for `--calendar` (same format; must be after `--cal-start`) | — |
| `--cal-location TEXT` | Location for `--calendar` | — |
| `--cal-description TEXT` | Description for `--calendar` | — |
| `--out PATH` | Output path (extension adjusted to match `--format`) | `qr.png` |
| `--format {png,svg}` | Output format: `png` (raster) or `svg` (vector) | `png` |
| `--svg` | Shorthand for `--format svg` | — |
| `--box-size, --size PX` | Pixels per QR module (PNG only; SVG scales freely; PNG side capped at 10000 px) | `10` |
| `--quiet-zone MODULES` | Quiet-zone (margin) width around the code in modules (0–32; the QR spec recommends 4). Applies to PNG, SVG, batch and logo output | `4` |
| `--border MODULES` | Same setting as `--quiet-zone` (older name; passing both is an error unless they agree) | `4` |
| `--error-correction, --ec {L,M,Q,H}` | Error correction level (L ~7%, M ~15%, Q ~25%, H ~30%); lowercase accepted | `M` |
| `--qr-version N` | QR version (code size) 1–40, 21×21 to 177×177 modules; a version too small for the data at the chosen error correction is an error, not a silent resize (spelled `--qr-version` because `--version` prints this tool's version) | smallest that fits |
| `--ecc-boost` | Raise error correction to the highest level that still fits in the same QR version (auto-selected or `--qr-version`) — more redundancy, same size; no-op when already H or nothing higher fits | off |
| `--logo FILE` | Image file to overlay at the centre of the code (PNG only) | — |
| `--logo-size PCT` | Logo size as a percentage of the code's side (5–30; validated even without `--logo`) | `20` |
| `--border-radius FRACTION` | Corner radius of the dark modules as a fraction of one module, 0–0.5 (only exposed corners are rounded, so finder patterns keep their structure; applies to PNG, SVG and batch, composes with colours, quiet zone, box size and logo; not the margin — that is `--border`/`--quiet-zone`) | `0` (square) |
| `--fill-color COLOR` | Colour of the dark modules: a hex colour like `#1a2b3c` (or `#abc`) or a colour name like `red` (must differ from `--back-color`) | `black` |
| `--back-color COLOR` | Background (quiet-zone) colour: a hex colour or a colour name (must differ from `--fill-color`) | `white` |
| `--batch FILE` | Batch mode: one QR code per payload line of FILE (blank lines and `#`-comments skipped) into `--out-dir` | — |
| `--out-dir DIR` | Output directory for `--batch` mode (created if needed) | `qr-batch` |
| `--version` | Print version and exit | — |

Exactly one of `--text`, `--url`, `--wifi`, `--email`, `--sms`, `--phone`, `--whatsapp`, `--bitcoin`, `--ethereum`, `--geo`, `--vcard`, `--contact`, `--calendar`, or `--batch` is required.
`--batch` cannot be combined with `--text`/`--url`/`--wifi`/`--email`/`--sms`/`--phone`/`--whatsapp`/`--bitcoin`/`--ethereum`/`--geo`/`--vcard`/`--contact`/`--calendar` or with
`--out` (use `--out-dir` instead). `--password`/`--auth`/`--wifi-hidden` only apply with
`--wifi`, `--email-subject`/`--email-body` only with `--email`, `--sms-body`
only with `--sms`, `--whatsapp-text` only with `--whatsapp`,
`--btc-*` only with `--bitcoin`, `--eth-*` only with `--ethereum`, `--geo-label`
only with `--geo`, the
`--vcard-*` fields only with `--vcard`, the
`--contact-*` fields only with `--contact`, and the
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
- **SVG output is one `<rect>` per dark module** (or one rounded
  `<path>` with `--border-radius`), in module units with a `viewBox`,
  so it scales cleanly. `--box-size` only sets the physical size
  written into the file (10 = 1mm per module) — size it in your
  layout instead.
- **Rounded modules.** `--border-radius FRACTION` (new in v1.13.0)
  rounds the corners of the dark modules, as a fraction of one
  module: `0` (the default) is the classic square rendering, `0.5`
  makes an isolated module a circle. Only *exposed* corners are
  rounded — a corner touching a dark neighbour stays square — so
  connected modules keep straight shared edges and the finder
  patterns keep their structure; the code remains a valid QR code,
  just with a softened outline. It works for PNG (antialiased) and
  SVG, in batch mode, and composes with colours, `--quiet-zone`,
  `--box-size` and `--logo`. Values outside 0–0.5 exit 2. At very
  small `--box-size` values the rounding is sub-pixel, so use a
  larger box size (and test-scan) for print. Note `--border` is the
  quiet-zone margin, not this radius.
- **Quiet zone.** `--quiet-zone` (alias `--border`) sets the margin
  around the code in modules, 0–32, default 4 — for PNG, SVG, batch
  and logo output alike. The QR spec recommends 4 modules; below that
  the surrounding page or label has to supply the margin or scanners
  may fail to find the code. Passing both flags with different values
  is an error.
- **Custom colours.** `--fill-color`/`--back-color` take a hex colour
  (`#RGB`/`#RRGGBB`) or a colour name for the dark modules and the
  background, in PNG and SVG. (Fixed in v1.13.0: SVG colours used
  to be written as invalid `fill_color=`/`back_color=` attributes on
  the root element, so every SVG actually rendered black on
  transparent whatever was asked for; the background is now a real
  rect and the modules carry the fill.) Only `#RGB`/`#RRGGBB` and
  colour names are accepted: alpha forms like `#00000000` or
  `rgba(...)` are rejected (fixed in v1.14.0 — they used to pass
  validation, then render fully transparent, invisible modules in
  SVG while PNG dropped the alpha and rendered black). The two must differ — identical colours
  (including equivalent spellings like `white` vs `#fff`) are rejected
  instead of producing an invisible, unscannable square. A centre
  logo is supported with `--logo FILE` (PNG output only): the logo is
  scaled to 5–30% of the code's side (default 20%), pasted over a white
  backing, and error correction is raised to H automatically unless
  already H — a logo covers part of the code, so the extra redundancy
  keeps it scannable. Keep the logo small (≤20%) for the most reliable
  scans, and test the result with a phone before printing.
- **QR version and error-correction boost.** `--qr-version N`
  (new in v1.12.0) fixes the code size at version 1–40 instead of
  auto-selecting the smallest that fits — for layouts that need a
  predictable module count. A version too small for the payload at
  the chosen error-correction level is a clean error naming the
  version (use a larger `--qr-version`, a lower
  `--error-correction`, or shorten the input), never a silent
  resize. `--ecc-boost` then raises error correction to the highest
  level that still fits in that same version: e.g.
  `--url https://example.com --ecc-boost` stays version 2 but goes
  from M to Q (H would need version 3), reported with a note on
  stderr. Boosting is a no-op when already H (including via
  `--logo`, which raises to H itself) or when nothing higher fits,
  and in `--batch` mode it is resolved per payload, so lines may end
  up at different levels. A larger fixed version leaves more room,
  so `--qr-version 10 --ecc-boost` reaches H for small payloads.
- **PNG size is capped.** A PNG side over 10000×10000 px is refused
  before rendering. Fixed in v1.12.0: `--box-size` had no upper
  bound, so `--box-size 100000` tried to allocate a
  ~2.9-million-pixel-side image and hung/OOMed instead of failing;
  it now exits 1 naming the size it would have made. SVG output is
  vector and unaffected (`--box-size` has no effect there).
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
- **Phone and WhatsApp payloads are `tel:` / `wa.me` links.**
  `--phone NUMBER` (new in v1.15.0) encodes `tel:<number>` so scanning
  opens the dialler; `--whatsapp NUMBER` encodes
  `https://wa.me/<digits>` so scanning opens a WhatsApp chat, with
  `--whatsapp-text` pre-filling the message (`?text=`, percent-encoded).
  Unlike `--sms` (kept verbatim), separators — spaces, dashes,
  parentheses, dots — are stripped in both modes, and a leading `+` is
  kept for `tel:` but dropped for `wa.me`, which takes digits only.
  Letters and other junk are rejected, as are unbalanced parentheses
  and digit counts outside 3–15 (`--phone`, so short codes like `112`
  work) / 7–15 (`--whatsapp`, a full international number — country
  code first, e.g. `62...` for Indonesia, not `08...`; a leading `0`
  is rejected since v1.16.0 — it used to encode a `wa.me/08...` link
  WhatsApp refuses); bad numbers exit 2. The tool cannot check that a number is actually registered
  on WhatsApp.
- **Crypto payment payloads follow BIP21 / EIP-681.** `--bitcoin`
  (new in v1.16.0) encodes `bitcoin:<address>?amount=&label=&message=`;
  the address checksum is verified (base58check `1...`/`3...` and
  bech32/bech32m `bc1q...`/`bc1p...`, testnet included), so a typo'd
  address is refused instead of encoding a payment to nowhere. The
  amount is in BTC, at most 8 decimal places (satoshi precision).
  `--ethereum` encodes EIP-681: native ETH as
  `ethereum:<address>[@chainId]?value=<wei>` (`--eth-amount` is in ETH
  and converted exactly — amounts are parsed as decimal strings, never
  floats), or an ERC-20 transfer as
  `ethereum:<token>[@chainId]/transfer?address=<recipient>&uint256=<base units>`
  with `--eth-token` (+ `--eth-token-decimals`, default 18; USDC/USDT
  use 6). The EIP-55 address checksum is not verified (shape only:
  `0x` + 40 hex), and the tool cannot check that an address belongs to
  anyone or that a token contract is the real one — verify both before
  printing. Bad addresses/amounts exit 2.
- **vCard payloads follow vCard 3.0.** `--vcard NAME` writes `N` (last
  word as family name) and `FN`, plus `ORG`, `TITLE`, one `TEL;TYPE=CELL`
  line per `--vcard-phone`, `EMAIL` and `URL` when given. Values are
  vCard-escaped (`\`, newline, `;`, `,`); other control characters are
  rejected, and the email gets the same validation as `--email`.
- **MECARD payloads are the compact one-line contact card.**
  `--contact NAME` (new in v1.14.0) writes
  `MECARD:N:Family,Given;...;;` plus `ORG`, `TITLE`, one `TEL` per
  `--contact-phone`, `EMAIL`, `URL`, `ADR` (`--contact-address`) and
  `NOTE` (`--contact-note`) when given. Values are MECARD-escaped
  (`\`, `;`, `:`, `,` — a URL's colon included); control characters
  are rejected, phones must look like phone numbers (same check as
  `--sms`), and the email gets the same validation as `--email`.
  Prefer `--vcard` if a scanner mishandles MECARD; both scan into
  the phone's contacts on Android and iOS.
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
  rare scanner app may not recognise it. `--wifi-hidden` (new in
  v1.14.0) adds the de-facto `H:true` field for a hidden SSID, so the
  phone probes for the network by name. Passwords are validated before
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

- **v1.16.0** — `--bitcoin` / `--btc-amount` / `--btc-label` /
  `--btc-message` (BIP21 payment QR codes, address checksum verified)
  and `--ethereum` / `--eth-amount` / `--eth-chain-id` / `--eth-token` /
  `--eth-token-decimals` (EIP-681 native-ETH and ERC-20 transfer
  payment QR codes, exact decimal-to-wei/base-unit conversion);
  `--whatsapp` numbers with a leading `0` are now rejected (they
  encoded `wa.me/08...` links WhatsApp refuses).
- **v1.15.0** — `--phone` (`tel:` call QR codes) and `--whatsapp` /
  `--whatsapp-text` (`https://wa.me/` chat QR codes with an optional
  pre-filled message); calendar `DTSTART`/`DTEND` years below 1000 are
  now zero-padded (`09990102`, not the invalid 7-digit `9990102`).
- **v1.14.0** — `--wifi-hidden` (hidden-SSID `H:true` field for
  `--wifi`); `--contact` MECARD contact cards (`--contact-phone`,
  `--contact-email`, `--contact-org`, `--contact-title`,
  `--contact-url`, `--contact-address`, `--contact-note`); alpha
  colours (`#00000000`, `rgba(...)`, ...) are rejected instead of
  rendering invisible SVG modules.
- **v1.13.0** — `--border-radius FRACTION` (rounded dark modules,
  0–0.5 of a module, exposed corners only, PNG and SVG); SVG
  `--fill-color`/`--back-color` now actually render (they were
  invalid attributes before, so SVGs were always black on
  transparent).
- **v1.12.0** — `--qr-version N` (fix QR size 1–40) and `--ecc-boost`
  (highest error correction that fits in the same version); PNG side
  capped at 10000 px so a huge `--box-size` fails cleanly instead of
  hanging on a giant allocation.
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
