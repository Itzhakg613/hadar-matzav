#!/usr/bin/env python3
"""חדר מצב – collects public news feeds, sorts them by domain and severity,
and writes site/data/alerts.json. Standard library only (runs on GitHub Actions).

Run:  python scripts/fetch.py
"""
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config.json")
OUT = os.path.join(ROOT, "site", "data", "alerts.json")
NEW = os.path.join(ROOT, "state", "new_items.json")

CATS = ["security", "antisemitism", "travel", "diplomatic"]

# ---------- keyword lists (lower-case; Hebrew matched as substrings) ----------
KW = {
    "security": {
        "en": ["iran", "iranian", "hezbollah", "hamas", "gaza", "idf", "houthi", "houthis",
               "west bank", "judea", "samaria", "terror", "terrorist", "missile", "rocket",
               "drone", "shin bet", "islamic jihad", "irgc", "sirens", "home front command",
               "infiltration", "espionage", "spying for iran", "lebanon", "syria"],
        "he": ["איראן", "חיזבאללה", "חמאס", "עזה", "צה\"ל", "צה״ל", "חות'", "חות׳", "יהודה ושומרון",
               "יו\"ש", "שומרון", "בנימין", "מחבל", "פיגוע", "טיל", "רקט", "כטב\"ם", "כטב״ם", "רחפן",
               "שב\"כ", "שב״כ", "ג'יהאד", "אזעק", "פיקוד העורף", "חדירה", "ריגול", "לבנון", "סוריה",
               "דולב"],
    },
    "antisemitism": {
        "en": ["antisemit", "anti-semit", "synagogue", "jewish community", "jewish school",
               "jewish student", "jewish man", "jewish woman", "jews", "chabad", "kosher",
               "swastika", "hate crime", "rabbi", "jewish-owned", "yeshiva", "holocaust denial"],
        "fr": ["antisémit", "antisemit", "synagogue", "juif", "juive", "croix gammée"],
        "de": ["antisemit", "synagoge", "jüdisch", "juden", "hakenkreuz"],
        "es": ["antisemit", "sinagoga", "judío", "judía", "judíos", "esvástica"],
        "ru": ["антисемит", "синагог", "еврей", "евреев", "свастик"],
        "he": ["אנטישמ", "בית כנסת", "בית הכנסת", "בתי כנסת", "קהילה היהודית", "קהילה יהודית",
               "יהודים בחו\"ל", "צלב קרס", "חב\"ד", "רב הקהילה", "פשע שנאה"],
    },
    "travel": {
        "en": ["travel warning", "travel advisory", "national security council", "israelis abroad",
               "reconsider travel", "do not travel", "exercise increased caution",
               "ben gurion airport", "flights cancelled", "flights canceled", "airlines suspend",
               "el al", "israeli tourists"],
        "he": ["אזהרת מסע", "אזהרות מסע", "המל\"ל", "המל״ל", "המטה לביטחון לאומי", "ישראלים בחו\"ל",
               "ישראלים בחו״ל", "נתב\"ג", "נתב״ג", "ביטול טיסות", "טיסות בוטלו", "תיירים ישראלים"],
    },
    "diplomatic": {
        "en": ["icc", "icj", "international criminal court", "international court of justice",
               "the hague", "arrest warrant", "security council", "general assembly", "un resolution",
               "sanction", "embargo", "boycott", "bds", "recognize palestinian", "recognise palestinian",
               "recognition of a palestinian", "association agreement", "genocide case"],
        "he": ["בהאג", "להאג", "בית הדין הבינלאומי", "צו מעצר", "מועצת הביטחון", "העצרת הכללית", "החלטת האו\"ם",
               "סנקציות", "סנקציה", "אמברגו", "חרם", "הכרה במדינה פלסטינית", "הסכם השותפות"],
    },
}

