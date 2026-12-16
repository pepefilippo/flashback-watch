#!/usr/bin/env python3
"""Avvisa su Telegram quando su Vinted compaiono nuove fotocamere Flashback (ONE35 ecc.).

Fase 1 - raccolta: diverse ricerche Vinted (brand, categorie fotocamere, testo) ordinate per più recenti.
Fase 2 - verifica: per ogni candidato mai visto apre la pagina dell'annuncio e controlla
titolo, descrizione, brand, categoria e se è ancora in vendita.
"""
import re, os, json, html, time, datetime, urllib.request, urllib.parse, urllib.error

BASE = "https://www.vinted.it"
DIR = os.path.dirname(os.path.abspath(__file__))
SEEN = os.path.join(DIR, "seen.json")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
BRAND = "276382"                                   # brand "flashback" su Vinted
CAMERA_CATS = {"3060", "3075", "3076", "3077", "3714", "3359"}  # Fotocamere (+ digitali, pellicola, istantanee, altre, bambini)
DIGITAL_CAT = "3075"

# (query, sono_tutti_candidati)
QUERIES = [
    (f"brand_ids[]={BRAND}&catalog_ids[]=3060", True),   # brand flashback dentro Fotocamere
    ("search_text=flashback&catalog_ids[]=3060", True),  # "flashback" dentro Fotocamere
    ("search_text=one35", True),
    ("search_text=one%2035", False),
    ("search_text=flashback%20one35", True),
    ("search_text=flashback%20one", False),
    ("search_text=flashback%20camera", False),
    ("search_text=flashback%20fotocamera", False),
    ("search_text=flashback%20digitale", False),
    ("search_text=flashback%20usa%20e%20getta", False),
    (f"brand_ids[]={BRAND}", False),                    # brand flashback in qualsiasi categoria (categoria sbagliata)
    ("search_text=flashback", False),
]
ONE35 = re.compile(r"\bone\s?-?35\b", re.I)
CAMERA = re.compile(r"camera|c[aâá]mara|fotocamer|fotografic|appareil|photo(?!card)|foto(?!card)|kamera|digicam|"
                    r"usa e getta|disposable|jetable|rullino|analog|digital", re.I)
NOT_CAMERA = re.compile(r"atari|sega|mega ?drive|tc electronic|delay|looper|pedal|ps[345]\b|playstation|switch|"
                        r"libro|book|dvd|cd\b|vinyl|vinile|maison close|baldacci|lego|dario moccia|megacracks|panini|topps|"
                        r"carte|card|whitelist|cappell|casquette|gorra|kappe|jacke|veste|chaqueta|jasje|giacca|blazer|"
                        r"hoodie|felpa|t-?shirt|gonna|digidispo|lucy|zombie|ikon|star wars|hasbro|figur|registratore|hockey", re.I)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")


def grid(page):
    """id -> testo alt della griglia ('Titolo, brand: x, condizioni: y, prezzo')."""
    out = {}
    for m in re.finditer(r'data-testid="product-item-id-(\d+)"', page):
        alt = re.search(r'alt="([^"]+)"', page[m.end():m.end() + 4000])
        if alt and m.group(1) not in out:
            out[m.group(1)] = html.unescape(alt.group(1))
    return out


def details(iid):
    page = get(f"{BASE}/items/{iid}")
    j = page.replace('\\"', '"')
    def f(rx, default=""):
        m = re.search(rx, j)
        return html.unescape(m.group(1)) if m else default
    return {
        "title": re.sub(r"\s*\|\s*Vinted\s*$", "", f(r'<meta property="og:title" content="([^"]*)"') or f(r'<title>([^<]*)')),
        "desc": f(r'<meta name="description" content="([^"]*)"'),
        "brand": f(r'"brand_dto":\{"id":"(\d+)"'),
        "cat": f(r'"catalog_id":"(\d+)"'),
        "closed": f(r'"is_closed":(true|false)') == "true",
        "price": f(r'"price":\{"amount":"([\d.]+)"'),
        "url": f(r'<link rel="canonical" href="([^"]+)"') or f"{BASE}/items/{iid}",
    }


ACCESSORY = re.compile(r"custodia|funda|étui|etui|\bcase\b|cover|tracolla|strap|cinghia|borsa|\bbag\b|pellicol|\bfilm\b|batteria|cavo", re.I)
NO_BRAND = {"", "1"}  # annuncio senza marca


