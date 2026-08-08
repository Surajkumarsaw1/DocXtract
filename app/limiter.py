"""Shared Limiter instance, bound to the Flask app via init_app() in
wsgi.py. Kept in its own module (rather than constructed in wsgi.py and
imported back into app/api.py) so route decorators in api.py can reference
it without a circular import.
"""

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
