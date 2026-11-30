#!/usr/bin/env python3
"""
Pelage — envoi gratuit de la campagne email aux toiletteurs, depuis une adresse Gmail.

Rien à installer (Python 3.8+). Le mot de passe d'application Gmail est demandé à chaque lancement
et n'est jamais enregistré.

Commandes :
    python envoi_campagne.py test                 # s'envoie l'email à soi-même pour vérifier le rendu
    python envoi_campagne.py envoyer              # envoie le lot du jour (50 max par défaut), reprend où ça s'était arrêté
    python envoi_campagne.py reponses             # lit la boîte Gmail : réponses et « STOP »
    python envoi_campagne.py relancer             # relance (une seule fois) ceux qui n'ont pas répondu après 6 jours
    python envoi_campagne.py bilan                # résumé de la campagne

Fichiers (dans le même dossier) :
    config_campagne.json            réglages (créé au premier lancement)
    toiletteurs_emails.csv          la liste (produite par recolte_toiletteurs.py)
    email-toiletteurs.html          l'email principal
    email-relance.html              l'email de relance
    suivi_envois.csv                ce qui a été envoyé, quand, réponses
    stop.txt                        adresses à ne plus jamais contacter (une par ligne)
"""
import csv, email.utils, getpass, imaplib, json, os, random, re, smtplib, ssl, sys, time
from datetime import datetime, timedelta
from email import message_from_bytes
from email.header import decode_header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import unescape

ICI = os.path.dirname(os.path.abspath(__file__))
os.chdir(ICI)
CONFIG = "config_campagne.json"
LISTE = "toiletteurs_emails.csv"
SUIVI = "suivi_envois.csv"
STOP = "stop.txt"
CHAMPS_SUIVI = ["EMAIL", "NOM_SALON", "VILLE", "ENVOYE_LE", "RELANCE_LE", "REPONSE_LE", "STATUT"]

DEFAUT = {
    "expediteur_nom": "Ton prénom · Pelage",
    "expediteur_email": "ton.adresse@gmail.com",
    "smtp_serveur": "smtp.gmail.com",
    "smtp_port": 465,
    "imap_serveur": "imap.gmail.com",
    "objet": "Tes clients réservent pendant que tu toilettes",
    "objet_relance": "Re : Tes clients réservent pendant que tu toilettes",
    "max_par_jour": 50,
    "pause_min_secondes": 60,
    "pause_max_secondes": 150,
    "jours_avant_relance": 6,
    "fichier_email": "email-toiletteurs.html",
    "fichier_relance": "email-relance.html",
    "adresse_postale": "Ton adresse ou ta ville (obligatoire en prospection)",
}


def dire(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ fichiers
def charger_config():
    if not os.path.exists(CONFIG):
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(DEFAUT, f, ensure_ascii=False, indent=2)
        dire(f"J'ai créé {CONFIG}. Ouvre-le avec le Bloc-notes, mets ton nom et ton adresse Gmail, puis relance.")
        sys.exit(0)
    with open(CONFIG, encoding="utf-8") as f:
        c = {**DEFAUT, **json.load(f)}
    if "ton.adresse" in c["expediteur_email"] or "Ton prénom" in c["expediteur_nom"]:
        dire(f"Remplis d'abord {CONFIG} (ton nom et ton adresse Gmail), puis relance.")
        sys.exit(1)
    return c


def lire_stop():
    if not os.path.exists(STOP):
        return set()
    with open(STOP, encoding="utf-8") as f:
        return {l.strip().lower() for l in f if "@" in l}


def ajouter_stop(adresse):
    if adresse.lower() in lire_stop():
        return
    with open(STOP, "a", encoding="utf-8") as f:
        f.write(adresse.lower() + "\n")


def lire_liste():
    nom = LISTE if os.path.exists(LISTE) else "toiletteurs_emails_brevo.csv"
    if not os.path.exists(nom):
        dire(f"Je ne trouve pas {LISTE}. Lance d'abord la récolte (lancer_recolte_france.bat).")
        sys.exit(1)
    with open(nom, encoding="utf-8-sig") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    vus, propre = set(), []
    for l in lignes:
        e = (l.get("EMAIL") or "").strip().lower()
        if e and "@" in e and e not in vus:
            vus.add(e)
            l["EMAIL"] = e
            propre.append(l)
    return propre


def lire_suivi():
    if not os.path.exists(SUIVI):
        return {}
    with open(SUIVI, encoding="utf-8-sig") as f:
        return {l["EMAIL"]: l for l in csv.DictReader(f, delimiter=";")}


def ecrire_suivi(suivi):
    tmp = SUIVI + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CHAMPS_SUIVI, delimiter=";")
        w.writeheader()
        for l in suivi.values():
            w.writerow({k: l.get(k, "") for k in CHAMPS_SUIVI})
    os.replace(tmp, SUIVI)


