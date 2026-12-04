# qr-code-generator

A small, dependency-light command-line tool that generates a QR code **PNG
or SVG** from plain text, a URL, or WiFi credentials. Offline, no accounts,
no keys.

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

# SVG output — scalable vector, ideal for print (use --svg as shorthand)
python qr_generator.py --url https://example.com --format svg --out site.svg
python qr_generator.py --text "Hello, world!" --svg --out hello.svg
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
| `--out PATH` | Output path (extension adjusted to match `--format`) | `qr.png` |
| `--format {png,svg}` | Output format: `png` (raster) or `svg` (vector) | `png` |
| `--svg` | Shorthand for `--format svg` | — |
| `--box-size, --size PX` | Pixels per QR module (PNG only; SVG scales freely) | `10` |
| `--border MODULES` | Quiet-zone width in modules | `4` |
| `--error-correction, --ec {L,M,Q,H}` | Error correction level (L ~7%, M ~15%, Q ~25%, H ~30%); lowercase accepted | `M` |
| `--version` | Print version and exit | — |

Exactly one of `--text`, `--url`, or `--wifi` is required.

### Examples

```bash
# Large, high-redundancy code for a printed poster
python qr_generator.py --url https://example.com/menu --error-correction H --box-size 16 --out menu.png

# Same thing, shorter: --ec accepts lowercase too
python qr_generator.py --url https://example.com/menu --ec h --box-size 16 --out menu.png

# Small code for a screen
python qr_generator.py --text "Table 12" --box-size 6 --border 2 --out table12.png

# Crisp vector code for a poster or logo sheet (scales to any size)
python qr_generator.py --url https://example.com/menu --error-correction H --svg --out menu.svg
```

## Honest limits

- **PNG or SVG only.** No EPS, PDF, or other output formats.
- **SVG output is one `<rect>` per dark module** (via `qrcode`'s
  `SvgImage`), black on white. `--box-size` has no effect on SVG —
  the vector scales freely, so size it in your layout instead.
- **Black on white only.** No custom colors, logos, or embedded images in the
  code (those also reduce scannability).
- **Data capacity is finite.** A QR code holds at most ~2,953 bytes of binary
  data (less at higher error-correction levels). Very long inputs fail with a
  clear error instead of producing a broken image.
- **WiFi payloads follow the de-facto `WIFI:T:...;S:...;P:...;;` format.**
  It works on Android and iOS, but it is not an official standard, so a
  rare scanner app may not recognise it. Passwords are validated before
  encoding: WPA needs 8–63 characters, WEP needs 5/13 ASCII characters or
  10/26 hex digits, SSIDs are at most 32 characters, and control characters
  (e.g. newlines) are rejected — a code that cannot join the network is
  refused instead of printed.
- **No validation that a URL exists or is reachable.** The tool encodes the
  string you give it; a typo'd URL still produces a valid QR code that
  points at the typo'd URL.
- **Scanning depends on the reader.** A code printed too small, on a glossy
  surface, or with too little contrast may not scan even though the PNG is
  valid. Use `--error-correction H` and a larger `--box-size` for print.
```

## License

MIT — see [LICENSE](LICENSE).
