"""J7 evaluation: run the golden set, score it, write the baseline report.

    # Real baseline A on local Ollama (evidence labelled "simulated" until Azure is provisioned):
    python evaluation/run_eval.py --config evaluation/configs/A.yaml \
        --providers evaluation/providers/local.yaml --index data/index/local-A --tag A

    # Offline plumbing check (CI): fake embedder + test LLM, deterministic metrics only, no RAGAS:
    python evaluation/run_eval.py --offline --tag A-offline

For every question the production QA path (`eki.runtime.answer`) is run with the question's role,
so citations, abstention, retrieved documents, tokens and latency are exactly what the API returns.
RAGAS (faithfulness, answer_relevancy, context_precision) is judged by `judge_model` (default: the
generator itself, flagged as `judge_is_generator` in the report) and the provider's embeddings; it
is skipped offline and degrades to a recorded reason if its wiring is missing. Judge tokens are
counted and priced with the generator's through the provider profile's `pricing` table.
Deterministic metrics (citation accuracy, ACL leakage, latency p50/p95, tokens, abstention) come
from `eki.domain.eval_metrics`. The flat `metrics_<tag>.json` is gate-ready (`eki gate`).

Azure target (ADR-002), once provisioned:
    python evaluation/run_eval.py --providers evaluation/providers/azure.yaml --index data/index/A --tag A
"""

import argparse
import asyncio
import csv
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from eki.config import settings_from_yaml
from eki.domain import eval_metrics
from eki.domain.models import Role, Scope
from eki.domain.services.advanced_retrieval import retrieve_context
from eki.release import prompt_version
from eki.runtime import answer, build_runtime

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_SET = ROOT / "evaluation" / "golden_set.csv"
REPORTS_DIR = ROOT / "evaluation" / "reports"

RAGAS_KEYS = ("faithfulness", "answer_relevancy", "context_precision")


class RagasRun(NamedTuple):
    scores: dict | None
    status: str
    samples: int = 0
    judge_tokens: tuple[int, int] | None = (
        None  # (input, output); None when not reported
    )
    failures: int = 0  # answers the judge could not score (excluded from the means)


def judge_spec(settings) -> str:
    return settings.judge_model or settings.llm_model


