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

# Largest picture OpenCV may open (pixels). A small, specially made file can claim a huge size and make the
# server use gigabytes of memory; phone photos are at most ~50 million pixels. Set before OpenCV opens any picture.
MAX_PIXELS = 60_000_000
os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", str(MAX_PIXELS))
import threading

import numpy as np

PX = 10  # pixels per mm on the straightened page
# Distance between the corner-square centres on the printed page (mm): width 187, height 274
PAGE_MARK_W, PAGE_MARK_H = 187.0, 274.0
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
def _image_size(data: bytes):
    """(width, height) from a PNG / JPEG / WebP header without opening the picture, or None if unknown."""
    import struct
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
                i += 1 if marker == 0xFF else 2
                continue
            seg = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + seg
        return None
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and data[12:16] == b"VP8X" and len(data) >= 30:
        return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    return None


def _too_many_pixels(data: bytes):
    size = _image_size(data)
    return bool(size) and size[0] * size[1] > MAX_PIXELS



def load_gray(data: bytes):
    """Photo bytes -> grey picture. OpenCV also turns phone photos the right way up (their EXIF rotation)."""
    import cv2
    if data and _too_many_pixels(data):
        raise ReadError("This picture is too big. Please take a normal phone photo of the form.")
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
    lo, hi = side * 0.012, side * 0.08
    # A logo or a pen line touching a square makes it one blob: if so, try again after cutting thin joins
    k = max(3, int(side * 0.006)) | 1
    for attempt in (ink, cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))):
        n, labels, stats, cents = cv2.connectedComponentsWithStats(attempt, 8)
        cands = []
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            if not (lo <= bw <= hi and lo <= bh <= hi) or not 0.7 <= bw / bh <= 1.4:
                continue
            if area / float(bw * bh) < 0.88:        # solid square (QR finder patterns are hollow)
                continue
            cands.append((cents[i][0], cents[i][1], (bw + bh) / 2))
        try:
            return _best_four(cands, w, h, side)
        except ReadError:
            continue
    raise ReadError("Could not find the four black corner squares. Keep the whole page in the photo, "
                    "on a plain surface, and try again.")


def _best_four(cands, w, h, side):
    if len(cands) < 4:
        raise ReadError("not enough squares")
    # For each image corner the few nearest candidates; then the set of four that look most like the printed
    # marks: the same size, and a rectangle with the page's shape (a logo or a stain near a corner loses)
    import itertools
    corners = [(0, 0), (w, 0), (0, h), (w, h)]
    near = [sorted(cands, key=lambda c: (c[0] - cx) ** 2 + (c[1] - cy) ** 2)[:4] for cx, cy in corners]
    want = (PAGE_MARK_W / PAGE_MARK_H, PAGE_MARK_H / PAGE_MARK_W)  # portrait or sideways photo
    best, best_score = None, None
    for combo in itertools.product(*near):
        if len({id(c) for c in combo}) < 4:
            continue
        tl, tr, bl, br = combo
        # each square must really be at its image corner (standard order: top-left has the smallest x + y,
        # bottom-right the largest, top-right the smallest y - x, bottom-left the largest); the QR then
        # tells which way up the paper is
        sums = [c[0] + c[1] for c in combo]
        diffs = [c[1] - c[0] for c in combo]
        if not (int(np.argmin(sums)) == 0 and int(np.argmax(sums)) == 3
                and int(np.argmin(diffs)) == 1 and int(np.argmax(diffs)) == 2):
            continue
        sizes = np.array([c[2] for c in combo])
        size_err = float(sizes.std() / sizes.mean())
        top, bottom = np.hypot(tr[0] - tl[0], tr[1] - tl[1]), np.hypot(br[0] - bl[0], br[1] - bl[1])
        left, right = np.hypot(bl[0] - tl[0], bl[1] - tl[1]), np.hypot(br[0] - tr[0], br[1] - tr[1])
        if min(top, bottom, left, right) < side * 0.3:
            continue
        ratio = ((top + bottom) / 2) / ((left + right) / 2)
        shape_err = min(abs(np.log(ratio / r)) for r in want)
        par_err = abs(np.log(top / bottom)) + abs(np.log(left / right))  # opposite sides about equal
        score = size_err * 2 + shape_err + par_err * 0.5
        if best_score is None or score < best_score:
            best, best_score = combo, score
    if best is None or best_score > 0.9:
        raise ReadError("The corner squares are not clear. Take the photo straight from above with the whole page in it.")
    return np.array([[p[0], p[1]] for p in best], dtype=np.float32)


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


