"""Offline tests for rag.chunker."""
from rag.chunker import chunk_folder, chunk_markdown


def test_breadcrumbs_follow_headings():
    md = (
        "# Title\n"
        "Intro text.\n\n"
        "## Section A\n"
        "Body A.\n\n"
        "### Sub A1\n"
        "Body A1.\n\n"
        "## Section B\n"
        "Body B.\n\n"
        "# New Title\n"
        "Body New.\n"
    )
    chunks = chunk_markdown(md, "guide")
    assert [c["breadcrumb"] for c in chunks] == [
        "Title",
        "Title > Section A",
        "Title > Section A > Sub A1",
        "Title > Section B",
        "New Title",
    ]


def test_ids_and_source():
    md_with_source = (
        "source: https://example.com/page\n"
        "# Main\n"
        "First paragraph.\n\n"
        "## Next\n"
        "Second paragraph.\n"
    )
    chunks = chunk_markdown(md_with_source, "sleep")
    assert [c["id"] for c in chunks] == ["sleep-01", "sleep-02"]
    assert all(c["doc"] == "sleep" for c in chunks)
    assert all(c["source"] == "https://example.com/page" for c in chunks)

    md_no_source = "# Main\nJust text.\n"
    chunks_no_src = chunk_markdown(md_no_source, "plain")
    assert len(chunks_no_src) == 1
    assert chunks_no_src[0]["id"] == "plain-01"
    assert chunks_no_src[0]["source"] is None


def test_long_section_splits_at_paragraph_boundaries():
    p1 = " ".join(["alpha"] * 180)
    p2 = " ".join(["beta"] * 180)
    p3 = " ".join(["gamma"] * 50)
    md = f"# Doc\n## Long\n{p1}\n\n{p2}\n\n{p3}\n"

    chunks = chunk_markdown(md, "longdoc")
    assert len(chunks) == 2
    assert chunks[0]["id"] == "longdoc-01"
    assert chunks[1]["id"] == "longdoc-02"
    assert chunks[0]["breadcrumb"] == "Doc > Long"
    assert chunks[1]["breadcrumb"] == "Doc > Long"
    assert chunks[0]["text"] == p1
    assert chunks[1]["text"] == f"{p2}\n\n{p3}"


def test_chunk_folder_guidelines():
    chunks = chunk_folder("data/guidelines")
    assert len(chunks) > 5
    docs = {c["doc"] for c in chunks}
    assert docs == {"crying", "diapers", "feeding", "skin_care", "sleep"}
    for c in chunks:
        assert set(c.keys()) == {"id", "doc", "breadcrumb", "text", "source"}
        assert c["source"].startswith("https://www.healthychildren.org/")

