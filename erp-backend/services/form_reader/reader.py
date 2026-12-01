"""
Reads a photo or scan of the box-style application form, on this server only (no internet, no fees).

Steps:
  1. even out the lighting, find the four black corner squares, straighten the page to 10 px per mm
  2. read the QR code (which printed paper this is -> its exact layout)
  3. for every field, line up on the printed box lines, cut out each box, drop the box borders
  4. read every character with the small handwriting model (ONNX, CPU); a field only allows its own
     characters (digits / capital letters / both)
  5. tick circles: how much of the inside is inked
  6. field rules fix or flag mistakes: Aadhaar check digit, mobile starts 6-9, real date, 6-digit PIN
Everything doubtful is marked, so a person checks it before saving.

Needs: numpy, opencv-python-headless, onnxruntime, Pillow (all free).
"""
import base64
import datetime as dt
import io
import os
import re
import threading

import numpy as np

PX = 10  # pixels per mm on the straightened page
CLASSES = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ALLOWED = {"digits": list(range(10)), "letters": list(range(10, 36)), "mixed": list(range(36))}
MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "form_reader.onnx")
SURE = 0.93  # a character read with less confidence than this is shown as doubtful (tested: about 1 in 500 wrong fields go unflagged)

_session = None
_lock = threading.Lock()


class ReadError(Exception):
    """The picture could not be read; the message is shown as-is."""


def missing():
    """What this server still needs for reading forms (empty list = ready)."""
    need = []
    try:
        import cv2  # noqa: F401
    except ImportError:
        need.append("opencv-python-headless (pip install opencv-python-headless==4.10.0.84)")
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        need.append("onnxruntime (pip install onnxruntime==1.20.1)")
    if not os.path.exists(MODEL_PATH):
        need.append("the model file services/form_reader/form_reader.onnx (git pull)")
    return need


def available():
    return not missing()


def _model():
    global _session
    with _lock:
        if _session is None:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            _session = ort.InferenceSession(MODEL_PATH, opts, providers=["CPUExecutionProvider"])
    return _session


# --------------------------------------------------------------------------- picture -> straight page
def load_gray(data: bytes):
    """Photo bytes -> grey picture. OpenCV also turns phone photos the right way up (their EXIF rotation)."""
    import cv2
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE) if data else None
    if img is None:
        raise ReadError("This file is not a photo. Please take a photo (JPG / PNG) of the form.")
    longest = max(img.shape)
    if longest > 3600:
        s = 3600 / longest
        img = cv2.resize(img, (int(img.shape[1] * s), int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
    if min(img.shape) < 600:
        raise ReadError("The photo is too small. Take it closer, with the whole form inside.")
    return img


def flatten_light(gray, k):
    """Divide by the background (closing removes ink and marks), so shadows and uneven light go away."""
    import cv2
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 4)
    return np.clip(gray.astype(np.float32) / np.maximum(bg.astype(np.float32), 1) * 255, 0, 255).astype(np.uint8)


def find_marks(gray):
    """The four solid black corner squares: centres in order TL, TR, BL, BR (image directions)."""
    import cv2
    h, w = gray.shape
    side = min(h, w)
    k = max(31, int(side * 0.09)) | 1          # bigger than a corner square
    flat = flatten_light(gray, k)
    _, ink = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(ink, 8)
    cands = []
    lo, hi = side * 0.012, side * 0.08
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if not (lo <= bw <= hi and lo <= bh <= hi) or not 0.7 <= bw / bh <= 1.4:
            continue
        if area / float(bw * bh) < 0.88:        # solid square (QR finder patterns are hollow)
            continue
        cands.append((cents[i][0], cents[i][1], (bw + bh) / 2))
    if len(cands) < 4:
        raise ReadError("Could not find the four black corner squares. Keep the whole page in the photo, "
                        "on a dark-free flat surface, and try again.")
    corners = [(0, 0), (w, 0), (0, h), (w, h)]
    picked = []
    for cx, cy in corners:
        best = min((c for c in cands if c not in picked), key=lambda c: (c[0] - cx) ** 2 + (c[1] - cy) ** 2)
        picked.append(best)
    sizes = [p[2] for p in picked]
    med = float(np.median(sizes))
    if any(s < med * 0.55 or s > med * 1.8 for s in sizes):
        raise ReadError("The corner squares are not clear. Take the photo straight from above with the whole page in it.")
    return np.array([[p[0], p[1]] for p in picked], dtype=np.float32)


def straighten(gray, marks_px, layout, rotation):
    """Warp to the printed page. rotation 0-3 = which way up the paper was in the photo."""
    import cv2
    page_w, page_h = layout["page"]["w"], layout["page"]["h"]
    dst = np.array([[m["x"] + m["size"] / 2, m["y"] + m["size"] / 2] for m in layout["marks"]], dtype=np.float32) * PX
    # image corner order TL, TR, BL, BR  ->  page corner it shows, for each quarter turn
    order = [[0, 1, 2, 3], [2, 0, 3, 1], [3, 2, 1, 0], [1, 3, 0, 2]][rotation]
    M = cv2.getPerspectiveTransform(marks_px, dst[order])
    return cv2.warpPerspective(gray, M, (int(page_w * PX), int(page_h * PX)), flags=cv2.INTER_LINEAR, borderValue=255)


def read_qr(page, layout):
    import cv2
    q = layout["qr"]
    pad = 8
    x0, y0 = int((q["x"] - pad) * PX), int((q["y"] - pad) * PX)
    x1, y1 = int((q["x"] + q["size"] + pad) * PX), int((q["y"] + q["size"] + pad) * PX)
    crop = page[max(0, y0):y1, max(0, x0):x1]
    det = cv2.QRCodeDetector()
    for img in (crop, cv2.resize(crop, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA),
                cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]):
        text, _, _ = det.detectAndDecode(img)
        if text:
            return text
    return None


