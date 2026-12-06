# Test de charge léger (Locust) — 6 décembre 2026, 02:43–02:45

Cible : la démonstration publique (VM, release `af71710`, configuration `production`, Azure OpenAI
`gpt-4.1-mini`). Script : `tests/load/locustfile.py`. 4 utilisateurs (it, rh, admin, it), montée
0,5 utilisateur/s, 2 minutes, une question du golden set du rôle toutes les 8 à 15 s. Ce volume
reste sous toutes les limites (30 questions/min par utilisateur, 60 appels API/min et 10
connexions/min par IP) : un 429 aurait été une anomalie.

| Requête | Nombre | Échecs | Médiane | p95 | Max |
|---|---|---|---|---|---|
| `POST /api/query` (it) | 15 | 0 | 3,4 s | 5,5 s | 5,5 s |
| `POST /api/query` (rh) | 8 | 0 | 3,9 s | 4,0 s | 4,0 s |
| `POST /api/query` (admin) | 7 | 0 | 3,8 s | 4,1 s | 4,1 s |
| `POST /auth/login` | 4 | 0 | 0,5 s | 0,5 s | 0,5 s |
| `GET /health/ready` | 3 | 0 | 0,1 s | 0,1 s | 0,1 s |
| **Total** | **37** | **0** | 3,4 s | 4,6 s | 5,5 s |

Lecture :
- aucune erreur, aucun 429 ; latence des questions p95 ≈ 5 s, sous le SLO de 15 s
  (`docs/RUNBOOK.md` §2) et cohérente avec la porte de release (p95 5,5 s) ;
- débit faible (0,3 requête/s) : c'est un test de fumée sous charge, pas une mesure de capacité.
  La VM B1s et le quota Azure OpenAI (50k jetons/min) bornent la capacité réelle ; une montée en
  charge passerait par plusieurs réplicas (Container Apps) et un limiteur partagé (Redis) ;
- coût : 30 réponses, environ 0,03 USD de jetons (~1 400 jetons par réponse au tarif gpt-4.1-mini).

Fichiers : `locust_stats.csv` (synthèse), `locust_stats_history.csv` (série temporelle),
`locust_failures.csv` / `locust_exceptions.csv` (vides), `locust.html` (rapport graphique).
Les mots de passe sont lus dans l'environnement au lancement et n'apparaissent dans aucun fichier.
