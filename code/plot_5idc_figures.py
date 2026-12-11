#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""5-IDC（IEEE 14 节点 × 5 计算中心）核心展示案例的期刊级矢量图。

生成 3 张双栏宽（7.1 in）英文图件，同时输出 600 dpi PNG 与 pdf.fonttype=42 矢量 PDF：
    fig_5idc_1_overview              : 四策略弃电（自由交流反馈 vs 共享收紧限额）+ 碳/成本净降幅
    fig_5idc_2_spatiotemporal_migration : 压力工况 5 站点 24 h 功率分布 + 主/压工况站点净迁移
    fig_5idc_3_ac_mechanism          : 压力工况关键支路交流负载率 + Bus 14 电压/逐时弃电

设计约束
--------
* 只读：仅读取 results/round3/case14_5idc/、data/processed/scenario14_5idc_{main,stress}.json
  （封版冻结输入）与 report/paper_numbers.json；不写、不改、不覆盖任何 results/config 文件，
  也不覆盖 Round 3（5 组）与 Round 4（3 组）既有图件。
* 交流潮流复算：从审计产物 `*_timeseries.csv` 的 pg/wind_used/pv_used/pdc_site 列逐时重建
  PYPOWER case 并重算 AC 潮流（复用封版 `accheck.check_execution` 口径），提取支路 14
  （Bus 7-8，压力工况 ×0.90 限额）与 Bus 14 最紧馈线（支路 17，9-14，15 MVA）的视在功率
  负载率及 Bus 14 电压；重算的弃电/排放/成本与 `summary.csv` 逐值核对（容差 <= 1e-4）。
* 版式与 code/plot_round4_figures.py 完全一致（Elsevier Renewable Energy / Applied Energy）：
  全英文、Times New Roman（回退 DejaVu Serif）、正文 9 pt、刻度/图例 8-9 pt、左上角加粗
  (a)/(b)、白底、linewidth=0.8、去上右边框、浅灰虚线网格 alpha=0.3、色盲友好低饱和配色 +
  线型/标记/斜线填充；无文字重叠与越界。
* 质检：保存前文字 bbox 越界/重叠检查；保存后 PNG 600 dpi 与 PDF TrueType 嵌入检查；
  末尾打印并落盘核对日志（任一断言失败退出码非 0）。

用法
----
    python code/plot_5idc_figures.py
    python code/plot_5idc_figures.py --outdir report/figures_5idc
