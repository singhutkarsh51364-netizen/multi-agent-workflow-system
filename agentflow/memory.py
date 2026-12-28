"""Long-term memory in Chroma: past work the team can learn from, and the user's documents."""

import hashlib
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlparse

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from agentflow.config import get_settings

CHUNK_SIZE = 1_000
BATCH_SIZE = 500
# Cosine distance: 0 is identical, 1 is unrelated. Documents get more slack, because an agent can
# ignore a weak match but can't use one it never saw.
MAX_DISTANCE = {"documents": 0.85, "memories": 0.75}


@dataclass
class Match:
    text: str
    source: str


class HashEmbedding(EmbeddingFunction[Documents]):
    """Counts words into a fixed-size vector. Needs no download, but misses synonyms."""

    size = 1024

    def __init__(self) -> None:
        pass

    def __call__(self, input: Documents) -> Embeddings:
        return [self._embed(text) for text in input]

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.size
        for word in re.findall(r"\w{3,}", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.size] += 1
        length = math.sqrt(sum(value * value for value in vector)) or 1
        return [value / length for value in vector]

    @staticmethod
    def name() -> str:
        return "agentflow-hash"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "HashEmbedding":
        return HashEmbedding()


@lru_cache
def _client():
    settings = get_settings()
    quiet = ChromaSettings(anonymized_telemetry=False)
    if settings.chroma_url:
        url = urlparse(settings.chroma_url)
        secure = url.scheme == "https"
        port = url.port or (443 if secure else 8000)
        return chromadb.HttpClient(host=url.hostname, port=port, ssl=secure, settings=quiet)
    return chromadb.PersistentClient(path=str(settings.data_dir / "chroma"), settings=quiet)


def _collection(name: str):
    kind = get_settings().embeddings
    # Vectors from different embeddings can't be compared, so each kind gets its own collection.
    return _client().get_or_create_collection(
        f"{name}-{kind}",
        embedding_function=HashEmbedding() if kind == "hash" else DefaultEmbeddingFunction(),
        configuration={"hnsw": {"space": "cosine"}},
    )


def remember(run_id: str, goal: str, answer: str, human_notes: list[str]) -> None:
    """Save a finished run so that later runs on a similar goal can use it."""
    text = f"Goal: {goal}\n"
    if human_notes:
        text += "What the human told us: " + " | ".join(human_notes) + "\n"
    text += f"Answer: {answer[:1500]}"
    # Search by goal and human notes. The answer would drown them out.
    _collection("memories").upsert(
        ids=[run_id],
        documents=[" ".join([goal, *human_notes])],
        metadatas=[{"memory": text}],
    )


def recall(goal: str, limit: int = 3) -> list[str]:
    return [metadata["memory"] for _, metadata in _search("memories", goal, limit)]


def add_document(name: str, pages: list[str], numbered: bool = False) -> None:
    """Store a document for searching. Adding the same name again replaces the old one."""
    chunks = [
        (chunk, {"source": name, "page": number if numbered else 0})
        for number, page in enumerate(pages, start=1)
        for chunk in split_text(page)
    ]
    collection = _collection("documents")
    collection.delete(where={"source": name})
    prefix = hashlib.sha256(name.encode()).hexdigest()[:16]
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start : start + BATCH_SIZE]
        collection.upsert(
            ids=[f"{prefix}-{start + index}" for index in range(len(batch))],
            documents=[text for text, _ in batch],
            metadatas=[metadata for _, metadata in batch],
        )


def search_documents(query: str, limit: int = 4) -> list[Match]:
    return [Match(text, _source(meta)) for text, meta in _search("documents", query, limit)]


def _source(metadata: dict) -> str:
    # Documents added before PDF support have no page at all.
    page = metadata.get("page")
    return f"{metadata['source']}, page {page}" if page else metadata["source"]


def list_documents() -> list[str]:
    stored = _collection("documents").get(include=["metadatas"])
    return sorted({metadata["source"] for metadata in stored["metadatas"]})


def split_text(text: str, size: int = CHUNK_SIZE) -> list[str]:
    """Split on blank lines where possible, so a paragraph usually stays in one piece."""
    chunks: list[str] = []
    current = ""
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if current and len(current) + len(paragraph) + 2 > size:
            chunks.append(current)
            current = ""
        while len(paragraph) > size:
            cut = paragraph.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            chunks.append(paragraph[:cut])
            paragraph = paragraph[cut:].strip()
        if paragraph:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def _search(name: str, query: str, limit: int) -> list[tuple[str, dict]]:
    found = _collection(name).query(query_texts=[query], n_results=limit)
    rows = zip(found["documents"][0], found["metadatas"][0], found["distances"][0], strict=True)
    return [(text, metadata) for text, metadata, distance in rows if distance <= MAX_DISTANCE[name]]
