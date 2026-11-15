# Jeu de questions

Un fichier JSONL par corpus, une question par ligne :

```json
{"id": "q001", "question": "Quelle est la durée légale hebdomadaire du travail ?", "ground_truth": "44 heures par semaine dans les activités non agricoles.", "source": "Article 184", "type": "lookup"}
```

- `type` : `lookup` (un seul article), `multi` (plusieurs articles), `out_of_scope` (réponse attendue : refus).
- Objectif : 50 questions, 25 par personne, rédigées après la décision du corpus (19 novembre 2026).
