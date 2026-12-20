# PS5 Stock · Serbia

Tracks every PlayStation 5 model (Standard/disc, Digital, Pro, and bundles) across Serbian online stores.
It shows the results on a dashboard and sends you an **email (Gmail)** and/or a **Telegram message** when a console comes into stock.

| Part | Where it runs | Cost |
|---|---|---|
| Scraper for ComputerLand, WinWin, Tehnomedia (every 10 min, 24/7) | GitHub Actions | free |
| Scraper for Gigatron, Tehnomanija, Game Centar (every 5 min while the PC is on) | your Windows PC (Task Scheduler) | free |
| Data storage (`data/*.json`, full history in git) | the GitHub repo | free |
| Dashboard (`site/`) | Render static site | free |
| Alerts | Gmail SMTP / Telegram bot | free |

Stores tracked: **Gigatron, Tehnomanija, WinWin, Game Centar, ComputerLand, Tehnomedia**. To add more, see "Adding a store" below.

---

## Setup (about 15 minutes)

### 1. Put the project on GitHub
1. Create a new **public** repository, e.g. `ps5-tracker`. Public is simplest: the dashboard reads the data from it directly. For a private repo, see the end of this file.
2. Upload all the files from this folder, keeping the folder structure, including `.github/workflows/scrape.yml`.
   - Website: **Add file → Upload files** and drag the whole folder in.
   - Or with git: `git init && git add . && git commit -m "init" && git branch -M main && git remote add origin https://github.com/<you>/ps5-tracker.git && git push -u origin main`
3. Go to **Settings → Actions → General → Workflow permissions**, choose **Read and write permissions**, and click Save. This lets the workflow commit the data.

### 2. Alerts by Gmail
Google doesn't accept your normal password from scripts, so you need an **App Password**:
1. Turn on **2-Step Verification** on your Google account if it isn't on already.
2. Open https://myaccount.google.com/apppasswords, create an app password (name it "PS5 tracker"), and copy the 16-character code.
3. In the GitHub repo, go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `GMAIL_USER`: your Gmail address
   - `GMAIL_APP_PASSWORD`: the 16-character app password
   - `ALERT_EMAIL_TO` (optional): who gets the alerts. Separate several addresses with commas, e.g. you and your Serbian friend. If you leave it out, alerts go to `GMAIL_USER`.

Secrets are encrypted by GitHub and never show up in the code or the logs.

### 3. (Optional) Alerts on Telegram: instant phone notifications
1. In Telegram, message **@BotFather**, send `/newbot`, follow the steps, and copy the **bot token**.
2. Send any message to your new bot. Then open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and copy the number at `"chat":{"id": ...}`.
3. Add these GitHub secrets: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

You can use Gmail, Telegram or both. A channel is skipped when its secrets are missing.

### 4. First run
Go to **Actions → Check PS5 stock → Run workflow**. It takes 3–6 minutes. Check the log: every store should show its products. After that it runs every 30 minutes by itself, and the run log shows what it found each time.

The first run doesn't send alerts for things that are already in stock, so you won't get a burst of messages. You can change this with `notify_on_first_run` in `config/stores.yaml`.

