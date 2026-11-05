import time
from pathlib import Path
import llm

GUIDE = "\n\n".join(p.read_text() for p in sorted(Path("data/guidelines").glob("*.md")))
prompt = GUIDE + "\n\nAnswer in one sentence: what is this text about"

for i in range(3):
    r = llm.generate(prompt, tag="cache-check-stream")
    print(i + 1, "prompt =", r.prompt_tokens,
        "cached =", r.cached_tokens)
    time.sleep(3)