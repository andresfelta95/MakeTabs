"""delete a user's stored chiptune requests with the user

The 16-bit feature moved to its own app and MakeTabs no longer has models for
chiptune_generations and user_chiptune_requests. Both tables stay, with their
rows. user_chiptune_requests.user_id gets ON DELETE CASCADE so that deleting
an account still works without the app knowing about the table.

Revision ID: a9d4c7e1b305
Revises: f8c2a1d4b6e9
Create Date: 2026-12-21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a9d4c7e1b305"
down_revision: Union[str, None] = "f8c2a1d4b6e9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "user_chiptune_requests"


def _recreate_user_fk(ondelete: str | None) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return  # local development: SQLite doesn't enforce foreign keys here
    # The constraint was created without a name, so look up what the database called it.
    names = [
        fk["name"] for fk in sa.inspect(bind).get_foreign_keys(TABLE) if fk["constrained_columns"] == ["user_id"]
    ]
    for name in names:
        op.drop_constraint(name, TABLE, type_="foreignkey")
    op.create_foreign_key(names[0] if names else None, TABLE, "users", ["user_id"], ["id"], ondelete=ondelete)


def upgrade() -> None:
    _recreate_user_fk("CASCADE")


def downgrade() -> None:
    _recreate_user_fk(None)
