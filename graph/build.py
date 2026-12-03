"""LangGraph workflow connecting guard, router, extractor, and agent."""
import argparse
import datetime as dt

from langgraph.graph import END, START, StateGraph

import extractor
from agent.loop import run_agent
from graph import router
from graph.state import AppState
from rag import guard


def guard_node(state: AppState) -> dict:
    kind, msg = guard.check(state["text"], state.get("age_days"))
    return {"guard_kind": kind, "guard_message": msg}


def route_node(state: AppState) -> dict:
    if state.get("guard_kind") is not None:
        return {"route": "question", "route_source": "guard"}
    r, src = router.route(state["text"], mode=state.get("mode", "hybrid"))
    return {"route": r, "route_source": src}


def log_node(state: AppState) -> dict:
    result, r = extractor.extract(state["text"], now=state.get("now"))
    return {"extraction": result, "extraction_cost": r.cost_usd}


def question_node(state: AppState) -> dict:
    res = run_agent(state["text"], age_days=state.get("age_days"), verbose=False)
    return {"answer": res["answer"], "agent_trace": res["trace"]}


def respond_node(state: AppState) -> dict:
    return {}


def _branch(state: AppState) -> list[str]:
    r = state.get("route", "question")
    if r == "log":
        return ["log_node"]
    if r == "both":
        return ["log_node", "question_node"]
    return ["question_node"]


def build():
    g = StateGraph(AppState)
    g.add_node("guard_node", guard_node)
    g.add_node("route_node", route_node)
    g.add_node("log_node", log_node)
    g.add_node("question_node", question_node)
    g.add_node("respond_node", respond_node)

    g.add_edge(START, "guard_node")
    g.add_edge("guard_node", "route_node")
    g.add_conditional_edges("route_node", _branch, ["log_node", "question_node"])
    g.add_edge("log_node", "respond_node")
    g.add_edge("question_node", "respond_node")
    g.add_edge("respond_node", END)
    return g.compile()


GRAPH = build()


def run(
    text: str,
    now: dt.datetime | None = None,
    age_days: int | None = None,
    mode: str = "hybrid",
) -> dict:
    """Invoke the compiled SwaddleShift LangGraph workflow."""
    return GRAPH.invoke({
        "text": text,
        "now": now,
        "age_days": age_days,
        "mode": mode,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run SwaddleShift LangGraph router.")
    parser.add_argument("text", nargs="?", help="Caregiver input text")
    parser.add_argument("--mode", choices=["rules", "llm", "hybrid"], default="hybrid")
    parser.add_argument("--age-days", type=int, default=None)
    parser.add_argument("--draw", action="store_true", help="Print Mermaid diagram and exit")
    args = parser.parse_args()

    if args.draw:
        print(GRAPH.get_graph().draw_mermaid())
    elif args.text:
        out = run(args.text, age_days=args.age_days, mode=args.mode)
        print(f"Route:  {out.get('route')} ({out.get('route_source')})")
        print(f"Guard:  {out.get('guard_kind')} | {out.get('guard_message')}")
        ext = out.get("extraction")
        print(f"Extract:{ext.model_dump_json() if ext is not None else None}")
        print(f"Answer: {out.get('answer')}")
        print(f"Trace:  {out.get('agent_trace')}")
    else:
        parser.print_help()

