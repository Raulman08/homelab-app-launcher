"""Lanzador — página de inicio con los enlaces a las webs del servidor.

Sin dependencias (sólo librería estándar). Datos en ./data (o LAUNCHER_DATA):
  links.json   enlaces {id, name, url, icon, color, group}
  config.json  hash del PIN de edición (permisos 600)
  icons/       iconos subidos o descargados

Las URLs pueden usar {host}: se sustituye por el host desde el que se abre la página
(IP de la LAN, IP de Tailscale o nombre MagicDNS), así los enlaces valen en cualquier red.

Configuración por variables de entorno (ver .env.example):
  LAUNCHER_PORT          puerto (8100 por defecto)
  LAUNCHER_BIND          dirección de escucha (127.0.0.1 por defecto; "::" = todas, IPv4 + IPv6)
  LAUNCHER_NETS          redes que pueden abrir la página (CIDR separados por comas)
  LAUNCHER_SERVER_HOSTS  nombres/IPs con los que se llega a este servidor (para comprobar el estado en local)
  LAUNCHER_DATA          carpeta de datos (./data por defecto)

Uso:
  python app.py               # servidor
  python app.py set-pin       # define el PIN de edición
"""
import base64
import getpass
import hashlib
import hmac
import html
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import socket
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("LAUNCHER_DATA") or BASE / "data").resolve()
ICONS = DATA / "icons"
STATIC = BASE / "static"
LINKS = DATA / "links.json"
CONFIG = DATA / "config.json"
PORT = int(os.environ.get("LAUNCHER_PORT") or "8100")
BIND = os.environ.get("LAUNCHER_BIND") or "127.0.0.1"
# Por defecto: localhost y rangos privados (LAN, CGNAT de Tailscale/VPN). Nunca expongas el lanzador a internet.
ALLOWED = [ipaddress.ip_network(n.strip()) for n in (os.environ.get("LAUNCHER_NETS") or
           "127.0.0.0/8,::1/128,192.168.0.0/16,172.16.0.0/12,10.0.0.0/8,100.64.0.0/10,fd7a:115c:a1e0::/48,fc00::/7"
           ).split(",") if n.strip()]
SERVER_HOSTS = {"127.0.0.1", "localhost", "::1"} | {
    h.strip() for h in (os.environ.get("LAUNCHER_SERVER_HOSTS") or "").split(",") if h.strip()}
COOKIE = "lz_edit"
EDIT_TTL = 12 * 3600
NOT_WEB = {22, 25, 53, 111, 631, 1883, 5432, 6379, 25565, 41641}
# Catálogo de logos de apps conocidas (el mismo que usan Homarr y otros paneles)
CATALOG_CDN = "https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons"
CATALOG_FILE = DATA / "catalog.json"
CATALOG_TTL = 7 * 86400
catalog_cache = {"ts": 0, "items": []}

lock = threading.Lock()
edit_tokens: dict[str, float] = {}
pin_fails: dict[str, list[float]] = {}
status: dict[str, dict] = {}
discover_cache = {"ts": 0, "items": []}

_insecure = ssl.create_default_context()
_insecure.check_hostname = False
_insecure.verify_mode = ssl.CERT_NONE


# ---------------- datos ----------------
def read_json(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def write_json(p: Path, data, mode=0o644):
    DATA.mkdir(exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    os.chmod(tmp, mode)
    os.replace(tmp, p)


def load_links() -> list:
    return read_json(LINKS, [])


def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    return "scrypt$" + salt.hex() + "$" + hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32).hex()


def check_pin(pin: str) -> bool:
    stored = read_json(CONFIG, {}).get("pin_hash")
    if not stored:
        return False
    _, salt, h = stored.split("$")
    calc = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32).hex()
    return hmac.compare_digest(calc, h)


