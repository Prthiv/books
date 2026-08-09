import logging
from abc import ABC
from typing import Any

from atlas.models.ollama import OllamaModel
from atlas.prompts.loader import PromptLoader

class BaseAgent(ABC):
    """
    Abstract base class for all Atlas agents.
    Provides standard access to models, prompt loaders, and logging.
    """
    def __init__(self, model: OllamaModel, prompt_loader: PromptLoader):
        self.model = model
        self.prompt_loader = prompt_loader
        self.logger = logging.getLogger(f"atlas.agents.{self.__class__.__name__.lower()}")
