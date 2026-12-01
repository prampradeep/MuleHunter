"""Account 360 - profile, model explanation, live re-score, transactions, feature time travel, actions."""
import json

import altair as alt
import pandas as pd
import streamlit as st

from common import (BAND_COLORS, band_badge, fq, ground_truth, inr, latest_score_date, page, parse_json, q,
                    record_action, score_account, to_ist)

page("Account 360", "🔎")
acc = st.text_input("Account number", st.session_state.get("account_id", "")).strip()
if not acc:
    top = q(f"SELECT account_id FROM {fq('alerts')} ORDER BY mule_probability DESC LIMIT 1")
    st.info("Enter an account number, or pick one in the Alert Queue." +
            (f" Example: `{top.account_id.iloc[0]}`" if len(top) else ""))
    st.stop()
st.session_state["account_id"] = acc

prof = q(f"""SELECT a.*, c.full_name, c.gender, c.age, c.occupation, c.persona, c.annual_income, c.kyc_type,
                    c.kyc_risk_category, c.onboarding_channel, c.city, c.state, c.pan_number, c.mobile_number,
                    b.bank_name
             FROM {fq('accounts')} a JOIN {fq('customers')} c ON c.customer_id = a.customer_id
             JOIN {fq('bank_master')} b ON b.bank_code = a.bank_code
             WHERE a.account_id = '{acc}'""")
if prof.empty:
    st.error("Account not found")
    st.stop()
p = prof.iloc[0]
sd = latest_score_date()
score = q(f"SELECT * FROM {fq('mule_scores')} WHERE account_id = '{acc}' AND score_date = DATE '{sd}'") if sd else pd.DataFrame()

h1, h2, h3 = st.columns([2, 1.2, 1])
with h1:
    st.markdown(f"#### {p.full_name} &nbsp;·&nbsp; {p.bank_name}")
    st.markdown(f"`{acc}` · {p.account_type} · opened **{p.open_date}** · {p.ifsc} ({p.branch_city}) · "
                f"status **{p.account_status}**")
    st.markdown(f"{p.age} y · {p.occupation} · income {inr(p.annual_income)}/yr · KYC **{p.kyc_type}** "
                f"({p.kyc_risk_category}) via {p.onboarding_channel} · PAN {p.pan_number} · mobile {p.mobile_number}")
with h2:
    if len(score):
        s = score.iloc[0]
        st.markdown(f"Mule probability<br><span style='font-size:2.4rem;font-weight:700;color:"
                    f"{BAND_COLORS.get(s.risk_band)}'>{s.mule_probability:.1%}</span> {band_badge(s.risk_band)}",
                    unsafe_allow_html=True)
        st.caption(f"{s.primary_typology} · model v{s.model_version} · features as of {s.features_as_of}")
with h3:
    if st.session_state.get("reveal_gt"):
        gt = ground_truth()
        row = gt[gt.account_id == acc]
        st.markdown("**Ground truth (demo)**")
        st.write(f"🔴 Mule · {row.ring_id.iloc[0]} · layer L{row.layer.iloc[0]} · {row.gt_typology.iloc[0]}"
                 if len(row) else "🟢 Genuine customer")
    if st.button("⚡ Live re-score (model endpoint)", use_container_width=True):
        with st.spinner("Scoring…"):
            st.session_state["live"] = score_account(acc)
if "live" in st.session_state and st.session_state["live"].get("account_id") == acc:
    lv = st.session_state["live"]
    st.success(f"Live score {lv['mule_probability']:.1%} ({lv['risk_band']}) · {lv['primary_typology']} · "
               f"{lv.get('latency_ms')} ms · {lv.get('served_by')}")

tab_why, tab_txn, tab_tt, tab_dev, tab_act = st.tabs(
    ["🧠 Why flagged", "💳 Transactions", "⏳ Feature time travel", "📱 Devices & sessions", "🗂️ Case actions"])

