import logging
from types import SimpleNamespace

import aiohttp
import pytest

import discord_startup


def make_error(status, headers=None, text=""):
    response = SimpleNamespace(status=status, headers=headers or {})
    return SimpleNamespace(status=status, response=response, text=text)


def test_429_uses_cloudflare_retry_after_without_early_retry():
    exc = make_error(
        429,
        {"Retry-After": "46506", "Content-Type": "text/html"},
        "<html>Cloudflare Error 1015</html>",
    )
    assert discord_startup.retry_delay(exc, 1) == 46506
    assert not discord_startup.is_permanent_auth_failure(exc)


def test_429_falls_back_to_exponential_backoff_when_header_missing():
    exc = make_error(429, {})
    assert discord_startup.retry_delay(exc, 1) == 30
    assert discord_startup.retry_delay(exc, 2) == 60
    assert discord_startup.retry_delay(exc, 20) == 900


def test_short_discord_json_retry_after_is_respected():
    exc = make_error(429, {}, '{"retry_after": 2.5}')
    assert discord_startup.retry_delay(exc, 1) == 2.5


@pytest.mark.parametrize("status", [401, 403])
def test_json_auth_rejection_is_not_treated_as_transient(status):
    exc = make_error(status, {"Content-Type": "application/json"}, '{"message":"invalid token"}')
    assert discord_startup.is_permanent_auth_failure(exc)


def test_cloudflare_html_403_is_treated_as_transient_edge_restriction():
    exc = make_error(403, {"Content-Type": "text/html"}, "<html>Cloudflare access denied</html>")
    assert not discord_startup.is_permanent_auth_failure(exc)



@pytest.mark.asyncio
async def test_gateway_presence_is_attempted_once_during_edge_cooldown(monkeypatch):
    class Diagnostics:
        attempts = 0
        failures = 0
        stopped = False

        def record_startup_attempt(self):
            self.attempts += 1

        def record_startup_failure(self, *args, **kwargs):
            self.failures += 1

        def record_startup_stopped(self):
            self.stopped = True

        def discord_request_cooldown(self):
            return 12.0

    class Client:
        calls = 0

        async def start(self, token):
            self.calls += 1
            if self.calls == 1:
                raise aiohttp.ClientConnectionError("simulated REST connection failure")

    presence_calls = []

    async def fake_hold_online(token, duration, logger, diagnostics):
        presence_calls.append((token, duration, diagnostics))

    async def no_sleep(_duration):
        return None

    monkeypatch.setattr(discord_startup.gateway_presence, "hold_online", fake_hold_online)
    monkeypatch.setattr(discord_startup.asyncio, "sleep", no_sleep)

    client = Client()
    diagnostics = Diagnostics()
    await discord_startup.run(client, "test-token", diagnostics, logging.getLogger("test"))

    assert presence_calls == [("test-token", 12.0, diagnostics)]
    assert client.calls == 2
    assert diagnostics.stopped



def test_gateway_presence_mirrors_automatic_maintenance_dnd():
    class Diagnostics:
        def service_outage(self):
            return {"down": False, "reason": None}

        def discord_request_cooldown(self):
            return 120.0

    payload = discord_startup.gateway_presence.presence_payload(Diagnostics())
    assert payload == {
        "status": "dnd",
        "since": None,
        "activities": [{"name": "Under maintenance", "type": 0}],
        "afk": False,
    }


def test_gateway_presence_uses_dnd_for_reply_service_outage_without_edge_cooldown():
    class Diagnostics:
        def service_outage(self):
            return {"down": True, "reason": "reply provider unavailable"}

        def discord_request_cooldown(self):
            return 0.0

    payload = discord_startup.gateway_presence.presence_payload(Diagnostics())
    assert payload["status"] == "dnd"
    assert payload["activities"] == [{"name": "Under maintenance", "type": 0}]


@pytest.mark.asyncio
async def test_failed_login_closes_http_session_before_retry(monkeypatch):
    class Diagnostics:
        def record_startup_attempt(self):
            pass

        def record_startup_failure(self, *args, **kwargs):
            pass

        def record_startup_stopped(self):
            self.stopped = True

        def discord_request_cooldown(self):
            return 0.0

    class Http:
        closes = 0

        async def close(self):
            self.closes += 1

    class Client:
        def __init__(self):
            self.calls = 0
            self.http = Http()

        async def start(self, token):
            self.calls += 1
            if self.calls == 1:
                raise aiohttp.ClientConnectionError("simulated login failure")

    async def no_sleep(_duration):
        return None

    monkeypatch.setattr(discord_startup.asyncio, "sleep", no_sleep)
    client = Client()
    diagnostics = Diagnostics()
    await discord_startup.run(client, "test-token", diagnostics, logging.getLogger("test"))
    assert client.calls == 2
    assert client.http.closes == 1
    assert diagnostics.stopped
