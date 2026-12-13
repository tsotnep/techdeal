# techdeal

Compares tech prices across Georgian shops (Alta, Zoommer, PCShop, Elit Electronics, Telco).

The shops block servers with Cloudflare bot protection, so the pages are read by a small **Chrome
extension** (`extension/`) running in your own Chrome: once a day it opens the shops' category pages in a
minimized window (no pictures or videos are downloaded) and sends each page to the server. The **worker**
on the server reads the prices from those pages, saves every price in a small SQLite database, matches the
same device across shops by its model code, and writes ready-made data files. The **web** container
(nginx) serves the page and those files, and passes the extension's uploads to the worker
(`/api/collector/`, protected by `INGEST_TOKEN` from `.env`).

| | |
|---|---|
| Linux user | `techdeal` |
| Folder | `/home/techdeal/techdeal-site` |
| Port | `127.0.0.1:8002` |
| Compose project | `techdeal` (containers `techdeal-web`, `techdeal-worker`, `techdeal-tunnel`) |
| Data | Docker volume `techdeal_data` (database + data files). **Never delete it**: it holds the price history. |
| Daily run | done by the Chrome extension at the time set in its settings (default 05:00 on your PC) |

## What's where

- `worker/sources.json`: which shops and category pages are read. Add a page URL to a category to read it too.
- `worker/techdeal/`: the reader (`shops.py`, `extract.py`), model codes and filters (`specs.py`),
  database (`db.py`), the daily data files (`build.py`), commands (`__main__.py`).
- `web/site/`: the web page (plain HTML, CSS and JavaScript, no libraries).

## Useful commands (as user techdeal, in `~/techdeal-site`)

```bash
curl -s http://127.0.0.1:8002/health                         # is the site up, which version
docker compose logs --tail 50 worker                         # what the last collection did
docker compose exec worker python -m techdeal status         # products and problems per shop
```

## Server setup (once)

Run `scripts/setup-server.sh` as your admin user. It creates the user, the deploy key (and waits while you
add it on GitHub), downloads the code, makes `.env` with a new `INGEST_TOKEN`, starts the site and turns on
automatic updates.

## The Chrome extension

Chrome -> `chrome://extensions` -> turn on *Developer mode* -> *Load unpacked* -> choose the `extension`
folder. In its settings page enter the site address and the `INGEST_TOKEN`, then *Test connection* and
*Collect now*. To read more pages, add their addresses to `worker/sources.json` (no extension update needed).

## Tests

```bash
cd worker && pip install -r requirements.txt pytest && python -m pytest -q
python tests/make_demo.py /tmp/demo   # made-up history for trying the page locally
```
