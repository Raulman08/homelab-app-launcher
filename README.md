# Lanzador

![Main view of the launcher on desktop](docs/screenshots/main.webp)

<p>
<img src="docs/screenshots/edit.webp" alt="Edit mode with drag-to-reorder and add button" width="62%">
<img src="docs/screenshots/mobile.webp" alt="Mobile view (390x844)" width="22%">
</p>

A tiny, self-hosted start page for your home server: a grid of app icons (iOS home screen style) with live up/down status, auto-discovery of web apps running on the server, and a PIN-protected edit mode. One Python file, standard library only, no database, no build step. A lightweight alternative to Heimdall-style dashboards.

> The user interface is in Spanish. The code is documented in Spanish; this README is in English.

[Versión en español](README.es.md)

## Features

- **Home-screen grid** with icons, colors and optional groups; installable as a PWA (add to home screen on iOS/Android).
- **`{host}` placeholder in URLs**: `http://{host}:8096/` is replaced with whatever host you used to open the launcher (LAN IP, VPN IP, hostname), so the same links work from every network.
- **Live status**: every link is checked every 30 s from the server itself; tiles show a green/red dot.
- **Discovery**: lists web apps listening on the server's ports that are not in your launcher yet, with their page title, so you can add them in one tap.
- **Icons**: fetch the app's own favicon / apple-touch-icon, pick a logo from the [homarr-labs/dashboard-icons](https://github.com/homarr-labs/dashboard-icons) catalog (suggested by name), upload an image, or use the initial letter.
- **Edit mode** behind a PIN: add, edit, delete and reorder (drag) apps.
- **Security**: PIN hashed with scrypt, 12 h `HttpOnly`/`SameSite=Strict` edit cookie, 5 wrong PINs = 10 min lockout per IP, IP allow-list (private ranges by default), anti-CSRF header, strict CSP, no framing. The container runs read-only, as uid 1000, with all capabilities dropped.

## Requirements

- Docker with Docker Compose, on Linux (the container uses the host network; see below).
- Or Python 3.10+ to run it directly, with no packages to install.

## Installation (Docker)

```bash
git clone https://github.com/Raulman08/homelab-app-launcher.git
cd homelab-app-launcher
cp .env.example .env          # adjust LAUNCHER_BIND / LAUNCHER_PORT
mkdir -p data                 # must be writable by uid 1000
docker compose up -d --build
docker compose exec lanzador python app.py set-pin
```

Open `http://<server-ip>:8100` (with the default `LAUNCHER_BIND=127.0.0.1`, only from the server itself or through a reverse proxy; set it to your LAN/VPN address, `0.0.0.0` or `::` to reach it from other devices).

Tap the pencil button, enter the PIN and start adding apps. To start with some sample links: `cp examples/links.example.json data/links.json && cp -r examples/icons data/` (includes sample icons).

**Why host networking?** The launcher checks `127.0.0.1:<port>` to know whether each app is up and reads the host's listening ports to discover new apps. With a bridged network it would only see itself. Because of that, `LAUNCHER_BIND` and `LAUNCHER_PORT` decide directly where it listens on the host (there is no `ports:` mapping).

Update: `git pull && docker compose up -d --build`. Your data in `data/` is kept.

### Running without Docker

```bash
python3 app.py set-pin
LAUNCHER_BIND=0.0.0.0 LAUNCHER_PORT=8100 python3 app.py
```

## Configuration

Environment variables (`.env` is read by Docker Compose; see [`.env.example`](.env.example)):

| Variable | Default | Description |
|---|---|---|
| `LAUNCHER_BIND` | `127.0.0.1` | Listen address. `0.0.0.0` = all IPv4 interfaces, `::` = IPv4 + IPv6, or a specific (e.g. VPN) address. |
| `LAUNCHER_PORT` | `8100` | Listen port. |
| `LAUNCHER_NETS` | private ranges | Comma-separated CIDRs allowed to open the page. Default: loopback, `10/8`, `172.16/12`, `192.168/16`, `100.64/10` (Tailscale) and private IPv6. |
| `LAUNCHER_SERVER_HOSTS` | empty | Names/IPs that point to this server. Links using them are status-checked via `127.0.0.1`. Not needed for `{host}` links. |
| `LAUNCHER_DATA_DIR` | `./data` | Host data directory (Compose). Without Docker, use `LAUNCHER_DATA`. |
| `TZ` | `UTC` | Container time zone. |

Data directory (never commit it; it is in `.gitignore`):

| File | Contents |
|---|---|
| `links.json` | Your apps: `{id, name, url, icon, color, group}` |
| `config.json` | PIN hash (mode 600) |
| `icons/` | Uploaded or downloaded icons |
| `catalog.json` | Cached logo catalog (refreshed weekly from jsDelivr) |

Change the PIN at any time with `set-pin` (existing edit sessions last until they expire or the container restarts).

### Importing from Heimdall

```bash
python3 importar_heimdall.py /path/to/heimdall/config/www 192.0.2.10,myserver.lan
```

Reads Heimdall's `app.sqlite` (read-only), copies its icons and **overwrites** `data/links.json`. The optional host list is replaced with `{host}` in the URLs.

## Security notes

- Do not expose the launcher to the internet. Keep the default allow-list and reach it from your LAN or a VPN. Behind a reverse proxy, the allow-list sees the proxy's address.
- Viewing is not protected (only editing is): anyone allowed by `LAUNCHER_NETS` sees your app list.
- The status checker and the "fetch icon" feature make requests from the server to the URLs in your links, and accept self-signed certificates (common in home labs). Only people with the PIN can add links.
- Logo suggestions load preview images from `cdn.jsdelivr.net`; the catalog is downloaded from there too. Without internet access, everything else keeps working.

## Project layout

| Path | Contents |
|---|---|
| `app.py` | HTTP server, API, status checker, discovery, icons, `set-pin` |
| `static/` | Web UI (plain HTML, CSS, JavaScript) and app icons |
| `make_icons.py` | Regenerates the app icons in `static/` (no dependencies) |
| `importar_heimdall.py` | One-off import from Heimdall |
| `examples/` | Sample `links.json` + `icons/` (`cp -r examples/icons data/`) |
| `tests/` | `unittest` suite |

## Tests

```bash
python3 -m unittest discover -s tests
```

Tests use a temporary data directory and a random port on `127.0.0.1`, so they never touch a running instance.

## Limitations

- UI in Spanish only.
- One PIN, no user accounts.
- Discovery and local status checks need Linux host networking (`/proc/net/tcp`).

## License

[MIT](LICENSE)
