from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://book_agent:book_agent@localhost:5432/book_catalogue"
    database_readonly_url: str = (
        "postgresql://book_agent_readonly:readonly@localhost:5432/book_catalogue"
    )
    snapshot_id: str = "catalogue_v1"
    source_url: str = "https://books.toscrape.com/"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    langchain_tracing_v2: bool = True
    langchain_api_key: str = ""
    langchain_project: str = "book-shopping-agent"
    langsmith_dataset: str = "book-shopping-eval-v1"
    max_tool_rounds: int = 6
    max_repair_attempts: int = 2
    scrape_concurrency: int = 8


@lru_cache
def get_settings() -> Settings:
    return Settings()
