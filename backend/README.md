# eki backend

Voir le README à la racine du dépôt.

## Dépendances verrouillées

`pyproject.toml` déclare des plages de versions ; la CI, la release et l'image Docker installent
les verrous hachés, ce qui rend l'installation reproductible et refuse tout paquet altéré :

- `requirements.lock` : dépendances d'exécution (image de production) ;
- `requirements-ci.lock` : exécution + extras `dev` et `eval` (tests, RAGAS, juge Azure).

Après toute modification des dépendances dans `pyproject.toml`, régénérer les deux verrous
(depuis `backend/`, avec [uv](https://docs.astral.sh/uv/)) puis relancer les tests :

```bash
uv pip compile pyproject.toml --universal --python-version 3.13 --generate-hashes --no-header -o requirements.lock
uv pip compile pyproject.toml --extra dev --extra eval --universal --python-version 3.13 --generate-hashes --no-header -o requirements-ci.lock
pip install --require-hashes -r requirements-ci.lock && pip install --no-deps -e .
```

En local, `pip install -e "backend[dev]"` reste possible pour itérer, mais seuls les verrous sont testés en CI.
