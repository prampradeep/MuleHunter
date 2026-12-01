"""Typology-aware synthetic data generator for the MuleHunter demo.

Simulates a 5-bank consortium (the DPIP / MuleHunter.AI "many banks, one view"
idea) with genuine customer personas, hard negatives (merchants with fan-in,
students funded by parents, shared family phones, legitimately reactivated
accounts), and organised mule rings that launder victim money:

    victim --(UPI/IMPS)--> L1 collector --> L2 layering (cross-bank, minutes)
           --> L3 cash-out --> ATM withdrawals in hotspot districts / crypto / wallets

Outputs pandas DataFrames (one per table) so the same code feeds a CDE Spark job,
a Trino loader, or local Parquet files.

    python -m mulehunter.datagen.generator --scale small --out data/
"""
from __future__ import annotations

import argparse
import hashlib
import string
from pathlib import Path

import numpy as np
import pandas as pd

from . import reference as R

SCALE_PROFILES = {
    "small": dict(n_customers=3_000, n_rings=24, data_days=75),
    "medium": dict(n_customers=25_000, n_rings=160, data_days=90),
    "large": dict(n_customers=250_000, n_rings=1_200, data_days=120),
}

NS_MIN = 60 * 10**9
NS_HOUR = 60 * NS_MIN
NS_DAY = 24 * NS_HOUR

EXT_POOLS = {"EXT_MERCHANT": 400, "EXT_BILLER": 30, "EXT_PLATFORM": 6, "EXT_GOVT": 5,
             "EXT_CLIENT": 300, "EXT_SUPPLIER": 200, "EXT_INVEST": 12, "EXT_PERSON": 3000}
DIGITAL_CHANNELS = ("UPI", "IMPS", "NEFT", "RTGS")


def _hash(prefix: str, *parts) -> str:
    return prefix + hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12].upper()


