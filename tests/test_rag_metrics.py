"""Offline tests for evals.rag_metrics."""
import pytest

from evals.rag_metrics import first_gold_rank, hit_at, reciprocal_rank


def test_first_gold_rank():
    ids = ["a", "b", "c", "d"]
    assert first_gold_rank(ids, ["c", "d"]) == 3
    assert first_gold_rank(ids, ["a"]) == 1
    assert first_gold_rank(ids, ["z"]) is None
    assert first_gold_rank([], ["a"]) is None


def test_hit_at():
    assert hit_at(1, 1) is True
    assert hit_at(5, 5) is True
    assert hit_at(6, 5) is False
    assert hit_at(None, 5) is False


def test_reciprocal_rank():
    assert reciprocal_rank(1, k=10) == pytest.approx(1.0)
    assert reciprocal_rank(4, k=10) == pytest.approx(0.25)
    assert reciprocal_rank(10, k=10) == pytest.approx(0.1)
    assert reciprocal_rank(11, k=10) == 0.0
    assert reciprocal_rank(None, k=10) == 0.0

