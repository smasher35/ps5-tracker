"""PS5 stock tracker for Serbian online stores.

Loads category and product pages in headless Chromium (some stores block plain HTTP clients),
reads each product's schema.org JSON-LD (offers.availability / price), stores the results in data/,
and sends an alert when a console becomes available.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.robotparser
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from classify import classify, is_ps5_console  # noqa: E402
from notify import notify  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LATEST = DATA / "latest.json"
HISTORY = DATA / "history.json"
STATE = DATA / "state.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HISTORY_DAYS = 120

# Text fallbacks when a page has no JSON-LD availability.
OUT_TEXT = re.compile(r"(nema na stanju|kada bude na stanju|obavesti me|rasprodat|nedostupno|"
                      r"trenutno nije dostup|nije dostupan|out of stock)", re.I)
IN_TEXT = re.compile(r"(na stanju|dostupno odmah|dostupno|dodaj u korpu|in stock)", re.I)


def now_iso():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def pid(store_id, url):
    return f"{store_id}-{hashlib.sha1(url.rstrip('/').encode()).hexdigest()[:10]}"


class Robots:
    """Respect each store's robots.txt (fetched through the browser, like the pages)."""

    def __init__(self, page):
        self.page, self.cache = page, {}

    def allowed(self, url):
        base = re.match(r"https?://[^/]+", url).group(0)
        if base not in self.cache:
            rp = urllib.robotparser.RobotFileParser()
            try:
                resp = self.page.request.get(base + "/robots.txt", timeout=20000)
                rp.parse(resp.text().splitlines() if resp.ok else [])
            except Exception:
                rp.parse([])
            self.cache[base] = rp
        return self.cache[base].can_fetch("*", url)


def price_limit(p, settings):
    """Your budget for this product (settings.max_price per model, plus bundle_extra for bundles), or None."""
    limits = settings.get("max_price") or {}
    base = limits.get(p.get("model"))
    if base is None:
        return None
    return base + (settings.get("bundle_extra", 0) if p.get("bundle") else 0)


def is_deal(p, settings):
    """In stock AND within budget (a missing price counts as within budget, to be safe)."""
    if not p or p.get("availability") != "in_stock":
        return False
    limit, price = price_limit(p, settings), p.get("price")
    return limit is None or price is None or price <= limit


def polite_pause(settings):
    lo, hi = settings.get("delay_seconds", [4, 8])
    time.sleep(random.uniform(lo, hi))


def open_page(page, url, settings):
    resp = page.goto(url, wait_until="domcontentloaded", timeout=settings.get("page_timeout_ms", 45000))
    try:
        page.wait_for_load_state("networkidle", timeout=10000)
    except Exception:
        pass
    return resp.status if resp else 0


def collect_links(page, pattern):
    rx = re.compile(pattern)
    items = page.eval_on_selector_all(
        "a[href]",
        "els => els.map(a => ({href: a.href.split('#')[0].split('?')[0], text: (a.innerText || a.title || '').trim()}))")
    found = {}
    for it in items:
        if rx.match(it["href"]):
            if len(it["text"]) > len(found.get(it["href"], "")):
                found[it["href"]] = it["text"]
    return found


def dom_stock(labels):
    """Read the store's visible stock label(s). Returns in_stock / out_of_stock / None."""
    if not labels:
        return None
    for lab in labels:
        cls, text = lab["cls"].lower(), lab["text"]
        if re.search(r"\bunavailable\b|out-of-stock|outofstock", cls) or OUT_TEXT.search(text):
            return "out_of_stock"
    for lab in labels:
        cls, text = lab["cls"].lower(), lab["text"]
        if re.search(r"\bavailable\b|in-stock|instock", cls) or IN_TEXT.search(text):
            return "in_stock"
    return None


