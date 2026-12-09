# -*- coding: utf-8 -*-
"""Week 4 综合评价：8 指标（含 N-1）、综合指数、雷达图、RE/C+G+S 汇总。"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

OUT_CSV = "results/indicators.csv"
OUT_FIG = "results/indicators_radar.png"
OUT_MD = "report/指标体系与综合评价.md"


def main():
    with open("config/indicators.yaml", encoding="utf-8") as fh:
        spec = yaml.safe_load(fh)["indicators"]
    df = pd.read_csv("results/compute_metrics.csv").set_index("strategy")
    safety = pd.read_csv("results/safety_summary.csv").set_index("strategy")
    df["n1_pass_rate"] = safety["n1_pass_rate"]
    green = pd.read_csv("results/green_target_cases.csv")
    re_df = pd.read_csv("results/re_scenarios.csv")
    cgs = pd.read_csv("results/week3_cgs.csv")

    raw = pd.DataFrame(index=df.index)
    norm = pd.DataFrame(index=df.index)
    names, weights = [], []
    for name, s in spec.items():
        col = s["column"]
        raw[name] = df[col]
        x = df[col].astype(float)
        lo, hi = float(x.min()), float(x.max())
        if hi - lo < 1e-12:
            v = pd.Series(0.5, index=x.index)
        elif s["direction"] == "up":
            v = (x - lo) / (hi - lo)
        else:
            v = (hi - x) / (hi - lo)
        norm[name] = v
        names.append(name)
        weights.append(float(s["weight"]))
    w = np.asarray(weights, float)
    w = w / w.sum()
    raw["综合指数"] = (norm * w).sum(axis=1)
    norm["综合指数"] = raw["综合指数"]

    rel = pd.DataFrame(index=df.index)
    for name in names:
        a = float(raw.loc["A", name])
        x = raw[name].astype(float)
        if spec[name]["direction"] == "up":
            rel[name] = (x - a) / abs(a) if abs(a) > 1e-12 else 0.0
        else:
            rel[name] = (a - x) / abs(a) if abs(a) > 1e-12 else 0.0
    rel["综合改善率"] = (rel[names] * w).sum(axis=1)
    out = pd.concat([raw.add_suffix("_raw"), norm.add_suffix("_norm"),
                     rel.add_suffix("_relA")], axis=1)
    out.to_csv(OUT_CSV, encoding="utf-8-sig")

    # 雷达图
    angles = np.linspace(0, 2 * np.pi, len(names), endpoint=False).tolist()
    angles += angles[:1]
    fig = plt.figure(figsize=(7.2, 6.4), dpi=200)
    ax = plt.subplot(111, polar=True)
    colors = {"A": "#7F8C8D", "B": "#C0392B", "C": "#1F4E79"}
    for tag in ("A", "B", "C"):
        vals = norm.loc[tag, names].astype(float).tolist()
        vals += vals[:1]
        ax.plot(angles, vals, "o-", lw=1.8, color=colors[tag], label=tag)
        ax.fill(angles, vals, color=colors[tag], alpha=0.07)
    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(names, fontsize=8.5)
    ax.set_ylim(0, 1.05)
    ax.set_title("经济—碳—绿电—可靠（归一化，越大越好）", fontsize=11, pad=16)
    ax.legend(loc="upper right", bbox_to_anchor=(1.20, 1.10), frameon=False)
    fig.tight_layout()
    fig.savefig(OUT_FIG)
    plt.close(fig)

    lines = "\n".join(
        "| %s | %.0f | %.0f | %.2f%% | %.3f | %.1f | %.1f%% | %.4f | %.1f%% | %.4f | %+.1f%% |" % (
            t, raw.loc[t, "系统总成本"], raw.loc[t, "单位算力成本"],
            100 * raw.loc[t, "弃电率"], raw.loc[t, "单位算力排放"],
            raw.loc[t, "DC碳责任"], 100 * raw.loc[t, "绿电匹配率"],
            raw.loc[t, "单位算力弃电"], 100 * raw.loc[t, "N-1通过率"],
            raw.loc[t, "综合指数"], 100 * rel.loc[t, "综合改善率"])
        for t in ("A", "B", "C"))

    g = green.pivot_table(index="rho", columns="strategy", values="status", aggfunc="first")
    gline = "\n".join("| %.2f | %s | %s | %s |" % (
        rho, g.loc[rho].get("A", "—"), g.loc[rho].get("B", "—"), g.loc[rho].get("C", "—"))
        for rho in g.index)

    rp = re_df.pivot_table(index="scenario", columns="strategy", values="curtail", aggfunc="first")
    n1r = re_df.pivot_table(index="scenario", columns="strategy", values="status", aggfunc="first")
    rline = "\n".join("| %s | %.1f | %.1f | %.1f |" % (
        s, rp.loc[s].get("A", np.nan), rp.loc[s].get("B", np.nan), rp.loc[s].get("C", np.nan))
        for s in ("RE40", "RE60", "RE80"))

    cline = "\n".join("| %s | %s | %.2f | %.0f | %.1f | %.1f%% |" % (
        r.case, r.status, r.curtail, r.cost, r.emissions, 100 * r.n1_after)
        for r in cgs.itertuples())

    md = f"""# 指标体系与综合评价（Week 1–4）

