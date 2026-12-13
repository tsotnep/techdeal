from techdeal.extract import cards_from_html, detail_from_html, prices_in_text, to_number

ALTA_LIKE = """
<html><body><div class="grid">
 <div class="card">
  <a href="/en/laptop/hp-omnibook-5-16-fhd-bl0a5ea-glacier-silver-p44538"><img alt="Laptop HP OmniBook 5" src="x.jpg"></a>
  <h2><a href="/en/laptop/hp-omnibook-5-16-fhd-bl0a5ea-glacier-silver-p44538">HP OmniBook 5 16'' FHD BL0A5EA - Glacier Silver</a></h2>
  <div class="price"><span>3599₾</span><span class="old">3799₾</span></div>
  <p>Per month: from <b>300 ₾</b></p>
  <button>buy</button>
 </div>
 <div class="card">
  <a href="/en/laptop/lenovo-v14-g5-83gu0085gx-14-black-p47508"><img alt="x" src="y.jpg"></a>
  <h2><a href="/en/laptop/lenovo-v14-g5-83gu0085gx-14-black-p47508">Lenovo V14 G5 83GU0085GX 14" - Black</a></h2>
  <div class="price"><span>1799₾</span></div>
  <p>Per month: from 150 ₾</p>
  <span>Out of stock</span>
 </div>
 <a href="/en/laptop-c34s?page=2">view more</a>
</div></body></html>
"""

ZOOMMER_LIKE = """
<html><body><main>
<div><div><a href="https://zoommer.ge/en/laptops/acer-aspire-lite-15-al15-410p-nx-x1per-001-p55953" title="Acer Aspire Lite 15 AL15-410P NX.X1PER.001, AMD Ryzen 3-3200U, 8GB RAM SSD 256GB, Free Dos, Laptop"><img src="a.jpg"></a>
<h4>1449 ₾</h4><h4>1649 ₾</h4><h4>Per month: from 40 ₾</h4>
<a href="https://zoommer.ge/en/laptops/acer-aspire-lite-15-al15-410p-nx-x1per-001-p55953">Acer Aspire Lite 15 AL15-410P NX.X1PER.001, AMD Ryzen ...</a><h4>Add</h4></div>
<div><a href="https://zoommer.ge/en/laptops/lenovo-loq-15-83je018brk-p53880" title="Lenovo LOQ 15 83JE018BRK"><img src="b.jpg"></a>
<h4>4 599 ₾</h4><h4>4 999 ₾</h4>
<a href="https://zoommer.ge/en/laptops/lenovo-loq-15-83je018brk-p53880">Lenovo LOQ 15 83JE018BRK</a></div></div>
<a href="https://zoommer.ge/en/all-category">Navigation</a>
</main></body></html>
"""


def test_numbers():
    assert to_number("1,449.00") == 1449.0
    assert to_number("4 599") == 4599.0
    assert to_number("4499.99") == 4499.99
    assert prices_in_text("3599₾3799₾") == [3599, 3799]
    assert prices_in_text("₾1,599.00 ₾1,699.00") == [1599, 1699]


def test_alta_like_cards():
    offers = cards_from_html(ALTA_LIKE, "https://alta.ge/en/laptop-c34s", "alta", r"/[^/]+-p\d+/?$")
    assert len(offers) == 2
    hp, lenovo = offers
    assert hp.name.startswith("HP OmniBook 5")
    assert (hp.price, hp.old_price) == (3599, 3799)   # the 300 ₾ monthly payment is ignored
    assert lenovo.price == 1799 and lenovo.old_price is None
    assert lenovo.in_stock is False
    assert hp.url == "https://alta.ge/en/laptop/hp-omnibook-5-16-fhd-bl0a5ea-glacier-silver-p44538"


def test_zoommer_like_cards():
    offers = cards_from_html(ZOOMMER_LIKE, "https://zoommer.ge/en/laptops-c531", "zoommer", r"/[^/]+-p\d+/?$")
    assert len(offers) == 2
    acer = offers[0]
    assert "NX.X1PER.001" in acer.name  # the full title, not the cut-off link text
    assert (acer.price, acer.old_price) == (1449, 1649)
    assert (offers[1].price, offers[1].old_price) == (4599, 4999)


def test_detail_jsonld():
    html = """<html><head><script type="application/ld+json">
    {"@context":"https://schema.org","@type":"Product","name":"X","mpn":"83JE018BRK",
     "offers":{"@type":"Offer","price":"4599.00","availability":"https://schema.org/OutOfStock"}}
    </script></head><body><main>Lenovo LOQ 15 RAM 32GB</main></body></html>"""
    d = detail_from_html(html)
    assert d["part_number"] == "83JE018BRK"
    assert d["in_stock"] is False
    assert d["price"] == 4599
