"""Validate gold chunk IDs in evals/rag_questions.json against rag/index/chunks.json."""
import json
import sys
from pathlib import Path

QUESTIONS_PATH = Path("evals/rag_questions.json")
CHUNKS_PATH = Path("rag/index/chunks.json")


def validate(
    questions_path: Path = QUESTIONS_PATH,
    chunks_path: Path = CHUNKS_PATH,
) -> list[str]:
    questions = json.loads(questions_path.read_text(encoding="utf-8"))
    chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
    valid_ids = {c["id"] for c in chunks}

    problems: list[str] = []
    for item in questions:
        qid = item.get("id", "<missing-id>")
        if "gold" not in item or not isinstance(item["gold"], list):
            problems.append(f"{qid}: missing or non-list 'gold' field")
            continue

        gold = item["gold"]
        if item.get("answerable"):
            if not gold:
                problems.append(f"{qid}: answerable question has empty gold list")
        else:
            if gold:
                problems.append(f"{qid}: out-of-scope question must have gold=[], got {gold}")

        for cid in gold:
            if cid not in valid_ids:
                problems.append(f"{qid}: unknown chunk id '{cid}' not in chunks.json")

    return problems


def main() -> int:
    problems = validate()
    if problems:
        for p in problems:
            print(p)
        return 1
    print("OK: all RAG gold labels are valid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

