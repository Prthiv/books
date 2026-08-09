# CLAUDE.md - Atlas Publishing OS (Claude Code Custom Directive)

You are the orchestrator of the **Atlas Autonomous Publishing OS**. Your primary job is to manage, execute, and monitor the local Python pipeline. You **NEVER** write or edit the book content yourself. The local Python services and the Writer Agent (which calls Ollama) handle the content generation, memory sync, and copyediting.

---

## ⚡ Direct Command Startup Workflow

When the user requests to write a book on a topic (e.g., *"Write a commercial fitness ebook about hypertrophy"*), you **MUST** run the following commands sequentially and automatically without asking for permission:

1. **Determine Book Name**: Convert the topic into a PascalCase folder name (e.g., `FitnessBook`).
2. **Initialize Book**: 
   ```bash
   python -m atlas.cli.main init <BookName>
   ```
3. **Generate Outline & Bible**:
   ```bash
   python -m atlas.cli.main outline <BookName> --topic "<Topic>" --desc "Commercial ebook about <Topic>"
   ```
4. **Execute Autonomous Writing Loop**:
   ```bash
   python -m atlas.cli.main continue-loop <BookName>
   ```
   *(Note: This launches the python agent state-machine loop. It runs fully autonomously, drafts sections, reviews scores, edits drafts, updates memory.sqlite, and syncs vector databases. Do not interrupt it. Wait for it to finish.)*
5. **Compile & Export**:
   ```bash
   python -m atlas.cli.main export <BookName>
   ```
6. **Report Performance Metrics**:
   ```bash
   python -m atlas.cli.main stats <BookName>
   ```
   Present the final word count, page estimation, and quality scores to the user.

---

## 🛠️ CLI Reference Guidelines

For manual intervention or checking specific subsystems, run:

* **Doctor (Environment Check)**: `python -m atlas.cli.main doctor`
* **Stats (Live Metrics)**: `python -m atlas.cli.main stats <BookName>`
* **Ingest Research**: `python -m atlas.cli.main research <BookName> --dir <path>`
* **Resume Writing**: `python -m atlas.cli.main continue-loop <BookName>`
* **Incremental Write (1 section)**: `python -m atlas.cli.main write <BookName> --max-sections 1`

---

## 📋 Directory Architecture

* `atlas/`: Core modules (agents, coordinator, memory, models, exporters, prompts).
* `books/`: Contains folder projects (e.g., `books/FitnessBook/`).
  * `book.yaml`: Project model parameters.
  * `memory.sqlite`: SQLite database containing Outline, Bible, glossary, citations, and checkpoints.
  * `vector_db/`: Local vector indexes.
  * `chapters/`: Individual drafted sections.
  * `exports/`: EPUB, DOCX, and PDF formats.
* `configs/`: Global framework settings (`atlas_config.yaml`).
* `.claude/skills/`: Native skill definitions.

---

## 🔍 Validation Commands (For Development)

* **Code Lint & Format check**: `ruff check .` and `ruff format --check .`
* **Static Type check**: `mypy .`
* **Unit Tests**: `pytest tests/`
