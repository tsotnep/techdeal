"""Command line for the worker container.

  python -m techdeal daemon          wait and run every day at RUN_AT (what the container does)
  python -m techdeal run             read all shops now, then rebuild the website data
  python -m techdeal build           only rebuild the website data from the database
  python -m techdeal test SHOP [CATEGORY] [--detail]
                                     read one shop's first category page and print what was found
                                     (nothing is saved): use it to check a shop still reads correctly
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
from .fetch import Fetcher
from .shops import read_cards, read_source, WooCommerce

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


def read_shop(shop_id: str, cfg: dict, sources: dict) -> dict:
    f = Fetcher(delay=DELAY)
    result, errors = {}, []
    for cat_id, cat in sources["categories"].items():
        for src in cat["sources"].get(shop_id, []):
            try:
                offers = read_source(f, shop_id, cfg, src)
                result.setdefault(cat_id, []).extend(offers)
                log.info("%s / %s: %d products from %s", shop_id, cat_id, len(offers), src)
            except Exception as e:  # one broken page must not stop the others
                errors.append(f"{cat_id} {src}: {e}")
                log.error("%s / %s failed: %s\n%s", shop_id, cat_id, e, traceback.format_exc())
    if f.blocked:
        errors.insert(0, f"{f.blocked} pages refused by the shop's bot protection (Cloudflare)")
    return {"offers": result, "errors": errors, "requests": f.requests_made}


def run_all():
    sources = load_sources()
    started = datetime.now(TZ)
    day = started.date().isoformat()
    log.info("Daily run started")
    shops = {s: c for s, c in sources["shops"].items()
             if c.get("enabled", True) and any(s in cat["sources"] for cat in sources["categories"].values())}
    with ThreadPoolExecutor(max_workers=max(1, len(shops))) as pool:
        futures = {s: pool.submit(read_shop, s, c, sources) for s, c in shops.items()}
        results = {s: fut.result() for s, fut in futures.items()}

    os.makedirs(DATA, exist_ok=True)
    con = db.connect(DB_PATH)
    status = {"started": started.isoformat(timespec="minutes"), "shops": {}}
    seen_urls: set[str] = set()
    for shop, res in results.items():
        total = 0
        for cat_id, offers in res["offers"].items():
            unique = [o for o in offers if o.url not in seen_urls]  # a product listed in two categories counts once
            seen_urls.update(o.url for o in unique)
            db.save_offers(con, cat_id, unique, day)
            total += len(unique)
        status["shops"][shop] = {"products": total, "requests": res["requests"], "errors": res["errors"][:20]}
    summary = build(con, PUBLIC, sources, day)
    status["finished"] = datetime.now(TZ).isoformat(timespec="minutes")
    status["categories"] = summary
    con.execute("INSERT INTO runs(started, finished, summary) VALUES(?,?,?)",
                (status["started"], status["finished"], json.dumps(status)))
    con.commit()
    con.close()
    os.makedirs(PUBLIC, exist_ok=True)
    with open(os.path.join(PUBLIC, "status.json"), "w") as fh:
        json.dump(status, fh, indent=1)
    log.info("Daily run finished: %s", json.dumps(status))


def last_run_day() -> str | None:
    if not os.path.exists(DB_PATH):
        return None
    con = db.connect(DB_PATH)
    row = con.execute("SELECT MAX(day) AS d FROM prices").fetchone()
    con.close()
    return row["d"] if row else None


def daemon():
    run_at = os.environ.get("RUN_AT", "05:00")
    hh, mm = (int(x) for x in run_at.split(":"))
    log.info("Worker started; reads the shops every day at %s (%s)", run_at, TZ.key)
    while True:
        now = datetime.now(TZ)
        today = now.date().isoformat()
        due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if last_run_day() != today and (now >= due or last_run_day() is None):
            try:
                run_all()
            except Exception:
                log.error("Daily run failed:\n%s", traceback.format_exc())
                time.sleep(1800)  # try again in half an hour
                continue
        now = datetime.now(TZ)
        nxt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        log.info("Next run at %s", nxt.isoformat(timespec="minutes"))
        time.sleep(min(3600, max(30, (nxt - now).total_seconds())))


def test(args: list[str]):
    sources = load_sources()
    shop = args[0]
    cfg = sources["shops"][shop]
    cat = args[1] if len(args) > 1 and not args[1].startswith("--") else next(
        c for c, v in sources["categories"].items() if shop in v["sources"])
    src = sources["categories"][cat]["sources"][shop][0]
    f = Fetcher(delay=DELAY)
    if cfg["kind"] == "woocommerce":
        offers = WooCommerce(f, shop, {**cfg, "max_pages": 1}).read(src)
    else:
        offers = read_cards(f, shop, {**cfg, "max_pages": 2}, src)
    detail = "--detail" in args
    if detail:
        from .shops import add_details
        add_details(f, offers[:5])
    from .db import product_key
    from .specs import specs_for
    print(f"\n{shop} / {cat} / {src}: {len(offers)} products found\n")
    for o in offers[:12]:
        print(f"- {o.name[:90]}")
        print(f"    price {o.price}  old {o.old_price}  stock {o.in_stock}  key {product_key(o)[0]}")
        print(f"    specs {specs_for(cat, o.name, o.text)}")
        print(f"    {o.url}")
    print(f"\n{f.requests_made} pages read.")
    if f.blocked:
        print(f"WARNING: {f.blocked} pages were refused by the shop's bot protection (Cloudflare).")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S", stream=sys.stdout)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "daemon"
    if cmd == "daemon":
        daemon()
    elif cmd == "run":
        run_all()
    elif cmd == "build":
        con = db.connect(DB_PATH)
        print(build(con, PUBLIC, load_sources()))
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
