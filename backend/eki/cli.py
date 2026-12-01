"""Command-line entry point: `eki ingest | search | ask | gate`."""

import asyncio
import json
import sys
from pathlib import Path

import typer

from eki.config import Settings, load_yaml, settings_from_yaml
from eki.domain.models import Role

app = typer.Typer(help="Enterprise Knowledge Intelligence - secure RAG CLI.", no_args_is_help=True)

CONFIG_OPT = typer.Option(None, "--config", "-c", help="YAML config (evaluation/configs/A.yaml)")
ROLE_OPT = typer.Option(Role.IT, "--role", "-r", help="Demo role: it | rh | admin")


def _settings(config: str | None, **overrides) -> Settings:
    overrides = {k: v for k, v in overrides.items() if v is not None}
    return settings_from_yaml(config, **overrides) if config else Settings(**overrides)


def _runtime(s: Settings):
    from eki.adapters.embeddings import build_embedder
    from eki.adapters.index.faiss_index import FaissIndex

    if not (s.index_dir / "manifest.json").exists():
        typer.echo(f"No index at {s.index_dir}. Run `eki ingest` first.", err=True)
        raise typer.Exit(2)
    index = FaissIndex.load(s.index_dir)
    embedder = build_embedder(s.embedding_model, s.ollama_base_url)
    if embedder.dims != index.dims:
        typer.echo(f"Embedder dims {embedder.dims} != index dims {index.dims}", err=True)
        raise typer.Exit(2)
    return embedder, index


@app.command()
def ingest(
    config: str | None = CONFIG_OPT,
    corpus: Path | None = typer.Option(None, help="Corpus root (data/corpus)"),
    out: Path | None = typer.Option(None, help="Index output directory"),
    version: str | None = typer.Option(None, help="Index version label (default: timestamp)"),
    storage: str = typer.Option(
        "local", "--storage", help="Storage backend for the corpus and the snapshot: local | azure"
    ),
) -> None:
    """Build the per-scope FAISS indexes and the manifest from the corpus folder."""
    from eki.adapters.embeddings import build_embedder
    from eki.adapters.index.faiss_index import FaissIndex
    from eki.adapters.parsers import parser_for
    from eki.adapters.parsers.markdown import split_front_matter
    from eki.adapters.storage.local_fs import list_sources
    from eki.domain.services.ingestion import ingest as run_ingest
    from eki.domain.services.ingestion import new_index_version

    s = _settings(config, corpus_dir=corpus, index_dir=out)
    embedder = build_embedder(s.embedding_model, s.ollama_base_url)
    index = FaissIndex(dims=embedder.dims, index_version=version or new_index_version())

    def front_matter(path: Path) -> dict:
        if path.suffix.lower() in (".md", ".markdown"):
            return split_front_matter(path.read_text(encoding="utf-8"))[0]
        return {}

    sources = list(list_sources(s.corpus_dir))
    report = run_ingest(
        sources,
        parser_for=parser_for,
        embedder=embedder,
        index=index,
        chunk_size=s.chunk_size,
        chunk_overlap=s.chunk_overlap,
        max_file_mb=s.max_file_mb,
        front_matter_for=front_matter,
        source_ref_prefix=f"{s.corpus_dir.as_posix()}/",
    )
    index.save(
        s.index_dir,
        extra_manifest={
            "created_at": report.documents[0].ingested_at if report.documents else None,
            "embedding_model": embedder.model_name,
            "chunk_size": s.chunk_size,
            "chunk_overlap": s.chunk_overlap,
            "documents": [d.model_dump(mode="json") for d in report.documents],
            "issues": [i.model_dump() for i in report.issues],
        },
    )
    (s.index_dir / "ingestion_report.json").write_text(
        report.model_dump_json(indent=2), encoding="utf-8"
    )
    if storage == "azure":
        from eki.adapters.storage.azure_blob import AzureBlobSettings, AzureBlobStorage

        blob_settings = AzureBlobSettings()
        if not blob_settings.endpoint:
            raise RuntimeError(
                "Azure blob storage requires AZURE_STORAGE_BLOB_ENDPOINT "
                "(Terraform output storage_blob_endpoint)."
            )
        corpus_blob = AzureBlobStorage(
            blob_settings.endpoint, container=blob_settings.corpus_container
        )
        for scope, path in sources:
            corpus_blob.upload_file(f"{scope.value}/{path.name}", path.read_bytes())
        snapshot_blob = AzureBlobStorage(
            blob_settings.endpoint, container=blob_settings.index_container
        )
        snapshot_files = [
            f.name
            for f in sorted(s.index_dir.iterdir())
            if f.is_file()
            and (
                f.name == "manifest.json" or f.name.endswith(".faiss") or f.name.endswith(".jsonl")
            )
        ]
        for name in snapshot_files:
            snapshot_blob.upload_file(
                f"{index.index_version}/{name}", (s.index_dir / name).read_bytes()
            )
    typer.echo(f"index {index.index_version} -> {s.index_dir}")
    typer.echo(f"documents: {report.n_documents}  chunks: {report.chunks_per_scope}")
    if report.issues:
        typer.echo(f"excluded ({len(report.issues)}):")
        for i in report.issues:
            typer.echo(f"  - {i.file}: {i.cause} [{i.status}]")


