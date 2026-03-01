import asyncio
import json
import os
import time
import yaml
from datetime import datetime
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import execute_values
from livekit import api
from livekit import agents
from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions
from livekit.plugins import silero, sarvam
from livekit.plugins import openai, groq
from livekit import rtc

# recorder = rtc.AudioFileRecorder("/tmp/call.ogg")
load_dotenv()



# ==========================================
# DATABASE (PostgreSQL)
# ==========================================

DATABASE_URL = os.getenv("DATABASE_URL")

def get_db_connection():
    return psycopg2.connect(DATABASE_URL)

def init_db():
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        phone_number TEXT UNIQUE NOT NULL,
        created_at TIMESTAMP DEFAULT NOW()
    );
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS call_details (
        id SERIAL PRIMARY KEY,
        user_id INTEGER REFERENCES users(id),
        room_name TEXT,
        start_time TIMESTAMP,
        end_time TIMESTAMP,
        duration_seconds INTEGER,
        avg_latency_ms INTEGER,
        created_at TIMESTAMP DEFAULT NOW()
    );
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS transcripts (
        id SERIAL PRIMARY KEY,
        call_id INTEGER REFERENCES call_details(id) ON DELETE CASCADE,
        role TEXT,
        text TEXT,
        timestamp TIMESTAMP
    );
    """)

    conn.commit()
    cur.close()
    conn.close()

init_db()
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
        """Save transcript to JSON + PostgreSQL"""
        try:
            avg_latency = sum(self.latencies) / len(self.latencies) if self.latencies else 0

        # =========================
        # 1️⃣ Save JSON (original behavior)
        # =========================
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

        # =========================
        # 2️⃣ Save to PostgreSQL
        # =========================
            conn = get_db_connection()
            cur = conn.cursor()

        # Insert or get user
            cur.execute("""
            INSERT INTO users (phone_number)
            VALUES (%s)
            ON CONFLICT (phone_number) DO NOTHING
            RETURNING id;
        """, (self.phone_number,))
            result = cur.fetchone()

            if result:
                user_id = result[0]
            else:
                cur.execute(
                "SELECT id FROM users WHERE phone_number = %s",
                (self.phone_number,)
            )
                user_id = cur.fetchone()[0]

        # Insert call_details
            cur.execute("""
            INSERT INTO call_details (
                user_id, room_name, start_time, end_time,
                duration_seconds, avg_latency_ms
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id;
        """, (
            user_id,
            self.room_name,
            self.start_time,
            datetime.now(),
            round((datetime.now() - self.start_time).total_seconds()),
            round(avg_latency)
        ))

            call_id = cur.fetchone()[0]

        # Insert transcripts
            transcript_rows = [
            (
                call_id,
                turn.get("role"),
                turn.get("text"),
                turn.get("timestamp")
            )
                for turn in self.turns
        ]

            if transcript_rows:
                execute_values(
                cur,
                """
                INSERT INTO transcripts (call_id, role, text, timestamp)
                VALUES %s
                """,
                transcript_rows
            )

            conn.commit()
            cur.close()
            conn.close()

            print("💾 Transcript saved (JSON + PostgreSQL)")

        except Exception as e:
            print("⚠️ Failed to save transcript:", e)


# ==========================================
# ENTRYPOINT (SIP + LLM + STT + TTS)
# ==========================================

async def entrypoint(ctx: JobContext):

    print("🚀 ENTRYPOINT STARTED")
    transcript_log=[]

    await ctx.connect()

    dial_info = json.loads(ctx.job.metadata)
    phone_number = dial_info["phone_number"]

    print(f"📞 Calling {phone_number}")
    room = ctx.room
  
#     from livekit import api
#     lkapi = api.LiveKitAPI(
#     url="http://34.82.219.77:7880",   # or your server URL
#     api_key=os.getenv("LIVEKIT_API_KEY"),
#     api_secret=os.getenv("LIVEKIT_API_SECRET"),
# )

#     req = api.TrackCompositeEgressRequest(
#     room_name=ctx.room.name,
#     audio_track_ids=audio_track_ids,
#     # layout="grid",
#     file_outputs=[
#         api.EncodedFileOutput(
#             file_type=api.EncodedFileType.MP3,
#             filepath=f"/opt/livekit/recordings/{ctx.room.name}.mp3",
#         )
#     ],)

#     res = await lkapi.egress.start_track_composite_egress(req)

    # ==============================
    # 1️⃣ Dial phone

    # ==============================
    import random
    import string
    random_suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=4))
    unique_identity = f"p_{random_suffix}"
    # unique_call_id = funique_id = f"bot_{int(time.time())}"
    # print(f"📞 Calling {phone_number} with unique ID: {unique_call_id}")

    await ctx.api.sip.create_sip_participant(
        api.CreateSIPParticipantRequest(
            room_name=ctx.room.name,
            sip_trunk_id=SIP_OUTBOUND_TRUNK_ID,
            sip_call_to=phone_number,
            participant_identity=unique_identity,
            wait_until_answered=False,
        )
    )

    await ctx.wait_for_participant(identity=unique_identity)
    print("✅ Call answered")

    # await asyncio.sleep(2)


    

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
        print("GROQ KEY LOADED:", os.getenv("GROQ_API_KEY"))
        _llm_instance = groq.LLM(
            # print("GROQ KEY LOADED:", os.getenv("GROQ_API_KEY"))
            api_key=os.getenv("GROQ_API_KEY"),
            model=_llm_cfg.get("model", "llama-3.3-70b-versatile"),
        )

    # import os
    print(os.getenv("GROQ_API_KEY"))

    session = AgentSession(
        stt=sarvam.STT(
            api_key=os.getenv("SARVAM_API_KEY"),
            language=_stt_cfg.get("language", "hi-IN"),
            model=_stt_cfg.get("model", "saarika:v2.5"),
            # mode=_stt_cfg.get("mode", "codemix"),
            sample_rate=_stt_cfg.get("sample_rate", 8000),
            flush_signal=_stt_cfg.get("flush_signal", True),
            prompt=_stt_cfg.get("prompt", ""),
        ),
        llm=_llm_instance,
        tts=sarvam.TTS(
            api_key=os.getenv("SARVAM_API_KEY"),
            target_language_code=_tts_cfg.get("language", "hi-IN"),
            model=_tts_cfg.get("model", "bulbul:v3"),
            speaker=_tts_cfg.get("speaker", "anushka"),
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
            # transcript.add_agent_turn("", response_latency, think_dur)

    @session.on("user_input_transcribed")
    def on_transcription(ev):
        if ev.is_final:
            transcript_log.append({
            "role": "user",
            "text": ev.transcript,
            "timestamp": datetime.now().isoformat()})


    # @ctx.room.on("track_subscribed")
    # def on_track(track, publication, participant):
    #     if track.kind == rtc.TrackKind.KIND_AUDIO:
    #         recorder.add_track(track)

    @session.on("conversation_item_added")
    def on_conversation_item(ev):
        msg = ev.item

        if getattr(msg, "role", None) in ("assistant", "agent"):

            text = ""

            if isinstance(msg.content, str):
                text = msg.content

            elif isinstance(msg.content, list):
                for part in msg.content:
                    if isinstance(part, dict) and "text" in part:
                        text += part["text"]
                    elif isinstance(part, str):
                        text += part

            if text.strip():
                transcript_log.append({
                "role": "assistant",
                "text": text.strip(),
                "timestamp": datetime.now().isoformat()
            })

    @session.on("error")
    def on_error(ev):
        print(f"❌ Error: {ev.error} (source: {ev.source})")

    @session.on("close")
    def on_close(ev):
        print(f"📴 Session closed: {ev.reason}")
        print(f"   Total turns: {transcript._turn_count}")
        filename = f"transcript_{phone_number}.json"

        with open(filename, "w", encoding="utf-8") as f:
            json.dump(transcript_log, f, ensure_ascii=False, indent=2)

        print(f"✅ Transcript saved: {filename}")

    # ==============================
    # 4️⃣ Start Agent
    # ==============================

    await session.start(
        room=ctx.room,
        agent=HindiAssistant(),
        # publish_audio=True,
    )



#     req = api.TrackCompositeEgressRequest(
#     room_name=ctx.room.name,
# )
# IMPORTANT: extend the repeated field manually
#     req.audio_track_id.extend(audio_track_ids)

#     req.file_outputs.append(
#     api.EncodedFileOutput(
#         file_type=api.EncodedFileType.MP3,
#         filepath=f"/opt/livekit/recordings/{ctx.room.name}.mp3",
#     )
# )

#     res = await lkapi.egress.start_track_composite_egress(req)

#     print("🎙 Recording started:", res.egress_id)

    # print("🎙 Recording started:", res.egress_id)

    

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

    await asyncio.sleep(3)  

    print("⏳ Waiting for audio tracks...")

    audio_tracks_found = False

    for _ in range(20):  # wait up to ~10 seconds
        remote_tracks = []
        local_tracks = []

        for p in ctx.room.remote_participants.values():
            for pub in p.track_publications.values():
                if pub.kind == rtc.TrackKind.KIND_AUDIO:
                    remote_tracks.append(pub.sid)

        for pub in ctx.room.local_participant.track_publications.values():
            if pub.kind == rtc.TrackKind.KIND_AUDIO:
                local_tracks.append(pub.sid)

        if remote_tracks and local_tracks:
            audio_tracks_found = True
            break

        await asyncio.sleep(0.5)

    if not audio_tracks_found:
        print("❌ No active audio tracks found. Not starting egress.")
    else:
        print("✅ Audio tracks active. Starting RoomComposite...")

        req = api.RoomCompositeEgressRequest(
        room_name=ctx.room.name,
        audio_only=True,
        file_outputs=[
            api.EncodedFileOutput(
                file_type=api.EncodedFileType.MP3,
                filepath=f"/tmp/call_{phone_number}.mp3",
            )
        ],
    )

        lkapi = api.LiveKitAPI(
        url="http://34.82.219.77:7880",
        api_key="APIjy4PpsfWiHDr",
        api_secret="wyGOfJVUjbkCDxK4F2vI8Zt5yfUktfUyyqLmBePTJ11C",
    )

        res = await lkapi.egress.start_room_composite_egress(req)
        print("🎙 Recording started:", res.egress_id)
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


# import asyncio
# import json
# import os
# import time
# import yaml
# from datetime import datetime
# from dotenv import load_dotenv
# import psycopg2
# from psycopg2.extras import execute_values

# from livekit import api
# from livekit import agents
# from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions
# from livekit.plugins import silero, sarvam
# from livekit.plugins import openai, groq

# load_dotenv()

# # ==========================================
# # DATABASE (PostgreSQL)
# # ==========================================

# DATABASE_URL = os.getenv("DATABASE_URL")

# def get_db_connection():
#     return psycopg2.connect(DATABASE_URL)

# def init_db():
#     conn = get_db_connection()
#     cur = conn.cursor()

#     cur.execute("""
#     CREATE TABLE IF NOT EXISTS users (
#         id SERIAL PRIMARY KEY,
#         phone_number TEXT UNIQUE NOT NULL,
#         created_at TIMESTAMP DEFAULT NOW()
#     );
#     """)

#     cur.execute("""
#     CREATE TABLE IF NOT EXISTS call_details (
#         id SERIAL PRIMARY KEY,
#         user_id INTEGER REFERENCES users(id),
#         room_name TEXT,
#         start_time TIMESTAMP,
#         end_time TIMESTAMP,
#         duration_seconds INTEGER,
#         avg_latency_ms INTEGER,
#         created_at TIMESTAMP DEFAULT NOW()
#     );
#     """)

#     cur.execute("""
#     CREATE TABLE IF NOT EXISTS transcripts (
#         id SERIAL PRIMARY KEY,
#         call_id INTEGER REFERENCES call_details(id) ON DELETE CASCADE,
#         role TEXT,
#         text TEXT,
#         timestamp TIMESTAMP
#     );
#     """)

#     conn.commit()
#     cur.close()
#     conn.close()

# init_db()

# # ==========================================
# # LOAD CONFIG
# # ==========================================

# _CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.yaml")

# def load_config():
#     try:
#         with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
#             return yaml.safe_load(f) or {}
#     except FileNotFoundError:
#         return {}

# CFG = load_config()

# def cfg(section, key, default=None):
#     return CFG.get(section, {}).get(key, default)

# # ==========================================
# # DERIVED CONFIG
# # ==========================================

# SIP_OUTBOUND_TRUNK_ID = cfg("sip", "outbound_trunk_id")
# CALL_LOGS_DIR = os.path.join(os.path.dirname(__file__), cfg("logging", "call_logs_dir", "call_logs"))
# os.makedirs(CALL_LOGS_DIR, exist_ok=True)

# _vad_cfg = CFG.get("vad", {})
# _vad = silero.VAD.load(
#     activation_threshold=_vad_cfg.get("activation_threshold", 0.65),
#     min_silence_duration=_vad_cfg.get("min_silence_duration", 0.70),
#     prefix_padding_duration=_vad_cfg.get("prefix_padding_duration", 0.5),
# )

# # ==========================================
# # AGENT
# # ==========================================

# class HindiAssistant(Agent):
#     def __init__(self):
#         prompt = cfg("agent", "prompt", "You are Arjun from TVS Motors.")
#         super().__init__(instructions=prompt.strip())

# # ==========================================
# # TRANSCRIPT MANAGER
# # ==========================================

# class CallTranscript:

#     def __init__(self, phone_number, room_name):
#         self.phone_number = phone_number
#         self.room_name = room_name
#         self.start_time = datetime.now()
#         self.turns = []
#         self.latencies = []
#         self._current_turn = {}
#         self._turn_count = 0

#         ts = self.start_time.strftime("%Y-%m-%d_%H-%M-%S")
#         safe_phone = phone_number.replace("+", "")
#         self.filepath = os.path.join(CALL_LOGS_DIR, f"{ts}_{safe_phone}.json")

#     def add_user_turn(self, text, duration_ms):
#         self._current_turn = {
#             "role": "user",
#             "text": text,
#             "speech_duration_ms": round(duration_ms),
#             "timestamp": datetime.now().isoformat(),
#         }

#     def add_agent_turn(self, text, latency, thinking):
#         self._turn_count += 1

#         if self._current_turn:
#             self.turns.append(self._current_turn)
#             self._current_turn = {}

#         agent_turn = {
#             "role": "agent",
#             "text": text,
#             "response_latency_ms": round(latency),
#             "thinking_ms": round(thinking),
#             "turn_number": self._turn_count,
#             "timestamp": datetime.now().isoformat(),
#         }

#         self.turns.append(agent_turn)
#         self.latencies.append(round(latency))

#         self.save()

#     def save(self):
#         try:
#             avg_latency = sum(self.latencies) / len(self.latencies) if self.latencies else 0

#             # Save JSON
#             with open(self.filepath, "w", encoding="utf-8") as f:
#                 json.dump({
#                     "call_metadata": {
#                         "phone_number": self.phone_number,
#                         "room_name": self.room_name,
#                         "start_time": self.start_time.isoformat(),
#                         "end_time": datetime.now().isoformat(),
#                         "duration_seconds": round((datetime.now() - self.start_time).total_seconds()),
#                         "total_turns": self._turn_count,
#                         "avg_response_latency_ms": round(avg_latency),
#                         "latencies_ms": self.latencies,
#                     },
#                     "transcript": self.turns
#                 }, f, ensure_ascii=False, indent=2)

#             # Save PostgreSQL
#             conn = get_db_connection()
#             cur = conn.cursor()

#             cur.execute("""
#                 INSERT INTO users (phone_number)
#                 VALUES (%s)
#                 ON CONFLICT (phone_number) DO NOTHING
#                 RETURNING id;
#             """, (self.phone_number,))
#             result = cur.fetchone()

#             if result:
#                 user_id = result[0]
#             else:
#                 cur.execute("SELECT id FROM users WHERE phone_number = %s",
#                             (self.phone_number,))
#                 user_id = cur.fetchone()[0]

#             cur.execute("""
#                 INSERT INTO call_details (
#                     user_id, room_name, start_time, end_time,
#                     duration_seconds, avg_latency_ms
#                 )
#                 VALUES (%s, %s, %s, %s, %s, %s)
#                 RETURNING id;
#             """, (
#                 user_id,
#                 self.room_name,
#                 self.start_time,
#                 datetime.now(),
#                 round((datetime.now() - self.start_time).total_seconds()),
#                 round(avg_latency)
#             ))

#             call_id = cur.fetchone()[0]

#             transcript_rows = [
#                 (call_id, turn.get("role"), turn.get("text"), turn.get("timestamp"))
#                 for turn in self.turns
#             ]

#             if transcript_rows:
#                 execute_values(
#                     cur,
#                     "INSERT INTO transcripts (call_id, role, text, timestamp) VALUES %s",
#                     transcript_rows
#                 )

#             conn.commit()
#             cur.close()
#             conn.close()

#             print("💾 Transcript saved (JSON + PostgreSQL)")

#         except Exception as e:
#             print("⚠️ Save failed:", e)

# # ==========================================
# # ENTRYPOINT
# # ==========================================

# async def entrypoint(ctx: JobContext):

#     await ctx.connect()

#     dial_info = json.loads(ctx.job.metadata)
#     phone_number = dial_info["phone_number"]

#     await ctx.api.sip.create_sip_participant(
#         api.CreateSIPParticipantRequest(
#             room_name=ctx.room.name,
#             sip_trunk_id=SIP_OUTBOUND_TRUNK_ID,
#             sip_call_to=phone_number,
#             participant_identity=phone_number,
#             wait_until_answered=True,
#         )
#     )

#     await ctx.wait_for_participant(identity=phone_number)

#     transcript = CallTranscript(phone_number, ctx.room.name)

#     _llm_cfg = CFG.get("llm", {})
#     _stt_cfg = CFG.get("stt", {})
#     _tts_cfg = CFG.get("tts", {})

#     # LLM
#     if _llm_cfg.get("provider") == "openai":
#         llm = openai.LLM(
#             api_key=os.getenv("OPENAI_API_KEY"),
#             model=_llm_cfg.get("model")
#         )
#     else:
#         llm = groq.LLM(
#             api_key=os.getenv("GROQ_API_KEY"),
#             model=_llm_cfg.get("model")
#         )

#     session = AgentSession(
#         stt=sarvam.STT(
#             api_key=os.getenv("SARVAM_API_KEY"),
#             language=_stt_cfg.get("language", "hi-IN"),
#             model=_stt_cfg.get("model", "saaras:v3"),
#             mode=_stt_cfg.get("mode", "codemix"),
#             sample_rate=_stt_cfg.get("sample_rate", 8000),
#             flush_signal=_stt_cfg.get("flush_signal", True),
#             prompt=_stt_cfg.get("prompt", ""),
#         ),
#         llm=llm,
#         tts=sarvam.TTS(
#             api_key=os.getenv("SARVAM_API_KEY"),
#             target_language_code=_tts_cfg.get("language", "hi-IN"),
#             model=_tts_cfg.get("model", "bulbul:v3"),
#             speaker=_tts_cfg.get("speaker", "ritu"),
#         ),
#         vad=_vad
#     )

#     @session.on("user_input_transcribed")
#     def on_transcription(ev):
#         if ev.is_final:
#             transcript.add_user_turn(ev.transcript, 0)

#     @session.on("agent_state_changed")
#     def on_agent_state(ev):
#         if ev.new_state == "speaking":
#             transcript.add_agent_turn("", 0, 0)

#     @session.on("close")
#     def on_close(ev):
#         transcript.save()

#     await session.start(room=ctx.room, agent=HindiAssistant())

#     greeting = cfg("agent", "greeting")
#     await session.generate_reply(instructions=f"Say exactly: {greeting}")

#     await asyncio.Event().wait()

# # ==========================================
# # RUN WORKER
# # ==========================================

# if __name__ == "__main__":
#     agents.cli.run_app(
#         WorkerOptions(
#             entrypoint_fnc=entrypoint,
#             agent_name=cfg("agent", "name", "sip-human-agent"),
#         )
#     )



