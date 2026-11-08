from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm

GUIDE = "\n\n".join(p.read_text() for p in sorted(Path("data/guidelines").glob("*.md")))
prompt = GUIDE + "\n\nAnswer in one sentence: what is this text about"

for i in range(3):
    resp = llm.client().models.generate_content(model="gemini-flash-latest", contents=prompt)
    u = resp.usage_metadata
    print(i + 1, resp.model_version, "prompt =", u.prompt_token_count,
        "cached =", u.cached_content_token_count)
    time.sleep(3)