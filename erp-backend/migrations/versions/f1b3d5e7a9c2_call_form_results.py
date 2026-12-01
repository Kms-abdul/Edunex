"""Call results: application form taken / submitted

Revision ID: f1b3d5e7a9c2
Revises: e7a9c1d3f5b8
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa


revision = 'f1b3d5e7a9c2'
down_revision = 'e7a9c1d3f5b8'
branch_labels = None
depends_on = None

OLD = sa.Enum('CALL_LATER', 'NO_ANSWER', 'WILL_VISIT', 'JOINED', 'NOT_INTERESTED', 'WRONG_NUMBER',
              name='enquiry_followup_outcome')
NEW = sa.Enum('CALL_LATER', 'NO_ANSWER', 'WILL_VISIT', 'JOINED', 'NOT_INTERESTED', 'WRONG_NUMBER',
              'FORM_TAKEN', 'FORM_SUBMITTED', name='enquiry_followup_outcome')


def upgrade():
    with op.batch_alter_table('enquiry_followups') as batch:
        batch.alter_column('outcome', existing_type=OLD, type_=NEW, existing_nullable=False)


def downgrade():
    op.execute("UPDATE enquiry_followups SET outcome = 'JOINED' WHERE outcome IN ('FORM_TAKEN', 'FORM_SUBMITTED')")
    with op.batch_alter_table('enquiry_followups') as batch:
        batch.alter_column('outcome', existing_type=NEW, type_=OLD, existing_nullable=False)
