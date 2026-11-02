# Architecture

## Data path

1. **Scrape** paginates `https://books.toscrape.com/catalogue/page-N.html`, collects unique product URLs, and fetches each product page.
2. **Extract** title, UPC, category, description, tax-exclusive/inclusive prices, tax, availability, rating, and source URL.
3. **Clean** trims text, parses money as `Decimal`, parses stock counts, and keeps missing rating/description as null.
4. **Validate** rejects empty required fields, negative prices, duplicate UPCs, and conflicting records.
5. **Freeze** writes `data/snapshots/catalogue_v1.jsonl` and a manifest with `scraped_at`, `row_count`, and `content_sha256`.
6. **Load** inserts that exact snapshot into PostgreSQL (`catalogue_snapshots` + `books`).
7. **Retrieve** agent tools query only the configured `SNAPSHOT_ID` over a read-only connection.

A later scrape creates a new snapshot id. Both evaluation experiments pin `catalogue_v1`.

## Runtime

```
User question
    -> LangGraph agent node (prompt + tool-calling model)
        -> tools node (parameterized SQL)
        -> agent node (repeat, capped)
    -> finalize (structured AgentResponse)
    -> validate against retrieved rows
        -> repair (capped) or end
    -> Streamlit / CLI / LangSmith experiment
```

Snapshot id is injected by configuration, not by the model, so experiments cannot silently switch catalogues.

## Packages

| Location | Responsibility |
|---|---|
| `ingestion/` | Collect, clean, validate, freeze, load |
| `db.py` | Connections and parameterized SQL |
| `schemas.py` | Valid records, tool arguments, agent responses |
| `agent/tools.py` | Model-callable catalogue functions |
| `agent/state.py` | Messages, retrieved books, retry counters |
| `agent/nodes.py` | Agent, tools, finalize, validate, repair |
| `agent/graph.py` | Routes and invocation |
| `evaluation/` | Dataset, evaluators, judge, experiments, export |
| `app.py` | Chat UI |

## Evaluation

Questions live in `data/eval/questions_v1.jsonl` and are never passed to the agent as an answer key. Python evaluators check facts, constraints, links, tool use, retrieval overlap, and missing-data status. An LLM judge scores explanation quality only. Baseline vs improved changes the prompt file and nothing else.
