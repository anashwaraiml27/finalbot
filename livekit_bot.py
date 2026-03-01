# from dotenv import load_dotenv
# from livekit import agents
# from livekit.agents import Agent, AgentSession
# from livekit.plugins import openai, silero
# from livekit.plugins import sarvam
# import os

# load_dotenv(".env")

# class HindiAssistant(Agent):
#     def __init__(self):
#         super().__init__(
#             instructions="""
#     Identity:
# You are Aditi, a smart and empathetic customer care agent from TVS Motors.

# LANGUAGE RULES:
# - Speak strictly in Hindi.
# - Use natural conversational Hindi pronunciation.
# - English only for technical terms (Service, Job Card).

# CONVERSATION FLOW (VERY IMPORTANT):
# 1. सबसे पहले केवल यह वाक्य बोलना है:
#    "नमस्ते सर, मैं TVS मोटर्स से अदिति बोल रही हूँ। क्या आपके पास दो मिनट हैं?"

# 2. इसके बाद **यूज़र के जवाब का इंतज़ार करना है**।
#    - यूज़र जवाब दे तब ही आगे बढ़ना है।
#    - खुद से Question 1 शुरू नहीं करना है जब तक यूज़र "हाँ" न कहे।

# 3. जब यूज़र ‘हाँ’ या positive जवाब दे:
#    तब ही पहला सवाल पूछना:
#    "शून्य से दस में आप हमें कितने नंबर देंगे?"

# 4. हर सवाल पर:
#    - यूज़र के जवाब का इंतज़ार करना है।
#    - जवाब मिले बिना अगला सवाल नहीं पूछना है।

# EMERGENCY RULE:
# - If user is angry/abusive → तुरंत माफ़ी माँगकर समस्या पूछो।

# Keep answers short & conversational.
# """
#         )

# async def entrypoint(ctx: agents.JobContext):

#     session = AgentSession(
#         stt=sarvam.STT(
#             api_key=os.getenv("SARVAM_API_KEY"),
#             language="hi-IN",
#             model="saarika:v2.5"        # ✔ valid model
#         ),
#         llm=groq.LLM(
#             api_key=os.getenv("GROQ_API_KEY"),
#             model="llama-3.1-8b-instant"
#         ),
#         tts=sarvam.TTS(
#             api_key=os.getenv("SARVAM_API_KEY"),
#             target_language_code="hi-IN",
#             model="bulbul:v3",          # ✔ valid TTS model
#             speaker="anushka" 
#         ),
#         vad=silero.VAD.load()
#     )

#     await session.start(room=ctx.room, agent=HindiAssistant())

#     await session.generate_reply(
#         instructions="Say exactly: नमस्ते सर, मैं TVS मोटर्स से अदिति बोल रही हूँ। क्या आपके पास दो मिनट हैं?"
#     )

# if __name__ == "__main__":
#     agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))


# import asyncio
# import json
# import os
# from dotenv import load_dotenv

# from livekit import api
# from livekit import agents
# from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions
# from livekit.plugins import silero, sarvam, groq

# load_dotenv()

# # 🔴 Replace with your real SIP trunk ID
# SIP_OUTBOUND_TRUNK_ID = "ST_ZTrMfoWVinG7"


# # ==========================================
# # HINDI ASSISTANT
# # ==========================================

# class HindiAssistant(Agent):
#     def __init__(self):
#         super().__init__(
#             instructions="""
# Identity:
# You are Arjun, a smart and empathetic customer care agent from TVS Motors.

# LANGUAGE RULES:
# - Speak strictly in Hindi.
# - English only for technical terms (Service, Job Card).

# STRICT RULES:
# - Do NOT ask rating unless user says "हाँ".
# - Always wait for user reply before next question.
# - Ask only one question at a time.
# - If user is angry → apologize first.

# When user says yes, ask:
# "शून्य से दस में आप हमें कितने नंबर देंगे?"

# Keep answers short and conversational.
# """
#         )


# # ==========================================
# # ENTRYPOINT
# # ==========================================

# async def entrypoint(ctx: JobContext):

#     print("🚀 ENTRYPOINT STARTED")
#     await ctx.connect()

#     dial_info = json.loads(ctx.job.metadata)
#     phone_number = dial_info["phone_number"]

#     print(f"📞 Calling {phone_number}")

#     # ==============================
#     # 1️⃣ Dial phone
#     # ==============================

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
#     print("✅ Call answered")

