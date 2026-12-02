"""
Tests for the counselling flow (routes/enquiry_counselling_routes.py):
QR enquiry -> auto-assigned counsellor -> result (form given / filled / submitted / follow-up / declined)
-> application fee held by the counsellor -> real Fees receipt when the student is created.

Run from erp-backend/:   python -m pytest tests/test_enquiry_counselling.py -q
"""
import datetime as dt
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_enquiry import env  # noqa: F401  (pytest fixture)

TODAY = dt.date.today()


@pytest.fixture(scope="module")
def cenv(env):
    """Two counsellors (c1, c2) in branch A, an 'Application Fee' fee type and enquiry settings."""
    from extensions import db
    from models import FeeType, Permission, Role, RolePermission, User
    with env["app"].app_context():
        role = Role(name="Counsellor", is_active=True)
        db.session.add(role)
        db.session.flush()
        for code, w in (("administration.enquiry.counsel", True), ("administration.enquiry.enquiry", False)):
            perm = Permission.query.filter_by(code=code).one()
            db.session.add(RolePermission(role_id=role.id, permission_id=perm.id, can_read=True, can_write=w))
        users = {}
        for name in ("c1", "c2"):
            u = User(username=name, password="x", role="Counsellor", role_id=role.id, school_id=1,
                     branch_id=env["ids"]["A"], default_branch_id=env["ids"]["A"], is_active=True)
            db.session.add(u)
            users[name] = u
        db.session.add(FeeType(feetype="Application Fee", branch="Alpha", branch_id=env["ids"]["A"],
                               academic_year="2027-2028", school_id=1))
        db.session.commit()
        for name, u in users.items():
            env["ids"][name] = u.user_id
    c, h, A = env["c"], env["h"], env["ids"]["A"]
    r = c.put("/api/enquiry/settings", headers=h("su"), json={"branch_id": A, "settings": {
        "application_fee": 500, "application_fee_type": "Application Fee",
        "custom_fields": [{"label": "Board wanted", "type": "select", "options": ["CBSE", "State"], "required": True}],
    }})
    assert r.status_code == 200, r.get_json()
    env["board_key"] = r.get_json()["settings"]["custom_fields"][0]["key"]
    env["qr"] = c.get("/api/enquiry/qr", query_string={"branch_id": A}, headers=h("su")).get_json()["token"]
    return env


def _qr(env, name="Anil Rao", mobile="9848011111", **kw):
    body = {"student_name": name, "guardian_name": "Ramesh Rao", "class_name": "5", "contact": mobile,
            "relation": "FATHER", "custom": {env["board_key"]: "CBSE"}}
    body.update(kw)
    return env["c"].post(f"/api/public/enquire/{env['qr']}", json=body)


def _state(env, user, state, desk=None):
    return env["c"].post("/api/enquiry/counsel/state", headers=env["h"](user),
                         json={"branch_id": env["ids"]["A"], "state": state, "desk": desk})


def _me(env, user):
    return env["c"].get("/api/enquiry/counsel/me", query_string={"branch_id": env["ids"]["A"]},
                        headers=env["h"](user)).get_json()


def _finish(env, user, vid, **body):
    return env["c"].post(f"/api/enquiry/visits/{vid}/finish", json=body, headers=env["h"](user))


def _visit_code(env, code):
    return env["c"].get(f"/api/public/enquire/visit/{code}").get_json()


def test_settings_rules(cenv):
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    s = c.get("/api/enquiry/settings", query_string={"branch_id": A}, headers=h("su")).get_json()["settings"]
    assert s["application_fee"] == 500 and s["custom_fields"][0]["label"] == "Board wanted"
    bad = lambda **kw: c.put("/api/enquiry/settings", headers=h("su"), json={"branch_id": A, "settings": kw})
    assert bad(application_fee=300, application_fee_type="").status_code == 400          # receipt needs a fee type
    assert bad(custom_fields=[{"label": "Bus", "type": "select", "options": ["Yes"]}]).status_code == 400
    assert bad(wait_alert_minutes=0).status_code == 400
    # Only the admin (schemes write) can change settings
    assert c.put("/api/enquiry/settings", headers=h("clerk"), json={"branch_id": A, "settings": {}}).status_code == 403


