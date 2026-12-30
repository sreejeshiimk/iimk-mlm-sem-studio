"""Publication-style (greyscale, APA-friendly) figures. Every function returns a matplotlib Figure."""
from __future__ import annotations

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from scipy import stats  # noqa: E402

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 10.5, "axes.titlesize": 11, "axes.titleweight": "bold", "axes.labelsize": 10.5,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#333333", "axes.grid": True, "grid.color": "#e5e5e5",
    "grid.linewidth": 0.6, "axes.axisbelow": True, "legend.frameon": False, "figure.dpi": 110, "savefig.dpi": 300,
})


def short(lbl: str) -> str:
    for suf in [" (centred within group)", " (grand-mean centred)"]:
        lbl = lbl.replace(suf, "")
    return lbl


def fig_variance(R):
    n = R["null"]
    fig, ax = plt.subplots(figsize=(6.5, 1.7), layout="constrained")
    ax.barh([0], [n["tau00"]], color="#3a3a3a")
    ax.barh([0], [n["sigma2"]], left=[n["tau00"]], color="#b5b5b5")
    tot = n["tau00"] + n["sigma2"]
    ax.text(n["tau00"] / 2, 0, f"Between groups\nτ₀₀ = {n['tau00']:.2f} ({100 * n['icc']:.1f}%)", ha="center", va="center", color="white", fontsize=9.5, fontweight="bold")
    ax.text(n["tau00"] + n["sigma2"] / 2, 0, f"Within groups\nσ² = {n['sigma2']:.2f} ({100 * (1 - n['icc']):.1f}%)", ha="center", va="center", color="black", fontsize=9.5, fontweight="bold")
    ax.set(xlim=(0, tot), yticks=[], xlabel="Variance of the outcome (null model)")
    ax.grid(False)
    return fig


def fig_caterpillar(R):
    eb = R["null"]["eb"].sort_values("eb").reset_index(drop=True)
    g00 = R["null"]["g00"]
    fig, ax = plt.subplots(figsize=(6.5, 3.0), layout="constrained")
    col = np.where(eb.distinct, "#1a1a1a", "#c4c4c4")
    ax.vlines(eb.index, eb.lo, eb.hi, color=col, lw=1.1)
    ax.scatter(eb.index, eb.eb, color=np.where(eb.distinct, "#000000", "#8c8c8c"), s=8, zorder=3)
    ax.axhline(g00, color="black", ls="--", lw=1.1)
    ax.set(xticks=[], xlabel="Groups ordered by empirical-Bayes estimate (dark: 95% interval excludes the grand mean)", ylabel="Group mean (EB) ± 95%")
    return fig


def fig_rwg(entry):
    rw = entry["rwg_table"].rwg.dropna()
    fig, ax = plt.subplots(figsize=(5.2, 2.8), layout="constrained")
    ax.hist(rw, bins=np.linspace(0, 1, 26), color="#8c8c8c", edgecolor="white")
    ax.axvline(.70, color="black", ls="--", lw=1.2)
    ax.axvline(rw.median(), color="black", lw=1.8)
    ax.text(.69, ax.get_ylim()[1] * .9, ".70", ha="right", fontsize=9)
    ax.text(rw.median() - .01, ax.get_ylim()[1] * .75, f"median\n{rw.median():.2f}", ha="right", fontsize=9)
    ax.set(xlabel="r_wg(J) per group" if entry.get("multi_item") else "r_wg per group", ylabel="Number of groups", title=entry["label"])
    return fig


