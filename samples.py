"""Made-up data for the demo cases and the sample history. None of it is a real business."""
from rules import gstin_check_digit


def gstin(pan, state="29"):
    first14 = f"{state}{pan}1Z"
    return first14 + gstin_check_digit(first14)


def vendor(**kw):
    base = dict(business="", type="Company", service="Food supplier", owner="", email="",
                pan="", gstin="", holder="", account="", ifsc="", fssai="")
    return {**base, **kw}


SPARKLE = vendor(business="Sparkle Wash Services", type="Firm (partnership)", service="Laundry",
                 email="hello@sparklewash.example", pan="AAGFS4521K", holder="Sparkle Wash Services",
                 account="50100234567891", ifsc="HDFC0000123")
KAVERI = vendor(business="Kaveri Dairy Supplies Private Limited", email="accounts@kaveridairy.example",
                pan="AAECK2468M", gstin=gstin("AAECK2468M"), holder="Kaveri Dairy Supplies Pvt Ltd",
                account="200012345678", ifsc="CNRB0000789", fssai="21234567890123")
NANDINI = vendor(business="Nandini Vegetables", type="Firm (partnership)", email="nandini@mail.example",
                 pan="AAEFN1357K", holder="Nandini Vegetables", account="300045678912", ifsc="SBIN0004567")
SEEDS = [(SPARKLE, "2026-12-01 10:15"), (KAVERI, "2026-12-03 16:40"), (NANDINI, "2026-12-21 11:05")]

FIXIT_PAN = "AAFCF9012J"
CASE3 = "3. Held: PAN and GSTIN from different businesses"
CASE6 = "6. Held: typed account differs from the cheque"
CASE7 = "7. Held: wrong document attached"
BLANK = "Start blank"
DEMOS = {
    BLANK: vendor(),
    "1. Approved: clean food supplier": vendor(
        business="Annapurna Foods Private Limited", email="accounts@annapurna.example", pan="AABCA1234F",
        gstin=gstin("AABCA1234F"), holder="Annapurna Foods Pvt Ltd", account="912010045678123",
        ifsc="UTIB0000456", fssai="11223344556677"),
    "Approved: small vendor without GST": vendor(
        business="Ramesh Repairs", type="Individual", service="Maintenance", owner="Ramesh Kumar",
        email="ramesh@mail.example", pan="ABCPK4321M", holder="Ramesh Kumar", account="445566778899",
        ifsc="PUNB0012300"),
    "2. Held: bank account in someone else's name": vendor(
        business="Green Leaf Caterers Private Limited", email="billing@greenleaf.example", pan="AAECG5678H",
        gstin=gstin("AAECG5678H"), holder="Rakesh Sharma", account="334455667788", ifsc="SBIN0001234",
        fssai="22334455667788"),
    CASE3: vendor(
        business="FixIt Maintenance Private Limited", service="Maintenance", email="ops@fixit.example",
        pan=FIXIT_PAN, gstin=gstin("AAGCM3456Q"), holder="FixIt Maintenance Pvt Ltd", account="778899001122",
        ifsc="ICIC0000789"),
    "4. Rejected: bank account used by another vendor": vendor(
        business="QuickClean Laundry", type="Firm (partnership)", service="Laundry", email="quickclean@mail.example",
        pan="AAKFQ7788L", holder="QuickClean Laundry", account=SPARKLE["account"], ifsc=SPARKLE["ifsc"]),
    "5. Held: approved vendor sends new bank details": {
        **KAVERI, "email": "accounts@kaveri-payments.example", "account": "998877665544", "ifsc": "YESB0000321"},
    CASE6: vendor(
        business="Madhuram Sweets Private Limited", email="accounts@madhuram.example", pan="AABCM6655K",
        gstin=gstin("AABCM6655K"), holder="Madhuram Sweets Pvt Ltd", account="667788990011",
        ifsc="ICIC0001122", fssai="31234567890123"),
    CASE7: vendor(
        business="BrightSpark Electricals", type="Firm (partnership)", service="Maintenance",
        email="hello@brightspark.example", pan="AAGFB4455R", holder="BrightSpark Electricals",
        account="556677889900", ifsc="SBIN0009988"),
}
