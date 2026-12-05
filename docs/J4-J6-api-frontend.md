# J4–J6 — API FastAPI, authentification JWT et interface web

Recette du **26 novembre 2026**, branche `feat/ingestion`. Périmètre livré : API `POST /api/query`,
`GET /health`, `POST /auth/login` (JWT HS256, comptes de démonstration), interface React avec
deux vues (connexion, chat). Les vues « documents » et « évaluation » et `GET /api/documents`
sont reportées.

## Résultat et limites

| Contrôle | Résultat |
|---|---|
| Tests API + sécurité (hors réseau) | 38 nouveaux tests, 185 au total, verts |
| Question IT par le rôle `it` (Ollama, `local-A`) | 200, réponse citée `IT-001 | section Connexion`, 35 s |
| Question RH par le rôle `it` | 200, **abstention**, aucun `RH-*` dans `retrieved_doc_ids` |
| Sans jeton / jeton altéré / mauvais mot de passe | 401 JSON avec `trace_id` |
| Route inconnue | 404 JSON avec `trace_id` |
| Frontend servi par l'API | `GET /` → `index.html`, `/health` indique `frontend: true` |

Preuves : `docs/evidence/day4/query_vpn_it.json`, `query_conges_it.json`.
**Limites** : exécution sur un modèle local (Ollama), l'endpoint Azure n'étant pas provisionné ;
la preuve « 5 réponses citées avec `azure:chat` » reste à produire. La vérification visuelle
dans le navigateur n'a pas pu être automatisée (extension non connectée) : à faire à la main
avec la recette ci-dessous. Le jeton est conservé en mémoire : un rafraîchissement renvoie à la
connexion, par choix.

## Points d'entrée

| Méthode | Route | Auth | Réponses |
|---|---|---|---|
| `GET` | `/health/live` | non | 200 `{"status": "ok"}` : le processus répond (sonde de vivacité, `HEALTHCHECK` Docker) |
| `GET` | `/health/ready`, `/health` | non | 200 `{"status": "ok", "frontend": bool}` · 503 `not_ready` si le snapshot est vide. Aucun détail de modèle ni d'index : ce sont des sondes publiques |
| `GET` | `/api/release` | `Authorization: Bearer <jwt>` | 200 `ReleaseResponse` : config servie, version et SHA-256 du snapshot, modèles (dont le modèle réellement servi), empreinte des prompts, `release.json` de l'image validée · 401 |
| `POST` | `/auth/login` | non | 200 `TokenResponse` · 400 corps invalide · 401 identifiants invalides · 429 plus de 10 tentatives/min pour un même compte |
| `POST` | `/api/query` | `Authorization: Bearer <jwt>` | 200 `Answer` (§5.3) · 400 question vide, > 2000 car. ou champ inattendu (`role`) · 401 jeton absent/invalide/expiré · 403 rôle inconnu · 413 corps > 16 Ko · 504 délai dépassé · 500 contrôlé |
| `GET` | `/` | non | interface web si `EKI_FRONTEND_DIR` existe, sinon 404 JSON |

Toute erreur a la forme `{"error", "detail", "trace_id"}` ; l'en-tête `X-Trace-Id` est renvoyé
sur chaque réponse et accepté en entrée (8 à 64 caractères alphanumériques). Les 422 de FastAPI
sont remappés en 400 (§11.1). Les traces d'exception ne sortent jamais du serveur ; le journal
`eki.api` porte le `trace_id`.

## Authentification et rôles

Trois comptes de démonstration : `it`, `rh`, `admin`. Le jeton HS256 (`sub`, `role`, `iat`,
`exp`, `aud=eki-api`, `iss=eki`, durée 60 min) est signé avec `EKI_JWT_SECRET` (≥ 32 caractères).
Le corps de `/api/query` ne transporte **que** la question : le rôle vient du jeton vérifié, et
`acl.allowed_scopes` détermine les périmètres côté serveur. Un rôle inconnu dans un jeton valide
est refusé (403) avant toute recherche. Comparaison des mots de passe en temps constant ; même
401 pour utilisateur inconnu, compte désactivé et mauvais mot de passe.