SEV3 = {
    "en": ["killed", "dead", "deaths", "murdered", "terror attack", "terrorist attack", "stabbing",
           "shooting attack", "ramming", "missile", "rockets", "rocket fire", "sirens", "explosion",
           "bombing", "bomb", "hostage", "kidnap", "level 4", "mass casualty", "wounded", "injured",
           "firebomb", "molotov"],
    "fr": ["tué", "morts", "attentat", "poignard", "blessé", "incendie criminel", "explosion"],
    "de": ["getötet", "tote", "anschlag", "verletzt", "brandanschlag", "messerangriff", "explosion"],
    "es": ["muerto", "muertos", "atentado", "herido", "apuñal", "explosión", "incendio provocado"],
    "ru": ["убит", "погиб", "теракт", "ранен", "поджог", "взрыв"],
    "he": ["נהרג", "נרצח", "הרוג", "פיגוע", "פצוע", "נפצע", "טילים", "שיגור", "רקטות", "אזעק",
           "יירוט", "פיצוץ", "מטען", "חטוף", "חטיפ", "רמה 4", "בקבוק תבערה", "דקירה", "דריסה", "ירי לעבר"],
}
SEV2 = {
    "en": ["threat", "threaten", "arrest", "plot", "thwart", "foil", "vandal", "arson", "graffiti",
           "swastika", "assault", "attacked", "drone", "uav", "warning", "spy", "espionage",
           "infiltrat", "riot", "sanction", "embargo", "warrant", "evacuat", "suspicious"],
    "fr": ["menace", "agression", "tag", "vandal", "interpell", "arrêt", "alerte"],
    "de": ["drohung", "angriff", "attackiert", "festgenommen", "schmiererei", "beschädigt"],
    "es": ["amenaza", "agresión", "ataque", "detenido", "pintada", "vandal"],
    "ru": ["угроз", "нападени", "задержан", "вандал"],
    "he": ["איום", "מאיים", "סוכל", "סיכול", "נעצר", "מעצר", "הצתה", "ריסוס", "צלב קרס", "תקיפה",
           "הותקף", "כטב\"ם", "כטב״ם", "רחפן", "אזהרה", "ריגול", "חדירה", "חשד", "פינוי", "חפץ חשוד"],
}
# Israeli offensive operations are news, but not a danger *to* Israel: cap at moderate.
OFFENSIVE = ["idf kills", "idf strikes", "israel kills", "israeli strike", "israeli airstrike",
             "idf eliminat", "israel eliminat", "חוסל", "חיסל", "צה\"ל תקף", "צה״ל תקף", "תקיפת צה",
             "חיל האוויר תקף"]

UA = "Mozilla/5.0 (compatible; HadarMatzavBot/1.0; +https://github.com)"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def has(text, words):
    for w in words:
        if w.isascii() and len(w) <= 4 and w.isalpha():
            if re.search(r"\b" + re.escape(w) + r"s?\b", text):
                return True
        elif w in text:
            return True
    return False


def count(text, words):
    n = 0
    for w in words:
        if w.isascii() and len(w) <= 4 and w.isalpha():
            if re.search(r"\b" + re.escape(w) + r"s?\b", text):
                n += 1
        elif w in text:
            n += 1
    return n


def all_words(table):
    out = []
    for v in table.values():
        out.extend(v)
    return out


def classify(title, summary, hint=None):
    text = (title + " " + summary).lower()
    t = title.lower()
    scores = {}
    for c in CATS:
        words = all_words(KW[c])
        scores[c] = count(t, words) * 2 + count(text, words)
    if hint in scores:
        scores[hint] += 3
    best = max(CATS, key=lambda c: (scores[c], -CATS.index(c)))
    # antisemitism / travel / diplomatic are more specific than general security news
    for c in ("antisemitism", "travel", "diplomatic"):
        if scores[c] >= 2 and scores[c] >= scores["security"] - 1:
            best = c
            break
    if scores[best] == 0:
        return None, 0
    if has(text, all_words(SEV3)):
        sev = 3
    elif has(text, all_words(SEV2)):
        sev = 2
    else:
        sev = 1
    if sev == 3 and has(text, OFFENSIVE):
        sev = 2
    return best, sev


