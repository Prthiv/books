import json
import logging
import math
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger("atlas.memory.vector_mem")

# Try importing chromadb, catch ImportError if missing
try:
    import chromadb
    from chromadb.config import Settings
    CHROMA_AVAILABLE = True
except ImportError:
    CHROMA_AVAILABLE = False
    chromadb = None  # type: ignore

class FallbackVectorDB:
    """
    A pure-Python vector database backed by SQLite.
    Stores texts, metadata, and embeddings, and calculates cosine similarity.
    """
    def __init__(self, db_path: str):
        self.db_path = db_path
        import sqlite3
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def close(self) -> None:
        if hasattr(self, "conn") and self.conn:
            self.conn.close()

    def _init_db(self) -> None:
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS vector_store (
                collection TEXT,
                id TEXT,
                text TEXT,
                metadata TEXT,
                embedding TEXT,
                PRIMARY KEY (collection, id)
            )
        """)
        self.conn.commit()

    def add(self, collection: str, ids: List[str], texts: List[str], metadatas: List[Dict[str, Any]], embeddings: List[List[float]]) -> None:
        for idx, id_ in enumerate(ids):
            meta_json = json.dumps(metadatas[idx])
            embed_json = json.dumps(embeddings[idx])
            self.conn.execute(
                """INSERT OR REPLACE INTO vector_store (collection, id, text, metadata, embedding)
                   VALUES (?, ?, ?, ?, ?)""",
                (collection, id_, texts[idx], meta_json, embed_json)
            )
        self.conn.commit()

    def _cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        if not vec1 or not vec2 or len(vec1) != len(vec2):
            return 0.0
        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        norm_a = math.sqrt(sum(a * a for a in vec1))
        norm_b = math.sqrt(sum(b * b for b in vec2))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return dot_product / (norm_a * norm_b)

    def query(self, collection: str, query_embedding: List[float], n_results: int = 5) -> List[Dict[str, Any]]:
        cursor = self.conn.execute(
            "SELECT id, text, metadata, embedding FROM vector_store WHERE collection = ?",
            (collection,)
        )
        rows = cursor.fetchall()
        
        scored_results = []
        for row in rows:
            try:
                emb = json.loads(row["embedding"])
                score = self._cosine_similarity(query_embedding, emb)
                scored_results.append({
                    "id": row["id"],
                    "text": row["text"],
                    "metadata": json.loads(row["metadata"]),
                    "distance": 1.0 - score  # Distance is 1 - similarity
                })
            except Exception as e:
                logger.error(f"Error computing similarity for row {row['id']}: {e}")
                continue

        # Sort by distance ascending (closer matches first)
        scored_results.sort(key=lambda x: x["distance"])
        return scored_results[:n_results]


class AtlasVectorMemory:
    """
    High-level vector memory manager that uses ChromaDB if available,
    falling back to FallbackVectorDB otherwise.
    """
    def __init__(self, persist_directory: str, fallback_db_path: str):
        self.persist_directory = persist_directory
        self.fallback_db_path = fallback_db_path
        self.use_fallback = not CHROMA_AVAILABLE
        self.chroma_client = None
        
        if not self.use_fallback:
            try:
                self.chroma_client = chromadb.PersistentClient(path=persist_directory)
                logger.info("ChromaDB vector store initialized successfully.")
            except Exception as e:
                logger.warning(f"Failed to initialize ChromaDB ({e}). Falling back to SQLite vector database.")
                self.use_fallback = True

        if self.use_fallback:
            self.fallback_db = FallbackVectorDB(fallback_db_path)
            logger.info("SQLite-based fallback vector store initialized.")

    def add_memories(
        self,
        collection_name: str,
        ids: List[str],
        texts: List[str],
        metadatas: List[Dict[str, Any]],
        embeddings: List[List[float]]
    ) -> None:
        if self.use_fallback:
            self.fallback_db.add(collection_name, ids, texts, metadatas, embeddings)
        else:
            try:
                collection = self.chroma_client.get_or_create_collection(name=collection_name)
                # ChromaDB requires embeddings to be float lists
                collection.add(
                    ids=ids,
                    documents=texts,
                    metadatas=metadatas,
                    embeddings=embeddings
                )
            except Exception as e:
                logger.error(f"ChromaDB write error ({e}). Attempting SQLite fallback.")
                if not hasattr(self, 'fallback_db'):
                    self.fallback_db = FallbackVectorDB(self.fallback_db_path)
                self.fallback_db.add(collection_name, ids, texts, metadatas, embeddings)

    def query_memories(
        self,
        collection_name: str,
        query_embedding: List[float],
        n_results: int = 5
    ) -> List[Dict[str, Any]]:
        if self.use_fallback:
            return self.fallback_db.query(collection_name, query_embedding, n_results)
        else:
            try:
                collection = self.chroma_client.get_or_create_collection(name=collection_name)
                results = collection.query(
                    query_embeddings=[query_embedding],
                    n_results=n_results
                )
                
                # Format to uniform dict list:
                # results is dict of list of lists: {ids: [[id1...]], documents: [[doc1...]], metadatas: [[m1...]], distances: [[d1...]]}
                formatted = []
                if results and "ids" in results and results["ids"]:
                    ids = results["ids"][0]
                    docs = results["documents"][0] if results.get("documents") else [""] * len(ids)
                    metas = results["metadatas"][0] if results.get("metadatas") else [{}] * len(ids)
                    dists = results["distances"][0] if results.get("distances") else [0.0] * len(ids)
                    
                    for idx in range(len(ids)):
                        formatted.append({
                            "id": ids[idx],
                            "text": docs[idx],
                            "metadata": metas[idx],
                            "distance": dists[idx]
                        })
                return formatted
            except Exception as e:
                logger.error(f"ChromaDB query error ({e}). Attempting SQLite fallback query.")
                if not hasattr(self, 'fallback_db'):
                    self.fallback_db = FallbackVectorDB(self.fallback_db_path)
                return self.fallback_db.query(collection_name, query_embedding, n_results)