def test_qr_form_and_waiting_until_a_counsellor_is_free(cenv):
    c = cenv["c"]
    form = c.get(f"/api/public/enquire/{cenv['qr']}").get_json()
    assert "5" in form["classes"] and form["custom_fields"][0]["type"] == "select"
    assert form["school_name"] == "Test School" and "contact" not in form
    assert c.get("/api/public/enquire/not-a-real-code").status_code == 404
    assert _qr(cenv, custom={}).status_code == 400                                      # required extra question
    assert _qr(cenv, website="spam").status_code == 400                                 # robot field

    r = _qr(cenv)
    assert r.status_code == 201, r.get_json()
    d = r.get_json()
    assert not d["returning"] and d["visit"]["status"] == "WAITING" and d["visit"]["ahead"] == 0
    cenv["p1_code"] = d["visit_code"]

    # A counsellor becomes available: the waiting parent goes to them, and the parent's phone shows it
    assert _state(cenv, "c1", "AVAILABLE", "Desk 1").status_code == 200
    v = _visit_code(cenv, cenv["p1_code"])["visit"]
    assert v["status"] == "ASSIGNED" and v["counsellor"] == "c1" and v["desk"] == "Desk 1"
    me = _me(cenv, "c1")
    assert len(me["queue"]) == 1 and me["queue"][0]["student_name"] == "Anil Rao"
    assert me["queue"][0]["owner"] == "c1"
    cenv["p1_visit"] = me["queue"][0]["id"]
    cenv["p1_enquiry"] = me["queue"][0]["enquiry_id"]


def test_one_parent_at_a_time_and_fair_turns(cenv):
    r = _qr(cenv, name="Bina Das", mobile="9848022222")
    assert r.get_json()["visit"]["status"] == "WAITING"                                  # c1 busy, c2 away
    _state(cenv, "c2", "AVAILABLE", "Desk 2")
    me2 = _me(cenv, "c2")
    assert [q["student_name"] for q in me2["queue"]] == ["Bina Das"]
    cenv["p2_visit"] = me2["queue"][0]["id"]
    # Somebody else cannot finish c1's parent
    assert _finish(cenv, "c2", cenv["p1_visit"], outcome="FOLLOW_UP").status_code == 403


def test_form_given_needs_number_and_fee_then_fee_is_held(cenv):
    vid = cenv["p1_visit"]
    assert cenv["c"].post(f"/api/enquiry/visits/{vid}/start", headers=cenv["h"]("c1")).status_code == 200
    assert _finish(cenv, "c1", vid, outcome="FORM_TAKEN").status_code == 400                       # fee not typed
    assert _finish(cenv, "c1", vid, outcome="FORM_TAKEN", fee_amount=0).status_code == 400
    assert _finish(cenv, "c1", vid, outcome="FORM_TAKEN", fee_amount=500,
                   payment_mode="UPI").status_code == 400                                          # UPI needs ref
    r = _finish(cenv, "c1", vid, outcome="FORM_TAKEN", fee_amount=500, payment_mode="Cash",
                expected_date=(TODAY + dt.timedelta(days=3)).isoformat())
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["enquiry_status"] == "FORM_TAKEN"
    me = _me(cenv, "c1")
    assert me["queue"] == [] and me["fees_held"] == {"count": 1, "amount": 500.0} and me["done_today"] == 1
    e = cenv["c"].get(f"/api/enquiry/{cenv['p1_enquiry']}", headers=cenv["h"]("su")).get_json()["enquiry"]
    # The ERP gives the form number
    assert e["form_no"] == "AF-2027-0001" and e["source"] == "QR" and e["relation"] == "FATHER"
    # Form not back yet -> it is still worked on in Calls (call the day after the expected date)
    calls = cenv["c"].get("/api/enquiry/calls", query_string={"branch_id": cenv["ids"]["A"], "bucket": "upcoming"},
                          headers=cenv["h"]("su")).get_json()
    row = next(x for x in calls["calls"] if x["id"] == cenv["p1_enquiry"])
    assert row["status"] == "FORM_TAKEN" and row["next_call_date"] == (TODAY + dt.timedelta(days=4)).isoformat()


def test_declined_then_follow_up_choices(cenv):
    r = _finish(cenv, "c2", cenv["p2_visit"], outcome="DECLINED")
    assert r.status_code == 400                                                         # needs a reason
    r = _finish(cenv, "c2", cenv["p2_visit"], outcome="DECLINED", reason="Fee too high")
    assert r.status_code == 200 and r.get_json()["enquiry_status"] == "CLOSED"
    # Follow-up: default call is tomorrow
    _qr(cenv, name="Chitra Nair", mobile="9848033333")
    vid = _me(cenv, "c1")["queue"][0]["id"]
    r = _finish(cenv, "c1", vid, outcome="FOLLOW_UP", reason="Will discuss with family")
    assert r.status_code == 200 and r.get_json()["enquiry_status"] == "FOLLOW_UP"
    assert str(TODAY + dt.timedelta(days=1))[-2:].lstrip("0") in r.get_json()["message"]


