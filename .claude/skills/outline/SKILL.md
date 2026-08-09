---
name: outline
description: Analyzes book topic/description, runs market profiling, builds the Book Bible, and structures the chapter-by-chapter outline. Activated when invoking "/outline".
---

# `/outline` Skill

Use this skill to perform market research and outline the book structure before writing.

## Usage

```bash
python -m atlas.cli.main outline <book_name> --topic "<Topic>" --desc "<Description>"
```

## Functionality

1. **Market Profiling**: Identifies target demographics, transformation promises, and market gaps.
2. **Book Bible**: Defines writing guidelines, style voices, tone limits, glossary definitions, and forbidden phrases.
3. **Hierarchical Manuscript Mapping**:
   - Phase 1: chapter skeleton (titles + summaries)
   - Phase 2: per-chapter section expansion (3–6 sections each)
   - Checkpoints to `outline_partial.json` after each chapter (resumable)
4. **Outputs**: Writes `outline.md` to disk and saves table relations in SQLite database.

Chapter count scales from `target_word_count` in `book.yaml` (commercial 50k–150k+ words).
