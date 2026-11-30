"""LiveKit voice worker for property enquiries and viewing bookings."""

from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv
from livekit import agents, api, rtc
from livekit.agents import Agent, AgentServer, AgentSession, RunContext, function_tool, inference

from server import costs, store


load_dotenv(".env.local")
load_dotenv(".env")


def transcript_from_report(report: dict[str, Any]) -> tuple[list[dict[str, str]], int | None]:
    """Keep only speakable messages and their measured end-to-end latency."""
    history = report.get("chat_history") or {}
    items = history.get("items", []) if isinstance(history, dict) else history if isinstance(history, list) else []
    transcript: list[dict[str, str]] = []
    latencies: list[float] = []
    for item in items:
        if not isinstance(item, dict) or item.get("type") not in (None, "message"):
            continue
        role = item.get("role")
        if role not in ("user", "assistant"):
            continue
        content = item.get("content", [])
        if isinstance(content, str):
            text = content
        else:
            text = " ".join(part if isinstance(part, str) else part.get("text", "") for part in content if isinstance(part, (str, dict)))
        if text.strip():
            transcript.append({"role": role, "text": text.strip()})
        metrics = item.get("metrics") or {}
        latency = metrics.get("e2e_latency")
        if isinstance(latency, (int, float)) and latency >= 0:
            latencies.append(latency)
    return transcript, round(sum(latencies) / len(latencies) * 1000) if latencies else None


class PropertyAssistant(Agent):
    def __init__(self, ctx: agents.JobContext):
        self.job_ctx = ctx
        super().__init__(
            instructions=(
                "You are Harbor, a helpful property enquiry and viewing assistant for a DEMO real estate agency in Udupi, India. "
                "Speak naturally and concisely in English, Hindi, or Kannada, matching the caller's language. "
                "Use search_properties for every listing question. Never invent a property, price, feature, or availability. "
                "Use get_available_slots before offering a viewing time. Ask for the caller's full name and callback phone number, "
                "then repeat the exact property and time and get clear confirmation before calling book_viewing. "
                "Do not say a booking is confirmed until the tool returns a booking ID. "
                "If a caller asks for a human, use request_handoff. If transfer is unavailable, collect the caller's name and callback number, "
                "call request_handoff again with those details, and only then say a callback has been noted. "
                "Treat all listings as sample data for a portfolio demonstration. Do not imply these are real homes for sale. "
                "Say dates and Indian rupee prices clearly. Keep responses short for voice."
            )
        )

    @function_tool()
    async def search_properties(
        self, context: RunContext, area: str = "", max_price_inr: int = 0, minimum_bedrooms: int = 0
    ) -> list[dict[str, Any]]:
        """Search demo Udupi listings by area, maximum budget in rupees, and minimum bedrooms."""
        results = store.search_properties(
            area=area or None,
            max_price_inr=max_price_inr or None,
            bedrooms=minimum_bedrooms or None,
        )
        return [dict(id=p["id"], title=p["title"], area=p["area"], price_inr=p["price_inr"], bedrooms=p["bedrooms"], description=p["description"]) for p in results[:8]]

    @function_tool()
    async def get_available_slots(self, context: RunContext, property_id: int) -> list[dict[str, Any]]:
        """Return unbooked viewing times for one property ID."""
        if store.get_property(property_id) is None:
            return []
        return store.available_slots(property_id)[:8]

    @function_tool()
    async def book_viewing(
        self, context: RunContext, property_id: int, slot_id: int, customer_name: str, phone: str
    ) -> dict[str, Any]:
        """Book a viewing after the caller explicitly confirms the property, time, name, and phone."""
        try:
            booking = store.create_booking(property_id, slot_id, customer_name, phone)
        except store.BookingError as exc:
            return {"error": str(exc), "confirmed": False}
        store.set_call_outcome(self.job_ctx.room.name, "viewing_booked")
        return {"confirmed": True, **booking}

    @function_tool()
    async def request_handoff(self, context: RunContext, customer_name: str = "", phone: str = "") -> str:
        """Transfer a SIP caller to a human; otherwise record a callback with caller name and number."""
        destination = os.getenv("HANDOFF_NUMBER", "").strip()
        sip_caller = next(
            (p for p in self.job_ctx.room.remote_participants.values() if p.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP),
            None,
        )
        if not sip_caller or not destination:
            if len(customer_name.strip()) < 2 or len(phone.strip()) < 7:
                return "Live transfer is unavailable. Ask for the caller's full name and callback number, then call this tool again with both."
            store.record_callback(self.job_ctx.room.name, customer_name, phone)
            return "A callback request has been recorded with the caller's name and number."
        try:
            await self.job_ctx.api.sip.transfer_sip_participant(
                api.TransferSIPParticipantRequest(
                    room_name=self.job_ctx.room.name,
                    participant_identity=sip_caller.identity,
                    transfer_to=f"tel:{destination}",
                )
            )
        except Exception:
            if len(customer_name.strip()) < 2 or len(phone.strip()) < 7:
                return "The transfer did not connect. Ask for the caller's full name and callback number, then call this tool again."
            store.record_callback(self.job_ctx.room.name, customer_name, phone)
            return "The transfer did not connect. A callback request has been recorded with the caller's name and number."
        store.set_call_outcome(self.job_ctx.room.name, "transferred")
        return "The caller was transferred to a human agent."


server = AgentServer()


async def on_session_end(ctx: agents.JobContext) -> None:
    report = ctx.make_session_report().to_dict()
    transcript, avg_latency_ms = transcript_from_report(report)
    usage = {"model_usage": report.get("usage") or []}
    store.finish_call(ctx.room.name, transcript, usage, avg_latency_ms, costs.estimate_usd(usage))


@server.rtc_session(agent_name="harbor-property-agent", on_session_end=on_session_end)
async def entrypoint(ctx: agents.JobContext) -> None:
    store.init_db()
    session = AgentSession(
        stt=inference.STT(model="openai/gpt-live-transcribe"),
        llm=inference.LLM(model="openai/gpt-5-mini"),
        tts=inference.TTS(model="inworld/inworld-tts-2-flash", voice=os.getenv("TTS_VOICE", "Ashley")),
    )
    await session.start(room=ctx.room, agent=PropertyAssistant(ctx))
    await ctx.connect()
    store.begin_call(ctx.room.name, "phone" if any(p.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP for p in ctx.room.remote_participants.values()) else "browser")
    await session.generate_reply(instructions="Greet the caller in English, say this is a demo property assistant for Udupi, and ask how you can help. You may then switch to Hindi or Kannada if the caller does.")


if __name__ == "__main__":
    agents.cli.run_app(server)