def test_returning_parent_goes_to_any_counsellor_and_first_keeps_credit(cenv):
    _state(cenv, "c1", "AWAY")
    r = _qr(cenv, name="anil  rao", mobile="9848011111")                                # same child, typed differently
    d = r.get_json()
    assert r.status_code == 201 and d["returning"] and d["visit"]["purpose"] == "SUBMIT_FORM"
    assert d["visit"]["counsellor"] == "c2"
    me2 = _me(cenv, "c2")
    q = me2["queue"][0]
    assert q["enquiry_id"] == cenv["p1_enquiry"] and q["owner"] == "c1" and q["form_no"] == "AF-2027-0001"
    assert q["fee"]["status"] == "HELD"
    # Brought the filled form: no second fee needed; a paper form waits in Admission forms
    r = _finish(cenv, "c2", q["id"], outcome="FORM_SUBMITTED")
    assert r.status_code == 200, r.get_json()
    apps = cenv["c"].get("/api/enquiry/applications", query_string={"branch_id": cenv["ids"]["A"], "status": "SUBMITTED"},
                         headers=cenv["h"]("su")).get_json()["applications"]
    paper = next(a for a in apps if a["enquiry_id"] == cenv["p1_enquiry"])
    assert paper["channel"] == "PAPER"
    cenv["p1_app"] = paper["id"]


def test_sibling_with_same_mobile_is_a_new_enquiry(cenv):
    d = _qr(cenv, name="Arjun Rao", mobile="9848011111").get_json()
    assert not d["returning"] and d["visit"]["counsellor"] == "c2"
    vid = _me(cenv, "c2")["queue"][0]["id"]
    assert _finish(cenv, "c2", vid, outcome="FOLLOW_UP").status_code == 200


def test_admission_makes_the_application_fee_receipt(cenv):
    from extensions import db
    from models import FeePayment, Student
    with cenv["app"].app_context():
        st = Student(first_name="Anil", last_name="Rao", admission_no="ADM900", clazz="5", branch="Alpha",
                     location="Hyderabad", academic_year="2027-2028", status="Active", phone="9848011111",
                     school_id=1, branch_id=cenv["ids"]["A"])
        for col in Student.__table__.columns:
            attr = [k for k, v in Student.__mapper__.columns.items() if v is col][0]
            if not (col.primary_key or col.nullable or col.default is not None or col.server_default is not None) \
                    and getattr(st, attr) is None:
                setattr(st, attr, "x")
        db.session.add(st)
        db.session.commit()
        sid = st.student_id
    r = cenv["c"].post(f"/api/enquiry/applications/{cenv['p1_app']}/admit", json={"student_id": sid},
                       headers=cenv["h"]("su"))
    assert r.status_code == 200, r.get_json()
    assert "receipt" in r.get_json()["fee_note"]
    with cenv["app"].app_context():
        pay = FeePayment.query.filter_by(student_id=sid).one()
        assert float(pay.amount_paid) == 500 and pay.fee_type == "Application Fee"
        assert pay.collected_by == cenv["ids"]["c1"] and pay.collected_by_name == "c1"
    e = cenv["c"].get(f"/api/enquiry/{cenv['p1_enquiry']}", headers=cenv["h"]("su")).get_json()["enquiry"]
    assert e["status"] == "ADMITTED"
    # The parent scans the QR again: already a student, so no counsellor visit (a counsellor could not finish it)
    r = _qr(cenv)
    assert r.status_code == 409 and r.get_json()["code"] == "admitted" and "already admitted" in r.get_json()["error"]
    fees = cenv["c"].get("/api/enquiry/fee-collections", query_string={"branch_id": cenv["ids"]["A"], "status": "RECEIPTED"},
                         headers=cenv["h"]("su")).get_json()
    assert fees["collections"][0]["receipt_no"] and fees["by_counsellor"][0]["name"] == "c1"
    h = cenv["c"].get(f"/api/enquiry/{cenv['p1_enquiry']}/followups", headers=cenv["h"]("su")).get_json()
    assert h["counselling"]["counsellor"] == "c1" and h["counselling"]["fee"]["status"] == "RECEIPTED"
    assert {"visit", "fee", "admitted"} <= {ev["kind"] for ev in h["events"]}
    d = cenv["c"].get("/api/enquiry/dashboard", query_string={"branch_id": cenv["ids"]["A"]},
                      headers=cenv["h"]("su")).get_json()["tiles"]
    assert d["admitted"] >= 1 and d["forms_taken"] >= 1


