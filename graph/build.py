"""LangGraph workflow connecting guard, router, extractor, and agent."""
import argparse
import datetime as dt
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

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
    return {
        "extraction": result,
        "extraction_cost": r.cost_usd,
        "note_used": state["text"],
        "clarify_rounds": 0,
    }


def clarify_node(state: AppState) -> dict:
    question = state["extraction"].clarification_needed
    answer = interrupt({"question": question})
    ans_str = answer.strip() if isinstance(answer, str) else ""
    if not ans_str or ans_str.lower() == "skip":
        return {"clarification_skipped": True}

    note = state["note_used"] + "\nClarification: " + ans_str
    result, r = extractor.extract(note, now=state.get("now"))
    return {
        "extraction": result,
        "extraction_cost": state.get("extraction_cost", 0.0) + r.cost_usd,
        "note_used": note,
        "clarify_rounds": state["clarify_rounds"] + 1,
    }


def needs_clarification(state: AppState) -> str:
    ext = state.get("extraction")
    if (
        ext is not None
        and ext.clarification_needed
        and state.get("clarify_rounds", 0) < 2
        and not state.get("clarification_skipped", False)
    ):
        return "clarify_node"
    return "respond_node"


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


CHECKPOINTER = InMemorySaver()


def build():
    g = StateGraph(AppState)
    g.add_node("guard_node", guard_node)
    g.add_node("route_node", route_node)
    g.add_node("log_node", log_node)
    g.add_node("clarify_node", clarify_node)
    g.add_node("question_node", question_node)
    g.add_node("respond_node", respond_node)

    g.add_edge(START, "guard_node")
    g.add_edge("guard_node", "route_node")
    g.add_conditional_edges("route_node", _branch, ["log_node", "question_node"])
    g.add_conditional_edges("log_node", needs_clarification, ["clarify_node", "respond_node"])
    g.add_conditional_edges("clarify_node", needs_clarification, ["clarify_node", "respond_node"])
    g.add_edge("question_node", "respond_node")
    g.add_edge("respond_node", END)
    return g.compile(checkpointer=CHECKPOINTER)


GRAPH = build()


def _format_output(out: dict, thread_id: str) -> dict:
    interrupts = out.get("__interrupt__") or []
    pending_question = None
    if interrupts:
        val = interrupts[0].value
        pending_question = val.get("question") if isinstance(val, dict) else val
    return {**out, "thread_id": thread_id, "pending_question": pending_question}


def run(
    text: str,
    now: dt.datetime | None = None,
    age_days: int | None = None,
    mode: str = "hybrid",
    thread_id: str | None = None,
) -> dict:
    """Invoke the compiled SwaddleShift LangGraph workflow."""
    tid = thread_id or uuid.uuid4().hex
    out = GRAPH.invoke(
        {
            "text": text,
            "now": now,
            "age_days": age_days,
            "mode": mode,
            "thread_id": tid,
        },
        config={"configurable": {"thread_id": tid}},
    )
    return _format_output(out, tid)


def resume(thread_id: str, answer: str) -> dict:
    """Resume an interrupted clarification thread with the caregiver's answer."""
    out = GRAPH.invoke(
        Command(resume=answer),
        config={"configurable": {"thread_id": thread_id}},
    )
    return _format_output(out, thread_id)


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

