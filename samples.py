"""Made-up test data for the demo. None of it belongs to a real business."""
from rules import gstin_check_digit

def gstin(pan, state="29"):
    first14 = f"{state}{pan}1Z"
    return first14 + gstin_check_digit(first14)

def vendor(**kw):
    base = dict(business="", type="Company", service="Food supplier", owner="", email="",
                pan="", gstin="", holder="", account="", ifsc="", fssai="")
    return {**base, **kw}

# Already approved before the demo starts
EXISTING = [vendor(business="Sparkle Wash Services", type="Firm (partnership)", service="Laundry",
                   email="hello@sparklewash.example", pan="AAGFS4521K", holder="Sparkle Wash Services",
                   account="50100234567891", ifsc="HDFC0000123")]

SAMPLES = {
    "Blank form": vendor(),
    "1. Clean food supplier": vendor(business="Annapurna Foods Private Limited", email="accounts@annapurna.example",
        pan="AABCA1234F", gstin=gstin("AABCA1234F"), holder="Annapurna Foods Pvt Ltd",
        account="912010045678123", ifsc="UTIB0000456", fssai="11223344556677"),
    "2. Bank name mismatch": vendor(business="Green Leaf Caterers Private Limited", email="billing@greenleaf.example",
        pan="AAECG5678H", gstin=gstin("AAECG5678H"), holder="Rakesh Sharma",
        account="334455667788", ifsc="SBIN0001234", fssai="22334455667788"),
    "3. PAN and GSTIN don't match": vendor(business="FixIt Maintenance Private Limited", service="Maintenance",
        email="ops@fixit.example", pan="AAFCF9012J", gstin=gstin("AAGCM3456Q"),
        holder="FixIt Maintenance Pvt Ltd", account="778899001122", ifsc="ICIC0000789"),
    "4. Reused bank account": vendor(business="QuickClean Laundry", type="Firm (partnership)", service="Laundry",
        email="quickclean@mail.example", pan="AAKFQ7788L", holder="QuickClean Laundry",
        account="50100234567891", ifsc="HDFC0000123"),
    "5. Small vendor without GST": vendor(business="Ramesh Repairs", type="Individual", service="Maintenance",
        owner="Ramesh Kumar", email="ramesh@mail.example", pan="ABCPK4321M", holder="Ramesh Kumar",
        account="445566778899", ifsc="PUNB0012300"),
}
