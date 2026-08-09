# Atlas Architecture Details

This document outlines the internal architecture, memory schema, and design patterns of the **Atlas Publishing OS**.

## 1. High-Level Flow

```
CLI Commands (atlas write / stats / export)
    ↓
WorkflowCoordinator (atlas/coordinator/coordinator.py)
    ↓
  ├── AtlasConfig (configs/atlas_config.yaml ∪ books/<Name>/book.yaml)
  ├── MemoryManager (atlas/memory/manager.py)
  │    ├── SqliteMemory (SQLite: bible, outline, chapters, glossary, citations)
  │    └── AtlasVectorMemory (ChromaDB or Fallback SQLite vector store)
  │
  ├── Specialized Agents (atlas/agents/)
  │    ├── MarketResearchAgent
  │    ├── OutlineAgent  ← hierarchical: skeleton → per-chapter expand
  │    ├── WriterAgent   ← TOC + prior-section continuity context
  │    ├── ReviewerAgent / FactChecker / Consistency / Editor / Proofreader
  │
  └── Exporters (markdown / epub / docx / pdf-html)
```

## 2. Why Outline Is Hierarchical

Local models (e.g. `qwen3:30b-a3b`) reliably emit small structured JSON (~1–3k tokens).
A monolithic 10–12 chapter × 3–6 section outline with detailed summaries often exceeds
that comfort zone and, under `stream=false`, causes **httpx ReadTimeout** because Ollama
buffers the entire completion before sending any bytes.

Production path:

1. **Skeleton pass** — chapter titles + short summaries only (`outline_skeleton` prompt)
2. **Expand pass** — one LLM call per chapter for 3–6 sections (`outline_chapter_expand`)
3. **Checkpoint** — `outline_partial.json` after each chapter so interrupted runs resume

Chapter count scales from `target_word_count` in `book.yaml` (≈10–12 at 50k words,
up to 25 at ~150k+ words / ~300 pages).

## 3. Ollama Client Contract

`atlas/models/ollama.py`:

| Setting | Production default | Rationale |
|---------|--------------------|-----------|
| `prefer_streaming` | `true` | Tokens keep the TCP connection alive; read timeout = idle between chunks |
| `read_timeout` | 180s | Max silence between stream chunks, not total job wall clock |
| `native_json_schema` | `true` | Prefer Ollama `format=<schema>`; fall back to `format=json` |
| `structured_retries` | 3 | Re-prompt with parser error + truncated bad output |
| `max_retries` | 3 | Transport / timeout backoff |

Agents never call `/api/generate` with large `num_predict` in a single blocking wait.

## 4. Memory System Schema

SQLite stores structured state under `books/<book_name>/memory.sqlite`.

### `metadata`
* `book_title`, `audience_summary`, `transformation_promise`, `workflow_stage`, `target_word_count`

### `chapters` / `sections`
Hierarchical TOC; sections hold finalized Markdown, quality scores, word counts.

### `glossary` / `citations`
Terminology constraints and verified claim sources.

### Continuity
Chapter summaries are embedded into the `chapter_summaries` vector collection during
outline finalization. The writer retrieves related summaries plus prior section snippets
so 300-page manuscripts stay coherent without stuffing the full book into context.

## 5. Dual-Mode Vector Database Fallback

1. `AtlasVectorMemory` tries `chromadb.PersistentClient`.
2. On failure, uses `FallbackVectorDB` (SQLite + pure-Python cosine).
3. Embeddings via Ollama `/api/embed` (fallback `/api/embeddings`).

## 6. Configuration Layers

```
built-in defaults (atlas/config.py)
  ∪ configs/atlas_config.yaml
  ∪ books/<Name>/book.yaml
```

Per-book `model.name` / `model.base_url` / `target_word_count` / `outline.*` overrides apply
at coordinator construction time.