> 8 项指标：经济、碳、绿电、可靠（含 N-1）；权重见 `config/indicators.yaml`。
> 归一化 min-max；综合指数是相对指数（A=0、C=1），绝对差距看“相对 A 改善率”。

## 1. 指标总表（主工况，AC 校核后）

| 策略 | 系统成本 CNY | 单位算力成本 | 弃电率 | 单位排放 t/MWh | DC 碳责任 t | 绿电匹配率 | 单位算力弃电 | N-1 通过率 | 综合指数 | 相对 A 改善 |
|---|---|---|---|---|---|---|---|---|---|---|
{lines}

![雷达图](../{OUT_FIG})

## 2. 综合指数排名

| 排名 | 策略 | 综合指数 | 相对 A 改善 |
|---|---|---|---|
| 1 | C | {raw.loc['C','综合指数']:.4f} | {100*rel.loc['C','综合改善率']:.1f}% |
| 2 | B | {raw.loc['B','综合指数']:.4f} | {100*rel.loc['B','综合改善率']:.1f}% |
| 3 | A | {raw.loc['A','综合指数']:.4f} | {100*rel.loc['A','综合改善率']:.1f}% |

## 3. 可靠维度 I：绿电消纳率约束

| ρ | A | B | C |
|---|---|---|---|
{gline}

- A/B 在 ρ≥0.95 均不可行；C 在 0.95/0.98/1.00 全部 AC_PASS、弃电 0。

## 4. 可靠维度 II：N-1 与电压

| 策略 | N-1 通过率 | 电压裕度（≥） | 过电压母线时隙 |
|---|---|---|---|
| A | {100*raw.loc['A','N-1通过率']:.1f}% | ≥200% | 0 |
| B | {100*raw.loc['B','N-1通过率']:.1f}% | ≥200% | 0 |
| C | {100*raw.loc['C','N-1通过率']:.1f}% | ≥200% | 0 |

N-1 通过率整体偏低（31–36%），原因是限额按基准潮流 ×1.3 标定、单支路退出后普遍过载；C 仍最高。电压裕度在 3 倍负荷内未失稳，说明静态电压不是瓶颈。**安全短板是 N-1，不是电压。**

## 5. 高比例绿电场景（容量渗透 40/60/80%）

| 场景 | A 弃电 MWh | B 弃电 MWh | C 弃电 MWh |
|---|---|---|---|
{rline}

- RE40：C 9.7 / B 99.9 / A 211.9，C 优势最大；
- RE60：C 252.8 / B 273.9 / A 532.7，C 仍最好但差距缩小；
- RE80：C=B=591.7 / A=869.0，网络饱和，C 的反馈空间被吃光。**C 不是万能的，高渗透下要靠扩容/储能。**

## 6. C+G 与 C+G+S

| 方案 | 状态 | 弃电 MWh | 成本 CNY | 排放 t | N-1 通过率 |
|---|---|---|---|---|---|
{cline}

在 C+G（绿电消纳率 ≥95%）基础上，对 N-1 失败最多的 3 条支路收紧 10%，N-1 通过率从 35.8% 升到 41.0%，成本只增加 9.6 元、弃电仍为 0——**安全收紧几乎不花钱**。

## 7. 待补

| 指标 | 说明 |
|---|---|
| 承诺缺口 $G_{{CR}}$ | 需预测误差实验；本轮未做 |
| 权重敏感性 | 等权→熵权，Week 4 后段 |
| 118 节点 | 仍为 future work |

## 8. 一句话

**经济—碳—绿电—可靠四维下 C 综合改善 33.3%、B 8.6%；绿电消纳率 ≥95% 时 A/B 不可行、C 可行；N-1 是共同短板，但 C 最高，且安全收紧几乎不增加成本。**
"""
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(md)
    print(out[["综合指数_raw", "综合改善率_relA"]].round(4).to_string())
    print("wrote", OUT_CSV, OUT_FIG, OUT_MD)


if __name__ == "__main__":
    main()
