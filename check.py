#!/usr/bin/env python3
"""Avvisa su Telegram quando su Vinted compaiono nuove fotocamere Flashback (ONE35 ecc.).

Fase 1 - raccolta: con la libreria vinted_scraper (https://github.com/Giglium/vinted_scraper) prende il token
di sessione e fa 2 ricerche API dentro Fotocamere (brand flashback, testo "flashback"), le più recenti.
Se Vinted risponde 403/429 lo script si ferma e non lo contatta più per 3 ore.
Fase 2 - verifica: i dati JSON della ricerca (titolo, brand, prezzo) bastano quasi sempre; solo per i casi
dubbi (brand flashback con titolo generico) apre la pagina dell'annuncio, al massimo 2 per giro.
"""
import re, os, json, html, time, datetime, urllib.request, urllib.parse, urllib.error

from vinted_scraper import VintedWrapper

BASE = "https://www.vinted.it"
DIR = os.path.dirname(os.path.abspath(__file__))
SEEN = os.path.join(DIR, "seen.json")
STATE = os.path.join(DIR, "state.json")          # pausa dopo un blocco + storico blocchi
PAUSE_HOURS = 3                                   # dopo un 403/429 Vinted non viene più contattato per 3 ore
MAX_DETAILS = 2                                   # al massimo 2 pagine annuncio aperte per giro (solo casi dubbi)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
BRAND = "276382"                                   # brand "flashback" su Vinted
CAMERA_CATS = {"3060", "3075", "3076", "3077", "3714", "3359"}  # Fotocamere (+ digitali, pellicola, istantanee, altre, bambini)
DIGITAL_CAT = "3075"

# Solo 2 ricerche per giro, entrambe dentro Fotocamere: meno richieste = meno probabilità di blocco
QUERIES = [
    {"attribute_ids[brand]": BRAND, "attribute_ids[catalog]": "3060"},  # brand flashback dentro Fotocamere
    {"search_text": "flashback", "attribute_ids[catalog]": "3060"},     # "flashback" dentro Fotocamere, qualsiasi brand
]
FB = re.compile(r"fla[sh]{1,3}\s?-?ba?c?k", re.I)   # flashback, flasback, flahback, flash back, flash-back
FB_HINT = re.compile(r"\bv2\b|app\b|bluetooth|smartphone|telefono|cellulare|telem[oó]vel|m[oó]vil|t[eé]l[eé]phone|"
                     r"senza schermo|no screen|sin pantalla|sans [eé]cran|sem ecr[aã]|geen scherm|ohne display|"
                     r"digitale|digital|num[eé]rique|sd\b|usb", re.I)  # segni di Flashback in un annuncio con brand flashback
ONE35 = re.compile(r"\bone\s?-?35\b", re.I)
CAMERA = re.compile(r"camera|c[aâá]mara|fotocamer|fotografic|appareil|photo(?!card)|foto(?!card)|kamera|digicam|"
                    r"usa e getta|disposable|jetable|rullino|analog|digital", re.I)
NOT_CAMERA = re.compile(r"atari|sega|mega ?drive|tc electronic|delay|looper|pedal|ps[345]\b|playstation|switch|"
                        r"libro|book|dvd|cd\b|vinyl|vinile|maison close|baldacci|lego|dario moccia|megacracks|panini|topps|"
                        r"carte|card|whitelist|cappell|casquette|gorra|kappe|jacke|veste|chaqueta|jasje|giacca|blazer|"
                        r"hoodie|felpa|t-?shirt|gonna|digidispo|lucy|zombie|ikon|star wars|hasbro|figur|registratore|hockey", re.I)