@app.command()
def search(
    question: str,
    role: Role = ROLE_OPT,
    config: str | None = CONFIG_OPT,
    k: int | None = typer.Option(None, "--k", help="top-k"),
) -> None:
    """Retrieve chunks for a question, restricted to the role's scopes (no LLM)."""
    from eki.domain.services.retrieval import retrieve

    s = _settings(config, top_k=k)
    embedder, index = _runtime(s)
    for h in retrieve(question, role, embedder=embedder, index=index, k=s.top_k):
        c = h.chunk
        typer.echo(f"{h.score:.3f}  [{c.scope}] {c.doc_id} | {c.page_or_section} - {c.title}")
        typer.echo(f"        {c.text[:160]}...")


@app.command()
def ask(
    question: str,
    role: Role = ROLE_OPT,
    config: str | None = CONFIG_OPT,
    as_json: bool = typer.Option(False, "--json", help="Print the Answer contract as JSON"),
) -> None:
    """Answer a question with citations (or abstain), as the given role."""
    from eki.adapters.llm.pydantic_ai import PydanticAILLM
    from eki.domain.services.qa import answer_question

    s = _settings(config)
    embedder, index = _runtime(s)
    llm = PydanticAILLM.from_spec(
        s.llm_model,
        ollama_base_url=s.ollama_base_url,
        temperature=s.llm_temperature,
        timeout_s=s.llm_timeout_s,
        max_retries=s.llm_max_retries,
    )
    ans = asyncio.run(
        answer_question(
            question,
            role,
            embedder=embedder,
            index=index,
            llm=llm,
            top_k=s.top_k,
            min_score=s.min_score,
            prompt_style=s.prompt_style,
        )
    )
    if as_json:
        typer.echo(ans.model_dump_json(indent=2))
        return
    typer.echo(ans.answer)
    if ans.citations:
        typer.echo("\nSources :")
        for c in ans.citations:
            typer.echo(f"  - {c.doc_id} | {c.page_or_section} - {c.title}")
    typer.echo(
        f"\n[{'abstention' if ans.abstained else 'réponse'} | {ans.latency_ms} ms | "
        f"{ans.model_version} | index {ans.index_version} | trace {ans.trace_id}]"
    )


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host", "-h", help="Bind address"),
    port: int = typer.Option(8000, "--port", "-p", help="Listen port"),
) -> None:
    """Serve the QA API with uvicorn."""
    import uvicorn

    from eki.api.app import app_from_env

    uvicorn.run(app_from_env(), host=host, port=port)


@app.command()
def gate(
    metrics_file: Path,
    gate_config: Path = typer.Option(Path("evaluation/gate.yaml"), "--gate-config"),
    baseline_file: Path | None = typer.Option(None, "--baseline"),
) -> None:
    """Check an aggregate metrics JSON against the quality gate; exit 1 on violation."""
    from eki.domain.gate import check_gate

    metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
    baseline = json.loads(baseline_file.read_text(encoding="utf-8")) if baseline_file else None
    violations = check_gate(metrics, load_yaml(gate_config), baseline)
    if violations:
        typer.echo("QUALITY GATE FAILED:")
        for v in violations:
            typer.echo(f"  - {v}")
        sys.exit(1)
    typer.echo("Quality gate passed")


if __name__ == "__main__":
    app()