def test_declined_parent_comes_back_for_a_form(cenv):
    """2b -> 1b: reception adds a visit to the old enquiry; the counsellor gives the form."""
    calls = cenv["c"].get("/api/enquiry", query_string={"branch_id": cenv["ids"]["A"], "q": "Bina"},
                          headers=cenv["h"]("su")).get_json()
    eid = calls["enquiries"][0]["id"]
    r = cenv["c"].post(f"/api/enquiry/{eid}/visit", headers=cenv["h"]("clerk"))
    assert r.status_code == 201 and r.get_json()["visit"]["purpose"] == "REVISIT"
    vid = r.get_json()["visit"]["id"]
    r = _finish(cenv, "c2", vid, outcome="FORM_FILLED", fee_amount=500, payment_mode="Cash")
    assert r.status_code == 200 and r.get_json()["enquiry_status"] == "FORM_TAKEN"
    assert _finish(cenv, "c2", vid, outcome="FOLLOW_UP").status_code == 409                  # already finished
    assert cenv["c"].get(f"/api/enquiry/{eid}", headers=cenv["h"]("su")).get_json()["enquiry"]["form_no"] == "AF-2027-0002"
    # Every form gets its own next number
    _state(cenv, "c1", "AVAILABLE")
    _qr(cenv, name="Deepa Iyer", mobile="9848044444")
    q = _me(cenv, "c1")["queue"][0]
    assert _finish(cenv, "c1", q["id"], outcome="FORM_FILLED", fee_amount=500).status_code == 200
    deepa = cenv["c"].get(f"/api/enquiry/{q['enquiry_id']}", headers=cenv["h"]("su")).get_json()["enquiry"]
    assert deepa["form_no"] == "AF-2027-0003"


def test_reception_enquiry_goes_to_counsellor_and_long_wait_alert(cenv):
    from extensions import db
    from enquiry_models import EnquiryVisit
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    _state(cenv, "c1", "AWAY")
    _state(cenv, "c2", "AWAY")
    r = c.post("/api/enquiry", headers=h("clerk"), json={"branch_id": A, "academic_year": "2027-2028",
                                                         "student_name": "Esha Shah", "guardian_name": "Mehul Shah",
                                                         "class_name": "5", "contact": "9848055555"})
    assert r.status_code == 400 and r.get_json()["field"] == cenv["board_key"]           # school's own question
    r = c.post("/api/enquiry", headers=h("clerk"), json={"branch_id": A, "academic_year": "2027-2028",
                                                         "student_name": "Esha Shah", "guardian_name": "Mehul Shah",
                                                         "class_name": "5", "contact": "9848055555",
                                                         "custom": {cenv["board_key"]: "State"}})
    assert r.status_code == 201 and r.get_json()["visit"]["status"] == "WAITING"
    vid = r.get_json()["visit"]["id"]
    with cenv["app"].app_context():
        v = db.session.get(EnquiryVisit, vid)
        v.arrived_at = v.arrived_at - dt.timedelta(minutes=40)
        db.session.commit()
    board = c.get("/api/enquiry/visits/board", query_string={"branch_id": A}, headers=h("su")).get_json()
    row = next(x for x in board["visits"] if x["id"] == vid)
    assert row["too_long"] and row["waiting_minutes"] >= 40
    assert board["counts"]["WAITING"] >= 1 and {p["name"] for p in board["counsellors"]} >= {"c1", "c2"}
    # Reception gives the parent to c1 by hand; the parent leaves
    r = c.post(f"/api/enquiry/visits/{vid}/assign", json={"counsellor_id": cenv["ids"]["c1"]}, headers=h("clerk"))
    assert r.status_code == 200 and r.get_json()["visit"]["counsellor"] == "c1"
    assert c.post(f"/api/enquiry/visits/{vid}/left", headers=h("clerk")).status_code == 200


def test_permissions(cenv):
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    assert _state(cenv, "clerk", "AVAILABLE").status_code == 403                          # not a counsellor
    assert c.get("/api/enquiry/counsel/me", query_string={"branch_id": A}, headers=h("clerk")).status_code == 403
    assert c.get("/api/enquiry/visits/board", query_string={"branch_id": A}, headers=h("nobody")).status_code == 403
    assert c.get("/api/enquiry/fee-collections", query_string={"branch_id": A}, headers=h("nobody")).status_code == 403
    # A counsellor only sees the fees they hold
    mine = c.get("/api/enquiry/fee-collections", query_string={"branch_id": A}, headers=h("c2")).get_json()
    assert {x["collected_by"] for x in mine["collections"]} <= {"c2"}
    assert c.post("/api/enquiry/qr/new", json={"branch_id": A}, headers=h("clerk")).status_code == 403


def test_fee_returned_and_new_qr(cenv):
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    held = c.get("/api/enquiry/fee-collections", query_string={"branch_id": A}, headers=h("su")).get_json()
    fid = held["collections"][0]["id"]
    assert c.post(f"/api/enquiry/fee-collections/{fid}/return", json={}, headers=h("su")).status_code == 400
    assert c.post(f"/api/enquiry/fee-collections/{fid}/return", json={"note": "Parent changed mind"},
                  headers=h("su")).status_code == 200
    old = cenv["qr"]
    r = c.post("/api/enquiry/qr/new", json={"branch_id": A}, headers=h("su"))
    assert r.status_code == 200 and r.get_json()["token"] != old
    assert c.get(f"/api/public/enquire/{old}").status_code == 404


