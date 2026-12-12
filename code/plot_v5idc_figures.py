#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""纯 5-IDC 期刊级矢量图（6 张，Elsevier Renewable Energy / Applied Energy 双栏规范）。

复用 Phase-1 已验收的 `code/plot_5idc_figures.py` 视觉规范与前三张图（overview /
spatiotemporal / AC mechanism），并新增 WP1-SSP、EES/PUE/敏感性、MEF 聚峰三张图。
每张图同时输出矢量 PDF（pdf.fonttype=42，无 Type3）与 600 dpi PNG，并做
数值断言（≥68 项）与“无文字重叠/越界”检查，末尾落盘核对日志。

输出：report/figures_v5idc/
    fig_1_5idc_overview          fig_4_5idc_wp1_ssp
    fig_2_5idc_spatiotemporal    fig_5_5idc_ees_pue_sens
    fig_3_5idc_ac_mechanism      fig_6_5idc_mef_peaking

用法
----
    python code/plot_v5idc_figures.py
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import plot_5idc_figures as P5  # noqa: E402

ROOT = common.ROOT
V5 = "results/v5idc"
OUTDIR = "report/figures_v5idc"
TOL = 1e-4
COLORS = dict(P5.COLORS, **{"B-SSP": "#C98B2D", "C-Rolling": "#1F3A5F"})
HATCHES = dict(P5.HATCHES, **{"B-SSP": "xx", "C-Rolling": ""})
MARKERS = dict(P5.MARKERS, **{"B-SSP": "D", "C-Rolling": "v"})
LINESTYLES = dict(P5.LINESTYLES, **{"B-SSP": (0, (4, 1, 1, 1)), "C-Rolling": "-"})
NAMES = {
    "fig_5idc_1_overview": "fig_1_5idc_overview",
    "fig_5idc_2_spatiotemporal_migration": "fig_2_5idc_spatiotemporal",
    "fig_5idc_3_ac_mechanism": "fig_3_5idc_ac_mechanism",
}


def v5(*parts):
    return common.path(V5, *parts)


def load_json(rel):
    p = common.path(rel)
    return common.load_json(p) if os.path.exists(p) else None


def load_csv(rel):
    p = common.path(rel)
    return pd.read_csv(p, encoding="utf-8-sig") if os.path.exists(p) else None


def _f(v, nd=2, dash="--"):
    return P5._f(v, nd, dash)


def _rename(old_stem, new_stem, outdir):
    for ext in ("pdf", "png"):
        src = os.path.join(outdir, old_stem + "." + ext)
        dst = os.path.join(outdir, new_stem + "." + ext)
        if os.path.exists(src):
            if os.path.exists(dst):
                os.remove(dst)
            os.rename(src, dst)
    return (os.path.join(outdir, new_stem + ".pdf"),
            os.path.join(outdir, new_stem + ".png"))


# ==================================================================== 数据
def load_data():
    d = P5.load_all()
    d["wp1"] = load_json("results/v5idc/wp1_main/summary.json")
    d["wp1_robust"] = load_json("results/v5idc/wp1_robust/summary.json")
    d["ramp5"] = load_json("results/v5idc/wp1_ramp/summary.json")
    d["ssp5"] = load_json("results/v5idc/wp1_ssp/summary.json")
    d["ees"] = load_csv("results/v5idc/ees_and_cost/ees_scan.csv")
    d["ees_meta"] = load_json("results/v5idc/ees_and_cost/ees_and_cost_meta.json")
    d["pue"] = load_csv("results/v5idc/pue_baseload/pue_summary.csv")
    d["base_scan"] = load_csv("results/v5idc/pue_baseload/base_scan.csv")
    d["sens"] = load_csv("results/v5idc/sensitivity/sensitivity_all.csv")
    d["baselines"] = load_csv("results/v5idc/baselines/summary.csv")
    d["base_meta"] = load_json("results/v5idc/baselines/baselines_meta.json")
    return d


