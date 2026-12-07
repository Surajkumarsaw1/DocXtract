import os

from flask import Flask

from app.api import api
from app.config import Config
from app.limiter import limiter
from app.logging_config import configure_logging

configure_logging()

app = Flask(__name__, template_folder="app/templates", static_folder="app/static")
app.register_blueprint(api)

# Per-IP request budget on the extraction endpoints — a shared Gemini relay
# key means one scripted client can otherwise exhaust the whole service's quota
# (see docs/reviews/security-review.md finding 4).
app.config["RATELIMIT_STORAGE_URI"] = Config.REDIS_URL
limiter.init_app(app)


@app.after_request
def _add_security_headers(response):
    # No session/auth exists yet, so clickjacking isn't exploitable today —
    # set this now anyway (docs/reviews/writeup-category-crosscheck.md) so it's already in
    # place the moment session auth is added, rather than relying on someone
    # to remember it later.
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return response


if __name__ == "__main__":
    # FLASK_DEBUG must be explicitly opted into for local development —
    # Werkzeug's interactive debugger allows arbitrary code execution once
    # triggered by an unhandled exception, so it must never be on by default
    # (docs/reviews/writeup-category-crosscheck.md: information disclosure action item 1).
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5000)
