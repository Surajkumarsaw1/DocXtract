import json

import redis

from app.config import Config
from app.db import ModelConfig, SessionLocal

_redis = redis.from_url(Config.REDIS_URL)
_CACHE_KEY = "model_config:default"
_CACHE_TTL_SECONDS = 60


class InvalidModelError(Exception):
    pass


def _is_active_model(name: str) -> bool:
    with SessionLocal() as session:
        return (
            session.query(ModelConfig)
            .filter_by(name=name, is_active=True)
            .first()
            is not None
        )


def resolve_model(request_override: str | None) -> str:
    if request_override:
        if not _is_active_model(request_override):
            raise InvalidModelError(f"unknown or inactive model_name: {request_override}")
        return request_override

    cached = _redis.get(_CACHE_KEY)
    if cached:
        return json.loads(cached)["name"]

    with SessionLocal() as session:
        default = (
            session.query(ModelConfig)
            .filter_by(is_active=True, is_default=True)
            .first()
        )
        if default:
            _redis.setex(_CACHE_KEY, _CACHE_TTL_SECONDS, json.dumps({"name": default.name}))
            return default.name

    return Config.DEFAULT_GEMINI_MODEL