SEARCH_Y = 60  # px: vertical search around the expected place (rows are at least 135 px apart)


def align_boxes(ink, field, pdx=0, pdy=0):
    """Shift (dx, dy) that puts the field's boxes on the printed box lines. pdx/pdy: expected shift
    (from the fields already found). Searched +-6 mm up/down and +-2.5 mm across around it, matching the
    top / bottom lines AND the upright box lines together, so only the right row fits (not the row above)."""
    b0, b1 = field["boxes"][0], field["boxes"][-1]
    x0, y0 = int(b0["x"] * PX) + pdx, int(b0["y"] * PX) + pdy
    x1, y1 = int((b1["x"] + b1["w"]) * PX) + pdx, int((b0["y"] + b0["h"]) * PX) + pdy
    bh, bw = y1 - y0, x1 - x0
    SX, SY = SEARCH, SEARCH_Y
    ry0, rx0 = max(0, y0 - SY), max(0, x0 - SX)
    reg = ink[ry0:y1 + SY + 3, rx0:x1 + SX + 3].astype(np.float32) / 255
    if reg.size == 0:
        return pdx, pdy
    ox, oy = x0 - rx0, y0 - ry0
    rows = reg[:, max(0, ox):ox + bw].sum(axis=1)
    cs = np.vstack([np.zeros((1, reg.shape[1]), np.float32), np.cumsum(reg, axis=0)])
    lines = np.array(sorted({int(b["x"] * PX) + pdx - rx0 for b in field["boxes"]} |
                            {int((b["x"] + b["w"]) * PX) + pdx - rx0 for b in field["boxes"]}))
    best, best_s = (0, 0), -1.0
    for dy in range(-SY, SY + 1):
        t, b = oy + dy, oy + dy + bh
        if t - 2 < 0 or b + 3 > len(rows):
            continue
        hs = (rows[t - 2:t + 3].max() + rows[b - 2:b + 3].max()) / (2.0 * bw)
        if hs < 0.15:
            continue  # no box lines here at all
        cols = cs[min(b, cs.shape[0] - 1)] - cs[max(t, 0)]
        for dx in range(-SX, SX + 1, 1):
            idx = lines + dx
            if idx.min() - 1 < 0 or idx.max() + 2 > len(cols):
                continue
            vs = np.maximum(np.maximum(cols[idx - 1], cols[idx]), cols[idx + 1]).sum() / (len(lines) * bh)
            sc = hs + vs
            if sc > best_s:
                best, best_s = (dx, dy), sc
    return best[0] + pdx, best[1] + pdy


LOCAL = 14  # px: each box is lined up again on its own printed lines (rows curve on bent paper)


