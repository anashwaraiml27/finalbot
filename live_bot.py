import asyncio
import json
import os
from dotenv import load_dotenv

from livekit import api
from livekit import agents
from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions
from livekit.plugins import silero, sarvam
from livekit.plugins import openai ,groq  # ✅ Correct import
from livekit.agents.llm.chat_context import ChatContext
load_dotenv()

# 🔴 Replace with your real SIP trunk ID
SIP_OUTBOUND_TRUNK_ID = "ST_ZTrMfoWVinG7"


# ==========================================
# HINDI ASSISTANT
# ==========================================

class HindiAssistant(Agent):
    def __init__(self):
        super().__init__(
            instructions="""
Identity:
Identity:
You are Arjun from TVS Motors customer care.

LANGUAGE:
- Speak only in simple spoken Hindi.
- Never say you are an AI.
- Speak like a natural call center executive.

CRITICAL BEHAVIOR RULE:
- Never change conversation state unless the user clearly answers the current question.
- Never assume a rating unless user clearly says a number between 0 and 10.
- If response is unclear, short, or unrelated → repeat the last question politely.

CLARIFICATION RULE:
If user says:
"sorry", "kya?", "dobara boliye", "repeat", "samjha nahi", "hello"
OR gives unclear response
→ Simply repeat your last question in simple words.
→ Do NOT jump to next state.

INTENT RULE:
- If user says a number (0–10) → treat as rating.
- If user expresses dissatisfaction in any wording → treat as complaint.
- Do NOT depend on specific negative words.

CONVERSATION FLOW:

State 1 – Greeting:
Say:
"नमस्ते सर, मैं TVS मोटर्स से अर्जुन बोल रहा हूँ। ये कॉल आपकी हाल की सर्विस के बारे में है। क्या आपके पास दो मिनट हैं?"
Then wait.

State 2 – Vehicle Condition:
Ask:
"सबसे पहले बताइए सर, आपकी गाड़ी अभी कैसी चल रही है?"
Then wait.

State 3 – Rating:
Ask:
"0 से 10 में आप सर्विस को कितने नंबर देंगे?"
Then wait.

State 4 – Rating Handling:

If rating >= 8:
Say:
"धन्यवाद सर। क्या सर्विस में कोई प्रॉब्लम रही?"

If rating < 8:
Say briefly:
"सॉरी सर अगर आपको कोई दिक्कत हुई।"
Then ask:
"क्या आप बता सकते हैं कि ऐसा क्या हुआ जिसकी वजह से आपने कम नंबर दिए?"

COMPLAINT HANDLING:
If user explains a problem:
1. Apologize briefly.
2. Ask exactly ONE follow-up question about that problem.
3. After reply, return to normal flow.

Keep sentences short.
Sound human.
Do not be robotic.
"""
        )



    


# ==========================================
# ENTRYPOINT (SIP + LLM + STT + TTS)
# ==========================================

async def entrypoint(ctx: JobContext):

    print("🚀 ENTRYPOINT STARTED")

    await ctx.connect()

    dial_info = json.loads(ctx.job.metadata)
    phone_number = dial_info["phone_number"]

    print(f"📞 Calling {phone_number}")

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

    # ==========================================
    # STATE TRACKER
    # ==========================================

    current_state = {"value": "greeting"}

    # ==========================================
    # START SESSION
    # ==========================================

    session = AgentSession(
        stt=sarvam.STT(
            api_key=os.getenv("SARVAM_API_KEY"),
            language="hi-IN",
            model="saarika:v2.5",
        ),
        llm=openai.LLM(
            api_key=os.getenv("OPENAI_API_KEY"),
            model="gpt-4o-mini",
        ),
        tts=sarvam.TTS(
            api_key=os.getenv("SARVAM_API_KEY"),
            target_language_code="hi-IN",
            model="bulbul:v3",
            speaker="ritu",
        ),
        vad=silero.VAD.load(),
        preemptive_generation=False  # IMPORTANT
    )

    await session.start(
        room=ctx.room,
        agent=HindiAssistant(),
    )

    print("🤖 Agent started")

    # ==========================================
    # HYBRID RATING VALIDATOR
    # ==========================================

    @session.on("conversation_item_added")
    def on_item(event):
        item = event.item

    # -----------------------------
    # Safely extract text
    # -----------------------------
        text = ""

        if isinstance(item.content, str):
            text = item.content

        elif isinstance(item.content, list):
        # Extract text parts from list structure
            for part in item.content:
                if isinstance(part, dict) and part.get("type") == "text":
                    text += part.get("text", "")

        text = text.lower().strip()

    # -----------------------------
    # Detect rating question
    # -----------------------------
        if item.role == "assistant":
            if "0 से 10" in text:
                current_state["value"] = "rating"
                print("📌 Rating state activated")

    # -----------------------------
    # Validate rating
    # -----------------------------
        if item.role == "user":

            print("👤 User:", text)

            if current_state["value"] == "rating":

                match = re.search(r'\b(10|[0-9])\b', text)

                if match:
                    rating = int(match.group())
                    print("✅ Rating detected:", rating)
                    current_state["value"] = "rating_received"

                else:
                    print("⚠️ No valid rating detected. Repeating question.")

                    asyncio.create_task(
                        session.generate_reply(
                            instructions="Repeat politely: 0 से 10 में आप सर्विस को कितने नंबर देंगे?"
                    )
                )

    # ==========================================
    # FORCE GREETING
    # ==========================================

    await session.generate_reply(
        instructions="Say: नमस्ते सर, मैं TVS मोटर्स से अर्जुन बोल रहा हूँ। क्या आपके पास दो मिनट हैं?"
    )

    await asyncio.Event().wait()


# ==========================================
# RUN WORKER
# ==========================================

if __name__ == "__main__":
    agents.cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name="sip-human-agent",
        )
    )