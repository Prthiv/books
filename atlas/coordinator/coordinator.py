"""
WorkflowCoordinator — state machine for Atlas Publishing OS.

Production path:
  market research → book bible → hierarchical outline → section write loop → export

Configuration is loaded from configs/atlas_config.yaml + books/<Name>/book.yaml.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
from typing import Any, Dict, List, Optional

from atlas.agents.consistency import ConsistencyCheckerAgent
from atlas.agents.editor import EditorAgent
from atlas.agents.fact_checker import FactCheckerAgent
from atlas.agents.market_research import MarketResearchAgent
from atlas.agents.outline import OutlineAgent
from atlas.agents.proofreader import ProofreaderAgent
from atlas.agents.reviewer import ReviewerAgent
from atlas.agents.writer import WriterAgent
from atlas.config import AtlasConfig, load_atlas_config
from atlas.exporters.docx import DocxExporter
from atlas.exporters.epub import EpubExporter
from atlas.exporters.markdown import MarkdownExporter
from atlas.exporters.pdf import PdfExporter
from atlas.memory.manager import MemoryManager
from atlas.models.ollama import OllamaModel
from atlas.prompts.loader import PromptLoader
from atlas.quality.scorer import QualityScorer

logger = logging.getLogger("atlas.coordinator")


class WorkflowCoordinator:
    """
    State machine coordinator that orchestrates the book writing process.
    Supports granular CLI step execution and fully autonomous write-and-review loops.
    """

    def __init__(
        self,
        book_dir: str,
        model_name: Optional[str] = None,
        base_url: Optional[str] = None,
        config: Optional[AtlasConfig] = None,
    ):
        self.book_dir = os.path.abspath(book_dir)
        os.makedirs(self.book_dir, exist_ok=True)

        self.config = config or load_atlas_config(self.book_dir)
        o = self.config.ollama

        resolved_model = model_name or o.model_name
        resolved_url = base_url or o.base_url

        self.model = OllamaModel(
            model_name=resolved_model,
            base_url=resolved_url,
            context_size=o.context_size,
            timeout=o.read_timeout,
            max_retries=o.max_retries,
            connect_timeout=o.connect_timeout,
            read_timeout=o.read_timeout,
            write_timeout=o.write_timeout,
            pool_timeout=o.pool_timeout,
            embed_model=o.embed_model,
            structured_retries=o.structured_retries,
            prefer_streaming=o.prefer_streaming,
            native_json_schema=o.native_json_schema,
            structured_temperature=o.structured_temperature,
        )

        self.prompt_loader = PromptLoader()
        self.mem = MemoryManager(self.book_dir, self.model)

        self.market_research_agent = MarketResearchAgent(self.model, self.prompt_loader)
        self.outline_agent = OutlineAgent(self.model, self.prompt_loader)
        self.writer_agent = WriterAgent(self.model, self.prompt_loader)
        self.reviewer_agent = ReviewerAgent(self.model, self.prompt_loader)
        self.fact_checker_agent = FactCheckerAgent(self.model, self.prompt_loader)
        self.consistency_agent = ConsistencyCheckerAgent(self.model, self.prompt_loader)
        self.editor_agent = EditorAgent(self.model, self.prompt_loader)
        self.proofreader_agent = ProofreaderAgent(self.model, self.prompt_loader)
        self.quality_scorer = QualityScorer(self.model)

        self.progress_file = os.path.join(self.book_dir, "progress.json")
        self.outline_partial_file = os.path.join(self.book_dir, "outline_partial.json")
        self.load_progress()

    def load_progress(self) -> None:
        if os.path.exists(self.progress_file):
            with open(self.progress_file, "r", encoding="utf-8") as f:
                self.progress = json.load(f)
        else:
            self.progress = {
                "book_title": os.path.basename(self.book_dir),
                "stage": "init",
                "current_chapter_idx": 0,
                "current_section_idx": 0,
                "completed_chapters": [],
                "completed_sections": [],
                "status": "pending",
            }
            self.save_progress()

    def save_progress(self) -> None:
        with open(self.progress_file, "w", encoding="utf-8") as f:
            json.dump(self.progress, f, indent=2)

        self.mem.db.save_checkpoint("workflow_state", self.progress)
        self.mem.db.set_metadata("workflow_stage", self.progress["stage"])
        self._git_commit(f"Workflow checkpoint: stage {self.progress['stage']}")

    def _git_commit(self, message: str) -> None:
        try:
            git_check = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                capture_output=True,
                text=True,
                cwd=self.book_dir,
            )
            if git_check.returncode == 0:
                subprocess.run(["git", "add", "."], cwd=self.book_dir)
                subprocess.run(
                    ["git", "commit", "-m", f"[atlas] coordinator: {message}"],
                    cwd=self.book_dir,
                )
        except Exception:
            pass

    def _save_outline_partial(self, outline: Dict[str, Any]) -> None:
        with open(self.outline_partial_file, "w", encoding="utf-8") as f:
            json.dump(outline, f, indent=2)

    def _load_outline_partial(self) -> Optional[Dict[str, Any]]:
        if not os.path.isfile(self.outline_partial_file):
            return None
        with open(self.outline_partial_file, "r", encoding="utf-8") as f:
            return json.load(f)

    # --- Workflow actions -------------------------------------------------

    def run_market_research(self, topic: str, description: str) -> None:
        if self.progress["stage"] not in ["init", "research"]:
            logger.info("Market research already executed. Skipping.")
            return

        print(f"[*] Analyzing target demographic for topic: {topic}...")
        analysis = self.market_research_agent.analyze(topic, description)

        self.mem.db.set_metadata("book_title", topic)
        self.mem.db.set_metadata("audience_summary", analysis["audience"])
        self.mem.db.set_metadata("mission_statement", analysis["mission"])
        self.mem.db.set_metadata("transformation_promise", analysis["transformation"])
        self.mem.db.set_metadata("market_gaps", analysis["market_gaps"])
        self.mem.db.set_metadata(
            "target_word_count", str(self.config.target_word_count)
        )

        print("[*] Formulating publishing Style Guide & Brand Bible...")
        bible = self.market_research_agent.generate_bible(
            analysis["audience"],
            analysis["transformation"],
        )

        for k, v in bible.items():
            if isinstance(v, (list, dict)):
                self.mem.db.save_bible_field(k, json.dumps(v))
            else:
                self.mem.db.save_bible_field(k, str(v))

        glossary_terms = bible.get("key_terminology", {})
        for term, val in glossary_terms.items():
            self.mem.db.save_glossary_term(term, val, "Book Bible setup")

        self.progress["stage"] = "market_analysis"
        self.save_progress()
        print("[+] Market research and style guides written successfully.")

    def generate_outline(self) -> None:
        """
        Hierarchical outline generation with checkpointing.

        Allows resume after interruption: skeleton + expanded chapters are
        persisted to outline_partial.json after each chapter expand pass.
        """
        if self.progress["stage"] not in ("market_analysis", "outline_in_progress"):
            if self.progress["stage"] == "outline":
                print("[*] Outline already complete. Skipping.")
                return
            print("[-] Market research must run before generating outline.")
            return

        title = self.mem.db.get_metadata("book_title")
        audience = self.mem.db.get_metadata("audience_summary")
        transformation = self.mem.db.get_metadata("transformation_promise")
        voice = self.mem.db.get_bible_field("voice") or "Formal and informative"
        target_word_count = self.config.target_word_count
        target_chapters = self.config.compute_chapter_target()

        self.progress["stage"] = "outline_in_progress"
        self.save_progress()

        print(
            f"[*] Hierarchical outline for '{title}' "
            f"(~{target_chapters} chapters, target {target_word_count:,} words)..."
        )

        partial = self._load_outline_partial()

        def on_progress(msg: str) -> None:
            print(f"    {msg}")

        outline = self.outline_agent.generate_outline(
            title,
            audience,
            transformation,
            voice,
            target_chapters=target_chapters,
            target_word_count=target_word_count,
            settings=self.config.outline,
            on_progress=on_progress,
            on_checkpoint=self._save_outline_partial,
            existing_partial=partial if partial and partial.get("chapters") else None,
        )

        for ch in outline.get("chapters", []):
            self.mem.db.save_chapter(
                id_=ch["id"],
                title=ch["title"],
                sequence_order=ch["sequence_order"],
                summary=ch["summary"],
            )
            self.mem.add_chapter_summary_memory(ch["id"], ch["title"], ch["summary"])
            for sec in ch.get("sections", []):
                self.mem.db.save_section(
                    id_=sec["id"],
                    chapter_id=ch["id"],
                    title=sec["title"],
                    sequence_order=sec["sequence_order"],
                    summary=sec["summary"],
                    status="pending",
                )

        outline_path = os.path.join(self.book_dir, "outline.md")
        with open(outline_path, "w", encoding="utf-8") as f:
            f.write(f"# Outline: {title}\n\n")
            for ch in outline.get("chapters", []):
                f.write(f"## Chapter {ch['sequence_order']}: {ch['title']}\n")
                f.write(f"*{ch['summary']}*\n\n")
                for sec in ch.get("sections", []):
                    f.write(
                        f"- Section {sec['sequence_order']}: {sec['title']} "
                        f"({sec['summary']})\n"
                    )
                f.write("\n")

        self._save_outline_partial(outline)
        self.progress["stage"] = "outline"
        self.save_progress()
        print(
            f"[+] Outlining complete. Created "
            f"file:///E:/book/books/{os.path.basename(self.book_dir)}/outline.md"
        )

    def run_writing_phase(self, autonomous: bool = False, max_sections: int = 1) -> None:
        if self.progress["stage"] not in ["outline", "write_loop"]:
            print("[-] Outline must be completed before writing.")
            return

        self.progress["stage"] = "write_loop"
        self.save_progress()

        chapters = self.mem.db.get_all_chapters()
        sections_written_count = 0

        for ch in chapters:
            sections = self.mem.db.get_sections_for_chapter(ch["id"])
            for sec in sections:
                if sec["status"] == "final":
                    continue
                if not autonomous and sections_written_count >= max_sections:
                    print(
                        f"[*] Stopping run. Completed {sections_written_count} section drafts."
                    )
                    return
                self._process_single_section(ch, sec)
                sections_written_count += 1

        all_finished = True
        for ch in chapters:
            for s in self.mem.db.get_sections_for_chapter(ch["id"]):
                if s["status"] != "final":
                    all_finished = False
                    break

        if all_finished:
            self.progress["stage"] = "completed"
            self.save_progress()
            print("[+] ALL CHAPTER SECTIONS FINALIZED!")

    def _build_prior_context(self, ch: Dict[str, Any], sec: Dict[str, Any]) -> str:
        """Thin continuity context from prior finalized sections + related chapter summaries."""
        parts: List[str] = []

        # Neighboring section summaries in the same chapter
        for sibling in self.mem.db.get_sections_for_chapter(ch["id"]):
            if sibling["sequence_order"] >= sec["sequence_order"]:
                break
            status = sibling.get("status")
            snippet = (sibling.get("content") or sibling.get("summary") or "")[:400]
            if snippet:
                label = "finalized" if status == "final" else "planned"
                parts.append(
                    f"- [{label}] {sibling['title']}: {snippet}"
                )

        # Vector chapter summaries for cross-chapter continuity
        related = self.mem.query_chapter_summaries(
            sec["summary"] or ch["summary"] or ch["title"],
            n_results=self.config.writing.continuity_summaries,
        )
        for mem in related:
            meta = mem.get("metadata") or {}
            if meta.get("chapter_id") == ch["id"]:
                continue
            parts.append(
                f"- Prior chapter '{meta.get('title', '?')}': {mem.get('text', '')[:300]}"
            )

        return "\n".join(parts)

    def _process_single_section(self, ch: Dict[str, Any], sec: Dict[str, Any]) -> None:
        print("\n=======================================================")
        print(f"[*] PROCESSING: Chapter '{ch['title']}' -> Section '{sec['title']}'")
        print("=======================================================")

        raw_bible = self.mem.db.get_entire_bible()
        bible = {
            "voice": raw_bible.get("voice", "Clear and professional"),
            "tone": raw_bible.get("tone", "Authoritative"),
            "writing_rules": json.loads(raw_bible.get("writing_rules", "[]")),
            "forbidden_phrases": json.loads(raw_bible.get("forbidden_phrases", "[]")),
            "formatting_standards": raw_bible.get(
                "formatting_standards", "Markdown formatting"
            ),
        }

        memories = self.mem.query_knowledge(
            sec["summary"], n_results=self.config.writing.knowledge_results
        )
        prior_context = self._build_prior_context(ch, sec)

        # Full TOC thin view for outline awareness
        toc_lines = []
        for c in self.mem.db.get_all_chapters():
            toc_lines.append(f"Ch{c['sequence_order']}: {c['title']}")
        outline_context = (
            "BOOK TOC:\n"
            + "\n".join(toc_lines)
            + f"\n\nCurrent: Chapter {ch['sequence_order']}: {ch['title']}\n"
            + f"Section {sec['sequence_order']}: {sec['title']} ({sec['summary']})"
        )

        print("[*] Writer Agent generating section content...")
        draft = self.writer_agent.write_section(
            bible=bible,
            outline_context=outline_context,
            chapter_summary=ch["summary"],
            section_title=sec["title"],
            section_summary=sec["summary"],
            memories=memories,
            prior_context=prior_context,
            section_min_words=self.config.writing.section_min_words,
            section_max_words=self.config.writing.section_max_words,
        )

        tries = 0
        max_tries = self.config.quality.max_editor_iterations
        threshold = self.config.quality.score_threshold
        score = 0.0
        fact_check: Dict[str, Any] = {"contradictions": [], "citations": []}
        consistency: Dict[str, Any] = {"violations": [], "new_terms": []}

        while tries < max_tries:
            tries += 1
            print(f"[*] Running quality evaluation check (Iteration {tries}/{max_tries})...")

            review = self.reviewer_agent.review_section(sec["title"], draft)
            score = review["score"]
            print(f"    - Reviewer Score: {score}/100")

            fact_check = self.fact_checker_agent.check_section(draft, memories)
            print(
                f"    - Fact Checker contradictions flagged: "
                f"{len(fact_check['contradictions'])}"
            )

            glossary = self.mem.db.get_glossary()
            consistency = self.consistency_agent.check_section(draft, glossary)
            print(f"    - Consistency violations: {len(consistency['violations'])}")

            if (
                score >= threshold
                and len(fact_check["contradictions"]) == 0
                and len(consistency["violations"]) == 0
            ):
                print("[+] Section quality parameters met. Proceeding to Proofreader.")
                break

            if tries == max_tries:
                print(
                    "[!] Reached maximum editor iterations. "
                    "Accepting current draft despite quality warnings."
                )
                break

            print(
                "[*] Quality scores below limits or errors flagged. Editor revising draft..."
            )
            draft = self.editor_agent.edit_section(
                draft=draft,
                review=review,
                fact_check=fact_check,
                consistency=consistency,
            )

        print("[*] Proofreader Agent copyediting section...")
        final_text = self.proofreader_agent.proofread(draft)

        for new_term in consistency.get("new_terms", []):
            self.mem.db.save_glossary_term(
                new_term["term"],
                new_term["definition"],
                f"Generated in {sec['title']}",
            )

        for cit in fact_check.get("citations", []):
            cit_id = hashlib.md5(
                f"{sec['id']}_{cit['claim']}".encode("utf-8")
            ).hexdigest()
            self.mem.db.add_citation(
                cit_id, sec["id"], cit["claim"], cit["source"], verified=True
            )

        self.mem.db.save_section(
            id_=sec["id"],
            chapter_id=ch["id"],
            title=sec["title"],
            sequence_order=sec["sequence_order"],
            content=final_text,
            summary=sec["summary"],
            status="final",
            quality_score=score,
            word_count=len(final_text.split()),
        )

        sec_filename = (
            f"chapter_{ch['sequence_order']}_section_{sec['sequence_order']}.md"
        )
        sec_filepath = os.path.join(self.book_dir, "chapters", sec_filename)
        with open(sec_filepath, "w", encoding="utf-8") as f:
            f.write(f"# {sec['title']}\n\n{final_text}\n")

        if sec["id"] not in self.progress["completed_sections"]:
            self.progress["completed_sections"].append(sec["id"])
        self.save_progress()
        print(
            f"[+] Final section written to "
            f"file:///E:/book/books/{os.path.basename(self.book_dir)}/chapters/{sec_filename}"
        )

    def compile_exports(self) -> None:
        print("[*] Gathering manuscript sections to compile formats...")
        chapters_data = []
        for ch in self.mem.db.get_all_chapters():
            sections_text = []
            for sec in self.mem.db.get_sections_for_chapter(ch["id"]):
                sections_text.append(f"## {sec['title']}\n\n{sec['content']}\n")
            chapters_data.append(
                {"title": ch["title"], "content": "\n".join(sections_text)}
            )

        book_title = self.mem.db.get_metadata("book_title", "Atlas Manuscript")

        md_exporter = MarkdownExporter(self.mem)
        md_path = os.path.join(self.book_dir, "exports", "manuscript.md")
        md_exporter.export(md_path)
        print(
            f"[+] Manuscript compiled as Markdown: "
            f"file:///E:/book/books/{os.path.basename(self.book_dir)}/exports/manuscript.md"
        )

        epub_exporter = EpubExporter(book_title)
        epub_path = os.path.join(self.book_dir, "exports", "manuscript.epub")
        epub_exporter.export(chapters_data, epub_path)
        print(
            f"[+] Manuscript compiled as EPUB: "
            f"file:///E:/book/books/{os.path.basename(self.book_dir)}/exports/manuscript.epub"
        )

        docx_exporter = DocxExporter(book_title)
        docx_path = os.path.join(self.book_dir, "exports", "manuscript.doc")
        docx_exporter.export(chapters_data, docx_path)
        print(
            f"[+] Manuscript compiled as Word Doc: "
            f"file:///E:/book/books/{os.path.basename(self.book_dir)}/exports/manuscript.doc"
        )

        pdf_exporter = PdfExporter(book_title)
        pdf_path = os.path.join(self.book_dir, "exports", "manuscript.html")
        pdf_exporter.export(chapters_data, pdf_path)
        print(
            f"[+] Manuscript compiled as Print-PDF HTML: "
            f"file:///E:/book/books/{os.path.basename(self.book_dir)}/exports/manuscript.html"
        )
