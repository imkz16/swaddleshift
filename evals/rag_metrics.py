"""Pure retrieval evaluation metrics (no imports from rag)."""


def first_gold_rank(ids: list[str], gold: list[str] | set[str]) -> int | None:
    """Return 1-based rank of the first retrieved id in gold, or None."""
    gold_set = set(gold)
    for idx, cid in enumerate(ids, start=1):
        if cid in gold_set:
            return idx
    return None


def hit_at(rank: int | None, k: int) -> bool:
    """Return True if rank is present and <= k."""
    return rank is not None and rank <= k


def reciprocal_rank(rank: int | None, k: int = 10) -> float:
    """Return 1/rank if rank <= k, else 0.0."""
    if rank is None or rank > k:
        return 0.0
    return 1.0 / rank

