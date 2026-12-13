#!/usr/bin/env python3
"""חדר מצב – collects public news feeds, sorts them by domain and severity,
and writes site/data/alerts.json. Standard library only (runs on GitHub Actions).

Run:  python scripts/fetch.py
"""
import email.utils
import hashlib
import html
import json
import math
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
STORE = os.path.join(ROOT, "state", "items.jsonl")
HIST = os.path.join(ROOT, "site", "data", "history.json")
ARCH = os.path.join(ROOT, "site", "data", "archive.json")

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
        "ar": ["إسرائيل", "الاحتلال", "الإسرائيلي", "جيش الاحتلال", "غزة", "حزب الله", "حماس", "الحوثي", "إيران",
               "صاروخ", "صواريخ", "مسيرة", "عملية", "مستوطن", "الضفة", "القسام", "سرايا القدس", "الحرس الثوري"],
        "fa": ["اسرائیل", "اسراییل", "صهیونیست", "حزب‌الله", "حزب الله", "حماس", "حوثی", "غزه", "موشک", "پهپاد",
               "سپاه", "حمله", "تل‌آویو", "تل آویو"],
        "intl": ["irán", "irã", "hezbolá", "hamás", "terroris", "misil", "míssil", "cohete", "foguete",
                 "иран", "хезболл", "хамас", "газ", "террор", "ракет", "дрон", "хусит", "цахал", "армия обороны"],
    },
    "antisemitism": {
        "en": ["antisemit", "anti-semit", "synagogue", "jewish community", "jewish school",
               "jewish student", "jewish man", "jewish woman", "jews", "chabad", "kosher",
               "swastika", "hate crime", "rabbi", "jewish-owned", "yeshiva", "holocaust denial"],
        "fr": ["antisémit", "antisemit", "synagogue", "juif", "juive", "croix gammée"],
        "de": ["antisemit", "synagoge", "jüdisch", "juden", "hakenkreuz"],
        "es": ["antisemit", "sinagoga", "judío", "judía", "judíos", "esvástica"],
        "ru": ["антисемит", "синагог", "еврей", "евреев", "свастик"],
        "pt": ["antissemit", "sinagoga", "judeu", "judia", "judeus", "suástica"],
        "ar": ["معاداة السامية", "كنيس", "اليهود", "يهودي", "يهودية"],
        "fa": ["یهودستیزی", "کنیسه", "یهودیان", "یهودی"],
        "he": ["אנטישמ", "בית כנסת", "בית הכנסת", "בתי כנסת", "קהילה היהודית", "קהילה יהודית",
               "יהודים בחו\"ל", "צלב קרס", "חב\"ד", "רב הקהילה", "פשע שנאה"],
    },
    "travel": {
        "en": ["travel warning", "travel advisory", "national security council", "israelis abroad",
               "reconsider travel", "do not travel", "exercise increased caution",
               "flights", "airline", "airlines", "flydubai", "wizz air", "ryanair", "returns to israel",
               "resume flights", "resumes flights", "airport",
               "ben gurion airport", "flights cancelled", "flights canceled", "airlines suspend",
               "el al", "israeli tourists"],
        "he": ["אזהרת מסע", "אזהרות מסע", "המל\"ל", "המל״ל", "המטה לביטחון לאומי", "ישראלים בחו\"ל",
               "ישראלים בחו״ל", "נתב\"ג", "נתב״ג", "ביטול טיסות", "טיסות בוטלו", "תיירים ישראלים",
               "טיסות", "חברת התעופה", "חברות התעופה", "חברות תעופה", "נמל התעופה"],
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
    "es": ["muerto", "muertos", "atentado", "herido", "apuñal", "explosión", "incendio provocado", "cohetes", "misiles"],
    "ru": ["убит", "погиб", "теракт", "ранен", "поджог", "взрыв", "обстрел"],
    "ar": ["قتلى", "قتيل", "مقتل", "جرحى", "إصابة", "إصابات", "عملية طعن", "عملية دهس", "إطلاق نار", "انفجار", "عبوة",
           "صواريخ", "صاروخ", "صفارات الإنذار", "رشقة", "عملية فدائية"],
    "fa": ["کشته", "زخمی", "انفجار", "حمله موشکی", "شلیک موشک", "تیراندازی"],
    "pt": ["morto", "mortos", "atentado", "ferido", "esfaque", "explosão", "incêndio criminoso", "foguetes", "mísseis"],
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
    "ar": ["اعتداء", "هجوم", "تهديد", "يهدد", "تتوعد", "يتوعد", "اعتقال", "مسيرة", "طائرة مسيرة", "اقتحام", "إحراق", "إنذار"],
    "fa": ["تهدید", "هشدار", "بازداشت", "پهپاد", "انتقام", "حمله", "موشک"],
    "pt": ["ameaça", "agressão", "ataque", "preso", "pichação", "pichad", "suástica", "vandal"],
    "he": ["איום", "מאיים", "סוכל", "סיכול", "נעצר", "מעצר", "הצתה", "ריסוס", "צלב קרס", "תקיפה",
           "הותקף", "כטב\"ם", "כטב״ם", "רחפן", "אזהרה", "ריגול", "חדירה", "חשד", "פינוי", "חפץ חשוד"],
}
# Israeli offensive operations are news, but not a danger *to* Israel: cap at moderate.
OFFENSIVE = ["غارة", "غارات", "قصف إسرائيلي", "الاحتلال يقصف", "استشهاد", "شهداء", "اغتيال", "حمله اسرائیل", "حمله اسراییل",
             "idf kills", "idf strikes", "israel kills", "israeli strike", "israeli airstrike",
             "idf eliminat", "israel eliminat", "חוסל", "חיסל", "צה\"ל תקף", "צה״ל תקף", "תקיפת צה",
             "חיל האוויר תקף"]

