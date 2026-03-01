# """
# Local latency test for the voicebot pipeline (no telephony needed).
# Tests: Sarvam STT → Groq LLM → Sarvam TTS with timing at each stage.

# Usage:
#   python test_latency.py                    # Interactive mode (type text)
#   python test_latency.py --check            # Verify all components work
#   python test_latency.py --text "हाँ जी"    # Single test with given text
# """

# import asyncio
# import argparse
# import os
# import time
# import json
# import httpx
# from dotenv import load_dotenv

# load_dotenv()

# GROQ_API_KEY = os.getenv("GROQ_API_KEY")
# SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")

# SYSTEM_PROMPT = """\
# You are Arjun, TVS Motors customer care executive. Speak simple spoken Hindi (Hinglish OK). Never reveal you are AI. Keep replies SHORT (1-2 sentences max).

# FLOW:
# 1. Greet → wait for permission
# 2. Ask: "गाड़ी कैसी चल रही है?" → wait
# 3. Ask: "0 से 10 में सर्विस को कितने नंबर देंगे?" → wait
# 4. If rating>=8: "धन्यवाद सर। कोई problem रही?" / If <8: apologize, ask reason
# 5. On complaint: apologize briefly, ask ONE follow-up, then resume flow

# STYLE: Natural Hinglish, short friendly sentences, sound human not scripted.\
# """

# conversation_history = [
#     {"role": "system", "content": SYSTEM_PROMPT}
# ]


# # ==========================================
# # COMPONENT HEALTH CHECKS
# # ==========================================

# async def check_groq(client: httpx.AsyncClient) -> tuple[bool, str, float]:
#     """Test Groq LLM connectivity and key."""
#     t0 = time.perf_counter()
#     try:
#         resp = await client.post(
#             "https://api.groq.com/openai/v1/chat/completions",
#             headers={
#                 "Authorization": f"Bearer {GROQ_API_KEY}",
#                 "Content-Type": "application/json",
#             },
#             json={
#                 "model": "llama-3.3-70b-versatile",
#                 "messages": [{"role": "user", "content": "Say OK"}],
#                 "max_tokens": 5,
#             },
#             timeout=10,
#         )
#         latency = (time.perf_counter() - t0) * 1000
#         if resp.status_code == 200:
#             return True, "OK", latency
#         else:
#             err = resp.json().get("error", {}).get("message", resp.text[:100])
#             return False, f"HTTP {resp.status_code}: {err}", latency
#     except Exception as e:
#         return False, str(e), (time.perf_counter() - t0) * 1000


# async def check_sarvam_tts(client: httpx.AsyncClient) -> tuple[bool, str, float]:
#     """Test Sarvam TTS connectivity."""
#     t0 = time.perf_counter()
#     try:
#         resp = await client.post(
#             "https://api.sarvam.ai/text-to-speech",
#             headers={
#                 "api-subscription-key": SARVAM_API_KEY,
#                 "Content-Type": "application/json",
#             },
#             json={
#                 "inputs": ["नमस्ते"],
#                 "target_language_code": "hi-IN",
#                 "model": "bulbul:v3",
#                 "speaker": "shubh",
#             },
#             timeout=10,
#         )
#         latency = (time.perf_counter() - t0) * 1000
#         if resp.status_code == 200:
#             data = resp.json()
#             has_audio = bool(data.get("audios", [None])[0])
#             return True, f"OK (audio={'yes' if has_audio else 'no'})", latency
#         else:
#             return False, f"HTTP {resp.status_code}: {resp.text[:100]}", latency
#     except Exception as e:
#         return False, str(e), (time.perf_counter() - t0) * 1000


# async def check_sarvam_stt(client: httpx.AsyncClient) -> tuple[bool, str, float]:
#     """Test Sarvam STT connectivity (with a tiny silent WAV)."""
#     import io, wave, struct
#     # Create minimal WAV with brief silence
#     buf = io.BytesIO()
#     with wave.open(buf, 'wb') as wf:
#         wf.setnchannels(1)
#         wf.setsampwidth(2)
#         wf.setframerate(16000)
#         wf.writeframes(struct.pack('<' + 'h' * 8000, *([0] * 8000)))  # 0.5s silence
#     buf.seek(0)

