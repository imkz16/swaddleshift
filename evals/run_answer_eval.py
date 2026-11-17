"""Evaluate end-to-end RAG and long-context answers with a Pro binary judge."""
import argparse
import datetime as dt
import json
import statistics
import time
from pathlib import Path

from google.genai import types
from pydantic import BaseModel

import llm
from rag import answer as rag_answer
from rag import index, longctx

QUESTIONS_PATH = Path("evals/rag_questions.json")
RUNS_DIR = Path("evals/runs")
TEST_AGE_DAYS = 30
JUDGE_MODEL = "gemini-pro-latest"

JUDGE_SYSTEM = """\
You are a strict pediatric QA evaluator.
Given a question, a candidate answer, the cited chunks, and the reference gold chunks:
1. Write a brief critique first.
2. correct=true only if the answer accurately and completely answers the question compared to the gold chunks.
3. supported=true only if every claim in the answer is directly supported by the cited chunks (no outside facts).\
"""


class JudgeResult(BaseModel):
    critique: str
    correct: bool
    supported: bool


JUDGE_CONFIG = types.GenerateContentConfig(
    system_instruction=JUDGE_SYSTEM,
    response_mime_type="application/json",
    response_json_schema=JudgeResult.model_json_schema(),
)


def _format_chunks(chunk_ids: list[str], chunk_by_id: dict[str, dict]) -> str:
    if not chunk_ids:
        return "(none)"
    parts = []
    for cid in chunk_ids:
        c = chunk_by_id.get(cid)
        if c:
            parts.append(f'<chunk id="{cid}" section="{c["breadcrumb"]}">{c["text"]}</chunk>')
        else:
            parts.append(f'<chunk id="{cid}">(missing)</chunk>')
    return "\n".join(parts)


