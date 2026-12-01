"""Graph analytics for mule detection.

Two graphs per as_of_date (same window as the other feature groups):
  * money graph    directed account -> account edges inside the consortium (amount, count)
  * identity graph account <-> shared key (device, VPN/hosting IP, registered mobile, PAN)
    Mobile carrier-grade-NAT IPs are deliberately excluded: thousands of genuine users share them.

Features use only labels confirmed BEFORE as_of_date and always exclude the account itself,
so they are point-in-time correct ("guilt by association", not label leakage).
"""
from __future__ import annotations

import datetime as dt

import networkx as nx
import numpy as np
import pandas as pd
import scipy.sparse as sp

from .trino_client import TrinoClient

MAX_ACCOUNTS_PER_KEY = 50          # ignore keys shared by huge populations (shared office Wi-Fi etc.)


def load_graph_inputs(tc: TrinoClient, as_of: dt.date, window_days: int = 30) -> dict[str, pd.DataFrame]:
    start = as_of - dt.timedelta(days=window_days)
    tz = "Asia/Kolkata"
    accounts = tc.query_df(f"SELECT account_id FROM {tc.fq('accounts')} WHERE open_date < DATE '{as_of}'")
    edges = tc.query_df(f"""
        SELECT account_id AS src, counterparty_account_id AS dst, count(*) AS n,
               sum(CAST(amount AS double)) AS amount, min(txn_ts) AS first_ts, max(txn_ts) AS last_ts
        FROM {tc.fq('transactions')}
        WHERE direction = 'DR' AND status = 'SUCCESS'
          AND counterparty_bank_code IN (SELECT bank_code FROM {tc.fq('bank_master')})
          AND txn_date >= DATE '{start}' AND txn_date < DATE '{as_of}'
        GROUP BY account_id, counterparty_account_id""")
    links = tc.query_df(f"""
        SELECT DISTINCT account_id, 'DEV:' || device_id AS link_key
        FROM {tc.fq('device_sessions')}
        WHERE event_ts >= TIMESTAMP '{start} 00:00:00 {tz}' AND event_ts < TIMESTAMP '{as_of} 00:00:00 {tz}'
        UNION
        SELECT DISTINCT account_id, 'IP:' || ip_address
        FROM {tc.fq('device_sessions')}
        WHERE ip_type IN ('VPN', 'HOSTING')
          AND event_ts >= TIMESTAMP '{start} 00:00:00 {tz}' AND event_ts < TIMESTAMP '{as_of} 00:00:00 {tz}'
        UNION
        SELECT a.account_id, 'MOB:' || c.mobile_token
        FROM {tc.fq('accounts')} a JOIN {tc.fq('customers')} c ON c.customer_id = a.customer_id
        WHERE a.open_date < DATE '{as_of}'
        UNION
        SELECT a.account_id, 'PAN:' || c.pan_token
        FROM {tc.fq('accounts')} a JOIN {tc.fq('customers')} c ON c.customer_id = a.customer_id
        WHERE a.open_date < DATE '{as_of}'""")
    known = tc.query_df(f"""
        SELECT account_id FROM {tc.fq('mule_labels')}
        GROUP BY account_id
        HAVING max_by(label, label_ts) = 1 AND min(label_date) < DATE '{as_of}'""")
    return dict(accounts=accounts, edges=edges, links=links, known=known)


def build_money_graph(nodes, edges: pd.DataFrame) -> nx.DiGraph:
    G = nx.DiGraph()
    G.add_nodes_from(nodes)
    node_set = set(nodes)
    e = edges[edges.src.isin(node_set) & edges.dst.isin(node_set) & (edges.src != edges.dst)]
    G.add_weighted_edges_from(zip(e.src, e.dst, e.amount.astype(float)))
    return G


def _identity_components(nodes: list[str], links: pd.DataFrame) -> dict[str, int]:
    node_set = set(nodes)
    L = links[links.account_id.isin(node_set)]
    sizes = L.groupby("link_key").account_id.nunique()
    keep = sizes[(sizes >= 2) & (sizes <= MAX_ACCOUNTS_PER_KEY)].index
    L = L[L.link_key.isin(keep)]
    H = nx.Graph()
    H.add_nodes_from(nodes)
    H.add_edges_from(zip(L.account_id, "K|" + L.link_key))
    comp = {}
    for cid, cc in enumerate(nx.connected_components(H)):
        for v in cc:
            if not v.startswith("K|"):
                comp[v] = cid
    return comp


