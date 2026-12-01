"""Iceberg Feature Store - registry, lineage, snapshots, time travel, drift, model audit."""
import altair as alt
import pandas as pd
import streamlit as st

from common import fq, page, q, trino
from mulehunter.feature_store import IcebergFeatureStore, psi

page("Iceberg Feature Store", "🧊")
st.markdown("<p class='mh-sub'>No separate feature-store product: Iceberg tables + Trino give registry, offline & "
            "online stores, point-in-time joins, snapshot lineage and time travel.</p>", unsafe_allow_html=True)
tc = trino()
fs = IcebergFeatureStore(tc)
tab_reg, tab_lin, tab_tt, tab_drift, tab_audit = st.tabs(
    ["📚 Registry", "🧾 Materialisation lineage", "⏳ Time travel", "📈 Drift (PSI)", "🏛️ Model audit"])

with tab_reg:
    reg = q(f"SELECT feature_group, feature_name, dtype, typology, description, reason_template, definition_hash "
            f"FROM {fq('fs_feature_registry')} ORDER BY feature_group, feature_name")
    c1, c2, c3 = st.columns(3)
    c1.metric("Features", len(reg))
    c2.metric("Feature groups", reg.feature_group.nunique())
    c3.metric("Mule typologies covered", reg.typology.nunique())
    g = st.multiselect("Group", sorted(reg.feature_group.unique()))
    st.dataframe(reg[reg.feature_group.isin(g)] if g else reg, use_container_width=True, hide_index=True, height=460)

with tab_lin:
    log = q(f"SELECT feature_group, as_of_date, snapshot_id, row_count, dq_status, definition_hash, duration_sec, "
            f"materialized_at, materialized_by FROM {fq('fs_materialization_log')} ORDER BY materialized_at DESC")
    st.altair_chart(alt.Chart(log).mark_circle(size=120).encode(
        x=alt.X("as_of_date:T", title="as_of_date"), y=alt.Y("feature_group:N", title=None),
        color=alt.Color("dq_status:N", scale=alt.Scale(domain=["PASSED", "FAILED"], range=["#2f9e44", "#c92a2a"])),
        tooltip=["feature_group", "as_of_date:T", "snapshot_id", "row_count", "dq_status"]).properties(height=200),
        use_container_width=True)
    st.dataframe(log, use_container_width=True, hide_index=True, height=300)
    grp = st.selectbox("Iceberg snapshots of table", list(fs.groups), key="snapgrp")
    st.dataframe(tc.snapshots(fs.table_of(grp)), use_container_width=True, hide_index=True)

with tab_tt:
    grp = st.selectbox("Feature group", list(fs.groups), key="ttgrp")
    snaps = tc.snapshots(fs.table_of(grp))
    acc = st.text_input("Account", st.session_state.get("account_id", ""))
    if len(snaps) >= 1 and acc:
        sids = snaps.snapshot_id.astype(str).tolist()
        c1, c2 = st.columns(2)
        a = c1.selectbox("Snapshot A", sids, index=0)
        b = c2.selectbox("Snapshot B", sids, index=len(sids) - 1)
        da = fs.read_at_snapshot(grp, int(a), f"account_id = '{acc}'").assign(snapshot=a)
        db = fs.read_at_snapshot(grp, int(b), f"account_id = '{acc}'").assign(snapshot=b)
        st.caption(f"`SELECT * FROM {fs.table_of(grp)} FOR VERSION AS OF <snapshot>` - rows per as_of_date visible "
                   "in each snapshot")
        st.dataframe(pd.concat([da, db]).sort_values(["as_of_date", "snapshot"]), use_container_width=True,
                     hide_index=True)

with tab_drift:
    grp = st.selectbox("Feature group", list(fs.groups), key="dgrp")
    dates = fs.materialized_dates(grp)
    if len(dates) >= 2:
        c1, c2 = st.columns(2)
        d1 = c1.selectbox("Reference as_of", dates, index=0)
        d2 = c2.selectbox("Current as_of", dates, index=len(dates) - 1)
        rep = fs.drift_report(grp, d1, d2)
        st.altair_chart(alt.Chart(rep).mark_bar().encode(
            y=alt.Y("feature:N", sort="-x", title=None), x=alt.X("psi:Q", title="Population Stability Index"),
            color=alt.Color("status:N", scale=alt.Scale(domain=["OK", "WARN", "ALERT"],
                                                        range=["#2f9e44", "#f59f00", "#c92a2a"])),
            tooltip=["feature", "psi", "mean_a", "mean_b", "typology"]).properties(height=22 * len(rep) + 40),
            use_container_width=True)

with tab_audit:
    audit = q(f"SELECT model_name, model_version, mlflow_run_id, training_set_id, feature_snapshots, iceberg_tag, "
              f"metrics, registered_at, registered_by FROM {fq('model_audit')} ORDER BY registered_at DESC")
    st.dataframe(audit, use_container_width=True, hide_index=True)
    st.caption("Each model version points at the exact Iceberg snapshots it was trained on. CDE job "
               "mh-03-tag-model turns them into named Iceberg tags that survive snapshot expiry.")
