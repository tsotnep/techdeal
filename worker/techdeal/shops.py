"""Reading shop category pages. The same parsing is used whether a page was fetched by the server
itself or sent in by the Chrome extension on your PC."""
import logging
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup

from .extract import Offer, cards_from_html, clean_url, to_number
from .fetch import Fetcher

log = logging.getLogger(__name__)


def page_url(cfg: dict, base: str, n: int) -> str:
    """URL of page n (1 = the category page itself)."""
    if cfg["kind"] == "woo":
        base = re.sub(r"/page/\d+/?$", "", base.rstrip("/"))
        return base + "/" if n <= 1 else f"{base}/page/{n}/"
    param = cfg.get("page_param", "page")
    p = urlparse(base)
    q = [(k, v) for k, v in parse_qsl(p.query) if k != param]
    if n > 1:
        q.append((param, str(n)))
    return urlunparse((p.scheme, p.netloc, p.path, "", urlencode(q), ""))


def woo_from_html(html: str, shop_id: str) -> list[Offer]:
    """WooCommerce category page (PCShop): each product is an li.product."""
    soup = BeautifulSoup(html, "lxml")
    out: dict[str, Offer] = {}
    for li in soup.select("li.product, div.product.type-product"):
        a = li.select_one("a.woocommerce-LoopProduct-link, a[href*='/shop/']")
        title = li.select_one(".woocommerce-loop-product__title, h2, h3")
        price_el = li.select_one(".price")
        if not (a and title and price_el):
            continue
        url = clean_url(a["href"])
        ins, dels = price_el.select_one("ins"), price_el.select_one("del")
        cur = to_number(re.sub(r"[^\d.,\s]", "", (ins or price_el).get_text(" ", strip=True)).strip())
        old = to_number(re.sub(r"[^\d.,\s]", "", dels.get_text(" ", strip=True)).strip()) if dels else None
        if not cur or url in out:
            continue
        classes = li.get("class", [])
        stock = True if "instock" in classes else False if "outofstock" in classes else None
        out[url] = Offer(shop=shop_id, url=url, name=title.get_text(" ", strip=True), price=cur,
                         old_price=old if old and old > cur else None, in_stock=stock,
                         text=li.get_text(" ", strip=True)[:1500])
    return list(out.values())


def parse_page(shop_id: str, cfg: dict, html: str, url: str) -> list[Offer]:
    if cfg["kind"] == "woo":
        offers = woo_from_html(html, shop_id)
        if offers:
            return offers
    return cards_from_html(html, url, shop_id, cfg["product_href"])


def read_category(f: Fetcher, shop_id: str, cfg: dict, base: str, max_pages: int | None = None) -> list[Offer]:
    """Server mode: fetch page after page until a page brings nothing new."""
    offers: dict[str, Offer] = {}
    for n in range(1, (max_pages or cfg.get("max_pages", 30)) + 1):
        url = page_url(cfg, base, n)
        html = f.get(url)
        if not html:
            break
        new = [o for o in parse_page(shop_id, cfg, html, url) if o.url not in offers]
        log.info("%s page %d: %d new products", url, n, len(new))
        if not new:
            break
        for o in new:
            offers[o.url] = o
    return list(offers.values())
