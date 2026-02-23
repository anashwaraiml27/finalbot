import os
from livekit import api
from dotenv import load_dotenv

# Load your keys from the .env file you already made
load_dotenv()

# Create the token
token = api.AccessToken(
    os.getenv("LIVEKIT_API_KEY"),
    os.getenv("LIVEKIT_API_SECRET")
).with_identity("human-user").with_name("Human").with_grants(
    api.VideoGrants(
        room_join=True,
        room="my-test-room"  # This is the room name
    )
)

print("\n--- COPY THIS TOKEN BELOW ---\n")
print(token.to_jwt())
print("\n-----------------------------\n")


