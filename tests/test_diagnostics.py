from types import SimpleNamespace

import diagnostics


def test_discord_html_429_records_cloudflare_metadata_without_body():
    diagnostics._events.clear()
    diagnostics._http_window.clear()
    diagnostics._status_counts.clear()
    response = SimpleNamespace(
        status=429,
        headers={
            "X-RateLimit-Scope": "global",
            "Retry-After": "30",
            "X-RateLimit-Global": "true",
            "CF-Ray": "abc123-IAD",
            "CF-Mitigated": "challenge",
            "Content-Type": "text/html",
            "Server": "cloudflare",
        },
    )
    exc = SimpleNamespace(response=response, text="<!doctype html><html>private challenge page</html>")
    route = SimpleNamespace(path="/api/v10/channels/123456789012345678/messages?token=never-log")
    diagnostics.record_discord_error(route, exc, 12.5)
    event = diagnostics.snapshot()["recent_events"][-1]
    assert event["status"] == 429
    assert event["scope"] == "global"
    assert event["retry_after"] == "30"
    assert event["cf_ray"] == "abc123-IAD"
    assert event["cf_mitigated"] == "challenge"
    assert event["body_kind"] == "html"
    assert "private challenge page" not in str(event)
    assert "never-log" not in str(event)
    assert diagnostics.snapshot()["discord_http"]["invalid_request_candidate_total_last_10m"] == 1


def test_shared_scope_429_is_not_counted_as_invalid_request_candidate():
    diagnostics._events.clear()
    diagnostics._http_window.clear()
    response = SimpleNamespace(status=429, headers={"X-RateLimit-Scope": "shared"})
    exc = SimpleNamespace(response=response, text='{"message":"limited"}')
    diagnostics.record_discord_error(SimpleNamespace(path="/channels/{channel_id}"), exc, 1)
    snap = diagnostics.snapshot()
    assert snap["discord_http"]["invalid_request_candidate_total_last_10m"] == 0
    assert snap["discord_http"]["scope_counts_last_10m"] == {}


def test_snapshot_reports_task_gateway_and_upstream_categories():
    diagnostics._gateway.update({"disconnects": 0, "resumes": 0, "ready": 0, "last_event": None})
    diagnostics.record_gateway("disconnects")
    diagnostics.record_external("discord-oauth", 429, "/oauth2/token",
                                headers={"CF-Ray": "xyz"}, body_kind="html")
    snap = diagnostics.snapshot()
    assert snap["gateway"]["disconnects"] == 1
    assert snap["upstream_errors"]["discord-oauth:429"] >= 1


def test_critical_reply_failures_trip_outage_and_success_resets_streak():
    diagnostics._outage.update({
        "down": False,
        "consecutive_reply_failures": 0,
        "reason": None,
        "changed_at": None,
    })
    assert not diagnostics.record_reply_failure("temporary provider error", threshold=3)
    assert not diagnostics.record_reply_failure("temporary provider error", threshold=3)
    assert diagnostics.record_reply_failure("provider unavailable", threshold=3)
    assert diagnostics.service_outage()["down"] is True
    assert diagnostics.service_outage()["reason"] == "provider unavailable"
    diagnostics.set_service_outage(False)
    diagnostics.record_reply_success()
    assert diagnostics.service_outage()["down"] is False
    assert diagnostics.service_outage()["consecutive_reply_failures"] == 0
