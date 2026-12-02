# qr-code-generator

A small, dependency-light command-line tool that generates a QR code PNG
from plain text, a URL, or WiFi credentials. Offline, no accounts, no keys.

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
```

### Options

| Flag | Description | Default |
| --- | --- | --- |
| `--text TEXT` | Plain text to encode | — |
| `--url URL` | URL to encode | — |
| `--wifi SSID` | WiFi network name (SSID) to encode | — |
| `--password PASSWORD` | WiFi password (required unless `--auth nopass`) | — |
| `--auth {WPA,WEP,nopass}` | WiFi security type | `WPA` |
| `--out PATH` | Output PNG path | `qr.png` |
| `--box-size, --size PX` | Pixels per QR module | `10` |
| `--border MODULES` | Quiet-zone width in modules | `4` |
| `--error-correction {L,M,Q,H}` | Error correction level (L ~7%, M ~15%, Q ~25%, H ~30%) | `M` |
| `--version` | Print version and exit | — |

Exactly one of `--text`, `--url`, or `--wifi` is required.

### Examples

```bash
# Large, high-redundancy code for a printed poster
python qr_generator.py --url https://example.com/menu --error-correction H --box-size 16 --out menu.png

# Small code for a screen
python qr_generator.py --text "Table 12" --box-size 6 --border 2 --out table12.png
```

## Honest limits

- **PNG only.** No SVG, EPS, or other output formats.
- **Black on white only.** No custom colors, logos, or embedded images in the
  code (those also reduce scannability).
- **Data capacity is finite.** A QR code holds at most ~2,953 bytes of binary
  data (less at higher error-correction levels). Very long inputs fail with a
  clear error instead of producing a broken image.
- **WiFi payloads follow the de-facto `WIFI:T:...;S:...;P:...;;` format.**
  It works on Android and iOS, but it is not an official standard, so a
  rare scanner app may not recognise it.
- **No validation that a URL exists or is reachable.** The tool encodes the
  string you give it; a typo'd URL still produces a valid QR code that
  points at the typo'd URL.
- **Scanning depends on the reader.** A code printed too small, on a glossy
  surface, or with too little contrast may not scan even though the PNG is
  valid. Use `--error-correction H` and a larger `--box-size` for print.
```

## License

MIT — see [LICENSE](LICENSE).