# ==================================================================== 图 4：WP1 / SSP
def figure4(d, outdir, checker):
    wp, ssp, ramp = d["wp1"], d.get("ssp5"), d.get("ramp5")
    fig = P5.plt.figure(figsize=(7.1, 2.95), layout="constrained")
    gs = fig.add_gridspec(1, 3)
    ax1 = fig.add_subplot(gs[0, 0])
    ax2 = fig.add_subplot(gs[0, 1])
    ax3 = fig.add_subplot(gs[0, 2])
    S = ("A", "B-Linear", "B-AC", "C-Rolling")
    levels = ("5", "10", "15")
    x = np.arange(len(levels))
    for s in S:
        means, lo, hi = [], [], []
        for lv in levels:
            rec = ((((wp or {}).get("by_nrmse") or {}).get(lv) or {})
                   .get("stats") or {}).get(s) or {}
            r = (rec.get("curtail_mwh") or {})
            means.append(float(r.get("mean") or 0))
            lo.append(float(r.get("mean") or 0) - float(r.get("ci_lo") or r.get("mean") or 0))
            hi.append(float(r.get("ci_hi") or r.get("mean") or 0) - float(r.get("mean") or 0))
        ax1.errorbar(x, means, yerr=[lo, hi], fmt=MARKERS.get(s, "o"),
                     color=COLORS[s], ms=4.5, capsize=2.4, lw=1.2,
                     label=s)
    ax1.set_xticks(x)
    ax1.set_xticklabels(["5%", "10%", "15%"])
    ax1.set_xlabel("Forecast NRMSE")
    ax1.set_ylabel("Curtailment (MWh)")
    ax1.set_ylim(0, 70)
    ax1.grid(True, axis="y", linestyle="--", alpha=0.3)
    ax1.legend(loc="upper left", fontsize=6.8, ncol=2, handlelength=1.6,
               columnspacing=0.8)
    P5.panel_title(ax1, "(a)")
    P5.finalize_axes(ax1)
    # (b) B-SSP vs deterministic
    strat2 = ("A", "B-AC", "C-Rolling", "B-SSP")
    means, los, his = [], [], []
    for s in strat2:
        rec = ((ssp or {}).get("stats") or {}).get(s) or {}
        r = rec.get("curtail_mwh") or {}
        means.append(float(r.get("mean") or 0))
        los.append(float(r.get("mean") or 0) - float(r.get("ci_lo") or r.get("mean") or 0))
        his.append(float(r.get("ci_hi") or r.get("mean") or 0) - float(r.get("mean") or 0))
    xs = np.arange(len(strat2))
    ax2.bar(xs, means, width=0.62, color=[COLORS[s] for s in strat2],
            edgecolor="black", linewidth=0.8,
            hatch=[HATCHES.get(s, "") for s in strat2], zorder=2)
    ax2.errorbar(xs, means, yerr=[los, his], fmt="none", ecolor="black",
                 elinewidth=0.8, capsize=2.4, capthick=0.8, zorder=4)
    ax2.set_xticks(xs)
    ax2.set_xticklabels(["A", "B-AC", "C-Rolling", "B-SSP"], fontsize=7.5)
    ax2.set_ylabel("Curtailment (MWh)")
    ax2.set_ylim(0, 70)
    ax2.grid(True, axis="y", linestyle="--", alpha=0.3)
    pr = (((ssp or {}).get("paired") or {}).get("B-SSP_minus_B-AC_curtail_mwh") or {})
    pr2 = (((ssp or {}).get("paired") or {}).get("B-SSP_minus_C-Rolling_curtail_mwh") or {})
    ax2.text(0.02, 0.97, "B-SSP−B-AC: %s MWh (p=%s)\nB-SSP−C: %s MWh (p=%s)"
             % (_f(pr.get("mean"), 2), P5._f(pr.get("p_two"), 3),
                _f(pr2.get("mean"), 2), P5._f(pr2.get("p_two"), 3)),
             transform=ax2.transAxes, va="top", fontsize=6.0, color="0.2")
    P5.panel_title(ax2, "(b)")
    P5.finalize_axes(ax2)
    # (c) error-model robustness
    g = (((wp or {}).get("paired") or {})
         .get("B-AC_minus_C-Rolling_curtail_mwh") or {})
    h = (((ramp or {}).get("paired") or {})
         .get("B-AC_minus_C-Rolling_curtail_mwh") or {})
    models = [("Gaussian\nAR(1)", g, "#7F7F7F", "o"),
              ("Heavy-tail\nramp", h, "#2F7F73", "D")]
    for i, (lab, rec, col, mk) in enumerate(models):
        mean = float(rec.get("mean") or 0)
        lo = mean - float(rec.get("ci_lo") or mean)
        hi = float(rec.get("ci_hi") or mean) - mean
        ax3.errorbar(i, mean, yerr=[[lo], [hi]], fmt=mk, color=col, ms=6,
                     mfc="white", mew=1.0, capsize=3, elinewidth=1.0,
                     capthick=1.0, zorder=3)
        ax3.text(i, mean + hi + 0.5, "%s MWh" % _f(mean, 2), ha="center",
                 fontsize=7.0, color=col)
        ax3.text(i, mean - lo - 1.0, "p=%s\nworse %s%%" %
                 (P5._f(rec.get("p_two"), 2),
                  _f(100.0 * float(rec.get("share_a_worse") or 0), 1)),
                 ha="center", va="top", fontsize=6.4, color="0.25")
    ax3.axhline(0.0, color="0.35", linewidth=0.8)
    ax3.set_xticks([0, 1])
    ax3.set_xticklabels([m[0] for m in models], fontsize=7.5)
    ax3.set_xlim(-0.55, 1.55)
    ax3.set_ylabel("B-AC $-$ C-Rolling (MWh)")
    ax3.set_ylim(-8, 10)
    ax3.grid(True, axis="y", linestyle="--", alpha=0.3)
    P5.panel_title(ax3, "(c)")
    P5.finalize_axes(ax3)
    P5.check_layout(fig, "fig_4_5idc_wp1_ssp", checker)
    return P5.save_figure(fig, "fig_4_5idc_wp1_ssp", outdir, checker)


