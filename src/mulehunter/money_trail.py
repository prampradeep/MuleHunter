"""Follow-the-money: trace an NCRP complaint forward through mule layers (the "golden hour" view).

Time-respecting breadth-first search: from each account we only follow debits that happen AFTER the
money arrived (within hop_window_hours), and only up to ~the amount that arrived (follow-the-money
cap), so unrelated genuine spending is not dragged into the trail.
"""
from __future__ import annotations

import pandas as pd

from .trino_client import TrinoClient


def _ts_lit(ts) -> str:
    t = pd.Timestamp(ts)
    t = t.tz_localize("Asia/Kolkata") if t.tzinfo is None else t
    return f"TIMESTAMP '{t.tz_convert('UTC').strftime('%Y-%m-%d %H:%M:%S.%f')} UTC'"


def trace_complaint(tc: TrinoClient, complaint_id: str, max_hops: int = 5, hop_window_hours: int = 48,
                    amount_cap: float = 1.10) -> dict:
    cid = complaint_id.replace("'", "")
    complaint = tc.query_df(f"SELECT * FROM {tc.fq('ncrp_complaints')} WHERE complaint_id = '{cid}'")
    seeds = tc.query_df(f"""
        SELECT beneficiary_account_id AS account_id, beneficiary_bank_code AS bank_code, txn_ts, amount, transfer_ref
        FROM {tc.fq('ncrp_complaint_txns')} WHERE complaint_id = '{cid}' ORDER BY txn_ts""")
    if seeds.empty:
        raise ValueError(f"complaint {cid} not found")
    banks = set(tc.query_df(f"SELECT bank_code FROM {tc.fq('bank_master')}").bank_code)

    victim = complaint.victim_account_id.iloc[0]
    edges = [dict(src=victim, dst=r.account_id, amount=float(r.amount), txn_ts=r.txn_ts, channel="VICTIM_PAYMENT",
                  txn_type="REPORTED", hop=0, dst_kind="ACCOUNT", transfer_ref=r.transfer_ref)
             for r in seeds.itertuples()]
    nodes = {victim: dict(account_id=victim, hop=0, kind="VICTIM", first_seen=seeds.txn_ts.min(),
                          amount_in=float(seeds.amount.sum()))}
    frontier = {}
    for r in seeds.itertuples():
        f = frontier.setdefault(r.account_id, dict(arrival=r.txn_ts, amount=0.0))
        f["arrival"] = min(f["arrival"], r.txn_ts)
        f["amount"] += float(r.amount)
    window = pd.Timedelta(hours=hop_window_hours)

    for hop in range(1, max_hops + 1):
        if not frontier:
            break
        for acc, f in frontier.items():
            if acc not in nodes:
                nodes[acc] = dict(account_id=acc, hop=hop, kind="ACCOUNT", first_seen=f["arrival"],
                                  amount_in=f["amount"])
        ids = ", ".join(f"'{a}'" for a in frontier)
        lo = min(f["arrival"] for f in frontier.values())
        hi = max(f["arrival"] for f in frontier.values()) + window
        dr = tc.query_df(f"""
            SELECT account_id, txn_ts, CAST(amount AS double) AS amount, counterparty_account_id,
                   counterparty_bank_code, channel, txn_type, transfer_ref, location_city
            FROM {tc.fq('transactions')}
            WHERE direction = 'DR' AND status = 'SUCCESS' AND account_id IN ({ids})
              AND txn_ts >= {_ts_lit(lo)} AND txn_ts < {_ts_lit(hi)}
              AND txn_date >= DATE '{pd.Timestamp(lo).date()}' AND txn_date <= DATE '{pd.Timestamp(hi).date()}'
            ORDER BY account_id, txn_ts""")
        nxt = {}
        for acc, f in frontier.items():
            rows = dr[(dr.account_id == acc) & (dr.txn_ts >= f["arrival"]) & (dr.txn_ts < f["arrival"] + window)]
            budget = f["amount"] * amount_cap
            for r in rows.itertuples():
                if budget <= 0:
                    break
                budget -= r.amount
                internal = r.counterparty_bank_code in banks
                kind = ("ACCOUNT" if internal else "ATM_CASH_OUT" if r.channel == "ATM" else
                        "CRYPTO_WALLET" if r.txn_type in ("VDA_PURCHASE", "WALLET_LOAD") else "EXTERNAL")
                dst = r.counterparty_account_id if kind != "ATM_CASH_OUT" else f"ATM@{r.location_city}"
                edges.append(dict(src=acc, dst=dst, amount=r.amount, txn_ts=r.txn_ts, channel=r.channel,
                                  txn_type=r.txn_type, hop=hop, dst_kind=kind, transfer_ref=r.transfer_ref))
                if internal:
                    if dst not in nodes:
                        g = nxt.setdefault(dst, dict(arrival=r.txn_ts, amount=0.0))
                        g["arrival"] = min(g["arrival"], r.txn_ts)
                        g["amount"] += r.amount
                elif dst not in nodes:
                    nodes[dst] = dict(account_id=dst, hop=hop + 1, kind=kind, first_seen=r.txn_ts, amount_in=0.0)
                if not internal:
                    nodes[dst]["amount_in"] += r.amount
        frontier = nxt

    E = pd.DataFrame(edges)
    N = pd.DataFrame(nodes.values())
    reported = float(seeds.amount.sum())
    sinks = E[E.dst_kind != "ACCOUNT"]
    first_credit = seeds.txn_ts.min()
    first_cash = sinks.txn_ts.min() if len(sinks) else None
    accounts = N[N.kind == "ACCOUNT"]
    summary = dict(
        complaint_id=cid, fraud_category=complaint.fraud_category.iloc[0] if len(complaint) else None,
        reported_amount=reported, accounts_in_trail=len(accounts),
        layers=int(accounts.hop.max()) if len(accounts) else 0,
        banks_involved=int(len({a[:4] for a in accounts.account_id})),
        atm_cash_out=float(sinks[sinks.dst_kind == "ATM_CASH_OUT"].amount.sum()),
        crypto_wallet_out=float(sinks[sinks.dst_kind == "CRYPTO_WALLET"].amount.sum()),
        other_external_out=float(sinks[sinks.dst_kind == "EXTERNAL"].amount.sum()),
        minutes_to_first_cash_out=(None if first_cash is None else
                                   round((pd.Timestamp(first_cash) - pd.Timestamp(first_credit)).total_seconds() / 60, 1)),
    )
    summary["traced_out_share"] = round(min((summary["atm_cash_out"] + summary["crypto_wallet_out"]
                                             + summary["other_external_out"]) / reported, 1.0), 3) if reported else 0
    return dict(summary=summary, nodes=N, edges=E, complaint=complaint)
