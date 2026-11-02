from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from book_agent.db import CatalogueRepository
from book_agent.schemas import CalculateTotalArgs, GetBookDetailsArgs, SearchBooksArgs

try:
    from langchain.tools import StructuredTool
except ImportError:  # pragma: no cover
    from langchain_core.tools import StructuredTool


def _dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False)


def build_tools(repo: CatalogueRepository) -> list:
    def list_categories() -> str:
        """Return the actual category names present in the current catalogue snapshot."""
        return _dumps({"categories": repo.list_categories()})

    def search_books(
        category: str | None = None,
        price_operator: str | None = None,
        price_limit: str | None = None,
        in_stock_only: bool = False,
        min_stock: int | None = None,
        keywords: str | None = None,
        min_rating: int | None = None,
        limit: int = 5,
    ) -> str:
        """Filter catalogue books by category, tax-inclusive price, stock, rating, and keywords.

        Use list_categories first when the user names a genre so the category string matches exactly.
        price_operator must be one of lt, lte, gt, gte, eq. 'under £25' is lt; 'up to £25' is lte.
        Prices are tax-inclusive GBP values from the snapshot.
        """
        args = SearchBooksArgs(
            category=category,
            price_operator=price_operator,
            price_limit=price_limit,
            in_stock_only=in_stock_only,
            min_stock=min_stock,
            keywords=keywords,
            min_rating=min_rating,
            limit=limit,
        )
        rows = repo.search_books(args)
        return _dumps({"count": len(rows), "books": rows})

    def get_book_details(upcs: list[str]) -> str:
        """Retrieve descriptions and exact stored details for selected UPCs."""
        args = GetBookDetailsArgs(upcs=upcs)
        rows = repo.get_book_details(args.upcs)
        found = {row["upc"] for row in rows}
        missing = [upc for upc in args.upcs if upc not in found]
        return _dumps({"books": rows, "missing_upcs": missing})

    def calculate_total(upcs: list[str]) -> str:
        """Sum tax-inclusive prices for a basket of UPCs from stored catalogue data."""
        args = CalculateTotalArgs(upcs=upcs)
        return _dumps(repo.calculate_total(args.upcs))

    return [
        StructuredTool.from_function(
            func=list_categories,
            name="list_categories",
            description=list_categories.__doc__,
        ),
        StructuredTool.from_function(
            func=search_books,
            name="search_books",
            description=search_books.__doc__,
        ),
        StructuredTool.from_function(
            func=get_book_details,
            name="get_book_details",
            description=get_book_details.__doc__,
        ),
        StructuredTool.from_function(
            func=calculate_total,
            name="calculate_total",
            description=calculate_total.__doc__,
        ),
    ]


def merge_tool_observation(
    tool_name: str,
    payload: dict[str, Any],
    retrieved: list[dict[str, Any]],
    detailed: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
    basket = None
    if tool_name == "search_books":
        by_upc = {book["upc"]: book for book in retrieved}
        for book in payload.get("books", []):
            by_upc[book["upc"]] = book
        retrieved = list(by_upc.values())
    elif tool_name == "get_book_details":
        by_upc = {book["upc"]: book for book in detailed}
        for book in payload.get("books", []):
            by_upc[book["upc"]] = book
        detailed = list(by_upc.values())
        by_upc_r = {book["upc"]: book for book in retrieved}
        for book in payload.get("books", []):
            by_upc_r[book["upc"]] = {k: v for k, v in book.items() if k != "description"} | {
                "source_url": book["source_url"],
                "upc": book["upc"],
                "title": book["title"],
                "category": book["category"],
                "price_incl_tax": book["price_incl_tax"],
                "stock_count": book.get("stock_count"),
                "rating": book.get("rating"),
            }
        retrieved = list(by_upc_r.values())
    elif tool_name == "calculate_total":
        basket = payload
    return retrieved, detailed, basket


def extract_tool_payloads(messages: Sequence[Any]) -> list[tuple[str, dict[str, Any]]]:
    import json

    payloads = []
    for message in messages:
        name = getattr(message, "name", None)
        content = getattr(message, "content", None)
        type_name = getattr(message, "type", None)
        if type_name == "tool" and isinstance(content, str):
            try:
                payloads.append((name or "", json.loads(content)))
            except json.JSONDecodeError:
                continue
    return payloads
