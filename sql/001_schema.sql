CREATE TABLE IF NOT EXISTS catalogue_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    scraped_at TIMESTAMPTZ NOT NULL,
    source_url TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count >= 0),
    content_sha256 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS books (
    snapshot_id TEXT NOT NULL REFERENCES catalogue_snapshots (snapshot_id) ON DELETE CASCADE,
    upc TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT,
    price_excl_tax NUMERIC(10, 2) NOT NULL,
    price_incl_tax NUMERIC(10, 2) NOT NULL,
    tax NUMERIC(10, 2) NOT NULL,
    currency CHAR(3) NOT NULL DEFAULT 'GBP',
    stock_count INTEGER,
    rating SMALLINT CHECK (rating IS NULL OR (rating >= 1 AND rating <= 5)),
    source_url TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, upc)
);

CREATE INDEX IF NOT EXISTS books_category_idx ON books (snapshot_id, category);
CREATE INDEX IF NOT EXISTS books_price_idx ON books (snapshot_id, price_incl_tax);
CREATE INDEX IF NOT EXISTS books_stock_idx ON books (snapshot_id, stock_count);
