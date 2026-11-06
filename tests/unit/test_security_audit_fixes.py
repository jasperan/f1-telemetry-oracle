"""Regression tests for the 2026-11 security audit fixes."""

from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from api.models.schemas import StrategySimRequest
from api.routers import chat as chat_router
from api.routers import compare as compare_router
from api.routers.ws import WebSocketManager
from api.routers.ws import router as ws_router
from collectors.f1_udp.listener import F1UDPListener
from tests.fixtures.f1_24_packets import make_session_packet

EVIL = {"origin": "http://evil.example"}
GOOD = {"origin": "http://localhost:3100"}


@pytest.fixture()
def client() -> TestClient:
    WebSocketManager.reset()
    app = FastAPI()
    app.include_router(ws_router)
    app.include_router(chat_router.router)
    app.state.agent = None
    return TestClient(app)


@pytest.mark.parametrize("path", ["/ws/live", "/ws/chat"])
def test_ws_rejects_foreign_origin(client, path):
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(path, headers=EVIL):
        pass


def test_ws_accepts_allowlisted_origin(client):
    with client.websocket_connect("/ws/live", headers=GOOD) as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_ws_chat_does_not_relay_exception_text(client, monkeypatch):
    async def boom(*_a, **_k):
        raise RuntimeError("ORA-01017 secret-dsn")

    monkeypatch.setattr(chat_router, "_classic_ws_stream", boom)
    with client.websocket_connect("/ws/chat", headers=GOOD) as ws:
        ws.send_json({"message": "hi"})
        msg = ws.receive_json()
    assert msg["type"] == "error"
    assert "ORA-01017" not in msg["message"]


def test_strategy_compounds_bounded():
    StrategySimRequest(compounds=["SOFT", "MEDIUM", "HARD"])
    with pytest.raises(ValidationError):
        StrategySimRequest(compounds=[f"C{i}" for i in range(7)])


def test_compare_laps_id_count_bounded():
    app = FastAPI()
    app.include_router(compare_router.router)
    app.state.pool = object()
    ids = ",".join(f"lap{i}" for i in range(compare_router.MAX_COMPARE_LAPS + 1))
    resp = TestClient(app).get(f"/compare/laps?ids={ids}")
    assert resp.status_code == 400


async def _send(raw: bytes, port: int) -> None:
    loop = asyncio.get_event_loop()
    transport, _ = await loop.create_datagram_endpoint(asyncio.DatagramProtocol, remote_addr=("127.0.0.1", port))
    transport.sendto(raw)
    transport.close()


@pytest.mark.asyncio
async def test_udp_allowlist_drops_other_sources():
    seen: list = []
    listener = F1UDPListener(
        host="127.0.0.1", port=0, on_packet=lambda h, d: seen.append(d), allowed_sources=frozenset({"10.9.9.9"})
    )
    _t, port = await listener.start()
    try:
        await _send(make_session_packet(), port)
        await asyncio.sleep(0.2)
        assert seen == []
    finally:
        listener.stop()


@pytest.mark.asyncio
async def test_udp_pending_tasks_capped(monkeypatch):
    from collectors.f1_udp import listener as lmod

    monkeypatch.setattr(lmod._F1Protocol, "MAX_PENDING", 0)
    seen: list = []
    listener = F1UDPListener(host="127.0.0.1", port=0, on_packet=lambda h, d: seen.append(d))
    _t, port = await listener.start()
    try:
        await _send(make_session_packet(), port)
        await asyncio.sleep(0.2)
        assert seen == []
    finally:
        listener.stop()