def qr_anywhere(gray):
    import cv2
    det = cv2.QRCodeDetector()
    for scale in (1.0, 0.5, 0.25):
        img = gray if scale == 1.0 else cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        text, _, _ = det.detectAndDecode(img)
        if text:
            return text
    return None


def print_id_from_qr(text):
    m = re.fullmatch(r"EDX-APP:(\d{1,10})", (text or "").strip())
    return int(m.group(1)) if m else None


def straight_page(data: bytes, layout_for_print):
    """Returns (page, print_id). layout_for_print(print_id) -> that paper's layout (or None).
    The QR decides which way up the paper is; without a readable QR the page is assumed upright."""
    from services.form_reader.layout import build_layout
    gray = load_gray(data)
    marks = find_marks(gray)
    generic = build_layout()  # page, marks and QR place are the same on every paper
    first = None
    for rot in range(4):
        page = straighten(gray, marks, generic, rot)
        if first is None:
            first = page
        pid = print_id_from_qr(read_qr(page, generic))
        if pid:
            return page, pid
    return first, print_id_from_qr(qr_anywhere(gray))


# --------------------------------------------------------------------------- page -> characters
def _ink(page):
    import cv2
    flat = flatten_light(page, 41)
    _, ink = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return flat, ink


def _best_shift(profile, positions, search, tol=1):
    best, best_s = 0, -1.0
    for d in range(-search, search + 1):
        s = 0.0
        for p in positions:
            q = p + d
            if 0 <= q - tol and q + tol < len(profile):
                s += profile[q - tol:q + tol + 1].max()
        if s > best_s:
            best, best_s = d, s
    return best


SEARCH = 25  # px (2.5 mm): how far a field may be from where it should be after straightening


def align_boxes(ink, field):
    """Small shift (dx, dy) that puts the field's boxes on the printed box lines."""
    b0, b1 = field["boxes"][0], field["boxes"][-1]
    x0, y0 = int(b0["x"] * PX), int(b0["y"] * PX)
    x1, y1 = int((b1["x"] + b1["w"]) * PX), int((b0["y"] + b0["h"]) * PX)
    S = SEARCH
    reg = ink[max(0, y0 - S):y1 + S, max(0, x0 - S):x1 + S].astype(np.float32) / 255
    ox, oy = x0 - max(0, x0 - S), y0 - max(0, y0 - S)
    rows = reg.sum(axis=1)
    dy = _best_shift(rows, [oy, oy + (y1 - y0)], S)
    band = reg[max(0, oy + dy):oy + dy + (y1 - y0), :]
    cols = band.sum(axis=0)
    lines = sorted({int(b["x"] * PX) - x0 + ox for b in field["boxes"]} |
                   {int((b["x"] + b["w"]) * PX) - x0 + ox for b in field["boxes"]})
    dx = _best_shift(cols, lines, S)
    return dx, dy


