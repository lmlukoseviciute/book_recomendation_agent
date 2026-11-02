from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from decimal import Decimal
from typing import Any, Protocol

import psycopg
from psycopg.rows import dict_row

from book_agent.config import get_settings
from book_agent.schemas import BookRecord, SearchBooksArgs

PRICE_SQL = {
    "lt": "price_incl_tax < %s",
    "lte": "price_incl_tax <= %s",
    "gt": "price_incl_tax > %s",
    "gte": "price_incl_tax >= %s",
    "eq": "price_incl_tax = %s",
}


class CatalogueRepository(Protocol):
    snapshot_id: str

    def list_categories(self) -> list[str]: ...

    def search_books(self, args: SearchBooksArgs) -> list[dict[str, Any]]: ...

    def get_book_details(self, upcs: Sequence[str]) -> list[dict[str, Any]]: ...

    def calculate_total(self, upcs: Sequence[str]) -> dict[str, Any]: ...


def _serialize_book(row: dict[str, Any], *, include_description: bool = False) -> dict[str, Any]:
    payload = {
        "upc": row["upc"],
        "title": row["title"],
        "category": row["category"],
        "price_incl_tax": str(row["price_incl_tax"]),
        "price_excl_tax": str(row.get("price_excl_tax", row["price_incl_tax"])),
        "currency": row.get("currency", "GBP"),
        "stock_count": row.get("stock_count"),
        "rating": row.get("rating"),
        "source_url": row["source_url"],
    }
    if include_description:
        payload["description"] = row.get("description")
        payload["tax"] = str(row["tax"]) if row.get("tax") is not None else None
    return payload


@contextmanager
def connect(url: str, *, read_only: bool = False) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, row_factory=dict_row) as conn:
        if read_only:
            conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        yield conn


class PostgresCatalogue:
    def __init__(self, snapshot_id: str | None = None, readonly: bool = True) -> None:
        settings = get_settings()
        self.snapshot_id = snapshot_id or settings.snapshot_id
        self.url = settings.database_readonly_url if readonly else settings.database_url

    def list_categories(self) -> list[str]:
        sql = """
            SELECT DISTINCT category
            FROM books
            WHERE snapshot_id = %s
            ORDER BY category
        """
        with connect(self.url, read_only=True) as conn:
            rows = conn.execute(sql, (self.snapshot_id,)).fetchall()
        return [row["category"] for row in rows]

    def search_books(self, args: SearchBooksArgs) -> list[dict[str, Any]]:
        clauses = ["snapshot_id = %s"]
        params: list[Any] = [self.snapshot_id]
        if args.category:
            clauses.append("LOWER(category) = LOWER(%s)")
            params.append(args.category.strip())
        if args.price_operator and args.price_limit is not None:
            clauses.append(PRICE_SQL[args.price_operator])
            params.append(args.price_limit)
        if args.in_stock_only:
            clauses.append("stock_count IS NOT NULL AND stock_count > 0")
        if args.min_stock is not None:
            clauses.append("stock_count >= %s")
            params.append(args.min_stock)
        if args.min_rating is not None:
            clauses.append("rating >= %s")
            params.append(args.min_rating)
        if args.keywords:
            tokens = [token for token in args.keywords.split() if token]
            for token in tokens:
                clauses.append("(title ILIKE %s OR COALESCE(description, '') ILIKE %s)")
                like = f"%{token}%"
                params.extend([like, like])
        sql = f"""
            SELECT upc, title, category, price_incl_tax, price_excl_tax,
                   currency, stock_count, rating, source_url
            FROM books
            WHERE {' AND '.join(clauses)}
            ORDER BY price_incl_tax ASC, title ASC
            LIMIT %s
        """
        params.append(args.limit)
        with connect(self.url, read_only=True) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_serialize_book(row) for row in rows]

    def get_book_details(self, upcs: Sequence[str]) -> list[dict[str, Any]]:
        sql = """
            SELECT snapshot_id, upc, title, category, description, price_excl_tax,
                   price_incl_tax, tax, currency, stock_count, rating, source_url
            FROM books
            WHERE snapshot_id = %s AND upc = ANY(%s)
        """
        with connect(self.url, read_only=True) as conn:
            rows = conn.execute(sql, (self.snapshot_id, list(upcs))).fetchall()
        return [_serialize_book(row, include_description=True) for row in rows]

    def calculate_total(self, upcs: Sequence[str]) -> dict[str, Any]:
        details = {book["upc"]: book for book in self.get_book_details(upcs)}
        found = []
        missing = []
        total = Decimal("0.00")
        for upc in upcs:
            book = details.get(upc)
            if book is None:
                missing.append(upc)
                continue
            found.append(book)
            total += Decimal(book["price_incl_tax"])
        return {
            "currency": "GBP",
            "item_count": len(found),
            "subtotal_incl_tax": str(total.quantize(Decimal("0.01"))),
            "books": [
                {
                    "upc": book["upc"],
                    "title": book["title"],
                    "price_incl_tax": book["price_incl_tax"],
                }
                for book in found
            ],
            "missing_upcs": missing,
        }