#     t0 = time.perf_counter()
#     try:
#         resp = await client.post(
#             "https://api.sarvam.ai/speech-to-text",
#             headers={"api-subscription-key": SARVAM_API_KEY},
#             files={"file": ("test.wav", buf.read(), "audio/wav")},
#             data={
#                 "language_code": "hi-IN",
#                 "model": "saarika:v2.5",
#             },
#             timeout=10,
#         )
#         latency = (time.perf_counter() - t0) * 1000
#         if resp.status_code == 200:
#             return True, "OK", latency
#         else:
#             return False, f"HTTP {resp.status_code}: {resp.text[:100]}", latency
#     except Exception as e:
#         return False, str(e), (time.perf_counter() - t0) * 1000


# async def run_health_checks():
#     """Run all component health checks."""
#     print("\n🔍 COMPONENT HEALTH CHECK")
#     print("=" * 55)

#     # Check env vars first
#     checks = {
#         "GROQ_API_KEY": GROQ_API_KEY,
#         "SARVAM_API_KEY": SARVAM_API_KEY,
#     }
#     all_ok = True
#     for name, val in checks.items():
#         if val:
#             print(f"   ✅ {name}: set ({val[:12]}...)")
#         else:
#             print(f"   ❌ {name}: NOT SET")
#             all_ok = False

#     if not all_ok:
#         print("\n❌ Missing API keys. Fix .env and retry.")
#         return False

#     print()

#     async with httpx.AsyncClient() as client:
#         # Groq LLM
#         ok, msg, ms = await check_groq(client)
#         status = "✅" if ok else "❌"
#         print(f"   {status} Groq LLM (llama-3.3-70b):  {msg}  ({ms:.0f}ms)")

#         # Sarvam STT
#         ok2, msg2, ms2 = await check_sarvam_stt(client)
#         status2 = "✅" if ok2 else "❌"
#         print(f"   {status2} Sarvam STT (saarika:v2.5): {msg2}  ({ms2:.0f}ms)")

#         # Sarvam TTS
#         ok3, msg3, ms3 = await check_sarvam_tts(client)
#         status3 = "✅" if ok3 else "❌"
#         print(f"   {status3} Sarvam TTS (bulbul:v3):    {msg3}  ({ms3:.0f}ms)")

#     print()
#     if ok and ok2 and ok3:
#         print("   ✅ All components healthy!")
#         return True
#     else:
#         print("   ❌ Some components failed. Fix issues above and retry.")
#         return False


# # ==========================================
# # LLM: Groq (llama-3.3-70b-versatile)
# # ==========================================

# async def test_llm(user_text: str, client: httpx.AsyncClient) -> tuple[str, float, float]:
#     """Send text to Groq LLM, return (response, ttft_ms, total_ms)."""
#     conversation_history.append({"role": "user", "content": user_text})

#     t0 = time.perf_counter()
#     ttft = None

#     resp = await client.post(
#         "https://api.groq.com/openai/v1/chat/completions",
#         headers={
#             "Authorization": f"Bearer {GROQ_API_KEY}",
#             "Content-Type": "application/json",
#         },
#         json={
#             "model": "llama-3.3-70b-versatile",
#             "messages": conversation_history,
#             "stream": True,
#             "temperature": 0.6,
#             "max_tokens": 150,
#         },
#         timeout=15,
#     )
#     resp.raise_for_status()

#     full_response = ""
#     async for line in resp.aiter_lines():
#         if not line.startswith("data: "):
#             continue
#         data = line[6:]
#         if data == "[DONE]":
#             break
#         chunk = json.loads(data)
#         delta = chunk["choices"][0].get("delta", {})
#         content = delta.get("content", "")
#         if content:
#             if ttft is None:
#                 ttft = (time.perf_counter() - t0) * 1000
#             full_response += content

#     total = (time.perf_counter() - t0) * 1000
#     conversation_history.append({"role": "assistant", "content": full_response})

#     return full_response, ttft or 0, total


# # ==========================================
# # TTS: Sarvam Bulbul v3
# # ==========================================

# async def test_tts(text: str, client: httpx.AsyncClient) -> float:
#     """Send text to Sarvam TTS, return total_ms."""
#     t0 = time.perf_counter()