# Binyamin / Judea & Samaria – the local tab
LOCAL = ["בנימין", "שומרון", "יהודה ושומרון", "יו\"ש", "יו״ש", "דולב", "טלמון", "נחליאל", "חרשה",
         "בית אל", "עופרה", "שילה", "כוכב יעקב", "חלמיש", "נווה צוף", "פסגות", "כוכב השחר", "מעלה לבונה",
         "גבעת אסף", "מודיעין עילית", "כביש 443", "כביש 60", "כביש 465", "רמאללה", "אל-בירה",
         "שכם", "ג'נין", "ג׳נין", "טול כרם", "טולכרם", "קלקיליה", "חברון", "גוש עציון", "קדומים",
         "יצהר", "איתמר", "אלון מורה", "בקעת הירדן", "מערב השומרון", "בית לחם", "יידוי אבנים", "מתנחל",
         "binyamin", "benjamin region", "samaria", "judea", "west bank", "ramallah", "nablus", "jenin",
         "tulkarem", "tulkarm", "qalqilya", "hebron", "gush etzion", "beit el", "shiloh", "dolev",
         "kedumim", "yitzhar", "itamar", "jordan valley", "route 443", "route 60", "settler", "settlement",
         "cisjordanie", "judée", "samarie", "westjordanland",
         "رام الله", "البيرة", "نابلس", "جنين", "طولكرم", "قلقيلية", "الخليل", "بيت لحم", "الضفة الغربية", "سلفيت",
         "دير بزيع", "عين عريك", "بيتين", "كفر نعمة", "دوليف"]