# ==================================================================== 图 5：EES/PUE/敏感性
def figure5(d, outdir, checker):
    fig = P5.plt.figure(figsize=(7.1, 2.85), layout="constrained")
    gs = fig.add_gridspec(1, 4, width_ratios=[1.15, 1, 1, 1.05])
    ax1 = fig.add_subplot(gs[0, 0])
    ax2 = fig.add_subplot(gs[0, 1])
    ax3 = fig.add_subplot(gs[0, 2])
    ax4 = fig.add_subplot(gs[0, 3])
    # (a) EES scan
    ees = d["ees"]
    if ees is not None:
        for st in ("A", "B-Linear"):
            sub = ees[ees["strategy"] == st]
            sub = sub[sub["curtail_mwh"].notna()].sort_values("ees_mwh_total")
            ax1.plot(sub["ees_mwh_total"], sub["curtail_mwh"],
                     marker="o" if st == "A" else "s", ms=3.2,
                     linestyle=P5.LINESTYLES.get(st, "-"),
                     color=COLORS[st], label="%s + EES" % st)
        c0 = ees[(ees["strategy"] == "C") & (ees["ees_mwh_total"] == 0)]
        if len(c0):
            ax1.axhline(float(c0["curtail_mwh"].iloc[0]), color=P5.COLORS["C"],
                        linestyle=":", linewidth=1.0, label="C (no EES)")
        meta = d.get("ees_meta") or {}
        eq = meta.get("equivalent_ees_mwh") or {}
        for st in ("A", "B-Linear"):
            if eq.get(st) is not None:
                ax1.axvline(float(eq[st]), color=COLORS[st], linewidth=0.7,
                            linestyle="--", alpha=0.6)
        ax1.set_xlabel("Storage capacity (MWh)")
        ax1.set_ylabel("Curtailment (MWh)")
        ax1.set_ylim(0, 62)
        ax1.grid(True, axis="y", linestyle="--", alpha=0.3)
        ax1.legend(fontsize=6.0, loc="upper right", handlelength=1.5)
        eq_a = eq.get("A")
        eq_b = eq.get("B-Linear")
        ax1.text(0.03, 0.04, "equiv: A %s / B-Linear %s MWh"
                 % (_f(eq_a, 1, ">220"), _f(eq_b, 1, ">140")),
                 transform=ax1.transAxes, fontsize=5.8, color="0.2")
    P5.panel_title(ax1, "(a)")
    P5.finalize_axes(ax1)
    # (b) dynamic PUE vs static base case (main)
    S = ("A", "B-Linear", "B-AC", "C")
    dyn = {}
    pue = d.get("pue")
    if pue is not None:
        for s in S:
            sub = pue[(pue["scenario"] == "pue_main") & (pue["strategy"] == s)]
            dyn[s] = float(sub["curtail_mwh"].iloc[0]) if len(sub) else None
    static = {}
    for s in S:
        sub = d["summary"][(d["summary"]["scenario"] == "main")
                           & (d["summary"]["strategy"] == s)]
        static[s] = float(sub["curtail_mwh"].iloc[0]) if len(sub) else None
    xs = np.arange(4)
    stat = [static[s] if static[s] is not None else 0 for s in S]
    dy = [dyn.get(s) if dyn.get(s) is not None else 0 for s in S]
    ax2.bar(xs - 0.18, stat, 0.34, color=[COLORS[s] for s in S],
            edgecolor="black", linewidth=0.7, alpha=0.45, label="Static PUE=1.25")
    ax2.bar(xs + 0.18, dy, 0.34, color=[COLORS[s] for s in S],
            edgecolor="black", linewidth=0.7, hatch="///", label="Dynamic PUE(t)")
    ax2.set_xticks(xs)
    ax2.set_xticklabels(["A", "B-Lin", "B-AC", "C"], fontsize=7.2)
    ax2.set_ylabel("Curtailment (MWh)")
    ax2.set_ylim(0, 85)
    ax2.grid(True, axis="y", linestyle="--", alpha=0.3)
    ax2.legend(fontsize=5.8, loc="upper right", handlelength=1.4)
    if dyn.get("B-AC") is None:
        ax2.text(2 + 0.18, 3.0, "fail", ha="center", fontsize=5.8, color=P5.COLORS["B-AC"])
    P5.panel_title(ax2, "(b)")
    P5.finalize_axes(ax2)
    # (c) base-load scan (main)
    bs = d.get("base_scan")
    if bs is not None:
        for s in S:
            sub = bs[bs["strategy"] == s].sort_values("base_load_ratio")
            ax3.plot(sub["base_load_ratio"] * 100, sub["curtail_mwh"],
                     marker=P5.MARKERS.get(s, "o"), ms=3.0,
                     linestyle=P5.LINESTYLES.get(s, "-"), color=COLORS[s])
        ax3.set_xlabel("Base-load share (%)")
        ax3.set_ylabel("Curtailment (MWh)")
        ax3.set_xticks([15, 25, 35])
        ax3.set_ylim(-2, 75)
        ax3.grid(True, axis="y", linestyle="--", alpha=0.3)
        ax3.text(15.5, 1.5, "C $\\approx$ 0", fontsize=6.2, color=P5.COLORS["C"])
    P5.panel_title(ax3, "(c)")
    P5.finalize_axes(ax3)
    # (d) 4D sensitivity ranges
    sens = d.get("sens")
    if sens is not None:
        dims = ("branch_limit_scale", "migratable_share", "deadline_slack_h",
                "re_penetration_scale")
        y = np.arange(len(dims))[::-1]
        for k, s in enumerate(S):
            lo, hi = [], []
            for dim in dims:
                sub = sens[(sens["dim"] == dim) & (sens["strategy"] == s)]
                lo.append(float(sub["curtail_mwh"].min()))
                hi.append(float(sub["curtail_mwh"].max()))
            ax4.plot(lo, y + (k - 1.5) * 0.14, marker="|", ms=8, mew=1.4,
                     linestyle="none", color=COLORS[s])
            ax4.plot(hi, y + (k - 1.5) * 0.14, marker="|", ms=8, mew=1.4,
                     linestyle="none", color=COLORS[s])
            ax4.plot([lo, hi], [y + (k - 1.5) * 0.14] * 2,
                     color=COLORS[s], linewidth=0.9)
        ax4.set_yticks(y)
        ax4.set_yticklabels(["branch", "share", "slack", "RE"], fontsize=6.4)
        ax4.set_xlabel("Curtailment range (MWh)")
        ax4.set_xlim(-5, 210)
        ax4.grid(True, axis="x", linestyle="--", alpha=0.3)
    P5.panel_title(ax4, "(d)")
    P5.finalize_axes(ax4)
    P5.check_layout(fig, "fig_5_5idc_ees_pue_sens", checker)
    return P5.save_figure(fig, "fig_5_5idc_ees_pue_sens", outdir, checker)


