"""All the checks and the decision logic. No screen code here."""
import re
from difflib import SequenceMatcher

TYPES = ["Company", "Firm (partnership)", "Individual"]
SERVICES = ["Food supplier", "Laundry", "Maintenance"]
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

def gstin_check_digit(first14):
    total = 0
    for i, c in enumerate(first14):
        p = CHARS.index(c) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return CHARS[(36 - total % 36) % 36]

def clean(v):
    """Tidy up what the vendor typed."""
    d = {k: (v.get(k) or "").strip() for k in v}
    for k in ("pan", "gstin", "ifsc", "account", "fssai"):
        d[k] = d.get(k, "").replace(" ", "").upper()
    return d

def result(name, status, detail, ask=""):
    return {"check": name, "status": status, "detail": detail, "ask": ask}

def completeness(v):
    need = {"business": "business name", "email": "contact email", "pan": "PAN",
            "holder": "bank account holder name", "account": "bank account number", "ifsc": "IFSC code"}
    if v["type"] == "Individual":
        need["owner"] = "owner's name as on PAN"
    if v["service"] == "Food supplier":
        need["fssai"] = "FSSAI licence number"
    missing = [label for k, label in need.items() if not v.get(k)]
    if missing:
        text = ", ".join(missing)
        return result("Completeness", "fail", f"Missing: {text}.", f"Please send your {text}.")
    return result("Completeness", "pass", "All required details are present.")

def formats(v):
    bad = []
    if v["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v["email"]):
        bad.append("email address")
    if v["pan"]:
        if not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", v["pan"]):
            bad.append("PAN (5 letters, 4 digits, 1 letter)")
        else:
            expected = {"Company": "C", "Firm (partnership)": "F", "Individual": "P"}[v["type"]]
            if v["pan"][3] != expected:
                bad.append(f"PAN (the 4th letter should be {expected} for this business type)")
    g = v["gstin"]
    if g:
        if not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", g) or gstin_check_digit(g[:14]) != g[14]:
            bad.append("GSTIN (pattern or check digit is wrong, possibly a typo)")
    if v["ifsc"] and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", v["ifsc"]):
        bad.append("IFSC code")
    if v["account"] and not re.fullmatch(r"\d{9,18}", v["account"]):
        bad.append("bank account number (9 to 18 digits)")
    if v["service"] == "Food supplier" and v["fssai"] and not re.fullmatch(r"\d{14}", v["fssai"]):
        bad.append("FSSAI licence number (14 digits)")
    if bad:
        text = "; ".join(bad)
        return result("Format", "fail", f"Invalid: {text}.", f"Please check and resend: {text}.")
    note = "" if g else " No GSTIN given, so GST checks were skipped."
    return result("Format", "pass", "Everything provided is in a valid format." + note)

def consistency(v):
    if not v["gstin"]:
        return result("Consistency", "skip", "Not GST registered. Small vendors are not blocked for this.")
    if len(v["gstin"]) < 12 or not v["pan"]:
        return result("Consistency", "skip", "Needs both a PAN and a full GSTIN.")
    inside = v["gstin"][2:12]
    if inside != v["pan"]:
        return result("Consistency", "fail", f"The GSTIN belongs to PAN {inside}, but the PAN entered is {v['pan']}.",
                      "Your PAN and GSTIN do not belong to the same business. Please send the matching pair.")
    return result("Consistency", "pass", "The PAN inside the GSTIN matches the PAN entered.")

def normal_name(s):
    s = re.sub(r"[^a-z0-9 ]", " ", s.lower().replace("&", " and "))
    drop = {"pvt", "private", "ltd", "limited", "llp", "m", "s", "mr", "mrs", "ms", "co", "company"}
    return " ".join(w for w in s.split() if w not in drop)

def name_match(v):
    legal = v["owner"] if v["type"] == "Individual" else v["business"]
    if not legal or not v["holder"]:
        return result("Name match", "skip", "A name is missing.")
    score = SequenceMatcher(None, normal_name(legal), normal_name(v["holder"])).ratio()
    detail = f"'{v['holder']}' compared with '{legal}': {score:.0%} similar."
    if score >= 0.90:
        return result("Name match", "pass", detail)
    return result("Name match", "fail", detail + " Needs a person to review.",
                  f"The bank account name does not match '{legal}'. Please send a cancelled cheque or bank letter.")

def duplicates(v, vendors):
    hits = []
    for old in vendors:
        if v["pan"] and v["pan"] == old["pan"]:
            hits.append(f"PAN is already registered to {old['business']}")
        if v["account"] and v["account"] == old["account"]:
            hits.append(f"bank account is already used by {old['business']}")
    if hits:
        return result("Duplicates", "reject", "Possible fraud or double entry: " + "; ".join(hits) + ".")
    return result("Duplicates", "pass", "PAN and bank account are not used by any approved vendor.")

CHECKS = [("Completeness", completeness), ("Format", formats), ("Consistency", consistency),
          ("Name match", name_match), ("Duplicates", duplicates)]

def decide(results):
    states = [r["status"] for r in results]
    if "reject" in states:
        return "Rejected"
    return "Pending" if "fail" in states else "Approved"

def message(v, status, results):
    hello = f"To: {v['email'] or '(no email given)'}\n\nHello {v['business'] or 'there'},\n\n"
    if status == "Approved":
        body = "Your vendor registration has been approved. Welcome aboard."
    elif status == "Rejected":
        # Deliberately vague: do not tell a possible fraudster what was detected.
        body = "We are unable to approve your registration. Please contact our accounts team."
    else:
        asks = "\n".join(f"- {r['ask']}" for r in results if r["ask"])
        body = f"Your registration is on hold. To continue, we need the following:\n{asks}"
    return hello + body + "\n\nThank you,\nAccounts Team"
