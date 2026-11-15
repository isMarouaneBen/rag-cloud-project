"""Command-line entry point: `rageval ingest|ask|evaluate|gate|report`."""

import json
import sys

import typer

from rageval import error_analysis, rag
from rageval import evaluate as evaluate_mod
from rageval import gate as gate_mod
from rageval import ingest as ingest_mod
from rageval.config import load_config

app = typer.Typer(help="RAG evaluation pipeline (RAGAS + MLflow + quality gate).")

CONFIG_OPT = typer.Option("configs/rag.yaml", "--config", "-c", help="RAG config file")
GATE_OPT = typer.Option("configs/gate.yaml", "--gate-config", help="Gate config file")


@app.command()
def ingest(config: str = CONFIG_OPT) -> None:
    """Build the Chroma index for the configured corpus."""
    n = ingest_mod.ingest(load_config(config))
    typer.echo(f"Indexed {n} chunks")


@app.command()
def ask(question: str, config: str = CONFIG_OPT) -> None:
    """Ask one question to the RAG (debugging helper)."""
    result = rag.answer(question, load_config(config))
    typer.echo(result.answer)
    typer.echo(f"\n[{result.latency_s:.1f}s, {len(result.contexts)} contexts]")


@app.command()
def evaluate(config: str = CONFIG_OPT, output_dir: str = "reports") -> None:
    """Run RAGAS on the question set and log to MLflow."""
    metrics = evaluate_mod.evaluate(load_config(config), output_dir)
    typer.echo(json.dumps(metrics, indent=2))


@app.command()
def gate(metrics_file: str, gate_config: str = GATE_OPT, baseline_file: str | None = None) -> None:
    """Check metrics JSON against the gate; exit 1 on violation."""
    with open(metrics_file, encoding="utf-8") as f:
        metrics = json.load(f)
    baseline = None
    if baseline_file:
        with open(baseline_file, encoding="utf-8") as f:
            baseline = json.load(f)
    violations = gate_mod.check_gate(metrics, load_config(gate_config), baseline)
    if violations:
        typer.echo("QUALITY GATE FAILED:")
        for v in violations:
            typer.echo(f"  - {v}")
        sys.exit(1)
    typer.echo("Quality gate passed")


@app.command()
def report(
    per_question_csv: str,
    gate_config: str = GATE_OPT,
    output: str = "reports/error_analysis.md",
) -> None:
    """Generate the error analysis markdown report."""
    path = error_analysis.build_report(per_question_csv, load_config(gate_config), output)
    typer.echo(f"Report written to {path}")


if __name__ == "__main__":
    app()
