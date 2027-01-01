"""Request limits."""

from __future__ import annotations

import contextlib
import hashlib
import logging
import time

from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)
MAX_BODY = 5 * 1024 * 1024


class _TooLarge(Exception):
    pass


class BodyLimit:
    """Reject large bodies, whether or not the client declares their size."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        received, started = 0, False

        async def limited() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY:
                raise _TooLarge
            return message

        async def tracked(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, limited, tracked)
        except _TooLarge:
            if not started:
                await JSONResponse({"detail": "The request body is too large."}, 413)(scope, receive, send)


class RateLimit:
    """Fixed one-minute windows, shared by every API process.

    Each credential has a limit. Credentials not yet known to be valid also share a limit per address, so that
    changing the token on each request does not help. Valid ones are exempt from it: everyone who uses the dashboard
    arrives from one address, and a stranger guessing tokens there must not lock them out.
    """

    def __init__(self, app: ASGIApp, redis: Redis, per_minute: int) -> None:
        self.app, self.redis, self.per_minute = app, redis, per_minute

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        credential = _hash(dict(scope["headers"]).get(b"authorization", b"none"))
        address = _hash((scope["client"][0] if scope["client"] else "unknown").encode())
        if await self._exceeded(credential, address):
            wait = str(60 - int(time.time()) % 60)
            response = JSONResponse({"detail": "Too many requests."}, 429, {"Retry-After": wait})
            await response(scope, receive, send)
            return
        status = 500

        async def watched(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        await self.app(scope, receive, watched)
        if status < 400:
            with contextlib.suppress(RedisError, OSError):
                await self.redis.set(f"envproof:valid:{credential}", 1, ex=3600)

    async def _exceeded(self, credential: str, address: str) -> bool:
        window = int(time.time() // 60)
        try:
            valid = await self.redis.exists(f"envproof:valid:{credential}")
            limits = {credential: self.per_minute} | ({} if valid else {address: self.per_minute})
            async with self.redis.pipeline() as pipe:
                for who in limits:
                    key = f"envproof:rate:{who}:{window}"
                    pipe.incr(key)
                    pipe.expire(key, 120)
                counts = (await pipe.execute())[::2]
        except (RedisError, OSError):
            logger.warning("Rate limiting is off because Redis is unavailable")
            return False
        return any(count > limit for count, limit in zip(counts, limits.values(), strict=True))


def _hash(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()[:32]
