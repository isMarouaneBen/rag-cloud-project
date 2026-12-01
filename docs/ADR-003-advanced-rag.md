# ADR-003 — Recherche hybride et pipeline RAG avancé

**Date :** 26 novembre 2026. **Statut :** accepté pour implémentation à la demande de Marouane.
**Branche :** `feat/ingestion`. Étend le périmètre initial : hybride et reranking sortent de P2.
ADR-002 reste applicable : Azure OpenAI avec Entra ID, infrastructure Terraform + Ansible.

## Objectif

Préparer une architecture exploitable localement puis déployable, avec des étapes bornées,
des contrôles d'accès avant tout envoi de documents au modèle, et une évaluation reproductible.
Le terme « production » désigne ici une configuration candidate ; il ne certifie pas la
disponibilité, la sécurité complète ou la qualité du système.

## Pipeline implémenté

1. Le rôle fourni par le serveur détermine les périmètres autorisés. Une question vide,
   un rôle inconnu ou une question de plus de 2000 caractères n'engage pas de recherche.
2. Le modèle génère au plus deux reformulations à partir de la question seule. La question
   originale reste toujours dans la recherche ; les variantes vides, répétées ou trop longues
   sont écartées. Aucun document ni changement de rôle n'entre dans cette étape.
3. Les embeddings sont calculés pour ces requêtes en un lot. Chaque requête interroge
   FAISS (similarité cosinus) et BM25 (termes, accents normalisés, codes et identifiants).
   Chaque index est interrogé uniquement sur les périmètres autorisés, puis les résultats
   sont filtrés défensivement avant fusion ou reranking.
4. La fusion RRF additionne `1 / (60 + rang)` par liste, une seule fois par chunk et par liste.
   Les scores cosinus et BM25 restent des métadonnées distinctes ; ils ne sont pas additionnés.
5. Les 12 premiers candidats sont évalués par le déploiement Azure `chat` contre la question
   originale. Les notes structurées vont de 0 à 3 ; les notes 2 et 3 sont retenues. Chaque
   identifiant doit appartenir aux candidats, apparaître exactement une fois et avoir une
   note entière valide. Les extraits sont limités à 1800 caractères par candidat pour cette étape.
6. Le contexte conserve les chunks complets, élimine les doublons textuels, limite à deux
   chunks par document et à cinq chunks au total, dans un budget de 12000 caractères
   incluant leurs en-têtes. Un chunk trop long est ignoré, jamais résumé artificiellement.
7. La génération utilise la question originale et uniquement le contexte retenu. Toute
   citation inconnue, absence de citation, abstention explicite ou erreur de génération
   produit une abstention. Les citations valides doivent correspondre à un document ET
   une section réellement présents dans le contexte envoyé.

