import unittest
import rules
from tests.helpers import vendor, person, case, gstin

def status(v, cases=()):
    if hasattr(rules, "assess"):
        return rules.assess(v, list(cases))[0]
    # Old code: same question, asked the old way. Only approved vendors were compared.
    v = rules.clean(v)
    old = [c["vendor"] for c in cases if c["status"] == "Approved"]
    return rules.decide([f(v, old) if f is rules.duplicates else f(v) for _, f in rules.CHECKS])

def results(v, cases=()):
    return {r["check"]: r for r in rules.assess(v, list(cases))[1]}

class WrongApprovals(unittest.TestCase):
    def test_1_similar_names_are_not_approved(self):
        self.assertEqual(status(person("Ramesh Kumar", "Rakesh Kumar")), "Pending")
        self.assertEqual(status(person("Sunita Devi", "Sunila Devi", pan="ABCPD4321M")), "Pending")

    def test_2_names_in_hindi_or_only_suffixes(self):
        self.assertEqual(status(person("रमेश कुमार", "सुरेश यादव")), "Pending")
        self.assertEqual(status(vendor(business="M S Company", holder="Pvt Ltd", pan="AABCM1234F")), "Pending")

    def test_3_different_legal_entity(self):
        self.assertEqual(status(vendor(holder="Annapurna Foods LLP")), "Pending")

    def test_4_leading_zeros(self):
        other = case(vendor(business="Sparkle Wash", holder="Sparkle Wash", pan="AAGFS4521K", account="50100234567891"))
        self.assertEqual(status(vendor(account="0050100234567891"), [other]), "Rejected")

    def test_5_pending_and_rejected_cases_are_compared(self):
        for s in ("Rejected", "Pending"):
            self.assertEqual(status(vendor(account="999888777666"), [case(vendor(), s)]), "Pending")
            shared = case(vendor(business="Other Ltd", pan="AABCO1111K"), s)
            self.assertEqual(status(vendor(), [shared]), "Pending")

    def test_6_junk_values(self):
        for bad in (dict(account="000000000"), dict(fssai="0" * 14), dict(gstin=gstin("AABCA1234F", "00")),
                    dict(account="९१२०१००४५६७८")):
            with self.subTest(bad):
                self.assertEqual(status(vendor(**bad)), "Pending")

class WrongHoldsAndMessages(unittest.TestCase):
    def test_7_same_vendor_again_is_not_called_fraud(self):
        out = status(vendor(), [case(vendor())])
        self.assertEqual(out, "Rejected")
        _, res, msg = rules.assess(vendor(), [case(vendor())])
        self.assertIn("already registered", msg.lower())
        self.assertNotIn("fraud", (msg + str(res)).lower())

    def test_8_new_bank_account_is_a_change_request(self):
        self.assertEqual(status(vendor(account="111222333444"), [case(vendor(email="old@b.example"))]), "Pending")
        _, _, msg = rules.assess(vendor(account="111222333444", email="new@evil.example"),
                                 [case(vendor(email="old@b.example"))])
        self.assertIn("To: old@b.example", msg)
        self.assertNotIn("new@evil.example", msg)

    def test_9_word_order_and_spacing(self):
        self.assertEqual(status(person("Ramesh Kumar", "Kumar Ramesh")), "Approved")
        self.assertEqual(status(vendor(business="Green Leaf Private Limited", holder="Greenleaf Pvt. Ltd.",
                                       pan="AABCG1234F")), "Approved")

    def test_10_bad_gstin_asks_only_for_gstin(self):
        good = gstin("AABCA1234F")
        _, res, _ = rules.assess(vendor(gstin=good[:4] + "Z" + good[5:]), [])
        asks = [r["ask"] for r in res if r["ask"]]
        self.assertEqual(len(asks), 1, asks)
        self.assertIn("GSTIN", asks[0])

    def test_11_hyphens(self):
        self.assertEqual(status(vendor(account="9120-1004-5678-123")), "Approved")

class Crashes(unittest.TestCase):
    def test_12_devanagari_digits_in_gstin(self):
        self.assertEqual(status(vendor(gstin="२९AABCA1234F1Z5")), "Pending")

class DecisionRules(unittest.TestCase):
    def test_pan_fifth_letter(self):
        self.assertEqual(status(vendor(pan="AABCZ1234F")), "Pending")
        self.assertEqual(status(person("Kumar Ramesh", "Ramesh Kumar", pan="ABCPR4321M")), "Approved")
        self.assertEqual(status(person(pan="ABCPZ4321M")), "Pending")

    def test_name_reasons(self):
        for holder, word in (("Ramesh Kumaar", "spelling"), ("R Kumar", "initial"),
                             ("Ramesh Repairs", "trade name"), ("Mohan Lal", "different")):
            r = results(person(holder=holder))["Bank account name"]
            self.assertEqual((r["status"], word in r["found"].lower()), ("fail", True), r["found"])
        r = results(vendor(holder="Annapurna Foods LLP"))["Bank account name"]
        self.assertIn("legal", r["found"].lower())

    def test_duplicates_table(self):
        base = vendor()
        approved = [case(base)]
        rows = [(base, "Rejected", "already registered"),
                (vendor(account="111222333444"), "Pending", "bank-detail change"),
                (vendor(business="Annapurna Sweets Private Limited", holder="Annapurna Sweets Pvt Ltd"),
                 "Pending", "two businesses"),
                (vendor(pan="AABCA9999F"), "Rejected", "different PAN")]
        for v, want, words in rows:
            with self.subTest(words):
                out, res, _ = rules.assess(v, approved)
                self.assertEqual(out, want)
                self.assertIn(words.lower(), res[-1]["found"].lower())
        for s in ("Pending", "Rejected"):
            out, res, _ = rules.assess(base, [case(base, s)])
            self.assertEqual(out, "Pending")
            self.assertEqual(res[-1]["matches"][0]["case"], "VC-0001")

    def test_strictest_wins_and_all_matches_shown(self):
        a = case(vendor(account="111222333444"), case_id="VC-0001")
        b = case(vendor(business="Other Private Limited", pan="AABCO1111K"), case_id="VC-0002")
        out, res, msg = rules.assess(vendor(), [a, b])
        self.assertEqual(out, "Rejected")
        self.assertEqual({m["case"] for m in res[-1]["matches"]}, {"VC-0001", "VC-0002"})
        self.assertNotIn("Other", msg)

    def test_own_case_is_ignored(self):
        self.assertEqual(rules.assess(vendor(), [case(vendor(), "Pending")], own_id="VC-0001")[0], "Approved")

if __name__ == "__main__":
    unittest.main()
