from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from book_agent.config import get_settings
from book_agent.db import connect
from book_agent.ingestion.clean import clean_record, validate_catalogue
from book_agent.schemas import BookRecord, SnapshotManifest

ROOT = Path(__file__).resolve().parents[3]
SNAPSHOT_DIR = ROOT / "data" / "snapshots"


def records_to_jsonl_bytes(records: list[BookRecord]) -> bytes:
    lines = [
        json.dumps(record.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        for record in records
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def freeze_snapshot(
    raw_rows: list[dict[str, str | None]],
    snapshot_id: str | None = None,
    source_url: str | None = None,
) -> tuple[list[BookRecord], SnapshotManifest]:
    settings = get_settings()
    snapshot_id = snapshot_id or settings.snapshot_id
    source_url = source_url or settings.source_url
    cleaned = [clean_record(row, snapshot_id) for row in raw_rows]
    validated = validate_catalogue(cleaned)
    if any("conflicting" in issue.message for issue in validated.issues):
        conflicts = [issue.upc for issue in validated.issues if "conflicting" in issue.message]
        raise ValueError(f"conflicting UPC records: {conflicts}")
    records = sorted(validated.records, key=lambda item: item.upc)
    payload = records_to_jsonl_bytes(records)
    digest = hashlib.sha256(payload).hexdigest()
    scraped_at = datetime.now(UTC).replace(microsecond=0)
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    jsonl_path = SNAPSHOT_DIR / f"{snapshot_id}.jsonl"
    jsonl_path.write_bytes(payload)
    manifest = SnapshotManifest(
        snapshot_id=snapshot_id,
        scraped_at=scraped_at.isoformat(),
        source_url=source_url,
        row_count=len(records),
        content_sha256=digest,
        jsonl_path=str(jsonl_path.relative_to(ROOT)).replace("\\", "/"),
    )
    manifest_path = SNAPSHOT_DIR / f"{snapshot_id}_manifest.json"
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return records, manifest


def load_jsonl(path: Path) -> list[BookRecord]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(BookRecord.model_validate_json(line))
    return records


def load_snapshot_to_postgres(
    snapshot_id: str | None = None,
    jsonl_path: Path | None = None,
    manifest_path: Path | None = None,
) -> int:
    settings = get_settings()
    snapshot_id = snapshot_id or settings.snapshot_id
    jsonl_path = jsonl_path or SNAPSHOT_DIR / f"{snapshot_id}.jsonl"
    manifest_path = manifest_path or SNAPSHOT_DIR / f"{snapshot_id}_manifest.json"
    records = load_jsonl(jsonl_path)
    manifest = SnapshotManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    payload = records_to_jsonl_bytes(sorted(records, key=lambda item: item.upc))
    digest = hashlib.sha256(payload).hexdigest()
    if digest != manifest.content_sha256:
        raise ValueError("snapshot jsonl hash does not match manifest")
    if len(records) != manifest.row_count:
        raise ValueError("snapshot row_count does not match manifest")

    insert_snapshot = """
        INSERT INTO catalogue_snapshots (snapshot_id, scraped_at, source_url, row_count, content_sha256)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (snapshot_id) DO UPDATE SET
            scraped_at = EXCLUDED.scraped_at,
            source_url = EXCLUDED.source_url,
            row_count = EXCLUDED.row_count,
            content_sha256 = EXCLUDED.content_sha256
    """
    delete_books = "DELETE FROM books WHERE snapshot_id = %s"
    insert_book = """
        INSERT INTO books (
            snapshot_id, upc, title, category, description, price_excl_tax,
            price_incl_tax, tax, currency, stock_count, rating, source_url
        ) VALUES (
            %(snapshot_id)s, %(upc)s, %(title)s, %(category)s, %(description)s,
            %(price_excl_tax)s, %(price_incl_tax)s, %(tax)s, %(currency)s,
            %(stock_count)s, %(rating)s, %(source_url)s
        )
    """
    with connect(settings.database_url, read_only=False) as conn:
        conn.execute(
            insert_snapshot,
            (
                manifest.snapshot_id,
                manifest.scraped_at,
                manifest.source_url,
                manifest.row_count,
                manifest.content_sha256,
            ),
        )
        conn.execute(delete_books, (manifest.snapshot_id,))
        with conn.cursor() as cur:
            for record in records:
                cur.execute(insert_book, record.model_dump())
        conn.commit()
    return len(records)
