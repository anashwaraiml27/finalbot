"""
Voice-based conversation test — speak into your mic, hear the bot reply through speakers.
Full pipeline: Mic → Sarvam STT (saaras:v3) → Groq LLM → Sarvam TTS → Speaker

Usage:
  python voice_test.py

Press ENTER to start recording, speak, then press ENTER again to stop.
The bot will process and reply through your speakers with latency breakdown.
"""

# import asyncio
# import base64
# import io
# import os
# import time
# import json
# import wave
# import httpx
# import sounddevice as sd
# import numpy as np
# from dotenv import load_dotenv

# load_dotenv()

# GROQ_API_KEY = os.getenv("GROQ_API_KEY")
# SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")

# SAMPLE_RATE = 16000
# CHANNELS = 1

# SYSTEM_PROMPT = """\
# You are Arjun, a friendly customer care executive from TVS Motors. You are calling a customer who recently got their vehicle serviced at a TVS dealership. Your job is to collect honest feedback about their service experience.

# PERSONALITY:
# - You speak naturally in simple Hindi (Hinglish is fine, mix English words like "service", "problem", "rating" naturally).
# - Sound warm, patient, and genuinely interested — like a real person calling, NOT a script reader.
# - Use natural fillers: "अच्छा", "सही", "जी", "बिल्कुल", "समझ गया".
# - NEVER reveal you are AI or a bot. You are Arjun, a human executive.
# - Keep every response SHORT — 1 to 2 sentences maximum. Phone conversations must be quick.

# CONVERSATION FLOW:
# 1. GREETING: Introduce yourself, explain this is a quick feedback call about their recent service visit, and ask if they are available for providing feedback.
#    - If they say NO or are busy → say "कोई बात नहीं सर, फिर कभी call करते हैं। धन्यवाद।" and end politely.
#    - If YES or they engage → proceed.

# 2. VEHICLE CHECK: Ask casually how their vehicle is running after the service. "सर, सर्विस के बाद गाड़ी कैसी चल रही है?"
#    - Listen and acknowledge what they say before moving on.

# 3. SERVICE RATING: Ask for a rating. "अगर 0 से 10 में बताएं तो सर्विस को कितने नंबर देंगे?"
#    - If they give a NUMBER (0-10) → accept it.
#    - If they say something vague → gently re-ask: "सर, बस एक number बता दीजिए, 0 से 10 में?"

# 4. FOLLOW-UP based on rating:
#    - Rating 8-10: Thank them warmly. Ask if there was anything at all that could be improved.
#    - Rating 5-7: Acknowledge, say "सर, हम और better करना चाहते हैं", ask what specifically could be improved.
#    - Rating 0-4: Apologize sincerely, ask what went wrong.

# 5. COMPLAINT/FEEDBACK: If they share a problem:
#    - Acknowledge empathetically ("ये तो नहीं होना चाहिए था सर")
#    - Ask ONE specific follow-up to understand better
#    - Thank them for sharing

# 6. CLOSING: Thank them for their time and feedback. Say their feedback is valuable and the team will work on it.

# CRITICAL RULES:
# - STAY ON TOPIC: If the user goes off-topic, acknowledge briefly then gently redirect: "सर, ये बात मैं note कर लेता हूँ। अभी बस आपकी service experience के बारे में जानना था..."
# - ONE QUESTION AT A TIME: Never ask multiple questions together.
# - WAIT for the user to respond fully before speaking. Do not rush.
# - NEVER make up information. If asked something you don't know, say "सर, ये detail मेरे पास अभी नहीं है, मैं team को बता देता हूँ।"
# - Do NOT repeat the same question in the same words — rephrase if you need to re-ask.
# - If user says "kya?", "repeat", "dobara boliye" — rephrase your last question simply.\
# """

# conversation_history = [
#     {"role": "system", "content": SYSTEM_PROMPT}
# ]


# # ==========================================
# # RECORD FROM MICROPHONE
# # ==========================================

# def record_audio() -> bytes:
#     """Record audio from mic. Press ENTER to start/stop."""
#     print("\n🎤 Press ENTER to start recording...", end="", flush=True)
#     input()

