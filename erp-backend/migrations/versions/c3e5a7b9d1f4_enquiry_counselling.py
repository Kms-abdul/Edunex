"""Enquiry counselling flow (QR enquiry, counsellors, visits, application fee, settings)

- enquiries.status gains FORM_TAKEN (application form sold) and ADMITTED (student created)
- enquiries: counsellor_id (owner / credit), source, relation, extra, form_no, form_taken_at, form_expected_date
- admission_applications.channel: ONLINE (WhatsApp link) or PAPER (printed form)
- enquiry_visits: every time a parent is at the school, and which counsellor saw them
- counsellor_status: Available / Away per branch, desk name
- enquiry_fee_collections: application fee held by the counsellor until the receipt is made
- enquiry_settings: each school's own enquiry set-up
- enquiry_branch_qr: the reception QR code of each branch

Existing data: enquiries that are JOINED and already linked to a student become ADMITTED.

Revision ID: c3e5a7b9d1f4
Revises: a1c3e5f7b9d2
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa


revision = 'c3e5a7b9d1f4'
down_revision = 'a1c3e5f7b9d2'
branch_labels = None
depends_on = None

OLD_STATUS = sa.Enum('NEW', 'FOLLOW_UP', 'JOINED', 'CLOSED', 'CANCELLED', name='enquiry_status')
NEW_STATUS = sa.Enum('NEW', 'FOLLOW_UP', 'FORM_TAKEN', 'JOINED', 'ADMITTED', 'CLOSED', 'CANCELLED', name='enquiry_status')


def _audit():
    return [
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('updated_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
    ]


def upgrade():
    with op.batch_alter_table('enquiries') as batch:
        batch.alter_column('status', existing_type=OLD_STATUS, type_=NEW_STATUS, existing_nullable=False)
        batch.add_column(sa.Column('counsellor_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('source', sa.Enum('RECEPTION', 'QR', 'PHONE', name='enquiry_source'),
                                   nullable=False, server_default='RECEPTION'))
        batch.add_column(sa.Column('relation', sa.Enum('FATHER', 'MOTHER', 'GUARDIAN', name='enquiry_relation'),
                                   nullable=True))
        batch.add_column(sa.Column('extra', sa.JSON(), nullable=True))
        batch.add_column(sa.Column('form_no', sa.String(length=30), nullable=True))
        batch.add_column(sa.Column('form_taken_at', sa.DateTime(), nullable=True))
        batch.add_column(sa.Column('form_expected_date', sa.Date(), nullable=True))
        batch.create_foreign_key('fk_enquiry_counsellor', 'users', ['counsellor_id'], ['user_id'], ondelete='SET NULL')
        batch.create_index('idx_enquiry_counsellor', ['counsellor_id', 'status'])

    with op.batch_alter_table('admission_applications') as batch:
        batch.add_column(sa.Column('channel', sa.Enum('ONLINE', 'PAPER', name='admission_application_channel'),
                                   nullable=False, server_default='ONLINE'))

    op.execute("UPDATE enquiries SET status = 'ADMITTED' WHERE status = 'JOINED' AND converted_student_id IS NOT NULL")

    op.create_table(
        'enquiry_visits',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('school_id', sa.Integer(), sa.ForeignKey('schools.id', ondelete='SET NULL'), nullable=True),
        sa.Column('branch_id', sa.Integer(), sa.ForeignKey('branches.id', ondelete='CASCADE'), nullable=False),
        sa.Column('enquiry_id', sa.Integer(), sa.ForeignKey('enquiries.id', ondelete='CASCADE'), nullable=False),
        sa.Column('visit_no', sa.Integer(), nullable=False),
        sa.Column('purpose', sa.Enum('ENQUIRY', 'SUBMIT_FORM', 'REVISIT', name='enquiry_visit_purpose'), nullable=False),
        sa.Column('source', sa.Enum('RECEPTION', 'QR', 'PHONE', name='enquiry_visit_source'), nullable=False),
        sa.Column('status', sa.Enum('WAITING', 'ASSIGNED', 'IN_PROGRESS', 'DONE', 'LEFT', name='enquiry_visit_status'),
                  nullable=False),
        sa.Column('arrived_at', sa.DateTime(), nullable=False),
        sa.Column('counsellor_id', sa.Integer(), sa.ForeignKey('users.user_id', ondelete='SET NULL'), nullable=True),
        sa.Column('assigned_at', sa.DateTime(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('outcome', sa.Enum('FORM_TAKEN', 'FORM_FILLED', 'FORM_SUBMITTED', 'FOLLOW_UP', 'DECLINED',
                                     name='enquiry_visit_outcome'), nullable=True),
        sa.Column('note', sa.String(length=500), nullable=True),
        sa.Column('public_key_hash', sa.String(length=64), nullable=True, unique=True),
        *_audit(),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_visit_branch_status', 'enquiry_visits', ['branch_id', 'status', 'arrived_at'])
    op.create_index('idx_visit_counsellor_status', 'enquiry_visits', ['counsellor_id', 'status'])
    op.create_index('idx_visit_enquiry', 'enquiry_visits', ['enquiry_id', 'arrived_at'])

    op.create_table(
        'counsellor_status',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False),
        sa.Column('branch_id', sa.Integer(), sa.ForeignKey('branches.id', ondelete='CASCADE'), nullable=False),
        sa.Column('state', sa.Enum('AVAILABLE', 'AWAY', name='counsellor_state'), nullable=False),
        sa.Column('desk', sa.String(length=50), nullable=True),
        sa.Column('state_changed_at', sa.DateTime(), nullable=True),
        sa.Column('last_assigned_at', sa.DateTime(), nullable=True),
        *_audit(),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'branch_id', name='uq_counsellor_branch'),
    )

    op.create_table(
        'enquiry_fee_collections',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('school_id', sa.Integer(), sa.ForeignKey('schools.id', ondelete='SET NULL'), nullable=True),
        sa.Column('branch_id', sa.Integer(), sa.ForeignKey('branches.id', ondelete='CASCADE'), nullable=False),
        sa.Column('enquiry_id', sa.Integer(), sa.ForeignKey('enquiries.id', ondelete='CASCADE'), nullable=False,
                  unique=True),
        sa.Column('amount', sa.Numeric(10, 2), nullable=False),
        sa.Column('payment_mode', sa.String(length=20), nullable=False),
        sa.Column('transaction_ref', sa.String(length=100), nullable=True),
        sa.Column('collected_by', sa.Integer(), sa.ForeignKey('users.user_id', ondelete='SET NULL'), nullable=True),
        sa.Column('collected_at', sa.DateTime(), nullable=False),
        sa.Column('status', sa.Enum('HELD', 'RECEIPTED', 'RETURNED', name='enquiry_fee_status'), nullable=False),
        sa.Column('receipt_no', sa.String(length=50), nullable=True),
        sa.Column('receipted_at', sa.DateTime(), nullable=True),
        sa.Column('receipted_by', sa.Integer(), sa.ForeignKey('users.user_id', ondelete='SET NULL'), nullable=True),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.student_id', ondelete='SET NULL'), nullable=True),
        sa.Column('note', sa.String(length=200), nullable=True),
        *_audit(),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint('amount >= 0', name='chk_enquiry_fee_positive'),
    )
    op.create_index('idx_enquiry_fee_branch_status', 'enquiry_fee_collections', ['branch_id', 'status', 'collected_by'])

    op.create_table(
        'enquiry_settings',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('school_id', sa.Integer(), sa.ForeignKey('schools.id', ondelete='CASCADE'), nullable=True, unique=True),
        sa.Column('data', sa.JSON(), nullable=False),
        *_audit(),
        sa.PrimaryKeyConstraint('id'),
    )

    op.create_table(
        'enquiry_branch_qr',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('branch_id', sa.Integer(), sa.ForeignKey('branches.id', ondelete='CASCADE'), nullable=False,
                  unique=True),
        sa.Column('token', sa.String(length=40), nullable=False, unique=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        *_audit(),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade():
    op.drop_table('enquiry_branch_qr')
    op.drop_table('enquiry_settings')
    op.drop_index('idx_enquiry_fee_branch_status', table_name='enquiry_fee_collections')
    op.drop_table('enquiry_fee_collections')
    op.drop_table('counsellor_status')
    op.drop_index('idx_visit_enquiry', table_name='enquiry_visits')
    op.drop_index('idx_visit_counsellor_status', table_name='enquiry_visits')
    op.drop_index('idx_visit_branch_status', table_name='enquiry_visits')
    op.drop_table('enquiry_visits')
    # New statuses cannot be stored any more: map them to the nearest old ones
    op.execute("UPDATE enquiries SET status = 'JOINED' WHERE status = 'ADMITTED'")
    op.execute("UPDATE enquiries SET status = 'FOLLOW_UP' WHERE status = 'FORM_TAKEN'")
    with op.batch_alter_table('admission_applications') as batch:
        batch.drop_column('channel')
    with op.batch_alter_table('enquiries') as batch:
        batch.drop_constraint('fk_enquiry_counsellor', type_='foreignkey')  # first: MySQL keeps the index for it
        batch.drop_index('idx_enquiry_counsellor')
        for col in ('form_expected_date', 'form_taken_at', 'form_no', 'extra', 'relation', 'source', 'counsellor_id'):
            batch.drop_column(col)
        batch.alter_column('status', existing_type=NEW_STATUS, type_=OLD_STATUS, existing_nullable=False)
