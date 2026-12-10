from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
import re

from app.services.sources.base import RawPaperCandidate, extract_query_terms


@dataclass
class RankedCandidate:
    dedup_key: str
    doi: str | None
    arxiv_id: str | None
    s2_id: str | None
    openalex_id: str | None
    title: str
    authors: list[str]
    year: int | None
    venue: str
    citation_count: int
    oa_url: str | None
    landing_url: str | None
    raw_abstract: str
    sources_found: list[str] = field(default_factory=list)
    relevance_score: float = 0.0
    match_reasons: list[str] = field(default_factory=list)


def _normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", title.lower())


def _candidate_identifiers(c: RawPaperCandidate) -> list[str]:
    keys: list[str] = []
    if c.doi:
        keys.append(f"doi:{c.doi.strip().lower()}")
    if c.arxiv_id:
        clean_arxiv = re.sub(r"v\d+$", "", c.arxiv_id.strip().lower())
        keys.append(f"arxiv:{clean_arxiv}")
    if c.s2_id:
        keys.append(f"s2:{c.s2_id.strip().lower()}")
    if c.openalex_id:
        keys.append(f"oa:{c.openalex_id.strip().lower()}")
    norm_title = _normalize_title(c.title)
    if norm_title:
        keys.append(f"title:{norm_title}")
    return keys


def deduplicate_and_rank(
    raw_candidates: list[RawPaperCandidate],
    original_query: str,
) -> list[RankedCandidate]:
    """Merge duplicate hits across sources and rank with transparent relevance signals."""
    merged: list[RankedCandidate] = []
    key_to_idx: dict[str, int] = {}

    for item in raw_candidates:
        ids = _candidate_identifiers(item)
        if not ids:
            continue

        existing_idx = next((key_to_idx[k] for k in ids if k in key_to_idx), None)
        if existing_idx is None:
            record = RankedCandidate(
                dedup_key=ids[0],
                doi=item.doi,
                arxiv_id=item.arxiv_id,
                s2_id=item.s2_id,
                openalex_id=item.openalex_id,
                title=item.title,
                authors=list(item.authors),
                year=item.year,
                venue=item.venue,
                citation_count=item.citation_count,
                oa_url=item.oa_url,
                landing_url=item.landing_url,
                raw_abstract=item.raw_abstract,
                sources_found=[item.source],
            )
            idx = len(merged)
            merged.append(record)
            for k in ids:
                key_to_idx[k] = idx
        else:
            record = merged[existing_idx]
            if item.source not in record.sources_found:
                record.sources_found.append(item.source)
            if not record.doi and item.doi:
                record.doi = item.doi
            if not record.arxiv_id and item.arxiv_id:
                record.arxiv_id = item.arxiv_id
            if not record.s2_id and item.s2_id:
                record.s2_id = item.s2_id
            if not record.openalex_id and item.openalex_id:
                record.openalex_id = item.openalex_id
            if not record.oa_url and item.oa_url:
                record.oa_url = item.oa_url
            if not record.landing_url and item.landing_url:
                record.landing_url = item.landing_url
            if not record.venue and item.venue:
                record.venue = item.venue
            if not record.year and item.year:
                record.year = item.year
            if not record.authors and item.authors:
                record.authors = list(item.authors)
            if len(item.raw_abstract) > len(record.raw_abstract):
                record.raw_abstract = item.raw_abstract
            record.citation_count = max(record.citation_count, item.citation_count)
            for k in ids:
                key_to_idx[k] = existing_idx

    query_terms = extract_query_terms(original_query)
    current_year = datetime.now(timezone.utc).year

    for rec in merged:
        title_lower = rec.title.lower()
        abs_lower = rec.raw_abstract.lower()
        reasons: list[str] = []

        if query_terms:
            title_hits = sum(1 for t in query_terms if t in title_lower)
            abs_hits = sum(1 for t in query_terms if t in abs_lower)
            title_ratio = title_hits / len(query_terms)
            abs_ratio = abs_hits / len(query_terms)
            if title_hits:
                reasons.append(f"Title matches {title_hits}/{len(query_terms)} key terms")
            if abs_hits:
                reasons.append(f"Abstract matches {abs_hits}/{len(query_terms)} key terms")
        else:
            title_ratio = 0.5
            abs_ratio = 0.0

        multi_source_bonus = 0.10 if len(rec.sources_found) >= 2 else 0.0
        if len(rec.sources_found) >= 2:
            reasons.append(f"Confirmed in {len(rec.sources_found)} sources")

        citation_score = min(0.10, math.log10(rec.citation_count + 1) / 30.0) if rec.citation_count > 0 else 0.0
        if rec.citation_count >= 10:
            reasons.append(f"{rec.citation_count} citations")

        recency_score = 0.0
        if rec.year and rec.year >= current_year - 4:
            recency_score = 0.05
            reasons.append(f"Recent ({rec.year})")

        completeness_score = (0.03 if rec.raw_abstract else 0.0) + (0.02 if rec.oa_url else 0.0)
        if rec.oa_url:
            reasons.append("Open-access PDF link")
        if not rec.raw_abstract:
            reasons.append("Abstract missing from source")

        score = (
            0.45 * title_ratio
            + 0.25 * abs_ratio
            + multi_source_bonus
            + citation_score
            + recency_score
            + completeness_score
        )
        rec.relevance_score = round(min(1.0, score), 3)
        rec.match_reasons = reasons

    merged.sort(key=lambda r: (r.relevance_score, r.citation_count), reverse=True)
    return merged
