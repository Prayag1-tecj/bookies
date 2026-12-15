"""chunk heading and page

Revision ID: 93d4b44485cc
Revises: c6730d32579c
Create Date: 2026-12-15 13:55:59.620764
"""
import sqlalchemy as sa
from alembic import op

revision = '93d4b44485cc'
down_revision = 'c6730d32579c'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chunks', sa.Column('heading', sa.Text(), nullable=True))
    op.add_column('chunks', sa.Column('page', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('chunks', 'page')
    op.drop_column('chunks', 'heading')
