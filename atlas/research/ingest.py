import os
import re
from typing import List, Dict, Any

from atlas.memory.manager import MemoryManager

class ResearchIngester:
    """
    Ingests source materials, splits them into logical chunks,
    and loads them into vector and SQLite database memory.
    """
    def __init__(self, memory_manager: MemoryManager):
        self.mem = memory_manager

    def chunk_text(self, text: str, max_chunk_size: int = 1500, overlap: int = 200) -> List[str]:
        """
        Splits raw text into paragraphs, merging them up to max_chunk_size characters,
        with character-level overlap between consecutive chunks for retrieval continuity.
        """
        paragraphs = re.split(r"\n\s*\n", text)
        chunks: List[str] = []
        current_chunk: List[str] = []
        current_len = 0

        for para in paragraphs:
            para = para.strip()
            if not para:
                continue

            para_len = len(para)
            if current_len + para_len > max_chunk_size and current_chunk:
                chunks.append("\n\n".join(current_chunk))
                # Carry overlapping tail into the next chunk
                if overlap > 0:
                    tail = chunks[-1][-overlap:]
                    current_chunk = [tail, para]
                    current_len = len(tail) + para_len + 2
                else:
                    current_chunk = [para]
                    current_len = para_len
            else:
                current_chunk.append(para)
                current_len += para_len + 2

        if current_chunk:
            chunks.append("\n\n".join(current_chunk))

        return chunks

    def ingest_file(self, file_path: str) -> int:
        """
        Reads, chunks, and stores a document in vector memory.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Source file not found: {file_path}")

        filename = os.path.basename(file_path)
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()

        chunks = self.chunk_text(text)
        chunks_added = 0
        
        for idx, chunk in enumerate(chunks):
            metadata = {
                "source": filename,
                "chunk_index": idx,
                "total_chunks": len(chunks)
            }
            # Embed and save
            self.mem.add_knowledge(chunk, metadata)
            chunks_added += 1

        return chunks_added

    def ingest_directory(self, dir_path: str) -> int:
        """
        Walks a directory and ingests all text/markdown source files.
        """
        if not os.path.isdir(dir_path):
            raise NotADirectoryError(f"Path is not a directory: {dir_path}")

        total_chunks = 0
        for root, _, files in os.walk(dir_path):
            for file in files:
                if file.endswith((".txt", ".md", ".markdown")):
                    full_path = os.path.join(root, file)
                    try:
                        total_chunks += self.ingest_file(full_path)
                    except Exception as e:
                        print(f"Error ingesting {full_path}: {e}")
                        continue
        return total_chunks
