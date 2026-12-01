"""Follow-the-money for the API, written against either backend.

Same time-respecting trace as mulehunter.money_trail (only debits AFTER the money arrived, within the hop window,
capped at ~the amount that arrived), returned as a business story: where the money went, layer by layer, how
fast it left the system, and how much is estimated to still sit in consortium accounts (recoverable by lien).
"""
from __future__ import annotations

import pandas as pd

EXIT_KINDS = {"ATM_CASH_OUT": "Cash withdrawn at ATM", "CRYPTO_WALLET": "Moved to crypto / wallets",
              "EXTERNAL": "Sent outside the consortium"}


def trace(db, complaint_id: str, max_hops: int = 5, hop_window_hours: int = 48, amount_cap: float = 1.10) -> dict:
    cid = complaint_id.replace("'", "")
    complaint = db.q(f"SELECT * FROM {db.fq('ncrp_complaints')} WHERE complaint_id = '{cid}'")
    seeds = db.q(f"""SELECT beneficiary_account_id AS account_id, beneficiary_bank_code AS bank_code, txn_ts,
                            CAST(amount AS double) AS amount, transfer_ref
                     FROM {db.fq('ncrp_complaint_txns')} WHERE complaint_id = '{cid}' ORDER BY txn_ts""")
    if complaint.empty or seeds.empty:
        raise KeyError(cid)
    bank_names = db.q(f"SELECT bank_code, bank_name FROM {db.fq('bank_master')}")
    bank_names = dict(zip(bank_names.bank_code, bank_names.bank_name))
    banks = set(bank_names)
    c = complaint.iloc[0]
    victim = c.victim_account_id
    t0 = seeds.txn_ts.min()

    edges = [dict(src=victim, dst=r.account_id, amount=float(r.amount), ts=r.txn_ts, channel="VICTIM_PAYMENT",
                  hop=1, kind="ACCOUNT") for r in seeds.itertuples()]
    nodes = {victim: dict(id=victim, kind="VICTIM", layer=0, bank_code=c.victim_bank_code, first_seen=t0)}
    frontier = {}
    for r in seeds.itertuples():
        f = frontier.setdefault(r.account_id, dict(arrival=r.txn_ts, amount=0.0, bank=r.bank_code))
        f["arrival"] = min(f["arrival"], r.txn_ts)
        f["amount"] += float(r.amount)
    window = pd.Timedelta(hours=hop_window_hours)
    late: dict[str, float] = {}

    for hop in range(1, max_hops + 1):
        if not frontier:
            break
        for acc, f in frontier.items():
            nodes.setdefault(acc, dict(id=acc, kind="ACCOUNT", layer=hop, bank_code=f.get("bank"),
                                       first_seen=f["arrival"]))
        ids = ", ".join(f"'{a}'" for a in frontier)
        lo = min(f["arrival"] for f in frontier.values())
        hi = max(f["arrival"] for f in frontier.values()) + window
        dr = db.q(f"""
            SELECT account_id, txn_ts, CAST(amount AS double) AS amount, counterparty_account_id,
                   counterparty_bank_code, channel, txn_type, location_city
            FROM {db.fq('transactions')}
            WHERE direction = 'DR' AND status = 'SUCCESS' AND account_id IN ({ids})
              AND txn_ts >= {db.ts(lo)} AND txn_ts < {db.ts(hi)}
              AND txn_date >= DATE '{pd.Timestamp(lo).date()}' AND txn_date <= DATE '{pd.Timestamp(hi).date()}'
            ORDER BY account_id, txn_ts""")
        nxt = {}
        for acc, f in frontier.items():
            rows = dr[(dr.account_id == acc) & (dr.txn_ts >= f["arrival"]) & (dr.txn_ts < f["arrival"] + window)]
            # follow-the-money with conservation: only the traced (victim) money moves on, never more than arrived
            budget = f["amount"]
            for r in rows.itertuples():
                if budget <= 0.5:
                    break
                take = min(float(r.amount), budget)
                budget -= take
                internal = r.counterparty_bank_code in banks
                kind = ("ACCOUNT" if internal else "ATM_CASH_OUT" if r.channel == "ATM" else
                        "CRYPTO_WALLET" if r.txn_type in ("VDA_PURCHASE", "WALLET_LOAD") else "EXTERNAL")
                dst = r.counterparty_account_id if internal else f"EXIT:{kind}"
                edges.append(dict(src=acc, dst=dst, amount=take, ts=r.txn_ts, channel=r.channel,
                                  hop=hop + 1, kind=kind, city=r.location_city))
                if internal and dst not in nodes:
                    g = nxt.setdefault(dst, dict(arrival=r.txn_ts, amount=0.0, bank=r.counterparty_bank_code))
                    g["arrival"] = min(g["arrival"], r.txn_ts)
                    g["amount"] += take
                elif internal:
                    late[dst] = late.get(dst, 0.0) + take        # arrived at an already-traced account
            nodes[acc]["held"] = budget
        frontier = nxt
    for acc, f in frontier.items():                              # last layer reached max_hops: not followed further
        nodes.setdefault(acc, dict(id=acc, kind="ACCOUNT", layer=max_hops + 1, bank_code=f.get("bank"),
                                   first_seen=f["arrival"], held=f["amount"]))

    E = pd.DataFrame(edges)
    E["minutes"] = ((pd.to_datetime(E.ts) - t0).dt.total_seconds() / 60).round(1)
    accounts = [n for n in nodes.values() if n["kind"] == "ACCOUNT"]
    acc_ids = [n["id"] for n in accounts]

    info = pd.DataFrame()
    if acc_ids:
        id_list = ", ".join(f"'{a}'" for a in acc_ids)
        info = db.q(f"""
            SELECT a.account_id, a.bank_code, a.account_status, c.full_name, c.occupation,
                   s.mule_probability, s.risk_band,
                   EXISTS (SELECT 1 FROM {db.fq('mule_labels')} l WHERE l.account_id = a.account_id AND l.label = 1)
                       AS known_mule
            FROM {db.fq('accounts')} a JOIN {db.fq('customers')} c ON c.customer_id = a.customer_id
            LEFT JOIN {db.fq('mule_scores')} s ON s.account_id = a.account_id
                 AND s.score_date = (SELECT max(score_date) FROM {db.fq('mule_scores')})
            WHERE a.account_id IN ({id_list})""").set_index("account_id")

    out_nodes = []
    for n in accounts:
        a = n["id"]
        inflow = float(E[E.dst == a].amount.sum())
        out = E[E.src == a]
        forwarded = float(out[out.kind == "ACCOUNT"].amount.sum())
        exited = float(out[out.kind != "ACCOUNT"].amount.sum())
        held = float(n.get("held", 0.0)) + late.get(a, 0.0)
        r = info.loc[a] if a in info.index else None
        out_nodes.append(dict(
            id=a, layer=n["layer"], bank_code=n["bank_code"], bank_name=bank_names.get(n["bank_code"]),
            holder=None if r is None else r.full_name, occupation=None if r is None else r.occupation,
            status=None if r is None else r.account_status,
            risk_band=None if r is None or pd.isna(r.risk_band) else r.risk_band,
            mule_probability=None if r is None or pd.isna(r.mule_probability) else float(r.mule_probability),
            known_mule=bool(r is not None and r.known_mule),
            received=round(inflow, 2), forwarded=round(forwarded, 2), exited=round(exited, 2),
            held=round(held, 2), first_seen=n["first_seen"],
            minutes_after_fraud=round((pd.Timestamp(n["first_seen"]) - t0).total_seconds() / 60, 1)))

    exits = []
    for kind, label in EXIT_KINDS.items():
        x = E[E.kind == kind]
        if len(x):
            exits.append(dict(id=f"EXIT:{kind}", kind=kind, label=label, amount=round(float(x.amount.sum()), 2),
                              count=int(len(x)), first_minutes=float(x.minutes.min()),
                              cities=sorted({c for c in x.get("city", pd.Series(dtype=str)).dropna()})[:6]))

    reported = float(seeds.amount.sum())
    exited_total = sum(e["amount"] for e in exits)
    held_total = sum(n["held"] for n in out_nodes)
    first_exit = min((e["first_minutes"] for e in exits), default=None)
    flows = (E.groupby(["src", "dst", "kind"], as_index=False)
             .agg(amount=("amount", "sum"), count=("amount", "size"), first_minutes=("minutes", "min"),
                  channel=("channel", "first")))
    events = E.sort_values("ts").head(400)
    return dict(
        complaint=dict(id=cid, category=c.fraud_category, reported_at=c.reported_ts, victim_state=c.victim_state,
                       victim_bank=bank_names.get(c.victim_bank_code, c.victim_bank_code),
                       channel=c.reporting_channel, status=c.complaint_status, amount_lost=float(c.amount_lost),
                       first_fraud_payment=t0,
                       minutes_to_report=round((pd.Timestamp(c.reported_ts) - t0).total_seconds() / 60, 1)),
        summary=dict(reported=reported, accounts=len(out_nodes), banks=len({n["bank_code"] for n in out_nodes}),
                     layers=max((n["layer"] for n in out_nodes), default=0), exited=round(exited_total, 2),
                     held=round(held_total, 2), minutes_to_first_exit=first_exit,
                     exited_share=round(min(exited_total / reported, 1.0), 3) if reported else 0,
                     held_share=round(min(held_total / reported, 1.0), 3) if reported else 0),
        victim=dict(id=victim, bank_code=c.victim_bank_code,
                    bank_name=bank_names.get(c.victim_bank_code, "Non-member bank")),
        accounts=out_nodes, exits=exits, flows=flows.to_dict("records"),
        events=events[["src", "dst", "amount", "ts", "channel", "kind", "minutes"]].to_dict("records"))


