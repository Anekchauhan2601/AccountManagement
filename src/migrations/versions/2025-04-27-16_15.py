"""update the accounts.own_balance to have only 2 decimal numbers

Revision ID: 8f7fea4c0a79
Revises: 951808777729
Create Date: 2025-04-27 16:15:02.584072

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '8f7fea4c0a79'
down_revision = '951808777729'
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column('accounts', 'own_balance',
                    existing_type=sa.Numeric(),
                    type_=sa.Numeric(20, 2),
                    existing_nullable=False)

    op.alter_column('accounts', 'base_points',
                    existing_type=sa.Numeric(),
                    type_=sa.Numeric(20, 2),
                    existing_nullable=False)


def downgrade():
    op.alter_column('accounts', 'own_balance',
                    existing_type=sa.Numeric(20, 2),
                    type_=sa.Numeric(),
                    existing_nullable=False)

    op.alter_column('accounts', 'base_points',
                    existing_type=sa.Numeric(20, 2),
                    type_=sa.Numeric(),
                    existing_nullable=False)