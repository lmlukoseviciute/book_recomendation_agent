# Book shopping agent

LangGraph shopping assistant over a frozen [Books to Scrape](https://books.toscrape.com/) catalogue in PostgreSQL, with LangSmith evaluations and a Streamlit chat UI.

Suggested GitHub repository name: `book-shopping-agent`.

**Prices and ratings on Books to Scrape are demonstration values.** They were randomly assigned by the sandbox and are not real commercial prices. The app surfaces that warning.

The scraped catalogue stays in PostgreSQL. The agent retrieves rows with tools; it does not train a model on the books.

## Layout

See `docs/architecture.md` for the scrape → freeze → load → retrieve path and graph routes.

## Setup

Python 3.11+ and Docker (for PostgreSQL).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -e ".[dev]"
copy .env.example .env   # then add OPENAI_API_KEY and LANGCHAIN_API_KEY
docker compose up -d
```

## Catalogue

```bash
book-agent scrape          # paginate, extract, clean, freeze data/snapshots/catalogue_v1.jsonl
book-agent load            # insert that exact snapshot into PostgreSQL
book-agent build-eval      # 30 questions checked against the frozen snapshot
```

Agent tools (`list_categories`, `search_books`, `get_book_details`, `calculate_total`) use parameterized SQL on a read-only connection and the configured `SNAPSHOT_ID`.

## Agent and UI

```bash
book-agent chat "Find up to three mystery books under £25 each, compare their descriptions, and give me links." --prompt improved
streamlit run app.py
```

Tool rounds and repair attempts are capped (`MAX_TOOL_ROUNDS`, `MAX_REPAIR_ATTEMPTS`). Ambiguous budgets such as “£30 for three books” should be clarified, not guessed.

## Evaluation

The evaluation dataset is separate from the catalogue. The agent never receives the answer key.

```bash
pytest
ruff check src tests app.py
book-agent upload-eval
book-agent experiment --prompt baseline --split dev --langsmith
book-agent experiment --prompt improved --split dev --langsmith
book-agent experiment --prompt baseline --split heldout --langsmith
book-agent experiment --prompt improved --split heldout --langsmith
book-agent export
```

Baseline and improved experiments change **only the prompt**. Model, tools, graph, snapshot, evaluators, and settings stay identical. Use 20 `dev` questions while iterating and 10 `heldout` questions for the final comparison.

Reports: `reports/comparison.csv`, `reports/evaluation_report.md`, `reports/failure_case.md`.
