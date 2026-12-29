"""Runs the real screens and storage with a temporary database."""
import os
import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

import samples
import store

APP = str(Path(__file__).parent.parent / "app.py")
EXPECTED = dict(zip([n for n in samples.DEMOS if n != samples.BLANK],
                    ["Approved", "Approved", "Pending", "Pending", "Rejected", "Pending"]))


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        os.environ["VENDOR_DB"] = str(Path(self.folder.name) / "t.db")
        store.init()

    def tearDown(self):
        self.folder.cleanup()

    def demo(self, name):
        cid, _ = store.submit(samples.DEMOS[name], demo=name)
        return store.get(cid)

    def screen(self, **params):
        at = AppTest.from_file(APP, default_timeout=60)
        for k, v in params.items():
            at.query_params[k] = v
        at.run()
        self.assertFalse(at.exception, at.exception)
        return at

    def click(self, at, label):
        next(b for b in at.button if b.label == label).click().run()
        self.assertFalse(at.exception, at.exception)

    def text(self, at):
        return " ".join(m.value for m in at.markdown)


class Store(Base):
    def test_every_demo_case_twice_in_any_order(self):
        for order in (list(EXPECTED), list(EXPECTED)[::-1]):
            for name in order + order:
                self.assertEqual(self.demo(name)["status"], EXPECTED[name], name)
        self.assertEqual(len(store.cases()), len(samples.SEEDS) + len(EXPECTED))

    def test_hand_typed_entries_do_not_change_demo_results(self):
        for name in EXPECTED:
            store.submit(samples.DEMOS[name])
        for name, want in EXPECTED.items():
            self.assertEqual(self.demo(name)["status"], want, name)

    def test_demo_typed_by_hand_is_compared_with_everything(self):
        first = samples.DEMOS["1. Approved: clean food supplier"]
        store.submit(first)
        self.assertEqual(store.get(store.submit(first)[0])["status"], "Rejected")

    def test_bank_change_approval_then_demo_again(self):
        name = "5. Held: approved vendor sends new bank details"
        case = self.demo(name)
        self.assertEqual(case["message"]["to"], samples.KAVERI["email"])
        store.review(case["id"], "approve", "Confirmed by phone on file")
        self.assertEqual(store.get(case["id"])["status"], "Approved")
        self.assertTrue(store.get("VC-0002")["superseded"])
        self.assertEqual(self.demo(name)["status"], "Pending")
        self.assertFalse(store.get("VC-0002")["superseded"])

    def test_review_needs_reason_and_complete_details(self):
        with self.assertRaises(ValueError):
            store.review("VC-0003", "reject", "  ")
        with self.assertRaises(ValueError):
            store.review("VC-0003", "approve", "looks fine")  # seeded case with no FSSAI
        store.review("VC-0003", "ask", "Send the licence")
        self.assertIn("Send the licence", store.get("VC-0003")["message"]["body"])

    def test_second_of_two_sharing_an_account_cannot_be_approved(self):
        base = samples.DEMOS["2. Held: bank account in someone else's name"]
        a, _ = store.submit(base)
        b, _ = store.submit({**base, "business": "Other Caterers Private Limited", "pan": "AAECO1111K",
                             "gstin": samples.gstin("AAECO1111K")})
        store.review(a, "approve", "Bank letter seen")
        with self.assertRaises(ValueError):
            store.review(b, "approve", "Bank letter seen")

    def test_resubmission_stays_in_its_case(self):
        case = self.demo(samples.CASE3)
        fixed = {**samples.DEMOS[samples.CASE3], "gstin": samples.gstin(samples.FIXIT_PAN)}
        store.resubmit(case["id"], fixed)
        after = store.get(case["id"])
        self.assertEqual((after["status"], len(after["attempts"])), ("Approved", 2))

    def test_documents(self):
        for name, data in (("a.exe", b"MZ"), ("a.pdf", b"not a pdf"), ("a.pdf", b"%PDF-" + b"0" * store.MAX_BYTES)):
            with self.assertRaises(ValueError):
                store.attach("VC-0001", name, data)
        store.attach("VC-0001", "../../proof.pdf", b"%PDF-1.4")
        self.assertEqual(store.document("VC-0001")[0], "proof.pdf")

    def test_13_damaged_file_does_not_stop_the_app(self):
        store.path().write_bytes(b"{ half written" * 100)
        at = self.screen(view="cases")
        self.assertIn("damaged", at.warning[0].value)

    def test_14_data_files_are_ignored_by_git(self):
        ignored = (Path(APP).parent / ".gitignore").read_text().split()
        self.assertTrue({"*.db", "uploads/"} <= set(ignored))


class Screens(Base):
    def submit_on_screen(self, at, name):
        at.selectbox(key="sample").set_value(name).run()
        self.click(at, "Run checks")

    def test_demo_cases_on_screen_twice(self):
        for name, want in EXPECTED.items():
            for _ in range(2):
                self.submit_on_screen(self.screen(), name)
                self.assertEqual([c for c in store.cases() if c["demo"] == name][0]["status"], want)

    def test_15_result_survives_other_clicks_and_refresh(self):
        at = self.screen()
        self.submit_on_screen(at, "1. Approved: clean food supplier")
        cid = store.cases()[-1]["id"]
        self.assertIn("Approved", self.text(at))
        at.run()
        self.assertIn("Approved", self.text(at))
        self.assertIn("Approved", self.text(self.screen(view="run", id=cid)))

    def test_conditional_fields(self):
        at = self.screen()
        labels = lambda: [t.label for t in at.text_input]
        self.assertNotIn("Owner's name as on PAN", labels())
        next(s for s in at.selectbox if s.label == "Business type").set_value("Individual").run()
        next(s for s in at.selectbox if s.label == "Service").set_value("Laundry").run()
        self.assertIn("Owner's name as on PAN", labels())
        self.assertNotIn("FSSAI licence", labels())

    def test_reviewer_and_resubmit_on_screen(self):
        case = self.demo("2. Held: bank account in someone else's name")
        at = self.screen(view="case", id=case["id"])
        at.radio[0].set_value("Approve")
        at.text_area[0].set_value("Bank letter seen")
        self.click(at, "Record decision")
        self.assertEqual(store.get(case["id"])["status"], "Approved")
        three = self.demo(samples.CASE3)
        at = self.screen(view="resubmit", id=three["id"])
        next(t for t in at.text_input if t.label.startswith("GSTIN")).set_value(samples.gstin(samples.FIXIT_PAN))
        self.click(at, "Run all checks again")
        self.assertEqual(store.get(three["id"])["status"], "Approved")

    def test_reset_asks_first(self):
        self.demo(samples.CASE3)
        at = self.screen(view="cases")
        self.click(at, "Reset demo data")
        self.assertEqual(len(store.cases()), 4)
        self.click(at, "Yes, reset")
        self.assertEqual(len(store.cases()), 3)

    def test_account_numbers_masked_in_list_and_message(self):
        case = self.demo("2. Held: bank account in someone else's name")
        account = case["vendor"]["account"]
        self.assertNotIn(account, self.text(self.screen(view="cases")))
        self.assertNotIn(account, case["message"]["body"])

    def test_markdown_in_names_is_switched_off(self):
        cid, _ = store.submit({**samples.DEMOS["1. Approved: clean food supplier"],
                               "business": "[x](http://evil) :red[hi]"})
        self.assertNotIn("](http", self.text(self.screen(view="case", id=cid)))
