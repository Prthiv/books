import os
from jinja2 import Template
from typing import Dict, Any ,Optional

DEFAULT_PROMPTS = {
    "market_research": """
You are a top-tier publishing market analyst.
Analyze the following book idea:
Topic: {{ book_topic }}
Description: {{ book_description }}

Establish the following details:
1. Target Audience Demographics & Psychographics.
2. Core transformation promise (What will the reader learn/experience?).
3. Reading constraints, market gaps, and positioning.

Format the output strictly as a JSON object matching this schema:
{
  "audience": "detailed text describing audience",
  "mission": "one sentence book mission statement",
  "transformation": "the exact promise of the book",
  "market_gaps": ["gap 1", "gap 2"]
}
""",

    "book_bible": """
You are a senior publishing executive. Based on the target audience and book goals, design a style and brand bible.
Target Audience: {{ audience }}
Transformation Promise: {{ transformation }}

Define the writing style, tone constraints, formatting rules, a list of recurring core themes, and a list of forbidden cliché phrases.

Format the output strictly as a JSON object matching this schema:
{
  "voice": "Description of the voice",
  "tone": "Description of tone (e.g. conversational, authoritative)",
  "writing_rules": ["rule 1", "rule 2"],
  "forbidden_phrases": ["in conclusion", "it is crucial to", "delve deeper", "testament to"],
  "key_terminology": {"term1": "definition1"},
  "formatting_standards": "markdown rules"
}
""",

    "outline_skeleton": """
You are the Chief Publishing Architect for a major publishing house.

Design ONLY the chapter-level skeleton for a commercial nonfiction book.
Do NOT invent sections yet. Sections are expanded in a later pass.

BOOK INFORMATION
Title: {{ title }}
Audience: {{ audience }}
Transformation: {{ transformation }}
Voice: {{ voice }}
Target length: ~{{ target_word_count }} words (~{{ est_pages }} printed pages)

REQUIREMENTS
- Produce exactly {{ target_chapters }} chapters (acceptable range {{ min_chapters }}–{{ max_chapters }}).
- Each chapter needs: id, title, sequence_order, summary (2–4 sentences).
- Chapter 1 introduces the reader's problem and desired outcome.
- Middle chapters teach a complete, non-overlapping framework step by step.
- Final chapters cover advanced application, troubleshooting, maintenance, and an action plan.
- Every chapter must advance the promised transformation.
- Avoid repetitive or filler chapters.
- Cover the subject completely at chapter granularity.

Return ONLY valid JSON:
{
  "title": "Book Title",
  "chapters": [
    {
      "id": "ch1",
      "title": "Chapter Title",
      "sequence_order": 1,
      "summary": "2–4 sentence chapter summary."
    }
  ]
}
""",

    "outline_chapter_expand": """
You are the Chief Publishing Architect expanding ONE chapter into production-ready sections.

BOOK
Title: {{ book_title }}
Audience: {{ audience }}
Transformation: {{ transformation }}
Voice: {{ voice }}

FULL CHAPTER TOC (for continuity — do not rewrite other chapters):
{{ toc_brief }}

CHAPTER TO EXPAND
id: {{ chapter_id }}
title: {{ chapter_title }}
sequence_order: {{ chapter_order }}
summary: {{ chapter_summary }}

REQUIREMENTS
- Produce between {{ min_sections }} and {{ max_sections }} sections for THIS chapter only.
- Each section needs: id, title, sequence_order, summary (2–4 sentences).
- Section ids should look like "{{ chapter_id }}_sec1", "{{ chapter_id }}_sec2", ...
- Sections must progress logically inside the chapter.
- Do not duplicate topics already covered by other chapters in the TOC.
- Keep summaries concrete and actionable for a later Writer agent.

Return ONLY valid JSON for this chapter:
{
  "id": "{{ chapter_id }}",
  "title": "{{ chapter_title }}",
  "sequence_order": {{ chapter_order }},
  "summary": "chapter summary",
  "sections": [
    {
      "id": "{{ chapter_id }}_sec1",
      "title": "Section Title",
      "sequence_order": 1,
      "summary": "2–4 sentence section summary."
    }
  ]
}
""",

    # Legacy alias kept for any external callers; prefer hierarchical prompts above.
    "outline": """
You are the Chief Publishing Architect. Prefer hierarchical outline generation.
If you must emit a full outline, keep chapter and section summaries concise.

Title: {{ title }}
Audience: {{ audience }}
Transformation: {{ transformation }}
Voice: {{ voice }}

Return ONLY valid JSON with title and chapters[{id,title,sequence_order,summary,sections[{id,title,sequence_order,summary}]}].
Produce 10–12 chapters with 3–6 sections each.
""",

    "writer": """
You are a world-class nonfiction Author.
Your task is to write a highly engaging, informative, and authoritative book section.

BOOK BIBLE STYLE & VOICE:
- Voice: {{ bible.voice }}
- Tone: {{ bible.tone }}
- Rules: {{ bible.writing_rules | join(', ') }}
- Forbidden terms (NEVER use these): {{ bible.forbidden_phrases | join(', ') }}

BOOK DETAILS:
- Outline: {{ outline_context }}
- Chapter Summary: {{ chapter_summary }}
- Current Section: {{ section_title }} ({{ section_summary }})

RELEVANT KNOWLEDGE & MEMORIES:
{% if memories %}
{% for mem in memories %}
* {{ mem.text }} (Source: {{ mem.metadata }})
{% endfor %}
{% else %}
(No external memories. Rely on deep technical logic and standard knowledge.)
{% endif %}

{% if prior_context %}
CONTINUITY FROM EARLIER IN THE BOOK:
{{ prior_context }}
{% endif %}

WRITING GUIDELINES:
1. Write in a flowing, engaging style. Avoid AI jargon and dry exposition.
2. Provide concrete details, examples, and practical guidance.
3. Keep the text between {{ section_min_words | default(800) }} and {{ section_max_words | default(1500) }} words.
4. Output your draft in Markdown format. Use clear headings where necessary, but do NOT output standard chapter headings or duplicate titles. Write only the text content of the section.
5. If citing research, use bracketed numbers like [1], [2] matching the source.
6. Maintain continuity with earlier chapters; do not re-introduce concepts already covered unless briefly recalling them.

Generate the section text now:
""",

    "reviewer": """
You are a hyper-critical Peer Reviewer. Read the following draft section and critique it.
Section: {{ section_title }}
Draft Content:
{{ draft }}

Identify:
1. AI cliches (e.g. "delve", "testament", "tapestry", "in conclusion", "moreover").
2. Repetitive phrasing or weak sentence structures.
3. Lack of flow or poor transitions.
4. Areas where tone is dry or unengaging.

Assign a quality score from 1 to 100 (where 90+ is publication ready, and < 80 requires a rewrite).
Provide constructive rewrite requests.

Format the output strictly as a JSON object matching this schema:
{
  "score": 85,
  "cliches_found": ["cliche1", "cliche2"],
  "critique": "detailed review comments",
  "recommended_edits": ["actionable edit 1", "actionable edit 2"]
}
""",

    "fact_checker": """
You are an expert Fact Checker. Review this draft section and cross-reference it with the provided Knowledge Base sources.
Draft:
{{ draft }}

Knowledge base matches:
{% for mem in memories %}
* {{ mem.text }} (Source: {{ mem.metadata }})
{% endfor %}

Tasks:
1. Identify any claims that contradict the knowledge base or look speculative.
2. Extract verified claims and format citations.
3. Flag any potential hallucinated data or unsourced assertions.

Format the output strictly as a JSON object matching this schema:
{
  "contradictions": ["description of contradiction or flag"],
  "citations": [
    {
      "claim": "The exact sentence in the draft",
      "source": "Name of the supporting document/source"
    }
  ],
  "unverified_claims_flagged": ["suspicious claim that needs references"]
}
""",

    "consistency_checker": """
You are a Consistency Editor. Keep the book consistent.
Draft:
{{ draft }}

Glossary:
{% for term in glossary %}
* {{ term.term }}: {{ term.definition }}
{% endfor %}

Tasks:
1. Ensure all glossary terms are used correctly according to their definitions.
2. Check for contradictions with previous content or formatting standards.
3. Identify new key terminology introduced in this section that should be added to the glossary.

Format the output strictly as a JSON object matching this schema:
{
  "violations": ["violations of glossary usage or contradictions"],
  "new_terms": [
    {
      "term": "Term Name",
      "definition": "Definition candidate"
    }
  ]
}
""",

    "editor": """
You are a Principal Editor. Rewrite the section draft to incorporate the Reviewer's, Fact Checker's, and Consistency Editor's feedback.

Original Draft:
{{ draft }}

Reviewer Feedback:
- Score: {{ review.score }}
- Critique: {{ review.critique }}
- Recommended edits: {{ review.recommended_edits | join(', ') }}

Fact Checker Flags:
- Unverified/Contradicted: {{ fact_check.contradictions | join(', ') }}

Consistency Violations:
- Violations: {{ consistency.violations | join(', ') }}

Write the updated, polished, and fully corrected section draft. Keep style guidelines and word count constraints. Output ONLY the updated markdown text:
""",

    "proofreader": """
You are a meticulous Copyeditor. Polish this text. Fix grammar, punctuation, typos, spelling, and phrasing.
Do NOT rewrite the message entirely; improve flow, spelling, and sentence structures.
Output ONLY the clean copyedited markdown text:

{{ content }}
"""
}

class PromptLoader:
    """
    Loads and renders Jinja2 prompt templates.
    Checks custom templates in a directory first, then falls back to defaults.
    """
    def __init__(self, custom_prompts_dir: Optional[str] = None):
        self.custom_prompts_dir = custom_prompts_dir

    def get_template(self, name: str) -> Template:
        if self.custom_prompts_dir:
            file_path = os.path.join(self.custom_prompts_dir, f"{name}.j2")
            if os.path.exists(file_path):
                with open(file_path, "r", encoding="utf-8") as f:
                    return Template(f.read())
        
        if name in DEFAULT_PROMPTS:
            return Template(DEFAULT_PROMPTS[name])
        
        raise ValueError(f"Prompt template '{name}' not found.")

    def render(self, name: str, **kwargs: Any) -> str:
        template = self.get_template(name)
        return template.render(**kwargs)
