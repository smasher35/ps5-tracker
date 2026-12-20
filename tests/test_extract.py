"""Offline checks of the stock-reading logic against markup copied from the real stores (Dec 2026)."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
from scrape import read_product, collect_links  # noqa: E402

def ld(avail, price, name="X"):
    return ('<script type="application/ld+json">{"@context":"https://schema.org/","@type":"Product","name":"%s",'
            '"offers":{"@type":"Offer","priceCurrency":"RSD","price":"%s","availability":"https://schema.org/%s"}}</script>'
            % (name, price, avail))

MAGENTO = '.product-info-main .stock, .product-info-stock-sku .stock'
CASES = [
    # (name, html, selector, expected)
    ("Gamecentar: JSON-LD InStock but label says Nema na stanju",
     ld("InStock", 118999, "Konzola Sony PlayStation 5 PRO / PS5 2TB") +
     '<div class="product-info-main"><div class="product-info-stock-sku"><div class="stock unavailable "><span>Nema na stanju</span></div></div></div>',
     MAGENTO, "out_of_stock"),
    ("Tehnomanija PS5 Pro out of stock",
     ld("OutOfStock", 104999, "Konzola PlayStation 5 Pro") +
     '<div class="product-info-main"><div class="stock unavailable">Nedostupno za kupovinu</div></div>',
     MAGENTO, "out_of_stock"),
    ("Tehnomanija in stock (stock available class)",
     ld("InStock", 6499, "Konzola PlayStation 5 Slim") +
     '<div class="product-info-main"><div class="stock available" title="Availability"><span>✓</span></div></div>',
     MAGENTO, "in_stock"),
    ("Computerland: JSON-LD InStock but 'Obavesti me' label",
     ld("InStock", 104999, "Playstation PS5 Pro 2TB + FC 26") +
     '<div class="cln-stock-label-desktop">OBAVESTI ME KADA BUDE NA STANJU</div><button>DODAJ U KORPU</button>',
     '[class*="cln-stock-label"]', "out_of_stock"),
    ("Computerland in stock (no label, add to cart)",
     ld("InStock", 158999, "PlayStation PS5 Slim 1TB + Spider-Man") + '<button>DODAJ U KORPU</button>',
     '[class*="cln-stock-label"]', "in_stock"),
    ("Gigatron/Tehnomedia JSON-LD only",
     ld("InStock", 33999, "PLAYSTATION PS5 Digital 825 GB E-Chassis"), None, "in_stock"),
    ("Hidden label is ignored",
     ld("OutOfStock", 1) + '<div class="product-info-main"><div class="stock available" style="display:none">Na stanju</div></div>',
     MAGENTO, "out_of_stock"),
    ("Two JSON-LD blocks disagree -> not in stock",
     ld("InStock", 1) + ld("OutOfStock", 1), None, "out_of_stock"),
]

bad = 0
with sync_playwright() as pw:
    b = pw.chromium.launch()
    page = b.new_page()
    for name, html, sel, expected in CASES:
        page.set_content(f"<html><body><h1>t</h1>{html}</body></html>")
        r = read_product(page, sel)
        ok = r["availability"] == expected
        bad += not ok
        print(("PASS" if ok else "FAIL"), f"{r['availability']:<12} via {r['source']:<6} price={r['price']}  {name}")
    page.set_content('<a href="https://www.gamecentar.rs/konzola-sony-playstation-5-pro-2tb-ps5.html?x=1">Konzola Sony PlayStation 5 PRO / PS5 2TB</a>'
                     '<a href="https://www.gamecentar.rs/konzole/ps5-konzole.html">PS5 konzole</a>')
    links = collect_links(page, r'^https://www\.gamecentar\.rs/[a-z0-9\-]+\.html$')
    ok = list(links) == ["https://www.gamecentar.rs/konzola-sony-playstation-5-pro-2tb-ps5.html"]
    bad += not ok
    print("PASS" if ok else "FAIL", "link collection", links)
    b.close()
sys.exit(bad)
