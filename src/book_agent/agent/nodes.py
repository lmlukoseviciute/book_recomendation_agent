from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from book_agent.agent.state import BookAgentState
from book_agent.agent.tools import merge_tool_observation
from book_agent.config import get_settings
from book_agent.schemas import AgentResponse

try:
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
except ImportError:  # pragma: no cover
    from langchain.messages import HumanMessage, SystemMessage, ToolMessage

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"


def load_prompt(name: str) -> str:
    path = PROMPT_DIR / f"{name}.txt"
    return path.read_text(encoding="utf-8").strip()


def _usage_from_message(message: Any) -> dict[str, int]:
    usage = getattr(message, "usage_metadata", None) or {}
    return {
        "input_tokens": int(usage.get("input_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
        "total_tokens": int(usage.get("total_tokens") or 0),
    }


def add_usage(left: dict[str, int], right: dict[str, int]) -> dict[str, int]:
    keys = set(left) | set(right)
    return {key: int(left.get(key, 0)) + int(right.get(key, 0)) for key in keys}


def make_agent_node(model_with_tools):
    def agent_node(state: BookAgentState) -> dict[str, Any]:
        history = list(state.get("messages") or [])
        outgoing: list[Any] = []
        if not history:
            prompt_name = state.get("prompt_name") or "baseline"
            outgoing.extend(
                [
                    SystemMessage(content=load_prompt(prompt_name)),
                    HumanMessage(content=state["question"]),
                ]
            )
            history = list(outgoing)
        errors = state.get("validation_errors") or []
        if errors:
            repair = HumanMessage(
                content=(
                    "Your previous answer failed validation:\n- "
                    + "\n- ".join(errors)
                    + "\nFix it using tools if needed. Do not invent books."
                )
            )
            outgoing.append(repair)
            history = history + [repair]
        response = model_with_tools.invoke(history)
        outgoing.append(response)
        return {
            "messages": outgoing,
            "token_usage": add_usage(state.get("token_usage") or {}, _usage_from_message(response)),
            "validation_errors": [],
        }

    return agent_node


def make_tools_node(tool_node):
    def tools_node(state: BookAgentState) -> dict[str, Any]:
        result = tool_node.invoke(state)
        messages = result.get("messages") or []
        retrieved = list(state.get("retrieved_books") or [])
        detailed = list(state.get("detailed_books") or [])
        basket = state.get("basket_total")
        errors = 0
        for message in messages:
            if not isinstance(message, ToolMessage) and getattr(message, "type", None) != "tool":
                continue
            content = message.content if hasattr(message, "content") else ""
            name = getattr(message, "name", "") or ""
            if getattr(message, "status", None) == "error":
                errors += 1
                continue
            try:
                payload = json.loads(content) if isinstance(content, str) else content
            except json.JSONDecodeError:
                errors += 1
                continue
            if not isinstance(payload, dict):
                continue
            retrieved, detailed, new_basket = merge_tool_observation(
                name, payload, retrieved, detailed
            )
            if new_basket is not None:
                basket = new_basket
        return {
            "messages": messages,
            "retrieved_books": retrieved,
            "detailed_books": detailed,
            "basket_total": basket,
            "tool_rounds": int(state.get("tool_rounds") or 0) + 1,
            "tool_call_count": int(state.get("tool_call_count") or 0) + len(messages),
            "tool_error_count": int(state.get("tool_error_count") or 0) + errors,
        }

    return tools_node


def route_after_agent(state: BookAgentState) -> Literal["tools", "finalize"]:
    settings = get_settings()
    messages = state.get("messages") or []
    if not messages:
        return "finalize"
    last = messages[-1]
    tool_calls = getattr(last, "tool_calls", None) or []
    rounds = int(state.get("tool_rounds") or 0)
    if tool_calls and rounds < settings.max_tool_rounds:
        return "tools"
    return "finalize"


def make_finalize_node(structured_model):
    def finalize_node(state: BookAgentState) -> dict[str, Any]:
        instruction = HumanMessage(
            content=(
                "Produce the structured shopping response now. "
                "Only include books returned by tools. "
                "status must be one of recommendations, no_match, clarification, unsupported."
            )
        )
        response = structured_model.invoke(list(state.get("messages") or []) + [instruction])
        if isinstance(response, AgentResponse):
            payload = response.model_dump(mode="json")
        else:
            content = getattr(response, "content", response)
            if isinstance(content, str):
                payload = json.loads(content)
            else:
                payload = dict(content)
            payload = AgentResponse.model_validate(payload).model_dump(mode="json")
        usage = _usage_from_message(response) if not isinstance(response, AgentResponse) else {}
        return {
            "final_response": payload,
            "token_usage": add_usage(state.get("token_usage") or {}, usage),
        }

    return finalize_node


def validate_response(state: BookAgentState) -> dict[str, Any]:
    response = AgentResponse.model_validate(state.get("final_response") or {})
    known = {book["upc"]: book for book in (state.get("detailed_books") or [])}
    known.update({book["upc"]: book for book in (state.get("retrieved_books") or [])})
    errors: list[str] = []
    if response.status == "recommendations":
        if not response.books:
            errors.append("status is recommendations but no books were returned")
        for book in response.books:
            stored = known.get(book.upc)
            if stored is None:
                errors.append(f"UPC {book.upc} was not retrieved by tools")
                continue
            if book.source_url.rstrip("/") != str(stored["source_url"]).rstrip("/"):
                errors.append(f"source_url for {book.upc} does not match the catalogue")
            stored_price = Decimal(str(stored["price_incl_tax"]))
            if book.price_incl_tax != stored_price:
                errors.append(f"price for {book.upc} does not match stored tax-inclusive price")
            if book.title.strip() != str(stored["title"]).strip():
                errors.append(f"title for {book.upc} does not match the catalogue")
    return {"validation_errors": errors}


def route_after_validate(state: BookAgentState) -> Literal["agent", "end"]:
    settings = get_settings()
    errors = state.get("validation_errors") or []
    repairs = int(state.get("repair_attempts") or 0)
    if errors and repairs < settings.max_repair_attempts:
        return "agent"
    return "end"


def bump_repair(state: BookAgentState) -> dict[str, Any]:
    return {"repair_attempts": int(state.get("repair_attempts") or 0) + 1}
