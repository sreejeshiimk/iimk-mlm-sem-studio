import numpy as np
import pandas as pd
import streamlit as st

from mlm_engine.core import build_scale
from iimk_platform.project import read_table
from iimk_platform.ui.common import download_df, numeric_cols, project, teach, teaching


def _profile(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for c in df.columns:
        s = df[c]
        num = pd.api.types.is_numeric_dtype(s)
        rows.append({"Variable": c, "Type": "numeric" if num else "text/category", "Missing": int(s.isna().sum()),
                     "Missing %": round(100 * s.isna().mean(), 1), "Distinct": int(s.nunique(dropna=True)),
                     "Min": s.min() if num else "", "Max": s.max() if num else "", "Mean": round(s.mean(), 3) if num else "",
                     "SD": round(s.std(), 3) if num else ""})
    return pd.DataFrame(rows)


def _quality(df: pd.DataFrame, cluster: str | None) -> list[str]:
    flags = []
    for c in df.columns:
        s = df[c]
        if s.nunique(dropna=True) <= 1:
            flags.append(f"`{c}` is constant (no variation): it cannot be used as a predictor.")
        if s.isna().mean() > .2:
            flags.append(f"`{c}` is missing for {100 * s.isna().mean():.0f}% of rows.")
        if pd.api.types.is_numeric_dtype(s) and s.nunique() > 10 and s.std() > 0:
            z = (s - s.mean()) / s.std()
            n = int((z.abs() > 3.29).sum())
            if n:
                flags.append(f"`{c}` has {n} value(s) more than 3.29 SD from the mean (possible outliers; nothing was changed).")
        if not pd.api.types.is_numeric_dtype(s) and 1 < s.nunique() <= 30:
            small = s.value_counts()
            small = small[small < 5]
            if len(small):
                flags.append(f"`{c}` has sparse categories (< 5 cases): {', '.join(map(str, small.index[:5]))}.")
    num = df[numeric_cols(df)]
    if num.shape[1] > 1:
        cm = num.corr().abs()
        hi = [(a, b, cm.loc[a, b]) for i, a in enumerate(cm.columns) for b in cm.columns[i + 1:] if cm.loc[a, b] > .9]
        for a, b, r in hi[:10]:
            flags.append(f"`{a}` and `{b}` correlate {r:.2f}: using both as predictors would be highly collinear.")
    return flags


def _hierarchy(df: pd.DataFrame, cl: str):
    g = df[cl]
    miss = int(g.isna().sum())
    sizes = g.value_counts()
    c = st.columns(5)
    c[0].metric("Clusters (J)", f"{len(sizes):,}")
    c[1].metric("Smallest", int(sizes.min()))
    c[2].metric("Median size", int(sizes.median()))
    c[3].metric("Largest", int(sizes.max()))
    c[4].metric("Singletons", int((sizes == 1).sum()))
    if miss:
        st.warning(f"{miss} rows have no value for `{cl}`; they cannot be assigned to a cluster and will be excluded from multilevel analyses.")
    if len(sizes) < 30:
        st.warning(f"Only {len(sizes)} clusters: Level-2 effects and variance components will be imprecise (30–50+ clusters are commonly recommended).")
    st.bar_chart(sizes.value_counts().sort_index().rename("number of clusters"), x_label="cluster size", y_label="clusters")
    rows = []
    for v in numeric_cols(df):
        if v == cl:
            continue
        d = df[[v, cl]].dropna()
        if d[v].nunique() < 2:
            continue
        gm = d.groupby(cl)[v]
        within = gm.transform(lambda s: s - s.mean()).var()
        k = gm.size()
        n = len(d); J = len(k)
        if J < 2:
            continue
        msb = (gm.mean().sub(d[v].mean()).pow(2) * k).sum() / (J - 1)
        msw = (gm.transform(lambda s: s - s.mean()) ** 2).sum() / (n - J) if n > J else np.nan
        n0 = (n - (k ** 2).sum() / n) / (J - 1)
        icc = (msb - msw) / (msb + (n0 - 1) * msw) if msw and np.isfinite(msw) else np.nan
        rows.append({"Variable": v, "Varies within clusters": "yes" if within > 1e-12 else "no (Level-2 variable)",
                     "ICC(1)": round(float(icc), 3) if np.isfinite(icc) else None})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("ICC(1) from one-way ANOVA: the share of a variable's variance that lies between clusters. Variables that do not vary within clusters are Level-2 variables.")


def page():
    st.title("Data")
    p = project()
    teach("Upload one row per individual (Level 1) with a column identifying the cluster (Level 2). Group-level data can be a "
          "separate file, merged here. The original upload is never changed: every transformation creates a new, logged dataset version.")
    t1, t2, t3, t4 = st.tabs(["1 · Import", "2 · Roles and hierarchy", "3 · Transform", "4 · Versions and log"])

    with t1:
        up = st.file_uploader("Level-1 data (CSV, TSV, Excel, SPSS .sav, Stata .dta)", type=["csv", "tsv", "txt", "xlsx", "xlsm", "xls", "sav", "dta"], key="up1")
        if up is not None:
            try:
                df0, sheets = read_table(up.name, up.getvalue())
                sheet = None
                if sheets and len(sheets) > 1:
                    sheet = st.selectbox("Sheet", sheets, key="sh1")
                    df0, _ = read_table(up.name, up.getvalue(), sheet)
                st.caption(f"{len(df0):,} rows × {df0.shape[1]} columns")
                st.dataframe(df0.head(8), hide_index=True, width="stretch")
                if st.button("Use this file as the original data", type="primary"):
                    p.set_original(df0, up.name + (f" [{sheet}]" if sheet else ""))
                    p.source_names = [up.name]
                    p.cluster = None
                    st.success("Loaded. The original is stored unchanged as version 0.")
            except Exception as e:  # noqa: BLE001
                st.error(f"The file could not be read: {e}")
        if p.data is not None:
            st.divider()
            st.markdown("**Optional: merge a Level-2 (group) file**")
            up2 = st.file_uploader("Level-2 data", type=["csv", "tsv", "txt", "xlsx", "xlsm", "xls"], key="up2")
            if up2 is not None:
                try:
                    l2, sh2 = read_table(up2.name, up2.getvalue())
                    s2 = None
                    if sh2 and len(sh2) > 1:
                        s2 = st.selectbox("Sheet", sh2, key="sh2")
                        l2, _ = read_table(up2.name, up2.getvalue(), s2)
                    k2 = st.selectbox("Key column in the Level-2 file", list(l2.columns), key="k2")
                    k1 = st.selectbox("Matching column in the Level-1 data", list(p.data.columns),
                                      index=list(p.data.columns).index(k2) if k2 in p.data.columns else 0, key="k1")
                    dup = int(l2[k2].duplicated().sum())
                    matched = p.data[k1].isin(l2[k2]).sum()
                    st.caption(f"{len(l2)} rows; {dup} duplicated keys; {matched:,} of {len(p.data):,} Level-1 rows have a match.")
                    if dup:
                        st.error("The key is not unique in the Level-2 file: fix the file before merging.")
                    elif st.button("Merge (many-to-one)"):
                        add = l2.rename(columns={k2: k1}) if k2 != k1 else l2
                        clash = [c for c in add.columns if c in p.data.columns and c != k1]
                        if clash:
                            st.error(f"Columns exist in both files: {', '.join(clash)}. Rename them first.")
                        else:
                            p.derive(p.data.merge(add, on=k1, how="left", validate="many_to_one"), "merge",
                                     f"Level-2 file {up2.name}{f' [{s2}]' if s2 else ''} merged on {k1} (many-to-one); {len(p.data) - matched} unmatched rows")
                            p.source_names.append(up2.name)
                            st.success("Merged as a new dataset version.")
                except Exception as e:  # noqa: BLE001
                    st.error(f"The file could not be read: {e}")
            st.divider()
            st.markdown("**Variable profile**")
            st.dataframe(_profile(p.data), hide_index=True, width="stretch")
            fl = _quality(p.data, p.cluster)
            if fl:
                with st.expander(f"Data-quality flags ({len(fl)}) — shown for your judgement; nothing is changed automatically", expanded=teaching()):
                    for f in fl:
                        st.markdown("• " + f)

    with t2:
        if p.data is None:
            st.info("Import data first.")
        else:
            df = p.data
            cand = [c for c in df.columns if 1 < df[c].nunique() < len(df) * 0.6]
            guess = next((c for c in cand if any(w in c.lower() for w in ("cluster", "group", "class", "branch", "team", "school", "org", "firm", "_id", "id"))), None)
            idx = list(df.columns).index(p.cluster) if p.cluster in df.columns else (list(df.columns).index(guess) if guess else 0)
            cl = st.selectbox("Level-2 cluster identifier (you must confirm)", list(df.columns), index=idx,
                              help="The column that says which cluster (team, branch, classroom…) each row belongs to.")
            if guess and not p.cluster:
                st.caption(f"Suggested from the column names and values: `{guess}`. Please confirm or change it.")
            if st.button("Confirm cluster identifier"):
                p.cluster = cl
                st.success(f"Cluster identifier set to `{cl}`.")
            idc = st.selectbox("Level-1 identifier (optional, checked for uniqueness)", ["(none)"] + list(df.columns))
            if idc != "(none)":
                d = int(df[idc].duplicated().sum())
                (st.success if d == 0 else st.error)(f"`{idc}`: {d} duplicated values.")
            st.divider()
            _hierarchy(df, cl)

    with t3:
        if p.data is None:
            st.info("Import data first.")
        else:
            df = p.data
            op = st.radio("Transformation", ["Reverse-code items", "Composite score (mean of items)", "Dummy code a category", "Recode to a binary indicator",
                                             "Log transform", "Standardise (z)", "Centre (grand mean or group mean)",
                                             "Product (interaction) term"], horizontal=False)
            nums = numeric_cols(df)
            new = None
            if op == "Reverse-code items":
                items = st.multiselect("Items", nums)
                lo = st.number_input("Lowest scale point", value=1.0)
                hi = st.number_input("Highest scale point", value=float(max([df[i].max() for i in items], default=5)))
                suf = st.text_input("Suffix for the new columns", "r")
                if items and st.button("Create reverse-coded columns"):
                    out = [df[i].dropna()[(df[i].dropna() < lo) | (df[i].dropna() > hi)] for i in items]
                    if any(len(o) for o in out):
                        st.error("Some values lie outside the stated scale range; check the range.")
                    else:
                        d2 = df.copy()
                        for i in items:
                            d2[f"{i}{suf}"] = (lo + hi) - d2[i]
                        new = (d2, "reverse code", ", ".join(f"{i}{suf}" for i in items), " ; ".join(f"{i}{suf} = {lo + hi:g} − {i}" for i in items))
            elif op == "Composite score (mean of items)":
                name = st.text_input("Name of the composite", "Scale")
                items = st.multiselect("Items (reverse-code first where needed)", nums)
                k = st.number_input("Minimum items answered", 1, max(1, len(items)), max(1, int(np.ceil(0.8 * max(1, len(items))))))
                if len(items) >= 2:
                    score, info = build_scale(df, items, [], float(np.nanmin(df[items].values)), float(np.nanmax(df[items].values)), int(k), "mean")
                    st.metric("Cronbach's α", f"{info['alpha']:.3f}")
                    st.dataframe(pd.DataFrame({"Item": list(info["item_total"]), "Item–total r": [round(v, 3) for v in info["item_total"].values()],
                                               "α if deleted": [round(info["alpha_if_deleted"][i], 3) if i in info["alpha_if_deleted"] else None for i in info["item_total"]]}), hide_index=True)
                    if any(v < .3 for v in info["item_total"].values()):
                        st.warning("An item–total correlation is below .30: check for an item that should be reverse-coded.")
                    if name in df.columns:
                        st.error("A column with this name exists.")
                    elif st.button("Create composite"):
                        d2 = df.copy(); d2[name] = score
                        new = (d2, "composite", f"{name} = mean of {', '.join(items)} (≥ {int(k)} items answered); α = {info['alpha']:.3f}", f"{name} = mean({', '.join(items)})")
            elif op == "Dummy code a category":
                cats = [c for c in df.columns if df[c].nunique() <= 30]
                v = st.selectbox("Categorical variable", cats)
                if v:
                    levels = sorted(df[v].dropna().unique().tolist(), key=str)
                    ref = st.selectbox("Reference category (coded 0 in every dummy)", levels)
                    if st.button("Create dummies"):
                        d2 = df.copy(); made = []
                        for lv in levels:
                            if lv == ref:
                                continue
                            nm = f"{v}_{str(lv).replace(' ', '_').replace('-', '_')}"
                            d2[nm] = np.where(d2[v].isna(), np.nan, (d2[v] == lv).astype(float)); made.append(nm)
                        new = (d2, "dummy code", f"{', '.join(made)} (reference: {ref})", f"{v}: reference {ref}")
            elif op == "Recode to a binary indicator":
                v = st.selectbox("Variable", nums, key="binv")
                if v:
                    rule = st.selectbox("1 if the value is", [">=", ">", "<=", "<", "=="], key="binr")
                    thr = st.number_input("Threshold", value=float(df[v].median()), key="bint")
                    nm = st.text_input("New variable name", f"{v}_bin", key="binn")
                    if nm in df.columns:
                        st.error("A column with this name exists.")
                    elif st.button("Create indicator"):
                        ops = {">=": df[v] >= thr, ">": df[v] > thr, "<=": df[v] <= thr, "<": df[v] < thr, "==": df[v] == thr}
                        d2 = df.copy(); d2[nm] = np.where(df[v].isna(), np.nan, ops[rule].astype(float))
                        new = (d2, "recode", f"{nm} = 1 if {v} {rule} {thr:g}, else 0 (missing stays missing)", f"{nm} = [{v} {rule} {thr:g}]")
            elif op == "Log transform":
                v = st.selectbox("Variable", nums)
                plus1 = st.checkbox("Use log(x + 1) (for counts with zeros)")
                if v:
                    bad = int((df[v] <= (-1 if plus1 else 0)).sum())
                    if bad:
                        st.error(f"{bad} values are not valid for this log transform.")
                    elif st.button("Create log variable"):
                        d2 = df.copy(); nm = f"log_{v}"
                        d2[nm] = np.log1p(d2[v]) if plus1 else np.log(d2[v])
                        new = (d2, "log transform", nm, f"{nm} = {'log(1 + ' + v + ')' if plus1 else 'log(' + v + ')'}")
            elif op == "Standardise (z)":
                v = st.selectbox("Variable", nums)
                if v and st.button("Create z-score"):
                    d2 = df.copy(); nm = f"z_{v}"
                    d2[nm] = (d2[v] - d2[v].mean()) / d2[v].std()
                    new = (d2, "standardise", nm, f"{nm} = ({v} − {df[v].mean():.4g}) / {df[v].std():.4g}")
            elif op == "Product (interaction) term":
                teach("A product term carries an interaction (moderation). Centre both variables first so that their main effects are "
                      "interpretable at the average of the other variable; for two Level-2 variables, centre over clusters.")
                a1 = st.selectbox("First variable (e.g. the centred predictor)", nums, key="pr1")
                a2 = st.selectbox("Second variable (e.g. the centred moderator)", [n for n in nums if n != a1], key="pr2")
                nm = st.text_input("New variable name", f"{a1}x{a2}" if a1 and a2 else "", key="prn")
                if a1 and a2:
                    if nm in df.columns:
                        st.error("A column with this name exists.")
                    elif not nm or not nm.replace("_", "a").replace(".", "a").isalnum() or not nm[0].isalpha():
                        st.error("Use letters, digits, _ and . only, starting with a letter.")
                    elif st.button("Create product term"):
                        d2 = df.copy(); d2[nm] = d2[a1] * d2[a2]
                        new = (d2, "product term", nm, f"{nm} = {a1} × {a2}")
            else:
                v = st.selectbox("Variable", nums)
                how = st.radio("Centring", ["Grand-mean centred", "Group-mean centred (within-cluster deviation)", "Cluster mean (Level-2 aggregate)",
                                            "Centred over clusters (Level-2 variable: each cluster counted once)"])
                if how != "Grand-mean centred" and not p.cluster:
                    st.warning("Confirm the cluster identifier on tab 2 first.")
                elif v and st.button("Create variable"):
                    d2 = df.copy()
                    if how.startswith("Grand"):
                        nm = f"{v}_gmc"; d2[nm] = d2[v] - d2[v].mean(); f = f"{nm} = {v} − {df[v].mean():.4g}"
                    elif how.startswith("Group"):
                        nm = f"{v}_cwc"; d2[nm] = d2[v] - d2.groupby(p.cluster)[v].transform("mean"); f = f"{nm} = {v} − mean({v} | {p.cluster})"
                    elif how.startswith("Cluster mean"):
                        nm = f"{v}_cm"; d2[nm] = d2.groupby(p.cluster)[v].transform("mean"); f = f"{nm} = mean({v} | {p.cluster})"
                    else:
                        nm = f"{v}_c"
                        varies = int((d2.groupby(p.cluster)[v].nunique(dropna=True) > 1).sum())
                        cm = d2.groupby(p.cluster)[v].first().mean()
                        d2[nm] = d2[v] - cm; f = f"{nm} = {v} − {cm:.4g} (mean over {d2[p.cluster].nunique()} clusters)"
                        if varies:
                            st.warning(f"{v} varies inside {varies} clusters, so it is not a pure Level-2 variable; the first value per cluster was used for the mean.")
                    new = (d2, "centre", nm, f)
                teach("Note: the HLM page centres predictors itself (and records it). Create centred columns here for CFA/SEM or the generalized models.")
            if new is not None:
                d2, action, detail, formula = new
                p.derive(d2, action, detail, formula)
                st.success(f"New dataset version created: {detail}")
                added = [c for c in d2.columns if c not in df.columns]
                if added:
                    st.markdown("**Raw vs transformed summary**")
                    st.dataframe(d2[added].describe().T.round(3), width="stretch")

    with t4:
        if p.data is None:
            st.info("Import data first.")
        else:
            st.dataframe(pd.DataFrame(p.log), hide_index=True, width="stretch")
            vids = [v.id for v in p.versions]
            c1, c2 = st.columns(2)
            with c1:
                back = st.selectbox("Return to an earlier version (later versions are discarded)", vids, index=len(vids) - 1)
                if back != vids[-1] and st.button("Revert"):
                    p.revert_to(back); st.rerun()
            with c2:
                download_df(p.data, f"{p.name.replace(' ', '_')}_data_v{p.current.id}.csv", "Download the current dataset (CSV)")
                st.download_button("Download the preprocessing log", p.preprocessing_log_text().encode(), file_name="preprocessing_log.txt")
            st.caption(f"Current version v{p.current.id} · SHA-256 {p.current.fingerprint}")