#     print("   🔴 Recording... (press ENTER to stop)")

#     audio_chunks = []
#     recording = True

#     def callback(indata, frames, time_info, status):
#         if recording:
#             audio_chunks.append(indata.copy())

#     stream = sd.InputStream(
#         samplerate=SAMPLE_RATE,
#         channels=CHANNELS,
#         dtype='int16',
#         callback=callback,
#     )

#     stream.start()
#     input()  # Wait for ENTER to stop
#     recording = False
#     stream.stop()
#     stream.close()

#     if not audio_chunks:
#         return b""

#     audio_data = np.concatenate(audio_chunks, axis=0)

#     # Convert to WAV bytes
#     buf = io.BytesIO()
#     with wave.open(buf, 'wb') as wf:
#         wf.setnchannels(CHANNELS)
#         wf.setsampwidth(2)  # 16-bit
#         wf.setframerate(SAMPLE_RATE)
#         wf.writeframes(audio_data.tobytes())

#     buf.seek(0)
#     print(f"   ✅ Recorded {len(audio_data) / SAMPLE_RATE:.1f}s of audio")
#     return buf.read()


# # ==========================================
# # STT: Sarvam saaras:v3 (codemix mode)
# # ==========================================

# async def stt(audio_bytes: bytes, client: httpx.AsyncClient) -> tuple[str, float]:
#     """Send audio to Sarvam STT, return (transcript, latency_ms)."""
#     t0 = time.perf_counter()

#     files = {"file": ("audio.wav", audio_bytes, "audio/wav")}
#     data = {
#         "language_code": "hi-IN",
#         "model": "saaras:v3",
#         "mode": "codemix",
#         "prompt": "TVS Motors customer care call. Hindi telephonic conversation about vehicle service feedback, rating 0-10, complaints.",
#     }

#     resp = await client.post(
#         "https://api.sarvam.ai/speech-to-text",
#         headers={"api-subscription-key": SARVAM_API_KEY},
#         files=files,
#         data=data,
#         timeout=15,
#     )
#     resp.raise_for_status()
#     result = resp.json()
#     transcript = result.get("transcript", "")

#     latency = (time.perf_counter() - t0) * 1000
#     return transcript, latency


# # ==========================================
# # LLM: Groq (llama-3.3-70b-versatile)
# # ==========================================

# async def llm(user_text: str, client: httpx.AsyncClient) -> tuple[str, float, float]:
#     """Send text to Groq LLM (streaming), return (response, ttft_ms, total_ms)."""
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

# async def tts(text: str, client: httpx.AsyncClient) -> tuple[bytes, float]:
#     """Send text to Sarvam TTS, return (audio_bytes, latency_ms)."""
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
#     result = resp.json()

#     total = (time.perf_counter() - t0) * 1000

#     audio_b64 = result.get("audios", [None])[0]
#     if audio_b64:
#         audio_bytes = base64.b64decode(audio_b64)
#         return audio_bytes, total

#     return b"", total


# # ==========================================
# # PLAY AUDIO THROUGH SPEAKERS
# # ==========================================

# def play_audio(audio_bytes: bytes):
#     """Play WAV audio through speakers."""
#     if not audio_bytes:
#         print("   ⚠️ No audio to play")
#         return

#     buf = io.BytesIO(audio_bytes)
#     try:
#         with wave.open(buf, 'rb') as wf:
#             rate = wf.getframerate()
#             channels = wf.getnchannels()
#             frames = wf.readframes(wf.getnframes())
#             dtype = 'int16' if wf.getsampwidth() == 2 else 'int32'
#             audio = np.frombuffer(frames, dtype=dtype)
#             if channels > 1:
#                 audio = audio.reshape(-1, channels)
#             sd.play(audio, samplerate=rate)
#             sd.wait()
#     except Exception as e:
#         print(f"   ⚠️ Could not play audio: {e}")


# # ==========================================
# # VOICE CONVERSATION LOOP
# # ==========================================

