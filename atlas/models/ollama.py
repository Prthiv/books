"""
Production Ollama connector for Atlas.

Design goals for local LLMs (30B class and below):
1. Prefer streaming for long generations — idle ReadTimeout is caused by
   stream=false buffering the entire completion before any bytes leave Ollama.
2. Keep read timeout as "idle between chunks", not "total wall clock".
3. Structured output with schema-native format when available, JSON mode fallback.
4. Retries for transport failures AND invalid JSON / schema mismatches.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Dict, Generator, List, Optional, Union, Tuple

import httpx

from atlas.models.base import BaseModel
from atlas.models.json_utils import parse_json_lenient, schema_hint

logger = logging.getLogger("atlas.models.ollama")


class StreamParser:
    """
    On-the-fly streaming tag stripper for <think>...</think> blocks.
    Separates content tokens from thinking/reasoning tokens.
    """
    def __init__(self) -> None:
        self.in_think = False
        self.buffer = ""

    def feed(self, text: str) -> Tuple[str, str]:
        self.buffer += text
        content_yield = ""
        reasoning_yield = ""

        while self.buffer:
            if not self.in_think:
                # Look for <think>
                idx = self.buffer.lower().find("<think>")
                if idx != -1:
                    content_yield += self.buffer[:idx]
                    self.in_think = True
                    self.buffer = self.buffer[idx + len("<think>"):]
                else:
                    # Check for partial prefix match of "<think>" at the end
                    has_partial = False
                    for i in range(min(len(self.buffer), 6), 0, -1):
                        suffix = self.buffer[-i:]
                        if "<think>".startswith(suffix.lower()):
                            content_yield += self.buffer[:-i]
                            self.buffer = suffix
                            has_partial = True
                            break
                    if not has_partial:
                        content_yield += self.buffer
                        self.buffer = ""
                    break
            else:
                # Look for </think>
                idx = self.buffer.lower().find("</think>")
                if idx != -1:
                    reasoning_yield += self.buffer[:idx]
                    self.in_think = False
                    self.buffer = self.buffer[idx + len("</think>"):]
                else:
                    # Check for partial prefix match of "</think>" at the end
                    has_partial = False
                    for i in range(min(len(self.buffer), 7), 0, -1):
                        suffix = self.buffer[-i:]
                        if "</think>".startswith(suffix.lower()):
                            reasoning_yield += self.buffer[:-i]
                            self.buffer = suffix
                            has_partial = True
                            break
                    if not has_partial:
                        reasoning_yield += self.buffer
                        self.buffer = ""
                    break

        return content_yield, reasoning_yield

    def flush(self) -> Tuple[str, str]:
        content_yield = ""
        reasoning_yield = ""
        if self.buffer:
            if self.in_think:
                reasoning_yield = self.buffer
            else:
                content_yield = self.buffer
            self.buffer = ""
        return content_yield, reasoning_yield


class OllamaModel(BaseModel):
    """Ollama LLM connector with streaming-first structured generation."""

    def __init__(
        self,
        model_name: str = "qwen2.5:latest",
        base_url: str = "http://localhost:11434",
        context_size: int = 16384,
        timeout: float = 180.0,
        max_retries: int = 3,
        connect_timeout: float = 10.0,
        read_timeout: Optional[float] = None,
        write_timeout: float = 60.0,
        pool_timeout: float = 10.0,
        embed_model: str = "nomic-embed-text",
        structured_retries: int = 3,
        prefer_streaming: bool = True,
        native_json_schema: bool = True,
        structured_temperature: float = 0.2,
    ):
        self.model_name = model_name
        self.base_url = base_url.rstrip("/")
        self.context_size = context_size
        self.max_retries = max_retries
        self.embed_model = embed_model
        self.structured_retries = structured_retries
        self.prefer_streaming = prefer_streaming
        self.native_json_schema = native_json_schema
        self.structured_temperature = structured_temperature

        # `timeout` kept for backward compatibility = read idle timeout.
        self.read_timeout = read_timeout if read_timeout is not None else timeout
        self.connect_timeout = connect_timeout
        self.write_timeout = write_timeout
        self.pool_timeout = pool_timeout
        self.timeout = self.read_timeout  # legacy attribute

        self.client = httpx.Client(
            timeout=httpx.Timeout(
                connect=self.connect_timeout,
                read=self.read_timeout,
                write=self.write_timeout,
                pool=self.pool_timeout,
            )
        )

    def close(self) -> None:
        self.client.close()

    def _post_with_retry(
        self,
        endpoint: str,
        payload: Dict[str, Any],
        stream: bool = False,
    ) -> Any:
        url = f"{self.base_url}{endpoint}"
        retries = 0
        backoff = 2.0

        while True:
            try:
                if stream:
                    request = self.client.build_request("POST", url, json=payload)
                    response = self.client.send(request, stream=True)
                    response.raise_for_status()
                    return response

                response = self.client.post(url, json=payload)
                response.raise_for_status()
                return response

            except httpx.TimeoutException as e:
                retries += 1
                if retries > self.max_retries:
                    logger.error(
                        "Ollama timeout after %s retries (%s): %s",
                        self.max_retries,
                        endpoint,
                        e,
                    )
                    raise RuntimeError(
                        f"Ollama timed out at {url}. "
                        f"Idle read timeout={self.read_timeout}s. "
                        "For long generations Atlas uses streaming; if this persists, "
                        "increase ollama.read_timeout or reduce request size."
                    ) from e
                logger.warning(
                    "Ollama timeout. Retrying in %.1fs... (%s/%s)",
                    backoff,
                    retries,
                    self.max_retries,
                )
                time.sleep(backoff)
                backoff *= 2.0

            except (httpx.HTTPError, httpx.NetworkError) as e:
                retries += 1
                if retries > self.max_retries:
                    logger.error(
                        "Ollama request failed after %s retries: %s",
                        self.max_retries,
                        e,
                    )
                    raise RuntimeError(
                        f"Failed to connect to Ollama at {self.base_url}: {e}"
                    ) from e
                logger.warning(
                    "Ollama connection error. Retrying in %.1fs... Error: %s",
                    backoff,
                    e,
                )
                time.sleep(backoff)
                backoff *= 2.0

    def _build_payload(
        self,
        prompt: str,
        *,
        system_prompt: Optional[str],
        temperature: float,
        max_tokens: Optional[int],
        stream: bool,
        format_value: Any = None,
    ) -> Dict[str, Any]:
        options: Dict[str, Any] = {
            "temperature": temperature,
            "num_ctx": self.context_size,
        }
        if max_tokens is not None:
            # Add a 2048 token buffer to allow reasoning models room to think
            # without consuming the entire content generation budget.
            options["num_predict"] = max_tokens + 2048

        payload: Dict[str, Any] = {
            "model": self.model_name,
            "prompt": prompt,
            "stream": stream,
            "options": options,
        }
        if system_prompt:
            payload["system"] = system_prompt
        if format_value is not None:
            payload["format"] = format_value
        return payload

    def _stream_response_chunks(
        self,
        payload: Dict[str, Any],
        endpoint: str = "/api/generate",
    ) -> Generator[Dict[str, Any], None, None]:
        """
        Streams lines from Ollama, logs raw payloads, and yields parsed tokens.
        Yields dicts with keys: 'text', 'reasoning', 'done', 'raw_chunk'.
        """
        response = self._post_with_retry(endpoint, payload, stream=True)
        parser = StreamParser()

        try:
            for line in response.iter_lines():
                if not line or not str(line).strip():
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue

                # Instrument: log raw payload chunk from Ollama at DEBUG level to avoid dashboard flooding
                logger.debug("RAW Ollama stream chunk: %s", json.dumps(chunk, ensure_ascii=True))

                native_thinking = chunk.get("thinking") or ""
                native_response = chunk.get("response") or ""

                if "message" in chunk and isinstance(chunk["message"], dict):
                    msg = chunk["message"]
                    native_thinking = native_thinking or msg.get("thinking") or ""
                    native_response = native_response or msg.get("content") or ""

                content_chunk = ""
                reasoning_chunk = native_thinking

                if native_response:
                    c, r = parser.feed(native_response)
                    content_chunk = c
                    if r:
                        reasoning_chunk = f"{reasoning_chunk}\n{r}" if reasoning_chunk else r

                yield {
                    "text": content_chunk,
                    "reasoning": reasoning_chunk,
                    "done": bool(chunk.get("done")),
                    "raw_chunk": chunk
                }

                if chunk.get("done"):
                    break

            # Flush parser
            c, r = parser.flush()
            if c or r:
                yield {
                    "text": c,
                    "reasoning": r,
                    "done": False,
                    "raw_chunk": {}
                }
        finally:
            response.close()

    def _normalize_final_response(self, data: Dict[str, Any], json_mode: bool = False) -> Dict[str, Any]:
        """
        Normalizes a final, non-streaming Ollama response payload.
        Returns a dict with: 'text', 'reasoning', 'metadata'
        """
        # Instrument: log raw final response payload from Ollama at DEBUG level to avoid dashboard flooding
        logger.debug("RAW Ollama final response: %s", json.dumps(data, ensure_ascii=True))

        native_thinking = data.get("thinking") or ""
        native_response = data.get("response") or ""

        if "message" in data and isinstance(data["message"], dict):
            msg = data["message"]
            native_thinking = native_thinking or msg.get("thinking") or ""
            native_response = native_response or msg.get("content") or ""

        # Run the StreamParser over the native response to extract any think tags
        parser = StreamParser()
        c, r = parser.feed(native_response)
        c_flush, r_flush = parser.flush()

        content = f"{c}{c_flush}".strip()
        reasoning = native_thinking
        if r or r_flush:
            extra_r = f"{r}{r_flush}".strip()
            reasoning = f"{reasoning}\n{extra_r}" if reasoning else extra_r

        # Clean any remaining preambles/think tags from content or reasoning
        content = self._strip_reasoning(content)
        reasoning = reasoning.strip()

        # Fallback if content is empty but we have reasoning (especially in structured mode)
        if not content and reasoning:
            # Check if it starts with JSON brackets or we are expecting JSON
            if json_mode or reasoning.strip().startswith(("{", "[")):
                content = reasoning
                reasoning = ""

        return {
            "text": content,
            "reasoning": reasoning,
            "metadata": {k: v for k, v in data.items() if k not in ("response", "thinking", "message")}
        }

    @staticmethod
    def _extract_text(
        data: Dict[str, Any],
        *,
        include_reasoning_fields: bool = False,
    ) -> str:
        """Deprecated but kept for backward compatibility and test stability."""
        native_thinking = data.get("thinking") or ""
        native_response = data.get("response") or ""

        if "message" in data and isinstance(data["message"], dict):
            msg = data["message"]
            native_thinking = native_thinking or msg.get("thinking") or ""
            native_response = native_response or msg.get("content") or ""

        # Parser to strip think tags
        parser = StreamParser()
        c, r = parser.feed(native_response)
        c_flush, r_flush = parser.flush()

        content = f"{c}{c_flush}".strip()
        reasoning = native_thinking
        if r or r_flush:
            extra_r = f"{r}{r_flush}".strip()
            reasoning = f"{reasoning}\n{extra_r}" if reasoning else extra_r

        content = OllamaModel._strip_reasoning(content)

        if include_reasoning_fields:
            if not content and reasoning:
                return reasoning
            return content
        else:
            return content

    @staticmethod
    def _strip_reasoning(text: str) -> str:
        cleaned = text.strip()

        # Ollama/Qwen reasoning models may wrap scratchpad text in explicit think tags.
        cleaned = re.sub(r"(?is)<think>.*?</think>", "", cleaned).strip()

        # If the model echoes a reasoning preamble, keep the first clear markdown/body line.
        lines = [line.rstrip() for line in cleaned.splitlines()]
        for index, line in enumerate(lines):
            stripped = line.strip()
            if not stripped:
                continue
            lowered = stripped.lower()
            if lowered.startswith(("thinking:", "reasoning:", "analysis:", "thoughts:")):
                continue
            if lowered in {"<think>", "</think>"}:
                continue
            if "</think>" in lowered or "<think>" in lowered:
                continue
            return "\n".join(lines[index:]).strip()

        return cleaned

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        json_mode: bool = False,
        use_stream: Optional[bool] = None,
    ) -> str:
        """
        Generate a completion.
        """
        streaming = self.prefer_streaming if use_stream is None else use_stream
        format_value: Any = "json" if json_mode else None

        if streaming:
            chunks: List[str] = []
            for piece in self.generate_stream(
                prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                format_value=format_value,
            ):
                chunks.append(piece)
            text = "".join(chunks)
            text = self._strip_reasoning(text)
            if not text.strip():
                raise RuntimeError("Model returned no usable text (empty stream).")
            return text
        else:
            payload = self._build_payload(
                prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=False,
                format_value=format_value,
            )
            response = self._post_with_retry("/api/generate", payload)
            data = response.json()
            normalized = self._normalize_final_response(data, json_mode=json_mode)
            text = normalized["text"]
            if not text:
                raise RuntimeError(
                    f"Model returned no usable text.\nOllama response:\n"
                    f"{json.dumps(data, indent=2)}"
                )
            return text

    def generate_stream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        format_value: Any = None,
    ) -> Generator[str, None, None]:
        """
        Generate streaming text.
        """
        payload = self._build_payload(
            prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
            format_value=format_value,
        )

        is_json = format_value is not None

        for chunk in self._stream_response_chunks(payload):
            if chunk["text"]:
                yield chunk["text"]
            # Fallback to yielding reasoning tokens in structured JSON mode
            if is_json and chunk["reasoning"] and not chunk["text"]:
                yield chunk["reasoning"]

    def generate_structured(
        self,
        prompt: str,
        response_schema: Dict[str, Any],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Generate JSON constrained by a schema.
        """
        temp = (
            self.structured_temperature if temperature is None else temperature
        )
        schema_instruction = (
            "You MUST respond ONLY with a raw JSON object matching this schema:\n"
            f"{schema_hint(response_schema)}\n"
            "Do NOT include markdown fences, commentary, or trailing text."
        )
        base_system = system_prompt or "You are a precise structured-output engine."
        full_system = f"{base_system}\n\n{schema_instruction}"

        last_error: Optional[Exception] = None
        raw_text = ""

        for attempt in range(1, self.structured_retries + 1):
            use_native = self.native_json_schema and attempt == 1
            format_value: Any = response_schema if use_native else "json"

            try:
                if self.prefer_streaming:
                    raw_text = "".join(self.generate_stream(
                        prompt if attempt == 1 else self._repair_prompt(prompt, raw_text, last_error),
                        system_prompt=full_system,
                        temperature=temp,
                        max_tokens=max_tokens,
                        format_value=format_value,
                    )).strip()
                else:
                    payload = self._build_payload(
                        prompt if attempt == 1 else self._repair_prompt(prompt, raw_text, last_error),
                        system_prompt=full_system,
                        temperature=temp,
                        max_tokens=max_tokens,
                        stream=False,
                        format_value=format_value,
                    )
                    response = self._post_with_retry("/api/generate", payload)
                    data = response.json()
                    normalized = self._normalize_final_response(data, json_mode=True)
                    raw_text = normalized["text"]

                if not raw_text.strip():
                    raise RuntimeError("Empty structured response from model.")

                parsed = parse_json_lenient(raw_text)
                if not isinstance(parsed, dict):
                    raise RuntimeError(
                        f"Expected JSON object, got {type(parsed).__name__}."
                    )
                logger.debug(
                    "Structured generation succeeded on attempt %s (%s chars)",
                    attempt,
                    len(raw_text),
                )
                return parsed

            except Exception as e:
                last_error = e
                err_msg = str(e).lower()
                if use_native and (
                    "format" in err_msg
                    or "schema" in err_msg
                    or "400" in err_msg
                    or "status" in err_msg
                ):
                    logger.warning(
                        "Native JSON schema format rejected; falling back to format=json."
                    )
                    self.native_json_schema = False

                logger.warning(
                    "Structured generation attempt %s/%s failed: %s",
                    attempt,
                    self.structured_retries,
                    e,
                )

        raise RuntimeError(
            f"Failed to obtain valid structured JSON after {self.structured_retries} "
            f"attempts. Last error: {last_error}\nRaw (truncated): {raw_text[:800]}"
        ) from last_error

    @staticmethod
    def _repair_prompt(
        original_prompt: str,
        bad_text: str,
        error: Optional[Exception],
    ) -> str:
        snippet = (bad_text or "")[:1500]
        return (
            f"{original_prompt}\n\n"
            "---\n"
            "Your previous response was invalid JSON.\n"
            f"Parser error: {error}\n"
            f"Previous output (truncated):\n{snippet}\n"
            "Return ONLY corrected valid JSON matching the required schema."
        )

    def embed(self, input_text: Union[str, List[str]]) -> List[List[float]]:
        is_list = isinstance(input_text, list)
        inputs = input_text if is_list else [input_text]

        try:
            payload = {"model": self.embed_model, "input": inputs}
            response = self._post_with_retry("/api/embed", payload)
            data = response.json()
            if "embeddings" in data:
                return data["embeddings"]
        except Exception as e:
            logger.warning("/api/embed failed, trying /api/embeddings: %s", e)

        embeddings: List[List[float]] = []
        for text in inputs:
            payload = {"model": self.embed_model, "prompt": text}
            response = self._post_with_retry("/api/embeddings", payload)
            data = response.json()
            if "embedding" in data:
                embeddings.append(data["embedding"])
            else:
                logger.warning("Embedding missing; using zero vector.")
                embeddings.append([0.0] * 1024)
        return embeddings