class Blocked(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.code = code


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    try:
        return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise Blocked(e.code)


def blocked_code(err):
    """La libreria segnala gli errori HTTP con RuntimeError: estrae 403/429 dal messaggio."""
    m = re.search(r"\b(403|429)\b", str(err))
    return int(m.group(1)) if m else None


def from_api(it):
    """Annuncio della ricerca API -> stessi campi di details() (descrizione non disponibile)."""
    price = it.get("price") or {}
    amount = price.get("amount") if isinstance(price, dict) else price
    brand_title = (it.get("brand_title") or "").strip().lower()
    brand = str(it.get("brand_id") or (BRAND if brand_title == "flashback" else ("" if not brand_title else "x")))
    return {
        "title": it.get("title") or "",
        "desc": "",
        "brand": brand,
        "cat": str(it.get("catalog_id") or "3060"),   # la ricerca è già filtrata su Fotocamere
        "closed": bool(it.get("is_closed")),
        "price": str(amount or ""),
        "url": urllib.parse.urljoin(BASE, it.get("url") or f"/items/{it.get('id')}"),
    }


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
        "url": urllib.parse.urljoin(BASE, f(r'<link rel="canonical" href="([^"]+)"') or f"/items/{iid}"),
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
        if FB.search(t):
            return True, "flashback nel titolo + categoria fotocamere"
        if FB.search(ds) and (d["brand"] == BRAND or d["brand"] in NO_BRAND or d["cat"] == DIGITAL_CAT):
            return True, "flashback nella descrizione + brand/categoria digitali"
        if d["brand"] == BRAND and d["cat"] == DIGITAL_CAT:
            return True, "brand flashback in Fotocamere digitali"
        if d["brand"] == BRAND and FB_HINT.search(title + " " + desc):
            return True, "brand flashback + caratteristiche Flashback (v2/app/senza schermo/digitale)"
        return False, "in fotocamere ma nessun segnale Flashback"
    # categoria sbagliata: serve un titolo inequivocabile
    if FB.search(t) and (ONE35.search(title) or re.search(r"camera|fotocamer|c[aâá]mara|kamera|appareil", t)):
        return True, "titolo Flashback fotocamera (categoria non fotocamere)"
    if ONE35.search(title) and FB.search(t + " " + ds):
        return True, "ONE35 + flashback (categoria non fotocamere)"
    return False, "fuori categoria fotocamere"


def notify(text):
    tok, chat = os.environ["TOKEN"], os.environ["CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data, timeout=30)


def load_state():
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    st.setdefault("pause_until", "")
    st.setdefault("blocks", [])
    return st


def save_state(st, blocked_now=False):
    now = datetime.datetime.now(datetime.timezone.utc)
    if blocked_now:
        st["pause_until"] = (now + datetime.timedelta(hours=PAUSE_HOURS)).isoformat(timespec="seconds")
        st["blocks"].append(now.isoformat(timespec="seconds"))
    cutoff = (now - datetime.timedelta(days=2)).isoformat()
    st["blocks"] = [b for b in st["blocks"] if b > cutoff]
    json.dump(st, open(STATE, "w"), indent=1)


def main():
    st = load_state()
    now = datetime.datetime.now(datetime.timezone.utc)
    if st["pause_until"] and now.isoformat(timespec="seconds") < st["pause_until"]:
        print(f"in pausa fino a {st['pause_until']} dopo un blocco di Vinted: nessuna richiesta")
        return
    first_run = not os.path.exists(SEEN) or bool(os.environ.get("SEED"))
    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
    candidates, pages_ok, blocked = {}, 0, False
    try:
        api = VintedWrapper(BASE)              # richiesta 1: token di sessione
    except Exception as e:
        code = blocked_code(e)
        print(f"{'BLOCCATO' if code else 'errore'} sessione: {e}")
        save_state(st, blocked_now=bool(code))
        return
    for n, q in enumerate(QUERIES):
        if n:
            time.sleep(5)
        try:
            items = api.search({**q, "order": "newest_first", "per_page": "96"})["items"]
        except Exception as e:
            if blocked_code(e):
                print(f"BLOCCATO ricerca {q}: {e} - pausa di {PAUSE_HOURS} ore")
                blocked = True
                break
            print(f"errore ricerca {q}: {e}")
            continue
        pages_ok += 1
        for it in items:
            d = from_api(it)
            if not NOT_CAMERA.search(d["title"]):
                candidates[str(it["id"])] = d
    print(f"ricerche lette: {pages_ok}/{len(QUERIES)}")
    if blocked or pages_ok == 0:
        save_state(st, blocked_now=blocked)
        print("nessuna novità controllata in questo giro" if not blocked else "Vinted ci blocca: riprovo dopo la pausa")
        return

    new_hits, opened = 0, 0
    for iid in sorted(set(candidates) - set(seen), key=int, reverse=True):
        d = candidates[iid]
        ok, why = verdict(d)
        if not ok and d["brand"] == BRAND:
            # brand flashback ma titolo generico: serve la descrizione dalla pagina dell'annuncio
            if opened >= MAX_DETAILS:
                print(f"{iid} da verificare al prossimo giro")
                continue
            opened += 1
            time.sleep(6)
            try:
                page = details(iid)
                page["brand"] = page["brand"] or BRAND
                page["cat"] = page["cat"] or d["cat"]
                d = page
            except Blocked as e:
                print(f"errore annuncio {iid}: {e} - riprovo al prossimo giro")
                if e.code in (403, 429):
                    blocked = True
                    break
                continue
            except Exception as e:
                print(f"errore annuncio {iid}: {e} - riprovo al prossimo giro")
                continue
            ok, why = verdict(d)
        seen[iid] = "ok" if ok else "no"
        print(("SI  " if ok else "no  ") + f"{iid} [{why}] {d['title']} (cat {d['cat']}, brand {d['brand']}, venduto={d['closed']})")
        if ok and not d["closed"] and not first_run:
            new_hits += 1
            price = f"{float(d['price']):.2f} €" if d["price"] else "prezzo n.d."
            notify(f"📷 Nuova Flashback su Vinted!\n{d['title']}\n{price}\n{d['url']}")
    save_state(st, blocked_now=blocked)
    json.dump(seen, open(SEEN, "w"), indent=0, sort_keys=True)
    total = sum(v == "ok" for v in seen.values())
    msg = "prima esecuzione, nessuna notifica" if first_run else f"{new_hits} nuove notificate"
    print(f"{datetime.datetime.now():%Y-%m-%d %H:%M} {len(candidates)} candidati, {total} Flashback note in tutto, {msg}")


if __name__ == "__main__":
    main()
