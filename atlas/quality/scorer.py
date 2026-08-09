import re
from typing import Dict, Any, List
from atlas.models.ollama import OllamaModel

class QualityScorer:
    """
    Evaluates section drafts programmatically and via LLM-based rubric grading.
    """
    def __init__(self, model: OllamaModel, default_threshold: float = 80.0):
        self.model = model
        self.default_threshold = default_threshold

    def calculate_readability(self, text: str) -> Dict[str, Any]:
        """
        Estimates readability metrics (syllables, words, sentences) programmatically.
        Flesch-Kincaid Reading Ease approximation:
        206.835 - 1.015 * (total_words / total_sentences) - 84.6 * (total_syllables / total_words)
        """
        words = re.findall(r'\b\w+\b', text)
        sentences = re.split(r'[.!?]+', text)
        sentences = [s for s in sentences if s.strip()]

        total_words = len(words)
        total_sentences = len(sentences) or 1

        # Simple syllable estimation helper
        def count_syllables(word: str) -> int:
            word = word.lower()
            count = 0
            vowels = "aeiouy"
            if not word:
                return 0
            if word[0] in vowels:
                count += 1
            for index in range(1, len(word)):
                if word[index] in vowels and word[index - 1] not in vowels:
                    count += 1
            if word.endswith("e"):
                count -= 1
            if count == 0:
                count = 1
            return count

        total_syllables = sum(count_syllables(w) for w in words)
        
        words_per_sentence = total_words / total_sentences
        syllables_per_word = total_syllables / (total_words or 1)

        flesch_score = 206.835 - 1.015 * words_per_sentence - 84.6 * syllables_per_word
        flesch_score = max(0.0, min(100.0, flesch_score))

        return {
            "word_count": total_words,
            "sentence_count": total_sentences,
            "flesch_reading_ease": round(flesch_score, 2),
            "avg_sentence_length": round(words_per_sentence, 2)
        }

    def evaluate_llm_rubric(self, title: str, content: str) -> Dict[str, Any]:
        """
        Invokes Ollama to score a draft on quality dimensions.
        """
        prompt = f"""
You are a senior publishing Editor. Review the following book section text against our quality standards.
Section Title: {title}
Content:
{content}

Grade the content on these dimensions (from 1.0 to 10.0, where 10.0 is flawless publication grade):
1. Flow (transitions and structural progression)
2. Originality (informative, lack of repetitive concepts)
3. Readability (clearness and sentence structures)
4. Practicality (gives real-world instructions and concrete value)
5. Engagement (keeps the reader interested)
6. Vocabulary (rich and descriptive, no AI generic filler words)
7. Scientific Correctness (accuracy, logic, credibility)
8. Consistency (aligns internally)

Provide a detailed review text and output a JSON format object matching this schema:
{{
  "grades": {{
    "flow": 8.5,
    "originality": 8.0,
    "readability": 9.0,
    "practicality": 7.5,
    "engagement": 8.0,
    "vocabulary": 8.5,
    "correctness": 9.0,
    "consistency": 9.5
  }},
  "overall_score": 85.0,
  "summary": "Detailed commentary explaining the scores."
}}
"""
        schema = {
            "type": "object",
            "properties": {
                "grades": {
                    "type": "object",
                    "properties": {
                        "flow": {"type": "number"},
                        "originality": {"type": "number"},
                        "readability": {"type": "number"},
                        "practicality": {"type": "number"},
                        "engagement": {"type": "number"},
                        "vocabulary": {"type": "number"},
                        "correctness": {"type": "number"},
                        "consistency": {"type": "number"}
                    },
                    "required": ["flow", "originality", "readability", "practicality", "engagement", "vocabulary", "correctness", "consistency"]
                },
                "overall_score": {"type": "number"},
                "summary": {"type": "string"}
            },
            "required": ["grades", "overall_score", "summary"]
        }
        
        try:
            return self.model.generate_structured(prompt, schema, temperature=0.1)
        except Exception as e:
            # Safe fallback if JSON structure fails
            return {
                "grades": {k: 7.0 for k in ["flow", "originality", "readability", "practicality", "engagement", "vocabulary", "correctness", "consistency"]},
                "overall_score": 70.0,
                "summary": f"Failed to grade dynamically due to connection/parse error: {e}"
            }

    def score_section(self, title: str, content: str, threshold: float | None = None) -> Dict[str, Any]:
        """
        Combines readability scoring and LLM rubric to decide if section is approved.
        """
        limit = threshold if threshold is not None else self.default_threshold
        readability = self.calculate_readability(content)
        rubric = self.evaluate_llm_rubric(title, content)

        overall_score = rubric.get("overall_score", 0.0)
        approved = overall_score >= limit

        return {
            "approved": approved,
            "overall_score": overall_score,
            "threshold_required": limit,
            "readability": readability,
            "rubric": rubric.get("grades", {}),
            "comments": rubric.get("summary", "")
        }

