import json, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
import streamlit as st
from rules import TYPES, SERVICES, CHECKS, clean, duplicates, decide, message
from samples import EXISTING, SAMPLES

DB = Path(__file__).with_name("runs.json")
IST = timezone(timedelta(hours=5, minutes=30))
ICON = {"pass": "✅", "fail": "⚠️", "reject": "⛔", "skip": "➖"}
BADGE = {"Approved": st.success, "Pending": st.warning, "Rejected": st.error}

def load():
    return json.loads(DB.read_text()) if DB.exists() else []

def mask(acc):
    return "••••" + acc[-4:] if acc else ""

st.set_page_config(page_title="Vendor Onboarding", page_icon="🏠", layout="wide")
st.title("🏠 PG Vendor Onboarding")
st.caption("Submit a vendor, watch each check run, get a decision with reasons. Demo only: use made-up data.")
new_tab, dash_tab = st.tabs(["New submission", "Dashboard"])

with new_tab:
    pick = st.selectbox("Load a test case (or start blank)", list(SAMPLES))
    s = SAMPLES[pick]
    with st.form("vendor"):
        k = lambda name: f"{pick}-{name}"
        a, b = st.columns(2)
        v = {
            "business": a.text_input("Business name", s["business"], key=k("business")),
            "type": b.selectbox("Business type", TYPES, TYPES.index(s["type"]), key=k("type")),
            "service": a.selectbox("Service", SERVICES, SERVICES.index(s["service"]), key=k("service")),
            "owner": b.text_input("Owner's name as on PAN (individuals only)", s["owner"], key=k("owner")),
            "email": a.text_input("Contact email", s["email"], key=k("email")),
            "pan": b.text_input("PAN", s["pan"], key=k("pan")),
            "gstin": a.text_input("GSTIN (leave empty if not registered)", s["gstin"], key=k("gstin")),
            "fssai": b.text_input("FSSAI licence (food suppliers only)", s["fssai"], key=k("fssai")),
            "holder": a.text_input("Bank account holder name", s["holder"], key=k("holder")),
            "account": b.text_input("Bank account number", s["account"], key=k("account")),
            "ifsc": a.text_input("IFSC code", s["ifsc"], key=k("ifsc")),
        }
        go = st.form_submit_button("Run checks", type="primary")

    if go:
        v = clean(v)
        runs = load()
        approved = EXISTING + [r["vendor"] for r in runs if r["status"] == "Approved"]
        results = []
        st.subheader("Live run")
        for i, (name, check) in enumerate(CHECKS, 1):
            with st.status(f"Step {i} of {len(CHECKS)}: {name}...", expanded=True) as box:
                time.sleep(0.7)  # short pause so each stage can be seen
                r = check(v, approved) if check is duplicates else check(v)
                st.write(r["detail"])
                box.update(label=f"{ICON[r['status']]} {name}", expanded=True, state="error" if r["status"] == "reject" else "complete")
            results.append(r)
        status = decide(results)
        msg = message(v, status, results)
        BADGE[status](f"Decision: **{status}**")
        st.subheader("Message to vendor")
        st.code(msg, language=None, wrap_lines=True)
        runs.append({"time": datetime.now(IST).strftime("%d %b %Y, %H:%M:%S"), "status": status,
                     "vendor": v, "results": results, "message": msg})
        DB.write_text(json.dumps(runs, indent=1))

with dash_tab:
    runs = load()
    cols = st.columns(4)
    cols[0].metric("Total runs", len(runs))
    for col, name in zip(cols[1:], ["Approved", "Pending", "Rejected"]):
        col.metric(name, sum(r["status"] == name for r in runs))
    if not runs:
        st.info("No submissions yet.")
    else:
        newest = runs[::-1]
        st.dataframe(pd.DataFrame([{
            "Time (IST)": r["time"], "Vendor": r["vendor"]["business"], "Service": r["vendor"]["service"],
            "Status": r["status"], "Bank account": mask(r["vendor"]["account"]),
            "Issues": ", ".join(x["check"] for x in r["results"] if x["status"] in ("fail", "reject")) or "None",
        } for r in newest]), hide_index=True, width="stretch")
        i = st.selectbox("Open a past run", range(len(newest)),
                         format_func=lambda i: f"{newest[i]['time']} | {newest[i]['vendor']['business']} | {newest[i]['status']}")
        for x in newest[i]["results"]:
            st.write(f"{ICON[x['status']]} **{x['check']}**: {x['detail']}")
        st.code(newest[i]["message"], language=None, wrap_lines=True)
        if st.button("Reset demo data"):
            DB.unlink(missing_ok=True)
            st.rerun()