def test_dashboard_counsellor_table(cenv):
    d = cenv["c"].get("/api/enquiry/dashboard", query_string={"branch_id": cenv["ids"]["A"]},
                      headers=cenv["h"]("su")).get_json()
    rows = {r["name"]: r for r in d["counsellors"]}
    assert rows["c1"]["admitted"] == 1 and rows["c1"]["forms"] >= 1
    assert rows["c2"]["forms"] >= 1


def test_counsellor_can_open_the_module(cenv):
    r = cenv["c"].get("/api/enquiry/options", headers=cenv["h"]("c1"))
    assert r.status_code == 200 and r.json["branches"]


def test_call_update_form_taken_then_submitted(cenv):
    """Calls offer 'Application form taken' and 'Application form submitted' (instead of 'Admission confirmed').
    Submitted works even when the form was never marked as taken."""
    c, h = cenv["c"], cenv["h"]
    r = c.post("/api/enquiry", headers=h("su"), json={"branch_id": cenv["ids"]["A"], "academic_year": "2027-2028",
               "student_name": "Call Kid", "guardian_name": "Call Parent", "class_name": "5", "contact": "9848088811",
               "custom": {cenv["board_key"]: "CBSE"}, "send_to_counsellor": False})
    eid = r.get_json()["enquiry"]["id"]
    st = c.get(f"/api/enquiry/{eid}/form-status", headers=h("su")).get_json()
    assert st["fee_due"] and st["form_no"] is None and st["application_fee"] == 500
    call = lambda **b: c.post(f"/api/enquiry/{eid}/followups", json=b, headers=h("su"))
    assert call(outcome="FORM_TAKEN").status_code == 400                                       # fee not typed
    r = call(outcome="FORM_TAKEN", fee_amount=500, payment_mode="Cash")
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["call"]["status"] == "FORM_TAKEN" and "AF-2027-" in r.get_json()["message"]
    r = call(outcome="FORM_SUBMITTED")                                                         # fee already paid
    assert r.status_code == 201 and "received" in r.get_json()["message"]
    hist = c.get(f"/api/enquiry/{eid}/followups", headers=h("su")).get_json()
    assert [x["outcome_label"] for x in hist["history"]][:2] == ["Application form submitted", "Application form taken"]
    assert hist["application"]["status"] == "SUBMITTED" and hist["application"]["channel"] == "PAPER"
    # Second visit, form never taken before: submitted straight away (fee collected now)
    r = c.post("/api/enquiry", headers=h("su"), json={"branch_id": cenv["ids"]["A"], "academic_year": "2027-2028",
               "student_name": "Direct Kid", "guardian_name": "Direct Parent", "class_name": "5", "contact": "9848088822",
               "custom": {cenv["board_key"]: "CBSE"}, "send_to_counsellor": False})
    eid2 = r.get_json()["enquiry"]["id"]
    r = c.post(f"/api/enquiry/{eid2}/followups", json={"outcome": "FORM_SUBMITTED", "fee_amount": 500}, headers=h("su"))
    assert r.status_code == 201 and r.get_json()["call"]["status"] == "FORM_TAKEN"


def test_one_parent_at_a_time(cenv):
    """A counsellor with two parents cannot start (or finish) the second while talking to the first."""
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    c.put("/api/enquiry/settings", headers=h("su"), json={"branch_id": A, "settings": {"max_parents_per_counsellor": 2}})
    _state(cenv, "c2", "AWAY")
    _state(cenv, "c1", "AVAILABLE")
    for q in _me(cenv, "c1")["queue"]:
        c.post(f"/api/enquiry/visits/{q['id']}/left", headers=h("c1"))
    cenv["qr"] = c.get("/api/enquiry/qr", query_string={"branch_id": A}, headers=h("su")).get_json()["token"]
    _qr(cenv, name="One First", mobile="9848111111")
    _qr(cenv, name="Two Second", mobile="9848111122")
    first, second = _me(cenv, "c1")["queue"][:2]
    assert c.post(f"/api/enquiry/visits/{first['id']}/start", headers=h("c1")).status_code == 200
    r = c.post(f"/api/enquiry/visits/{second['id']}/start", headers=h("c1"))
    assert r.status_code == 409 and "One First" in r.get_json()["error"]
    assert _finish(cenv, "c1", second["id"], outcome="FOLLOW_UP").status_code == 409
    assert _finish(cenv, "c1", first["id"], outcome="FOLLOW_UP").status_code == 200
    assert c.post(f"/api/enquiry/visits/{second['id']}/start", headers=h("c1")).status_code == 200
    c.put("/api/enquiry/settings", headers=h("su"), json={"branch_id": A, "settings": {"max_parents_per_counsellor": 1}})



