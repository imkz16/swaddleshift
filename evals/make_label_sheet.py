"""Generate evals/rag_label_sheet.md by pooling vector and BM25 candidates."""
import inspect
import json
from pathlib import Path

from rag import bm25, index

QUESTIONS_PATH = Path("evals/rag_questions.json")
OUT_PATH = Path("evals/rag_label_sheet.md")


def _vector_search(question: str, k: int, loaded_index) -> list[dict]:
    if "index" in inspect.signature(index.search).parameters:
        return index.search(question, k=k, index=loaded_index)
    return index.search(question, k=k)


def main() -> None:
    loaded_index = index.load()
    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    answerable = [q for q in questions if q.get("answerable") is True]

    lines: list[str] = ["# RAG Gold Label Sheet", ""]
    for item in answerable:
        q = item["question"]
        vec_hits = _vector_search(q, k=10, loaded_index=loaded_index)
        bm25_hits = bm25.search_bm25(q, k=10)

        pooled: dict[str, dict] = {}
        ranks: dict[str, list[str]] = {}

        for r, hit in enumerate(vec_hits, start=1):
            cid = hit["id"]
            pooled.setdefault(cid, hit)
            ranks.setdefault(cid, []).append(f"vector #{r}")

        for r, hit in enumerate(bm25_hits, start=1):
            cid = hit["id"]
            pooled.setdefault(cid, hit)
            ranks.setdefault(cid, []).append(f"bm25 #{r}")

        lines.append(f"## {item['id']} ({item['split']}): {q}")
        lines.append("")
        for cid, hit in pooled.items():
            found_by = ", ".join(ranks[cid])
            snippet = hit["text"][:300].replace("\n", " ")
            lines.append(f"- **{cid}** | `{hit['breadcrumb']}` | {found_by}")
            lines.append(f"  > {snippet}")
        lines.append("")

    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(answerable)} questions to {OUT_PATH}")


if __name__ == "__main__":
    main()

