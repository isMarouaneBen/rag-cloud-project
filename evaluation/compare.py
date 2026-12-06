"""J8 benchmark: compare two evaluation runs (A vs B), analyse errors, write the verdict.

    python evaluation/compare.py --a report_A --b report_B

Reads ``evaluation/reports/<a>.json`` and ``<b>.json`` (produced by ``run_eval.py``) and writes,
next to them:

    comparison_AB.md    metrics table + per-config error analysis + provisional recommendation
    comparison_AB.json  the same, machine-readable
    comparison_AB.csv   one row per metric (A, B, delta, winner)
    comparison_AB.svg    grouped bar chart of the quality metrics (0..1), no dependency

The recommendation is a transparent heuristic over the gate-relevant metrics; the final choice of
configuration is the human deliverable (see docs/J8-benchmark.md). No network, no plotting library.

Differences are also tested question by question (both runs use the same golden set): a 95 %
paired bootstrap interval on each RAGAS metric, over the questions both configurations answered,
and an exact McNemar test on answered/abstained for the sourceable questions. A difference whose
interval contains 0 is not established by the run, whatever its size.
"""

import argparse
import csv
import json
import math
import random
from pathlib import Path

from eki.domain import error_analysis

ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT / "evaluation" / "reports"

# Metrics in [0,1] where higher is better (the only ones that share an axis on the chart).
QUALITY_METRICS = (
    "faithfulness",
    "answer_relevancy",
    "context_precision",
    "citation_accuracy",
    "abstention_accuracy",
)
# Metrics where lower is better, kept out of the quality chart (different scale / direction).
COST_METRICS = ("acl_leaks", "latency_p50_ms", "latency_p95_ms", "tokens_total")

SERIES_COLORS = {
    "A": "#257de0",
    "B": "#f47230",
}  # validated categorical slots 1 & 2 (light mode)


RAGAS_METRICS = ("faithfulness", "answer_relevancy", "context_precision")
BOOTSTRAP_RESAMPLES = 10_000


def paired_ragas_delta(
    rows_a: list[dict],
    rows_b: list[dict],
    metric: str,
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = 0,
) -> dict:
    """Mean B-A difference of one RAGAS metric over the questions both runs scored, with a
    seeded 95 % percentile bootstrap interval. ``n`` is 0 when the reports carry no per-question
    scores (runs made before run_eval.py kept them)."""
    a = {r["id"]: r["ragas"][metric] for r in rows_a if r.get("ragas")}
    b = {r["id"]: r["ragas"][metric] for r in rows_b if r.get("ragas")}
    diffs = [b[q] - a[q] for q in sorted(a.keys() & b.keys())]
    if not diffs:
        return {
            "metric": metric,
            "n": 0,
            "delta": None,
            "ci_low": None,
            "ci_high": None,
        }
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(resamples))
    return {
        "metric": metric,
        "n": n,
        "delta": sum(diffs) / n,
        "ci_low": means[int(0.025 * (resamples - 1))],
        "ci_high": means[int(0.975 * (resamples - 1))],
    }


def mcnemar_answered(rows_a: list[dict], rows_b: list[dict]) -> dict:
    """Exact two-sided McNemar test on answered vs abstained, sourceable questions only.

    ``a_only``: answered by A, abstained by B; ``b_only``: the reverse. Only these discordant
    questions carry information about which configuration answers more often."""
    b_by_id = {r["id"]: r for r in rows_b}
    a_only = b_only = 0
    for ra in rows_a:
        rb = b_by_id.get(ra["id"])
        if ra.get("category") != "sourceable" or rb is None:
            continue
        if not ra.get("abstained") and rb.get("abstained"):
            a_only += 1
        elif ra.get("abstained") and not rb.get("abstained"):
            b_only += 1
    n = a_only + b_only
    tail = (
        sum(math.comb(n, k) for k in range(min(a_only, b_only) + 1)) / 2**n
        if n
        else 1.0
    )
    return {"a_only": a_only, "b_only": b_only, "p_value": min(1.0, 2 * tail)}


def load_report(name: str) -> dict:
    path = REPORTS_DIR / f"{name}.json"
    if not path.exists():
        raise SystemExit(f"Missing report: {path}. Run run_eval.py first.")
    return json.loads(path.read_text(encoding="utf-8"))


