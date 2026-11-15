"""Build, save, load, and search the vector index for guideline chunks."""
import json
from pathlib import Path

import numpy as np
from google.genai import types

import llm
from rag.chunker import chunk_folder

MODEL = "gemini-embedding-2"
BATCH_SIZE = 20
OUTPUT_DIMENSIONALITY = 768

INDEX_DIR = Path(__file__).parent / "index"
CHUNKS_PATH = INDEX_DIR / "chunks.json"
EMBEDDINGS_PATH = INDEX_DIR / "embeddings.npy"


def _l2_normalize(vectors: np.ndarray) -> np.ndarray:
    """L2-normalize a 2D array of embedding vectors row-wise."""
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.where(norms == 0, 1.0, norms)


def _embed_contents(contents: list[types.Content]) -> np.ndarray:
    """Embed a list of Content objects in batches and return L2-normalized vectors."""
    config = types.EmbedContentConfig(output_dimensionality=OUTPUT_DIMENSIONALITY)
    vectors: list[list[float]] = []
    client = llm.client()
    for start in range(0, len(contents), BATCH_SIZE):
        batch = contents[start : start + BATCH_SIZE]
        resp = client.models.embed_content(
            model=MODEL,
            contents=batch,
            config=config,
        )
        for emb in resp.embeddings:
            vectors.append(emb.values)
    arr = np.asarray(vectors, dtype=np.float32)
    return _l2_normalize(arr)


def build(folder: str | Path = "data/guidelines") -> tuple[list[dict], np.ndarray]:
    """Chunk guidelines, embed with gemini-embedding-2, and save chunks + embeddings."""
    chunks = chunk_folder(folder)
    contents = [
        types.Content(
            parts=[
                types.Part.from_text(
                    text=f"title: {chunk['breadcrumb']} | text: {chunk['text']}"
                )
            ]
        )
        for chunk in chunks
    ]
    embeddings = _embed_contents(contents)
    assert len(embeddings) == len(chunks), (
        f"Embedding count ({len(embeddings)}) != chunk count ({len(chunks)})"
    )

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    CHUNKS_PATH.write_text(json.dumps(chunks, indent=2), encoding="utf-8")
    np.save(EMBEDDINGS_PATH, embeddings)
    return chunks, embeddings


def load() -> tuple[list[dict], np.ndarray]:
    """Load saved chunks and L2-normalized embeddings from disk."""
    chunks = json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))
    embeddings = np.load(EMBEDDINGS_PATH)
    return chunks, embeddings


def search(question: str, k: int = 5) -> list[dict]:
    """Embed a question and return top-k matching chunks by dot product with scores."""
    chunks, embeddings = load()
    query_content = types.Content(
        parts=[
            types.Part.from_text(
                text=f"task: question answering | query: {question}"
            )
        ]
    )
    query_vec = _embed_contents([query_content])[0]
    scores = embeddings @ query_vec
    top_indices = np.argsort(scores)[::-1][:k]
    return [{**chunks[int(i)], "score": float(scores[int(i)])} for i in top_indices]


if __name__ == "__main__":
    chunks, embeddings = build()
    print(f"Indexed {len(chunks)} chunks -> {embeddings.shape}")

