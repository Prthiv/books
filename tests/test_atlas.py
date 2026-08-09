import os
import tempfile
import sqlite3
import pytest
from unittest.mock import MagicMock, patch

from atlas.models.ollama import OllamaModel
from atlas.memory.sqlite_mem import SqliteMemory
from atlas.memory.vector_mem import FallbackVectorDB, AtlasVectorMemory
from atlas.research.ingest import ResearchIngester
from atlas.prompts.loader import PromptLoader
from atlas.quality.scorer import QualityScorer
from atlas.exporters.epub import EpubExporter
from atlas.exporters.markdown import MarkdownExporter
from atlas.memory.manager import MemoryManager

# 1. Model Mocks & Core Connection Tests
def test_ollama_model_initialization():
    model = OllamaModel(model_name="qwen2.5:latest", base_url="http://localhost:11434")
    assert model.model_name == "qwen2.5:latest"
    assert model.base_url == "http://localhost:11434"

@patch("httpx.Client.post")
def test_ollama_model_generate(mock_post):
    # Mock return value of Ollama response
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"response": "This is a drafted section content."}
    mock_resp.raise_for_status = MagicMock()
    mock_post.return_value = mock_resp

    model = OllamaModel(model_name="qwen2.5:latest", prefer_streaming=False)
    result = model.generate(prompt="Write a section on hydration", system_prompt="Author")

    assert result == "This is a drafted section content."
    mock_post.assert_called_once()

# 2. SQLite Memory CRUD Tests
def test_sqlite_memory():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_mem.sqlite")
        db = SqliteMemory(db_path)
        
        # Test Metadata
        db.set_metadata("book_title", "Running Healthy")
        assert db.get_metadata("book_title") == "Running Healthy"
        
        # Test Chapters & Sections
        db.save_chapter("ch1", "Introduction to Running", 1, "Ch1 Summary")
        ch = db.get_chapter("ch1")
        assert ch["title"] == "Introduction to Running"
        assert ch["sequence_order"] == 1
        
        db.save_section("sec1", "ch1", "Warmup Routines", 1, "Warmup text", "Warmup summary", "pending")
        sec = db.get_section("sec1")
        assert sec["title"] == "Warmup Routines"
        assert sec["content"] == "Warmup text"
        
        # Test Glossary
        db.save_glossary_term("VO2 Max", "Maximum oxygen uptake", "Exercise physiology")
        glossary = db.get_glossary()
        assert len(glossary) == 1
        assert glossary[0]["term"] == "VO2 Max"
        
        # Release DB lock
        del db
        import gc
        gc.collect()

# 3. Vector Fallback DB Verification
def test_fallback_vector_db():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_vector.sqlite")
        vector_db = FallbackVectorDB(db_path)
        
        ids = ["doc1", "doc2"]
        texts = ["Hydration is crucial for endurance running.", "Sleep supports muscle hypertrophy."]
        metas = [{"topic": "hydration"}, {"topic": "sleep"}]
        # Two dummy 3D vectors
        embeddings = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
        
        vector_db.add("knowledge", ids, texts, metas, embeddings)
        
        # Querying with a vector close to doc1
        query_emb = [0.9, 0.1, 0.0]
        results = vector_db.query("knowledge", query_emb, n_results=1)
        
        assert len(results) == 1
        assert results[0]["id"] == "doc1"
        assert results[0]["text"] == "Hydration is crucial for endurance running."
        # Verify distance is computed (closer to 0.0 means closer match)
        assert results[0]["distance"] < 0.5
        
        # Release DB lock
        vector_db.close()

# 4. Text Chunking Verification
def test_text_chunking():
    # Large test string
    text = "Paragraph 1 is here.\n\nParagraph 2 is here. It is longer than paragraph 1.\n\nParagraph 3 is here."
    # Initialize ingester with a mock MemoryManager
    mock_mem = MagicMock()
    ingester = ResearchIngester(mock_mem)
    
    chunks = ingester.chunk_text(text, max_chunk_size=60)
    # Paragraph 1 (21 chars) + Paragraph 2 (51 chars) > 60 chars. So should split.
    assert len(chunks) > 1

# 5. Readability & Syllable Scoring Calculations
def test_readability_metrics():
    scorer = QualityScorer(model=MagicMock())
    text = "This is a simple sentence. We test readability calculations. Hypertrophy requires adequate protein synthesis."
    metrics = scorer.calculate_readability(text)
    
    assert metrics["word_count"] > 10
    assert metrics["sentence_count"] == 3
    # Check that score returns a valid number between 0 and 100
    assert 0 <= metrics["flesch_reading_ease"] <= 100

# 6. EPUB Exporter Packaging Verification
def test_epub_exporter():
    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = os.path.join(tmpdir, "test_book.epub")
        exporter = EpubExporter(book_title="Test Book Title", author="Test Architect")
        
        chapters = [
            {"title": "Chapter 1", "content": "This is content for chapter one.\n\n## Subheading\nSome list bullet items."},
            {"title": "Chapter 2", "content": "This is content for chapter two."}
        ]
        
        res_path = exporter.export(chapters, output_path)
        assert os.path.exists(res_path)
        assert os.path.getsize(res_path) > 0
