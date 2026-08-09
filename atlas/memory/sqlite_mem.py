import sqlite3
import json
from typing import Dict, Any, List, Optional, Tuple

class SqliteMemory:
    """
    Manages structured persistent state for the book project in SQLite.
    """
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            # Metadata table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)

            # Chapters table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS chapters (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    sequence_order INTEGER NOT NULL,
                    summary TEXT,
                    status TEXT DEFAULT 'planned'
                )
            """)

            # Sections table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sections (
                    id TEXT PRIMARY KEY,
                    chapter_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    sequence_order INTEGER NOT NULL,
                    content TEXT DEFAULT '',
                    summary TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    quality_score REAL,
                    reviewer_feedback TEXT,
                    word_count INTEGER DEFAULT 0,
                    FOREIGN KEY(chapter_id) REFERENCES chapters(id)
                )
            """)

            # Book Bible table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS bible (
                    key TEXT PRIMARY KEY,
                    content TEXT NOT NULL
                )
            """)

            # Glossary table (for terms consistency)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS glossary (
                    term TEXT PRIMARY KEY,
                    definition TEXT NOT NULL,
                    context TEXT
                )
            """)

            # Citations / References table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS citations (
                    id TEXT PRIMARY KEY,
                    section_id TEXT,
                    claim TEXT NOT NULL,
                    citation_source TEXT NOT NULL,
                    verified INTEGER DEFAULT 0,
                    FOREIGN KEY(section_id) REFERENCES sections(id)
                )
            """)

            # Checkpoints / Resumption state
            conn.execute("""
                CREATE TABLE IF NOT EXISTS checkpoints (
                    step_name TEXT PRIMARY KEY,
                    state_json TEXT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.commit()

    # Metadata Helpers
    def set_metadata(self, key: str, value: Any) -> None:
        with self._get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)",
                (key, json.dumps(value))
            )
            conn.commit()

    def get_metadata(self, key: str, default: Any = None) -> Any:
        with self._get_connection() as conn:
            row = conn.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
            if row:
                return json.loads(row["value"])
            return default

    # Chapters & Sections Helpers
    def save_chapter(self, id_: str, title: str, sequence_order: int, summary: Optional[str] = None, status: str = "planned") -> None:
        with self._get_connection() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO chapters (id, title, sequence_order, summary, status)
                   VALUES (?, ?, ?, ?, ?)""",
                (id_, title, sequence_order, summary, status)
            )
            conn.commit()

    def get_chapter(self, id_: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM chapters WHERE id = ?", (id_,)).fetchone()
            return dict(row) if row else None

    def get_all_chapters(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM chapters ORDER BY sequence_order").fetchall()
            return [dict(row) for row in rows]

    def save_section(
        self,
        id_: str,
        chapter_id: str,
        title: str,
        sequence_order: int,
        content: str = "",
        summary: str = "",
        status: str = "pending",
        quality_score: Optional[float] = None,
        reviewer_feedback: Optional[str] = None,
        word_count: int = 0
    ) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO sections 
                   (id, chapter_id, title, sequence_order, content, summary, status, quality_score, reviewer_feedback, word_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (id_, chapter_id, title, sequence_order, content, summary, status, quality_score, reviewer_feedback, word_count)
            )
            conn.commit()

    def get_section(self, id_: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM sections WHERE id = ?", (id_,)).fetchone()
            return dict(row) if row else None

    def get_sections_for_chapter(self, chapter_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM sections WHERE chapter_id = ? ORDER BY sequence_order",
                (chapter_id,)
            ).fetchall()
            return [dict(row) for row in rows]

    # Bible Helpers
    def save_bible_field(self, key: str, content: str) -> None:
        with self._get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO bible (key, content) VALUES (?, ?)",
                (key, content)
            )
            conn.commit()

    def get_bible_field(self, key: str) -> Optional[str]:
        with self._get_connection() as conn:
            row = conn.execute("SELECT content FROM bible WHERE key = ?", (key,)).fetchone()
            return row["content"] if row else None

    def get_entire_bible(self) -> Dict[str, str]:
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM bible").fetchall()
            return {row["key"]: row["content"] for row in rows}

    # Glossary Helpers
    def save_glossary_term(self, term: str, definition: str, context: Optional[str] = None) -> None:
        with self._get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO glossary (term, definition, context) VALUES (?, ?, ?)",
                (term, definition, context)
            )
            conn.commit()

    def get_glossary(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM glossary").fetchall()
            return [dict(row) for row in rows]

    # Citations Helpers
    def add_citation(self, id_: str, section_id: Optional[str], claim: str, source: str, verified: bool = False) -> None:
        with self._get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO citations (id, section_id, claim, citation_source, verified) VALUES (?, ?, ?, ?, ?)",
                (id_, section_id, claim, source, 1 if verified else 0)
            )
            conn.commit()

    def get_citations(self, section_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            if section_id:
                rows = conn.execute("SELECT * FROM citations WHERE section_id = ?", (section_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM citations").fetchall()
            return [dict(row) for row in rows]

    # Checkpoint state helpers
    def save_checkpoint(self, step_name: str, state: Dict[str, Any]) -> None:
        with self._get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO checkpoints (step_name, state_json) VALUES (?, ?)",
                (step_name, json.dumps(state))
            )
            conn.commit()

    def get_checkpoint(self, step_name: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute("SELECT state_json FROM checkpoints WHERE step_name = ?", (step_name,)).fetchone()
            if row:
                return json.loads(row["state_json"])
            return None
