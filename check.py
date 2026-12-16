#!/usr/bin/env python3
"""Avvisa su Telegram quando su Vinted compaiono nuove fotocamere Flashback (es. ONE35)."""
import re, os, json, html, datetime, urllib.request, urllib.parse

BASE = "https://www.vinted.it"
DIR = os.path.dirname(os.path.abspath(__file__))
SEEN = os.path.join(DIR, "seen.json")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
QUERIES = [
    "brand_ids[]=276382",            # brand "flashback"
    "search_text=flashback",
    "search_text=flashback%20one35",
    "search_text=flashback%20camera",
]
CAMERA = re.compile(r"one\s?35|camera|c[aá]mara|fotocamer|fotografic|appareil|photo(?!card)|foto(?!card)|kamera|digicam|digidispo|rullino|analog", re.I)
NOT_CAMERA = re.compile(r"atari|tc electronic|delay|ps[345]|playstation|libro|book|dvd|maison close|baldacci|lego|dario moccia|cappell|jacke|veste|chaqueta|jasje|casquette|carte|card|whitelist", re.I)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")

def items(page):
    out = {}
    for m in re.finditer(r'data-testid="product-item-id-(\d+)"', page):
        iid = m.group(1)
        if iid in out:
            continue
        chunk = page[m.end():m.end() + 4000]
        alt = re.search(r'alt="([^"]+)"', chunk)
        href = re.search(r'href="(/items/' + iid + r'[^"?]*)', chunk)
        if alt and href:
            out[iid] = {"desc": html.unescape(alt.group(1)), "url": BASE + href.group(1)}
    return out

def is_flashback_camera(desc):
    title, _, rest = desc.partition(", brand:")
    brand = rest.split(",")[0].strip().lower()
    flashback = "flashback" in title.lower() or brand == "flashback"
    return flashback and CAMERA.search(desc) and not NOT_CAMERA.search(title)

def notify(text):
    if os.environ.get("TOKEN"):
        tok, chat = os.environ["TOKEN"], os.environ["CHAT_ID"]
    else:
        cfg = dict(l.strip().split("=", 1) for l in open(os.path.expanduser("~/dune3-watch/telegram.conf")) if "=" in l)
        tok, chat = cfg["TOKEN"], cfg["CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data, timeout=30)

def main():
    first_run = not os.path.exists(SEEN)
    seen = set() if first_run else set(json.load(open(SEEN)))
    found, pages_ok = {}, 0
    for q in QUERIES:
        try:
            page = get(f"{BASE}/catalog?{q}&order=newest_first")
        except Exception as e:
            print(f"errore su {q}: {e}")
            continue
        got = items(page)
        if got:
            pages_ok += 1
        found.update({k: v for k, v in got.items() if is_flashback_camera(v["desc"])})
    if not pages_ok:
        raise SystemExit("nessuna pagina Vinted letta (bloccati?)")
    new = [k for k in found if k not in seen]
    if first_run:
        print(f"prima esecuzione: memorizzati {len(found)} annunci senza notificare")
    else:
        for k in sorted(new, key=int):
            title, _, rest = found[k]["desc"].partition(", brand:")
            details = rest.split(", ", 1)[1] if ", " in rest else rest
            notify(f"📷 Nuova Flashback su Vinted!\n{title}\n{details}\n{found[k]['url']}")
            print("NUOVO:", found[k]["desc"], found[k]["url"])
    seen |= set(found)
    json.dump(sorted(seen, key=int), open(SEEN, "w"), indent=0)
    print(f"{datetime.datetime.now():%Y-%m-%d %H:%M} {len(found)} fotocamere viste, {len(new)} nuove")

if __name__ == "__main__":
    main()
