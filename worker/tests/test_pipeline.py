import json
import os
from datetime import date, timedelta

from techdeal import db
from techdeal.build import build
from techdeal.extract import Offer
from techdeal.shops import WooCommerce

SOURCES = {
    "shops": {"zoommer": {"name": "Zoommer"}, "pcshop": {"name": "PCShop"}, "alta": {"name": "Alta"}},
    "categories": {"laptops": {"name": "Laptops", "sources": {"zoommer": [], "pcshop": [], "alta": []}}},
}


def test_matching_history_and_flags(tmp_path):
    con = db.connect(str(tmp_path / "t.db"))
    start = date(2026, 9, 1)
    for i in range(40):
        day = (start + timedelta(days=i)).isoformat()
        # Zoommer: steady 1499, then raises to 1649 and "discounts" back to 1549 (a fake discount)
        z = 1499 if i < 30 else 1649 if i < 39 else 1549
        p = 1599 - (i // 10) * 10  # PCShop slowly cheaper: 1599 ... 1569
        db.save_offers(con, "laptops", [
            Offer("zoommer", "https://zoommer.ge/en/laptops/acer-p1",
                  "Acer Aspire Lite 15 AL15-410P NX.X1PER.001, AMD Ryzen 3-3200U, 8GB RAM SSD 256GB, Laptop",
                  z, 1649 if i >= 39 else None, True),
            Offer("pcshop", "https://pcshop.ge/shop/acer-aspire-lite-al15-410p-r76j",
                  "Acer Aspire Lite AL15-410P-R76J", p, 1649, i % 2 == 0, text="[p/n NX.X1PER.001] SKU: I39300"),
        ], day)
    out = tmp_path / "public"
    summary = build(con, str(out), SOURCES)
    assert summary == {"laptops": 1}  # both shops matched into one laptop
    data = json.loads((out / "laptops.json").read_text())
    item = data["items"][0]
    assert item["best"]["shop"] == "zoommer" and item["best"]["price"] == 1549
    assert item["best"]["real"] is False          # 1549 is above its 30-day low of 1499 (sold cheaper before)
    assert item["low90"] is False                 # 1499 was seen earlier
    assert {o["shop"] for o in item["offers"]} == {"zoommer", "pcshop"}
    pc = next(o for o in item["offers"] if o["shop"] == "pcshop")
    assert pc["stock"] is False                   # last day (i=39) is odd -> out of stock
    assert item["specs"]["ram"] == "8 GB" and item["specs"]["brand"] == "Acer"
    hist = json.loads((out / "history" / f"{item['id']}.json").read_text())
    assert len(hist["days"]) == 40 and set(hist["shops"]) == {"zoommer", "pcshop"}
    meta = json.loads((out / "meta.json").read_text())
    assert meta["categories"][0]["count"] == 1


def test_woocommerce_offer():
    w = WooCommerce(None, "pcshop", {"base": "https://pcshop.ge"})
    o = w._offer({
        "name": "Acer Aspire Go 15 AG15-72P", "permalink": "https://pcshop.ge/shop/acer-aspire-go-15-ag15-72p-3/",
        "prices": {"price": "249900", "regular_price": "259900", "sale_price": "249900", "currency_minor_unit": 2},
        "is_in_stock": True, "short_description": "<p>[p/n NX.JSVER.005] <b>Memory:</b> 16GB DDR4</p>",
    })
    assert (o.price, o.old_price, o.in_stock) == (2499.0, 2599.0, True)
    assert o.url == "https://pcshop.ge/shop/acer-aspire-go-15-ag15-72p-3"
    assert db.product_key(o)[0] == "c:NXJSVER005"