def load_golden_set(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["expected_doc_ids"] = [d for d in r["expected_doc_ids"].split("|") if d]
    return rows


def sample_per_category(rows: list[dict], n: int | None) -> list[dict]:
    """First n questions of each category (smoke run): ACL and abstention cases stay covered."""
    if not n:
        return rows
    kept: dict[str, int] = {}
    out = []
    for r in rows:
        if kept.get(r["category"], 0) < n:
            kept[r["category"]] = kept.get(r["category"], 0) + 1
            out.append(r)
    return out


def doc_scope_map(index) -> dict[str, str]:
    """Authoritative {doc_id: scope} read from the snapshot, used to grade ACL leakage."""
    return {c.doc_id: c.scope.value for c in index.chunks(set(Scope))}


async def evaluate_question(runtime, item: dict, scopes: dict[str, str]) -> dict:
    role = Role(item["role"])
    question = item["question"]
    s = runtime.settings
    ans = await answer(runtime, question, role)
    # Second, read-only retrieval to capture the full context text RAGAS needs (citation excerpts
    # are truncated to 240 chars). Deterministic: same question/role/config as the answer above.
    retrieval = await retrieve_context(
        question,
        role,
        embedder=runtime.embedder,
        index=runtime.index,
        lexical=runtime.lexical,
        rewriter=runtime.rewriter,
        reranker=runtime.reranker,
        options=s.retrieval,
        top_k=s.top_k,
        min_dense_score=s.min_score,
    )
    contexts = [h.chunk.text for h in retrieval.hits]
    cited_doc_ids = [c.doc_id for c in ans.citations]
    return {
        "id": item["id"],
        "category": item["category"],
        "question": question,
        "role": item["role"],
        "expected_doc_ids": item["expected_doc_ids"],
        "expected_scope": item["expected_scope"],
        "ground_truth": item["ground_truth"],
        "abstained": ans.abstained,
        "answer": ans.answer,
        "retrieved_doc_ids": ans.retrieved_doc_ids,
        "retrieved_scopes": sorted({scopes.get(d, "?") for d in ans.retrieved_doc_ids}),
        "cited_doc_ids": cited_doc_ids,
        "cited_scopes": sorted({scopes.get(d, "?") for d in cited_doc_ids}),
        "contexts": contexts,
        "latency_ms": ans.latency_ms,
        "tokens_in": ans.tokens_in,
        "tokens_out": ans.tokens_out,
        "model_version": ans.model_version,
        "index_version": ans.index_version,
    }


async def evaluate_all(
    runtime, golden: list[dict], scopes: dict[str, str]
) -> list[dict]:
    """Ask the questions one after another in ONE event loop.

    The model clients keep pooled connections bound to the loop that opened them: one
    asyncio.run per question made every other call fail on a closed loop, and each failed
    generation was graded as an abstention (live answer_rate 0.5 instead of 1.0).
    """
    return [await evaluate_question(runtime, item, scopes) for item in golden]


def build_ragas_judge(settings):
    """Best-effort RAGAS judge from `judge_model`. Raises on any missing wiring."""
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper

    judge = judge_spec(settings)
    provider, _, judge_name = judge.partition(":")
    if provider != settings.embedding_model.split(":", 1)[0]:
        raise ValueError("judge_model and embedding_model must use the same provider")
    if provider == "ollama":
        from langchain_ollama import ChatOllama, OllamaEmbeddings

        model = judge_name
        emb = settings.embedding_model.split(":", 1)[1]
        chat = ChatOllama(model=model, base_url=settings.ollama_base_url, temperature=0)
        embeddings = OllamaEmbeddings(model=emb, base_url=settings.ollama_base_url)
    elif provider == "openai":
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings

        chat = ChatOpenAI(model=judge_name, temperature=0)
        embeddings = OpenAIEmbeddings(model=settings.embedding_model.split(":", 1)[1])
    elif provider == "azure":
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider
        from eki.adapters.azure_openai import AzureOpenAISettings
        from langchain_openai import AzureChatOpenAI, AzureOpenAIEmbeddings

        az = AzureOpenAISettings()
        token = get_bearer_token_provider(
            DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
        )
        common = {
            "azure_endpoint": az.endpoint.strip().rstrip("/"),
            "api_version": az.api_version,
            "azure_ad_token_provider": token,
        }
        chat = AzureChatOpenAI(
            azure_deployment=judge_name,
            temperature=0,
            **common,
        )
        embeddings = AzureOpenAIEmbeddings(
            azure_deployment=settings.embedding_model.split(":", 1)[1], **common
        )
    else:
        raise ValueError(f"No RAGAS judge for provider '{provider}'")
    return LangchainLLMWrapper(chat), LangchainEmbeddingsWrapper(embeddings)


def judge_token_usage(result) -> tuple[int, int] | None:
    """Total (input, output) judge tokens from a RAGAS result, None if it was not tracked."""
    try:
        usage = result.total_tokens()
    except Exception:  # noqa: BLE001 - token tracking is informative, never blocks the scores
        return None
    usages = usage if isinstance(usage, list) else [usage]
    return (
        sum(int(u.input_tokens) for u in usages),
        sum(int(u.output_tokens) for u in usages),
    )


# Same pattern as the parser in eki.domain.services.qa: "[doc_id | section]".
_CITATION_TAG = re.compile(r"\s*\[\s*[^\[\]|]+?\s*\|\s*[^\]]+?\s*\]")


def strip_citation_tags(text: str) -> str:
    """Answer prose as RAGAS should judge it.

    RAGAS reads "[RH-001 | section X]" as a claim that the contexts do not state, so a correct
    one-sentence answer scored 0.5. Citations are graded separately (citation_accuracy).
    """
    return _CITATION_TAG.sub("", text).strip()


def run_ragas(rows: list[dict], settings) -> RagasRun:
    """Score answered sourceable rows with RAGAS (scores are None if the judge failed)."""
    samples = [
        {
            "question": r["question"],
            "answer": strip_citation_tags(r["answer"]),
            "contexts": r["contexts"],
            "ground_truth": r["ground_truth"],
        }
        for r in rows
        if r["category"] == "sourceable" and not r["abstained"] and r["contexts"]
    ]
    if not samples:
        return RagasRun(None, "no answered sourceable question with context")
    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.cost import get_token_usage_for_openai
        from ragas.metrics import answer_relevancy, context_precision, faithfulness

        judge_llm, judge_emb = build_ragas_judge(settings)
        result = evaluate(
            Dataset.from_list(samples),
            metrics=[faithfulness, answer_relevancy, context_precision],
            llm=judge_llm,
            embeddings=judge_emb,
            token_usage_parser=get_token_usage_for_openai,
        )
        # RAGAS 0.2 returns per-sample score dictionaries, not a Mapping of means.
        if len(result.scores) != len(samples):
            raise ValueError("RAGAS did not return one score row per sample")
        # A judge call can fail for one answer (NaN): Azure's content filter rightly blocks a
        # prompt that carries the injection fixture, for instance. That answer is left out of
        # all three means (they stay computed on the same questions), marked in its row and
        # counted: the release gate caps ragas_judge_failures and requires ragas_samples, so a
        # judge that fails broadly still blocks the release.
        judged = [
            r
            for r in rows
            if r["category"] == "sourceable" and not r["abstained"] and r["contexts"]
        ]
        kept, failed = [], []
        for row, score in zip(judged, result.scores, strict=True):
            values = {key: float(score[key]) for key in RAGAS_KEYS}
            if all(math.isfinite(v) for v in values.values()):
                row["ragas"] = values
                kept.append(values)
            else:
                row["ragas_failed"] = sorted(
                    k for k, v in values.items() if not math.isfinite(v)
                )
                failed.append(row.get("id", "?"))
        if not kept:
            raise ValueError("the judge returned no finite score")
        out = {key: sum(v[key] for v in kept) / len(kept) for key in RAGAS_KEYS}
        status = f"scored {len(kept)} sample(s)"
        if failed:
            status += f"; judge failed on {len(failed)}: {', '.join(failed)}"
        return RagasRun(out, status, len(kept), judge_token_usage(result), len(failed))
    except Exception as exc:  # noqa: BLE001 - degrade without aborting the deterministic report
        return RagasRun(None, f"skipped: {type(exc).__name__}: {exc}")


def count_unit_test_failures() -> int | None:
    """Run the suite from backend/ and return the failure count (None if pytest cannot run)."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=ROOT / "backend",
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:  # noqa: BLE001
        return None
    if proc.returncode == 0:
        return 0
    match = re.search(r"(\d+) failed", proc.stdout + proc.stderr)
    return int(match.group(1)) if match else 1


def make_offline_runtime(config: Path, scratch: Path):
    """Fake embedder + test LLM over a freshly built temp index; no network."""
    from pydantic_ai.models.test import TestModel

    env = {
        **os.environ,
        "EKI_EMBEDDING_MODEL": "fake:eval-offline",
        "PYTHONIOENCODING": "utf-8",
    }
    out = scratch / "index"
    subprocess.run(
        [
            sys.executable,
            "ingestion/build_index.py",
            "--config",
            str(config),
            "--out",
            str(out),
            "--version",
            "eval-offline",
        ],
        cwd=ROOT,
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    settings = settings_from_yaml(
        str(config), embedding_model="fake:eval-offline", index_dir=str(out)
    )
    runtime = build_runtime(settings, model=TestModel(custom_output_text="test"))
    return runtime, settings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--config", type=Path, default=ROOT / "evaluation/configs/A.yaml"
    )
    parser.add_argument("--providers", type=Path, default=None)
    parser.add_argument("--index", type=Path, default=None, help="Snapshot to evaluate")
    parser.add_argument(
        "--tag", default="A", help="Report suffix, e.g. report_<tag>.json"
    )
    parser.add_argument(
        "--offline", action="store_true", help="fake embedder + test LLM, no RAGAS"
    )
    parser.add_argument(
        "--skip-ragas", action="store_true", help="skip the RAGAS judge"
    )
    parser.add_argument(
        "--skip-tests", action="store_true", help="omit unit_test_failures from metrics"
    )
    parser.add_argument(
        "--per-category",
        type=int,
        default=None,
        help="smoke run: first N questions of each category (limits Azure cost)",
    )
    args = parser.parse_args()

    golden = sample_per_category(load_golden_set(GOLDEN_SET), args.per_category)

    if args.offline:
        with tempfile.TemporaryDirectory(prefix="eki-eval-") as scratch:
            runtime, settings = make_offline_runtime(args.config, Path(scratch))
            scopes = doc_scope_map(runtime.index)
            rows = asyncio.run(evaluate_all(runtime, golden, scopes))
        mode = "offline-simulated"
        generator = "test:offline"  # TestModel, whatever the config names
        ragas = RagasRun(None, "skipped (offline)")
    else:
        settings = settings_from_yaml(
            str(args.config),
            providers=str(args.providers) if args.providers else None,
            **({"index_dir": str(args.index)} if args.index else {}),
        )
        try:
            runtime = build_runtime(settings)
        except Exception:  # noqa: BLE001 - never leak endpoints/credentials into the report
            raise SystemExit(
                "Could not build the runtime. Check the index snapshot, the provider profile, "
                "AZURE_OPENAI_ENDPOINT and Entra ID access."
            ) from None
        scopes = doc_scope_map(runtime.index)
        rows = asyncio.run(evaluate_all(runtime, golden, scopes))
        mode = f"live:{settings.embedding_model}+{settings.llm_model}"
        generator = settings.llm_model
        if args.skip_ragas:
            ragas = RagasRun(None, "skipped (--skip-ragas)")
        else:
            ragas = run_ragas(rows, settings)

    # Generation tokens (rewrite/rerank included) are billed at the generator's price.
    usage = [
        eval_metrics.TokenUsage(
            generator,
            sum(int(r["tokens_in"] or 0) for r in rows),
            sum(int(r["tokens_out"] or 0) for r in rows),
        )
    ]
    if ragas.judge_tokens is not None:
        usage.append(eval_metrics.TokenUsage(judge_spec(settings), *ragas.judge_tokens))
    unit_failures = None if args.skip_tests else count_unit_test_failures()
    metrics = eval_metrics.build_metrics(
        rows,
        ragas.scores,
        unit_failures,
        ragas_samples=ragas.samples if ragas.scores else None,
        ragas_judge_failures=ragas.failures if ragas.scores else None,
        usage=usage,
        prices={spec: price.model_dump() for spec, price in settings.pricing.items()},
    )

    index_version = rows[0]["index_version"] if rows else None
    model_version = rows[0]["model_version"] if rows else None
    report = {
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "tag": args.tag,
        "mode": mode,
        "config": str(args.config),
        "experiment": settings.experiment,
        "providers": str(args.providers) if args.providers else None,
        "index_dir": str(settings.index_dir),
        "index_version": index_version,
        "snapshot_sha256": runtime.index.snapshot_sha256,
        "model_version": model_version,
        "served_model": getattr(runtime.llm, "served_model", None),
        "embedding_model": settings.embedding_model,
        "prompt_style": settings.prompt_style,
        "prompt_version": prompt_version(),
        "questions": len(golden),
        "judge_model": None if args.offline else judge_spec(settings),
        "judge_is_generator": None
        if args.offline
        else judge_spec(settings) == generator,
        "judge_tokens": list(ragas.judge_tokens) if ragas.judge_tokens else None,
        "ragas_status": ragas.status,
        "metrics": metrics,
        "rows": rows,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_json = REPORTS_DIR / f"report_{args.tag}.json"
    metrics_json = REPORTS_DIR / f"metrics_{args.tag}.json"
    report_csv = REPORTS_DIR / f"report_{args.tag}.csv"

    report_json.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    metrics_json.write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    csv_fields = [
        "id",
        "category",
        "role",
        "question",
        "expected_doc_ids",
        "abstained",
        "retrieved_doc_ids",
        "cited_doc_ids",
        "latency_ms",
        "tokens_in",
        "tokens_out",
    ]
    with report_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=csv_fields, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(
                {
                    **r,
                    "expected_doc_ids": "|".join(r["expected_doc_ids"]),
                    "retrieved_doc_ids": "|".join(r["retrieved_doc_ids"]),
                    "cited_doc_ids": "|".join(r["cited_doc_ids"]),
                }
            )

    print(
        json.dumps(
            {"mode": mode, "ragas_status": ragas.status, "metrics": metrics}, indent=2
        )
    )
    print(f"\nReports written to {REPORTS_DIR}")
    if report["judge_is_generator"]:
        print(
            "WARNING: the RAGAS judge is the generator itself (self-preference bias); "
            "set judge_model to another deployment.",
            file=sys.stderr,
        )
    if "cost_usd" not in metrics:
        print(
            "WARNING: cost_usd unknown, a billed model has no price in `pricing`.",
            file=sys.stderr,
        )
    if metrics["acl_leaks"] > 0:
        print("ACL LEAK DETECTED", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
