"""
Admission counselling (new enquiry flow).

  1. The parent scans the branch QR at reception (or the receptionist types the enquiry).
     The enquiry gets its number and the parent is given to a free counsellor automatically.
     A parent who comes again (same child + mobile, or same Aadhaar) is NOT entered again:
     a new visit is added to the same enquiry and any free counsellor takes it. The first
     counsellor keeps the credit (Enquiry.counsellor_id).
  2. The counsellor finishes the visit with one result:
       FORM_FILLED    form sold, the parent fills it now           -> paper form waits in "Admission forms"
       FORM_TAKEN     form sold, the parent brings it back later    -> calls after the expected date
       FORM_SUBMITTED the parent brought the filled form back       -> paper form waits in "Admission forms"
       FOLLOW_UP      no form yet, will think about it              -> calls from the next day
       DECLINED       does not want to join (reason)                -> closed; a later visit can reopen it
     The application fee is collected by the counsellor (HELD). When the student is created from the
     form, a real Fees receipt is made for it (RECEIPTED), with the counsellor as collector.
  3. Principal / admin see who is waiting too long on the visitors board and the dashboard.

Permissions:
  administration.enquiry.counsel    read = counsellor screen, write = take parents, record results, collect fee
  administration.enquiry.enquiry    read = visitors board, write = parent came again / reassign / left
  administration.enquiry.dashboard  read = visitors board, fees with counsellors
  administration.enquiry.schemes    write = enquiry settings, reception QR code

Parent side (no login): /api/public/enquire/<branch QR code>  and  /api/public/enquire/visit/<visit code>
"""
import hashlib
import os
import re
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, jsonify, request
from sqlalchemy import func

from enquiry_models import (AdmissionApplication, CounsellorStatus, Enquiry, EnquiryBranchQR, EnquiryFeeCollection,
                            EnquirySettings, EnquiryVisit)
from extensions import db, get_now, limiter
from helpers import get_default_location, has_permission, token_required
from models import Branch, FeePayment, FeeType, School, Student, StudentFee, User
from routes.enquiry_followup_routes import (OTHER_REASON, _iso_local, _user_names, local_day_bounds_utc, local_today,
                                            option_labels)
from routes.enquiry_routes import (PERM_DASHBOARD, PERM_ENQUIRY, PERM_SCHEMES, UserError, active_years,
                                   branch_classes, clean_aadhaar, clean_name, clean_phone, parse_date, resolve_branch)

bp = Blueprint("enquiry_counselling_routes", __name__)

PERM_COUNSEL = "administration.enquiry.counsel"
PAYMENT_MODES = ("Cash", "UPI", "Card", "Cheque")
SLOTS = ("MORNING", "AFTERNOON", "EVENING")
ACTIVE_VISIT = ("WAITING", "ASSIGNED", "IN_PROGRESS")

# Optional fields of the enquiry form; each school sets them to off / optional / required
OPTIONAL_FIELDS = {
    "relation": "Parent is (Father / Mother / Guardian)",
    "aadhaar": "Student's Aadhaar number",
    "dob": "Student's date of birth",
    "previous_school": "Previous school",
    "heard_from": "How did you hear about us",
    "email": "Parent's email",
    "address": "Area / locality",
}
FIELD_STATES = ("off", "optional", "required")
CUSTOM_TYPES = ("text", "number", "date", "select")
MAX_CUSTOM_FIELDS = 10
DEFAULT_SETTINGS = {
    "counselling_on": True,          # new enquiries are given to a counsellor
    "application_fee": 0,            # 0 = no application fee
    "application_fee_type": "",      # fee type used for the receipt (set up in Fees)
    "form_return_days": 7,           # default "will bring the form back by"
    "wait_alert_minutes": 15,        # waiting longer than this shows as an alert
    "max_parents_per_counsellor": 1,  # parents given to one counsellor at the same time
    "print_slip_at_enquiry": False,  # the fee slip is given after joining
    "fields": {"relation": "optional", "aadhaar": "optional", "dob": "off", "previous_school": "optional",
               "heard_from": "optional", "email": "off", "address": "off"},
    "heard_from_options": ["Friends / relatives", "Banner / hoarding", "Newspaper", "Social media",
                           "Google search", "Passing by"],
    "custom_fields": [],
}


from routes.enquiry_routes import register_database_errors  # noqa: E402
register_database_errors(bp)

@bp.errorhandler(UserError)
def _user_error(e):
    return jsonify({"error": e.message, **e.extra}), e.status


def _forbidden():
    return jsonify({"error": "You do not have access to this. Ask your school admin."}), 403


def _utcnow():
    """Naive UTC, the way date-times are stored."""
    return get_now().replace(tzinfo=None)


