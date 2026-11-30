#!/usr/bin/env python3
"""
Pelage — récolte des contacts publics de salons de toilettage en France.

Sources (légales, ouvertes) :
  1. OpenStreetMap (Overpass) : commerces « shop=pet_grooming » avec nom, adresse, site, téléphone, email.
  2. Site web de chaque salon : email de contact affiché publiquement (accueil, page contact, mentions légales).
  3. API Recherche d'entreprises (data.gouv.fr) : salons déclarés (adresse, SIRET) — sans email, pour les flyers.

Ne fait AUCUNE recherche Google (interdit par leurs conditions).
Respecte robots.txt, 1 requête par seconde et par site, s'identifie clairement.

Utilisation (Python 3.8+, rien à installer) :
    python3 recolte_toiletteurs.py                 # toute la France
    python3 recolte_toiletteurs.py --dept 77 75    # seulement ces départements
    python3 recolte_toiletteurs.py --sans-sites    # n'explore pas les sites web (plus rapide)

Résultats dans le dossier courant :
    toiletteurs_emails.csv   -> la liste pour envoi_campagne.py
    toiletteurs_sans_email.csv     -> salons sans email public (flyers, téléphone)
    toiletteurs_entreprises.csv    -> annuaire officiel des salons déclarés (flyers)
    .cache_recolte.json            -> cache pour reprendre là où ça s'est arrêté
"""
import argparse, csv, json, os, re, sys, time, urllib.parse, urllib.request, urllib.robotparser
from html import unescape

UA = "PelageBot/1.0 (+https://swdrms-dev.github.io/Pelage/ ; contacts professionnels publics)"
CACHE = ".cache_recolte.json"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
ENTREPRISES = "https://recherche-entreprises.api.gouv.fr/search"
PAGES_CONTACT = ["", "contact", "contact/", "nous-contacter", "contactez-nous", "mentions-legales", "mentions-legales/"]
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
BAD_EMAIL = re.compile(r"(example|exemple|domain|sentry|wixpress|wix\.com|godaddy|\.png|\.jpg|\.webp|\.gif|\.svg|@2x|noreply|no-reply|ovh\.net|o2switch|jimdo|squarespace|wordpress|cloudflare)", re.I)
FREE = ("gmail.", "hotmail.", "yahoo.", "outlook.", "live.", "orange.fr", "wanadoo.fr", "free.fr", "sfr.fr", "laposte.net", "icloud.", "neuf.fr", "bbox.fr")


def log(*a):
    msg = " ".join(str(x) for x in a)
    print(msg, flush=True)
    try:
        with open("recolte_log.txt", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def load_cache():
    if os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as f:
            return json.load(f)
    return {"sites": {}}


def save_cache(c):
    tmp = CACHE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, CACHE)


def http_get(url, timeout=15, maxbytes=400_000, data=None, accept="text/html,*/*"):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": accept, "Accept-Language": "fr"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type", "")
        raw = r.read(maxbytes)
        enc = "utf-8"
        m = re.search(r"charset=([\w\-]+)", ctype)
        if m:
            enc = m.group(1)
        return raw.decode(enc, errors="replace"), r.geturl(), ctype


# ---------------------------------------------------------------- 1. OpenStreetMap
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
            log(f"  échec ({e}), on essaie un autre serveur")
    else:
        raise SystemExit(f"OpenStreetMap injoignable : {last}")
    out = []
    for e in els:
        t = e.get("tags", {})
        nom = t.get("name") or t.get("brand")
        if not nom:
            continue
        lat = e.get("lat") or e.get("center", {}).get("lat")
        lon = e.get("lon") or e.get("center", {}).get("lon")
        cp = t.get("addr:postcode", "")
        if depts and cp and not any(cp.startswith(d) for d in depts):
            continue
        out.append({
            "nom": nom.strip(),
            "adresse": " ".join(x for x in [t.get("addr:housenumber", ""), t.get("addr:street", "")] if x).strip(),
            "cp": cp, "ville": t.get("addr:city", ""),
            "tel": t.get("phone") or t.get("contact:phone") or "",
            "site": t.get("website") or t.get("contact:website") or t.get("url") or "",
            "email": (t.get("email") or t.get("contact:email") or "").strip(),
            "facebook": t.get("contact:facebook") or "",
            "lat": lat, "lon": lon, "osm": f"https://www.openstreetmap.org/{e['type']}/{e['id']}",
        })
    log(f"  {len(out)} salons trouvés sur OpenStreetMap")
    return out


# ---------------------------------------------------------------- 2. Sites web
_robots = {}


def robots_ok(url):
    p = urllib.parse.urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            txt, _, _ = http_get(base + "/robots.txt", timeout=8, maxbytes=100_000)
            rp.parse(txt.splitlines())
        except Exception:
            rp = None  # pas de robots.txt : autorisé
        _robots[base] = rp
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(UA, url)


def emails_dans(html):
    html = unescape(html)
    trouves = re.findall(r"mailto:([^\"'?>\s]+)", html, re.I) + EMAIL_RX.findall(html)
    propres = []
    for e in trouves:
        e = urllib.parse.unquote(e).strip().strip(".").lower()
        if EMAIL_RX.fullmatch(e) and not BAD_EMAIL.search(e) and e not in propres:
            propres.append(e)
    return propres


