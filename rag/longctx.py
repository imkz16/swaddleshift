"""Long-context (full-corpus) Q&A over all guideline chunks with implicit prefix caching."""
import llm
from rag import guard, index
from rag.answer import CONFIG, RagAnswer, _build_prompt, _default_age_days


def _corpus_text(chunks: list[dict]) -> str:
    return "\n".join(
        f'<chunk id="{c["id"]}" section="{c["breadcrumb"]}">{c["text"]}</chunk>'
        for c in chunks
    )


def corpus_tokens(model: str = "gemini-flash-latest") -> int:
    """Count tokens in the full guideline corpus using the Gemini count_tokens API."""
    chunks, _ = index.load()
    resp = llm.client().models.count_tokens(
        model=model,
        contents=_corpus_text(chunks),
    )
    return int(resp.total_tokens)


def answer_longctx(
    question: str,
    model: str = "gemini-flash-latest",
    age_days: int | None = None,
):
    """Run safety guard, send full corpus + question, and validate citations against corpus."""
    resolved_age = _default_age_days() if age_days is None else age_days
    kind, guard_msg = guard.check(question, resolved_age)
    if kind is not None and guard_msg is not None:
        ans = RagAnswer(found=True, answer=guard_msg, citations=[])
        return ans, [], [f"guarded:{kind}"], None

    chunks, _ = index.load()
    prompt = _build_prompt(question, chunks)
    r = llm.generate(prompt, model=model, tag="rag-longctx", config=CONFIG)
    ans = RagAnswer.model_validate_json(r.text)

    problems: list[str] = []
    corpus_ids = {c["id"] for c in chunks}
    unknown = sorted(set(ans.citations) - corpus_ids)
    if unknown:
        problems.append(f"citations not in corpus ids: {unknown}")
    if ans.found and not ans.citations:
        problems.append("found=true with no citations")

    return ans, chunks, problems, r