def read_product(page, stock_selector=None):
    """Return {title, availability, price, currency, source}.

    Order of trust: the store's visible stock label (stock_selector) -> schema.org JSON-LD -> page text.
    Some stores (Gamecentar, Computerland) publish InStock in JSON-LD even when the page says out of stock,
    so the visible label wins whenever a store has one configured.
    """
    data = page.evaluate("""(sel) => {
      const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length)
                       && getComputedStyle(e).visibility !== 'hidden';
      const out = [];
      for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
        try { out.push(JSON.parse(s.textContent)); } catch (e) {}
      }
      const labels = sel ? [...document.querySelectorAll(sel)].filter(vis)
                              .map(e => ({cls: String(e.className || ''), text: (e.innerText || '').trim()})) : [];
      return {ld: out, labels, title: document.querySelector('h1')?.innerText || document.title,
              text: document.body ? document.body.innerText.slice(0, 20000) : ''};
    }""", stock_selector)

    def products(node):
        if isinstance(node, list):
            for x in node:
                yield from products(x)
        elif isinstance(node, dict):
            if node.get("@type") in ("Product", ["Product"]):
                yield node
            for k in ("@graph", "mainEntity"):
                if k in node:
                    yield from products(node[k])

    title, price, currency = data["title"].strip(), None, "RSD"
    ld_states = []
    for prod in products(data["ld"]):
        title = (prod.get("name") or title).strip()
        offers = prod.get("offers") or {}
        if isinstance(offers, dict) and offers.get("@type") == "AggregateOffer":
            offers = offers.get("offers") or offers
        offers = offers if isinstance(offers, list) else [offers]
        for off in offers:
            a = str(off.get("availability", ""))
            if a:
                ld_states.append("in_stock" if re.search(r"InStock|LimitedAvailability|OnlineOnly|InStoreOnly", a)
                                 else ("preorder" if "PreOrder" in a else "out_of_stock"))
            if price is None:
                try:
                    price = float(str(off.get("price") or off.get("lowPrice")).replace(",", "."))
                except (TypeError, ValueError):
                    pass
            currency = off.get("priceCurrency", currency)
    # several JSON-LD blocks can disagree: only call it in stock if they all say so
    ld_avail = None
    if ld_states:
        ld_avail = "in_stock" if all(s == "in_stock" for s in ld_states) else (
            "preorder" if "preorder" in ld_states else "out_of_stock")

    avail, source = dom_stock(data["labels"]), "label"
    if not avail and ld_avail:
        avail, source = ld_avail, "jsonld"
    if not avail:
        text, source = data["text"], "text"
        avail = "out_of_stock" if OUT_TEXT.search(text) else ("in_stock" if IN_TEXT.search(text) else "unknown")
    return {"title": title, "availability": avail, "price": price, "currency": currency, "source": source,
            "jsonld_availability": ld_avail}


def scrape_store(page, robots, store, settings, known_urls):
    log, errors = [], []
    store["product_urls"] = [u.split("?")[0].split("#")[0] for u in store.get("product_urls", [])]
    store["category_urls"] = [u.split("?")[0] for u in store.get("category_urls", [])]
    candidates = {u: "" for u in store["product_urls"]}
    for u in known_urls:  # keep re-checking consoles we saw before, even if they vanished from the listing
        candidates.setdefault(u, "")

    for cat in store.get("category_urls", []):
        if not robots.allowed(cat):
            errors.append(f"robots.txt disallows {cat}")
            continue
        try:
            status = open_page(page, cat, settings)
            if status >= 400:
                errors.append(f"category {cat} -> HTTP {status}")
            else:
                links = collect_links(page, store["product_link_pattern"])
                hits = {u: t for u, t in links.items() if is_ps5_console(t)}
                log.append(f"  {cat}: {len(links)} product links, {len(hits)} PS5 consoles")
                for u, t in hits.items():
                    if len(t) > len(candidates.get(u, "")):
                        candidates[u] = t
        except Exception as exc:
            errors.append(f"category {cat}: {exc.__class__.__name__}: {exc}"[:300])
        polite_pause(settings)

    results = []
    blocked_at = None
    for url, listing_title in candidates.items():
        if blocked_at:  # the store just refused us: stop requesting pages, keep the old readings for the rest
            results.append({"id": pid(store["id"], url), "store": store["id"], "store_name": store["name"],
                            "url": url, "checked_at": now_iso(), "title": listing_title or url,
                            "availability": "error", "price": None, "error": f"skipped after {blocked_at}",
                            **classify(listing_title or "")})
            continue
        if not robots.allowed(url):
            errors.append(f"robots.txt disallows {url}")
            continue
        rec = {"id": pid(store["id"], url), "store": store["id"], "store_name": store["name"], "url": url,
               "checked_at": now_iso()}
        try:
            status = open_page(page, url, settings)
            if status in (404, 410):
                rec.update(title=listing_title or url.rsplit("/", 1)[-1], availability="not_listed", price=None)
            elif status >= 400:
                rec.update(title=listing_title or url, availability="error", price=None, error=f"HTTP {status}")
                errors.append(f"product {url} -> HTTP {status}")
                if status in (403, 429):
                    blocked_at = f"HTTP {status}"
            else:
                rec.update(read_product(page, store.get("stock_selector")))
            if rec.get("availability") not in ("not_listed", "error") and not is_ps5_console(rec["title"]) \
                    and url not in store.get("product_urls", []):
                log.append(f"  skip (not a console): {rec['title']}")
                polite_pause(settings)
                continue
            rec.update(classify(rec["title"]))
            extra = f"  ({rec['error']})" if rec.get("error") else ""
            log.append(f"  {rec['availability']:<12} {rec.get('price')}  {rec['title']}{extra}")
        except Exception as exc:
            rec.update(title=listing_title or url, availability="error", price=None,
                       error=f"{exc.__class__.__name__}: {exc}"[:300], **classify(listing_title or ""))
            errors.append(f"product {url}: {rec['error']}")
        results.append(rec)
        polite_pause(settings)

    # A store "fails" when a category page can't be read, or every product page errors.
    # An empty result is fine: it just means no PS5 consoles are listed right now.
    failed = any(e.startswith("category") for e in errors) or \
        (bool(results) and all(r["availability"] == "error" for r in results))
    return results, errors, failed, log


