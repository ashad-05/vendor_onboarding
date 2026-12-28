import html, json, time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
import streamlit as st
from rules import TYPES, SERVICES, CHECKS, clean, duplicates, decide, message
from samples import EXISTING, SAMPLES

DB = Path(__file__).with_name("runs.json")
IST = timezone(timedelta(hours=5, minutes=30))
ICON = {"pass": "✅", "fail": "⚠️", "reject": "⛔", "skip": "➖"}
DOT = {"Approved": "🟢", "Pending": "🟡", "Rejected": "🔴"}
WHAT = {"Completeness": "Is anything required missing?",
        "Format": "Do PAN, GSTIN, IFSC and FSSAI look valid?",
        "Consistency": "Does the GSTIN belong to this PAN?",
        "Name match": "Is the bank account in the business's name?",
        "Duplicates": "Is the PAN or account already in use?"}
VERDICT = {"Approved": ("pass", "All checks cleared. This vendor can be paid."),
           "Pending": ("fail", "On hold until the points below are fixed or reviewed."),
           "Rejected": ("reject", "Blocked. The accounts team should investigate.")}

CSS = """<style>
.block-container {padding-top: 3.5rem; max-width: 1200px;}
.hero {background: linear-gradient(120deg,#4f46e5,#7c3aed 55%,#db2777); border-radius: 18px;
       padding: 26px 30px; color: white; margin-bottom: 14px;}
.hero h1 {color: white; font-size: 2rem; margin: 0; padding: 0;}
.hero p {margin: 6px 0 0; opacity: .92;}
.step, .kpi, .verdict {border: 1px solid rgba(128,128,128,.28); border-radius: 14px;
       background: rgba(128,128,128,.07);}
.step {padding: 11px 15px; margin-bottom: 9px; border-left: 6px solid rgba(128,128,128,.35);}
.step b {font-size: 1rem;} .step div {font-size: .88rem; opacity: .8; margin-top: 2px;}
.pass {border-left-color:#22c55e !important; background: rgba(34,197,94,.10) !important;}
.fail {border-left-color:#f59e0b !important; background: rgba(245,158,11,.12) !important;}
.reject {border-left-color:#ef4444 !important; background: rgba(239,68,68,.12) !important;}
.running {border-left-color:#6366f1 !important; animation: pulse .8s infinite alternate;}
.waiting {opacity: .5;}
@keyframes pulse {from {background: rgba(99,102,241,.06);} to {background: rgba(99,102,241,.22);}}
.verdict {padding: 18px 20px; border-left: 8px solid; margin: 6px 0 12px;}
.verdict strong {font-size: 1.7rem; display: block;}
.kpi {padding: 14px 18px; border-top: 5px solid #6366f1;}
.kpi span {font-size: .85rem; opacity: .75;} .kpi strong {display: block; font-size: 2rem;}
</style>"""

def show(slot, name, state, detail, icon):
    slot.markdown(f'<div class="step {state}"><b>{icon} {name}</b><div>{html.escape(detail)}</div></div>',
                  unsafe_allow_html=True)

def verdict(status):
    cls, line = VERDICT[status]
    st.markdown(f'<div class="verdict {cls}"><strong>{DOT[status]} {status}</strong>{line}</div>',
                unsafe_allow_html=True)

def load():
    return json.loads(DB.read_text()) if DB.exists() else []

def mask(acc):
    return "••••" + acc[-4:] if acc else ""

st.set_page_config(page_title="Vendor Onboarding", page_icon="🏠", layout="wide")
st.markdown(CSS, unsafe_allow_html=True)
st.markdown('<div class="hero"><h1>🏠 PG Vendor Onboarding</h1>'
            '<p>Check a new supplier before you pay them: five checks, one clear decision, every reason shown. '
            'Demo only, so use made-up data.</p></div>', unsafe_allow_html=True)
new_tab, dash_tab = st.tabs(["📝 New submission", "📊 Dashboard"])

