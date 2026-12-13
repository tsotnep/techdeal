"""Reading model codes and specs out of product names and descriptions.

The model code (part number) is how the same device is matched across shops:
Zoommer writes "Acer Aspire Lite 15 ... NX.X1PER.001", PCShop writes "[p/n NX.X1PER.001]",
Alta writes "(82XQ007MRK)". After removing dots, dashes and slashes they all compare equal.
"""
import re

BRANDS = [
    "Apple", "Acer", "ASUS", "Dell", "HP", "Lenovo", "MSI", "Huawei", "Honor", "Xiaomi", "Redmi", "POCO",
    "Samsung", "Google", "OnePlus", "Oppo", "Realme", "Vivo", "Motorola", "Nokia", "Nothing", "ZTE",
    "Tecno", "Infinix", "Itel", "Ulefone", "Blackview", "Gigabyte", "Razer", "Microsoft", "LG", "Dream Machines",
    "TP-Link", "MikroTik", "Ubiquiti", "Cisco", "D-Link", "Tenda", "Netgear", "Mercusys", "Keenetic", "Zyxel",
    "Logitech", "Redragon", "A4Tech", "Bloody", "HyperX", "SteelSeries", "Corsair", "Genius", "Defender",
    "2E", "Trust", "Rapoo", "Philips", "AOC", "BenQ", "ViewSonic", "Iiyama", "Alcatel", "Amazon",
]
BRAND_ALIASES = {"redmi": "Xiaomi", "poco": "Xiaomi", "hewlett-packard": "HP", "asus": "ASUS"}

# tokens that look like codes but are specs (cpu, gpu, memory, ports...)
NOT_A_CODE = re.compile(
    r"^(?:I[3579]-?\d{4,5}[A-Z]{0,3}|CORE|ULTRA|RYZEN|R[3579]-?\d{4}[A-Z]{0,3}|\d{4}[A-Z]{1,3}|"
    r"RTX\d{4}(?:TI)?|GTX\d{4}|RX\d{4}[A-Z]{0,2}|M\d(?:PRO|MAX)?|A\d{2}(?:PRO)?|"
    r"\d+(?:GB|TB|MB|GHZ|HZ|MAH|MP|W|NITS|MM|IN|K)|DDR\d|LPDDR\d[A-Z]?|GDDR\d|PCIE\d|USB\d.*|"
    r"WIFI\d.*|WI-?FI\d.*|BT\d.*|\d+X\d+|FHD.*|QHD.*|UHD.*|WQXGA|WUXGA|OLED|IPS|SSD|HDD|NVME|"
    r"5G|4G|LTE|\d+G|AX\d+|BE\d+|AC\d+|N\d{3}|X1-\d+-\d+|SNAPDRAGON.*|HELIO.*|DIMENSITY.*|EXYNOS.*|TENSOR.*|"
    r"ANDROID\d*|WINDOWS\d*|\d+(?:\.\d+)?|GEN\d+|G\d|PRO|MAX|PLUS|ULTRA|MINI|LITE|NEO|FE|SE)$"
)
CODE_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-/]{4,24}[A-Za-z0-9]")
PN_RE = re.compile(r"\[\s*p/?n[:\s]*([^\]]+)\]|\bp/?n[:\s]+([A-Za-z0-9][A-Za-z0-9.\-/]{4,24})", re.I)


APPLE_REGION = re.compile(r"(LL|ZE|ZP|RU|HN|CH|ZA|AH|QL|SA|B|J|X|D|N|T|Y)/A$", re.I)


def normalize_code(code: str) -> str:
    code = code.strip()
    code = re.sub(r"/GE$", "", code, flags=re.I)  # Elit adds a "/GE" country suffix
    code = APPLE_REGION.sub("", code)  # Apple region part: MDHE4LL/A -> MDHE4
    return re.sub(r"[^A-Za-z0-9]", "", code).upper()


SPEC_TOKEN = re.compile(
    r"^(?:\d{1,2}-?\d{4,5}[A-Z]{0,3}|\d+-?(?:CORE|CORES|PORT|PORTS|INCH|BIT|C|T|GEN)|\d+GB-?\d+GB|.*\d(?:GB|TB)$)$", re.I)


