"""Simulate runs of both runners with the network stubbed out: bootstrap, no change, restock, blocking."""
import json, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import scrape  # noqa: E402

tmp = Path(tempfile.mkdtemp())
scrape.DATA, scrape.LATEST, scrape.HISTORY = tmp, tmp / "latest.json", tmp / "history.json"
sent = []
scrape.notify = lambda events: (sent.append(events) if events else None) or []
scrape.polite_pause = lambda s: None

stock = {"gigatron": "out_of_stock", "computerland": "in_stock"}
blocked = set()
price = {}
URLS = {"gigatron": ("https://gigatron.rs/proizvod/playstation-ps5-pro-2tb", "Sony PlayStation 5 PRO / PS5 2TB"),
        "computerland": ("https://www.computerland.rs/product/x/1/", "PlayStation PS5 Slim 1TB + Spider-Man")}

calls = []
def fake_store(page, robots, store, settings, known):
    sid = store["id"]
    calls.append(sid)
    if sid not in URLS:
        return [], [], False, []
    url, title = URLS[sid]
    rec = {"id": scrape.pid(sid, url), "store": sid, "store_name": store["name"], "url": url,
           "checked_at": scrape.now_iso(), "title": title, "price": price.get(sid, 118999.0), "currency": "RSD"}
    if sid in blocked:
        rec.update(availability="error", error="HTTP 403", **scrape.classify(title))
        return [rec], [f"category {url} -> HTTP 403"], True, []
    rec.update(availability=stock[sid], source="label", **scrape.classify(title))
    return [rec], [], False, []
scrape.scrape_store = fake_store

class FakePW:
    def __enter__(self): return self
    def __exit__(self, *a): pass
    class chromium:
        @staticmethod
        def launch(**k):
            class B:
                def new_context(self, **k):
                    class C:
                        def new_page(self): return None
                        def close(self): pass
                    return C()
                def close(self): pass
            return B()
scrape.sync_playwright = lambda: FakePW()

def run(runner):
    sys.argv = ["scrape.py", "--runner", runner]
    scrape.main()

for r in ("github", "local"): run(r)
assert sent == [], ("first run must not alert", sent)
for r in ("github", "local"): run(r)
assert sent == [], ("no change must not alert", sent)
stock["gigatron"] = "in_stock"; run("local")
assert len(sent) == 1 and [e["kind"] for e in sent[0]] == ["in_stock"], sent
blocked.add("gigatron")
run("local")                                   # 1st block -> 10 min pause
st = json.loads((tmp / "state-local.json").read_text())
assert "gigatron" in st["cooldown_until"], st
calls.clear(); run("local")
assert "gigatron" not in calls, calls   # paused store is skipped
for _ in range(2):                             # pretend the pause has expired, then fail again
    st = json.loads((tmp / "state-local.json").read_text()); st["cooldown_until"] = {}
    (tmp / "state-local.json").write_text(json.dumps(st)); run("local")
st = json.loads((tmp / "state-local.json").read_text())
assert st["store_failures"]["gigatron"] == 3
blocked.clear()
st["cooldown_until"] = {}; (tmp / "state-local.json").write_text(json.dumps(st)); run("local")
st = json.loads((tmp / "state-local.json").read_text())
assert st["store_failures"]["gigatron"] == 0 and not st["cooldown_until"], st   # recovers
blocked.add("gigatron"); st["cooldown_until"] = {}; (tmp / "state-local.json").write_text(json.dumps(st)); run("local")
kinds = [e["kind"] for b in sent for e in b]
assert kinds == ["in_stock", "store_failing"], kinds
print("backoff: paused store skipped, failure alert after 3 real attempts, recovery resets the counter")

loc = json.loads((tmp / "latest-local.json").read_text())
gh = json.loads((tmp / "latest-github.json").read_text())
p = [x for x in loc["products"] if x["store"] == "gigatron"][0]
assert p.get("last_attempt_at") and p["checked_at"] <= p["last_attempt_at"], p  # old reading kept, marked
assert {s["id"] for s in gh["stores"]} == {"winwin", "computerland", "tehnomedia", "pcpractic"}
assert {s["id"] for s in loc["stores"]} == {"gigatron"}
hist = json.loads((tmp / "history-local.json").read_text())["events"]
print("alerts:", kinds)
print("github stores:", [s["id"] for s in gh["stores"]], "| local stores:", [s["id"] for s in loc["stores"]])
print("blocked product kept as:", p["availability"], "checked", p["checked_at"], "last attempt", p["last_attempt_at"])
print("local history:", [(e["prev_availability"], e["availability"]) for e in hist])
# price limits: ComputerLand bundle (Standard + bundle_extra = 130.000 limit)
sent.clear()
price["computerland"] = 158999.0; run("github")          # in stock but over budget
gh = json.loads((tmp / "latest-github.json").read_text())
cl = [x for x in gh["products"] if x["store"] == "computerland"][0]
assert cl["over_limit"] and cl["max_price"] == 130000, cl
run("github"); assert sent == [], ("over budget must not alert", sent)
price["computerland"] = 124999.0; run("github")          # price drops below the limit -> alert
assert len(sent) == 1 and sent[0][0]["product"]["store"] == "computerland", sent
gh = json.loads((tmp / "latest-github.json").read_text())
assert not [x for x in gh["products"] if x["store"] == "computerland"][0]["over_limit"]
print("price limits: no alert while over budget, alert when the price drops under the limit")
shutil.rmtree(tmp)
print("PIPELINE OK")
