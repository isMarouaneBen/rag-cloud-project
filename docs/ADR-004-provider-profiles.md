# ADR-004 — Profils fournisseurs : modèles locaux en développement, Azure OpenAI en production

**Date :** 26 novembre 2026. **Statut :** accepté à la demande de Marouane.
**Branche :** `feat/ingestion`. Ne modifie ni ADR-002 (Azure OpenAI + Entra ID en production,
Terraform + Ansible) ni ADR-003 (pipeline hybride).

## Contexte

Les configurations d'expérience `evaluation/configs/A.yaml` et `B.yaml` nommaient directement
`azure:chat` et `azure:embeddings`. Tester le pipeline en local imposait soit de surcharger
des variables d'environnement, soit de dupliquer les fichiers A/B, au risque de comparer des
découpages différents sans s'en rendre compte. Les crédits Azure (200 USD) sont par ailleurs
comptés : le développement itératif doit pouvoir se faire sans appel cloud.

## Décision

1. **Deux couches YAML.** Une configuration d'expérience décrit *ce que l'on mesure*
   (découpage, `top_k`, `prompt_style`, pipeline de retrieval, `index_dir`). Un profil
   fournisseur dans `evaluation/providers/` décrit *qui répond* (`llm_model`,
   `embedding_model`, URLs, timeouts, retries). La configuration pointe sur son profil par
   défaut avec `providers: ../providers/azure.yaml` (chemin relatif au fichier).
2. **Remplacement sans édition.** `eki ... --providers <profil>` ou `EKI_PROVIDERS=<profil>`
   remplace le profil nommé dans la configuration. Priorité complète :
   options CLI > variables `EKI_*` > `.env` > YAML d'expérience > YAML de profil > défauts.
   Une valeur présente dans l'expérience prime sur le profil ; les blocs imbriqués
   (`retrieval:`) fusionnent clé par clé, ce qui permet aux profils locaux de relever les
   délais par étape (`generation_timeout_s: 180`) sans que A/B les écrasent.
3. **Profils livrés.** `local.yaml` (Ollama : qwen2.5 + bge-m3), `openai-compatible.yaml`
   (vLLM, LM Studio, llama.cpp, LiteLLM via `openai_base_url`), `openai.yaml` (API OpenAI,
   clé dans `OPENAI_API_KEY`), `azure.yaml` (production, Entra ID, aucune clé).
4. **Nouvel adaptateur `openai:` pour les embeddings** derrière `EmbedderPort`, dimensions
   sondées au démarrage, vecteurs normalisés. Le préfixe `openai:` côté LLM accepte désormais
   `openai_base_url`. Le domaine reste inchangé : il ne voit que `LLMPort` et `EmbedderPort`.
5. **Un index par embedder.** Le manifest enregistre `embedding_model` ; `eki search|ask`
   refuse un index produit par un autre modèle. En local, utiliser `--out data/index/local-A`
   à l'ingestion et `--index data/index/local-A` pour `search`/`ask`, plutôt que `data/index/A`,
   réservé au snapshot Azure.

## Conséquences

- A et B restent strictement identiques entre le poste de développement et la production ;
  seule la ligne de commande change. Les scores obtenus avec un modèle local ne sont pas
  comparables aux scores Azure et ne doivent pas alimenter la baseline du quality gate.
- Les profils locaux sont un outil de développement, pas un repli autorisé pour la recette
  (ADR-002). Les tests restent hors réseau (`test:` et `fake:`).
- Ajouter un fournisseur = un adaptateur + un préfixe dans les deux fabriques + un profil YAML.
