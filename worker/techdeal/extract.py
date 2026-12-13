"""Finding products and prices inside shop pages.

Shops are built differently, so this tries several ways and keeps what works:
  1. product "cards" in the HTML: a link to a product page plus the prices next to it
  2. schema.org JSON-LD (used on many product pages: price, stock, part number)
  3. JSON embedded in the page (Next.js __NEXT_DATA__ and similar), for prices and stock
"""
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup, Tag

# Monthly installment text must never be read as a price.
MONTH_RE = re.compile(r"per month|month|თვეში|თვე|в месяц|мес\.|installment|განვადება", re.I)
# A price: 1449 ₾, 1,449 ₾, 1 449.00 ₾, ₾1,449.00, 1449 GEL, 1449 ლარი
PRICE_RE = re.compile(
    r"(?:₾\s*(?P<a>\d[\d\s,]*(?:\.\d{1,2})?))|(?:(?P<b>\d[\d\s,]*(?:\.\d{1,2})?)\s*(?:₾|GEL|ლარი|лари))",
    re.I,
)
OUT_OF_STOCK_RE = re.compile(
    r"out of stock|sold out|not available|არ არის მარაგში|ამოიწურა|მარაგში არ|нет в наличии|распродано", re.I
)
IN_STOCK_RE = re.compile(r"in stock|available in stores|მარაგშია|მარაგში|в наличии|available", re.I)


@dataclass
class Offer:
    shop: str
    url: str
    name: str
    price: float
    old_price: float | None = None
    in_stock: bool | None = None  # None = the shop doesn't say
    part_number: str | None = None
    text: str = ""  # extra descriptive text used to read specs
    extra: dict = field(default_factory=dict)


def clean_url(url: str) -> str:
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip("/") or "/", "", "", ""))


def to_number(s: str) -> float | None:
    s = s.replace(" ", " ").strip()
    if not s:
        return None
    # "1 449.00", "1,449.00", "1449,00"
    if re.fullmatch(r"\d{1,3}(?:[ ,]\d{3})+(?:\.\d{1,2})?", s):
        s = s.replace(" ", "").replace(",", "")
    elif re.fullmatch(r"\d+,\d{1,2}", s):
        s = s.replace(",", ".")
    else:
        s = s.replace(" ", "").replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if 0 < v < 1_000_000 else None


def prices_in_text(text: str) -> list[float]:
    out = []
    for m in PRICE_RE.finditer(text):
        v = to_number(m.group("a") or m.group("b") or "")
        if v is not None:
            out.append(v)
    return out


def stock_from_text(text: str) -> bool | None:
    if OUT_OF_STOCK_RE.search(text):
        return False
    if IN_STOCK_RE.search(text):
        return True
    return None


def _strip_installments(card: Tag):
    for s in list(card.find_all(string=MONTH_RE)):
        el = s.parent
        if el is None:
            continue
        # remove the smallest block around the installment text (its number is often in a sibling span)
        while el.parent is not None and el.parent is not card and len(el.parent.get_text(" ", strip=True)) < 45:
            el = el.parent
        el.decompose()


def _price_texts(card: Tag) -> list[str]:
    """Texts of elements that look like price boxes, in page order; falls back to the whole card."""
    boxes = []
    for el in card.find_all(True):
        cls = " ".join(el.get("class", [])).lower()
        if "price" in cls and not el.find(lambda t: t is not el and "price" in " ".join(t.get("class", [])).lower()):
            boxes.append(el)
    return [b.get_text(" ", strip=True) for b in boxes] or [card.get_text(" ", strip=True)]


def _numbers_without_currency(texts: list[str]) -> list[float]:
    out = []
    for t in texts:
        for m in re.finditer(r"\d[\d\s,]*(?:\.\d{1,2})?", t):
            v = to_number(m.group(0))
            if v is not None and v >= 5:
                out.append(v)
    return out


def cards_from_html(html: str, page_url: str, shop: str, product_href: str) -> list[Offer]:
    """Product cards: each product link plus the prices in the smallest block around it."""
    soup = BeautifulSoup(html, "lxml")
    href_re = re.compile(product_href)
    links: dict[str, list[Tag]] = {}
    for a in soup.find_all("a", href=True):
        full = clean_url(urljoin(page_url, a["href"]))
        if href_re.search(urlparse(full).path):
            links.setdefault(full, []).append(a)

    offers = []
    for url, anchors in links.items():
        # the card: go up from the first link until the block also holds another product's link
        card = anchors[0]
        while card.parent is not None and card.parent.name not in ("body", "html", "[document]"):
            parent = card.parent
            others = {
                clean_url(urljoin(page_url, a["href"]))
                for a in parent.find_all("a", href=True)
                if href_re.search(urlparse(clean_url(urljoin(page_url, a["href"]))).path)
            }
            if len(others) > 1:
                break
            card = parent
        card = BeautifulSoup(str(card), "lxml")  # work on a copy
        _strip_installments(card)

        name = ""
        for a in anchors:
            t = (a.get("title") or a.get_text(" ", strip=True) or "").strip()
            if len(t) > len(name):
                name = t
        if len(name) < 4:
            img = card.find("img", alt=True)
            name = (img["alt"].strip() if img else name)
        name = re.sub(r"\s+", " ", name).strip(" .…")
        if len(name) < 4:
            continue

        texts = _price_texts(card)
        prices = []
        for t in texts:
            prices += prices_in_text(t)
        if not prices:
            prices = _numbers_without_currency(texts)
        if not prices:
            continue
        price = prices[0]
        rest = [p for p in prices[1:] if p > price]
        old = max(rest) if rest else None
        text = card.get_text(" ", strip=True)
        offers.append(Offer(shop=shop, url=url, name=name, price=price, old_price=old,
                            in_stock=stock_from_text(text), text=text[:600]))
    return offers


def jsonld_products(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    found = []

    def walk(o):
        if isinstance(o, dict):
            t = o.get("@type")
            if t == "Product" or (isinstance(t, list) and "Product" in t):
                found.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for s in soup.find_all("script", type="application/ld+json"):
        try:
            walk(json.loads(s.string or ""))
        except (ValueError, TypeError):
            continue
    return found


def detail_from_html(html: str) -> dict:
    """What a product page adds: stock, part number, a better price, spec text."""
    out: dict = {}
    for p in jsonld_products(html):
        for key in ("mpn", "sku", "gtin13", "gtin"):
            if p.get(key) and "part_number" not in out:
                out["part_number"] = str(p[key]).strip()
        offers = p.get("offers")
        offers = offers if isinstance(offers, list) else [offers] if offers else []
        for o in offers:
            if not isinstance(o, dict):
                continue
            av = str(o.get("availability", ""))
            if av:
                out["in_stock"] = ("InStock" in av) or ("LimitedAvailability" in av) or ("InStoreOnly" in av)
            if o.get("price") is not None:
                v = to_number(str(o["price"]))
                if v:
                    out["price"] = v
        if p.get("description"):
            out["text"] = str(p["description"])[:2000]
    soup = BeautifulSoup(html, "lxml")
    for s in soup(["script", "style", "noscript"]):
        s.decompose()
    main = soup.find("main") or soup.body or soup
    text = re.sub(r"\s+", " ", main.get_text(" ", strip=True))
    out["text"] = (out.get("text", "") + " " + text[:4000]).strip()
    if "in_stock" not in out:
        # only trust explicit words near the buy area; look at the first part of the page text
        s = stock_from_text(text[:2500])
        if s is not None:
            out["in_stock"] = s
    return out
