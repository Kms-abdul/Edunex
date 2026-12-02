"""
Tests for the box-style paper form: print -> photo -> read -> check -> save (routes/application_scan_routes.py,
services/form_reader). The "photo" is drawn here: the printed layout, numbers written with a plain font,
ticked circles, then tilted, shaded and saved as JPEG like a phone picture.

Run from erp-backend/:   python -m pytest tests/test_application_scan.py -q
"""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

cv2 = pytest.importorskip("cv2")
pytest.importorskip("onnxruntime")
import numpy as np  # noqa: E402

from test_enquiry import _enquiry, aadhaar, env  # noqa: E402,F401

PX = 10


def _draw(layout, print_id, values):
    W, H = int(layout["page"]["w"] * PX), int(layout["page"]["h"] * PX)
    pg = np.full((H, W), 255, np.uint8)
    for m in layout["marks"]:
        x, y, s = int(m["x"] * PX), int(m["y"] * PX), int(m["size"] * PX)
        pg[y:y + s, x:x + s] = 0
    q = layout["qr"]
    qr = cv2.QRCodeEncoder_create().encode(f"EDX-APP:{print_id}")
    qs = int(q["size"] * PX)
    pg[int(q["y"] * PX):int(q["y"] * PX) + qs, int(q["x"] * PX):int(q["x"] * PX) + qs] = \
        cv2.resize(qr, (qs, qs), interpolation=cv2.INTER_NEAREST)
    for f in layout["fields"]:
        if f["kind"] == "choice":
            for b in f["bubbles"]:
                c = (int((b["x"] + b["d"] / 2) * PX), int((b["y"] + b["d"] / 2) * PX))
                cv2.circle(pg, c, int(b["d"] / 2 * PX), 0, 3)
                if values.get(f["key"]) == b["label"]:
                    cv2.circle(pg, c, int(b["d"] / 2 * PX * 0.7), 20, -1)
            continue
        for b in f["boxes"]:
            cv2.rectangle(pg, (int(b["x"] * PX), int(b["y"] * PX)),
                          (int((b["x"] + b["w"]) * PX), int((b["y"] + b["h"]) * PX)), 0, 3)
        for i, ch in enumerate(values.get(f["key"], "")):
            if ch == " ":
                continue
            b = f["boxes"][i]
            cv2.putText(pg, ch, (int(b["x"] * PX) + 14, int((b["y"] + b["h"]) * PX) - 14),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.6, 30, 5, cv2.LINE_AA)
    return pg


def _photo(pg, quarter_turns=0):
    H, W = pg.shape
    cw, ch = int(W * 1.3), int(H * 1.25)
    src = np.float32([[0, 0], [W, 0], [0, H], [W, H]])
    ox, oy = (cw - W) / 2, (ch - H) / 2
    dst = np.float32([[ox + 40, oy - 30], [ox + W - 20, oy + 25], [ox - 25, oy + H + 10], [ox + W + 30, oy + H - 35]])
    img = cv2.warpPerspective(pg, cv2.getPerspectiveTransform(src, dst), (cw, ch), borderValue=150)
    shade = np.linspace(0.75, 1.0, cw)[None, :]
    img = np.clip(cv2.GaussianBlur(img.astype(np.float32) * shade, (0, 0), 1.0), 0, 255).astype(np.uint8)
    img = cv2.resize(img, None, fx=0.7, fy=0.7, interpolation=cv2.INTER_AREA)
    if quarter_turns:
        img = np.ascontiguousarray(np.rot90(img, quarter_turns))
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


@pytest.fixture(scope="module")
def paper(env):
    eid = _enquiry(env, student_name="Paper Kid", contact="9848077777").get_json()["enquiry"]["id"]
    r = env["c"].post(f"/api/enquiry/{eid}/form-paper", headers=env["h"]("su"))
    assert r.status_code == 201, r.get_json()
    d = r.get_json()
    assert d["qr_text"] == f"EDX-APP:{d['print_id']}" and d["layout"]["fields"][0]["key"] == "first_name"
    # The ERP gives the form number when it is first printed; printing again keeps it
    assert d["info"]["form_no"].startswith("AF-2027-")
    again = env["c"].post(f"/api/enquiry/{eid}/form-paper", headers=env["h"]("su")).get_json()
    assert again["info"]["form_no"] == d["info"]["form_no"] and again["print_id"] != d["print_id"]
    return {"eid": eid, **d}