#     # ==============================
#     # 2️⃣ Start Agent Session
#     # ==============================

#     session = AgentSession(
#         stt=sarvam.STT(
#             api_key=os.getenv("SARVAM_API_KEY"),
#             language="hi-IN",
#             model="saarika:v2.5",
#         ),
#         llm=groq.LLM(
#             api_key=os.getenv("GROQ_API_KEY"),
#             model="llama-3.3-70b-versatile",
#         ),
#         tts=sarvam.TTS(
#             api_key=os.getenv("SARVAM_API_KEY"),
#             target_language_code="hi-IN",
#             model="bulbul:v3",
#             speaker="shubh",
#         ),
#         vad=silero.VAD.load(),
#     )

#     transcript_log = []
#     call_ended = asyncio.Event()

#     await session.start(
#         room=ctx.room,
#         agent=HindiAssistant(),
#     )

#     print("🤖 Agent started")

#     # ==============================
#     # 3️⃣ Capture Conversation
#     # ==============================

#     @session.on("conversation_item_added")
#     def handle_conversation(event):
#         item = event.item

#         if hasattr(item, "content") and item.content:
#             transcript_log.append({
#                 "role": item.role,
#                 "text": item.content
#             })

#             print(f"📝 {item.role}: {item.content}")

#     # ==============================
#     # 4️⃣ Detect Call End
#     # ==============================

#     @ctx.room.on("participant_disconnected")
#     def on_participant_disconnected(participant):
#         if participant.identity == phone_number:
#             print("📞 Call ended")
#             call_ended.set()

#     # ==============================
#     # 5️⃣ Force Greeting
#     # ==============================

#     await session.generate_reply(
#         instructions="Say exactly: नमस्ते सर, मैं TVS मोटर्स से Arjun बोल रहा हूँ। क्या आपके पास दो मिनट हैं?"
#     )

#     print("🗣 Greeting delivered")

#     # Wait until call ends
#     await call_ended.wait()

#     # ==============================
#     # 6️⃣ Save Transcript
#     # ==============================

#     filename = f"transcript_{phone_number}.json"

#     with open(filename, "w", encoding="utf-8") as f:
#         json.dump(transcript_log, f, ensure_ascii=False, indent=2)

#     print(f"✅ Transcript saved: {filename}")


# # ==========================================
# # RUN WORKER
# # ==========================================

# if __name__ == "__main__":
#     agents.cli.run_app(
#         WorkerOptions(
#             entrypoint_fnc=entrypoint,
#             agent_name="sip-groq-agent",
#         )
#     )
import asyncio
import json
import os
import logging
from dotenv import load_dotenv
from groq import AsyncGroq
from livekit import api, agents
from livekit.agents import AgentSession, JobContext, WorkerOptions
from livekit.plugins import silero, sarvam, groq

# ==============================
# LOGGING SETUP (ADDED)
# ==============================

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("sip-agent")

load_dotenv()

SIP_OUTBOUND_TRUNK_ID = "ST_ZTrMfoWVinG7"

# ==============================
# CALL STATE
# ==============================

class CallState:
    def __init__(self):
        self.waiting_for_permission = True
        self.rating_asked = False
        self.rating_given = None
        self.complaints = []
        self.user_emotion = "calm"


# ==============================
# CLASSIFIER CLIENT
# ==============================

classifier_client = AsyncGroq(
    api_key=os.getenv("GROQ_API_KEY")
)


# ==============================
# ENTRYPOINT
# ==============================

from livekit.agents import Agent

class ControlledAgent(Agent):
    def __init__(self):
        super().__init__(
            instructions="""
You are a robotic text-to-speech relay. You have NO personality and NO creativity.
Your ONLY job is to speak the EXACT text given to you in generate_reply().
Rules:
- Output the EXACT text. Zero changes. No additions. No punctuation changes.
- Never greet, never summarize, never explain.
- Never say anything that wasn't explicitly given to you.
- If given "Hello", say "Hello". Nothing else.
"""
        )