def test_student_record_questions_only_on_the_printed_application_form(cenv):
    """Settings can add fields of the student record (Add Student). They are printed on the application form
    and read from its photo straight into Add Student; the enquiry (QR page / reception) does not ask them."""
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    st = c.get("/api/enquiry/settings", query_string={"branch_id": A}, headers=h("su")).get_json()
    keys = {f["key"] for g in st["student_fields"] for f in g["fields"]}
    assert {"Religion", "FatherOccuption", "GuardianContactNo"} <= keys and "FatherEmail" not in keys
    board = st["settings"]["custom_fields"][0]
    put = lambda *cf: c.put("/api/enquiry/settings", headers=h("su"),
                            json={"branch_id": A, "settings": {"custom_fields": [board, *cf]}})
    assert put({"student_field": "Nope"}).status_code == 400
    assert put({"student_field": "Religion", "options": ["Hindu"]}).status_code == 400              # one choice
    assert put({"student_field": "GuardianContactNo", "options": ["A", "B"]}).status_code == 400    # number: no choices
    assert put({"student_field": "Religion"}, {"student_field": "Religion"}).status_code == 400     # twice
    r = put({"student_field": "Religion", "options": ["Hindu", "Muslim", "Christian", "Other"], "required": True},
            {"student_field": "FatherOccuption"}, {"student_field": "GuardianContactNo"})
    assert r.status_code == 200, r.get_json()
    cf = {f["key"]: f for f in r.get_json()["settings"]["custom_fields"]}
    assert cf["Religion"]["type"] == "select" and cf["FatherOccuption"]["type"] == "text"
    assert cf["GuardianContactNo"]["type"] == "digits" and cf["GuardianContactNo"]["length"] == 10
    try:
        # QR page: only the school's own question; a required record field does not block the enquiry
        form = c.get(f"/api/public/enquire/{cenv['qr']}").get_json()
        assert [f["key"] for f in form["custom_fields"]] == [board["key"]]
        assert _qr(cenv, name="Record Kid", mobile="9848222211").status_code == 201
        r = c.post("/api/enquiry", headers=h("su"), json={"branch_id": A, "academic_year": "2027-2028",
                   "student_name": "Record Kid Two", "guardian_name": "Record Parent", "class_name": "5",
                   "contact": "9848222299", "custom": {board["key"]: "CBSE"}, "send_to_counsellor": False})
        assert r.status_code == 201, r.get_json()
        eid = r.get_json()["enquiry"]["id"]
        # Printed application form: has them (choice circles, digit boxes, letter boxes)
        paper = c.post(f"/api/enquiry/{eid}/form-paper", headers=h("su")).get_json()
        lay = {f["key"]: f for f in paper["layout"]["fields"]}
        assert lay["Religion"]["kind"] == "choice" and [b["label"] for b in lay["Religion"]["bubbles"]][0] == "Hindu"
        assert lay["GuardianContactNo"]["kind"] == "digits" and len(lay["GuardianContactNo"]["boxes"]) == 10
        assert lay["FatherOccuption"]["kind"] == "mixed" and paper["skipped"] == []
        # Read form saved: values go into those fields of Add Student
        from test_enquiry import aadhaar
        good = {"first_name": "RECORD", "last_name": "KID", "dob": "15082016", "gender": "Boy",
                "Adharcardno": aadhaar("98480555666"), "Fatherfirstname": "RECORD PARENT", "FatherPhone": "9848222299",
                "Motherfirstname": "MOTHER", "Religion": "Muslim", "FatherOccuption": "SHOP OWNER",
                "GuardianContactNo": "98480 44455", board["key"]: "State"}
        save = lambda v: c.post("/api/enquiry/form-scan/save", json={"print_id": paper["print_id"], "values": v},
                                headers=h("su"))
        r = save(dict(good, Religion=""))
        assert r.status_code == 400 and r.get_json()["field"] == "Religion"                          # must fill
        r = save(dict(good, GuardianContactNo="123"))
        assert r.status_code == 400 and r.get_json()["field"] == "GuardianContactNo"
        r = save(good)
        assert r.status_code == 200, r.get_json()
        d = c.get(f"/api/enquiry/applications/{r.get_json()['application_id']}", headers=h("su")).get_json()["application"]["data"]
        assert d["Religion"] == "Muslim" and d["FatherOccuption"] == "Shop Owner" and d["GuardianContactNo"] == "9848044455"
    finally:
        put()  # back to only "Board wanted" for the other tests


