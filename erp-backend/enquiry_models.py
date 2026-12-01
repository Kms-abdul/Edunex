"""
Admission enquiry models (front-office "Enquiry" module, step 1).

- AdmissionScheme : offers for a branch + academic year (e.g. "join before 1 Jan"),
                    with an optional tuition-fee discount and free-text benefits
                    (uniform, books, ...) that are printed as written.
- Enquiry         : one visit by a parent. Aadhaar is stored encrypted, with a keyed
                    fingerprint for duplicate lookup and the last 4 digits for display.
- EnquirySequence : running enquiry number per branch + academic year.
"""
from extensions import db
from models import AuditMixin


class AdmissionScheme(db.Model, AuditMixin):
    __tablename__ = "admission_schemes"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="SET NULL"), nullable=True, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    academic_year = db.Column(db.String(20), nullable=False)

    name = db.Column(db.String(100), nullable=False)
    # Joining window the offer applies to (both optional: open-ended)
    valid_from = db.Column(db.Date, nullable=True)
    valid_to = db.Column(db.Date, nullable=True)
    # Fee types are created per branch + year, so the scheme keeps the NAME;
    # this survives "copy schemes to next year".
    tuition_fee_type = db.Column(db.String(100), nullable=False)
    discount_type = db.Column(db.Enum("NONE", "PERCENT", "AMOUNT", name="scheme_discount_type"),
                              nullable=False, default="NONE")
    discount_value = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    # One benefit per line; printed exactly as typed
    benefits = db.Column(db.Text, nullable=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    __table_args__ = (
        db.UniqueConstraint("branch_id", "academic_year", "name", name="uq_scheme_branch_year_name"),
        db.CheckConstraint("discount_value >= 0", name="chk_scheme_discount_positive"),
        db.CheckConstraint("discount_type <> 'PERCENT' OR discount_value <= 100", name="chk_scheme_percent_max"),
        db.CheckConstraint("valid_from IS NULL OR valid_to IS NULL OR valid_to >= valid_from", name="chk_scheme_dates"),
        db.Index("idx_scheme_branch_year", "branch_id", "academic_year"),
    )


# NEW        = taken, not counselled / called yet
# FOLLOW_UP  = parent will think about it: calls continue
# FORM_TAKEN = application form sold; parent fills it now or brings it back later
# JOINED     = "Admission confirmed" on a phone call (older flow, kept)
# ADMITTED   = the student is created in the ERP (the only real "joined")
# CLOSED     = declined / wrong number;  CANCELLED = entered by mistake (kept, out of counts)
ENQUIRY_STATUSES = ("NEW", "FOLLOW_UP", "FORM_TAKEN", "JOINED", "ADMITTED", "CLOSED", "CANCELLED")
ENQUIRY_SOURCES = ("RECEPTION", "QR", "PHONE")
RELATIONS = ("FATHER", "MOTHER", "GUARDIAN")


class Enquiry(db.Model, AuditMixin):
    __tablename__ = "enquiries"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="SET NULL"), nullable=True, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    academic_year = db.Column(db.String(20), nullable=False)

    enquiry_no = db.Column(db.String(30), nullable=False)
    enquiry_date = db.Column(db.Date, nullable=False)

    student_name = db.Column(db.String(100), nullable=False)
    guardian_name = db.Column(db.String(100), nullable=False)
    class_name = db.Column(db.String(50), nullable=False)
    contact = db.Column(db.String(10), nullable=False)
    # Which fee list the quote used: "fees for new students" or the regular (old student) fees
    student_type = db.Column(db.Enum("NEW", "OLD", name="enquiry_student_type"), nullable=False,
                             default="NEW", server_default="NEW")

    # Aadhaar (optional): never stored or returned in plain text
    aadhaar_encrypted = db.Column(db.Text, nullable=True)
    aadhaar_hash = db.Column(db.String(64), nullable=True)
    aadhaar_last4 = db.Column(db.String(4), nullable=True)

    # CANCELLED = entered by mistake / duplicate: kept (never deleted), but out of calls and counts
    status = db.Column(db.Enum(*ENQUIRY_STATUSES, name="enquiry_status"), nullable=False, default="NEW")
    # Follow-up calls (step 2): when to call next, and a summary of the last call
    next_follow_up_date = db.Column(db.Date, nullable=True)
    next_call_slot = db.Column(db.Enum("MORNING", "AFTERNOON", "EVENING", name="enquiry_call_slot"), nullable=True)
    last_call_at = db.Column(db.DateTime, nullable=True)
    last_called_by = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    last_outcome = db.Column(db.String(20), nullable=True)
    call_count = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    close_reason = db.Column(db.String(150), nullable=True)
    closed_at = db.Column(db.DateTime, nullable=True)
    converted_student_id = db.Column(db.Integer, db.ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True)

    # Counselling (new flow): who owns this parent (gets the credit), how the enquiry came in
    counsellor_id = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    source = db.Column(db.Enum(*ENQUIRY_SOURCES, name="enquiry_source"), nullable=False,
                       default="RECEPTION", server_default="RECEPTION")
    relation = db.Column(db.Enum(*RELATIONS, name="enquiry_relation"), nullable=True)
    # Optional / school-defined fields from the enquiry form: {"previous_school": "...", "custom_1": "..."}
    extra = db.Column(db.JSON, nullable=True)
    # Application form sold to the parent
    form_no = db.Column(db.String(30), nullable=True)
    form_taken_at = db.Column(db.DateTime, nullable=True)
    form_expected_date = db.Column(db.Date, nullable=True)

    # Exactly what was printed (fee + schemes), so a reprint matches the parent's copy
    quote_snapshot = db.Column(db.JSON, nullable=True)

    # Print tracking: enquiries taken on a phone are printed later at the office
    printed_at = db.Column(db.DateTime, nullable=True)
    printed_by = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    print_count = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    # Set when the details are edited after printing: the parent's paper is out of date
    needs_reprint = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    branch = db.relationship("Branch", foreign_keys=[branch_id])

    __table_args__ = (
        db.UniqueConstraint("branch_id", "enquiry_no", name="uq_enquiry_branch_no"),
        # Same child cannot be entered twice for the same branch + year (NULLs allowed)
        db.UniqueConstraint("branch_id", "academic_year", "aadhaar_hash", name="uq_enquiry_branch_year_aadhaar"),
        db.Index("idx_enquiry_branch_year_date", "branch_id", "academic_year", "enquiry_date"),
        db.Index("idx_enquiry_contact", "contact"),
        db.Index("idx_enquiry_aadhaar_hash", "aadhaar_hash"),
        db.Index("idx_enquiry_branch_printed", "branch_id", "printed_at"),
        db.Index("idx_enquiry_branch_status_next", "branch_id", "status", "next_follow_up_date"),
        db.Index("idx_enquiry_counsellor", "counsellor_id", "status"),
    )


