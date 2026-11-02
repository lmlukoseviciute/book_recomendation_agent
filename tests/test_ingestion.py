from decimal import Decimal
from pathlib import Path

from book_agent.ingestion.clean import clean_record, parse_money, parse_stock, validate_catalogue
from book_agent.ingestion.parse import parse_catalogue_page, parse_product_page

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_catalogue_collects_unique_product_urls_and_next_page():
    html = (FIXTURES / "catalogue.html").read_text(encoding="utf-8")
    page_url = "https://books.toscrape.com/catalogue/page-1.html"
    urls, next_url = parse_catalogue_page(html, page_url)
    assert len(urls) == 20
    assert len(set(urls)) == 20
    assert all(url.startswith("https://books.toscrape.com/") for url in urls)
    assert next_url == "https://books.toscrape.com/catalogue/page-2.html"


def test_parse_product_extracts_core_fields():
    html = (FIXTURES / "product.html").read_text(encoding="utf-8")
    url = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    raw = parse_product_page(html, url)
    assert raw["title"] == "A Light in the Attic"
    assert raw["upc"] == "a897fe39b1053632"
    assert raw["category"] == "Poetry"
    assert raw["price_incl_tax"] == "£51.77"
    assert raw["price_excl_tax"] == "£51.77"
    assert raw["tax"] == "£0.00"
    assert raw["availability"] == "In stock (22 available)"
    assert raw["rating"] == "3"
    assert "Silverstein" in (raw["description"] or "")
    assert raw["source_url"] == url


def test_clean_converts_money_and_stock_and_keeps_missing_null():
    assert parse_money("£51.77") == Decimal("51.77")
    assert parse_stock("In stock (22 available)") == 22
    assert parse_stock("Out of stock") == 0
    raw = {
        "title": "  Demo Book ",
        "upc": "abc123",
        "category": "Mystery",
        "description": "   ",
        "price_excl_tax": "£10.00",
        "price_incl_tax": "£10.00",
        "tax": "£0.00",
        "availability": "In stock (4 available)",
        "rating": None,
        "source_url": "https://books.toscrape.com/catalogue/demo/index.html",
    }
    record = clean_record(raw, "catalogue_v1")
    assert record.description is None
    assert record.rating is None
    assert record.price_incl_tax == Decimal("10.00")
    assert record.stock_count == 4


def test_validate_detects_duplicate_and_conflicting_upcs():
    html = (FIXTURES / "product.html").read_text(encoding="utf-8")
    url = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    raw = parse_product_page(html, url)
    first = clean_record(raw, "catalogue_v1")
    duplicate = first.model_copy()
    conflict = first.model_copy(update={"title": "Different Title"})
    dup_result = validate_catalogue([first, duplicate])
    assert "a897fe39b1053632" in dup_result.duplicate_upcs
    conflict_result = validate_catalogue([first, conflict])
    assert any("conflicting" in issue.message for issue in conflict_result.issues)
