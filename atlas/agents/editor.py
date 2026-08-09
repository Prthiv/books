from typing import Dict, Any
from atlas.agents.base import BaseAgent

class EditorAgent(BaseAgent):
    """
    Applies constructive feedback from reviewer, fact checker, and consistency editors.
    """
    def edit_section(
        self,
        draft: str,
        review: Dict[str, Any],
        fact_check: Dict[str, Any],
        consistency: Dict[str, Any]
    ) -> str:
        self.logger.info("Applying multi-agent feedback to draft.")
        
        prompt = self.prompt_loader.render(
            "editor",
            draft=draft,
            review=review,
            fact_check=fact_check,
            consistency=consistency
        )
        
        revised_draft = self.model.generate(
            prompt=prompt,
            system_prompt="You are a senior publishing editor. Revise the section draft to solve all reviewer and quality issues.",
            temperature=0.3
        )
        
        self.logger.info("Draft revised by editor.")
        return revised_draft