class EnquirySequence(db.Model, AuditMixin):
    __tablename__ = "enquiry_sequences"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    academic_year = db.Column(db.String(20), nullable=False)
    last_no = db.Column(db.Integer, nullable=False, default=0)
    # Application form numbers (AF-2026-0001), given by the ERP, same branch + year counter row
    last_form_no = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (
        db.UniqueConstraint("branch_id", "academic_year", name="uq_enquiry_seq_branch_year"),
        db.CheckConstraint("last_no >= 0", name="chk_enquiry_seq_positive"),
    )


# FORM_TAKEN / FORM_SUBMITTED: the application form was taken / the filled form was received.
# JOINED ("Admission confirmed") is the older result, kept for earlier calls.
FOLLOWUP_OUTCOMES = ("CALL_LATER", "NO_ANSWER", "WILL_VISIT", "JOINED", "NOT_INTERESTED", "WRONG_NUMBER",
                     "FORM_TAKEN", "FORM_SUBMITTED")
CALL_SLOTS = ("MORNING", "AFTERNOON", "EVENING")


class EnquiryFollowUp(db.Model, AuditMixin):
    """One phone call to a parent. Never edited: the list is the call history."""
    __tablename__ = "enquiry_followups"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="SET NULL"), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    enquiry_id = db.Column(db.Integer, db.ForeignKey("enquiries.id", ondelete="CASCADE"), nullable=False)

    called_at = db.Column(db.DateTime, nullable=False)
    # The logged-in person who recorded the call
    called_by = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    outcome = db.Column(db.Enum(*FOLLOWUP_OUTCOMES, name="enquiry_followup_outcome"), nullable=False)
    reason = db.Column(db.String(150), nullable=True)
    note = db.Column(db.Text, nullable=True)
    next_call_date = db.Column(db.Date, nullable=True)
    next_call_slot = db.Column(db.Enum(*CALL_SLOTS, name="enquiry_followup_slot"), nullable=True)

    caller = db.relationship("User", foreign_keys=[called_by])

    __table_args__ = (
        db.Index("idx_followup_enquiry", "enquiry_id", "called_at"),
        db.Index("idx_followup_branch_called", "branch_id", "called_at"),
    )


