"""
Unit tests for production-grade outline hierarchy, config wiring, and JSON utils.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from atlas.agents.outline import OutlineAgent
from atlas.config import AtlasConfig, OutlineSettings, load_atlas_config
from atlas.models.json_utils import parse_json_lenient
from atlas.models.ollama import OllamaModel
from atlas.prompts.loader import PromptLoader


def test_parse_json_lenient_strips_fences_and_trailing_commas():
    raw = """```json
    {
      "title": "Test",
      "chapters": [],
    }
    ```"""
    parsed = parse_json_lenient(raw)
    assert parsed["title"] == "Test"
    assert parsed["chapters"] == []


def test_config_scales_chapters_for_commercial_length():
    cfg = AtlasConfig(target_word_count=50000)
    assert 10 <= cfg.compute_chapter_target() <= 14

    cfg_long = AtlasConfig(target_word_count=150000)
    assert cfg_long.compute_chapter_target() >= 18
    assert cfg_long.compute_chapter_target() <= 25


def test_load_atlas_config_defaults():
    cfg = load_atlas_config()
    assert cfg.ollama.prefer_streaming is True
    assert cfg.outline.hierarchical is True
    assert cfg.ollama.max_retries >= 1
    assert cfg.ollama.read_timeout >= 60


def test_hierarchical_outline_two_phase(monkeypatch):
    model = MagicMock()
    loader = PromptLoader()

    skeleton = {
        "title": "Hypertrophy Handbook",
        "chapters": [
            {
                "id": f"ch{i}",
                "title": f"Chapter {i}",
                "sequence_order": i,
                "summary": f"Summary for chapter {i} covering key ideas.",
            }
            for i in range(1, 11)
        ],
    }

    def expand_for(ch):
        return {
            "id": ch["id"],
            "title": ch["title"],
            "sequence_order": ch["sequence_order"],
            "summary": ch["summary"],
            "sections": [
                {
                    "id": f"{ch['id']}_sec{j}",
                    "title": f"Section {j}",
                    "sequence_order": j,
                    "summary": f"Detailed section {j} summary for {ch['title']}.",
                }
                for j in range(1, 4)
            ],
        }

    calls = {"n": 0}

    def fake_structured(prompt, schema, **kwargs):
        calls["n"] += 1
        # First call = skeleton; subsequent = chapter expands
        if calls["n"] == 1:
            return skeleton
        # Find which chapter by matching title in prompt
        for ch in skeleton["chapters"]:
            if ch["title"] in prompt or ch["id"] in prompt:
                return expand_for(ch)
        return expand_for(skeleton["chapters"][0])

    model.generate_structured.side_effect = fake_structured
    agent = OutlineAgent(model, loader)

    result = agent.generate_outline(
        title="Hypertrophy Handbook",
        audience="Intermediate lifters",
        transformation="Build muscle sustainably",
        voice="Direct and practical",
        target_chapters=10,
        settings=OutlineSettings(min_chapters=10, max_chapters=12),
    )

    assert len(result["chapters"]) == 10
    assert all(3 <= len(ch["sections"]) <= 6 for ch in result["chapters"])
    # 1 skeleton + 10 expands
    assert model.generate_structured.call_count == 11


def test_ollama_generate_uses_streaming_by_default(monkeypatch):
    model = OllamaModel(prefer_streaming=True, max_retries=0)

    def fake_stream(*args, **kwargs):
        yield '{"ok":'
        yield " true}"

    monkeypatch.setattr(model, "generate_stream", fake_stream)
    text = model.generate("hi", use_stream=True)
    assert text == '{"ok": true}'


def test_ollama_structured_retries_invalid_json(monkeypatch):
    model = OllamaModel(
        prefer_streaming=True,
        structured_retries=2,
        max_retries=0,
        native_json_schema=False,
    )
    responses = iter(
        [
            "NOT JSON at all",
            json.dumps({"title": "ok", "value": 1}),
        ]
    )

    def fake_stream(*args, **kwargs):
        yield next(responses)

    monkeypatch.setattr(model, "generate_stream", fake_stream)
    result = model.generate_structured(
        "prompt",
        {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]},
    )
    assert result["title"] == "ok"