def test_extra_questions_must_fit_on_the_a4_form(cenv):
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    board = c.get("/api/enquiry/settings", query_string={"branch_id": A}, headers=h("su")).get_json()["settings"]["custom_fields"][0]
    many = [{"student_field": k} for k in ("permanentAddress", "GuardianName", "FatherCompany", "SecondaryCompany")]
    r = c.put("/api/enquiry/settings", headers=h("su"), json={"branch_id": A, "settings": {"custom_fields": [board, *many]}})
    assert r.status_code == 400 and "no room" in r.get_json()["error"]
    after = c.get("/api/enquiry/settings", query_string={"branch_id": A}, headers=h("su")).get_json()["settings"]["custom_fields"]
    assert [f["key"] for f in after] == [board["key"]]          # nothing saved


def test_dashboard_date_range(cenv):
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    from routes.enquiry_followup_routes import local_today
    with cenv["app"].app_context():
        today = local_today()
    dash = lambda **q: c.get("/api/enquiry/dashboard", query_string={"branch_id": A, **q}, headers=h("su"))
    month = dash(period="month").get_json()
    r = dash(period="custom", **{"from": today.replace(day=1).isoformat(), "to": today.isoformat()})
    assert r.status_code == 200
    d = r.get_json()
    assert d["from"] == today.replace(day=1).isoformat() and d["to"] == today.isoformat()
    assert d["tiles"]["enquiries"] == month["tiles"]["enquiries"]
    old = dash(period="custom", **{"from": "2020-01-01", "to": "2020-01-31"}).get_json()
    assert old["tiles"]["enquiries"] == 0
    assert dash(period="custom", **{"from": "2020-02-01", "to": "2020-01-01"}).status_code == 400   # From after To
    assert dash(period="custom", **{"from": "2020-02-01"}).status_code == 400                        # no To


def test_returning_match_does_not_show_the_enquiry_number(cenv):
    """Someone who knows a parent's mobile + child's name must not learn the enquiry number from the QR page."""
    r = _qr(cenv, name="Privacy Kid", mobile="9848077711")
    first = r.get_json()
    assert first["visit"]["enquiry_no"] and first["visit"]["enquiry_no"] in first["message"]
    r = _qr(cenv, name="Privacy Kid", mobile="9848077711")
    d = r.get_json()
    assert r.status_code == 201 and d["returning"]
    assert d["visit"]["enquiry_no"] is None and first["visit"]["enquiry_no"] not in d["message"]
    assert _visit_code(cenv, d["visit_code"])["visit"]["enquiry_no"] is None


def test_form_status_needs_enquiry_permission(cenv):
    c, h = cenv["c"], cenv["h"]
    r = c.post("/api/enquiry", headers=h("su"), json={"branch_id": cenv["ids"]["A"], "academic_year": "2027-2028",
               "student_name": "Status Kid", "guardian_name": "Status Parent", "class_name": "5", "contact": "9848077722",
               "custom": {cenv["board_key"]: "CBSE"}, "send_to_counsellor": False})
    eid = r.get_json()["enquiry"]["id"]
    assert c.get(f"/api/enquiry/{eid}/form-status", headers=h("nobody")).status_code == 403
    assert c.get(f"/api/enquiry/{eid}/form-status", headers=h("c1")).status_code == 200


def _student(cenv, branch_key, aadhaar, adm):
    from extensions import db
    from models import Student
    with cenv["app"].app_context():
        st = Student(first_name="Raju", last_name="K", admission_no=adm, clazz="5", branch="Alpha",
                     location="Hyderabad", academic_year="2027-2028", status="Active", phone="9848011111",
                     school_id=1, branch_id=cenv["ids"][branch_key], Adharcardno=aadhaar)
        for col in Student.__table__.columns:
            attr = [k for k, v in Student.__mapper__.columns.items() if v is col][0]
            if not (col.primary_key or col.nullable or col.default is not None or col.server_default is not None) \
                    and getattr(st, attr) is None:
                setattr(st, attr, "x")
        db.session.add(st)
        db.session.commit()
        return st.student_id