# ---------------- comprobación de estado ----------------
def probe_url(url: str) -> str:
    """Convierte la URL del enlace en una dirección comprobable desde el propio servidor."""
    url = url.replace("{host}", "127.0.0.1")
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    if host in SERVER_HOSTS:
        netloc = "127.0.0.1" + (f":{u.port}" if u.port else "")
        url = urllib.parse.urlunsplit((u.scheme, netloc, u.path or "/", u.query, ""))
    return url


def _probe(url: str, timeout: int) -> tuple[bool, int | None]:
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "lanzador/1.0"})
        with urllib.request.urlopen(req, timeout=timeout, context=_insecure) as r:
            return True, r.status
    except urllib.error.HTTPError as e:  # responde, aunque sea 401/404: está en marcha
        return e.code < 500, e.code
    except Exception:
        return False, None


def check(url: str, timeout=4) -> tuple[bool, int | None]:
    local = probe_url(url)
    ok, code = _probe(local, timeout)
    # Apps publicadas por un proxy en otra dirección (p. ej. `tailscale serve` en https://<máquina>.<red>.ts.net/)
    # no escuchan en 127.0.0.1:443: si falla la conexión local, se reintenta con la URL real.
    if not ok and code is None and local != url and "{host}" not in url:
        ok, code = _probe(url, timeout)
    return ok, code


def status_loop():
    while True:
        for link in load_links():
            ok, code = check(link.get("url", ""))
            with lock:
                status[link["id"]] = {"up": ok, "code": code, "ts": int(time.time())}
        time.sleep(30)


# ---------------- descubrimiento de webs ----------------
def listening_ports() -> set[int]:
    ports = set()
    for f in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = open(f).read().splitlines()[1:]
        except OSError:
            continue
        for ln in lines:
            parts = ln.split()
            if parts[3] != "0A":  # LISTEN
                continue
            addr, port = parts[1].split(":")
            port = int(port, 16)
            # sólo lo que escucha en todas las interfaces (no lo exclusivo de localhost)
            if set(addr) <= {"0"}:
                ports.add(port)
    return ports


def page_title(port: int) -> tuple[str, str] | None:
    for scheme in ("https", "http"):
        try:
            req = urllib.request.Request(f"{scheme}://127.0.0.1:{port}/", headers={"User-Agent": "lanzador/1.0"})
            with urllib.request.urlopen(req, timeout=3, context=_insecure) as r:
                body = r.read(65536).decode("utf-8", "replace")
            m = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
            return scheme, html.unescape(m.group(1).strip())[:60] if m else f"Puerto {port}"
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return scheme, f"Puerto {port}"
        except Exception:
            continue
    return None


def link_port(url: str) -> int | None:
    u = urllib.parse.urlsplit(url.replace("{host}", "h"))
    return u.port or ({"http": 80, "https": 443}.get(u.scheme))


def discover():
    if time.time() - discover_cache["ts"] < 60:
        return discover_cache["items"]
    used = {link_port(l["url"]) for l in load_links()}
    items = []
    for port in sorted(listening_ports() - used - NOT_WEB - {PORT}):
        r = page_title(port)
        if r:
            items.append({"port": port, "scheme": r[0], "title": r[1], "url": f"{r[0]}://{{host}}:{port}/"})
    discover_cache.update(ts=time.time(), items=items)
    return items


# ---------------- iconos ----------------
def save_icon(data: bytes, ext: str) -> str:
    if len(data) > 1_500_000:
        raise ValueError("Imagen demasiado grande (máx. 1,5 MB)")
    if ext not in ("png", "jpg", "jpeg", "svg", "webp", "ico", "gif"):
        raise ValueError("Formato no admitido")
    ICONS.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha1(data).hexdigest()[:16] + "." + ext
    (ICONS / name).write_bytes(data)
    return "icons/" + name


