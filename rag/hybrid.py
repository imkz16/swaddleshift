"""Reciprocal Rank Fusion (RRF) hybrid retriever."""
import inspect

from rag import bm25, index as rag_index


def rrf(rankings: list[list[dict]], k: int = 60, top_n: int = 5) -> list[dict]:
    """Fuse ranked chunk lists via Reciprocal Rank Fusion."""
    scores: dict[str, float] = {}
    first_seen: dict[str, dict] = {}

    for results in rankings:
        for rank, item in enumerate(results, start=1):
            cid = item["id"]
            if cid not in first_seen:
                first_seen[cid] = item
                scores[cid] = 0.0
            scores[cid] += 1.0 / (k + rank)

    ordered = sorted(first_seen.keys(), key=lambda cid: scores[cid], reverse=True)
    return [{**first_seen[cid], "score": float(scores[cid])} for cid in ordered[:top_n]]


def search_hybrid(
    question: str,
    k: int = 5,
    depth: int = 20,
    index=None,
) -> list[dict]:
    """Retrieve with vector search and BM25, then fuse with RRF."""
    if "index" in inspect.signature(rag_index.search).parameters:
        vec_hits = rag_index.search(question, k=depth, index=index)
    else:
        vec_hits = rag_index.search(question, k=depth)
    bm25_hits = bm25.search_bm25(question, k=depth)
    return rrf([vec_hits, bm25_hits], top_n=k)

