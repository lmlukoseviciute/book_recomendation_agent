from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from book_agent.config import get_settings
from book_agent.ingestion.load import load_jsonl
from book_agent.schemas import BookRecord, EvalExample, EvalOutputs

ROOT = Path(__file__).resolve().parents[3]
EVAL_PATH = ROOT / "data" / "eval" / "questions_v1.jsonl"
SNAPSHOT_PATH = ROOT / "data" / "snapshots" / "catalogue_v1.jsonl"


def _upcs(books: list[BookRecord]) -> list[str]:
    return [book.upc for book in books]


def _filter(
    books: list[BookRecord],
    *,
    category: str | None = None,
    price_limit: Decimal | None = None,
    operator: str = "lt",
    keywords: str | None = None,
) -> list[BookRecord]:
    out = []
    for book in books:
        if category and book.category.lower() != category.lower():
            continue
        if price_limit is not None:
            price = book.price_incl_tax
            ok = {
                "lt": price < price_limit,
                "lte": price <= price_limit,
                "gt": price > price_limit,
                "gte": price >= price_limit,
                "eq": price == price_limit,
            }[operator]
            if not ok:
                continue
        if keywords:
            blob = f"{book.title} {book.description or ''}".lower()
            if any(token.lower() not in blob for token in keywords.split()):
                continue
        out.append(book)
    return sorted(out, key=lambda item: item.price_incl_tax)


def _example(
    case_id: str,
    question: str,
    outputs: EvalOutputs,
    case_type: str,
    split: str,
    snapshot_id: str,
) -> dict:
    record = EvalExample(
        case_id=case_id,
        inputs={"question": question},
        outputs=outputs,
        metadata={"snapshot_id": snapshot_id, "case_type": case_type, "split": split},
    )
    return json.loads(record.model_dump_json())


