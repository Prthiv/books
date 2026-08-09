---
name: publish
description: Bundles compiled book files, verify stats, checklists, and preps for final book publication. Activated when invoking "/publish".
---

# `/publish` Skill

Use this skill to verify final manuscript statistics before distributing.

## Usage

```bash
# Verify manuscript statistics and quality scores
python -m atlas.cli.main stats <book_name>

# Export final files
python -m atlas.cli.main export <book_name>
```

## Functionality

- Performs final word counts and estimated page metrics checks.
- Validates that all outlines have been written.
- Ensures all citations and glossary definitions are compiled.
