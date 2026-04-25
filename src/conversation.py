"""Conversation logic: IntakeAgent + state machine.

The agent advances through named stages via function tool calls. Stage
transitions are validated against ALLOWED_TRANSITIONS — invalid transitions
return error strings to the LLM so it self-corrects rather than crashing.

Coverage requirements (e.g. 3+ ROS findings) are enforced downstream by the
ClinicalBrief Pydantic constraints; this module only enforces ordering.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

from livekit.agents import Agent, RunContext
from livekit.agents.beta import EndCallTool
from livekit.agents.llm import function_tool


@dataclass(frozen=True)
class PatientContext:
    """Concrete identity values the LLM substitutes into the intake prompt."""

    patient_first_name: str
    patient_full_name: str
    doctor: str
    clinic: str
    agent_name: str
    appointment_when: str


def demo_patient_context() -> PatientContext:
    """Hardcoded persona for the take-home demo. Sourced from PATIENT_SCENARIO.md.

    Replace this call site with real appointment-scheduler data when wiring
    multi-patient support.
    """
    return PatientContext(
        patient_first_name="Marcus",
        patient_full_name="Marcus Reyes",
        doctor="Dr. Patel",
        clinic="Wardly Primary Care",
        agent_name="Sarah",
        appointment_when="tomorrow afternoon",
    )


class IntakeStage(str, Enum):
    GREETING = "greeting"
    CHIEF_COMPLAINT = "chief_complaint"
    HPI = "hpi"
    ROS = "ros"
    MEDICATIONS = "medications"
    WRAP_UP = "wrap_up"
    COMPLETE = "complete"


ALLOWED_TRANSITIONS: dict[IntakeStage, set[IntakeStage]] = {
    IntakeStage.GREETING: {IntakeStage.CHIEF_COMPLAINT},
    IntakeStage.CHIEF_COMPLAINT: {IntakeStage.HPI},
    IntakeStage.HPI: {IntakeStage.ROS},
    IntakeStage.ROS: {IntakeStage.MEDICATIONS},
    IntakeStage.MEDICATIONS: {IntakeStage.WRAP_UP},
    IntakeStage.WRAP_UP: {IntakeStage.COMPLETE},
}


_PROMPT_PATH = Path(__file__).parent / "prompts" / "intake_system.md"

EndReason = str  # "completed" | "urgent_escalation" | "patient_disengaged"


def load_intake_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


_STAGE_REMINDERS: dict[IntakeStage, str] = {
    IntakeStage.GREETING: (
        "Confirm identity and get verbal consent. When done, call "
        "`advance_stage(completed_stage=\"greeting\", summary=...)`."
    ),
    IntakeStage.CHIEF_COMPLAINT: (
        "Get one clear chief complaint with duration. When done, call "
        "`advance_stage(completed_stage=\"chief_complaint\", summary=...)`."
    ),
    IntakeStage.HPI: (
        "Cover OLDCARTS dimensions for the CC. After 1–2 attempts on a dimension with no answer, "
        "move on. When done, call `advance_stage(completed_stage=\"hpi\", summary=...)`."
    ),
    IntakeStage.ROS: (
        "Cover at least 3 body systems beyond the CC's system. When done, call "
        "`advance_stage(completed_stage=\"ros\", summary=...)`."
    ),
    IntakeStage.MEDICATIONS: (
        "Get the med list and adherence. When done, call "
        "`advance_stage(completed_stage=\"medications\", summary=...)`."
    ),
    IntakeStage.WRAP_UP: (
        "Ask once whether there's anything else they want the doctor to know. "
        "Then in your final response: (1) call `end_intake(reason=\"completed\")` "
        "to record the outcome and (2) call `end_call` to disconnect the call. "
        "Both tools are required. `end_call` will deliver your goodbye and hang up; "
        "without it the patient is left on hold."
    ),
    IntakeStage.COMPLETE: "Intake is complete. Stop talking.",
}


def build_intake_instructions(ctx: PatientContext, stage: IntakeStage) -> str:
    """Compose the full system prompt for the intake LLM.

    Substitutes the `Dr. \\_\\_\\_` placeholders in the base prompt with the
    real doctor name, prepends a Call context block listing the concrete
    identities the LLM should use, and appends the current stage marker
    plus a stage-specific reminder of the tool call required to advance.
    """
    base = load_intake_prompt().replace("Dr. \\_\\_\\_", ctx.doctor)
    prefix = (
        "# Call context\n\n"
        f"- You are calling **{ctx.patient_full_name}**. Their first name is **{ctx.patient_first_name}** — use it.\n"
        f"- You are **{ctx.agent_name}**, calling on behalf of **{ctx.doctor}** at **{ctx.clinic}**.\n"
        f"- The appointment is **{ctx.appointment_when}**.\n"
    )
    suffix = (
        f"\n\n# Current stage\n\nYou are currently in the **{stage.value}** stage. "
        f"{_STAGE_REMINDERS[stage]}"
    )
    return f"{prefix}\n{base}{suffix}"


def _next_stage(current: IntakeStage, completed: IntakeStage) -> Optional[IntakeStage]:
    """Given the current stage and the stage the LLM claims it just completed,
    return the next stage if the transition is valid, else None.

    The LLM passes the *completed* stage as a sanity check that it knows where
    it is. The transition is `current -> next(current)`.
    """
    if completed != current:
        return None
    allowed = ALLOWED_TRANSITIONS.get(current)
    if not allowed:
        return None
    # Linear graph — exactly one allowed next stage.
    return next(iter(allowed))


class IntakeAgent(Agent):
    """LiveKit Agent that drives the clinical intake state machine.

    Tools available to the LLM:
    - `advance_stage` (defined here): step through greeting→…→wrap_up.
    - `end_intake` (defined here): record the outcome reason on `self.end_reason`
      so post-call processing can branch (extraction vs. urgent_escalation).
    - `end_call` (provided by `EndCallTool`): the LiveKit-supported way to
      gracefully end the call — drains the goodbye TTS, closes the session,
      and triggers the JobContext shutdown callbacks (where extraction runs).
      `delete_room=False` here because we delete the room ourselves inside
      our shutdown callback, so the patient is disconnected before extraction
      starts rather than after.
    """

    def __init__(
        self,
        *,
        ctx: PatientContext,
        on_end: Optional[Callable[[EndReason], None]] = None,
    ) -> None:
        self._ctx = ctx
        super().__init__(
            instructions=build_intake_instructions(ctx, IntakeStage.GREETING),
            tools=[
                EndCallTool(
                    delete_room=False,
                    end_instructions="say a brief warm goodbye and stop",
                ),
            ],
        )
        self.stage: IntakeStage = IntakeStage.GREETING
        self.end_reason: Optional[EndReason] = None
        self._on_end = on_end

    async def _refresh_instructions(self) -> None:
        await self.update_instructions(build_intake_instructions(self._ctx, self.stage))

    @function_tool
    async def advance_stage(
        self,
        context: RunContext,
        completed_stage: str,
        summary: str,
    ) -> str:
        """Advance to the next intake stage.

        Call when the current stage has been sufficiently covered. Pass the
        stage you just completed and a one-sentence summary of what you
        learned. Returns 'ok' on success, error string otherwise.
        """
        try:
            completed = IntakeStage(completed_stage)
        except ValueError:
            return f"Unknown stage {completed_stage!r}. Valid stages: {[s.value for s in IntakeStage]}."

        nxt = _next_stage(self.stage, completed)
        if nxt is None:
            return (
                f"Cannot advance: current stage is {self.stage.value!r}, "
                f"but you reported completing {completed_stage!r}. "
                f"Stay in {self.stage.value!r} and finish it."
            )

        self.stage = nxt
        await self._refresh_instructions()
        return f"ok — advanced to {self.stage.value} (summary noted: {summary})"

    @function_tool
    async def end_intake(self, context: RunContext, reason: str) -> str:
        """End the intake. Reason is one of: completed, urgent_escalation, patient_disengaged."""
        valid = {"completed", "urgent_escalation", "patient_disengaged"}
        if reason not in valid:
            return f"Invalid reason {reason!r}. Use one of: {sorted(valid)}."

        self.end_reason = reason
        if reason == "completed":
            self.stage = IntakeStage.COMPLETE

        if self._on_end is not None:
            self._on_end(reason)

        return f"ok — intake ended with reason: {reason}"