def _looks_like_code(tok: str, min_len: int = 6) -> bool:
    if SPEC_TOKEN.match(tok):
        return False
    t = re.sub(r"[.\-/]", "", tok).upper()
    if len(t) < min_len or len(t) > 22:
        return False
    if not (re.search(r"\d", t) and re.search(r"[A-Z]", t)):
        return False
    if NOT_A_CODE.match(t) or NOT_A_CODE.match(tok.upper()):
        return False
    digits = sum(ch.isdigit() for ch in t)
    return digits >= (1 if min_len <= 5 else 2)


def model_codes(name: str, part_number: str | None = None, text: str = "") -> list[str]:
    """Candidate codes, best first: the shop's own part number, then the longest code in the name
    (a full part number like NX.X1PER.001 beats a series name like AL15-410P, which several
    configurations share)."""
    given: list[str] = []
    sources = []
    if part_number:
        sources.append(part_number)
    m = PN_RE.search(text or "")
    if m:
        sources.append(m.group(1) or m.group(2))
    for src in sources:
        src = re.sub(r"\(.*?\)", "", src).strip()
        c = normalize_code(src.replace(" ", ""))
        if _looks_like_code(c, 5) and c not in given:
            given.append(c)
    found: list[str] = []
    for tok in CODE_TOKEN.findall(name):
        tok = tok.strip(".-/")
        tok = re.sub(r"/GE$", "", tok, flags=re.I)
        apple = bool(APPLE_REGION.search(tok))
        parts = [tok] if apple else tok.split("/")
        for part in parts:
            if _looks_like_code(normalize_code(part) if apple else part, 5 if apple else 6):
                c = normalize_code(part)
                if c not in found and c not in given:
                    found.append(c)
    found.sort(key=len, reverse=True)
    return given + found


def brand_of(name: str) -> str | None:
    low = name.lower()
    for b in BRANDS:
        if re.search(r"(?<![a-z0-9])" + re.escape(b.lower()) + r"(?![a-z0-9])", low):
            return BRAND_ALIASES.get(b.lower(), b)
    if "macbook" in low or "iphone" in low or "ipad" in low:
        return "Apple"
    if "galaxy" in low:
        return "Samsung"
    if "pixel" in low:
        return "Google"
    return None


def clean_name(name: str) -> str:
    n = re.sub(r"\s+", " ", name).strip()
    n = re.sub(r"[,\s]*(laptop|ლეპტოპი|ноутбук|notebook)$", "", n, flags=re.I).strip(" ,")
    return n


def _gb(text: str, pattern: str) -> int | None:
    m = re.search(pattern, text, re.I)
    if not m:
        return None
    v = float(m.group(1))
    unit = (m.group(2) or "GB").upper()
    return int(v * 1024) if unit == "TB" else int(v)


def _bucket(v, edges: list[tuple[float, str]]):
    if v is None:
        return None
    for limit, label in edges:
        if v <= limit:
            return label
    return edges[-1][1]


