"""Investigator assistance: case summaries, STR drafts and ask-the-data.

Uses the OpenAI-compatible LLM (mulehunter.llm) when LLM_BASE_URL / LLM_MODEL are set. Without one, case notes
are assembled from the same evidence with a fixed template and ask-the-data answers a curated set of business
questions with reviewed SQL - so the demo works end-to-end on a laptop.
"""
from __future__ import annotations

import json
import re

from mulehunter import llm


def inr(x) -> str:
    x = float(x or 0)
    if x >= 1e7:
        return f"₹{x / 1e7:,.2f} Cr"
    if x >= 1e5:
        return f"₹{x / 1e5:,.2f} L"
    return f"₹{x:,.0f}"


def mask(acc: str) -> str:
    return "XXXX" + str(acc)[-4:]


# ------------------------------------------------------------------ narratives
SECTIONS = {
    "summary": ["Summary", "Why flagged", "Money movement", "Network links", "Recommended action"],
    "str": ["Customer and account profile", "Transaction pattern observed", "Red-flag indicators",
            "Linked accounts and network", "Action taken by the bank"],
}

NARRATIVE_SYSTEM = """You are a senior fraud investigator at an Indian bank (Fraud Risk Management unit, RBI Master
Direction on Fraud Risk Management 2024). You write case documents from the evidence provided.
Rules:
- Output ONLY the finished document in Markdown. No reasoning, no preamble, no restating the request or the evidence,
  no closing remarks.
- Use exactly the section headings given, each as a level-3 Markdown heading (### Heading), in that order.
- Never invent facts that are not in the evidence. Use INR (₹, lakh / crore) and IST.
- Mask account numbers to the last 4 digits (XXXX1234)."""

NARRATIVE_TASK = {
    "summary": """Write a case summary for the investigation file, at most 220 words.
Sections:
### Summary - one or two sentences: who, which bank, risk level, main pattern.
### Why flagged - 3 to 5 bullet points, strongest evidence first.
### Money movement - 2 to 3 bullet points with amounts.
### Network links - 1 to 2 bullet points.
### Recommended action - 2 to 3 bullet points (e.g. lien marking, debit freeze, customer outreach, LEA referral via I4C).""",
    "str": """Draft the 'Grounds of Suspicion' narrative of a Suspicious Transaction Report (STR) to FIU-IND, at most 350
words, formal tone, short paragraphs (bullets allowed under Red-flag indicators).
Sections:
### Customer and account profile
### Transaction pattern observed
### Red-flag indicators
### Linked accounts and network
### Action taken by the bank""",
}

_REASONING_TAGS = r"think|thinking|thought|reasoning|reflection|analysis"


