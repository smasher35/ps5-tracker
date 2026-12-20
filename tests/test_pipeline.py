"""Simulate three runs (bootstrap, no change, restock) with the network part stubbed out."""
import json, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import scrape  # noqa: E402

tmp = Path(tempfile.mkdtemp())
scrape.DATA, scrape.LATEST, scrape.HISTORY, scrape.STATE = tmp, tmp/"latest.json", tmp/"history.json", tmp/"state.json"
sent = []
scrape.notify = lambda events: (sent.append(events) if events else None) or ["stub"]
scrape.polite_pause = lambda s: None

stock = {"gamecentar": "out_of_stock"}
def fake_store(page, robots, store, settings, known):
    if store["id"] == "winwin":
        return [], ["category https://www.winwin.rs/... -> HTTP 403"], True, []
    if store["id"] != "gamecentar":
        return [], [], False, []
    url = "https://www.gamecentar.rs/konzola-sony-playstation-5-pro-2tb-ps5.html"
    rec = {"id": scrape.pid("gamecentar", url), "store": "gamecentar", "store_name": "Game Centar", "url": url,
           "checked_at": scrape.now_iso(), "title": "Konzola Sony PlayStation 5 PRO / PS5 2TB",
           "availability": stock["gamecentar"], "price": 118999.0, "currency": "RSD", "source": "label"}
    rec.update(scrape.classify(rec["title"]))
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

scrape.main(); assert sent == [], ("first", sent)
scrape.main(); assert sent == [], "no alert without change"
stock["gamecentar"] = "in_stock"; scrape.main()
assert len(sent) == 1 and "in_stock" in [e["kind"] for e in sent[0]], sent
scrape.main()  # 4th run: winwin has now failed 4 times -> alert fired exactly once (on 3rd)
kinds = [e["kind"] for batch in sent for e in batch]
assert kinds.count("store_failing") == 1, kinds
latest = json.loads((tmp/"latest.json").read_text())
hist = json.loads((tmp/"history.json").read_text())
print("alerts:", kinds)
print("latest product:", latest["products"][0]["availability"], latest["products"][0]["model"], latest["products"][0]["changed_at"])
print("history events:", [(e["prev_availability"], e["availability"]) for e in hist["events"]])
print("store status:", [(s["id"], s["ok"], s["consecutive_failures"]) for s in latest["stores"]])
shutil.rmtree(tmp)
print("PIPELINE OK")