def compute_graph_features(inputs: dict[str, pd.DataFrame], seed: int = 7) -> pd.DataFrame:
    nodes = inputs["accounts"].account_id.tolist()
    idx = {a: i for i, a in enumerate(nodes)}
    n = len(nodes)
    known = np.zeros(n)
    for a in inputs["known"].account_id:
        if a in idx:
            known[idx[a]] = 1.0

    G = build_money_graph(nodes, inputs["edges"])
    U = G.to_undirected()
    in_deg = np.array([G.in_degree(a) for a in nodes])
    out_deg = np.array([G.out_degree(a) for a in nodes])
    pr = nx.pagerank(G, alpha=0.85, weight="weight") if G.number_of_edges() else {a: 1 / n for a in nodes}
    pagerank = np.array([pr[a] * n for a in nodes])

    # guilt by association with sparse matrix products (scales to millions of edges)
    rows, cols = [], []
    for u, v in U.edges():
        rows += [idx[u], idx[v]]
        cols += [idx[v], idx[u]]
    A = sp.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
    A.data[:] = 1.0
    one_hop = A @ known
    reach2 = ((A + A @ A) > 0).astype(float)
    reach2.setdiag(0)
    two_hop = reach2 @ known

    clustering = nx.clustering(U)
    comm_of, comm_size, comm_known = {}, {}, {}
    if U.number_of_edges():
        for cid, members in enumerate(nx.community.louvain_communities(U, weight="weight", seed=seed)):
            for v in members:
                comm_of[v] = cid
            comm_size[cid] = len(members)
            comm_known[cid] = sum(known[idx[v]] for v in members)
    community_size = np.array([comm_size.get(comm_of.get(a), 1) for a in nodes])
    community_known = np.array([comm_known.get(comm_of.get(a), 0.0) for a in nodes]) - known
    community_ratio = np.where(community_size > 1, community_known / np.maximum(community_size - 1, 1), 0.0)

    comp = _identity_components(nodes, inputs["links"])
    comp_series = pd.Series([comp[a] for a in nodes])
    comp_size = comp_series.map(comp_series.value_counts()).values
    comp_known = comp_series.map(pd.Series(known).groupby(comp_series).sum()).values - known

    return pd.DataFrame(dict(
        account_id=nodes,
        money_in_degree=in_deg.astype("int64"),
        money_out_degree=out_deg.astype("int64"),
        pagerank_score=np.round(pagerank, 6),
        known_mule_neighbors_1hop=np.round(one_hop).astype("int64"),
        known_mule_neighbors_2hop=np.round(two_hop).astype("int64"),
        identity_cluster_size=comp_size.astype("int64"),
        identity_cluster_known_mules=np.round(comp_known).astype("int64"),
        community_size=community_size.astype("int64"),
        community_known_mule_ratio=np.round(community_ratio, 6),
        clustering_coeff=np.round([clustering.get(a, 0.0) for a in nodes], 6),
    ))


# ---------------------------------------------------------------------- network explorer (app / notebook 04)
def expand_network(tc: TrinoClient, seeds: list[str], hops: int = 2, start: dt.date | None = None,
                   end: dt.date | None = None, max_nodes: int = 150) -> dict[str, pd.DataFrame]:
    """Money + shared-device neighbourhood of seed accounts for visualisation."""
    end = end or dt.date.today() + dt.timedelta(days=1)
    start = start or end - dt.timedelta(days=60)
    frontier, seen = set(seeds), set(seeds)
    money, dev = [], []
    for _ in range(hops):
        if not frontier or len(seen) >= max_nodes:
            break
        ids = ", ".join(f"'{a}'" for a in frontier)
        m = tc.query_df(f"""
            SELECT account_id AS src, counterparty_account_id AS dst, count(*) AS n,
                   sum(CAST(amount AS double)) AS amount, min(txn_ts) AS first_ts
            FROM {tc.fq('transactions')}
            WHERE status = 'SUCCESS' AND direction = 'DR'
              AND counterparty_bank_code IN (SELECT bank_code FROM {tc.fq('bank_master')})
              AND txn_date >= DATE '{start}' AND txn_date < DATE '{end}'
              AND (account_id IN ({ids}) OR counterparty_account_id IN ({ids}))
            GROUP BY account_id, counterparty_account_id""")
        d = tc.query_df(f"""
            WITH s AS (SELECT DISTINCT account_id, device_id FROM {tc.fq('device_sessions')}
                       WHERE event_ts >= TIMESTAMP '{start} 00:00:00 Asia/Kolkata')
            SELECT s2.account_id, s2.device_id
            FROM s s1 JOIN s s2 ON s1.device_id = s2.device_id
            WHERE s1.account_id IN ({ids})""")
        money.append(m)
        dev.append(d)
        # keep the strongest money links first so the picture stays readable
        m = m.sort_values("amount", ascending=False)
        new = (set(m.src) | set(m.dst) | set(d.account_id)) - seen
        new = list(new)[: max(0, max_nodes - len(seen))]
        seen |= set(new)
        frontier = set(new)
    money_df = pd.concat(money, ignore_index=True).drop_duplicates(["src", "dst"]) if money else pd.DataFrame()
    dev_df = pd.concat(dev, ignore_index=True).drop_duplicates() if dev else pd.DataFrame()
    if len(money_df):
        money_df = money_df[money_df.src.isin(seen) & money_df.dst.isin(seen)]
    if len(dev_df):
        dev_df = dev_df[dev_df.account_id.isin(seen)]
        shared = dev_df.groupby("device_id").account_id.nunique()
        dev_df = dev_df[dev_df.device_id.isin(shared[shared >= 2].index)]
    return dict(accounts=sorted(seen), money_edges=money_df, device_links=dev_df)
