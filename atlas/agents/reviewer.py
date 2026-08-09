from typing import Dict, Any
from atlas.agents.base import BaseAgent

class ReviewerAgent(BaseAgent):
    """
    Critiques text drafts, assigning scores and flags for cliches/flow issues.
    """
    def review_section(self, section_title: str, draft: str) -> Dict[str, Any]:
        self.logger.info(f"Reviewing draft section: '{section_title}'")
        
        prompt = self.prompt_loader.render(
            "reviewer",
            section_title=section_title,
            draft=draft
        )
        
        schema = {
            "type": "object",
            "properties": {
                "score": {"type": "integer"},
                "cliches_found": {
                    "type": "array",
                    "items": {"type": "string"}
                },
                "critique": {"type": "string"},
                "recommended_edits": {
                    "type": "array",
                    "items": {"type": "string"}
                }
            },
            "required": ["score", "cliches_found", "critique", "recommended_edits"]
        }
        
        result = self.model.generate_structured(prompt, schema, temperature=0.1)
        self.logger.info(f"Review complete. Score: {result.get('score')}/100")
        return result