def laptop_specs(t: str) -> dict:
    s: dict = {}
    ram = _gb(t, r"(\d{1,3})\s*(GB)\s*(?:RAM|DDR|LPDDR|unified|memory)") or _gb(t, r"RAM[:\s]+(\d{1,3})\s*(GB)") \
        or _gb(t, r"\((\d{1,2})(GB)?/\d{3,4}(?:GB|TB)?\)") or _gb(t, r"Memory:\s*(\d{1,3})\s*(GB)")
    if ram:
        s["ram"] = f"{ram} GB"
    st = _gb(t, r"(?:SSD|storage)[:\s]*(\d{3,4}|\d(?:\.\d)?)\s*(GB|TB)") or _gb(t, r"(\d{3,4}|\d)\s*(GB|TB)\s*(?:SSD|NVMe)") \
        or _gb(t, r"/(\d{3,4}|\d)\s*(GB|TB)\)")
    if st:
        s["storage"] = "1 TB+" if st >= 1000 else f"{st} GB"
    m = re.search(r"(1[0-8](?:\.\d)?)\s*(?:\"|″|''|”|inch|-inch|in\b)", t, re.I)
    if m:
        size = float(m.group(1))
        s["screen"] = _bucket(size, [(14.5, "13–14″"), (16.5, "15–16″"), (99, "17″+")])
    tl = t.lower()
    if "apple m" in tl or re.search(r"\bm[1-5]\b", tl) and "macbook" in tl:
        s["cpu"] = "Apple M"
    elif re.search(r"core\s*ultra", tl):
        s["cpu"] = "Intel Core Ultra"
    elif re.search(r"\bi9[- ]|\bcore\s*9\b", tl):
        s["cpu"] = "Intel Core i9"
    elif re.search(r"\bi7[- ]|\bcore\s*7\b", tl):
        s["cpu"] = "Intel Core i7 / 7"
    elif re.search(r"\bi5[- ]|\bcore\s*5\b", tl):
        s["cpu"] = "Intel Core i5 / 5"
    elif re.search(r"\bi3[- ]|\bcore\s*3\b", tl):
        s["cpu"] = "Intel Core i3 / 3"
    elif re.search(r"ryzen\s*ai", tl):
        s["cpu"] = "AMD Ryzen AI"
    elif re.search(r"ryzen\s*9", tl):
        s["cpu"] = "AMD Ryzen 9"
    elif re.search(r"ryzen\s*7", tl):
        s["cpu"] = "AMD Ryzen 7"
    elif re.search(r"ryzen\s*5", tl):
        s["cpu"] = "AMD Ryzen 5"
    elif re.search(r"ryzen\s*3", tl):
        s["cpu"] = "AMD Ryzen 3"
    elif "snapdragon" in tl:
        s["cpu"] = "Snapdragon"
    elif re.search(r"celeron|pentium|athlon|n100|n150|n200", tl):
        s["cpu"] = "Entry level"
    m = re.search(r"rtx\s*(\d{4})", tl)
    if m:
        n = int(m.group(1))
        tier = n % 100
        s["gpu"] = "RTX x050" if tier <= 50 else "RTX x060" if tier <= 60 else "RTX x070+"
    elif re.search(r"radeon\s*rx\s*\d{4}m?|arc\s*a\d{3}m", tl):
        s["gpu"] = "Other dedicated"
    else:
        s["gpu"] = "Built-in"
    if "macos" in tl or "macbook" in tl:
        s["os"] = "macOS"
    elif re.search(r"windows\s*1[01]", tl):
        s["os"] = "Windows"
    elif re.search(r"free\s*dos|freedos|no os|without os|ubuntu|linux", tl):
        s["os"] = "No Windows"
    if "oled" in tl:
        s["panel"] = "OLED"
    use = "Office & study"
    if s.get("gpu", "Built-in") != "Built-in" or re.search(r"gaming|legion|rog|tuf|nitro|predator|omen|victus|loq|katana|alienware", tl):
        use = "Gaming"
    elif re.search(r"thinkpad|expertbook|latitude|probook|elitebook|travelmate|vostro|business", tl):
        use = "Business"
    elif re.search(r"macbook air|zenbook|yoga slim|swift|xps|gram|ultrabook|slim 5|slim 7", tl):
        use = "Thin & light"
    if re.search(r"x360|2-in-1|flip|yoga 7", tl):
        use = "2-in-1"
    s["use"] = use
    return s


def phone_specs(t: str) -> dict:
    s: dict = {}
    tl = t.lower()
    m = re.search(r"(\d{1,2})\s*(?:gb)?\s*/\s*(\d{2,4})\s*(gb|tb)?", tl)
    if m:
        ram, st = int(m.group(1)), int(m.group(2))
        if (m.group(3) or "").lower() == "tb":
            st *= 1024
        if ram <= 24:
            s["ram"] = "4–6 GB" if ram <= 6 else "8 GB" if ram <= 8 else "12 GB+"
        if st in (32, 64, 128, 256, 512) or st >= 1024:
            s["storage"] = "64 GB or less" if st <= 64 else "1 TB" if st >= 1000 else f"{st} GB"
    else:
        st = _gb(tl, r"(\d{2,4}|1)\s*(gb|tb)(?!\s*ram)")
        if st and st >= 32:
            s["storage"] = "64 GB or less" if st <= 64 else "1 TB" if st >= 1000 else f"{st} GB"
    s["network"] = "5G" if re.search(r"\b5g\b", tl) else "4G"
    if re.search(r"armor|rugged|blackview|ulefone|oukitel|doogee", tl):
        s["type"] = "Rugged"
    elif re.search(r"nokia \d{3}\b|flip|feature phone|\b(105|106|110|130|150|210|215|225|235)\b", tl):
        s["type"] = "Button phone"
    else:
        s["type"] = "Smartphone"
    return s


