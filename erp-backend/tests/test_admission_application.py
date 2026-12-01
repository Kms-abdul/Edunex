"""
Admission forms are received on paper only (box-style form, read from a photo or typed in).
The WhatsApp form link is no longer offered. Paper forms -> Add Student is tested in
test_enquiry_counselling.py (fee receipt on admission) and test_application_scan.py (read and save).

Run from erp-backend/:   python -m pytest tests/test_admission_application.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_enquiry import _enquiry, env  # noqa: F401


def test_whatsapp_form_link_is_not_offered(env):
    eid = _enquiry(env, student_name="Paper Only").get_json()["enquiry"]["id"]
    r = env["c"].post(f"/api/enquiry/{eid}/application", headers=env["h"]("su"))
    assert r.status_code == 410 and "paper" in r.get_json()["error"]
