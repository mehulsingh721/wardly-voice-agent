"""ClinicalBrief -> physician-facing markdown.

Pure function. Empty sections render as `_None documented._` rather than
silently disappearing — physicians need to see what wasn't covered.
"""

from __future__ import annotations

from typing import Optional

from src.schemas import (
    ClinicalBrief,
    FindingStatus,
    GroundedFact,
    HPIDetails,
)

_OLDCARTS_FIELDS: list[tuple[str, str]] = [
    ("onset", "Onset"),
    ("location", "Location"),
    ("duration", "Duration"),
    ("character", "Character"),
    ("aggravating_factors", "Aggravating factors"),
    ("alleviating_factors", "Alleviating factors"),
    ("radiation", "Radiation"),
    ("timing", "Timing"),
]


def _fact_line(label: str, fact: Optional[GroundedFact]) -> str:
    if fact is None:
        return f"- **{label}:** _Not discussed_"
    confidence_marker = "" if fact.confidence == "high" else f" _(confidence: {fact.confidence})_"
    return f'- **{label}:** {fact.value} _("{fact.source_quote}")_{confidence_marker}'


def _render_oldcarts(hpi: HPIDetails) -> str:
    lines = [_fact_line(label, getattr(hpi, attr)) for attr, label in _OLDCARTS_FIELDS]

    severity_parts = []
    if hpi.severity_scale is not None:
        severity_parts.append(f"{hpi.severity_scale}/10")
    if hpi.severity_descriptor is not None:
        severity_parts.append(hpi.severity_descriptor.value)
    if severity_parts:
        severity_value = " — ".join(severity_parts)
        if hpi.severity_quote:
            lines.append(f'- **Severity:** {severity_value} _("{hpi.severity_quote}")_')
        else:
            lines.append(f"- **Severity:** {severity_value}")
    else:
        lines.append("- **Severity:** _Not discussed_")

    return "\n".join(lines)


def _render_ros(brief: ClinicalBrief) -> str:
    positive = [f for f in brief.ros if f.status == FindingStatus.PRESENT]
    denied = [f for f in brief.ros if f.status == FindingStatus.DENIED]
    not_asked = [f for f in brief.ros if f.status == FindingStatus.NOT_ASKED]

    lines: list[str] = []

    lines.append("**Positive findings:**")
    if positive:
        for f in positive:
            detail = f" — {f.detail}" if f.detail else ""
            quote = f' _("{f.source_quote}")_' if f.source_quote else ""
            lines.append(f"- {f.symptom}{detail}{quote}")
    else:
        lines.append("_None documented._")

    lines.append("")
    if denied:
        lines.append("**Denied:** " + ", ".join(f.symptom for f in denied))
    else:
        lines.append("**Denied:** _None documented._")

    lines.append("")
    if not_asked:
        lines.append("**Not addressed:** " + ", ".join(f.symptom for f in not_asked))
    else:
        lines.append("**Not addressed:** _None documented._")

    return "\n".join(lines)


def _render_medications(brief: ClinicalBrief) -> str:
    if not brief.current_medications:
        return "_None documented._"
    lines = []
    for med in brief.current_medications:
        parts = [med.name]
        if med.dose:
            parts.append(med.dose)
        if med.frequency:
            parts.append(med.frequency)
        adherence = f" — adherence: {med.adherence}" if med.adherence else ""
        lines.append(f"- {' '.join(parts)}{adherence}")
    return "\n".join(lines)


def _render_focus_areas(brief: ClinicalBrief) -> str:
    if not brief.focus_areas:
        return "_None documented._"
    return "\n".join(
        f"{i}. **{fa.topic}** — {fa.rationale}"
        for i, fa in enumerate(brief.focus_areas, start=1)
    )


def _render_differentials(brief: ClinicalBrief) -> str:
    if not brief.differential_considerations:
        return "_None documented._"
    return "\n".join(f"- {item}" for item in brief.differential_considerations)


def render_brief_markdown(brief: ClinicalBrief) -> str:
    """Render a ClinicalBrief as physician-facing markdown."""
    cc = brief.chief_complaint
    duration_line = f"**Duration:** {cc.duration}\n\n" if cc.duration else ""

    completeness = (
        brief.intake_completeness_notes
        if brief.intake_completeness_notes
        else "_None documented._"
    )

    return (
        f"# Pre-Visit Clinical Brief\n\n"
        f"**CC:** {cc.statement}\n\n"
        f'> "{cc.patient_quote}"\n\n'
        f"{duration_line}"
        f"## HPI\n\n"
        f"{brief.hpi_narrative}\n\n"
        f"### OLDCARTS\n\n"
        f"{_render_oldcarts(brief.hpi_details)}\n\n"
        f"## Review of Systems\n\n"
        f"{_render_ros(brief)}\n\n"
        f"## Current Medications\n\n"
        f"{_render_medications(brief)}\n\n"
        f"## Focus Areas for This Visit\n\n"
        f"{_render_focus_areas(brief)}\n\n"
        f"## Differential Considerations\n\n"
        f"{_render_differentials(brief)}\n\n"
        f"## Intake Gaps\n\n"
        f"{completeness}\n"
    )
