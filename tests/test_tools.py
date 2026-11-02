from decimal import Decimal

from book_agent.db import InMemoryCatalogue
from book_agent.schemas import BookRecord, SearchBooksArgs


def sample_books() -> list[BookRecord]:
    return [
        BookRecord(
            snapshot_id="catalogue_v1",
            upc="mystery-cheap",
            title="Cheap Clue",
            category="Mystery",
            description="A rainy detective story.",
            price_excl_tax=Decimal("12.50"),
            price_incl_tax=Decimal("12.50"),
            tax=Decimal("0.00"),
            stock_count=4,
            rating=4,
            source_url="https://books.toscrape.com/catalogue/cheap-clue/index.html",
        ),
        BookRecord(
            snapshot_id="catalogue_v1",
            upc="mystery-dear",
            title="Dear Clue",
            category="Mystery",
            description="An expensive detective story.",
            price_excl_tax=Decimal("40.00"),
            price_incl_tax=Decimal("40.00"),
            tax=Decimal("0.00"),
            stock_count=1,
            rating=5,
            source_url="https://books.toscrape.com/catalogue/dear-clue/index.html",
        ),
        BookRecord(
            snapshot_id="catalogue_v1",
            upc="travel-one",
            title="Quiet Harbour",
            category="Travel",
            description="Coastal walks.",
            price_excl_tax=Decimal("18.00"),
            price_incl_tax=Decimal("18.00"),
            tax=Decimal("0.00"),
            stock_count=0,
            rating=2,
            source_url="https://books.toscrape.com/catalogue/quiet-harbour/index.html",
        ),
    ]


def test_list_categories_and_keyword_price_filters():
    repo = InMemoryCatalogue(sample_books(), "catalogue_v1")
    assert repo.list_categories() == ["Mystery", "Travel"]
    under = repo.search_books(
        SearchBooksArgs(category="Mystery", price_operator="lt", price_limit=Decimal("25.00"), limit=5)
    )
    assert [book["upc"] for book in under] == ["mystery-cheap"]
    up_to = repo.search_books(
        SearchBooksArgs(category="Mystery", price_operator="lte", price_limit=Decimal("40.00"), limit=5)
    )
    assert {book["upc"] for book in up_to} == {"mystery-cheap", "mystery-dear"}
    keyword = repo.search_books(SearchBooksArgs(keywords="rainy", limit=5))
    assert [book["upc"] for book in keyword] == ["mystery-cheap"]


def test_get_details_and_total_use_tax_inclusive_prices():
    repo = InMemoryCatalogue(sample_books(), "catalogue_v1")
    details = repo.get_book_details(["mystery-cheap", "missing"])
    assert details[0]["description"] == "A rainy detective story."
    basket = repo.calculate_total(["mystery-cheap", "mystery-dear", "missing"])
    assert basket["subtotal_incl_tax"] == "52.50"
    assert basket["missing_upcs"] == ["missing"]
    assert basket["item_count"] == 2


def test_in_stock_only_excludes_zero_stock():
    repo = InMemoryCatalogue(sample_books(), "catalogue_v1")
    rows = repo.search_books(SearchBooksArgs(in_stock_only=True, limit=10))
    assert {book["upc"] for book in rows} == {"mystery-cheap", "mystery-dear"}
