import asyncio
import json
import os
import time
import yaml
from datetime import datetime
from dotenv import load_dotenv

from livekit import api
from livekit import agents
from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions
from livekit.plugins import silero, sarvam
from livekit.plugins import openai, groq

load_dotenv()

# ==========================================
# LOAD CONFIG
# ==========================================

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.yaml")

def load_config() -> dict:
    """Load config.yaml. Falls back to defaults if missing."""
    try:
        with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        print(f"✅ Config loaded from {_CONFIG_PATH}")
        return cfg
    except FileNotFoundError:
        print(f"⚠️ config.yaml not found, using defaults")
        return {}

CFG = load_config()

# Helper to safely read nested config
def cfg(section: str, key: str, default=None):
    return CFG.get(section, {}).get(key, default)

# ==========================================
# DERIVED CONFIG VALUES
# ==========================================

SIP_OUTBOUND_TRUNK_ID = cfg("sip", "outbound_trunk_id", "ST_R4tH9aEHQPEh")

CALL_LOGS_DIR = os.path.join(os.path.dirname(__file__), cfg("logging", "call_logs_dir", "call_logs"))
os.makedirs(CALL_LOGS_DIR, exist_ok=True)

# ⚡ Pre-load VAD at module level
_vad_cfg = CFG.get("vad", {})
_vad = silero.VAD.load(
    activation_threshold=_vad_cfg.get("activation_threshold", 0.65),
    min_silence_duration=_vad_cfg.get("min_silence_duration", 0.70),
    prefix_padding_duration=_vad_cfg.get("prefix_padding_duration", 0.5),
)


# ==========================================
# HINDI ASSISTANT — Production Feedback Bot
# ==========================================

class HindiAssistant(Agent):
    def __init__(self):
        prompt = cfg("agent", "prompt", "You are Arjun from TVS Motors. Speak Hindi. Collect feedback.")
        super().__init__(instructions=prompt.strip())


# ==========================================
# CALL TRANSCRIPT MANAGER
# ==========================================

class CallTranscript:
    """Manages per-call transcript and metadata."""

    def __init__(self, phone_number: str, room_name: str):
        self.phone_number = phone_number
        self.room_name = room_name
        self.start_time = datetime.now()
        self.turns = []
        self.latencies = []
        self._current_turn = {}
        self._turn_count = 0
        self._timings = {}

        # File path: call_logs/2026-02-22_17-48_+919958793589.json
        ts = self.start_time.strftime("%Y-%m-%d_%H-%M-%S")
        safe_phone = phone_number.replace("+", "")
        self.filepath = os.path.join(CALL_LOGS_DIR, f"{ts}_{safe_phone}.json")

    def add_user_turn(self, transcript: str, duration_ms: float):
        self._current_turn = {
            "role": "user",
            "text": transcript,
            "speech_duration_ms": round(duration_ms),
            "timestamp": datetime.now().isoformat(),
        }

    def add_agent_turn(self, text: str, response_latency_ms: float, thinking_ms: float):
        self._turn_count += 1
        agent_turn = {
            "role": "agent",
            "text": text,
            "response_latency_ms": round(response_latency_ms),
            "thinking_ms": round(thinking_ms),
            "turn_number": self._turn_count,
            "timestamp": datetime.now().isoformat(),
        }

        # Pair user + agent turns
        if self._current_turn:
            self.turns.append(self._current_turn)
            self._current_turn = {}
        self.turns.append(agent_turn)
        self.latencies.append(round(response_latency_ms))

        # Auto-save after every turn
        self.save()

    def add_agent_text(self, text: str):
        """Record the agent's spoken text from conversation items."""
        if self.turns and self.turns[-1]["role"] == "agent" and not self.turns[-1].get("text"):
            self.turns[-1]["text"] = text

    def save(self):
        """Save transcript to JSON (called after every turn + on close)."""
        try:
            avg_latency = sum(self.latencies) / len(self.latencies) if self.latencies else 0
            data = {
                "call_metadata": {
                    "phone_number": self.phone_number,
                    "room_name": self.room_name,
                    "start_time": self.start_time.isoformat(),
                    "end_time": datetime.now().isoformat(),
                    "duration_seconds": round((datetime.now() - self.start_time).total_seconds()),
                    "total_turns": self._turn_count,
                    "avg_response_latency_ms": round(avg_latency),
                    "latencies_ms": self.latencies,
                },
                "transcript": self.turns,
            }
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"💾 Transcript saved: {self.filepath}")
        except Exception as e:
            print(f"⚠️ Failed to save transcript: {e}")


