import base64
import gzip
import json
import threading
import urllib.request
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from techdeal import db
from techdeal.build import build
from techdeal.collector import Collector
from techdeal.extract import Offer
from techdeal.shops import page_url, woo_from_html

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
    item = json.loads((out / "laptops.json").read_text())["items"][0]
    assert item["best"]["shop"] == "zoommer" and item["best"]["price"] == 1549
    assert item["best"]["real"] is False          # it sold for 1499 in the last 30 days
    assert item["low90"] is False
    assert {o["shop"] for o in item["offers"]} == {"zoommer", "pcshop"}
    assert next(o for o in item["offers"] if o["shop"] == "pcshop")["stock"] is False
    assert item["specs"]["ram"] == "8 GB" and item["specs"]["brand"] == "Acer"
    hist = json.loads((out / "history" / f"{item['id']}.json").read_text())
    assert len(hist["days"]) == 40 and set(hist["shops"]) == {"zoommer", "pcshop"}


WOO = """<ul class="products">
<li class="product type-product instock"><a class="woocommerce-LoopProduct-link" href="https://pcshop.ge/shop/acer-aspire-go-15-ag15-72p-3/">
<h2 class="woocommerce-loop-product__title">Acer Aspire Go 15 AG15-72P</h2></a>
<p>[p/n NX.JSVER.005] SKU: I39337</p>
<span class="price"><del>₾2,599.00</del> <ins>₾2,499.00</ins></span></li>
<li class="product type-product outofstock"><a class="woocommerce-LoopProduct-link" href="https://pcshop.ge/shop/acer-predator/">
<h2 class="woocommerce-loop-product__title">Acer Predator Helios 16</h2></a>
<span class="price">₾15,999.00</span></li></ul>"""


def test_woo_html_and_pages():
    a, b = woo_from_html(WOO, "pcshop")
    assert (a.price, a.old_price, a.in_stock) == (2499.0, 2599.0, True)
    assert db.product_key(a)[0] == "c:NXJSVER005"
    assert (b.price, b.old_price, b.in_stock) == (15999.0, None, False)
    woo = {"kind": "woo"}
    assert page_url(woo, "https://pcshop.ge/product-category/notebooks/", 3) == "https://pcshop.ge/product-category/notebooks/page/3/"
    cards = {"kind": "cards", "page_param": "page"}
    assert page_url(cards, "https://ee.ge/en/laptops-c58t", 2) == "https://ee.ge/en/laptops-c58t?page=2"
    assert page_url(cards, "https://ee.ge/en/laptops-c58t", 1) == "https://ee.ge/en/laptops-c58t"


def _gz(html: str) -> str:
    return base64.b64encode(gzip.compress(html.encode())).decode()


def test_collector_over_http(tmp_path):
    sources = {
        "shops": {"pcshop": {"name": "PCShop", "kind": "woo", "mode": "browser", "product_href": "/shop/[^/]+/?$", "max_pages": 5}},
        "categories": {"laptops": {"name": "Laptops", "sources": {"pcshop": ["https://pcshop.ge/product-category/notebooks/"]}}},
    }
    c = Collector(str(tmp_path / "t.db"), str(tmp_path / "public"), lambda: sources, "secret-key", ZoneInfo("Asia/Tbilisi"))
    srv = c.serve(0)
    port = srv.server_address[1]

    def call(path, body, key="secret-key"):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/collector/{path}", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    with pytest.raises(urllib.error.HTTPError) as e:
        call("start", {}, key="wrong")
    assert e.value.code == 401
    run = call("start", {})
    assert run["jobs"] == [{"id": 0, "shop": "pcshop", "category": "laptops", "url": "https://pcshop.ge/product-category/notebooks/"}]
    r1 = call("page", {"run_id": run["run_id"], "job_id": 0, "url": run["jobs"][0]["url"], "status": "ok", "html_gz": _gz(WOO)})
    assert r1 == {"found": 2, "new": 2, "next": "https://pcshop.ge/product-category/notebooks/page/2/"}
    r2 = call("page", {"run_id": run["run_id"], "job_id": 0, "url": r1["next"], "status": "ok", "html_gz": _gz(WOO)})
    assert r2["new"] == 0 and r2["next"] is None   # same products again: last page reached
    fin = call("finish", {"run_id": run["run_id"], "log": ["ok"]})
    assert fin["categories"] == {"laptops": 2} and fin["shops"]["pcshop"]["products"] == 2
    data = json.loads((tmp_path / "public" / "laptops.json").read_text())
    assert [it["best"]["price"] for it in data["items"]] == [2499.0, 15999.0]
    srv.shutdown()
