from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from book_agent.agent.graph import target_for_experiment
from book_agent.config import get_settings
from book_agent.evaluation.evaluators import CODE_EVALUATORS
from book_agent.evaluation.judge import explanation_quality, score_locally
from book_agent.evaluation.upload_dataset import load_questions

ROOT = Path(__file__).resolve().parents[3]
REPORTS = ROOT / "reports"


def _filter_split(examples: list[dict], split: str | None) -> list[dict]:
    if not split:
        return examples
    return [item for item in examples if item.get("metadata", {}).get("split") == split]


def run_local_experiment(
    prompt_name: Literal["baseline", "improved"],
    split: str | None = None,
    include_judge: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    examples = _filter_split(load_questions(), split)
    if limit:
        examples = examples[:limit]
    target = target_for_experiment(prompt_name)
    rows = []
    for example in examples:
        outputs = target(example["inputs"])
        metrics = score_locally(outputs, example, include_judge=include_judge)
        rows.append(
            {
                "case_id": example["case_id"],
                "split": example["metadata"]["split"],
                "case_type": example["metadata"]["case_type"],
                "prompt_name": prompt_name,
                "question": example["inputs"]["question"],
                "outputs": {
                    "response": outputs["response"],
                    "retrieved_books": outputs["retrieved_books"],
                    "tool_rounds": outputs["tool_rounds"],
                    "repair_attempts": outputs["repair_attempts"],
                    "tool_call_count": outputs["tool_call_count"],
                    "tool_error_count": outputs["tool_error_count"],
                    "token_usage": outputs["token_usage"],
                    "latency_ms": outputs["latency_ms"],
                    "validation_errors": outputs["validation_errors"],
                },
                "metrics": metrics,
            }
        )
    REPORTS.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS / f"experiment_{prompt_name}_{split or 'all'}.json"
    out_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"path": str(out_path), "n": len(rows), "rows": rows}


def run_langsmith_experiment(
    prompt_name: Literal["baseline", "improved"],
    split: str | None = None,
    include_judge: bool = True,
) -> Any:
    from langsmith import Client

    settings = get_settings()
    client = Client()
    evaluators = list(CODE_EVALUATORS)
    if include_judge:
        evaluators.append(explanation_quality)
    examples = _filter_split(load_questions(), split)
    data = [
        {
            "inputs": item["inputs"],
            "outputs": item["outputs"],
            "metadata": item["metadata"] | {"case_id": item["case_id"]},
        }
        for item in examples
    ]
    return client.evaluate(
        target_for_experiment(prompt_name),
        data=data,
        evaluators=evaluators,
        experiment_prefix=f"{prompt_name}-{split or 'all'}",
        metadata={
            "prompt": prompt_name,
            "snapshot_id": settings.snapshot_id,
            "model": settings.openai_model,
            "split": split,
        },
        max_concurrency=2,
    )
