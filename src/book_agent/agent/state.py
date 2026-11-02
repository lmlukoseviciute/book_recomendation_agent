from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages


class BookAgentState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    question: str
    snapshot_id: str
    prompt_name: str
    retrieved_books: list[dict[str, Any]]
    detailed_books: list[dict[str, Any]]
    basket_total: dict[str, Any] | None
    tool_rounds: int
    repair_attempts: int
    validation_errors: list[str]
    final_response: dict[str, Any] | None
    token_usage: dict[str, int]
    tool_call_count: int
    tool_error_count: int