def network(db, seeds: list[str], hops: int = 2, start=None, end=None, max_nodes: int = 120) -> dict:
    """Money + shared-device neighbourhood of seed accounts (portable version of graph_features.expand_network)."""
    frontier, seen = set(seeds), set(seeds)
    money, dev = [], []
    for _ in range(hops):
        if not frontier or len(seen) >= max_nodes:
            break
        ids = ", ".join(f"'{a}'" for a in frontier)
        m = db.q(f"""
            SELECT account_id AS src, counterparty_account_id AS dst, count(*) AS n,
                   sum(CAST(amount AS double)) AS amount
            FROM {db.fq('transactions')}
            WHERE status = 'SUCCESS' AND direction = 'DR'
              AND counterparty_bank_code IN (SELECT bank_code FROM {db.fq('bank_master')})
              AND txn_date >= DATE '{start}' AND txn_date < DATE '{end}'
              AND (account_id IN ({ids}) OR counterparty_account_id IN ({ids}))
            GROUP BY account_id, counterparty_account_id""")
        d = db.q(f"""
            WITH s AS (SELECT DISTINCT account_id, device_id FROM {db.fq('device_sessions')}
                       WHERE event_ts >= {db.ts(pd.Timestamp(start))} AND event_ts < {db.ts(pd.Timestamp(end))})
            SELECT DISTINCT s2.account_id, s2.device_id
            FROM s s1 JOIN s s2 ON s1.device_id = s2.device_id
            WHERE s1.account_id IN ({ids})""")
        money.append(m)
        dev.append(d)
        m = m.sort_values("amount", ascending=False)
        new = [a for a in list(dict.fromkeys(list(m.src) + list(m.dst) + list(d.account_id))) if a not in seen]
        new = new[: max(0, max_nodes - len(seen))]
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
