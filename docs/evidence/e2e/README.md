# Parcours d'intégration navigateur (Playwright) — 6 décembre 2026

`tests/e2e/test_journeys.py` pilote Chromium sur le vrai frontend (`frontend/dist`) servi par la
vraie API (FastAPI + uvicorn, port local). Embeddings simulés et modèle scripté : aucun appel Azure.
Le modèle cite toujours le même document ; ce qui est testé est tout le reste : formulaire de
connexion et jeton, filtrage des périmètres côté serveur, validation des citations, affichage.

| Parcours | Attendu | Capture |
|---|---|---|
| `it` : connexion → question VPN | « Réponse citée », source `IT-001` | `*_1-connecte.png`, `*_2-reponse-citee.png` |
| `rh` : même question, même modèle | « Abstention », ni `IT-001` ni texte IT affiché | `*_abstention-role-rh.png` |
| `admin` : mauvais mot de passe | message d'erreur, pas de session | `*_mot-de-passe-refuse.png` |
| `admin` : réindexation | avant : abstention ; après ingestion de `IT-099` et redémarrage sur le nouveau snapshot : réponse citée `IT-099` | `*_1-avant-reindexation.png`, `*_2-apres-reindexation.png` |

Résultat : 4/4 réussis (`4 passed in 3.9s`). Les captures sont horodatées dans leur nom.

Rejouer :

```bash
pip install -e "backend[e2e]" && playwright install chromium
cd frontend && npm ci && npm run build && cd ..
cd backend && EKI_E2E=1 EKI_E2E_SCREENSHOTS=../docs/evidence/e2e pytest -q -c pyproject.toml ../tests/e2e
```

Les parcours tournent à part (`EKI_E2E=1`) : l'API synchrone de Playwright garde une boucle
asyncio active pour toute la session, ce qui casserait les autres tests. Le parcours
« CI → déploiement » est prouvé par les exécutions GitHub Actions *Release* et le déploiement
Ansible par digest (`docs/RUNBOOK.md` §5.1), pas par le navigateur.