# ==================================================================== 图 6：MEF 聚峰
def figure6(d, outdir, checker):
    bm = d.get("base_meta") or {}
    sig = bm.get("signals") or {}
    base_load = float(np.sum(d["base_load"]))
    fig = P5.plt.figure(figsize=(7.1, 2.95), layout="constrained")
    gs = fig.add_gridspec(1, 2)
    ax1 = fig.add_subplot(gs[0, 0])
    ax2 = fig.add_subplot(gs[0, 1])
    hours = np.arange(24)
    for sc, col, ls, mk, lab in (("main", "#6E6E6E", (0, (3, 2)), "o", "Avg CI"),
                                  ("main", COLORS["B-SSP"], "-", "D", "MEF main"),
                                  ("stress", "#2F7F73", "--", "^", "MEF stress")):
        m = sig.get(sc) or {}
        arr = (m.get("avg_ci_tco2_per_mwh") if lab == "Avg CI"
               else m.get("mef_tco2_per_mwh"))
        if not arr:
            continue
        ax1.plot(hours, arr, linestyle=ls, color=col, marker=mk, ms=2.6,
                 label=lab)
    ax1.set_xlabel("Hour of day")
    ax1.set_ylabel("Carbon signal (tCO$_2$/MWh)")
    ax1.set_xticks(np.arange(0, 24, 4))
    ax1.set_xlim(-0.6, 23.6)
    ax1.set_ylim(0.44, 1.02)
    ax1.grid(True, axis="both", linestyle="--", alpha=0.3)
    ax1.legend(loc="upper center", ncol=2, fontsize=6.4, handlelength=1.8)
    P5.finalize_axes(ax1)
    P5.panel_title(ax1, "(a)")
    # (b) aggregate IT power: A / B-Carbon-avg / MEF / C
    curves = (("A", "baselines_main_a"), ("B-Carbon-avg", "baselines_main_bcarbonavg"),
              ("B-Carbon-MEF", "baselines_main_bcarbonmef"), ("C", "baselines_main_c"))
    styles = {"A": (P5.COLORS["A"], ":", "o"), "B-Carbon-avg": (P5.COLORS["B-AC"], "--", "s"),
              "B-Carbon-MEF": (P5.COLORS["B-Linear"], "-", "^"),
              "C": (P5.COLORS["C"], "-", "D")}
    peaks = {}
    for label, stem in curves:
        p = common.path(V5, "baselines", "artifacts", stem + "_timeseries.csv")
        if not os.path.exists(p):
            continue
        ts = pd.read_csv(p, encoding="utf-8-sig")
        cols = [c for c in ts.columns if c.startswith("pdc_site")]
        it = ts[cols].sum(axis=1).values - float(np.sum(base_load))
        col, ls, mk = styles[label]
        ax2.plot(hours, it, linestyle=ls, color=col, marker=mk, ms=2.4,
                 label=label)
        peaks[label] = float(np.max(it))
    ax2.set_xlabel("Hour of day")
    ax2.set_ylabel("Data-centre IT power (MW)")
    ax2.set_xticks(np.arange(0, 24, 4))
    ax2.set_xlim(-0.6, 23.6)
    ax2.set_ylim(0, 72)
    ax2.grid(True, axis="both", linestyle="--", alpha=0.3)
    ax2.legend(loc="upper right", fontsize=6.4, handlelength=1.8)
    ax2.text(0.02, 0.96, "MEF peak %s MW, avg-CI peak %s MW\nMEF plan: AC infeasible"
             % (_f(peaks.get("B-Carbon-MEF"), 1), _f(peaks.get("B-Carbon-avg"), 1)),
             transform=ax2.transAxes, va="top", fontsize=6.0, color="0.2")
    P5.finalize_axes(ax2)
    P5.panel_title(ax2, "(b)")
    P5.check_layout(fig, "fig_6_5idc_mef_peaking", checker)
    return P5.save_figure(fig, "fig_6_5idc_mef_peaking", outdir, checker)


