"""Moved to app/agents/incident_analysis/second_opinion.py; kept so older commands still import."""

from app.agents.incident_analysis.second_opinion import (  # noqa: F401
    PROMPT_VERSION,
    GroqSecondOpinionClassifier,
    SingleAgentRubricOutput,
    build_prompt,
)