| Variable | Défaut | Rôle |
|---|---|---|
| `EKI_ENV` | `prod` | `dev` active `it-demo` / `rh-demo` / `admin-demo` ; `prod` désactive tout compte sans mot de passe configuré ; `test` tolère l'absence de secret |
| `EKI_JWT_SECRET` | — | obligatoire hors `test` ; l'application refuse de démarrer sinon |
| `EKI_DEMO_PASSWORD_IT/RH/ADMIN` | — | mots de passe des comptes (Key Vault en production) |
| `EKI_JWT_TTL_MINUTES` | 60 | durée du jeton |
| `EKI_API_REQUEST_TIMEOUT_S` | 30 | délai global par requête → 504 ; 180 conseillé avec Ollama sur CPU |
| `EKI_API_MAX_BODY_BYTES` | 16384 | taille maximale du corps → 413 |
| `EKI_FRONTEND_DIR` | `frontend/dist` | interface servie à `/` si le dossier existe |
| `EKI_CONFIG`, `EKI_PROVIDERS`, `EKI_INDEX_DIR` | — | configuration, profil fournisseur et snapshot pour `eki serve` sans options (Docker) |
| `EKI_CORS_ORIGINS` | vide | CORS désactivé (même origine ; le serveur Vite utilise un proxy) |

## Recette locale (Ollama, sans cloud)

```powershell
$env:EKI_ENV = "dev"; $env:EKI_JWT_SECRET = (python -c "import secrets; print(secrets.token_hex(32))")
$env:EKI_API_REQUEST_TIMEOUT_S = "180"
cd frontend; npm ci; npm run build; cd ..
eki serve --config evaluation/configs/local.yaml --providers evaluation/providers/local.yaml --index data/index/local-A
```

Puis http://127.0.0.1:8000 : connexion `it` / `it-demo`, question « Comment me connecter au
VPN ? » → bandeau « Réponse citée », citation `IT-001`, pied de réponse avec trace, latence,
modèle et index. Question « Quel est le crédit annuel de congés ? » → « Abstention » et, le cas
échéant, « Mode dégradé : … ». Développement avec rechargement : `cd frontend && npm run dev`
(port 5173, proxy vers 8000).

En ligne de commande (envoyer le JSON en UTF-8, par exemple avec Python ou Invoke-RestMethod ;
`curl` sous Git Bash peut altérer les accents) :

```bash
curl -s http://127.0.0.1:8000/health
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/auth/login -H 'content-type: application/json' \
  -d '{"username":"it","password":"it-demo"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -s -X POST http://127.0.0.1:8000/api/query -H "authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"question":"Comment me connecter au VPN ?"}'
```

## Architecture

`backend/eki/runtime.py` est la racine de composition partagée : `load_settings`,
`build_runtime` (snapshot, embedder, BM25, trois étapes LLM, échec fermé sur snapshot/embedder
incohérents) et `answer`. Le CLI (`eki ask`, `eki search`, `eki serve`) et l'API
(`backend/eki/api/`) l'appellent ; l'API ne connaît ni les adaptateurs ni le domaine au-delà de
`Answer` et `Role`. Le runtime est construit une fois au démarrage (`lifespan`), un seul worker
uvicorn : FAISS et BM25 vivent en mémoire.

Frontend `frontend/` : Vite + React + TypeScript, CSS sans framework, ni routeur ni gestion
d'état externe. `src/api/types.ts` reflète `Answer`, `Citation`, `RetrievalTrace`,
`TokenResponse`, `ErrorResponse` ; `npm run typecheck` tourne en CI. La production est servie par
FastAPI (`StaticFiles`) depuis la même image Docker (`Dockerfile` multi-étapes, `eki serve`).

## Suite

J5 : `GET /api/documents` filtré par rôle et vue « documents » ; tests sécurité restants
(injection réelle, fichier invalide). J7 : jeu d'or et RAGAS. J11 : Container App avec sonde
`/health`, `EKI_JWT_SECRET` depuis Key Vault, `EKI_CONFIG=production.yaml`.
