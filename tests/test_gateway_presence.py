import asyncio
import json
import logging
from types import SimpleNamespace

import aiohttp
import pytest

import gateway_presence


def test_ready_dispatch_stores_resume_state_and_sequence():
    state = gateway_presence._GatewaySession()
    gateway_presence._record_dispatch(
        {
            "op": 0,
            "s": 17,
            "t": "READY",
            "d": {
                "session_id": "session-123",
                "resume_gateway_url": "wss://gateway.example.test",
            },
        },
        state,
        logging.getLogger("test"),
    )

    assert state.can_resume
    assert state.session_id == "session-123"
    assert state.resume_url == "wss://gateway.example.test"
    assert state.sequence == 17


def test_dispatch_sequence_is_updated_for_every_event():
    state = gateway_presence._GatewaySession(
        session_id="session-123",
        resume_url="wss://gateway.example.test",
        sequence=17,
    )
    gateway_presence._record_dispatch(
        {"op": 0, "s": 23, "t": "GUILD_CREATE", "d": {}},
        state,
        logging.getLogger("test"),
    )
    assert state.sequence == 23


def test_resume_payload_uses_latest_sequence_and_session():
    state = gateway_presence._GatewaySession(
        session_id="session-123",
        resume_url="wss://gateway.example.test",
        sequence=23,
    )
    assert gateway_presence._resume_payload("bot-token", state) == {
        "op": 6,
        "d": {
            "token": "bot-token",
            "session_id": "session-123",
            "seq": 23,
        },
    }


def test_resume_url_adds_gateway_parameters_without_duplicates():
    state = gateway_presence._GatewaySession(
        session_id="session-123",
        resume_url="wss://gateway.example.test/?v=10&encoding=json",
        sequence=1,
    )
    assert state.websocket_url() == "wss://gateway.example.test/?v=10&encoding=json"


class FakeWebSocket:
    def __init__(self, packets):
        self.packets = packets
        self.sent = []

    def __aiter__(self):
        async def messages():
            for packet in self.packets:
                yield SimpleNamespace(
                    type=aiohttp.WSMsgType.TEXT,
                    data=json.dumps(packet),
                )
        return messages()

    async def send_json(self, payload):
        self.sent.append(payload)


@pytest.mark.asyncio
async def test_gateway_reconnect_opcode_keeps_session_resumable():
    ws = FakeWebSocket([{"op": 7, "d": None}])
    state = gateway_presence._GatewaySession(
        session_id="session-123",
        resume_url="wss://gateway.example.test",
        sequence=23,
    )
    ack = asyncio.Event()
    ack.set()

    with pytest.raises(gateway_presence._GatewayEnded) as caught:
        await gateway_presence._read_gateway(
            ws, ack, logging.getLogger("test"), state
        )

    assert caught.value.resumable
    assert not caught.value.reset_session


@pytest.mark.asyncio
async def test_non_resumable_invalid_session_requests_one_fresh_identify():
    ws = FakeWebSocket([{"op": 9, "d": False}])
    state = gateway_presence._GatewaySession(
        session_id="session-123",
        resume_url="wss://gateway.example.test",
        sequence=23,
    )
    ack = asyncio.Event()
    ack.set()

    with pytest.raises(gateway_presence._GatewayEnded) as caught:
        await gateway_presence._read_gateway(
            ws, ack, logging.getLogger("test"), state
        )

    assert not caught.value.resumable
    assert caught.value.reset_session