def _clean_box(ink_box):
    """Remove what is left of the box borders (rows / columns almost fully inked at the edges)."""
    b = ink_box.copy()
    h, w = b.shape
    for i in list(range(0, 4)) + list(range(h - 4, h)):
        if b[i].mean() > 255 * 0.55:
            b[i] = 0
    for j in list(range(0, 4)) + list(range(w - 4, w)):
        if b[:, j].mean() > 255 * 0.55:
            b[:, j] = 0
    return b


def _glyph(flat_box, ink_box):
    """EMNIST style: ink bright on black, centred in a square with a small border, 28 x 28."""
    import cv2
    ink_box = _clean_box(ink_box)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink_box, 8)
    keep = np.zeros_like(ink_box)
    total = 0
    for i in range(1, n):
        if stats[i][4] >= 12:
            keep[labels == i] = 255
            total += stats[i][4]
    if total < 30:
        return None  # empty box
    ys, xs = np.nonzero(keep)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    soft = (255 - flat_box).astype(np.float32)
    soft[keep == 0] = 0
    soft = soft[y0:y1, x0:x1]
    if soft.max() > 0:
        soft = soft / soft.max() * 255
    side = max(y1 - y0, x1 - x0)
    pad = max(2, int(round(side * 2 / 24)))
    sq = np.zeros((side + 2 * pad, side + 2 * pad), np.float32)
    oy, ox = pad + (side - (y1 - y0)) // 2, pad + (side - (x1 - x0)) // 2
    sq[oy:oy + (y1 - y0), ox:ox + (x1 - x0)] = soft
    sq = cv2.GaussianBlur(sq, (0, 0), max(0.5, sq.shape[0] / 28 * 0.6))
    g = cv2.resize(sq, (28, 28), interpolation=cv2.INTER_AREA)
    if g.max() > 0:
        g = g / g.max()
    return g.astype(np.float32)


INSET = 6  # px cut from each side of a box (the printed border)


def _softmax(z):
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def read_page(page, layout, with_crops=True):
    """All fields of a straightened page. Returns a list of dicts (key, value, doubtful, ...)."""
    import cv2
    flat, ink = _ink(page)
    glyphs, slots, results = [], [], []
    for f in layout["fields"]:
        r = {"key": f["key"], "label": f["label"], "kind": f["kind"], "required": bool(f.get("required")),
             "custom": bool(f.get("custom")), "value": "", "doubtful": False, "reasons": []}
        if f["kind"] == "choice":
            r.update(_read_choice(ink, f))
        else:
            dx, dy = align_boxes(ink, f)
            r["chars"] = []
            for b in f["boxes"]:
                x0, y0 = int(b["x"] * PX) + dx + INSET, int(b["y"] * PX) + dy + INSET
                x1, y1 = int((b["x"] + b["w"]) * PX) + dx - INSET, int((b["y"] + b["h"]) * PX) + dy - INSET
                g = _glyph(flat[y0:y1, x0:x1], ink[y0:y1, x0:x1])
                if g is None:
                    r["chars"].append(None)
                else:
                    r["chars"].append(len(glyphs))
                    glyphs.append(g)
            r["_box"] = (dx, dy)
        if with_crops:
            r["crop"] = _crop(page, f, r.get("_box", (0, 0)))
        results.append(r)
        slots.append(f)

    probs = None
    if glyphs:
        logits = _model().run(None, {"image": np.stack(glyphs)[:, None, :, :]})[0]
        probs = logits
    for r, f in zip(results, slots):
        if f["kind"] == "choice":
            continue
        allowed = _word_classes(r["chars"], probs) if f["kind"] == "mixed" else [ALLOWED[f["kind"]]] * len(r["chars"])
        chars = []
        for idx, allow in zip(r["chars"], allowed):
            if idx is None:
                chars.append(None)
                continue
            mask = np.full(len(CLASSES), -np.inf, dtype=np.float32)
            mask[allow] = 0
            p = _softmax((probs[idx] + mask)[None, :])[0]
            top = np.argsort(-p)[:3]
            chars.append([(CLASSES[t], float(p[t])) for t in top])
        r["chars"] = chars
        _finish_text(r, f)
        r.pop("_box", None)
    return results


