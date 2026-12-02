"""
Layout of the box-style application form (A4, millimetres). The ONE place it is defined:
the screen prints from it, and the reader uses the copy saved with each printed paper,
so a box is always read where it was printed (even if the settings change later).

Kinds:  letters = capital letters only,  digits = 0-9 only,  mixed = letters and digits (addresses),
        choice  = tick circles.
Field keys match the Add Student form.
"""
PAGE_W, PAGE_H, MARGIN = 210.0, 297.0, 12.0
BOX_W, BOX_H = 6.0, 7.5
BUBBLE = 4.2
CHOICE_STEP = 18.0
MARK = 7.0
ROW_H_MIN, ROW_H_MAX = 12.5, 17.0   # rows spread out to fill the A4 page (bigger boxes when there is room);
                                    # 12.5 = label (4.6) + box (7.5) + a little gap
TOP = 62.0
LAST_ROW_Y = 236.0   # below: signatures, the office box and the school address
HALF_X = PAGE_W / 2 + 2
QR = {"x": PAGE_W - MARGIN - 25.0, "y": 19.0, "size": 25.0}
LAYOUT_VERSION = 3

# Corner squares (top-left of each), in order TL, TR, BL, BR
MARKS = [(MARGIN - 4, 8.0), (PAGE_W - MARGIN + 4 - MARK, 8.0),
         (MARGIN - 4, PAGE_H - 8 - MARK), (PAGE_W - MARGIN + 4 - MARK, PAGE_H - 8 - MARK)]

STANDARD = [
    {"key": "first_name", "label": "Student's first name", "kind": "letters", "boxes": 30, "required": True},
    {"key": "last_name", "label": "Student's surname", "kind": "letters", "boxes": 30, "required": True},
    {"key": "dob", "label": "Date of birth (DD MM YYYY)", "kind": "digits", "groups": [2, 2, 4], "required": True, "half": True},
    {"key": "gender", "label": "Gender", "kind": "choice", "choices": ["Boy", "Girl"], "required": True, "half": True},
    {"key": "Adharcardno", "label": "Student's Aadhaar number", "kind": "digits", "groups": [4, 4, 4], "required": True},
    {"key": "BloodGroup", "label": "Blood group", "kind": "choice", "choices": ["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]},
    {"key": "Fatherfirstname", "label": "Father's name", "kind": "letters", "boxes": 30, "required": True},
    {"key": "FatherPhone", "label": "Father's mobile", "kind": "digits", "boxes": 10, "required": True, "half": True},
    {"key": "SecondaryPhone", "label": "Mother's mobile", "kind": "digits", "boxes": 10, "half": True},
    {"key": "Motherfirstname", "label": "Mother's name", "kind": "letters", "boxes": 30, "required": True},
    {"key": "address", "label": "Address (house no., street)", "kind": "mixed", "boxes": 30},
    {"key": "address_2", "label": "Address (area / locality)", "kind": "mixed", "boxes": 30},
    {"key": "presentCity", "label": "City / town", "kind": "letters", "boxes": 15, "half": True},
    {"key": "presentPin", "label": "PIN code", "kind": "digits", "boxes": 6, "half": True},
    {"key": "previous_school", "label": "Previous school (leave empty if first school)", "kind": "letters", "boxes": 30},
]


def _custom_spec(c):
    from services.student_fields import STUDENT_FIELDS
    base = {"key": c["key"], "label": c["label"], "required": bool(c.get("required")), "custom": True}
    if c.get("student_field"):
        base["student_field"] = c["student_field"]
    meta = STUDENT_FIELDS.get(c.get("student_field") or "", {})
    t = c.get("type")
    if t == "select":
        choices = list(c.get("options") or [])[:8]
        return {**base, "kind": "choice", "choices": choices, "half": len(choices) <= 5}
    if t == "date":
        return {**base, "label": f"{c['label']} (DD MM YYYY)", "kind": "digits", "groups": [2, 2, 4], "half": True,
                "date": True}
    if t == "number":
        # height / weight of the student record: 6 boxes; a school's own number question: 10
        return {**base, "kind": "digits", "boxes": 6 if meta else 10, "half": True}
    if t == "digits":
        n = int(c.get("length") or 10)
        return {**base, "kind": "digits", **({"groups": [4, 4, 4]} if n == 12 else {"boxes": n, "half": n <= 12})}
    if meta.get("short"):
        return {**base, "kind": "mixed", "boxes": 15, "half": True}
    return {**base, "kind": "mixed", "boxes": 30}


def _specs(custom_fields):
    specs = [dict(s) for s in STANDARD]
    # extra questions keep their order, except that a half-width one waits for the next half-width one so the
    # two share a row (saves space on the page)
    waiting = None
    for c in custom_fields or []:
        sp = _custom_spec(c)
        if not sp.get("half"):
            specs.append(sp)
        elif waiting is None:
            waiting = sp
        else:
            specs += [waiting, sp]
            waiting = None
    if waiting is not None:
        specs.append(waiting)
    specs[2]["date"] = True  # date of birth
    return specs


def _place(spec, x, y, box_h=BOX_H):
    f = {k: v for k, v in spec.items() if k != "half"}
    f["x"], f["y"] = round(x, 2), round(y, 2)
    if spec["kind"] == "choice":
        f["bubbles"] = [{"x": round(x + i * CHOICE_STEP, 2), "y": round(y + 1.6, 2), "d": BUBBLE, "label": c}
                        for i, c in enumerate(spec["choices"])]
        return f
    groups = spec.get("groups") or [spec["boxes"]]
    boxes, bx = [], x
    for gi, n in enumerate(groups):
        for _ in range(n):
            boxes.append({"x": round(bx, 2), "y": round(y, 2), "w": BOX_W, "h": box_h})
            bx += BOX_W
        bx += 2.0  # small gap between groups (DOB, Aadhaar)
    f["boxes"] = boxes
    return f


def _rows(specs):
    """How many printed rows the fields need (two half-width fields share a row)."""
    n, half_open = 0, False
    for s in specs:
        if s.get("half") and half_open:
            half_open = False
            continue
        n += 1
        half_open = bool(s.get("half"))
    return n


def build_layout(custom_fields=None):
    """Returns {"fields": [...], "skipped": [labels that did not fit], page info}.
    Rows are spread over the page so the A4 sheet is used fully; with many questions they get closer."""
    specs = _specs(custom_fields)
    # the last row must still start by LAST_ROW_Y
    fit = (LAST_ROW_Y - 4.5 - TOP) / max(1, _rows(specs) - 1)
    row_h = round(max(ROW_H_MIN, min(ROW_H_MAX, fit)) - 0.01, 2)
    box_h = round(min(9.0, BOX_H + max(0.0, row_h - 13.5) * 0.5), 2)
    out, skipped = [], []
    y = TOP
    left_half_open = False
    for s in specs:
        if s.get("half") and left_half_open:
            out.append(_place(s, HALF_X, y - row_h + 4.5, box_h))
            left_half_open = False
            continue
        if y + 4.5 > LAST_ROW_Y:
            skipped.append(s["label"])
            continue
        out.append(_place(s, MARGIN, y + 4.5, box_h))
        y += row_h
        left_half_open = bool(s.get("half"))
    return {"version": LAYOUT_VERSION, "page": {"w": PAGE_W, "h": PAGE_H, "margin": MARGIN},
            "marks": [{"x": x, "y": yy, "size": MARK} for x, yy in MARKS], "qr": QR,
            "fields": out, "skipped": skipped}
