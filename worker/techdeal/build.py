"""Turning the database into the ready-made data files the website reads.
Everything is worked out here, once a day; the browser only displays it."""
import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .specs import FILTERS, OPTION_ORDER, clean_name

SHOP_STYLE = {
    "alta": {"color": "#1d4ed8", "dash": ""},
    "zoommer": {"color": "#c2410c", "dash": "6 4"},
    "pcshop": {"color": "#7c3aed", "dash": "1.5 4"},
    "elit": {"color": "#0f766e", "dash": "12 4"},
    "telco": {"color": "#4b5563", "dash": "8 3 2 3"},
}
SPEC_LINE = {
    "laptops": ["cpu", "ram", "storage", "screen", "gpu"],
    "phones": ["ram", "storage", "network"],
    "tablets": ["ram", "storage", "network"],
    "monitors": ["size", "resolution", "refresh", "panel"],
    "network": ["type", "ports", "speed", "wifi", "poe"],
    "input": ["type", "connection", "keys", "layout"],
}


def _write(path: str, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def display_name(names: list[str]) -> str:
    best = None
    for n in names:
        n = clean_name(n)
        head = n.split(", ")[0]
        if len(head.split()) >= 3:
            n = head
        n = re.sub(r"\s*\((?:\d+\s*GB)?\s*/\s*\d+\s*(?:GB|TB)\)\s*", " ", n, flags=re.I).strip()
        if best is None or len(n) < len(best):
            best = n
    return best or names[0]


def _days(end: date, n: int) -> list[str]:
    return [(end - timedelta(days=i)).isoformat() for i in range(n - 1, -1, -1)]


def build(con, out_dir: str, sources: dict, today: str | None = None) -> dict:
    row = con.execute("SELECT MAX(day) AS d FROM prices").fetchone()
    if not row or not row["d"]:
        _write(os.path.join(out_dir, "meta.json"), {"updated": None, "categories": [], "shops": []})
        return {}
    today = today or row["d"]
    tday = date.fromisoformat(today)
    year_days = _days(tday, 365)
    first_hist = year_days[0]
    shops_cfg = sources["shops"]
    summary = {}
    cats_meta = []

    for cat_id, cat in sources["categories"].items():
        offers = con.execute(
            """SELECT o.id, o.shop, o.url, o.name, o.product_id, p.price, p.old_price, p.in_stock
               FROM offers o JOIN prices p ON p.offer_id=o.id AND p.day=?
               WHERE o.category=?""", (today, cat_id)).fetchall()
        by_product = defaultdict(list)
        for o in offers:
            by_product[o["product_id"]].append(o)

        items = []
        for pid, offs in by_product.items():
            prod = con.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
            all_names = [r["name"] for r in con.execute("SELECT name FROM offers WHERE product_id=?", (pid,))]
            specs = json.loads(prod["specs"] or "{}")
            if prod["brand"]:
                specs["brand"] = prod["brand"]
            if cat_id == "input" and specs.get("type") == "Other":
                continue  # bags, stands and cables from mixed accessory pages

            # one offer per shop: the cheapest (shops sometimes list colours separately)
            per_shop = {}
            for o in sorted(offs, key=lambda r: r["price"]):
                per_shop.setdefault(o["shop"], o)
            shop_offers = sorted(per_shop.values(), key=lambda r: r["price"])
            in_stock = [o for o in shop_offers if o["in_stock"] != 0]
            best = (in_stock or shop_offers)[0]

            # history: lowest price per shop per day
            hist = defaultdict(dict)
            for h in con.execute(
                """SELECT o.shop, p.day, MIN(p.price) AS price FROM prices p JOIN offers o ON o.id=p.offer_id
                   WHERE o.product_id=? AND p.day>=? GROUP BY o.shop, p.day""", (pid, first_hist)):
                hist[h["shop"]][h["day"]] = h["price"]
            hist_days = sorted({d for s in hist.values() for d in s})

            # is the best offer's discount real? compare with its own lowest price of the last 30 days
            prev30 = [r["price"] for r in con.execute(
                "SELECT price FROM prices WHERE offer_id=? AND day<? AND day>=?",
                (best["id"], today, (tday - timedelta(days=30)).isoformat()))]
            # a discount is "not real" when the shop sold it cheaper at some point in the last 30 days
            real = None
            if best["old_price"] and len(prev30) >= 7:
                real = best["price"] <= min(prev30)
            # lowest price of the last 90 days (across all shops)?
            prev90 = [p for s in hist.values() for d, p in s.items()
                      if d < today and d >= (tday - timedelta(days=90)).isoformat()]
            low90 = len(hist_days) >= 14 and bool(prev90) and best["price"] <= min(prev90)

            discount = None
            if best["old_price"] and best["old_price"] > best["price"]:
                discount = round((best["old_price"] - best["price"]) / best["old_price"] * 100)

            # small chart: last 90 days, the three cheapest shops today
            spark_days = _days(tday, 90)
            chart_shops = [o["shop"] for o in shop_offers[:3]]
            spark = {s: [hist[s].get(d) for d in spark_days[::3]] for s in chart_shops}

            ref = con.execute("SELECT * FROM refs WHERE product_id=?", (pid,)).fetchone()
            ratings = [dict(site=r["site"], score=r["score"], max=r["max"], url=r["url"])
                       for r in con.execute("SELECT * FROM ratings WHERE product_id=?", (pid,))]

            items.append({
                "id": pid,
                "name": display_name(all_names),
                "code": prod["code"],
                "specs": specs,
                "line": " · ".join(str(specs[k]) for k in SPEC_LINE.get(cat_id, []) if specs.get(k) and specs[k] != "Built-in"),
                "best": {"shop": best["shop"], "price": best["price"], "old": best["old_price"],
                         "discount": discount, "real": real, "url": best["url"]},
                "offers": [{"shop": o["shop"], "price": o["price"], "old": o["old_price"],
                            "stock": None if o["in_stock"] is None else bool(o["in_stock"]), "url": o["url"]}
                           for o in shop_offers],
                "low90": low90,
                "spark": spark,
                "historyDays": len(hist_days),
                "ref": dict(ref) if ref and ref["price_usd"] else None,
                "ratings": ratings,
            })
            _write(os.path.join(out_dir, "history", f"{pid}.json"), {
                "days": hist_days,
                "shops": {s: [hist[s].get(d) for d in hist_days] for s in hist},
            })

        items.sort(key=lambda it: it["best"]["price"])

        filters = []
        for key, label in FILTERS.get(cat_id, []):
            counts = Counter(it["specs"].get(key) for it in items if it["specs"].get(key))
            if len(counts) < 2:
                continue
            opts = sorted(counts, key=lambda v: (OPTION_ORDER.index(v) if v in OPTION_ORDER else 999, -counts[v], v))
            filters.append({"key": key, "label": label, "options": [{"value": v, "count": counts[v]} for v in opts]})

        _write(os.path.join(out_dir, f"{cat_id}.json"), {
            "category": cat_id, "name": cat["name"], "day": today, "items": items, "filters": filters,
        })
        cats_meta.append({"id": cat_id, "name": cat["name"], "count": len(items)})
        summary[cat_id] = len(items)

    used = sorted({s for c in sources["categories"].values() for s in c["sources"]}, key=list(shops_cfg).index)
    _write(os.path.join(out_dir, "meta.json"), {
        "updated": datetime.now(ZoneInfo("Asia/Tbilisi")).isoformat(timespec="minutes"),
        "day": today,
        "categories": cats_meta,
        "shops": [{"id": s, "name": shops_cfg[s]["name"], **SHOP_STYLE.get(s, {"color": "#374151", "dash": ""})}
                  for s in used],
    })
    return summary
