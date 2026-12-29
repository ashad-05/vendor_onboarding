"""Cases, their timeline and proof documents, kept in SQLite."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import rules
import samples

IST = timezone(timedelta(hours=5, minutes=30))
MAX_BYTES = 2 * 1024 * 1024
MAGIC = {".pdf": b"%PDF-", ".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, status TEXT,
    vendor TEXT, seeded INTEGER, demo TEXT, superseded_by INTEGER);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER, time TEXT,
    kind TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS documents (case_id INTEGER PRIMARY KEY, name TEXT, data BLOB);
"""


def path():
    return Path(os.environ.get("VENDOR_DB") or Path(__file__).with_name("vendors.db"))


def now():
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")


def case_id(number):
    return f"VC-{number:04d}"


def number(cid):
    digits = (cid or "")[3:]
    return int(digits) if digits.isascii() and digits.isdigit() and len(digits) < 12 else 0


@contextmanager
def connect():
    db = sqlite3.connect(path(), timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN IMMEDIATE")  # two people submitting at once must not both pass the records check
        yield db
        db.execute("COMMIT")
    finally:
        db.close()  # an unfinished transaction is rolled back here


def init():
    """Create and seed the database. Returns a warning if a damaged file had to be set aside."""
    warning = ""
    try:
        _create()
    except sqlite3.DatabaseError as error:
        if isinstance(error, sqlite3.OperationalError):
            raise  # locked or unwritable is not damage
        path().replace(path().with_suffix(".damaged.db"))
        warning = "The saved data was damaged and has been set aside. Sample data was restored."
        _create()
    return warning


def _create():
    db = sqlite3.connect(path(), timeout=10)
    try:
        db.executescript(SCHEMA)
    finally:
        db.close()
    with connect() as db:
        if not db.execute("SELECT 1 FROM cases LIMIT 1").fetchone():
            _seed(db)


def _seed(db):
    for vendor, when in samples.SEEDS:
        _insert(db, rules.clean(vendor), _cases(db), when + ":00", seeded=True)


def reset():
    with connect() as db:
        for table in ("cases", "events", "documents"):
            db.execute(f"DELETE FROM {table}")
        _seed(db)


def _event(db, num, kind, data, when=None):
    db.execute("INSERT INTO events (case_id, time, kind, data) VALUES (?,?,?,?)",
               (num, when or now(), kind, json.dumps(data)))


def _cases(db):
    events = {}
    for e in db.execute("SELECT * FROM events ORDER BY id"):
        events.setdefault(e["case_id"], []).append({"time": e["time"], "kind": e["kind"], **json.loads(e["data"])})
    docs = {d["case_id"]: d["name"] for d in db.execute("SELECT case_id, name FROM documents")}
    out = []
    for c in db.execute("SELECT * FROM cases ORDER BY id"):
        timeline = events.get(c["id"], [])
        attempts = [e for e in timeline if e["kind"] == "attempt"]
        out.append({"id": case_id(c["id"]), "created": c["created"], "status": c["status"],
                    "vendor": json.loads(c["vendor"]), "seeded": bool(c["seeded"]), "demo": c["demo"],
                    "superseded": c["superseded_by"] is not None, "timeline": timeline,
                    "attempts": [a["vendor"] for a in attempts], "results": attempts[-1]["results"],
                    "message": [e["message"] for e in timeline if "message" in e][-1],
                    "document": docs.get(c["id"])})
    return out


def cases():
    with connect() as db:
        return _cases(db)


def get(cid):
    return next((c for c in cases() if c["id"] == cid), None)


def _scope(all_cases, demo):
    """Demo cases are compared with the seeded history only, so they give the same result every time."""
    if not demo:
        return all_cases
    return [{**c, "superseded": False} for c in all_cases if c["seeded"]]


def _attempt(db, num, vendor, others, when=None):
    status, results, _ = rules.assess(vendor, others, own_id=case_id(num))
    _event(db, num, "attempt", {"vendor": vendor, "results": results, "status": status,
                                "message": rules.draft(vendor, status, results)}, when)
    db.execute("UPDATE cases SET status=?, vendor=? WHERE id=?", (status, json.dumps(vendor), num))


def _insert(db, vendor, others, when=None, seeded=False, demo=None):
    when = when or now()
    num = db.execute("INSERT INTO cases (created, status, vendor, seeded, demo) VALUES (?,?,?,?,?)",
                     (when, "Pending", json.dumps(vendor), seeded, demo)).lastrowid
    _attempt(db, num, vendor, others, when)
    return num


def _delete(db, num):
    db.execute("DELETE FROM cases WHERE id=?", (num,))
    db.execute("DELETE FROM events WHERE case_id=?", (num,))
    db.execute("DELETE FROM documents WHERE case_id=?", (num,))
    db.execute("UPDATE cases SET superseded_by=NULL WHERE superseded_by=?", (num,))


def submit(raw, demo=None):
    """Returns (case id, whether an earlier run of this demo case was cleared)."""
    vendor = rules.clean(raw)
    with connect() as db:
        earlier = db.execute("SELECT id FROM cases WHERE demo=?", (demo,)).fetchall() if demo else []
        for row in earlier:
            _delete(db, row["id"])
        num = _insert(db, vendor, _scope(_cases(db), demo), demo=demo)
    return case_id(num), bool(earlier)


def _pending(db, cid):
    case = next((c for c in _cases(db) if c["id"] == cid), None)
    if not case or case["status"] != "Pending":
        raise ValueError("Only a pending case can be changed.")
    return case


def resubmit(cid, raw):
    vendor = rules.clean(raw)
    with connect() as db:
        case = _pending(db, cid)
        _attempt(db, number(cid), vendor, _scope(_cases(db), case["demo"]))


def approval_blockers(case, all_cases):
    blockers = [r["found"] for r in case["results"][:2] if r["status"] == "fail"]
    # Checked again now, because another case may have been approved since this one was submitted.
    records = rules.check_records(case["vendor"], _scope(all_cases, case["demo"]), case["id"])
    if records["status"] == "reject":
        blockers.append(records["found"])
    return blockers


def review(cid, action, reason):
    """action is 'approve', 'reject' or 'ask'."""
    reason = reason.strip()
    if not reason:
        raise ValueError("Write a reason first.")
    with connect() as db:
        case = _pending(db, cid)
        everyone = _cases(db)
        if action == "approve":
            blockers = approval_blockers(case, everyone)
            if blockers:
                raise ValueError("Cannot approve yet. " + " ".join(blockers))
        status = {"approve": "Approved", "reject": "Rejected", "ask": "Pending"}[action]
        vendor, results = case["vendor"], case["results"]
        message = rules.draft(vendor, status, results, note=reason if action == "ask" else "",
                              reviewed=action != "ask")
        _event(db, number(cid), "review", {"action": action, "reason": reason, "status": status, "message": message})
        db.execute("UPDATE cases SET status=? WHERE id=?", (status, number(cid)))
        if action == "approve":
            for old in everyone:
                changed = (old["id"] != cid and old["status"] == "Approved"
                           and old["vendor"]["pan"] == vendor["pan"]
                           and rules.account_key(old["vendor"]["account"]) != rules.account_key(vendor["account"])
                           and rules.compare_names(old["vendor"]["business"], vendor["business"]) == "same")
                if changed:
                    db.execute("UPDATE cases SET superseded_by=? WHERE id=?", (number(cid), number(old["id"])))


def attach(cid, name, data):
    name = Path(name).name[-80:]
    magic = MAGIC.get(Path(name).suffix.lower())
    if not magic or not data.startswith(magic):
        raise ValueError("Use a real PDF, JPG or PNG file.")
    if len(data) > MAX_BYTES:
        raise ValueError("The file is larger than 2 MB.")
    with connect() as db:
        if not db.execute("SELECT 1 FROM cases WHERE id=?", (number(cid),)).fetchone():
            raise ValueError("That case no longer exists.")
        db.execute("INSERT OR REPLACE INTO documents VALUES (?,?,?)", (number(cid), name, data))
        _event(db, number(cid), "document", {"name": name})


def document(cid):
    with connect() as db:
        row = db.execute("SELECT name, data FROM documents WHERE case_id=?", (number(cid),)).fetchone()
    return (row["name"], row["data"]) if row else None