def network_specs(t: str) -> dict:
    s: dict = {}
    tl = t.lower()
    if re.search(r"mesh|deco", tl):
        s["type"] = "Mesh Wi-Fi"
    elif re.search(r"access point|\beap\d|\bcap\b|unifi u\d", tl):
        s["type"] = "Access point"
    elif re.search(r"switch|კომუტატორი|коммутатор", tl):
        s["type"] = "Switch"
    elif re.search(r"router|როუტერი|роутер|маршрутизатор", tl):
        s["type"] = "Router"
    elif re.search(r"adapter|range extender|repeater", tl):
        s["type"] = "Adapter / extender"
    m = re.search(r"(\d{1,2})[- ]?port", tl)
    if m:
        n = int(m.group(1))
        s["ports"] = _bucket(n, [(5, "Up to 5"), (8, "8"), (16, "9–16"), (999, "24+")])
    if re.search(r"10\s*g(?:b|bps|igabit)?\b|10gbe|sfp\+", tl):
        s["speed"] = "10 Gbit"
    elif re.search(r"2\.5\s*g", tl):
        s["speed"] = "2.5 Gbit"
    elif re.search(r"gigabit|1000\s*mbps|\b1\s*g(?:b|bps)\b", tl):
        s["speed"] = "1 Gbit"
    elif re.search(r"fast ethernet|10/100\b|100\s*mbps", tl):
        s["speed"] = "100 Mbit"
    if re.search(r"\bpoe\b|\bgp\b|-p\b", tl):
        s["poe"] = "PoE"
    if re.search(r"wi-?fi\s*7|\bbe\d{3,5}\b", tl):
        s["wifi"] = "Wi-Fi 7"
    elif re.search(r"wi-?fi\s*6e|axe\d{3,5}", tl):
        s["wifi"] = "Wi-Fi 6E"
    elif re.search(r"wi-?fi\s*6|\bax\d{3,5}\b", tl):
        s["wifi"] = "Wi-Fi 6"
    elif re.search(r"\bac\d{3,4}\b|wi-?fi\s*5", tl):
        s["wifi"] = "Wi-Fi 5"
    if re.search(r"\bmanaged\b|smart switch|l2\+|l3", tl) and "unmanaged" not in tl:
        s["managed"] = "Managed"
    elif "unmanaged" in tl or "desktop switch" in tl:
        s["managed"] = "Unmanaged"
    return s


def input_specs(t: str) -> dict:
    s: dict = {}
    tl = t.lower()
    is_kb = re.search(r"keyboard|კლავიატურა|клавиатура", tl)
    is_mouse = re.search(r"\bmouse\b|\bmice\b|მაუსი|мышь|мышка", tl)
    s["type"] = "Set" if (is_kb and is_mouse) or "combo" in tl or "set" in tl.split() else \
        "Keyboard" if is_kb else "Mouse" if is_mouse else "Other"
    if "bluetooth" in tl and re.search(r"2\.4|receiver|wireless", tl):
        s["connection"] = "Wireless (both)"
    elif "bluetooth" in tl:
        s["connection"] = "Bluetooth"
    elif re.search(r"wireless|2\.4\s*g|უსადენო|беспровод", tl):
        s["connection"] = "Wireless"
    elif re.search(r"wired|usb|სადენიანი|провод", tl):
        s["connection"] = "Wired"
    if s["type"] in ("Keyboard", "Set"):
        if "mechanical" in tl or re.search(r"\b(red|blue|brown) switch", tl):
            s["keys"] = "Mechanical"
        if re.search(r"\bgeo\b|georgian|ქართ", tl):
            s["layout"] = "Georgian"
        elif re.search(r"\bru\b|russian|рус", tl):
            s["layout"] = "Russian"
    if re.search(r"gaming|rgb|\bdpi\b|hyperx|razer|redragon|bloody|steelseries", tl):
        s["gaming"] = "Gaming"
    return s


