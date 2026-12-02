"""
Box-style paper application form: print it, then read the filled paper from a photo or scan.

  POST /api/enquiry/<id>/form-paper      make a printed paper (its layout is kept; QR = EDX-APP:<print id>)
  POST /api/enquiry/form-scan            read a photo / scan -> values + how sure, for the person to check
  POST /api/enquiry/form-scan/save       save the checked values as the paper admission form
                                         (then Admission forms -> Check and add student, as before)

Reading happens on this server only (services/form_reader). Nothing is sent anywhere.
"""
import re
from datetime import date

from flask import Blueprint, current_app, jsonify, request

from enquiry_models import ApplicationFormPrint, Enquiry
from extensions import db, get_now, limiter
from helpers import has_permission, token_required
from routes.enquiry_counselling_routes import PERM_COUNSEL, _paper_application, get_settings
from routes.enquiry_routes import PERM_ENQUIRY, UserError, clean_aadhaar, clean_name, clean_phone, resolve_branch
from services.form_reader import reader
from services.form_reader.layout import build_layout

bp = Blueprint("application_scan_routes", __name__)

PERM_CREATE_STUDENT = "administration.student.create-student"
MAX_PHOTO = 15 * 1024 * 1024


from routes.enquiry_routes import register_database_errors  # noqa: E402
register_database_errors(bp)

@bp.errorhandler(UserError)
def _user_error(e):
    return jsonify({"error": e.message, **e.extra}), e.status


def _forbidden():
    return jsonify({"error": "You do not have access to this. Ask your school admin."}), 403


def _can_use(user):
    return any(has_permission(user, p, "write") for p in (PERM_ENQUIRY, PERM_COUNSEL, PERM_CREATE_STUDENT))


def _now():
    return get_now().replace(tzinfo=None)


@bp.route("/api/enquiry/<int:enquiry_id>/form-paper", methods=["POST"])
@token_required
def make_paper(current_user, enquiry_id):
    if not _can_use(current_user):
        return _forbidden()
    e = db.session.get(Enquiry, enquiry_id)
    if not e:
        raise UserError("This enquiry was not found.", status=404)
    resolve_branch(current_user, e.branch_id)
    if e.status in ("CANCELLED", "ADMITTED"):
        raise UserError("This enquiry is cancelled or already admitted.", status=409)
    from routes.enquiry_routes import ensure_form_no
    ensure_form_no(e)  # printed on the paper; printing again keeps the same number
    layout = build_layout(get_settings(e.school_id)["custom_fields"])
    p = ApplicationFormPrint(school_id=e.school_id, branch_id=e.branch_id, enquiry_id=e.id, layout=layout,
                             printed_at=_now(), created_by=current_user.user_id)
    db.session.add(p)
    db.session.commit()
    from routes.enquiry_routes import print_header
    header = print_header(e.branch) if e.branch else ((e.quote_snapshot or {}).get("header") or {})
    return jsonify({
        "print_id": p.id, "qr_text": f"EDX-APP:{p.id}", "layout": layout, "skipped": layout.get("skipped", []),
        "info": {"enquiry_no": e.enquiry_no, "form_no": e.form_no, "student_name": e.student_name,
                 "class_name": e.class_name, "academic_year": e.academic_year,
                 "school_name": header.get("school_name"), "branch_name": header.get("branch_name"),
                 "logo_url": header.get("logo_url"), "address": header.get("address"), "phone": header.get("phone")},
    }), 201


def _layout_for(user):
    cache = {}

    def get(print_id):
        if print_id in cache:
            return cache[print_id]
        p = db.session.get(ApplicationFormPrint, print_id) if print_id else None
        if p is not None:
            try:
                resolve_branch(user, p.branch_id)
            except UserError:
                p = None
        cache[print_id] = p.layout if p else None
        return cache[print_id]
    return get


