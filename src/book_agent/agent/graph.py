from __future__ import annotations

import os
import time
from typing import Any, Literal

from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from book_agent.agent.nodes import (
    bump_repair,
    load_prompt,
    make_agent_node,
    make_finalize_node,
    make_tools_node,
    route_after_agent,
    route_after_validate,
    validate_response,
)
from book_agent.agent.state import BookAgentState
from book_agent.agent.tools import build_tools
from book_agent.config import get_settings
from book_agent.db import CatalogueRepository, PostgresCatalogue
from book_agent.schemas import AgentResponse

try:
    from langchain.chat_models import init_chat_model
except ImportError:  # pragma: no cover
    init_chat_model = None
    from langchain_openai import ChatOpenAI


def configure_tracing() -> None:
    settings = get_settings()
    if settings.langchain_tracing_v2 and settings.langchain_api_key:
        os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
        os.environ.setdefault("LANGCHAIN_API_KEY", settings.langchain_api_key)
        os.environ.setdefault("LANGCHAIN_PROJECT", settings.langchain_project)
    if settings.openai_api_key:
        os.environ.setdefault("OPENAI_API_KEY", settings.openai_api_key)


def build_model(temperature: float = 0):
    settings = get_settings()
    configure_tracing()
    if init_chat_model is not None:
        return init_chat_model(settings.openai_model, temperature=temperature)
    return ChatOpenAI(model=settings.openai_model, temperature=temperature)


def build_graph(repo: CatalogueRepository | None = None, prompt_name: str = "baseline"):
    repo = repo or PostgresCatalogue()
    tools = build_tools(repo)
    model = build_model()
    model_with_tools = model.bind_tools(tools)
    structured = model.with_structured_output(AgentResponse)
    graph = StateGraph(BookAgentState)
    graph.add_node("agent", make_agent_node(model_with_tools))
    graph.add_node("tools", make_tools_node(ToolNode(tools)))
    graph.add_node("finalize", make_finalize_node(structured))
    graph.add_node("validate", validate_response)
    graph.add_node("repair", bump_repair)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools": "tools", "finalize": "finalize"},
    )
    graph.add_edge("tools", "agent")
    graph.add_edge("finalize", "validate")
    graph.add_conditional_edges(
        "validate",
        route_after_validate,
        {"agent": "repair", "end": END},
    )
    graph.add_edge("repair", "agent")
    compiled = graph.compile()
    compiled.prompt_name = prompt_name  # type: ignore[attr-defined]
    compiled.snapshot_id = repo.snapshot_id  # type: ignore[attr-defined]
    return compiled


def invoke_agent(
    question: str,
    prompt_name: str = "baseline",
    repo: CatalogueRepository | None = None,
) -> dict[str, Any]:
    repo = repo or PostgresCatalogue()
    app = build_graph(repo=repo, prompt_name=prompt_name)
    started = time.perf_counter()
    state = app.invoke(
        {
            "question": question,
            "snapshot_id": repo.snapshot_id,
            "prompt_name": prompt_name,
            "retrieved_books": [],
            "detailed_books": [],
            "tool_rounds": 0,
            "repair_attempts": 0,
            "validation_errors": [],
            "token_usage": {},
            "tool_call_count": 0,
            "tool_error_count": 0,
        }
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    response = state.get("final_response") or {
        "status": "unsupported",
        "books": [],
        "explanation": "The agent did not produce a structured response.",
        "clarification_question": None,
    }
    return {
        "question": question,
        "prompt_name": prompt_name,
        "snapshot_id": repo.snapshot_id,
        "response": response,
        "retrieved_books": state.get("retrieved_books") or [],
        "detailed_books": state.get("detailed_books") or [],
        "messages": state.get("messages") or [],
        "tool_rounds": state.get("tool_rounds") or 0,
        "repair_attempts": state.get("repair_attempts") or 0,
        "validation_errors": state.get("validation_errors") or [],
        "token_usage": state.get("token_usage") or {},
        "tool_call_count": state.get("tool_call_count") or 0,
        "tool_error_count": state.get("tool_error_count") or 0,
        "latency_ms": elapsed_ms,
    }


def target_for_experiment(prompt_name: Literal["baseline", "improved"], repo: CatalogueRepository | None = None):
    def _run(inputs: dict) -> dict:
        result = invoke_agent(inputs["question"], prompt_name=prompt_name, repo=repo)
        return {
            "response": result["response"],
            "retrieved_books": result["retrieved_books"],
            "detailed_books": result["detailed_books"],
            "tool_rounds": result["tool_rounds"],
            "repair_attempts": result["repair_attempts"],
            "tool_call_count": result["tool_call_count"],
            "tool_error_count": result["tool_error_count"],
            "token_usage": result["token_usage"],
            "latency_ms": result["latency_ms"],
            "validation_errors": result["validation_errors"],
            "messages": result["messages"],
        }

    return _run


__all__ = ["build_graph", "invoke_agent", "load_prompt", "target_for_experiment"]
