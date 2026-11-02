from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator

PriceOperator = Literal["lt", "lte", "gt", "gte", "eq"]
BudgetScope = Literal["per_book", "total", "ambiguous"]
AgentStatus = Literal["recommendations", "no_match", "clarification", "unsupported"]


class BookRecord(BaseModel):
    snapshot_id: str
    upc: str
    title: str
    category: str
    description: str | None = None
    price_excl_tax: Decimal
    price_incl_tax: Decimal
    tax: Decimal
    currency: str = "GBP"
    stock_count: int | None = None
    rating: int | None = None
    source_url: str

    @field_validator("upc", "title", "category", "source_url")
    @classmethod
    def required_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("field must be non-empty")
        return cleaned

    @field_validator("price_excl_tax", "price_incl_tax", "tax")
    @classmethod
    def non_negative_money(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError("money values must be >= 0")
        return value.quantize(Decimal("0.01"))


class SearchBooksArgs(BaseModel):
    category: str | None = Field(None, description="Exact catalogue category name, e.g. Mystery")
    price_operator: PriceOperator | None = Field(
        None, description="Comparison for tax-inclusive price_limit"
    )
    price_limit: Decimal | None = Field(None, description="Tax-inclusive price in GBP")
    in_stock_only: bool = False
    min_stock: int | None = Field(None, ge=0)
    keywords: str | None = Field(
        None, description="Whitespace-separated keywords matched against title and description"
    )
    min_rating: int | None = Field(None, ge=1, le=5)
    limit: int = Field(5, ge=1, le=20)


class GetBookDetailsArgs(BaseModel):
    upcs: list[str] = Field(..., min_length=1, max_length=10)


class CalculateTotalArgs(BaseModel):
    upcs: list[str] = Field(..., min_length=1, max_length=20)


class RecommendedBook(BaseModel):
    upc: str
    title: str
    category: str
    price_incl_tax: Decimal
    source_url: str
    reason: str | None = None


class AgentResponse(BaseModel):
    status: AgentStatus
    books: list[RecommendedBook] = Field(default_factory=list)
    explanation: str
    clarification_question: str | None = None


class EvalOutputs(BaseModel):
    expected_status: AgentStatus
    category: str | None = None
    price_operator: PriceOperator | None = None
    price_limit: Decimal | None = None
    budget_scope: BudgetScope | None = None
    max_results: int | None = None
    min_results: int | None = None
    allowed_upcs: list[str] = Field(default_factory=list)
    relevant_upcs: list[str] = Field(default_factory=list)
    expected_total: Decimal | None = None
    requires_details: bool = False
    requires_total: bool = False


class EvalExample(BaseModel):
    case_id: str
    inputs: dict
    outputs: EvalOutputs
    metadata: dict


class SnapshotManifest(BaseModel):
    snapshot_id: str
    scraped_at: str
    source_url: str
    row_count: int
    content_sha256: str
    jsonl_path: str


class ValidationIssue(BaseModel):
    upc: str | None = None
    message: str


class CatalogueValidationResult(BaseModel):
    records: list[BookRecord]
    issues: list[ValidationIssue]
    duplicate_upcs: list[str]


class HttpUrlString(BaseModel):
    url: HttpUrl
