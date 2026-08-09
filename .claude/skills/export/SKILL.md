---
name: export
description: Compiles all finalized chapter sections and exports them in Markdown, EPUB, DOC, and PDF layouts. Activated when invoking "/export".
---

# `/export` Skill

Use this skill to compile your final manuscript outputs.

## Usage

```bash
python -m atlas.cli.main export <book_name>
```

## Functionality

1. Queries SQLite for all finalized sections.
2. Orders sections sequentially by chapter and page order.
3. Generates a Table of Contents, Glossary list, and References index.
4. Compiles files to `exports/manuscript.md` (Markdown), `exports/manuscript.epub` (EPUB), `exports/manuscript.doc` (MS Word), and `exports/manuscript.html` (print-PDF fallback).
