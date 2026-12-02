"""
Rate-limit keying (per real client IP behind Caddy/Cloudflare) and the
progression-report input cap.
"""
from starlette.requests import Request

from app.limiter import client_ip, limiter
from tests.conftest import register_and_login


def _request(headers: dict, peer: str = "172.19.0.5") -> Request:
    return Request({
        "type": "http",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (peer, 40000),
    })


def test_client_ip_prefers_cloudflare_header():
    assert client_ip(_request({"Cf-Connecting-Ip": "203.0.113.7"})) == "203.0.113.7"
    assert client_ip(_request({"Cf-Connecting-Ip": " 2001:db8::1 "})) == "2001:db8::1"


def test_client_ip_falls_back_to_peer_address():
    assert client_ip(_request({})) == "172.19.0.5"
    assert client_ip(_request({"Cf-Connecting-Ip": "not-an-ip"})) == "172.19.0.5"


def test_login_limit_is_per_client_not_global(client):
    """Behind Caddy every request has the same peer address: one client hitting
    the login limit must not lock out the others."""
    limiter.reset()
    limiter.enabled = True
    try:
        body = {"email": "nobody@example.com", "password": "wrong"}
        attacker = {"Cf-Connecting-Ip": "203.0.113.10"}
        for _ in range(5):
            assert client.post("/api/auth/login", json=body, headers=attacker).status_code == 401
        assert client.post("/api/auth/login", json=body, headers=attacker).status_code == 429

        other = {"Cf-Connecting-Ip": "198.51.100.20"}
        assert client.post("/api/auth/login", json=body, headers=other).status_code == 401
    finally:
        limiter.enabled = False
        limiter.reset()


def test_progression_report_rejects_oversized_user_context(client):
    headers = register_and_login(client)
    too_long = client.post(
        "/api/progression/report/999999",
        json={"user_context": "x" * 501},
        headers=headers,
    )
    assert too_long.status_code == 422

    # At the limit the body is accepted (then 404: the routine does not exist).
    at_limit = client.post(
        "/api/progression/report/999999",
        json={"user_context": "x" * 500},
        headers=headers,
    )
    assert at_limit.status_code == 404
