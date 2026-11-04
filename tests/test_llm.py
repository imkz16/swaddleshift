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

def test_calls_by_tag(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "DB_PATH", tmp_path / "test.db")
    r1 = llm.LLMResult("first", "gemini-flash-latest", 10, 0, 5, 0, 0.1, 0.2, 0.001)
    r2 = llm.LLMResult("second", "gemini-pro-latest", 20, 0, 10, 0, 0.2, 0.4, 0.002)
    r3 = llm.LLMResult("third", "gemini-flash-latest", 30, 0, 15, 0, 0.3, 0.6, 0.003)

    llm.log_call(r1, tag="eval")
    llm.log_call(r2, tag="other")
    llm.log_call(r3, tag="eval")

    rows = llm.calls_by_tag("eval")
    assert len(rows) == 2
    assert [row["tag"] for row in rows] == ["eval", "eval"]
    assert [row["model"] for row in rows] == ["gemini-flash-latest", "gemini-flash-latest"]
    assert rows[0]["prompt_tokens"] == 10
    assert rows[1]["prompt_tokens"] == 30

    assert llm.calls_by_tag("nonexistent") == []

