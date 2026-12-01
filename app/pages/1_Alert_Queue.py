"""Alert queue - capacity-based work list for the Fraud Risk Unit."""
import pandas as pd
import streamlit as st

from common import fq, ground_truth, page, parse_json, q

page("Alert Queue", "🚨")
alerts = q(f"""SELECT a.alert_id, a.account_id, a.bank_code, a.created_ts, a.mule_probability, a.risk_band,
                      a.primary_typology, a.top_reasons, a.status, a.assigned_to, a.model_version,
                      c.occupation, c.kyc_type, acc.account_status
               FROM {fq('alerts')} a
               JOIN {fq('accounts')} acc ON acc.account_id = a.account_id
               JOIN {fq('customers')} c ON c.customer_id = acc.customer_id
               ORDER BY a.mule_probability DESC""")
if alerts.empty:
    st.info("No alerts yet - run notebook 08 or the batch-score job.")
    st.stop()

f1, f2, f3, f4 = st.columns(4)
status_opts = sorted(alerts.status.unique())
status = f1.multiselect("Status", status_opts, default=[x for x in ("OPEN", "IN_REVIEW") if x in status_opts])
banks = f2.multiselect("Bank", sorted(alerts.bank_code.unique()))
bands = f3.multiselect("Risk band", ["CRITICAL", "HIGH", "MEDIUM"])
typ = f4.multiselect("Pattern", sorted(alerts.primary_typology.unique()))
v = alerts[alerts.status.isin(status or alerts.status.unique())]
if banks:
    v = v[v.bank_code.isin(banks)]
if bands:
    v = v[v.risk_band.isin(bands)]
if typ:
    v = v[v.primary_typology.isin(typ)]
v = v.copy()
v["why"] = v.top_reasons.map(lambda s: " · ".join(r["reason"] for r in (parse_json(s, []) or [])[:2]))
if st.session_state.get("reveal_gt"):
    gt = ground_truth()
    v["ground_truth"] = v.account_id.map(dict(zip(gt.account_id, gt.gt_typology))).fillna("genuine")

st.caption(f"{len(v)} alerts · sorted by mule probability · click a row, then open Account 360")
cols = ["alert_id", "account_id", "bank_code", "risk_band", "mule_probability", "primary_typology", "why",
        "occupation", "kyc_type", "status", "account_status"] + (["ground_truth"] if "ground_truth" in v else [])
event = st.dataframe(
    v[cols], use_container_width=True, hide_index=True, height=560, on_select="rerun", selection_mode="single-row",
    column_config={"mule_probability": st.column_config.ProgressColumn("p(mule)", min_value=0, max_value=1,
                                                                       format="%.2f"),
                   "why": st.column_config.TextColumn("Top reasons", width="large")})
rows = event.selection.rows if event and hasattr(event, "selection") else []
if rows:
    acc = v.iloc[rows[0]].account_id
    st.session_state["account_id"] = acc
    st.session_state["alert_id"] = v.iloc[rows[0]].alert_id
    c1, c2 = st.columns([1, 4])
    c1.success(f"Selected {acc}")
    if c2.button("Open Account 360 →", type="primary"):
        st.switch_page("pages/2_Account_360.py")
