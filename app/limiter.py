"""Shared Limiter instance, bound to the Flask app via init_app() in
wsgi.py. Kept in its own module (rather than constructed in wsgi.py and
imported back into app/api.py) so route decorators in api.py can reference
it without a circular import.
"""

from flask import request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address


def _client_ip() -> str:
    """Rate-limit bucket key = the real client IP.

    Behind Cloudflare -> Render, request.remote_addr (what get_remote_address
    returns) is a proxy address, so keying on it lumps every client into one
    global bucket — one noisy client then exhausts the shared quota for
    everyone, and the per-client protection isolates no one. Cloudflare sets
    CF-Connecting-IP to the true client IP and overwrites any client-supplied
    value, so a client cannot spoof it through Cloudflare. Fall back to the peer
    address for local/dev or any non-Cloudflare path (ProxyFix in wsgi.py
    corrects remote_addr from X-Forwarded-For there).
    """
    return request.headers.get("CF-Connecting-IP") or get_remote_address()


limiter = Limiter(key_func=_client_ip)
