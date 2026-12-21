"""drop books.file_path: uploaded files are no longer stored

Revision ID: c6730d32579c
Revises: 5e22d643cc33
Create Date: 2026-12-15 13:19:47.924142
"""
import sqlalchemy as sa
from alembic import op

revision = 'c6730d32579c'
down_revision = '5e22d643cc33'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column('books', 'file_path')


def downgrade() -> None:
    # The old paths are gone, so existing books get an empty one.
    op.add_column(
        'books', sa.Column('file_path', sa.String(length=255), server_default='', nullable=False)
    )
    op.alter_column('books', 'file_path', server_default=None)
