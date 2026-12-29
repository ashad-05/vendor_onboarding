"""Clean-up, the five checks, the decision and the draft message. No screen or database code."""
import re
import unicodedata
from difflib import SequenceMatcher

TYPES = ["Company", "Firm (partnership)", "Individual"]
SERVICES = ["Food supplier", "Laundry", "Maintenance"]
FOOD = "Food supplier"
INDIVIDUAL = "Individual"
CHECK_NAMES = ["Required details", "Formats", "Tax IDs", "Bank account name", "Documents", "Existing records"]
ID_FIELDS = ("pan", "gstin", "ifsc", "account", "fssai")
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
STATE_CODES = {f"{n:02d}" for n in range(1, 39)} | {"97", "99"}


def gstin_check_digit(first14):
    total = 0
    for i, c in enumerate(first14):
        product = CHARS.index(c) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return CHARS[(36 - total % 36) % 36]


def clean(v):
    out = {k: " ".join((v.get(k) or "").split()) for k in v}
    for k in ID_FIELDS:
        value = re.sub(r"[\s\-\u2010-\u2015]", "", out.get(k, ""))
        # Upper-casing some non-ASCII letters yields ASCII ones, which would let them slip through.
        out[k] = value.upper() if value.isascii() else value
    if out.get("type") != INDIVIDUAL:
        out["owner"] = ""
    if out.get("service") != FOOD:
        out["fssai"] = ""
    return out


def result(check, status, compared, found, ask="", **extra):
    return {"check": check, "status": status, "compared": compared, "found": found, "ask": ask, **extra}


# ---------- formats ----------

def pan_ok(pan, business_type):
    letter = {"Company": "C", "Firm (partnership)": "F", INDIVIDUAL: "P"}[business_type]
    return bool(re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan)) and pan[3] == letter


