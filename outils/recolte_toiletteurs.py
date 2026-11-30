#!/usr/bin/env python3
"""
Pelage — récolte des contacts publics des salons de toilettage en France (v2).

Sources (légales) :
  1. OpenStreetMap : salons « toilettage animal » (nom, adresse, site, téléphone, parfois email).
  2. Annuaire officiel des entreprises (data.gouv.fr) : salons déclarés en activité.
  3. Recherche du site web des salons qui n'en ont pas, via l'API officielle Brave Search
     (environ 1 000 recherches gratuites par mois ; facultatif : clé dans recolte_config.json).
  4. Lecture du site de chaque salon : accueil + pages Contact / Mentions légales / À propos,
     avec décodage des emails masqués ([at], (at), protection Cloudflare…).

Aucune aspiration de Google, Facebook ou Instagram. Respecte robots.txt et 1 requête/seconde par site.

Utilisation (Python 3.8+, rien à installer) :
    python recolte_toiletteurs.py                  # toute la France
    python recolte_toiletteurs.py --dept 77 75     # seulement ces départements
Relance la même commande les jours suivants : tout est en cache, elle reprend où elle s'est arrêtée
(le script s'arrête de lui-même avant la limite gratuite mensuelle de Brave).

Fichiers produits :
    toiletteurs_emails.csv        liste pour envoi_campagne.py (avec la source de chaque email)
    toiletteurs_sans_email.csv    salons sans email public (flyers, téléphone)
    toiletteurs_entreprises.csv   annuaire officiel (flyers)
"""
import argparse, concurrent.futures, csv, json, os, re, sys, threading, time, unicodedata, urllib.parse, urllib.request, urllib.robotparser
from html import unescape

ICI = os.path.dirname(os.path.abspath(__file__))
os.chdir(ICI)
UA = "PelageBot/2.0 (+https://swdrms-dev.github.io/Pelage/ ; contacts professionnels publics)"
CACHE = ".cache_recolte.json"
CONFIG = "recolte_config.json"
CACHE_VERSION = 2
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
ENTREPRISES = "https://recherche-entreprises.api.gouv.fr/search"
BRAVE = "https://api.search.brave.com/res/v1/web/search"
MAX_PAR_MOIS = 950   # reste sous les 5 $ de crédit gratuit mensuel de Brave (~1 000 recherches)
CHEMINS = ["", "contact", "contact/", "contact.html", "nous-contacter", "contactez-nous", "mentions-legales", "mentions-legales/", "mentions-legales.html", "a-propos"]
MOTS_LIENS = re.compile(r"contact|mention|legal|l[ée]gal|propos|about|infos|coordonn|nous-trouver|acces|accès|rendez", re.I)
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
BAD_EMAIL = re.compile(r"(example|exemple|domain\.|votre|your|email@|nom@|sentry|wixpress|wix\.com|godaddy|\.png|\.jpg|\.jpeg|\.webp|\.gif|\.svg|@2x|noreply|no-reply|ne-pas-repondre|ovh\.net|o2switch|jimdo|squarespace|wordpress|cloudflare|planity|kalendes|facebook|google|gstatic|hostinger|ionos|1and1|webador|e-monsite|simplesite|weebly|site123|gandi)", re.I)
FREE = ("gmail.", "hotmail.", "yahoo.", "outlook.", "live.", "orange.fr", "wanadoo.fr", "free.fr", "sfr.fr", "laposte.net", "icloud.", "neuf.fr", "bbox.fr", "aol.", "msn.", "gmx.")
ANNUAIRES = re.compile(r"(pagesjaunes|facebook|instagram|tiktok|linkedin|youtube|twitter|x\.com|societe\.com|pappers|infogreffe|verif\.com|manageo|annuaire|118|cylex|justacote|yelp|tripadvisor|google\.|planity|kalendes|doctolib|chien\.com|wamiz|le-site-de|petitfute|hoodspot|mappy|leboncoin|indeed|waze|apple\.com|bing\.|wikipedia|lefigaro|ouest-france|actu\.fr|lagazette|pinterest|horaires|ouvert|frama|data\.gouv|corporama|kompass|societeinfo|europages|trustpilot|treatwell|booksy|fresha|zenchef|salonkee)", re.I)

_verrou = threading.Lock()


