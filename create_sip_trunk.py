"""
Create a SIP Outbound Trunk on LiveKit Cloud using Vobiz credentials.
Usage: python create_sip_trunk.py
"""
import os
import asyncio
from dotenv import load_dotenv
from livekit import api
from livekit.protocol.sip import (
    CreateSIPOutboundTrunkRequest,
    SIPOutboundTrunkInfo,
)

load_dotenv()

async def main():
    lk = api.LiveKitAPI(
        url=os.getenv("LIVEKIT_URL"),
        api_key=os.getenv("LIVEKIT_API_KEY"),
        api_secret=os.getenv("LIVEKIT_API_SECRET"),
    )

    outbound_number = os.getenv("VOBIZ_OUTBOUND_NUMBER")  # +918071387318

    trunk = await lk.sip.create_sip_outbound_trunk(
        CreateSIPOutboundTrunkRequest(
            trunk=SIPOutboundTrunkInfo(
                name="Vobiz Outbound Trunk",
                address=os.getenv("VOBIZ_SIP_DOMAIN"),        # 7259681d.sip.vobiz.ai
                numbers=[outbound_number],                     # Required: caller ID
                auth_username=os.getenv("VOBIZ_USERNAME"),     # anashwar
                auth_password=os.getenv("VOBIZ_PASSWORD"),     # Anashwar@123
            )
        )
    )

    print(f"✅ SIP Outbound Trunk created!")
    print(f"   Trunk ID: {trunk.sip_trunk_id}")
    print(f"   Name:     {trunk.name}")
    print(f"   Address:  {trunk.address}")
    print(f"   Number:   {outbound_number}")
    print(f"\n👉 Update bot.py line 16 with:")
    print(f'   SIP_OUTBOUND_TRUNK_ID = "{trunk.sip_trunk_id}"')

    await lk.aclose()

if __name__ == "__main__":
    asyncio.run(main())