def email_depuis_site(site, cache):
    if not site:
        return "", ""
    if not site.startswith("http"):
        site = "https://" + site
    if site in cache["sites"]:
        return tuple(cache["sites"][site])
    trouve, page = "", ""
    dom = urllib.parse.urlparse(site).netloc.replace("www.", "")
    for chemin in PAGES_CONTACT:
        url = urllib.parse.urljoin(site if site.endswith("/") else site + "/", chemin)
        try:
            if not robots_ok(url):
                continue
            html, final, ctype = http_get(url)
            time.sleep(1)
            if "html" not in ctype:
                continue
            ems = emails_dans(html)
            if ems:
                # on préfère une adresse du domaine du salon, sinon la première
                ems.sort(key=lambda e: (dom.split(".")[0] not in e, e.split("@")[1].startswith(FREE)))
                trouve, page = ems[0], final
                break
        except Exception:
            time.sleep(0.5)
            continue
    cache["sites"][site] = [trouve, page]
    save_cache(cache)
    return trouve, page


# ---------------------------------------------------------------- 3. Annuaire officiel
def entreprises(depts, max_pages=40):
    res = []
    for d in (depts or [None]):
        for page in range(1, max_pages + 1):
            params = {"q": "toilettage", "activite_principale": "96.09Z", "etat_administratif": "A", "per_page": 25, "page": page}
            if d:
                params["departement"] = d
            try:
                txt, _, _ = http_get(ENTREPRISES + "?" + urllib.parse.urlencode(params), accept="application/json")
            except Exception as e:
                log(f"  annuaire : arrêt page {page} ({e})")
                break
            data = json.loads(txt)
            for r in data.get("results", []):
                s = r.get("siege", {}) or {}
                res.append({"nom": r.get("nom_complet", ""), "siret": s.get("siret", ""), "adresse": s.get("adresse", ""),
                            "cp": s.get("code_postal", ""), "ville": s.get("libelle_commune", ""), "creation": r.get("date_creation", "")})
            if page >= data.get("total_pages", 0):
                break
            time.sleep(0.25)  # l'API autorise 7 requêtes par seconde
    log(f"  {len(res)} entreprises de toilettage déclarées")
    return res


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Récolte les contacts publics des toiletteurs (OpenStreetMap + sites + annuaire officiel)")
    ap.add_argument("--dept", nargs="*", default=[], help="départements, ex. 77 75 93")
    ap.add_argument("--sans-sites", action="store_true", help="ne pas explorer les sites web")
    ap.add_argument("--sans-annuaire", action="store_true", help="ne pas interroger l'annuaire officiel")
    a = ap.parse_args()
    depts = [d.zfill(2) for d in a.dept]
    cache = load_cache()

    salons = osm_toiletteurs(depts)
    if not a.sans_sites:
        a_explorer = [s for s in salons if not s["email"] and s["site"]]
        log(f"Sites web : {len(a_explorer)} à explorer (1 requête par seconde, ça peut prendre un moment)…")
        for i, s in enumerate(a_explorer, 1):
            em, page = email_depuis_site(s["site"], cache)
            if em:
                s["email"], s["source_email"] = em, page
            if i % 10 == 0:
                log(f"  {i}/{len(a_explorer)} sites explorés")
    for s in salons:
        s.setdefault("source_email", s["osm"] if s["email"] else "")

    vus, avec, sans = set(), [], []
    for s in salons:
        e = s["email"].split(";")[0].strip().lower()
        if e and e not in vus and EMAIL_RX.fullmatch(e):
            vus.add(e)
            s["email"] = e
            avec.append(s)
        elif not e:
            sans.append(s)

    with open("toiletteurs_emails.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["EMAIL", "NOM_SALON", "VILLE", "CODE_POSTAL", "TELEPHONE", "SITE", "TYPE_ADRESSE", "SOURCE"])
        for s in avec:
            typ = "perso/gratuite" if s["email"].split("@")[1].startswith(FREE) else "domaine du salon"
            w.writerow([s["email"], s["nom"], s["ville"], s["cp"], s["tel"], s["site"], typ, s["source_email"]])
    with open("toiletteurs_sans_email.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["NOM_SALON", "ADRESSE", "CODE_POSTAL", "VILLE", "TELEPHONE", "SITE", "FACEBOOK", "OSM"])
        for s in sans:
            w.writerow([s["nom"], s["adresse"], s["cp"], s["ville"], s["tel"], s["site"], s["facebook"], s["osm"]])

    if not a.sans_annuaire:
        log("Annuaire officiel des entreprises…")
        ent = entreprises(depts)
        with open("toiletteurs_entreprises.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["NOM", "ADRESSE", "CODE_POSTAL", "VILLE", "SIRET", "CREATION"])
            for e in ent:
                w.writerow([e["nom"], e["adresse"], e["cp"], e["ville"], e["siret"], e["creation"]])

    log("")
    log(f"Terminé : {len(avec)} emails publics trouvés, {len(sans)} salons sans email.")
    log("-> toiletteurs_emails.csv   (liste pour l'envoi)")
    log("-> toiletteurs_sans_email.csv     (flyers / téléphone)")
    if not a.sans_annuaire:
        log("-> toiletteurs_entreprises.csv    (annuaire officiel, pour les flyers)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("\nInterrompu. Relance la même commande : le cache reprend là où ça s'est arrêté.")
        sys.exit(1)
