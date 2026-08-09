"""
Atlas configuration loader.

Merges global defaults (configs/atlas_config.yaml) with per-book overrides
(books/<Name>/book.yaml). All runtime subsystems should read from AtlasConfig
instead of hardcoding model/timeout/retry values.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Optional

import yaml


DEFAULT_GLOBAL_CONFIG: Dict[str, Any] = {
    "ollama": {
        "model_name": "qwen2.5:latest",
        "base_url": "http://localhost:11434",
        "embed_model": "nomic-embed-text",
        "context_size": 16384,
        "temperature": 0.7,
        "structured_temperature": 0.2,
        # Connect is short; read is idle-between-chunks (streaming keeps it alive).
        "connect_timeout": 10.0,
        "read_timeout": 180.0,
        "write_timeout": 60.0,
        "pool_timeout": 10.0,
        "max_retries": 3,
        "structured_retries": 3,
        # Prefer streaming for long generations to avoid idle ReadTimeout.
        "prefer_streaming": True,
        # Pass full JSON Schema via Ollama format=schema when supported.
        "native_json_schema": True,
    },
    "quality": {
        "score_threshold": 80.0,
        "max_editor_iterations": 3,
    },
    "outline": {
        # Hierarchical generation is the production path.
        "hierarchical": True,
        "min_chapters": 10,
        "max_chapters": 25,
        "min_sections_per_chapter": 3,
        "max_sections_per_chapter": 6,
        "skeleton_max_tokens": 2500,
        "chapter_expand_max_tokens": 2000,
        # Words per section used to scale chapter count from target_word_count.
        "words_per_section": 1200,
    },
    "writing": {
        "section_min_words": 800,
        "section_max_words": 1500,
        "knowledge_results": 4,
        "continuity_summaries": 3,
    },
    "paths": {
        "books_dir": "./books",
        "configs_dir": "./configs",
        "logs_dir": "./logs",
    },
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_yaml(path: str) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config file must be a mapping: {path}")
    return data


def find_global_config_path() -> str:
    """Resolve configs/atlas_config.yaml relative to package or CWD."""
    candidates = [
        os.path.join(os.getcwd(), "configs", "atlas_config.yaml"),
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "configs", "atlas_config.yaml"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return candidates[0]


@dataclass
class OllamaSettings:
    model_name: str = "qwen2.5:latest"
    base_url: str = "http://localhost:11434"
    embed_model: str = "nomic-embed-text"
    context_size: int = 16384
    temperature: float = 0.7
    structured_temperature: float = 0.2
    connect_timeout: float = 10.0
    read_timeout: float = 180.0
    write_timeout: float = 60.0
    pool_timeout: float = 10.0
    max_retries: int = 3
    structured_retries: int = 3
    prefer_streaming: bool = True
    native_json_schema: bool = True


@dataclass
class QualitySettings:
    score_threshold: float = 80.0
    max_editor_iterations: int = 3


@dataclass
class OutlineSettings:
    hierarchical: bool = True
    min_chapters: int = 10
    max_chapters: int = 25
    min_sections_per_chapter: int = 3
    max_sections_per_chapter: int = 6
    skeleton_max_tokens: int = 2500
    chapter_expand_max_tokens: int = 2000
    words_per_section: int = 1200


@dataclass
class WritingSettings:
    section_min_words: int = 800
    section_max_words: int = 1500
    knowledge_results: int = 4
    continuity_summaries: int = 3


@dataclass
class AtlasConfig:
    """Resolved runtime configuration for a book project (or global defaults)."""

    ollama: OllamaSettings = field(default_factory=OllamaSettings)
    quality: QualitySettings = field(default_factory=QualitySettings)
    outline: OutlineSettings = field(default_factory=OutlineSettings)
    writing: WritingSettings = field(default_factory=WritingSettings)
    title: str = ""
    author: str = "Atlas Publishing System"
    target_word_count: int = 50000
    raw: Dict[str, Any] = field(default_factory=dict)

    def compute_chapter_target(self) -> int:
        """
        Scale chapter count from target word count for commercial book sizes.

        Example:
          50k words  → ~10–12 chapters
          100k words → ~16–18 chapters
          150k words → ~20–25 chapters
        """
        sections_needed = max(
            self.outline.min_chapters * self.outline.min_sections_per_chapter,
            self.target_word_count // max(self.outline.words_per_section, 1),
        )
        avg_sections = (
            self.outline.min_sections_per_chapter + self.outline.max_sections_per_chapter
        ) / 2.0
        chapters = int(round(sections_needed / avg_sections))
        return max(self.outline.min_chapters, min(self.outline.max_chapters, chapters))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def load_atlas_config(
    book_dir: Optional[str] = None,
    global_config_path: Optional[str] = None,
) -> AtlasConfig:
    """
    Load and merge configuration layers:
      1. Built-in defaults
      2. configs/atlas_config.yaml
      3. books/<Name>/book.yaml (optional)
    """
    merged = dict(DEFAULT_GLOBAL_CONFIG)

    gpath = global_config_path or find_global_config_path()
    merged = _deep_merge(merged, _load_yaml(gpath))

    book_meta: Dict[str, Any] = {}
    if book_dir:
        book_meta = _load_yaml(os.path.join(book_dir, "book.yaml"))
        # Normalize book.yaml model block into ollama.* keys
        model_block = book_meta.get("model") or {}
        ollama_override: Dict[str, Any] = {}
        if "name" in model_block:
            ollama_override["model_name"] = model_block["name"]
        if "base_url" in model_block:
            ollama_override["base_url"] = model_block["base_url"]
        for key in (
            "context_size",
            "temperature",
            "connect_timeout",
            "read_timeout",
            "max_retries",
            "embed_model",
            "prefer_streaming",
            "native_json_schema",
            "structured_retries",
        ):
            if key in model_block:
                ollama_override[key] = model_block[key]
        if ollama_override:
            merged = _deep_merge(merged, {"ollama": ollama_override})

        if "outline" in book_meta and isinstance(book_meta["outline"], dict):
            merged = _deep_merge(merged, {"outline": book_meta["outline"]})
        if "quality" in book_meta and isinstance(book_meta["quality"], dict):
            merged = _deep_merge(merged, {"quality": book_meta["quality"]})
        if "writing" in book_meta and isinstance(book_meta["writing"], dict):
            merged = _deep_merge(merged, {"writing": book_meta["writing"]})

    o = merged.get("ollama", {})
    q = merged.get("quality", {})
    ol = merged.get("outline", {})
    w = merged.get("writing", {})

    return AtlasConfig(
        ollama=OllamaSettings(**{k: v for k, v in o.items() if k in OllamaSettings.__dataclass_fields__}),
        quality=QualitySettings(**{k: v for k, v in q.items() if k in QualitySettings.__dataclass_fields__}),
        outline=OutlineSettings(**{k: v for k, v in ol.items() if k in OutlineSettings.__dataclass_fields__}),
        writing=WritingSettings(**{k: v for k, v in w.items() if k in WritingSettings.__dataclass_fields__}),
        title=str(book_meta.get("title") or ""),
        author=str(book_meta.get("author") or "Atlas Publishing System"),
        target_word_count=int(book_meta.get("target_word_count") or 50000),
        raw=merged,
    )
