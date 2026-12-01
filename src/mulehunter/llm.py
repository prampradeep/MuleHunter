"""OpenAI-compatible LLM client (e.g. Cloudera AI Inference Service) authenticated with a JWT.

Token resolution: LLM_API_KEY env -> file at llm.jwt_path (Cloudera AI writes the user's CDP token to
/tmp/jwt as JSON {"access_token": ...}).
"""
from __future__ import annotations

import json
import re

from .config import load_config, read_jwt

FORBIDDEN = re.compile(r"\b(insert|update|delete|merge|drop|create|alter|grant|revoke|call|truncate|execute)\b", re.I)


def _token(cfg: dict) -> str:
    if cfg.get("api_key"):
        return cfg["api_key"]
    return read_jwt(cfg.get("jwt_path") or "/tmp/jwt", "LLM (set LLM_API_KEY)")


def is_configured() -> bool:
    cfg = load_config()["llm"]
    return bool(cfg.get("base_url") and cfg.get("model"))


def client():
    import httpx
    from openai import OpenAI

    cfg = load_config()["llm"]
    verify = cfg.get("verify", True)
    return OpenAI(base_url=cfg["base_url"], api_key=_token(cfg), http_client=httpx.Client(verify=verify, timeout=120))


def chat(messages: list[dict], temperature: float | None = None, max_tokens: int = 1200) -> str:
    cfg = load_config()["llm"]
    resp = client().chat.completions.create(
        model=cfg["model"], messages=messages, max_tokens=max_tokens,
        temperature=cfg.get("temperature", 0.1) if temperature is None else temperature)
    return resp.choices[0].message.content.strip()


# ------------------------------------------------------------------ text-to-SQL (read-only)
SQL_SYSTEM = """You are a fraud-analytics SQL assistant for an Indian bank consortium's mule-account lakehouse.
Write ONE Trino SQL SELECT query (Trino dialect) that answers the question. Rules:
- Only SELECT / WITH. Never modify data.
- Fully qualify tables as {prefix}.<table>.
- Amounts are INR; txn_ts is timestamp with time zone (IST business hours), txn_date is the partition column.
- Prefer filtering transactions by txn_date. Add LIMIT 200 unless aggregating.
- Return only the SQL inside a ```sql block, no explanation.
Schema:
{schema}
Hints: transactions has one row per ledger leg (direction DR/CR); mule_scores holds model scores (latest score_date);
alerts holds investigator alerts; mule_labels holds confirmed mules; ncrp_complaints are 1930/NCRP victim complaints;
fs_online_account_features holds the latest feature vector per account."""


def schema_doc(tc, tables: list[str] | None = None) -> str:
    tables = tables or ["accounts", "customers", "transactions", "device_sessions", "beneficiaries",
                        "ncrp_complaints", "ncrp_complaint_txns", "mule_labels", "mule_scores", "alerts",
                        "case_actions", "bank_master"]
    names = ", ".join(f"'{t}'" for t in tables)
    df = tc.query_df(f"""SELECT table_name, column_name, data_type FROM {tc.catalog}.information_schema.columns
                         WHERE table_schema = '{tc.schema}' AND table_name IN ({names})
                         ORDER BY table_name, ordinal_position""")
    return "\n".join(f"{t}({', '.join(f'{c} {d}' for c, d in zip(g.column_name, g.data_type))})"
                     for t, g in df.groupby("table_name"))


def is_safe_select(sql: str) -> bool:
    s = sql.strip().rstrip(";").strip()
    return bool(re.match(r"^(select|with)\b", s, re.I)) and ";" not in s and not FORBIDDEN.search(s)


def nl_to_sql(question: str, tc) -> str:
    system = SQL_SYSTEM.format(prefix=f"{tc.catalog}.{tc.schema}", schema=schema_doc(tc))
    out = chat([{"role": "system", "content": system}, {"role": "user", "content": question}], temperature=0)
    m = re.search(r"```(?:sql)?\s*(.*?)```", out, re.S | re.I)
    return (m.group(1) if m else out).strip().rstrip(";")


# ------------------------------------------------------------------ investigator copilot
CASE_SYSTEM = """You are a senior fraud investigator at an Indian bank (Fraud Risk Management unit, RBI Master
Direction on Fraud Risk Management 2024). Write concise, factual case notes from the evidence provided.
Never invent facts that are not in the evidence. Use INR and IST. Mask all but the last 4 digits of account numbers."""


def case_summary(evidence: dict) -> str:
    prompt = ("Summarise this suspected money-mule case for the investigation file in <= 220 words with sections: "
              "**Why flagged**, **Money movement**, **Network links**, **Recommended action** (e.g. lien marking / "
              "debit freeze / customer outreach / LEA referral via I4C).\n\nEvidence JSON:\n"
              + json.dumps(evidence, default=str, indent=1)[:12000])
    return chat([{"role": "system", "content": CASE_SYSTEM}, {"role": "user", "content": prompt}])


def str_narrative(evidence: dict) -> str:
    prompt = ("Draft the 'Grounds of Suspicion' narrative for a Suspicious Transaction Report (STR) to FIU-IND "
              "for this account. Structure: 1) Customer & account profile, 2) Transaction pattern observed, "
              "3) Red-flag indicators (map to money-mule typologies), 4) Linked accounts / network, "
              "5) Action taken by the bank. Formal tone, <= 350 words. DRAFT FOR HUMAN REVIEW.\n\nEvidence JSON:\n"
              + json.dumps(evidence, default=str, indent=1)[:12000])
    return chat([{"role": "system", "content": CASE_SYSTEM}, {"role": "user", "content": prompt}], max_tokens=1600)
