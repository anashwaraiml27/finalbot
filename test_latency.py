"""
Local latency test for the voicebot pipeline (no telephony needed).
Tests: Sarvam STT → Groq LLM → Sarvam TTS with timing at each stage.

Usage:
  python test_latency.py                    # Interactive mode (type text)
  python test_latency.py --check            # Verify all components work
  python test_latency.py --text "हाँ जी"    # Single test with given text
"""

import asyncio
import argparse
import os
import time
import json
import httpx
from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")

SYSTEM_PROMPT = """\
You are Arjun, TVS Motors customer care executive. Speak simple spoken Hindi (Hinglish OK). Never reveal you are AI. Keep replies SHORT (1-2 sentences max).

FLOW:
1. Greet → wait for permission
2. Ask: "गाड़ी कैसी चल रही है?" → wait
3. Ask: "0 से 10 में सर्विस को कितने नंबर देंगे?" → wait
4. If rating>=8: "धन्यवाद सर। कोई problem रही?" / If <8: apologize, ask reason
5. On complaint: apologize briefly, ask ONE follow-up, then resume flow

STYLE: Natural Hinglish, short friendly sentences, sound human not scripted.\
"""

conversation_history = [
    {"role": "system", "content": SYSTEM_PROMPT}
]


# ==========================================
# COMPONENT HEALTH CHECKS
# ==========================================

async def check_groq(client: httpx.AsyncClient) -> tuple[bool, str, float]:
    """Test Groq LLM connectivity and key."""
    t0 = time.perf_counter()
    try:
        resp = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": "Say OK"}],
                "max_tokens": 5,
            },
            timeout=10,
        )
        latency = (time.perf_counter() - t0) * 1000
        if resp.status_code == 200:
            return True, "OK", latency
        else:
            err = resp.json().get("error", {}).get("message", resp.text[:100])
            return False, f"HTTP {resp.status_code}: {err}", latency
    except Exception as e:
        return False, str(e), (time.perf_counter() - t0) * 1000


async def check_sarvam_tts(client: httpx.AsyncClient) -> tuple[bool, str, float]:
    """Test Sarvam TTS connectivity."""
    t0 = time.perf_counter()
    try:
        resp = await client.post(
            "https://api.sarvam.ai/text-to-speech",
            headers={
                "api-subscription-key": SARVAM_API_KEY,
                "Content-Type": "application/json",
            },
            json={
                "inputs": ["नमस्ते"],
                "target_language_code": "hi-IN",
                "model": "bulbul:v3",
                "speaker": "shubh",
            },
            timeout=10,
        )
        latency = (time.perf_counter() - t0) * 1000
        if resp.status_code == 200:
            data = resp.json()
            has_audio = bool(data.get("audios", [None])[0])
            return True, f"OK (audio={'yes' if has_audio else 'no'})", latency
        else:
            return False, f"HTTP {resp.status_code}: {resp.text[:100]}", latency
    except Exception as e:
        return False, str(e), (time.perf_counter() - t0) * 1000


async def check_sarvam_stt(client: httpx.AsyncClient) -> tuple[bool, str, float]:
    """Test Sarvam STT connectivity (with a tiny silent WAV)."""
    import io, wave, struct
    # Create minimal WAV with brief silence
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(struct.pack('<' + 'h' * 8000, *([0] * 8000)))  # 0.5s silence
    buf.seek(0)

    t0 = time.perf_counter()
    try:
        resp = await client.post(
            "https://api.sarvam.ai/speech-to-text",
            headers={"api-subscription-key": SARVAM_API_KEY},
            files={"file": ("test.wav", buf.read(), "audio/wav")},
            data={
                "language_code": "hi-IN",
                "model": "saarika:v2.5",
            },
            timeout=10,
        )
        latency = (time.perf_counter() - t0) * 1000
        if resp.status_code == 200:
            return True, "OK", latency
        else:
            return False, f"HTTP {resp.status_code}: {resp.text[:100]}", latency
    except Exception as e:
        return False, str(e), (time.perf_counter() - t0) * 1000


async def run_health_checks():
    """Run all component health checks."""
    print("\n🔍 COMPONENT HEALTH CHECK")
    print("=" * 55)

    # Check env vars first
    checks = {
        "GROQ_API_KEY": GROQ_API_KEY,
        "SARVAM_API_KEY": SARVAM_API_KEY,
    }
    all_ok = True
    for name, val in checks.items():
        if val:
            print(f"   ✅ {name}: set ({val[:12]}...)")
        else:
            print(f"   ❌ {name}: NOT SET")
            all_ok = False

    if not all_ok:
        print("\n❌ Missing API keys. Fix .env and retry.")
        return False

    print()

    async with httpx.AsyncClient() as client:
        # Groq LLM
        ok, msg, ms = await check_groq(client)
        status = "✅" if ok else "❌"
        print(f"   {status} Groq LLM (llama-3.3-70b):  {msg}  ({ms:.0f}ms)")

        # Sarvam STT
        ok2, msg2, ms2 = await check_sarvam_stt(client)
        status2 = "✅" if ok2 else "❌"
        print(f"   {status2} Sarvam STT (saarika:v2.5): {msg2}  ({ms2:.0f}ms)")

        # Sarvam TTS
        ok3, msg3, ms3 = await check_sarvam_tts(client)
        status3 = "✅" if ok3 else "❌"
        print(f"   {status3} Sarvam TTS (bulbul:v3):    {msg3}  ({ms3:.0f}ms)")

    print()
    if ok and ok2 and ok3:
        print("   ✅ All components healthy!")
        return True
    else:
        print("   ❌ Some components failed. Fix issues above and retry.")
        return False


