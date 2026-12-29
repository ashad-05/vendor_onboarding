"""Reads uploaded documents and builds the plainly marked sample PDFs used in the demo."""
import io
import re

from pypdf import PdfReader

import rules
import samples

TITLES = {"pan": "PAN document", "aadhaar": "Aadhaar of the owner", "gst": "GST certificate",
          "bank": "Cancelled cheque or bank letter", "fssai": "FSSAI licence"}
OTHER = "other"  # anything a reviewer wants to keep with the case
MAX_BYTES = 2 * 1024 * 1024
MAGIC = {".pdf": b"%PDF-", ".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}
# Looked for in this order: a GST certificate also mentions PAN, so PAN comes last.
MARKERS = [("aadhaar", r"aadhaar"), ("fssai", r"fssai|food safety"), ("gst", r"gst registration|gstin"),
           ("bank", r"cancelled cheque|bank details|bank letter|ifsc"), ("pan", r"permanent account number|\bpan\b")]


def needed(v):
    return rules.required_documents({"gstin": "", **v})


def check_file(name, data):
    magic = MAGIC.get(name[name.rfind("."):].lower() if "." in name else "")
    if not magic or not data.startswith(magic):
        raise ValueError("Use a real PDF, JPG or PNG file.")
    if len(data) > MAX_BYTES:
        raise ValueError("The file is larger than 2 MB.")


def _text(data):
    if not data.startswith(b"%PDF-"):
        return ""
    try:
        return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages[:3])[:20000]
    except Exception:  # pypdf raises many types on damaged files; all mean "a person has to look"
        return ""


def _labelled(text, labels):
    match = re.search(rf"^\s*(?:{labels})\s*:\s*(.+?)\s*$", text, re.IGNORECASE | re.MULTILINE)
    return match.group(1) if match else ""


def read(name, data):
    """Returns what the file appears to be and the values found in it. Nothing is guessed."""
    check_file(name, data)
    text = _text(data)
    heading = " ".join(text.strip().splitlines()[:2])
    kind = next((k for scope in (heading, text) for k, words in MARKERS if re.search(words, scope, re.IGNORECASE)), "")
    fields = {}
    if kind == "pan":
        fields = {"pan": _labelled(text, "pan|permanent account number"), "name": _labelled(text, "name")}
    elif kind == "aadhaar":
        digits = re.sub(r"\D", "", _labelled(text, "aadhaar number|aadhaar"))
        fields = {"name": _labelled(text, "name"), "last4": digits[-4:] if len(digits) == 12 else ""}
    elif kind == "gst":
        fields = {"gstin": _labelled(text, "gstin"), "business": _labelled(text, "legal name|trade name")}
    elif kind == "bank":
        fields = {"holder": _labelled(text, "account holder|account name"), "ifsc": _labelled(text, "ifsc"),
                  "account": _labelled(text, "account number|account no")}
    elif kind == "fssai":
        fields = {"fssai": _labelled(text, "licence number|license number|fssai number"),
                  "business": _labelled(text, "business name|name")}
    return {"name": name[-80:], "data": data, "looks_like": kind, "fields": {k: v for k, v in fields.items() if v}}


def summary(docs):
    """Everything about the documents except the files themselves."""
    return {k: {x: d[x] for x in ("name", "looks_like", "fields")} for k, d in docs.items()}


# ---------- sample documents ----------

def make_pdf(lines):
    escape = lambda s: s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    body = ["BT /F1 12 Tf 60 780 Td 20 TL"] + [f"({escape(line)}) Tj T*" for line in lines] + ["ET"]
    stream = "\n".join(body).encode("latin-1", "replace")
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n" % len(stream) + stream + b"\nendstream",
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + obj + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)
    return bytes(out)


def sample(kind, v):
    holder = v["owner"] if v["type"] == rules.INDIVIDUAL else v["business"]
    heading, lines = {
        "pan": ("PAN (permanent account number) details", [f"Name: {holder}", f"PAN: {v['pan']}"]),
        "aadhaar": ("Aadhaar details", [f"Name: {v['owner']}", "Aadhaar number: XXXX XXXX 0000"]),
        "gst": ("GST registration details", [f"Legal name: {v['business']}", f"GSTIN: {v['gstin']}"]),
        "bank": ("Cancelled cheque - bank details", [f"Account holder: {v['holder']}",
                                                   f"Account number: {v['account']}", f"IFSC: {v['ifsc']}"]),
        "fssai": ("FSSAI licence details", [f"Business name: {v['business']}", f"Licence number: {v['fssai']}"]),
    }[kind]
    if kind == "aadhaar":
        lines[1] = "Aadhaar number: 0000 0000 4321"  # not a real number: real ones never start with 0
    data = make_pdf(["SAMPLE TEST DOCUMENT - NOT REAL", heading, ""] + lines)
    return read(f"sample-{kind}.pdf", data)


def samples_for(v, example=""):
    """Sample documents that agree with the typed details, except where an example is about a difference."""
    docs = {kind: sample(kind, v) for kind in needed(v)}
    if example == samples.CASE6:
        docs["bank"] = sample("bank", {**v, "account": "990011223344"})
    if example == samples.CASE7:
        docs["pan"] = docs["bank"]
    return docs
