from typing import Dict, Any, List
from atlas.agents.base import BaseAgent

class FactCheckerAgent(BaseAgent):
    """
    Verifies draft claims against reference texts and generates proper citations.
    """
    def check_section(self, draft: str, memories: List[Dict[str, Any]]) -> Dict[str, Any]:
        self.logger.info("Running fact checking on draft section.")
        
        prompt = self.prompt_loader.render(
            "fact_checker",
            draft=draft,
            memories=memories
        )
        
        schema = {
            "type": "object",
            "properties": {
                "contradictions": {
                    "type": "array",
                    "items": {"type": "string"}
                },
                "citations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "claim": {"type": "string"},
                            "source": {"type": "string"}
                        },
                        "required": ["claim", "source"]
                    }
                },
                "unverified_claims_flagged": {
                    "type": "array",
                    "items": {"type": "string"}
                }
            },
            "required": ["contradictions", "citations", "unverified_claims_flagged"]
        }
        
        result = self.model.generate_structured(prompt, schema, temperature=0.1)
        self.logger.info(f"Fact check complete. Contradictions found: {len(result.get('contradictions', []))}")
        return result
