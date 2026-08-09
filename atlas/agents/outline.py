"""
Hierarchical outline generation for commercial-scale nonfiction books.

Why hierarchical (not one giant JSON call):
- Local 30B models reliably produce ~1–3k token structured outputs.
- A full 12×6 outline with detailed summaries is often 6–12k+ tokens and
  routinely hangs / times out under stream=false buffering.
- Chapter-level expansion keeps each call small, retryable, and resumable.
- Scales to 300-page books by adding more chapter expansion passes, not
  by growing a single completion.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from atlas.agents.base import BaseAgent
from atlas.config import OutlineSettings


ProgressCallback = Callable[[str], None]


CHAPTER_SKELETON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "chapters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "sequence_order": {"type": "integer"},
                    "summary": {"type": "string"},
                },
                "required": ["id", "title", "sequence_order", "summary"],
            },
        },
    },
    "required": ["title", "chapters"],
}

CHAPTER_EXPAND_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "title": {"type": "string"},
        "sequence_order": {"type": "integer"},
        "summary": {"type": "string"},
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "sequence_order": {"type": "integer"},
                    "summary": {"type": "string"},
                },
                "required": ["id", "title", "sequence_order", "summary"],
            },
        },
    },
    "required": ["id", "title", "sequence_order", "summary", "sections"],
}


class OutlineAgent(BaseAgent):
    """
    Generates production outlines via hierarchical LLM passes:
      1) Chapter skeleton (titles + summaries)
      2) Per-chapter section expansion
    """

    def generate_outline(
        self,
        title: str,
        audience: str,
        transformation: str,
        voice: str,
        *,
        target_chapters: int = 11,
        target_word_count: int = 50000,
        settings: Optional[OutlineSettings] = None,
        on_progress: Optional[ProgressCallback] = None,
        on_checkpoint: Optional[Callable[[Dict[str, Any]], None]] = None,
        existing_partial: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        cfg = settings or OutlineSettings()
        target_chapters = max(cfg.min_chapters, min(cfg.max_chapters, target_chapters))
        notify = on_progress or (lambda _msg: None)
        checkpoint = on_checkpoint or (lambda _outline: None)

        self.logger.info(
            "Generating hierarchical outline for '%s' (%s chapters, ~%s words)",
            title,
            target_chapters,
            target_word_count,
        )

        if existing_partial and existing_partial.get("chapters"):
            skeleton = existing_partial
            done = sum(1 for c in skeleton["chapters"] if c.get("sections"))
            notify(
                f"Resuming outline expansion "
                f"({done}/{len(skeleton['chapters'])} chapters already expanded)..."
            )
        else:
            notify(f"Phase 1/2: Designing {target_chapters}-chapter skeleton...")
            skeleton = self._generate_skeleton(
                title=title,
                audience=audience,
                transformation=transformation,
                voice=voice,
                target_chapters=target_chapters,
                target_word_count=target_word_count,
                settings=cfg,
            )
            checkpoint(skeleton)

        chapters_out: List[Dict[str, Any]] = []
        remaining = list(skeleton.get("chapters", []))
        toc_brief = self._toc_brief(remaining)
        total = len(remaining)

        for idx, chapter in enumerate(remaining, start=1):
            if chapter.get("sections") and self._valid_section_count(
                chapter["sections"], cfg
            ):
                chapters_out.append(self._normalize_chapter(chapter, idx, cfg))
                notify(f"Phase 2/2: Chapter {idx}/{total} already complete — skipping.")
            else:
                notify(
                    f"Phase 2/2: Expanding chapter {idx}/{total} "
                    f"'{chapter.get('title', '')}'..."
                )
                expanded = self._expand_chapter(
                    chapter=chapter,
                    book_title=skeleton.get("title") or title,
                    audience=audience,
                    transformation=transformation,
                    voice=voice,
                    toc_brief=toc_brief,
                    settings=cfg,
                )
                chapters_out.append(expanded)

            # Persist completed + still-pending chapters for crash resume
            pending = remaining[idx:]
            checkpoint(
                {
                    "title": skeleton.get("title") or title,
                    "chapters": chapters_out + pending,
                }
            )

        result = {
            "title": skeleton.get("title") or title,
            "chapters": chapters_out,
        }
        self._validate_full_outline(result, cfg, target_chapters)
        self.logger.info("Hierarchical outline generation complete.")
        notify("Outline generation complete.")
        return result

    def _generate_skeleton(
        self,
        title: str,
        audience: str,
        transformation: str,
        voice: str,
        target_chapters: int,
        target_word_count: int,
        settings: OutlineSettings,
    ) -> Dict[str, Any]:
        prompt = self.prompt_loader.render(
            "outline_skeleton",
            title=title,
            audience=audience,
            transformation=transformation,
            voice=voice,
            target_chapters=target_chapters,
            min_chapters=settings.min_chapters,
            max_chapters=min(settings.max_chapters, target_chapters + 1),
            target_word_count=target_word_count,
            est_pages=max(1, target_word_count // 350),
        )

        last_error: Optional[Exception] = None
        for attempt in range(1, 4):
            try:
                result = self.model.generate_structured(
                    prompt,
                    CHAPTER_SKELETON_SCHEMA,
                    max_tokens=settings.skeleton_max_tokens,
                )
                chapters = result.get("chapters") or []
                if not (settings.min_chapters <= len(chapters) <= settings.max_chapters):
                    # Soft clamp: if close, accept; else retry
                    if abs(len(chapters) - target_chapters) > 2:
                        raise RuntimeError(
                            f"Skeleton chapter count {len(chapters)} outside target "
                            f"~{target_chapters} (allowed {settings.min_chapters}–"
                            f"{settings.max_chapters})."
                        )
                # Normalize ids / ordering
                normalized = []
                for i, ch in enumerate(chapters, start=1):
                    normalized.append(
                        {
                            "id": ch.get("id") or f"ch{i}",
                            "title": ch.get("title") or f"Chapter {i}",
                            "sequence_order": i,
                            "summary": ch.get("summary") or "",
                        }
                    )
                result["chapters"] = normalized
                result["title"] = result.get("title") or title
                return result
            except Exception as e:
                last_error = e
                self.logger.warning("Skeleton attempt %s failed: %s", attempt, e)

        raise RuntimeError(f"Failed to generate outline skeleton: {last_error}") from last_error

    def _expand_chapter(
        self,
        chapter: Dict[str, Any],
        book_title: str,
        audience: str,
        transformation: str,
        voice: str,
        toc_brief: str,
        settings: OutlineSettings,
    ) -> Dict[str, Any]:
        prompt = self.prompt_loader.render(
            "outline_chapter_expand",
            book_title=book_title,
            audience=audience,
            transformation=transformation,
            voice=voice,
            toc_brief=toc_brief,
            chapter_id=chapter.get("id"),
            chapter_title=chapter.get("title"),
            chapter_order=chapter.get("sequence_order"),
            chapter_summary=chapter.get("summary"),
            min_sections=settings.min_sections_per_chapter,
            max_sections=settings.max_sections_per_chapter,
        )

        last_error: Optional[Exception] = None
        for attempt in range(1, 4):
            try:
                result = self.model.generate_structured(
                    prompt,
                    CHAPTER_EXPAND_SCHEMA,
                    max_tokens=settings.chapter_expand_max_tokens,
                )
                order = int(chapter.get("sequence_order") or 1)
                return self._normalize_chapter(result, order, settings)
            except Exception as e:
                last_error = e
                self.logger.warning(
                    "Chapter expand attempt %s for %s failed: %s",
                    attempt,
                    chapter.get("id"),
                    e,
                )

        raise RuntimeError(
            f"Failed to expand chapter '{chapter.get('title')}': {last_error}"
        ) from last_error

    def _normalize_chapter(
        self,
        chapter: Dict[str, Any],
        expected_order: int,
        settings: OutlineSettings,
    ) -> Dict[str, Any]:
        sections_in = chapter.get("sections") or []
        if not self._valid_section_count(sections_in, settings):
            raise RuntimeError(
                f"Chapter {expected_order} must contain "
                f"{settings.min_sections_per_chapter}–{settings.max_sections_per_chapter} "
                f"sections. Got {len(sections_in)}."
            )

        ch_id = chapter.get("id") or f"ch{expected_order}"
        sections = []
        for i, sec in enumerate(sections_in, start=1):
            sections.append(
                {
                    "id": sec.get("id") or f"{ch_id}_sec{i}",
                    "title": sec.get("title") or f"Section {i}",
                    "sequence_order": i,
                    "summary": sec.get("summary") or "",
                }
            )

        return {
            "id": ch_id,
            "title": chapter.get("title") or f"Chapter {expected_order}",
            "sequence_order": expected_order,
            "summary": chapter.get("summary") or "",
            "sections": sections,
        }

    @staticmethod
    def _valid_section_count(sections: List[Any], settings: OutlineSettings) -> bool:
        n = len(sections)
        return settings.min_sections_per_chapter <= n <= settings.max_sections_per_chapter

    @staticmethod
    def _toc_brief(chapters: List[Dict[str, Any]]) -> str:
        lines = []
        for ch in chapters:
            lines.append(
                f"{ch.get('sequence_order')}. {ch.get('title')} — {ch.get('summary', '')[:180]}"
            )
        return "\n".join(lines)

    def _validate_full_outline(
        self,
        outline: Dict[str, Any],
        settings: OutlineSettings,
        target_chapters: int,
    ) -> None:
        chapters = outline.get("chapters") or []
        if not (settings.min_chapters <= len(chapters) <= settings.max_chapters):
            raise RuntimeError(
                f"Outline must contain {settings.min_chapters}–{settings.max_chapters} "
                f"chapters. Got {len(chapters)} (target {target_chapters})."
            )
        for expected_order, chapter in enumerate(chapters, start=1):
            if chapter.get("sequence_order") != expected_order:
                raise RuntimeError(
                    f"Chapter ordering error. Expected sequence_order={expected_order}, "
                    f"got {chapter.get('sequence_order')}."
                )
            sections = chapter.get("sections") or []
            if not self._valid_section_count(sections, settings):
                raise RuntimeError(
                    f"Chapter {expected_order} ('{chapter.get('title')}') "
                    f"must contain {settings.min_sections_per_chapter}–"
                    f"{settings.max_sections_per_chapter} sections. Got {len(sections)}."
                )
