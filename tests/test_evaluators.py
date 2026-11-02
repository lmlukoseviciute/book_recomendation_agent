from book_agent.evaluation.evaluators import (
    budget_category_compliance,
    facts_and_prices,
    missing_data_behavior,
    source_links,
    task_success,
    tool_use,
)


def _book(upc="mystery-cheap", price="12.50"):
    return {
        "upc": upc,
        "title": "Cheap Clue",
        "category": "Mystery",
        "price_incl_tax": price,
        "source_url": "https://books.toscrape.com/catalogue/cheap-clue/index.html",
        "reason": "detective plot",
    }


REFERENCE = {
    "expected_status": "recommendations",
    "category": "Mystery",
    "price_operator": "lt",
    "price_limit": "25.00",
    "budget_scope": "per_book",
    "max_results": 3,
    "min_results": 1,
    "allowed_upcs": ["mystery-cheap"],
    "relevant_upcs": ["mystery-cheap"],
    "requires_details": True,
}


def test_empty_recommendations_do_not_pass_budget_check():
    outputs = {
        "response": {
            "status": "recommendations",
            "books": [],
            "explanation": "None found.",
            "clarification_question": None,
        },
        "retrieved_books": [],
        "messages": [],
    }
    assert budget_category_compliance(outputs, REFERENCE)["score"] == 0.0
    assert task_success(outputs, REFERENCE)["score"] == 0.0


def test_compliant_recommendation_passes_python_evaluators():
    book = _book()
    outputs = {
        "response": {
            "status": "recommendations",
            "books": [book],
            "explanation": "Cheap Clue fits the mystery budget.",
            "clarification_question": None,
        },
        "retrieved_books": [book],
        "detailed_books": [book | {"description": "A rainy detective story."}],
        "messages": [],
    }

    class Call:
        type = "ai"
        tool_calls = [{"name": "search_books"}, {"name": "get_book_details"}]

    outputs["messages"] = [Call()]
    assert facts_and_prices(outputs, REFERENCE)["score"] == 1.0
    assert budget_category_compliance(outputs, REFERENCE)["score"] == 1.0
    assert source_links(outputs, REFERENCE)["score"] == 1.0
    assert tool_use(outputs, REFERENCE)["score"] == 1.0
    assert task_success(outputs, REFERENCE)["score"] == 1.0


def test_over_budget_book_fails_compliance():
    book = _book(price="40.00")
    outputs = {
        "response": {
            "status": "recommendations",
            "books": [book],
            "explanation": "too expensive",
            "clarification_question": None,
        },
        "retrieved_books": [book],
        "messages": [],
    }
    assert budget_category_compliance(outputs, REFERENCE)["score"] == 0.0


def test_no_match_and_clarification_statuses():
    no_match_out = {
        "response": {
            "status": "no_match",
            "books": [],
            "explanation": "Nothing qualifies.",
            "clarification_question": None,
        }
    }
    assert missing_data_behavior(no_match_out, {"expected_status": "no_match"})["score"] == 1.0
    clarify_out = {
        "response": {
            "status": "clarification",
            "books": [],
            "explanation": "Is £30 a total budget or a per-book limit?",
            "clarification_question": "Total budget or per-book limit?",
        }
    }
    assert missing_data_behavior(clarify_out, {"expected_status": "clarification"})["score"] == 1.0