COUNTRIES = {
    "ארה״ב": ["eua", "united states", "u.s.", "usa", "america", "new york", "brooklyn", "manhattan", "los angeles",
              "chicago", "florida", "california", "washington", "ארה\"ב", "ארה״ב", "ארצות הברית", "ניו יורק",
              "ברוקלין", "états-unis", "сша", "нью-йорк", "estados unidos", "nueva york"],
    "צרפת": ["frança", "france", "french", "paris", "marseille", "lyon", "צרפת", "פריז", "francia", "франци", "париж", "frankreich"],
    "בריטניה": ["inglaterra", "britain", "british", "uk", "london", "manchester", "england", "scotland", "בריטניה", "לונדון",
                "royaume-uni", "londres", "британ", "лондон", "großbritannien", "reino unido"],
    "גרמניה": ["alemanha", "germany", "german", "berlin", "munich", "hamburg", "frankfurt", "גרמניה", "ברלין", "allemagne",
               "deutschland", "münchen", "германи", "alemania"],
    "קנדה": ["canadá", "canada", "canadian", "toronto", "montreal", "montréal", "vancouver", "קנדה", "טורונטו", "מונטריאול", "канад"],
    "אוסטרליה": ["austrália", "australia", "australian", "sydney", "melbourne", "אוסטרליה", "סידני", "מלבורן", "австрали", "australie"],
    "רוסיה": ["rússia", "rusia", "russia", "moscow", "רוסיה", "מוסקבה", "росси", "москв", "russie"],
    "ארגנטינה": ["argentina", "buenos aires", "ארגנטינה", "argentine"],
    "הולנד": ["holanda", "netherlands", "dutch", "amsterdam", "הולנד", "אמסטרדם", "pays-bas", "niederlande", "нидерланд"],
    "בלגיה": ["bélgica", "belgium", "brussels", "antwerp", "בלגיה", "בריסל", "אנטוורפן", "belgique", "bruxelles", "anvers"],
    "איטליה": ["itália", "italy", "italian", "rome", "milan", "איטליה", "רומא", "italie", "italia", "итали"],
    "ספרד": ["espanha", "spain", "madrid", "barcelona", "ספרד", "espagne", "españa", "испани"],
    "שווייץ": ["suíça", "suiza", "switzerland", "swiss", "zurich", "geneva", "שווייץ", "suisse", "schweiz", "zürich"],
    "אוסטריה": ["áustria", "austria", "vienna", "אוסטריה", "וינה", "autriche", "österreich", "wien"],
    "פולין": ["polônia", "polonia", "poland", "warsaw", "פולין", "pologne", "polen", "польш"],
    "אוקראינה": ["ucrânia", "ucrania", "ukraine", "kyiv", "kiev", "אוקראינה", "украин"],
    "טורקיה": ["turquia", "turquía", "turkey", "türkiye", "istanbul", "טורקיה", "איסטנבול", "turquie", "турци"],
    "ברזיל": ["brazil", "são paulo", "ברזיל", "brésil", "brasil"],
    "מקסיקו": ["mexico", "méxico", "מקסיקו", "mexique"],
    "שוודיה": ["suécia", "suecia", "sweden", "stockholm", "malmö", "malmo", "שוודיה", "suède", "schweden"],
    "דנמרק": ["denmark", "copenhagen", "דנמרק", "danemark"],
    "יוון": ["grécia", "grecia", "greece", "athens", "יוון", "grèce"],
    "דרום אפריקה": ["south africa", "johannesburg", "cape town", "דרום אפריקה"],
}

ACTORS = {
    "איראן": ["iran", "iranian", "irgc", "tehran", "איראן", "איראני", "טהרן", "משמרות המהפכה", "иран", "irán", "teheran",
              "إيران", "الإيراني", "طهران", "الحرس الثوري", "ایران", "سپاه", "تهران"],
    "חיזבאללה": ["hezbollah", "hizbollah", "hizballah", "חיזבאללה", "хезболл", "hisbollah", "حزب الله", "حزب‌الله"],
    "חמאס": ["hamas", "חמאס", "хамас", "حماس", "القسام"],
    "החות׳ים": ["houthi", "houthis", "yemen", "חות'", "חות׳", "תימן", "хуси", "йемен", "huthi", "huthis", "الحوثي", "الحوثيين", "اليمن", "حوثی", "یمن"],
    "דאעש": ["isis", "islamic state", "daesh", "דאעש", "état islamique", "игил", "estado islámico", "داعش"],
}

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


HEB = "\u0590-\u05FF"


def has_place(text, words):
    """Like has(), but Hebrew names must be whole words (one prefix letter and a plural suffix allowed),
    so that e.g. שילה does not match inside הבשילה."""
    for w in words:
        if re.search(f"[{HEB}]", w):
            if re.search(f"(?<![{HEB}])[ובלהמשכ]?" + re.escape(w) + f"(?:ים|ות|ית|י)?(?![{HEB}])", text):
                return True
        elif has(text, [w]):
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


def tag_item(it):
    """Adds local / country / actors tags (recomputed every run, so keyword edits apply to old items too)."""
    text = (it["title"] + " " + it.get("summary", "")).lower()
    it["local"] = has_place(text, LOCAL)
    it["country"] = ""
    if it["cat"] in ("antisemitism", "travel"):
        best, best_n = "", 0
        for name, words in COUNTRIES.items():
            n = count(text, words)
            if n > best_n:
                best, best_n = name, n
        it["country"] = best
    it["actors"] = [a for a, words in ACTORS.items() if has(text, words)]