# ------------------------------------------------------------------ email
def html_vers_texte(html):
    t = re.sub(r"(?is)<(style|script|head).*?</\1>", "", html)
    t = re.sub(r'(?is)<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', r"\2 (\1)", t)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</h[1-6]>|</tr>", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = unescape(t)
    t = re.sub("[\u034f\u200b\u200c\u200d\ufeff]", "", t).replace("\xa0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n[ \t]+", "\n", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def personnaliser(html, contact, cfg):
    salon = (contact.get("NOM_SALON") or "").strip()
    bonjour = f"Bonjour l'équipe de {salon}," if salon and len(salon) < 50 else "Bonjour,"
    html = html.replace(">Bonjour,<", f">{bonjour}<", 1)
    html = html.replace("{{BONJOUR}}", bonjour).replace("{{NOM_SALON}}", salon or "ton salon")
    pied = (f"Envoyé par {cfg['expediteur_nom']} ({cfg['expediteur_email']}) · {cfg['adresse_postale']}. "
            "Tu reçois ce message parce que tu tiens un salon de toilettage et que ton adresse est publiée pour être contacté. "
            "Pour ne plus recevoir nos messages, réponds simplement « STOP ».")
    html = re.sub(r"Tu reçois ce message parce que tu tiens un salon de toilettage\.[^<]*", pied, html, count=1)
    return html


def construire(cfg, contact, html, objet):
    m = MIMEMultipart("alternative")
    m["From"] = email.utils.formataddr((cfg["expediteur_nom"], cfg["expediteur_email"]))
    m["To"] = contact["EMAIL"]
    m["Subject"] = objet
    m["Date"] = email.utils.formatdate(localtime=True)
    m["Message-ID"] = email.utils.make_msgid(domain=cfg["expediteur_email"].split("@")[1])
    m["List-Unsubscribe"] = f"<mailto:{cfg['expediteur_email']}?subject=STOP>"
    m["Reply-To"] = cfg["expediteur_email"]
    m.attach(MIMEText(html_vers_texte(html), "plain", "utf-8"))
    m.attach(MIMEText(html, "html", "utf-8"))
    return m


def connexion_smtp(cfg, mdp):
    s = smtplib.SMTP_SSL(cfg["smtp_serveur"], cfg["smtp_port"], context=ssl.create_default_context(), timeout=60)
    s.login(cfg["expediteur_email"], mdp)
    return s


def mot_de_passe(cfg):
    dire(f"Mot de passe d'application Gmail pour {cfg['expediteur_email']}")
    dire("(16 lettres, créé sur https://myaccount.google.com/apppasswords — ce n'est PAS ton mot de passe Gmail ; il n'est pas affiché ni enregistré)")
    return getpass.getpass("> ").replace(" ", "")


def lire_fichier(nom):
    if not os.path.exists(nom):
        dire(f"Fichier introuvable : {nom}")
        sys.exit(1)
    with open(nom, encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------ commandes
def cmd_test(cfg):
    html = lire_fichier(cfg["fichier_email"])
    mdp = mot_de_passe(cfg)
    s = connexion_smtp(cfg, mdp)
    contact = {"EMAIL": cfg["expediteur_email"], "NOM_SALON": "Salon Test"}
    s.send_message(construire(cfg, contact, personnaliser(html, contact, cfg), "[TEST] " + cfg["objet"]))
    if os.path.exists(cfg["fichier_relance"]):
        s.send_message(construire(cfg, contact, personnaliser(lire_fichier(cfg["fichier_relance"]), contact, cfg), "[TEST] " + cfg["objet_relance"]))
    s.quit()
    dire(f"Email de test envoyé à {cfg['expediteur_email']}. Regarde-le dans Gmail et sur ton téléphone avant de lancer la campagne.")


def envoyer_lot(cfg, cibles, html_modele, objet, champ_date):
    if not cibles:
        dire("Personne à contacter pour l'instant.")
        return
    dire(f"{len(cibles)} email(s) à envoyer aujourd'hui, une pause de {cfg['pause_min_secondes']} à {cfg['pause_max_secondes']} s entre chaque.")
    mdp = mot_de_passe(cfg)
    suivi = lire_suivi()
    s = connexion_smtp(cfg, mdp)
    envoyes = 0
    try:
        for i, c in enumerate(cibles, 1):
            if c["EMAIL"] in lire_stop():
                continue
            msg = construire(cfg, c, personnaliser(html_modele, c, cfg), objet)
            for essai in range(2):
                try:
                    s.send_message(msg)
                    break
                except (smtplib.SMTPServerDisconnected, smtplib.SMTPSenderRefused):
                    s = connexion_smtp(cfg, mdp)
            else:
                dire("  Gmail refuse d'envoyer pour l'instant : arrêt. Réessaie demain.")
                break
            ligne = suivi.get(c["EMAIL"], {"EMAIL": c["EMAIL"], "NOM_SALON": c.get("NOM_SALON", ""), "VILLE": c.get("VILLE", ""), "STATUT": ""})
            ligne[champ_date] = datetime.now().strftime("%Y-%m-%d %H:%M")
            ligne["STATUT"] = "relancé" if champ_date == "RELANCE_LE" else "envoyé"
            suivi[c["EMAIL"]] = ligne
            ecrire_suivi(suivi)
            envoyes += 1
            dire(f"  [{i}/{len(cibles)}] {c['EMAIL']} ({c.get('NOM_SALON', '')})")
            if i < len(cibles):
                time.sleep(random.uniform(cfg["pause_min_secondes"], cfg["pause_max_secondes"]))
    except smtplib.SMTPDataError as e:
        dire(f"  Gmail a bloqué l'envoi ({e.smtp_code}) : la limite du jour est sans doute atteinte. Reprends demain.")
    except KeyboardInterrupt:
        dire("\n  Interrompu. Tout ce qui est parti est noté : relance la même commande pour continuer.")
    finally:
        try:
            s.quit()
        except Exception:
            pass
    dire(f"Terminé : {envoyes} email(s) envoyé(s).")


def deja_envoyes_aujourdhui(suivi):
    auj = datetime.now().strftime("%Y-%m-%d")
    return sum(1 for l in suivi.values() for k in ("ENVOYE_LE", "RELANCE_LE") if (l.get(k) or "").startswith(auj))


def cmd_envoyer(cfg):
    liste, suivi, stop = lire_liste(), lire_suivi(), lire_stop()
    reste = max(0, int(cfg["max_par_jour"]) - deja_envoyes_aujourdhui(suivi))
    a_faire = [c for c in liste if c["EMAIL"] not in stop and not suivi.get(c["EMAIL"], {}).get("ENVOYE_LE")]
    dire(f"Liste : {len(liste)} adresses · déjà contactées : {sum(1 for l in suivi.values() if l.get('ENVOYE_LE'))} · STOP : {len(stop)} · restantes : {len(a_faire)}")
    if reste == 0:
        dire("Limite du jour atteinte. Reviens demain.")
        return
    envoyer_lot(cfg, a_faire[:reste], lire_fichier(cfg["fichier_email"]), cfg["objet"], "ENVOYE_LE")


def cmd_relancer(cfg):
    suivi, stop = lire_suivi(), lire_stop()
    limite = datetime.now() - timedelta(days=int(cfg["jours_avant_relance"]))
    cibles = []
    for l in suivi.values():
        if l["EMAIL"] in stop or l.get("REPONSE_LE") or l.get("RELANCE_LE") or not l.get("ENVOYE_LE"):
            continue
        if datetime.strptime(l["ENVOYE_LE"], "%Y-%m-%d %H:%M") <= limite:
            cibles.append(l)
    reste = max(0, int(cfg["max_par_jour"]) - deja_envoyes_aujourdhui(suivi))
    dire(f"{len(cibles)} salon(s) à relancer (contactés il y a plus de {cfg['jours_avant_relance']} jours, sans réponse).")
    if reste == 0:
        dire("Limite du jour atteinte. Reviens demain.")
        return
    envoyer_lot(cfg, cibles[:reste], lire_fichier(cfg["fichier_relance"]), cfg["objet_relance"], "RELANCE_LE")


def decode(v):
    out = ""
    for txt, enc in decode_header(v or ""):
        out += txt.decode(enc or "utf-8", errors="replace") if isinstance(txt, bytes) else txt
    return out


def corps_texte(msg):
    if msg.is_multipart():
        for p in msg.walk():
            if p.get_content_type() == "text/plain":
                return p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", errors="replace")
        for p in msg.walk():
            if p.get_content_type() == "text/html":
                return html_vers_texte(p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", errors="replace"))
        return ""
    return (msg.get_payload(decode=True) or b"").decode(msg.get_content_charset() or "utf-8", errors="replace")


def est_un_stop(objet, corps):
    premiere = "\n".join(l for l in corps.splitlines() if l.strip() and not l.lstrip().startswith(">"))[:300]
    return bool(re.search(r"\b(stop|désinscri|desinscri|unsubscribe|ne plus recevoir|retirez-moi|supprimez)\b", objet + " " + premiere, re.I))


def cmd_reponses(cfg):
    suivi = lire_suivi()
    if not suivi:
        dire("Aucun envoi pour l'instant.")
        return
    mdp = mot_de_passe(cfg)
    m = imaplib.IMAP4_SSL(cfg["imap_serveur"])
    m.login(cfg["expediteur_email"], mdp)
    m.select("INBOX", readonly=True)
    depuis = (datetime.now() - timedelta(days=60)).strftime("%d-%b-%Y")
    _, ids = m.search(None, f'(SINCE "{depuis}")')
    nouveaux, stops = 0, 0
    for num in ids[0].split():
        _, data = m.fetch(num, "(BODY.PEEK[])")
        msg = message_from_bytes(data[0][1])
        de = email.utils.parseaddr(msg.get("From"))[1].lower()
        if de not in suivi:
            continue
        objet, corps = decode(msg.get("Subject")), corps_texte(msg)
        l = suivi[de]
        if est_un_stop(objet, corps):
            if l.get("STATUT") != "STOP":
                ajouter_stop(de)
                l["STATUT"], stops = "STOP", stops + 1
                dire(f"  STOP : {de}")
        elif not l.get("REPONSE_LE"):
            l["STATUT"], nouveaux = "a répondu", nouveaux + 1
            dire(f"  Réponse de {de} ({l.get('NOM_SALON', '')}) : « {corps.strip()[:120]} »")
        if not l.get("REPONSE_LE"):
            d = email.utils.parsedate_to_datetime(msg.get("Date")) if msg.get("Date") else datetime.now()
            l["REPONSE_LE"] = d.strftime("%Y-%m-%d %H:%M")
    m.logout()
    ecrire_suivi(suivi)
    dire(f"Terminé : {nouveaux} nouvelle(s) réponse(s), {stops} nouveau(x) STOP (ajoutés à {STOP}, ils ne seront plus jamais contactés).")
    if nouveaux:
        dire("Pense à répondre à ceux qui ont écrit : c'est là que se font les inscriptions !")


def cmd_bilan(cfg):
    liste, suivi, stop = lire_liste(), lire_suivi(), lire_stop()
    env = sum(1 for l in suivi.values() if l.get("ENVOYE_LE"))
    rel = sum(1 for l in suivi.values() if l.get("RELANCE_LE"))
    rep = sum(1 for l in suivi.values() if l.get("STATUT") == "a répondu")
    dire(f"Adresses dans la liste : {len(liste)}")
    dire(f"Contactés : {env}  ·  relancés : {rel}  ·  ont répondu : {rep}  ·  STOP : {len(stop)}")
    dire(f"Encore à contacter : {len([c for c in liste if c['EMAIL'] not in stop and c['EMAIL'] not in suivi])}")
    if env:
        dire(f"Taux de réponse : {100 * rep / env:.1f} %")


def main():
    cmds = {"test": cmd_test, "envoyer": cmd_envoyer, "reponses": cmd_reponses, "réponses": cmd_reponses, "relancer": cmd_relancer, "bilan": cmd_bilan}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        dire(__doc__)
        sys.exit(0)
    cfg = charger_config()
    try:
        cmds[sys.argv[1]](cfg)
    except smtplib.SMTPAuthenticationError:
        dire("Gmail refuse la connexion : vérifie l'adresse dans config_campagne.json et utilise un MOT DE PASSE D'APPLICATION (pas ton mot de passe habituel).")
    except imaplib.IMAP4.error as e:
        dire(f"Connexion à la boîte Gmail refusée ({e}). Vérifie le mot de passe d'application et qu'IMAP est activé dans Gmail.")


if __name__ == "__main__":
    main()