class EnquiryChange(db.Model, AuditMixin):
    """Edits, cancels and restores of an enquiry: who, when and what changed. Never edited."""
    __tablename__ = "enquiry_changes"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="SET NULL"), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    enquiry_id = db.Column(db.Integer, db.ForeignKey("enquiries.id", ondelete="CASCADE"), nullable=False)
    changed_at = db.Column(db.DateTime, nullable=False)
    changed_by = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    kind = db.Column(db.Enum("EDITED", "CANCELLED", "RESTORED", name="enquiry_change_kind"), nullable=False)
    # EDITED: [{"field": "Mobile", "from": "...", "to": "..."}]  (Aadhaar only as masked text)
    changes = db.Column(db.JSON, nullable=True)
    reason = db.Column(db.String(150), nullable=True)

    __table_args__ = (db.Index("idx_enquiry_change_enquiry", "enquiry_id", "changed_at"),)


class EnquiryOption(db.Model, AuditMixin):
    """Dropdown lists the admin edits in Settings, so callers tap instead of typing."""
    __tablename__ = "enquiry_options"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="CASCADE"), nullable=True)
    kind = db.Column(db.Enum("REJECT_REASON", "BENEFIT", "CALL_RESULT", name="enquiry_option_kind"), nullable=False)
    label = db.Column(db.String(150), nullable=False)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    __table_args__ = (
        db.UniqueConstraint("school_id", "kind", "label", name="uq_enquiry_option_label"),
    )


class AdmissionApplication(db.Model, AuditMixin):
    """
    Online admission form sent to a parent after "Admission confirmed" (enquiry step 3).

    The parent opens a private link (only its SHA-256 hash is stored), confirms their mobile
    number, fills the student's details and uploads the Aadhaar copy. The office then opens it
    as a filled-in Add Student form; saving there gives the admission number and links the student.
    """
    __tablename__ = "admission_applications"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="SET NULL"), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    enquiry_id = db.Column(db.Integer, db.ForeignKey("enquiries.id", ondelete="CASCADE"), nullable=False, unique=True)

    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    send_count = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    failed_checks = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    status = db.Column(db.Enum("SENT", "SUBMITTED", "ADMITTED", "CANCELLED", name="admission_application_status"),
                       nullable=False, default="SENT", server_default="SENT")
    # ONLINE = the parent filled it from the WhatsApp link; PAPER = the parent filled the printed form
    channel = db.Column(db.Enum("ONLINE", "PAPER", name="admission_application_channel"), nullable=False,
                        default="ONLINE", server_default="ONLINE")
    opened_at = db.Column(db.DateTime, nullable=True)
    submitted_at = db.Column(db.DateTime, nullable=True)
    # What the parent typed (only the allowed fields; the photo is a small resized JPEG)
    data = db.Column(db.JSON, nullable=True)
    aadhaar_doc_key = db.Column(db.String(500), nullable=True)
    aadhaar_doc_name = db.Column(db.String(255), nullable=True)
    aadhaar_doc_mime = db.Column(db.String(100), nullable=True)

    student_id = db.Column(db.Integer, db.ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True)
    admitted_at = db.Column(db.DateTime, nullable=True)
    admitted_by = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)

    enquiry = db.relationship("Enquiry", foreign_keys=[enquiry_id])

    __table_args__ = (
        db.Index("idx_application_branch_status", "branch_id", "status"),
    )



# --------------------------------------------------------------------------- counselling (new flow)
VISIT_PURPOSES = ("ENQUIRY", "SUBMIT_FORM", "REVISIT")
VISIT_STATUSES = ("WAITING", "ASSIGNED", "IN_PROGRESS", "DONE", "LEFT")
VISIT_OUTCOMES = ("FORM_TAKEN", "FORM_FILLED", "FORM_SUBMITTED", "FOLLOW_UP", "DECLINED")


