"""add owner_token to jobs

Revision ID: 020964ac3151
Revises: 02108765d628
Create Date: 2026-08-08 16:43:10.509407

Adds owner_token as NOT NULL against a table that may already have rows
(see docs/reviews/security-review.md finding 1) — a plain ADD COLUMN ...
NOT NULL fails on Postgres if the table isn't empty, since existing rows
would have no value to satisfy the constraint. Backfills existing rows with
a random UUID via a server-side default (gen_random_uuid(), requires the
pgcrypto extension — already available on Supabase Postgres by default),
then drops the server default so it doesn't silently mask the ORM ever
forgetting to supply one on new inserts (Job.owner_token's Python-side
default=uuid.uuid4 in app/db.py is the actual source of new values).

Existing jobs getting a random token they were never issued makes their
results newly *inaccessible* rather than newly exposed — the safe direction
for a security fix, not a regression.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '020964ac3151'
down_revision: Union[str, Sequence[str], None] = '02108765d628'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute('CREATE EXTENSION IF NOT EXISTS pgcrypto')
    op.add_column(
        'jobs',
        sa.Column('owner_token', sa.UUID(), nullable=False, server_default=sa.text('gen_random_uuid()')),
    )
    op.alter_column('jobs', 'owner_token', server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('jobs', 'owner_token')