def _box_inside(flat, x0, y0, x1, y1):
    """The inside of one box: found on its own four printed lines near (x0, y0, x1, y1), then the ink
    decided against THIS box's paper colour (light / blue pens and shadows vary across the page).
    Returns (grey inside, ink inside) or None if there is no box here."""
    H, W = flat.shape
    L = LOCAL
    wy0, wy1, wx0, wx1 = max(0, y0 - L), min(H, y1 + L + 1), max(0, x0 - L), min(W, x1 + L + 1)
    win = 255.0 - flat[wy0:wy1, wx0:wx1].astype(np.float32)  # darkness
    if win.size == 0:
        return None
    bw, bh = x1 - x0, y1 - y0
    cx0, cx1 = (x0 - wx0) + bw // 5, (x0 - wx0) + bw * 4 // 5     # middle part: the lines, not the writing
    cy0, cy1 = (y0 - wy0) + bh // 5, (y0 - wy0) + bh * 4 // 5
    rows = win[:, max(0, cx0):cx1].mean(axis=1)
    cols = win[max(0, cy0):cy1, :].mean(axis=0)

    def line(profile, at):
        """Centre of the printed line near `at`, and how far it reaches (its half thickness, blur included)."""
        lo, hi = max(0, at - L), min(len(profile), at + L + 1)
        if hi <= lo:
            return at, 4
        c = lo + int(np.argmax(profile[lo:hi]))
        base = float(np.median(profile))
        half = base + (profile[c] - base) * 0.35
        r = 1
        while r < 10 and ((c - r >= 0 and profile[c - r] > half) or (c + r < len(profile) and profile[c + r] > half)):
            r += 1
        return c, r
    (top, rt), (bottom, rb) = line(rows, y0 - wy0), line(rows, y1 - wy0)
    (left, rl), (right, rr) = line(cols, x0 - wx0), line(cols, x1 - wx0)
    if bottom - top < bh * 0.6 or right - left < bw * 0.6:  # lines not found: use the expected place
        top, bottom, left, right = y0 - wy0, y1 - wy0, x0 - wx0, x1 - wx0
        rt = rb = rl = rr = 4
    gi = flat[wy0 + top + rt + 2:wy0 + bottom - rb - 1, wx0 + left + rl + 2:wx0 + right - rr - 1]
    if gi.size == 0 or min(gi.shape) < 12:
        return None
    g = gi.astype(np.float32)
    paper = float(np.percentile(g, 75))
    darkest = float(np.percentile(g, 0.5))
    if paper - darkest < 28:  # nothing darker than the paper: empty box
        return gi, np.zeros_like(gi)
    cut = paper - max(18.0, 0.42 * (paper - darkest))
    ink = ((g < cut) * 255).astype(np.uint8)
    return gi, ink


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
    h, w = ink_box.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink_box, 8)
    keep = np.zeros_like(ink_box)
    total = 0
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < 15:
            continue  # specks
        # What is left of a box border: a thin line lying ALONG the edge it touches. (The upright stroke
        # of a 1, I or L touches the top / bottom but crosses that edge, so it is kept.)
        along_side = bw <= 8 and bh > 0.3 * h and (x <= 3 or x + bw >= w - 3)
        along_top = bh <= 8 and bw > 0.3 * w and (y <= 3 or y + bh >= h - 3)
        if along_side or along_top:
            continue
        keep[labels == i] = 255
        total += area
    if total < 45:
        return None  # empty box
    ys0, xs0 = np.nonzero(keep)
    if ys0.max() - ys0.min() < 8 and xs0.max() - xs0.min() < 8:
        return None  # only a dot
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
    # A thin ball pen: thicken the strokes to what the model learned from (about 1/9 of the letter)
    stroke = 2.0 * float(cv2.distanceTransform((sq > 0).astype(np.uint8), cv2.DIST_L2, 3).max())
    target = side / 9.0
    if stroke < target:
        k = max(1, int(round(target - stroke)))
        sq = cv2.dilate(sq, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 2 + 1, k * 2 + 1)))
    sq = cv2.GaussianBlur(sq, (0, 0), max(0.5, sq.shape[0] / 28 * 0.6))
    g = cv2.resize(sq, (28, 28), interpolation=cv2.INTER_AREA)
    if g.max() > 0:
        g = g / g.max()
    return g.astype(np.float32)


INSET = 8  # px cut from each side of a box (the printed border)


def _softmax(z):
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def read_page(page, layout, with_crops=True):
    """All fields of a straightened page. Returns a list of dicts (key, value, doubtful, ...)."""
    import cv2
    flat, ink = _ink(page)
    glyphs, slots, results = [], [], []
    found = []  # (y mm, dx, dy) of fields already lined up: nearby fields move alike on bent paper

    def expect(y):
        if not found:
            return 0, 0
        near = sorted(found, key=lambda t: abs(t[0] - y))[:2]
        return int(np.mean([t[1] for t in near])), int(np.mean([t[2] for t in near]))

    for f in layout["fields"]:
        r = {"key": f["key"], "label": f["label"], "kind": f["kind"], "required": bool(f.get("required")),
             "custom": bool(f.get("custom")), "value": "", "doubtful": False, "reasons": []}
        pdx, pdy = expect(f["y"])
        if f["kind"] == "choice":
            r.update(_read_choice(ink, f, pdx, pdy))
            r["_box"] = r.pop("_shift")
            found.append((f["y"], *r["_box"]))
        else:
            dx, dy = align_boxes(ink, f, pdx, pdy)
            found.append((f["y"], dx, dy))
            r["chars"] = []
            for b in f["boxes"]:
                box = _box_inside(flat, int(b["x"] * PX) + dx, int(b["y"] * PX) + dy,
                                  int((b["x"] + b["w"]) * PX) + dx, int((b["y"] + b["h"]) * PX) + dy)
                g = _glyph(*box) if box is not None else None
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


def _read_choice(ink, f, pdx=0, pdy=0):
    """Which circle is filled. Lines up on the printed circles first."""
    d = f["bubbles"][0]["d"] * PX
    rad = d / 2
    centres = [((b["x"] * PX) + rad + pdx, (b["y"] * PX) + rad + pdy) for b in f["bubbles"]]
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
    out = {"fills": [round(x, 3) for x in fills], "choices": [b["label"] for b in f["bubbles"]],
           "_shift": (dx + pdx, dy + pdy)}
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
