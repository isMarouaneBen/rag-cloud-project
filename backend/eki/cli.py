"""Command-line entry point: `eki ingest | search | ask | serve | gate`."""

import asyncio
import json
import os
import sys
from pathlib import Path

import typer

from eki.config import Settings, load_yaml
from eki.domain.models import Role
from eki.runtime import Runtime, RuntimeLoadError, build_runtime, load_settings

app = typer.Typer(help="Enterprise Knowledge Intelligence - secure RAG CLI.", no_args_is_help=True)

CONFIG_OPT = typer.Option(None, "--config", "-c", help="YAML config (evaluation/configs/A.yaml)")
PROVIDERS_OPT = typer.Option(
    None,
    "--providers",
    "-p",
    help="Provider profile YAML (evaluation/providers/local.yaml | azure.yaml | openai.yaml); "
    "overrides the config's `providers:` key and EKI_PROVIDERS.",
)
ROLE_OPT = typer.Option(Role.IT, "--role", "-r", help="Demo role: it | rh | admin")
INDEX_OPT = typer.Option(
    None, "--index", help="Index snapshot directory (overrides the config's index_dir)"
)


def _settings(config: str | None, providers: str | None = None, **overrides) -> Settings:
    return load_settings(config, providers, **overrides)


def _runtime(s: Settings) -> Runtime:
    try:
        return build_runtime(s)
    except RuntimeLoadError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc


@app.command()
def ingest(
    config: str | None = CONFIG_OPT,
    providers: str | None = PROVIDERS_OPT,
    corpus: Path | None = typer.Option(None, help="Corpus root (data/corpus)"),
    out: Path | None = typer.Option(None, help="Index output directory"),
    version: str | None = typer.Option(None, help="Index version label (default: timestamp)"),
    storage: str = typer.Option(
        "local", "--storage", help="Also publish corpus + snapshot: local | azure (Blob, Entra ID)"
    ),
) -> None:
    """Build the per-scope FAISS indexes and the manifest from the corpus folder."""
    if storage not in ("local", "azure"):
        raise typer.BadParameter("--storage must be 'local' or 'azure'")
    from eki.adapters.embeddings import build_embedder
    from eki.adapters.index.faiss_index import FaissIndex
    from eki.adapters.parsers import parser_for
    from eki.adapters.parsers.markdown import split_front_matter
    from eki.adapters.storage.local_fs import list_sources
    from eki.domain.services.ingestion import ingest as run_ingest
    from eki.domain.services.ingestion import new_index_version

    s = _settings(config, providers, corpus_dir=corpus, index_dir=out)
    embedder = build_embedder(s.embedding_model, s.ollama_base_url, s.openai_base_url)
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
    typer.echo(f"index {index.index_version} -> {s.index_dir}")
    typer.echo(f"documents: {report.n_documents}  chunks: {report.chunks_per_scope}")
    if storage == "azure":
        ingested = {d.source_ref for d in report.documents}
        kept = [
            (scope, path)
            for scope, path in sources
            if f"{s.corpus_dir.as_posix()}/{scope.value}/{path.name}" in ingested
        ]
        _publish_to_blob(kept, s.corpus_dir, s.index_dir, index.index_version)
    if report.issues:
        typer.echo(f"excluded ({len(report.issues)}):")
        for i in report.issues:
            typer.echo(f"  - {i.file}: {i.cause} [{i.status}]")


def _publish_to_blob(
    sources: list,
    corpus_dir: Path,
    index_dir: Path,
    index_version: str,
    *,
    corpus_store=None,
    index_store=None,
) -> None:
    """Upload ingested sources to <corpus>/<scope>/ and the snapshot to <index>/<version>/.

    Only documents that made it into the index are published. manifest.json is uploaded last,
    so a reader never sees a manifest whose FAISS/JSONL files are still missing.
    """
    from azure.core.exceptions import AzureError

    from eki.adapters.storage.azure_blob import AzureBlobSettings, build_azure_blob_storage

    try:
        if corpus_store is None or index_store is None:
            blob = AzureBlobSettings()
            corpus_store = build_azure_blob_storage(container=blob.corpus_container)
            index_store = build_azure_blob_storage(container=blob.index_container)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    files = [
        f for f in sorted(index_dir.iterdir()) if f.is_file() and f.suffix in (".faiss", ".jsonl")
    ]
    manifest = index_dir / "manifest.json"
    try:
        for _scope, path in sources:
            corpus_store.upload_file(path.relative_to(corpus_dir).as_posix(), path.read_bytes())
        for f in [*files, manifest]:
            index_store.upload_file(f"{index_version}/{f.name}", f.read_bytes())
    except AzureError as exc:
        typer.echo(
            f"blob upload failed ({type(exc).__name__}): check AZURE_STORAGE_BLOB_ENDPOINT and "
            "the Storage Blob Data Contributor role of the signed-in identity.",
            err=True,
        )
        raise typer.Exit(1) from exc
    typer.echo(f"blob: {len(sources)} sources, {len(files) + 1} snapshot files ({index_version})")