@bp.route("/api/enquiry/form-scan", methods=["POST"])
@token_required
@limiter.limit("20 per minute")
def scan_form(current_user):
    if not _can_use(current_user):
        return _forbidden()
    f = request.files.get("file")
    if not f:
        raise UserError("Please choose the photo of the filled form.", field="file")
    data = f.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise UserError("The photo is too big (15 MB at most).", field="file")
    # Without a readable QR the person picks the enquiry; its latest printed paper is used
    fallback = None
    raw_enq = request.form.get("enquiry_id")
    if raw_enq and raw_enq.isdigit():
        e = db.session.get(Enquiry, int(raw_enq))
        if e:
            resolve_branch(current_user, e.branch_id)
            last = (ApplicationFormPrint.query.filter_by(enquiry_id=e.id).order_by(ApplicationFormPrint.id.desc()).first())
            fallback = last.id if last else None
    need = reader.missing()
    if need:
        current_app.logger.warning("Form reading not ready, missing: %s", "; ".join(need))
        raise UserError("Form reading is not installed on this server. Missing: " + "; ".join(need) + ".", status=501)
    layout_for = _layout_for(current_user)
    try:
        page, pid = reader.straight_page(data, layout_for)
        if pid is None or layout_for(pid) is None:
            if fallback is None:
                raise UserError("The QR code on the form could not be read. Choose the enquiry, then read the photo again.",
                                status=422, code="no_qr")
            pid = fallback
        fields = reader.read_page(page, layout_for(pid))
    except reader.ReadError as ex:
        raise UserError(str(ex), status=422)
    except UserError:
        raise
    except ImportError as ex:  # a package the reader needs is not installed on this server
        current_app.logger.exception("Form reading failed")
        raise UserError(f"Form reading is not installed on this server. Missing: {ex.name or ex}.", status=501)
    except Exception:
        current_app.logger.exception("Form reading failed")
        raise UserError("The photo could not be read. Take it again in good light, straight from above.", status=422)

    p = db.session.get(ApplicationFormPrint, pid)
    e = db.session.get(Enquiry, p.enquiry_id)
    p.scanned_at, p.scanned_by = _now(), current_user.user_id
    db.session.commit()
    doubtful = sum(1 for x in fields if x["doubtful"])
    return jsonify({
        "print_id": p.id,
        "enquiry": {"id": e.id, "enquiry_no": e.enquiry_no, "student_name": e.student_name, "class_name": e.class_name,
                    "guardian_name": e.guardian_name, "contact": e.contact, "status": e.status},
        "fields": fields,
        "message": "Read. Please check the marked boxes." if doubtful else "Read. Please check once and save.",
    })


def _ddmmyyyy(v, label):
    d = re.sub(r"\D", "", str(v or ""))
    if not d:
        return None
    if len(d) != 8:
        raise UserError(f"{label}: type 8 digits, DD MM YYYY.")
    try:
        return date(int(d[4:]), int(d[2:4]), int(d[:2])).isoformat()
    except ValueError:
        raise UserError(f"{label}: this is not a real date.")


def _title(v):
    return " ".join(w.capitalize() for w in re.sub(r"\s+", " ", str(v or "")).strip().split(" ")) if v else ""


