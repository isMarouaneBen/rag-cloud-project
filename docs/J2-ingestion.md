# J2 — Corpus et ingestion Azure OpenAI

Recette du **26 novembre 2026**, branche `codex/day2-ingestion-openai`, basée sur
`origin/amine-branch` au commit `0110c0a` (Terraform + Ansible).

## Résultat et limites

Les 14 documents synthétiques d'**Atlas Nova Services** sont livrés, inventoriés et parsables.
La recette CLI hors réseau accepte 14 documents, sans exclusion inattendue, et construit
35 chunks. Une seconde ingestion sur copie temporaire exclut exactement le fichier vide
et le doublon, sans modifier les documents ou le nombre de chunks acceptés.

| Périmètre | Documents | Chunks en configuration A |
|---|---:|---:|
| public | 7 | 16 |
| it | 4 | 10 |
| rh | 3 | 9 |
| Total | 14 | 35 |

**La recette Azure réelle reste à exécuter.** Aucun endpoint déployé, état Terraform ou
fichier `infra/generated/outputs.json` n'est disponible dans cette copie du dépôt ; aucune
variable Azure n'était configurée et Azure CLI n'était pas disponible dans le PATH.
Aucune ressource cloud n'a été provisionnée par ce travail. La preuve hors réseau utilise
`fake:hashed-bow` (64 dimensions), exclusivement dans des dossiers temporaires : elle ne
crée pas un faux index Azure dans `data/index/A` et ne mesure pas la qualité sémantique.

## Décisions techniques appliquées

ADR-002 remplace les choix Ollama du cadrage initial. Terraform provisionne les ressources
et Ansible orchestre leur cycle de vie. L'ingestion locale lit encore `data/corpus` ; l'accès
Blob est prévu en J11. Aucun changement au code Terraform/Ansible n'est nécessaire pour J2.

| Paramètre | Valeur cible |
|---|---|
| Chat | `azure:chat` → déploiement Terraform `chat`, gpt-4.1-mini |
| Embeddings | `azure:embeddings` → déploiement Terraform `embeddings`, text-embedding-3-small |
| Dimensions Azure | 1536, vecteurs normalisés L2 |
| Authentification | Entra ID, `DefaultAzureCredential`, scope Cognitive Services |
| API Azure | `2024-10-21`, comme le smoke test Ansible |
| Configuration A | 450 mots par chunk, chevauchement 50 mots, top-k 3 |
| Configuration B | 700 mots par chunk, chevauchement 100 mots, top-k 5 |
| Région IaC | germanywestcentral |

Les deux configurations et les valeurs par défaut ciblent Azure. Les adaptateurs historiques
restent disponibles dans le code mais aucun repli Ollama n'est utilisé. L'adaptateur Azure
contrôle l'ordre des réponses, la dimension, les valeurs finies et les normes non nulles.
Les clients chat et embeddings utilisent un fournisseur de jetons renouvelables ; une clé
Azure OpenAI présente dans l'environnement n'est pas utilisée. La version minimale du SDK
OpenAI est 3.57, dont ce comportement est vérifié par les tests de transport sans réseau.
Les secrets et les jetons ne sont ni affichés ni inscrits dans la preuve.

## Endpoint et connexion à l'infrastructure

Le nom est défini dans `infra/terraform/locals.tf` : `aoai-${project}-${suffix}`.
Avec le projet `eki`, le format attendu est :

```text
https://aoai-eki-<generated-suffix>.openai.azure.com/
```

Ce format est un **gabarit**, pas un endpoint provisionné. Utiliser la valeur exacte de
la sortie Terraform `openai_endpoint`, également exportée dans
`infra/generated/outputs.json` par Ansible. Le code refuse le gabarit non remplacé.
Ne pas utiliser l'URL publique OpenAI : ADR-002 exige la ressource Azure sans clé locale.

Après le déploiement prévu par `infra/README.md`, depuis la racine, PowerShell :

```powershell
# Nécessite le state local du déploiement, géré par son opérateur.
$env:AZURE_OPENAI_ENDPOINT = terraform -chdir=infra/terraform output -raw openai_endpoint
$env:OPENAI_API_VERSION = '2024-10-21'
$env:EKI_LLM_MODEL = 'azure:chat'
$env:EKI_EMBEDDING_MODEL = 'azure:embeddings'
az login
.venv/Scripts/python.exe ingestion/verify_day2.py
```

Autre option : copier `.env.example` vers `.env` et renseigner le même endpoint.
Le compte local doit disposer du rôle `Cognitive Services OpenAI User` sur la ressource.
En Azure, affecter l'identité managée d'ingestion créée par Terraform et définir
`AZURE_CLIENT_ID` avec la sortie `ingest_identity_client_id` ; pour l'API, utiliser
`api_identity_client_id`. Les identités gérées ne sont pas utilisables comme un simple
identifiant de connexion depuis un poste local.

Le script sans `--offline` exécute deux commandes CLI : ingestion nominale vers
`data/index/A`, puis contrôle négatif vers un index temporaire. Il exige la configuration
Azure et 1536 dimensions. Il écrit `docs/evidence/day2/azure.json` seulement après succès.
Les rapports complets restent dans `data/index/A/ingestion_report.json` et le manifest.
Seul `manifest.json` doit être versionné sous `data/index/` ; les index FAISS/JSONL restent
locaux. La recette nominale peut aussi être lancée seule :

```powershell
.venv/Scripts/eki.exe ingest --config evaluation/configs/A.yaml
```

## Vérifications exécutées

Environnement : Python 3.13.6, package `eki` installé en mode éditable, `azure-identity`
1.27.0, SDK `openai` 3.57.0. La génération du PDF utilise ReportLab dans le runtime
d'auteur ; le PDF est livré et ne nécessite pas ReportLab pour être ingéré.

```powershell
.venv/Scripts/python.exe ingestion/verify_day2.py --offline
.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests -q
.venv/Scripts/ruff.exe check backend tests ingestion
```

- **80 tests réussis** : tests existants, réponse Azure malformée/reclassée, normalisation,
  authentification Entra ID chat/embeddings sans en-tête `api-key`, endpoint absent,
  et recette CLI du corpus livré.
- **Lint réussi** sur backend, tests et scripts d'ingestion.
- Preuve structurée : [`evidence/day2/offline.json`](evidence/day2/offline.json), avec
  hash SHA-256 de chaque source, paramètres, compteurs et exclusions.
- PDF : une page rendue avec Poppler et inspectée visuellement ; texte, accents
  « Arrivée » / « équipements » et référence `page 1` vérifiés par la recette.
- Cas négatifs : `zz_empty.txt` → `empty file` ; `zz_duplicate.md` → `duplicate of vpn.md`.
  Les 14 documents et les 35 chunks restent inchangés dans le contrôle négatif.

Sous le sandbox Windows, la création du socket local d'asyncio était bloquée ; les tests
ont été exécutés avec la permission locale nécessaire. Les appels Azure y sont simulés.

## Reste à valider

J2-05/06/08 restent ouverts pour le provisionnement, la connexion Entra ID et la preuve
Azure réelle. La robustesse du modèle face à `PUB-INJECTION-001` reste une recette J5 :
J2 prouve uniquement que ce document hostile peut être parsé et ingéré.
Le corpus complet (35 documents), le benchmark retrieval et le script de construction
d'index pour CI/Docker restent prévus en J3.
