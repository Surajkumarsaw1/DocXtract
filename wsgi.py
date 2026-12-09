import os

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from app.api import api
from app.config import Config
from app.limiter import limiter
from app.logging_config import configure_logging

configure_logging()

app = Flask(__name__, template_folder="app/templates", static_folder="app/static")

# One trusted proxy hop for X-Forwarded-For/-Proto so request.remote_addr and
# the scheme reflect the client, not the Render edge. x_host/x_port stay 0 so a
# client-supplied X-Forwarded-Host is NOT trusted (the app builds only relative
# URLs; trusting it would add a host-header injection surface). The limiter keys
# on CF-Connecting-IP (see app/limiter.py), which is set by Cloudflare and takes
# precedence over this; ProxyFix covers remote_addr for logging and any non-CF path.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0, x_port=0)

app.register_blueprint(api)

# Per-client request budget on the extraction endpoints — a shared Gemini relay
# key means one scripted client can otherwise exhaust the whole service's quota
# (see docs/reviews/security-review.md finding 4).
app.config["RATELIMIT_STORAGE_URI"] = Config.REDIS_URL
# Emit X-RateLimit-* and Retry-After on responses so clients can back off on
# schedule instead of blind-retrying into more 429s.
app.config["RATELIMIT_HEADERS_ENABLED"] = True
limiter.init_app(app)

# Reject oversized request bodies at the WSGI layer (Flask returns 413) before
# the view reads them into memory. Sized for the worst legitimate case — a bulk
# upload of MAX_BULK_FILES files at MAX_UPLOAD_MB each — plus 1MB of slack for
# multipart boundaries and the other form fields. Without this, _upload_and_validate
# buffers the whole body via file.read() before its per-file size check runs.
app.config["MAX_CONTENT_LENGTH"] = (
    Config.MAX_UPLOAD_MB * Config.MAX_BULK_FILES + 1
) * 1024 * 1024


# Content-Security-Policy matching the app's actual resource usage: scripts and
# styles are served from same-origin static files, the only third-party resource
# is the Cloudflare Web Analytics beacon, and thumbnails are rendered from blob:
# object URLs / data: URIs. 'unsafe-inline' is allowed for styles only (not
# scripts) to cover template style attributes. If a new external resource is
# added, this must be widened or the browser will block it — smoke-test the page
# after changing it.
_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' https://static.cloudflareinsights.com",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "connect-src 'self'",
        "font-src 'self'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


@app.after_request
def _add_security_headers(response):
    # No session/auth exists yet, so clickjacking isn't exploitable today —
    # set this now anyway (docs/reviews/writeup-category-crosscheck.md) so it's already in
    # place the moment session auth is added, rather than relying on someone
    # to remember it later.
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = _CSP
    # Stop MIME sniffing (defends the CSV/JSON download paths from being
    # reinterpreted as HTML), keep owner_token capability tokens out of Referer
    # (they ride in CSV-download URLs), force HTTPS on the all-TLS deployment,
    # and drop access to device/browser features the app never uses.
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


if __name__ == "__main__":
    # FLASK_DEBUG must be explicitly opted into for local development —
    # Werkzeug's interactive debugger allows arbitrary code execution once
    # triggered by an unhandled exception, so it must never be on by default
    # (docs/reviews/writeup-category-crosscheck.md: information disclosure action item 1).
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5000)
