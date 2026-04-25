"""LiveKit voice agent entrypoint.

One job = one patient intake. Connects to a LiveKit room, runs the
STT/LLM/TTS pipeline, captures every turn, and on session end runs
extraction + persistence.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from dotenv import load_dotenv
from livekit.agents import AgentSession, JobContext, WorkerOptions, cli
from livekit.plugins import anthropic, cartesia, deepgram, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel

from src import db
from src.conversation import IntakeAgent, IntakeStage, demo_patient_context
from src.extraction import generate_brief_from_transcript
from src.rendering import render_brief_markdown

load_dotenv()

logger = logging.getLogger("wardly.agent")
logging.basicConfig(level=logging.INFO)

# Pick a Cartesia voice from https://play.cartesia.ai/voices and paste the id
# here. Default is "Sarah" — a warm professional female voice.
CARTESIA_VOICE_ID = "e07c00bc-4134-4eae-9ea4-1a55fb45746b"


async def entrypoint(ctx: JobContext) -> None:
    """LiveKit job entrypoint. One job = one patient intake.

    Lifecycle:
    1. Connect, create the session row, build the AgentSession with our
       IntakeAgent (which carries an EndCallTool from livekit.agents.beta).
    2. Register a JobContext shutdown callback that runs *after* the session
       closes — that's where post-call work (transcript save, extraction,
       brief save, complete_session) lives.
    3. Start the session and trigger the opening greeting.
    4. Block until the session emits its `close` event (fired when
       EndCallTool's `end_call` tool completes its drain+shutdown sequence,
       or when the patient hangs up).
    5. Return — LiveKit then runs the registered shutdown callbacks.
    """
    await ctx.connect()
    room_name = ctx.room.name
    logger.info("Connected to room %s", room_name)

    session_id = db.create_session(room_name=room_name, mode="voice")
    logger.info("Created session %s", session_id)

    ctx_persona = demo_patient_context()
    transcript: list[dict] = []

    session = AgentSession(
        stt=deepgram.STT(model="nova-3-medical", language="en-US",
                         endpointing_ms=100, interim_results=True),
        llm=anthropic.LLM(model="claude-sonnet-4-5", temperature=0.3),
        tts=cartesia.TTS(model="sonic-3", voice=CARTESIA_VOICE_ID),
        vad=silero.VAD.load(),
        turn_detection=MultilingualModel(),
    )

    @session.on("conversation_item_added")
    def _on_item(event: Any) -> None:
        item = getattr(event, "item", event)
        role = getattr(item, "role", None)
        content = getattr(item, "content", None)
        if role is None or content is None:
            return
        transcript.append(
            {
                "role": role,
                "content": content,
                "timestamp": time.time(),
            }
        )

    agent = IntakeAgent(ctx=ctx_persona)

    # Post-call work: persisted after the session closes (which happens once
    # EndCallTool's shutdown sequence completes). Disconnect the patient
    # first so they don't sit silently while extraction runs.
    async def _post_call_work() -> None:
        try:
            await ctx.delete_room()
        except Exception:
            logger.exception("delete_room failed")

        final_stage = agent.stage.value
        logger.info("Session %s closing — stage=%s reason=%s",
                    session_id, final_stage, agent.end_reason)

        db.save_transcript(session_id, transcript)

        if agent.end_reason == "urgent_escalation":
            db.complete_session(session_id, final_stage=final_stage,
                                status="urgent_escalation")
            logger.info("Urgent escalation — skipping extraction. session_id=%s",
                        session_id)
            return

        try:
            brief, meta = generate_brief_from_transcript(transcript)
        except Exception as exc:
            logger.exception("Extraction failed for session %s", session_id)
            db.record_extraction_failure(
                session_id,
                error_class=type(exc).__name__,
                error_message=str(exc),
            )
            db.complete_session(session_id, final_stage=final_stage, status="failed")
            return

        rendered = render_brief_markdown(brief)
        db.save_brief(
            session_id,
            brief,
            rendered,
            extraction_model=meta.model,
            extraction_retries=meta.retries,
            grounding_failures=meta.grounding_failures,
        )
        db.complete_session(session_id, final_stage=IntakeStage.COMPLETE.value,
                            status="completed")
        logger.info(
            "Session %s complete — retries=%d grounding_failures=%d.",
            session_id, meta.retries, meta.grounding_failures,
        )

    ctx.add_shutdown_callback(_post_call_work)

    # Hook the session's close event so we can return from entrypoint
    # promptly (which lets the shutdown callbacks run).
    closed = asyncio.Event()

    @session.on("close")
    def _on_close(_event: Any) -> None:
        closed.set()

    await session.start(agent=agent, room=ctx.room)

    try:
        await ctx.wait_for_participant()
    except Exception:
        pass

    # Kick off the agent's first turn so it greets first instead of waiting
    # for the patient to break the silence.
    await session.generate_reply(
        instructions=(
            f"The patient just answered the phone. Greet {ctx_persona.patient_first_name} "
            f"warmly by first name, introduce yourself as {ctx_persona.agent_name} from "
            f"{ctx_persona.clinic} (calling on behalf of {ctx_persona.doctor}), say the "
            f"call takes about 10 minutes, and ask if it's a good time to talk."
        )
    )

    await closed.wait()


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
