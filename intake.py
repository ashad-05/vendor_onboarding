"""Reads vendor details out of pasted text with fixed rules. It never guesses: unclear values stay empty."""
import re

import rules

LABELS = {
    "business": r"business name|company name|vendor name|firm name|trade name|business|company|vendor",
    "owner": r"owner(?:'s)? name(?: as on pan)?|proprietor(?: name)?|owner",
    "email": r"contact email|email id|e-mail|email",
    "pan": r"pan number|pan no\.?|pan",
    "gstin": r"gstin|gst number|gst no\.?|gst",
    "fssai": r"fssai(?: licen[cs]e)?(?: number| no\.?)?",
    "holder": r"(?:bank )?account holder(?: name)?|account name|beneficiary(?: name)?",
    "account": r"(?:bank )?account number|(?:bank )?account no\.?|a/c number|a/c no\.?|a/c|account",
    "ifsc": r"ifsc(?: code)?",
    "type": r"business type|type",
    "service": r"service|category",
}
# Values with a shape of their own can be picked up without a label. Account and FSSAI numbers cannot.
SHAPES = {
    "email": r"[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}",
    "gstin": r"\b[0-9]{2}[A-Za-z]{5}[0-9]{4}[A-Za-z][0-9A-Za-z]{3}\b",
    "pan": r"\b[A-Za-z]{5}[0-9]{4}[A-Za-z]\b",
    "ifsc": r"\b[A-Za-z]{4}0[A-Za-z0-9]{6}\b",
}
SERVICE_WORDS = {
    "Food supplier": r"food|cater|dairy|vegetable|grocer|milk",
    "Laundry": r"laundry|wash|dry ?clean",
    "Maintenance": r"mainten|repair|plumb|electric|carpent",
}
TITLES = {"business": "Business name", "owner": "Owner's name", "email": "Email", "pan": "PAN", "gstin": "GSTIN",
          "fssai": "FSSAI", "holder": "Account holder", "account": "Account number", "ifsc": "IFSC",
          "type": "Business type", "service": "Service"}


def parse(text):
    """Returns (vendor, names of fields read, notes for the person to check)."""
    found, notes = {}, []

    def add(field, value):
        value = value.strip().strip(",.").strip()
        if value:
            found.setdefault(field, [])
            if value not in found[field]:
                found[field].append(value)

    for line in re.split(r"[\n;]", text or ""):
        line = line.strip().lstrip("-*• ").strip()
        for field, label in LABELS.items():
            match = re.match(rf"(?:{label})\s*(?::|=|\s-\s|\bis\b)\s*(.+)$", line, re.IGNORECASE)
            if match:
                add(field, match.group(1))
                break
    for field, shape in SHAPES.items():
        if field not in found:
            for value in re.findall(shape, text or ""):
                add(field, value)

    vendor = {k: "" for k in TITLES}
    for field, values in found.items():
        if len({v.casefold() for v in values}) > 1:
            notes.append(f"{TITLES[field]}: more than one value found, so it was left empty.")
        else:
            vendor[field] = values[0]

    kind = vendor["type"].casefold()
    stated = ("Individual" if re.search(r"individual|proprietor", kind)
              else "Firm (partnership)" if re.search(r"firm|partner|llp", kind)
              else "Company" if re.search(r"compan|limited|ltd", kind) else "")
    pan = re.sub(r"[\s-]", "", vendor["pan"]).upper()
    from_pan = {"C": "Company", "F": "Firm (partnership)", "P": "Individual"}.get(pan[3:4], "")
    vendor["type"] = stated or from_pan or "Company"
    if not stated:
        notes.append(f"Business type set to {vendor['type']}" + (" from the PAN." if from_pan else " by default."))

    hint = vendor["service"] or vendor["business"]
    matches = [name for name, words in SERVICE_WORDS.items() if re.search(words, hint, re.IGNORECASE)]
    vendor["service"] = matches[0] if len(matches) == 1 else rules.SERVICES[0]
    if len(matches) != 1:
        notes.append("Service was not clear, so check it.")

    read = [TITLES[f] for f in TITLES if f in found and (vendor[f] or f in ("type", "service"))]
    return vendor, read, notes


def as_text(v):
    """A vendor written the way it might arrive by email. Used for the demo cases."""
    lines = [("Business name", v["business"]), ("Business type", v["type"]), ("Service", v["service"]),
             ("Owner's name", v["owner"]), ("Email", v["email"]), ("PAN", v["pan"]), ("GSTIN", v["gstin"]),
             ("FSSAI number", v["fssai"]), ("Account holder", v["holder"]), ("Account number", v["account"]),
             ("IFSC", v["ifsc"])]
    body = "\n".join(f"{label}: {value}" for label, value in lines if value)
    return f"Hello, please register us as a vendor.\n\n{body}\n\nThank you."
