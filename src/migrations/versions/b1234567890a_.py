"""remove server default from market_id

Revision ID: b1234567890a
Revises: a8d32c72fb99
Create Date: 2024-05-22 19:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b1234567890a'
down_revision = 'a8d32c72fb99'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Remove server default from 'market_id' column
    op.alter_column('account_bets', 'market_id', server_default=None, existing_type=sa.String())
    op.alter_column('unprocessed_bet_placements', 'market_id', server_default=None, existing_type=sa.String())


def downgrade() -> None:
    # Re-add the server default if needed (use the previous value)
    op.alter_column('account_bets', 'market_id', server_default=sa.text('1.733'), existing_type=sa.String())
    op.alter_column('unprocessed_bet_placements', 'market_id', server_default=sa.text('1.733'), existing_type=sa.String())
