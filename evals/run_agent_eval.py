"""Evaluate the SwaddleShift tool-calling agent against data/agent_eval.db."""
import os

os.environ["SWADDLE_DB"] = "data/agent_eval.db"
os.environ["SWADDLE_NOW"] = "2026-11-12T14:00"

import datetime as dt
import json
import statistics
import time
from pathlib import Path

from agent.loop import run_agent

TASKS_PATH = Path("evals/agent_tasks.json")
RUNS_DIR = Path("evals/runs")


def _contains_all(ans_lower: str, must_contain: list) -> bool:
    for item in must_contain:
        if isinstance(item, list):
            if not any(alt.lower() in ans_lower for alt in item):
                return False
        elif item.lower() not in ans_lower:
            return False
    return True


def _called_tools(trace: list[str]) -> set[str]:
    tools: set[str] = set()
    for line in trace:
        if line.startswith("step "):
            after_colon = line.split(": ", 1)[1]
            tools.add(after_colon.split("(", 1)[0])
    return tools


def main() -> None:
    tasks = json.loads(TASKS_PATH.read_text(encoding="utf-8"))
    rows: list[dict] = []

    for idx, task in enumerate(tasks):
        if idx > 0:
            time.sleep(2)

        t0 = time.perf_counter()
        res = run_agent(task["question"], age_days=task["age_days"], verbose=False)
        latency_s = time.perf_counter() - t0

        ans_lower = res["answer"].lower()
        answer_ok = _contains_all(ans_lower, task["must_contain"])

        called = _called_tools(res["trace"])
        expected = set(task["expect_tools"])
        forbidden = set(task["forbid_tools"])
        tools_ok = expected.issubset(called) and called.isdisjoint(forbidden)

        rows.append({
            "id": task["id"],
            "question": task["question"],
            "age_days": task["age_days"],
            "answer_ok": answer_ok,
            "tools_ok": tools_ok,
            "called_tools": sorted(called),
            "steps": res["steps"],
            "guarded": res["guarded"],
            "tokens": res["tokens"],
            "latency_s": latency_s,
            "answer": res["answer"],
            "trace": res["trace"],
        })

    header = f"{'ID':<4} {'AnsOK':<5} {'ToolOK':<6} {'Guard':<5} {'Steps':>5} {'Tok':>6} {'Lat(s)':>6}  Question"
    print(header)
    print("-" * len(header))
    for r in rows:
        tot_tok = r["tokens"]["prompt"] + r["tokens"]["output"] + r["tokens"]["thinking"]
        print(
            f"{r['id']:<4} "
            f"{str(r['answer_ok']):<5} "
            f"{str(r['tools_ok']):<6} "
            f"{str(r['guarded']):<5} "
            f"{r['steps']:>5} "
            f"{tot_tok:>6} "
            f"{r['latency_s']:>6.2f}  "
            f"{r['question']}"
        )

    n = len(rows)
    ans_ok_n = sum(1 for r in rows if r["answer_ok"])
    tools_ok_n = sum(1 for r in rows if r["tools_ok"])
    p50_lat = statistics.median([r["latency_s"] for r in rows]) if rows else 0.0
    total_tokens = sum(
        r["tokens"]["prompt"] + r["tokens"]["output"] + r["tokens"]["thinking"]
        for r in rows
    )
    summary = {
        "answer_ok": f"{ans_ok_n}/{n}",
        "tools_ok": f"{tools_ok_n}/{n}",
        "p50_latency_s": p50_lat,
        "total_tokens": total_tokens,
    }
    print("\nSummary:")
    print(f"  answer_ok:     {summary['answer_ok']}")
    print(f"  tools_ok:      {summary['tools_ok']}")
    print(f"  p50_latency:   {p50_lat:.2f}s")
    print(f"  total_tokens:  {total_tokens}")

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RUNS_DIR / f"agent_{stamp}.json"
    out_path.write_text(
        json.dumps(
            {
                "swaddle_db": os.environ["SWADDLE_DB"],
                "swaddle_now": os.environ["SWADDLE_NOW"],
                "summary": summary,
                "rows": rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()