def verdict(d):
    """(ok, motivo). Regole volutamente strette: deve essere davvero una Flashback."""
    title, desc = d["title"], d["desc"]
    t, ds = title.lower(), desc.lower()
    in_cams = d["cat"] in CAMERA_CATS
    if NOT_CAMERA.search(title):
        return False, "titolo di altro prodotto"
    if ACCESSORY.search(title) and not ONE35.search(title):
        return False, "accessorio"
    if in_cams:
        if ONE35.search(title + " " + desc):
            return True, "ONE35 + categoria fotocamere"
        if "flashback" in t:
            return True, "flashback nel titolo + categoria fotocamere"
        if "flashback" in ds and (d["brand"] == BRAND or d["brand"] in NO_BRAND or d["cat"] == DIGITAL_CAT):
            return True, "flashback nella descrizione + brand/categoria digitali"
        if d["brand"] == BRAND and d["cat"] == DIGITAL_CAT:
            return True, "brand flashback in Fotocamere digitali"
        return False, "in fotocamere ma nessun segnale Flashback"
    # categoria sbagliata: serve un titolo inequivocabile
    if "flashback" in t and (ONE35.search(title) or re.search(r"camera|fotocamer|c[aâá]mara|kamera|appareil", t)):
        return True, "titolo Flashback fotocamera (categoria non fotocamere)"
    if ONE35.search(title) and "flashback" in (t + " " + ds):
        return True, "ONE35 + flashback (categoria non fotocamere)"
    return False, "fuori categoria fotocamere"


def notify(text):
    if os.environ.get("TOKEN"):
        tok, chat = os.environ["TOKEN"], os.environ["CHAT_ID"]
    else:
        cfg = dict(l.strip().split("=", 1) for l in open(os.path.expanduser("~/dune3-watch/telegram.conf")) if "=" in l)
        tok, chat = cfg["TOKEN"], cfg["CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data, timeout=30)


def main():
    first_run = not os.path.exists(SEEN) or bool(os.environ.get("SEED"))
    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
    candidates, pages_ok = {}, 0
    for q, all_cand in QUERIES:
        try:
            got = grid(get(f"{BASE}/catalog?{q}&order=newest_first"))
        except Exception as e:
            print(f"errore ricerca {q}: {e}")
            continue
        pages_ok += bool(got)
        for iid, alt in got.items():
            title = alt.split(", brand:")[0].split(", condizioni:")[0]
            if NOT_CAMERA.search(title):
                continue
            if all_cand or ONE35.search(alt) or CAMERA.search(alt):
                candidates[iid] = alt
        time.sleep(1)
    if pages_ok < len(QUERIES) // 2:
        raise SystemExit(f"solo {pages_ok}/{len(QUERIES)} ricerche lette (Vinted ci blocca?)")

    new_hits = 0
    for iid in sorted(set(candidates) - set(seen), key=int):
        try:
            d = details(iid)
        except urllib.error.HTTPError as e:
            print(f"errore annuncio {iid}: {e} - riprovo al prossimo giro")
            if e.code == 429:
                break                          # Vinted rallenta: smetto e riprendo al giro dopo
            continue
        except Exception as e:
            print(f"errore annuncio {iid}: {e} - riprovo al prossimo giro")
            continue
        ok, why = verdict(d)
        seen[iid] = "ok" if ok else "no"
        print(("SI  " if ok else "no  ") + f"{iid} [{why}] {d['title']} (cat {d['cat']}, brand {d['brand']}, venduto={d['closed']})")
        if ok and not d["closed"] and not first_run:
            new_hits += 1
            price = f"{float(d['price']):.2f} €" if d["price"] else candidates[iid].rsplit(", ", 2)[-2]
            notify(f"📷 Nuova Flashback su Vinted!\n{d['title']}\n{price}\n{d['url']}")
        time.sleep(4)
    json.dump(seen, open(SEEN, "w"), indent=0, sort_keys=True)
    total = sum(v == "ok" for v in seen.values())
    msg = "prima esecuzione, nessuna notifica" if first_run else f"{new_hits} nuove notificate"
    print(f"{datetime.datetime.now():%Y-%m-%d %H:%M} {len(candidates)} candidati, {total} Flashback note in tutto, {msg}")


if __name__ == "__main__":
    main()
