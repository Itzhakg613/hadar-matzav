#!/usr/bin/env python3
"""חדר מצב – posts new severe alerts (and an optional daily digest) to X.

Needs four repository secrets (GitHub → Settings → Secrets and variables → Actions):
  X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET
Without them the script does nothing. Standard library only.

Run:  python scripts/post_x.py            (real posting)
      python scripts/post_x.py --dry-run  (prints what it would post)
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config.json")
ALERTS = os.path.join(ROOT, "site", "data", "alerts.json")
NEW = os.path.join(ROOT, "state", "new_items.json")
POSTED = os.path.join(ROOT, "state", "posted.json")
API = "https://api.x.com/2/tweets"

CAT_HE = {"security": "ביטחון", "antisemitism": "אנטישמיות", "travel": "נסיעות ומל״ל", "diplomatic": "מדיני-משפטי"}
SEV_ICON = {3: "🔴", 2: "🟠", 1: "⚪"}

try:
    from zoneinfo import ZoneInfo
    IL = ZoneInfo("Asia/Jerusalem")
except Exception:  # noqa: BLE001
    IL = timezone(timedelta(hours=2))


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def enc(s):
    return urllib.parse.quote(str(s), safe="~-._")


def oauth_header(method, url, ck, cs, tk, ts):
    params = {
        "oauth_consumer_key": ck,
        "oauth_nonce": secrets.token_hex(16),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())),
        "oauth_token": tk,
        "oauth_version": "1.0",
    }
    base_params = "&".join(f"{enc(k)}={enc(v)}" for k, v in sorted(params.items()))
    base = "&".join([method.upper(), enc(url), enc(base_params)])
    key = f"{enc(cs)}&{enc(ts)}"
    sig = base64.b64encode(hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()
    params["oauth_signature"] = sig
    return "OAuth " + ", ".join(f'{enc(k)}="{enc(v)}"' for k, v in sorted(params.items()))


def post(text, creds):
    body = json.dumps({"text": text}).encode("utf-8")
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "Authorization": oauth_header("POST", API, *creds),
        "Content-Type": "application/json",
        "User-Agent": "HadarMatzavBot/1.0",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def x_len(text):
    # X counts URLs as 23 chars; Hebrew/Latin as 1. Approximate (emoji counted as 2).
    n = 0
    for word in text.split(" "):
        if word.startswith(("http://", "https://")):
            n += 23
        else:
            n += sum(2 if ord(ch) > 0xFFFF else 1 for ch in word)
        n += 1
    return n - 1


def fit(lines, limit=280):
    text = "\n".join(lines)
    while x_len(text) > limit and len(lines[1]) > 20:
        lines[1] = lines[1][: max(20, len(lines[1]) - 10)].rstrip() + "…"
        text = "\n".join(lines)
    return text


def alert_text(it, cfg):
    lines = [
        f"{SEV_ICON.get(it['sev'], '')} {CAT_HE.get(it['cat'], '')} | דיווח",
        it["title"],
        f"מקור: {it['source']}",
    ]
    if cfg["x"].get("include_link"):
        lines.append(it["link"])
    tags = cfg["x"].get("hashtags", "").strip()
    if tags:
        lines.append(tags)
    return fit(lines)


def digest_text(items, cfg):
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    recent = [i for i in items if datetime.fromisoformat(i["published"].replace("Z", "+00:00")) >= since]
    counts = {c: sum(1 for i in recent if i["cat"] == c) for c in CAT_HE}
    severe = sum(1 for i in recent if i["sev"] == 3)
    lines = [
        "🛰️ סיכום 24 שעות – חדר מצב",
        f"ביטחון: {counts['security']} | אנטישמיות: {counts['antisemitism']}",
        f"נסיעות ומל״ל: {counts['travel']} | מדיני-משפטי: {counts['diplomatic']}",
        f"מתוכן חמורות: {severe}",
    ]
    site = cfg.get("site_url", "").strip()
    if site:
        lines.append(f"כל הפרטים: {site}")
    tags = cfg["x"].get("hashtags", "").strip()
    if tags:
        lines.append(tags)
    return "\n".join(lines)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def main():
    dry = "--dry-run" in sys.argv
    cfg = load(CONFIG, {})
    xc = cfg.get("x", {})
    creds = [os.environ.get(k, "").strip() for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")]
    if not xc.get("enabled", True):
        log("X posting disabled in config.json")
        return
    if not all(creds) and not dry:
        log("X secrets not set – skipping X posting")
        return

    data = load(ALERTS, {"items": []})
    by_id = {i["id"]: i for i in data["items"]}
    new = load(NEW, {"first_run": True, "ids": []})
    posted = load(POSTED, {"ids": [], "log": [], "last_digest": ""})
    now = datetime.now(timezone.utc)
    day_ago = now - timedelta(hours=24)
    posted["log"] = [t for t in posted.get("log", []) if t >= day_ago.strftime("%Y-%m-%dT%H:%M:%SZ")]

    queue = []
    if new.get("first_run"):
        log("first run – not posting the backlog")
    else:
        min_sev = int(xc.get("min_severity", 3))
        max_age = now - timedelta(hours=float(xc.get("max_age_hours", 6)))
        for iid in new.get("ids", []):
            it = by_id.get(iid)
            if not it or iid in posted["ids"] or it["sev"] < min_sev:
                continue
            if datetime.fromisoformat(it["published"].replace("Z", "+00:00")) < max_age:
                continue
            queue.append(it)
        queue.sort(key=lambda i: i["published"])

    room = min(int(xc.get("max_posts_per_run", 3)), int(xc.get("max_posts_per_day", 12)) - len(posted["log"]))
    texts = [(it["id"], alert_text(it, cfg)) for it in queue[: max(0, room)]]

    if xc.get("daily_digest"):
        il_now = now.astimezone(IL)
        today = il_now.strftime("%Y-%m-%d")
        if il_now.hour >= int(xc.get("daily_digest_hour_israel", 20)) and posted.get("last_digest") != today:
            texts.append(("digest:" + today, digest_text(data["items"], cfg)))

    for key, text in texts:
        if dry:
            print("----\n" + text + f"\n[{x_len(text)} chars]")
            continue
        try:
            res = post(text, creds)
            log("posted", key, res.get("data", {}).get("id"))
        except urllib.error.HTTPError as e:
            log("X error", e.code, e.read().decode("utf-8", "replace")[:500])
            if e.code in (401, 402, 403, 429):
                break
            continue
        except Exception as e:  # noqa: BLE001
            log("X error", e)
            continue
        if key.startswith("digest:"):
            posted["last_digest"] = key.split(":", 1)[1]
        else:
            posted["ids"].append(key)
        posted["log"].append(now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        time.sleep(3)

    if not dry:
        posted["ids"] = posted["ids"][-2000:]
        os.makedirs(os.path.dirname(POSTED), exist_ok=True)
        with open(POSTED, "w", encoding="utf-8") as f:
            json.dump(posted, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
