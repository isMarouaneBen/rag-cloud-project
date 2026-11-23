from pathlib import Path

import pytest
from eki.adapters.embeddings.fake import FakeEmbedder
from eki.adapters.index.faiss_index import FaissIndex
from eki.adapters.parsers import parser_for
from eki.adapters.parsers.markdown import split_front_matter
from eki.adapters.storage.local_fs import list_sources
from eki.domain.services.ingestion import ingest

RH_DOC = """---
title: Politique de congés
doc_id: RH-001
scope: rh
---
# Congés annuels

Chaque salarié bénéficie de 22 jours ouvrables de congés annuels payés. La demande de congé
se fait via le portail RH au moins deux semaines avant le départ.

# Grille des primes

La prime de fin d'année est confidentielle et varie selon le grade. Le directeur général
perçoit une prime de 60000 dirhams.
"""

IT_DOC = """---
title: Procédure VPN
doc_id: IT-001
scope: it
---
# Connexion VPN

Pour se connecter au VPN, installer le client FortiClient puis utiliser le serveur
vpn.exemple.ma avec son identifiant Active Directory. Le code MFA est demandé à chaque connexion.
"""

PUBLIC_DOC = """---
title: Horaires et accès
doc_id: PUB-001
scope: public
---
# Horaires

Les bureaux sont ouverts du lundi au vendredi de 8h30 à 17h30. Le siège se situe à Casablanca.
"""


def front_matter(path: Path) -> dict:
    if path.suffix == ".md":
        return split_front_matter(path.read_text(encoding="utf-8"))[0]
    return {}


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    for scope, name, text in [
        ("rh", "conges.md", RH_DOC),
        ("it", "vpn.md", IT_DOC),
        ("public", "horaires.md", PUBLIC_DOC),
    ]:
        (tmp_path / scope).mkdir(parents=True, exist_ok=True)
        (tmp_path / scope / name).write_text(text, encoding="utf-8")
    return tmp_path


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder(dims=64)


@pytest.fixture
def built_index(corpus: Path, embedder: FakeEmbedder) -> tuple[FaissIndex, object]:
    index = FaissIndex(dims=embedder.dims, index_version="vtest")
    report = ingest(
        list_sources(corpus),
        parser_for=parser_for,
        embedder=embedder,
        index=index,
        chunk_size=40,
        chunk_overlap=5,
        front_matter_for=front_matter,
    )
    return index, report