@app.command("pull-index")
def pull_index(
    version: str = typer.Option(
        "latest", "--version", help="Snapshot version in the index container, or 'latest'"
    ),
    out: Path = typer.Option(Path("data/index/A"), "--out", help="Local snapshot directory"),
) -> None:
    """Download a published snapshot from Azure Blob (Entra ID) and verify it loads."""
    from eki.adapters.storage.azure_blob import AzureBlobSettings, build_azure_blob_storage

    try:
        store = build_azure_blob_storage(container=AzureBlobSettings().index_container)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    resolved = _pull_index(store, version, out)
    typer.echo(f"index {resolved} -> {out}")


def _pull_index(store, version: str, out: Path) -> str:
    """Fetch <version>/* into a staging dir, check it loads, then swap it in place of `out`.

    'latest' is the most recent timestamped version (vYYYYMMDD-HHMMSS) that has a manifest, so a
    half-published snapshot (manifest uploaded last) is never picked.
    """
    import re
    import shutil

    from azure.core.exceptions import AzureError

    from eki.adapters.index.faiss_index import FaissIndex

    try:
        names = store.list_blobs()
        if version == "latest":
            stamped = sorted(
                n.split("/", 1)[0]
                for n in names
                if n.endswith("/manifest.json") and re.fullmatch(r"v\d{8}-\d{6}", n.split("/")[0])
            )
            if not stamped:
                typer.echo("no published snapshot with a manifest in the index container", err=True)
                raise typer.Exit(1)
            version = stamped[-1]
        files = [
            n for n in names if n.startswith(f"{version}/") and "/" not in n[len(version) + 1 :]
        ]
        if f"{version}/manifest.json" not in files:
            typer.echo(f"snapshot {version} not found or incomplete (no manifest.json)", err=True)
            raise typer.Exit(1)
        staging = out.with_name(out.name + ".partial")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        for name in files:
            (staging / name.split("/", 1)[1]).write_bytes(store.download_blob(name))
    except AzureError as exc:
        typer.echo(
            f"blob download failed ({type(exc).__name__}): check AZURE_STORAGE_BLOB_ENDPOINT and "
            "the Storage Blob Data Reader role of the signed-in identity.",
            err=True,
        )
        raise typer.Exit(1) from exc
    try:
        FaissIndex.load(staging)  # vectors == chunks, manifest coherent
    except Exception as exc:  # noqa: BLE001 - refuse a corrupt snapshot, keep the previous one
        shutil.rmtree(staging, ignore_errors=True)
        typer.echo(f"snapshot {version} is not loadable: {type(exc).__name__}", err=True)
        raise typer.Exit(1) from exc
    shutil.rmtree(out, ignore_errors=True)
    staging.rename(out)
    return version


@app.command()
def search(
    question: str,
    role: Role = ROLE_OPT,
    config: str | None = CONFIG_OPT,
    providers: str | None = PROVIDERS_OPT,
    index_dir: Path | None = INDEX_OPT,
    k: int | None = typer.Option(None, "--k", help="top-k"),
) -> None:
    """Retrieve chunks for a question, restricted to the role's scopes (no LLM)."""
    from eki.domain.services.advanced_retrieval import retrieve_candidates

    s = _settings(config, providers, top_k=k, index_dir=index_dir)
    rt = _runtime(s)
    if len(question) > s.retrieval.max_query_chars:
        raise typer.BadParameter("Question exceeds max_query_chars")
    if not question.strip():
        return
    hits, _, _ = retrieve_candidates(
        [question],
        role,
        embedder=rt.embedder,
        index=rt.index,
        lexical=rt.lexical,
        options=s.retrieval.model_copy(
            update={"candidate_k": max(s.top_k, s.retrieval.candidate_k)}
        ),
    )
    for h in hits[: s.top_k]:
        c = h.chunk
        typer.echo(
            f"{h.score:.4f} ({h.score_kind}) [{c.scope}] "
            f"{c.doc_id} | {c.page_or_section} - {c.title}"
        )
        typer.echo(f"        {c.text[:160]}...")


@app.command()
def ask(
    question: str,
    role: Role = ROLE_OPT,
    config: str | None = CONFIG_OPT,
    providers: str | None = PROVIDERS_OPT,
    index_dir: Path | None = INDEX_OPT,
    as_json: bool = typer.Option(False, "--json", help="Print the Answer contract as JSON"),
) -> None:
    """Answer a question with citations (or abstain), as the given role."""
    from eki.runtime import answer

    s = _settings(config, providers, index_dir=index_dir)
    rt = _runtime(s)
    ans = asyncio.run(answer(rt, question, role))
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
    if ans.abstained and ans.retrieval_trace and ans.retrieval_trace.fallbacks:
        trace = ans.retrieval_trace
        typer.echo(
            f"[dégradation : {', '.join(trace.fallbacks)} | étapes ms : {trace.stage_ms}]",
            err=True,
        )


