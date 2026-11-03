# SwaddleShift: agent instructions

## What this is 
A personal learning project: a newborn logg + caregiver copilot. Pyhton 3.12, managed with uv.

## Commands
- Run tests: `uv run pytest` (run after every change; fix failures before you finish)
- Run a script: `uv run python <file>.py`
- Add a dependency: ask me first, then `uv add <package>`

## Rules
- Never open, print, or commit `.env` or any API key.
- All Gemini calls go through `llm.py`. Don't call the SDK directly anywhere else.
- I write the core AI logic myself (llm.py, extraction, evals, retrieval). In those files, explain and suggest, but don't rewrite unless I ask.
- You may write UI, SQL, test scaffolding, and other boilerplate.
- Keep changes small; show the diff and the test result.

## Layout
- llm.py: the onlly Gemini wrapper (logs tokens, latency, cost)
- data/guidelines/: pediatric reference pages (used for RAG later)
- tests/: pytest tests
- PROGRESS.md, insights.md: my logs; don't edit unless I ask