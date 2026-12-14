# Lanzador (español)

![Vista principal del lanzador en escritorio](docs/screenshots/main.webp)

<p>
<img src="docs/screenshots/edit.webp" alt="Modo edición: arrastrar para ordenar, borrar y añadir" width="62%">
<img src="docs/screenshots/mobile.webp" alt="Vista móvil (390x844)" width="22%">
</p>

Página de inicio autoalojada y mínima para tu servidor casero: una cuadrícula de iconos de apps (al estilo de la pantalla de inicio de iOS) con estado en directo, descubrimiento automático de las webs que corren en el servidor y modo edición protegido con PIN. Un solo archivo de Python, sólo librería estándar, sin base de datos ni compilación. Alternativa ligera a paneles como Heimdall.

La documentación completa está en inglés: [README.md](README.md).

## Características

- Cuadrícula de apps con iconos, colores y grupos opcionales; se instala como PWA.
- `{host}` en las URLs se sustituye por el host con el que abres la página (IP de la LAN, de la VPN o nombre), así los enlaces valen desde cualquier red.
- Estado de cada app cada 30 s (punto verde/rojo), comprobado desde el propio servidor.
- Descubre las webs que escuchan en el servidor y aún no están en tu inicio.
- Iconos: el de la propia web, del catálogo de logos [dashboard-icons](https://github.com/homarr-labs/dashboard-icons), subidos o la inicial.
- Modo edición con PIN (scrypt, bloqueo tras 5 fallos), lista de redes permitidas, cabecera anti-CSRF y CSP estricta. El contenedor es de sólo lectura, sin privilegios.

## Instalación (Docker)

```bash
git clone https://github.com/Raulman08/homelab-app-launcher.git
cd homelab-app-launcher
cp .env.example .env          # ajusta LAUNCHER_BIND / LAUNCHER_PORT
mkdir -p data                 # debe poder escribir el uid 1000
docker compose up -d --build
docker compose exec lanzador python app.py set-pin
```

Abre `http://<ip-del-servidor>:8100`. Con `LAUNCHER_BIND=127.0.0.1` (por defecto) sólo responde en el propio servidor o tras un proxy inverso; pon tu IP de la LAN o VPN, `0.0.0.0` o `::` para abrirlo desde otros dispositivos. Usa la red del host para poder comprobar los puertos locales y descubrir apps, por eso no hay mapeo de puertos.

Enlaces de ejemplo: `cp examples/links.example.json data/links.json && cp -r examples/icons data/` (incluye iconos de ejemplo).

Sin Docker: `python3 app.py set-pin` y `LAUNCHER_BIND=0.0.0.0 python3 app.py`.

## Configuración

`.env` (ver `.env.example`): `LAUNCHER_BIND`, `LAUNCHER_PORT`, `LAUNCHER_NETS` (redes permitidas), `LAUNCHER_SERVER_HOSTS` (nombres o IPs del servidor), `LAUNCHER_DATA_DIR` y `TZ`.

Tus enlaces, el hash del PIN y los iconos se guardan en `data/`, que está en `.gitignore` junto con `.env`: nunca los subas.

Importar desde Heimdall: `python3 importar_heimdall.py /ruta/heimdall/config/www [hosts]` (sobrescribe `data/links.json`).

## Seguridad

Ver la página no pide PIN (sólo editar): no lo expongas a internet; úsalo desde tu red local o una VPN.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Licencia

MIT.