HE_PREFIX = "הובלמשכ"
STOP = {"the", "and", "for", "with", "from", "after", "over", "into", "that", "this", "says", "said", "amid",
        "les", "des", "une", "dans", "pour", "par", "sur", "avec", "der", "die", "das", "und", "mit", "von",
        "los", "las", "del", "con", "por", "para", "что", "это", "как",
        "של", "על", "את", "עם", "לא", "כי", "גם", "אחרי", "בין", "היום"}


def tokens(title):
    out = set()
    for w in re.findall(r"\w+", title.lower()):
        if len(w) < 3 or w in STOP or w.isdigit():
            continue
        if w[0] in HE_PREFIX and len(w) > 3 and "֐" <= w[0] <= "׿":
            w = w[1:]
        out.add(w)
    return out


def group_items(items):
    """Groups reports of the same event (similar titles within 36 hours) and sets it['grp']."""
    items = sorted(items, key=lambda i: i["published"])
    toks = [tokens(i["title"]) for i in items]
    times = [parse_date(i["published"]) for i in items]
    parent = list(range(len(items)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a in range(len(items)):
        if len(toks[a]) < 3:
            continue
        for b in range(a + 1, len(items)):
            if times[b] - times[a] > timedelta(hours=36):
                break
            if len(toks[b]) < 3:
                continue
            inter = len(toks[a] & toks[b])
            if inter < 3:
                continue
            if inter / len(toks[a] | toks[b]) >= 0.42:
                parent[find(b)] = find(a)

    groups = {}
    for i, it in enumerate(items):
        groups.setdefault(find(i), []).append(it)
    for members in groups.values():
        # head: most severe, then Hebrew, then earliest
        head = sorted(members, key=lambda m: (-m["sev"], bool(m.get("bias")), m.get("lang") != "he", m["published"]))[0]
        sev = max(m["sev"] for m in members)
        for m in members:
            m["grp"] = head["id"]
            m["n"] = len({x["source"] for x in members})
            m["gsev"] = sev


IL_OFFSET = timedelta(hours=2)


def il_day(iso):
    return (parse_date(iso) + IL_OFFSET).strftime("%Y-%m-%d")


# ---------- threat index (fixed formula, so a value means the same thing on any day) ----------
# points per event (duplicate reports merged): severity x domain x corroboration, halved when only hostile media report it
IDX_VERSION = 1
IDX_SEV = {3: 10, 2: 3, 1: 1}
IDX_CAT = {"security": 1.0, "antisemitism": 1.0, "travel": 0.6, "diplomatic": 0.5}
# reference = a typical day of December 2026 (index 50). Never change these without bumping IDX_VERSION.
IDX_K = {"all": 1900, "security": 1550, "antisemitism": 280, "travel": 20, "diplomatic": 40, "local": 370}


def event_points(items):
    """[(head, points, local_points)] for each event of the given reports."""
    groups = {}
    for i in items:
        groups.setdefault(i.get("grp") or i["id"], []).append(i)
    out = []
    for g, ms in groups.items():
        h = next((m for m in ms if m["id"] == g), ms[0])
        n = len({m["source"] for m in ms})
        sev = max(m.get("sev", 1) for m in ms)
        base = IDX_SEV.get(sev, 1) * min(2.0, 1 + 0.25 * (n - 1))
        if all(m.get("bias") == "hostile" for m in ms):
            base *= 0.5
        out.append((h, base * IDX_CAT.get(h.get("cat"), 0.5), base if any(m.get("local") for m in ms) else 0.0))
    return out


def to_index(score, k):
    """50 = reference day; +25 each time the score doubles, -25 each time it halves; 0..100."""
    if score <= 0:
        return 0
    return max(0, min(100, round(50 + 25 * math.log2(score / k))))


def index_of(events):
    sc = {k: 0.0 for k in IDX_K}
    for h, pts, lpts in events:
        sc["all"] += pts
        if h.get("cat") in sc:
            sc[h["cat"]] += pts
        sc["local"] += lpts
    return {k: {"i": to_index(v, IDX_K[k]), "s": round(v, 1)} for k, v in sc.items()}


def index_now(items, now):
    """index of the last 24 h and of the 24 h before, plus what weighs most right now."""
    evs = event_points(items)
    age = lambda ev: (now - parse_date(ev[0]["published"])).total_seconds()
    cur = [ev for ev in evs if 0 <= age(ev) <= 86400]
    prev = [ev for ev in evs if 86400 < age(ev) <= 2 * 86400]
    top = sorted(cur, key=lambda ev: -ev[1])[:5]
    return {"v": IDX_VERSION, "now": index_of(cur), "prev": index_of(prev), "top": [ev[0]["grp"] for ev in top]}


def update_history(path, items, now, keep_days, feeds_total=0):
    """Daily counts of events (groups, not duplicate reports) for the trends tab. Old days are kept forever."""
    hist = {"days": {}}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                hist = json.load(f)
        except Exception:  # noqa: BLE001
            pass
    # days fully covered by the stored window are recomputed; older ones are frozen
    first_full = ((now + IL_OFFSET) - timedelta(days=keep_days - 2)).strftime("%Y-%m-%d")
    # never recompute a day the store doesn't fully hold (e.g. right after keep_days was raised)
    if items:
        oldest = min(il_day(i["published"]) for i in items)
        day_after = (datetime.strptime(oldest, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        first_full = max(first_full, day_after)
    # the store only holds complete days from where it started keeping them (10 days before keep_days went up)
    # (2026-12-03: the store already held complete days from there when the index was added)
    held = hist.get("held_from") or "2026-12-03"
    first_full = max(first_full, held)
    hist["held_from"] = max(held, ((now + IL_OFFSET) - timedelta(days=keep_days - 2)).strftime("%Y-%m-%d"))
    heads = [i for i in items if i.get("grp") == i["id"]]
    fresh = {}
    for h in heads:
        d = il_day(h["published"])
        if d < first_full:
            continue
        day = fresh.setdefault(d, {"cat": {}, "sev3": {}, "local": 0, "countries": {}, "actors": {}, "reports": 0})
        c = h["cat"]
        day["cat"][c] = day["cat"].get(c, 0) + 1
        if h["gsev"] == 3:
            day["sev3"][c] = day["sev3"].get(c, 0) + 1
        if h["local"]:
            day["local"] += 1
        if c == "antisemitism" and h.get("country"):
            day["countries"][h["country"]] = day["countries"].get(h["country"], 0) + 1
        for a in h.get("actors", []):
            day["actors"][a] = day["actors"].get(a, 0) + 1
    for i in items:
        d = il_day(i["published"])
        if d in fresh:
            fresh[d]["reports"] += 1
    # threat index of each day, from the events whose first report is that day
    by_day = {}
    for ev in event_points(items):
        by_day.setdefault(il_day(ev[0]["published"]), []).append(ev)
    for d, day in fresh.items():
        day["idx"] = index_of(by_day.get(d, []))
        day["feeds"] = feeds_total
    for d in [d for d in hist["days"] if d >= first_full]:
        del hist["days"][d]
    hist["days"].update(fresh)
    hist["days"] = dict(sorted(hist["days"].items()))
    # rolling 24 h index at each run, kept 30 days, to follow changes within a day
    evs = [(ev, parse_date(ev[0]["published"])) for ev in event_points(items)]

    def rolling(at):
        r = index_of([ev for ev, t in evs if 0 <= (at - t).total_seconds() <= 86400])
        return [r["all"]["i"]] + [r[k]["i"] for k in ("security", "antisemitism", "local")]
    hourly = hist.get("hourly", [])
    if len(hourly) < 24:   # first time: rebuild the past hours the store fully holds
        start = datetime.strptime(hist["held_from"], "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1)
        at = start
        while at < now - timedelta(hours=1):
            hourly.append([at.strftime("%Y-%m-%dT%H:00:00Z")] + rolling(at))
            at += timedelta(hours=1)
    hour = now.strftime("%Y-%m-%dT%H:00:00Z")
    hourly = sorted({x[0]: x for x in hourly if x[0] != hour}.values())
    hourly.append([hour] + rolling(now))
    cut = (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:00:00Z")
    hist["hourly"] = [x for x in hourly if x[0] >= cut]
    hist["idx_version"] = IDX_VERSION
    hist["idx_ref"] = IDX_K
    hist["updated"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, separators=(",", ":"))


def main():
    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    now = datetime.now(timezone.utc)
    keep_days = int(cfg.get("keep_days", 14))
    cutoff = now - timedelta(days=keep_days)

    # stored items: state/items.json (full window). Older versions kept them in site/data/alerts.json.
    first_run = False
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as f:
            old = {"items": [json.loads(line) for line in f if line.strip()]}
    elif os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)
    else:
        old, first_run = {"items": []}, True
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
            source = e["source"] or feed["name"]
            if source in cfg.get("block_sources", []):
                continue
            summary = "" if is_google else e["summary"][:400]
            cat, sev = classify(title, summary, feed.get("cat"))
            if not cat:
                continue
            if is_google and sev < 2 and not feed.get("local") and cat != "travel":
                continue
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
            if feed.get("local"):
                items[iid]["local_feed"] = True
            if feed.get("cat"):
                items[iid]["hint"] = feed["cat"]
            if feed.get("bias"):
                items[iid]["bias"] = feed["bias"]
            seen_titles.add(nt)
            new_ids.append(iid)
            added += 1
        log(f"[feed ok] {feed['name']}: {len(entries)} entries, {added} new")

    keep = [it for it in items.values() if parse_date(it["published"]) and parse_date(it["published"]) >= cutoff]
    keep.sort(key=lambda it: it["published"], reverse=True)
    keep = keep[: int(cfg.get("max_items", 6000))]
    for it in keep:
        cat, sev = classify(it["title"], it.get("summary", ""), it.get("hint"))
        if cat:
            it["cat"], it["sev"] = cat, sev
        tag_item(it)
        if it.get("local_feed"):
            it["local"] = True
    group_items(keep)
    kept_ids = {it["id"] for it in keep}
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE, "w", encoding="utf-8") as f:
        for it in sorted(keep, key=lambda i: (i["published"], i["id"])):
            f.write(json.dumps(it, ensure_ascii=False, separators=(",", ":")) + "\n")

    # what the site loads: the last N days, without fields it doesn't need
    pub_days = int(cfg.get("site_days", 7))
    pub_cut = (now - timedelta(days=pub_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    site_items = [{k: v for k, v in it.items() if k not in ("found", "local_feed", "hint", "tr")}
                  for it in keep if it["published"] >= pub_cut][: int(cfg.get("site_max_items", 1500))]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({
            "updated": stamp,
            "feeds_ok": ok_feeds,
            "feeds_total": len(cfg["feeds"]),
            "index": index_now(keep, now),
            "count": len(site_items),
            "items": site_items,
        }, f, ensure_ascii=False, separators=(",", ":"))

    # search archive: everything kept (30 days), short summaries, loaded only when someone searches
    arch = []
    for it in keep:
        a = {k: v for k, v in it.items() if k not in ("found", "local_feed", "hint", "tr", "n", "gsev")}
        if a.get("summary"):
            a["summary"] = a["summary"][:220]
        if not a.get("actors"):
            a.pop("actors", None)
        for k in ("country", "bias"):
            if not a.get(k):
                a.pop(k, None)
        if not a.get("local"):
            a.pop("local", None)
        arch.append(a)
    with open(ARCH, "w", encoding="utf-8") as f:
        json.dump({"updated": stamp, "days": keep_days, "count": len(arch), "items": arch},
                  f, ensure_ascii=False, separators=(",", ":"))

    update_history(HIST, keep, now, keep_days, len(cfg["feeds"]))

    os.makedirs(os.path.dirname(NEW), exist_ok=True)
    with open(NEW, "w", encoding="utf-8") as f:
        json.dump({"first_run": first_run, "ids": [i for i in new_ids if i in kept_ids]}, f)

    log(f"done: {ok_feeds}/{len(cfg['feeds'])} feeds ok, {len(new_ids)} new, {len(keep)} stored, "
        f"{len(site_items)} on site, groups={len({i['grp'] for i in keep})}, first_run={first_run}")
    if ok_feeds == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
