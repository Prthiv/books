---
name: book-init
description: Initializes a new book project structure including configuration files and output directories. Activated when the user requests a new book setup or "/book-init".
---

# `/book-init` Skill

Use this skill to initialize a new book project under the `books/` directory.

## Usage

```bash
python -m atlas.cli.main init <book_name>
```

Replace `<book_name>` with a camelcase or spinal-case name (e.g. `FitnessBook` or `healthy-cooking`).

## Outputs Created

- `books/<book_name>/`
  - `book.yaml` (Base configuration)
  - `research/` (Source folders for reference papers)
  - `chapters/` (Target Markdown chapters)
  - `summaries/` (Target chapter summaries)
  - `exports/` (Target output formats)
  - `vector_db/` (SQLite / ChromaDB indexes)
