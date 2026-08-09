from typing import Any, Dict, List

from atlas.agents.base import BaseAgent


class WriterAgent(BaseAgent):
    """
    Drafts a book section under styling and memory constraints.
    Does NOT edit or critique; strictly generates high-quality draft sections.
    """

    def write_section(
        self,
        bible: Dict[str, Any],
        outline_context: str,
        chapter_summary: str,
        section_title: str,
        section_summary: str,
        memories: List[Dict[str, Any]],
        *,
        prior_context: str = "",
        section_min_words: int = 800,
        section_max_words: int = 1500,
    ) -> str:
        self.logger.info("Writing section: '%s'", section_title)

        prompt = self.prompt_loader.render(
            "writer",
            bible=bible,
            outline_context=outline_context,
            chapter_summary=chapter_summary,
            section_title=section_title,
            section_summary=section_summary,
            memories=memories,
            prior_context=prior_context,
            section_min_words=section_min_words,
            section_max_words=section_max_words,
        )

        draft = self.model.generate(
            prompt=prompt,
            system_prompt="You are a professional author writing a commercial nonfiction book.",
            temperature=0.7,
            max_tokens=section_max_words * 2,
        )

        self.logger.info(
            "Draft written for section: '%s'. Word count: %s",
            section_title,
            len(draft.split()),
        )
        return draft
