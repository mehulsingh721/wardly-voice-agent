"""Post-call extraction pipeline.

Pure function — given a transcript, produce a validated ClinicalBrief plus
metadata. No I/O beyond the OpenAI call. Easy to test against golden
transcripts.

Two safeguards on top of Instructor's normal retry-on-validation:
- A retry counter wired through Instructor's hook system, surfaced on the
  briefs row so quality regressions are queryable.
- Source-quote grounding verification: after the model returns a valid brief,
  every supporting quote is checked as a substring of the patient's turns.
  Failures downgrade GroundedFact confidence to "low" (rather than failing
  the whole brief) and bump a counter that is also persisted.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import instructor
from anthropic import Anthropic

from src.schemas import (
    ChiefComplaint,
    ClinicalBrief,
    FindingStatus,
    GroundedFact,
    HPIDetails,
    Medication,
    ROSFinding,
)

logger = logging.getLogger(__name__)

_PROMPT_PATH = Path(__file__).parent / "prompts" / "extraction_system.md"
_MODEL = "claude-sonnet-4-5"
_MAX_TOKENS = 4096


@dataclass
class ExtractionMetadata:
    model: str
    retries: int
    grounding_failures: int


def _load_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def _format_transcript(transcript: list[dict]) -> str:
    lines = []
    for turn in transcript:
        role = turn.get("role", "unknown")
        speaker = "Patient" if role == "user" else "Agent"
        content = turn.get("content", "")
        if isinstance(content, list):
            content = " ".join(str(c) for c in content)
        lines.append(f"{speaker}: {content}")
    return "\n".join(lines)


def _walk_grounded_facts(brief: ClinicalBrief) -> Iterator[GroundedFact]:
    """Yield every GroundedFact in the brief (currently only on HPIDetails)."""
    hpi: HPIDetails = brief.hpi_details
    for attr in (
        "onset",
        "location",
        "duration",
        "character",
        "aggravating_factors",
        "alleviating_factors",
        "radiation",
        "timing",
    ):
        fact = getattr(hpi, attr)
        if fact is not None:
            yield fact


def _iter_bare_quotes(brief: ClinicalBrief) -> Iterator[tuple[str, str]]:
    """Yield (label, quote) pairs for every non-GroundedFact quote in the brief."""
    cc: ChiefComplaint = brief.chief_complaint
    yield ("chief_complaint", cc.patient_quote)

    if brief.hpi_details.severity_quote:
        yield ("hpi.severity", brief.hpi_details.severity_quote)

    for finding in brief.ros:
        f: ROSFinding = finding
        if f.status in (FindingStatus.PRESENT, FindingStatus.DENIED) and f.source_quote:
            yield (f"ros.{f.symptom}", f.source_quote)

    for med in brief.current_medications:
        m: Medication = med
        yield (f"medication.{m.name}", m.source_quote)


def _verify_grounding(
    brief: ClinicalBrief, transcript: list[dict]
) -> tuple[ClinicalBrief, int]:
    patient_text = " ".join(
        t.get("content", "") if isinstance(t.get("content", ""), str) else ""
        for t in transcript
        if t.get("role") == "user"
    )
    failures = 0

    for fact in _walk_grounded_facts(brief):
        if fact.source_quote not in patient_text:
            logger.warning("Ungrounded GroundedFact quote: %r", fact.source_quote)
            fact.confidence = "low"
            failures += 1

    for label, quote in _iter_bare_quotes(brief):
        if quote not in patient_text:
            logger.warning("Ungrounded %s quote: %r", label, quote)
            failures += 1

    return brief, failures


def generate_brief_from_transcript(
    transcript: list[dict],
    *,
    max_retries: int = 3,
) -> tuple[ClinicalBrief, ExtractionMetadata]:
    """Generate a ClinicalBrief from an intake transcript.

    Returns brief + metadata. Raises if extraction fails after retries.
    """
    client = instructor.from_anthropic(Anthropic())

    retries = 0

    def _on_parse_error(error: Exception) -> None:
        nonlocal retries
        retries += 1
        logger.warning("Instructor parse retry %d: %s", retries, error)

    client.on("parse:error", _on_parse_error)

    formatted = _format_transcript(transcript)
    system = _load_prompt()

    brief = client.messages.create(
        model=_MODEL,
        max_tokens=_MAX_TOKENS,
        response_model=ClinicalBrief,
        max_retries=max_retries,
        system=system,
        messages=[{"role": "user", "content": formatted}],
    )

    brief, grounding_failures = _verify_grounding(brief, transcript)

    return brief, ExtractionMetadata(
        model=_MODEL,
        retries=retries,
        grounding_failures=grounding_failures,
    )