### 5. Dashboard on Render
1. In `site/config.js`, replace `YOUR_GITHUB_USER` (and the repo name, if it's different) and commit.
2. On https://render.com, sign in with GitHub and choose **New → Blueprint**. Pick the repo; it reads `render.yaml`.
   Or choose **New → Static Site**, pick the repo, set **Publish directory** to `site`, and set the build command to `echo ok`.
3. Copy your site's address (e.g. `https://ps5-stock-dashboard.onrender.com`) into **Settings → Secrets and variables → Actions → Variables** as `DASHBOARD_URL`, so the alerts include the link.

The dashboard refreshes every 2 minutes. It shows a model × store grid, a product list you can filter and sort, price history, recent changes, and whether each store's check is working.

---

## The PC side (Gigatron, Tehnomanija, Game Centar)
These three stores block GitHub's servers (HTTP 403), so they're checked from your home connection instead.
In `config/stores.yaml`, each store has `runner: github` or `runner: local`. Each side writes its own files
(`data/latest-github.json`, `data/latest-local.json`, …), so the two never conflict, and the dashboard merges them.
When the PC is off, those stores show "Not checked" and their last reading is marked as old.

Setup on Windows:
1. Install Python and Git. In PowerShell:
   `winget install -e --id Python.Python.3.12` and `winget install -e --id Git.Git`, then **close and reopen** PowerShell.
2. Get the repo: `cd $HOME` then `git clone https://github.com/smasher35/ps5-tracker.git` then `cd ps5-tracker`
3. Run `powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1`. It installs everything, opens Notepad so you can fill in
   `.env` (the same Gmail values as the GitHub secrets), does a test run, and schedules a check every 5 minutes (plus up to 1 min random delay).
   The first push opens a GitHub sign-in window once.

Logs: `logs\run-local.log`. To stop: `Unregister-ScheduledTask -TaskName 'PS5 stock tracker'`.
If a store still blocks the PC checks, add `PS5_BROWSER_CHANNEL=msedge` to `.env` to use your installed Edge.

## How it decides "in stock"
For every PS5 console product page it finds, the scraper reads:
1. **The store's visible stock label** (e.g. "Nema na stanju", "Obavesti me kada bude na stanju"). This comes first, because Game Centar and ComputerLand publish *InStock* in their hidden product data even when the page says out of stock.
2. Otherwise, the page's schema.org product data (`InStock` / `OutOfStock` and the price).
3. Otherwise, keywords in the page text.

It only trusts **product pages**, never the stock labels on category pages. Game Centar's category page showed "Na stanju" for consoles whose product pages said "Nema na stanju".

Gigatron and Tehnomedia **remove** sold-out consoles from their sites. Those products show as **"Not listed"** and come back automatically when the store lists them again. The tracker keeps checking every product it has seen before.

An alert goes out when a product changes to *in stock* from any other status. You also get one warning if a store fails 3 runs in a row (site redesign or blocking).

## Adding a store or a product
Edit `config/stores.yaml`:
- **New product link:** add it under that store's `product_urls`. Anything after `?` (tracking codes like `srsltid=…`) is ignored.
- **New store:** copy an existing block and change `category_urls` and `product_link_pattern`. Add a `stock_selector` if the store shows a stock label. The ones already there are good examples: Magento stores use `.product-info-main .stock`.

## Limits worth knowing
- **Bot blocking.** Some stores block automated visitors. Tehnomanija refused plain scripted requests during testing, which is why this uses a real headless Chrome. Stores can also block GitHub's data-center IPs. If that happens, the dashboard's *Store health* box and an alert will tell you. The fix is to run the same script from a home computer or a Raspberry Pi (`pip install -r requirements.txt && python -m playwright install chromium`, then schedule `python scraper/scrape.py` with cron or Task Scheduler and `git push` the `data/` folder), or to register that machine as a GitHub self-hosted runner.
- **Timing.** PC stores are checked every 5 min and GitHub stores every 10 min (GitHub often starts these 5–15 min late). A store that answers 403/429 is paused for 10, 20, 40, then 60 minutes so a temporary block doesn't become a ban. Please don't go lower than this.
- **Being polite.** The tracker checks `robots.txt`, uses only public category and product pages (no search pages), and waits 4–8 seconds between pages. Keep it that way, and read each store's terms of use.
- **Layout changes.** Store redesigns can break detection. The failure alert is there so you notice.
- **Inactive repos.** GitHub turns off scheduled workflows in repos with no activity for 60 days. The data commits normally keep the repo active, but if the schedule ever stops, re-enable it under **Actions**.

## Private repo option
Set `dataBase: "./data/"` in `site/config.js`, change the build command in `render.yaml` to `cp -r data site/data`, and remove the `buildFilter` block. Render will then redeploy every time the data changes. That works, but it uses build minutes.

## Run locally
```bash
pip install -r requirements.txt
python -m playwright install chromium
python scraper/scrape.py          # one check; writes data/
python tests/test_extract.py      # stock-detection tests
python -m http.server 8000        # then open http://localhost:8000/site/ (set dataBase to "/data/")
```
