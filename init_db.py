"""Creates tables from the ORM models and seeds the default model config.
Run once against a fresh Supabase database: python init_db.py
"""

from app.config import Config
from app.db import Base, ModelConfig, SessionLocal, engine


def main() -> None:
    Base.metadata.create_all(engine)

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

    print("Schema created and default model config seeded.")


if __name__ == "__main__":
    main()