def fetch_icon(url: str) -> str:
    """Busca el mejor icono de una web: apple-touch-icon > icon > /favicon.ico."""
    base = probe_url(url)
    with urllib.request.urlopen(urllib.request.Request(base, headers={"User-Agent": "lanzador/1.0"}),
                                timeout=5, context=_insecure) as r:
        body = r.read(200000).decode("utf-8", "replace")
        final = r.geturl()
    cands = []
    for m in re.finditer(r"<link\b[^>]*>", body, re.I):
        tag = m.group(0)
        rel = re.search(r'rel=["\']([^"\']+)', tag, re.I)
        href = re.search(r'href=["\']([^"\']+)', tag, re.I)
        if rel and href and "icon" in rel.group(1).lower():
            score = 3 if "apple" in rel.group(1).lower() else 2 if ".svg" in href.group(1) else 1
            cands.append((score, href.group(1)))
    cands.sort(reverse=True)
    cands.append((0, "/favicon.ico"))
    for _, href in cands:
        try:
            u = urllib.parse.urljoin(final, href)
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "lanzador/1.0"}),
                                        timeout=5, context=_insecure) as r:
                data = r.read(1_500_001)
                ctype = r.headers.get_content_type()
            ext = {"image/png": "png", "image/svg+xml": "svg", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico",
                   "image/webp": "webp", "image/jpeg": "jpg", "image/gif": "gif"}.get(ctype)
            if ext and data:
                return save_icon(data, ext)
        except Exception:
            continue
    raise ValueError("La web no tiene icono")


# ---------------- catálogo de logos ----------------
def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def catalog() -> list:
    """Lista [{name, base, keys}] descargada del CDN y guardada en data/catalog.json (se renueva cada semana)."""
    if catalog_cache["items"] and time.time() - catalog_cache["ts"] < CATALOG_TTL:
        return catalog_cache["items"]
    meta = None
    fresh = CATALOG_FILE.exists() and time.time() - CATALOG_FILE.stat().st_mtime < CATALOG_TTL
    if not fresh:
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{CATALOG_CDN}/metadata.json",
                                        headers={"User-Agent": "lanzador/1.0"}), timeout=20) as r:
                meta = json.loads(r.read())
            write_json(CATALOG_FILE, meta)
        except Exception:
            meta = None
    if meta is None:
        meta = read_json(CATALOG_FILE, {})
    items = []
    for name, m in meta.items():
        keys = {norm(name), norm(name.replace("-", " "))} | {norm(a) for a in m.get("aliases", [])}
        items.append({"name": name, "base": m.get("base", "png"), "keys": sorted(k for k in keys if k)})
    catalog_cache.update(ts=time.time(), items=items)
    return items


def suggest(q: str, limit=8) -> list:
    nq = norm(q)
    if len(nq) < 2:
        return []
    words = [norm(w) for w in re.split(r"[\s·\-_|:]+", q) if len(norm(w)) >= 3]
    scored = []
    for it in catalog():
        best = 0
        for k in it["keys"]:
            if k == nq:
                best = 100
            elif k.startswith(nq) or nq.startswith(k) and len(k) >= 4:
                best = max(best, 80 - abs(len(k) - len(nq)))
            elif nq in k or (len(k) >= 4 and k in nq):
                best = max(best, 60 - abs(len(k) - len(nq)))
            elif any(w == k or (len(w) >= 4 and k.startswith(w)) for w in words):
                best = max(best, 50)
        if best:
            scored.append((best, it["name"], it["base"]))
    scored.sort(key=lambda x: (-x[0], len(x[1])))
    return [{"name": n, "exact": s == 100,
             "preview": f"{CATALOG_CDN}/{'svg' if b == 'svg' else 'png'}/{n}.{'svg' if b == 'svg' else 'png'}"}
            for s, n, b in scored[:limit]]


def catalog_icon(name: str) -> str:
    it = next((i for i in catalog() if i["name"] == name), None)
    if not it or not re.match(r"^[a-z0-9.-]+$", name):
        raise ValueError("Ese logo no está en el catálogo")
    ext = "svg" if it["base"] == "svg" else "png"
    with urllib.request.urlopen(urllib.request.Request(f"{CATALOG_CDN}/{ext}/{name}.{ext}",
                                headers={"User-Agent": "lanzador/1.0"}), timeout=15) as r:
        return save_icon(r.read(1_500_001), ext)


