from atlas.agents.base import BaseAgent

class ProofreaderAgent(BaseAgent):
    """
    Performs copyediting, fixing grammatical, typing, and formatting errors.
    Does not restructure or rewrite heavily; acts as the final gatekeeper.
    """
    def proofread(self, content: str) -> str:
        self.logger.info("Running proofreader on section content.")
        
        prompt = self.prompt_loader.render(
            "proofreader",
            content=content
        )
        
        polished = self.model.generate(
            prompt=prompt,
            system_prompt="You are a professional copyeditor. Polish grammar and flow without rewriting the core content.",
            temperature=0.1
        )
        
        self.logger.info("Proofreading complete.")
        return polished
