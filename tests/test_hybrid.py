"""Offline tests for rag.hybrid.rrf."""
from rag.hybrid import rrf


def test_rrf_order_and_ties():
    a, b, c, d = {"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}
    fused = rrf([[a, b, c], [c, d]], top_n=4)
    assert [x["id"] for x in fused] == ["c", "a", "b", "d"]


def test_rrf_top_n():
    a, b, c = {"id": "a"}, {"id": "b"}, {"id": "c"}
    fused = rrf([[a, b, c]], top_n=2)
    assert len(fused) == 2
    assert [x["id"] for x in fused] == ["a", "b"]

