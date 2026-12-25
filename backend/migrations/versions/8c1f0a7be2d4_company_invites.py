"""company invites: joining a company needs the person's yes

Revision ID: 8c1f0a7be2d4
Revises: 674e03f98b94
Create Date: 2026-12-25 18:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '8c1f0a7be2d4'
down_revision: Union[str, Sequence[str], None] = '674e03f98b94'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('company_invite_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('company_invite_role', sa.String(length=10), server_default='', nullable=False))
        batch_op.create_foreign_key('fk_users_company_invite_id', 'companies', ['company_invite_id'], ['id'])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_constraint('fk_users_company_invite_id', type_='foreignkey')
        batch_op.drop_column('company_invite_role')
        batch_op.drop_column('company_invite_id')
