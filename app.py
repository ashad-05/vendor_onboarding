import html
import re
import time
from datetime import datetime
from urllib.parse import quote

import pandas as pd
import streamlit as st

import documents
import intake
import rules
import samples
import store

# A short wait between stages so a person can follow them. The checks themselves are instant.
PAUSE_SECONDS = 0.4

COLOUR = {"Approved": "green", "Pending": "orange", "Rejected": "red"}
STAGE = {"pass": "Passed", "fail": "Needs attention", "reject": "Failed", "skip": "Not compared"}
LABELS = {"business": "Business name", "type": "Business type", "service": "Service", "owner": "Owner's name",
          "email": "Contact email", "pan": "PAN", "gstin": "GSTIN", "fssai": "FSSAI licence",
          "holder": "Account holder", "account": "Account number", "ifsc": "IFSC"}

st.set_page_config(page_title="Vendor onboarding", layout="wide", initial_sidebar_state="auto")
CSS = """<style>
.block-container{max-width:1150px;padding-top:1.5rem}
[class*="st-key-panel"]{background:#fff;border-radius:8px}
hr{margin:.2rem 0 !important}
.stage{display:grid;grid-template-columns:2fr 4fr 5fr;gap:1rem;padding:.4rem .8rem;background:#fff;
  border-bottom:1px solid #e3e6ea;font-size:.875rem;line-height:1.35}
.st-key-panel-Totalruns{border-top:4px solid #2457c5}.st-key-panel-Approved{border-top:4px solid #1f8a4c}
.st-key-panel-Pending{border-top:4px solid #d97706}.st-key-panel-Rejected{border-top:4px solid #c02626}
.stage b{display:block}.head{font-weight:600;color:#5f6670;background:#eceef2}
.pass{color:#1a6b3c}.fail{color:#8a4b00}.reject{color:#b42318}.skip{color:#5f6670}
@media(max-width:640px){.stage{grid-template-columns:1fr;gap:.15rem}.head{display:none}}
</style>"""
st.html(CSS)


def esc(text):
    """Vendor input is shown inside markdown, so switch off every markdown character in it."""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", str(text))


def word(status):
    return f":{COLOUR[status]}[{status}]"


def when(stamp):
    return datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").strftime("%d %b %Y, %H:%M")


def mask(account):
    return "****" + account[-4:] if account else "none"


def go(view, cid=None):
    st.query_params.clear()
    st.query_params["view"] = view
    if cid:
        st.query_params["id"] = cid


def summary(case):
    """Reason and next step for a case, in plain words."""
    status, results = case["status"], case["results"]
    review = next((e for e in reversed(case["timeline"]) if e["kind"] == "review"), None)
    last_attempt = max(i for i, e in enumerate(case["timeline"]) if e["kind"] == "attempt")
    if review and case["timeline"].index(review) > last_attempt:
        verb = {"approve": "Approved", "reject": "Rejected", "ask": "More information requested"}[review["action"]]
        following = ("A reviewer decides once the reply arrives." if status == "Pending"
                     else "Send the draft message if you want the vendor to know.")
        return f"{verb} by a reviewer: {review['reason']}", following
    if status == "Approved":
        return ("Required details, formats, tax IDs, account name, documents and existing records all matched. "
                "Nothing was confirmed with the tax department or a bank.",
                "No review needed.")
    worst = "reject" if status == "Rejected" else "fail"
    reason = " ".join(f"{r['check']}: {r['found']}" for r in results if r["status"] == worst)
    found = {m["rule"]: m for m in results[-1].get("matches", [])}
    if status == "Rejected":
        if "other-pan" in found:
            return reason, "Do not pay this account. Check the linked case."
        return reason, "Open the existing case. No new vendor is needed."
    if "bank-change" in found:
        return reason, (f"Confirm with the contact already on file ({found['bank-change']['email']}), "
                        "not the one in this form. Then approve or reject.")
    return reason, "A reviewer decides on the case page, or the vendor's corrections are resubmitted."


