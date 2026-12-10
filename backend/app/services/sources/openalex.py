import httpx

from app.core.config import settings
from app.services.cache import get_cached_json, make_cache_key, set_cached_json
from app.services.sources.base import (
    RawPaperCandidate,
    SourceFetchResult,
    normalize_search_query,
)


OPENALEX_WORKS_URL = "https://api.openalex.org/works"


def _reconstruct_inverted_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not inverted_index:
        return ""
    positions: dict[int, str] = {}
    for word, idxs in inverted_index.items():
        for idx in idxs:
            positions[idx] = word
    if not positions:
        return ""
    return " ".join(positions[i] for i in sorted(positions.keys())).strip()


def _clean_doi(doi_url: str | None) -> str | None:
    if not doi_url:
        return None
    return doi_url.replace("https://doi.org/", "").replace("http://doi.org/", "").strip().lower() or None


async def search_openalex(
    query: str,
    max_results: int = 8,
    use_cache: bool = True,
    client: httpx.AsyncClient | None = None,
) -> SourceFetchResult:
    search_text = normalize_search_query(query)
    cache_key = make_cache_key("openalex", {"q": search_text, "n": max_results})
    if use_cache:
        cached = get_cached_json(cache_key)
        if cached is not None:
            return SourceFetchResult(
                source="openalex",
                status="cached",
                candidates=[RawPaperCandidate.from_dict(item) for item in cached],
                message="Loaded from local cache",
            )

    params: dict[str, str | int] = {
        "search": search_text,
        "per-page": max_results,
        "select": "id,doi,title,publication_year,cited_by_count,authorships,primary_location,best_oa_location,open_access,abstract_inverted_index",
    }
    if settings.openalex_email:
        params["mailto"] = settings.openalex_email

    try:
        if client is None:
            async with httpx.AsyncClient(timeout=settings.discovery_timeout_seconds) as owned:
                resp = await owned.get(OPENALEX_WORKS_URL, params=params)
        else:
            resp = await client.get(OPENALEX_WORKS_URL, params=params)

        if resp.status_code == 429:
            return SourceFetchResult(
                source="openalex",
                status="rate_limited",
                message="OpenAlex rate limit reached; try again shortly.",
            )
        resp.raise_for_status()
        payload = resp.json()
    except httpx.TimeoutException:
        return SourceFetchResult(source="openalex", status="error", message="OpenAlex request timed out.")
    except httpx.HTTPError as exc:
        return SourceFetchResult(source="openalex", status="error", message=f"OpenAlex unavailable: {exc}")

    candidates: list[RawPaperCandidate] = []
    for work in payload.get("results", []):
        title = (work.get("title") or "").strip()
        if not title:
            continue
        authors = [
            a.get("author", {}).get("display_name", "").strip()
            for a in (work.get("authorships") or [])
            if a.get("author", {}).get("display_name")
        ][:10]
        primary_loc = work.get("primary_location") or {}
        source_info = primary_loc.get("source") or {}
        venue = (source_info.get("display_name") or "").strip()

        best_oa = work.get("best_oa_location") or {}
        oa_info = work.get("open_access") or {}
        oa_url = best_oa.get("pdf_url") or oa_info.get("oa_url")
        landing_url = primary_loc.get("landing_page_url") or work.get("id")
        oa_id = (work.get("id") or "").rsplit("/", 1)[-1] or None

        candidates.append(
            RawPaperCandidate(
                source="openalex",
                title=title,
                authors=authors,
                year=work.get("publication_year"),
                venue=venue,
                citation_count=int(work.get("cited_by_count") or 0),
                doi=_clean_doi(work.get("doi")),
                openalex_id=oa_id,
                oa_url=oa_url,
                landing_url=landing_url,
                raw_abstract=_reconstruct_inverted_abstract(work.get("abstract_inverted_index")),
            )
        )

    if use_cache:
        set_cached_json(
            cache_key,
            "openalex",
            [c.to_dict() for c in candidates],
            ttl_hours=settings.discovery_cache_ttl_hours,
        )

    return SourceFetchResult(source="openalex", status="ok", candidates=candidates)