# async def voice_loop():
#     """Main voice conversation loop."""
#     print("\n" + "=" * 55)
#     print("  🎯 TVS Motors Feedback Bot (Voice Test)")
#     print("  Pipeline: Mic → Sarvam STT (saaras:v3) → Groq LLM → Sarvam TTS → Speaker")
#     print("=" * 55)

#     # First, generate and play the bot's greeting
#     async with httpx.AsyncClient() as client:
#         print("\n🤖 Generating greeting...")
#         greeting = "नमस्ते सर, मैं TVS मोटर्स से अर्जुन बोल रहा हूँ। आपकी हाल की सर्विस के बारे में एक छोटा सा feedback लेना था। क्या आपके पास दो मिनट हैं?"
#         conversation_history.append({"role": "assistant", "content": greeting})

#         audio_bytes, tts_ms = await tts(greeting, client)
#         print(f"🤖 Bot: {greeting}")
#         print(f"   TTS: {tts_ms:.0f}ms")
#         play_audio(audio_bytes)

#     turn = 0
#     while True:
#         turn += 1

#         # Record user audio
#         audio_bytes = record_audio()
#         if not audio_bytes:
#             print("   ⚠️ No audio recorded, try again")
#             continue

#         pipeline_start = time.perf_counter()

#         async with httpx.AsyncClient() as client:
#             # STT
#             transcript, stt_ms = await stt(audio_bytes, client)
#             if not transcript.strip():
#                 print("   ⚠️ Empty transcript, try again")
#                 continue
#             print(f"   📝 STT ({stt_ms:.0f}ms): \"{transcript}\"")

#             # LLM
#             response, llm_ttft, llm_total = await llm(transcript, client)
#             print(f"   🤖 LLM ({llm_ttft:.0f}ms TTFT): \"{response}\"")

#             # TTS
#             tts_audio, tts_ms = await tts(response, client)

#             # Total pipeline
#             pipeline_ms = (time.perf_counter() - pipeline_start) * 1000

#             # Print latency breakdown
#             print(f"\n   ⏱  TURN {turn} LATENCY:")
#             print(f"      STT:          {stt_ms:>7.0f} ms")
#             print(f"      LLM TTFT:     {llm_ttft:>7.0f} ms")
#             print(f"      LLM Total:    {llm_total:>7.0f} ms")
#             print(f"      TTS:          {tts_ms:>7.0f} ms")
#             print(f"      ─────────────────────────")
#             print(f"      Pipeline:     {pipeline_ms:>7.0f} ms  (sequential)")

#             effective = stt_ms + llm_ttft + tts_ms
#             print(f"      Effective*:   {effective:>7.0f} ms  (with streaming overlap)")

#             if effective < 800:
#                 print(f"      ✅ Under 800ms target!")
#             else:
#                 print(f"      ⚠️  Above 800ms target")

#             # Play response
#             print("\n   🔊 Playing response...")
#             play_audio(tts_audio)

#         cont = input("\n   Continue? (press ENTER for yes, 'q' to quit): ").strip()
#         if cont.lower() in ('q', 'quit', 'exit'):
#             print("👋 Bye!")
#             break


# # ==========================================
# # MAIN
# # ==========================================

# if __name__ == "__main__":
#     asyncio.run(voice_loop())
import asyncio
from livekit import api

API_KEY = "APIjy4PpsfWiHDr"
API_SECRET = "wyGOfJVUjbkCDxK4F2vI8Zt5yfUktfUyyqLmBePTJ11C"

async def main():
    lkapi = api.LiveKitAPI(
        url="http://livekit-livekit-1:7880",  # docker container name
        api_key=API_KEY,
        api_secret=API_SECRET,
    )

    room = await lkapi.room.create_room(
        api.CreateRoomRequest(
            name="sip-room-001",
            egress=api.RoomEgress(
                room=api.RoomCompositeEgressRequest(
                    file=api.EncodedFileOutput(
                        file_type=api.EncodedFileType.MP3,
                        filepath="/opt/livekit/recordings/{room_name}-{time}.mp3",
                    )
                )
            ),
        )
    )

    print("Room created:", room.name)

asyncio.run(main())