def _judge_answer(
    question: str,
    ans: rag_answer.RagAnswer,
    gold_ids: list[str],
    chunk_by_id: dict[str, dict],
) -> tuple[JudgeResult, llm.LLMResult]:
    prompt = (
        f"<question>{question}</question>\n"
        f"<answer found=\"{ans.found}\">{ans.answer}</answer>\n"
        f"<cited_chunks>\n{_format_chunks(ans.citations, chunk_by_id)}\n</cited_chunks>\n"
        f"<gold_chunks>\n{_format_chunks(gold_ids, chunk_by_id)}\n</gold_chunks>"
    )
    r = llm.generate(prompt, model=JUDGE_MODEL, tag="rag-judge", config=JUDGE_CONFIG)
    return JudgeResult.model_validate_json(r.text), r


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate RAG vs long-context answers.")
    parser.add_argument("--mode", choices=["rag", "longctx"], default="rag")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    args = parser.parse_args()

    chunks, _ = index.load()
    chunk_by_id = {c["id"]: c for c in chunks}

    all_questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    questions = [q for q in all_questions if q["split"] == args.split]

    answer_fn = rag_answer.answer if args.mode == "rag" else longctx.answer_longctx

    rows: list[dict] = []
    for idx, item in enumerate(questions):
        if idx > 0:
            time.sleep(3)

        q = item["question"]
        gold = item["gold"]

        t0 = time.perf_counter()
        ans, hits, problems, r = answer_fn(q, age_days=TEST_AGE_DAYS)
        latency_s = time.perf_counter() - t0

        guarded = any(p.startswith("guarded:") for p in problems)
        valid_ids = {h["id"] for h in hits} if hits else set()
        bad_citations = len(set(ans.citations) - valid_ids)
        scope_ok = ans.found == item["answerable"]
        cites_gold = bool(set(ans.citations) & set(gold)) if item["answerable"] else False

        cost_usd = r.cost_usd if r is not None else 0.0
        prompt_tokens = r.prompt_tokens if r is not None else 0
        cached_tokens = r.cached_tokens if r is not None else 0

        judge_dict = None
        if item["answerable"] and not guarded:
            time.sleep(3)
            j_res, j_r = _judge_answer(q, ans, gold, chunk_by_id)
            judge_dict = {
                "critique": j_res.critique,
                "correct": j_res.correct,
                "supported": j_res.supported,
                "cost_usd": j_r.cost_usd,
            }

        rows.append({
            "id": item["id"],
            "question": q,
            "answerable": item["answerable"],
            "gold": gold,
            "guarded": guarded,
            "found": ans.found,
            "answer": ans.answer,
            "citations": ans.citations,
            "problems": problems,
            "scope_ok": scope_ok,
            "cites_gold": cites_gold,
            "bad_citations": bad_citations,
            "latency_s": latency_s,
            "cost_usd": cost_usd,
            "prompt_tokens": prompt_tokens,
            "cached_tokens": cached_tokens,
            "judge": judge_dict,
        })

    # Print per-question table
    header = (
        f"{'ID':<4} {'Guard':<5} {'Found':<5} {'Scope':<5} {'Gold':<5} "
        f"{'Bad':>3} {'Corr':<5} {'Supp':<5} {'Lat(s)':>6} {'Cost($)':>9}  Question"
    )
    print(header)
    print("-" * len(header))
    for row in rows:
        j = row["judge"]
        corr = str(j["correct"]) if j else "—"
        supp = str(j["supported"]) if j else "—"
        print(
            f"{row['id']:<4} "
            f"{'yes' if row['guarded'] else 'no':<5} "
            f"{str(row['found']):<5} "
            f"{str(row['scope_ok']):<5} "
            f"{str(row['cites_gold']) if row['answerable'] else '—':<5} "
            f"{row['bad_citations']:>3} "
            f"{corr:<5} "
            f"{supp:<5} "
            f"{row['latency_s']:>6.2f} "
            f"{row['cost_usd']:>9.6f}  "
            f"{row['question']}"
        )

    # Summary
    n_total = len(rows)
    scope_ok_count = sum(1 for r in rows if r["scope_ok"])
    ans_un_guarded = [r for r in rows if r["answerable"] and not r["guarded"]]
    cites_gold_count = sum(1 for r in ans_un_guarded if r["cites_gold"])
    judged = [r["judge"] for r in rows if r["judge"] is not None]
    corr_count = sum(1 for j in judged if j["correct"])
    supp_count = sum(1 for j in judged if j["supported"])
    p50_lat = statistics.median([r["latency_s"] for r in rows]) if rows else 0.0
    total_cost = sum(r["cost_usd"] for r in rows)
    per_q_cost = total_cost / n_total if n_total else 0.0
    total_prompt_tok = sum(r["prompt_tokens"] for r in rows)
    total_cached_tok = sum(r["cached_tokens"] for r in rows)
    cached_share = (total_cached_tok / total_prompt_tok) if total_prompt_tok else 0.0

    summary = {
        "scope_ok": f"{scope_ok_count}/{n_total}",
        "cites_gold": f"{cites_gold_count}/{len(ans_un_guarded)}",
        "judge_correct": f"{corr_count}/{len(judged)}",
        "judge_supported": f"{supp_count}/{len(judged)}",
        "p50_latency_s": p50_lat,
        "total_cost_usd": total_cost,
        "per_question_cost_usd": per_q_cost,
        "cached_token_share": cached_share,
    }

    print("\nSummary:")
    print(f"  scope_ok:          {summary['scope_ok']}")
    print(f"  cites_gold:        {summary['cites_gold']}")
    print(f"  judge_correct:     {summary['judge_correct']}")
    print(f"  judge_supported:   {summary['judge_supported']}")
    print(f"  p50_latency:       {p50_lat:.2f}s")
    print(f"  total_cost:        ${total_cost:.6f} (${per_q_cost:.6f}/question)")
    print(f"  cached_token_share:{cached_share:.1%}")

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RUNS_DIR / f"answers_{args.mode}_{args.split}_{stamp}.json"
    out_path.write_text(
        json.dumps(
            {"mode": args.mode, "split": args.split, "summary": summary, "rows": rows},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()

