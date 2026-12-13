"""Reading one category of one shop. Returns a list of Offers."""
import html as htmllib
import logging
import re
from urllib.parse import urlencode, urlparse, parse_qsl, urlunparse

from bs4 import BeautifulSoup

from .extract import Offer, cards_from_html, clean_url, detail_from_html, to_number
from .fetch import Fetcher

log = logging.getLogger(__name__)


def with_page(url: str, param: str, n: int) -> str:
    p = urlparse(url)
    q = [(k, v) for k, v in parse_qsl(p.query) if k != param]
    if n > 1:
        q.append((param, str(n)))
    return urlunparse((p.scheme, p.netloc, p.path, "", urlencode(q), ""))


def read_cards(f: Fetcher, shop_id: str, cfg: dict, url: str) -> list[Offer]:
    offers: dict[str, Offer] = {}
    for n in range(1, cfg.get("max_pages", 30) + 1):
        page_url = with_page(url, cfg.get("page_param", "page"), n)
        html = f.get(page_url)
        if not html:
            break
        found = cards_from_html(html, page_url, shop_id, cfg["product_href"])
        new = [o for o in found if o.url not in offers]
        log.info("%s page %d: %d products (%d new)", page_url, n, len(found), len(new))
        if not new:
            break  # an empty page, or the shop ignores the page number
        for o in new:
            offers[o.url] = o
    return list(offers.values())


def add_details(f: Fetcher, offers: list[Offer]):
    """Open each product page for stock, part number and specs."""
    for o in offers:
        html = f.get(o.url)
        if not html:
            continue
        d = detail_from_html(html)
        if d.get("in_stock") is not None:
            o.in_stock = d["in_stock"]
        if d.get("part_number"):
            o.part_number = d["part_number"]
        if d.get("text"):
            o.text = (o.text + " " + d["text"])[:5000]


def _plain(s: str) -> str:
    return re.sub(r"\s+", " ", BeautifulSoup(s or "", "lxml").get_text(" ", strip=True))


class WooCommerce:
    """PCShop runs WooCommerce. Its public Store API gives prices, stock and descriptions as data.
    If the API is switched off, the category pages are read like any other shop."""

    def __init__(self, f: Fetcher, shop_id: str, cfg: dict):
        self.f, self.shop_id, self.cfg = f, shop_id, cfg
        self.base = cfg["base"].rstrip("/")
        self._cats: dict[str, dict] | None = None

    def categories(self) -> dict[str, dict]:
        if self._cats is None:
            self._cats = {}
            for page in range(1, 6):
                data = self.f.get(f"{self.base}/wp-json/wc/store/v1/products/categories?per_page=100&page={page}", json=True)
                if not isinstance(data, list) or not data:
                    break
                for c in data:
                    self._cats[c.get("slug", "")] = c
                if len(data) < 100:
                    break
        return self._cats

    def read(self, source: str) -> list[Offer]:
        if source.startswith("http"):
            return self._read_html(source)
        cat = self.categories().get(source)
        if not cat:
            log.warning("%s: category '%s' not found through the API", self.shop_id, source)
            return []
        offers = []
        for page in range(1, self.cfg.get("max_pages", 40) + 1):
            data = self.f.get(
                f"{self.base}/wp-json/wc/store/v1/products?category={cat['id']}&per_page=100&page={page}", json=True)
            if not isinstance(data, list) or not data:
                break
            for p in data:
                o = self._offer(p)
                if o:
                    offers.append(o)
            if len(data) < 100:
                break
        if not offers and cat.get("permalink"):
            return self._read_html(cat["permalink"])
        return offers

    def _offer(self, p: dict) -> Offer | None:
        prices = p.get("prices") or {}
        minor = int(prices.get("currency_minor_unit", 2) or 0)

        def money(key):
            v = prices.get(key)
            if v in (None, ""):
                return None
            try:
                return int(v) / (10 ** minor)
            except ValueError:
                return to_number(str(v))

        price = money("price")
        if not price:
            return None
        regular = money("regular_price")
        text = _plain(p.get("short_description", "")) + " " + _plain(p.get("description", ""))[:1500]
        return Offer(
            shop=self.shop_id,
            url=clean_url(p.get("permalink", "")),
            name=htmllib.unescape(p.get("name", "")).strip(),
            price=price,
            old_price=regular if regular and regular > price else None,
            in_stock=bool(p.get("is_in_stock")) if "is_in_stock" in p else None,
            text=text.strip()[:3000],
        )

    def _read_html(self, url: str) -> list[Offer]:
        offers: dict[str, Offer] = {}
        for n in range(1, self.cfg.get("max_pages", 40) + 1):
            page_url = url.rstrip("/") + (f"/page/{n}/" if n > 1 else "/")
            html = self.f.get(page_url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            items = soup.select("li.product, div.product.type-product")
            got = 0
            for li in items:
                a = li.select_one("a.woocommerce-LoopProduct-link, a[href*='/shop/']")
                if not a:
                    continue
                url_ = clean_url(a["href"])
                if url_ in offers:
                    continue
                title = li.select_one(".woocommerce-loop-product__title, h2, h3")
                price_el = li.select_one(".price")
                if not (title and price_el):
                    continue
                ins = price_el.select_one("ins")
                dels = price_el.select_one("del")
                cur = to_number(re.sub(r"[^\d.,\s]", "", (ins or price_el).get_text(" ", strip=True)).strip())
                old = to_number(re.sub(r"[^\d.,\s]", "", dels.get_text(" ", strip=True)).strip()) if dels else None
                if not cur:
                    continue
                classes = li.get("class", [])
                stock = True if "instock" in classes else False if "outofstock" in classes else None
                offers[url_] = Offer(shop=self.shop_id, url=url_, name=title.get_text(" ", strip=True),
                                     price=cur, old_price=old if old and old > cur else None, in_stock=stock,
                                     text=li.get_text(" ", strip=True)[:1500])
                got += 1
            if not got:
                break
        return list(offers.values())


def read_source(f: Fetcher, shop_id: str, cfg: dict, source: str, detail: bool | None = None) -> list[Offer]:
    if cfg["kind"] == "woocommerce":
        offers = WooCommerce(f, shop_id, cfg).read(source)
    else:
        offers = read_cards(f, shop_id, cfg, source)
    if detail if detail is not None else cfg.get("detail"):
        add_details(f, offers)
    return offers