def headline(case, slot=st):
    reason, following = summary(case)
    slot.markdown(f"#### {word(case['status'])}\n**Why:** {esc(reason)}  \n**Next:** {esc(following)}")


def row_html(name, state, label, compared, found, extra=""):
    cell = html.escape
    return (f'<div class="stage {extra}"><div><b>{cell(name)}</b><span class="{state}">{cell(label)}</span></div>'
            f"<div>{cell(compared)}</div><div>{cell(found)}</div></div>")


def stage_header():
    st.html('<div class="stage head"><div>Check</div><div>Compared</div><div>Found</div></div>')


def stage_row(slot, name, result=None, note="Waiting"):
    if result:
        slot.html(row_html(name, result["status"], STAGE[result["status"]], result["compared"], result["found"]))
    else:
        slot.html(row_html(name, "skip", note, "", ""))


def message_block(message):
    st.markdown("**Message to vendor** (draft, not sent)")
    st.code(rules.as_text(message), language=None, wrap_lines=True)
    if re.fullmatch(r"[^@\s?&#]+@[^@\s?&#]+\.[^@\s?&#]+", message["to"]):
        link = (f"mailto:{quote(message['to'], safe='@')}?subject={quote(message['subject'], safe='')}"
                f"&body={quote(message['body'].replace(chr(10), chr(13) + chr(10)), safe='')}")
        st.link_button("Open in your email app", link)
        st.caption("This opens a filled-in email. Nothing is sent until you press Send there.")
    else:
        st.caption("No usable email address, so copy the text instead.")


# ---------- form ----------

def blank_intake():
    st.session_state.form = None
    st.session_state.pop("read", None)


def clear_intake():
    st.session_state.docs = {}
    st.session_state.version += 1


def load_sample():
    name = st.session_state.sample
    st.session_state.sample_name = name
    st.session_state.form = dict(samples.DEMOS[name])
    clear_intake()
    if name != samples.BLANK:
        st.session_state.docs = documents.samples_for(st.session_state.form, name)


def fill_from_message():
    read = intake.parse(st.session_state.get("paste", ""))[0]
    for field, value in read.items():
        if value:
            st.session_state.form[field] = value
    st.session_state.version += 1


def take_upload(docs_key, kind, widget):
    upload = st.session_state[widget]
    if not upload:
        return
    try:
        st.session_state[docs_key][kind] = documents.read(upload.name, upload.getvalue())
        st.session_state.upload_error = ""
    except ValueError as error:
        st.session_state.upload_error = f"{documents.TITLES[kind]}: {error}"


def remove_document(docs_key, kind):
    st.session_state[docs_key].pop(kind, None)
    st.session_state.version += 1


def choose_type(values, prefix):
    a, b = st.columns(2)
    values["type"] = a.selectbox("Business type", rules.TYPES, rules.TYPES.index(values["type"]),
                                 key=f"{prefix}-type")
    values["service"] = b.selectbox("Service", rules.SERVICES, rules.SERVICES.index(values["service"]),
                                    key=f"{prefix}-service")


def document_slots(values, docs_key, prefix):
    """One upload slot for each document this kind of vendor needs."""
    docs = st.session_state[docs_key]
    kinds = ["pan"] + (["aadhaar"] if values["type"] == rules.INDIVIDUAL else []) + ["gst", "bank"]
    kinds += ["fssai"] if values["service"] == rules.FOOD else []
    columns = st.columns(2)
    for i, kind in enumerate(kinds):
        with columns[i % 2].container(border=True, key=f"panel-{prefix}-{kind}"):
            st.markdown(f"**{documents.TITLES[kind]}**" + (" (only if GST registered)" if kind == "gst" else ""))
            doc = docs.get(kind)
            if doc:
                found = ", ".join(f"{rules.FIELD_NAMES.get(k, 'last 4 digits')}: {v}" for k, v in doc["fields"].items())
                st.markdown(f":green[Attached] {esc(doc['name'])}")
                st.caption(f"Read: {esc(found)}" if found else "No text could be read. A person must look at it.")
                st.button("Remove", key=f"{prefix}-rm-{kind}", on_click=remove_document, args=(docs_key, kind),
                          type="tertiary")
            else:
                widget = f"{prefix}-up-{kind}"
                st.file_uploader(documents.TITLES[kind], type=["pdf", "jpg", "jpeg", "png"], key=widget,
                                 label_visibility="collapsed", on_change=take_upload, args=(docs_key, kind, widget))
    if st.session_state.get("upload_error"):
        st.error(st.session_state.upload_error)