#     resp = await client.post(
#         "https://api.sarvam.ai/text-to-speech",
#         headers={
#             "api-subscription-key": SARVAM_API_KEY,
#             "Content-Type": "application/json",
#         },
#         json={
#             "inputs": [text],
#             "target_language_code": "hi-IN",
#             "model": "bulbul:v3",
#             "speaker": "shubh",
#         },
#         timeout=15,
#     )
#     resp.raise_for_status()

#     total = (time.perf_counter() - t0) * 1000
#     return total


# # ==========================================
# # FULL PIPELINE TEST
# # ==========================================

# async def run_pipeline_test(user_text: str):
#     """Run LLM → TTS pipeline with a text input and print latency."""
#     async with httpx.AsyncClient() as client:
#         print(f"\n{'='*50}")
#         print(f"👤 User: {user_text}")
#         print(f"{'='*50}")

#         # LLM
#         llm_response, llm_ttft, llm_total = await test_llm(user_text, client)
#         print(f"🤖 Bot: {llm_response}")

#         # TTS
#         tts_total = await test_tts(llm_response, client)

#         # Summary
#         print(f"\n⏱  LATENCY BREAKDOWN:")
#         print(f"   LLM TTFT:    {llm_ttft:>7.0f} ms")
#         print(f"   LLM Total:   {llm_total:>7.0f} ms")
#         print(f"   TTS Total:   {tts_total:>7.0f} ms")
#         print(f"   ─────────────────────")

#         # In real pipeline, LLM streams to TTS, so effective latency ≈ LLM TTFT + TTS
#         effective = llm_ttft + tts_total
#         print(f"   Effective*:  {effective:>7.0f} ms  (TTFT + TTS, streaming overlap)")
#         print(f"   Sequential:  {llm_total + tts_total:>7.0f} ms  (no overlap)")

#         if effective < 800:
#             print(f"\n   ✅ Under 800ms target!")
#         else:
#             print(f"\n   ⚠️  Above 800ms target")


# # ==========================================
# # INTERACTIVE MODE
# # ==========================================

# async def interactive_mode():
#     """Interactive conversation loop — type messages to test latency."""
#     print("\n🎯 Voicebot Latency Tester")
#     print("   Pipeline: Groq LLM (llama-3.3-70b) → Sarvam TTS (bulbul:v3)")
#     print("   Type a message in Hindi to test. Type 'quit' to exit.\n")

#     # Run health check first
#     healthy = await run_health_checks()
#     if not healthy:
#         return

#     print("\n" + "-" * 55)

#     # First, simulate the greeting
#     await run_pipeline_test("नमस्ते")

#     while True:
#         try:
#             user_input = input("\n👤 You: ").strip()
#         except (EOFError, KeyboardInterrupt):
#             break

#         if not user_input or user_input.lower() in ("quit", "exit", "q"):
#             print("👋 Bye!")
#             break

#         await run_pipeline_test(user_input)


# # ==========================================
# # MAIN
# # ==========================================

# if __name__ == "__main__":
#     parser = argparse.ArgumentParser(description="Test voicebot pipeline latency locally")
#     parser.add_argument("--text", type=str, help="Single text input to test")
#     parser.add_argument("--check", action="store_true", help="Run component health checks only")
#     args = parser.parse_args()

#     if args.check:
#         asyncio.run(run_health_checks())
#     elif args.text:
#         asyncio.run(run_pipeline_test(args.text))
#     else:
#         asyncio.run(interactive_mode())
# # from livekit import api

# # token = (
# #     api.AccessToken(
# #         "APIjy4PpsfWiHDr",
# #         "wyGOfJVUjbkCDxK4F2vI8Zt5yfUktfUyyqLmBePTJ11C"
# #     )
# #     .with_identity("admin")
# #     .with_grants(api.VideoGrants(room_create=True))
# #     .to_jwt()
# # )

# # print(token)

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

SIP_OUTBOUND_TRUNK_ID = cfg("sip", "outbound_trunk_id", "ST_BkTtFQHX9ox6")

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
    _llm_provider = _llm_cfg.get("provider", "openai")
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