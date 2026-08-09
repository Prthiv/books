---
name: write-section
description: Commands the Writer Agent to draft a single section of the book using the outline, style bible, and knowledge base. Activated when invoking "/write-section".
---

# `/write-section` Skill

Use this skill to draft, critique, edit, and proofread pending sections of a book.

## Usage

```bash
# Write next pending section
python -m atlas.cli.main write <book_name> --max-sections 1

# Write next N sections
python -m atlas.cli.main write <book_name> --max-sections <N>
```

## Functionality

1. Reads Outline and Book Bible rules.
2. Queries SQLite and Vector memory for relevant sections and background reference files.
3. Invokes the **Writer Agent** to generate the initial draft section in Markdown.
4. Invokes the **Reviewer Agent** to score quality.
5. Invokes **Fact Checker** and **Consistency Checker** to flag contradictions.
6. Invokes **Editor Agent** to revise if scores do not meet the minimum threshold.
7. Invokes **Proofreader** to polish grammar and punctuation.
8. Writes the finalized section file to the `chapters/` folder.
