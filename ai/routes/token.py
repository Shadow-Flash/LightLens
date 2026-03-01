import asyncio
from uuid import uuid4

from fastapi import APIRouter
from getstream import Stream
from pydantic import BaseModel

import config

router = APIRouter()


class TokenResponse(BaseModel):
    api_key: str
    token: str
    user_id: str
    call_id: str


@router.post("/api/token")
async def generate_token() -> TokenResponse:
    client = Stream(api_key=config.STREAM_API_KEY, api_secret=config.STREAM_API_SECRET)
    user_id = f"user-{uuid4().hex[:8]}"
    call_id = f"lightlens-{uuid4().hex[:8]}"

    await asyncio.to_thread(client.create_user, name=config.USER_NAME, id=user_id)
    await asyncio.to_thread(client.create_user, name=config.AGENT_NAME, id="agent")
    token = client.create_token(user_id, expiration=3600)

    # Pre-create the call server-side so both frontend and backend can join it
    call = client.video.call("default", call_id)
    await asyncio.to_thread(
        call.get_or_create,
        data={
            "created_by_id": user_id,
            "members": [{"user_id": user_id}, {"user_id": "agent"}],
        },
    )

    # Pre-create a chat channel for the call
    channel = client.chat.channel("messaging", call_id)
    await asyncio.to_thread(
        channel.get_or_create,
        data={"created_by_id": user_id, "members": [user_id, "agent"]},
    )

    return TokenResponse(
        api_key=config.STREAM_API_KEY,
        token=token,
        user_id=user_id,
        call_id=call_id,
    )