with tab_why:
    if len(score):
        reasons = pd.DataFrame(parse_json(score.iloc[0].top_reasons, []))
        mix = parse_json(score.iloc[0].typology_mix, {})
        c1, c2 = st.columns([1.6, 1])
        with c1:
            st.markdown("**Top reason codes (TreeSHAP contribution)**")
            if len(reasons):
                st.altair_chart(alt.Chart(reasons).mark_bar(color="#c92a2a").encode(
                    y=alt.Y("reason:N", sort="-x", title=None, axis=alt.Axis(labelLimit=420)),
                    x=alt.X("shap:Q", title="Contribution to log-odds"),
                    tooltip=["feature", "value", "shap", "typology"]).properties(height=260),
                    use_container_width=True)
        with c2:
            st.markdown("**Mule-pattern attribution**")
            m = pd.DataFrame({"pattern": list(mix), "share": list(mix.values())})
            if len(m):
                st.altair_chart(alt.Chart(m).mark_arc(innerRadius=55).encode(
                    theta="share:Q", color=alt.Color("pattern:N", legend=alt.Legend(orient="bottom", columns=2)),
                    tooltip=["pattern", alt.Tooltip("share:Q", format=".0%")]).properties(height=280),
                    use_container_width=True)
    else:
        st.info("Not scored yet.")

with tab_txn:
    tx = q(f"""SELECT txn_ts, direction, CAST(amount AS double) AS amount, channel, txn_type, counterparty_account_id,
                      counterparty_bank_code, location_city, device_id, CAST(balance_after AS double) AS balance_after, status
               FROM {fq('transactions')} WHERE account_id = '{acc}' ORDER BY txn_ts DESC LIMIT 2000""")
    if len(tx):
        tx["txn_ts"] = to_ist(tx.txn_ts)
        c1, c2, c3 = st.columns(3)
        c1.metric("Credits", inr(tx[tx.direction == "CR"].amount.sum()))
        c2.metric("Debits", inr(tx[tx.direction == "DR"].amount.sum()))
        c3.metric("Counterparties", tx.counterparty_account_id.nunique())
        st.altair_chart(alt.Chart(tx).mark_circle(opacity=0.75).encode(
            x=alt.X("txn_ts:T", title=None), y=alt.Y("amount:Q", scale=alt.Scale(type="log"), title="Amount ₹ (log)"),
            color=alt.Color("direction:N", scale=alt.Scale(domain=["CR", "DR"], range=["#2f9e44", "#c92a2a"])),
            size=alt.value(45), tooltip=["txn_ts:T", "direction", "amount", "channel", "txn_type",
                                         "counterparty_account_id"]).properties(height=260).interactive(),
            use_container_width=True)
        st.dataframe(tx.head(300), use_container_width=True, hide_index=True, height=300)

with tab_tt:
    st.caption("Every feature value is read from Iceberg feature tables: one partition per as_of_date, "
               "one snapshot per materialisation - the investigator sees exactly what the model saw.")
    hist = q(f"""SELECT t.as_of_date, t.pass_through_ratio_30d, t.quick_out_ratio_30d, t.median_dwell_minutes_30d,
                        t.uniq_cr_counterparties_30d, t.cr_amt_30d, d.max_accounts_per_device_30d,
                        d.vpn_hosting_login_ratio_30d, g.known_mule_neighbors_2hop, g.identity_cluster_size
                 FROM {fq('fs_fg_txn_behaviour')} t
                 LEFT JOIN {fq('fs_fg_device_digital')} d ON d.account_id = t.account_id AND d.as_of_date = t.as_of_date
                 LEFT JOIN {fq('fs_fg_graph_network')} g ON g.account_id = t.account_id AND g.as_of_date = t.as_of_date
                 WHERE t.account_id = '{acc}' ORDER BY t.as_of_date""")
    if len(hist):
        feats = [c for c in hist.columns if c != "as_of_date"]
        pick = st.multiselect("Features", feats, default=["pass_through_ratio_30d", "quick_out_ratio_30d",
                                                           "max_accounts_per_device_30d"])
        long = hist.melt("as_of_date", pick, "feature", "value")
        st.altair_chart(alt.Chart(long).mark_line(point=True).encode(
            x=alt.X("as_of_date:T", title="Feature snapshot (as_of_date)"), y="value:Q", color="feature:N",
            tooltip=["as_of_date:T", "feature", "value"]).properties(height=280), use_container_width=True)
        st.dataframe(hist, use_container_width=True, hide_index=True)