class InMemoryCatalogue:
    def __init__(self, books: Sequence[BookRecord], snapshot_id: str) -> None:
        self.snapshot_id = snapshot_id
        self.books = list(books)

    def list_categories(self) -> list[str]:
        return sorted({book.category for book in self.books})

    def search_books(self, args: SearchBooksArgs) -> list[dict[str, Any]]:
        matches = []
        for book in self.books:
            if args.category and book.category.lower() != args.category.strip().lower():
                continue
            price = book.price_incl_tax
            if args.price_operator and args.price_limit is not None:
                limit = args.price_limit
                ok = {
                    "lt": price < limit,
                    "lte": price <= limit,
                    "gt": price > limit,
                    "gte": price >= limit,
                    "eq": price == limit,
                }[args.price_operator]
                if not ok:
                    continue
            if args.in_stock_only and not (book.stock_count and book.stock_count > 0):
                continue
            if args.min_stock is not None and (book.stock_count or 0) < args.min_stock:
                continue
            if args.min_rating is not None and (book.rating or 0) < args.min_rating:
                continue
            if args.keywords:
                blob = f"{book.title} {book.description or ''}".lower()
                if any(token.lower() not in blob for token in args.keywords.split() if token):
                    continue
            matches.append(book)
        matches.sort(key=lambda item: (item.price_incl_tax, item.title))
        return [_serialize_book(item.model_dump(), include_description=False) for item in matches[: args.limit]]

    def get_book_details(self, upcs: Sequence[str]) -> list[dict[str, Any]]:
        wanted = set(upcs)
        return [
            _serialize_book(book.model_dump(), include_description=True)
            for book in self.books
            if book.upc in wanted
        ]

    def calculate_total(self, upcs: Sequence[str]) -> dict[str, Any]:
        details = {book["upc"]: book for book in self.get_book_details(upcs)}
        found = []
        missing = []
        total = Decimal("0.00")
        for upc in upcs:
            book = details.get(upc)
            if book is None:
                missing.append(upc)
                continue
            found.append(book)
            total += Decimal(book["price_incl_tax"])
        return {
            "currency": "GBP",
            "item_count": len(found),
            "subtotal_incl_tax": str(total.quantize(Decimal("0.01"))),
            "books": [
                {
                    "upc": book["upc"],
                    "title": book["title"],
                    "price_incl_tax": book["price_incl_tax"],
                }
                for book in found
            ],
            "missing_upcs": missing,
        }


def load_schema(conn: psycopg.Connection) -> None:
    from pathlib import Path

    schema_path = Path(__file__).resolve().parents[2] / "sql" / "001_schema.sql"
    conn.execute(schema_path.read_text(encoding="utf-8"))
    conn.commit()
