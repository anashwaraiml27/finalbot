import os, httpx
from dotenv import load_dotenv
load_dotenv()

key = os.getenv("GROQ_API_KEY")
print(f"Key starts with: {key[:15]}...")
print(f"Key length: {len(key)}")

r = httpx.post(
    "https://api.groq.com/openai/v1/chat/completions",
    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    json={"model": "llama-3.3-70b-versatile", "messages": [{"role": "user", "content": "Hi"}], "max_tokens": 5},
)
print(f"Status: {r.status_code}")
print(f"Response: {r.text[:300]}")
