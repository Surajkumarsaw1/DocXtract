"""Seeds the default model config. Run once against a fresh database, after
running migrations: alembic upgrade head && python init_db.py

Schema creation is owned by Alembic (see alembic/versions/), not this
script — it used to call Base.metadata.create_all(), but create_all only
creates missing tables and never alters existing ones, which is exactly
what broke when the owner_token column needed adding to a deployed jobs
table (see docs/reviews/security-review.md finding 1). Alembic's migrations
handle both fresh and existing databases correctly; this script now only
seeds data that create_all/migrations can't express.
"""

from app.config import Config
from app.db import ModelConfig, SessionLocal


def main() -> None:
    with SessionLocal() as session:
        existing = session.query(ModelConfig).filter_by(name=Config.DEFAULT_GEMINI_MODEL).first()
        if not existing:
            session.add(
                ModelConfig(
                    name=Config.DEFAULT_GEMINI_MODEL,
                    provider="gemini",
                    is_active=True,
                    is_default=True,
                    notes="seeded by init_db.py",
                )
            )
            session.commit()

    print("Default model config seeded.")


if __name__ == "__main__":
    main()