def _scan(env, data, **form):
    return env["c"].post("/api/enquiry/form-scan", headers=env["h"]("su"), content_type="multipart/form-data",
                         data={"file": (io.BytesIO(data), "form.jpg"), **form})


def test_reads_numbers_ticks_and_qr_from_a_tilted_photo(env, paper):
    # The test "handwriting" is a plain font; its 1 and 6 look unlike handwriting, so the numbers avoid them
    aad = next(a for a in (aadhaar(f"9848023459{d}") for d in range(10)) if "1" not in a and "6" not in a)
    values = {"dob": "28032009", "Adharcardno": aad, "FatherPhone": "9848072345", "presentPin": "500032",
              "gender": "Girl", "BloodGroup": "O+"}
    for turns in (0, 2, 1):  # upright, upside down, sideways
        r = _scan(env, _photo(_draw(paper["layout"], paper["print_id"], values), turns))
        assert r.status_code == 200, r.get_json()
        d = r.get_json()
        assert d["print_id"] == paper["print_id"] and d["enquiry"]["id"] == paper["eid"]
        got = {f["key"]: f for f in d["fields"]}
        assert got["gender"]["value"] == "Girl" and got["BloodGroup"]["value"] == "O+"
        # Plain-font digits are not handwriting (a font "1" has a flag like a "7"), so only most must be right;
        # what must always hold: a number that breaks its rule (Aadhaar check digit, real date) is flagged
        right = sum(got[k]["value"] == v for k, v in values.items())
        assert right >= 4, {k: got[k]["value"] for k in values}
        for k in ("Adharcardno", "dob"):
            assert got[k]["value"] == values[k] or got[k]["doubtful"], (k, got[k]["value"])
        assert got["first_name"]["value"] == "" and got["first_name"]["doubtful"]          # required, empty
        assert got["dob"]["crop"].startswith("data:image/jpeg;base64,")


def test_not_a_form_and_no_qr(env, paper):
    blank = cv2.imencode(".jpg", np.full((1200, 900), 255, np.uint8))[1].tobytes()
    r = _scan(env, blank)
    assert r.status_code == 422 and "corner" in r.get_json()["error"]
    assert _scan(env, b"not a picture").status_code == 422
    # QR covered: the person picks the enquiry and its printed paper is used
    pg = _draw(paper["layout"], paper["print_id"], {"gender": "Boy"})
    q = paper["layout"]["qr"]
    pg[int(q["y"] * PX):int((q["y"] + q["size"]) * PX), int(q["x"] * PX):int((q["x"] + q["size"]) * PX)] = 255
    r = _scan(env, _photo(pg))
    assert r.status_code == 422 and r.get_json()["code"] == "no_qr"
    r = _scan(env, _photo(pg), enquiry_id=str(paper["eid"]))
    assert r.status_code == 200 and {f["key"]: f["value"] for f in r.get_json()["fields"]}["gender"] == "Boy"


def test_save_checked_values_as_paper_form(env, paper):
    c, h = env["c"], env["h"]
    good = {"first_name": "MEENA", "last_name": "RAO", "dob": "15082016", "gender": "Girl",
            "Adharcardno": aadhaar("98480123456"), "Fatherfirstname": "SURESH RAO", "FatherPhone": "9848012345",
            "Motherfirstname": "LATHA", "address": "12 MG ROAD", "address_2": "AMEERPET", "presentCity": "HYDERABAD",
            "presentPin": "500032", "BloodGroup": "O+"}
    bad = dict(good, dob="31022016")
    r = c.post("/api/enquiry/form-scan/save", json={"print_id": paper["print_id"], "values": bad}, headers=h("su"))
    assert r.status_code == 400 and r.get_json()["field"] == "dob"
    r = c.post("/api/enquiry/form-scan/save", json={"print_id": paper["print_id"], "values": dict(good, first_name="")},
               headers=h("su"))
    assert r.status_code == 400 and r.get_json()["field"] == "first_name"
    r = c.post("/api/enquiry/form-scan/save", json={"print_id": paper["print_id"], "values": good}, headers=h("su"))
    assert r.status_code == 200, r.get_json()
    app = c.get(f"/api/enquiry/applications/{r.get_json()['application_id']}", headers=h("su")).get_json()["application"]
    d = app["data"]
    assert app["status"] == "SUBMITTED" and app["channel"] == "PAPER"
    assert d["first_name"] == "Meena" and d["dob"] == "2016-08-15" and d["gender"] == "Female"
    assert d["address"] == "12 Mg Road, Ameerpet" and d["phone"] == "9848012345" and d["presentPin"] == "500032"
    e = c.get(f"/api/enquiry/{paper['eid']}", headers=h("su")).get_json()["enquiry"]
    assert e["status"] == "FORM_TAKEN"