def test_admit_needs_same_branch_and_same_aadhaar(cenv):
    """Two 'Raju's in one class: the admission form is linked only to the child with ITS Aadhaar, in its branch."""
    from test_enquiry import aadhaar
    c, h, A = cenv["c"], cenv["h"], cenv["ids"]["A"]
    r = c.post("/api/enquiry", headers=h("su"), json={"branch_id": A, "academic_year": "2027-2028",
               "student_name": "Raju K", "guardian_name": "Ravi K", "class_name": "5", "contact": "9848066611",
               "custom": {cenv["board_key"]: "CBSE"}, "send_to_counsellor": False})
    eid = r.get_json()["enquiry"]["id"]
    paper = c.post(f"/api/enquiry/{eid}/form-paper", headers=h("su")).get_json()
    good_no = aadhaar("98480666111")
    vals = {"first_name": "RAJU", "last_name": "KUMAR", "dob": "15082016", "gender": "Boy", "Adharcardno": good_no,
            "Fatherfirstname": "RAVI K", "FatherPhone": "9848066611", "Motherfirstname": "LATHA", cenv["board_key"]: "CBSE"}
    r = c.post("/api/enquiry/form-scan/save", json={"print_id": paper["print_id"], "values": vals}, headers=h("su"))
    assert r.status_code == 200, r.get_json()
    app_id = r.get_json()["application_id"]
    admit = lambda sid: c.post(f"/api/enquiry/applications/{app_id}/admit", json={"student_id": sid}, headers=h("su"))

    other_raju = _student(cenv, "A", aadhaar("98480666222"), "ADM-R1")   # same name, other child
    r = admit(other_raju)
    assert r.status_code == 409 and "does not match" in r.get_json()["error"]
    r = admit(_student(cenv, "B", good_no, "ADM-R2"))                     # right Aadhaar, other branch
    assert r.status_code == 409 and "branch" in r.get_json()["error"]
    right = _student(cenv, "A", f"{good_no[:4]} {good_no[4:8]} {good_no[8:]}", "ADM-R3")
    r = admit(right)
    assert r.status_code == 200, r.get_json()
    assert admit(other_raju).status_code == 409                           # form already used
    # The same check runs before Add Student saves (application_id sent by the screen)
    from routes.admission_application_routes import check_student_for_application
    from routes.enquiry_routes import UserError
    from enquiry_models import AdmissionApplication
    import pytest as _pt
    with cenv["app"].test_request_context():
        a = AdmissionApplication.query.get(app_id)
        a.status, a.student_id = "SUBMITTED", None
        with _pt.raises(UserError, match="does not match"):
            check_student_for_application(a, A, aadhaar("98480666222"))
        check_student_for_application(a, A, good_no)


def test_aadhaar_unique_within_a_branch(cenv):
    from test_enquiry import aadhaar
    from routes.student_routes import _aadhaar_problem
    no = aadhaar("98480777333")
    taken = _student(cenv, "A", f"{no[:4]}-{no[4:8]}-{no[8:]}", "ADM-U1")
    with cenv["app"].app_context():
        d, err = _aadhaar_problem(no, cenv["ids"]["A"])
        assert d is None and "already used by Raju K" in err and "ADM-U1" in err and no[:8] not in err
        assert _aadhaar_problem(no, cenv["ids"]["B"]) == (no, None)        # another branch: allowed
        assert _aadhaar_problem(no, cenv["ids"]["A"], taken) == (no, None) # the same student (edit)
        assert _aadhaar_problem("1234", cenv["ids"]["A"])[1].startswith("Aadhaar number must be")
        assert _aadhaar_problem("", cenv["ids"]["A"]) == (None, None)


def test_second_scan_keeps_the_first_phone_working(cenv):
    """Scanning again (or from a second phone) gives the same visit code: the first phone keeps following."""
    first = _qr(cenv, name="Two Phones", mobile="9848099911").get_json()
    second = _qr(cenv, name="Two Phones", mobile="9848099911").get_json()
    assert second["returning"] and second["visit_code"] == first["visit_code"]
    v1 = cenv["c"].get(f"/api/public/enquire/visit/{first['visit_code']}")
    assert v1.status_code == 200 and v1.get_json()["visit"]["student_first_name"] == "Two"


def test_refresh_survives_a_database_deadlock(cenv, monkeypatch):
    """Board / counsellor screen / parent's phone still load if MySQL reports a deadlock while giving out parents."""
    from sqlalchemy.exc import OperationalError
    import routes.enquiry_counselling_routes as r

    class Orig(Exception):
        pass

    def boom(code):
        def f(branch):
            raise OperationalError("UPDATE ...", {}, Orig(code, "Deadlock found"))
        return f
    monkeypatch.setattr(r, "assign_waiting", boom(1213))
    board = cenv["c"].get("/api/enquiry/visits/board", query_string={"branch_id": cenv["ids"]["A"]}, headers=cenv["h"]("su"))
    assert board.status_code == 200
    me = cenv["c"].get("/api/enquiry/counsel/me", query_string={"branch_id": cenv["ids"]["A"]}, headers=cenv["h"]("c1"))
    assert me.status_code == 200
    monkeypatch.setattr(r, "assign_waiting", boom(1146))   # any other database error is still an error
    board = cenv["c"].get("/api/enquiry/visits/board", query_string={"branch_id": cenv["ids"]["A"]}, headers=cenv["h"]("su"))
    assert board.status_code >= 500
