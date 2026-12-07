"""Store ``GenerationRecord.output_rule`` (agentic runs) on saved generations.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-07
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable without a default: generations saved before this revision reload with ``output_rule = None``.
    with op.batch_alter_table('generations') as batch_op:
        batch_op.add_column(sa.Column('output_rule', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('generations') as batch_op:
        batch_op.drop_column('output_rule')