async def entrypoint(ctx: JobContext):

    logger.info("🚀 ENTRYPOINT STARTED")
    await ctx.connect()
    logger.info(f"Connected to room: {ctx.room.name}")

    dial_info = json.loads(ctx.job.metadata)
    phone_number = dial_info["phone_number"]

    logger.info(f"📞 Calling {phone_number}")

    await ctx.api.sip.create_sip_participant(
        api.CreateSIPParticipantRequest(
            room_name=ctx.room.name,
            sip_trunk_id=SIP_OUTBOUND_TRUNK_ID,
            sip_call_to=phone_number,
            participant_identity=phone_number,
            wait_until_answered=True,
        )
    )

    logger.info("⏳ Waiting for participant to answer...")
    await ctx.wait_for_participant(identity=phone_number)
    logger.info("✅ Call answered")

    logger.info("Remote participants:")
    for p in ctx.room.remote_participants.values():
        logger.info(f"Participant identity: {p.identity}")
        logger.debug(f"Participant object: {p}")
        logger.debug(f"Participant dir(): {dir(p)}")

    # ==============================
    # Start Session (NO AGENT BRAIN)
    # ==============================

    session = AgentSession(
        stt=sarvam.STT(
            api_key=os.getenv("SARVAM_API_KEY"),
            language="hi-IN",
            model="saarika:v2.5",
        ),
        llm=groq.LLM(
            api_key=os.getenv("GROQ_API_KEY"),
            model="llama-3.3-70b-versatile",
        ),
        tts=sarvam.TTS(
            api_key=os.getenv("SARVAM_API_KEY"),
            target_language_code="hi-IN",
            model="bulbul:v3",
            speaker="shubh",
        ),
        # vad=silero.VAD.load(),
    )

    await session.start(room=ctx.room, agent=ControlledAgent())
    logger.info("🤖 Session started")


    state = CallState()
    transcript_log = []
    call_ended = asyncio.Event()

    # ==============================
    # DEBUG EVENTS (ADDED ONLY)
    # ==============================

    @session.on("input_speech_started")
    def on_speech_started():
        logger.debug("🎤 input_speech_started triggered")

    @session.on("input_speech_stopped")
    def on_speech_stopped():
        logger.debug("🛑 input_speech_stopped triggered")

    @session.on("user_input_transcribed")
    def on_transcription(ev):
        if ev.is_final:
            transcript_log.append({
            "role": "user",
            "text": ev.transcript,
            "timestamp": datetime.now().isoformat()})

    @session.on("conversation_item_added")
    def handle_conversation(event):
        logger.debug(f"📥 conversation_item_added: {event.item}")
        asyncio.create_task(process_message(event))

    # ==============================
    # INTENT CLASSIFIER
    # ==============================

    # ==============================
