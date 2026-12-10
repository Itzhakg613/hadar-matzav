#!/usr/bin/env python3
"""חדר מצב – free offline translation of alert titles (and short summaries) into the site's languages.

Uses the open-source Argos Translate models (https://github.com/argosopentech/argos-translate),
run with CTranslate2 + SentencePiece. No API key, no cost. Everything goes through English:
source → English → target. Each item is translated once; results are kept in state/items.jsonl
and published as one small file per language: site/data/tr-<lang>.json  ({id: [title, summary]}).

Needs:  pip install ctranslate2 sentencepiece
Run:    python scripts/translate.py
If anything fails the site simply keeps showing the original text.
"""
import json
import os
import re
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config.json")
STORE = os.path.join(ROOT, "state", "items.jsonl")
SITE_DATA = os.path.join(ROOT, "site", "data")
MODELS_DIR = os.environ.get("HM_MODELS", os.path.expanduser("~/.cache/hm-argos"))
INDEX_URL = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"

TARGETS = ["he", "en", "fr", "es", "pt", "ru"]          # the site's languages
SOURCES = ["he", "en", "fr", "es", "pt", "ru", "de", "ar", "fa"]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- models
def fix_pieces(text):
    """Some target languages use their own SentencePiece vocabulary, so a few word-start marks (▁) survive decoding."""
    return re.sub(r"\s+", " ", (text or "").replace("\u2581", " ")).strip()


class Model:
    def __init__(self, path):
        import ctranslate2
        import sentencepiece as spm
        meta = {}
        mp = os.path.join(path, "metadata.json")
        if os.path.exists(mp):
            with open(mp, encoding="utf-8") as f:
                meta = json.load(f)
        sp_path = os.path.join(path, "sentencepiece.model")
        if not os.path.exists(sp_path):
            raise RuntimeError(f"no sentencepiece.model in {path}")
        self.sp = spm.SentencePieceProcessor(model_file=sp_path)
        threads = os.cpu_count() or 2
        self.tr = ctranslate2.Translator(os.path.join(path, "model"), device="cpu", compute_type="int8",
                                         inter_threads=1, intra_threads=threads)
        self.prefix = meta.get("target_prefix") or ""

    def translate(self, texts):
        if not texts:
            return []
        toks = [self.sp.encode(t, out_type=str) for t in texts]
        prefix = [[self.prefix] for _ in texts] if self.prefix else None
        res = self.tr.translate_batch(toks, target_prefix=prefix, beam_size=2, max_batch_size=32,
                                      replace_unknowns=True, max_decoding_length=256)
        out = []
        for r in res:
            hyp = r.hypotheses[0]
            if self.prefix and hyp and hyp[0] == self.prefix:
                hyp = hyp[1:]
            out.append(fix_pieces(self.sp.decode(hyp)))
        return out


_index = None
_models = {}


def index():
    global _index
    if _index is None:
        with urllib.request.urlopen(INDEX_URL, timeout=60) as r:
            _index = json.loads(r.read().decode("utf-8"))
    return _index


def model_dir(src, dst):
    return os.path.join(MODELS_DIR, f"{src}_{dst}")


def find_root(path):
    for dirpath, dirnames, filenames in os.walk(path):
        if "model" in dirnames and ("sentencepiece.model" in filenames or "metadata.json" in filenames):
            return dirpath
    return None


