"""Shared origin allowlist for browser-facing endpoints."""

from __future__ import annotations

from fastapi import WebSocket

ALLOWED_ORIGINS = ["http://localhost:3100", "http://127.0.0.1:3100"]

WS_POLICY_VIOLATION = 1008


async def accept_if_origin_allowed(websocket: WebSocket) -> bool:
    """Accept the WebSocket unless a browser Origin header is not allowlisted.

    CORSMiddleware only guards HTTP scopes, so browser-initiated WebSocket
    handshakes must be checked here. Requests without an Origin header
    (non-browser clients) are accepted, matching the CORS behaviour.
    """
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in ALLOWED_ORIGINS:
        await websocket.close(code=WS_POLICY_VIOLATION)
        return False
    await websocket.accept()
    return True
