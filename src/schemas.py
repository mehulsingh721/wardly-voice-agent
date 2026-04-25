"""Pydantic schemas for the clinical brief.

The data model is the contract everything else is graded against. Every
clinical fact uses GroundedFact so that source attribution is part of the
type system rather than convention.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class FindingStatus(str, Enum):
    PRESENT = "present"
    DENIED = "denied"
    NOT_ASKED = "not_asked"


class SeverityDescriptor(str, Enum):
    MILD = "mild"
    MODERATE = "moderate"
    SEVERE = "severe"


class BodySystem(str, Enum):
    CONSTITUTIONAL = "constitutional"
    CARDIOVASCULAR = "cardiovascular"
    RESPIRATORY = "respiratory"
    GASTROINTESTINAL = "gastrointestinal"
    GENITOURINARY = "genitourinary"
    MUSCULOSKELETAL = "musculoskeletal"
    NEUROLOGICAL = "neurological"
    SKIN = "skin"
    PSYCHIATRIC = "psychiatric"
    ENDOCRINE = "endocrine"


class GroundedFact(BaseModel):
    """Clinical fact extracted from transcript with source attribution."""

    value: str = Field(..., description="Extracted content in concise clinical language.")
    source_quote: str = Field(..., description="Verbatim patient quote supporting this extraction.")
    confidence: Literal["high", "medium", "low"]


class HPIDetails(BaseModel):
    onset: Optional[GroundedFact] = None
    location: Optional[GroundedFact] = None
    duration: Optional[GroundedFact] = None
    character: Optional[GroundedFact] = None
    aggravating_factors: Optional[GroundedFact] = None
    alleviating_factors: Optional[GroundedFact] = None
    radiation: Optional[GroundedFact] = None
    timing: Optional[GroundedFact] = None
    severity_scale: Optional[int] = Field(None, ge=0, le=10)
    severity_descriptor: Optional[SeverityDescriptor] = None
    severity_quote: Optional[str] = None


class ROSFinding(BaseModel):
    symptom: str
    status: FindingStatus
    detail: Optional[str] = None
    source_quote: Optional[str] = None

    @field_validator("source_quote")
    @classmethod
    def quote_required_when_addressed(cls, v, info):
        status = info.data.get("status")
        if status in (FindingStatus.PRESENT, FindingStatus.DENIED) and not v:
            raise ValueError(f"source_quote required when status is {status}")
        return v


class ChiefComplaint(BaseModel):
    statement: str = Field(..., max_length=120)
    patient_quote: str
    duration: Optional[str] = None


class Medication(BaseModel):
    name: str
    dose: Optional[str] = None
    frequency: Optional[str] = None
    adherence: Optional[Literal["good", "partial", "poor", "unknown"]] = None
    source_quote: str


class FocusArea(BaseModel):
    topic: str
    rationale: str


class ClinicalBrief(BaseModel):
    chief_complaint: ChiefComplaint
    hpi_narrative: str = Field(..., max_length=600)
    hpi_details: HPIDetails
    ros: list[ROSFinding] = Field(..., min_length=3)
    current_medications: list[Medication] = Field(default_factory=list)
    focus_areas: list[FocusArea] = Field(..., min_length=2, max_length=4)
    differential_considerations: list[str] = Field(default_factory=list)
    transcript_excerpts_used: list[str] = Field(default_factory=list)
    intake_completeness_notes: Optional[str] = None
