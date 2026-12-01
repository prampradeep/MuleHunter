"""Money Trail - follow an NCRP complaint through the mule layers (the 'golden hour' view)."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from common import fq, inr, page, q, record_action, render_pyvis, trino
from mulehunter.money_trail import trace_complaint

page("Money Trail", "💸")
st.markdown("<p class='mh-sub'>A victim reports on 1930 / NCRP. How far has the money travelled, through which "
            "banks, and where is it still recoverable?</p>", unsafe_allow_html=True)
cmp = q(f"""SELECT complaint_id, fraud_category, CAST(amount_lost AS double) AS amount_lost, reported_ts, victim_state,
                   first_layer_account_id FROM {fq('ncrp_complaints')} ORDER BY amount_lost DESC LIMIT 300""")
cmp["label"] = cmp.apply(lambda r: f"{r.complaint_id} · {r.fraud_category} · {inr(r.amount_lost)} · {r.victim_state}", axis=1)
c1, c2, c3 = st.columns([3, 1, 1])
pick = c1.selectbox("Complaint", cmp.label)
hops = c2.slider("Max hops", 2, 6, 5)
win = c3.slider("Hop window (h)", 6, 96, 48, step=6)
cid = pick.split(" · ")[0]

with st.spinner("Tracing on Trino (time-respecting BFS)…"):
    tr = trace_complaint(trino(), cid, max_hops=hops, hop_window_hours=win)
s, N, E = tr["summary"], tr["nodes"], tr["edges"]
m = st.columns(6)
m[0].metric("Reported loss", inr(s["reported_amount"]))
m[1].metric("Accounts in trail", s["accounts_in_trail"])
m[2].metric("Layers", s["layers"])
m[3].metric("Banks involved", s["banks_involved"])
m[4].metric("First cash-out after", f"{s['minutes_to_first_cash_out']} min" if s["minutes_to_first_cash_out"] else "—")
m[5].metric("Already exited system", f"{s['traced_out_share']:.0%}")
st.caption(f"ATM cash {inr(s['atm_cash_out'])} · crypto/wallets {inr(s['crypto_wallet_out'])} · "
           f"other external {inr(s['other_external_out'])}")

# Sankey by layer
labels = list(dict.fromkeys(list(E.src) + list(E.dst)))
idx = {l: i for i, l in enumerate(labels)}
kind = dict(zip(N.account_id, N.kind))
col = {"VICTIM": "#1971c2", "ACCOUNT": "#e8590c", "ATM_CASH_OUT": "#c92a2a", "CRYPTO_WALLET": "#862e9c",
       "EXTERNAL": "#495057"}
agg = E.groupby(["src", "dst"], as_index=False).amount.sum()
fig = go.Figure(go.Sankey(
    node=dict(label=[(l if kind.get(l) != "ACCOUNT" else "…" + l[-6:]) for l in labels], pad=14, thickness=14,
              color=[col.get(kind.get(l, "EXTERNAL"), "#868e96") for l in labels]),
    link=dict(source=agg.src.map(idx), target=agg.dst.map(idx), value=agg.amount,
              hovertemplate="%{source.label} → %{target.label}<br>₹%{value:,.0f}<extra></extra>")))
fig.update_layout(height=480, margin=dict(l=10, r=10, t=10, b=10), font_size=11)
st.plotly_chart(fig, use_container_width=True)

tab_graph, tab_hops, tab_act = st.tabs(["🕸️ Layered graph", "⏱️ Hop timeline", "🛑 Golden-hour action"])
with tab_graph:
    nodes = [dict(id=r.account_id, label=(r.account_id[-6:] if r.kind == "ACCOUNT" else r.kind.replace("_", " ")),
                  level=int(r.hop), color=col.get(r.kind, "#868e96"), shape="dot" if r.kind == "ACCOUNT" else "box",
                  title=f"{r.account_id}\nlayer {r.hop}\nin: {inr(r.amount_in)}") for r in N.itertuples()]
    edges = [dict(source=e.src, target=e.dst, value=float(e.amount),
                  title=f"{inr(e.amount)} · {e.channel} · {pd.Timestamp(e.txn_ts):%d %b %H:%M}") for e in E.itertuples()]
    render_pyvis(nodes, edges, height=520, hierarchical=True)
with tab_hops:
    E2 = E.copy()
    E2["txn_ts"] = pd.to_datetime(E2.txn_ts)
    E2["minutes_since_report_txn"] = ((E2.txn_ts - E2.txn_ts.min()).dt.total_seconds() / 60).round(1)
    st.dataframe(E2.sort_values("txn_ts"), use_container_width=True, hide_index=True, height=420)
with tab_act:
    holding = N[(N.kind == "ACCOUNT")]
    st.markdown(f"**{len(holding)} consortium accounts** received money from this complaint. Under the I4C/CFCFRMS "
                "process the bank places a lien on the traced amount and alerts the next bank in the chain.")
    st.dataframe(holding[["account_id", "hop", "first_seen", "amount_in"]], use_container_width=True, hide_index=True)
    if st.button(f"🔒 Mark lien on all {len(holding)} accounts and log case actions", type="primary"):
        for a in holding.account_id:
            record_action(a, "LIEN_MARKED", f"Lien from money trail of NCRP complaint {cid}")
        st.success("Liens recorded (accounts.account_status updated, case_actions appended)")