with tab_dev:
    ses = q(f"""SELECT s.event_ts, s.event_type, s.device_id, d.device_model, d.is_rooted, d.is_emulator,
                       s.ip_address, s.ip_type, s.ip_city,
                       (SELECT count(DISTINCT s2.account_id) FROM {fq('device_sessions')} s2
                         WHERE s2.device_id = s.device_id) AS accounts_on_device
                FROM {fq('device_sessions')} s LEFT JOIN {fq('devices')} d ON d.device_id = s.device_id
                WHERE s.account_id = '{acc}' ORDER BY s.event_ts DESC LIMIT 400""")
    st.dataframe(ses, use_container_width=True, hide_index=True, height=420)

with tab_act:
    hist = q(f"SELECT action_ts, action_type, action_by, notes FROM {fq('case_actions')} "
             f"WHERE account_id = '{acc}' ORDER BY action_ts DESC")
    c1, c2 = st.columns([1, 1.3])
    with c1:
        st.markdown("**Record an action** (writes ACID rows to Iceberg; labels feed the next retrain)")
        notes = st.text_area("Notes", height=90)
        b = st.columns(2)
        alert_id = st.session_state.get("alert_id")
        for i, (label, action) in enumerate([("✅ Confirm mule", "CONFIRM_MULE"), ("❎ False positive", "FALSE_POSITIVE"),
                                             ("🔒 Mark lien", "LIEN_MARKED"), ("⛔ Debit freeze", "DEBIT_FREEZE")]):
            if b[i % 2].button(label, use_container_width=True):
                record_action(acc, action, notes, alert_id)
                st.success(f"{action} recorded")
        st.dataframe(hist, use_container_width=True, hide_index=True)
    with c2:
        from mulehunter import llm
        st.markdown("**GenAI investigator copilot**")
        if not llm.is_configured():
            st.info("Set LLM_BASE_URL / LLM_MODEL (and LLM_API_KEY or /tmp/jwt) to enable case summaries and STR drafts.")
        else:
            evidence = dict(account=p[["account_id", "bank_name", "account_type", "open_date", "occupation", "age",
                                       "kyc_type", "onboarding_channel", "annual_income", "branch_city"]].to_dict(),
                            score=score.iloc[0][["mule_probability", "risk_band", "primary_typology"]].to_dict()
                            if len(score) else None,
                            reasons=parse_json(score.iloc[0].top_reasons, []) if len(score) else [],
                            recent_transactions=tx.head(25).to_dict("records") if len(tx) else [],
                            actions=hist.to_dict("records"))
            cc = st.columns(2)
            if cc[0].button("📝 Case summary", use_container_width=True):
                with st.spinner("Drafting…"):
                    st.session_state["case_md"] = llm.case_summary(evidence)
            if cc[1].button("📄 Draft STR narrative", use_container_width=True):
                with st.spinner("Drafting STR grounds of suspicion…"):
                    st.session_state["str_md"] = llm.str_narrative(evidence)
            if st.session_state.get("case_md"):
                st.markdown(st.session_state["case_md"])
            if st.session_state.get("str_md"):
                st.text_area("STR draft (review before filing with FIU-IND)", st.session_state["str_md"], height=320)
                if st.button("Save STR draft to case file"):
                    record_action(acc, "STR_FILED", "STR drafted with GenAI copilot - pending approval",
                                  st.session_state.get("alert_id"), st.session_state["str_md"])
                    st.success("Saved to case_actions")
