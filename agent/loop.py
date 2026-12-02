"""Tool-calling agent loop for SwaddleShift."""
import time

from google.genai import types

import llm
from agent.tools import TOOLS
from rag import guard

MAX_STEPS = 6
DEFAULT_MODEL = "gemini-flash-latest"

SYSTEM = """\
You are SwaddleShift, a helpful newborn-caregiver copilot.
Use the provided read-only tools to look up recent feeding, sleep, diaper, and pumping logs, and use search_guidelines for pediatric guidance.
Rules:
1. Never invent log entries, numbers, or medical facts not returned by a tool.
2. When answering pediatric questions, rely on search_guidelines and include its cited chunk IDs.
3. For anything urgent or worrying, advise the caregiver to contact their pediatrician.
4. Keep answers concise, clear, and practical.\
"""


def _run_tool(name: str, args: dict) -> dict | list:
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"Unknown tool: {name}"}
    try:
        return fn(**args)
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def run_agent(
    question: str,
    age_days: int | None = None,
    verbose: bool = True,
    model: str = DEFAULT_MODEL,
) -> dict:
    """Run the SwaddleShift tool-calling loop with safety guard and up to MAX_STEPS."""
    kind, guard_msg = guard.check(question, age_days)
    if kind is not None and guard_msg is not None:
        return {
            "answer": guard_msg,
            "trace": [f"guarded:{kind}"],
            "steps": 0,
            "guarded": True,
            "tokens": {"prompt": 0, "cached": 0, "output": 0, "thinking": 0},
        }

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM,
        tools=list(TOOLS.values()),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    history: list[types.Content] = [
        types.Content(role="user", parts=[types.Part.from_text(text=question)])
    ]
    trace: list[str] = []
    tokens = {"prompt": 0, "cached": 0, "output": 0, "thinking": 0}
    client = llm.client()

    for step in range(1, MAX_STEPS + 1):
        t0 = time.perf_counter()
        resp = client.models.generate_content(model=model, contents=history, config=config)
        elapsed = time.perf_counter() - t0

        usage = resp.usage_metadata
        if usage is not None:
            pt = usage.prompt_token_count or 0
            ct = usage.cached_content_token_count or 0
            ot = usage.candidates_token_count or 0
            tt = usage.thoughts_token_count or 0
            tokens["prompt"] += pt
            tokens["cached"] += ct
            tokens["output"] += ot
            tokens["thinking"] += tt
            llm.log_call(
                llm.LLMResult(
                    text=resp.text or "",
                    model=model,
                    prompt_tokens=pt,
                    cached_tokens=ct,
                    output_tokens=ot,
                    thinking_tokens=tt,
                    ttft_s=round(elapsed, 3),
                    total_s=round(elapsed, 3),
                    cost_usd=llm.cost_usd(model, pt, ct, ot, tt),
                ),
                tag="agent-loop",
            )

        calls = resp.function_calls or []
        if not calls:
            return {
                "answer": resp.text or "",
                "trace": trace,
                "steps": step,
                "guarded": False,
                "tokens": tokens,
            }

        history.append(resp.candidates[0].content)

        response_parts: list[types.Part] = []
        for call in calls:
            args = dict(call.args or {})
            out = _run_tool(call.name, args)
            line = f"step {step}: {call.name}({args}) -> {str(out)[:120]}"
            trace.append(line)
            if verbose:
                print(line)
            payload = out if isinstance(out, dict) else {"result": out}
            response_parts.append(
                types.Part.from_function_response(name=call.name, response=payload)
            )

        history.append(types.Content(role="user", parts=response_parts))

    return {
        "answer": "Stopped: too many steps.",
        "trace": trace,
        "steps": MAX_STEPS,
        "guarded": False,
        "tokens": tokens,
    }

