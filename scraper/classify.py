"""Decide whether a product title is a PS5 console, and which model it is."""
import re
import unicodedata


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text.lower()).strip()


PS5_RE = re.compile(r"\b(ps ?5|playstation ?5|playstation ps5)\b")
CONSOLE_HINT_RE = re.compile(r"\b(konzol\w*|console|slim|digital|pro|[a-z]-chassis|chassis|1 ?tb|2 ?tb|825 ?gb)\b")
# Things sold "for PS5" that are not consoles.
ACCESSORY_RE = re.compile(
    r"\b(stalak|postolje|stanica|punjac\w*|gamepad|kontroler|dualsense|dualsense edge|slusalic\w*|headset|"
    r"portal|remote player|futrola|torba|maska|skin|kabl|cable|vr2|vr 2|disk drajv|disc drive|drive|"
    r"volan|wheel|igra|game|hladnjak|cooling|ventilator|nalepnic\w*|cover|poklopac|ssd|memorij\w*)\b"
)
FOR_PS5_RE = re.compile(r"\b(za|for)\s+(sony\s+)?(ps ?5|playstation)")


def is_ps5_console(title: str) -> bool:
    n = _norm(title)
    if not PS5_RE.search(n):
        return False
    head = n.split("+")[0]  # text before a bundle "+"
    if FOR_PS5_RE.search(head):          # "stalak za PS5", "Portal ... za PS5 konzole"
        return False
    if "konzol" in head or "console" in head:
        return not re.search(r"\b(portal|remote player)\b", head)
    if ACCESSORY_RE.search(head):
        return False
    return bool(CONSOLE_HINT_RE.search(head))


def classify(title: str) -> dict:
    n = _norm(title)
    head = n.split("+")[0]
    if re.search(r"\bpro\b", head):
        model = "PS5 Pro"
    elif "digital" in head:
        model = "PS5 Digital"
    else:
        model = "PS5 Standard (disc)"
    bundle = "+" in n or bool(re.search(r"\b(bundle|paket|komplet)\b", n))
    return {"model": model, "bundle": bundle}


if __name__ == "__main__":
    samples = [
        ("SONY Playstation 5 Slim Konzola", True),
        ("SONY Playstation 5 Slim Konzola + DualSense Gamepad", True),
        ("SONY PlayStation 5 Digital Edition Konzola", True),
        ("PLAYSTATION PS5 Digital 825 GB E-Chassis", True),
        ("PLAYSTATION PS5 1TB Konzola", True),
        ("Sony PlayStation 5 Pro 2TB", True),
        ("SONY PlayStation Portal Remote Player za PS5 Konzole Black", False),
        ("White Shark Multifunkcionalni stalak za PS5 Kimura Pro", False),
        ("SONY Vertikalno postolje za Playstation 5", False),
        ("SONY PlayStation 5 DualSense Cobalt Blue Gamepad", False),
        ("PS5 igra Astro Bot", False),
    ]
    bad = 0
    for title, expected in samples:
        got = is_ps5_console(title)
        flag = "OK " if got == expected else "BAD"
        bad += got != expected
        print(flag, got, classify(title) if got else "", "|", title)
    raise SystemExit(bad)
