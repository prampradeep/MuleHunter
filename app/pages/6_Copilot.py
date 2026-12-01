"""GenAI Copilot - natural language to Trino SQL over the governed lakehouse (read-only)."""
import altair as alt
import streamlit as st

from common import page, trino
from mulehunter import llm

page("Investigator Copilot", "🤖")
if not llm.is_configured():
    st.warning("LLM not configured. Set LLM_BASE_URL and LLM_MODEL (OpenAI-compatible, e.g. Cloudera AI Inference) "
               "and LLM_API_KEY, or let the app read the CDP JWT from /tmp/jwt.")
    st.stop()

examples = [
    "Which 10 accounts received money from the most distinct senders in the last 7 days?",
    "Show open alerts by bank and primary typology",
    "Which devices are used by accounts in more than two different banks?",
    "Total reported loss by fraud category and victim state",
    "List CRITICAL accounts opened in the last 60 days with min KYC",
]
q_text = st.text_input("Ask a question about the data", placeholder=examples[0])
st.caption("Try: " + " · ".join(f"*{e}*" for e in examples[1:4]))
if q_text:
    tc = trino()
    with st.spinner("Generating Trino SQL…"):
        sql = llm.nl_to_sql(q_text, tc)
    st.code(sql, language="sql")
    if not llm.is_safe_select(sql):
        st.error("Blocked: only single read-only SELECT statements are executed.")
        st.stop()
    with st.spinner("Running on Trino…"):
        try:
            df = tc.query_df(sql)
        except Exception as e:  # show the engine error to the analyst
            st.error(f"Trino error: {e}")
            st.stop()
    st.dataframe(df, use_container_width=True, hide_index=True)
    num = df.select_dtypes("number").columns.tolist()
    cat = [c for c in df.columns if c not in num]
    if len(df) > 1 and num and cat:
        st.altair_chart(alt.Chart(df.head(40)).mark_bar(color="#F96702").encode(
            x=alt.X(f"{cat[0]}:N", sort="-y"), y=f"{num[0]}:Q", tooltip=list(df.columns)).properties(height=300),
            use_container_width=True)
    st.caption("Queries run as your Trino user: Ranger row filters and column masks still apply.")
