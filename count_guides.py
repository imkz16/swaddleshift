from pathlib import Path
import llm

text = "\n\n".join(p.read_text() for p in
    sorted(Path("data/guidelines").glob("*.md")))
n = llm.client().models.count_tokens(model="gemini-flash-latest", contents=text).total_tokens
print(f"{n} tokens (need >= 4,096; aim for 8,000-10,000")