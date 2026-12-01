# Paper form reader (box-style application form)

Reads a photo or scan of the printed application form **on the school's own server**.
No internet, no cloud service, no fees. Free, open-source parts only.

## What each school's server needs

```
pip install onnxruntime==1.20.1 opencv-python-headless==4.10.0.84
```

Both are in `requirements.txt`, run on the processor (no graphics card), and work on Windows and Linux.
The handwriting model `form_reader.onnx` (about 2 MB) is part of the project.
Without these two packages the ERP still works; only "Read a filled form" says it is not installed.

## How it reads a form

1. Finds the four black corner squares and straightens the page (any way up, tilted, shadows).
2. Reads the QR code, which says which printed paper this is. The layout of every printed paper is kept
   (`application_form_prints`), so boxes are read exactly where they were printed.
3. Lines up each field on its printed box lines, cuts out each box and removes the border.
4. Reads every character with the model. A field only allows its own characters: digits, capital letters,
   or (addresses) letters or digits per word.
5. Checks tick circles by how much of the inside is inked.
6. Field rules fix or flag mistakes: Aadhaar check digit, mobile starts 6-9, real date, 6-digit PIN.
7. Every doubtful box is marked; the person checks it against the picture before saving.

## The model

- Trained on EMNIST (US NIST, free): handwritten digits and capital letters, plus some small letters
  counted as capitals.
- Retrain (only the ERP provider does this): `python scripts/train_form_reader.py --data <emnist folder>`.
  The data is the `byclass` set from https://biometrics.nist.gov/cs_links/EMNIST/gzip.zip.

## Taking good photos

Flat page, good light, all four corner squares in the photo, taken from above. A scanner works too.
Black or blue pen, capital letters, one per box.
