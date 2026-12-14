# Contributing

Issues and pull requests are welcome.

1. Python 3.10+ is all you need; there are no dependencies.
2. Develop with a separate data directory and port so you do not touch a running instance:
   `LAUNCHER_DATA=./data-dev LAUNCHER_PORT=8199 python3 app.py`
   (set a PIN first with `LAUNCHER_DATA=./data-dev python3 app.py set-pin`).
3. Before opening a PR, make sure `python3 -m unittest discover -s tests` passes.
4. Keep it dependency-free: standard library in `app.py`, plain HTML, CSS and JavaScript in `static/`.
5. Never commit real data (`data/`), `.env` files, PINs, IP addresses or hostnames of your own network.

Security issues: please open a private security advisory on GitHub instead of a public issue.
