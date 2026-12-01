"""Shared helpers for the MuleHunter Command Center (Streamlit)."""
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from mulehunter.config import load_config  # noqa: E402
from mulehunter.trino_client import TrinoClient  # noqa: E402

CFG = load_config()
BAND_COLORS = {"CRITICAL": "#c92a2a", "HIGH": "#e8590c", "MEDIUM": "#f59f00", "LOW": "#2f9e44"}
ACCENT = "#F96702"


def page(title: str, icon: str = "🛡️"):
    st.set_page_config(page_title=f"MuleHunter | {title}", page_icon=icon, layout="wide")
    st.markdown(f"""<style>
        .block-container {{padding-top: 1.6rem; max-width: 1500px;}}
        div[data-testid="stMetricValue"] {{font-size: 1.6rem;}}
        .mh-tag {{display:inline-block;padding:2px 8px;border-radius:10px;font-size:0.8rem;color:white;margin-right:4px}}
        .mh-sub {{color: #868e96; font-size: 0.9rem; margin-top:-0.6rem}}
    </style>""", unsafe_allow_html=True)
    with st.sidebar:
        st.markdown(f"### 🛡️ MuleHunter\n<span class='mh-sub'>Consortium mule-account intelligence</span>",
                    unsafe_allow_html=True)
        st.caption(f"Trino · {CFG['trino']['catalog']}.{CFG['trino']['schema']}")
        st.session_state["reveal_gt"] = st.toggle(
            "Reveal simulation ground truth", value=st.session_state.get("reveal_gt", False),
            help="Demo only: shows which accounts really are mules in the synthetic data.")
        st.session_state["analyst"] = st.text_input("Investigator", st.session_state.get(
            "analyst", os.environ.get("HADOOP_USER_NAME", "fru.analyst")))
    st.title(f"{icon} {title}")


@st.cache_resource
def trino() -> TrinoClient:
    return TrinoClient()


@st.cache_data(ttl=120, show_spinner=False)
def q(sql: str) -> pd.DataFrame:
    return trino().query_df(sql)


def fq(t: str) -> str:
    return trino().fq(t)


def execute(sql: str):
    trino().execute(sql)
    st.cache_data.clear()


def band_badge(band: str) -> str:
    return f"<span class='mh-tag' style='background:{BAND_COLORS.get(band, '#868e96')}'>{band}</span>"


def latest_score_date():
    df = q(f"SELECT max(score_date) AS d FROM {fq('mule_scores')}")
    return None if df.empty or pd.isna(df.d.iloc[0]) else df.d.iloc[0]


def ground_truth() -> pd.DataFrame:
    return q(f"SELECT account_id, ring_id, layer, primary_typology AS gt_typology, fraud_category "
             f"FROM {fq('gt_mule_accounts')}")


def parse_json(s, default=None):
    try:
        return json.loads(s) if isinstance(s, str) else (s if s is not None else default)
    except ValueError:
        return default


# ------------------------------------------------------------------ scoring (endpoint or local)
@st.cache_resource
def _local_scorer():
    from mulehunter.scoring import MuleScorer
    return MuleScorer()


def score_account(account_id: str) -> dict:
    """Calls the Cloudera AI model endpoint if configured, otherwise scores locally with the same code."""
    ep = CFG["model_endpoint"]
    if ep.get("url") and ep.get("access_key"):
        import requests
        headers = {"Authorization": f"Bearer {ep['api_key']}"} if ep.get("api_key") else {}
        r = requests.post(ep["url"], json={"accessKey": ep["access_key"], "request": {"account_id": account_id}},
                          headers=headers, timeout=30, verify=CFG["trino"].get("verify", True))
        r.raise_for_status()
        out = r.json().get("response", r.json())
        out["served_by"] = "Cloudera AI model endpoint"
        return out
    sys.path.insert(0, str(ROOT / "model"))
    import predict  # noqa: E402  (model/predict.py)
    out = predict.predict({"account_id": account_id})
    out["served_by"] = "local scorer (set MODEL_ENDPOINT_URL to use the endpoint)"
    return out


