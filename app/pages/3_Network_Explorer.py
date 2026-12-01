"""Network Explorer - money-flow + shared-device graph around suspect accounts."""
import datetime as dt

import networkx as nx
import pandas as pd
import streamlit as st

from common import BAND_COLORS, fq, ground_truth, inr, latest_score_date, page, q, render_pyvis, trino
from mulehunter.graph_features import expand_network

page("Network Explorer", "🕸️")
sd = latest_score_date()
c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
seed_default = st.session_state.get("account_id", "")
if not seed_default:
    top = q(f"SELECT account_id FROM {fq('alerts')} ORDER BY mule_probability DESC LIMIT 1")
    seed_default = top.account_id.iloc[0] if len(top) else ""
seeds = [s.strip() for s in c1.text_input("Seed account(s), comma separated", seed_default).split(",") if s.strip()]
hops = c2.slider("Hops", 1, 3, 2)
max_nodes = c3.slider("Max accounts", 20, 300, 120, step=10)
color_by = c4.selectbox("Colour by", ["Risk band", "Community (Louvain)", "Bank"])
lo, hi = q(f"SELECT min(txn_date) AS lo, max(txn_date) AS hi FROM {fq('transactions')}").iloc[0]
window = st.slider("Transaction window", value=(pd.Timestamp(hi).date() - dt.timedelta(days=30), pd.Timestamp(hi).date()),
                   min_value=pd.Timestamp(lo).date(), max_value=pd.Timestamp(hi).date())
if not seeds:
    st.stop()

with st.spinner("Expanding network on Trino…"):
    net = expand_network(trino(), seeds, hops=hops, start=window[0], end=window[1] + dt.timedelta(days=1),
                         max_nodes=max_nodes)
ids = net["accounts"]
id_list = ", ".join(f"'{a}'" for a in ids)
info = q(f"""SELECT a.account_id, a.bank_code, a.account_status, c.occupation,
                    s.mule_probability, s.risk_band, s.primary_typology,
                    EXISTS (SELECT 1 FROM {fq('mule_labels')} l WHERE l.account_id = a.account_id AND l.label = 1) AS known_mule
             FROM {fq('accounts')} a JOIN {fq('customers')} c ON c.customer_id = a.customer_id
             LEFT JOIN {fq('mule_scores')} s ON s.account_id = a.account_id AND s.score_date = DATE '{sd}'
             WHERE a.account_id IN ({id_list})""").set_index("account_id")
gt = ground_truth().set_index("account_id") if st.session_state.get("reveal_gt") else None

money, devs = net["money_edges"], net["device_links"]
G = nx.Graph()
G.add_nodes_from(ids)
if len(money):
    G.add_weighted_edges_from(zip(money.src, money.dst, money.amount))
community = {}
if G.number_of_edges():
    for cid, comm in enumerate(nx.community.louvain_communities(G, weight="weight", seed=3)):
        community.update({v: cid for v in comm})
palette = ["#1971c2", "#e8590c", "#2f9e44", "#9c36b5", "#f08c00", "#0c8599", "#c2255c", "#5c940d", "#495057"]
bank_colors = dict(zip(sorted(info.bank_code.unique()), palette))

nodes, edges = [], []
for a in ids:
    r = info.loc[a] if a in info.index else None
    band = r.risk_band if r is not None and isinstance(r.risk_band, str) else "LOW"
    if color_by == "Risk band":
        color = BAND_COLORS.get(band, "#adb5bd")
    elif color_by == "Bank":
        color = bank_colors.get(r.bank_code if r is not None else None, "#adb5bd")
    else:
        color = palette[community.get(a, 8) % len(palette)]
    known = bool(r.known_mule) if r is not None else False
    title = (f"{a}\nbank {r.bank_code} · {r.occupation}\np(mule)={r.mule_probability:.2f} {band}\n{r.primary_typology}"
             if r is not None and pd.notna(r.mule_probability) else a)
    if gt is not None:
        title += f"\nGROUND TRUTH: {'MULE ' + gt.loc[a].ring_id + ' L' + str(gt.loc[a].layer) if a in gt.index else 'genuine'}"
    nodes.append(dict(id=a, label=a[-6:], color=color, title=title, shape="star" if known else "dot",
                      size=34 if a in seeds else (14 + 26 * float(r.mule_probability or 0) if r is not None and
                                                  pd.notna(r.mule_probability) else 12),
                      borderWidth=4 if a in seeds else 1))
for e in money.itertuples() if len(money) else []:
    edges.append(dict(source=e.src, target=e.dst, value=float(e.amount), color="#868e96",
                      title=f"{inr(e.amount)} in {e.n} txns, first {pd.Timestamp(e.first_ts):%d %b %H:%M}"))
for d in devs.device_id.unique() if len(devs) else []:
    nodes.append(dict(id=f"dev:{d}", label="📱", shape="box", color="#ffe066", title=f"Shared device {d}", size=12))
    for a in devs[devs.device_id == d].account_id:
        edges.append(dict(source=f"dev:{d}", target=a, color="#fab005", dashes=True, arrows="", width=1.5,
                          title="logged in from this device"))

m1, m2, m3, m4 = st.columns(4)
m1.metric("Accounts", len(ids))
m2.metric("Money links", len(money))
m3.metric("Shared devices", devs.device_id.nunique() if len(devs) else 0)
m4.metric("Known mules in view", int(info.known_mule.sum()) if len(info) else 0)
render_pyvis(nodes, edges, height=650)
st.caption("● size = mule probability · ★ = confirmed mule · 📱 = device shared by several accounts · "
           "edges = money flow (width = amount)")

st.subheader("Accounts in this network")
tbl = info.reset_index().sort_values("mule_probability", ascending=False)
tbl["community"] = tbl.account_id.map(community)
if gt is not None:
    tbl["ground_truth"] = tbl.account_id.map(lambda a: gt.loc[a].ring_id if a in gt.index else "genuine")
st.dataframe(tbl, use_container_width=True, hide_index=True, height=320)