class EnquiryVisit(db.Model, AuditMixin):
    """
    One time a parent is at the school (first enquiry, bringing the form back, or coming again).
    WAITING = no counsellor free yet, ASSIGNED = sent to a counsellor, IN_PROGRESS = talking,
    DONE = counselling finished (with an outcome), LEFT = the parent went away without counselling.
    """
    __tablename__ = "enquiry_visits"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="SET NULL"), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    enquiry_id = db.Column(db.Integer, db.ForeignKey("enquiries.id", ondelete="CASCADE"), nullable=False)
    visit_no = db.Column(db.Integer, nullable=False, default=1)
    purpose = db.Column(db.Enum(*VISIT_PURPOSES, name="enquiry_visit_purpose"), nullable=False, default="ENQUIRY")
    source = db.Column(db.Enum(*ENQUIRY_SOURCES, name="enquiry_visit_source"), nullable=False, default="RECEPTION")
    status = db.Column(db.Enum(*VISIT_STATUSES, name="enquiry_visit_status"), nullable=False, default="WAITING")
    arrived_at = db.Column(db.DateTime, nullable=False)
    counsellor_id = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    assigned_at = db.Column(db.DateTime, nullable=True)
    started_at = db.Column(db.DateTime, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True)
    outcome = db.Column(db.Enum(*VISIT_OUTCOMES, name="enquiry_visit_outcome"), nullable=True)
    note = db.Column(db.String(500), nullable=True)
    # The parent's phone keeps showing "meet Ms X at Desk 2": only the SHA-256 of this code is stored
    public_key_hash = db.Column(db.String(64), nullable=True, unique=True)

    enquiry = db.relationship("Enquiry", foreign_keys=[enquiry_id])
    counsellor = db.relationship("User", foreign_keys=[counsellor_id])

    __table_args__ = (
        db.Index("idx_visit_branch_status", "branch_id", "status", "arrived_at"),
        db.Index("idx_visit_counsellor_status", "counsellor_id", "status"),
        db.Index("idx_visit_enquiry", "enquiry_id", "arrived_at"),
    )


class CounsellorStatus(db.Model, AuditMixin):
    """A counsellor's state in one branch: AVAILABLE gets new parents, AWAY does not."""
    __tablename__ = "counsellor_status"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    state = db.Column(db.Enum("AVAILABLE", "AWAY", name="counsellor_state"), nullable=False, default="AWAY")
    desk = db.Column(db.String(50), nullable=True)
    state_changed_at = db.Column(db.DateTime, nullable=True)
    last_assigned_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", foreign_keys=[user_id])

    __table_args__ = (db.UniqueConstraint("user_id", "branch_id", name="uq_counsellor_branch"),)


class EnquiryFeeCollection(db.Model, AuditMixin):
    """
    Application-form fee. The counsellor collects it when the form is given (HELD = the money is
    with the counsellor). When the student is created, a real Fees receipt is made (RECEIPTED).
    RETURNED = given back to the parent.
    """
    __tablename__ = "enquiry_fee_collections"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="SET NULL"), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    enquiry_id = db.Column(db.Integer, db.ForeignKey("enquiries.id", ondelete="CASCADE"), nullable=False, unique=True)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    payment_mode = db.Column(db.String(20), nullable=False, default="Cash")
    transaction_ref = db.Column(db.String(100), nullable=True)
    collected_by = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    collected_at = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.Enum("HELD", "RECEIPTED", "RETURNED", name="enquiry_fee_status"), nullable=False, default="HELD")
    receipt_no = db.Column(db.String(50), nullable=True)
    receipted_at = db.Column(db.DateTime, nullable=True)
    receipted_by = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True)
    note = db.Column(db.String(200), nullable=True)

    __table_args__ = (
        db.CheckConstraint("amount >= 0", name="chk_enquiry_fee_positive"),
        db.Index("idx_enquiry_fee_branch_status", "branch_id", "status", "collected_by"),
    )


class EnquirySettings(db.Model, AuditMixin):
    """Each school's own enquiry set-up (fields on the enquiry form, application fee, alerts). One row per school."""
    __tablename__ = "enquiry_settings"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="CASCADE"), nullable=True, unique=True)
    data = db.Column(db.JSON, nullable=False)


class EnquiryBranchQR(db.Model, AuditMixin):
    """The printed QR at a branch's reception. A new code makes old printed QRs stop working."""
    __tablename__ = "enquiry_branch_qr"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, unique=True)
    token = db.Column(db.String(40), nullable=False, unique=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class ApplicationFormPrint(db.Model, AuditMixin):
    """One printed box-style application form. Its layout is kept so the scanned paper is read exactly
    where the boxes were printed. The QR on the paper holds 'EDX-APP:<id>'."""
    __tablename__ = "application_form_prints"
    __audit_module__ = "ADMISSION"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="SET NULL"), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    enquiry_id = db.Column(db.Integer, db.ForeignKey("enquiries.id", ondelete="CASCADE"), nullable=False, index=True)
    layout = db.Column(db.JSON, nullable=False)
    printed_at = db.Column(db.DateTime, nullable=False)
    # Last time this paper was scanned (and by whom)
    scanned_at = db.Column(db.DateTime, nullable=True)
    scanned_by = db.Column(db.Integer, db.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
