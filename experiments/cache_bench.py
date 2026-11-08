"""Day 2: does prompt order decide whether the cache hits?"""
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm

MODEL = "gemini-flash-latest"

GUIDE_FILES = sorted([*Path("data/guidelines").glob("*.md"),
    *Path("data/guidelines").glob("*.txt")])

GUIDE = "\n\n".join(p.read_text() for p in GUIDE_FILES)

QUESTIONS = [
    "How many wet diapers a day are normal in week 2?",
    "How long should a 4-week-old sleep at a stretch?",
    "When should I call the doctor about a fever?",
    "How much should a 1-month-old eat per feeding?",
    "What are safe sleep basics for a newborn?",
]

INSTRUCTION = "Answer using only the guidelines above, in 2 sentences."

def run(variant):
    print(f"\n== {variant} ==")
    for i, q in enumerate(QUESTIONS, 1):
        body = f"{GUIDE}\n\n{INSTRUCTION}\nQuestion: {q}"

        if variant == "A static-first":
            prompt = body
        else:
            prompt = f"Request time: {time.time()}\n\n{body}"

        r = llm.generate(prompt, model=MODEL, tag=f"cache-{variant}")

        print(f"{i}: prompt={r.prompt_tokens} cached={r.cached_tokens} "
            f"ttft={r.ttft_s:.2f}s cost_usd={r.cost_usd:.6f}")
        time.sleep(3)

if __name__ == "__main__":
    n = llm.client().models.count_tokens(model=MODEL, contents=GUIDE).total_tokens
    print(f"Guideline tokens: {n} (need at least 4,096 for caching)")

    run("A static-first")
    run("B timestamp-first")