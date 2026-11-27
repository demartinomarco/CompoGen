"""Initial gateway schema (PLAN M5.1): users, sessions, datasets, dataset items, diagrams,
generations, evaluations and feedback.

Revision ID: 0001
Revises:
Create Date: 2026-11-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

# Timezone-aware timestamps (TIMESTAMPTZ on PostgreSQL) and JSONB on PostgreSQL / JSON elsewhere.
DT = sa.DateTime(timezone=True)
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table('datasets',
    sa.Column('name', sa.String(length=64), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('name', name=op.f('pk_datasets'))
    )
    op.create_table('users',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('username', sa.String(length=64), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('is_admin', sa.Boolean(), nullable=False),
    sa.Column('is_authorized', sa.Boolean(), nullable=False),
    sa.Column('created_at', DT, nullable=False),
    sa.Column('last_login', DT, nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('username', name=op.f('uq_users_username'))
    )
    op.create_table('dataset_items',
    sa.Column('id', sa.String(length=128), nullable=False),
    sa.Column('dataset', sa.String(length=64), nullable=False),
    sa.Column('name', sa.String(length=128), nullable=False),
    sa.Column('specification', sa.Text(), nullable=False),
    sa.Column('metadata', JSON, nullable=False),
    sa.ForeignKeyConstraint(['dataset'], ['datasets.name'], name=op.f('fk_dataset_items_dataset_datasets'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dataset_items'))
    )
    with op.batch_alter_table('dataset_items', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_dataset_items_dataset'), ['dataset'], unique=False)

    op.create_table('generations',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('record_id', sa.String(length=128), nullable=True),
    sa.Column('specification', sa.Text(), nullable=False),
    sa.Column('source_item_id', sa.String(length=128), nullable=True),
    sa.Column('model_host', sa.String(length=32), nullable=False),
    sa.Column('model_id', sa.String(length=200), nullable=False),
    sa.Column('model_snapshot', JSON, nullable=True),
    sa.Column('resolved_config', JSON, nullable=False),
    sa.Column('adjustments', JSON, nullable=False),
    sa.Column('rendered_prompt', JSON, nullable=True),
    sa.Column('examples', JSON, nullable=False),
    sa.Column('excluded_item_ids', JSON, nullable=False),
    sa.Column('trace', JSON, nullable=False),
    sa.Column('diagram', sa.Text(), nullable=True),
    sa.Column('raw_output', sa.Text(), nullable=True),
    sa.Column('best_effort', sa.Boolean(), nullable=False),
    sa.Column('stop_reason', sa.String(length=64), nullable=True),
    sa.Column('generation_info', JSON, nullable=True),
    sa.Column('timings', JSON, nullable=False),
    sa.Column('token_usage', JSON, nullable=False),
    sa.Column('code_version', sa.String(length=64), nullable=True),
    sa.Column('template_hashes', JSON, nullable=False),
    sa.Column('index_version', sa.String(length=128), nullable=True),
    sa.Column('generated_at', DT, nullable=True),
    sa.Column('created_at', DT, nullable=False),
    sa.Column('updated_at', DT, nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_generations_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_generations'))
    )
    with op.batch_alter_table('generations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_generations_source_item_id'), ['source_item_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_generations_user_id'), ['user_id'], unique=False)
        batch_op.create_index('ix_generations_user_id_created_at', ['user_id', 'created_at'], unique=False)

    op.create_table('sessions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('created_at', DT, nullable=False),
    sa.Column('last_seen_at', DT, nullable=False),
    sa.Column('expires_at', DT, nullable=False),
    sa.Column('user_agent', sa.String(length=255), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_sessions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sessions')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_sessions_token_hash'))
    )
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sessions_user_id'), ['user_id'], unique=False)

    op.create_table('diagrams',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('item_id', sa.String(length=128), nullable=False),
    sa.Column('diagram_id', sa.String(length=64), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('tag', sa.String(length=32), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('metadata', JSON, nullable=False),
    sa.ForeignKeyConstraint(['item_id'], ['dataset_items.id'], name=op.f('fk_diagrams_item_id_dataset_items'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_diagrams')),
    sa.UniqueConstraint('item_id', 'diagram_id', name='uq_diagrams_item_id_diagram_id')
    )
    with op.batch_alter_table('diagrams', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_diagrams_item_id'), ['item_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_diagrams_tag'), ['tag'], unique=False)

    op.create_table('evaluations',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('generation_id', sa.String(length=36), nullable=True),
    sa.Column('report_id', sa.String(length=128), nullable=True),
    sa.Column('candidate', sa.Text(), nullable=False),
    sa.Column('specification', sa.Text(), nullable=True),
    sa.Column('source_item_id', sa.String(length=128), nullable=True),
    sa.Column('reference_item_id', sa.String(length=128), nullable=True),
    sa.Column('reference_diagram_id', sa.String(length=64), nullable=True),
    sa.Column('reference_text', sa.Text(), nullable=True),
    sa.Column('config', JSON, nullable=False),
    sa.Column('report', JSON, nullable=False),
    sa.Column('calibration_version', sa.String(length=128), nullable=True),
    sa.Column('code_version', sa.String(length=64), nullable=True),
    sa.Column('evaluated_at', DT, nullable=True),
    sa.Column('created_at', DT, nullable=False),
    sa.ForeignKeyConstraint(['generation_id'], ['generations.id'], name=op.f('fk_evaluations_generation_id_generations'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_evaluations_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_evaluations'))
    )
    with op.batch_alter_table('evaluations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_evaluations_generation_id'), ['generation_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_evaluations_user_id'), ['user_id'], unique=False)
        batch_op.create_index('ix_evaluations_user_id_created_at', ['user_id', 'created_at'], unique=False)

    op.create_table('feedback',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('target_type', sa.String(length=16), nullable=False),
    sa.Column('target_id', sa.String(length=128), nullable=False),
    sa.Column('generation_id', sa.String(length=36), nullable=True),
    sa.Column('evaluation_id', sa.String(length=36), nullable=True),
    sa.Column('rating', sa.String(length=8), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('snapshot', JSON, nullable=True),
    sa.Column('created_at', DT, nullable=False),
    sa.ForeignKeyConstraint(['evaluation_id'], ['evaluations.id'], name=op.f('fk_feedback_evaluation_id_evaluations'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['generation_id'], ['generations.id'], name=op.f('fk_feedback_generation_id_generations'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_feedback_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_feedback'))
    )
    with op.batch_alter_table('feedback', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_feedback_evaluation_id'), ['evaluation_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_feedback_generation_id'), ['generation_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_feedback_user_id'), ['user_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('feedback', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_feedback_user_id'))
        batch_op.drop_index(batch_op.f('ix_feedback_generation_id'))
        batch_op.drop_index(batch_op.f('ix_feedback_evaluation_id'))

    op.drop_table('feedback')
    with op.batch_alter_table('evaluations', schema=None) as batch_op:
        batch_op.drop_index('ix_evaluations_user_id_created_at')
        batch_op.drop_index(batch_op.f('ix_evaluations_user_id'))
        batch_op.drop_index(batch_op.f('ix_evaluations_generation_id'))

    op.drop_table('evaluations')
    with op.batch_alter_table('diagrams', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_diagrams_tag'))
        batch_op.drop_index(batch_op.f('ix_diagrams_item_id'))

    op.drop_table('diagrams')
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sessions_user_id'))

    op.drop_table('sessions')
    with op.batch_alter_table('generations', schema=None) as batch_op:
        batch_op.drop_index('ix_generations_user_id_created_at')
        batch_op.drop_index(batch_op.f('ix_generations_user_id'))
        batch_op.drop_index(batch_op.f('ix_generations_source_item_id'))

    op.drop_table('generations')
    with op.batch_alter_table('dataset_items', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_dataset_items_dataset'))

    op.drop_table('dataset_items')
    op.drop_table('users')
    op.drop_table('datasets')
