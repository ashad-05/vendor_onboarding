# Vendor onboarding

Checks a new supplier for a PG chain before anyone pays them, and gives one of three results: Approved, Pending or
Rejected, with the reason and the next step. A person reviews everything that is not an exact match.

## Run it

    pip install -r requirements.txt
    streamlit run app.py

Tests: `python -m unittest tests.test_rules tests.test_intake tests.test_app`

Files: `app.py` screens, `intake.py` text reading, `rules.py` checks and messages, `documents.py` document reading, `store.py` SQLite storage, `samples.py` demo data.

## Intake

Paste a vendor's message and fixed rules fill the form: labelled lines, plus PAN, GSTIN, IFSC and email by shape.
Unclear or conflicting values are left empty, and a person checks the fields before anything runs.

## Why fixed rules and no AI model

A payment decision has to be repeatable and explainable. The same input always gives the same result, and every
result names the rule that produced it.

## Decision rules

Principle: approve only when everything matches exactly after harmless clean-up. Similarity never approves.
Any failed rejection rule gives Rejected; otherwise any problem gives Pending.

1. Required details: PAN, bank details, name and email; owner name for individuals; FSSAI for food suppliers.
2. Formats: spaces and hyphens are removed from ID fields. Only ASCII digits count. Account and FSSAI numbers
   cannot be one repeated digit. GSTIN state code must be 01-38, 97 or 99, with a correct check character.
3. Tax IDs: the PAN's 5th letter must start the entity name (for individuals, any word of the owner's name).
   A valid GSTIN must contain the same PAN. A mismatch means review.
Documents: each needed document must be attached (PAN, bank proof; Aadhaar for individuals; GST certificate if a
GSTIN is typed; FSSAI for food). A wrong, missing, unreadable or non-matching document gives Pending. Approval is
blocked while one is missing, wrong or shows a different number. Only PDFs with selectable text are read; there is
no OCR. Sample documents are plainly marked test pages. Aadhaar files are not stored.

4. Bank account name: passes with the same words in any order, different spacing, or Pvt Ltd for Private Limited.
   Spelling variants, initials, a different legal form, a trade name or a different name go to a person.
5. Existing records (leading zeros ignored; the strictest match wins):

| Situation | Result |
|---|---|
| Same PAN, account and name as an approved vendor | Rejected, "already registered" |
| Same PAN as an approved vendor, different account | Pending, bank-detail change |
| Same PAN and account, different business name | Pending, possibly two businesses |
| Same account as an approved vendor, different PAN | Rejected |
| PAN or account matches a pending or rejected case | Pending, linked to it |

A reviewer can approve, reject or ask again, always with a reason. Approval is blocked while details are missing
or invalid. For a bank-detail change, the draft message goes to the email already on file.

## Assumptions

- Vendors are Indian businesses or individuals.
- Messages are drafts. The app sends nothing; a reviewer opens the draft in their own email app.
- A demo case that is run unchanged replaces its earlier run and is compared with the sample data only, so it
  always gives the same result. Anything typed or edited by hand is compared with every case.

## Known limits

- Nothing is confirmed with the tax department, FSSAI or a bank. A well-formed false number passes.
- There are no logins. Anyone with the link can see cases, review them and reset the data. Use made-up data only.
- The database holds account numbers and documents unencrypted.
- A free cloud host may wipe the database when it restarts. The sample data is then restored.
- Reading expects `Label: value` text. Real government documents are laid out differently and will often need a
  person. A document that matches is not proof that it is genuine.

## Next step

Live PAN, GSTIN and bank account verification, followed by logins and roles.
