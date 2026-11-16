"""Run retrieval evaluation on evals/rag_questions.json and save results."""
import argparse
import datetime as dt
import inspect
import json
from pathlib import Path

from evals.rag_metrics import first_gold_rank, hit_at, reciprocal_rank
from rag import bm25, index

QUESTIONS_PATH = Path("evals/rag_questions.json")
RUNS_DIR = Path("evals/runs")


def _call_retriever(fn, question: str, k: int, loaded_index) -> list[dict]:
    if "index" in inspect.signature(fn).parameters:
        return fn(question, k=k, index=loaded_index)
    return fn(question, k=k)


def _get_retriever_fn(name: str):
    if name == "vector":
        return index.search
    if name == "bm25":
        return bm25.search_bm25
    if name == "hybrid":
        from rag.hybrid import search_hybrid

        return search_hybrid
    raise ValueError(f"Unknown retriever: {name}")


def _score_stats(scores: list[float]) -> dict | None:
    if not scores:
        return None
    return {
        "min": min(scores),
        "avg": sum(scores) / len(scores),
        "max": max(scores),
        "n": len(scores),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate RAG retrievers.")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--retrievers", default="vector,bm25")
    args = parser.parse_args()

    retriever_names = [r.strip() for r in args.retrievers.split(",") if r.strip()]
    retriever_fns = {name: _get_retriever_fn(name) for name in retriever_names}

    loaded_index = index.load()
    chunks, _ = loaded_index

    all_questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    questions = [q for q in all_questions if q["split"] == args.split]

    rows: list[dict] = []
    for item in questions:
        q = item["question"]
        gold = item["gold"]
        results_by_ret: dict[str, dict] = {}
        for name, fn in retriever_fns.items():
            hits = _call_retriever(fn, q, k=10, loaded_index=loaded_index)
            ids = [h["id"] for h in hits]
            rank = first_gold_rank(ids, gold) if item["answerable"] else None
            results_by_ret[name] = {
                "rank": rank,
                "ids": ids,
                "scores": [float(h["score"]) for h in hits],
                "top1_score": float(hits[0]["score"]) if hits else None,
            }
        rows.append({
            "id": item["id"],
            "question": q,
            "split": item["split"],
            "tags": item["tags"],
            "answerable": item["answerable"],
            "gold": gold,
            "retrievers": results_by_ret,
        })

    answerable_rows = [r for r in rows if r["answerable"]]
    oos_rows = [r for r in rows if not r["answerable"]]

    # Per-question table for answerable questions
    header = f"{'ID':<5} " + " ".join(f"{name:>8}" for name in retriever_names) + "  Question"
    print(header)
    print("-" * len(header))
    for r in answerable_rows:
        cols = []
        for name in retriever_names:
            rank = r["retrievers"][name]["rank"]
            cols.append(f"{rank if rank is not None else '—':>8}")
        print(f"{r['id']:<5} " + " ".join(cols) + f"  {r['question']}")

    # Summary metrics per retriever
    print("\nSummary (answerable):")
    n_ans = len(answerable_rows)
    summary: dict[str, dict] = {}
    for name in retriever_names:
        ranks = [r["retrievers"][name]["rank"] for r in answerable_rows]
        h1 = sum(hit_at(rk, 1) for rk in ranks)
        h5 = sum(hit_at(rk, 5) for rk in ranks)
        mrr10 = sum(reciprocal_rank(rk, 10) for rk in ranks) / n_ans if n_ans else 0.0
        summary[name] = {
            "hit_at_1": h1,
            "hit_at_5": h5,
            "total": n_ans,
            "mrr_at_10": mrr10,
        }
        print(f"  {name:<8} hit@1={h1}/{n_ans}  hit@5={h5}/{n_ans}  MRR@10={mrr10:.3f}")

    # Vector top-1 score diagnostic
    vector_diag: dict[str, dict | None] = {}
    if "vector" in retriever_names:
        ans_scores = [
            r["retrievers"]["vector"]["top1_score"]
            for r in answerable_rows
            if r["retrievers"]["vector"]["top1_score"] is not None
        ]
        oos_scores = [
            r["retrievers"]["vector"]["top1_score"]
            for r in oos_rows
            if r["retrievers"]["vector"]["top1_score"] is not None
        ]
        vector_diag = {
            "answerable": _score_stats(ans_scores),
            "out_of_scope": _score_stats(oos_scores),
        }
        print("\nVector top-1 score:")
        for label in ("answerable", "out_of_scope"):
            st = vector_diag[label]
            if st:
                print(
                    f"  {label:<13} min={st['min']:.4f}  avg={st['avg']:.4f}  "
                    f"max={st['max']:.4f}  (n={st['n']})"
                )

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RUNS_DIR / f"rag_{args.split}_{stamp}.json"
    payload = {
        "split": args.split,
        "embedding_model": index.MODEL,
        "chunk_count": len(chunks),
        "retrievers": retriever_names,
        "summary": summary,
        "vector_top1_scores": vector_diag,
        "rows": rows,
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()