def fig_random_slopes(eng, R, term):
    m = R["models"]["M3"]
    res = m["result"]
    g = m["table"].set_index("term").b[term]
    re = res.random_effects
    slopes = []
    for k, v in re.items():
        names = list(v.index)
        if term in names:
            slopes.append(g + float(v[term]))
        elif f"slope_{term}" in names:
            slopes.append(g + float(v[f"slope_{term}"]))
        else:
            slopes.append(g + float(v.iloc[1]) if len(v) > 1 else g)
    sd = eng.D[term].std()
    x = np.array([-1.5 * sd, 1.5 * sd])
    fig, ax = plt.subplots(1, 2, figsize=(6.5, 2.9), layout="constrained")
    for s in slopes:
        ax[0].plot(x, s * x, color="#9a9a9a", lw=0.7, alpha=.7)
    ax[0].plot(x, g * x, color="black", lw=2.4, ls="--", label=f"average slope = {g:.2f}")
    ax[0].set(xlabel=short(eng.lab[term]), ylabel="Predicted deviation in outcome", title="Group-specific slopes (EB)")
    ax[0].legend(loc="upper left", fontsize=8.5)
    ax[1].hist(slopes, bins=25, color="#5a5a5a", edgecolor="white")
    ax[1].axvline(g, color="black", ls="--", lw=1.4)
    ax[1].set(xlabel="Slope", ylabel="Number of groups", title="Distribution of slopes")
    return fig


def fig_cross(eng, R, pr):
    if pr.get("cat"):
        return _fig_cross_cat(eng, R, pr)
    res = R["models"]["M4"]["result"]
    fe = res.fe_params
    x = np.linspace(-2 * eng.D[pr["x"]].std(), 2 * eng.D[pr["x"]].std(), 40)
    fig, ax = plt.subplots(1, 2, figsize=(6.8, 3.0), layout="constrained")
    off = pr["w_offset"]
    for p, ls in zip(pr["simple"], [":", "--", "-"]):
        wc = p["w_raw"] - off
        y = fe["Intercept"] + fe[pr["w"]] * wc + p["slope"] * x
        ax[0].plot(x, y, color="black", ls=ls, lw=2, label=f"{p['level']}: slope {p['slope']:.2f}")
    ax[0].set(xlabel=short(eng.lab[pr["x"]]), ylabel="Predicted outcome", title=f"Simple slopes by {pr['w_label']}")
    ax[0].legend(loc="upper left", fontsize=8)
    z = stats.norm.ppf(1 - eng.cfg.alpha / 2)
    ax[1].fill_between(pr["grid"], pr["slope"] - z * pr["se"], pr["slope"] + z * pr["se"], color="#cfcfcf")
    ax[1].plot(pr["grid"], pr["slope"], color="black", lw=2)
    ax[1].axhline(0, color="black", lw=0.8)
    for r in pr["jn"]:
        if pr["grid"].min() <= r <= pr["grid"].max():
            ax[1].axvline(r, color="black", ls="--", lw=1)
            ax[1].text(r, ax[1].get_ylim()[1] * .92, f" {r:.2f}", fontsize=8.5, va="top")
    ax[1].set(xlabel=pr["w_label"], ylabel=f"Slope of {pr['x_label']}", title="Johnson–Neyman plot (95% CI)")
    return fig


def _fig_cross_cat(eng, R, pr):
    """Categorical moderator: predicted lines per category (left) and simple slopes with CIs (right)."""
    res = R["models"]["M4"]["result"]
    fe = res.fe_params
    sdx = eng.D[pr["x"]].std()
    x = np.linspace(-2 * sdx, 2 * sdx, 40)
    styles = ["-", "--", ":", "-.", (0, (5, 1)), (0, (1, 1))]
    fig, ax = plt.subplots(1, 2, figsize=(6.8, 3.0), layout="constrained")
    for k, p in enumerate(pr["simple"]):
        icpt = fe["Intercept"]
        if k > 0:
            icpt += fe[pr["items"][k - 1]["w"]]
        ax[0].plot(x, icpt + p["slope"] * x, color="black", ls=styles[k % len(styles)], lw=2, label=f"{p['level']}: slope {p['slope']:.2f}")
    ax[0].set(xlabel=short(eng.lab[pr["x"]]), ylabel="Predicted outcome", title=f"Slopes by {pr['w_label']}")
    ax[0].legend(loc="upper left", fontsize=7.5)
    z = stats.norm.ppf(1 - eng.cfg.alpha / 2)
    yy = np.arange(len(pr["simple"]))[::-1]
    for yv, p in zip(yy, pr["simple"]):
        ax[1].errorbar(p["slope"], yv, xerr=z * p["se"], fmt="o", color="black", ecolor="#555555", capsize=4, ms=6)
    ax[1].axvline(0, color="black", lw=0.8, ls="--")
    ax[1].set_yticks(yy, [p["level"] for p in pr["simple"]])
    ax[1].set_ylim(-0.7, len(yy) - 0.3)
    ax[1].set(xlabel=f"Slope of {pr['x_label']}", title=f"Simple slopes ({int(round((1 - eng.cfg.alpha) * 100))}% CI)")
    return fig


