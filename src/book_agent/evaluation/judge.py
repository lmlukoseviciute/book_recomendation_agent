from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from book_agent.agent.graph import build_model

JUDGE_PROMPT = (Path(__file__).resolve().parent / "judge_prompt.txt").read_text(encoding="utf-8")


def explanation_quality(outputs: dict, inputs: dict, reference_outputs: dict | None = None) -> dict:
    """LLM judge. Cost should be reported separately from the shopping agent."""
    model = build_model(temperature=0)
    evidence = {
        "retrieved_books": outputs.get("retrieved_books") or [],
        "detailed_books": outputs.get("detailed_books") or [],
    }
    user = (
        JUDGE_PROMPT
        + "\n\nQuestion:\n"
        + inputs.get("question", "")
        + "\n\nAgent response:\n"
        + json.dumps(outputs.get("response") or {}, ensure_ascii=False)
        + "\n\nEvidence:\n"
        + json.dumps(evidence, ensure_ascii=False)
    )
    result = model.invoke(user)
    content = result.content if hasattr(result, "content") else str(result)
    usage = getattr(result, "usage_metadata", None) or {}
    try:
        parsed = json.loads(content)
        score = float(parsed.get("score", 0))
        comment = str(parsed.get("comment", ""))
    except (json.JSONDecodeError, TypeError, ValueError):
        score = 0.0
        comment = f"judge_parse_error: {content[:200]}"
    return {
        "key": "explanation_quality",
        "score": score,
        "comment": comment,
        "metadata": {
            "judge_token_usage": {
                "input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
                "total_tokens": usage.get("total_tokens"),
            }
        },
    }


def score_locally(outputs: dict[str, Any], example: dict[str, Any], include_judge: bool = False) -> dict[str, Any]:
    from book_agent.evaluation.evaluators import CODE_EVALUATORS

    reference = example.get("outputs") or {}
    inputs = example.get("inputs") or {}
    metrics = {}
    for fn in CODE_EVALUATORS:
        result = fn(outputs, reference)
        metrics[result["key"]] = result
    if include_judge:
        metrics["explanation_quality"] = explanation_quality(outputs, inputs, reference)
    return metrics
