import ipaddress

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request


def client_ip(request: Request) -> str:
    """Rate-limit key: the real client IP.

    In production every request reaches the API through Caddy, so the socket
    peer is always the same Docker address and per-IP limits became global
    (one client could lock everyone out of login/refresh/register).
    Caddy is published on 127.0.0.1 only and reached through the Cloudflare
    tunnel, which overwrites Cf-Connecting-Ip, so clients cannot spoof it.
    """
    cf_ip = request.headers.get("cf-connecting-ip", "").strip()
    if cf_ip:
        try:
            return str(ipaddress.ip_address(cf_ip))
        except ValueError:
            pass
    return get_remote_address(request)


# Shared rate-limiter instance — keyed by client IP
limiter = Limiter(key_func=client_ip)
