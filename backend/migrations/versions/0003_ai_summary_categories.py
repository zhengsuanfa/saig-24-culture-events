"""per-event archive categories, model-written summary

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-19 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('events', schema=None) as batch_op:
        batch_op.add_column(sa.Column('archive_categories', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('summary_ai', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('events', schema=None) as batch_op:
        batch_op.drop_column('summary_ai')
        batch_op.drop_column('archive_categories')