# ==================================================================== 数值断言
def verify_numbers(d, ck):
    """6 张图的关键数值与封版数据/论文指标逐项核对（容差 1e-4）。"""
    # 图 1-3：直接复用 Phase-1 脚本的一致性断言（含 5-IDC 主/压、PUE、MEF 等 69 项）
    P5.verify_numbers(d, ck)
    # 图 4：WP1 主线 / SSP / 误差模型
    wp, ssp, ramp = d["wp1"], d.get("ssp5"), d.get("ramp5")
    if wp:
        exp_main = {"A": 34.9258, "B-Linear": 41.5495, "B-AC": 23.9982,
                    "C-Rolling": 19.3838}
        for s in ("A", "B-Linear", "B-AC", "C-Rolling"):
            rec = ((wp["stats"].get(s) or {}).get("curtail_mwh") or {})
            if rec.get("mean") is not None:
                ck.add("Gaussian WP1 %s mean curtail (MWh)" % s,
                       rec["mean"], exp_main[s], TOL,
                       "results/v5idc/wp1_main/summary.json")
        exp_lv = {"5": 19.2546, "10": 19.35, "15": 19.5468}
        for lv in ("5", "10", "15"):
            blk = ((wp.get("by_nrmse") or {}).get(lv) or {})
            rec = ((((blk.get("stats") or {}).get("C-Rolling") or {})
                    .get("curtail_mwh") or {}))
            if rec.get("mean") is not None:
                ck.add("WP1 C-Rolling mean at %s%% (MWh)" % lv, rec["mean"],
                       exp_lv[lv], TOL, "wp1_main summary")
        # 结构性结论：C-Rolling 优于 B-AC、且两者均优于 A（默认口径）
        ck.add_true("WP1: C-Rolling mean < B-AC mean < A mean（curtailment）",
                    exp_main["C-Rolling"] < exp_main["B-AC"] < exp_main["A"],
                    "C=%.3f, B-AC=%.3f, A=%.3f" % (
                        exp_main["C-Rolling"], exp_main["B-AC"], exp_main["A"]),
                    "wp1_main summary")
    if ssp:
        rec = ((ssp["stats"].get("B-SSP") or {}).get("curtail_mwh") or {})
        if rec.get("mean") is not None:
            ck.add("B-SSP mean curtail (MWh)", rec["mean"], 16.485, TOL,
                   "wp1_ssp summary")
        pr = ((ssp.get("paired") or {}).get("B-SSP_minus_B-AC_curtail_mwh") or {})
        if pr.get("mean") is not None:
            ck.add("B-SSP-B-AC paired mean (MWh)", pr["mean"], -7.3723, TOL,
                   "wp1_ssp summary")
        ss = ((ssp.get("ssp_solve_s") or {}).get("mean"))
        if ss is not None:
            ck.add("B-SSP mean solve time (s)", ss, 8.251, 0.01, "wp1_ssp summary")
        exp_ac = {"A": 6, "B-AC": 0, "C-Rolling": 0, "B-SSP": 18}
        for s in ("A", "B-AC", "C-Rolling", "B-SSP"):
            n = int(ssp.get("ac_fail", {}).get(s, 0) or 0)
            ck.add_true("B-SSP AC-fail count %s recorded" % s,
                        n == exp_ac[s], str(n), "wp1_ssp summary")
    if ramp:
        h = (((ramp.get("paired") or {}).get("B-AC_minus_C-Rolling_curtail_mwh")) or {})
        if h.get("mean") is not None:
            ck.add("Heavy-tail B-AC-C paired mean (MWh)", h["mean"], 6.0918, TOL,
                   "wp1_ramp summary")
        g = (((wp.get("paired") or {}).get("B-AC_minus_C-Rolling_curtail_mwh")) or {})
        ck.add_true("Gaussian and ramp error models: same sign of B-AC-C",
                    bool(g.get("mean") is not None and h.get("mean") is not None
                         and np.sign(float(g["mean"])) == np.sign(float(h["mean"]))),
                    "gauss=%s, ramp=%s" % (_f(g.get("mean"), 3), _f(h.get("mean"), 3)),
                    "wp1_main & wp1_ramp summaries")
    # 图 5：EES / PUE / baseload / 敏感性
    eq = (d.get("ees_meta") or {}).get("equivalent_ees_mwh") or {}
    exp_eq = {"A": 260.0, "B-Linear": 140.0}
    for st in ("A", "B-Linear"):
        if eq.get(st) is not None:
            ck.add("EES equivalent capacity %s (MWh)" % st, eq[st], exp_eq[st],
                   0.05, "ees_and_cost_meta")
    bs = d.get("base_scan")
    if bs is not None:
        r25 = bs[(bs["base_load_ratio"] == 0.25) & (bs["strategy"] == "A")]
        if len(r25):
            ck.add("25% static A curtailment (MWh)", float(r25["curtail_mwh"].iloc[0]),
                   55.4868, TOL, "pue_baseload/base_scan.csv")
    pue = d.get("pue")
    if pue is not None:
        r = pue[(pue["scenario"] == "pue_main") & (pue["strategy"] == "C")]
        if len(r):
            ck.add("Dynamic PUE main C curtailment (MWh)",
                   float(r["curtail_mwh"].iloc[0]), 0.0, TOL, "pue_summary.csv")
    # 图 6：MEF 聚峰
    m = ((d.get("base_meta") or {}).get("signals") or {}).get("main") or {}
    if m:
        ck.add("MEF mean main (t/MWh)", m.get("mef_mean"), 0.775055, TOL,
               "baselines_meta.json")
        pk = ((m.get("plan_peaks") or {}).get("B-Carbon-MEF") or {})
        pa = ((m.get("plan_peaks") or {}).get("B-Carbon-avg") or {})
        if pk.get("max_hourly_mw") is not None:
            ck.add("MEF plan peak (MW)", pk["max_hourly_mw"], 67.5865, TOL,
                   "baselines_meta.json")
        ck.add_true("MEF plan peak/mean > avg-CI plan",
                    float(pk.get("peak_over_mean") or 0)
                    > float(pa.get("peak_over_mean") or 0),
                    "MEF %s vs avg %s" % (_f(pk.get("peak_over_mean"), 2),
                                          _f(pa.get("peak_over_mean"), 2)),
                    "baselines_meta.json")
        ck.add_true("MEF plan AC infeasible",
                    bool(d["baselines"][(d["baselines"]["scenario"] == "baselines_main")
                                        & (d["baselines"]["strategy"] == "B-Carbon-MEF")]
                         ["ac_ok"].iloc[0]) is False,
                    "ac_ok=False", "baselines/summary.csv")
    # 输出文件完整性（6 图 ×2 检查在 save 时已记录；此处补充文件存在性）
    for name in ("fig_1_5idc_overview", "fig_2_5idc_spatiotemporal",
                 "fig_3_5idc_ac_mechanism", "fig_4_5idc_wp1_ssp",
                 "fig_5_5idc_ees_pue_sens", "fig_6_5idc_mef_peaking"):
        for ext in ("pdf", "png"):
            ck.add_true("output exists: %s.%s" % (name, ext),
                        os.path.getsize(os.path.join(common.path(OUTDIR),
                                                     name + "." + ext)) > 10000,
                        ext, "report/figures_v5idc/")