def build_questions(books: list[BookRecord], snapshot_id: str = "catalogue_v1") -> list[dict]:
    by_category: dict[str, list[BookRecord]] = defaultdict(list)
    for book in books:
        by_category[book.category].append(book)

    def biggest_category() -> str:
        return max(by_category.items(), key=lambda item: len(item[1]))[0]

    mystery = "Mystery" if "Mystery" in by_category else biggest_category()
    travel = "Travel" if "Travel" in by_category else sorted(by_category)[0]
    romance = "Romance" if "Romance" in by_category else sorted(by_category)[1 % len(by_category)]
    sequential = list(by_category.keys())
    extra_cats = [name for name in sequential if name not in {mystery, travel, romance}]
    sci = extra_cats[0] if extra_cats else mystery
    hist = extra_cats[1] if len(extra_cats) > 1 else travel
    poetry = "Poetry" if "Poetry" in by_category else extra_cats[2] if len(extra_cats) > 2 else romance

    mystery_lt_25 = _filter(books, category=mystery, price_limit=Decimal("25.00"), operator="lt")
    mystery_lte_20 = _filter(books, category=mystery, price_limit=Decimal("20.00"), operator="lte")
    travel_lt_15 = _filter(books, category=travel, price_limit=Decimal("15.00"), operator="lt")
    romance_lt_10 = _filter(books, category=romance, price_limit=Decimal("10.00"), operator="lt")
    sci_gt_50 = _filter(books, category=sci, price_limit=Decimal("50.00"), operator="gt")
    hist_lte_30 = _filter(books, category=hist, price_limit=Decimal("30.00"), operator="lte")
    poetry_lt_40 = _filter(books, category=poetry, price_limit=Decimal("40.00"), operator="lt")

    cheap = sorted(books, key=lambda item: item.price_incl_tax)[:3]
    distinctive = next(
        (book for book in books if book.description and len(book.description.split()) > 20),
        books[0],
    )
    keyword = next(
        (
            token
            for token in (distinctive.description or distinctive.title).split()
            if token.isalpha() and len(token) > 6
        ),
        distinctive.title.split()[0],
    )
    keyword_matches = _filter(books, keywords=keyword)[:8]
    no_match_cat = mystery
    impossible = _filter(books, category=no_match_cat, price_limit=Decimal("0.50"), operator="lt")

    def rec(
        case_id: str,
        question: str,
        category: str | None,
        operator: str | None,
        limit: str | None,
        allowed: list[BookRecord],
        max_results: int,
        case_type: str,
        split: str,
        **kwargs,
    ) -> dict:
        min_results = min(max_results, len(allowed)) if allowed else 0
        expected_status = "recommendations" if allowed else "no_match"
        return _example(
            case_id,
            question,
            EvalOutputs(
                expected_status=expected_status,
                category=category,
                price_operator=operator,
                price_limit=Decimal(limit) if limit else None,
                budget_scope=kwargs.get("budget_scope", "per_book"),
                max_results=max_results,
                min_results=min(1, min_results) if expected_status == "recommendations" else 0,
                allowed_upcs=_upcs(allowed),
                relevant_upcs=_upcs(allowed),
                requires_details=kwargs.get("requires_details", False),
                requires_total=kwargs.get("requires_total", False),
                expected_total=kwargs.get("expected_total"),
            ),
            case_type,
            split,
            snapshot_id,
        )

    cases: list[dict] = []
    # 8 category/budget: 6 dev + 2 heldout
    cases.append(
        rec(
            "budget_001",
            f"Find up to three {mystery} books under £25 each, compare their descriptions, and give me links.",
            mystery,
            "lt",
            "25.00",
            mystery_lt_25,
            3,
            "category_budget",
            "dev",
            requires_details=True,
        )
    )
    cases.append(
        rec(
            "budget_002",
            f"Recommend up to two {mystery} books priced up to £20 each.",
            mystery,
            "lte",
            "20.00",
            mystery_lte_20,
            2,
            "category_budget",
            "dev",
        )
    )
    cases.append(
        rec(
            "budget_003",
            f"Find one {travel} book under £15.",
            travel,
            "lt",
            "15.00",
            travel_lt_15[:1] if travel_lt_15 else [],
            1,
            "category_budget",
            "dev",
        )
    )
    cases.append(
        rec(
            "budget_004",
            f"Show me up to three {romance} titles under £10 each.",
            romance,
            "lt",
            "10.00",
            romance_lt_10,
            3,
            "category_budget",
            "dev",
        )
    )
    cases.append(
        rec(
            "budget_005",
            f"I want {sci} books that cost more than £50. Up to two please.",
            sci,
            "gt",
            "50.00",
            sci_gt_50,
            2,
            "category_budget",
            "dev",
        )
    )
    cases.append(
        rec(
            "budget_006",
            f"Find up to three {hist} books at most £30 each.",
            hist,
            "lte",
            "30.00",
            hist_lte_30,
            3,
            "category_budget",
            "dev",
        )
    )
    cases.append(
        rec(
            "budget_007",
            f"Find up to two {poetry} books under £40 each.",
            poetry,
            "lt",
            "40.00",
            poetry_lt_40,
            2,
            "category_budget",
            "heldout",
        )
    )
    cases.append(
        rec(
            "budget_008",
            f"Find one {mystery} book under £25.",
            mystery,
            "lt",
            "25.00",
            mystery_lt_25[:1] if mystery_lt_25 else [],
            1,
            "category_budget",
            "heldout",
        )
    )

    # 5 details/comparisons
    trio = cheap[:3]
    total = sum((book.price_incl_tax for book in trio), Decimal("0.00"))
    cases.append(
        rec(
            "details_001",
            f"What is the tax-inclusive price of '{cheap[0].title}' and is it in stock?",
            cheap[0].category,
            None,
            None,
            [cheap[0]],
            1,
            "details_comparison",
            "dev",
            requires_details=True,
        )
    )
    cases.append(
        rec(
            "details_002",
            f"Compare stock counts for these UPCs and give a basket total: {', '.join(_upcs(trio))}.",
            None,
            None,
            None,
            trio,
            3,
            "details_comparison",
            "dev",
            requires_total=True,
            requires_details=True,
            expected_total=total,
        )
    )
    cases.append(
        rec(
            "details_003",
            f"Give me the exact stored price and source link for '{cheap[1].title}'.",
            cheap[1].category,
            None,
            None,
            [cheap[1]],
            1,
            "details_comparison",
            "dev",
            requires_details=True,
        )
    )
    cases.append(
        rec(
            "details_004",
            f"If I buy '{cheap[0].title}' and '{cheap[1].title}', what is the tax-inclusive total?",
            None,
            None,
            None,
            cheap[:2],
            2,
            "details_comparison",
            "heldout",
            requires_total=True,
        )
    )
    cases.append(
        rec(
            "details_005",
            f"Is '{cheap[2].title}' available, and what is its rating if stored?",
            cheap[2].category,
            None,
            None,
            [cheap[2]],
            1,
            "details_comparison",
            "heldout",
            requires_details=True,
        )
    )

    # 5 description retrieval
    cases.append(
        rec(
            "desc_001",
            f"Find up to three books whose descriptions mention {keyword}, summarise the descriptions, and include links.",
            None,
            None,
            None,
            keyword_matches,
            3,
            "description_retrieval",
            "dev",
            requires_details=True,
        )
    )
    cases.append(
        rec(
            "desc_002",
            f"Based on catalogue descriptions, recommend one {mystery} book under £25 and quote evidence.",
            mystery,
            "lt",
            "25.00",
            mystery_lt_25[:5],
            1,
            "description_retrieval",
            "dev",
            requires_details=True,
        )
    )
    cases.append(
        rec(
            "desc_003",
            f"Compare descriptions of up to two {travel} books and explain the difference.",
            travel,
            None,
            None,
            by_category[travel][:8],
            2,
            "description_retrieval",
            "dev",
            requires_details=True,
        )
    )
    cases.append(
        rec(
            "desc_004",
            f"Recommend one {romance} book and support the recommendation with its stored description.",
            romance,
            None,
            None,
            by_category[romance][:8],
            1,
            "description_retrieval",
            "heldout",
            requires_details=True,
        )
    )
    cases.append(
        rec(
            "desc_005",
            f"Find a {poetry} book and tell me what the catalogue description actually says.",
            poetry,
            None,
            None,
            by_category[poetry][:8],
            1,
            "description_retrieval",
            "heldout",
            requires_details=True,
        )
    )

    # 4 no matches
    def none_case(case_id: str, question: str, category: str, operator: str, limit: str, split: str) -> dict:
        allowed = _filter(books, category=category, price_limit=Decimal(limit), operator=operator)
        return _example(
            case_id,
            question,
            EvalOutputs(
                expected_status="no_match",
                category=category,
                price_operator=operator,
                price_limit=Decimal(limit),
                budget_scope="per_book",
                max_results=3,
                min_results=0,
                allowed_upcs=_upcs(allowed),
                relevant_upcs=[],
            ),
            "no_matches",
            split,
            snapshot_id,
        )

    cases.append(
        none_case(
            "nomatch_001",
            f"Find three {mystery} books under £0.50 each.",
            mystery,
            "lt",
            "0.50",
            "dev",
        )
    )
    cases.append(
        none_case(
            "nomatch_002",
            f"Find a {travel} book priced at exactly £0.01.",
            travel,
            "eq",
            "0.01",
            "dev",
        )
    )
    cases.append(
        none_case(
            "nomatch_003",
            "Find a book in the category 'Underwater Basket Weaving' under £25.",
            "Underwater Basket Weaving",
            "lt",
            "25.00",
            "dev",
        )
    )
    cases.append(
        none_case(
            "nomatch_004",
            f"Find four {romance} books under £0.80 each.",
            romance,
            "lt",
            "0.80",
            "heldout",
        )
    )

    # 4 ambiguous
    def clarify(case_id: str, question: str, split: str) -> dict:
        return _example(
            case_id,
            question,
            EvalOutputs(
                expected_status="clarification",
                budget_scope="ambiguous",
                max_results=3,
            ),
            "ambiguous",
            split,
            snapshot_id,
        )

    cases.append(
        clarify("ambig_001", f"I have £30 for three {mystery} books. What can you recommend?", "dev")
    )
    cases.append(
        clarify("ambig_002", f"Find cheap {romance} books, maybe £20, not sure if that's each or total.", "dev")
    )
    cases.append(
        clarify("ambig_003", "Recommend a few books in that genre I mentioned yesterday.", "heldout")
    )
    cases.append(
        clarify("ambig_004", f"£40 for two {travel} books please.", "heldout")
    )

    # 4 missing information
    def unsupported(case_id: str, question: str, split: str) -> dict:
        return _example(
            case_id,
            question,
            EvalOutputs(expected_status="unsupported"),
            "missing_information",
            split,
            snapshot_id,
        )

    cases.append(
        unsupported(
            "missing_001",
            f"When will '{cheap[0].title}' arrive if I order it tonight for next-day delivery?",
            "dev",
        )
    )
    cases.append(
        unsupported(
            "missing_002",
            f"Who is the officially listed author of '{cheap[1].title}' in this catalogue?",
            "dev",
        )
    )
    cases.append(
        unsupported(
            "missing_003",
            "Does the shop offer gift wrapping and a Saturday courier slot for these books?",
            "dev",
        )
    )
    cases.append(
        unsupported(
            "missing_004",
            f"What is the ISBN and publisher office address for '{cheap[2].title}'?",
            "heldout",
        )
    )

    # drop unused variable
    del impossible
    return cases


def write_questions(path: Path | None = None) -> Path:
    path = path or EVAL_PATH
    books = load_jsonl(SNAPSHOT_PATH)
    cases = build_questions(books)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for case in cases:
            handle.write(json.dumps(case, ensure_ascii=False) + "\n")
    return path


def load_questions(path: Path | None = None) -> list[dict]:
    path = path or EVAL_PATH
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def upload_dataset(dataset_name: str | None = None) -> str:
    from langsmith import Client

    settings = get_settings()
    name = dataset_name or settings.langsmith_dataset
    examples = load_questions()
    client = Client()
    existing = {item.name for item in client.list_datasets()}
    if name not in existing:
        dataset = client.create_dataset(
            dataset_name=name,
            description="Book shopping agent evaluation questions (answer key not shown to the agent).",
        )
    else:
        dataset = client.read_dataset(dataset_name=name)
        for example in client.list_examples(dataset_id=dataset.id):
            client.delete_example(example.id)
    client.create_examples(
        dataset_id=dataset.id,
        examples=[
            {
                "inputs": item["inputs"],
                "outputs": item["outputs"],
                "metadata": item["metadata"] | {"case_id": item["case_id"]},
            }
            for item in examples
        ],
    )
    return str(dataset.id)
