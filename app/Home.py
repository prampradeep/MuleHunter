"""MuleHunter Command Center - overview."""
import altair as alt
import pandas as pd
import streamlit as st

from common import BAND_COLORS, fq, ground_truth, inr, latest_score_date, page, q

page("Command Center", "🛡️")
sd = latest_score_date()
st.markdown("<p class='mh-sub'>Five-bank consortium · Iceberg lakehouse · Trino · Cloudera AI. "
            f"Latest scoring run: <b>{sd or 'not scored yet - run notebook 08'}</b></p>", unsafe_allow_html=True)

kpi = q(f"""
    SELECT (SELECT count(*) FROM {fq('accounts')}) AS accounts,
           (SELECT count(*) FROM {fq('transactions')}) AS legs,
           (SELECT count(*) FROM {fq('ncrp_complaints')}) AS complaints,
           (SELECT sum(CAST(amount_lost AS double)) FROM {fq('ncrp_complaints')}) AS lost,
           (SELECT count(DISTINCT account_id) FROM {fq('mule_labels')} WHERE label = 1) AS confirmed,
           (SELECT count(*) FROM {fq('alerts')} WHERE status IN ('OPEN', 'IN_REVIEW')) AS open_alerts""").iloc[0]
c = st.columns(6)
c[0].metric("Accounts monitored", f"{int(kpi.accounts):,}")
c[1].metric("Ledger legs (Iceberg)", f"{int(kpi.legs):,}")
c[2].metric("NCRP / 1930 complaints", f"{int(kpi.complaints):,}")
c[3].metric("Reported victim loss", inr(kpi.lost))
c[4].metric("Confirmed mules", f"{int(kpi.confirmed):,}")
c[5].metric("Open alerts", f"{int(kpi.open_alerts):,}")

if sd is None:
    st.info("No model scores yet. Run notebooks 05-08 (or the batch-score job) to populate mule_scores and alerts.")
    st.stop()

scores = q(f"SELECT account_id, bank_code, mule_probability, risk_band, primary_typology, is_known_mule "
           f"FROM {fq('mule_scores')} WHERE score_date = DATE '{sd}'")
left, right = st.columns([1.1, 1])
with left:
    st.subheader("Risk bands by member bank")
    bands = scores.groupby(["bank_code", "risk_band"]).size().reset_index(name="accounts")
    bands = bands[bands.risk_band != "LOW"]
    st.altair_chart(alt.Chart(bands).mark_bar().encode(
        x=alt.X("bank_code:N", title=None), y=alt.Y("accounts:Q", title="Accounts"),
        color=alt.Color("risk_band:N", scale=alt.Scale(domain=list(BAND_COLORS), range=list(BAND_COLORS.values())),
                        legend=alt.Legend(title="Band", orient="top")),
        tooltip=["bank_code", "risk_band", "accounts"]).properties(height=300), use_container_width=True)
with right:
    st.subheader("Dominant mule pattern (high-risk)")
    hr = scores[scores.risk_band.isin(["CRITICAL", "HIGH"])]
    typ = hr.primary_typology.value_counts().reset_index()
    typ.columns = ["pattern", "accounts"]
    st.altair_chart(alt.Chart(typ).mark_bar(color="#F96702").encode(
        y=alt.Y("pattern:N", sort="-x", title=None), x=alt.X("accounts:Q", title="Accounts"),
        tooltip=["pattern", "accounts"]).properties(height=300), use_container_width=True)

st.subheader("Hidden-mule discovery")
new = scores[~scores.is_known_mule & scores.risk_band.isin(["CRITICAL", "HIGH"])]
c = st.columns(4)
c[0].metric("High-risk, not yet confirmed", f"{len(new):,}")
c[1].metric("Already confirmed mules scored high",
            f"{int((scores.is_known_mule & scores.risk_band.isin(['CRITICAL', 'HIGH'])).sum()):,}")
if st.session_state.get("reveal_gt"):
    gt = ground_truth()
    hit = new.account_id.isin(gt.account_id).mean() if len(new) else 0
    c[2].metric("…of which truly mules (ground truth)", f"{hit:.0%}")
    hidden_total = (~scores.is_known_mule & scores.account_id.isin(gt.account_id)).sum()
    c[3].metric("Hidden mules found / total hidden", f"{int(new.account_id.isin(gt.account_id).sum())} / {hidden_total}")
else:
    c[2].caption("Toggle *Reveal simulation ground truth* in the sidebar to see how many of these are real mules.")

st.subheader("Complaints & reported loss over time")
daily = q(f"""SELECT CAST(at_timezone(reported_ts, 'Asia/Kolkata') AS date) AS day, fraud_category,
                     count(*) AS complaints, sum(CAST(amount_lost AS double)) AS lost
              FROM {fq('ncrp_complaints')} GROUP BY 1, 2 ORDER BY 1""")
st.altair_chart(alt.Chart(daily).mark_area(opacity=0.85).encode(
    x=alt.X("day:T", title=None), y=alt.Y("sum(complaints):Q", stack=True, title="Complaints"),
    color=alt.Color("fraud_category:N", legend=alt.Legend(orient="top", title=None)),
    tooltip=["day:T", "fraud_category", "complaints", alt.Tooltip("lost:Q", format=",.0f")]).properties(height=240),
    use_container_width=True)

st.subheader("Cash-out geography (ATM withdrawals by high-risk accounts)")
atm = q(f"""SELECT t.location_city AS city, count(*) AS withdrawals, sum(CAST(t.amount AS double)) AS cash
            FROM {fq('transactions')} t JOIN {fq('mule_scores')} s
              ON s.account_id = t.account_id AND s.score_date = DATE '{sd}' AND s.risk_band IN ('CRITICAL', 'HIGH')
            WHERE t.channel = 'ATM' GROUP BY 1 ORDER BY cash DESC LIMIT 12""")
st.altair_chart(alt.Chart(atm).mark_bar(color="#c92a2a").encode(
    x=alt.X("city:N", sort="-y", title=None), y=alt.Y("cash:Q", title="Cash withdrawn (₹)"),
    tooltip=["city", "withdrawals", alt.Tooltip("cash:Q", format=",.0f")]).properties(height=240),
    use_container_width=True)
st.caption("Pages: Alert Queue → Account 360 → Network Explorer → Money Trail → Feature Store → Copilot")