@app.command()
def serve(
    config: str | None = CONFIG_OPT,
    providers: str | None = PROVIDERS_OPT,
    index_dir: Path | None = INDEX_OPT,
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
    frontend_dir: Path | None = typer.Option(
        None, "--frontend-dir", help="Built frontend to serve at / (default: frontend/dist)"
    ),
) -> None:
    """Serve the API (and the built frontend) with uvicorn, one worker, snapshot loaded once.

    Without --config, EKI_CONFIG and EKI_PROVIDERS are read from the environment (Docker).
    JWT settings come from the environment only: EKI_ENV, EKI_JWT_SECRET, EKI_DEMO_PASSWORD_*.
    """
    import uvicorn

    from eki.api.app import create_app
    from eki.api.logging_config import configure_logging
    from eki.api.settings import ApiSettings
    from eki.api.telemetry import configure_telemetry

    s = _settings(
        config or os.environ.get("EKI_CONFIG"),
        providers or os.environ.get("EKI_PROVIDERS"),
        index_dir=index_dir,
    )
    try:
        _runtime(s)  # fail closed before binding the port; the app reloads it in its lifespan
        api_settings = ApiSettings(**({"frontend_dir": frontend_dir} if frontend_dir else {}))
        # Order matters: logging resets the eki handlers, telemetry adds its exporter to them,
        # then the app is created so FastAPI instrumentation applies to it.
        configure_logging(api_settings.log_format)
        if configure_telemetry():
            typer.echo("telemetry: Application Insights export enabled")
        application = create_app(s, api_settings=api_settings)
    except (RuntimeError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    # eki.api writes its own structured access line (with trace_id): uvicorn's is redundant.
    uvicorn.run(application, host=host, port=port, workers=1, log_level="info", access_log=False)


@app.command("release-manifest")
def release_manifest(
    report_file: Path = typer.Option(..., "--report", help="report_<tag>.json of the live run"),
    index_dir: Path = typer.Option(Path("data/index/A"), "--index", help="Snapshot to release"),
    git_sha: str = typer.Option(..., "--git-sha", help="Commit the image is built from"),
    gate_config: Path = typer.Option(Path("evaluation/gate.yaml"), "--gate-config"),
    baseline_file: Path | None = typer.Option(None, "--baseline"),
) -> None:
    """Write <index>/release.json after re-checking the gate; the image then carries it."""
    from eki.adapters.index.faiss_index import FaissIndex, read_manifest
    from eki.domain.gate import check_gate
    from eki.release import RELEASE_FILE, build_release_manifest

    report = json.loads(report_file.read_text(encoding="utf-8"))
    baseline = json.loads(baseline_file.read_text(encoding="utf-8")) if baseline_file else None
    violations = check_gate(report.get("metrics", {}), load_yaml(gate_config), baseline)
    if violations:
        typer.echo("refusing to write a release manifest, the gate fails:", err=True)
        for v in violations:
            typer.echo(f"  - {v}", err=True)
        raise typer.Exit(1)
    try:
        FaissIndex.load(index_dir)  # checksums verified before they are certified
        manifest = build_release_manifest(
            report,
            read_manifest(index_dir),
            git_sha=git_sha,
            gate_config=gate_config.as_posix(),
            baseline=baseline_file.as_posix() if baseline_file else None,
        )
    except ValueError as exc:
        typer.echo(f"refusing to write a release manifest: {exc}", err=True)
        raise typer.Exit(1) from exc
    out = index_dir / RELEASE_FILE
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    typer.echo(f"release {manifest['config']} @ {git_sha[:12]} -> {out}")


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


@app.command("publish-eval")
def publish_eval(
    report_file: Path = typer.Argument(..., help="report_<tag>.json of a live run"),
    git_sha: str = typer.Option("", "--git-sha", help="Commit that was evaluated"),
    gate_config: Path = typer.Option(Path("evaluation/gate.yaml"), "--gate-config"),
    baseline_file: Path | None = typer.Option(None, "--baseline"),
    source: str = typer.Option("release", "--source", help="release, backfill or manual"),
) -> None:
    """Send an evaluation report's aggregates and gate verdict to Application Insights."""
    from eki.api.telemetry import CONNECTION_STRING_ENV
    from eki.domain.gate import check_gate
    from eki.eval_telemetry import eval_event, publish_event

    connection_string = os.environ.get(CONNECTION_STRING_ENV, "").strip()
    if not connection_string:
        typer.echo(f"{CONNECTION_STRING_ENV} is not set: nothing published")
        return
    report = json.loads(report_file.read_text(encoding="utf-8"))
    baseline = json.loads(baseline_file.read_text(encoding="utf-8")) if baseline_file else None
    violations = check_gate(report.get("metrics", {}), load_yaml(gate_config), baseline)
    event = eval_event(report, violations=violations, git_sha=git_sha, source=source)
    if not publish_event(event, connection_string):
        typer.echo("Application Insights rejected the eval_run event", err=True)
        raise typer.Exit(1)
    verdict = "green" if not violations else f"red ({len(violations)} violation(s))"
    typer.echo(f"eval_run {event.get('experiment', '?')} @ {git_sha[:12] or '-'}: gate {verdict}")


if __name__ == "__main__":
    app()
