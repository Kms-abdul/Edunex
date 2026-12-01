"""Application form numbers given by the ERP (AF-<year>-0001 per branch + year)

Revision ID: e7a9c1d3f5b8
Revises: d5f7b9c1e3a6
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa


revision = 'e7a9c1d3f5b8'
down_revision = 'd5f7b9c1e3a6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('enquiry_sequences') as batch:
        batch.add_column(sa.Column('last_form_no', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    with op.batch_alter_table('enquiry_sequences') as batch:
        batch.drop_column('last_form_no')