def _word_classes(slots, logits):
    """Addresses mix words and numbers. Each word (boxes between empty boxes) is read as all letters
    or all digits, whichever the model leans to: stops 'ROAD' becoming 'R0AD' and '12' becoming 'IZ'."""
    out = [None] * len(slots)
    word = []

    def close():
        if not word:
            return
        p = _softmax(np.stack([logits[slots[i]] for i in word]))
        digits = float(p[:, :10].sum(axis=1).mean())
        allow = ALLOWED["digits"] if digits > 0.5 else ALLOWED["letters"]
        for i in word:
            out[i] = allow
        word.clear()
    for i, idx in enumerate(slots):
        if idx is None:
            close()
        else:
            word.append(i)
    close()
    return [o or ALLOWED["mixed"] for o in out]


def _read_choice(ink, f):
    """Which circle is filled. Lines up on the printed circles first."""
    d = f["bubbles"][0]["d"] * PX
    rad = d / 2
    centres = [((b["x"] * PX) + rad, (b["y"] * PX) + rad) for b in f["bubbles"]]
    t = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    ys = np.concatenate([np.round(cy + rad * np.sin(t)).astype(int) for _, cy in centres])
    xs = np.concatenate([np.round(cx + rad * np.cos(t)).astype(int) for cx, _ in centres])
    on = ink > 0
    best, best_s = (0, 0), -1
    for dy in range(-SEARCH, SEARCH + 1, 2):
        yy = np.clip(ys + dy, 0, ink.shape[0] - 1)
        for dx in range(-SEARCH, SEARCH + 1, 2):
            s = int(on[yy, np.clip(xs + dx, 0, ink.shape[1] - 1)].sum())
            if s > best_s:
                best, best_s = (dx, dy), s
    dx, dy = best
    fills = []
    r_in = int(rad * 0.62)
    yy, xx = np.mgrid[-r_in:r_in + 1, -r_in:r_in + 1]
    disk = (xx ** 2 + yy ** 2) <= r_in ** 2
    for cx, cy in centres:
        x, y = int(cx + dx), int(cy + dy)
        patch = ink[y - r_in:y + r_in + 1, x - r_in:x + r_in + 1]
        fills.append(float((patch[disk] > 0).mean()) if patch.shape == disk.shape else 0.0)
    order = np.argsort(fills)[::-1]
    top = fills[order[0]]
    second = fills[order[1]] if len(fills) > 1 else 0.0
    out = {"fills": [round(x, 3) for x in fills], "choices": [b["label"] for b in f["bubbles"]]}
    if top < 0.15:
        out["value"] = ""
        out["doubtful"] = bool(f.get("required"))
        out["reasons"] = ["Nothing ticked"] if f.get("required") else []
    else:
        out["value"] = f["bubbles"][order[0]]["label"]
        unsure = second > 0.25 or (top < 0.35 and second > 0.1)
        out["doubtful"] = bool(unsure)
        out["reasons"] = ["More than one circle looks ticked"] if unsure else []
    return out


def _crop(page, f, shift):
    """Small picture of the field for the person checking it."""
    import cv2
    dx, dy = shift
    items = f.get("boxes") or [{"x": b["x"], "y": b["y"], "w": b["d"] + 14, "h": b["d"]} for b in f["bubbles"]]
    x0 = int(items[0]["x"] * PX) + dx - 10
    x1 = int((items[-1]["x"] + items[-1]["w"]) * PX) + dx + 10
    y0 = int(items[0]["y"] * PX) + dy - 8
    y1 = int((items[0]["y"] + items[0]["h"]) * PX) + dy + 8
    crop = page[max(0, y0):y1, max(0, x0):x1]
    if crop.size == 0:
        return None
    s = 48 / crop.shape[0]
    crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 70])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode() if ok else None


