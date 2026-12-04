import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pilot_control


import pytest


@pytest.fixture(autouse=True)
def reset_pilot_state():
    pilot_control.ACTIVE = None
    pilot_control.SESSIONS.clear()
    pilot_control.NOTIFICATIONS.clear()
    pilot_control.INDICATORS.update({"thinking": True, "searching_web": True})
    pilot_control.ACTIVE_INDICATORS.clear()
    pilot_control.TYPING_USERS.clear()
    yield
    pilot_control.ACTIVE = None
    pilot_control.SESSIONS.clear()
    pilot_control.NOTIFICATIONS.clear()
    pilot_control.INDICATORS.update({"thinking": True, "searching_web": True})
    pilot_control.ACTIVE_INDICATORS.clear()
    pilot_control.TYPING_USERS.clear()


def test_dm_request_requires_a_positive_request_from_the_sender():
    assert pilot_control.is_explicit_dm_request("yuki can you DM me?")
    assert pilot_control.is_explicit_dm_request("message me privately")
    assert pilot_control.is_explicit_dm_request("hit me up in DMs")
    assert not pilot_control.is_explicit_dm_request("don't DM me")
    assert not pilot_control.is_explicit_dm_request("do not message me")
    assert not pilot_control.is_explicit_dm_request("please say hi to them")
    assert not pilot_control.is_explicit_dm_request("")


def test_lease_expires_and_clears_active_state(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(pilot_control.time, "monotonic", lambda: now[0])
    pilot_control.ACTIVE = {"session": "owner-session", "until": 105.0}
    assert pilot_control.is_active()
    now[0] = 106.0
    assert not pilot_control.is_active()
    assert pilot_control.ACTIVE is None


def test_notifications_only_capture_human_messages_during_pilot(monkeypatch):
    monkeypatch.setattr(pilot_control.time, "monotonic", lambda: 100.0)
    pilot_control.ACTIVE = {"session": "owner-session", "until": 200.0}
    author = SimpleNamespace(
        bot=False,
        id=123,
        display_name="Tester",
        display_avatar=SimpleNamespace(url="https://cdn.discordapp.com/avatar.png"),
    )
    channel = SimpleNamespace(id=456, name="general")
    guild = SimpleNamespace(id=789, name="Test server")
    message = SimpleNamespace(
        id=987, author=author, channel=channel, guild=guild,
        content="hey Yuki", created_at=datetime.now(timezone.utc),
    )
    pilot_control.notify(message)
    assert len(pilot_control.NOTIFICATIONS) == 1
    item = pilot_control.NOTIFICATIONS[0]
    assert item["channel_id"] == "456"
    assert item["author"]["name"] == "Tester"
    assert item["content"] == "hey Yuki"

    author.bot = True
    pilot_control.notify(message)
    assert len(pilot_control.NOTIFICATIONS) == 1


def test_indicator_toggles_and_typing_cache(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(pilot_control.time, "monotonic", lambda: now[0])
    user = SimpleNamespace(
        id=42, bot=False, display_name="Tester",
        display_avatar=SimpleNamespace(url="https://cdn.discordapp.com/avatar.png"),
    )
    channel = SimpleNamespace(id=77)
    pilot_control.record_typing(channel, user)
    assert pilot_control.typing_in_channel("77")[0]["name"] == "Tester"
    now[0] = 110.0
    assert pilot_control.typing_in_channel("77") == []
    assert pilot_control.indicator_enabled("thinking") is True

    class FakeStatus:
        id = 1234
        deleted = False
        async def delete(self):
            self.deleted = True

    async def disable_indicator():
        status = FakeStatus()
        pilot_control.register_indicator(status, "thinking")
        await pilot_control.set_indicator("thinking", False)
        assert status.deleted is True
        assert str(status.id) not in pilot_control.ACTIVE_INDICATORS

    asyncio.run(disable_indicator())
    assert pilot_control.indicator_enabled("thinking") is False


def test_pilot_login_start_status_and_stop_use_the_shared_password(monkeypatch):
    async def exercise():
        monkeypatch.setenv("KEYS_PAGE_TOKEN", "test-pilot-password")
        pilot_control.ACTIVE = None
        pilot_control.SESSIONS.clear()
        pilot_control.NOTIFICATIONS.clear()
        fake_client = SimpleNamespace(
            guilds=[],
            is_ready=lambda: True,
        )
        app = web.Application()
        pilot_control.setup_pilot(app, SimpleNamespace(client=fake_client))
        client = TestClient(TestServer(app))
        await client.start_server()
        origin = str(client.make_url("/").origin())
        try:
            denied = await client.post(
                "/pilot/api/login",
                json={"password": "wrong"},
                headers={"Origin": origin},
            )
            assert denied.status == 401

            login = await client.post(
                "/pilot/api/login",
                json={"password": "test-pilot-password"},
                headers={"Origin": origin},
            )
            assert login.status == 200
            csrf = (await login.json())["csrf"]
            headers = {"Origin": origin, "X-Pilot-CSRF": csrf}

            started = await client.post("/pilot/api/start", json={}, headers=headers)
            assert started.status == 200
            status = await client.get("/pilot/api/status")
            status_data = await status.json()
            assert status_data["active"] is True
            assert status_data["owned"] is True

            stopped = await client.post("/pilot/api/stop", json={}, headers=headers)
            assert stopped.status == 200
            status = await client.get("/pilot/api/status")
            assert (await status.json())["active"] is False
        finally:
            await client.close()
            pilot_control.ACTIVE = None
            pilot_control.SESSIONS.clear()
            pilot_control.NOTIFICATIONS.clear()

    asyncio.run(exercise())
