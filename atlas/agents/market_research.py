from typing import Dict, Any
from atlas.agents.base import BaseAgent

class MarketResearchAgent(BaseAgent):
    """
    Analyzes the book topic and description to define audience, mission, and transformation.
    """
    def analyze(self, topic: str, description: str) -> Dict[str, Any]:
        self.logger.info(f"Running market research on topic: {topic}")
        prompt = self.prompt_loader.render(
            "market_research",
            book_topic=topic,
            book_description=description
        )
        
        # Schema for structured output
        schema = {
            "type": "object",
            "properties": {
                "audience": {"type": "string"},
                "mission": {"type": "string"},
                "transformation": {"type": "string"},
                "market_gaps": {
                    "type": "array",
                    "items": {"type": "string"}
                }
            },
            "required": ["audience", "mission", "transformation", "market_gaps"]
        }
        
        result = self.model.generate_structured(prompt, schema)
        self.logger.info("Market research analysis complete.")
        return result

    def generate_bible(self, audience: str, transformation: str) -> Dict[str, Any]:
        self.logger.info("Generating Book Bible specifications.")
        prompt = self.prompt_loader.render(
            "book_bible",
            audience=audience,
            transformation=transformation
        )
        
        schema = {
            "type": "object",
            "properties": {
                "voice": {"type": "string"},
                "tone": {"type": "string"},
                "writing_rules": {
                    "type": "array",
                    "items": {"type": "string"}
                },
                "forbidden_phrases": {
                    "type": "array",
                    "items": {"type": "string"}
                },
                "key_terminology": {
                    "type": "object",
                    "additionalProperties": {"type": "string"}
                },
                "formatting_standards": {"type": "string"}
            },
            "required": ["voice", "tone", "writing_rules", "forbidden_phrases", "key_terminology", "formatting_standards"]
        }
        
        result = self.model.generate_structured(prompt, schema)
        self.logger.info("Book Bible generated.")
        return result