def details_form(values, prefix, button, docs):
    """The typed details. Returns (vendor, whether to run) once either button is pressed."""
    key = lambda name: f"{prefix}-{name}"
    v = {"type": values["type"], "service": values["service"]}
    with st.form(key("form"), enter_to_submit=False):
        def field(column, name, label=None, hint=""):
            v[name] = column.text_input(label or LABELS[name], values[name], key=key(name), placeholder=hint)

        a, b, c = st.columns(3)
        field(a, "business")
        field(b, "email", hint="name@example.com")
        if v["type"] == rules.INDIVIDUAL:
            field(c, "owner", "Owner's name as on PAN")
        a, b, c = st.columns(3)
        field(a, "pan", hint="ABCDE1234F")
        field(b, "gstin", "GSTIN (empty if not registered)")
        if v["service"] == rules.FOOD:
            field(c, "fssai", hint="14 digits")
        a, b, c = st.columns(3)
        field(a, "holder")
        field(b, "account", hint="9 to 18 digits")
        field(c, "ifsc", hint="ABCD0123456")
        a, b = st.columns([1, 2])
        run = a.form_submit_button(button, type="primary", width="stretch")
        fill = b.form_submit_button("Fill empty fields from documents")
    v.setdefault("owner", "")
    v.setdefault("fssai", "")
    if fill:
        for doc in docs.values():
            for name, value in doc["fields"].items():
                name = "owner" if name == "name" and v["type"] == rules.INDIVIDUAL else name
                if name in v and not v[name].strip():
                    v[name] = value
    return (v, run) if run or fill else (None, False)


def new_view():
    state = st.session_state
    state.setdefault("version", 0)
    state.setdefault("sample_name", samples.BLANK)
    state.setdefault("form", samples.vendor())
    state.setdefault("docs", {})
    st.subheader("New vendor")
    names = list(samples.DEMOS)
    st.selectbox("Load an example (fills in documents and details)", names, names.index(state.sample_name),
                 key="sample", on_change=load_sample)
    prefix = f"new{state.version}"
    choose_type(state.form, prefix)
    st.markdown("#### 1. Upload documents")
    st.caption("PDFs with selectable text are read automatically. Photos and scans are kept for a person to check.")
    document_slots(state.form, "docs", prefix)
    st.markdown("#### 2. Vendor details")
    with st.expander("Got the details in an email? Paste it here to fill the fields"):
        st.text_area("Vendor's message", key="paste", height=150)
        st.button("Read details", on_click=fill_from_message)
    v, run = details_form(state.form, prefix, "Run checks", state.docs)
    if not v:
        return
    state.form = v
    if not run:
        state.version += 1
        st.rerun()
    pick = state.sample_name
    untouched = (pick != samples.BLANK and rules.clean(v) == rules.clean(samples.DEMOS[pick])
                 and documents.summary(state.docs) == documents.summary(
                     documents.samples_for(samples.DEMOS[pick], pick)))
    cid, cleared = store.submit(v, demo=pick if untouched else None, docs=dict(state.docs))
    state.animate = cid
    state.notice = "The earlier run of this demo case was cleared first." if cleared else ""
    go("run", cid)
    st.rerun()


def back_to_form():
    st.session_state.version = st.session_state.get("version", 0) + 1
    go("new")


