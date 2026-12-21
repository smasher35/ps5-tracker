"""Send alerts by Gmail and/or Telegram. Each channel is used only if its secrets are set."""
import json
import os
import smtplib
import ssl
import urllib.parse
import urllib.request
from email.message import EmailMessage


def _fmt_price(p):
    return f"{p:,.0f} RSD".replace(",", ".") if isinstance(p, (int, float)) else "cena n/a"


def build_message(events, dashboard_url=""):
    """events: list of dicts {kind, product}. Returns (subject, text, html)."""
    stock = [e for e in events if e["kind"] == "in_stock"]
    other = [e for e in events if e["kind"] != "in_stock"]
    if stock:
        subject = f"🎮 PS5 na stanju: {len(stock)} proizvod(a) – " + ", ".join(
            sorted({e['product']['store_name'] for e in stock}))
    else:
        subject = "PS5 tracker: upozorenje"

    lines, rows = [], []
    for e in stock:
        p = e["product"]
        budget = f" (your limit {_fmt_price(p['max_price'])})" if p.get("max_price") else ""
        lines.append(f"✅ {p['store_name']}: {p['title']} — {_fmt_price(p.get('price'))}{budget}\n{p['url']}")
        rows.append(
            f"<tr><td><b>{p['store_name']}</b></td><td>{p['model']}</td>"
            f"<td><a href=\"{p['url']}\">{p['title']}</a></td><td>{_fmt_price(p.get('price'))}</td></tr>")
    for e in other:
        lines.append(f"⚠️ {e['message']}")
        rows.append(f"<tr><td colspan=4>⚠️ {e['message']}</td></tr>")
    if dashboard_url:
        lines.append(f"Dashboard: {dashboard_url}")

    text = "\n\n".join(lines)
    html = ("<table cellpadding=6 style='border-collapse:collapse;font-family:sans-serif'>"
            + "".join(rows) + "</table>"
            + (f"<p><a href='{dashboard_url}'>Open dashboard</a></p>" if dashboard_url else ""))
    return subject, text, html


def send_gmail(subject, text, html):
    user = os.getenv("GMAIL_USER")
    pwd = os.getenv("GMAIL_APP_PASSWORD")
    to = os.getenv("ALERT_EMAIL_TO") or user
    if not (user and pwd):
        return "gmail: skipped (no secrets)"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    rcpt = [a.strip() for a in to.split(",") if a.strip()]
    ctx = ssl.create_default_context()
    try:  # port 465 (SSL) first...
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=30) as s:
            s.login(user, pwd)
            s.send_message(msg, to_addrs=rcpt)
        return "gmail: sent (465)"
    except smtplib.SMTPAuthenticationError:
        raise  # wrong address/app password: trying another port won't help
    except (smtplib.SMTPException, OSError) as first:
        # ...then 587 (STARTTLS), which antivirus mail shields and some networks leave alone
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as s:
            s.starttls(context=ctx)
            s.login(user, pwd)
            s.send_message(msg, to_addrs=rcpt)
        return f"gmail: sent (587, after 465 failed: {first.__class__.__name__})"


def send_telegram(subject, text):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat = os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return "telegram: skipped (no secrets)"
    data = urllib.parse.urlencode({
        "chat_id": chat, "text": f"{subject}\n\n{text}"[:4000], "disable_web_page_preview": "true"
    }).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=20) as r:
        ok = json.load(r).get("ok")
    return f"telegram: {'sent' if ok else 'failed'}"


def notify(events):
    if not events:
        return []
    subject, text, html = build_message(events, os.getenv("DASHBOARD_URL", ""))
    results = []
    for fn, args in ((send_gmail, (subject, text, html)), (send_telegram, (subject, text))):
        try:
            results.append(fn(*args))
        except Exception as exc:  # one channel failing must not stop the other
            results.append(f"{fn.__name__}: error {exc}")
    return results
