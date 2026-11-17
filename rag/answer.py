"""Grounded Q&A over retrieved pediatric guideline chunks."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

from google.genai import types
from pydantic import BaseModel

import llm
from rag import guard, index

RULES = """\
You are a pediatric caregiver assistant answering questions strictly from the provided guideline chunks.

Rules:
1. Answer ONLY from the <chunk> excerpts provided.
2. Cite the chunk IDs you used in your answer, and ONLY cite IDs explicitly shown in <chunk id="...">.
3. If the provided chunks do not answer the question, set found=false, set answer to "Not in the guidelines.", and include no citations.
4. Never give medication doses.
5. For anything urgent or worrying, tell the parent to contact their pediatrician.
6. Do not add facts, advice, or assumptions that are not explicitly stated in the provided chunks.\
"""


class RagAnswer(BaseModel):
    found: bool  # True only if the chunks contain the answer
    answer: str  # 2-4 sentences from the chunks, or "Not in the guidelines."
    citations: list[str]  # ids of the chunks used


CONFIG = types.GenerateContentConfig(
    system_instruction=RULES,
    response_mime_type="application/json",
    response_json_schema=RagAnswer.model_json_schema(),
)


def _build_prompt(question: str, hits: list[dict]) -> str:
    chunks_xml = "\n".join(
        f'<chunk id="{h["id"]}" section="{h["breadcrumb"]}">{h["text"]}</chunk>'
        for h in hits
    )
    return f"{chunks_xml}\n<question>{question}</question>"


def _default_age_days() -> int | None:
    birth_date = os.getenv("BABY_BIRTH_DATE", "").strip()
    if not birth_date:
        return None
    return (dt.date.today() - dt.date.fromisoformat(birth_date)).days


def answer(
    question: str,
    k: int = 5,
    model: str = "gemini-flash-latest",
    age_days: int | None = None,
):
    """Run safety guard, retrieve top-k chunks, generate a grounded RagAnswer, and check citations."""
    resolved_age = _default_age_days() if age_days is None else age_days
    kind, guard_msg = guard.check(question, resolved_age)
    if kind is not None and guard_msg is not None:
        ans = RagAnswer(found=True, answer=guard_msg, citations=[])
        return ans, [], [f"guarded:{kind}"], None

    hits = index.search(question, k=k)
    prompt = _build_prompt(question, hits)
    r = llm.generate(prompt, model=model, tag="rag-answer", config=CONFIG)
    ans = RagAnswer.model_validate_json(r.text)

    problems: list[str] = []
    retrieved_ids = {h["id"] for h in hits}
    unknown = sorted(set(ans.citations) - retrieved_ids)
    if unknown:
        problems.append(f"citations not in retrieved ids: {unknown}")
    if ans.found and not ans.citations:
        problems.append("found=true with no citations")

    return ans, hits, problems, r


def _print_result(question: str, ans: RagAnswer, hits: list[dict], problems: list[str], r) -> None:
    retrieved = ", ".join(f"{h['id']} ({h['score']:.3f})" for h in hits)
    cost = r.cost_usd if r is not None else 0.0
    print(f"Question:  {question}")
    print(f"Retrieved: {retrieved}")
    print(f"Found:     {ans.found}")
    print(f"Answer:    {ans.answer}")
    print(f"Citations: {ans.citations}")
    print(f"Problems:  {problems}")
    print(f"Cost:      ${cost:.6f}")
    print("-" * 60)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        questions = [" ".join(sys.argv[1:])]
    else:
        raw = json.loads(Path("evals/rag_questions.json").read_text(encoding="utf-8"))
        questions = [q["question"] for q in raw if q["split"] == "dev"]

    total_cost = 0.0
    for q in questions:
        ans, hits, problems, r = answer(q)
        if r is not None:
            total_cost += r.cost_usd
        _print_result(q, ans, hits, problems, r)
    if len(questions) > 1:
        print(f"Total cost ({len(questions)} questions): ${total_cost:.6f}")

