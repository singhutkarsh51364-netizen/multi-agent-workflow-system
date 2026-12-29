"""Long-term memory in Chroma: past work the team can learn from, and the user's documents."""

import hashlib
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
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


@dataclass
class Document:
    name: str
    pages: int  # 0 for files that have no pages
    added_by: str
    added_at: str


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


def remember(
    run_id: str, goal: str, answer: str, human_notes: list[str], workspace_id: str = ""
) -> None:
    """Save a finished run so that later runs on a similar goal can use it."""
    text = f"Goal: {goal}\n"
    if human_notes:
        text += "What the human told us: " + " | ".join(human_notes) + "\n"
    text += f"Answer: {answer[:1500]}"
    # Search by goal and human notes. The answer would drown them out.
    _collection("memories").upsert(
        ids=[run_id],
        documents=[" ".join([goal, *human_notes])],
        metadatas=[{"memory": text, "workspace": workspace_id}],
    )


def recall(goal: str, workspace_id: str = "", limit: int = 3) -> list[str]:
    found = _search("memories", goal, workspace_id, limit)
    return [metadata["memory"] for _, metadata in found]


def add_document(
    name: str,
    pages: list[str],
    workspace_id: str = "",
    added_by: str = "",
    numbered: bool = False,
) -> None:
    """Store a document for searching. Adding the same name again replaces the old one."""
    shared = {
        "source": name,
        "workspace": workspace_id,
        "pages": len(pages) if numbered else 0,
        "added_by": added_by,
        "added_at": datetime.now(UTC).isoformat(),
    }
    chunks = [
        (chunk, {**shared, "page": number if numbered else 0})
        for number, page in enumerate(pages, start=1)
        for chunk in split_text(page)
    ]
    delete_document(name, workspace_id)
    prefix = hashlib.sha256(f"{workspace_id}/{name}".encode()).hexdigest()[:16]
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start : start + BATCH_SIZE]
        _collection("documents").upsert(
            ids=[f"{prefix}-{start + index}" for index in range(len(batch))],
            documents=[text for text, _ in batch],
            metadatas=[metadata for _, metadata in batch],
        )


def delete_document(name: str, workspace_id: str = "") -> None:
    where = {"source": name}
    if workspace_id:
        where = {"$and": [where, {"workspace": workspace_id}]}
    _collection("documents").delete(where=where)


def delete_workspace(workspace_id: str) -> None:
    for name in ("documents", "memories"):
        _collection(name).delete(where={"workspace": workspace_id})


def search_documents(query: str, workspace_id: str = "", limit: int = 4) -> list[Match]:
    found = _search("documents", query, workspace_id, limit)
    return [Match(text, _source(metadata)) for text, metadata in found]


def list_documents(workspace_id: str = "") -> list[Document]:
    stored = _collection("documents").get(where=_only(workspace_id), include=["metadatas"])
    found = {
        metadata["source"]: Document(
            name=metadata["source"],
            pages=metadata.get("pages", 0),
            added_by=metadata.get("added_by", ""),
            added_at=metadata.get("added_at", ""),
        )
        for metadata in stored["metadatas"]
    }
    return [found[name] for name in sorted(found)]


def move_unowned(workspace_id: str) -> None:
    """Give everything stored before there were accounts to one workspace."""
    for name in ("documents", "memories"):
        collection = _collection(name)
        stored = collection.get(include=["metadatas"])
        rows = zip(stored["ids"], stored["metadatas"], strict=True)
        unowned = [(id_, metadata) for id_, metadata in rows if not metadata.get("workspace")]
        for start in range(0, len(unowned), BATCH_SIZE):
            batch = unowned[start : start + BATCH_SIZE]
            collection.update(
                ids=[id_ for id_, _ in batch],
                metadatas=[{**metadata, "workspace": workspace_id} for _, metadata in batch],
            )


def _only(workspace_id: str) -> dict | None:
    # No workspace means there are no accounts yet, so everything belongs to the one user.
    return {"workspace": workspace_id} if workspace_id else None


def _source(metadata: dict) -> str:
    # Documents added before PDF support have no page at all.
    page = metadata.get("page")
    return f"{metadata['source']}, page {page}" if page else metadata["source"]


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


def _search(name: str, query: str, workspace_id: str, limit: int) -> list[tuple[str, dict]]:
    found = _collection(name).query(query_texts=[query], n_results=limit, where=_only(workspace_id))
    rows = zip(found["documents"][0], found["metadatas"][0], found["distances"][0], strict=True)
    return [(text, metadata) for text, metadata, distance in rows if distance <= MAX_DISTANCE[name]]
