from typing import Dict, Any, List
from atlas.agents.base import BaseAgent

class ConsistencyCheckerAgent(BaseAgent):
    """
    Checks draft sections for terminology conflicts and maintains the glossary index.
    """
    def check_section(self, draft: str, glossary: List[Dict[str, Any]]) -> Dict[str, Any]:
        self.logger.info("Running terminology and consistency check.")
        
        prompt = self.prompt_loader.render(
            "consistency_checker",
            draft=draft,
            glossary=glossary
        )
        
        schema = {
            "type": "object",
            "properties": {
                "violations": {
                    "type": "array",
                    "items": {"type": "string"}
                },
                "new_terms": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "term": {"type": "string"},
                            "definition": {"type": "string"}
                        },
                        "required": ["term", "definition"]
                    }
                }
            },
            "required": ["violations", "new_terms"]
        }
        
        result = self.model.generate_structured(prompt, schema, temperature=0.1)
        self.logger.info(f"Consistency check complete. Violations: {len(result.get('violations', []))}")
        return result
