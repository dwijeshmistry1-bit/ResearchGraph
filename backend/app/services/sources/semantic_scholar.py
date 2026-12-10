import httpx

from app.core.config import settings
from app.services.cache import get_cached_json, make_cache_key, set_cached_json
from app.services.sources.base import (
    RawPaperCandidate,
    SourceFetchResult,
    normalize_search_query,
)


S2_SEARCH_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
S2_FIELDS = "paperId,externalIds,title,authors,year,venue,citationCount,abstract,openAccessPdf,url"


async def search_semantic_scholar(
    query: str,
    max_results: int = 8,
    use_cache: bool = True,
    client: httpx.AsyncClient | None = None,
) -> SourceFetchResult:
    search_text = normalize_search_query(query)
    cache_key = make_cache_key("semantic_scholar", {"q": search_text, "n": max_results})
    if use_cache:
        cached = get_cached_json(cache_key)
        if cached is not None:
            return SourceFetchResult(
                source="semantic_scholar",
                status="cached",
                candidates=[RawPaperCandidate.from_dict(item) for item in cached],
                message="Loaded from local cache",
            )

    params = {"query": search_text, "limit": max_results, "fields": S2_FIELDS}
    headers: dict[str, str] = {}
    if settings.s2_api_key:
        headers["x-api-key"] = settings.s2_api_key

    try:
        if client is None:
            async with httpx.AsyncClient(timeout=settings.discovery_timeout_seconds) as owned:
                resp = await owned.get(S2_SEARCH_URL, params=params, headers=headers)
        else:
            resp = await client.get(S2_SEARCH_URL, params=params, headers=headers)

        if resp.status_code == 429:
            return SourceFetchResult(
                source="semantic_scholar",
                status="rate_limited",
                message="Semantic Scholar rate limit reached; other sources remain available.",
            )
        resp.raise_for_status()
        payload = resp.json()
    except httpx.TimeoutException:
        return SourceFetchResult(
            source="semantic_scholar",
            status="error",
            message="Semantic Scholar request timed out.",
        )
    except httpx.HTTPError as exc:
        return SourceFetchResult(
            source="semantic_scholar",
            status="error",
            message=f"Semantic Scholar unavailable: {exc}",
        )

    candidates: list[RawPaperCandidate] = []
    for item in payload.get("data", []):
        title = (item.get("title") or "").strip()
        if not title:
            continue
        ext = item.get("externalIds") or {}
        doi = (ext.get("DOI") or "").strip().lower() or None
        arxiv_id = (ext.get("ArXiv") or "").strip() or None
        authors = [a.get("name", "").strip() for a in (item.get("authors") or []) if a.get("name")][:10]
        oa_pdf = (item.get("openAccessPdf") or {}).get("url")
        if not oa_pdf and arxiv_id:
            oa_pdf = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

        candidates.append(
            RawPaperCandidate(
                source="semantic_scholar",
                title=title,
                authors=authors,
                year=item.get("year"),
                venue=(item.get("venue") or "").strip(),
                citation_count=int(item.get("citationCount") or 0),
                doi=doi,
                arxiv_id=arxiv_id,
                s2_id=item.get("paperId"),
                oa_url=oa_pdf,
                landing_url=item.get("url"),
                raw_abstract=(item.get("abstract") or "").strip(),
            )
        )

    if use_cache:
        set_cached_json(
            cache_key,
            "semantic_scholar",
            [c.to_dict() for c in candidates],
            ttl_hours=settings.discovery_cache_ttl_hours,
        )

    return SourceFetchResult(source="semantic_scholar", status="ok", candidates=candidates)