class MuleDataGenerator:
    def __init__(self, scale: str = "small", end_date: str = "2026-10-25", seed: int = 42, **overrides):
        prof = dict(SCALE_PROFILES[scale])
        prof.update({k: v for k, v in overrides.items() if v is not None})
        self.n = int(prof["n_customers"])
        self.n_rings = int(prof["n_rings"])
        self.days = int(prof["data_days"])
        self.rng = np.random.default_rng(seed)
        self.end = pd.Timestamp(end_date)                       # exclusive, IST midnight
        self.start = self.end - pd.Timedelta(days=self.days)
        self.start_ns = self.start.value
        self.end_ns = self.end.value
        self._transfers: list[dict] = []
        self._ref_counter = 0

    # ------------------------------------------------------------------ helpers
    def _ts(self, n, hour_weights=R.NORMAL_HOUR_WEIGHTS, day_low=0, day_high=None):
        day_high = self.days if day_high is None else day_high
        w = np.asarray(hour_weights, float)
        day = self.rng.integers(day_low, day_high, n)
        hour = self.rng.choice(24, n, p=w / w.sum())
        sec = self.rng.integers(0, 3600, n)
        return self.start_ns + day * NS_DAY + hour * NS_HOUR + sec * 10**9

    def _choice(self, options: dict, n):
        keys = list(options)
        p = np.asarray([options[k] for k in keys], float)
        return np.asarray(keys, dtype=object)[self.rng.choice(len(keys), n, p=p / p.sum())]

    @staticmethod
    def _channel(txn_type: np.ndarray, amount: np.ndarray, rnd: np.ndarray) -> np.ndarray:
        ch = np.where(amount <= 100_000, "UPI", "IMPS").astype(object)
        ch = np.where((txn_type == "P2P") & (rnd < 0.15), "IMPS", ch)
        neft_types = np.isin(txn_type, ["SALARY", "PENSION", "GOVT_DBT", "SUPPLIER_PAY", "CLIENT_RECEIPT",
                                        "CROP_SALE", "TAX_PAY"])
        ch = np.where(neft_types, np.where(amount >= 200_000, "RTGS", "NEFT"), ch)
        ch = np.where(txn_type == "ATM_WDL", "ATM", ch)
        ch = np.where(txn_type == "CASH_DEPOSIT", "BRANCH_CASH", ch)
        return ch

    # ------------------------------------------------------------------ master data
    def _banks(self):
        rows = []
        for code, name, btype, prefix, handle, state, num, share in R.BANKS:
            rows.append(dict(bank_code=code, bank_name=name, bank_type=btype, ifsc_prefix=prefix,
                             upi_handle=handle, hq_state=state, consortium_member=True,
                             joined_consortium_date=pd.Timestamp("2025-04-01").date()))
        self.bank_master = pd.DataFrame(rows)
        br = []
        for b_i, (code, name, *_rest) in enumerate(R.BANKS):
            prefix = R.BANKS[b_i][3]
            for c_i, (city, state, lat, lon, pin, *_x) in enumerate(R.CITIES):
                br.append(dict(ifsc=f"{prefix}0{100000 + c_i * 37 + b_i * 3:06d}", bank_code=code,
                               branch_name=f"{city} Main Branch", city=city, state=state,
                               pincode=f"{pin}{(c_i * 7 + b_i) % 100:03d}", latitude=lat, longitude=lon))
        self.branches = pd.DataFrame(br)
        self.ifsc_lookup = {(r.bank_code, r.city): r.ifsc for r in self.branches.itertuples()}

    def _customers_accounts(self):
        n, rng = self.n, self.rng
        personas = list(R.PERSONAS)
        pw = np.array([R.PERSONAS[p]["weight"] for p in personas])
        self.persona = np.asarray(personas, dtype=object)[rng.choice(len(personas), n, p=pw / pw.sum())]
        bw = np.array([b[7] for b in R.BANKS])
        self.bank_idx = rng.choice(len(R.BANKS), n, p=bw / bw.sum())
        cw = np.array([c[5] for c in R.CITIES])
        self.city_idx = rng.choice(len(R.CITIES), n, p=cw / cw.sum())
        gender = np.where(rng.random(n) < 0.52, "M", "F").astype(object)
        first = np.where(gender == "M", rng.choice(R.FIRST_NAMES_M, n), rng.choice(R.FIRST_NAMES_F, n))
        last = rng.choice(R.SURNAMES, n)
        age = np.zeros(n, int)
        income = np.zeros(n)
        occupation = np.empty(n, dtype=object)
        kyc = np.empty(n, dtype=object)
        onboarding = np.empty(n, dtype=object)
        acct_type = np.empty(n, dtype=object)
        for p in personas:
            m = self.persona == p
            k = int(m.sum())
            spec = R.PERSONAS[p]
            age[m] = rng.integers(spec["age"][0], spec["age"][1] + 1, k)
            income[m] = np.exp(np.log(spec["income"][0]) + spec["income"][1] * rng.standard_normal(k))
            occupation[m] = rng.choice(spec["occupations"], k)
            kyc[m] = self._choice(spec["kyc"], k)
            onboarding[m] = self._choice(spec["onboarding"], k)
            acct_type[m] = self._choice(spec["account_type"], k)
        self.income = np.round(income, -3)
        self.persona_median_income = np.array([R.PERSONAS[p]["income"][0] for p in self.persona])
        # tenure: most customers are years old; ~5% opened inside the data window
        tenure_days = rng.integers(120, 15 * 365, n)
        new_mask = rng.random(n) < 0.05
        tenure_days[new_mask] = rng.integers(1, self.days, new_mask.sum())
        open_ts = self.end_ns - tenure_days * NS_DAY
        self.open_ns = open_ts
        letters = np.array(list(string.ascii_uppercase))
        pan = ["".join(rng.choice(letters, 3)) + "P" + last[i][0].upper() + f"{rng.integers(1000, 9999)}"
               + rng.choice(letters) for i in range(n)]
        mobile = [f"{rng.integers(6, 10)}{rng.integers(0, 10**9):09d}" for _ in range(n)]
        self.cust = dict(first=first, last=last, gender=gender, age=age, occupation=occupation, kyc=kyc,
                         onboarding=onboarding, acct_type=acct_type, pan=np.asarray(pan, dtype=object),
                         mobile=np.asarray(mobile, dtype=object),
                         aadhaar_last4=rng.integers(1000, 9999, n).astype(str).astype(object))
        # ~8% "same person, different bank": copy identity from another customer at a different bank
        twins = rng.choice(n, int(0.08 * n), replace=False)
        sources = rng.choice(n, len(twins))
        for t, s in zip(twins, sources):
            if self.bank_idx[t] == self.bank_idx[s] or t == s:
                continue
            for key in ("first", "last", "gender", "age", "pan", "mobile", "aadhaar_last4", "occupation"):
                self.cust[key][t] = self.cust[key][s]
            self.persona[t], self.city_idx[t], self.income[t] = self.persona[s], self.city_idx[s], self.income[s]
            self.persona_median_income[t] = self.persona_median_income[s]
        self.last_activity_ns = self.start_ns - rng.integers(1, 10, n) * NS_DAY
        self.active_from = np.maximum(self.open_ns, self.start_ns)
        # genuinely dormant accounts (never active in window) and legitimate reactivations (hard negatives)
        r = rng.random(n)
        dormant = (r < 0.05) & (self.persona != "MERCHANT") & ~new_mask
        reactivated = (r >= 0.05) & (r < 0.07) & ~new_mask
        self.last_activity_ns[dormant] = self.start_ns - rng.integers(400, 1500, dormant.sum()) * NS_DAY
        self.active_from[dormant] = self.end_ns + NS_DAY
        self.last_activity_ns[reactivated] = self.start_ns - rng.integers(200, 900, reactivated.sum()) * NS_DAY
        self.active_from[reactivated] = self.start_ns + rng.integers(10, self.days - 10, reactivated.sum()) * NS_DAY
        self.always_active = (self.active_from <= self.start_ns)
        # mule state (filled by _mule_rings)
        self.is_mule = np.zeros(n, bool)
        self.ring_of = np.full(n, -1)
        self.layer = np.zeros(n, int)
        self.activation_ns = np.full(n, np.iinfo(np.int64).max)
        self.typology_flags = [[] for _ in range(n)]

    def _relationships(self):
        n, rng = self.n, self.rng
        self.friends = rng.integers(0, n, (n, 5))
        salaried = np.flatnonzero(self.persona == "SALARIED")
        self.earner = rng.choice(salaried, n)
        self.merchants = np.flatnonzero(self.persona == "MERCHANT")
        zipf = 1.0 / np.arange(1, len(self.merchants) + 1) ** 0.8
        self.merchant_p = zipf / zipf.sum()
        self.employer = rng.integers(0, 150, n)
        self.auto_debit = rng.random(n) < 0.55
        self.remitter = rng.random(n) < 0.18

    # ------------------------------------------------------------------ mule rings
    def _mule_rings(self):
        rng, n = self.rng, self.n
        used = np.zeros(n, bool)
        cats = list(R.FRAUD_CATEGORIES)
        cw = np.array([R.FRAUD_CATEGORIES[c]["weight"] for c in cats])
        hotspots = [i for i, c in enumerate(R.CITIES) if c[6]]
        pools = {
            1: np.isin(self.persona, ["STUDENT", "GIG_WORKER", "HOMEMAKER", "SALARIED"]),
            2: np.isin(self.persona, ["SALARIED", "SELF_EMPLOYED", "MERCHANT", "PENSIONER", "FARMER", "HOMEMAKER"]),
            3: np.isin(self.persona, ["FARMER", "GIG_WORKER", "STUDENT", "HOMEMAKER"]),
        }
        self.rings = []
        for r in range(self.n_rings):
            sizes = {1: int(rng.integers(1, 4)), 2: int(rng.integers(2, 5)), 3: int(rng.integers(1, 4))}
            members = {}
            for layer, k in sizes.items():
                cand = np.flatnonzero(pools[layer] & ~used & self.always_active)
                pick = rng.choice(cand, k, replace=False)
                used[pick] = True
                members[layer] = pick
            act = self.start_ns + int(rng.integers(25, self.days - 8)) * NS_DAY + int(rng.integers(0, 24)) * NS_HOUR
            dur = int(rng.integers(6, 21)) * NS_DAY
            # "low and slow" rings: hours-long dwell, bigger commission, few victims -> network is the giveaway
            stealth = bool(rng.random() < 0.35)
            ring = dict(ring_id=f"RING{r + 1:04d}", idx=r, members=members, stealth=stealth,
                        activation_ns=act, campaign_end_ns=min(act + dur, self.end_ns - NS_HOUR),
                        fraud_category=cats[rng.choice(len(cats), p=cw / cw.sum())],
                        hotspot=int(rng.choice(hotspots)), shares_devices=rng.random() < (0.85 if stealth else 0.65),
                        structuring=(not stealth) and rng.random() < 0.3,
                        handler_mobile=f"{rng.integers(6, 10)}{rng.integers(0, 10**9):09d}")
            self.rings.append(ring)
            all_m = np.concatenate(list(members.values()))
            self.is_mule[all_m] = True
            self.ring_of[all_m] = r
            self.activation_ns[all_m] = act
            for layer, idxs in members.items():
                self.layer[idxs] = layer
                for i in idxs:
                    flags = self.typology_flags[i]
                    flags.append({1: "FAN_IN_COLLECTOR", 2: "RAPID_PASS_THROUGH", 3: "CASH_OUT"}[layer])
                    if layer == 1 and rng.random() < 0.6:          # freshly opened job-scam account
                        flags.append("NEW_ACCOUNT_JOB_SCAM")
                        self.open_ns[i] = act - int(rng.integers(3, 40)) * NS_DAY
                        self.active_from[i] = max(self.open_ns[i], self.start_ns)
                        self.cust["kyc"][i] = rng.choice(["MIN_KYC", "EKYC_OTP", "VCIP"], p=[0.5, 0.35, 0.15])
                        self.cust["onboarding"][i] = "DIGITAL"
                        self.cust["acct_type"][i] = rng.choice(["SAVINGS", "BSBDA"])
                    if layer == 2 and rng.random() < 0.35:          # dormant account bought / rented
                        flags.append("DORMANT_REACTIVATED")
                        self.last_activity_ns[i] = self.start_ns - int(rng.integers(200, 900)) * NS_DAY
                        self.open_ns[i] = min(self.open_ns[i], self.start_ns - 3 * 365 * NS_DAY)
                        self.active_from[i] = act - int(rng.integers(1, 4)) * NS_DAY
                    if layer == 3:
                        if rng.random() < 0.6:
                            self.city_idx[i] = ring["hotspot"]
                        self.cust["onboarding"][i] = rng.choice(["BC_AGENT", "BRANCH"])
                    if ring["shares_devices"]:
                        flags.append("SHARED_DEVICE_RING")
                    if ring["structuring"]:
                        flags.append("STRUCTURING")
                    if rng.random() < 0.35:                         # handler's SIM used for registration
                        self.cust["mobile"][i] = ring["handler_mobile"]
            # same person opens accounts at several banks for the ring
            if rng.random() < 0.2 and len(all_m) >= 2:
                a, b = rng.choice(all_m, 2, replace=False)
                if self.bank_idx[a] != self.bank_idx[b]:
                    for key in ("first", "last", "gender", "age", "pan", "mobile", "aadhaar_last4"):
                        self.cust[key][b] = self.cust[key][a]

    # ------------------------------------------------------------------ transfers
    def _add(self, src, dst, ext, amount, ts, txn_type, channel, loc=-1, flow=-1, hop=-1):
        self._transfers.append(dict(src=src, dst=dst, ext=ext, amount=round(float(amount), 2), ts=int(ts),
                                    txn_type=txn_type, channel=channel, loc=loc, flow=flow, hop=hop))

    def _normal_transfers(self):
        rng = self.rng
        frames = []
        months = self.days / 30.0
        income_factor = np.clip(self.income / self.persona_median_income, 0.3, 4.0)
        for persona, ttype, per_month, direction, cp_kind, med, sigma, scale, rounding in R.EVENT_SPECS:
            idx = np.flatnonzero(self.persona == persona)
            counts = rng.poisson(per_month * months, len(idx))
            acc = np.repeat(idx, counts)
            k = len(acc)
            if k == 0:
                continue
            amt = med * np.exp(sigma * rng.standard_normal(k))
            if scale:
                amt *= income_factor[acc]
            if rounding:
                rmask = rng.random(k) < (0.6 if ttype == "P2P" else 1.0)
                amt = np.where(rmask, np.maximum(np.round(amt / rounding) * rounding, rounding), amt)
            amt = np.round(np.maximum(amt, 1.0), 2)
            cp = np.full(k, -1)
            ext = np.full(k, None, dtype=object)
            loc = np.full(k, -1)
            if cp_kind == "INT_MERCHANT":
                cp = self.merchants[rng.choice(len(self.merchants), k, p=self.merchant_p)]
            elif cp_kind == "FRIEND":
                cp = self.friends[acc, rng.integers(0, 5, k)]
            elif cp_kind in ("PARENT", "HOUSEHOLD"):
                cp = self.earner[acc]
            elif cp_kind == "ATM":
                travel = rng.random(k) < 0.1
                loc = np.where(travel, rng.integers(0, len(R.CITIES), k), self.city_idx[acc])
                ext = np.array([f"ATM:{R.CITIES[c][0][:3].upper()}:{t % 40:03d}" for c, t in
                                zip(loc, rng.integers(0, 10**6, k))], dtype=object)
            elif cp_kind == "CASH":
                loc = self.city_idx[acc]
                ext[:] = "CASH:BRANCH_COUNTER"
            else:
                pool = EXT_POOLS[cp_kind]
                ext = np.array([f"EXT:{cp_kind[4:]}:{v:05d}" for v in rng.integers(0, pool, k)], dtype=object)
            ts = self._ts(k)
            if direction == "OUT":
                src, dst = acc, cp
            else:
                src, dst = cp, acc
            tt = np.full(k, ttype, dtype=object)
            frames.append(pd.DataFrame(dict(src=src, dst=dst, ext=ext, amount=amt, ts=ts, txn_type=tt,
                                            channel=self._channel(tt, amt, rng.random(k)), loc=loc,
                                            flow=-1, hop=-1)))
        # monthly salary / pension credits
        month_starts = pd.date_range(self.start.replace(day=1), self.end, freq="MS")
        for persona, ttype, ext_kind in (("SALARIED", "SALARY", "EMPLOYER"), ("PENSIONER", "PENSION", "GOVT")):
            idx = np.flatnonzero(self.persona == persona)
            for ms in month_starts:
                ts = (ms.value + rng.integers(0, 3, len(idx)) * NS_DAY + rng.integers(9, 13, len(idx)) * NS_HOUR
                      + rng.integers(0, 3600, len(idx)) * 10**9)
                keep = (ts >= self.start_ns) & (ts < self.end_ns)
                if not keep.any():
                    continue
                ii = idx[keep]
                amt = np.round(self.income[ii] / 12 * rng.normal(1, 0.02, len(ii)), 0)
                ext = np.array([f"EXT:{ext_kind}:{e:05d}" for e in self.employer[ii]], dtype=object)
                tt = np.full(len(ii), ttype, dtype=object)
                frames.append(pd.DataFrame(dict(src=-1, dst=ii, ext=ext, amount=amt, ts=ts[keep], txn_type=tt,
                                                channel=self._channel(tt, amt, rng.random(len(ii))),
                                                loc=-1, flow=-1, hop=-1)))
                if ttype != "SALARY":
                    continue
                # hard negatives: payday EMI auto-debits and migrant workers sending salary home within hours
                sal_ts = ts[keep]
                ad = self.auto_debit[ii]
                if ad.any():
                    k = int(ad.sum())
                    frames.append(pd.DataFrame(dict(
                        src=ii[ad], dst=-1,
                        ext=np.array([f"EXT:LENDER:{v:05d}" for v in rng.integers(0, 40, k)], dtype=object),
                        amount=np.round(amt[ad] * rng.uniform(0.25, 0.45, k), 0),
                        ts=sal_ts[ad] + (rng.uniform(5, 90, k) * NS_MIN).astype("int64"),
                        txn_type="LOAN_EMI", channel="NACH", loc=-1, flow=-1, hop=-1)))
                rm = self.remitter[ii]
                if rm.any():
                    k = int(rm.sum())
                    r_amt = np.round(amt[rm] * rng.uniform(0.5, 0.8, k), -2)
                    frames.append(pd.DataFrame(dict(
                        src=ii[rm], dst=self.friends[ii[rm], 0], ext=None, amount=r_amt,
                        ts=sal_ts[rm] + (rng.uniform(1, 8, k) * NS_HOUR).astype("int64"),
                        txn_type="P2P", channel=np.where(r_amt <= 100_000, "UPI", "IMPS"), loc=-1, flow=-1, hop=-1)))
        # hard negatives: chit-fund / kitty collectors (fan-in from many members, then one lump payout)
        pool = np.flatnonzero(np.isin(self.persona, ["SELF_EMPLOYED", "HOMEMAKER", "MERCHANT"]))
        for c in rng.choice(pool, max(3, int(0.015 * self.n)), replace=False):
            members = rng.choice(self.n, int(rng.integers(12, 26)), replace=False)
            contrib = float(rng.choice([2000, 3000, 5000, 10000]))
            for ms in month_starts:
                m = len(members)
                ts = (ms.value + (4 + rng.integers(0, 6, m)) * NS_DAY + rng.integers(9, 21, m) * NS_HOUR
                      + rng.integers(0, 3600, m) * 10**9)
                frames.append(pd.DataFrame(dict(src=members, dst=c, ext=None, amount=contrib, ts=ts,
                                                txn_type="P2P", channel="UPI", loc=-1, flow=-1, hop=-1)))
                payout = ms.value + 14 * NS_DAY + int(rng.integers(17, 21)) * NS_HOUR
                frames.append(pd.DataFrame(dict(src=[c], dst=[int(rng.choice(members))], ext=None,
                                                amount=round(contrib * m * 0.95, 0), ts=[payout],
                                                txn_type="P2P", channel="IMPS", loc=-1, flow=-1, hop=-1)))
        T = pd.concat(frames, ignore_index=True)
        T = T[(T.ts >= self.start_ns) & (T.ts < self.end_ns)]
        # drop activity before an account was open / while it was dormant
        src_ok = (T.src.values < 0) | (T.ts.values >= self.active_from[np.maximum(T.src.values, 0)])
        dst_ok = (T.dst.values < 0) | (T.ts.values >= self.active_from[np.maximum(T.dst.values, 0)])
        self.normal_T = T[src_ok & dst_ok].reset_index(drop=True)

    def _fraud_transfers(self):
        rng = self.rng
        victim_pool = np.flatnonzero(np.isin(self.persona, ["SALARIED", "PENSIONER", "SELF_EMPLOYED", "MERCHANT"])
                                     & ~self.is_mule & self.always_active)
        self.complaints, self.complaint_txns, self.gt_flows = [], [], []
        flow_id = 0
        complaint_seq = 0
        for ring in self.rings:
            L1, L2, L3 = (list(ring["members"][k]) for k in (1, 2, 3))
            cat = R.FRAUD_CATEGORIES[ring["fraud_category"]]
            act, cend = ring["activation_ns"], ring["campaign_end_ns"]
            # "penny drop" verification credits before the ring goes live
            for m in L1 + L2:
                for _ in range(int(rng.integers(1, 3))):
                    t = act - int(rng.uniform(0.5, 3) * NS_DAY)
                    self._add(-1, m, f"EXT:HANDLER:{ring['idx']:04d}", rng.integers(1, 11), t,
                              "ACCT_VERIFICATION", "IMPS")
            for v in range(int(rng.integers(5, 15) if ring["stealth"] else rng.integers(10, 36))):
                internal = rng.random() < 0.35
                victim = int(rng.choice(victim_pool)) if internal else -1
                victim_ext = None if internal else f"EXT:VICTIM:{ring['idx']:04d}{v:03d}"
                k_pay = int(rng.integers(cat["payments"][0], cat["payments"][1] + 1))
                t = act + int(rng.uniform(0, max(cend - act - 6 * NS_HOUR, NS_HOUR)))
                pay_rows, total = [], 0.0
                for _ in range(k_pay):
                    if t >= cend:
                        break
                    amt = float(np.round(cat["median"] * np.exp(cat["sigma"] * rng.standard_normal()), -2))
                    amt = max(amt, 500.0)
                    l1 = int(rng.choice(L1))
                    ch = "UPI" if amt <= 100_000 else ("IMPS" if amt <= 500_000 else "RTGS")
                    ref = self._ref_counter + len(self._transfers)
                    self._add(victim, l1, victim_ext, amt, t, "P2P", ch, flow=flow_id, hop=0)
                    pay_rows.append((len(self._transfers) - 1, amt, t, l1))
                    total += amt
                    self.gt_flows.append(dict(flow_id=flow_id, transfer_idx=len(self._transfers) - 1, hop=0))
                    self._cascade(ring, l1, amt, t, depth=1, flow=flow_id)
                    t += int(rng.uniform(2 * NS_HOUR, 3 * NS_DAY))
                if not pay_rows:
                    continue
                # victim reports on NCRP / 1930 (not all do, and not immediately)
                reported = pay_rows[-1][2] + int(np.exp(np.log(10) + 1.2 * rng.standard_normal()) * NS_HOUR)
                if rng.random() < 0.6 and reported < self.end_ns:
                    complaint_seq += 1
                    cid = f"3{1000000000000 + complaint_seq * 7919 + int(rng.integers(0, 7919)):013d}"
                    self.complaints.append(dict(
                        complaint_id=cid, reported_ns=reported, fraud_category=ring["fraud_category"],
                        victim_idx=victim, victim_ext=victim_ext,
                        victim_state=R.CITIES[self.city_idx[victim]][1] if internal else
                        R.CITIES[int(rng.integers(0, len(R.CITIES)))][1],
                        amount_lost=round(total, 2), n_txns=len(pay_rows), ring=ring["idx"],
                        first_layer=pay_rows[0][3]))
                    for tidx, amt, ts, l1 in pay_rows:
                        self.complaint_txns.append(dict(complaint_id=cid, transfer_idx=tidx, amount=amt,
                                                        ts=ts, l1=l1))
                flow_id += 1

    def _cascade(self, ring, acc, amount, t, depth, flow):
        rng = self.rng
        L2, L3 = list(ring["members"][2]), list(ring["members"][3])
        layer = self.layer[acc]
        if layer == 3 or depth >= 5:
            self._cash_out(ring, acc, amount, t, flow, depth)
            return
        stealth = ring["stealth"]
        out = amount * (1 - (rng.uniform(0.05, 0.12) if stealth else rng.uniform(0.01, 0.04)))  # commission
        if out < 500:
            return
        if layer == 1:
            targets = L2 or L3
        else:
            others = [x for x in L2 if x != acc]
            targets = others if (others and rng.random() < 0.3) else (L3 or others)
        n_split = 1 if out < 40_000 else int(rng.integers(1, 4))
        parts = out * rng.dirichlet(np.ones(n_split))
        t2 = t + int((rng.exponential(180 if stealth else 10) + rng.uniform(1, 4)) * NS_MIN)
        for part in parts:
            dst = int(rng.choice(targets))
            if ring["structuring"] and part > 49_999:
                chunks, rem = [], part
                while rem > 49_999:
                    c = float(rng.uniform(45_000, 49_999))
                    chunks.append(c)
                    rem -= c
                chunks.append(rem)
            else:
                chunks = [part]
            t_hop = t2
            for c in chunks:
                ch = "UPI" if (c <= 100_000 and rng.random() < 0.5) else "IMPS"
                self._add(acc, dst, None, c, t_hop, "P2P", ch, flow=flow, hop=depth)
                self.gt_flows.append(dict(flow_id=flow, transfer_idx=len(self._transfers) - 1, hop=depth))
                t_hop += int(rng.uniform(1, 4) * NS_MIN)
            self._cascade(ring, dst, part, t_hop, depth + 1, flow)
            t2 = t_hop + int(rng.uniform(1, 5) * NS_MIN)

    def _cash_out(self, ring, acc, amount, t, flow, depth):
        rng = self.rng
        amount *= 1 - rng.uniform(0.01, 0.03)
        atm_total = min(amount * rng.uniform(0.3, 0.9), rng.uniform(40_000, 100_000))
        city = ring["hotspot"] if rng.random() < 0.6 else int(self.city_idx[acc])
        t = t + int((rng.exponential(240 if ring["stealth"] else 25) + 5) * NS_MIN)
        remaining = atm_total
        while remaining >= 500:
            w = min(10_000.0, np.floor(remaining / 500) * 500)
            self._add(acc, -1, f"ATM:{R.CITIES[city][0][:3].upper()}:{int(rng.integers(0, 40)):03d}", w, t,
                      "ATM_WDL", "ATM", loc=city, flow=flow, hop=depth)
            self.gt_flows.append(dict(flow_id=flow, transfer_idx=len(self._transfers) - 1, hop=depth))
            remaining -= w
            t += int(rng.uniform(2, 8) * NS_MIN)
        rest = amount - atm_total
        if rest > 1_000:
            kind = rng.choice(["VDA_EXCHANGE", "WALLET", "GOLD_DEALER"], p=[0.5, 0.3, 0.2])
            ttype = {"VDA_EXCHANGE": "VDA_PURCHASE", "WALLET": "WALLET_LOAD", "GOLD_DEALER": "P2M"}[kind]
            self._add(acc, -1, f"EXT:{kind}:{int(rng.integers(0, 15)):05d}", rest, t, ttype,
                      "IMPS" if rest > 100_000 else "UPI", flow=flow, hop=depth)
            self.gt_flows.append(dict(flow_id=flow, transfer_idx=len(self._transfers) - 1, hop=depth))

    # ------------------------------------------------------------------ ledger
    def _build_ledger(self):
        rng = self.rng
        F = pd.DataFrame(self._transfers)
        F["fraud_row"] = np.arange(len(F))
        N = self.normal_T.copy()
        N["fraud_row"] = -1
        T = pd.concat([N, F], ignore_index=True)
        T["src"] = T.src.astype(int)
        T["dst"] = T.dst.astype(int)
        T = T.sort_values("ts", kind="stable").reset_index(drop=True)
        T["transfer_ref"] = [f"{6_000_000_000_00 + i * 13 + int(x):012d}" for i, x in
                             enumerate(rng.integers(0, 13, len(T)))]
        T["failed"] = (T.fraud_row < 0) & (T.src >= 0) & (rng.random(len(T)) < 0.008)
        self.T = T
        self.fraud_row_to_ref = dict(zip(T.fraud_row[T.fraud_row >= 0], T.transfer_ref[T.fraud_row >= 0]))

        acct_id = self.account_id
        bank_codes = np.array([b[0] for b in R.BANKS], dtype=object)

        def cp_fields(other, ext):
            other_id = np.where(other >= 0, acct_id[np.maximum(other, 0)], ext)
            other_bank = np.where(other >= 0, bank_codes[self.bank_idx[np.maximum(other, 0)]],
                                  np.where(pd.Series(ext, dtype=object).str.startswith("ATM", na=False).values.astype(bool), "ATM",
                                           np.where(pd.Series(ext, dtype=object).str.startswith("CASH", na=False).values.astype(bool),
                                                    "CASH", "EXTERNAL")))
            return other_id, other_bank

        legs = []
        for direction, me_col, other_col in (("DR", "src", "dst"), ("CR", "dst", "src")):
            S = T[T[me_col] >= 0]
            if direction == "CR":
                S = S[~S.failed]
            me = S[me_col].values
            oid, obank = cp_fields(S[other_col].values, S.ext.values)
            legs.append(pd.DataFrame(dict(
                transfer_ref=S.transfer_ref.values, ts=S.ts.values, acc=me, direction=direction,
                amount=S.amount.values, channel=S.channel.values, txn_type=S.txn_type.values,
                counterparty_account_id=oid, counterparty_bank_code=obank, loc=S["loc"].values,
                status=np.where(S.failed.values, "FAILED", "SUCCESS"), fraud_row=S.fraud_row.values)))
        L = pd.concat(legs, ignore_index=True).sort_values(["ts", "direction"], kind="stable").reset_index(drop=True)
        # running balance (opening balance chosen so genuine accounts never go negative)
        signed = np.where(L.status == "FAILED", 0.0, np.where(L.direction == "CR", L.amount, -L.amount))
        L["signed"] = signed
        L = L.sort_values(["acc", "ts"], kind="stable")
        cum = L.groupby("acc").signed.cumsum()
        need = (-cum).groupby(L.acc).transform("max").clip(lower=0)
        buffer = np.where(self.is_mule[L.acc.values], rng.uniform(200, 3000, len(L)),
                          self.income[L.acc.values] * 0.08)
        first_buffer = pd.Series(buffer, index=L.index).groupby(L.acc).transform("first")
        L["balance_after"] = np.round(need + first_buffer + cum, 2)
        self.opening_balance = (need + first_buffer).groupby(L.acc).first()
        L = L.sort_values(["ts", "acc"], kind="stable").reset_index(drop=True)
        self.L = L

    # ------------------------------------------------------------------ devices / sessions
    def _devices_sessions(self):
        rng, n = self.rng, self.n
        primary = np.array([_hash("DEV", "p", i) for i in range(n)], dtype=object)
        share = rng.random(n) < 0.02                                   # shared family phone
        primary[share] = primary[self.earner[share]]
        switch = rng.random(n) < 0.03                                  # bought a new phone
        secondary = np.array([_hash("DEV", "s", i) for i in range(n)], dtype=object)
        switch_ns = self.start_ns + rng.integers(5, self.days - 5, n) * NS_DAY
        # IP pools per city: carrier-grade NAT mobile IPs are shared by many genuine users
        self.ip_info = {}
        city_pools = []
        for c_i in range(len(R.CITIES)):
            pool = []
            for j in range(60):
                ip = f"{100 + c_i}.{(j * 7) % 256}.{(c_i * 11 + j) % 256}.{(j * 29) % 254 + 1}"
                self.ip_info[ip] = ("MOBILE" if j < 40 else "BROADBAND", R.CITIES[c_i][0])
                pool.append(ip)
            city_pools.append(np.asarray(pool, dtype=object))
        home_ips = np.stack([city_pools[c][rng.integers(0, 60, 2)] for c in self.city_idx])
        handler_dev, handler_ip = [], []
        self.handler_devices = set()
        for ring in self.rings:
            devs = [_hash("DEV", "h", ring["idx"], k) for k in range(int(rng.integers(1, 3)))]
            self.handler_devices.update(devs)
            ips = []
            for k in range(3):
                kind = rng.choice(["HOSTING", "VPN", "MOBILE"], p=[0.35, 0.25, 0.4])
                ip = f"{45 + ring['idx'] % 50}.{90 + k}.{ring['idx'] % 256}.{10 + k * 3}"
                self.ip_info[ip] = (kind, R.CITIES[ring["hotspot"]][0] if kind == "MOBILE" else "UNKNOWN")
                ips.append(ip)
            handler_dev.append(devs)
            handler_ip.append(ips)

        L = self.L
        digital = (L.direction.values == "DR") & np.isin(L.channel.values, DIGITAL_CHANNELS)
        acc = L.acc.values
        dev = np.full(len(L), None, dtype=object)
        ip = np.full(len(L), None, dtype=object)
        d_acc = acc[digital]
        d_ts = L.ts.values[digital]
        d_dev = primary[d_acc].copy()
        sw = switch[d_acc] & (d_ts >= switch_ns[d_acc])
        d_dev[sw] = secondary[d_acc][sw]
        d_ip = home_ips[d_acc, rng.integers(0, 2, len(d_acc))]
        travel = rng.random(len(d_acc)) < 0.05
        d_ip[travel] = [city_pools[c][rng.integers(0, 60)] for c in rng.integers(0, len(R.CITIES), travel.sum())]
        # hard negative: Business Correspondent (BC/CSP) agents transact for many rural customers on one device
        bc_user = (np.isin(self.persona, ["FARMER", "PENSIONER"]) & ~self.is_mule
                   & (rng.random(n) < np.where(self.persona == "FARMER", 0.25, 0.10)))
        bc_dev = np.array([_hash("DEV", "bc", c) for c in range(len(R.CITIES))], dtype=object)
        bc_ip = np.array([f"{160 + c}.20.{c}.5" for c in range(len(R.CITIES))], dtype=object)
        for c in range(len(R.CITIES)):
            self.ip_info[bc_ip[c]] = ("BROADBAND", R.CITIES[c][0])
        bc_rows = bc_user[d_acc]
        d_dev[bc_rows] = bc_dev[self.city_idx[d_acc[bc_rows]]]
        d_ip[bc_rows] = bc_ip[self.city_idx[d_acc[bc_rows]]]
        mule_live = self.is_mule[d_acc] & (d_ts >= self.activation_ns[d_acc] - NS_DAY)
        for j in np.flatnonzero(mule_live):
            r = self.ring_of[d_acc[j]]
            if self.rings[r]["shares_devices"] and rng.random() < 0.85:
                d_dev[j] = rng.choice(handler_dev[r])
            if rng.random() < 0.8:
                d_ip[j] = rng.choice(handler_ip[r])
        dev[digital] = d_dev
        ip[digital] = d_ip
        L["device_id"] = dev
        L["ip_address"] = ip

        # sessions = login before each burst of digital activity + security events
        D = pd.DataFrame(dict(acc=d_acc, ts=d_ts, device_id=d_dev, ip=d_ip))
        D["day"] = D.ts // NS_DAY
        S = D.groupby(["acc", "day", "device_id", "ip"], as_index=False).ts.min()
        S["ts"] = S.ts - rng.integers(1, 15, len(S)) * NS_MIN
        S["event_type"] = "LOGIN"
        extra = []
        for i in np.flatnonzero(switch):
            extra.append(dict(acc=i, ts=switch_ns[i] - NS_HOUR, device_id=secondary[i],
                              ip=home_ips[i, 0], event_type="DEVICE_BIND"))
        for i in np.flatnonzero(rng.random(n) < 0.02):
            extra.append(dict(acc=i, ts=int(self._ts(1)[0]), device_id=primary[i], ip=home_ips[i, 0],
                              event_type="MPIN_RESET"))
        for i in np.flatnonzero(self.is_mule):
            r = self.ring_of[i]
            act = self.activation_ns[i]
            if self.rings[r]["shares_devices"]:
                extra.append(dict(acc=i, ts=act - int(rng.uniform(1, 24) * NS_HOUR),
                                  device_id=handler_dev[r][0], ip=handler_ip[r][0], event_type="DEVICE_BIND"))
            if rng.random() < 0.35:
                extra.append(dict(acc=i, ts=act - int(rng.uniform(1, 72) * NS_HOUR), device_id=primary[i],
                                  ip=home_ips[i, 0], event_type="SIM_CHANGE"))
        S = pd.concat([S[["acc", "ts", "device_id", "ip", "event_type"]], pd.DataFrame(extra)], ignore_index=True)
        S = S[(S.ts >= self.start_ns) & (S.ts < self.end_ns)].sort_values("ts").reset_index(drop=True)
        self.S = S

        all_devs = pd.unique(np.concatenate([S.device_id.values, primary]))
        rows = []
        for d in all_devs:
            h = d in self.handler_devices
            ios = (not h) and rng.random() < 0.18
            rows.append(dict(
                device_id=d, device_fingerprint=_hash("FP", d), os="iOS" if ios else "Android",
                os_version=(f"{rng.integers(15, 19)}.{rng.integers(0, 6)}" if ios else f"{rng.integers(10, 15)}"),
                device_model=rng.choice(R.DEVICE_MODELS_IOS if ios else R.DEVICE_MODELS_ANDROID),
                is_rooted=bool(rng.random() < (0.35 if h else 0.01)),
                is_emulator=bool(rng.random() < (0.25 if h else 0.002)),
                app_tamper_flag=bool(rng.random() < (0.2 if h else 0.003))))
        self.devices = pd.DataFrame(rows)
        first_seen = S.groupby("device_id").ts.min()
        self.devices["first_seen_ts"] = pd.to_datetime(
            self.devices.device_id.map(first_seen).fillna(self.start_ns - 30 * NS_DAY).astype("int64"))

    # ------------------------------------------------------------------ beneficiaries
    def _beneficiaries(self):
        rng = self.rng
        L = self.L
        B = L[(L.direction == "DR") & L.channel.isin(["IMPS", "NEFT", "RTGS"])
              & ~L.counterparty_bank_code.isin(["ATM", "CASH"])]
        B = B.groupby(["acc", "counterparty_account_id", "counterparty_bank_code"], as_index=False).agg(
            first_ts=("ts", "min"), fraud=("fraud_row", "max"))
        quick = (B.fraud.values >= 0)
        delta = np.where(quick, rng.uniform(1, 12, len(B)) * NS_MIN,
                         (rng.exponential(20, len(B)) + 0.05) * NS_DAY).astype("int64")
        B["added_ts"] = B.first_ts - delta
        B["added_channel"] = rng.choice(["MOBILE_APP", "NET_BANKING", "BRANCH"], len(B), p=[0.7, 0.25, 0.05])
        B.loc[quick, "added_channel"] = "MOBILE_APP"
        self.B = B

    # ------------------------------------------------------------------ assemble tables
    def generate(self) -> dict[str, pd.DataFrame]:
        self._banks()
        self._customers_accounts()
        self._relationships()
        self._mule_rings()
        bank_nums = np.array([b[6] for b in R.BANKS])
        self.account_id = np.array([f"{bank_nums[b]}{3_000_000_000 + i * 97 + int(x):010d}" for i, (b, x) in
                                    enumerate(zip(self.bank_idx, self.rng.integers(0, 97, self.n)))], dtype=object)
        self.customer_id = np.array([f"CIF{100000000 + i * 31:09d}" for i in range(self.n)], dtype=object)
        self._normal_transfers()
        self._fraud_transfers()
        self._build_ledger()
        self._devices_sessions()
        self._beneficiaries()
        return self._tables()

    def _tables(self) -> dict[str, pd.DataFrame]:
        rng, n, c = self.rng, self.n, self.cust
        bank_codes = np.array([b[0] for b in R.BANKS], dtype=object)
        handles = np.array([b[4] for b in R.BANKS], dtype=object)
        city = np.array([x[0] for x in R.CITIES], dtype=object)[self.city_idx]
        state = np.array([x[1] for x in R.CITIES], dtype=object)[self.city_idx]
        pin = np.array([x[4] for x in R.CITIES], dtype=object)[self.city_idx]
        dob = pd.to_datetime(self.end_ns - (c["age"] * 365.25 * NS_DAY).astype("int64")
                             - rng.integers(0, 365, n) * NS_DAY).date
        band = pd.cut(self.income, [-1, 1e5, 5e5, 1e6, 2.5e6, 1e12],
                      labels=["LT_1L", "1L_5L", "5L_10L", "10L_25L", "GT_25L"]).astype(str)
        kyc_risk = np.where(np.isin(c["kyc"], ["MIN_KYC"]), "HIGH",
                            np.where(np.isin(c["kyc"], ["EKYC_OTP"]), "MEDIUM", "LOW"))
        customers = pd.DataFrame(dict(
            customer_id=self.customer_id, bank_code=bank_codes[self.bank_idx],
            full_name=[f"{a} {b}" for a, b in zip(c["first"], c["last"])], gender=c["gender"],
            date_of_birth=dob, age=c["age"], occupation=c["occupation"], persona=self.persona,
            annual_income=self.income, income_band=band,
            pan_number=c["pan"], pan_token=[_hash("PT", p) for p in c["pan"]],
            aadhaar_masked=["XXXX-XXXX-" + a for a in c["aadhaar_last4"]],
            aadhaar_token=[_hash("AT", p, a) for p, a in zip(c["pan"], c["aadhaar_last4"])],
            mobile_number=c["mobile"], mobile_token=[_hash("MT", m) for m in c["mobile"]],
            email_domain=rng.choice(["gmail.com", "yahoo.co.in", "outlook.com", "rediffmail.com"], n,
                                    p=[0.7, 0.12, 0.13, 0.05]),
            city=city, state=state, pincode=[p + f"{rng.integers(0, 100):03d}" for p in pin],
            kyc_type=c["kyc"], kyc_risk_category=kyc_risk, onboarding_channel=c["onboarding"],
            customer_since=pd.to_datetime(self.open_ns).date, pep_flag=rng.random(n) < 0.002))
        ifsc = [self.ifsc_lookup[(bank_codes[b], city[i])] for i, b in enumerate(self.bank_idx)]
        vpa = [f"{c['first'][i].lower()}.{c['last'][i][0].lower()}{rng.integers(10, 9999)}@{handles[b]}"
               if rng.random() < 0.88 else None for i, b in enumerate(self.bank_idx)]
        turnover = np.round(self.income / 12 * np.where(self.persona == "MERCHANT", 3.0, 1.0)
                            * rng.uniform(0.8, 1.5, n), -3)
        accounts = pd.DataFrame(dict(
            account_id=self.account_id, customer_id=self.customer_id, bank_code=bank_codes[self.bank_idx],
            ifsc=ifsc, branch_city=city, account_type=c["acct_type"],
            open_date=pd.to_datetime(self.open_ns).date, account_status="ACTIVE", vpa=vpa,
            declared_monthly_turnover=turnover,
            last_activity_before_data=pd.to_datetime(np.minimum(self.last_activity_ns, self.start_ns - NS_DAY)).date,
            opening_balance=np.round(pd.Series(self.opening_balance).reindex(range(n)).fillna(
                pd.Series(self.income * 0.08)).values, 2),
            nominee_registered=rng.random(n) < 0.6))

        L = self.L
        ts = pd.to_datetime(L.ts.values)
        transactions = pd.DataFrame(dict(
            txn_id=[f"T{i:012d}" for i in range(len(L))], transfer_ref=L.transfer_ref.values,
            txn_ts=ts, txn_date=ts.date, bank_code=bank_codes[self.bank_idx[L.acc.values]],
            account_id=self.account_id[L.acc.values], direction=L.direction.values,
            amount=L.amount.values, channel=L.channel.values, txn_type=L.txn_type.values,
            counterparty_account_id=L.counterparty_account_id.values,
            counterparty_bank_code=L.counterparty_bank_code.values,
            device_id=L.device_id.values, ip_address=L.ip_address.values,
            location_city=np.where(L["loc"].values >= 0,
                                   np.array([x[0] for x in R.CITIES], dtype=object)[np.maximum(L["loc"].values, 0)],
                                   None),
            balance_after=L.balance_after.values, status=L.status.values))

        S = self.S
        sessions = pd.DataFrame(dict(
            session_id=[f"S{i:011d}" for i in range(len(S))], account_id=self.account_id[S.acc.values],
            device_id=S.device_id.values, ip_address=S.ip.values,
            ip_type=[self.ip_info.get(x, ("MOBILE", None))[0] for x in S.ip.values],
            ip_city=[self.ip_info.get(x, (None, None))[1] for x in S.ip.values],
            event_type=S.event_type.values, event_ts=pd.to_datetime(S.ts.values),
            auth_method=rng.choice(["MPIN", "BIOMETRIC", "PASSWORD_OTP"], len(S), p=[0.55, 0.35, 0.10])))

        B = self.B
        beneficiaries = pd.DataFrame(dict(
            beneficiary_id=[f"B{i:010d}" for i in range(len(B))], account_id=self.account_id[B.acc.values],
            beneficiary_account_id=B.counterparty_account_id.values,
            beneficiary_bank_code=B.counterparty_bank_code.values,
            added_ts=pd.to_datetime(B.added_ts.values), added_channel=B.added_channel.values))

        cmp = pd.DataFrame(self.complaints)
        ncrp = pd.DataFrame(dict(
            complaint_id=cmp.complaint_id, reported_ts=pd.to_datetime(cmp.reported_ns.values),
            reporting_channel=rng.choice(["HELPLINE_1930", "NCRP_PORTAL"], len(cmp), p=[0.6, 0.4]),
            fraud_category=cmp.fraud_category,
            victim_account_id=[self.account_id[v] if v >= 0 else e for v, e in zip(cmp.victim_idx, cmp.victim_ext)],
            victim_bank_code=[bank_codes[self.bank_idx[v]] if v >= 0 else "EXTERNAL" for v in cmp.victim_idx],
            victim_state=cmp.victim_state, amount_lost=cmp.amount_lost, txn_count=cmp.n_txns,
            first_layer_account_id=self.account_id[cmp.first_layer.values],
            complaint_status=rng.choice(["REGISTERED", "UNDER_INVESTIGATION", "FIR_FILED"], len(cmp),
                                        p=[0.3, 0.5, 0.2])))
        ct = pd.DataFrame(self.complaint_txns)
        ncrp_txns = pd.DataFrame(dict(
            complaint_id=ct.complaint_id, transfer_ref=[self.fraud_row_to_ref[i] for i in ct.transfer_idx],
            txn_ts=pd.to_datetime(ct.ts.values), amount=ct.amount,
            beneficiary_account_id=self.account_id[ct.l1.values],
            beneficiary_bank_code=bank_codes[self.bank_idx[ct.l1.values]]))

        # labels: confirmed only after investigation; some mules are never (or not yet) confirmed
        labels = []
        first_report = cmp.groupby("first_layer").reported_ns.min() if len(cmp) else pd.Series(dtype="int64")
        for ring in self.rings:
            l1_dates = []
            for m in ring["members"][1]:
                if m in first_report.index:
                    d = first_report[m] + int(rng.uniform(3, 15) * NS_DAY)
                    l1_dates.append(d)
                    labels.append((m, d, "NCRP_COMPLAINT"))
            if not l1_dates:
                continue
            base = min(l1_dates)
            for m in ring["members"][2]:
                if rng.random() < 0.6:
                    labels.append((m, base + int(rng.uniform(5, 20) * NS_DAY), "TRAIL_INVESTIGATION"))
            for m in ring["members"][3]:
                if rng.random() < 0.45:
                    labels.append((m, base + int(rng.uniform(7, 25) * NS_DAY), "LEA_REQUEST"))
        labels = [x for x in labels if x[1] < self.end_ns]
        mule_labels = pd.DataFrame(dict(
            account_id=[self.account_id[m] for m, _, _ in labels], label=1,
            label_ts=pd.to_datetime([d for _, d, _ in labels]),
            label_source=[s for _, _, s in labels], confirmed_by="FRAUD_RISK_UNIT"))
        mule_labels["label_date"] = mule_labels.label_ts.dt.date

        gt = []
        for ring in self.rings:
            for layer, idxs in ring["members"].items():
                for i in idxs:
                    gt.append(dict(account_id=self.account_id[i], ring_id=ring["ring_id"], layer=int(layer),
                                   primary_typology=self.typology_flags[i][0],
                                   typology_flags=",".join(self.typology_flags[i]),
                                   fraud_category=ring["fraud_category"],
                                   activation_ts=pd.Timestamp(ring["activation_ns"]),
                                   hotspot_city=R.CITIES[ring["hotspot"]][0]))
        gt_mules = pd.DataFrame(gt)
        gf = pd.DataFrame(self.gt_flows)
        gt_flows = pd.DataFrame(dict(flow_id=gf.flow_id, hop=gf.hop,
                                     transfer_ref=[self.fraud_row_to_ref[i] for i in gf.transfer_idx]))

        return dict(bank_master=self.bank_master, branches=self.branches, customers=customers,
                    accounts=accounts, devices=self.devices, device_sessions=sessions,
                    beneficiaries=beneficiaries, transactions=transactions, ncrp_complaints=ncrp,
                    ncrp_complaint_txns=ncrp_txns, mule_labels=mule_labels,
                    gt_mule_accounts=gt_mules, gt_fraud_flows=gt_flows)


def summarize(tables: dict[str, pd.DataFrame]) -> str:
    lines = [f"{k:<22}{len(v):>10,} rows" for k, v in tables.items()]
    acc = len(tables["accounts"])
    mules = len(tables["gt_mule_accounts"])
    lab = len(tables["mule_labels"])
    lines.append(f"\nmule accounts (ground truth): {mules} ({mules / acc:.1%}); confirmed labels: {lab}; "
                 f"hidden (unconfirmed) mules: {mules - lab}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scale", default="small", choices=list(SCALE_PROFILES))
    ap.add_argument("--end-date", default="2026-10-25")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--n-customers", type=int)
    ap.add_argument("--n-rings", type=int)
    ap.add_argument("--data-days", type=int)
    ap.add_argument("--out", default="data/parquet")
    a = ap.parse_args()
    tables = MuleDataGenerator(a.scale, a.end_date, a.seed, n_customers=a.n_customers, n_rings=a.n_rings,
                               data_days=a.data_days).generate()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_parquet(out / f"{name}.parquet", index=False)
    print(summarize(tables))
    print(f"\nwritten to {out.resolve()}")


if __name__ == "__main__":
    main()