Cette séparation suit le principe recherche lexicale/vectorielle, fusion puis reranking
décrit par [Microsoft pour RRF](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking).
Les étapes de transformation de requête sont décrites dans le
[guide d'architecture RAG Azure](https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/rag/rag-information-retrieval).
Notre implémentation utilise FAISS + BM25 local et un reranker LLM ; **elle n'utilise pas
Azure AI Search ni son semantic ranker**.

## Ports et adaptateurs

| Élément | Implémentation |
|---|---|
| `VectorIndexPort` | `FaissIndex`, un index physique par périmètre |
| `LexicalIndexPort` | `Bm25Index`, index inversé en mémoire |
| `QueryRewriterPort` | `LLMQueryRewriter`, réponse JSON validée par Pydantic |
| `RerankerPort` | `LLMReranker`, notes JSON et identifiants validés |
| Orchestration | `domain/services/advanced_retrieval.py` |
| Réponse citée | `domain/services/qa.py` |
| Composition locale | CLI `eki search` et `eki ask` |

BM25 est reconstruit à partir des chunks du snapshot FAISS validé. Il ne reparcourt pas les
documents sources et ne crée pas un deuxième corpus qui pourrait diverger. Les versions
lexicale et vectorielle doivent correspondre. Ses statistiques sont calculées seulement
sur les périmètres autorisés. Le runtime refuse aussi un modèle d'embeddings différent
de celui du manifest, même si les dimensions correspondent.

Le futur backend devra charger les index une fois au démarrage et appeler ces mêmes services.
Les ports permettent ensuite un index externe ou un reranker spécialisé sans réécrire le domaine.
Les clients LLM utilisés pour reformuler, classer et générer sont distincts dans la CLI.

## Dégradation et maîtrise des appels

| Échec | Comportement |
|---|---|
| Réécriture absente, invalide ou trop lente | Question originale seule |
| BM25 absent ou en erreur | Recherche dense originale ; motif de dégradation dans la trace |
| Versions d'index incompatibles, embedding/retrieval en erreur | Aucun contexte, abstention |
| Reranker absent, invalide ou trop lent | Uniquement les chunks de la recherche dense originale au-dessus de `min_score` |
| Reranker valide avec toutes les notes basses | Abstention ; aucune réintroduction automatique des résultats denses |
| Génération en erreur ou trop lente | Abstention |
| Citation partiellement inventée | Réponse entière refusée |

`min_score=0.35` est un seuil **cosinus pour le mode dense ou dégradé**, pas un seuil RRF.
Les notes de reranking ne sont pas des probabilités de vérité. Leur seuil devra être calibré.
Sans reranking, le contexte hybride garde uniquement les candidats également admis par
le seuil dense de la question originale ; `eki search` affiche toutefois tous les meilleurs
candidats fusionnés pour permettre le diagnostic.

Budgets par étape : réécriture 4 s, retrieval 15 s, reranking 8 s, génération 30 s.
Au maximum deux appels LLM supplémentaires précèdent la réponse. Les étapes facultatives
utilisent zéro retry et un plafond de sortie (512 tokens pour les variantes, 1024 pour les notes).
La génération est plafonnée à 1024 tokens. Les paramètres sont ajustables.
Ces limites sont par étape, **pas un SLA global de 30 secondes**.
Le travail synchrone d'embeddings/recherche passe par un worker pour ne pas bloquer la boucle
async. Un timeout annule l'attente mais ne peut pas tuer un appel HTTP déjà actif dans ce worker ;
les délais réseau du SDK restent applicables. L'API devra ajouter un délai global et limiter
les requêtes concurrentes avant la mise en production.

La réponse JSON comprend `retrieval_trace` : mode, nombre de requêtes/candidats/chunks,
taille du contexte, étapes dégradées, durées et usage tokens disponible. Elle ne contient
ni question reformulée, ni texte de document, ni secret. Les compteurs globaux de la réponse
incluent les appels réussis de réécriture et de reranking ; les appels interrompus peuvent
être facturés sans que leur usage soit disponible.

## Configurations et exécution locale

- `evaluation/configs/A.yaml` : baseline dense, sans rewriting ni reranking.
- `evaluation/configs/B.yaml` : hybride, rewriting et reranking ; conserve le découpage B.
- `evaluation/configs/production.yaml` : pipeline avancé avec le **même index A** ; permet
  une comparaison contrôlée des changements de retrieval sur un corpus identique.

Après configuration de l'endpoint Azure et d'Entra ID :

```powershell
.venv/Scripts/eki.exe ingest --config evaluation/configs/A.yaml
.venv/Scripts/eki.exe search "IT-001 connexion VPN" --role it --config evaluation/configs/production.yaml
.venv/Scripts/eki.exe ask "Comment me connecter au VPN ?" --role it --config evaluation/configs/production.yaml --json
```

`search` effectue la recherche hybride originale sans appel de génération, reformulation
ou reranking. `ask` exécute toutes les étapes activées. Les paramètres imbriqués peuvent
être surchargés, par exemple `EKI_RETRIEVAL__REWRITE=false` ou
`EKI_RETRIEVAL__RERANK=false`. Ils respectent la priorité habituelle env > `.env` > YAML.

## Preuves et critères avant production

Les tests hors réseau couvrent les fuites ACL avant reranking, l'apport lexical sur un code
exact absent des candidats denses, la fusion indépendante des échelles, les variantes
bornées, les identifiants forgés, les scores invalides, les timeouts, les budgets de contexte,
les citations mixtes valides/inventées et la commande CLI sur un snapshot rechargé.
Ils établissent le comportement du code, pas une amélioration de qualité sémantique réelle.

Avant activation pour des utilisateurs :

- Terminer l'API, le JWT vérifié côté serveur, le frontend, les tests d'injection réels et
  les contrôles d'accès négatifs de bout en bout. Le rôle CLI reste un rôle de démonstration.
- Exécuter les appels Azure réels et construire le golden set étiqueté ; comparer A dense,
  hybride seul, hybride + rewriting, puis pipeline complet sur le même snapshot.
- Mesurer Recall@k, MRR/nDCG, citations, abstentions, fuite ACL, latence p50/p95, tokens et coût.
  Refuser une promotion si la sécurité régresse ou si le gain ne justifie pas la latence/coût.
- Ajouter les limites de concurrence et débit, le délai global, la télémétrie sans données
  sensibles, les tests de charge, les snapshots publiés atomiquement et la gestion des versions.
- Adapter Docker/CI/CD, connecter Blob et déployer l'application par IaC. FAISS exact et BM25
  en mémoire conviennent au corpus actuel ; leur capacité doit être mesurée avant extension.

La réécriture ne gère pas encore l'historique conversationnel. Les citations vérifiées
prouvent l'existence de la source, pas l'implication logique de chaque affirmation. Une
instruction hostile peut encore tromper un modèle : le prompt et le reranking ne constituent
pas une preuve de résistance aux injections. Ces limites restent à évaluer explicitement.