def monitor_specs(t: str) -> dict:
    s: dict = {}
    tl = t.lower()
    m = re.search(r"(1[89]|2[0-9]|3[0-9]|4[0-9])(?:\.\d)?\s*(?:\"|″|''|”|inch|-inch|in\b)", tl)
    if m:
        size = int(m.group(1))
        s["size"] = _bucket(size, [(22, "Up to 22″"), (24, "23–24″"), (27, "27″"), (32, "28–32″"), (99, "34″+")])
    if re.search(r"3840|4k|uhd", tl):
        s["resolution"] = "4K"
    elif re.search(r"2560|qhd|wqhd|1440p", tl):
        s["resolution"] = "QHD"
    elif re.search(r"1920|fhd|full hd|1080p", tl):
        s["resolution"] = "Full HD"
    m = re.search(r"(\d{2,3})\s*hz", tl)
    if m:
        hz = int(m.group(1))
        s["refresh"] = "60–75 Hz" if hz <= 75 else "100–144 Hz" if hz <= 144 else "165 Hz+"
    for panel in ("oled", "ips", "va", "tn"):
        if re.search(r"\b" + panel + r"\b", tl):
            s["panel"] = panel.upper()
            break
    return s


def tablet_specs(t: str) -> dict:
    s = phone_specs(t)
    s.pop("type", None)
    s["network"] = "Cellular" if re.search(r"\b(5g|lte|4g|cellular)\b", t.lower()) else "Wi-Fi only"
    return s


SPEC_READERS = {
    "laptops": laptop_specs,
    "phones": phone_specs,
    "tablets": tablet_specs,
    "monitors": monitor_specs,
    "network": network_specs,
    "input": input_specs,
}

# Which filters each category shows, in order, with their labels.
FILTERS = {
    "laptops": [("use", "Made for"), ("brand", "Brand"), ("cpu", "Processor"), ("ram", "RAM"),
                ("storage", "Storage"), ("screen", "Screen"), ("gpu", "Graphics"), ("os", "System"),
                ("panel", "Panel")],
    "phones": [("brand", "Brand"), ("storage", "Storage"), ("ram", "RAM"), ("network", "Network"), ("type", "Type")],
    "tablets": [("brand", "Brand"), ("storage", "Storage"), ("ram", "RAM"), ("network", "Network")],
    "monitors": [("brand", "Brand"), ("size", "Size"), ("resolution", "Resolution"), ("refresh", "Refresh rate"),
                 ("panel", "Panel")],
    "network": [("type", "Device"), ("brand", "Brand"), ("wifi", "Wi-Fi"), ("ports", "Ports"), ("speed", "Port speed"),
                ("poe", "PoE"), ("managed", "Managed")],
    "input": [("type", "Type"), ("brand", "Brand"), ("connection", "Connection"), ("keys", "Keys"),
              ("layout", "Layout"), ("gaming", "Gaming")],
}

# Order of filter options (others are sorted by how many devices have them)
OPTION_ORDER = [
    "4–6 GB", "8 GB", "12 GB", "12 GB+", "16 GB", "18 GB", "24 GB", "32 GB", "36 GB", "48 GB", "64 GB", "64 GB or less",
    "128 GB", "256 GB", "512 GB", "1 TB", "1 TB+", "13–14″", "15–16″", "17″+",
    "Up to 22″", "23–24″", "27″", "28–32″", "34″+", "Full HD", "QHD", "4K", "60–75 Hz", "100–144 Hz", "165 Hz+",
    "Up to 5", "8", "9–16", "24+", "100 Mbit", "1 Gbit", "2.5 Gbit", "10 Gbit", "Wi-Fi 5", "Wi-Fi 6", "Wi-Fi 6E", "Wi-Fi 7",
]


def specs_for(category: str, name: str, text: str = "") -> dict:
    reader = SPEC_READERS.get(category)
    full = f"{name} {text}"
    s = reader(full) if reader else {}
    # the name is the most reliable source; let it win over description text
    if reader:
        for k, v in reader(name).items():
            if k not in ("use", "gpu", "network", "type") or v:
                s.setdefault(k, v)
                if k in ("ram", "storage", "screen", "cpu", "size"):
                    s[k] = v
    b = brand_of(name)
    if b:
        s["brand"] = b
    return {k: v for k, v in s.items() if v}
