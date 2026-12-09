# -*- coding: utf-8 -*-
"""Round 3 出版级图表：300 dpi PNG + 矢量 PDF，英文坐标轴（适配 Renewable Energy）。

用法:
    python code/figures_round3.py

输入:  results/round3/**
输出:  results/round3/figures/fig_r3_1..5_{png,pdf}

配色采用 Okabe–Ito 色盲友好体系；缺失/失败样本在图中以文字标注而不静默丢弃。
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

FIGDIR = "results/round3/figures"
STRATS = ["A", "B-Linear", "B-AC", "C-Rolling"]
STRAT_COLOR = {"A": "#555555", "B-Linear": "#E69F00", "B-AC": "#56B4E9",
               "C-Rolling": "#009E73", "B-TOU": "#0072B2", "B-Carbon": "#D55E00",
               "C": "#009E73"}
STRAT_LABEL = {"A": "A (fixed tasks)", "B-Linear": "B-Linear", "B-AC": "B-AC aware",
               "C-Rolling": "C bidirectional", "C": "C bidirectional",
               "B-TOU": "B-TOU", "B-Carbon": "B-Carbon"}

plt.rcParams.update({
    "font.size": 9, "axes.labelsize": 10, "axes.titlesize": 10,
    "legend.fontsize": 8, "xtick.labelsize": 8, "ytick.labelsize": 8,
    "axes.spines.top": False, "axes.spines.right": False,
    "figure.dpi": 120, "savefig.dpi": 300, "pdf.fonttype": 42, "ps.fonttype": 42,
})


def _out(name):
    common.ensure_dir(common.path(FIGDIR))
    return common.path(FIGDIR, name)


def _save(fig, name):
    png = _out(name + ".png")
    pdf = _out(name + ".pdf")
    fig.savefig(png, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)
    print("[fig] %s (.png/.pdf)" % common.relpath(png))


def _read(path):
    p = common.path(path)
    if not os.path.exists(p):
        return None
    try:
        df = pd.read_csv(p)
        return df if len(df) else None
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- Fig 1
def fig1_forecast(df, dual=None):
    if df is None:
        return
    d = df[df["variant"] == "none"].copy()
    if d.empty:
        return
    levels = sorted(d["nrmse_pct"].unique())
    fig, axes = plt.subplots(1, 3, figsize=(13.6, 3.8),
                             gridspec_kw=dict(width_ratios=[1.25, 1.05, 1.0]))
    width = 0.8 / len(STRATS)

    def _stat(v):
        v = np.asarray([x for x in v if pd.notna(x)], dtype=float)
        if not len(v):
            return np.nan, np.nan, 0
        return float(np.mean(v)), float(np.percentile(v, 90)), int((v > 1e-6).sum())

    ax = axes[0]
    for k, s in enumerate(STRATS):
        for i, lv in enumerate(levels):
            v = d[(d["nrmse_pct"] == lv) & (d["strategy"] == s)]["curtail_mwh"].values
            mean, p90, n_pos = _stat(v)
            x = i + (k - (len(STRATS) - 1) / 2.0) * width
            ax.bar(x, mean, width=width * 0.85, color=STRAT_COLOR.get(s, "#999999"),
                   edgecolor="black", lw=0.5, alpha=0.9)
            if p90 > mean:
                ax.errorbar(x, mean, yerr=[[0], [p90 - mean]], fmt="none",
                            ecolor="black", elinewidth=0.8, capsize=2)
    ax.set_xticks(range(len(levels)))
    ax.set_xticklabels(["%d%%" % lv for lv in levels])
    ax.set_xlabel("Day-ahead forecast NRMSE (capacity-normalised)")
    ax.set_ylabel("Curtailment (MWh/day)")
    ax.set_title("(a) Mean curtailment (whisker: P90) over 14 windows",
                 fontsize=9.5)
    _ymax = 0.0
    for s in STRATS:
        v = d[d["strategy"] == s]["curtail_mwh"].dropna().values
        if len(v):
            _ymax = max(_ymax, float(np.percentile(v, 90)))
    ax.set_ylim(0, _ymax * 1.32 if _ymax > 0 else 1.0)
    handles = [plt.Rectangle((0, 0), 1, 1, facecolor=STRAT_COLOR[s], alpha=0.9,
                             edgecolor="black", lw=0.5) for s in STRATS]
    ax.legend(handles, [STRAT_LABEL[s] for s in STRATS], loc="upper left", frameon=False,
              fontsize=7.5, ncol=2, columnspacing=0.8, handlelength=1.2)

    ax = axes[1]
    pairs = [("B-AC", "C-Rolling"), ("B-Linear", "C-Rolling")]
    for k, (hi, lo) in enumerate(pairs):
        for i, lv in enumerate(levels):
            a = d[(d["nrmse_pct"] == lv) & (d["strategy"] == hi)].set_index(["window_id", "seed"])["curtail_mwh"]
            b = d[(d["nrmse_pct"] == lv) & (d["strategy"] == lo)].set_index(["window_id", "seed"])["curtail_mwh"]
            diff = (a - b).dropna().values
            mean, p90, n_pos = _stat(diff)
            x = i + (k - 0.5) * 0.34
            ax.bar(x, mean, width=0.30, color=STRAT_COLOR.get(hi, "#999999"),
                   edgecolor="black", lw=0.5, alpha=0.9)
            if p90 > mean:
                ax.errorbar(x, mean, yerr=[[0], [p90 - mean]], fmt="none",
                            ecolor="black", elinewidth=0.8, capsize=2)
            ax.annotate("%.0f%%" % (100.0 * n_pos / max(len(diff), 1)),
                        xy=(x, max(mean, 0)), xytext=(0, 2), textcoords="offset points",
                        ha="center", fontsize=6.5, color="#222222",
                        bbox=dict(facecolor="white", edgecolor="none", pad=0.4))
    ax.axhline(0.0, color="black", lw=0.7, ls="--")
    ax.set_xticks(range(len(levels)))
    ax.set_xticklabels(["%d%%" % lv for lv in levels])
    ax.set_xlabel("Day-ahead forecast NRMSE")
    ax.set_ylabel("Curtailment gap (MWh/day)")
    ax.set_title("(b) Mean frozen-plan penalty vs C (label: share > 0)",
                 fontsize=9.5)
    handles = [plt.Rectangle((0, 0), 1, 1, facecolor=STRAT_COLOR["B-AC"], alpha=0.9,
                             edgecolor="black", lw=0.5),
               plt.Rectangle((0, 0), 1, 1, facecolor=STRAT_COLOR["B-Linear"], alpha=0.9,
                             edgecolor="black", lw=0.5)]
    ax.legend(handles, ["B-AC $-$ C", "B-Linear $-$ C"], loc="upper left", frameon=False,
              fontsize=7.5)
    ax.grid(axis="y", alpha=0.25, lw=0.5)

    ax = axes[2]
    if dual is not None and len(dual):
        dd = dual[dual["nrmse_pct"].astype(str) != "all"]
        w2 = 0.8 / len(STRATS)
        for k, s in enumerate(STRATS):
            g = dd[dd["strategy"] == s]
            for i, lv in enumerate(levels):
                q = g[g["nrmse_pct"].astype(str) == str(lv)]
                if q.empty:
                    continue
                val = float(q["rt_ac_feasible_rate_pct"].iloc[0])
                x = i + (k - (len(STRATS) - 1) / 2.0) * w2
                ax.bar(x, val, width=w2 * 0.85, color=STRAT_COLOR.get(s, "#999999"),
                       edgecolor="black", lw=0.5, alpha=0.9)
                ax.annotate("%.0f" % val, xy=(x, val), xytext=(0, 1.5),
                            textcoords="offset points", ha="center", fontsize=5.8,
                            rotation=90, color="black")
        ax.set_ylim(0, 108)
        ax.set_xticks(range(len(levels)))
        ax.set_xticklabels(["%d%%" % lv for lv in levels])
        ax.set_xlabel("Day-ahead forecast NRMSE")
        ax.set_ylabel("RT AC-feasible rate (%)")
        ax.set_title("(c) Samples with an AC-feasible RT dispatch", fontsize=9.5)
        ax.grid(axis="y", alpha=0.25, lw=0.5)
    else:
        ax.text(0.5, 0.5, "no dual-basis data", ha="center", va="center",
                transform=ax.transAxes)
    fig.tight_layout()
    _save(fig, "fig_r3_1_forecast_error")


# ---------------------------------------------------------------- Fig 2
def fig2_realistic(df_real, df_ees):
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.6))
    ax = axes[0]
    if df_real is not None:
        d = df_real[df_real["strategy"].isin(["A", "B-Linear", "B-AC", "C"])]
        for s in ["A", "B-Linear", "B-AC", "C"]:
            g = d[(d["scenario"] == "main") & (d["strategy"] == s)].sort_values(
                "migration_cost_usd_per_gpuh")
            if g.empty:
                continue
            ax.plot(g["migration_cost_usd_per_gpuh"], g["curtail_mwh"], marker="o", ms=4,
                    color=STRAT_COLOR.get(s, "#999999"), label=STRAT_LABEL.get(s, s))
        ax.set_xlabel("Migration cost (USD per GPU$\\cdot$h)")
        ax.set_ylabel("Curtailment (MWh/day)")
        ax.set_title("(a) Non-zero base load: migration-cost sensitivity")
        ax.legend(frameon=False)
        fail = d[d["ac_ok"] == False]  # noqa: E712
        if len(fail):
            ax.text(0.03, 0.55, "%d run(s) without AC-feasible dispatch\n(in the stressed condition)"
                    % len(fail), transform=ax.transAxes, fontsize=6.8, color="#B00020",
                    va="center", ha="left",
                    bbox=dict(facecolor="white", edgecolor="none", alpha=0.85, pad=1.5))
    else:
        ax.text(0.5, 0.5, "no data", ha="center", va="center", transform=ax.transAxes)

    ax = axes[1]
    if df_ees is not None:
        c_ref = df_ees[(df_ees["strategy"] == "C") & (df_ees["ees_mwh_total"] == 0.0)]
        c_val = float(c_ref["curtail_mwh"].iloc[0]) if len(c_ref) else 0.0
        for s, lab in (("A+EES", "A + EES"), ("B-Linear+EES", "B-Linear + EES"),
                       ("C+EES", "C + EES")):
            g = df_ees[(df_ees["strategy"] == s) & (df_ees["ac_ok"] == True)]  # noqa: E712
            g = g.sort_values("ees_mwh_total")
            if g.empty:
                continue
            ax.plot(g["ees_mwh_total"], g["curtail_mwh"], marker="s", ms=4,
                    color=STRAT_COLOR.get(s.replace("+EES", ""), "#0072B2"), label=lab)
        ax.axhline(c_val, color=STRAT_COLOR["C"], ls="--", lw=1.0,
                   label="C without storage (%.2f MWh)" % c_val)
        ax.set_xlabel("Total installed storage (MWh)")
        ax.set_ylabel("Curtailment (MWh/day)")
        ax.set_title("(b) Storage equivalence of bidirectional coupling")
        ax.legend(frameon=False, loc="upper right")
    else:
        ax.text(0.5, 0.5, "no data", ha="center", va="center", transform=ax.transAxes)
    fig.tight_layout()
    _save(fig, "fig_r3_2_realistic_ees")


# ---------------------------------------------------------------- Fig 3
def fig3_sensitivity(df):
    if df is None:
        return
    dims = [("branch_limit_scale", "Critical branch limit factor", "Branch limit factor"),
            ("migratable_share", "Migratable task share", "Migratable task share"),
            ("deadline_slack_h", "Deadline slack (h)", "Deadline slack"),
            ("re_penetration_scale", "Wind/PV penetration factor", "RE penetration")]
    fig, axes = plt.subplots(2, 2, figsize=(9.2, 6.6))
    handles, labels = [], []
    for ax, (dim, xlabel, title) in zip(axes.ravel(), dims):
        d = df[df["dim"] == dim]
        if d.empty:
            ax.text(0.5, 0.5, "no data", ha="center", va="center", transform=ax.transAxes)
            ax.set_title(title)
            continue
        for s in ["A", "B-Linear", "B-AC", "C"]:
            g = d[d["strategy"] == s].sort_values("param_value")
            if g.empty:
                continue
            ln, = ax.plot(g["param_value"], g["curtail_rate_pct"], marker="o", ms=3.5,
                          color=STRAT_COLOR.get(s, "#999999"), label=STRAT_LABEL.get(s, s))
            if dim == dims[0][0]:
                handles.append(ln)
                labels.append(STRAT_LABEL.get(s, s))
        ax.set_xlabel(xlabel)
        ax.set_ylabel("Curtailment rate (%)")
        ax.set_title(title, fontsize=9)
        ax.grid(alpha=0.25, lw=0.5)
    fig.suptitle("Four-dimension sensitivity of the bidirectional coupling benefit",
                 fontsize=10)
    fig.legend(handles, labels, loc="lower center", ncol=4, frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 0.96))
    _save(fig, "fig_r3_3_sensitivity_4panel")


# ---------------------------------------------------------------- Fig 4
def fig4_baselines(df, df_real):
    if df is None:
        return
    scen = [s for s in ("main", "stress") if s in set(df["scenario"])]
    order = ["A", "B-TOU", "B-Carbon", "B-Linear", "B-AC", "C"]
    metrics = [("curtail_rate_pct", "Curtailment rate (%)"),
               ("cost_usd", "Operating cost (USD/day)"),
               ("emissions_tco2", "Emissions (tCO$_2$/day)")]
    style = {"main": dict(alpha=1.0, hatch=None), "stress": dict(alpha=0.45, hatch="//")}
    fig, axes = plt.subplots(1, 3, figsize=(11.0, 3.5))
    for ax, (col, ylabel) in zip(axes, metrics):
        x = np.arange(len(order))
        w = 0.9 / max(len(scen), 1)
        _vmax = 0.0
        for j, sc in enumerate(scen):
            vals, flags = [], []
            for st in order:
                g = df[(df["scenario"] == sc) & (df["strategy"] == st)]
                if g.empty and df_real is not None:
                    g = df_real[(df_real["scenario"] == sc) & (df_real["strategy"] == st)]
                vals.append(float(g[col].iloc[0]) if len(g) and pd.notna(g[col].iloc[0]) else np.nan)
                flags.append(bool(g["ac_ok"].iloc[0]) if len(g) else False)
            pos = x + (j - (len(scen) - 1) / 2.0) * w
            for xi, st, v, ok in zip(pos, order, vals, flags):
                if ok and pd.notna(v):
                    ax.bar(xi, v, width=w * 0.9, color=STRAT_COLOR.get(st, "#999999"),
                           edgecolor="black", lw=0.5, **style[sc])
                    _vmax = max(_vmax, v)
                elif not ok:
                    ax.text(xi, 0.01, "×", ha="center", va="bottom", fontsize=9,
                            color="#B00020", zorder=6)
        if _vmax > 0:
            ax.set_ylim(0, _vmax * 1.30)
        ax.set_xticks(x)
        ax.set_xticklabels(order, rotation=35, ha="right")
        ax.set_ylabel(ylabel)
        ax.set_title(ylabel.split(" (")[0])
        ax.grid(axis="y", alpha=0.25, lw=0.5)
    handles = [plt.Rectangle((0, 0), 1, 1, facecolor="#888888", edgecolor="black", lw=0.5),
               plt.Rectangle((0, 0), 1, 1, facecolor="#888888", edgecolor="black", lw=0.5,
                             alpha=0.45, hatch="//"),
               plt.Line2D([], [], ls="none", marker="$\\times$", color="#B00020", ms=8)]
    axes[0].legend(handles, ["main", "stress", "no AC-feasible dispatch"],
                   frameon=False, loc="upper left", fontsize=7)
    fig.suptitle("External one-way baselines vs. bidirectional coupling "
                 "(same realistic setting, base load = 25% of peak)", fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    _save(fig, "fig_r3_4_baselines")


# ---------------------------------------------------------------- Fig 5
def fig5_case118(df, conv):
    if df is None:
        return
    scen = [s for s in ("main", "stress") if s in set(df["scenario"])]
    order = ["A", "B-Linear", "B-AC", "C"]
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.5))
    ax = axes[0]
    x = np.arange(len(order))
    w = 0.9 / max(len(scen), 1)
    for j, sc in enumerate(scen):
        vals, flags = [], []
        for st in order:
            g = df[(df["scenario"] == sc) & (df["strategy"] == st)]
            vals.append(float(g["curtail_rate_pct"].iloc[0]) if len(g) else np.nan)
            flags.append(bool(g["ac_ok"].iloc[0]) if len(g) else False)
        pos = x + (j - (len(scen) - 1) / 2.0) * w
        ax.bar(pos, vals, width=w * 0.9,
               color=[STRAT_COLOR.get(st, "#999999") if f else "#bbbbbb"
                      for st, f in zip(order, flags)],
               edgecolor="black", lw=0.5, alpha=1.0 if j == 0 else 0.45,
               hatch=None if j == 0 else "//")
    ax.set_xticks(x)
    ax.set_xticklabels([STRAT_LABEL.get(s, s) for s in order], rotation=20, ha="right")
    ax.set_ylabel("Curtailment rate (%)")
    ax.set_title("(a) IEEE 118-bus: main vs. stressed corridor")
    handles = [plt.Rectangle((0, 0), 1, 1, facecolor="#888888", edgecolor="black", lw=0.5),
               plt.Rectangle((0, 0), 1, 1, facecolor="#888888", edgecolor="black", lw=0.5,
                             alpha=0.45, hatch="//")]
    ax.legend(handles, scen, frameon=False, loc="upper right")

    ax = axes[1]
    if conv is not None and len(conv):
        for sc in scen:
            ls = "-" if sc == "main" else "--"
            for st in order:
                g = conv[(conv["scenario"] == sc) & (conv["strategy"] == st)]
                g = g.dropna(subset=["ac_max_loading"])
                if g.empty:
                    continue
                ax.plot(g["round"], g["ac_max_loading"], marker=".", ms=4,
                        color=STRAT_COLOR.get(st, "#999999"), ls=ls, lw=1.0)
        ax.axhline(1.0, color="#B00020", lw=0.8, ls=":")
        ax.set_xlabel("AC feedback round")
        ax.set_ylabel("Max branch loading (p.u.)")
        ax.set_title("(b) Closed-loop convergence (solid: main, dashed: stress)")
        hs = [plt.Line2D([], [], color=STRAT_COLOR.get(s, "#999999"), marker=".", ls="-")
              for s in order]
        ax.legend(hs, [STRAT_LABEL.get(s, s) for s in order], frameon=False,
                  loc="upper right", fontsize=7)
    else:
        ax.text(0.5, 0.5, "no convergence log", ha="center", va="center",
                transform=ax.transAxes)
    fig.tight_layout()
    _save(fig, "fig_r3_5_case118")


def main():
    common.ensure_dir(common.path(FIGDIR))
    df1 = _read("results/round3/forecast_error/pairs.csv")
    dual = _read("results/round3/forecast_error/summary_dual_basis.csv")
    df2a = _read("results/round3/realistic/summary.csv")
    df2b = _read("results/round3/ees/summary.csv")
    df3 = _read("results/round3/sensitivity/sensitivity_all.csv")
    df4 = _read("results/round3/baselines/summary.csv")
    df5 = _read("results/round3/case118/summary.csv")
    conv = _read("results/round3/case118/convergence_log.csv")
    fig1_forecast(df1, dual)
    fig2_realistic(df2a, df2b)
    fig3_sensitivity(df3)
    fig4_baselines(df4, df2a)
    fig5_case118(df5, conv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