# ==========================================
# ENTRYPOINT (SIP + LLM + STT + TTS)
# ==========================================

async def entrypoint(ctx: JobContext):

    print("🚀 ENTRYPOINT STARTED")

    await ctx.connect()

    dial_info = json.loads(ctx.job.metadata)
    phone_number = dial_info["phone_number"]

    print(f"📞 Calling {phone_number}")

    # ==============================
    # 1️⃣ Dial phone
    # ==============================

    await ctx.api.sip.create_sip_participant(
        api.CreateSIPParticipantRequest(
            room_name=ctx.room.name,
            sip_trunk_id=SIP_OUTBOUND_TRUNK_ID,
            sip_call_to=phone_number,
            participant_identity=phone_number,
            wait_until_answered=True,
        )
    )

    await ctx.wait_for_participant(identity=phone_number)
    print("✅ Call answered")

    # ==============================
    # 2️⃣ Initialize Transcript
    # ==============================

    transcript = CallTranscript(phone_number, ctx.room.name)

    # ==============================
    # 3️⃣ Start AgentSession (from config.yaml)
    # ==============================

    _stt_cfg = CFG.get("stt", {})
    _llm_cfg = CFG.get("llm", {})
    _tts_cfg = CFG.get("tts", {})
    _td_cfg = CFG.get("turn_detection", {})

    # Select LLM provider
    _llm_provider = _llm_cfg.get("provider", "groq")
    if _llm_provider == "openai":
        _llm_instance = openai.LLM(
            api_key=os.getenv("OPENAI_API_KEY"),
            model=_llm_cfg.get("model", "gpt-4o-mini"),
        )
    else:
        _llm_instance = groq.LLM(
            api_key=os.getenv("GROQ_API_KEY"),
            model=_llm_cfg.get("model", "llama-3.3-70b-versatile"),
        )

    session = AgentSession(
        stt=sarvam.STT(
            api_key=os.getenv("SARVAM_API_KEY"),
            language=_stt_cfg.get("language", "hi-IN"),
            model=_stt_cfg.get("model", "saaras:v3"),
            mode=_stt_cfg.get("mode", "codemix"),
            sample_rate=_stt_cfg.get("sample_rate", 8000),
            flush_signal=_stt_cfg.get("flush_signal", True),
            prompt=_stt_cfg.get("prompt", ""),
        ),
        llm=_llm_instance,
        tts=sarvam.TTS(
            api_key=os.getenv("SARVAM_API_KEY"),
            target_language_code=_tts_cfg.get("language", "hi-IN"),
            model=_tts_cfg.get("model", "bulbul:v3"),
            speaker=_tts_cfg.get("speaker", "shubh"),
        ),
        vad=_vad,
        turn_detection=_td_cfg.get("mode", "stt"),
        preemptive_generation=_td_cfg.get("preemptive_generation", True),
        min_endpointing_delay=_td_cfg.get("min_endpointing_delay", 0.8),
        min_interruption_duration=_td_cfg.get("min_interruption_duration", 0.8),
        min_interruption_words=_td_cfg.get("min_interruption_words", 2),
    )

    # ==============================
    # ⏱ Call Logging + Transcript
    # ==============================

    _timings = {}

    @session.on("user_state_changed")
    def on_user_state(ev):
        if ev.new_state == "speaking":
            _timings["user_speech_start"] = time.perf_counter()
            print(f"🎤 User started speaking")
        elif ev.new_state == "listening" and "user_speech_start" in _timings:
            dur = (time.perf_counter() - _timings["user_speech_start"]) * 1000
            _timings["user_speech_end"] = time.perf_counter()
            _timings["user_speech_dur"] = dur
            print(f"🔇 User stopped speaking ({dur:.0f}ms)")

    @session.on("agent_state_changed")
    def on_agent_state(ev):
        if ev.new_state == "thinking":
            _timings["agent_thinking_start"] = time.perf_counter()
            if "user_speech_end" in _timings:
                gap = (time.perf_counter() - _timings["user_speech_end"]) * 1000
                print(f"🧠 Agent thinking... (gap: {gap:.0f}ms)")
            else:
                print(f"🧠 Agent thinking...")

        elif ev.new_state == "speaking":
            now = time.perf_counter()
            response_latency = 0
            think_dur = 0

            if "user_speech_end" in _timings:
                response_latency = (now - _timings["user_speech_end"]) * 1000

            if "agent_thinking_start" in _timings:
                think_dur = (now - _timings["agent_thinking_start"]) * 1000

            print(f"🗣  Agent speaking (Turn {transcript._turn_count + 1})")
            if response_latency:
                print(f"    ⏱  Response latency: {response_latency:.0f}ms")
            if think_dur:
                print(f"    🧠 Thinking time:     {think_dur:.0f}ms")

            if "user_speech_start" in _timings:
                e2e = (now - _timings["user_speech_start"]) * 1000
                print(f"    🔄 End-to-end:        {e2e:.0f}ms")

            # Record latency in transcript
            transcript.add_agent_turn("", response_latency, think_dur)

    @session.on("user_input_transcribed")
    def on_transcription(ev):
        if ev.is_final:
            print(f"📝 Transcript: \"{ev.transcript}\"")
            dur = _timings.get("user_speech_dur", 0)
            transcript.add_user_turn(ev.transcript, dur)

    @session.on("conversation_item_added")
    def on_conversation_item(ev):
        """Capture agent's actual spoken text."""
        try:
            msg = ev.item
            if hasattr(msg, 'role') and msg.role == "assistant":
                text = ""
                if hasattr(msg, 'content'):
                    for content_part in msg.content:
                        if hasattr(content_part, 'text') and content_part.text:
                            text += content_part.text
                if text and transcript.turns:
                    # Update last agent turn with actual text
                    for turn in reversed(transcript.turns):
                        if turn["role"] == "agent" and not turn.get("text"):
                            turn["text"] = text
                            break
        except Exception:
            pass  # Don't crash on transcript capture errors

    @session.on("error")
    def on_error(ev):
        print(f"❌ Error: {ev.error} (source: {ev.source})")

    @session.on("close")
    def on_close(ev):
        print(f"📴 Session closed: {ev.reason}")
        print(f"   Total turns: {transcript._turn_count}")
        transcript.save()

    # ==============================
    # 4️⃣ Start Agent
    # ==============================

    await session.start(
        room=ctx.room,
        agent=HindiAssistant(),
    )
    print("🤖 Agent started")

    # ==============================
    # 5️⃣ Start Room Audio Recording
    # ==============================

    try:
        recording_file = os.path.join(
            CALL_LOGS_DIR,
            f"{transcript.start_time.strftime('%Y-%m-%d_%H-%M-%S')}_{phone_number.replace('+', '')}.ogg"
        )
        await ctx.api.egress.start_room_composite_egress(
            api.RoomCompositeEgressRequest(
                room_name=ctx.room.name,
                audio_only=True,
                file_outputs=[
                    api.EncodedFileOutput(
                        file_type=api.EncodedFileType.OGG,
                        filepath=recording_file,
                    )
                ],
            )
        )
        print(f"🎙 Recording started: {recording_file}")
    except Exception as e:
        print(f"⚠️ Recording not available (requires egress service): {e}")
        print(f"   Transcripts will still be saved to: {transcript.filepath}")

    # ==============================
    # 6️⃣ Force Greeting
    # ==============================

    greeting = cfg("agent", "greeting", "नमस्ते सर, मैं TVS मोटर्स से अर्जुन बोल रहा हूँ। आपकी हाल की सर्विस के बारे में एक छोटा सा feedback लेना था। क्या आपके पास दो मिनट हैं?")
    await session.generate_reply(
        instructions=f"Say exactly: {greeting}"
    )
    transcript.turns.append({
        "role": "agent",
        "text": greeting,
        "response_latency_ms": 0,
        "thinking_ms": 0,
        "turn_number": 0,
        "timestamp": datetime.now().isoformat(),
        "note": "initial_greeting"
    })

    print("🗣 Greeting delivered")

    # Keep call alive
    await asyncio.Event().wait()


# ==========================================
# RUN WORKER
# ==========================================

if __name__ == "__main__":
    agents.cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name=cfg("agent", "name", "sip-human-agent"),
        )
    )