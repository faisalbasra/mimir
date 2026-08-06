import logging
from typing import Optional

import chromadb

logger = logging.getLogger("mimir.vector")

COLLECTION_NAME = "mimir_notes"


def _slug_model_name(model_name: str) -> str:
    # Keep collection names stable and filesystem-safe across provider/model switches.
    slug = model_name.lower().replace("/", "__").replace(":", "__").replace("-", "_")
    return "".join(ch for ch in slug if ch.isalnum() or ch == "_")


class VectorStore:
    def __init__(self, persist_path: str, embedding_model: str):
        self.client = chromadb.PersistentClient(path=persist_path)
        self.collection_name = f"{COLLECTION_NAME}__{_slug_model_name(embedding_model)}"
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info(
            "Vector store initialized: collection=%s docs=%s",
            self.collection_name,
            self.collection.count(),
        )

    def add_chunks(
        self,
        ids: list[str],
        documents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict],
    ) -> None:
        self.collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )

    def search(
        self,
        query_embedding: list[float],
        n_results: int = 20,
        where: Optional[dict] = None,
    ) -> dict:
        kwargs = {
            "query_embeddings": [query_embedding],
            "n_results": min(n_results, self.collection.count() or 1),
        }
        if where:
            kwargs["where"] = where
        if kwargs["n_results"] < 1:
            return {"ids": [[]], "distances": [[]], "metadatas": [[]], "documents": [[]]}
        return self.collection.query(**kwargs)

    def delete_note(self, note_id: str) -> None:
        results = self.collection.get(where={"note_id": note_id})
        if results["ids"]:
            self.collection.delete(ids=results["ids"])
            logger.info(f"Deleted {len(results['ids'])} chunks for note {note_id}")

    def get_note_chunks(self, note_id: str) -> dict:
        return self.collection.get(where={"note_id": note_id}, include=["documents", "metadatas", "embeddings"])

    def count(self) -> int:
        return self.collection.count()
