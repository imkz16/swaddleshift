import sqlite3
import llm

def test_cost_uses_cached_price(monkeypatch):
    monkeypatch.setitem(llm.PRICES, "m", {"input":1.0, "cached":0.1, "output": 4.0})
    # 1,000 prompot tokens (800 cached), 100 output, 50 thinking
    expected = (200 * 1.0 + 800 * 0.1 + 150 * 4.0) / 1_000_000
    assert abs(llm.cost_usd("m", 1000, 800, 100, 50) - expected) < 1e-12

def test_log_call_writes_row(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "DB_PATH", tmp_path / "test.db")
    r = llm.LLMResult("hi", "m", 10, 0 ,5, 0, 0.1, 0.2, 0.0)
    llm.log_call(r, tag="test")
    rows = sqlite3.connect(tmp_path / "test.db").execute(
        "SELECT tag, model FROM llm_calls").fetchall()
    assert rows == [("test", "m")]