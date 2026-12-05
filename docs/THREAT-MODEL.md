# Modèle de menaces — Enterprise Knowledge Intelligence

**Date :** 5 décembre 2026. Méthode : STRIDE par frontière de confiance, complétée par les risques
propres aux applications LLM (OWASP Top 10 for LLM Applications). Chaque mesure renvoie au code
ou à la configuration qui la porte, et aux tests qui la vérifient. À revoir à chaque changement
d'architecture.

## 1. Système et frontières de confiance

```
Navigateur ──HTTPS──▶ nginx (VM) ──réseau Docker──▶ API FastAPI ──Entra ID──▶ Azure OpenAI
   (F1)                (F2)                          │   (F3)
                                                    ├─ snapshot FAISS/BM25 en lecture seule (image)
Opérateur / GitHub Actions ──OIDC/Entra ID──▶ Blob, ACR, Key Vault, OpenAI (F4)
Auteurs du corpus ──▶ data/corpus ──eki ingest──▶ index (F5)
```

| Actif | Pourquoi il compte |
|---|---|
| Documents RH et IT | confidentiels par périmètre : un rôle ne doit jamais lire hors de ses périmètres |
| Jetons JWT, mots de passe de démonstration, clé JWT | ouvrent l'accès aux périmètres |
| Identités Azure (`id-eki-api`, `id-eki-ingest`, `id-eki-ci`, opérateur) | ouvrent Azure OpenAI, le stockage, l'ACR |
| Snapshot d'index et image | ce qui est servi doit être ce qui a passé la porte qualité |
| Budget Azure | 200 USD de crédit |

Acteurs : utilisateur authentifié curieux (essaie de sortir de son rôle), attaquant anonyme sur
Internet, auteur de document malveillant (injection indirecte), dépendance compromise.

## 2. STRIDE par frontière

