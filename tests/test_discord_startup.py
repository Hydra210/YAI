from types import SimpleNamespace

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
