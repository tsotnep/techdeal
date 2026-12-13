# techdeal

Compares tech prices across Georgian shops (Alta, Zoommer, PCShop, Elit Electronics, Telco).
Once a day the **worker** reads the shops' category pages, saves every price in a small SQLite
database, matches the same device across shops by its model code, and writes ready-made data files.
The **web** container (nginx) only serves the page and those files, so visitors cost almost nothing.

| | |
|---|---|
| Linux user | `techdeal` |
| Folder | `/home/techdeal/techdeal-site` |
| Port | `127.0.0.1:8002` |
| Compose project | `techdeal` (containers `techdeal-web`, `techdeal-worker`, `techdeal-tunnel`) |
| Data | Docker volume `techdeal_data` (database + data files). **Never delete it**: it holds the price history. |
| Daily run | 05:00 Tbilisi time (`RUN_AT` in `.env`); the very first run starts right after the first deploy |

## What's where

- `worker/sources.json`: which shops and category pages are read. Add a page URL to a category to read it too.
- `worker/techdeal/`: the reader (`shops.py`, `extract.py`), model codes and filters (`specs.py`),
  database (`db.py`), the daily data files (`build.py`), commands (`__main__.py`).
- `web/site/`: the web page (plain HTML, CSS and JavaScript, no libraries).

## Useful commands (as user techdeal, in `~/techdeal-site`)

```bash
curl -s http://127.0.0.1:8002/health                         # is the site up, which version
docker compose logs --tail 50 worker                         # what the daily job did
docker compose exec worker python -m techdeal test alta      # check one shop still reads correctly
docker compose exec worker python -m techdeal test zoommer phones --detail
docker compose exec worker python -m techdeal run            # read all shops right now (takes a while)
docker compose exec worker cat /data/public/status.json      # last run: products and errors per shop
```

## Server setup (once)

See the steps in the chat / `server/setup-and-conventions.md`. In short: create user `techdeal`,
add a read-only deploy key, clone into `~/techdeal-site`, `cp .env.example .env && chmod 600 .env`,
run `./deploy.sh`, then `./scripts/install-autodeploy.sh`.

## Tests

```bash
cd worker && pip install -r requirements.txt pytest && python -m pytest -q
python tests/make_demo.py /tmp/demo   # made-up history for trying the page locally
```