# --------------------------------------------------------------------------- field rules
_V_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
        [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
        [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
        [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_V_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
        [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
        [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_ok(num):
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


def _valid_date(s):
    try:
        d = dt.date(int(s[4:8]), int(s[2:4]), int(s[0:2]))
    except ValueError:
        return False
    today = dt.date.today()
    return today.replace(year=today.year - 60) <= d <= today.replace(year=today.year + 5)


def _rule(f):
    key = f["key"]
    if key == "Adharcardno":
        return lambda s: len(s) == 12 and s[0] not in "01" and verhoeff_ok(s), "Aadhaar number does not pass the check"
    if key in ("FatherPhone", "SecondaryPhone"):
        return lambda s: bool(re.fullmatch(r"[6-9]\d{9}", s)), "Mobile number must be 10 digits starting 6-9"
    if key == "presentPin":
        return lambda s: bool(re.fullmatch(r"[1-9]\d{5}", s)), "PIN code must be 6 digits"
    if f.get("date"):
        return lambda s: len(s) == 8 and _valid_date(s), "Not a real date"
    return None, None


def _finish_text(r, f):
    chars = r["chars"]
    kind = f["kind"]
    if kind == "digits":
        filled = [c for c in chars if c is not None]
        if not filled:
            r["value"] = ""
            if f.get("required"):
                r["doubtful"], r["reasons"] = True, ["Empty"]
            r["confidence"] = 0.0
            _strip(r)
            return
        if any(c is None for c in chars[:len(filled)]) and len(filled) != len(chars):
            r["reasons"].append("Some boxes are empty")
            r["doubtful"] = True
        text = "".join(c[0][0] for c in filled)
        conf = [c[0][1] for c in filled]
        ok, why = _rule(f)
        if ok and not ok(text):
            fixed = _repair(filled, ok)
            if fixed:
                text, r["fixed"] = fixed, True
                r["reasons"].append("Corrected using the number check; please look")
            else:
                r["reasons"].append(why)
            r["doubtful"] = True
        r["value"] = text
    else:
        out, conf = [], []
        for c in chars:
            if c is None:
                out.append(" ")
            else:
                out.append(c[0][0])
                conf.append(c[0][1])
        r["value"] = re.sub(r"\s+", " ", "".join(out)).strip()
        if not r["value"] and f.get("required"):
            r["doubtful"], r["reasons"] = True, ["Empty"]
    low = [p for p in conf if p < SURE]
    r["confidence"] = round(min(conf), 3) if conf else 0.0
    if low:
        r["doubtful"] = True
        r["reasons"].append(f"{len(low)} letter{'s' if len(low) > 1 else ''} not clear")
    r["unsure_positions"] = [i for i, c in enumerate(c for c in chars if c is not None) if c[0][1] < SURE]
    _strip(r)


def _repair(filled, ok):
    """Try the model's second / third guess at the least sure places (one or two changes)."""
    base = [c[0][0] for c in filled]
    order = sorted(range(len(filled)), key=lambda i: filled[i][0][1])[:5]
    found = []
    for i in order:
        for alt, _ in filled[i][1:]:
            cand = base.copy()
            cand[i] = alt
            if ok("".join(cand)):
                found.append("".join(cand))
    if len(found) == 1:
        return found[0]
    if not found:
        for a in range(len(order)):
            for b in range(a + 1, len(order)):
                i, j = order[a], order[b]
                for ai, _ in filled[i][1:2]:
                    for bj, _ in filled[j][1:2]:
                        cand = base.copy()
                        cand[i], cand[j] = ai, bj
                        if ok("".join(cand)):
                            found.append("".join(cand))
        if len(found) == 1:
            return found[0]
    return None


def _strip(r):
    r["chars"] = [[c[0][0], round(c[0][1], 3)] if c else None for c in r["chars"]]


def read_form(data: bytes, layout_for_print):
    """Full reading. layout_for_print(print_id) -> layout dict or None. Returns (print_id, fields)."""
    if not available():
        raise ReadError("Form reading is not installed on this server. Ask the ERP provider to install it.")
    page, pid = straight_page(data, layout_for_print)
    layout = layout_for_print(pid) if pid else None
    if layout is None:
        return pid, None
    return pid, read_page(page, layout)
