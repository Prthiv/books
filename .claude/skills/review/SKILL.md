---
name: review
description: Evaluates written section drafts for quality, flow, engagement, and AI clichés, assigning a numerical score. Activated when invoking "/review".
---

# `/review` Skill

Use this skill to run evaluation reviews on written sections.

## Usage

```bash
# Reviews are executed automatically during the writing workflow.
# Programmatic review of the current progress stats:
python -m atlas.cli.main stats <book_name>
```

## Functionality

- Evaluates transition structures.
- Detects repetitive structures and weak phrasing.
- Looks for AI cliché words.
- Assigns a quality score from 1 to 100.
