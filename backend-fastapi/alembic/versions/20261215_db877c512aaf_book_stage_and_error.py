"""book stage and error

Revision ID: db877c512aaf
Revises: 93d4b44485cc
Create Date: 2026-12-15 14:22:49.079994
"""
import sqlalchemy as sa
from alembic import op

revision = 'db877c512aaf'
down_revision = '93d4b44485cc'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('books', sa.Column('stage', sa.String(length=20), nullable=True))
    op.add_column('books', sa.Column('error', sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f('ck_books_stage'), 'books', "stage IN ('QUEUED', 'CONVERTING', 'EMBEDDING')"
    )


def downgrade() -> None:
    op.drop_column('books', 'error')
    op.drop_column('books', 'stage')
