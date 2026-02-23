"""
Dispatch a call to a phone number via the LiveKit bot.
Usage: python dial.py +919958793589
"""
import sys
import os
import json
from dotenv import load_dotenv
from livekit import api

load_dotenv()

async def main():
    if len(sys.argv) < 2:
        print("Usage: python dial.py <phone_number>")
        print("Example: python dial.py +919958793589")
        sys.exit(1)

    phone_number = sys.argv[1]

    lk = api.LiveKitAPI(
        url=os.getenv("LIVEKIT_URL"),
        api_key=os.getenv("LIVEKIT_API_KEY"),
        api_secret=os.getenv("LIVEKIT_API_SECRET"),
    )

    dispatch = await lk.agent_dispatch.create_dispatch(
        api.CreateAgentDispatchRequest(
            agent_name="sip-human-agent",
            room=f"call-{phone_number.replace('+', '')}",
            metadata=json.dumps({"phone_number": phone_number}),
        )
    )

    print(f"✅ Dispatched call to {phone_number}")
    print(f"   Room: {dispatch.room}")
    print(f"   Agent: {dispatch.agent_name}")

    await lk.aclose()

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
