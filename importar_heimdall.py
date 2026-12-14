"""Importa los enlaces activos de Heimdall a data/links.json (sólo lee la base de datos de Heimdall).

Uso:
  python3 importar_heimdall.py <carpeta config/www de Heimdall> [host1,host2,...]

Los hosts opcionales (IP o nombre del servidor) se sustituyen en las URLs por {host},
para que los enlaces valgan desde cualquier red. Sobrescribe data/links.json: haz copia antes.
"""
import json
import os
import re
import shutil
import sqlite3
import sys
from pathlib import Path

if len(sys.argv) < 2:
    sys.exit(__doc__)
HEIMDALL = Path(sys.argv[1]).expanduser()
SERVER_HOSTS = [h.strip() for h in (sys.argv[2] if len(sys.argv) > 2 else "").split(",") if h.strip()]
DATA = Path(os.environ.get("LAUNCHER_DATA") or Path(__file__).resolve().parent / "data")

db = sqlite3.connect(f"file:{HEIMDALL / 'app.sqlite'}?immutable=1", uri=True)
db.row_factory = sqlite3.Row
rows = db.execute("SELECT id, title, url, colour, icon FROM items WHERE deleted_at IS NULL AND type = 0").fetchall()

(DATA / "icons").mkdir(parents=True, exist_ok=True)
links = []
for r in rows:
    url = r["url"]
    for h in SERVER_HOSTS:
        url = re.sub(rf"^(https?://){re.escape(h)}(?=[:/]|$)", r"\1{host}", url)
    icon = ""
    if r["icon"] and (HEIMDALL / r["icon"]).exists():
        icon = "icons/" + Path(r["icon"]).name
        shutil.copy2(HEIMDALL / r["icon"], DATA / icon)
    links.append({"id": f"h{r['id']}", "name": r["title"], "url": url, "icon": icon,
                  "color": r["colour"] or "#2a78d6", "group": ""})

(DATA / "links.json").write_text(json.dumps(links, indent=2, ensure_ascii=False))
for l in links:
    print(f"{l['name']:20} {l['url']:40} {l['icon']}")