with new_tab:
    left, right = st.columns([3, 2], gap="large")
    with left:
        pick = st.selectbox("Load a test case (or start blank)", list(SAMPLES))
        s = SAMPLES[pick]
        with st.form("vendor"):
            k = lambda name: f"{pick}-{name}"
            def text(col, label, name, hint=""):
                return col.text_input(label, s[name], key=k(name), placeholder=hint)
            st.markdown("##### 🏢 Business")
            a, b = st.columns(2)
            v = {"business": text(a, "Business name", "business"),
                 "email": text(b, "Contact email", "email", "name@example.com"),
                 "type": a.selectbox("Business type", TYPES, TYPES.index(s["type"]), key=k("type")),
                 "service": b.selectbox("Service", SERVICES, SERVICES.index(s["service"]), key=k("service")),
                 "owner": text(st, "Owner's name as on PAN (individuals only)", "owner")}
            st.markdown("##### 🧾 Tax and licence")
            a, b = st.columns(2)
            v["pan"] = text(a, "PAN", "pan", "ABCDE1234F")
            v["gstin"] = text(b, "GSTIN (empty if not registered)", "gstin", "15 characters")
            v["fssai"] = text(st, "FSSAI licence (food suppliers only)", "fssai", "14 digits")
            st.markdown("##### 🏦 Bank")
            v["holder"] = text(st, "Account holder name", "holder")
            a, b = st.columns(2)
            v["account"] = text(a, "Account number", "account", "9 to 18 digits")
            v["ifsc"] = text(b, "IFSC code", "ifsc", "ABCD0123456")
            go = st.form_submit_button("▶ Run checks", type="primary", width="stretch")

    with right:
        st.markdown("#### Live run")
        bar = st.empty()
        slots = [st.empty() for _ in CHECKS]
        for slot, (name, _) in zip(slots, CHECKS):
            show(slot, name, "waiting", WHAT[name], "⚪")
        if go:
            v = clean(v)
            runs = load()
            approved = EXISTING + [r["vendor"] for r in runs if r["status"] == "Approved"]
            results = []
            for i, (slot, (name, check)) in enumerate(zip(slots, CHECKS)):
                bar.progress(i / len(CHECKS), f"Step {i + 1} of {len(CHECKS)}: {name}")
                show(slot, name, "running", WHAT[name], "⏳")
                time.sleep(0.8)  # short pause so each stage can be seen
                r = check(v, approved) if check is duplicates else check(v)
                show(slot, name, r["status"], r["detail"], ICON[r["status"]])
                results.append(r)
            bar.progress(1.0, "All checks complete")
            status = decide(results)
            msg = message(v, status, results)
            verdict(status)
            with st.expander("✉️ Message to vendor", expanded=status != "Approved"):
                st.code(msg, language=None, wrap_lines=True)
            runs.append({"time": datetime.now(IST).strftime("%d %b %Y, %H:%M:%S"), "status": status,
                         "vendor": v, "results": results, "message": msg})
            DB.write_text(json.dumps(runs, indent=1))
        else:
            bar.caption("Fill in the form and press Run checks.")

with dash_tab:
    runs = load()
    counts = Counter(r["status"] for r in runs)
    for col, (label, value, colour) in zip(st.columns(4), [
            ("Total runs", len(runs), "#6366f1"), ("Approved", counts["Approved"], "#22c55e"),
            ("Pending", counts["Pending"], "#f59e0b"), ("Rejected", counts["Rejected"], "#ef4444")]):
        col.markdown(f'<div class="kpi" style="border-top-color:{colour}"><span>{label}</span>'
                     f'<strong>{value}</strong></div>', unsafe_allow_html=True)
    st.write("")
    if not runs:
        st.info("No submissions yet. Run one from the New submission tab.")
    else:
        newest = runs[::-1]
        issues = Counter(x["check"] for r in runs for x in r["results"] if x["status"] in ("fail", "reject"))
        if issues:
            st.markdown("##### Where vendors get stuck")
            for name, n in issues.most_common():
                st.progress(n / len(runs), f"{name}: {n} of {len(runs)} runs")
        st.markdown("##### History")
        wanted = st.radio("Show", ["All", "Approved", "Pending", "Rejected"], horizontal=True)
        shown = [r for r in newest if wanted in ("All", r["status"])]
        if not shown:
            st.info(f"No {wanted.lower()} runs yet.")
        else:
            st.dataframe(pd.DataFrame([{
                "Time (IST)": r["time"], "Vendor": r["vendor"]["business"], "Service": r["vendor"]["service"],
                "Status": f"{DOT[r['status']]} {r['status']}", "Bank account": mask(r["vendor"]["account"]),
                "Issues": ", ".join(x["check"] for x in r["results"] if x["status"] in ("fail", "reject")) or "None",
            } for r in shown]), hide_index=True, width="stretch")
            i = st.selectbox("Open a past run", range(len(shown)), format_func=lambda i:
                             f"{shown[i]['time']} | {shown[i]['vendor']['business']} | {shown[i]['status']}")
            verdict(shown[i]["status"])
            for x in shown[i]["results"]:
                show(st, x["check"], x["status"], x["detail"], ICON[x["status"]])
            st.code(shown[i]["message"], language=None, wrap_lines=True)
        if st.button("Reset demo data"):
            DB.unlink(missing_ok=True)
            st.rerun()
