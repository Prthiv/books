import json
from unittest.mock import MagicMock, patch
import pytest

from atlas.models.ollama import OllamaModel, StreamParser

# 1. Test StreamParser tag stripping logic
def test_stream_parser_basic():
    parser = StreamParser()
    c1, r1 = parser.feed("Hello ")
    assert c1 == "Hello "
    assert r1 == ""

    c2, r2 = parser.feed("<think> reasoning process </think> world")
    assert c2 == " world"
    assert r2 == " reasoning process "

    c3, r3 = parser.flush()
    assert c3 == ""
    assert r3 == ""


def test_stream_parser_split_tags():
    parser = StreamParser()
    # Tag split across feeds
    c1, r1 = parser.feed("Before <thi")
    assert c1 == "Before "
    assert r1 == ""

    c2, r2 = parser.feed("nk> inside </thi")
    assert c2 == ""
    assert r2 == " inside "

    c3, r3 = parser.feed("nk> After")
    assert c3 == " After"
    assert r3 == ""

    c4, r4 = parser.flush()
    assert c4 == ""
    assert r4 == ""


def test_stream_parser_unclosed_tag():
    parser = StreamParser()
    c1, r1 = parser.feed("Start <think> thinking forever")
    assert c1 == "Start "
    assert r1 == " thinking forever"

    c2, r2 = parser.flush()
    assert c2 == ""
    assert r2 == ""  # Self.buffer was empty because feed consumes non-partial matching blocks


# 2. Regression: Reasoning suppression (native fields and think tags)
@patch("httpx.Client.post")
def test_reasoning_suppression_non_streaming(mock_post):
    # Mock native Ollama reasoning response
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "response": "This is the actual final book content.",
        "thinking": "I need to draft a good section. Let me write some thoughts.",
        "done": True
    }
    mock_resp.raise_for_status = MagicMock()
    mock_post.return_value = mock_resp

    model = OllamaModel(prefer_streaming=False)
    result = model.generate("prompt")
    assert "This is the actual final book content." in result
    assert "I need to draft" not in result


@patch("httpx.Client.send")
def test_reasoning_suppression_streaming(mock_send):
    # Mock chunks: some thinking chunks, then content chunks
    chunks = [
        b'{"thinking": "Thinking", "response": "", "done": false}\n',
        b'{"thinking": " process", "response": "", "done": false}\n',
        b'{"thinking": null, "response": "Content", "done": false}\n',
        b'{"thinking": null, "response": " text", "done": false}\n',
        b'{"thinking": null, "response": "", "done": true}\n'
    ]
    
    mock_resp = MagicMock()
    mock_resp.iter_lines.return_value = chunks
    mock_resp.raise_for_status = MagicMock()
    mock_send.return_value = mock_resp

    model = OllamaModel(prefer_streaming=True)
    result = model.generate("prompt")
    assert result == "Content text"


# 3. Regression: Markdown preservation
@patch("httpx.Client.send")
def test_markdown_preservation(mock_send):
    # Verify headings, lists, bold text and code fences are preserved intact
    markdown_payload = (
        "# Heading 1\n"
        "This is **bold** text.\n"
        "- Bullet 1\n"
        "- Bullet 2\n\n"
        "```python\n"
        "def hello():\n"
        "    print('world')\n"
        "```"
    )
    chunks = [
        f'{{"response": {json.dumps(markdown_payload)}, "done": true}}'.encode("utf-8")
    ]
    
    mock_resp = MagicMock()
    mock_resp.iter_lines.return_value = chunks
    mock_resp.raise_for_status = MagicMock()
    mock_send.return_value = mock_resp

    model = OllamaModel(prefer_streaming=True)
    result = model.generate("prompt")
    
    # Assert exact markdown matches
    assert result == markdown_payload
    assert "# Heading 1" in result
    assert "```python" in result
    assert "def hello():" in result


# 4. Regression: Structured JSON generation (with native and fallback modes)
@patch("httpx.Client.send")
def test_structured_json_fallback_native(mock_send):
    # Mock native structured output where JSON is in 'thinking' field (Qwen behavior)
    chunks = [
        b'{"thinking": "{\\"title\\": \\"Outline\\", \\"chapters\\": []}", "response": "", "done": true}\n'
    ]
    mock_resp = MagicMock()
    mock_resp.iter_lines.return_value = chunks
    mock_resp.raise_for_status = MagicMock()
    mock_send.return_value = mock_resp

    model = OllamaModel(prefer_streaming=True)
    schema = {
        "type": "object",
        "properties": {"title": {"type": "string"}},
        "required": ["title"]
    }
    result = model.generate_structured("prompt", schema)
    assert result == {"title": "Outline", "chapters": []}


@patch("httpx.Client.send")
def test_structured_json_with_preprose(mock_send):
    # Mock structured output containing reasoning prefix followed by the JSON block
    chunks = [
        b'{"thinking": "Here is the schema matching output:\\n{\\"title\\": \\"Outline\\", \\"chapters\\": []}", "response": "", "done": true}\n'
    ]
    mock_resp = MagicMock()
    mock_resp.iter_lines.return_value = chunks
    mock_resp.raise_for_status = MagicMock()
    mock_send.return_value = mock_resp

    model = OllamaModel(prefer_streaming=True)
    schema = {
        "type": "object",
        "properties": {"title": {"type": "string"}},
        "required": ["title"]
    }
    result = model.generate_structured("prompt", schema)
    assert result == {"title": "Outline", "chapters": []}