def run_view(case):
    animate = st.session_state.pop("animate", None) == case["id"]
    st.caption(f"Case {case['id']} · {esc(case['vendor']['business'] or 'No business name')}")
    if animate and st.session_state.get("notice"):
        st.caption(st.session_state.notice)
    top = st.empty()
    top.markdown("#### Running checks")
    stage_header()
    slots = [st.empty() for _ in rules.CHECK_NAMES]
    if animate:
        for slot, name in zip(slots, rules.CHECK_NAMES):
            stage_row(slot, name)
    for slot, name, result in zip(slots, rules.CHECK_NAMES, case["results"]):
        if animate:
            stage_row(slot, name, note="Checking")
            time.sleep(PAUSE_SECONDS)
        stage_row(slot, name, result)
    headline(case, top)
    a, b, _ = st.columns([1, 1, 4])
    a.button("Open case", on_click=go, args=("case", case["id"]), type="primary")
    b.button("Back to form", on_click=back_to_form)
    message_block(case["message"])


# ---------- cases ----------

TEXT_COLOUR = {"Approved": "#1a6b3c", "Pending": "#8a4b00", "Rejected": "#b42318"}


def issues(case):
    return ", ".join(r["check"] for r in case["results"] if r["status"] in ("fail", "reject")) or "None"


def case_table(cases, key):
    """A table of cases. Clicking the box at the start of a row opens that case."""
    table = pd.DataFrame([{
        "Case": c["id"], "Business": c["vendor"]["business"] or "No business name", "Status": c["status"],
        "Issues": issues(c), "Service": c["vendor"]["service"], "PAN": c["vendor"]["pan"],
        "Account": mask(c["vendor"]["account"]), "Email": c["vendor"]["email"], "Type": c["vendor"]["type"],
        "Submitted": when(c["created"]), "Source": "Sample data" if c["seeded"] else "Submitted here",
    } for c in cases])
    styled = table.style.map(lambda s: f"color:{TEXT_COLOUR[s]};font-weight:600", subset=["Status"])
    # The version in the key forgets the selection, so returning to this page does not reopen the case.
    picked = st.dataframe(styled, hide_index=True, width="stretch", on_select="rerun",
                          selection_mode="single-row", key=f"{key}-{st.session_state.get('table', 0)}")
    rows = picked.selection.rows
    if rows:
        st.session_state.table = st.session_state.get("table", 0) + 1
        go("case", cases[rows[0]]["id"])
        st.rerun()


def cases_view():
    cases = store.cases()
    count = {s: sum(c["status"] == s for c in cases) for s in COLOUR}
    st.subheader("Dashboard")
    for column, (label, value) in zip(st.columns(4), [("Total runs", len(cases)), *count.items()]):
        column.container(border=True, key=f"panel-{label.replace(' ', '')}").metric(label, value)

    waiting = [c for c in cases if c["status"] == "Pending"]  # already oldest first
    left, right = st.columns([3, 2], gap="large")
    with left, st.container(border=True, key="panel-waiting"):
        st.markdown("**Needs a person** (oldest first)")
        if not waiting:
            st.markdown("Nothing is waiting.")
        for c in waiting[:5]:
            a, b = st.columns([5, 1], vertical_alignment="center")
            a.markdown(f"{esc(c['vendor']['business'] or 'No business name')}  \n"
                       f"{c['id']} · {esc(issues(c))}")
            b.button("Open", key=f"wait-{c['id']}", on_click=go, args=("case", c["id"]))
        if len(waiting) > 5:
            st.caption(f"{len(waiting) - 5} more are in the table below (filter by Pending).")
    with right, st.container(border=True, key="panel-stuck"):
        st.markdown("**Where vendors get stuck**")
        for name in rules.CHECK_NAMES:
            n = sum(any(r["check"] == name and r["status"] in ("fail", "reject") for r in c["results"])
                    for c in cases)
            st.progress(n / len(cases) if cases else 0.0, f"{name}: {n}")

    st.markdown("**All cases**")
    a, b, c = st.columns(3)
    status = a.selectbox("Status", ["Any", *COLOUR])
    service = b.selectbox("Service", ["Any", *rules.SERVICES])
    search = c.text_input("Search by name, PAN or case ID").casefold()
    shown = [x for x in reversed(cases) if status in ("Any", x["status"])
             and service in ("Any", x["vendor"]["service"])
             and search in f"{x['id']} {x['vendor']['business']} {x['vendor']['pan']}".casefold()]
    if shown:
        st.caption("Tick the box at the start of a row to open the case.")
        case_table(shown, "all")
    else:
        st.markdown("No cases match.")

    if st.session_state.get("confirm_reset"):
        st.warning("This deletes every case, note and document, then restores the sample data.")
        a, b, _ = st.columns([1, 1, 4])
        if a.button("Yes, reset"):
            store.reset()
            st.session_state.confirm_reset = False
            st.rerun()
        if b.button("Cancel"):
            st.session_state.confirm_reset = False
            st.rerun()
    elif st.button("Reset demo data"):
        st.session_state.confirm_reset = True
        st.rerun()


