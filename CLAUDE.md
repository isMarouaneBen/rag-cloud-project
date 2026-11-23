# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Enterprise Knowledge Intelligence: a secure RAG assistant for a fictional Moroccan company, built against
the 14-day cahier des charges v2.0 (23 Nov 2026, Azure, 200 USD credits). Documents live in three scopes
(`public`, `it`, `rh`); roles (`it`, `rh`, `admin`) unlock scopes **server-side only**. Answers must carry
citations or abstain. Two RAG configurations (A/B) are benchmarked with RAGAS and a CI quality gate.

Source of truth for scope and sequencing: `docs/TASKS.md` (day-by-day backlog, check items off as you go)
and `docs/ADR-001-cadrage-v2.md` (deliberate deviations from the cahier: PydanticAI instead of LangChain,
Ollama local with a provider-agnostic model string, FAISS, no MLflow, hexagonal layout). Do not re-open
those decisions. Work after the J10 feature freeze is tests, deployment and deliverables only.
Documentation and user-facing text are in French; code and identifiers are in English.

## Commands

Python 3.13 venv at `.venv` (Windows: `.venv\Scripts\...`). The package is installed from `backend/`.

```bash
pip install -e "backend[dev]"
cd backend && pytest -q                                   # pytest must run from backend/ (testpaths = ../tests)
cd backend && pytest -q ../tests/test_retrieval_qa.py -k abstention   # single file / test
ruff check backend tests && ruff format backend tests     # run from repo root; CI runs `ruff check`
eki ingest --config evaluation/configs/A.yaml             # needs Ollama (bge-m3) running; writes data/index/A
eki search "question" --role it --config evaluation/configs/A.yaml   # retrieval only, no LLM
eki ask "question" --role rh --config evaluation/configs/A.yaml --json
eki gate metrics.json --baseline baseline.json            # exit 1 on violation
```

Tests never need Ollama: use `FakeEmbedder` (`eki.adapters.embeddings.fake`) and PydanticAI
`FunctionModel`/`TestModel` through `PydanticAILLM.from_spec("test:...", model=...)`. Fixtures in
`tests/conftest.py` build a 3-document corpus (one per scope) and a FAISS index in `tmp_path`.

## Architecture (hexagonal, `backend/eki`)

- `domain/` has no dependency beyond pydantic. `models.py` holds the contracts from the cahier
  (`DocumentMeta` §4.1, `Answer` §5.3). `ports.py` defines `LLMPort`, `EmbedderPort`, `VectorIndexPort`,
  `DocumentParserPort` as Protocols. `acl.py` maps role to scopes and fails closed. `gate.py` is the
  pure quality gate read by `eki gate` with `evaluation/gate.yaml`.
- `domain/services/` are the use cases and take ports as keyword arguments:
  `ingestion.ingest` (parse, clean, chunk, embed, group by scope, every excluded file goes into
  `IngestionReport.issues`), `retrieval.retrieve` (computes allowed scopes from the role, searches
  only those, re-filters results), `qa.answer_question` (prompt styles `simple`=config A and
  `strict`=config B; citations are `[doc_id | section]` tags parsed back and validated against the
  retrieved chunks; no valid citation or below `min_score` means abstention).
- `adapters/` implement the ports: `llm/pydantic_ai.py` (`build_model("ollama:…" | "azure:…" |
  "openai:…" | "test:…")`), `embeddings/` (factory `build_embedder`, same prefix convention),
  `index/faiss_index.py` (one `IndexFlatIP` per scope saved as `<scope>.faiss` + `<scope>.jsonl` +
  `manifest.json`; `load` checks vectors == chunks), `parsers/` (md with YAML front-matter
  `title`/`scope`/`doc_id`, txt, text-layer pdf), `storage/local_fs.py` (corpus is `data/corpus/<scope>/`).
- `config.py` is a pydantic-settings `Settings` with `EKI_` env prefix; `evaluation/configs/{A,B}.yaml`
  feed it through `settings_from_yaml`. Secrets come only from the environment.
- `cli.py` wires adapters to services; the FastAPI app (`eki/api/`, J4) will do the same wiring.

Adding a provider (Azure embeddings, Blob storage) means a new adapter behind an existing port, never a
change in `domain/`. Vector similarity is cosine via inner product, so every embedder must return
L2-normalised vectors. Index snapshots are read-only artifacts built by `eki ingest` and copied into the
Docker image; only `manifest.json` is committed under `data/index/`.
