"""Offline tests for rag.bm25."""
from rag.bm25 import build_bm25, rank, tokenize


def test_tokenize_keeps_decimal_lowercases_and_drops_stopwords():
    tokens = tokenize("What if a Baby has a 100.4 fever in the night?")
    assert tokens == ["baby", "has", "100.4", "fever", "night"]


def test_rank_puts_100_4_chunk_first():
    chunks = [
        {"id": "c-01", "breadcrumb": "Sleep", "text": "Newborns sleep 16 to 17 hours a day."},
        {"id": "c-02", "breadcrumb": "Crying > Fever", "text": "Call if rectal temp is 100.4 degrees or higher."},
        {"id": "c-03", "breadcrumb": "Feeding", "text": "Formula babies drink 1 to 2 ounces."},
    ]
    bm25 = build_bm25(chunks)
    hits = rank(bm25, chunks, "What does a 100.4 fever mean?", k=3)
    assert len(hits) >= 1
    assert hits[0]["id"] == "c-02"
    assert hits[0]["score"] > 0
    assert all(h["score"] > 0 for h in hits)

