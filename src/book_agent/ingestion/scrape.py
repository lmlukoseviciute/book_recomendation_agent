from __future__ import annotations

import asyncio
from collections.abc import Iterable
from urllib.parse import urljoin

import httpx

from book_agent.config import get_settings
from book_agent.ingestion.parse import parse_catalogue_page, parse_product_page

DEFAULT_HEADERS = {
    "User-Agent": "book-shopping-agent/0.1 (student project; Books to Scrape sandbox)"
}


async def fetch_text(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url)
    response.raise_for_status()
    return response.text


async def collect_product_urls(
    client: httpx.AsyncClient,
    start_url: str,
    max_pages: int | None = None,
) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    page_url = start_url
    pages = 0
    while page_url:
        html = await fetch_text(client, page_url)
        product_urls, next_url = parse_catalogue_page(html, page_url)
        for url in product_urls:
            if url not in seen:
                seen.add(url)
                ordered.append(url)
        pages += 1
        if max_pages is not None and pages >= max_pages:
            break
        page_url = next_url
    return ordered


async def fetch_products(
    urls: Iterable[str],
    concurrency: int | None = None,
) -> list[dict[str, str | None]]:
    settings = get_settings()
    limit = concurrency or settings.scrape_concurrency
    semaphore = asyncio.Semaphore(limit)
    results: list[dict[str, str | None]] = []

    async with httpx.AsyncClient(headers=DEFAULT_HEADERS, timeout=30.0, follow_redirects=True) as client:

        async def one(url: str) -> dict[str, str | None]:
            async with semaphore:
                html = await fetch_text(client, url)
                return parse_product_page(html, url)

        tasks = [asyncio.create_task(one(url)) for url in urls]
        for task in asyncio.as_completed(tasks):
            results.append(await task)
    return results


async def scrape_catalogue(
    source_url: str | None = None,
    max_pages: int | None = None,
    concurrency: int | None = None,
) -> list[dict[str, str | None]]:
    settings = get_settings()
    base = source_url or settings.source_url
    start = urljoin(base if base.endswith("/") else base + "/", "catalogue/page-1.html")
    async with httpx.AsyncClient(headers=DEFAULT_HEADERS, timeout=30.0, follow_redirects=True) as client:
        product_urls = await collect_product_urls(client, start, max_pages=max_pages)
    return await fetch_products(product_urls, concurrency=concurrency)


def scrape_catalogue_sync(
    source_url: str | None = None,
    max_pages: int | None = None,
    concurrency: int | None = None,
) -> list[dict[str, str | None]]:
    return asyncio.run(scrape_catalogue(source_url, max_pages=max_pages, concurrency=concurrency))
