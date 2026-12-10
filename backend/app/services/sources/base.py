from dataclasses import asdict, dataclass, field
import re
from typing import Literal


SourceName = Literal["openalex", "semantic_scholar", "arxiv"]

STOPWORDS = {
    "a", "an", "the", "and", "or", "for", "of", "in", "on", "to", "with", "by",
    "from", "how", "do", "does", "what", "are", "is", "can", "why", "which",
    "using", "via", "between", "into", "about", "across",
}


@dataclass
class RawPaperCandidate:
    source: SourceName
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str = ""
    citation_count: int = 0
    doi: str | None = None
    arxiv_id: str | None = None
    s2_id: str | None = None
    openalex_id: str | None = None
    oa_url: str | None = None
    landing_url: str | None = None
    raw_abstract: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "RawPaperCandidate":
        return cls(**data)


@dataclass
class SourceFetchResult:
    source: SourceName
    status: Literal["ok", "cached", "rate_limited", "error"]
    candidates: list[RawPaperCandidate] = field(default_factory=list)
    message: str = ""


def extract_query_terms(query: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9\-]+", query.lower())
    filtered = [t for t in tokens if len(t) > 1 and t not in STOPWORDS]
    return filtered or tokens


def normalize_search_query(query: str) -> str:
    terms = extract_query_terms(query)
    return " ".join(terms[:10]) if terms else query.strip()