@bp.route("/api/enquiry/form-scan/save", methods=["POST"])
@token_required
def save_scan(current_user):
    """Checked values -> the paper admission form (waits in Admission forms to be added as a student)."""
    if not _can_use(current_user):
        return _forbidden()
    body = request.get_json(silent=True) or {}
    p = db.session.get(ApplicationFormPrint, int(body.get("print_id") or 0)) if str(body.get("print_id") or "").isdigit() else None
    if not p:
        raise UserError("This printed form was not found.", status=404)
    resolve_branch(current_user, p.branch_id)
    e = Enquiry.query.filter_by(id=p.enquiry_id).with_for_update().first()
    if e.status in ("CANCELLED", "ADMITTED"):
        raise UserError("This enquiry is cancelled or already admitted.", status=409)
    v = body.get("values") if isinstance(body.get("values"), dict) else {}
    fields = {f["key"]: f for f in p.layout["fields"]}

    def txt(k):
        return re.sub(r"\s+", " ", str(v.get(k) or "")).strip()

    def need(k, label):
        if fields.get(k, {}).get("required") and not txt(k):
            raise UserError(f"Please fill: {label}.", field=k)

    out = {}
    for k, label in (("first_name", "student's first name"), ("last_name", "student's surname"),
                     ("Fatherfirstname", "father's name"), ("Motherfirstname", "mother's name")):
        need(k, label)
        if txt(k):
            try:
                out[k] = _title(clean_name(txt(k), label))
            except UserError as ex:
                raise UserError(ex.message, field=k)
    for k, label in (("FatherPhone", "father's mobile"), ("SecondaryPhone", "mother's mobile")):
        need(k, label)
        if txt(k):
            try:
                out[k] = clean_phone(txt(k))
            except UserError:
                raise UserError(f"Please check the {label}.", field=k)
    need("dob", "date of birth")
    try:
        if txt("dob"):
            out["dob"] = _ddmmyyyy(txt("dob"), "Date of birth")
    except UserError as ex:
        raise UserError(ex.message, field="dob")
    need("Adharcardno", "Aadhaar number")
    if txt("Adharcardno"):
        try:
            out["Adharcardno"] = clean_aadhaar(txt("Adharcardno"))
        except UserError as ex:
            raise UserError(ex.message, field="Adharcardno")
    g = txt("gender")
    need("gender", "gender")
    if g:
        out["gender"] = {"Boy": "Male", "Girl": "Female"}.get(g, g if g in ("Male", "Female") else "")
    if txt("BloodGroup"):
        out["BloodGroup"] = txt("BloodGroup")[:5]
    addr = ", ".join(_title(txt(k)) for k in ("address", "address_2") if txt(k))
    if addr:
        out["address"] = out["presentAddress"] = addr[:300]
    if txt("presentCity"):
        out["presentCity"] = _title(txt("presentCity"))[:100]
    if txt("presentPin"):
        pin = re.sub(r"\D", "", txt("presentPin"))
        if not re.fullmatch(r"[1-9]\d{5}", pin):
            raise UserError("The PIN code has 6 digits.", field="presentPin")
        out["presentPin"] = pin
    if txt("previous_school"):
        out["previousSchoolName"] = _title(txt("previous_school"))[:150]
    out["phone"] = out.get("FatherPhone") or out.get("SecondaryPhone") or e.contact
    from services.student_fields import STUDENT_FIELDS
    custom = {}
    for k, f in fields.items():
        if f.get("custom"):
            need(k, f["label"])
            if txt(k):
                val = _ddmmyyyy(txt(k), f["label"]) if f.get("date") else txt(k)[:200]
                if k in STUDENT_FIELDS:
                    meta = STUDENT_FIELDS[k]
                    if meta["kind"] == "digits":
                        val = re.sub(r"\D", "", val)
                        if meta.get("length") and len(val) != meta["length"]:
                            raise UserError(f"{meta['label']}: {meta['length']} digits, please.", field=k)
                    elif meta["kind"] == "text" and not f.get("choices"):
                        val = _title(val)
                    out[k] = val  # straight into that field of Add Student
                custom[k] = val
    if custom:
        out["custom"] = custom
        e.extra = {**(e.extra or {}), "custom": {**((e.extra or {}).get("custom") or {}), **custom}}

    a = _paper_application(e, current_user)
    a.data = {**(a.data or {}), **out}
    if e.status != "FORM_TAKEN":
        e.status = "FORM_TAKEN"
    e.form_taken_at = e.form_taken_at or _now()
    e.next_follow_up_date = e.next_call_slot = None
    e.updated_by = current_user.user_id
    db.session.commit()
    return jsonify({"message": "Saved. Open it in Admission forms to add the student.", "application_id": a.id}), 200