# ---------------- HTTP ----------------
class Handler(BaseHTTPRequestHandler):
    server_version = "lanzador"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass

    # --- utilidades ---
    def ip_ok(self) -> bool:
        try:
            a = ipaddress.ip_address(self.client_address[0])
            if a.version == 6 and a.ipv4_mapped:
                a = a.ipv4_mapped
            return any(a in n for n in ALLOWED)
        except ValueError:
            return False

    def send(self, code, body=b"", ctype="application/json", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data: https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline'; "
                         "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def editing(self) -> bool:
        c = SimpleCookie(self.headers.get("Cookie", ""))
        tok = c[COOKIE].value if COOKIE in c else ""
        exp = edit_tokens.get(hashlib.sha256(tok.encode()).hexdigest()) if tok else None
        return bool(exp and exp > time.time())

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 3_000_000:
            raise ValueError("Petición demasiado grande")
        return json.loads(self.rfile.read(n) or b"{}")

    def static(self, path: Path, cache="no-cache"):
        try:
            data = path.read_bytes()
        except OSError:
            return self.send(404, {"error": "No encontrado"})
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".webmanifest":
            ctype = "application/manifest+json"
        self.send(200, data, ctype, {"Cache-Control": cache})

    # --- GET ---
    def do_GET(self):
        if not self.ip_ok():
            return self.send(403, {"error": "Red no permitida"})
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/", "/index.html"):
            return self.static(STATIC / "index.html")
        if path.startswith("/static/"):
            p = (STATIC / path[8:]).resolve()
            return self.static(p) if p.is_relative_to(STATIC) else self.send(404, "")
        if path.startswith("/icons/"):
            p = (ICONS / path[7:]).resolve()
            if not p.is_relative_to(ICONS):
                return self.send(404, "")
            return self.static(p, "public, max-age=604800")
        if path == "/manifest.webmanifest":
            return self.static(STATIC / "manifest.webmanifest")
        # Safari y otros navegadores piden estos iconos en la raíz aunque el HTML diga otra cosa
        if path == "/favicon.ico":
            return self.static(STATIC / "favicon.ico", "public, max-age=86400")
        if path in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
            return self.static(STATIC / "icon-180.png", "public, max-age=86400")
        if path == "/api/links":
            return self.send(200, {"links": load_links(), "editing": self.editing(),
                                   "has_pin": bool(read_json(CONFIG, {}).get("pin_hash"))})
        if path == "/api/status":
            with lock:
                return self.send(200, dict(status))
        if path == "/api/icon/suggest":
            if not self.editing():
                return self.send(401, {"error": "Modo edición necesario"})
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("q", [""])[0][:60]
            return self.send(200, suggest(q))
        if path == "/api/discover":
            if not self.editing():
                return self.send(401, {"error": "Modo edición necesario"})
            return self.send(200, discover())
        return self.send(404, {"error": "No encontrado"})

    do_HEAD = do_GET

    # --- POST ---
    def do_POST(self):
        if not self.ip_ok():
            return self.send(403, {"error": "Red no permitida"})
        if self.headers.get("X-Lanzador") != "1":  # anti-CSRF
            return self.send(403, {"error": "Cabecera requerida"})
        path = urllib.parse.urlsplit(self.path).path
        try:
            data = self.body()
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        ip = self.client_address[0]

        if path == "/api/pin":
            now = time.time()
            fails = [t for t in pin_fails.get(ip, []) if now - t < 600]
            pin_fails[ip] = fails
            if len(fails) >= 5:
                return self.send(429, {"error": "Demasiados intentos: espera 10 minutos"})
            if not check_pin(str(data.get("pin", ""))):
                fails.append(now)
                time.sleep(0.8)
                return self.send(401, {"error": "PIN incorrecto" if read_json(CONFIG, {}).get("pin_hash")
                                       else "Aún no hay PIN: créalo con set-pin"})
            tok = secrets.token_urlsafe(32)
            edit_tokens[hashlib.sha256(tok.encode()).hexdigest()] = now + EDIT_TTL
            return self.send(200, {"ok": True}, headers={
                "Set-Cookie": f"{COOKIE}={tok}; Max-Age={EDIT_TTL}; Path=/; HttpOnly; SameSite=Strict"})
        if path == "/api/logout":
            c = SimpleCookie(self.headers.get("Cookie", ""))
            if COOKIE in c:
                edit_tokens.pop(hashlib.sha256(c[COOKIE].value.encode()).hexdigest(), None)
            return self.send(200, {"ok": True}, headers={"Set-Cookie": f"{COOKIE}=; Max-Age=0; Path=/"})

        if not self.editing():
            return self.send(401, {"error": "Modo edición necesario"})
        try:
            if path == "/api/links":
                links = []
                for l in data.get("links", [])[:200]:
                    url = str(l.get("url", "")).strip()[:500]
                    if not re.match(r"^https?://", url):
                        raise ValueError(f"URL no válida: {url}")
                    icon = str(l.get("icon") or "")
                    if icon and not re.match(r"^icons/[\w.-]+$", icon):
                        icon = ""
                    links.append({"id": str(l.get("id") or secrets.token_hex(4))[:16],
                                  "name": str(l.get("name", "")).strip()[:40] or "Sin nombre", "url": url,
                                  "icon": icon, "color": str(l.get("color") or "#2a78d6")[:9],
                                  "group": str(l.get("group") or "").strip()[:30]})
                write_json(LINKS, links)
                discover_cache["ts"] = 0
                threading.Thread(target=refresh_status, daemon=True).start()
                return self.send(200, {"ok": True})
            if path == "/api/icon/upload":
                m = re.match(r"^data:image/([\w.+-]+);base64,(.+)$", str(data.get("data", "")), re.S)
                if not m:
                    raise ValueError("Imagen no válida")
                ext = {"svg+xml": "svg", "x-icon": "ico", "vnd.microsoft.icon": "ico", "jpeg": "jpg"}.get(m.group(1), m.group(1))
                return self.send(200, {"icon": save_icon(base64.b64decode(m.group(2)), ext)})
            if path == "/api/icon/catalog":
                return self.send(200, {"icon": catalog_icon(str(data.get("name", "")))})
            if path == "/api/icon/fetch":
                return self.send(200, {"icon": fetch_icon(str(data.get("url", "")))})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except Exception as e:
            return self.send(500, {"error": f"{type(e).__name__}: {e}"})
        return self.send(404, {"error": "No encontrado"})


def refresh_status():
    for link in load_links():
        ok, code = check(link.get("url", ""))
        with lock:
            status[link["id"]] = {"up": ok, "code": code, "ts": int(time.time())}


def set_pin():
    pin = getpass.getpass("Nuevo PIN de edición (mín. 4 caracteres): ")
    if len(pin) < 4:
        sys.exit("Demasiado corto.")
    if getpass.getpass("Repite el PIN: ") != pin:
        sys.exit("No coinciden.")
    cfg = read_json(CONFIG, {})
    cfg["pin_hash"] = hash_pin(pin)
    write_json(CONFIG, cfg, 0o600)
    print("PIN guardado.")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    address_family = socket.AF_INET6 if ":" in BIND else socket.AF_INET

    def server_bind(self):
        if self.address_family == socket.AF_INET6 and BIND == "::":
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)  # IPv4 + IPv6
        super().server_bind()


if __name__ == "__main__":
    if sys.argv[1:] == ["set-pin"]:
        set_pin()
        sys.exit()
    DATA.mkdir(exist_ok=True)
    threading.Thread(target=status_loop, daemon=True).start()
    threading.Thread(target=catalog, daemon=True).start()  # precarga el catálogo de logos
    print(f"Lanzador en {BIND} puerto {PORT}", flush=True)
    Server((BIND, PORT), Handler).serve_forever()