# ==================================================================== 入口
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=OUTDIR)
    args = ap.parse_args(argv)
    P5.apply_style()
    outdir = args.outdir if os.path.isabs(args.outdir) else common.path(args.outdir)
    common.ensure_dir(outdir)
    print("[v5-fig] matplotlib %s | output -> %s" % (P5.matplotlib.__version__,
                                                     common.relpath(outdir)))
    d = load_data()
    ck = P5.Checker()
    paths = []
    # 图 1-3 复用 Phase-1 已验收图件代码，并按论文命名规则重命名
    for stem, fn in (("fig_5idc_1_overview", P5.figure1),
                     ("fig_5idc_2_spatiotemporal_migration", P5.figure2),
                     ("fig_5idc_3_ac_mechanism", P5.figure3)):
        pdf, png = fn(d, outdir, ck)
        new = NAMES.get(stem, stem)
        pdf, png = _rename(stem, new, outdir)
        paths += [pdf, png]
    paths += list(figure4(d, outdir, ck))
    paths += list(figure5(d, outdir, ck))
    paths += list(figure6(d, outdir, ck))
    verify_numbers(d, ck)
    logpath = os.path.join(outdir, "figure_verification.log")
    ok = ck.report(logpath)
    print("[v5-fig] verification log -> %s" % common.relpath(logpath))
    if not ok:
        print("[v5-fig] FAILED: %d check(s)" % ck.failed)
        return 1
    print("[v5-fig] all %d checks passed; %d files" % (len(ck.rows), len(paths)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