def _minutes_since(dt):
    return max(0, int((_utcnow() - dt).total_seconds() // 60)) if dt else 0


def _hash(code):
    return hashlib.sha256(code.encode()).hexdigest()


def _visit_code(v):
    """The parent's code for following a visit: always the same for the same visit, so scanning again (or from
    a second phone) does not stop the first phone. Made from the server's secret key; only its hash is stored."""
    import hmac
    from flask import current_app
    key = (os.environ.get("FERNET_KEY") or current_app.config["SECRET_KEY"]).encode()
    return hmac.new(key, f"enquiry-visit:{v.id}:{v.enquiry_id}".encode(), hashlib.sha256).hexdigest()[:32]


# --------------------------------------------------------------------------- settings
def get_settings(school_id):
    row = EnquirySettings.query.filter_by(school_id=school_id).first()
    saved = (row.data if row else None) or {}
    out = {**DEFAULT_SETTINGS, **{k: v for k, v in saved.items() if k in DEFAULT_SETTINGS}}
    out["fields"] = {**DEFAULT_SETTINGS["fields"], **{k: v for k, v in (saved.get("fields") or {}).items()
                                                      if k in OPTIONAL_FIELDS and v in FIELD_STATES}}
    return out


def _int(value, label, lo, hi):
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise UserError(f"Please type a number for {label}.")
    if not lo <= n <= hi:
        raise UserError(f"{label[0].upper() + label[1:]} must be between {lo} and {hi}.")
    return n


def _clean_settings(data, school_id):
    s = get_settings(school_id)
    s["counselling_on"] = bool(data.get("counselling_on", s["counselling_on"]))
    s["print_slip_at_enquiry"] = bool(data.get("print_slip_at_enquiry", s["print_slip_at_enquiry"]))
    try:
        fee = Decimal(str(data.get("application_fee", s["application_fee"]) or 0))
    except InvalidOperation:
        raise UserError("Please type the application fee as a number.", field="application_fee")
    if fee < 0 or fee > 100000:
        raise UserError("The application fee must be between 0 and 1,00,000.", field="application_fee")
    s["application_fee"] = float(fee.quantize(Decimal("0.01")))
    s["application_fee_type"] = re.sub(r"\s+", " ", str(data.get("application_fee_type", s["application_fee_type"]) or "")).strip()[:100]
    if s["application_fee"] > 0 and not s["application_fee_type"]:
        raise UserError("Please choose which fee the application fee receipt is made under.", field="application_fee_type")
    s["form_return_days"] = _int(data.get("form_return_days", s["form_return_days"]), "days to bring the form back", 1, 60)
    s["wait_alert_minutes"] = _int(data.get("wait_alert_minutes", s["wait_alert_minutes"]), "waiting alert minutes", 1, 240)
    s["max_parents_per_counsellor"] = _int(data.get("max_parents_per_counsellor", s["max_parents_per_counsellor"]),
                                           "parents per counsellor", 1, 5)
    fields = data.get("fields")
    if isinstance(fields, dict):
        for k, v in fields.items():
            if k in OPTIONAL_FIELDS and v in FIELD_STATES:
                s["fields"][k] = v
    heard = data.get("heard_from_options")
    if isinstance(heard, list):
        clean = []
        for h in heard:
            h = re.sub(r"\s+", " ", str(h or "")).strip()[:60]
            if h and h.lower() not in {c.lower() for c in clean}:
                clean.append(h)
        s["heard_from_options"] = clean[:20]
    custom = data.get("custom_fields")
    if isinstance(custom, list):
        if len(custom) > MAX_CUSTOM_FIELDS:
            raise UserError(f"You can add up to {MAX_CUSTOM_FIELDS} extra questions.")
        from services.student_fields import STUDENT_FIELDS
        out, used = [], set()
        for i, f in enumerate(custom):
            f = f if isinstance(f, dict) else {}
            sf = f.get("student_field")
            if sf:
                # A field of the student record: its name and kind come from the record; the school may
                # give choices (then parents pick one / tick a circle on paper)
                if sf not in STUDENT_FIELDS:
                    raise UserError(f"Extra question {i + 1}: this student field is not available.")
                if sf in used:
                    raise UserError(f"'{STUDENT_FIELDS[sf]['label']}' is added twice.")
                used.add(sf)
                meta = STUDENT_FIELDS[sf]
                options = []
                for o in f.get("options") or []:
                    o = re.sub(r"\s+", " ", str(o or "")).strip()[:60]
                    if o and o not in options:
                        options.append(o)
                if len(options) == 1:
                    raise UserError(f"'{meta['label']}': give at least two choices, or none (then parents write it).")
                if options and meta["kind"] != "text":
                    raise UserError(f"'{meta['label']}' is written as a number; it cannot have choices.")
                ftype = "select" if options else {"number": "number", "digits": "digits"}.get(meta["kind"], "text")
                out.append({"key": sf, "student_field": sf, "label": meta["label"], "type": ftype,
                            "options": options[:8], "required": bool(f.get("required")),
                            **({"length": meta["length"]} if meta.get("length") else {})})
                continue
            label = re.sub(r"\s+", " ", str(f.get("label") or "")).strip()[:80]
            if len(label) < 2:
                raise UserError(f"Please type the question for extra question {i + 1}.")
            ftype = f.get("type") if f.get("type") in CUSTOM_TYPES else "text"
            key = str(f.get("key") or "")
            if not re.fullmatch(r"c_[a-z0-9]{4,12}", key) or key in used:
                key = "c_" + secrets.token_hex(3)
            used.add(key)
            options = []
            if ftype == "select":
                for o in f.get("options") or []:
                    o = re.sub(r"\s+", " ", str(o or "")).strip()[:60]
                    if o and o not in options:
                        options.append(o)
                if len(options) < 2:
                    raise UserError(f"'{label}': please give at least two choices.")
            out.append({"key": key, "label": label, "type": ftype, "options": options[:20],
                        "required": bool(f.get("required"))})
        from services.form_reader.layout import build_layout
        skipped = build_layout(out)["skipped"]
        if skipped:
            raise UserError("The printed application form (one A4 page) has no room for: " + ", ".join(skipped)
                            + ". Remove some extra questions, or give short ones (choices or short answers take half a row).")
        s["custom_fields"] = out
    return s


def enquiry_questions(settings):
    """The school's own extra questions asked on the enquiry (QR page / reception screen). Fields of the
    student record are NOT asked there: they are printed on the application form only."""
    return [cf for cf in settings["custom_fields"] if not cf.get("student_field")]


def form_config(settings):
    """What the enquiry form (QR page and reception screen) shows."""
    return {"fields": settings["fields"], "labels": OPTIONAL_FIELDS,
            "heard_from_options": settings["heard_from_options"], "custom_fields": enquiry_questions(settings)}


def clean_form_extras(settings, data):
    """Check the optional and school-defined fields. Returns (relation, aadhaar digits or None, extra dict)."""
    f = settings["fields"]

    def need(key, value):
        if f.get(key) == "required" and value in (None, ""):
            raise UserError(f"Please fill: {OPTIONAL_FIELDS[key]}.", field=key)
        return value if f.get(key) in ("optional", "required") else None

    relation = str(data.get("relation") or "").strip().upper() or None
    if relation and relation not in ("FATHER", "MOTHER", "GUARDIAN"):
        raise UserError("Please choose Father, Mother or Guardian.", field="relation")
    relation = need("relation", relation)
    aadhaar = need("aadhaar", clean_aadhaar(data.get("aadhaar")) if f.get("aadhaar") != "off" else None)

    extra = {}
    dob = need("dob", parse_date(data.get("dob"), "date of birth") if f.get("dob") != "off" else None)
    if dob:
        today = local_today()
        if dob > today or dob < today.replace(year=today.year - 25):
            raise UserError("Please check the date of birth.", field="dob")
        extra["dob"] = dob.isoformat()
    for key, n in (("previous_school", 120), ("address", 150)):
        v = need(key, re.sub(r"\s+", " ", str(data.get(key) or "")).strip()[:n] or None)
        if v:
            extra[key] = v
    heard = need("heard_from", str(data.get("heard_from") or "").strip() or None)
    if heard:
        if heard not in settings["heard_from_options"]:
            raise UserError("Please choose how you heard about us.", field="heard_from")
        extra["heard_from"] = heard
    email = need("email", str(data.get("email") or "").strip().lower()[:120] or None)
    if email:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email):
            raise UserError("Please check the email address.", field="email")
        extra["email"] = email

    answers = data.get("custom") if isinstance(data.get("custom"), dict) else {}
    custom = {}
    for cf in enquiry_questions(settings):
        raw = answers.get(cf["key"])
        v = re.sub(r"\s+", " ", str(raw if raw is not None else "")).strip()[:200]
        if not v:
            if cf["required"]:
                raise UserError(f"Please fill: {cf['label']}.", field=cf["key"])
            continue
        if cf["type"] == "number" and not re.fullmatch(r"-?\d+(\.\d+)?", v):
            raise UserError(f"'{cf['label']}' must be a number.", field=cf["key"])
        if cf["type"] == "date":
            v = parse_date(v, cf["label"]).isoformat()
        if cf["type"] == "select" and v not in cf["options"]:
            raise UserError(f"Please choose an answer for '{cf['label']}'.", field=cf["key"])
        custom[cf["key"]] = v
    if custom:
        extra["custom"] = custom
    return relation, aadhaar, extra


def _school_id_for(user, branch_id):
    return resolve_branch(user, branch_id).school_id


@bp.route("/api/enquiry/settings", methods=["GET"])
@token_required
def read_settings(current_user):
    from routes.enquiry_routes import can_see_module
    if not (can_see_module(current_user) or has_permission(current_user, PERM_COUNSEL, "read")):
        return _forbidden()
    branch = resolve_branch(current_user, request.args.get("branch_id"))
    s = get_settings(branch.school_id)
    from services.student_fields import catalog
    return jsonify({"settings": s, "labels": OPTIONAL_FIELDS, "student_fields": catalog(),
                    "can_edit": has_permission(current_user, PERM_SCHEMES, "write")})


@bp.route("/api/enquiry/settings", methods=["PUT"])
@token_required
def save_settings(current_user):
    if not has_permission(current_user, PERM_SCHEMES, "write"):
        return _forbidden()
    data = request.get_json(silent=True) or {}
    branch = resolve_branch(current_user, data.get("branch_id"))
    s = _clean_settings(data.get("settings") or {}, branch.school_id)
    row = EnquirySettings.query.filter_by(school_id=branch.school_id).first()
    if row is None:
        row = EnquirySettings(school_id=branch.school_id, data=s, created_by=current_user.user_id)
        db.session.add(row)
    else:
        row.data, row.updated_by = s, current_user.user_id
    db.session.commit()
    return jsonify({"message": "Settings saved.", "settings": s})


# --------------------------------------------------------------------------- reception QR
def _branch_qr(branch, create=True):
    qr = EnquiryBranchQR.query.filter_by(branch_id=branch.id).first()
    if qr is None and create:
        qr = EnquiryBranchQR(branch_id=branch.id, token=secrets.token_urlsafe(18), is_active=True)
        db.session.add(qr)
        db.session.commit()
    return qr


@bp.route("/api/enquiry/qr", methods=["GET"])
@token_required
def get_qr(current_user):
    if not (has_permission(current_user, PERM_SCHEMES, "read") or has_permission(current_user, PERM_ENQUIRY, "read")):
        return _forbidden()
    branch = resolve_branch(current_user, request.args.get("branch_id"))
    qr = _branch_qr(branch)
    from routes.enquiry_routes import print_header
    h = print_header(branch)  # school name, logo, address, phone for the printed poster
    return jsonify({"token": qr.token, "form_path": f"?enquire={qr.token}", "branch_name": branch.branch_name,
                    "is_active": bool(qr.is_active), "school_name": h.get("school_name"), "logo_url": h.get("logo_url"),
                    "address": h.get("address"), "phone": h.get("phone")})


@bp.route("/api/enquiry/qr/new", methods=["POST"])
@token_required
def new_qr(current_user):
    """Old printed QR codes stop working (e.g. someone shared a photo of it)."""
    if not has_permission(current_user, PERM_SCHEMES, "write"):
        return _forbidden()
    branch = resolve_branch(current_user, (request.get_json(silent=True) or {}).get("branch_id"))
    qr = _branch_qr(branch)
    qr.token, qr.is_active, qr.updated_by = secrets.token_urlsafe(18), True, current_user.user_id
    db.session.commit()
    return jsonify({"message": "New QR code made. Print it again; the old one no longer works.",
                    "token": qr.token, "form_path": f"?enquire={qr.token}"})


# --------------------------------------------------------------------------- assignment
def _is_counsellor(user, branch):
    if not user or not user.is_active or not has_permission(user, PERM_COUNSEL, "write"):
        return False
    from helpers import get_user_allowed_branches
    allowed = get_user_allowed_branches(user)
    return allowed["is_unlimited"] or branch.id in (allowed["ids"] or set())


def _loads(branch_id):
    rows = (db.session.query(EnquiryVisit.counsellor_id, func.count(EnquiryVisit.id))
            .filter(EnquiryVisit.branch_id == branch_id, EnquiryVisit.status.in_(("ASSIGNED", "IN_PROGRESS")),
                    EnquiryVisit.counsellor_id.isnot(None))
            .group_by(EnquiryVisit.counsellor_id).all())
    return dict(rows)


def _pick_counsellor(branch, settings):
    """A free counsellor: fewest parents now, then the one who got a parent longest ago."""
    rows = (CounsellorStatus.query.filter_by(branch_id=branch.id, state="AVAILABLE")
            .with_for_update().all())
    loads = _loads(branch.id)
    limit = settings["max_parents_per_counsellor"]
    best = None
    for cs in rows:
        if not _is_counsellor(cs.user, branch):
            continue
        load = loads.get(cs.user_id, 0)
        if load >= limit:
            continue
        key = (load, cs.last_assigned_at or _utcnow().replace(year=2000), cs.user_id)
        if best is None or key < best[0]:
            best = (key, cs)
    return best[1] if best else None


def _give_to(visit, cs):
    now = _utcnow()
    visit.counsellor_id, visit.status, visit.assigned_at = cs.user_id, "ASSIGNED", now
    cs.last_assigned_at = now
    e = visit.enquiry
    if e is not None and not e.counsellor_id:
        e.counsellor_id = cs.user_id  # the first counsellor keeps the credit


def _lock_waiting(branch):
    return (EnquiryVisit.query.filter_by(branch_id=branch.id, status="WAITING")
            .order_by(EnquiryVisit.arrived_at, EnquiryVisit.id).with_for_update().all())


def assign_waiting(branch):
    """Give waiting parents (oldest first) to free counsellors. Commits.
    Lock order: waiting visits, then counsellor rows (every caller keeps this order)."""
    settings = get_settings(branch.school_id)
    waiting = _lock_waiting(branch)
    for v in waiting:
        cs = _pick_counsellor(branch, settings)
        if cs is None:
            break
        _give_to(v, cs)
    db.session.commit()


def start_visit(e, branch, source, user_id=None):
    """The parent is at the school now. Re-uses a visit that is still open (scanned twice)."""
    open_visit = (EnquiryVisit.query.filter(EnquiryVisit.enquiry_id == e.id, EnquiryVisit.status.in_(ACTIVE_VISIT))
                  .order_by(EnquiryVisit.id.desc()).first())
    if open_visit:
        code = _visit_code(open_visit)
        if open_visit.public_key_hash != _hash(code):  # visit made before codes were fixed per visit
            open_visit.public_key_hash = _hash(code)
        db.session.commit()
        return open_visit, code
    n = db.session.query(func.count(EnquiryVisit.id)).filter(EnquiryVisit.enquiry_id == e.id).scalar() or 0
    purpose = "ENQUIRY" if n == 0 and e.status == "NEW" else ("SUBMIT_FORM" if e.status == "FORM_TAKEN" else "REVISIT")
    v = EnquiryVisit(school_id=e.school_id, branch_id=e.branch_id, enquiry_id=e.id, visit_no=n + 1,
                     purpose=purpose, source=source, status="WAITING", arrived_at=_utcnow(), created_by=user_id)
    v.enquiry = e
    db.session.add(v)
    db.session.flush()  # gives the id the code is made from
    code = _visit_code(v)
    v.public_key_hash = _hash(code)
    assign_waiting(branch)
    return v, code


def find_returning(branch, year, student_name, contact, aadhaar_fp):
    """Same child again: same Aadhaar, or same mobile + same student name (siblings get their own enquiry)."""
    from sqlalchemy import or_
    name = re.sub(r"\s+", " ", student_name or "").strip().lower()
    conds = [(Enquiry.contact == contact) & (func.lower(Enquiry.student_name) == name)]
    if aadhaar_fp:
        conds.append(Enquiry.aadhaar_hash == aadhaar_fp)
    return (Enquiry.query.filter(Enquiry.branch_id == branch.id, Enquiry.academic_year == year,
                                 Enquiry.status != "CANCELLED", or_(*conds))
            .order_by(Enquiry.id.desc()).first())


# --------------------------------------------------------------------------- serializers
def assign_on_refresh(branch):
    """assign_waiting for screens that only refresh (board, counsellor screen, parent's phone). If the database
    says two requests got in each other's way (deadlock / lock wait), the page still loads; the next refresh
    gives the waiting parents out."""
    from sqlalchemy.exc import OperationalError
    try:
        assign_waiting(branch)
    except OperationalError as ex:
        code = getattr(getattr(ex, "orig", None), "args", [None])[0]
        if code not in (1205, 1213):  # MySQL: lock wait timeout, deadlock
            raise
        db.session.rollback()


def visit_dict(v, names=None, counsellors=None):
    e = v.enquiry
    names = names or {}
    cs = (counsellors or {}).get(v.counsellor_id)
    waited_from = v.arrived_at if v.status == "WAITING" else (v.assigned_at if v.status == "ASSIGNED" else None)
    return {
        "id": v.id, "enquiry_id": v.enquiry_id, "visit_no": v.visit_no, "purpose": v.purpose, "source": v.source,
        "status": v.status, "outcome": v.outcome, "note": v.note,
        "arrived_at": _iso_local(v.arrived_at), "assigned_at": _iso_local(v.assigned_at),
        "started_at": _iso_local(v.started_at), "finished_at": _iso_local(v.finished_at),
        "counsellor_id": v.counsellor_id, "counsellor": names.get(v.counsellor_id),
        "desk": cs.desk if cs else None,
        "waiting_minutes": _minutes_since(waited_from) if waited_from else 0,
        "enquiry_no": e.enquiry_no if e else None, "student_name": e.student_name if e else None,
        "guardian_name": e.guardian_name if e else None, "class_name": e.class_name if e else None,
        "contact": e.contact if e else None, "enquiry_status": e.status if e else None,
        "owner_id": e.counsellor_id if e else None, "owner": names.get(e.counsellor_id) if e else None,
        "form_no": e.form_no if e else None,
    }


def _names_for(visits):
    ids = set()
    for v in visits:
        ids.add(v.counsellor_id)
        if v.enquiry:
            ids.add(v.enquiry.counsellor_id)
    return _user_names(ids)


def _counsellor_rows(branch_id):
    return {c.user_id: c for c in CounsellorStatus.query.filter_by(branch_id=branch_id).all()}


# --------------------------------------------------------------------------- parent side (QR, no login)
def _branch_by_qr(token):
    if not token or len(token) > 60:
        raise UserError("This QR code is not correct. Please ask at the reception.", status=404)
    qr = EnquiryBranchQR.query.filter_by(token=token, is_active=True).first()
    branch = db.session.get(Branch, qr.branch_id) if qr else None
    if not branch or not branch.is_active:
        raise UserError("This QR code no longer works. Please ask at the reception.", status=404)
    return branch


def _header(branch):
    school = db.session.get(School, branch.school_id) if branch.school_id else None
    return {"school_name": school.school_name if school else None, "logo_url": school.logo_url if school else None,
            "branch_name": branch.branch_name}


def _public_visit(v, show_no=False):
    """show_no: the enquiry number is sent only in the answer to a NEW enquiry made on the QR page. A
    "returning parent" is matched on mobile + child's name, which someone else may also know."""
    e = v.enquiry
    names = _user_names([v.counsellor_id])
    cs = CounsellorStatus.query.filter_by(user_id=v.counsellor_id, branch_id=v.branch_id).first() if v.counsellor_id else None
    ahead = 0
    if v.status == "WAITING":
        ahead = EnquiryVisit.query.filter(EnquiryVisit.branch_id == v.branch_id, EnquiryVisit.status == "WAITING",
                                          EnquiryVisit.arrived_at < v.arrived_at).count()
    return {"status": v.status, "enquiry_no": e.enquiry_no if (show_no and e) else None,
            "student_first_name": (e.student_name.split(" ")[0] if e else None),
            "counsellor": names.get(v.counsellor_id), "desk": cs.desk if cs else None, "ahead": ahead,
            "purpose": v.purpose}


@bp.route("/api/public/enquire/<token>", methods=["GET"])
@limiter.limit("30 per minute")
def public_form(token):
    branch = _branch_by_qr(token)
    years = active_years()
    s = get_settings(branch.school_id)
    return jsonify({**_header(branch), "classes": branch_classes(branch),
                    "academic_year": years[0] if years else None, **form_config(s)})


@bp.route("/api/public/enquire/<token>", methods=["POST"])
@limiter.limit("6 per minute;40 per hour")
def public_submit(token):
    branch = _branch_by_qr(token)
    data = request.get_json(silent=True) or {}
    if str(data.get("website") or "").strip():  # hidden field only robots fill
        raise UserError("Please ask at the reception.", status=400)
    years = active_years()
    if not years:
        raise UserError("Admissions are not open yet. Please ask at the reception.", status=409)
    year = years[0]["code"]
    student_name = clean_name(data.get("student_name"), "student name")
    guardian_name = clean_name(data.get("guardian_name"), "parent name")
    class_name = str(data.get("class_name") or "").strip()
    if class_name not in branch_classes(branch):
        raise UserError("Please choose the class.", field="class_name")
    contact = clean_phone(data.get("contact"))
    s = get_settings(branch.school_id)
    relation, aadhaar, extra = clean_form_extras(s, data)

    from routes.enquiry_routes import aadhaar_fingerprint, make_enquiry
    fp = aadhaar_fingerprint(aadhaar) if aadhaar else None
    e = find_returning(branch, year, student_name, contact, fp)
    if e is not None and e.status == "ADMITTED":
        # Already a student: a counsellor could not do anything for this visit
        raise UserError("This student is already admitted. Please ask at the reception.", status=409, code="admitted")
    returning = e is not None
    if e is None:
        e = make_enquiry(branch, year, student_name=student_name, guardian_name=guardian_name, class_name=class_name,
                         contact=contact, aadhaar=aadhaar, student_type="NEW", user_id=None, source="QR",
                         relation=relation, extra=extra)
    v, code = start_visit(e, branch, "QR")
    return jsonify({**_header(branch), "returning": returning, "visit_code": code,
                    "visit": _public_visit(v, show_no=not returning),
                    "message": ("Welcome back! Please wait, a counsellor will meet you." if returning
                                else f"Thank you! Your enquiry number is {e.enquiry_no}.")}), 201


@bp.route("/api/public/enquire/visit/<code>", methods=["GET"])
@limiter.limit("60 per minute")
def public_visit(code):
    """The parent's phone checks who to meet (refreshes while waiting)."""
    if not code or len(code) > 60:
        raise UserError("Not found.", status=404)
    v = EnquiryVisit.query.filter_by(public_key_hash=_hash(code)).first()
    lo, _ = local_day_bounds_utc(local_today(), local_today())
    if not v or v.arrived_at < lo:
        raise UserError("This visit is over. Please ask at the reception.", status=404)
    branch = db.session.get(Branch, v.branch_id)
    if v.status == "WAITING":
        assign_on_refresh(branch)
    return jsonify({**_header(branch), "visit": _public_visit(v)})


# --------------------------------------------------------------------------- counsellor screen
def _counsellor_branch(user, raw):
    branch = resolve_branch(user, raw)
    if not has_permission(user, PERM_COUNSEL, "read"):
        raise UserError("You do not have access to this. Ask your school admin.", status=403)
    return branch


def _fee_dict(fc, names=None):
    if not fc:
        return None
    names = names or {}
    return {"id": fc.id, "enquiry_id": fc.enquiry_id, "amount": float(fc.amount), "payment_mode": fc.payment_mode,
            "transaction_ref": fc.transaction_ref, "status": fc.status, "receipt_no": fc.receipt_no,
            "collected_by": names.get(fc.collected_by), "collected_by_id": fc.collected_by,
            "collected_at": _iso_local(fc.collected_at), "receipted_at": _iso_local(fc.receipted_at)}


@bp.route("/api/enquiry/counsel/me", methods=["GET"])
@token_required
def counsellor_me(current_user):
    branch = _counsellor_branch(current_user, request.args.get("branch_id"))
    assign_on_refresh(branch)
    cs = CounsellorStatus.query.filter_by(user_id=current_user.user_id, branch_id=branch.id).first()
    queue = (EnquiryVisit.query.filter(EnquiryVisit.counsellor_id == current_user.user_id,
                                       EnquiryVisit.branch_id == branch.id,
                                       EnquiryVisit.status.in_(("ASSIGNED", "IN_PROGRESS")))
             .order_by(EnquiryVisit.assigned_at, EnquiryVisit.id).all())
    lo, hi = local_day_bounds_utc(local_today(), local_today())
    done_today = EnquiryVisit.query.filter(EnquiryVisit.counsellor_id == current_user.user_id,
                                           EnquiryVisit.status == "DONE", EnquiryVisit.finished_at >= lo,
                                           EnquiryVisit.finished_at < hi).count()
    held = (db.session.query(func.count(EnquiryFeeCollection.id), func.coalesce(func.sum(EnquiryFeeCollection.amount), 0))
            .filter(EnquiryFeeCollection.collected_by == current_user.user_id,
                    EnquiryFeeCollection.branch_id == branch.id, EnquiryFeeCollection.status == "HELD").one())
    waiting = EnquiryVisit.query.filter_by(branch_id=branch.id, status="WAITING").count()
    names = _names_for(queue)
    counsellors = _counsellor_rows(branch.id)
    fees = {f.enquiry_id: f for f in EnquiryFeeCollection.query.filter(
        EnquiryFeeCollection.enquiry_id.in_([v.enquiry_id for v in queue] or [0])).all()}
    s = get_settings(branch.school_id)
    return jsonify({
        "state": cs.state if cs else "AWAY", "desk": cs.desk if cs else "",
        "can_take": _is_counsellor(current_user, branch),
        "queue": [{**visit_dict(v, names, counsellors), "fee": _fee_dict(fees.get(v.enquiry_id))} for v in queue],
        "done_today": done_today, "waiting_in_branch": waiting,
        "fees_held": {"count": int(held[0] or 0), "amount": float(held[1] or 0)},
        "settings": {"application_fee": s["application_fee"], "form_return_days": s["form_return_days"]},
        "today": local_today().isoformat(),
        "reject_reasons": option_labels(branch.school_id, "REJECT_REASON") + [OTHER_REASON],
        "call_results": option_labels(branch.school_id, "CALL_RESULT"),
    })


@bp.route("/api/enquiry/counsel/state", methods=["POST"])
@token_required
def counsellor_state(current_user):
    data = request.get_json(silent=True) or {}
    branch = resolve_branch(current_user, data.get("branch_id"))
    if not _is_counsellor(current_user, branch):
        return _forbidden()
    state = data.get("state")
    if state not in ("AVAILABLE", "AWAY"):
        raise UserError("Please choose Available or Away.")
    desk = re.sub(r"\s+", " ", str(data.get("desk") or "")).strip()[:50] or None
    # Lock in the same order as assign_waiting (visits, then counsellor rows): opposite orders can deadlock
    _lock_waiting(branch)
    cs = CounsellorStatus.query.filter_by(user_id=current_user.user_id, branch_id=branch.id).with_for_update().first()
    if cs is None:
        cs = CounsellorStatus(user_id=current_user.user_id, branch_id=branch.id, created_by=current_user.user_id)
        db.session.add(cs)
    if cs.state != state:
        cs.state_changed_at = _utcnow()
    cs.state, cs.desk, cs.updated_by = state, desk if "desk" in data else cs.desk, current_user.user_id
    released = 0
    if state == "AWAY":
        # Parents given to me but not started go back to the queue for the others
        for v in EnquiryVisit.query.filter_by(counsellor_id=current_user.user_id, branch_id=branch.id,
                                              status="ASSIGNED").all():
            v.status, v.counsellor_id, v.assigned_at = "WAITING", None, None
            released += 1
    db.session.flush()
    assign_waiting(branch)
    msg = "You are available. New parents will come to you." if state == "AVAILABLE" else \
        "You are away. No new parents will come to you." + (f" {released} waiting parent(s) given to others." if released else "")
    return jsonify({"message": msg, "state": state, "desk": cs.desk})


def _visit_for_action(user, visit_id, allow_reception=False):
    v = EnquiryVisit.query.filter_by(id=visit_id).with_for_update().first()
    if not v:
        raise UserError("This visit was not found. Refresh the page.", status=404)
    branch = resolve_branch(user, v.branch_id)  # ownership check
    mine = v.counsellor_id == user.user_id and has_permission(user, PERM_COUNSEL, "write")
    admin = has_permission(user, PERM_SCHEMES, "write")
    reception = allow_reception and has_permission(user, PERM_ENQUIRY, "write")
    if not (mine or admin or reception):
        raise UserError("This parent is with another counsellor.", status=403)
    return v, branch


def _talking_with_other(v):
    """The counsellor is already counselling another parent (only one at a time)."""
    return (EnquiryVisit.query.filter(EnquiryVisit.counsellor_id == v.counsellor_id, EnquiryVisit.status == "IN_PROGRESS",
                                      EnquiryVisit.id != v.id).first() if v.counsellor_id else None)


def _one_at_a_time(v):
    other = _talking_with_other(v)
    if other:
        name = other.enquiry.student_name if other.enquiry else "the current parent"
        raise UserError(f"Finish {name} first. You can talk to one parent at a time.", status=409)


@bp.route("/api/enquiry/visits/<int:visit_id>/start", methods=["POST"])
@token_required
def start_counselling(current_user, visit_id):
    v, _ = _visit_for_action(current_user, visit_id)
    if v.status != "ASSIGNED":
        raise UserError("This parent is not waiting for you.", status=409)
    _one_at_a_time(v)
    v.status, v.started_at, v.updated_by = "IN_PROGRESS", _utcnow(), current_user.user_id
    db.session.commit()
    return jsonify({"message": "Started.", "visit": visit_dict(v, _names_for([v]))})


def _clean_fee(data, settings, required):
    """Application fee given by the parent now. Returns dict or None."""
    raw = data.get("fee_amount")
    if raw in (None, ""):
        if required:  # money: never assumed, the counsellor types what was received
            raise UserError("Please type the application fee received.", field="fee_amount")
        return None
    try:
        amount = Decimal(str(raw))
    except InvalidOperation:
        raise UserError("Please type the fee as a number.", field="fee_amount")
    if amount < 0 or amount > 100000:
        raise UserError("Please check the fee amount.", field="fee_amount")
    if required and amount <= 0:
        raise UserError("Please type the application fee received.", field="fee_amount")
    if amount == 0:
        return None
    mode = data.get("payment_mode") or "Cash"
    if mode not in PAYMENT_MODES:
        raise UserError("Please choose how the fee was paid.", field="payment_mode")
    ref = re.sub(r"\s+", " ", str(data.get("transaction_ref") or "")).strip()[:100] or None
    if mode in ("UPI", "Card", "Cheque") and not ref:
        raise UserError("Please type the UPI / card / cheque reference number.", field="transaction_ref")
    return {"amount": amount.quantize(Decimal("0.01")), "payment_mode": mode, "transaction_ref": ref}


def _paper_application(e, user):
    """The parent filled the printed form: it waits in 'Admission forms' to be entered as a new student."""
    a = AdmissionApplication.query.filter_by(enquiry_id=e.id).first()
    now = _utcnow()
    if a and a.status == "ADMITTED":
        raise UserError("This student is already admitted.", status=409)
    if a is None:
        a = AdmissionApplication(enquiry_id=e.id, branch_id=e.branch_id, school_id=e.school_id, created_by=user.user_id,
                                 send_count=0, token_hash=_hash(secrets.token_urlsafe(32)),
                                 expires_at=now + timedelta(days=365),
                                 data={"first_name": e.student_name.split(" ")[0],
                                       "last_name": " ".join(e.student_name.split(" ")[1:]),
                                       ("Motherfirstname" if e.relation == "MOTHER" else "Fatherfirstname"): e.guardian_name,
                                       "phone": e.contact,
                                       ("SecondaryPhone" if e.relation == "MOTHER" else "FatherPhone"): e.contact})
        db.session.add(a)
    a.status, a.channel, a.submitted_at, a.updated_by = "SUBMITTED", "PAPER", now, user.user_id
    return a


FORM_OUTCOMES = ("FORM_TAKEN", "FORM_FILLED", "FORM_SUBMITTED")


def form_fee_due(e, settings):
    fee_row = EnquiryFeeCollection.query.filter_by(enquiry_id=e.id).first()
    return settings["application_fee"] > 0 and (fee_row is None or fee_row.status == "RETURNED"), fee_row


def apply_form_result(e, outcome, data, user, settings):
    """Application form taken (bring it back later) or submitted (filled form received, whether or not
    it was taken before). Used by the counsellor screen and by a call update. Returns the message."""
    from routes.enquiry_routes import ensure_form_no
    today, now = local_today(), _utcnow()
    fee_due, fee_row = form_fee_due(e, settings)
    form_no = ensure_form_no(e)  # given by the ERP; the same number if the form was printed before
    fee = _clean_fee(data, settings, required=fee_due)
    if fee:
        if fee_row is None:
            fee_row = EnquiryFeeCollection(school_id=e.school_id, branch_id=e.branch_id, enquiry_id=e.id,
                                           created_by=user.user_id)
            db.session.add(fee_row)
        elif fee_row.status == "RECEIPTED":
            raise UserError("The application fee is already receipted.", status=409)
        fee_row.amount, fee_row.payment_mode, fee_row.transaction_ref = fee["amount"], fee["payment_mode"], fee["transaction_ref"]
        fee_row.collected_by, fee_row.collected_at, fee_row.status = user.user_id, now, "HELD"
    e.form_taken_at = e.form_taken_at or now
    e.status, e.next_call_slot = "FORM_TAKEN", None
    e.closed_at = e.close_reason = None
    if outcome == "FORM_TAKEN":
        expected = parse_date(data.get("expected_date"), "date") or today + timedelta(days=settings["form_return_days"])
        if expected < today or expected > today + timedelta(days=120):
            raise UserError("Please choose when the parent will bring the form (within 4 months).", field="expected_date")
        e.form_expected_date = expected
        e.next_follow_up_date = expected + timedelta(days=1)  # call if the form has not come back by then
        message = f"Form {form_no} given. We will remind you if it is not back by {expected.strftime('%d %b')}."
    else:
        _paper_application(e, user)
        e.form_expected_date, e.next_follow_up_date = None, None
        message = f"Form {form_no} received. It is in 'Admission forms' to be entered as a new student."
    if fee:
        message += f" Fee Rs {fee['amount']:,.0f} is with {user.username} until the receipt is made."
    return message


@bp.route("/api/enquiry/<int:enquiry_id>/form-status", methods=["GET"])
@token_required
def form_status(current_user, enquiry_id):
    """What the 'form taken / submitted' choice needs: is a fee to be collected, the form number."""
    from routes.enquiry_routes import PERM_FOLLOWUP
    if not any(has_permission(current_user, p, "read") for p in (PERM_ENQUIRY, PERM_FOLLOWUP, PERM_COUNSEL)):
        return _forbidden()
    e = db.session.get(Enquiry, enquiry_id)
    if not e:
        raise UserError("This enquiry was not found.", status=404)
    branch = resolve_branch(current_user, e.branch_id)
    s = get_settings(branch.school_id)
    due, fee_row = form_fee_due(e, s)
    return jsonify({"form_no": e.form_no, "form_taken": bool(e.form_taken_at), "fee_due": due,
                    "application_fee": s["application_fee"], "form_return_days": s["form_return_days"],
                    "fee": _fee_dict(fee_row, _user_names([fee_row.collected_by])) if fee_row else None,
                    "today": local_today().isoformat()})


@bp.route("/api/enquiry/visits/<int:visit_id>/finish", methods=["POST"])
@token_required
def finish_counselling(current_user, visit_id):
    v, branch = _visit_for_action(current_user, visit_id)
    if v.status not in ("ASSIGNED", "IN_PROGRESS"):
        raise UserError("This visit is already finished.", status=409)
    if v.status == "ASSIGNED":
        _one_at_a_time(v)  # finishing without Start is fine, but not while talking to someone else
    e = Enquiry.query.filter_by(id=v.enquiry_id).with_for_update().first()
    if e.status == "CANCELLED":
        raise UserError("This enquiry is cancelled.", status=409)
    if e.status == "ADMITTED":
        raise UserError("This student is already admitted.", status=409)

    data = request.get_json(silent=True) or {}
    outcome = data.get("outcome")
    s = get_settings(branch.school_id)
    today = local_today()
    now = _utcnow()
    note = re.sub(r"\s+", " ", str(data.get("note") or "")).strip()[:500] or None
    message = "Saved."

    if outcome in FORM_OUTCOMES:
        message = apply_form_result(e, outcome, data, current_user, s)
    elif outcome == "FOLLOW_UP":
        next_date = parse_date(data.get("next_call_date"), "date") or today + timedelta(days=1)
        if next_date < today or next_date > today + timedelta(days=366):
            raise UserError("Please choose when to call (within one year).", field="next_call_date")
        slot = data.get("next_call_slot") or None
        if slot is not None and slot not in SLOTS:
            raise UserError("Please choose Morning, Afternoon or Evening.", field="next_call_slot")
        reason = re.sub(r"\s+", " ", str(data.get("reason") or "")).strip() or None
        if reason and reason not in option_labels(e.school_id, "CALL_RESULT"):
            raise UserError("Please choose what the parent said.", field="reason")
        note = "; ".join(p for p in (reason, note) if p) or None
        e.status = "FORM_TAKEN" if e.status == "FORM_TAKEN" else "FOLLOW_UP"
        e.next_follow_up_date, e.next_call_slot = next_date, slot
        e.closed_at = e.close_reason = None
        message = f"Saved. Follow-up call on {next_date.strftime('%d %b')}."
    elif outcome == "DECLINED":
        reason = re.sub(r"\s+", " ", str(data.get("reason") or "")).strip()
        if reason not in option_labels(e.school_id, "REJECT_REASON") + [OTHER_REASON]:
            raise UserError("Please choose the reason.", field="reason")
        if reason == OTHER_REASON and not note:
            raise UserError("Please write the reason.", field="note")
        e.status, e.next_follow_up_date, e.next_call_slot = "CLOSED", None, None
        e.closed_at, e.close_reason = now, (note if reason == OTHER_REASON else reason)[:150]
        message = "Saved. If the parent comes back for a form, scan the QR again or use 'Parent came again'."
    else:
        raise UserError("Please choose the result of the counselling.", field="outcome")

    student_type = data.get("student_type")
    if student_type in ("NEW", "OLD"):
        e.student_type = student_type
    e.updated_by = current_user.user_id
    v.status, v.outcome, v.note = "DONE", outcome, note
    v.started_at = v.started_at or now
    v.finished_at, v.updated_by = now, current_user.user_id
    db.session.flush()
    assign_waiting(branch)
    return jsonify({"message": message, "visit": visit_dict(v, _names_for([v])), "enquiry_status": e.status})


@bp.route("/api/enquiry/visits/<int:visit_id>/left", methods=["POST"])
@token_required
def parent_left(current_user, visit_id):
    v, branch = _visit_for_action(current_user, visit_id, allow_reception=True)
    if v.status not in ACTIVE_VISIT:
        raise UserError("This visit is already finished.", status=409)
    v.status, v.finished_at, v.updated_by = "LEFT", _utcnow(), current_user.user_id
    db.session.flush()
    assign_waiting(branch)
    return jsonify({"message": "Marked as left. The enquiry stays in the calls list."})


@bp.route("/api/enquiry/visits/<int:visit_id>/assign", methods=["POST"])
@token_required
def reassign_visit(current_user, visit_id):
    """Reception / admin gives the parent to a chosen counsellor."""
    v, branch = _visit_for_action(current_user, visit_id, allow_reception=True)
    if v.status not in ("WAITING", "ASSIGNED"):
        raise UserError("Counselling has already started or finished.", status=409)
    uid = (request.get_json(silent=True) or {}).get("counsellor_id")
    user = db.session.get(User, int(uid)) if str(uid or "").isdigit() else None
    if not _is_counsellor(user, branch):
        raise UserError("Please choose a counsellor of this branch.", field="counsellor_id")
    cs = CounsellorStatus.query.filter_by(user_id=user.user_id, branch_id=branch.id).first()
    if cs is None:
        cs = CounsellorStatus(user_id=user.user_id, branch_id=branch.id, state="AWAY", created_by=current_user.user_id)
        db.session.add(cs)
    v.enquiry = v.enquiry or db.session.get(Enquiry, v.enquiry_id)
    _give_to(v, cs)
    v.updated_by = current_user.user_id
    db.session.commit()
    return jsonify({"message": f"Given to {user.username}.", "visit": visit_dict(v, _names_for([v]))})


@bp.route("/api/enquiry/<int:enquiry_id>/visit", methods=["POST"])
@token_required
def parent_came_again(current_user, enquiry_id):
    """Reception: the parent is here again (to submit the form, take a form, or talk). No new enquiry."""
    if not (has_permission(current_user, PERM_ENQUIRY, "write") or has_permission(current_user, PERM_COUNSEL, "write")):
        return _forbidden()
    e = db.session.get(Enquiry, enquiry_id)
    if not e:
        raise UserError("This enquiry was not found.", status=404)
    branch = resolve_branch(current_user, e.branch_id)
    if e.status == "CANCELLED":
        raise UserError("This enquiry is cancelled. Restore it first.", status=409)
    if e.status == "ADMITTED":
        raise UserError("This student is already admitted.", status=409)
    v, _ = start_visit(e, branch, "RECEPTION", current_user.user_id)
    who = _user_names([v.counsellor_id]).get(v.counsellor_id)
    return jsonify({"message": f"Sent to {who}." if who else "Waiting for a free counsellor.",
                    "visit": visit_dict(v, _names_for([v]), _counsellor_rows(branch.id))}), 201


# --------------------------------------------------------------------------- visitors board (reception / principal)
def long_waits(branch, settings=None):
    settings = settings or get_settings(branch.school_id)
    limit = settings["wait_alert_minutes"]
    rows = (EnquiryVisit.query.filter(EnquiryVisit.branch_id == branch.id,
                                      EnquiryVisit.status.in_(("WAITING", "ASSIGNED")))
            .order_by(EnquiryVisit.arrived_at).all())
    names = _names_for(rows)
    out = []
    for v in rows:
        d = visit_dict(v, names)
        if d["waiting_minutes"] >= limit:
            out.append(d)
    return out


@bp.route("/api/enquiry/visits/board", methods=["GET"])
@token_required
def visitors_board(current_user):
    if not (has_permission(current_user, PERM_ENQUIRY, "read") or has_permission(current_user, PERM_DASHBOARD, "read")):
        return _forbidden()
    branch = resolve_branch(current_user, request.args.get("branch_id"))
    assign_on_refresh(branch)
    s = get_settings(branch.school_id)
    lo, hi = local_day_bounds_utc(local_today(), local_today())
    # Today's visits, plus anyone still open from an earlier day
    rows = (EnquiryVisit.query.filter(EnquiryVisit.branch_id == branch.id)
            .filter(((EnquiryVisit.arrived_at >= lo) & (EnquiryVisit.arrived_at < hi)) | EnquiryVisit.status.in_(ACTIVE_VISIT))
            .order_by(EnquiryVisit.arrived_at.desc()).limit(300).all())
    counsellors = _counsellor_rows(branch.id)
    loads = _loads(branch.id)
    names = _names_for(rows)
    names.update(_user_names(counsellors.keys()))
    visits = [visit_dict(v, names, counsellors) for v in rows]
    for d in visits:
        d["too_long"] = d["status"] in ("WAITING", "ASSIGNED") and d["waiting_minutes"] >= s["wait_alert_minutes"]
    people = []
    for uid, cs in counsellors.items():
        if not _is_counsellor(cs.user, branch):
            continue
        people.append({"user_id": uid, "name": names.get(uid), "state": cs.state, "desk": cs.desk,
                       "with_parents": loads.get(uid, 0)})
    people.sort(key=lambda p: (p["state"] != "AVAILABLE", p["name"] or ""))
    counts = {k: sum(1 for d in visits if d["status"] == k) for k in ("WAITING", "ASSIGNED", "IN_PROGRESS", "DONE", "LEFT")}
    return jsonify({"visits": visits, "counsellors": people, "counts": counts,
                    "wait_alert_minutes": s["wait_alert_minutes"],
                    "can_manage": has_permission(current_user, PERM_ENQUIRY, "write")})


# --------------------------------------------------------------------------- application fee
@bp.route("/api/enquiry/fee-collections", methods=["GET"])
@token_required
def fee_collections(current_user):
    branch = resolve_branch(current_user, request.args.get("branch_id"))
    see_all = has_permission(current_user, PERM_DASHBOARD, "read") or has_permission(current_user, PERM_SCHEMES, "read")
    if not (see_all or has_permission(current_user, PERM_COUNSEL, "read")):
        return _forbidden()
    q = EnquiryFeeCollection.query.filter_by(branch_id=branch.id)
    if not see_all:
        q = q.filter(EnquiryFeeCollection.collected_by == current_user.user_id)
    status = request.args.get("status") or "HELD"
    if status in ("HELD", "RECEIPTED", "RETURNED"):
        q = q.filter(EnquiryFeeCollection.status == status)
    rows = q.order_by(EnquiryFeeCollection.collected_at.desc()).limit(500).all()
    names = _user_names([r.collected_by for r in rows])
    enq = {e.id: e for e in Enquiry.query.filter(Enquiry.id.in_([r.enquiry_id for r in rows] or [0])).all()}
    by_person = {}
    for r in rows:
        p = by_person.setdefault(r.collected_by, {"name": names.get(r.collected_by) or "Unknown", "count": 0, "amount": 0.0})
        p["count"] += 1
        p["amount"] += float(r.amount)
    return jsonify({
        "collections": [{**_fee_dict(r, names), "enquiry_no": enq[r.enquiry_id].enquiry_no if r.enquiry_id in enq else None,
                         "student_name": enq[r.enquiry_id].student_name if r.enquiry_id in enq else None,
                         "form_no": enq[r.enquiry_id].form_no if r.enquiry_id in enq else None} for r in rows],
        "by_counsellor": sorted(by_person.values(), key=lambda p: -p["amount"]),
        "total": sum(p["amount"] for p in by_person.values()),
    })


@bp.route("/api/enquiry/fee-collections/<int:fee_id>/return", methods=["POST"])
@token_required
def return_fee(current_user, fee_id):
    """The application fee was given back to the parent (admin only)."""
    if not has_permission(current_user, PERM_SCHEMES, "write"):
        return _forbidden()
    fc = db.session.get(EnquiryFeeCollection, fee_id)
    if not fc:
        raise UserError("Not found.", status=404)
    resolve_branch(current_user, fc.branch_id)
    if fc.status != "HELD":
        raise UserError("Only a fee that is not receipted yet can be marked as returned.", status=409)
    note = re.sub(r"\s+", " ", str((request.get_json(silent=True) or {}).get("note") or "")).strip()[:200]
    if not note:
        raise UserError("Please write why the fee was returned.", field="note")
    fc.status, fc.note, fc.updated_by = "RETURNED", note, current_user.user_id
    db.session.commit()
    return jsonify({"message": "Marked as returned to the parent."})


def issue_application_fee_receipt(e, student, user):
    """
    After the student is created: turn the held application fee into a real Fees receipt
    (collected by the counsellor). Returns a short note for the screen, or None if there is no fee.
    Never raises: the admission must not fail because of the receipt.
    """
    fc = EnquiryFeeCollection.query.filter_by(enquiry_id=e.id, status="HELD").first()
    if not fc:
        return None
    s = get_settings(e.school_id)
    year = student.academic_year or e.academic_year
    branch = db.session.get(Branch, e.branch_id)
    ft = None
    if s["application_fee_type"]:
        ft = (FeeType.query.filter(func.lower(FeeType.feetype) == s["application_fee_type"].lower(),
                                   FeeType.academic_year == year,
                                   FeeType.branch.in_([branch.branch_name, "All"]))
              .order_by(FeeType.branch == "All").first())
    if not ft:
        return (f"Application fee Rs {float(fc.amount):,.0f} is still with the counsellor: set the application fee "
                f"type for {year} in Enquiry settings, then make the receipt from Fees.")
    try:
        from services.sequence_service import SequenceService
        with db.session.begin_nested():
            amount = Decimal(fc.amount)
            sf = (StudentFee.query.filter_by(student_id=student.student_id, fee_type_id=ft.id, academic_year=year,
                                             is_active=True).filter(StudentFee.due_amount > 0).first())
            if sf is None:
                sf = StudentFee(student_id=student.student_id, fee_type_id=ft.id, academic_year=year,
                                month=None, total_fee=amount, paid_amount=0, due_amount=amount, concession=0,
                                status="Pending", is_active=True, school_id=student.school_id or e.school_id,
                                branch_id=e.branch_id)
                db.session.add(sf)
                db.session.flush()
            pay = min(amount, Decimal(sf.due_amount or amount))
            sf.paid_amount = Decimal(sf.paid_amount or 0) + pay
            sf.due_amount = max(Decimal(0), Decimal(sf.total_fee or 0) - sf.paid_amount - Decimal(sf.concession or 0))
            sf.status = "Paid" if sf.due_amount <= 0 else "Partial"
            ay_id = SequenceService.resolve_academic_year_id(year)
            receipt_no = SequenceService.generate_receipt_number(e.branch_id, ay_id, include_prefix=False)
            collector = db.session.get(User, fc.collected_by) if fc.collected_by else None
            paid_on = fc.collected_at.date()
            db.session.add(FeePayment(
                receipt_no=receipt_no, branch=student.branch or branch.branch_name, branch_id=e.branch_id,
                location=student.location or get_default_location(), academic_year=year, school_id=e.school_id,
                student_id=student.student_id, class_name=student.clazz or e.class_name, section=student.section,
                installment_name=sf.month or "One-Time", fee_type=ft.feetype, gross_amount=sf.total_fee,
                concession_amount=0, net_payable=sf.total_fee, amount_paid=pay, due_amount=sf.due_amount,
                payment_mode=fc.payment_mode, transaction_ref=fc.transaction_ref, payment_date=paid_on,
                payment_month=paid_on.month, payment_year=paid_on.year, note="Application form",
                TransactionDetails=fc.transaction_ref, collected_by=fc.collected_by,
                collected_by_name=collector.username if collector else user.username, created_by=user.user_id))
            fc.status, fc.receipt_no, fc.receipted_at = "RECEIPTED", receipt_no, _utcnow()
            fc.receipted_by, fc.student_id, fc.updated_by = user.user_id, student.student_id, user.user_id
        return f"Application fee receipt {receipt_no} made (Rs {float(pay):,.0f})."
    except Exception as ex:  # keep the admission; the fee stays HELD and shows on the dashboard
        from flask import current_app
        current_app.logger.warning("Application fee receipt failed for enquiry %s: %s", e.id, ex)
        return "The application fee receipt could not be made; make it from Fees."
