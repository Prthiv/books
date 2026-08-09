---
name: research
description: Ingests documents, reference materials, websites, and text files into the book project's vector knowledge memory. Activated when invoking "/research".
---

# `/research` Skill

Use this skill to ingest raw reference materials into the vector database for a specific book.

## Usage

```bash
# Ingest all files in the book's default research/ folder
python -m atlas.cli.main research <book_name>

# Ingest a specific file
python -m atlas.cli.main research <book_name> --file <path_to_file>

# Ingest a specific directory
python -m atlas.cli.main research <book_name> --dir <path_to_directory>
```

## Functionality

- Reads text, markdown, and document files.
- Semantically chunks the text into overlapping paragraphs.
- Calls Ollama to retrieve embeddings.
- Saves the data to SQLite (or ChromaDB) memory.