def _fmt(value) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def grouped_bar_svg(title: str, labels: list[str], a_vals: list, b_vals: list) -> str:
    """Grouped bar chart for metrics in [0,1]. Direct value labels; recessive axis; no deps."""
    width, height = 760, 440
    m_left, m_right, m_top, m_bottom = 56, 24, 70, 96
    plot_w = width - m_left - m_right
    plot_h = height - m_top - m_bottom
    baseline_y = m_top + plot_h
    ink, ink2 = "#191919", "#666666"
    grid, axis = "#e7e7e7", "#c2c2c2"
    n = max(len(labels), 1)
    group_w = plot_w / n
    bar_w = min(42, (group_w - 10) / 2 - 1)  # two bars + a 2px surface gap
    svg_open = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui,-apple-system,Segoe UI,sans-serif">'
    )
    parts = [
        svg_open,
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{m_left}" y="30" fill="{ink}" font-size="17" font-weight="600">{title}</text>',
    ]
    # legend
    lx = m_left
    for key in ("A", "B"):
        parts.append(
            f'<rect x="{lx}" y="44" width="12" height="12" rx="3" fill="{SERIES_COLORS[key]}"/>'
        )
        parts.append(
            f'<text x="{lx + 18}" y="54" fill="{ink2}" font-size="13">Config {key}</text>'
        )
        lx += 96
    # gridlines + y ticks (0..1)
    for t in range(5):
        frac = t / 4
        y = baseline_y - frac * plot_h
        parts.append(
            f'<line x1="{m_left}" y1="{y:.1f}" x2="{m_left + plot_w}" y2="{y:.1f}" '
            f'stroke="{grid}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{m_left - 10}" y="{y + 4:.1f}" fill="{ink2}" font-size="11" '
            f'text-anchor="end" font-variant-numeric="tabular-nums">{frac:.2f}</text>'
        )
    parts.append(
        f'<line x1="{m_left}" y1="{baseline_y}" x2="{m_left + plot_w}" y2="{baseline_y}" '
        f'stroke="{axis}" stroke-width="1"/>'
    )

    def bar(cx: float, value, color: str) -> None:
        if value is None:
            parts.append(
                f'<text x="{cx:.1f}" y="{baseline_y - 6:.1f}" fill="{ink2}" font-size="10" '
                f'text-anchor="middle">n/a</text>'
            )
            return
        h = max(0.0, min(1.0, float(value))) * plot_h
        y = baseline_y - h
        label_y = min(y - 5, baseline_y - 5)
        if (
            h >= 1
        ):  # draw the bar only when it has visible height; round top corners only
            r = min(4.0, bar_w / 2, h / 2)
            parts.append(
                f'<path d="M{cx - bar_w / 2:.1f},{baseline_y} V{y + r:.1f} q0,{-r} {r},{-r} '
                f'h{bar_w - 2 * r:.1f} q{r},0 {r},{r} V{baseline_y} Z" fill="{color}"/>'
            )
        parts.append(
            f'<text x="{cx:.1f}" y="{label_y:.1f}" fill="{ink}" font-size="11" '
            f'text-anchor="middle" font-variant-numeric="tabular-nums">{float(value):.2f}</text>'
        )

    for i, label in enumerate(labels):
        gx = m_left + i * group_w + group_w / 2
        bar(gx - (bar_w / 2 + 1), a_vals[i], SERIES_COLORS["A"])
        bar(gx + (bar_w / 2 + 1), b_vals[i], SERIES_COLORS["B"])
        # wrap long metric labels onto two lines
        words = label.replace("_", " ").split()
        mid = (len(words) + 1) // 2
        line1, line2 = " ".join(words[:mid]), " ".join(words[mid:])
        parts.append(
            f'<text x="{gx:.1f}" y="{baseline_y + 20:.1f}" fill="{ink2}" font-size="11" '
            f'text-anchor="middle">{line1}</text>'
        )
        if line2:
            parts.append(
                f'<text x="{gx:.1f}" y="{baseline_y + 34:.1f}" fill="{ink2}" '
                f'font-size="11" text-anchor="middle">{line2}</text>'
            )
    parts.append("</svg>")
    return "\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--a", default="report_A", help="basename of config A report (no .json)"
    )
    parser.add_argument(
        "--b", default="report_B", help="basename of config B report (no .json)"
    )
    args = parser.parse_args()

    rep_a, rep_b = load_report(args.a), load_report(args.b)
    ma, mb = rep_a["metrics"], rep_b["metrics"]
    errors_a = error_analysis.summarize(rep_a["rows"])
    errors_b = error_analysis.summarize(rep_b["rows"])

    # Per-metric comparison. Higher-is-better for quality, lower-is-better for cost.
    rows = []
    for metric in QUALITY_METRICS + COST_METRICS:
        va, vb = ma.get(metric), mb.get(metric)
        lower_better = metric in COST_METRICS
        winner = ""
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)) and va != vb:
            a_better = (va < vb) if lower_better else (va > vb)
            winner = "A" if a_better else "B"
        delta = (
            (vb - va)
            if isinstance(va, (int, float)) and isinstance(vb, (int, float))
            else None
        )
        rows.append(
            {
                "metric": metric,
                "A": va,
                "B": vb,
                "delta_B_minus_A": delta,
                "winner": winner,
            }
        )

    quality_wins = {"A": 0, "B": 0}
    for r in rows:
        if r["metric"] in QUALITY_METRICS and r["winner"]:
            quality_wins[r["winner"]] += 1

    # Provisional recommendation: more quality-metric wins, tie-broken by lower fault rate.
    if quality_wins["A"] != quality_wins["B"]:
        pick = "A" if quality_wins["A"] > quality_wins["B"] else "B"
    elif errors_a["fault_rate"] != errors_b["fault_rate"]:
        pick = "A" if errors_a["fault_rate"] < errors_b["fault_rate"] else "B"
    else:
        pick = "A"  # tie: prefer the simpler dense baseline
    significance = {
        "ragas": [
            paired_ragas_delta(rep_a["rows"], rep_b["rows"], m) for m in RAGAS_METRICS
        ],
        "answered": mcnemar_answered(rep_a["rows"], rep_b["rows"]),
    }

    recommendation = {
        "provisional_pick": pick,
        "quality_wins": quality_wins,
        "fault_rate": {"A": errors_a["fault_rate"], "B": errors_b["fault_rate"]},
        "note": "Heuristique transparente ; le choix final est documenté à la main (J8).",
    }

    comparison = {
        "a": {
            "tag": rep_a.get("tag"),
            "mode": rep_a.get("mode"),
            "metrics": ma,
            "errors": errors_a,
        },
        "b": {
            "tag": rep_b.get("tag"),
            "mode": rep_b.get("mode"),
            "metrics": mb,
            "errors": errors_b,
        },
        "table": rows,
        "significance": significance,
        "recommendation": recommendation,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "comparison_AB.json").write_text(
        json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (REPORTS_DIR / "comparison_AB.csv").open(
        "w", encoding="utf-8", newline=""
    ) as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["metric", "A", "B", "delta_B_minus_A", "winner"]
        )
        writer.writeheader()
        writer.writerows(rows)

    # Quality chart: metrics present (as a number) in at least one report.
    chart_labels, a_vals, b_vals = [], [], []
    for metric in QUALITY_METRICS:
        va, vb = ma.get(metric), mb.get(metric)
        if isinstance(va, (int, float)) or isinstance(vb, (int, float)):
            chart_labels.append(metric)
            a_vals.append(va if isinstance(va, (int, float)) else None)
            b_vals.append(vb if isinstance(vb, (int, float)) else None)
    svg = grouped_bar_svg(
        "Qualité A vs B (plus haut = mieux)", chart_labels, a_vals, b_vals
    )
    (REPORTS_DIR / "comparison_AB.svg").write_text(svg, encoding="utf-8")

    # Markdown report
    md = ["# Comparatif A/B", ""]
    md.append(f"- **A** ({rep_a.get('tag')}) — mode `{rep_a.get('mode')}`")
    md.append(f"- **B** ({rep_b.get('tag')}) — mode `{rep_b.get('mode')}`")
    md.append("")
    md.append("![Qualité A vs B](comparison_AB.svg)")
    md.append("")
    md.append("## Métriques")
    md.append("")
    md.append("| Métrique | A | B | Δ (B−A) | Gagnant |")
    md.append("|---|---|---|---|---|")
    for r in rows:
        md.append(
            f"| {r['metric']} | {_fmt(r['A'])} | {_fmt(r['B'])} | {_fmt(r['delta_B_minus_A'])} "
            f"| {r['winner'] or '—'} |"
        )
    md.append("")
    md.append("## Analyse d'erreurs")
    md.append("")
    md.append("| Catégorie | A | B |")
    md.append("|---|---|---|")
    for cat in error_analysis.CATEGORIES:
        md.append(f"| {cat} | {errors_a['counts'][cat]} | {errors_b['counts'][cat]} |")
    md.append(
        f"| **fautes / taux** | {errors_a['faults']} ({errors_a['fault_rate']}) "
        f"| {errors_b['faults']} ({errors_b['fault_rate']}) |"
    )
    md.append("")
    md.append("## Significativité (questions appariées)")
    md.append("")
    md.append("| Métrique | n | Δ (B−A) | IC 95 % (bootstrap) | Établi ? |")
    md.append("|---|---|---|---|---|")
    for s in significance["ragas"]:
        if not s["n"]:
            md.append(f"| {s['metric']} | 0 | n/a | scores par question absents | — |")
            continue
        established = (
            "oui" if s["ci_low"] > 0 or s["ci_high"] < 0 else "non (0 dans l'IC)"
        )
        md.append(
            f"| {s['metric']} | {s['n']} | {s['delta']:+.3f} "
            f"| [{s['ci_low']:+.3f} ; {s['ci_high']:+.3f}] | {established} |"
        )
    ans = significance["answered"]
    md.append("")
    md.append(
        f"Réponse vs abstention (sourçables, McNemar exact) : répondu par A seul = {ans['a_only']}, "
        f"par B seul = {ans['b_only']}, p = {ans['p_value']:.3f}."
    )
    md.append("")
    md.append("## Recommandation (provisoire)")
    md.append("")
    md.append(
        f"Configuration **{pick}** — victoires qualité A={quality_wins['A']} / "
        f"B={quality_wins['B']}, taux de fautes A={errors_a['fault_rate']} / "
        f"B={errors_b['fault_rate']}."
    )
    md.append("")
    md.append(
        "> Heuristique automatique. Le choix final, justifié, est dans `docs/J8-benchmark.md`."
    )
    md.append("")
    (REPORTS_DIR / "comparison_AB.md").write_text("\n".join(md), encoding="utf-8")

    print(
        json.dumps(
            {"recommendation": recommendation, "quality_wins": quality_wins},
            ensure_ascii=True,
            indent=2,
        )
    )
    print(f"\nComparison written to {REPORTS_DIR}")


if __name__ == "__main__":
    main()
