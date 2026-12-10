import re
import xml.etree.ElementTree as ET
import httpx

from app.core.config import settings
from app.services.cache import get_cached_json, make_cache_key, set_cached_json
from app.services.sources.base import (
    RawPaperCandidate,
    SourceFetchResult,
    extract_query_terms,
)


ARXIV_API_URL = "https://export.arxiv.org/api/query"
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def _build_arxiv_query(query: str) -> str:
    terms = extract_query_terms(query)[:6]
    if not terms:
        return f"all:{query.strip()}"
    return " AND ".join(f"all:{t}" for t in terms)


def _extract_arxiv_id(id_url: str) -> str | None:
    if not id_url:
        return None
    raw = id_url.rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"v\d+$", "", raw) or None


async def search_arxiv(
    query: str,
    max_results: int = 8,
    use_cache: bool = True,
    client: httpx.AsyncClient | None = None,
) -> SourceFetchResult:
    search_expr = _build_arxiv_query(query)
    cache_key = make_cache_key("arxiv", {"q": search_expr, "n": max_results})
    if use_cache:
        cached = get_cached_json(cache_key)
        if cached is not None:
            return SourceFetchResult(
                source="arxiv",
                status="cached",
                candidates=[RawPaperCandidate.from_dict(item) for item in cached],
                message="Loaded from local cache",
            )

    params = {
        "search_query": search_expr,
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }

    try:
        if client is None:
            async with httpx.AsyncClient(timeout=settings.discovery_timeout_seconds) as owned:
                resp = await owned.get(ARXIV_API_URL, params=params)
        else:
            resp = await client.get(ARXIV_API_URL, params=params)

        if resp.status_code == 429:
            return SourceFetchResult(
                source="arxiv",
                status="rate_limited",
                message="arXiv rate limit reached; try again shortly.",
            )
        resp.raise_for_status()
        xml_text = resp.text
    except httpx.TimeoutException:
        return SourceFetchResult(source="arxiv", status="error", message="arXiv request timed out.")
    except httpx.HTTPError as exc:
        return SourceFetchResult(source="arxiv", status="error", message=f"arXiv unavailable: {exc}")

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return SourceFetchResult(source="arxiv", status="error", message=f"Failed to parse arXiv XML: {exc}")

    candidates: list[RawPaperCandidate] = []
    for entry in root.findall("atom:entry", ATOM_NS):
        title_el = entry.find("atom:title", ATOM_NS)
        title = re.sub(r"\s+", " ", (title_el.text if title_el is not None and title_el.text else "")).strip()
        if not title:
            continue

        id_el = entry.find("atom:id", ATOM_NS)
        landing_url = id_el.text.strip() if id_el is not None and id_el.text else None
        arxiv_id = _extract_arxiv_id(landing_url or "")

        summary_el = entry.find("atom:summary", ATOM_NS)
        abstract = re.sub(
            r"\s+", " ", (summary_el.text if summary_el is not None and summary_el.text else "")
        ).strip()

        authors = [
            name_el.text.strip()
            for author_el in entry.findall("atom:author", ATOM_NS)
            if (name_el := author_el.find("atom:name", ATOM_NS)) is not None and name_el.text
        ][:10]

        published_el = entry.find("atom:published", ATOM_NS)
        year = None
        if published_el is not None and published_el.text and published_el.text[:4].isdigit():
            year = int(published_el.text[:4])

        pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf" if arxiv_id else None
        for link_el in entry.findall("atom:link", ATOM_NS):
            if link_el.attrib.get("title") == "pdf" and link_el.attrib.get("href"):
                pdf_url = link_el.attrib["href"]
                break

        candidates.append(
            RawPaperCandidate(
                source="arxiv",
                title=title,
                authors=authors,
                year=year,
                venue="arXiv",
                citation_count=0,
                arxiv_id=arxiv_id,
                oa_url=pdf_url,
                landing_url=landing_url,
                raw_abstract=abstract,
            )
        )

    if use_cache:
        set_cached_json(
            cache_key,
            "arxiv",
            [c.to_dict() for c in candidates],
            ttl_hours=settings.discovery_cache_ttl_hours,
        )

    return SourceFetchResult(source="arxiv", status="ok", candidates=candidates)
