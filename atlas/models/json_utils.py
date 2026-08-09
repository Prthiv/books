"""
JSON extraction and light repair helpers for local-LLM structured output.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict


def strip_markdown_fences(text: str) -> str:
    text = text.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def extract_json_blob(text: str) -> str:
    """Extract the outermost JSON object or array from model text."""
    text = strip_markdown_fences(text)
    obj_start = text.find("{")
    arr_start = text.find("[")

    if obj_start == -1 and arr_start == -1:
        return text

    if obj_start == -1:
        start, end_char = arr_start, "]"
    elif arr_start == -1:
        start, end_char = obj_start, "}"
    else:
        start, end_char = (obj_start, "}") if obj_start < arr_start else (arr_start, "]")

    end = text.rfind(end_char)
    if end != -1 and end > start:
        return text[start : end + 1]
    return text[start:]


def parse_json_lenient(text: str) -> Any:
    """
    Parse JSON with common local-model failure modes:
    - markdown fences
    - trailing commas
    - surrounding prose
    """
    blob = extract_json_blob(text)
    try:
        return json.loads(blob)
    except json.JSONDecodeError:
        # Remove trailing commas before } or ]
        repaired = re.sub(r",\s*([}\]])", r"\1", blob)
        return json.loads(repaired)


def schema_hint(schema: Dict[str, Any], max_chars: int = 4000) -> str:
    dumped = json.dumps(schema, indent=2)
    if len(dumped) > max_chars:
        return dumped[:max_chars] + "\n… (schema truncated)"
    return dumped
