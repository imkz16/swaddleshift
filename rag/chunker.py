"""Markdown chunker for pediatric guideline documents."""
import re
from pathlib import Path

MAX_WORDS = 300
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$")


def _split_long_section(body: str, max_words: int = MAX_WORDS) -> list[str]:
    """Split a section longer than max_words at blank-line paragraph boundaries."""
    text = body.strip()
    if not text:
        return []
    if len(text.split()) <= max_words:
        return [text]

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_words = 0

    for para in paragraphs:
        para_words = len(para.split())
        if current and current_words + para_words > max_words:
            chunks.append("\n\n".join(current))
            current = [para]
            current_words = para_words
        else:
            current.append(para)
            current_words += para_words

    if current:
        chunks.append("\n\n".join(current))
    return chunks


def chunk_markdown(text: str, doc_name: str) -> list[dict]:
    """Split a markdown document on #/##/### headings into breadcrumb-tagged chunks."""
    lines = text.splitlines()
    source: str | None = None
    if lines and lines[0].strip().lower().startswith("source:"):
        source = lines[0].split(":", 1)[1].strip() or None
        lines = lines[1:]

    headings: dict[int, str | None] = {1: None, 2: None, 3: None}
    body_lines: list[str] = []
    chunks: list[dict] = []

    def current_breadcrumb() -> str:
        parts = [headings[lvl] for lvl in (1, 2, 3) if headings[lvl]]
        return " > ".join(parts) if parts else doc_name

    def flush() -> None:
        body = "\n".join(body_lines).strip()
        body_lines.clear()
        if not body:
            return
        breadcrumb = current_breadcrumb()
        for part in _split_long_section(body):
            idx = len(chunks) + 1
            chunks.append({
                "id": f"{doc_name}-{idx:02d}",
                "doc": doc_name,
                "breadcrumb": breadcrumb,
                "text": part,
                "source": source,
            })

    for line in lines:
        match = _HEADING_RE.match(line.strip())
        if match:
            flush()
            level = len(match.group(1))
            title = match.group(2).strip()
            for lvl in range(level, 4):
                headings[lvl] = None
            headings[level] = title
        else:
            body_lines.append(line)

    flush()
    return chunks


def chunk_folder(folder: str | Path = "data/guidelines") -> list[dict]:
    """Chunk all markdown files in a folder, sorted by filename."""
    chunks: list[dict] = []
    for path in sorted(Path(folder).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        chunks.extend(chunk_markdown(text, path.stem))
    return chunks