def test_permissions(env, paper):
    assert env["c"].post(f"/api/enquiry/{paper['eid']}/form-paper", headers=env["h"]("nobody")).status_code == 403
    r = env["c"].post("/api/enquiry/form-scan", headers=env["h"]("nobody"), content_type="multipart/form-data",
                      data={"file": (io.BytesIO(b"x"), "a.jpg")})
    assert r.status_code == 403


def test_old_database_says_run_upgrade(env, paper):
    """New code on a database that was not upgraded: a plain message instead of a bare error 500."""
    from extensions import db
    eid = _enquiry(env, student_name="Old Db Kid", contact="9848099911").get_json()["enquiry"]["id"]
    with env["app"].app_context():
        db.session.execute(db.text("ALTER TABLE enquiry_sequences RENAME COLUMN last_form_no TO old_form_no"))
        db.session.commit()
    try:
        r = env["c"].post(f"/api/enquiry/{eid}/form-paper", headers=env["h"]("su"))
        assert r.status_code == 503 and "flask db upgrade" in r.get_json()["error"]
    finally:
        with env["app"].app_context():
            db.session.execute(db.text("ALTER TABLE enquiry_sequences RENAME COLUMN old_form_no TO last_form_no"))
            db.session.commit()


def test_phone_photo_stored_sideways_is_turned(env, paper):
    """Phones often save the picture sideways with an EXIF 'rotate' note; the reader must follow it."""
    PIL = pytest.importorskip("PIL.Image")
    jpg = _photo(_draw(paper["layout"], paper["print_id"], {"gender": "Boy"}))
    img = PIL.open(io.BytesIO(jpg)).rotate(90, expand=True)       # stored sideways ...
    exif = PIL.Exif()
    exif[0x0112] = 6                                               # ... with "turn 90 degrees to view"
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif.tobytes(), quality=90)
    r = _scan(env, out.getvalue())
    assert r.status_code == 200 and {f["key"]: f["value"] for f in r.get_json()["fields"]}["gender"] == "Boy"


def test_poster_has_school_even_if_branch_is_not_linked(env):
    """Older branches without a school link still show the school name / logo on the QR poster and papers."""
    from extensions import db
    from models import Branch
    with env["app"].app_context():
        b = db.session.get(Branch, env["ids"]["A"])
        old, b.school_id = b.school_id, None
        db.session.commit()
    try:
        r = env["c"].get("/api/enquiry/qr", query_string={"branch_id": env["ids"]["A"]}, headers=env["h"]("su"))
        assert r.status_code == 200 and r.get_json()["school_name"] == "Test School"
    finally:
        with env["app"].app_context():
            db.session.get(Branch, env["ids"]["A"]).school_id = old
            db.session.commit()


def test_huge_picture_is_refused_before_opening():
    """A small file that claims a huge picture size must not make the server open it (memory)."""
    from services.form_reader import reader
    big = np.zeros((1, 9000), np.uint8)
    png = bytearray(cv2.imencode(".png", big)[1].tobytes())
    png[20:24] = (9000).to_bytes(4, "big")          # header now says 9000 x 9000 = 81 million pixels
    assert reader._image_size(bytes(png)) == (9000, 9000)
    with pytest.raises(reader.ReadError, match="too big"):
        reader.load_gray(bytes(png))
    jpg = cv2.imencode(".jpg", np.full((1200, 900), 255, np.uint8))[1].tobytes()
    assert reader._image_size(jpg) == (900, 1200) and not reader._too_many_pixels(jpg)
