"""Command line for the worker container.

  python -m techdeal daemon          what the container runs: receives pages from the Chrome extension,
                                     and reads 'server'-mode shops itself every day at RUN_AT
  python -m techdeal run             read the 'server'-mode shops now, then rebuild the website data
  python -m techdeal build           only rebuild the website data from the database
  python -m techdeal status          what the last collection did (products and problems per shop)
  python -m techdeal test SHOP [CATEGORY]
                                     server tries to read one shop's first pages and prints what it found
                                     (nothing saved). Shops behind bot protection will show as refused.
  python -m techdeal dump            print the whole database as SQL (used by deploy.sh for backups)
"""
import json
import logging
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import db
from .build import build
from .collector import DB_LOCK, Collector
from .fetch import Fetcher
from .shops import read_category

TZ = ZoneInfo(os.environ.get("TZ", "Asia/Tbilisi"))
DATA = os.environ.get("DATA_DIR", "/data")
DB_PATH = os.path.join(DATA, "techdeal.db")
PUBLIC = os.path.join(DATA, "public")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = os.environ.get("SOURCES", os.path.join(HERE, "sources.json"))
DELAY = float(os.environ.get("REQUEST_DELAY", "1.5"))

log = logging.getLogger("techdeal")


def load_sources() -> dict:
    with open(SOURCES, encoding="utf-8") as fh:
        return json.load(fh)


def server_shops(sources: dict) -> dict:
    return {s: c for s, c in sources["shops"].items()
            if c.get("enabled", True) and c.get("mode", "browser") == "server"
            and any(s in cat["sources"] for cat in sources["categories"].values())}


def read_shop(shop_id: str, cfg: dict, sources: dict) -> dict:
    f = Fetcher(delay=DELAY)
    result, errors = {}, []
    for cat_id, cat in sources["categories"].items():
        for src in cat["sources"].get(shop_id, []):
            try:
                offers = read_category(f, shop_id, cfg, src)
                result.setdefault(cat_id, []).extend(offers)
                log.info("%s / %s: %d products from %s", shop_id, cat_id, len(offers), src)
            except Exception as e:  # one broken page must not stop the others
                errors.append(f"{cat_id} {src}: {e}")
                log.error("%s / %s failed: %s\n%s", shop_id, cat_id, e, traceback.format_exc())
    if f.blocked:
        errors.insert(0, f"{f.blocked} pages refused by the shop's bot protection (Cloudflare)")
    return {"offers": result, "errors": errors, "requests": f.requests_made}


def run_server_shops():
    sources = load_sources()
    shops = server_shops(sources)
    if not shops:
        log.info("No shops are read by the server itself (all use the Chrome extension).")
        return
    started = datetime.now(TZ)
    day = started.date().isoformat()
    with ThreadPoolExecutor(max_workers=len(shops)) as pool:
        futures = {s: pool.submit(read_shop, s, c, sources) for s, c in shops.items()}
        results = {s: fut.result() for s, fut in futures.items()}
    status = {"started": started.isoformat(timespec="minutes"), "via": "server", "shops": {}}
    with DB_LOCK:
        con = db.connect(DB_PATH)
        seen: set[str] = set()
        for shop, res in results.items():
            total = 0
            for cat_id, offers in res["offers"].items():
                unique = [o for o in offers if o.url not in seen]
                seen.update(o.url for o in unique)
                db.save_offers(con, cat_id, unique, day)
                total += len(unique)
            status["shops"][shop] = {"products": total, "requests": res["requests"], "errors": res["errors"][:20]}
        status["categories"] = build(con, PUBLIC, sources, day)
        status["finished"] = datetime.now(TZ).isoformat(timespec="minutes")
        con.execute("INSERT INTO runs(started, finished, summary) VALUES(?,?,?)",
                    (status["started"], status["finished"], json.dumps(status)))
        con.commit()
        con.close()
    log.info("Server run finished: %s", json.dumps(status))


def daemon():
    os.makedirs(PUBLIC, exist_ok=True)
    token = os.environ.get("INGEST_TOKEN", "").strip()
    Collector(DB_PATH, PUBLIC, load_sources, token, TZ).serve(8080)
    if not token:
        log.warning("INGEST_TOKEN is empty in .env: the Chrome extension can't send prices until it is set.")
    if os.path.exists(DB_PATH):  # refresh the website data with the current code after an update
        with DB_LOCK:
            con = db.connect(DB_PATH)
            build(con, PUBLIC, load_sources())
            con.close()
    run_at = os.environ.get("RUN_AT", "05:00")
    hh, mm = (int(x) for x in run_at.split(":"))
    last_server_run = None
    while True:
        now = datetime.now(TZ)
        due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if server_shops(load_sources()) and now >= due and last_server_run != now.date():
            last_server_run = now.date()
            try:
                run_server_shops()
            except Exception:
                log.error("Server run failed:\n%s", traceback.format_exc())
        time.sleep(300)


def test(args: list[str]):
    sources = load_sources()
    shop = args[0]
    cfg = sources["shops"][shop]
    cat = args[1] if len(args) > 1 else next(c for c, v in sources["categories"].items() if shop in v["sources"])
    src = sources["categories"][cat]["sources"][shop][0]
    f = Fetcher(delay=DELAY)
    offers = read_category(f, shop, cfg, src, max_pages=2)
    from .specs import specs_for
    print(f"\n{shop} / {cat} / {src}: {len(offers)} products found\n")
    for o in offers[:12]:
        print(f"- {o.name[:90]}")
        print(f"    price {o.price}  old {o.old_price}  stock {o.in_stock}  key {db.product_key(o)[0]}")
        print(f"    specs {specs_for(cat, o.name, o.text)}")
    print(f"\n{f.requests_made} pages read.")
    if f.blocked:
        print(f"WARNING: {f.blocked} pages were refused by the shop's bot protection (Cloudflare).")


def status():
    con = db.connect(DB_PATH)
    row = con.execute("SELECT summary FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        print("No collection has finished yet.")
        return
    s = json.loads(row["summary"])
    print(f"Last collection: {s.get('started')} -> {s.get('finished')} (via {s.get('via')})")
    for shop, v in s.get("shops", {}).items():
        print(f"  {shop:10} {v['products']:5} products" + ("   PROBLEM: " + "; ".join(v["errors"][:3]) if v.get("errors") else ""))
    print("  devices on the site per category:", s.get("categories"))


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S", stream=sys.stdout)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "daemon"
    if cmd == "daemon":
        daemon()
    elif cmd == "run":
        run_server_shops()
    elif cmd == "build":
        con = db.connect(DB_PATH)
        print(build(con, PUBLIC, load_sources()))
    elif cmd == "status":
        status()
    elif cmd == "test":
        test(sys.argv[2:])
    elif cmd == "dump":
        con = db.connect(DB_PATH)
        sys.stdout.writelines(db.dump(con))
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