def strip_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def norm_title(t):
    t = re.sub(r"\s+[-–|]\s+[^-–|]{2,40}$", "", t)  # drop " - Source" suffix
    t = re.sub(r"[^\w\s]", "", t.lower())
    return re.sub(r"\s+", " ", t).strip()


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = email.utils.parsedate_to_datetime(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except Exception:
        return None


def local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def child_text(el, name):
    for c in el:
        if local(c.tag) == name:
            return (c.text or "").strip()
    return ""


def parse_feed(data):
    """Returns list of dicts: title, link, published, summary, source."""
    root = ET.fromstring(data)
    items = []
    for el in root.iter():
        tag = local(el.tag)
        if tag == "item":
            src = ""
            for c in el:
                if local(c.tag) == "source":
                    src = (c.text or "").strip()
            items.append({
                "title": strip_html(child_text(el, "title")),
                "link": child_text(el, "link"),
                "published": child_text(el, "pubDate") or child_text(el, "date"),
                "summary": strip_html(child_text(el, "description")),
                "source": src,
            })
        elif tag == "entry":
            link = ""
            for c in el:
                if local(c.tag) == "link":
                    if c.get("rel", "alternate") == "alternate" and c.get("href"):
                        link = c.get("href")
                        break
            items.append({
                "title": strip_html(child_text(el, "title")),
                "link": link,
                "published": child_text(el, "published") or child_text(el, "updated"),
                "summary": strip_html(child_text(el, "summary") or child_text(el, "content")),
                "source": "",
            })
    return items


def fetch(url):
    last = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2)
    raise last


def make_id(link, title):
    key = (link or "") + "|" + norm_title(title)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:14]


def main():
    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=cfg.get("keep_days", 14))

    first_run = not os.path.exists(OUT)
    old = {"items": []}
    if not first_run:
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)
    items = {it["id"]: it for it in old.get("items", [])}
    seen_titles = {norm_title(it["title"]) for it in items.values()}

    new_ids = []
    ok_feeds = 0
    for feed in cfg["feeds"]:
        try:
            raw = fetch(feed["url"])
            entries = parse_feed(raw)
            ok_feeds += 1
        except Exception as e:  # noqa: BLE001
            log(f"[feed failed] {feed['name']}: {e}")
            continue
        added = 0
        for e in entries:
            title = e["title"]
            if not title or len(title) < 12:
                continue
            nt = norm_title(title)
            if nt in seen_titles:
                continue
            pub = parse_date(e["published"]) or now
            if pub < cutoff or pub > now + timedelta(hours=2):
                continue
            req = feed.get("require")
            if req and not has((title + " " + e["summary"]).lower(), req):
                continue
            is_google = "news.google.com" in feed["url"]
            summary = "" if is_google else e["summary"][:400]
            cat, sev = classify(title, summary, feed.get("cat"))
            if not cat:
                continue
            source = e["source"] or feed["name"]
            if is_google:
                title = re.sub(r"\s+-\s+[^-]{2,60}$", "", title)
            link = e["link"]
            if not link.startswith(("https://", "http://")):
                continue
            iid = make_id(link, title)
            if iid in items:
                continue
            items[iid] = {
                "id": iid,
                "title": title[:300],
                "summary": summary[:260],
                "link": link,
                "source": source[:60],
                "published": pub.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "found": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "cat": cat,
                "sev": sev,
                "lang": feed.get("lang", ""),
            }
            seen_titles.add(nt)
            new_ids.append(iid)
            added += 1
        log(f"[feed ok] {feed['name']}: {len(entries)} entries, {added} new")

    keep = [it for it in items.values() if parse_date(it["published"]) and parse_date(it["published"]) >= cutoff]
    keep.sort(key=lambda it: it["published"], reverse=True)
    keep = keep[: cfg.get("max_items", 600)]
    kept_ids = {it["id"] for it in keep}

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({
            "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "feeds_ok": ok_feeds,
            "feeds_total": len(cfg["feeds"]),
            "count": len(keep),
            "items": keep,
        }, f, ensure_ascii=False, indent=0)

    os.makedirs(os.path.dirname(NEW), exist_ok=True)
    with open(NEW, "w", encoding="utf-8") as f:
        json.dump({"first_run": first_run, "ids": [i for i in new_ids if i in kept_ids]}, f)

    log(f"done: {ok_feeds}/{len(cfg['feeds'])} feeds ok, {len(new_ids)} new, {len(keep)} kept, first_run={first_run}")
    if ok_feeds == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