"""
import argparse
import json
import math
import os
import sys
import warnings

import numpy as np
import pandas as pd
import yaml

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import experiment  # noqa: E402
import accheck  # noqa: E402

warnings.filterwarnings("ignore", message=".*NOT subset.*")

ROOT = common.ROOT
DEFAULT_OUTDIR = os.path.join(ROOT, "report", "figures_5idc")
TOL = 1e-4

# ---------------------------------------------------------------- 视觉规范（与 Round 4 一致）
COLORS = {
    "A": "#4D4D4D",          # dark grey
    "B-Linear": "#A64B3C",   # brick red
    "B-AC": "#456F9E",       # steel blue
    "C": "#1F3A5F",          # deep navy
}
HATCHES = {"A": "", "B-Linear": "///", "B-AC": "...", "C": ""}
MARKERS = {"A": "o", "B-Linear": "s", "B-AC": "^", "C": "D"}
LINESTYLES = {"A": ":", "B-Linear": "--", "B-AC": "-.", "C": "-"}
STRATEGIES = ["A", "B-Linear", "B-AC", "C"]
SITE_LABELS = ["Bus 8 (PV)", "Bus 3 (load hub)", "Bus 9",
               "Bus 4 (hub)", "Bus 14 (weak end)"]
SITE_SHORT = ["Bus 8 (PV)", "Bus 3 (load hub)", "Bus 9", "Bus 4 (hub)",
              "Bus 14 (weak end)"]
# 关键支路（0 基索引）：14 = Bus 7-8；17 = Bus 9-14；20 = Bus 13-14
BR_CORRIDOR = 13       # branch 14 (7-8)
BR_WEAKEND = 16        # branch 17 (9-14) —— Bus 14 最紧馈线（15 MVA）
BR_WEAKEND_ALT = 19    # branch 20 (13-14)
BUS14 = 13             # 0 基索引 -> Bus 14


def apply_style():
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": 9,
        "axes.labelsize": 9,
        "axes.titlesize": 10,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "grid.color": "0.65",
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "grid.alpha": 0.3,
        "lines.linewidth": 1.2,
        "lines.markersize": 3.5,
        "hatch.linewidth": 0.6,
        "legend.frameon": False,
        "legend.handlelength": 2.2,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.dpi": 600,
        "savefig.facecolor": "white",
        "figure.facecolor": "white",
        "figure.dpi": 150,
    })


def _p(*parts):
    return os.path.join(ROOT, *parts)


def load_json(rel):
    with open(_p(rel), "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_csv(rel):
    return pd.read_csv(_p(rel), encoding="utf-8-sig")


def _f(v, nd=2, dash="--"):
    if v is None:
        return dash
    try:
        f = float(v)
    except (TypeError, ValueError):
        return dash
    if f != f:
        return dash
    return ("%%.%df" % nd) % f


def _grid(ax, axis="both"):
    ax.grid(True, axis=axis, which="major")


def panel_title(ax, label):
    ax.set_title(label, loc="left", fontweight="bold", fontsize=10, pad=3)


def finalize_axes(ax):
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_linewidth(0.8)
    ax.tick_params(which="major", width=0.8, length=3.2, pad=2)


# ---------------------------------------------------------------- 数据装载与复算
def load_all():
    d = {}
    d["summary"] = load_csv("results/round3/case14_5idc/summary.csv")
    d["shared"] = load_csv("results/round3/case14_5idc/shared_limit.csv")
    d["numbers"] = load_json("report/paper_numbers.json")["numbers"]
    with open(_p("config", "case14_5idc.yaml"), "r", encoding="utf-8") as fh:
        d["cfg"] = yaml.safe_load(fh)
    d["scen"] = {}
    d["ts"] = {}
    tags = {"A": "a", "B-Linear": "blinear", "B-AC": "bac", "C": "c"}
    for sc in ("main", "stress"):
        d["scen"][sc] = load_json("data/processed/scenario14_5idc_%s.json" % sc)
        for st in STRATEGIES:
            d["ts"][(sc, st)] = load_csv(
                "results/round3/case14_5idc/%s_%s_timeseries.csv" % (sc, tags[st]))
    d["base_load"] = np.asarray(d["scen"]["main"]["dc_base_load"], dtype=float)
    d["replay"] = {}
    return d


def summary_row(d, scenario, strategy):
    df = d["summary"]
    sub = df[(df["scenario"] == scenario) & (df["strategy"] == strategy)]
    return sub.iloc[0]


def _recompute_metrics(d, scenario, ts):
    """从审计时间序列重算弃电/排放/成本（与封版目标口径一致）。"""
    scen = d["scen"][scenario]
    ngen = len(scen["gen_bus"])
    pg = np.asarray([ts["pg_%d" % g].values for g in range(ngen)], dtype=float)
    curtail = float(ts["curtail_mwh"].sum())
    emissions = float(sum(float(scen["gen_ef"][g]) * pg[g].sum()
                          for g in range(ngen)))
    cost = float(sum((scen["gen_cost"][g][0] * pg[g] ** 2
                      + scen["gen_cost"][g][1] * pg[g]
                      + scen["gen_cost"][g][2]).sum() for g in range(ngen)))
    return dict(curtail=curtail, emissions=emissions, cost=cost, pg=pg)


def ac_replay(d, scenario, strategy):
    """只读重算 AC 潮流（PYPOWER），返回逐时支路视在负载率与节点电压。"""
    key = (scenario, strategy)
    if key in d["replay"]:
        return d["replay"][key]
    scen = d["scen"][scenario]
    ts = d["ts"][key]
    ac_cfg = d["cfg"]["ac_check"]
    ngen = len(scen["gen_bus"])
    ndc = len(scen["dc_buses"])
    pg = np.asarray([ts["pg_%d" % g].values for g in range(ngen)], dtype=float)
    pdc = np.asarray([ts["pdc_site%d" % k].values for k in range(ndc)], dtype=float)
    wu = ts["wind_used"].values.astype(float)
    pu = ts["pv_used"].values.astype(float)
    out = accheck.check_execution(
        experiment._case_from_scen(scen), scen, pg, wu, pu, pdc, ac_cfg,
        rate_true=np.asarray(scen["rate"], dtype=float))
    rate = np.asarray(scen["rate"], dtype=float)
    # ac_flows 的 Sf/St 已是视在功率（accheck 内 hypot(PF,QF) 的结果）
    S = np.asarray([np.maximum(f["Sf"], f["St"]) for f in out["ac_flows"]],
                   dtype=float)
    vm = np.asarray([f["vm"] for f in out["ac_flows"]], dtype=float)
    res = dict(out=out, pg=pg, pdc=pdc, rate=rate, S=S,
               loading=S / rate[None, :], vm=vm,
               curtail=ts["curtail_mwh"].values.astype(float),
               hours=ts["hour"].values.astype(int),
               metrics=_recompute_metrics(d, scenario, ts))
    d["replay"][key] = res
    return res


def it_power(d, scenario, strategy):
    """站点 IT 算力电功率（MW）= pdc_site - 静态基础负荷。"""
    scen_ts = d["ts"][(scenario, strategy)]
    ndc = len(d["scen"][scenario]["dc_buses"])
    pdc = np.asarray([scen_ts["pdc_site%d" % k].values for k in range(ndc)],
                     dtype=float)
    return pdc - d["base_load"][:, None]


# ---------------------------------------------------------------- 质检工具
class Checker(object):
    def __init__(self):
        self.rows = []
        self.failed = 0

    def add(self, name, got, expected, tol, source, note=""):
        got_f = float(got) if got is not None else float("nan")
        exp_f = float(expected)
        ok = bool(abs(got_f - exp_f) <= float(tol))
        self.rows.append(dict(check=name, got=got_f, expected=exp_f,
                              tol=float(tol), ok=ok, source=source, note=note))
        if not ok:
            self.failed += 1
        return ok

    def add_true(self, name, ok, detail, source):
        self.rows.append(dict(check=name, got=detail, expected="True",
                              tol="exact", ok=bool(ok), source=source,
                              note=""))
        if not ok:
            self.failed += 1
        return bool(ok)

    def report(self, logpath):
        lines = ["", "=" * 80,
                 "5-IDC FIGURE VERIFICATION LOG",
                 "=" * 80]
        for r in self.rows:
            status = "PASS" if r["ok"] else "FAIL"
            if isinstance(r["got"], float):
                val = ("%.10g" % r["got"]) if np.isfinite(r["got"]) else "nan"
                exp = ("%.10g" % float(r["expected"])) if r["expected"] != "True" else "True"
                lines.append("[%s] %-50s value=%-14s expected=%-14s tol=%-8s source=%s%s"
                             % (status, r["check"], val, exp, r["tol"], r["source"],
                                ("  (%s)" % r["note"]) if r["note"] else ""))
            else:
                lines.append("[%s] %-50s %s  source=%s"
                             % (status, r["check"], r["got"], r["source"]))
        lines.append("-" * 80)
        lines.append("SUMMARY: %d checks, %d failed, tolerance = %.0e"
                     % (len(self.rows), self.failed, TOL))
        lines.append("=" * 80)
        text = "\n".join(lines)
        print(text)
        with open(logpath, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        return self.failed == 0


def collect_texts(fig):
    texts = list(fig.texts)
    for ax in fig.axes:
        for t in (ax.title, ax.xaxis.label, ax.yaxis.label):
            if t is not None and t.get_text():
                texts.append(t)
        for axis, lim in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
            lo, hi = min(lim), max(lim)
            for tick in axis.get_major_ticks():
                lab = tick.label1
                if not lab.get_text().strip() or not lab.get_visible():
                    continue
                loc = float(tick.get_loc())
                if lo - 1e-9 <= loc <= hi + 1e-9:
                    texts.append(lab)
        texts += [t for t in ax.texts if t.get_text()]
        leg = ax.get_legend()
        if leg is not None:
            texts += [t for t in leg.get_texts() if t.get_text()]
    return [t for t in texts if t.get_visible() and t.get_text().strip()]


def check_layout(fig, name, checker):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fb = fig.bbox
    texts = collect_texts(fig)
    issues = []
    boxes = []
    for t in texts:
        try:
            bb = t.get_window_extent(renderer=renderer)
        except Exception:  # noqa: BLE001
            continue
        if bb.width <= 0 or bb.height <= 0:
            continue
        if (bb.x0 < fb.x0 - 1 or bb.x1 > fb.x1 + 1
                or bb.y0 < fb.y0 - 1 or bb.y1 > fb.y1 + 1):
            issues.append("out-of-canvas: %r bbox=(%.1f,%.1f,%.1f,%.1f)"
                          % (t.get_text()[:40], bb.x0, bb.y0, bb.x1, bb.y1))
        boxes.append((t, bb))
    for i in range(len(boxes)):
        t1, b1 = boxes[i]
        for j in range(i + 1, len(boxes)):
            t2, b2 = boxes[j]
            ov_w = min(b1.x1, b2.x1) - max(b1.x0, b2.x0)
            ov_h = min(b1.y1, b2.y1) - max(b1.y0, b2.y0)
            if ov_w > 1.0 and ov_h > 1.0 and ov_w * ov_h > 3.0:
                issues.append("overlap: %r <-> %r (%.1f px^2)"
                              % (t1.get_text()[:28], t2.get_text()[:28],
                                 ov_w * ov_h))
    checker.add_true("%s layout (no text overlap/clipping)" % name,
                     len(issues) == 0,
                     ("%d issue(s): %s" % (len(issues), issues[:4])
                      if issues else "clean"),
                     "matplotlib renderer bbox check")
    return issues


def save_figure(fig, stem, outdir, checker):
    os.makedirs(outdir, exist_ok=True)
    pdf = os.path.join(outdir, stem + ".pdf")
    png = os.path.join(outdir, stem + ".png")
    fig.savefig(pdf, format="pdf", bbox_inches="tight", pad_inches=0.02)
    fig.savefig(png, format="png", dpi=600, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    ok_pdf = os.path.exists(pdf) and os.path.getsize(pdf) > 10000
    with open(pdf, "rb") as fh:
        raw = fh.read()
    n_fontfile2 = raw.count(b"FontFile2")
    no_type3 = raw.count(b"Type3") == 0
    checker.add_true("%s PDF exists & >10 kB" % stem, bool(ok_pdf),
                     os.path.getsize(pdf) if os.path.exists(pdf) else 0,
                     "file size")
    checker.add_true("%s PDF TrueType embedded (fonttype=42, no Type3)" % stem,
                     bool(n_fontfile2 > 0 and no_type3),
                     "FontFile2=%d, Type3=%d" % (n_fontfile2, raw.count(b"Type3")),
                     "pdf binary scan")
    ok_png = os.path.exists(png) and os.path.getsize(png) > 10000
    dpi_ok, size_txt = False, "missing"
    try:
        from PIL import Image
        with Image.open(png) as im:
            dpi = im.info.get("dpi", (0, 0))
            dpi_ok = bool(abs(float(dpi[0]) - 600.0) <= 1.0
                          and abs(float(dpi[1]) - 600.0) <= 1.0)
            size_txt = "%dx%d @ %.0f dpi" % (im.size[0], im.size[1], float(dpi[0]))
    except Exception as exc:  # noqa: BLE001
        size_txt = "PIL check failed: %s" % exc
    checker.add_true("%s PNG exists & 600 dpi" % stem, bool(ok_png and dpi_ok),
                     size_txt, "PIL image metadata")
    print("[figure] -> %s" % common.relpath(pdf))
    print("[figure] -> %s" % common.relpath(png))
    return pdf, png


# ================================================================ Figure 1
def figure1(d, outdir, checker):
    """(a) free vs shared-limit curtailment; (b) emission/cost savings vs A."""
    free = {(sc, st): float(summary_row(d, sc, st)["curtail_mwh"])
            for sc in ("main", "stress") for st in STRATEGIES}
    shared = {(sc, st): float(d["shared"][(d["shared"]["scenario"] == sc)
                                          & (d["shared"]["strategy"] == st)]
                              ["curtail_mwh"].iloc[0])
              for sc in ("main", "stress") for st in STRATEGIES}
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 3.25), constrained_layout=True)

    # ---- (a) curtailment: free AC feedback (bars) vs shared tightened limits
    ax = axes[0]
    x = np.arange(len(STRATEGIES))
    w = 0.34
    for i, st in enumerate(STRATEGIES):
        fm = free[("main", st)]
        fs = free[("stress", st)]
        ax.bar(i - 0.185, fm, w, color=COLORS[st], edgecolor="black",
               linewidth=0.8, zorder=2)
        ax.bar(i + 0.185, fs, w, color=COLORS[st], edgecolor="black",
               linewidth=0.8, hatch="///", alpha=0.92, zorder=2)
        for xoff, sc in ((-0.185, "main"), (0.185, "stress")):
            y0 = free[(sc, st)]
            y1 = shared[(sc, st)]
            ax.plot([i + xoff, i + xoff], [y0, y1], linestyle=":", linewidth=0.8,
                    color="0.25", zorder=3)
            ax.plot([i + xoff], [y1], marker="D", ms=4.2, mfc="white",
                    mec="black", mew=0.8, linestyle="none", zorder=4)
    ax.set_xticks(x)
    ax.set_xticklabels(STRATEGIES)
    ax.set_ylabel("Curtailment (MWh/day)")
    ax.set_ylim(0, 132)
    _grid(ax, "y")
    ax.text(0.02, 0.97, "8/8 AC feasible (free & shared)", transform=ax.transAxes,
            va="top", fontsize=7.2, color="0.2")
    red = 100.0 * (1.0 - free[("stress", "C")] / free[("stress", "A")])
    ax.text(3.0, 34.0, "C: $-%.1f$%% vs A\n(stress, free)" % red,
            ha="center", fontsize=7.0, color=COLORS["C"])
    handles = [Patch(facecolor="0.65", edgecolor="black", linewidth=0.8,
                     label="Free AC feedback (main)"),
               Patch(facecolor="0.65", edgecolor="black", linewidth=0.8,
                     hatch="///", label="Free AC feedback (stress)"),
               Line2D([], [], marker="D", ms=4.2, mfc="white", mec="black",
                      mew=0.8, linestyle="none",
                      label="Shared tightened limits")]
    ax.legend(handles=handles, loc="upper right", ncol=1, fontsize=7.2,
              handlelength=1.6, labelspacing=0.35)
    panel_title(ax, "(a)")

    # ---- (b) emission & cost savings vs fixed-task baseline A
    ax = axes[1]
    order = ["B-Linear", "B-AC", "C"]
    xb = np.arange(len(order))
    emis = {}
    cost = {}
    for st in order:
        a_main = summary_row(d, "main", "A")
        a_str = summary_row(d, "stress", "A")
        emis[("main", st)] = float(a_main["emissions_tco2"]) - float(
            summary_row(d, "main", st)["emissions_tco2"])
        emis[("stress", st)] = float(a_str["emissions_tco2"]) - float(
            summary_row(d, "stress", st)["emissions_tco2"])
        cost[("main", st)] = float(a_main["cost_usd"]) - float(
            summary_row(d, "main", st)["cost_usd"])
        cost[("stress", st)] = float(a_str["cost_usd"]) - float(
            summary_row(d, "stress", st)["cost_usd"])
    w2 = 0.34
    for i, st in enumerate(order):
        ax.bar(i - 0.185, emis[("main", st)], w2, color=COLORS[st],
               edgecolor="black", linewidth=0.8, zorder=2)
        ax.bar(i + 0.185, emis[("stress", st)], w2, color=COLORS[st],
               edgecolor="black", linewidth=0.8, hatch="///", alpha=0.92,
               zorder=2)
    ax.set_xticks(xb)
    ax.set_xticklabels(order)
    ax.set_xlim(-0.55, 3.25)
    ax.set_ylabel("Emission reduction vs A\n(tCO$_2$/day)")
    ax.set_ylim(0, 78)
    _grid(ax, "y")
    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.tick_params(which="major", width=0.8, length=3.2, pad=2)
    ax2.tick_params(labelsize=8)
    ax2.axhline(0.0, color="0.45", linewidth=0.7, linestyle=":")
    for i, st in enumerate(order):
        for xoff, sc, mk in ((-0.185, "main", "s"), (0.185, "stress", "^")):
            ax2.plot([i + xoff], [cost[(sc, st)]], marker=mk, ms=5.0,
                     color=COLORS[st], mec="black", mew=0.7, linestyle="none",
                     zorder=5)
    ax2.set_ylabel("Cost reduction vs A (USD/day)")
    ax2.set_ylim(-700, 5000)
    ax2.set_yticks([0, 1000, 2000, 3000, 4000])
    handles = [Patch(facecolor="0.65", edgecolor="black", linewidth=0.8,
                     label="Emission: main"),
               Patch(facecolor="0.65", edgecolor="black", linewidth=0.8,
                     hatch="///", label="Emission: stress"),
               Line2D([], [], marker="s", ms=5, color="0.3", mec="black",
                      linestyle="none", label="Cost: main"),
               Line2D([], [], marker="^", ms=5, color="0.3", mec="black",
                      linestyle="none", label="Cost: stress")]
    ax.legend(handles=handles, loc="upper left", ncol=2, fontsize=7.0,
              handlelength=1.4, columnspacing=0.8, labelspacing=0.35)
    ax.text(2.45, 30.0, "C (main):\n%s t, \\$%s" % (
                _f(emis[("main", "C")]),
                "{:,.1f}".format(cost[("main", "C")])),
            ha="left", va="bottom", fontsize=6.6, color=COLORS["C"])
    ax.text(2.45, 62.0, "C (stress):\n%s t, \\$%s" % (
                _f(emis[("stress", "C")]),
                "{:,.1f}".format(cost[("stress", "C")])),
            ha="left", va="bottom", fontsize=6.6, color=COLORS["C"])
    panel_title(ax, "(b)")

    for a in axes:
        finalize_axes(a)
    check_layout(fig, "fig_5idc_1", checker)
    return save_figure(fig, "fig_5idc_1_overview", outdir, checker)


# ================================================================ Figure 2
def figure2(d, outdir, checker):
    """(a) stacked 5-site IT power (A vs C, stress); (b) net daily site migration."""
    fig = plt.figure(figsize=(7.1, 4.05), layout="constrained")
    gs = fig.add_gridspec(2, 2, height_ratios=[1.0, 0.085],
                          width_ratios=[1.12, 1.0])
    sub = gs[0, 0].subgridspec(2, 1, hspace=0.08)
    ax_a1 = fig.add_subplot(sub[0, 0])
    ax_a2 = fig.add_subplot(sub[1, 0], sharex=ax_a1)
    ax_b = fig.add_subplot(gs[0, 1])
    leg_ax = fig.add_subplot(gs[1, :])
    leg_ax.axis("off")

    hours = np.arange(24)
    cmap = plt.get_cmap("cividis")
    site_colors = [cmap(x) for x in np.linspace(0.12, 0.9, 5)]
    it_a = it_power(d, "stress", "A")
    it_c = it_power(d, "stress", "C")
    avail = (d["ts"][("stress", "A")]["wind_avail"].values
             + d["ts"][("stress", "A")]["pv_avail"].values)
    twins = []
    for ax, it, tag in ((ax_a1, it_a, "A (baseline)"),
                        (ax_a2, it_c, "C (closed-loop)")):
        ax.stackplot(hours, it, colors=site_colors, edgecolor="white",
                     linewidth=0.3, zorder=2)
        ax2 = ax.twinx()
        twins.append(ax2)
        ax2.plot(hours, avail, linestyle=(0, (4, 2)), color="0.35",
                 linewidth=1.0, zorder=1)
        ax2.set_ylim(0, 62)
        ax2.tick_params(labelsize=8)
        ax.set_xlim(-0.5, 23.5)
        ax.set_xticks(np.arange(0, 24, 4))
        ax.set_ylim(0, 42)
        _grid(ax, "y")
        ax.text(0.02, 0.94, tag, transform=ax.transAxes, va="top",
                fontsize=8, fontweight="bold", color="0.15")
        for sp in ("top",):
            ax.spines[sp].set_visible(False)
    ax_a1.tick_params(labelbottom=False)
    ax_a2.set_xlabel("Hour of day")
    ax_a1.set_ylabel("IT power (MW)")
    ax_a2.set_ylabel("IT power (MW)")
    twins[0].set_ylabel("Available wind+PV (MW)", color="0.35", fontsize=8)
    panel_title(ax_a1, "(a)")
    for a in (ax_a1, ax_a2):
        finalize_axes(a)
    for a in twins:
        a.tick_params(which="major", width=0.8, length=3.2, pad=2)
        a.spines["right"].set_visible(True)
        a.spines["right"].set_linewidth(0.8)
    handles = [Patch(facecolor=c, edgecolor="black", linewidth=0.6,
                     label=lab) for c, lab in zip(site_colors, SITE_LABELS)]
    leg_ax.legend(handles=handles, loc="center", ncol=5, fontsize=7.2,
                  handlelength=1.5, columnspacing=1.0)

    # ---- (b) net daily energy migration C - A
    mig = {}
    for sc in ("main", "stress"):
        mig[sc] = (it_power(d, sc, "C") - it_power(d, sc, "A")).sum(axis=1)
    y = np.arange(5)[::-1]
    hgt = 0.34
    ax_b.axvline(0.0, color="0.35", linewidth=0.9, zorder=1)
    for i, sc in enumerate(("main", "stress")):
        yoff = (i - 0.5) * hgt
        vals = mig[sc]
        ax_b.barh(y + yoff, vals, hgt, color=("#1F3A5F" if sc == "main"
                                             else "#A64B3C"),
                  edgecolor="black", linewidth=0.8,
                  hatch=("" if sc == "main" else "///"), zorder=2)
        if sc == "main":
            # 主工况净空间迁移恰为 0：用竖向细标记显示零值
            ax_b.plot(vals, y + yoff, marker="|", ms=9, mew=2.0,
                      linestyle="none", color="#1F3A5F", zorder=4)
    ax_b.set_yticks(y)
    ax_b.set_yticklabels(SITE_SHORT, fontsize=8)
    ax_b.set_xlabel("Net daily energy migration C $-$ A (MWh/day)")
    ax_b.set_xlim(-28, 70)
    _grid(ax_b, "x")
    handles = [Patch(facecolor="#1F3A5F", edgecolor="black", linewidth=0.8,
                     label="Main condition"),
               Patch(facecolor="#A64B3C", edgecolor="black", linewidth=0.8,
                     hatch="///", label="Stress condition")]
    ax_b.legend(handles=handles, loc="lower left", fontsize=7.2,
                handlelength=1.6)
    ax_b.text(0.02, 0.97,
              "Main: temporal-only shift\n(net spatial migration = 0)",
              transform=ax_b.transAxes, ha="left", va="top", fontsize=6.8,
              color="0.25")
    panel_title(ax_b, "(b)")
    finalize_axes(ax_b)

    check_layout(fig, "fig_5idc_2", checker)
    return save_figure(fig, "fig_5idc_2_spatiotemporal_migration", outdir, checker)


# ================================================================ Figure 3
def figure3(d, outdir, checker):
    """(a) branch loading (branch 14 & 17); (b) Bus 14 voltage + hourly curtailment."""
    fig = plt.figure(figsize=(7.1, 4.25), layout="constrained")
    gs = fig.add_gridspec(1, 2)
    sub_a = gs[0, 0].subgridspec(2, 1, hspace=0.12)
    ax_a1 = fig.add_subplot(sub_a[0, 0])
    ax_a2 = fig.add_subplot(sub_a[1, 0], sharex=ax_a1)
    sub_b = gs[0, 1].subgridspec(2, 1, hspace=0.12)
    ax_b1 = fig.add_subplot(sub_b[0, 0])
    ax_b2 = fig.add_subplot(sub_b[1, 0], sharex=ax_b1)

    hours = np.arange(24)
    reps = {st: ac_replay(d, "stress", st) for st in STRATEGIES}
    order_top = ("A", "B-Linear", "B-AC", "C")
    for ax, br, bname, ylim in (
            (ax_a1, BR_CORRIDOR, "Branch 14 (Bus 7-8, $\\times 0.90$ limit)", (88, 112)),
            (ax_a2, BR_WEAKEND, "Branch 17 (Bus 9-14, 15 MVA)", (0, 112))):
        for st in order_top:
            ax.plot(hours, 100.0 * reps[st]["loading"][:, br],
                    linestyle=LINESTYLES[st], color=COLORS[st],
                    marker=MARKERS[st], ms=2.6, markevery=2,
                    label=st if br == BR_CORRIDOR else None)
        ax.axhline(100.0, color="black", linewidth=0.9, linestyle=(0, (2, 2)),
                   zorder=1)
        ax.set_ylim(*ylim)
        ax.set_xticks(np.arange(0, 24, 4))
        ax.set_xlim(-0.5, 23.5)
        _grid(ax, "y")
        if br == BR_CORRIDOR:
            ax.text(0.02, 0.04, bname, transform=ax.transAxes, va="bottom",
                    fontsize=7.0, color="0.2")
        else:
            ax.text(0.02, 0.96, bname, transform=ax.transAxes, va="top",
                    fontsize=7.0, color="0.2")
    ax_a1.tick_params(labelbottom=False)
    ax_a2.set_xlabel("Hour of day")
    ax_a1.set_ylabel("Branch loading (%)")
    ax_a2.set_ylabel("Branch loading (%)")
    pa = 100.0 * reps["A"]["loading"][:, BR_CORRIDOR].max()
    pc = 100.0 * reps["C"]["loading"][:, BR_CORRIDOR].max()
    pb = 100.0 * reps["A"]["loading"][:, BR_WEAKEND].max()
    ax_a1.text(0.98, 0.96,
               "peaks: A %.1f%%, C %.1f%%" % (pa, pc),
               transform=ax_a1.transAxes, ha="right", va="top",
               fontsize=6.8, color="0.25")
    ax_a2.text(0.98, 0.04,
               "max %.1f%% (not binding)" % pb,
               transform=ax_a2.transAxes, ha="right", va="bottom",
               fontsize=6.8, color="0.25")
    ax_a1.legend(loc="upper left", ncol=2, fontsize=7.0, handlelength=1.8,
                 columnspacing=0.9, labelspacing=0.3)
    panel_title(ax_a1, "(a)")

    # ---- (b) Bus 14 voltage (top) + hourly curtailment (bottom)
    for st in ("A", "B-AC", "C"):
        ax_b1.plot(hours, reps[st]["vm"][:, BUS14], linestyle=LINESTYLES[st],
                   color=COLORS[st], marker=MARKERS[st], ms=2.6, markevery=2,
                   label=st)
    ax_b1.axhline(0.90, color="black", linewidth=0.8, linestyle=(0, (2, 2)))
    ax_b1.axhline(1.10, color="black", linewidth=0.8, linestyle=(0, (2, 2)))
    ax_b1.set_ylim(0.88, 1.16)
    ax_b1.set_xticks(np.arange(0, 24, 4))
    ax_b1.set_xlim(-0.5, 23.5)
    ax_b1.set_ylabel("Bus 14 voltage (p.u.)")
    ax_b1.tick_params(labelbottom=False)
    _grid(ax_b1, "y")
    ax_b1.text(0.02, 0.60, "Voltage within 0.90-1.10 p.u.; thermal corridor binds",
               transform=ax_b1.transAxes, va="center", fontsize=6.6, color="0.2")
    ax_b1.legend(loc="upper right", ncol=3, fontsize=7.0, handlelength=1.6,
                 columnspacing=0.8)
    panel_title(ax_b1, "(b)")

    tot = {st: float(reps[st]["curtail"].sum()) for st in ("A", "B-AC", "C")}
    w3 = 0.26
    for k, (off, st) in enumerate(zip((-w3, 0.0, w3), ("A", "B-AC", "C"))):
        ax_b2.bar(hours + off, reps[st]["curtail"], w3, color=COLORS[st],
                  edgecolor="black", linewidth=0.6, zorder=2,
                  label="%s (%.2f MWh)" % (st, tot[st]))
    ax_b2.set_ylim(0, 20.5)
    ax_b2.set_xticks(np.arange(0, 24, 4))
    ax_b2.set_xlim(-0.6, 23.6)
    ax_b2.set_xlabel("Hour of day")
    ax_b2.set_ylabel("Curtailment (MWh/h)")
    _grid(ax_b2, "y")
    ax_b2.legend(loc="upper left", ncol=1, fontsize=7.0, handlelength=1.5,
                 labelspacing=0.3)
    for a in (ax_a1, ax_a2, ax_b1, ax_b2):
        finalize_axes(a)

    check_layout(fig, "fig_5idc_3", checker)
    return save_figure(fig, "fig_5idc_3_ac_mechanism", outdir, checker)


# ================================================================ 一致性断言
def verify_numbers(d, checker):
    num = d["numbers"]
    summary = d["summary"]
    scen_main, scen_stress = d["scen"]["main"], d["scen"]["stress"]
    # ---------- AC replay & audit-artifact reproduction (all 8 cases)
    tags = {"A": "a", "B-Linear": "blinear", "B-AC": "bac", "C": "c"}
    max_res = dict(curtail=0.0, emissions=0.0, cost=0.0)
    max_sum = dict(curtail=0.0, emissions=0.0, cost=0.0)
    ok_rnd = dict(curtail=True, emissions=True)      # vs summary.csv (4-dp)
    ok_rnd_res = dict(curtail=True, emissions=True, cost=True)  # result.json -> summary
    max_cost_ratio = 0.0
    max_load_s = max_vm_s = 0.0
    ok_rnd_load = ok_rnd_vm = True
    max_energy_dev = 0.0
    for sc in ("main", "stress"):
        scen = d["scen"][sc]
        for st in STRATEGIES:
            rep = ac_replay(d, sc, st)
            row = summary_row(d, sc, st)
            res = load_json("results/round3/case14_5idc/%s_%s_result.json"
                            % (sc, tags[st]))
            met = rep["metrics"]
            for k, rv, tol_s in (("curtail", "curtail_mwh", 1e-4),
                                 ("emissions", "emissions_tco2", 1e-4),
                                 ("cost", "cost_usd", 1e-3)):
                max_res[k] = max(max_res[k], abs(met[k] - float(res[rv])))
                max_sum[k] = max(max_sum[k], abs(met[k] - float(row[rv])))
                ok_rnd_res[k] = ok_rnd_res[k] and abs(
                    float(res[rv]) - float(row[rv])) <= tol_s
            # 弃电/排放为线性量，6-dp 存储可直接复现到 1e-4
            ok_rnd["curtail"] = ok_rnd["curtail"] and abs(
                round(met["curtail"], 4) - float(row["curtail_mwh"])) <= 1e-9
            ok_rnd["emissions"] = ok_rnd["emissions"] and abs(
                round(met["emissions"], 4) - float(row["emissions_tco2"])) <= 1e-9
            # 成本含二次项：由 6-dp pg 存储引入的误差上界 = sum |2a*P+b| * 0.5e-6
            bound = 0.0
            for g in range(len(scen["gen_bus"])):
                coef = (2.0 * float(scen["gen_cost"][g][0]) * met["pg"][g]
                        + float(scen["gen_cost"][g][1]))
                bound += float(np.sum(np.abs(coef))) * 0.5e-6
            if bound > 0:
                max_cost_ratio = max(max_cost_ratio,
                                     abs(met["cost"] - float(res["cost_usd"])) / bound)
            max_load_s = max(max_load_s,
                             abs(rep["out"]["summary"]["max_loading"]
                                 - float(row["ac_max_loading"])))
            max_vm_s = max(max_vm_s,
                           abs(rep["out"]["summary"]["min_load_bus_vm"]
                               - float(row["ac_min_bus_vm"])),
                           abs(rep["out"]["summary"]["max_load_bus_vm"]
                               - float(row["ac_max_bus_vm"])))
            ok_rnd_load = ok_rnd_load and abs(
                round(rep["out"]["summary"]["max_loading"], 6)
                - float(row["ac_max_loading"])) <= 1e-9
            ok_rnd_vm = ok_rnd_vm and abs(
                round(rep["out"]["summary"]["min_load_bus_vm"], 5)
                - float(row["ac_min_bus_vm"])) <= 1e-9 and abs(
                round(rep["out"]["summary"]["max_load_bus_vm"], 5)
                - float(row["ac_max_bus_vm"])) <= 1e-9
            energy = float((it_power(d, sc, st)).sum())
            max_energy_dev = max(max_energy_dev, abs(energy - 497.28))
    checker.add("Recomputed curtailment vs full-precision result.json (MWh)",
                max_res["curtail"], 0.0, TOL,
                "case14_5idc/*_result.json (8 artifacts)")
    checker.add("Recomputed emissions vs full-precision result.json (tCO2)",
                max_res["emissions"], 0.0, TOL,
                "case14_5idc/*_result.json (8 artifacts)")
    checker.add_true("Recomputed cost within 6-dp pg rounding bound (USD)",
                     bool(max_cost_ratio <= 1.0),
                     "max raw diff=%.3e USD, observed/bound=%.2f"
                     % (max_res["cost"], max_cost_ratio),
                     "quadratic cost sensitivity to CSV 6-dp pg storage")
    checker.add_true("summary.csv matches full-precision result.json (storage precision)",
                     all(ok_rnd_res.values()),
                     "curtail/emissions <=1e-4; cost <=1e-3 (CSV 3-dp) (all 8 artifacts)",
                     "case14_5idc/summary.csv vs *_result.json")
    checker.add_true("summary.csv curtailment/emissions reproduced from timeseries",
                     all(ok_rnd.values()),
                     "max raw diff: curt=%.2e MWh, emis=%.2e tCO2"
                     % (max_sum["curtail"], max_sum["emissions"]),
                     "case14_5idc/summary.csv (stored precision)")
    checker.add_true("AC replay: max loading & bus voltages match summary",
                     bool(ok_rnd_load and ok_rnd_vm
                          and max_load_s < 1e-5 and max_vm_s < 1e-5),
                     "max loading diff=%.2e, max voltage diff=%.2e"
                     % (max_load_s, max_vm_s),
                     "PYPOWER replay vs summary ac_max_loading/ac_*_bus_vm")
    checker.add("Energy conservation: IT energy per scenario (MWh)",
                max_energy_dev, 0.0, TOL, "5 sites x 24 h, all 8 artifacts")

    # ---------- paper_numbers cross-check (free + shared curtailment)
    key_map = {"A": "a", "B-Linear": "b_linear", "B-AC": "b_ac", "C": "c"}
    for sc in ("main", "stress"):
        for st in STRATEGIES:
            val = float(summary_row(d, sc, st)["curtail_mwh"])
            key = "case14_5idc_%s_%s_curtail_mwh" % (sc, key_map[st])
            checker.add("paper_numbers %s" % key, val, num[key], 1e-8,
                        "report/paper_numbers.json")
            sh = float(d["shared"][(d["shared"]["scenario"] == sc)
                                   & (d["shared"]["strategy"] == st)]
                       ["curtail_mwh"].iloc[0])
            skey = "case14_5idc_shared_%s_%s_curtail_mwh" % (sc, key_map[st])
            checker.add("paper_numbers %s" % skey, sh, num[skey], 1e-8,
                        "report/paper_numbers.json")
            checker.add_true("AC feasible: %s/%s (free & shared)" % (sc, st),
                             bool(summary_row(d, sc, st)["ac_ok"])
                             and bool(d["shared"][(d["shared"]["scenario"] == sc)
                                                  & (d["shared"]["strategy"] == st)]
                                      ["ac_ok"].iloc[0]),
                             "free+shared ac_ok=True", "summary.csv & shared_limit.csv")
    # ---------- Figure 1 annotations
    free = {(sc, st): float(summary_row(d, sc, st)["curtail_mwh"])
            for sc in ("main", "stress") for st in STRATEGIES}
    shared = {(sc, st): float(d["shared"][(d["shared"]["scenario"] == sc)
                                          & (d["shared"]["strategy"] == st)]
                              ["curtail_mwh"].iloc[0])
              for sc in ("main", "stress") for st in STRATEGIES}
    red = 100.0 * (1.0 - free[("stress", "C")] / free[("stress", "A")])
    checker.add("stress C vs A curtailment reduction (%)", red, 94.7, 0.05,
                "case14_5idc/summary.csv")
    for sc in ("main", "stress"):
        checker.add_true("shared-limit monotonicity C <= A (%s)" % sc,
                         shared[(sc, "C")] <= shared[(sc, "A")] + 1e-9,
                         "C=%.4f <= A=%.4f" % (shared[(sc, "C")], shared[(sc, "A")]),
                         "case14_5idc/shared_limit.csv")
    a_main = summary_row(d, "main", "A")
    a_str = summary_row(d, "stress", "A")
    c_main = summary_row(d, "main", "C")
    c_str = summary_row(d, "stress", "C")
    checker.add("C main emission reduction (tCO2)",
                float(a_main["emissions_tco2"]) - float(c_main["emissions_tco2"]),
                33.29, 0.005, "summary.csv")
    checker.add("C main cost reduction (USD)",
                float(a_main["cost_usd"]) - float(c_main["cost_usd"]),
                2335.5, 0.05, "summary.csv")
    checker.add("C stress emission reduction (tCO2)",
                float(a_str["emissions_tco2"]) - float(c_str["emissions_tco2"]),
                60.35, 0.005, "summary.csv")
    checker.add("C stress cost reduction (USD)",
                float(a_str["cost_usd"]) - float(c_str["cost_usd"]),
                4109.3, 0.05, "summary.csv")

    # ---------- Figure 2 annotations
    mig_main = (it_power(d, "main", "C") - it_power(d, "main", "A")).sum(axis=1)
    mig_str = (it_power(d, "stress", "C") - it_power(d, "stress", "A")).sum(axis=1)
    checker.add("main net spatial migration sum (MWh)", float(mig_main.sum()),
                0.0, 1e-4, "site IT power C-A, main")
    checker.add("stress net spatial migration sum (MWh)", float(mig_str.sum()),
                0.0, 1e-4, "site IT power C-A, stress")
    checker.add("main max |per-site migration| (MWh)",
                float(np.max(np.abs(mig_main))), 0.0, 1e-3,
                "main: temporal-only shift")
    checker.add("stress Bus 8 net migration (MWh)", float(mig_str[0]), 60.957,
                1e-3, "case14_5idc/stress timeseries")
    checker.add("stress Bus 14 net migration (MWh)", float(mig_str[4]), -12.04,
                1e-3, "case14_5idc/stress timeseries")
    checker.add_true("stress migration direction: + at PV Bus 8, - at weak-end Bus 14",
                     bool(mig_str[0] > 0 and mig_str[4] < 0),
                     "Bus8=+%.3f, Bus14=%.3f" % (mig_str[0], mig_str[4]),
                     "case14_5idc/stress timeseries")
    for sc in ("main", "stress"):
        avail = (d["ts"][(sc, "A")]["wind_avail"].values
                 + d["ts"][(sc, "A")]["pv_avail"].values)
        checker.add("available wind+PV total (%s, MWh)" % sc,
                    float(avail.sum()), 830.638, TOL,
                    "case14_5idc/%s_timeseries.csv" % sc)
    # ---------- Figure 3 annotations
    rate = np.asarray(scen_stress["rate"], dtype=float)
    rate_base = np.asarray(scen_stress["rate_base"], dtype=float)
    checker.add("stress branch 14 tightened limit (MVA)", float(rate[BR_CORRIDOR]),
                20.6194, TOL, "scenario14_5idc_stress.json rate")
    checker.add("stress branch 14 base limit (MVA)", float(rate_base[BR_CORRIDOR]),
                22.9105, TOL, "scenario14_5idc_stress.json rate_base")
    checker.add("branch 14 x0.90 tightening ratio",
                float(rate[BR_CORRIDOR] / rate_base[BR_CORRIDOR]), 0.90, 1e-6,
                "scenario14_5idc_stress.json")
    # branch 14 is the max-loading branch for all four stress strategies
    ok_max = True
    detail = []
    for st in STRATEGIES:
        rep = ac_replay(d, "stress", st)
        per_hour = rep["loading"].max(axis=1)
        k_hour = int(np.argmax(per_hour))
        k_br = int(np.argmax(rep["loading"][k_hour]))
        ok_max = ok_max and (k_br == BR_CORRIDOR)
        detail.append("%s: max branch %d (%.4f)" % (st, k_br + 1, per_hour[k_hour]))
    checker.add_true("branch 14 is the binding max-loading branch (stress)",
                     ok_max, "; ".join(detail), "PYPOWER replay")
    pa = 100.0 * float(ac_replay(d, "stress", "A")["loading"][:, BR_CORRIDOR].max())
    pc = 100.0 * float(ac_replay(d, "stress", "C")["loading"][:, BR_CORRIDOR].max())
    pb = 100.0 * float(ac_replay(d, "stress", "A")["loading"][:, BR_WEAKEND].max())
    checker.add("branch 14 max loading, A (%)", pa, 100.2446, 1e-3,
                "PYPOWER replay")
    checker.add("branch 14 max loading, C (%)", pc, 99.6688, 1e-3,
                "PYPOWER replay")
    checker.add("branch 17 max loading, A (%)", pb, 90.2200, 1e-2,
                "PYPOWER replay")
    # branch 20 is milder than branch 17 in all stress strategies
    ok_mild = all(float(ac_replay(d, "stress", st)["loading"][:, BR_WEAKEND].max())
                  > float(ac_replay(d, "stress", st)["loading"][:, BR_WEAKEND_ALT].max())
                  for st in STRATEGIES)
    checker.add_true("branch 17 (9-14) is the tighter Bus-14 feeder than branch 20",
                     ok_mild, "branch 17 loading > branch 20 in all strategies",
                     "PYPOWER replay")
    vm14 = {st: (float(ac_replay(d, "stress", st)["vm"][:, BUS14].min()),
                 float(ac_replay(d, "stress", st)["vm"][:, BUS14].max()))
            for st in STRATEGIES}
    ok_v = all(v[0] >= 0.90 - 1e-9 and v[1] <= 1.10 + 1e-9 for v in vm14.values())
    checker.add_true("Bus 14 voltage within 0.90-1.10 p.u. (stress, all strategies)",
                     ok_v, "; ".join("%s: [%.4f, %.4f]" % (st, v[0], v[1])
                                     for st, v in vm14.items()),
                     "PYPOWER replay")
    checker.add_true("C stress residual curtailment < A/B-AC",
                     float(ac_replay(d, "stress", "C")["curtail"].sum())
                     < float(ac_replay(d, "stress", "A")["curtail"].sum()),
                     "C=%.3f MWh" % float(ac_replay(d, "stress", "C")["curtail"].sum()),
                     "case14_5idc/stress_c_timeseries.csv")
    checker.add("C stress residual curtailment (MWh)",
                float(ac_replay(d, "stress", "C")["curtail"].sum()), 5.5933,
                TOL, "case14_5idc/stress_c_timeseries.csv")


# ================================================================ 入口
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=DEFAULT_OUTDIR,
                    help="输出目录（默认 report/figures_5idc）")
    args = ap.parse_args(argv)
    apply_style()
    outdir = args.outdir if os.path.isabs(args.outdir) else _p(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    print("[plot] matplotlib %s | font.family=%s"
          % (matplotlib.__version__, plt.rcParams["font.family"]))
    print("[plot] output -> %s" % common.relpath(outdir))
    data = load_all()
    ck = Checker()
    outputs = []
    outputs += figure1(data, outdir, ck)
    outputs += figure2(data, outdir, ck)
    outputs += figure3(data, outdir, ck)
    verify_numbers(data, ck)
    logpath = os.path.join(outdir, "figure_verification.log")
    ok = ck.report(logpath)
    print("[plot] verification log -> %s" % common.relpath(logpath))
    if not ok:
        print("[plot] FAILED: %d consistency check(s) failed" % ck.failed)
        return 1
    print("[plot] all %d checks passed; %d files written" % (len(ck.rows), len(outputs)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
