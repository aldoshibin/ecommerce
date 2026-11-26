"""phase2 admin indexes

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-19 08:56:15.209691

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Indexes for the admin list screens (audit filters, customer/staff sorting)."""
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_users_created_at", "users", ["created_at"])
    op.create_index("ix_users_role_active", "users", ["role_id", "is_active"])


def downgrade() -> None:
    op.drop_index("ix_users_role_active", table_name="users")
    op.drop_index("ix_users_created_at", table_name="users")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
