"""Genera los iconos de la app (PNG sin dependencias + SVG). Uso: python3 make_icons.py"""
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent / "static"
TOP, BOT = (57, 135, 229), (98, 80, 214)          # degradado azul -> violeta
TILES = [(250, 251, 252), (250, 251, 252), (250, 251, 252), (52, 199, 89)]  # 4 mini apps, una "en marcha"


def inside_round(x, y, x0, y0, w, h, r):
    cx = min(max(x, x0 + r), x0 + w - r)
    cy = min(max(y, y0 + r), y0 + h - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r and x0 <= x <= x0 + w and y0 <= y <= y0 + h


def render(size, ss=3, full_bleed=True):
    rows = []
    s = size * ss
    pad, gap = s * 0.22, s * 0.08
    cell = (s - 2 * pad - gap) / 2
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(ss):
                for sx in range(ss):
                    x, y = px * ss + sx + .5, py * ss + sy + .5
                    t = y / s
                    bg = tuple(TOP[i] + (BOT[i] - TOP[i]) * t for i in range(3))
                    a = 255 if full_bleed or inside_round(x, y, 0, 0, s, s, s * .225) else 0
                    col = bg
                    for i, c in enumerate(TILES):
                        x0 = pad + (i % 2) * (cell + gap)
                        y0 = pad + (i // 2) * (cell + gap)
                        if inside_round(x, y, x0, y0, cell, cell, cell * .28):
                            col = c
                    for i in range(3):
                        acc[i] += col[i] * a / 255
                    acc[3] += a
            n = ss * ss
            alpha = acc[3] / n
            row += bytes(int(acc[i] / n * 255 / alpha) if alpha else 0 for i in range(3)) + bytes([int(alpha)])
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


(OUT / "icon-180.png").write_bytes(render(180))
(OUT / "icon-512.png").write_bytes(render(512, ss=2))
(OUT / "icon-32.png").write_bytes(render(32, ss=4))
# favicon.ico con PNG embebidos (16, 32, 48): lo piden algunos navegadores en la raíz
_ico = [(s, render(s, ss=4)) for s in (16, 32, 48)]
_head = struct.pack("<HHH", 0, 1, len(_ico))
_off, _dir = 6 + 16 * len(_ico), b""
for s, d in _ico:
    _dir += struct.pack("<BBBBHHII", s, s, 0, 0, 1, 32, len(d), _off)
    _off += len(d)
(OUT / "favicon.ico").write_bytes(_head + _dir + b"".join(d for _, d in _ico))
(OUT / "icon.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3987e5"/><stop offset="1" stop-color="#6250d6"/></linearGradient></defs>
<rect width="100" height="100" rx="22.5" fill="url(#g)"/>
<g fill="#fafbfc"><rect x="22" y="22" width="24" height="24" rx="6.7"/><rect x="54" y="22" width="24" height="24" rx="6.7"/><rect x="22" y="54" width="24" height="24" rx="6.7"/></g>
<rect x="54" y="54" width="24" height="24" rx="6.7" fill="#34c759"/></svg>
''')
print("iconos generados")