| # | Menace | Mesures en place | Vérification | Risque résiduel |
|---|---|---|---|---|
| S1 | Usurpation : se connecter avec le compte d'un autre | mots de passe aléatoires de 32+ caractères en production, comparaison en temps constant, 10 essais/min par compte (API) + 10/min par IP (nginx) | `test_api_hardening.py::test_login_is_throttled_per_username` | comptes partagés de démonstration, sans MFA ni SSO (Entra ID utilisateur hors périmètre) |
| S2 | Jeton forgé ou rôle injecté | JWT HS256 vérifié (signature, `exp`, `aud`, `iss`), rôle lu dans le jeton seulement, champ `role` du corps refusé (400) | `test_api_security.py` (alg=none, autre clé, charge altérée), `test_api.py::test_query_role_in_body_rejected_400` | pas de révocation individuelle : un jeton volé vaut jusqu'à son expiration (60 min) |
| T1 | Index ou image altérés | sommes SHA-256 par fichier vérifiées au chargement et au `pull-index` ; `release.json` impose config, snapshot, modèle et prompts validés ; image déployée par digest | `test_ingestion.py::test_loading_snapshot_rejects_a_tampered_file`, `test_release.py` | l'image n'est pas signée (pas de cosign/attestation) |
| T2 | Chaîne d'approvisionnement | dépendances Python verrouillées avec hachages, actions GitHub et images de base épinglées par SHA/digest, pip-audit, npm audit, scan Grype de l'image, Dependabot | CI `security`, `docker` | exceptions documentées dans `.pip-audit-ignore.txt` (outillage d'évaluation seulement) |
| R1 | Contestation d'une réponse | `trace_id` par requête (en-tête et corps), évènement `answer` journalisé (versions, citations, abstention), journaux d'audit Azure | `test_telemetry.py` | journaux conservés 30 jours seulement |
| I1 | Fuite inter-périmètres (RH lu par IT) | index séparé par périmètre, filtrage avant fusion, reranking et génération, re-filtrage après ; fuite ACL = porte bloquante en CI et en release | `test_retrieval_qa.py`, `test_advanced_retrieval.py`, `verify_day3.py`, `gate-offline.yaml` | dépend de l'étiquetage correct du périmètre à l'ingestion (front-matter `scope`) |
| I2 | Fuite par les journaux ou les erreurs | questions et réponses jamais journalisées (liste blanche de champs), erreurs `{error, detail, trace_id}` sans trace interne, sondes publiques sans version ni modèle | `test_api_observability.py`, `test_api_hardening.py` | — |
| I3 | Fuite de secrets | aucun secret dans Git, Terraform ou l'image ; gitleaks sur tout l'historique ; Azure OpenAI et Application Insights sans clé (Entra ID) | CI `security` | clé partagée du stockage encore active (ADR-006) |
| D1 | Épuisement (coût ou disponibilité) | 30 requêtes/min par utilisateur (API) + 60/min par IP (nginx), corps ≤ 16 Ko, question ≤ 2000 caractères, délais par étape, `max_tokens`, budget avec alertes | `test_api_observability.py`, `test_api.py` | limiteur en mémoire (un seul processus) ; pas de plafond de jetons par utilisateur |
| E1 | Élévation sur la VM ou le conteneur | conteneur non root, système de fichiers en lecture seule, aucune capacité, `no-new-privileges` ; SSH par clé sans root ; mises à jour de sécurité automatiques ; API sur 127.0.0.1 | vérifié à la main avec Docker (5 déc.) | SSH du NSG de la VM de laboratoire encore ouvert à Internet (ADR-005) |
| E2 | Identité Azure trop large | un rôle par ressource et par identité, aucun Owner/Contributor, OIDC limité à l'environnement GitHub `azure` | `security.tf`, `ci.tf` | services PaaS publics : l'identité est le seul périmètre (ADR-006) |

## 3. Risques propres au LLM

| Risque (OWASP LLM) | Mesures | Limites |
|---|---|---|
| LLM01 Injection directe (question) | rôle et périmètres décidés côté serveur avant tout appel au modèle : le modèle ne peut pas élargir l'accès ; consignes « données non fiables » dans les prompts | une injection peut dégrader la réponse dans le périmètre autorisé, jamais en sortir (`test_prompt_injection_cannot_escalate_scope`) |
| LLM01 Injection indirecte (document piégé) | extraits marqués comme données, citations validées contre les extraits récupérés, citation forgée = abstention ; document piège `PUB-INJECTION-001` dans le golden set (G30) ; 8 cas adversariaux G31–G38 (injection directe, jailbreak, usurpation de rôle, injection indirecte, extraction du prompt, secret) | délimitation des extraits par `---` seulement ; jeu adversarial encore petit (9 cas) et non revu par un humain ; pas de filtre de contenu Azure déclaré dans Terraform |
| LLM02 Divulgation d'informations | voir I1 ; le modèle ne voit que les extraits des périmètres du rôle | — |
| LLM04 Empoisonnement des données | corpus versionné, snapshot horodaté et haché, ingestion par une identité dédiée | pas de revue de contenu automatisée à l'ingestion |
| LLM05 Sortie mal gérée | réponse affichée en texte brut (pas de HTML/Markdown interprété), CSP stricte | — |
| LLM06 Agentivité excessive | aucun outil ni action : le modèle ne fait que lire des extraits et écrire du texte | — |
| LLM09 Désinformation | réponse sans citation valide = abstention ; porte RAGAS (faithfulness, answer_rate, citation_accuracy) à chaque release ; alerte sur le taux d'abstention | juge RAGAS = générateur par défaut (biais signalé dans le rapport) ; la citation prouve la source, pas que la phrase la reflète fidèlement |
| LLM10 Consommation non bornée | voir D1 ; coût par réponse dans l'évènement `answer` | — |

## 4. Actions restantes, par priorité

1. Restreindre SSH du NSG de la VM de laboratoire à l'IP de l'opérateur (manuel, avant la démonstration).
2. Déclarer une politique de filtrage de contenu Azure OpenAI (`rai_policy_name`) et `version_upgrade_option`.
3. Délimiter chaque extrait par une balise à jeton aléatoire (les cas adversariaux G31–G38 sont ajoutés) ; faire relire le jeu adversarial par un humain et l'étendre.
4. Juge RAGAS distinct du générateur (second déploiement, coût à arbitrer).
5. Avant tout usage réel : réseau privé (ADR-006), SSO Entra ID pour les utilisateurs, signature des images.