def review_form(case):
    st.subheader("Review")
    blockers = store.approval_blockers(case, store.cases())
    if blockers:
        st.markdown(esc("Approval is blocked: " + " ".join(blockers)))
    actions = {"Ask the vendor again": "ask", "Reject": "reject"}
    if not blockers:
        actions = {"Approve": "approve", **actions}
    with st.form(f"review-{case['id']}", enter_to_submit=False):
        choice = st.radio("Decision", list(actions), horizontal=True, index=None)
        reason = st.text_area("Reason (required). If you ask again, the vendor sees this text.")
        if st.form_submit_button("Record decision", type="primary"):
            if not choice:
                st.error("Choose a decision.")
                return
            try:
                store.review(case["id"], actions[choice], reason)
            except ValueError as error:
                st.error(esc(error))
                return
            st.rerun()
    st.button("Resubmit with corrections", on_click=go, args=("resubmit", case["id"]))


def comparison(case):
    st.subheader("Typed details against documents")
    rows = rules.document_rows(case["vendor"], case["documents"])
    if not rows:
        st.markdown("No values could be compared.")
        return
    show = lambda field, x: mask(x) if field == "account" else x
    table = pd.DataFrame([{"Document": documents.TITLES[k], "Field": rules.FIELD_NAMES[f].capitalize(),
                           "Typed": show(f, typed), "In the document": show(f, found),
                           "Result": "Matches" if same else "Does not match"} for k, f, typed, found, same in rows])
    st.dataframe(table.style.map(lambda x: "color:#b42318;font-weight:600" if x == "Does not match"
                                 else "color:#1a6b3c", subset=["Result"]), hide_index=True, width="stretch")


def document_block(case):
    st.subheader("Files on this case")
    for kind, name in sorted(case["files"].items()):
        saved = store.document(case["id"], kind)
        st.download_button(f"{documents.TITLES.get(kind, 'Supporting file')}: {name}", saved[1], file_name=name,
                           key=f"dl-{case['id']}-{kind}")
    if "aadhaar" in case["documents"]:
        st.caption("The Aadhaar file is not kept. Only the name and last four digits were read.")
    upload = st.file_uploader("Add a supporting file (not read)", type=["pdf", "jpg", "jpeg", "png"],
                              key=f"doc-{case['id']}")
    if upload and st.button("Save document"):
        try:
            store.attach(case["id"], upload.name, upload.getvalue())
        except ValueError as error:
            st.error(str(error))
        else:
            st.rerun()


def timeline(case):
    st.subheader("Timeline")
    attempt = 0
    for event in case["timeline"]:
        if event["kind"] == "attempt":
            attempt += 1
            v = event["vendor"]
            st.markdown(f"**{when(event['time'])}** · Submission {attempt} checked: {word(event['status'])}")
            with st.expander(f"What submission {attempt} contained and what was found"):
                st.markdown(esc(f"Account {mask(v['account'])}, IFSC {v['ifsc']}, PAN {v['pan']}, "
                                f"holder {v['holder']}"))
                for r in event["results"]:
                    st.markdown(f"**{r['check']}**: {STAGE[r['status']]}. {esc(r['found'])}")
        elif event["kind"] == "review":
            verb = {"approve": "Approved", "reject": "Rejected", "ask": "Asked again"}[event["action"]]
            st.markdown(f"**{when(event['time'])}** · Reviewer: {verb}. {esc(event['reason'])}")
        else:
            st.markdown(f"**{when(event['time'])}** · Document attached: {esc(event['name'])}")


