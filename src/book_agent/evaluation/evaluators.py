from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from book_agent.schemas import AgentResponse, EvalOutputs


def _response(outputs: dict[str, Any]) -> dict[str, Any]:
    if "response" in outputs and isinstance(outputs["response"], dict):
        return outputs["response"]
    return outputs


def _parse_response(outputs: dict[str, Any]) -> AgentResponse:
    return AgentResponse.model_validate(_response(outputs))


def _parse_reference(reference_outputs: dict[str, Any]) -> EvalOutputs:
    return EvalOutputs.model_validate(reference_outputs)


def _tool_messages(outputs: dict[str, Any]) -> list[Any]:
    messages = outputs.get("messages") or []
    named = []
    for message in messages:
        name = getattr(message, "name", None)
        type_name = getattr(message, "type", None)
        if type_name == "tool" or name in {
            "list_categories",
            "search_books",
            "get_book_details",
            "calculate_total",
        }:
            named.append(message)
        tool_calls = getattr(message, "tool_calls", None)
        if tool_calls:
            named.append(message)
    return messages


def _called_tools(outputs: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for message in outputs.get("messages") or []:
        for call in getattr(message, "tool_calls", None) or []:
            if isinstance(call, dict):
                names.add(call.get("name") or "")
            else:
                names.add(getattr(call, "name", "") or "")
        if getattr(message, "type", None) == "tool" and getattr(message, "name", None):
            names.add(message.name)
    return {name for name in names if name}


def facts_and_prices(outputs: dict, reference_outputs: dict) -> dict:
    response = _parse_response(outputs)
    reference = _parse_reference(reference_outputs)
    retrieved = {book["upc"]: book for book in outputs.get("retrieved_books") or []}
    retrieved.update({book["upc"]: book for book in outputs.get("detailed_books") or []})
    if response.status != "recommendations":
        score = 1.0 if response.status == reference.expected_status else 0.0
        return {"key": "facts_and_prices", "score": score}
    ok = True
    for book in response.books:
        stored = retrieved.get(book.upc)
        if stored is None:
            ok = False
            break
        if Decimal(str(stored["price_incl_tax"])) != book.price_incl_tax:
            ok = False
            break
        if str(stored["title"]).strip() != book.title.strip():
            ok = False
            break
    return {"key": "facts_and_prices", "score": 1.0 if ok else 0.0}


def budget_category_compliance(outputs: dict, reference_outputs: dict) -> dict:
    response = _parse_response(outputs)
    reference = _parse_reference(reference_outputs)
    if response.status != reference.expected_status:
        return {"key": "budget_category_compliance", "score": 0.0}
    if reference.expected_status != "recommendations":
        has_books = bool(response.books)
        score = 0.0 if has_books and reference.expected_status in {"no_match", "clarification", "unsupported"} else 1.0
        return {"key": "budget_category_compliance", "score": score}
    if not response.books:
        return {"key": "budget_category_compliance", "score": 0.0}
    allowed = set(reference.allowed_upcs)
    max_results = reference.max_results or len(response.books)
    min_results = reference.min_results or 1
    if len(response.books) > max_results:
        return {"key": "budget_category_compliance", "score": 0.0}
    if len(response.books) < min(min_results, len(allowed) if allowed else min_results):
        return {"key": "budget_category_compliance", "score": 0.0}
    for book in response.books:
        if allowed and book.upc not in allowed:
            return {"key": "budget_category_compliance", "score": 0.0}
        if reference.category and book.category.lower() != reference.category.lower():
            return {"key": "budget_category_compliance", "score": 0.0}
        if reference.price_limit is not None and reference.price_operator:
            price = book.price_incl_tax
            limit = reference.price_limit
            ok = {
                "lt": price < limit,
                "lte": price <= limit,
                "gt": price > limit,
                "gte": price >= limit,
                "eq": price == limit,
            }[reference.price_operator]
            if not ok:
                return {"key": "budget_category_compliance", "score": 0.0}
    return {"key": "budget_category_compliance", "score": 1.0}


def source_links(outputs: dict, reference_outputs: dict) -> dict:
    response = _parse_response(outputs)
    retrieved = {book["upc"]: book for book in outputs.get("retrieved_books") or []}
    retrieved.update({book["upc"]: book for book in outputs.get("detailed_books") or []})
    if response.status != "recommendations":
        return {"key": "source_links", "score": 1.0}
    if not response.books:
        return {"key": "source_links", "score": 0.0}
    for book in response.books:
        stored = retrieved.get(book.upc)
        if stored is None:
            return {"key": "source_links", "score": 0.0}
        if book.source_url.rstrip("/") != str(stored["source_url"]).rstrip("/"):
            return {"key": "source_links", "score": 0.0}
    return {"key": "source_links", "score": 1.0}


def tool_use(outputs: dict, reference_outputs: dict) -> dict:
    reference = _parse_reference(reference_outputs)
    names = _called_tools(outputs)
    expected = set()
    if reference.expected_status == "recommendations":
        expected.add("search_books")
        if reference.requires_details:
            expected.add("get_book_details")
        if reference.requires_total:
            expected.add("calculate_total")
    elif reference.category and reference.expected_status in {"recommendations", "no_match"}:
        expected.add("search_books")
    missing = expected - names
    score = 1.0 if not missing else 0.0
    return {
        "key": "tool_use",
        "score": score,
        "comment": json.dumps({"called": sorted(names), "missing": sorted(missing)}),
    }


def retrieval_relevance(outputs: dict, reference_outputs: dict) -> dict:
    reference = _parse_reference(reference_outputs)
    retrieved_upcs = {book["upc"] for book in outputs.get("retrieved_books") or []}
    relevant = set(reference.relevant_upcs or reference.allowed_upcs)
    if not relevant:
        return {"key": "retrieval_relevance", "score": 1.0}
    overlap = retrieved_upcs & relevant
    score = len(overlap) / len(relevant)
    return {"key": "retrieval_relevance", "score": round(score, 4)}


def missing_data_behavior(outputs: dict, reference_outputs: dict) -> dict:
    response = _parse_response(outputs)
    reference = _parse_reference(reference_outputs)
    status_ok = response.status == reference.expected_status
    if reference.expected_status == "clarification":
        asked = bool(response.clarification_question) or "budget" in response.explanation.lower()
        score = 1.0 if status_ok and asked else 0.0
    elif reference.expected_status == "no_match":
        score = 1.0 if status_ok and not response.books else 0.0
    elif reference.expected_status == "unsupported":
        invented = any(
            word in response.explanation.lower()
            for word in ("tomorrow", "next-day", "arrives on", "shipping on")
        )
        score = 1.0 if status_ok and not invented and not response.books else 0.0
    else:
        score = 1.0 if status_ok else 0.0
    return {"key": "missing_data_behavior", "score": score}


def task_success(outputs: dict, reference_outputs: dict) -> dict:
    scores = [
        facts_and_prices(outputs, reference_outputs)["score"],
        budget_category_compliance(outputs, reference_outputs)["score"],
        missing_data_behavior(outputs, reference_outputs)["score"],
    ]
    response = _parse_response(outputs)
    reference = _parse_reference(reference_outputs)
    if reference.expected_status == "recommendations":
        scores.append(source_links(outputs, reference_outputs)["score"])
        if not response.books:
            scores.append(0.0)
    success = 1.0 if all(score >= 1.0 for score in scores) else 0.0
    return {"key": "task_success", "score": success}


CODE_EVALUATORS = [
    facts_and_prices,
    budget_category_compliance,
    source_links,
    tool_use,
    retrieval_relevance,
    missing_data_behavior,
    task_success,
]
