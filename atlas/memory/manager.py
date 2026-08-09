import os
import uuid
from typing import Dict, Any, List, Optional

from atlas.models.ollama import OllamaModel
from atlas.memory.sqlite_mem import SqliteMemory
from atlas.memory.vector_mem import AtlasVectorMemory

class MemoryManager:
    """
    Unified entry point for managing all persistent memory systems of a book project.
    """
    def __init__(self, book_dir: str, model: OllamaModel):
        self.book_dir = book_dir
        self.model = model
        
        # Ensure book subdirectories exist
        os.makedirs(os.path.join(book_dir, "knowledge"), exist_ok=True)
        os.makedirs(os.path.join(book_dir, "chapters"), exist_ok=True)
        os.makedirs(os.path.join(book_dir, "summaries"), exist_ok=True)
        os.makedirs(os.path.join(book_dir, "vector_db"), exist_ok=True)
        os.makedirs(os.path.join(book_dir, "logs"), exist_ok=True)

        # Initialize SQLite database
        db_path = os.path.join(book_dir, "memory.sqlite")
        self.sqlite = SqliteMemory(db_path)

        # Initialize Vector database
        persist_dir = os.path.join(book_dir, "vector_db", "chroma")
        fallback_db_path = os.path.join(book_dir, "vector_db", "vector_fallback.sqlite")
        self.vector = AtlasVectorMemory(persist_directory=persist_dir, fallback_db_path=fallback_db_path)

    # SQLite direct mapping
    @property
    def db(self) -> SqliteMemory:
        return self.sqlite

    # Semantic Knowledge Ingestion and Retrieval
    def add_knowledge(self, text: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        """
        Embeds a block of reference text and saves it into vector DB.
        """
        id_ = str(uuid.uuid4())
        meta = metadata or {}
        meta["id"] = id_
        
        # Embed the text using Ollama
        embeddings = self.model.embed(text)
        if embeddings and len(embeddings) > 0:
            self.vector.add_memories(
                collection_name="knowledge",
                ids=[id_],
                texts=[text],
                metadatas=[meta],
                embeddings=[embeddings[0]]
            )
        return id_

    def query_knowledge(self, query_text: str, n_results: int = 3) -> List[Dict[str, Any]]:
        """
        Retrieves matching chunks from the reference knowledge base.
        """
        embeddings = self.model.embed(query_text)
        if not embeddings or len(embeddings) == 0:
            return []
        
        return self.vector.query_memories(
            collection_name="knowledge",
            query_embedding=embeddings[0],
            n_results=n_results
        )

    # Chapter memory tracking
    def add_chapter_summary_memory(self, chapter_id: str, title: str, summary: str) -> None:
        """
        Embeds a chapter summary and saves it for context query during writing.
        """
        meta = {
            "chapter_id": chapter_id,
            "title": title
        }
        
        embeddings = self.model.embed(summary)
        if embeddings and len(embeddings) > 0:
            self.vector.add_memories(
                collection_name="chapter_summaries",
                ids=[chapter_id],
                texts=[summary],
                metadatas=[meta],
                embeddings=[embeddings[0]]
            )

    def query_chapter_summaries(self, query_text: str, n_results: int = 2) -> List[Dict[str, Any]]:
        """
        Retrieves relevant chapter contexts. Useful for continuity checks.
        """
        embeddings = self.model.embed(query_text)
        if not embeddings or len(embeddings) == 0:
            return []
        
        return self.vector.query_memories(
            collection_name="chapter_summaries",
            query_embedding=embeddings[0],
            n_results=n_results
        )
