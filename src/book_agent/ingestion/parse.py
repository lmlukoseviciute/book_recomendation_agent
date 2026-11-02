from urllib.parse import urljoin

from bs4 import BeautifulSoup

RATING_MAP = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def parse_catalogue_page(html: str, page_url: str) -> tuple[list[str], str | None]:
    soup = BeautifulSoup(html, "lxml")
    product_urls: list[str] = []
    for anchor in soup.select("article.product_pod h3 a"):
        href = anchor.get("href")
        if href:
            product_urls.append(urljoin(page_url, href))
    next_link = soup.select_one("li.next a")
    next_url = urljoin(page_url, next_link["href"]) if next_link and next_link.get("href") else None
    return product_urls, next_url


def parse_product_page(html: str, page_url: str) -> dict[str, str | None]:
    soup = BeautifulSoup(html, "lxml")
    title_el = soup.select_one("div.product_main h1")
    title = title_el.get_text(strip=True) if title_el else None

    info = {}
    for row in soup.select("table.table-striped tr"):
        header = row.find("th")
        cell = row.find("td")
        if header and cell:
            info[header.get_text(strip=True)] = cell.get_text(strip=True)

    description = None
    desc_header = soup.select_one("#product_description")
    if desc_header:
        desc_p = desc_header.find_next_sibling("p")
        if desc_p:
            description = desc_p.get_text(strip=True)

    crumbs = [li.get_text(strip=True) for li in soup.select("ul.breadcrumb li")]
    category = None
    if len(crumbs) >= 3:
        category = crumbs[-2]

    rating = None
    rating_el = soup.select_one("p.star-rating")
    if rating_el:
        for cls in rating_el.get("class", []):
            mapped = RATING_MAP.get(cls.lower())
            if mapped:
                rating = str(mapped)
                break

    return {
        "title": title,
        "upc": info.get("UPC"),
        "category": category,
        "description": description,
        "price_excl_tax": info.get("Price (excl. tax)"),
        "price_incl_tax": info.get("Price (incl. tax)"),
        "tax": info.get("Tax"),
        "availability": info.get("Availability"),
        "rating": rating,
        "source_url": page_url,
    }