def case_view(case):
    st.button("Back to dashboard", on_click=go, args=("cases",))
    st.subheader(esc(case["vendor"]["business"] or "No business name"))
    st.caption(f"Case {case['id']} · opened {when(case['created'])}"
               + (" · Sample data" if case["seeded"] else ""))
    headline(case)
    for match in case["results"][-1].get("matches", []):
        st.button(f"Open linked case {match['case']}", key=f"link-{match['case']}-{match['rule']}",
                  on_click=go, args=("case", match["case"]))
    left, right = st.columns([3, 2], gap="large")
    with left:
        if case["status"] == "Pending":
            review_form(case)
        document_block(case)
        message_block(case["message"])
    with right:
        st.subheader("Submitted details")  # the only place besides the form that shows a full account number
        for name, label in LABELS.items():
            if case["vendor"].get(name):
                st.markdown(f"{label}: **{esc(case['vendor'][name])}**")
    comparison(case)
    st.subheader("Checks")
    stage_header()
    for name, result in zip(rules.CHECK_NAMES, case["results"]):
        stage_row(st.empty(), name, result)
    timeline(case)


def use_corrected_certificate(docs_key, gstin):
    case = store.get(st.query_params.get("id"))
    st.session_state[docs_key]["gst"] = documents.sample("gst", {**case["vendor"], "gstin": gstin})


def resubmit_view(case):
    st.button("Back to case", on_click=go, args=("case", case["id"]))
    st.subheader(f"Resubmit {case['id']}")
    state = st.session_state
    state.setdefault("version", 0)
    docs_key = f"redocs-{case['id']}-{len(case['attempts'])}"
    state.setdefault(docs_key, dict(case["documents"]))
    values_key = f"reform-{case['id']}-{len(case['attempts'])}"
    state.setdefault(values_key, {**samples.vendor(), **case["vendor"]})
    if case["demo"] == samples.CASE3:
        good = samples.gstin(samples.FIXIT_PAN)
        st.markdown("Demo: the correct GSTIN for this PAN is below. Type it in, and use the matching certificate.")
        st.code(good, language=None)
        st.button("Use corrected sample certificate", on_click=use_corrected_certificate, args=(docs_key, good))
    prefix = f"re{case['id']}-{len(case['attempts'])}-{state.version}"
    choose_type(state[values_key], prefix)
    document_slots(state[values_key], docs_key, prefix)
    v, run = details_form(state[values_key], prefix, "Run all checks again", state[docs_key])
    if not v:
        return
    state[values_key] = v
    if not run:
        state.version += 1
        st.rerun()
    try:
        store.resubmit(case["id"], v, docs=dict(state[docs_key]))
    except ValueError as error:
        st.error(str(error))
        return
    state.animate = case["id"]
    state.notice = ""
    go("run", case["id"])
    st.rerun()


# ---------- page ----------

problem = store.init()
if problem:
    st.warning(problem)
view = st.query_params.get("view", "new")
with st.sidebar:
    st.markdown("### Vendor onboarding")
    st.caption("PG chain accounts team")
    st.button("New vendor", on_click=go, args=("new",), width="stretch",
              type="primary" if view == "new" else "secondary")
    st.button("Dashboard", on_click=go, args=("cases",), width="stretch",
              type="primary" if view == "cases" else "secondary")
    st.caption("Demo with made-up data. Nothing is checked with a bank or the tax department.")

if view == "cases":
    cases_view()
elif view in ("run", "case", "resubmit"):
    case = store.get(st.query_params.get("id"))
    if not case:
        st.markdown("That case no longer exists. It may have been cleared by a reset or a demo rerun.")
        st.button("Go to dashboard", on_click=go, args=("cases",))
    elif view == "run":
        run_view(case)
    elif view == "resubmit" and case["status"] == "Pending":
        resubmit_view(case)
    else:
        case_view(case)
else:
    new_view()
