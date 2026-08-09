import os
import json
from typing import Dict, Any, List

from atlas.memory.manager import MemoryManager

class MarkdownExporter:
    """
    Compiles individual markdown sections into a single complete book file.
    Appends Table of Contents, Glossary, and Citations bibliography.
    """
    def __init__(self, memory_manager: MemoryManager):
        self.mem = memory_manager

    def compile_book(self) -> str:
        """
        Gathers all written chapters and sections, sorts them, and compiles
        the complete manuscript with TOC, Glossary, and References.
        """
        chapters = self.mem.db.get_all_chapters()
        bible = self.mem.db.get_entire_bible()
        
        title = self.mem.db.get_metadata("book_title", "Atlas Generated Book")
        
        # Build front matter
        manuscript = []
        manuscript.append(f"# {title}\n")
        
        if "audience" in bible:
            manuscript.append(f"**Target Audience:** {self.mem.db.get_metadata('audience_summary', '')}\n")
        if "mission" in bible:
            manuscript.append(f"**Book Mission:** {self.mem.db.get_metadata('mission_statement', '')}\n")
        manuscript.append("\n---\n\n## Table of Contents\n")
        
        # TOC items
        for ch in chapters:
            manuscript.append(f"- [{ch['title']}](#{ch['id']})")
            sections = self.mem.db.get_sections_for_chapter(ch["id"])
            for sec in sections:
                manuscript.append(f"  - [{sec['title']}](#{sec['id']})")
        manuscript.append("\n---\n")

        # Compile chapter contents
        for ch in chapters:
            manuscript.append(f"\n<a name=\"{ch['id']}\"></a>\n# {ch['title']}\n")
            if ch.get("summary"):
                manuscript.append(f"*{ch['summary']}*\n\n")
                
            sections = self.mem.db.get_sections_for_chapter(ch["id"])
            for sec in sections:
                manuscript.append(f"\n<a name=\"{sec['id']}\"></a>\n## {sec['title']}\n")
                
                # Check if section content exists
                content = sec.get("content", "")
                if content:
                    manuscript.append(content.strip() + "\n")
                else:
                    manuscript.append("*[Draft Pending]*\n")
                    
        # Append Glossary
        glossary = self.mem.db.get_glossary()
        if glossary:
            manuscript.append("\n---\n\n## Glossary\n")
            for term in glossary:
                manuscript.append(f"**{term['term']}**: {term['definition']}\n")
                if term.get("context"):
                    manuscript.append(f"  *Usage Context: {term['context']}*\n")
                manuscript.append("\n")

        # Append Citations
        citations = self.mem.db.get_citations()
        if citations:
            manuscript.append("\n---\n\n## References & Citations\n")
            for idx, cit in enumerate(citations, 1):
                manuscript.append(f"[{idx}] Claim: \"*{cit['claim']}*\" - Source: **{cit['citation_source']}**\n")
            manuscript.append("\n")

        return "\n".join(manuscript)

    def export(self, output_path: str) -> str:
        """
        Compiles and writes the book draft to disk.
        """
        content = self.compile_book()
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
        return output_path
