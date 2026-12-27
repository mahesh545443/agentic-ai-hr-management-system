"""Build the search index: embed every chunk and store it in ChromaDB.

    python -m rag.ingest

The index remembers a fingerprint of the policy files, so it is rebuilt only when they change.
"""

import hashlib

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

from common.settings import get_settings
from rag.documents import chunk, load_policies

COLLECTION = "policies"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"


def embedder() -> ONNXMiniLM_L6_V2:
    """A small model that runs on the CPU. Policy text never leaves this machine."""
    return ONNXMiniLM_L6_V2(preferred_providers=["CPUExecutionProvider"])


def client() -> chromadb.ClientAPI:
    return chromadb.PersistentClient(
        path=str(get_settings().chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )


def fingerprint() -> str:
    digest = hashlib.sha256(EMBEDDING_MODEL.encode())
    for path in sorted(get_settings().policies_dir.glob("*.md")):
        digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()


def build_index(force: bool = False) -> chromadb.Collection:
    db, current = client(), fingerprint()
    if COLLECTION in [c.name for c in db.list_collections()]:
        existing = db.get_collection(COLLECTION, embedding_function=embedder())
        if not force and (existing.metadata or {}).get("fingerprint") == current:
            return existing
        db.delete_collection(COLLECTION)

    ids, texts, metadata = [], [], []
    for policy in load_policies():
        for section in policy.sections:
            for part, text in enumerate(chunk(section)):
                ids.append(f"{section.source_id}#{part}")
                # The titles are embedded with the text, so "carry-forward" finds the clause
                # even where its body uses other words.
                texts.append(f"{section.doc_title}. {section.section_title}.\n{text}")
                metadata.append({**section.model_dump(exclude={"text"}), "body": text})

    collection = db.create_collection(
        COLLECTION,
        embedding_function=embedder(),
        metadata={"hnsw:space": "cosine", "building": True},
    )
    collection.add(ids=ids, documents=texts, metadatas=metadata)
    # Written last: an index that was interrupted half-way has no fingerprint and is rebuilt.
    collection.modify(metadata={"fingerprint": current})
    return collection


if __name__ == "__main__":
    print(f"Indexed {build_index(force=True).count()} chunks from {len(load_policies())} policies.")