def main():
    ap = argparse.ArgumentParser(description="Check PS5 stock for the stores assigned to one runner.")
    ap.add_argument("--runner", default=os.getenv("PS5_RUNNER", "github"),
                    help="which stores to check: those with this 'runner:' value in config/stores.yaml")
    ap.add_argument("--headed", action="store_true", help="show the browser window (debugging)")
    args = ap.parse_args()
    runner = args.runner

    cfg = yaml.safe_load((ROOT / "config" / "stores.yaml").read_text(encoding="utf-8"))
    settings = cfg.get("settings", {})
    stores = [s for s in cfg["stores"] if s.get("runner", "github") == runner and s.get("enabled", True)]
    if not stores:
        sys.exit(f"No stores have runner: {runner} in config/stores.yaml")
    store_ids = {s["id"] for s in stores}

    # Each runner owns its own files, so GitHub and the home PC never edit the same file.
    DATA.mkdir(exist_ok=True)
    latest_path, history_path, state_path = (DATA / f"latest-{runner}.json", DATA / f"history-{runner}.json",
                                             DATA / f"state-{runner}.json")
    if latest_path.exists():
        prev = load_json(latest_path, {"products": []})
        history = load_json(history_path, {"events": []})
    else:  # first run with split files: start from the old shared files, if any
        old = load_json(LATEST, {"products": []})
        prev = {"products": [p for p in old.get("products", []) if p["store"] in store_ids]}
        history = {"events": [e for e in load_json(HISTORY, {"events": []})["events"] if e["store"] in store_ids]}
    prev_by_id = {p["id"]: p for p in prev.get("products", [])}
    state = load_json(state_path, {"store_failures": {}, "first_run_done": False})

    products, store_status, events = [], [], []
    with sync_playwright() as pw:
        launch = {"headless": not args.headed, "args": ["--disable-blink-features=AutomationControlled"]}
        channel = os.getenv("PS5_BROWSER_CHANNEL")  # e.g. "chrome" or "msedge" to use the installed browser
        if channel:
            launch["channel"] = channel
        browser = pw.chromium.launch(**launch)
        for store in stores:
            print(f"== {store['name']}")
            until = state.setdefault("cooldown_until", {}).get(store["id"])
            if until and until > now_iso():
                # The store refused us recently: leave it alone until the cooldown ends.
                print(f"  cooling down until {until} after being blocked; keeping the last reading")
                products.extend({**p, "last_attempt_at": now_iso()} for p in prev.get("products", [])
                                if p["store"] == store["id"])
                old_st = next((x for x in prev.get("stores", []) if x["id"] == store["id"]), {})
                store_status.append({**old_st, "id": store["id"], "name": store["name"], "url": store["url"],
                                     "runner": runner, "ok": False, "cooldown_until": until})
                continue
            ctx = browser.new_context(user_agent=UA, locale="sr-RS", viewport={"width": 1366, "height": 900})
            page = ctx.new_page()
            known = [p["url"] for p in prev.get("products", []) if p["store"] == store["id"]]
            results, errors, failed, log = scrape_store(page, Robots(page), store, settings, known)
            ctx.close()
            print("\n".join(log + [f"  ERROR {e}" for e in errors]))

            for r in results:
                old = prev_by_id.get(r["id"], {})
                if r["availability"] == "error":
                    if not old:
                        continue  # never read successfully: nothing to show
                    # Keep the last good reading, with its original checked_at, so the dashboard can tell it's old.
                    products.append({**old, "last_error": r.get("error"), "last_attempt_at": r["checked_at"]})
                    continue
                r["first_seen"] = old.get("first_seen", r["checked_at"])
                r["changed_at"] = r["checked_at"] if old.get("availability") != r["availability"] \
                    else old.get("changed_at", r["checked_at"])
                if r["availability"] == "in_stock":
                    r["last_in_stock"] = r["checked_at"]
                elif old.get("last_in_stock"):
                    r["last_in_stock"] = old["last_in_stock"]
                products.append(r)

            fails = state["store_failures"].get(store["id"], 0) + 1 if failed else 0
            state["store_failures"][store["id"]] = fails
            blocked = any(re.search(r"HTTP (403|429)", e) for e in errors)
            if blocked:
                mins = min(settings.get("cooldown_minutes_max", 60),
                           settings.get("cooldown_minutes_start", 10) * 2 ** (fails - 1))
                state["cooldown_until"][store["id"]] = (dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
                                                        + dt.timedelta(minutes=mins)).isoformat()
                print(f"  blocked: pausing this store for {mins} min")
            else:
                state["cooldown_until"].pop(store["id"], None)
            if fails == settings.get("store_failure_alert_after", 3):
                events.append({"kind": "store_failing",
                               "message": f"{store['name']}: check failed {fails} runs in a row on {runner} "
                                          f"({'; '.join(errors)[:300]}). The site may have changed or blocked the bot."})
            last_ok = now_iso() if not failed else \
                next((s.get("last_ok_at") for s in prev.get("stores", []) if s["id"] == store["id"]), None)
            store_status.append({"id": store["id"], "name": store["name"], "url": store["url"], "runner": runner,
                                 "ok": not failed, "errors": errors, "consecutive_failures": fails,
                                 "products_found": sum(1 for r in results if r["availability"] != "error"),
                                 "checked_at": now_iso(), "last_ok_at": last_ok})
        browser.close()

    # stock transitions -> alerts + history (only for fresh readings)
    ts = now_iso()
    first_run = not state.get("first_run_done")
    for p in products:
        if p.get("last_attempt_at"):
            continue  # carried-over reading, nothing new
        old = prev_by_id.get(p["id"])
        old_av = old.get("availability") if old else None
        old_price = old.get("price") if old else None
        if old_av != p["availability"] or (old_price != p.get("price") and p.get("price") is not None):
            history["events"].append({"ts": ts, "id": p["id"], "store": p["store"], "title": p["title"],
                                      "model": p["model"], "availability": p["availability"],
                                      "prev_availability": old_av, "price": p.get("price"), "prev_price": old_price})
        # Alert when something becomes a deal: comes into stock within budget, or drops below the limit.
        if is_deal(p, settings) and not is_deal(old, settings):
            if not first_run or settings.get("notify_on_first_run"):
                events.append({"kind": "in_stock", "product": p})

    for p in products:  # recomputed every run, so changing the limits in the config applies at once
        p["max_price"] = price_limit(p, settings)
        p["over_limit"] = p["availability"] == "in_stock" and not is_deal(p, settings)

    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=HISTORY_DAYS)).isoformat()
    history["events"] = [e for e in history["events"] if e["ts"] >= cutoff]

    products.sort(key=lambda p: (not is_deal(p, settings), p["availability"] != "in_stock", p["model"], p["store"],
                                 p.get("price") or 1e12))
    save_json(latest_path, {"runner": runner, "updated_at": ts, "stores": store_status, "products": products})
    save_json(history_path, history)
    state["first_run_done"] = True
    state["last_run"] = ts
    save_json(state_path, state)

    for line in notify(events):
        print(line)
    print(f"done ({runner}): {len(products)} products, "
          f"{sum(p['availability'] == 'in_stock' for p in products)} in stock, {len(events)} alert event(s)")


if __name__ == "__main__":
    main()
