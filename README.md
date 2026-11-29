# 🐾 Pelage

**L'agenda des toiletteurs.** Chaque chien mérite toute ton attention, l'agenda c'est pour nous.

Site de réservation en ligne pour salons de toilettage canin, avec carte France, dashboard toiletteur, dashboard admin, système de parrainage et connexion Google.

## 🚀 Démo en ligne

Une fois GitHub Pages activé (voir ci-dessous) : **https://swdrms-dev.github.io/pelage/**

## 📂 Structure

Site statique (HTML + JS + CSS, pas de build), pensé pour un hébergement simple.

| Fichier            | Rôle                                                          |
|--------------------|---------------------------------------------------------------|
| `index.html`       | Recherche d'un toiletteur · carte France, géoloc, filtres     |
| `connexion.html`   | Inscription/connexion email + Google OAuth, code parrainage   |
| `pro.html`         | Dashboard toiletteur (agenda, clients, prestations, parrainage, abo) |
| `admin.html`       | Dashboard admin plateforme (MRR, inscrits, courbe, top parrains) |
| `cgu.html`         | CGU + CGV + mentions légales + RGPD + cookies                 |
| `shared.js`        | SDK Supabase + CSS commun                                     |
| `leaflet.css`      | Carte Leaflet (inlined)                                       |

## 🔌 Stack

- **Front** : HTML/JS vanilla, modules ES, Leaflet 1.9.4 (carte) + OpenStreetMap (tuiles)
- **Back / DB / auth** : [Supabase](https://supabase.com) (projet `cncjihvrhkprqwbbyxst`)
- **Paiements** : Stripe (à brancher)
- **Géocodage** : API publique de data.gouv.fr (gratuit, pas de clé)

## ⚙️ Activer GitHub Pages (2 min)

1. Repo → **Settings** → **Pages**
2. **Source** : Deploy from a branch
3. **Branch** : `main` / `/ (root)` → **Save**
4. Attendre 1 minute → l'URL `https://swdrms-dev.github.io/pelage/` s'affiche

## 🔐 Configurer l'authentification Google

### Dans Google Cloud Console

1. [console.cloud.google.com](https://console.cloud.google.com) → nouveau projet "Pelage"
2. **APIs & Services → Credentials → Create credentials → OAuth client ID**
3. Type : **Web application**
4. **Authorized redirect URIs** → ajouter :
   ```
   https://cncjihvrhkprqwbbyxst.supabase.co/auth/v1/callback
   ```
5. Noter **Client ID** et **Client Secret**

### Dans Supabase

6. [Dashboard Supabase](https://supabase.com/dashboard/project/cncjihvrhkprqwbbyxst) → **Authentication → Providers → Google** → Enable
7. Coller Client ID + Client Secret → **Save**
8. **Authentication → URL Configuration → Redirect URLs** → ajouter :
   ```
   https://swdrms-dev.github.io/pelage/**
   https://swdrms-dev.github.io/pelage/connexion.html
   ```

## 💳 Configurer Stripe (quand prêt)

1. [stripe.com](https://stripe.com) → mode **test**
2. **Products → Add product** → "Abonnement Pelage Toiletteur", 29 €/mois récurrent, trial 30 jours
3. **Developers → API keys** → copier `pk_test_…` et `sk_test_…`
4. **Developers → Webhooks** → endpoint : `https://cncjihvrhkprqwbbyxst.supabase.co/functions/v1/stripe-webhook`
5. Événements : `customer.subscription.created/updated/deleted`, `invoice.payment_succeeded/failed`
6. L'edge function Supabase sera livrée dans un prochain commit

## 🗄️ Base de données Supabase

Schéma `pelage` déjà créé avec ses tables :

- `profiles` — comptes (client / toiletteur / admin) + code de parrainage auto
- `salons` — 47 salons seedés dans toute la France
- `prestations` — formules d'un salon (S / M / L prix et durée)
- `chiens` — fiche chien du client
- `reservations` — RDV
- `abonnements` — état Stripe du salon
- `parrainages` — codes utilisés, récompenses
- `avis` — notes clients
- `events` — log temps réel (pour le dashboard admin)

Row-level security activée partout. Détails de la structure : voir les migrations dans l'historique Supabase.

## 🤝 Système de parrainage

- Chaque profil reçoit un code à 6 caractères à l'inscription (trigger auto)
- Un toiletteur peut partager son code via SMS, email, WhatsApp depuis `pro.html`
- Un filleul qui s'inscrit avec ce code :
  - Obtient **60 jours** d'essai au lieu de 30
  - Fait gagner **30 jours offerts** au parrain quand son abonnement devient payant

## 📬 Flyer imprimable

Deux versions du flyer à glisser dans les boîtes aux lettres des toiletteurs disponibles dans les deliverables de la conversation d'origine :
- Version sobre (PDF A4)
- Version avec personnages 3D de la vidéo de pres

## 📝 Licence

Code privé © 2026 Pelage. Tous droits réservés.
