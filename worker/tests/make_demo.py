"""Makes made-up price history for trying the web page locally (never used on the server).

  python tests/make_demo.py OUT_DIR     -> OUT_DIR/demo.db and OUT_DIR/public/*.json
"""
import json
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from techdeal import db  # noqa: E402
from techdeal.build import build  # noqa: E402
from techdeal.extract import Offer  # noqa: E402

random.seed(7)
LAPTOPS = [
    ("Acer Aspire Lite 15 AL15-410P NX.X1PER.001, AMD Ryzen 3-3200U, 8GB RAM SSD 256GB, Free Dos, Laptop",
     {"zoommer": (1449, 1649), "pcshop": (1499, 1649)}),
    ("Acer Aspire Lite 14 AL14-47P NX.X1MER.002, AMD Ryzen 5-3500U, 8GB RAM SSD 256GB, Free Dos, Laptop",
     {"zoommer": (1499, 1649), "pcshop": (1599, 1699)}),
    ("Acer Aspire Lite 15 AL15-410P NX.X1PER.002, AMD Ryzen 5-3500U, 8GB RAM SSD 256GB, Free Dos, Laptop",
     {"zoommer": (1549, 1749), "pcshop": (1649, 1749)}),
    ("Acer Aspire Go 15 AG15-72P NX.JSVER.005, Intel Core 5-120U, 16GB RAM SSD 512GB, Free Dos, Laptop",
     {"pcshop": (2499, 2599), "zoommer": (2599, None)}),
    ("Acer Aspire Go 15 AG15-72P NX.JSVER.008, Intel Core 7-150U, 32GB RAM SSD 512GB, Free Dos, Laptop",
     {"pcshop": (3599, None), "zoommer": (3699, None)}),
    ("ASUS Zenbook A14 14'' UX3407NA-QD023W - Beige", {"alta": (4499, 6999)}),
    ("Lenovo LOQ 15 83JE018BRK, Intel core i7-13645HX, NVIDIA GeForce RTX 5060 8GB, 32GB RAM SSD 1TB, Free Dos, Laptop",
     {"elit": (4499.99, 4799.99), "zoommer": (4599, 4999), "alta": (4799, 4999)}),
    ("Lenovo IdeaPad Slim 3 82XQ01W5RK, AMD Ryzen 3 30, 8GB RAM SSD 512GB, Windows 11 Home, Laptop",
     {"zoommer": (1699, None), "elit": (1799.99, 1899.99)}),
    ("Lenovo IdeaPad Slim 3 82XM01DYKG, AMD Ryzen 7-5825U, 8GB RAM SSD 512GB, Windows 11 Home, Laptop",
     {"zoommer": (1969, None), "elit": (1969.99, 2169.99)}),
    ("Apple MacBook Air 13 M5 16GB 512GB MDHE4LL/A Midnight", {"pcshop": (4499, None)}),
    ("HP OmniBook 5 16'' FHD BL0A5EA - Glacier Silver, Intel Core 5, 16GB RAM 512GB SSD", {"alta": (3599, 3799)}),
    ("Acer Predator Helios 16 AI PH16-73-973F NH.QW2ER.003, Core Ultra 9 275HX, RTX 5090, 32GB RAM, 2TB SSD",
     {"pcshop": (15999, None)}),
    ("Asus VivoBook 15 X1504MA-BQ606W, Intel Core 3-304, 8GB RAM SSD 256GB, Windows 11 Home, Laptop",
     {"zoommer": (1849, 2099)}),
]
NETWORK = [
    ("TP-Link ES205G Omada 5-Port Gigabit Switch Black", {"zoommer": (59, None), "pcshop": (65, None)}),
    ("TP-Link ES208G Omada 8-Port Gigabit Switch Black", {"zoommer": (89, 99)}),
    ("TP-Link ES210GP Omada 10-Port Gigabit PoE Switch", {"zoommer": (299, None), "pcshop": (289, 309)}),
    ("TP-Link Archer GE230 BE3600 Dual-Band Wi-Fi 7 Gaming Router", {"zoommer": (349, 399)}),
]
SLUG = {"alta": "https://alta.ge/en/laptop/{}-p1", "zoommer": "https://zoommer.ge/en/laptops/{}-p1",
        "pcshop": "https://pcshop.ge/shop/{}", "elit": "https://ee.ge/en/laptops/{}-p1"}


def main(out):
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "demo.db")
    if os.path.exists(path):
        os.remove(path)
    con = db.connect(path)
    today = date(2026, 12, 13)
    n_days = 120
    plans = []
    for cat, items in (("laptops", LAPTOPS), ("network", NETWORK)):
        for name, shops in items:
            for shop, (price, old) in shops.items():
                # walk backwards from today's real price
                hist = [price]
                for _ in range(n_days - 1):
                    v = hist[-1]
                    if random.random() < 0.06:
                        v = round(v * random.choice([0.95, 0.97, 1.03, 1.05, 1.08]) / 10) * 10 - 1
                    hist.append(v)
                hist.reverse()
                if "LOQ" in name and shop == "alta":  # a made-up fake discount: price raised, then "sale"
                    for i in range(n_days - 25, n_days - 3):
                        hist[i] = 4999
                    for i in range(n_days - 60, n_days - 25):
                        hist[i] = 4699
                plans.append((cat, name, shop, hist, old))
    for d in range(n_days):
        day = (today - timedelta(days=n_days - 1 - d)).isoformat()
        by_cat = {}
        for cat, name, shop, hist, old in plans:
            if d < 20 and random.random() < 0.5:
                continue
            stock = None if shop == "alta" else (random.random() > 0.15)
            slug = "".join(c if c.isalnum() else "-" for c in name.lower())[:60]
            by_cat.setdefault(cat, []).append(Offer(shop, SLUG[shop].format(slug), name, hist[d],
                                                    old if d == n_days - 1 else None, stock))
        for cat, offs in by_cat.items():
            db.save_offers(con, cat, offs, day)
    sources = json.load(open(os.path.join(os.path.dirname(__file__), "..", "sources.json")))
    print(build(con, os.path.join(out, "public"), sources, today.isoformat()))


if __name__ == "__main__":
    main(sys.argv[1])