def log(*a):
    msg = " ".join(str(x) for x in a)
    print(msg, flush=True)
    try:
        with _verrou, open("recolte_log.txt", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def norm(t):
    t = unicodedata.normalize("NFD", (t or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


MOTS_VIDES = set("le la les de des du d l et a au aux chez salon salons toilettage toiletteur toiletteuse canin canine chien chiens chat chats dog dogs pet pets animaux animal sarl sas sasu eurl ei the and toilettages beaute institut espace atelier maison".split())


def mots_cles(nom):
    return [m for m in norm(nom).split() if len(m) >= 3 and m not in MOTS_VIDES]


# ------------------------------------------------------------------ cache / config
def load_cache():
    if os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as f:
            c = json.load(f)
        if c.get("v") != CACHE_VERSION:   # ancienne version : on garde les recherches, on refait l'exploration des sites
            c = {"v": CACHE_VERSION, "sites": {}, "recherches": c.get("recherches", {})}
        return c
    return {"v": CACHE_VERSION, "sites": {}, "recherches": {}}


def save_cache(c):
    with _verrou:
        tmp = CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False)
        os.replace(tmp, CACHE)


def load_config():
    if not os.path.exists(CONFIG):
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump({"brave_api_key": "", "_aide": "Facultatif. Clé Brave Search API (https://api-dashboard.search.brave.com) pour retrouver le site des salons. Le script reste sous le crédit gratuit mensuel."}, f, ensure_ascii=False, indent=2)
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def http_get(url, timeout=15, maxbytes=500_000, data=None, accept="text/html,*/*"):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": accept, "Accept-Language": "fr"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type", "")
        raw = r.read(maxbytes)
        m = re.search(r"charset=([\w\-]+)", ctype)
        return raw.decode(m.group(1) if m else "utf-8", errors="replace"), r.geturl(), ctype


# ------------------------------------------------------------------ 1. OpenStreetMap
def osm_toiletteurs(depts):
    if depts:
        zones = "".join(f'area["boundary"="administrative"]["admin_level"="6"]["ref"="{d}"]->.a{d};' for d in depts)
        sel = "".join(f'nwr["shop"="pet_grooming"](area.a{d});nwr["animal_grooming"="yes"](area.a{d});' for d in depts)
        q = f'[out:json][timeout:180];{zones}({sel});out center tags;'
    else:
        q = '[out:json][timeout:300];area["ISO3166-1"="FR"]["admin_level"="2"]->.fr;(nwr["shop"="pet_grooming"](area.fr);nwr["animal_grooming"="yes"](area.fr););out center tags;'
    last = None
    for url in OVERPASS:
        try:
            log(f"OpenStreetMap : requête sur {url.split('/')[2]}…")
            txt, _, _ = http_get(url, timeout=320, maxbytes=60_000_000, data=urllib.parse.urlencode({"data": q}).encode(), accept="application/json")
            els = json.loads(txt)["elements"]
            break
        except Exception as e:
            last = e
            log(f"  échec ({e}), autre serveur…")
    else:
        log(f"OpenStreetMap injoignable : {last}")
        return []
    out = []
    for e in els:
        t = e.get("tags", {})
        nom = t.get("name") or t.get("brand")
        if not nom:
            continue
        cp = t.get("addr:postcode", "")
        if depts and cp and not any(cp.startswith(d) for d in depts):
            continue
        out.append({
            "nom": nom.strip(), "adresse": " ".join(x for x in [t.get("addr:housenumber", ""), t.get("addr:street", "")] if x).strip(),
            "cp": cp, "ville": t.get("addr:city", ""), "tel": t.get("phone") or t.get("contact:phone") or "",
            "site": t.get("website") or t.get("contact:website") or t.get("url") or "",
            "email": (t.get("email") or t.get("contact:email") or "").strip(), "facebook": t.get("contact:facebook") or "",
            "source": f"https://www.openstreetmap.org/{e['type']}/{e['id']}", "origine": "OpenStreetMap",
        })
    log(f"  {len(out)} salons sur OpenStreetMap")
    return out


# ------------------------------------------------------------------ 2. Annuaire officiel
def entreprises(depts, max_pages=40):
    res, vus = [], set()
    for d in (depts or [None]):
        for q in ["toilettage", "toiletteur", "toilettage canin"]:
            for page in range(1, max_pages + 1):
                params = {"q": q, "etat_administratif": "A", "per_page": 25, "page": page}
                if d:
                    params["departement"] = d
                try:
                    txt, _, _ = http_get(ENTREPRISES + "?" + urllib.parse.urlencode(params), accept="application/json")
                except Exception as e:
                    log(f"  annuaire : arrêt ({e})")
                    break
                data = json.loads(txt)
                for r in data.get("results", []):
                    s = r.get("siege", {}) or {}
                    nom = r.get("nom_complet", "") or ""
                    enseignes = [x for x in (s.get("liste_enseignes") or []) if x]
                    texte = norm(nom + " " + " ".join(enseignes))
                    if "toilett" not in texte and r.get("activite_principale") not in ("96.09Z", "96.09"):
                        continue
                    if s.get("siret") in vus:
                        continue
                    vus.add(s.get("siret"))
                    res.append({"nom": (enseignes[0] if enseignes else nom).strip(), "raison_sociale": nom, "siret": s.get("siret", ""),
                                "adresse": s.get("adresse", ""), "cp": s.get("code_postal", "") or "", "ville": s.get("libelle_commune", "") or "",
                                "creation": r.get("date_creation", ""), "tel": "", "site": "", "email": "", "facebook": "",
                                "source": f"https://annuaire-entreprises.data.gouv.fr/etablissement/{s.get('siret', '')}", "origine": "Annuaire officiel"})
                if page >= data.get("total_pages", 0):
                    break
                time.sleep(0.2)
    log(f"  {len(res)} entreprises de toilettage déclarées")
    return res


# ------------------------------------------------------------------ 3. Trouver le site d'un salon (API officielle Brave Search)
class QuotaAtteint(Exception):
    pass


def domaine(url):
    return urllib.parse.urlparse(url if "//" in url else "https://" + url).netloc.lower().replace("www.", "")


def cle_recherche(s):
    return norm(f"{s['nom']} {s['cp'][:2]} {s['ville']}")


def mois():
    return time.strftime("%Y-%m")


def chercher_site(s, cfg, cache):
    cle = cle_recherche(s)
    if cle in cache["recherches"]:
        return cache["recherches"][cle]
    conso = cache.setdefault("conso_brave", {})
    if conso.get(mois(), 0) >= MAX_PAR_MOIS:
        raise QuotaAtteint()
    q = f"{s['nom']} toilettage {s['ville'] or s['cp']}"
    url = BRAVE + "?" + urllib.parse.urlencode({"q": q, "country": "fr", "search_lang": "fr", "count": 10})
    req = urllib.request.Request(url, headers={"Accept": "application/json", "X-Subscription-Token": cfg["brave_api_key"], "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 402, 403, 429):
            if e.code == 429:
                time.sleep(2)
            raise QuotaAtteint()
        return None
    finally:
        time.sleep(1.1)   # 1 requête par seconde maximum
    conso[mois()] = conso.get(mois(), 0) + 1
    mots = mots_cles(s["nom"])
    trouve = ""
    for it in (data.get("web", {}) or {}).get("results", []) or []:
        lien = it.get("url", "")
        if ANNUAIRES.search(domaine(lien)):
            continue
        dom = domaine(lien).split(".")[0].replace("-", "")
        titre = norm(it.get("title", "") + " " + re.sub(r"<[^>]+>", "", it.get("description", "")))
        if mots and (any(m in dom for m in mots) or sum(m in titre for m in mots) >= max(1, len(mots) // 2)):
            p = urllib.parse.urlparse(lien)
            trouve = f"{p.scheme}://{p.netloc}/"
            break
    cache["recherches"][cle] = trouve
    save_cache(cache)
    return trouve


# ------------------------------------------------------------------ 4. Lire le site
_robots, _robots_lock = {}, threading.Lock()


def robots_ok(url):
    p = urllib.parse.urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    with _robots_lock:
        if base in _robots:
            rp = _robots[base]
            return True if rp is None else rp.can_fetch(UA, url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        txt, _, _ = http_get(base + "/robots.txt", timeout=8, maxbytes=100_000)
        rp.parse(txt.splitlines())
    except Exception:
        rp = None
    with _robots_lock:
        _robots[base] = rp
    return True if rp is None else rp.can_fetch(UA, url)


def decode_cf(hexa):
    try:
        k = int(hexa[:2], 16)
        return "".join(chr(int(hexa[i:i + 2], 16) ^ k) for i in range(2, len(hexa), 2))
    except ValueError:
        return ""


def emails_dans(html):
    h = unescape(html)
    trouves = [decode_cf(x) for x in re.findall(r'data-cfemail="([0-9a-fA-F]+)"', h)]
    trouves += [decode_cf(x) for x in re.findall(r"/cdn-cgi/l/email-protection#([0-9a-fA-F]+)", h)]
    trouves += re.findall(r"mailto:([^\"'?>\s]+)", h, re.I)
    texte = re.sub(r"<[^>]+>", " ", h)
    deob = re.sub(r"\s*[\[\(\{]\s*(?:at|arobase|@)\s*[\]\)\}]\s*|\s+arobase\s+", "@", texte, flags=re.I)
    deob = re.sub(r"\s*[\[\(\{]\s*(?:dot|point)\s*[\]\)\}]\s*", ".", deob, flags=re.I)
    trouves += EMAIL_RX.findall(deob) + EMAIL_RX.findall(h)
    propres = []
    for e in trouves:
        e = urllib.parse.unquote(e).strip().strip(".").lower()
        if EMAIL_RX.fullmatch(e) and not BAD_EMAIL.search(e) and e not in propres:
            propres.append(e)
    return propres


def liens_utiles(html, base):
    out = []
    for href, txt in re.findall(r'<a\s[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
        url = urllib.parse.urljoin(base, href)
        if not url.startswith("http") or domaine(url) != domaine(base):
            continue
        if MOTS_LIENS.search(href) or MOTS_LIENS.search(re.sub(r"<[^>]+>", "", txt)):
            if url not in out:
                out.append(url)
    return out[:5]


def site_correspond(html, s):
    """Pour un site trouvé par recherche : vérifie que c'est bien celui du salon (nom + lieu)."""
    t = norm(re.sub(r"<[^>]+>", " ", html))[:300_000]
    mots = mots_cles(s["nom"])
    nom_ok = not mots or sum(m in t for m in mots) >= max(1, (len(mots) + 1) // 2)
    lieu_ok = bool((s["cp"] and s["cp"] in t) or (s["ville"] and norm(s["ville"]) in t))
    return nom_ok and lieu_ok


def email_depuis_site(site, s, cache, verifier):
    if not site.startswith("http"):
        site = "https://" + site
    cle = site + ("|verif" if verifier else "")
    if cle in cache["sites"]:
        return tuple(cache["sites"][cle])
    base = site if site.endswith("/") else site + "/"
    a_voir, vues, trouve, page, verifie, premiere = [base], set(), "", "", not verifier, True
    dom = domaine(base)
    while a_voir and len(vues) < 8:
        url = a_voir.pop(0)
        if url in vues:
            continue
        vues.add(url)
        try:
            if not robots_ok(url):
                continue
            html, final, ctype = http_get(url)
            time.sleep(1)
        except Exception:
            time.sleep(0.3)
            continue
        if "html" not in ctype:
            continue
        if not verifie and site_correspond(html, s):
            verifie = True
        if premiere:
            a_voir += liens_utiles(html, final) + [urllib.parse.urljoin(base, c) for c in CHEMINS[1:]]
            premiere = False
        ems = emails_dans(html)
        if ems and not trouve:
            ems.sort(key=lambda e: (dom.split(".")[0] not in e, e.split("@")[1].startswith(FREE)))
            trouve, page = ems[0], final
        if trouve and verifie:
            break
    if not verifie:
        trouve, page = "", ""
    cache["sites"][cle] = [trouve, page]
    save_cache(cache)
    return trouve, page


# ------------------------------------------------------------------ fusion
def cle_salon(s):
    m = mots_cles(s["nom"])[:2]
    return (" ".join(m) if m else norm(s["nom"])) + "|" + (s["cp"] or norm(s["ville"]))


def main():
    ap = argparse.ArgumentParser(description="Récolte les contacts publics des toiletteurs")
    ap.add_argument("--dept", nargs="*", default=[], help="départements, ex. 77 75 93")
    ap.add_argument("--sans-sites", action="store_true", help="ne pas lire les sites web")
    ap.add_argument("--sans-annuaire", action="store_true", help="ne pas utiliser l'annuaire officiel")
    ap.add_argument("--fils", type=int, default=6, help="sites lus en parallèle (défaut 6)")
    a = ap.parse_args()
    depts = [d.zfill(2) for d in a.dept]
    cfg, cache = load_config(), load_cache()

    salons = osm_toiletteurs(depts)
    ent = [] if a.sans_annuaire else entreprises(depts)
    connus = {cle_salon(s) for s in salons}
    ajout = [e for e in ent if cle_salon(e) not in connus]
    log(f"Annuaire : {len(ajout)} salons en plus de ceux d'OpenStreetMap")
    tous = salons + ajout

    if not a.sans_sites:
        sans_site = [s for s in tous if not s["email"] and not s["site"]]
        brave = bool(cfg.get("brave_api_key"))
        if brave:
            deja = cache.get("conso_brave", {}).get(mois(), 0)
            log(f"Recherche du site web de {len(sans_site)} salons (API Brave · {deja}/{MAX_PAR_MOIS} recherches utilisées ce mois-ci)…")
        quota = False
        for i, s in enumerate(sans_site, 1):
            r = cache["recherches"].get(cle_recherche(s))
            if r is None and brave and not quota:
                try:
                    r = chercher_site(s, cfg, cache)
                except QuotaAtteint:
                    quota = True
                    log("  Limite gratuite atteinte (ou clé refusée). Relance le mois prochain pour continuer : tout est gardé en cache.")
            if r:
                s["site"], s["site_trouve"] = r, True
            if brave and i % 25 == 0 and not quota:
                log(f"  {i}/{len(sans_site)} · {sum(1 for x in sans_site[:i] if x.get('site'))} sites trouvés")
        if not brave:
            log(f"{len(sans_site)} salons sans site connu. Pour les retrouver, mets ta clé Brave dans {CONFIG} et relance.")
        restant = sum(1 for s in sans_site if cle_recherche(s) not in cache["recherches"])
        if brave and restant:
            log(f"  Encore {restant} salons à rechercher (le mois prochain, avec le nouveau crédit gratuit).")

        a_lire = [s for s in tous if not s["email"] and s["site"]]
        log(f"Lecture de {len(a_lire)} sites web ({a.fils} en parallèle, 1 page/s par site)…")
        fait = [0]

        def travail(s):
            try:
                em, page = email_depuis_site(s["site"], s, cache, s.get("site_trouve", False))
            except Exception:
                em, page = "", ""
            if em:
                s["email"], s["source"] = em, page
            with _verrou:
                fait[0] += 1
                n = fait[0]
            if n % 20 == 0:
                log(f"  {n}/{len(a_lire)} sites lus · {sum(1 for x in a_lire if x['email'])} emails")
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.fils)) as ex:
            list(ex.map(travail, a_lire))

    vus, avec, sans = set(), [], []
    for s in tous:
        e = s["email"].split(";")[0].split(",")[0].strip().lower()
        if e and EMAIL_RX.fullmatch(e) and not BAD_EMAIL.search(e):
            if e not in vus:
                vus.add(e)
                s["email"] = e
                avec.append(s)
        else:
            sans.append(s)

    with open("toiletteurs_emails.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["EMAIL", "NOM_SALON", "VILLE", "CODE_POSTAL", "TELEPHONE", "SITE", "TYPE_ADRESSE", "ORIGINE", "SOURCE"])
        for s in avec:
            typ = "perso/gratuite" if s["email"].split("@")[1].startswith(FREE) else "domaine du salon"
            w.writerow([s["email"], s["nom"], s["ville"], s["cp"], s["tel"], s["site"], typ, s["origine"], s["source"]])
    with open("toiletteurs_sans_email.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["NOM_SALON", "ADRESSE", "CODE_POSTAL", "VILLE", "TELEPHONE", "SITE", "FACEBOOK", "ORIGINE", "SOURCE"])
        for s in sans:
            w.writerow([s["nom"], s["adresse"], s["cp"], s["ville"], s["tel"], s["site"], s["facebook"], s["origine"], s["source"]])
    if ent:
        with open("toiletteurs_entreprises.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["NOM", "RAISON_SOCIALE", "ADRESSE", "CODE_POSTAL", "VILLE", "SIRET", "CREATION"])
            for e in ent:
                w.writerow([e["nom"], e["raison_sociale"], e["adresse"], e["cp"], e["ville"], e["siret"], e["creation"]])

    log("")
    log(f"Terminé : {len(avec)} emails publics, {len(sans)} salons sans email (sur {len(tous)} salons).")
    log("-> toiletteurs_emails.csv · toiletteurs_sans_email.csv · toiletteurs_entreprises.csv")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("\nInterrompu. Relance la même commande : le cache reprend là où ça s'est arrêté.")
        sys.exit(1)