def fig_coef(eng, R, key):
    tab = R["models"][key]["table"]
    tab = tab[tab.term != "Intercept"].iloc[::-1]
    fig, ax = plt.subplots(figsize=(6.5, 0.38 * len(tab) + 1.0), layout="constrained")
    y = np.arange(len(tab))
    ax.errorbar(tab.b, y, xerr=[tab.b - tab.lo, tab.hi - tab.b], fmt="o", color="black", ecolor="#555555", capsize=3, ms=5)
    ax.axvline(0, color="black", lw=0.8, ls="--")
    ax.set_yticks(y, [short(l) for l in tab.label])
    ax.set(xlabel=f"Unstandardised coefficient with {int(round((1 - eng.cfg.alpha) * 100))}% CI", title=f"Fixed effects, Model {key[1:]}")
    return fig


def fig_diagnostics(eng, R):
    A = R["assumptions"]
    re = A["re"]
    ncol = 2 + min(re.shape[1], 2)
    fig, ax = plt.subplots(1, ncol, figsize=(3.0 * ncol, 2.9), layout="constrained")
    ax[0].scatter(A["fitted"], A["resid"], s=5, color="#8c8c8c")
    ax[0].axhline(0, color="black", lw=1)
    try:
        import statsmodels.api as sm
        lw = sm.nonparametric.lowess(A["resid"], A["fitted"], frac=0.3)
        ax[0].plot(lw[:, 0], lw[:, 1], color="black", lw=1.6, ls="--")
    except Exception:  # noqa: BLE001
        pass
    ax[0].set(title="Residuals vs fitted", xlabel="Fitted value", ylabel="Level-1 residual")
    (osm, osr), (s_, i_, _) = stats.probplot(A["resid"])
    ax[1].scatter(osm, osr, s=5, color="#555555")
    ax[1].plot(osm, i_ + s_ * osm, color="black", ls="--", lw=1.2)
    ax[1].set(title="Q-Q: Level-1 residuals", xlabel="Normal quantiles", ylabel="Observed")
    for k, col in enumerate(list(re.columns)[: ncol - 2]):
        (osm, osr), (s_, i_, _) = stats.probplot(re[col].values)
        ax[2 + k].scatter(osm, osr, s=12, color="#333333")
        ax[2 + k].plot(osm, i_ + s_ * osm, color="black", ls="--", lw=1.2)
        nm = "intercepts" if col in ("Intercept", "Group") else "slopes"
        ax[2 + k].set(title=f"Q-Q: random {nm}", xlabel="Normal quantiles", ylabel="EB estimate")
    return fig


def fig_linearity(eng, R):
    lin = R["assumptions"]["lin"]
    if not lin:
        return None
    k = len(lin)
    ncol = min(k, 3)
    nrow = int(np.ceil(k / ncol))
    fig, axs = plt.subplots(nrow, ncol, figsize=(3.0 * ncol, 2.6 * nrow), layout="constrained", squeeze=False)
    import statsmodels.api as sm
    for a, (lab, (x, r)) in zip(axs.flat, lin.items()):
        a.scatter(x, r, s=4, color="#9a9a9a")
        lw = sm.nonparametric.lowess(r, x, frac=0.4)
        a.plot(lw[:, 0], lw[:, 1], color="black", lw=1.6)
        a.axhline(0, color="black", lw=0.8, ls="--")
        a.set(xlabel=short(lab), ylabel="Residual")
    for a in list(axs.flat)[k:]:
        a.axis("off")
    return fig


def to_png(fig) -> bytes:
    import io
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buf.getvalue()