# ------------------------------------------------------------------ case actions
def record_action(account_id: str, action: str, notes: str = "", alert_id: str | None = None,
                  str_narrative: str | None = None):
    tc = trino()
    tc.insert_df("case_actions", pd.DataFrame([dict(
        action_id=f"ACT-{uuid.uuid4().hex[:10].upper()}", alert_id=alert_id, account_id=account_id,
        action_type=action, action_by=st.session_state.get("analyst"), action_ts=pd.Timestamp.now(tz="Asia/Kolkata"),
        notes=notes, str_narrative=str_narrative)]))
    now = "current_timestamp"
    if action in ("CONFIRM_MULE", "FALSE_POSITIVE"):
        tc.insert_df("mule_labels", pd.DataFrame([dict(
            account_id=account_id, label=1 if action == "CONFIRM_MULE" else 0,
            label_ts=pd.Timestamp.now(tz="Asia/Kolkata"), label_source="INVESTIGATOR_FEEDBACK",
            confirmed_by=st.session_state.get("analyst"), label_date=pd.Timestamp.now(tz="Asia/Kolkata").date())]))
        status = "CLOSED_MULE" if action == "CONFIRM_MULE" else "CLOSED_FALSE_POSITIVE"
        tc.execute(f"UPDATE {tc.fq('alerts')} SET status = '{status}', updated_ts = {now} "
                   f"WHERE account_id = '{account_id}' AND status IN ('OPEN', 'IN_REVIEW')")
    elif action in ("LIEN_MARKED", "DEBIT_FREEZE"):
        tc.execute(f"UPDATE {tc.fq('accounts')} SET account_status = '{action if action == 'LIEN_MARKED' else 'FROZEN'}' "
                   f"WHERE account_id = '{account_id}'")
    st.cache_data.clear()


# ------------------------------------------------------------------ graph rendering
def render_pyvis(nodes: list[dict], edges: list[dict], height: int = 640, hierarchical: bool = False):
    from pyvis.network import Network
    import streamlit.components.v1 as components

    net = Network(height=f"{height}px", width="100%", directed=True, bgcolor="#ffffff", font_color="#212529",
                  cdn_resources="in_line")
    for n in nodes:
        net.add_node(n["id"], **{k: v for k, v in n.items() if k != "id"})
    for e in edges:
        net.add_edge(e["source"], e["target"], **{k: v for k, v in e.items() if k not in ("source", "target")})
    if hierarchical:
        net.set_options(json.dumps({
            "layout": {"hierarchical": {"enabled": True, "direction": "LR", "sortMethod": "directed",
                                        "levelSeparation": 220, "nodeSpacing": 90}},
            "physics": {"enabled": False}, "edges": {"smooth": {"type": "cubicBezier"}, "arrows": {"to": {"scaleFactor": 0.6}}}}))
    else:
        net.set_options(json.dumps({
            "physics": {"barnesHut": {"gravitationalConstant": -9000, "springLength": 140}, "stabilization": {"iterations": 150}},
            "edges": {"smooth": False, "arrows": {"to": {"scaleFactor": 0.5}}},
            "interaction": {"hover": True, "navigationButtons": True}}))
    components.html(net.generate_html(), height=height + 20, scrolling=False)


def to_ist(s: pd.Series) -> pd.Series:
    """Trino returns timestamp-with-time-zone values; show them as naive IST for charts and tables."""
    s = pd.to_datetime(s)
    return s.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None) if s.dt.tz is not None else s


def inr(x) -> str:
    x = float(x or 0)
    if x >= 1e7:
        return f"₹{x / 1e7:,.2f} Cr"
    if x >= 1e5:
        return f"₹{x / 1e5:,.2f} L"
    return f"₹{x:,.0f}"
