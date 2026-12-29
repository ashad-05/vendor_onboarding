"""Builds valid made-up vendors for tests."""
from rules import gstin_check_digit

def gstin(pan, state="29"):
    first14 = f"{state}{pan}1Z"
    return first14 + gstin_check_digit(first14)

def vendor(**kw):
    base = dict(business="Annapurna Foods Private Limited", type="Company", service="Food supplier", owner="",
                email="a@b.example", pan="AABCA1234F", gstin="", holder="Annapurna Foods Pvt Ltd",
                account="912010045678123", ifsc="UTIB0000456", fssai="11223344556677")
    return {**base, **kw}

def person(owner="Ramesh Kumar", holder="Ramesh Kumar", **kw):
    return vendor(**{**dict(business="Ramesh Repairs", type="Individual", service="Maintenance", owner=owner,
                            holder=holder, pan="ABCPK4321M", account="445566778899", fssai=""), **kw})

def case(v, status="Approved", case_id="VC-0001", **kw):
    return {"id": case_id, "status": status, "vendor": v, "attempts": [v], "superseded": False, **kw}