def get_model(src, dst):
    key = (src, dst)
    if key in _models:
        return _models[key]
    _models[key] = None
    try:
        d = model_dir(src, dst)
        root = find_root(d) if os.path.isdir(d) else None
        if not root:
            pkgs = [p for p in index() if p.get("from_code") == src and p.get("to_code") == dst]
            if not pkgs:
                log(f"[translate] no model {src}->{dst}")
                return None
            pkg = sorted(pkgs, key=lambda p: [int(x) for x in re.findall(r"\d+", p.get("package_version", "0"))])[-1]
            url = next(u for u in pkg["links"] if u.startswith("http"))
            os.makedirs(d, exist_ok=True)
            tmp = os.path.join(d, "pkg.zip")
            log(f"[translate] downloading {src}->{dst} {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "HadarMatzavBot/1.0"})
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
            with zipfile.ZipFile(tmp) as z:
                z.extractall(d)
            os.remove(tmp)
            root = find_root(d)
        if not root:
            log(f"[translate] bad package {src}->{dst}")
            return None
        _models[key] = Model(root)
    except Exception as e:  # noqa: BLE001
        log(f"[translate] model {src}->{dst} failed: {e}")
        _models[key] = None
    return _models[key]


# ---------------------------------------------------------------- text helpers
def split_sentences(text):
    parts = re.split(r"(?<=[.!?؟。])\s+", text.strip())
    return [p for p in parts if p]


def translate_texts(src, dst, texts):
    """Translates a list of texts src->dst (direct). Returns list (None where it failed)."""
    if src == dst:
        return list(texts)
    m = get_model(src, dst)
    if not m:
        return [None] * len(texts)
    # split long texts into sentences, translate all at once, join back
    pieces, owners = [], []
    for i, t in enumerate(texts):
        for s in split_sentences(t) or [t]:
            pieces.append(s[:600])
            owners.append(i)
    try:
        out = m.translate(pieces)
    except Exception as e:  # noqa: BLE001
        log(f"[translate] {src}->{dst} failed: {e}")
        return [None] * len(texts)
    res = [[] for _ in texts]
    for i, o in zip(owners, out):
        res[i].append(o)
    return [" ".join(r) if r else None for r in res]


def clean(t):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t


# ---------------------------------------------------------------- main
def main():
    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    tcfg = cfg.get("translate", {})
    if not tcfg.get("enabled", True):
        log("translation disabled in config.json")
        return
    budget = int(tcfg.get("max_items_per_run", 300))
    max_seconds = float(tcfg.get("max_seconds", 900))
    t0 = time.time()

    # make sure every model is on disk (they are cached between runs by the workflow)
    for src in SOURCES:
        if src != "en":
            get_model(src, "en")
    for dst in TARGETS:
        if dst != "en":
            get_model("en", dst)
    log(f"[translate] models ready: {sum(1 for m in _models.values() if m)}/{len(_models)} in {time.time() - t0:.0f}s")
    t0 = time.time()

    with open(os.path.join(SITE_DATA, "alerts.json"), encoding="utf-8") as f:
        site = json.load(f)
    site_ids = [i["id"] for i in site["items"]]
    with open(STORE, encoding="utf-8") as f:
        store = [json.loads(line) for line in f if line.strip()]
    by_id = {i["id"]: i for i in store}
    # clean translations saved by older versions
    for it in store:
        for k, v in list(it.get("tr", {}).items()):
            it["tr"][k] = [fix_pieces(x) for x in v]

    # what still needs translating: group heads first (they are what readers see), newest first
    todo = []
    for iid in site_ids:
        it = by_id.get(iid)
        if not it:
            continue
        src = it.get("lang") or "en"
        if src not in SOURCES:
            continue
        have = it.get("tr", {})
        missing = [t for t in TARGETS if t != src and t not in have]
        if missing:
            todo.append(it)
    heads = [i for i in todo if i.get("grp") == i["id"]]
    rest = [i for i in todo if i.get("grp") != i["id"]]
    heads.sort(key=lambda i: i["published"], reverse=True)
    rest.sort(key=lambda i: i["published"], reverse=True)
    todo = (heads + rest)[:budget]
    log(f"[translate] {len(heads) + len(rest)} items need translation, doing {len(todo)}")

    # 1) everything → English (pivot)
    by_src = {}
    for it in todo:
        by_src.setdefault(it.get("lang") or "en", []).append(it)
    pivot = {}
    for src, items in by_src.items():
        if time.time() - t0 > max_seconds:
            break
        titles = [clean(i["title"]) for i in items]
        sums = [clean(i.get("summary", ""))[:300] for i in items]
        if src == "en":
            et, es = titles, sums
        else:
            et = translate_texts(src, "en", titles)
            idx = [k for k, s in enumerate(sums) if s]
            es = [""] * len(items)
            if idx:
                got = translate_texts(src, "en", [sums[k] for k in idx])
                for k, g in zip(idx, got):
                    es[k] = g or ""
        for it, t, s in zip(items, et, es):
            if t:
                pivot[it["id"]] = (t, s or "")
                if src != "en":
                    it.setdefault("tr", {})["en"] = [t, s or ""]

    # 2) English → each target
    for dst in TARGETS:
        if dst == "en" or time.time() - t0 > max_seconds:
            continue
        items = [i for i in todo if i["id"] in pivot and (i.get("lang") or "en") != dst and dst not in i.get("tr", {})]
        if not items:
            continue
        titles = translate_texts("en", dst, [pivot[i["id"]][0] for i in items])
        idx = [k for k, i in enumerate(items) if pivot[i["id"]][1]]
        sums = [""] * len(items)
        if idx:
            got = translate_texts("en", dst, [pivot[items[k]["id"]][1] for k in idx])
            for k, g in zip(idx, got):
                sums[k] = g or ""
        n = 0
        for it, t, s in zip(items, titles, sums):
            if t:
                it.setdefault("tr", {})[dst] = [t, s]
                n += 1
        log(f"[translate] en->{dst}: {n} items")

    # save store (same order/format as fetch.py)
    with open(STORE, "w", encoding="utf-8") as f:
        for it in sorted(store, key=lambda i: (i["published"], i["id"])):
            f.write(json.dumps(it, ensure_ascii=False, separators=(",", ":")) + "\n")

    # one small file per language for the site
    for dst in TARGETS:
        out = {}
        for iid in site_ids:
            it = by_id.get(iid)
            if it and dst in it.get("tr", {}):
                tt, ss = it["tr"][dst]
                out[iid] = [tt, ss] if ss else [tt]
        with open(os.path.join(SITE_DATA, f"tr-{dst}.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    # titles of older items, for searching the archive in the reader's language
    on_site = set(site_ids)
    for dst in TARGETS:
        out = {}
        for it in store:
            if it["id"] not in on_site and dst in it.get("tr", {}):
                out[it["id"]] = [it["tr"][dst][0]]
        with open(os.path.join(SITE_DATA, f"tra-{dst}.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    log(f"[translate] done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 – never break the scan because of translation
        log(f"[translate] skipped: {e}")