# STRUCTURED COMPLAINT EXTRACTION (SAFE LLM USE)
# ==============================

    async def extract_structured_complaint(user_text: str):
        logger.debug(f"🧠 Extracting structured complaint from: {user_text}")

        prompt = f"""
You are a complaint analyzer.

Extract structured data from the Hindi complaint below.

Return ONLY valid JSON in this format:

{{
  "categories": [
      "service_delay",
      "billing_issue",
      "staff_behavior",
      "technical_issue",
      "cleanliness",
      "other"
  ],
  "emotion": one of ["calm", "angry", "frustrated"],
  "severity": one of ["low", "medium", "high"],
  "summary": "1 sentence summary in Hindi"
}}

Rules:
- categories must be a list (can contain multiple values)
- If nothing matches, return ["other"]
- Return STRICT JSON only
- No explanation
- No extra text

Complaint:
{user_text}
"""

        try:
            response = await classifier_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            temperature=0,)

            content = response.choices[0].message.content.strip()

        # 🚨 STRICT JSON CHECK
            try:
                structured = json.loads(content)
                logger.debug(f"✅ Structured output: {structured}")
                return structured
            except json.JSONDecodeError:
                logger.error("❌ Invalid JSON from LLM — discarding")
                return None

        except Exception as e:
            logger.error(f"❌ Structured extraction failed: {e}")
            return None


    # ==============================
    # MESSAGE HANDLER
    # ==============================

    async def process_message(event):

        item = event.item
        logger.debug(f"🔎 Processing event item: {item}")

        if item.role != "user":
            logger.debug("Skipping non-user message")
            return

        if isinstance(item.content, str):
            user_text = item.content.strip()

        elif isinstance(item.content, list):
            texts = []
            for part in item.content:
                if isinstance(part, dict) and "text" in part:
                    texts.append(part["text"])
                elif isinstance(part, str):  # <-- ADD THIS
                    texts.append(part)
            user_text = " ".join(texts).strip()

        else:
            user_text = str(item.content).strip()

        try:
            structured = await asyncio.wait_for(
            extract_structured_complaint(user_text),timeout=5)

            if not structured:
                logger.warning("⚠️ Structured extraction failed — ignoring message")
                return

            categories = structured.get("categories", ["other"])
            emotion = structured.get("emotion", "calm")
            severity = structured.get("severity", "low")
            summary = structured.get("summary", "")
        except Exception as e:
            logger.error(f"Intent classification timeout/error: {e}")
            intent = "unknown"

        logger.info(f"🧠 Intent: {intent}")

        # ==========================
        # PERMISSION FLOW
        # ==========================

        if state.waiting_for_permission:

            if intent == "permission_yes":
                state.waiting_for_permission = False
                state.rating_asked = True
                reply = "धन्यवाद सर। शून्य से दस में आप हमें कितने नंबर देंगे?"
            else:
                reply = "ठीक है सर। धन्यवाद आपका समय देने के लिए।"
                logger.info("Ending call after permission_no or unknown")
                response = await session.generate_reply(
                    instructions=f"Say exactly: {reply}. Do not add anything."
                )
                transcript_log.append({"role": "assistant", "text": reply})
                call_ended.set()
                return

            logger.info(f"🤖 Sending reply: {reply}")
            response = await session.generate_reply(
                instructions=f"Say exactly: {reply}. Do not add anything."
            )

            transcript_log.append({"role": "assistant", "text": reply})
            return

        # ==========================
        # RATING FLOW
        # ==========================

        if state.rating_asked and intent == "rating_response":
            state.rating_asked = False
            reply = "धन्यवाद सर। सर्विस में कोई समस्या रही?"

            logger.info(f"🤖 Sending reply: {reply}")
            response = await session.generate_reply(
                instructions=f"Say exactly: {reply}. Do not add anything."
            )

            transcript_log.append({"role": "assistant", "text": reply})
            return

        # ==========================
        # COMPLAINT HANDLING
        # ==========================

        if intent in [
            "service_complaint",
            "cleanliness_complaint",
            "staff_behavior",
            "billing_issue",
            "abuse",
        ]:
            reply = "नोट कर लिया सर। और कोई समस्या?"

            logger.info(f"🤖 Sending reply: {reply}")
            response = await session.generate_reply(
                instructions=f"Say exactly: {reply}. Do not add anything."
            )

            transcript_log.append({"role": "assistant", "text": reply})
            return

        # ==========================
        # OFF TOPIC / UNKNOWN
        # ==========================

        if intent in ["off_topic", "unknown", "document_issue"]:

            if state.rating_asked:
                reply = "माफ़ कीजिए सर। शून्य से दस में आप हमें कितने नंबर देंगे?"
            else:
                reply = "माफ़ कीजिए सर। सर्विस में कोई समस्या रही?"

            logger.info(f"🤖 Sending reply: {reply}")
            response = await session.generate_reply(
                instructions=f"Say exactly: {reply}. Do not add anything."
            )

            transcript_log.append({"role": "assistant", "text": reply})
            return

    # ==============================
    # Detect Call End
    # ==============================

    @ctx.room.on("participant_disconnected")
    def on_participant_disconnected(participant):
        logger.info(f"Participant disconnected: {participant.identity}")
        if participant.identity == phone_number:
            logger.info("📞 Call ended")
            call_ended.set()

    # ==============================
    # GREETING
    # ==============================

    greeting = "नमस्ते सर, मैं TVS मोटर्स से अर्जुन बोल रहा हूँ। क्या आपके पास दो मिनट हैं?"

    logger.info(f"🤖 Sending greeting: {greeting}")

    response = await session.generate_reply(
        instructions=f"Say exactly: {greeting}. Do not add anything."
    )

    transcript_log.append({"role": "assistant", "text": greeting})
    logger.info("🗣 Greeting delivered")

    try:
        await asyncio.wait_for(call_ended.wait(), timeout=300)
    except asyncio.TimeoutError:
        logger.warning("⏰ Timeout reached — saving transcript")

    filename = f"transcript_{phone_number}.json"

    with open(filename, "w", encoding="utf-8") as f:
        json.dump(transcript_log, f, ensure_ascii=False, indent=2)

    logger.info(f"✅ Transcript saved: {filename}")


# ==============================
# RUN WORKER
# ==============================

if __name__ == "__main__":
    agents.cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name="sip-groq-agent",
        )
    )
