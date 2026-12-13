"""SQLite storage. One file in the data volume; every day's price is kept so charts have history."""
import json
import re
import sqlite3
from datetime import date

from .extract import Offer
from .specs import brand_of, clean_name, model_codes, specs_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY,
  category TEXT NOT NULL,
  key TEXT NOT NULL,
  name TEXT NOT NULL,
  brand TEXT,
  code TEXT,
  specs TEXT NOT NULL DEFAULT '{}',
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  UNIQUE (category, key)
);
CREATE TABLE IF NOT EXISTS offers (
  id INTEGER PRIMARY KEY,
  shop TEXT NOT NULL,
  url TEXT NOT NULL UNIQUE,
  category TEXT NOT NULL,
  product_id INTEGER REFERENCES products(id),
  name TEXT NOT NULL,
  part_number TEXT,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prices (
  offer_id INTEGER NOT NULL REFERENCES offers(id),
  day TEXT NOT NULL,
  price REAL NOT NULL,
  old_price REAL,
  in_stock INTEGER,
  PRIMARY KEY (offer_id, day)
);
-- filled in a later step: reference prices (Amazon / maker) and expert ratings
CREATE TABLE IF NOT EXISTS refs (
  product_id INTEGER PRIMARY KEY REFERENCES products(id),
  source TEXT, url TEXT, price_usd REAL, checked TEXT
);
CREATE TABLE IF NOT EXISTS ratings (
  product_id INTEGER NOT NULL REFERENCES products(id),
  site TEXT NOT NULL, score REAL, max REAL, url TEXT, checked TEXT,
  PRIMARY KEY (product_id, site)
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, started TEXT, finished TEXT, summary TEXT
);
CREATE INDEX IF NOT EXISTS prices_day ON prices(day);
CREATE INDEX IF NOT EXISTS offers_product ON offers(product_id);
"""

COLOR_WORDS = re.compile(
    r"\b(black|white|silver|grey|gray|blue|green|red|gold|pink|purple|violet|yellow|orange|beige|"
    r"midnight|starlight|graphite|titanium|natural|desert|lavender|mint|cream|navy|bronze|"
    r"space|arctic|luna|cool|quiet|glacier|sky|eclipse|jaeger|mecha|cosmic|ice|dark|light|"
    r"duos|dual sim|ds)\b", re.I)


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    return con


def name_key(name: str) -> str:
    n = clean_name(name).lower()
    n = COLOR_WORDS.sub(" ", n)
    n = re.sub(r"[^a-z0-9]+", " ", n)
    return "n:" + " ".join(n.split())


def product_key(o: Offer) -> tuple[str, str | None]:
    codes = model_codes(o.name, o.part_number, o.text)
    if codes:
        return "c:" + codes[0], codes[0]
    return name_key(o.name), None


def save_offers(con: sqlite3.Connection, category: str, offers: list[Offer], day: str | None = None):
    day = day or date.today().isoformat()
    for o in offers:
        if not o.url or not o.name or not o.price:
            continue
        key, code = product_key(o)
        specs = specs_for(category, o.name, o.text)
        row = con.execute("SELECT id, specs FROM products WHERE category=? AND key=?", (category, key)).fetchone()
        if row:
            pid = row["id"]
            merged = json.loads(row["specs"] or "{}")
            for k, v in specs.items():
                merged.setdefault(k, v)
            con.execute("UPDATE products SET last_seen=?, specs=? WHERE id=?", (day, json.dumps(merged), pid))
        else:
            pid = con.execute(
                "INSERT INTO products(category,key,name,brand,code,specs,first_seen,last_seen) VALUES(?,?,?,?,?,?,?,?)",
                (category, key, clean_name(o.name), brand_of(o.name), code, json.dumps(specs), day, day),
            ).lastrowid
        off = con.execute("SELECT id FROM offers WHERE url=?", (o.url,)).fetchone()
        if off:
            oid = off["id"]
            con.execute("UPDATE offers SET name=?, product_id=?, part_number=COALESCE(?, part_number), last_seen=? WHERE id=?",
                        (o.name, pid, o.part_number, day, oid))
        else:
            oid = con.execute(
                "INSERT INTO offers(shop,url,category,product_id,name,part_number,first_seen,last_seen) VALUES(?,?,?,?,?,?,?,?)",
                (o.shop, o.url, category, pid, o.name, o.part_number, day, day),
            ).lastrowid
        con.execute(
            "INSERT INTO prices(offer_id,day,price,old_price,in_stock) VALUES(?,?,?,?,?) "
            "ON CONFLICT(offer_id,day) DO UPDATE SET price=excluded.price, old_price=excluded.old_price, in_stock=excluded.in_stock",
            (oid, day, o.price, o.old_price, None if o.in_stock is None else int(o.in_stock)),
        )
    con.commit()


def dump(con: sqlite3.Connection):
    for line in con.iterdump():
        yield line + "\n"
