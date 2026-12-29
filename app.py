import html
import re
import time
from datetime import datetime
from urllib.parse import quote

import pandas as pd
import streamlit as st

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
        return ("Required details, formats, tax IDs, account name and existing records all matched. "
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


def load_sample():
    name = st.session_state.sample
    st.session_state.sample_name = name
    st.session_state.paste = "" if name == samples.BLANK else intake.as_text(samples.DEMOS[name])
    blank_intake()


def read_details():
    vendor, read, notes = intake.parse(st.session_state.paste)
    st.session_state.form = vendor
    st.session_state.read = (read, notes)
    st.session_state.version += 1


def type_by_hand():
    st.session_state.form = samples.vendor()
    st.session_state.pop("read", None)
    st.session_state.version += 1


def vendor_form(values, prefix, button):
    """Draws the form and returns the vendor when submitted, otherwise None."""
    key = lambda name: f"{prefix}-{name}"
    a, b = st.columns(2)
    v = {"type": a.selectbox("Business type", rules.TYPES, rules.TYPES.index(values["type"]), key=key("type")),
         "service": b.selectbox("Service", rules.SERVICES, rules.SERVICES.index(values["service"]),
                                key=key("service"))}
    with st.form(key("form"), enter_to_submit=False):
        def field(column, name, label=None, hint=""):
            v[name] = column.text_input(label or LABELS[name], values[name], key=key(name), placeholder=hint)

        a, b = st.columns(2)
        field(a, "business")
        field(b, "email", hint="name@example.com")
        a, b = st.columns(2)
        field(a, "pan", hint="ABCDE1234F")
        field(b, "gstin", "GSTIN (empty if not registered)")
        a, b = st.columns(2)
        field(a, "holder")
        if v["type"] == rules.INDIVIDUAL:
            field(b, "owner", "Owner's name as on PAN")
        elif v["service"] == rules.FOOD:
            field(b, "fssai", hint="14 digits")
        a, b = st.columns(2)
        field(a, "account", hint="9 to 18 digits")
        field(b, "ifsc", hint="ABCD0123456")
        if v["service"] == rules.FOOD and v["type"] == rules.INDIVIDUAL:
            field(st, "fssai", hint="14 digits")
        sent = st.form_submit_button(button, type="primary")
    v.setdefault("owner", "")
    v.setdefault("fssai", "")
    return v if sent else None


def new_view():
    state = st.session_state
    state.setdefault("version", 0)
    state.setdefault("sample_name", samples.BLANK)
    state.setdefault("form", None)
    # Widget values are dropped when a page is left, so keep a copy of the pasted text.
    state.setdefault("paste", state.get("paste_copy", ""))
    st.subheader("New vendor")
    st.caption("Paste the vendor's details, check what was read, then run the checks.")
    left, right = st.columns([2, 3], gap="large")
    with left, st.container(border=True, key="panel-paste"):
        names = list(samples.DEMOS)
        st.selectbox("Load an example", names, names.index(state.sample_name), key="sample", on_change=load_sample)
        st.text_area("Vendor details", key="paste", height=320,
                     placeholder="Paste the vendor's email or message here. For example:\n\n"
                                 "Business name: ...\nPAN: ...\nAccount number: ...\nIFSC: ...")
        st.button("Read details", type="primary", on_click=read_details, width="stretch")
        st.button("Or type the details by hand", on_click=type_by_hand, type="tertiary")
        st.caption("Fixed rules read labelled lines, and recognise PAN, GSTIN, IFSC and email. No AI is used.")
    state.paste_copy = state.paste
    v = None
    with right, st.container(border=True, key="panel-form"):
        if state.form is None:
            st.markdown("**Vendor record**")
            st.markdown("The fields appear here after the details are read.")
        else:
            read, notes = state.get("read", ([], []))
            if "read" in state:
                if read:
                    st.success(f"Read {len(read)} fields. Check them before running.")
                else:
                    st.warning("No details could be read. Use one 'Label: value' per line, or fill the fields in.")
                for note in notes:
                    st.caption(note)
            v = vendor_form(state.form, f"new{state.version}", "Run checks")
    if not v:
        return
    state.form = v
    pick = state.sample_name
    untouched = pick != samples.BLANK and rules.clean(v) == rules.clean(samples.DEMOS[pick])
    cid, cleared = store.submit(v, demo=pick if untouched else None)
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
    for column, (label, value) in zip(st.columns(4), [("Total cases", len(cases)), *count.items()]):
        column.container(border=True, key=f"panel-{label}").metric(label, value)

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


def document_block(case):
    st.subheader("Proof document")
    st.caption("One PDF, JPG or PNG up to 2 MB, for a reviewer to open. The app does not read it.")
    saved = store.document(case["id"])
    if saved:
        st.download_button(f"Download {saved[0]}", saved[1], file_name=saved[0])
    upload = st.file_uploader("Attach or replace", type=["pdf", "jpg", "jpeg", "png"],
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
    st.subheader("Checks")
    stage_header()
    for name, result in zip(rules.CHECK_NAMES, case["results"]):
        stage_row(st.empty(), name, result)
    timeline(case)


def resubmit_view(case):
    st.button("Back to case", on_click=go, args=("case", case["id"]))
    st.subheader(f"Resubmit {case['id']}")
    if case["demo"] == samples.CASE3:
        st.markdown("Demo: the correct GSTIN for this PAN is below.")
        st.code(samples.gstin(samples.FIXIT_PAN), language=None)
    values = {**samples.vendor(), **case["vendor"]}
    v = vendor_form(values, f"re{case['id']}-{len(case['attempts'])}", "Run all checks again")
    if v:
        try:
            store.resubmit(case["id"], v)
        except ValueError as error:
            st.error(str(error))
            return
        st.session_state.animate = case["id"]
        st.session_state.notice = ""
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
