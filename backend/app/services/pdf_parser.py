from dataclasses import dataclass
import hashlib
import re
from pathlib import Path
import fitz  # PyMuPDF


SECTION_PATTERNS = [
    ("abstract", re.compile(r"^\s*(?:abstract)\b", re.I)),
    ("introduction", re.compile(r"^\s*(?:\d+\.?\s*)?introduction\b", re.I)),
    ("related_work", re.compile(r"^\s*(?:\d+\.?\s*)?(?:related work|background)\b", re.I)),
    ("methodology", re.compile(r"^\s*(?:\d+\.?\s*)?(?:method|methodology|approach|materials and methods)\b", re.I)),
    ("experiments", re.compile(r"^\s*(?:\d+\.?\s*)?(?:experiment|evaluation|results)\b", re.I)),
    ("discussion", re.compile(r"^\s*(?:\d+\.?\s*)?(?:discussion|limitations)\b", re.I)),
    ("conclusion", re.compile(r"^\s*(?:\d+\.?\s*)?(?:conclusion|future work)\b", re.I)),
    ("references", re.compile(r"^\s*(?:\d+\.?\s*)?(?:references|bibliography)\b", re.I)),
]


@dataclass
class ParsedChunk:
    section_name: str
    page_num: int
    chunk_index: int
    text: str


@dataclass
class ParsedPDF:
    file_hash: str
    title: str
    authors: list[str]
    page_count: int
    raw_abstract: str
    chunks: list[ParsedChunk]


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sort_blocks_reading_order(blocks: list[tuple], page_width: float) -> list[str]:
    """Order text blocks in reading order, handling common 2-column academic layouts."""
    text_blocks = [b for b in blocks if len(b) >= 7 and b[6] == 0 and b[4].strip()]
    if not text_blocks:
        return []

    mid_x = page_width * 0.5
    narrow_left = [b for b in text_blocks if b[2] <= mid_x + 15]
    narrow_right = [b for b in text_blocks if b[0] >= mid_x - 15]

    is_two_column = len(narrow_left) >= 2 and len(narrow_right) >= 2
    if is_two_column:
        full_width = [b for b in text_blocks if b not in narrow_left and b not in narrow_right]
        ordered = (
            sorted(full_width, key=lambda b: (b[1], b[0]))
            + sorted(narrow_left, key=lambda b: (b[1], b[0]))
            + sorted(narrow_right, key=lambda b: (b[1], b[0]))
        )
    else:
        ordered = sorted(text_blocks, key=lambda b: (b[1], b[0]))

    return [re.sub(r"\s+", " ", b[4]).strip() for b in ordered if b[4].strip()]


def _detect_section(line: str, current_section: str) -> str:
    candidate = line[:80]
    for name, pattern in SECTION_PATTERNS:
        if pattern.match(candidate):
            return name
    return current_section


def _chunk_text(text: str, chunk_size: int = 900, overlap: int = 120) -> list[str]:
    if len(text) <= chunk_size:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            split_at = text.rfind(" ", start + chunk_size // 2, end)
            if split_at != -1:
                end = split_at
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def _extract_abstract_hint(page_texts: list[str]) -> str:
    combined = "\n".join(page_texts[:2])
    match = re.search(
        r"(?is)\babstract\b[:\.\s\-]*(.+?)(?:\n\s*(?:\d+\.?\s*)?(?:introduction|keywords|1\s+introduction)\b|\Z)",
        combined,
    )
    if match:
        abstract = re.sub(r"\s+", " ", match.group(1)).strip()
        return abstract[:1600]
    return ""


def parse_pdf_bytes(data: bytes, fallback_filename: str) -> ParsedPDF:
    """Parse PDF bytes with PyMuPDF into metadata and page-linked chunks."""
    file_hash = compute_sha256(data)
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        meta = doc.metadata or {}
        page_count = doc.page_count
        page_blocks: list[list[str]] = []

        for page in doc:
            blocks = page.get_text("blocks")
            ordered = _sort_blocks_reading_order(blocks, page.rect.width)
            page_blocks.append(ordered)

        # Strip repeating short headers/footers if document has >= 3 pages
        if page_count >= 3:
            first_lines: dict[str, int] = {}
            for pb in page_blocks:
                if pb:
                    first_lines[pb[0]] = first_lines.get(pb[0], 0) + 1
            repeating = {k for k, count in first_lines.items() if count >= max(3, page_count // 2) and len(k) < 100}
            if repeating:
                page_blocks = [[b for b in pb if b not in repeating] for pb in page_blocks]

        page_texts = ["\n".join(pb) for pb in page_blocks]

        raw_title = (meta.get("title") or "").strip()
        if not raw_title or raw_title.lower() in {"untitled", "microsoft word"}:
            first_page_items = page_blocks[0] if page_blocks else []
            raw_title = next((t for t in first_page_items if len(t) > 10), Path(fallback_filename).stem)
        title = raw_title[:280]

        author_str = (meta.get("author") or "").strip()
        authors = [a.strip() for a in re.split(r"[,;]", author_str) if a.strip()] if author_str else []

        raw_abstract = _extract_abstract_hint(page_texts)

        parsed_chunks: list[ParsedChunk] = []
        current_section = "front_matter"
        global_idx = 0

        for page_idx, blocks in enumerate(page_blocks, start=1):
            page_buffer: list[str] = []
            for block in blocks:
                current_section = _detect_section(block, current_section)
                page_buffer.append(block)
            joined = "\n".join(page_buffer).strip()
            if not joined:
                continue
            for piece in _chunk_text(joined):
                parsed_chunks.append(
                    ParsedChunk(
                        section_name=current_section,
                        page_num=page_idx,
                        chunk_index=global_idx,
                        text=piece,
                    )
                )
                global_idx += 1

        return ParsedPDF(
            file_hash=file_hash,
            title=title,
            authors=authors,
            page_count=page_count,
            raw_abstract=raw_abstract,
            chunks=parsed_chunks,
        )
    finally:
        doc.close()
