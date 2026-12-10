from datetime import datetime, timezone
import re
from typing import Any

from app.models.schemas import (
    AnalysisCitationOut,
    AnalysisItemOut,
    PaperExtractionOut,
)


CATEGORIES = ("methodology", "datasets", "metrics", "findings", "limitations")

SECTION_PRIORS: dict[str, dict[str, float]] = {
    "methodology": {"methodology": 2.0, "experiments": 0.6, "abstract": 0.5, "introduction": 0.3},
    "datasets": {"experiments": 2.0, "methodology": 1.0, "abstract": 0.5},
    "metrics": {"experiments": 2.0, "discussion": 0.8, "abstract": 0.5},
    "findings": {"experiments": 1.8, "conclusion": 1.6, "discussion": 1.2, "abstract": 0.8},
    "limitations": {"discussion": 2.0, "conclusion": 1.5, "experiments": 0.5, "abstract": 0.3},
}

CUE_PATTERNS: dict[str, list[tuple[re.Pattern[str], float]]] = {
    "methodology": [
        (re.compile(r"\b(propose|proposed|method|methodology|approach|framework|architecture|pipeline|algorithm)\b", re.I), 1.5),
        (re.compile(r"\b(we use|we train|we design|formulate|encoder|decoder|retriever|embedding|optimization)\b", re.I), 1.2),
    ],
    "datasets": [
        (re.compile(r"\b(dataset|datasets|benchmark|benchmarks|corpus|corpora|training set|test set|validation set)\b", re.I), 2.0),
        (re.compile(r"\b(evaluated on|tested on|trained on|fine-tuned on|split|samples)\b", re.I), 1.3),
        (re.compile(r"\b(MMLU|GSM8K|SQuAD|HotpotQA|PubMedQA|MS MARCO|BEIR|ImageNet|CIFAR-10|CIFAR-100|GLUE|SuperGLUE|WikiText)\b"), 1.6),
    ],
    "metrics": [
        (re.compile(r"\b(accuracy|f1(?:-score)?|precision|recall|bleu|rouge(?:-[12l])?|meteor|rmse|mae|auc|roc|perplexity|mrr|ndcg|exact match|latency|throughput)\b", re.I), 2.0),
        (re.compile(r"\b\d+(?:\.\d+)?\s*%|\bmetric[s]?\b|\bevaluation measure[s]?\b", re.I), 1.2),
    ],
    "findings": [
        (re.compile(r"\b(outperform|outperforms|outperformed|achieve|achieves|achieved|improve|improves|improved|reduce|reduces|reduced|increase|increases|increased)\b", re.I), 1.6),
        (re.compile(r"\b(results show|we find|we observe|demonstrate|demonstrates|statistically significant|state-of-the-art|surpass)\b", re.I), 1.6),
    ],
    "limitations": [
        (re.compile(r"\b(limitation|limitations|limit|limited|drawback|weakness|shortcoming|caveat|threat[s]? to validity)\b", re.I), 2.2),
        (re.compile(r"\b(however|future work|assume|assumes|assumption|constraint|struggle|fail[s]? to|cannot|does not scale|only evaluated)\b", re.I), 1.4),
    ],
}


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for line in text.splitlines():
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        if not cleaned or re.match(r"^\d+\.?\s+[A-Za-z &]+$", cleaned):
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])", cleaned)
        for p in parts:
            s = p.strip()
            if len(s) >= 24:
                sentences.append(s)
    return sentences


def _normalize_dedup_key(sentence: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", sentence.lower())[:120]


def _score_sentence(sentence: str, section_name: str, category: str) -> float:
    cue_score = 0.0
    for pattern, weight in CUE_PATTERNS[category]:
        if pattern.search(sentence):
            cue_score += weight
    if cue_score == 0.0:
        return 0.0
    prior = SECTION_PRIORS[category].get(section_name, 0.2)
    return cue_score + prior


def extract_locally(
    chunks: list[dict[str, Any]],
    analysis_depth: str,
    max_items_per_category: int = 4,
) -> PaperExtractionOut:
    """Extract heuristic structured suggestions grounded in real SQLite chunk rows."""
    now_iso = datetime.now(timezone.utc).isoformat()
    usable_chunks = [c for c in chunks if c.get("section_name") != "references" and (c.get("text") or "").strip()]

    if not usable_chunks:
        return PaperExtractionOut(
            mode="local_heuristic",
            needs_review=True,
            disclaimer=(
                "Heuristic suggestions extracted locally from source text. "
                "Please verify every item against the cited page before relying on it."
            ),
            analysis_depth="full_text" if analysis_depth == "full_text" else "abstract_only",
            analyzed_at=now_iso,
            unavailable_categories=list(CATEGORIES),
            warning="No parsed text or abstract is available to extract evidence from.",
        )

    scored: dict[str, list[tuple[float, dict[str, Any], str]]] = {cat: [] for cat in CATEGORIES}

    for chunk in usable_chunks:
        section_name = chunk.get("section_name") or "body"
        for sentence in split_sentences(chunk["text"]):
            for cat in CATEGORIES:
                score = _score_sentence(sentence, section_name, cat)
                if score >= 1.5:
                    scored[cat].append((score, chunk, sentence))

    extracted: dict[str, list[AnalysisItemOut]] = {}
    unavailable: list[str] = []

    for cat in CATEGORIES:
        candidates = sorted(scored[cat], key=lambda item: item[0], reverse=True)
        seen_keys: set[str] = set()
        items: list[AnalysisItemOut] = []
        for _score, chunk, sentence in candidates:
            key = _normalize_dedup_key(sentence)
            if not key or key in seen_keys:
                continue
            seen_keys.add(key)
            excerpt = sentence[:340]
            statement = sentence[:240] + ("..." if len(sentence) > 240 else "")
            items.append(
                AnalysisItemOut(
                    text=statement,
                    is_heuristic=True,
                    citations=[
                        AnalysisCitationOut(
                            chunk_id=chunk["id"],
                            page_num=int(chunk["page_num"]),
                            section_name=chunk["section_name"],
                            quote=excerpt,
                        )
                    ],
                )
            )
            if len(items) >= max_items_per_category:
                break
        extracted[cat] = items
        if not items:
            unavailable.append(cat)

    warning = ""
    if analysis_depth == "abstract_only":
        warning = "Extracted from abstract only; fetch full-text PDF for deeper methodology, metrics, and limitations."

    return PaperExtractionOut(
        mode="local_heuristic",
        needs_review=True,
        disclaimer=(
            "Heuristic suggestions extracted locally from source text. "
            "Verify each item against the cited page and quote."
        ),
        analysis_depth="full_text" if analysis_depth == "full_text" else "abstract_only",
        analyzed_at=now_iso,
        methodology=extracted["methodology"],
        datasets=extracted["datasets"],
        metrics=extracted["metrics"],
        findings=extracted["findings"],
        limitations=extracted["limitations"],
        unavailable_categories=unavailable,
        warning=warning,
    )
