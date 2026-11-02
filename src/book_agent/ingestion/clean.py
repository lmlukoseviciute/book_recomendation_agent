import re
from decimal import Decimal, InvalidOperation

from book_agent.schemas import BookRecord, CatalogueValidationResult, ValidationIssue

PRICE_RE = re.compile(r"[^\d.]")
STOCK_RE = re.compile(r"(\d+)\s+available", re.IGNORECASE)


def parse_money(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    cleaned = PRICE_RE.sub("", raw.strip())
    if not cleaned:
        return None
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def parse_stock(raw: str | None) -> int | None:
    if raw is None or not raw.strip():
        return None
    match = STOCK_RE.search(raw)
    if match:
        return int(match.group(1))
    if "out of stock" in raw.lower():
        return 0
    return None


def clean_record(raw: dict[str, str | None], snapshot_id: str) -> BookRecord:
    description = raw.get("description")
    if description is not None:
        description = description.strip() or None
    rating_raw = raw.get("rating")
    rating = int(rating_raw) if rating_raw else None
    return BookRecord(
        snapshot_id=snapshot_id,
        upc=(raw.get("upc") or "").strip(),
        title=(raw.get("title") or "").strip(),
        category=(raw.get("category") or "").strip(),
        description=description,
        price_excl_tax=parse_money(raw.get("price_excl_tax")) or Decimal("-1"),
        price_incl_tax=parse_money(raw.get("price_incl_tax")) or Decimal("-1"),
        tax=parse_money(raw.get("tax")) or Decimal("0.00"),
        currency="GBP",
        stock_count=parse_stock(raw.get("availability")),
        rating=rating,
        source_url=(raw.get("source_url") or "").strip(),
    )


def validate_catalogue(records: list[BookRecord]) -> CatalogueValidationResult:
    issues: list[ValidationIssue] = []
    by_upc: dict[str, BookRecord] = {}
    duplicate_upcs: list[str] = []
    unique: list[BookRecord] = []
    for record in records:
        existing = by_upc.get(record.upc)
        if existing is None:
            by_upc[record.upc] = record
            unique.append(record)
            continue
        duplicate_upcs.append(record.upc)
        if existing.model_dump() != record.model_dump():
            issues.append(
                ValidationIssue(
                    upc=record.upc,
                    message="conflicting records share the same UPC",
                )
            )
        else:
            issues.append(ValidationIssue(upc=record.upc, message="duplicate UPC"))
    if duplicate_upcs:
        # keep first occurrence only
        pass
    return CatalogueValidationResult(
        records=unique,
        issues=issues,
        duplicate_upcs=sorted(set(duplicate_upcs)),
    )
