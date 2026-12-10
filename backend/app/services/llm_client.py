from datetime import datetime, timezone
import json
import re
from typing import Any
import httpx

from app.core.config import settings
from app.models.schemas import (
    AnalysisCitationOut,
    AnalysisItemOut,
    PaperExtractionOut,
)
from app.services.analysis.local_extractor import CATEGORIES, split_sentences


PRIORITY_SECTIONS = {
    "abstract": 5,
    "methodology": 5,
    "experiments": 5,
    "discussion": 4,
    "conclusion": 4,
    "introduction": 2,
    "related_work": 1,
    "front_matter": 1,
    "body": 2,
}


def is_llm_configured() -> bool:
    return bool(
        settings.llm_provider
        and settings.llm_provider.strip()
        and settings.llm_api_key
        and settings.llm_api_key.strip()
    )


def _select_high_signal_chunks(chunks: list[dict[str, Any]], limit: int = 12) -> list[dict[str, Any]]:
    usable = [c for c in chunks if c.get("section_name") != "references" and (c.get("text") or "").strip()]
    ranked = sorted(
        usable,
        key=lambda c: (PRIORITY_SECTIONS.get(c.get("section_name", "body"), 1), -int(c.get("chunk_index", 0))),
        reverse=True,
    )
    selected = ranked[:limit]
    return sorted(selected, key=lambda c: int(c.get("chunk_index", 0)))


def _build_extraction_prompt(selected_chunks: list[dict[str, Any]]) -> str:
    chunk_blocks = []
    for c in selected_chunks:
        chunk_blocks.append(
            f"[chunk_id={c['id']} | page={c['page_num']} | section={c['section_name']}]\n{c['text']}"
        )
    joined_chunks = "\n\n".join(chunk_blocks)
    return (
        "Extract structured scientific information ONLY from the provided chunks.\n"
        "Return strict JSON with keys: methodology, datasets, metrics, findings, limitations.\n"
        "Each key maps to a list of up to 4 objects: "
        '{"text": "...", "chunk_id": "...", "quote": "verbatim excerpt from that chunk"}.\n'
        "Rules:\n"
        "1. Every item MUST cite an exact chunk_id from the input and include a verbatim quote from that chunk.\n"
        "2. Do NOT invent facts, numbers, quotes, or chunk IDs. If a category has no evidence in the chunks, return [].\n\n"
        f"SOURCE CHUNKS:\n{joined_chunks}"
    )


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if match:
        return match.group(1)
    return text


def _verify_quote(chunk_text: str, candidate_quote: str) -> str:
    clean_chunk = re.sub(r"\s+", " ", chunk_text).strip()
    clean_quote = re.sub(r"\s+", " ", (candidate_quote or "")).strip()
    if clean_quote and clean_quote.lower() in clean_chunk.lower():
        return clean_quote[:340]
    # Fallback to the most overlapping real sentence from the cited chunk
    sentences = split_sentences(clean_chunk)
    if not sentences:
        return clean_chunk[:240]
    quote_words = set(re.findall(r"[a-z0-9]+", clean_quote.lower()))
    if not quote_words:
        return sentences[0][:340]
    best = max(
        sentences,
        key=lambda s: len(quote_words & set(re.findall(r"[a-z0-9]+", s.lower()))),
    )
    return best[:340]


def _validate_and_build_extraction(
    raw_json: dict[str, Any],
    chunks_by_id: dict[str, dict[str, Any]],
    analysis_depth: str,
    model_name: str,
) -> PaperExtractionOut:
    extracted: dict[str, list[AnalysisItemOut]] = {}
    unavailable: list[str] = []

    for cat in CATEGORIES:
        valid_items: list[AnalysisItemOut] = []
        raw_list = raw_json.get(cat)
        if isinstance(raw_list, list):
            for entry in raw_list[:5]:
                if not isinstance(entry, dict):
                    continue
                chunk_id = str(entry.get("chunk_id") or "").strip()
                text = str(entry.get("text") or "").strip()
                if not text or chunk_id not in chunks_by_id:
                    continue
                chunk = chunks_by_id[chunk_id]
                verified_quote = _verify_quote(chunk["text"], str(entry.get("quote") or ""))
                if not verified_quote:
                    continue
                valid_items.append(
                    AnalysisItemOut(
                        text=text[:260],
                        is_heuristic=False,
                        citations=[
                            AnalysisCitationOut(
                                chunk_id=chunk["id"],
                                page_num=int(chunk["page_num"]),
                                section_name=chunk["section_name"],
                                quote=verified_quote,
                            )
                        ],
                    )
                )
        extracted[cat] = valid_items
        if not valid_items:
            unavailable.append(cat)

    return PaperExtractionOut(
        mode="llm",
        needs_review=True,
        disclaimer="AI-assisted extraction grounded in cited source chunks. Verify against the original paper.",
        analysis_depth="full_text" if analysis_depth == "full_text" else "abstract_only",
        analyzed_at=datetime.now(timezone.utc).isoformat(),
        model=model_name,
        methodology=extracted["methodology"],
        datasets=extracted["datasets"],
        metrics=extracted["metrics"],
        findings=extracted["findings"],
        limitations=extracted["limitations"],
        unavailable_categories=unavailable,
    )


async def extract_with_llm(
    chunks: list[dict[str, Any]],
    analysis_depth: str,
    client: httpx.AsyncClient | None = None,
) -> PaperExtractionOut:
    """Run optional BYOK LLM extraction with strict chunk-ID grounding."""
    if not is_llm_configured():
        raise RuntimeError("BYOK LLM provider and API key are not configured.")

    selected = _select_high_signal_chunks(chunks)
    if not selected:
        raise ValueError("No parsed text chunks available for analysis.")

    chunks_by_id = {c["id"]: c for c in chunks}
    prompt = _build_extraction_prompt(selected)
    provider = (settings.llm_provider or "").strip().lower()
    api_key = (settings.llm_api_key or "").strip()

    if provider == "gemini":
        model = (settings.llm_model or "gemini-2.0-flash").strip()
        base = (settings.llm_base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        url = f"{base}/models/{model}:generateContent"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
    elif provider == "openai_compatible":
        model = (settings.llm_model or "gpt-4o-mini").strip()
        base = (settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
        url = f"{base}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        body = {
            "model": model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "You are a precise scientific extraction assistant returning strict JSON."},
                {"role": "user", "content": prompt},
            ],
        }
    else:
        raise ValueError(f"Unsupported LLM provider '{provider}'.")

    try:
        if client is None:
            async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as owned:
                resp = await owned.post(url, headers=headers, json=body)
        else:
            resp = await client.post(url, headers=headers, json=body)

        if resp.status_code == 429:
            raise RuntimeError("LLM provider rate limit reached (HTTP 429).")
        if resp.status_code >= 400:
            raise RuntimeError(f"LLM provider returned HTTP {resp.status_code}.")
        data = resp.json()
    except httpx.TimeoutException as exc:
        raise RuntimeError("LLM request timed out.") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(f"LLM network request failed ({type(exc).__name__}).") from exc

    if provider == "gemini":
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    else:
        text = data["choices"][0]["message"]["content"]

    parsed_json = json.loads(_strip_json_fences(text))
    return _validate_and_build_extraction(parsed_json, chunks_by_id, analysis_depth, model)