def clean_llm_output(text: str, kind: str) -> str:
    """Removes reasoning blocks, restated prompts, code fences and sign-offs; normalises headings to ### ..."""
    t = (text or "").replace("\r\n", "\n")
    t = re.sub(rf"<({_REASONING_TAGS})>.*?</\1>", "", t, flags=re.S | re.I)
    closes = list(re.finditer(rf"</({_REASONING_TAGS})>", t, flags=re.I))
    if closes:                                   # opening tag consumed by the chat template: keep what follows
        t = t[closes[-1].end():]
    opened = re.search(rf"<({_REASONING_TAGS})>", t, flags=re.I)
    if opened:                                   # unterminated (truncated) reasoning: keep only what came before
        t = t[:opened.start()]
    t = re.sub(r"<\|[^|>]{1,40}\|>", "", t)      # stray special tokens
    t = t.strip()
    fence = re.match(r"^```[a-zA-Z]*\n(.*?)\n?```$", t, flags=re.S)
    if fence:
        t = fence.group(1).strip()

    # headings: '**Why flagged**', '**1) Customer...**', '1. Customer ...:' -> '### Heading'
    names = SECTIONS[kind]
    lines = []
    for line in t.split("\n"):
        bare = re.sub(r"^\s*(#{1,6}\s*|\*\*|__)?\s*(\d+[.)]\s*)?", "", line).strip().strip("*_:").strip()
        match = next((n for n in names if bare.lower().rstrip(":") == n.lower()
                      or bare.lower().replace("&", "and").rstrip(":") == n.lower()), None)
        lines.append(f"### {match}" if match and len(bare) <= len(match) + 3 else line)
    t = "\n".join(lines)

    # drop anything before the first expected heading (echoed request, "Here is the summary:", reasoning prose)
    first = re.search(r"^### ", t, flags=re.M)
    if first:
        t = t[first.start():]
    # drop trailing sign-offs
    t = re.sub(r"\n+(let me know|i hope|feel free|please (review|let)|if you (need|want|would))[^\n]*$", "",
               t.strip(), flags=re.I)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _llm_narrative(kind: str, ev: dict) -> str:
    cfg = llm.load_config()["llm"]
    messages = [{"role": "system", "content": NARRATIVE_SYSTEM},
                {"role": "user", "content": NARRATIVE_TASK[kind] + "\n\nEvidence (JSON):\n"
                 + json.dumps(ev, default=str, indent=1)[:12000]}]
    kw = dict(model=cfg["model"], messages=messages, temperature=cfg.get("temperature", 0.1), max_tokens=3000)
    client = llm.client()
    try:  # ask reasoning models (e.g. Qwen3 / DeepSeek on vLLM) to skip thinking; other servers may reject the field
        resp = client.chat.completions.create(**kw, extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    except Exception:  # noqa: BLE001
        resp = client.chat.completions.create(**kw)
    return resp.choices[0].message.content or ""


def narrative(kind: str, ev: dict) -> dict:
    template = _template_summary(ev) if kind == "summary" else _template_str(ev)
    if not llm.is_configured():
        return dict(text=template, source="template")
    text = clean_llm_output(_llm_narrative(kind, ev), kind)
    if len(text) < 80:                           # model spent its budget thinking or returned nothing usable
        return dict(text=template, source="template", note="The LLM returned no usable text; showing the template.")
    return dict(text=text, source="llm")


def _reasons(ev) -> list[str]:
    return [r["reason"] for r in (ev.get("reasons") or [])]


def _template_summary(ev: dict) -> str:
    a, s, t = ev["account"], ev.get("score") or {}, ev.get("transactions") or {}
    reasons = "\n".join(f"- {r}" for r in _reasons(ev)[:5]) or "- No dominant signal"
    links = ev.get("shared_devices") or 0
    critical = s.get("risk_band") == "CRITICAL"
    return f"""### Summary
Account {mask(a['account_id'])} at {a['bank_name']} ({a['occupation']}, {a['kyc_type'].replace('_', ' ')}) is rated \
**{s.get('risk_band', 'n/a').title()}** with a **{s.get('mule_probability', 0):.0%}** mule likelihood. \
Main pattern: *{s.get('primary_typology', 'n/a')}*.

### Why flagged
{reasons}

### Money movement
- Last 30 days: **{t.get('credits', 0)} credits** worth **{inr(t.get('credit_amount'))}** from \
{t.get('distinct_senders', 0)} different senders.
- **{t.get('debits', 0)} debits** worth **{inr(t.get('debit_amount'))}**, including **{inr(t.get('atm_amount'))}** \
withdrawn as ATM cash.

### Network links
- A device used on this account is also used by **{links} other account(s)** in the consortium.

### Recommended action
{'''- Mark a lien on the available balance (CFCFRMS process).
- Freeze debits pending investigation.
- Refer to law enforcement via I4C.''' if critical else '''- Contact the customer for re-KYC.
- Place the account under enhanced monitoring.
- Escalate if the pattern continues.'''}"""


def _template_str(ev: dict) -> str:
    a, s, t = ev["account"], ev.get("score") or {}, ev.get("transactions") or {}
    reasons = "\n".join(f"- {r}" for r in _reasons(ev)[:5]) or "- No single dominant indicator"
    return f"""### Customer and account profile
The account {mask(a['account_id'])} ({a['account_type'].title()}) was opened on {str(a['open_date'])[:10]} at \
{a['bank_name']}, {a['branch_city']}. The customer is a {a['age']}-year-old {a['occupation']} with declared income of \
{inr(a['annual_income'])} per year, onboarded via {a['onboarding_channel'].replace('_', ' ').lower()} channel with \
{a['kyc_type'].replace('_', ' ')}.

### Transaction pattern observed
In the last 30 days the account received {t.get('credits', 0)} credits totalling {inr(t.get('credit_amount'))} from \
{t.get('distinct_senders', 0)} different senders and made {t.get('debits', 0)} debits totalling \
{inr(t.get('debit_amount'))}, including ATM cash withdrawals of {inr(t.get('atm_amount'))}. Funds were moved out \
shortly after receipt, which is inconsistent with the declared profile.

### Red-flag indicators
The consortium mule-detection model assessed a {s.get('mule_probability', 0):.0%} probability \
({s.get('risk_band', 'n/a').title()}), consistent with the pattern "{s.get('primary_typology', 'n/a')}".
{reasons}

### Linked accounts and network
A device used by this account is also used by {ev.get("shared_devices") or 0} other consortium account(s).

### Action taken by the bank
The account has been placed under review by the Fraud Risk Management unit. *[Investigator to record lien / \
debit-freeze and LEA references here.]*"""


# ------------------------------------------------------------------ ask the data
CATALOG = [
    dict(id="top_fan_in", question="Which accounts received money from the most different senders recently?",
         why="Mule 'collector' accounts receive from many victims in a short time.",
         sql="""SELECT t.account_id, t.bank_code, count(DISTINCT t.counterparty_account_id) AS distinct_senders,
                       sum(CAST(t.amount AS double)) AS amount_received
                FROM {transactions} t
                WHERE t.direction = 'CR' AND t.status = 'SUCCESS'
                  AND t.txn_date >= (SELECT max(txn_date) FROM {transactions}) - INTERVAL '7' DAY
                GROUP BY 1, 2 ORDER BY distinct_senders DESC LIMIT 10"""),
    dict(id="alerts_by_bank", question="How many open alerts does each bank have, and for which pattern?",
         why="Workload by member bank and by the type of mule behaviour.",
         sql="""SELECT bank_code, primary_typology AS pattern, count(*) AS open_alerts
                FROM {alerts} WHERE status IN ('OPEN', 'IN_REVIEW') GROUP BY 1, 2 ORDER BY 3 DESC"""),
    dict(id="cross_bank_devices", question="Which phones are used by accounts at more than one bank?",
         why="One handler phone controlling accounts across banks is a strong mule signal no single bank can see.",
         sql="""SELECT s.device_id, count(DISTINCT s.account_id) AS accounts, count(DISTINCT a.bank_code) AS banks
                FROM {device_sessions} s JOIN {accounts} a ON a.account_id = s.account_id
                GROUP BY 1 HAVING count(DISTINCT a.bank_code) > 1 ORDER BY banks DESC, accounts DESC LIMIT 20"""),
    dict(id="loss_by_category", question="How much money have victims reported losing, by fraud type and state?",
         why="Where the harm is concentrated (from 1930 / NCRP complaints).",
         sql="""SELECT fraud_category, victim_state, count(*) AS complaints,
                       sum(CAST(amount_lost AS double)) AS reported_loss
                FROM {ncrp_complaints} GROUP BY 1, 2 ORDER BY reported_loss DESC LIMIT 25"""),
    dict(id="new_weak_kyc", question="Which high-risk accounts were opened recently with minimum KYC?",
         why="Freshly opened, lightly verified accounts are the typical mule supply.",
         sql="""SELECT s.account_id, s.bank_code, a.open_date, c.kyc_type, s.risk_band,
                       round(s.mule_probability, 3) AS mule_probability
                FROM {mule_scores} s JOIN {accounts} a ON a.account_id = s.account_id
                JOIN {customers} c ON c.customer_id = a.customer_id
                WHERE s.score_date = (SELECT max(score_date) FROM {mule_scores})
                  AND s.risk_band IN ('CRITICAL', 'HIGH') AND c.kyc_type IN ('MIN_KYC', 'EKYC_OTP')
                ORDER BY a.open_date DESC LIMIT 25"""),
    dict(id="atm_hotspots", question="Where are high-risk accounts withdrawing cash?",
         why="Cash-out cities point to the physical end of the mule chain.",
         sql="""SELECT t.location_city AS city, count(*) AS withdrawals, sum(CAST(t.amount AS double)) AS cash
                FROM {transactions} t JOIN {mule_scores} s ON s.account_id = t.account_id
                 AND s.score_date = (SELECT max(score_date) FROM {mule_scores})
                WHERE t.channel = 'ATM' AND s.risk_band IN ('CRITICAL', 'HIGH')
                GROUP BY 1 ORDER BY cash DESC LIMIT 15"""),
]


def render_catalog_sql(db, item: dict) -> str:
    names = re.findall(r"\{(\w+)\}", item["sql"])
    return item["sql"].format(**{n: db.fq(n) for n in names})


def match_catalog(question: str) -> dict | None:
    words = set(re.findall(r"[a-z]+", question.lower())) - {"the", "a", "of", "which", "what", "how", "and", "are",
                                                            "is", "by", "for", "to", "in", "at", "do", "does"}
    best, score = None, 0
    for item in CATALOG:
        s = len(words & set(re.findall(r"[a-z]+", item["question"].lower())))
        if s > score:
            best, score = item, s
    return best if score >= 2 else None


SCHEMA_TABLES = ["accounts", "customers", "transactions", "device_sessions", "beneficiaries", "ncrp_complaints",
                 "ncrp_complaint_txns", "mule_labels", "mule_scores", "alerts", "case_actions", "bank_master"]


def nl_to_sql(db, question: str) -> str:
    if db.mode == "local":
        names = ", ".join(f"'{t}'" for t in SCHEMA_TABLES)
        cols = db.q(f"""SELECT table_name, column_name, data_type FROM information_schema.columns
                        WHERE table_name IN ({names}) ORDER BY table_name, ordinal_position""")
        schema = "\n".join(f"{t}({', '.join(f'{c} {d}' for c, d in zip(g.column_name, g.data_type))})"
                           for t, g in cols.groupby("table_name"))
        system = llm.SQL_SYSTEM.replace("Trino SQL", "DuckDB SQL").replace("(Trino dialect)", "(DuckDB dialect)") \
            .replace("Fully qualify tables as {prefix}.<table>.", "Use bare table names.")
        system = system.replace("{schema}", schema).replace("{prefix}", "")
        out = llm.chat([{"role": "system", "content": system}, {"role": "user", "content": question}],
                       temperature=0)
        m = re.search(r"```(?:sql)?\s*(.*?)```", out, re.S | re.I)
        return (m.group(1) if m else out).strip().rstrip(";")
    return llm.nl_to_sql(question, db.tc)


def evidence_json(ev: dict) -> str:
    return json.dumps(ev, default=str)
