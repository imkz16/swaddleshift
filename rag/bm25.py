"""BM25 keyword retrieval over guideline chunks."""
import re

from rank_bm25 import BM25Okapi

from rag import index

STOPWORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "to", "of", "and", "or",
    "in", "on", "for", "my", "i", "it", "be", "should", "can",
    "do", "does", "how", "what", "when", "if",
})

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_CACHE: tuple[list[dict], BM25Okapi] | None = None


def tokenize(text: str) -> list[str]:
    """Lowercase, extract alphanumeric/decimal tokens, and drop stopwords."""
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


def build_bm25(chunks: list[dict]) -> BM25Okapi:
    """Build a BM25Okapi index over breadcrumb + text for each chunk."""
    corpus = [tokenize(f"{c['breadcrumb']} {c['text']}") for c in chunks]
    return BM25Okapi(corpus)


def rank(bm25: BM25Okapi, chunks: list[dict], question: str, k: int = 5) -> list[dict]:
    """Return top-k chunks by BM25 score, skipping chunks with score <= 0."""
    scores = bm25.get_scores(tokenize(question))
    order = sorted(range(len(chunks)), key=lambda i: float(scores[i]), reverse=True)
    results: list[dict] = []
    for i in order:
        score = float(scores[i])
        if score <= 0.0:
            continue
        results.append({**chunks[i], "score": score})
        if len(results) >= k:
            break
    return results


def search_bm25(question: str, k: int = 5) -> list[dict]:
    """Search the loaded guideline chunks with BM25, building the index once per process."""
    global _CACHE
    if _CACHE is None:
        chunks, _ = index.load()
        _CACHE = (chunks, build_bm25(chunks))
    chunks, bm25 = _CACHE
    return rank(bm25, chunks, question, k=k)

