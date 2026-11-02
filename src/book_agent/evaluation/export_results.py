from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
REPORTS = ROOT / "reports"

METRIC_KEYS = [
    "task_success",
    "budget_category_compliance",
    "facts_and_prices",
    "source_links",
    "tool_use",
    "retrieval_relevance",
    "missing_data_behavior",
    "explanation_quality",
]


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    index = min(len(ordered) - 1, max(0, round((q / 100) * (len(ordered) - 1))))
    return ordered[index]


def _mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


def load_experiment_rows(*paths: Path) -> list[dict[str, Any]]:
    rows = []
    for path in paths:
        if path.exists():
            rows.extend(json.loads(path.read_text(encoding="utf-8")))
    return rows


def flatten_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    flat = []
    for row in rows:
        metrics = {key: (row.get("metrics") or {}).get(key, {}).get("score") for key in METRIC_KEYS}
        outputs = row.get("outputs") or {}
        usage = outputs.get("token_usage") or {}
        flat.append(
            {
                "experiment": row.get("prompt_name"),
                "split": row.get("split"),
                "case_id": row.get("case_id"),
                "case_type": row.get("case_type"),
                "latency_ms": outputs.get("latency_ms"),
                "tool_calls": outputs.get("tool_call_count"),
                "tool_errors": outputs.get("tool_error_count"),
                "repairs": outputs.get("repair_attempts"),
                "input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
                "total_tokens": usage.get("total_tokens"),
                "agent_cost": None,
                "judge_cost": (row.get("metrics") or {})
                .get("explanation_quality", {})
                .get("metadata", {})
                .get("judge_token_usage"),
                **metrics,
            }
        )
    return flat


def write_comparison_csv(rows: list[dict[str, Any]], path: Path | None = None) -> Path:
    path = path or REPORTS / "comparison.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "experiment",
        "split",
        "case_id",
        "case_type",
        *METRIC_KEYS,
        "latency_ms",
        "tool_calls",
        "tool_errors",
        "repairs",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "agent_cost",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(flatten_rows(rows))
    return path


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in flatten_rows(rows):
        grouped[(row["experiment"], row["split"])].append(row)
    summary = {}
    for key, items in grouped.items():
        latencies = [float(item["latency_ms"]) for item in items if item.get("latency_ms") is not None]
        tokens = [float(item["total_tokens"]) for item in items if item.get("total_tokens")]
        summary[f"{key[0]}:{key[1]}"] = {
            "n": len(items),
            "task_success_rate": _mean([float(item["task_success"] or 0) for item in items]),
            "constraint_compliance": _mean(
                [float(item["budget_category_compliance"] or 0) for item in items]
            ),
            "retrieval_relevance": _mean(
                [float(item["retrieval_relevance"]) for item in items if item.get("retrieval_relevance") is not None]
            ),
            "explanation_quality": _mean(
                [float(item["explanation_quality"]) for item in items if item.get("explanation_quality") is not None]
            ),
            "median_latency_ms": statistics.median(latencies) if latencies else None,
            "p95_latency_ms": _percentile(latencies, 95),
            "mean_tool_calls": _mean([float(item["tool_calls"] or 0) for item in items]),
            "mean_tool_errors": _mean([float(item["tool_errors"] or 0) for item in items]),
            "mean_repairs": _mean([float(item["repairs"] or 0) for item in items]),
            "mean_total_tokens": _mean(tokens),
            "agent_cost": None,
            "judge_cost": None,
        }
    return summary


def write_evaluation_report(rows: list[dict[str, Any]], path: Path | None = None) -> Path:
    path = path or REPORTS / "evaluation_report.md"
    summary = summarize(rows)
    lines = [
        "# Evaluation report",
        "",
        "Baseline and improved experiments share the same model, tools, graph, snapshot, evaluators, and settings.",
        "Only the system prompt differs. Development (20) and held-out (10) questions are reported separately.",
        "",
        "LangSmith cost reporting depends on available usage information and model pricing; missing values stay unavailable.",
        "LLM-judge token use is tracked separately from the shopping agent.",
        "",
    ]
    for label, stats in sorted(summary.items()):
        lines.append(f"## {label}")
        lines.append("")
        for key, value in stats.items():
            rendered = "unavailable" if value is None else value
            lines.append(f"- **{key}**: {rendered}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def export_from_reports() -> None:
    paths = sorted(REPORTS.glob("experiment_*.json"))
    rows = load_experiment_rows(*paths)
    if not rows:
        write_comparison_csv([])
        write_evaluation_report([])
        return
    write_comparison_csv(rows)
    write_evaluation_report(rows)
