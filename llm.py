"""The one wrapper for every Gemini call: stream, time, price,
and log to SQLite."""
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

DB_PATH = Path(__file__).parent / "swaddleshift.db"

PRICES = {
    "gemini-flash-latest": {"input": 0.75, "cached": 0.075, "output": 3.75},
    "gemini-pro-latest": {"input": 2, "cached": 0.2, "output": 10},
    "gemini-3.5-flash-lite": {"input": 0.3, "cached": 0.3, "output": 2.5}
}

_client = None

def client():
    """Create the Gemini client on first use, not at import time."""
    global _client
    if _client is None:
        _client = genai.Client(
            http_options=types.HttpOptions(
                timeout=60_000,
                retry_options=types.HttpRetryOptions(
                    attempts=3, initial_delay=2.0,
                    http_status_codes=[500,502,503,504]),
                )
            )
    return _client

@dataclass
class LLMResult:
    text: str
    model: str
    prompt_tokens: int
    cached_tokens: int
    output_tokens: int
    thinking_tokens: int
    ttft_s: float
    total_s: float
    cost_usd: float

def cost_usd(model, prompt_tokens, cached_tokens, output_tokens, thinking_tokens):
    p = PRICES.get(model, {"input": 0.0, "cached": 0.0, "output":0.0})
    uncached = max(prompt_tokens - cached_tokens, 0)
    return (uncached * p["input"]
        + cached_tokens * p["cached"]
        + (output_tokens + thinking_tokens) * p["output"]) / 1_000_000

def _db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS llm_calls ("
        " id INTEGER PRIMARY KEY, ts REAL, tag TEXT, model TEXT,"
        " prompt_tokens INTEGER, cached_tokens INTEGER, output_tokens INTEGER,"
        " thinking_tokens INTEGER, ttft_s REAL, total_s REAL, cost_usd REAL)")
    return conn

def log_call(r, tag=""):
    conn = _db()
    with conn:
        conn.execute(
            "INSERT INTO llm_calls (ts, tag, model, prompt_tokens, cached_tokens,"
            " output_tokens, thinking_tokens, ttft_s, total_s, cost_usd)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (time.time(), tag, r.model, r.prompt_tokens, r.cached_tokens,
            r.output_tokens, r.thinking_tokens, r.ttft_s, r.total_s, r.cost_usd))
    conn.close()

def calls_by_tag(tag):
    conn = _db()
    conn.row_factory = sqlite3.Row
    cur = conn.execute(
        "SELECT * FROM llm_calls WHERE tag = ? ORDER BY id ASC", (tag,)
    )
    rows = cur.fetchall()
    conn.close()
    return rows

def generate(prompt, model="gemini-flash-latest", tag="", config=None):
    start = time.perf_counter()
    ttft, usage, parts = None, None, []

    stream = client().models.generate_content_stream(
        model=model, contents=prompt, config=config)
    for chunk in stream:
        if chunk.text:
            if ttft is None:
                ttft = time.perf_counter() - start
            parts.append(chunk.text)
        if chunk.usage_metadata:
            usage = chunk.usage_metadata

    total = time.perf_counter() - start
    if usage is None:
        raise RuntimeError("No usage metadata received")

    pt = usage.prompt_token_count or 0
    ct = usage.cached_content_token_count or 0
    ot = usage.candidates_token_count or 0
    tt = usage.thoughts_token_count or 0

    result = LLMResult(
        text="".join(parts), model=model,
        prompt_tokens=pt, cached_tokens=ct, output_tokens=ot,
        thinking_tokens=tt,
        ttft_s=round(ttft or 0.0, 3), total_s=round(total, 3),
        cost_usd=cost_usd(model, pt, ct, ot, tt))
    log_call(result, tag)
    return result
    