def gstin_ok(g):
    return (bool(re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", g))
            and g[:2] in STATE_CODES and gstin_check_digit(g[:14]) == g[14])


def number_ok(value, pattern):
    return bool(re.fullmatch(pattern, value)) and len(set(value)) > 1


def check_required(v):
    need = {"business": "business name", "email": "contact email", "pan": "PAN",
            "holder": "account holder name", "account": "account number", "ifsc": "IFSC code"}
    if v["type"] == INDIVIDUAL:
        need["owner"] = "owner's name as on PAN"
    if v["service"] == FOOD:
        need["fssai"] = "FSSAI licence number"
    missing = [label for k, label in need.items() if not v.get(k)]
    compared = f"{len(need)} details needed for this type of vendor"
    if missing:
        text = ", ".join(missing)
        return result(CHECK_NAMES[0], "fail", compared, f"Missing: {text}.", f"Please send your {text}.")
    return result(CHECK_NAMES[0], "pass", compared, "All are filled in.")


def check_formats(v):
    bad, checked = [], []

    def test(value, label, ok, hint):
        if value:
            checked.append(label)
            if not ok:
                bad.append(f"{label} ({hint})")

    test(v["email"], "email", re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v["email"]), "name@domain")
    letter = {"Company": "C", "Firm (partnership)": "F", INDIVIDUAL: "P"}[v["type"]]
    test(v["pan"], "PAN", pan_ok(v["pan"], v["type"]),
         f"5 letters, 4 digits, 1 letter; 4th letter {letter} for this business type")
    test(v["gstin"], "GSTIN", gstin_ok(v["gstin"]), "15 characters; state code, pattern or check character is wrong")
    test(v["ifsc"], "IFSC", re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", v["ifsc"]), "4 letters, a zero, 6 characters")
    test(v["account"], "account number", number_ok(v["account"], r"[0-9]{9,18}"),
         "9 to 18 digits, not one repeated digit")
    test(v["fssai"], "FSSAI", number_ok(v["fssai"], r"[0-9]{14}"), "14 digits, not one repeated digit")
    compared = "Pattern of " + (", ".join(checked) or "nothing, no values given")
    if bad:
        text = "; ".join(bad)
        return result(CHECK_NAMES[1], "fail", compared, f"Not valid: {text}.", f"Please check and resend: {text}.")
    return result(CHECK_NAMES[1], "pass", compared, "All patterns are valid.")


# ---------- names ----------

SUFFIXES = [(("limited", "liability", "partnership"), "llp"), (("private", "limited"), "private limited"),
            (("pvt", "ltd"), "private limited"), (("private", "ltd"), "private limited"),
            (("pvt", "limited"), "private limited"), (("llp",), "llp"),
            (("limited",), "limited"), (("ltd",), "limited")]


def parse_name(name):
    """Split a name into (words, legal suffix), keeping letters of every script."""
    s = unicodedata.normalize("NFKC", name or "").casefold()
    s = re.sub(r"^\s*m\s*/\s*s\b\.?", " ", s)
    s = re.sub(r"\(\s*p\s*\)", " private ", s).replace("&", " and ")
    kept = []
    for c in s:
        category = unicodedata.category(c)
        if category[0] in "LMN":  # M keeps Hindi vowel signs attached to their letters
            kept.append(c)
        elif category != "Cf" and c not in "'\u2019":
            kept.append(" ")
    words = ["company" if w == "co" else w for w in "".join(kept).split()]
    for ending, suffix in SUFFIXES:
        if tuple(words[-len(ending):]) == ending:
            return words[:-len(ending)], suffix
    return words, ""


def compare_names(expected, given):
    """'same' is the only result that can pass. The others only choose what to tell the reviewer."""
    (a, a_suffix), (b, b_suffix) = parse_name(expected), parse_name(given)
    if not a or not b:
        return "empty"
    if sorted(a) == sorted(b) or "".join(a) == "".join(b):
        return "same" if a_suffix == b_suffix else "suffix"
    left, right = list(a), list(b)
    for word in a:
        if word in right:
            left.remove(word)
            right.remove(word)
    if left and len(left) == len(right) and all(
            min(len(x), len(y)) == 1 and x[0] == y[0] for x, y in zip(sorted(left), sorted(right))):
        return "initials"
    score = SequenceMatcher(None, "".join(sorted(a)), "".join(sorted(b))).ratio()
    return "spelling" if score >= 0.75 else "different"


NAME_REASONS = {
    "empty": ("A name has no identifying words, so it cannot be compared.",
              "Please send the full registered name and the full account holder name."),
    "suffix": ("Same words but a different legal form (for example Private Limited and LLP).",
               "Please confirm which legal entity owns the bank account and send a cancelled cheque or bank letter."),
    "initials": ("Initials are used where a full name is expected.",
                 "Please send a cancelled cheque or bank letter showing the full name."),
    "spelling": ("Spelling differs. Similar names can belong to different people.",
                 "Please send a cancelled cheque or bank letter so we can confirm the account holder's name."),
    "trade": ("The account is in the trade name, not the owner's name.",
              "Please send a bank letter showing that you own the account held in the trade name."),
    "different": ("A clearly different name.",
                  "The account is in a different name. Please send a cancelled cheque or bank letter explaining why."),
}


def check_bank_name(v):
    expected = v["owner"] if v["type"] == INDIVIDUAL else v["business"]
    if not expected or not v["holder"]:
        return result(CHECK_NAMES[3], "skip", "Account holder against registered name", "A name is missing.")
    compared = f"Account holder '{v['holder']}' with '{expected}'"
    verdict = compare_names(expected, v["holder"])
    if verdict == "same":
        return result(CHECK_NAMES[3], "pass", compared, "Same name, allowing for word order, spacing and Pvt Ltd.")
    if v["type"] == INDIVIDUAL and compare_names(v["business"], v["holder"]) == "same":
        verdict = "trade"
    found, ask = NAME_REASONS[verdict]
    return result(CHECK_NAMES[3], "fail", compared, found, ask)


def check_tax_ids(v):
    name = CHECK_NAMES[2]
    pan, g = v["pan"], v["gstin"]
    if not pan_ok(pan, v["type"]):
        return result(name, "skip", "PAN with name and GSTIN", "Needs a valid PAN first.")
    individual = v["type"] == INDIVIDUAL
    owner_or_business = v["owner"] if individual else v["business"]
    words = parse_name(owner_or_business)[0]
    # Indian name order varies, so any word of a person's name may be the surname.
    initials = {w[0].upper() for w in (words if individual else words[:1])}
    problems, asks, notes = [], [], []
    compared = [f"PAN 5th letter {pan[4]} with '{owner_or_business or '(no name)'}'"]
    if pan[4] in initials:
        notes.append("PAN letter matches the name.")
    else:
        problems.append(f"PAN 5th letter {pan[4]} does not match the name given.")
        asks.append("Please send a copy of your PAN card and confirm the name registered on it.")
    if not g:
        notes.append("Not GST registered, so no GSTIN to compare. This alone does not block a vendor.")
    elif not gstin_ok(g):
        notes.append("GSTIN is not valid, so it was not compared.")
    else:
        compared.append(f"PAN inside GSTIN {g[2:12]} with PAN entered {pan}")
        if g[2:12] == pan:
            notes.append("GSTIN contains the same PAN.")
        else:
            problems.append(f"GSTIN contains PAN {g[2:12]}, not {pan}.")
            asks.append("Your PAN and GSTIN do not belong to the same business. Please send the matching pair.")
    return result(name, "fail" if problems else "pass", "; ".join(compared),
                  " ".join(problems or notes), " ".join(asks))


# ---------- documents ----------

DOCUMENT_NAMES = {"pan": "PAN document", "aadhaar": "Aadhaar of the owner", "gst": "GST certificate",
                  "bank": "cancelled cheque or bank letter", "fssai": "FSSAI licence"}
FIELD_NAMES = {"pan": "PAN", "name": "name", "gstin": "GSTIN", "business": "business name", "ifsc": "IFSC",
               "holder": "account holder", "account": "account number", "fssai": "FSSAI number"}
EXPECTED_FIELDS = {"pan": ["pan", "name"], "aadhaar": ["name"], "gst": ["gstin", "business"],
                   "bank": ["holder", "account", "ifsc"], "fssai": ["fssai", "business"]}


def required_documents(v):
    kinds = ["pan"] + (["aadhaar"] if v["type"] == INDIVIDUAL else []) + (["gst"] if v["gstin"] else [])
    return kinds + ["bank"] + (["fssai"] if v["service"] == FOOD else [])


def compare_value(field, typed, found):
    if field in ("name", "business", "holder"):
        return compare_names(typed, found) == "same"
    found = re.sub(r"[\s\-]", "", found).upper()
    if field == "account":
        return account_key(typed) == account_key(found)
    return typed == found


def document_rows(v, docs):
    """One row per value compared: (document, field, typed, in the document, matches)."""
    rows = []
    person = v["owner"] if v["type"] == INDIVIDUAL else v["business"]
    for kind in required_documents(v):
        doc = docs.get(kind)
        for field in EXPECTED_FIELDS[kind]:
            found = (doc or {}).get("fields", {}).get(field)
            if not found:
                continue
            typed = person if field == "name" else v.get(field, "")
            rows.append((kind, field, typed, found, compare_value(field, typed, found)))
    return rows


def check_documents(v, docs):
    name = CHECK_NAMES[4]
    if docs is None:
        return result(name, "skip", "Typed details against documents", "No documents supplied.", blocking=[])
    kinds = required_documents(v)
    problems, asks, blocking = [], [], []
    for kind in kinds:
        label, doc = DOCUMENT_NAMES[kind], docs.get(kind)
        if not doc:
            problems.append(f"No {label}.")
            asks.append(f"Please attach your {label}.")
            blocking.append(f"No {label}.")
        elif doc["looks_like"] and doc["looks_like"] != kind:
            text = f"Wrong document: the {label} slot holds a {DOCUMENT_NAMES[doc['looks_like']]}."
            problems.append(text)
            asks.append(f"The file sent as your {label} is a different document. Please send the right one.")
            blocking.append(text)
        else:
            unread = [FIELD_NAMES[f] for f in EXPECTED_FIELDS[kind] if f not in doc["fields"]]
            if unread:
                problems.append(f"Could not read {', '.join(unread)} in the {label}. A person must look.")
                asks.append(f"Please send a clear PDF of your {label}.")
    for kind, field, typed, found, same in document_rows(v, docs):
        if not same:
            shown = (lambda s: "ending " + s[-4:]) if field == "account" else (lambda s: f"'{s}'")
            text = (f"{FIELD_NAMES[field].capitalize()} typed {shown(typed)}, but the "
                    f"{DOCUMENT_NAMES[kind]} shows {shown(found)}.")
            problems.append(text)
            asks.append(f"The {FIELD_NAMES[field]} you gave does not match your {DOCUMENT_NAMES[kind]}. "
                        "Please check both.")
            if field not in ("name", "business", "holder"):
                blocking.append(text)
    compared = "Typed details with the " + ", ".join(DOCUMENT_NAMES[k] for k in kinds)
    if problems:
        return result(name, "fail", compared, " ".join(problems), " ".join(dict.fromkeys(asks)), blocking=blocking)
    return result(name, "pass", compared, f"All {len(document_rows(v, docs))} values match.", blocking=[])


# ---------- existing cases ----------

def account_key(account):
    return account.lstrip("0") if re.fullmatch(r"[0-9]+", account or "") else ""


def check_records(v, cases, own_id=None):
    pan = v["pan"] if pan_ok(v["pan"], v["type"]) else ""
    account = account_key(v["account"])
    matches = []

    def add(case, rule, outcome, text):
        matches.append({"case": case["id"], "business": case["vendor"]["business"], "rule": rule,
                        "outcome": outcome, "email": case["vendor"]["email"], "text": text})

    for case in cases:
        if case["id"] == own_id:
            continue
        old = case["vendor"]
        if case["status"] == "Approved":
            same_pan = bool(pan) and pan == old["pan"]
            same_account = bool(account) and account == account_key(old["account"])
            if case.get("superseded"):
                # Its account was replaced, but it still must not turn up under another PAN.
                if same_account and pan and pan != old["pan"]:
                    add(case, "other-pan", "reject", "Same bank account, different PAN")
            elif same_pan and same_account:
                if compare_names(old["business"], v["business"]) == "same":
                    add(case, "registered", "reject", "Already registered: same PAN, account and name")
                else:
                    add(case, "two-businesses", "fail",
                        "Possibly one owner with two businesses: same PAN and account, different name")
            elif same_pan:
                add(case, "bank-change", "fail", "Bank-detail change: same PAN, different account")
            elif same_account and pan:
                add(case, "other-pan", "reject", "Same bank account, different PAN")
            elif same_account:
                add(case, "linked", "fail", "Same bank account; PAN missing or invalid")
        else:
            attempts = case.get("attempts") or [old]
            same_pan = bool(pan) and any(pan == a["pan"] for a in attempts)
            same_account = bool(account) and any(account == account_key(a["account"]) for a in attempts)
            if same_pan or same_account:
                what = " and ".join(w for w, hit in (("PAN", same_pan), ("account", same_account)) if hit)
                add(case, "linked", "fail", f"Same {what} as a {case['status'].lower()} case")

    compared = "PAN and account number with every other case"
    if not matches:
        return result(CHECK_NAMES[5], "pass", compared, "No match.", matches=[])
    status = "reject" if any(m["outcome"] == "reject" for m in matches) else "fail"
    found = " ".join(f"{m['text']} ({m['case']}, {m['business']})." for m in matches)
    return result(CHECK_NAMES[5], status, compared, found, matches=matches)


# ---------- decision and message ----------

def decide(results):
    states = {r["status"] for r in results}
    return "Rejected" if "reject" in states else "Pending" if "fail" in states else "Approved"


def draft(v, status, results, note="", reviewed=False):
    """The message a person may send. It never names another vendor or what gave a fraud away."""
    matches = results[-1].get("matches", [])
    rules_hit = {m["rule"] for m in matches}
    # If the PAN belongs to an approved vendor, write to the address already on file, never the new one.
    on_file = next((m["email"] for m in matches if m["rule"] in ("bank-change", "two-businesses", "registered")), "")
    to = v["email"]
    subject = "Your vendor registration"
    asks = [r["ask"] for r in results if r["ask"]]
    if "other-pan" in rules_hit:
        body = "We are unable to approve this registration. Please contact our accounts team."
    elif "bank-change" in rules_hit:
        to, subject = on_file, "Request to change your bank details"
        body = "We received a request to change the bank details we hold for your business."
        if reviewed and status == "Approved":
            body += " The change has been approved. If you did not ask for it, contact us at once."
        elif reviewed and status == "Rejected":
            body += " We have not made the change."
        else:
            body += (" Nothing has changed yet. Our team will confirm it with you. If you did not ask for this,"
                     " please tell us at once.")
    elif status == "Approved":
        body = "Your vendor registration has been approved."
    elif "registered" in rules_hit and not reviewed:
        to = on_file
        body = ("Your business is already registered with us, so no new registration was made."
                " If you need to change your details, please contact our accounts team.")
    elif status == "Rejected":
        body = "We are unable to approve this registration. Please contact our accounts team."
    else:
        if "two-businesses" in rules_hit:
            to = on_file
            asks.insert(0, "Another business name uses your PAN and bank account. Please tell us how they are related.")
        elif "linked" in rules_hit:
            asks.append("We need to verify some details and will contact you.")
        if note:
            asks.insert(0, note)
        body = "Your registration is on hold. To continue, we need the following:\n" + "\n".join(f"- {a}" for a in asks)
    text = f"Hello,\n\nRegarding: {v['business'] or 'your registration'}\n\n{body}\n\nThank you,\nAccounts Team"
    return {"to": to, "subject": subject, "body": text}


def as_text(message):
    return f"To: {message['to']}\nSubject: {message['subject']}\n\n{message['body']}"


def run_check(index, v, cases, own_id=None, docs=None):
    if index == 4:
        return check_documents(v, docs)
    if index == 5:
        return check_records(v, cases, own_id)
    return (check_required, check_formats, check_tax_ids, check_bank_name)[index](v)


def assess(raw, cases, own_id=None, docs=None):
    v = clean(raw)
    results = [run_check(i, v, cases, own_id, docs) for i in range(len(CHECK_NAMES))]
    status = decide(results)
    return status, results, as_text(draft(v, status, results))
