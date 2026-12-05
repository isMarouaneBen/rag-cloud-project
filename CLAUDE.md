# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Enterprise Knowledge Intelligence: a secure RAG assistant for a fictional Moroccan company, built against
the 14-day cahier des charges v2.0 (23 Nov 2026, Azure, 200 USD credits). Documents live in three scopes
(`public`, `it`, `rh`); roles (`it`, `rh`, `admin`) unlock scopes **server-side only**. Answers must carry
citations or abstain. Two RAG configurations (A/B) are benchmarked with RAGAS and a CI quality gate.

Source of truth for scope and sequencing: `docs/TASKS.md` (day-by-day backlog, check items off as you go)
and `docs/ADR-001-cadrage-v2.md` (deliberate deviations from the cahier: PydanticAI instead of LangChain,
FAISS, no MLflow, hexagonal layout). ADR-002 supersedes its Ollama choices: Terraform + Ansible,
Azure OpenAI mandatory (azure:chat / azure:embeddings), Entra ID only, no Ollama fallback.
The Azure embeddings and keyless chat adapters are implemented in J2; live validation requires
the provisioned endpoint and an authorized identity. Do not re-open those decisions.
Work after the J10 feature freeze is tests, deployment and deliverables only.
Documentation and user-facing text are in French; code and identifiers are in English.

ADR-003 expands scope at the user's request: hybrid BM25 + FAISS, RRF, bounded query rewriting,
LLM reranking and context packing are implemented. A remains the dense baseline; production.yaml
reuses index A for the advanced pipeline. Never apply the cosine min_score to RRF or BM25 scores.
Filter scopes before reranking/generation; preserve the original query and fail closed on invalid
reranker IDs. Production readiness still requires live evaluation, API auth and operational checks.

ADR-006 records the network posture (public PaaS endpoints, Entra ID as the perimeter) and what
production would require. Operations live in `docs/RUNBOOK.md` (SLOs, alerts, KQL) and
`docs/THREAT-MODEL.md`; gated images carry `release.json`, which the runtime enforces (`eki/release.py`).

ADR-005 records that the live demo runs on a VM (`infra/ansible/playbooks/40-deploy-backend.yml`,
image tagged with the git SHA) rather than Container Apps, which stays optional in Terraform.
CI gates on `evaluation/gate-offline.yaml` (ACL leaks, abstention regression vs
`evaluation/baselines/offline-A.json`); `evaluation/gate.yaml` is the live RAGAS release gate run by
`.github/workflows/release.yml` (OIDC identity `id-eki-ci` from `infra/terraform/ci.tf`), which pushes
`eki-backend:<sha>` to ACR only when green; deploying it stays a manual Ansible step.

## Commands

Python 3.13 venv at `.venv` (Windows: `.venv\Scripts\...`). The package is installed from `backend/`.

```bash
pip install -e "backend[dev]"
cd backend && pytest -q                                   # pytest must run from backend/ (testpaths = ../tests)
cd backend && pytest -q -c pyproject.toml ../tests/test_retrieval_qa.py -k abstention   # single file (-c keeps asyncio_mode=auto)
ruff check backend tests && ruff format backend tests     # run from repo root; CI runs `ruff check`
eki ingest --config evaluation/configs/A.yaml             # needs Azure endpoint + Entra ID; writes data/index/A
eki ingest --config evaluation/configs/A.yaml --providers evaluation/providers/local.yaml --out data/index/local-A  # same experiment on Ollama
eki search "question" --role it --config evaluation/configs/A.yaml   # retrieval only, no LLM
eki ask "question" --role rh --config evaluation/configs/A.yaml --json
eki serve --config evaluation/configs/local.yaml --providers evaluation/providers/local.yaml --index data/index/local-A  # API + frontend/dist on :8000; needs EKI_ENV=dev + EKI_JWT_SECRET
eki gate metrics.json --baseline baseline.json            # exit 1 on violation
eki pull-index --version latest --out data/index/A       # fetch a published snapshot from Blob (verified, atomic)
python evaluation/run_eval.py --offline --skip-tests --per-category 2 --tag smoke   # golden-set smoke run
cd frontend && npm ci && npm run build                    # Vite + React + TS; `npm run dev` proxies to :8000
```

Tests never need network credentials: use `FakeEmbedder` (`eki.adapters.embeddings.fake`) and PydanticAI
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
  Experiment YAMLs never name a model: they point at a provider profile with `providers:`
  (`evaluation/providers/{local,openai-compatible,openai,azure}.yaml`, ADR-004), overridable with
  `--providers` / `EKI_PROVIDERS`. Precedence: CLI > env > .env > experiment YAML > provider YAML.
  `openai:` specs honour `openai_base_url` for any OpenAI-compatible local server.
- `runtime.py` is the composition root: `load_settings`, `build_runtime` (snapshot + embedder + BM25 +
  LLM stages, raises `RuntimeLoadError` on an incoherent snapshot) and `answer`. `cli.py` and the FastAPI
  app both call it; never wire adapters twice.
- `api/` (FastAPI): `settings.py` (`ApiSettings`, env only, fails closed in prod without `EKI_JWT_SECRET`),
  `auth.py` (PyJWT HS256, demo accounts it/rh/admin, role trusted only from the verified token), routers
  `health`/`auth`/`query`, errors as `{error, detail, trace_id}` (422->400), `StaticFiles` for `frontend/dist`.
  API tests use the `api_client`/`make_runtime`/`login` fixtures in `tests/conftest.py` (injected `Runtime`).
- `frontend/`: Vite + React + TypeScript, plain CSS, two views (Login, Chat); `src/api/types.ts` mirrors
  `Answer`/`Citation`/`RetrievalTrace`; keep it in sync with `domain/models.py` and `api/schemas.py`.

Adding a provider (Azure embeddings, Blob storage) means a new adapter behind an existing port, never a
change in `domain/`. Vector similarity is cosine via inner product, so every embedder must return
L2-normalised vectors. Index snapshots are read-only artifacts built by `eki ingest` and copied into the
Docker image; only `manifest.json` is committed under `data/index/`.