# ==========================================
# LLM: Groq (llama-3.3-70b-versatile)
# ==========================================

async def test_llm(user_text: str, client: httpx.AsyncClient) -> tuple[str, float, float]:
    """Send text to Groq LLM, return (response, ttft_ms, total_ms)."""
    conversation_history.append({"role": "user", "content": user_text})

    t0 = time.perf_counter()
    ttft = None

    resp = await client.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": "llama-3.3-70b-versatile",
            "messages": conversation_history,
            "stream": True,
            "temperature": 0.6,
            "max_tokens": 150,
        },
        timeout=15,
    )
    resp.raise_for_status()

    full_response = ""
    async for line in resp.aiter_lines():
        if not line.startswith("data: "):
            continue
        data = line[6:]
        if data == "[DONE]":
            break
        chunk = json.loads(data)
        delta = chunk["choices"][0].get("delta", {})
        content = delta.get("content", "")
        if content:
            if ttft is None:
                ttft = (time.perf_counter() - t0) * 1000
            full_response += content

    total = (time.perf_counter() - t0) * 1000
    conversation_history.append({"role": "assistant", "content": full_response})

    return full_response, ttft or 0, total


# ==========================================
# TTS: Sarvam Bulbul v3
# ==========================================

async def test_tts(text: str, client: httpx.AsyncClient) -> float:
    """Send text to Sarvam TTS, return total_ms."""
    t0 = time.perf_counter()

    resp = await client.post(
        "https://api.sarvam.ai/text-to-speech",
        headers={
            "api-subscription-key": SARVAM_API_KEY,
            "Content-Type": "application/json",
        },
        json={
            "inputs": [text],
            "target_language_code": "hi-IN",
            "model": "bulbul:v3",
            "speaker": "shubh",
        },
        timeout=15,
    )
    resp.raise_for_status()

    total = (time.perf_counter() - t0) * 1000
    return total


# ==========================================
# FULL PIPELINE TEST
# ==========================================

async def run_pipeline_test(user_text: str):
    """Run LLM → TTS pipeline with a text input and print latency."""
    async with httpx.AsyncClient() as client:
        print(f"\n{'='*50}")
        print(f"👤 User: {user_text}")
        print(f"{'='*50}")

        # LLM
        llm_response, llm_ttft, llm_total = await test_llm(user_text, client)
        print(f"🤖 Bot: {llm_response}")

        # TTS
        tts_total = await test_tts(llm_response, client)

        # Summary
        print(f"\n⏱  LATENCY BREAKDOWN:")
        print(f"   LLM TTFT:    {llm_ttft:>7.0f} ms")
        print(f"   LLM Total:   {llm_total:>7.0f} ms")
        print(f"   TTS Total:   {tts_total:>7.0f} ms")
        print(f"   ─────────────────────")

        # In real pipeline, LLM streams to TTS, so effective latency ≈ LLM TTFT + TTS
        effective = llm_ttft + tts_total
        print(f"   Effective*:  {effective:>7.0f} ms  (TTFT + TTS, streaming overlap)")
        print(f"   Sequential:  {llm_total + tts_total:>7.0f} ms  (no overlap)")

        if effective < 800:
            print(f"\n   ✅ Under 800ms target!")
        else:
            print(f"\n   ⚠️  Above 800ms target")


# ==========================================
# INTERACTIVE MODE
# ==========================================

async def interactive_mode():
    """Interactive conversation loop — type messages to test latency."""
    print("\n🎯 Voicebot Latency Tester")
    print("   Pipeline: Groq LLM (llama-3.3-70b) → Sarvam TTS (bulbul:v3)")
    print("   Type a message in Hindi to test. Type 'quit' to exit.\n")

    # Run health check first
    healthy = await run_health_checks()
    if not healthy:
        return

    print("\n" + "-" * 55)

    # First, simulate the greeting
    await run_pipeline_test("नमस्ते")

    while True:
        try:
            user_input = input("\n👤 You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not user_input or user_input.lower() in ("quit", "exit", "q"):
            print("👋 Bye!")
            break

        await run_pipeline_test(user_input)


# ==========================================
# MAIN
# ==========================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test voicebot pipeline latency locally")
    parser.add_argument("--text", type=str, help="Single text input to test")
    parser.add_argument("--check", action="store_true", help="Run component health checks only")
    args = parser.parse_args()

    if args.check:
        asyncio.run(run_health_checks())
    elif args.text:
        asyncio.run(run_pipeline_test(args.text))
    else:
        asyncio.run(interactive_mode())
