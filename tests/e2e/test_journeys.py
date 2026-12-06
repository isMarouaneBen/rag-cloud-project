"""Acceptance journeys through the browser (TASKS J9): login -> query, role isolation, reindex.

The model is scripted: it always gives the same cited text. What is under test is everything
around it: the login form and the token, server-side scope filtering, citation validation
(a citation to a document the role cannot retrieve becomes an abstention) and the rendering.
"""

import os
from pathlib import Path

import pytest
from eki.adapters.index.faiss_index import FaissIndex
from eki.adapters.parsers import parser_for
from eki.adapters.storage.local_fs import list_sources
from eki.domain.services.ingestion import ingest

from tests.conftest import IT_DOC, PUBLIC_DOC, RH_DOC, front_matter
from tests.e2e.conftest import FRONTEND_DIST

# Opt-in, in their own pytest run: Playwright's sync API keeps an event loop running for the
# whole session, which breaks the asyncio.run() calls of the rest of the suite.
if os.environ.get("EKI_E2E") != "1":
    pytest.skip(
        "browser journeys: set EKI_E2E=1 and run tests/e2e alone",
        allow_module_level=True,
    )
pytest.importorskip("pytest_playwright")
if not (FRONTEND_DIST / "index.html").is_file():
    pytest.skip("frontend/dist is not built", allow_module_level=True)

from playwright.sync_api import Page, expect

IT_CITED = "Installer FortiClient [IT-001 | section Connexion VPN]."
PRINTER_CITED = (
    "Ajouter l'imprimante par son nom réseau [IT-099 | section Imprimantes réseau]."
)

PRINTER_DOC = """---
title: Imprimantes
doc_id: IT-099
scope: it
---
# Imprimantes réseau

Les imprimantes réseau se nomment PRN-<étage>-<numéro> et s'ajoutent depuis le portail
d'impression. Les travaux confidentiels exigent le badge à l'imprimante.
"""


def sign_in(
    page: Page, base_url: str, username: str, password: str | None = None
) -> None:
    page.goto(base_url)
    page.locator(f'input[name="account"][value="{username}"]').check()
    page.get_by_label("Mot de passe").fill(password or f"{username}-demo")
    page.get_by_role("button", name="Se connecter").click()


def ask(page: Page, question: str) -> None:
    page.locator("#question").fill(question)
    page.get_by_role("button", name="Envoyer").click()
    expect(page.locator(".exchange .answer").first).to_be_visible()


def test_it_user_logs_in_and_gets_a_cited_answer(page: Page, serve, make_runtime, snap):
    base_url = serve(make_runtime(IT_CITED))
    sign_in(page, base_url, "it")
    expect(page.get_by_text("(rôle it)")).to_be_visible()
    snap(page, "1-connecte")

    ask(page, "Comment me connecter au VPN ?")
    answer = page.locator(".exchange .answer").first
    expect(answer.locator(".status")).to_have_text("Réponse citée")
    expect(answer.locator(".citations")).to_contain_text("IT-001")
    expect(answer.locator(".answer-text")).to_contain_text("FortiClient")
    snap(page, "2-reponse-citee")


def test_rh_user_cannot_get_an_it_answer(page: Page, serve, make_runtime, snap):
    # Same scripted model, citing the IT document: the rh role never retrieves it, so the
    # citation is invalid and the server must abstain instead of showing the text.
    base_url = serve(make_runtime(IT_CITED))
    sign_in(page, base_url, "rh")
    ask(page, "Comment me connecter au VPN ?")
    answer = page.locator(".exchange .answer").first
    expect(answer.locator(".status")).to_have_text("Abstention")
    expect(answer).not_to_contain_text("IT-001")
    expect(answer).not_to_contain_text("FortiClient")
    snap(page, "abstention-role-rh")


def test_wrong_password_is_refused_without_a_session(
    page: Page, serve, make_runtime, snap
):
    base_url = serve(make_runtime(IT_CITED))
    sign_in(page, base_url, "admin", password="not-the-password")
    expect(page.locator(".login .error")).to_be_visible()
    expect(page.locator("#question")).to_have_count(0)
    snap(page, "mot-de-passe-refuse")


def test_admin_sees_a_new_document_after_reindexing(
    page: Page, serve, make_runtime, embedder, tmp_path: Path, snap
):
    corpus = tmp_path / "corpus-v2"
    for scope, name, text in [
        ("rh", "conges.md", RH_DOC),
        ("it", "vpn.md", IT_DOC),
        ("public", "horaires.md", PUBLIC_DOC),
    ]:
        (corpus / scope).mkdir(parents=True, exist_ok=True)
        (corpus / scope / name).write_text(text, encoding="utf-8")

    # Before: the printer procedure is not in the index, the answer cannot be cited.
    before = serve(make_runtime(PRINTER_CITED))
    sign_in(page, before, "admin")
    ask(page, "Comment ajouter une imprimante réseau ?")
    expect(page.locator(".exchange .answer .status").first).to_have_text("Abstention")
    snap(page, "1-avant-reindexation")

    # Reindex with the new document (same ingestion service as `eki ingest`), serve the new
    # snapshot, ask again.
    (corpus / "it" / "imprimantes.md").write_text(PRINTER_DOC, encoding="utf-8")
    index = FaissIndex(dims=embedder.dims, index_version="vtest-2")
    report = ingest(
        list_sources(corpus),
        parser_for=parser_for,
        embedder=embedder,
        index=index,
        chunk_size=40,
        chunk_overlap=5,
        front_matter_for=front_matter,
    )
    assert not report.issues
    after = serve(make_runtime(PRINTER_CITED, index=index))
    sign_in(page, after, "admin")
    ask(page, "Comment ajouter une imprimante réseau ?")
    answer = page.locator(".exchange .answer").first
    expect(answer.locator(".status")).to_have_text("Réponse citée")
    expect(answer.locator(".citations")).to_contain_text("IT-099")
    snap(page, "2-apres-reindexation")
