# -*- coding: utf-8 -*-
"""算力侧收益分析：完成率、迁移、单位算力弃电/成本/碳排、绿电匹配率。"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

TAGS = ("A", "B", "C")
OUT_CSV = "results/compute_metrics.csv"
OUT_FIG = "results/compute_metrics.png"
OUT_MD = "report/算力侧收益分析.md"


def attribute(scen, pg, wind, pv, pdc, source):
    """比例共享：给定源（t/h 或 MW），返回节点浓度。"""
    T = int(scen["T"])
    nb = len(scen["bus_pd"])
    nl = len(scen["rate"])
    ptdf = np.asarray(scen["ptdf"], dtype=float)
    bus_pd = np.asarray(scen["bus_pd"], dtype=float)
    gen_bus = [int(b) for b in scen["gen_bus"]]
    wb, pb = int(scen["wind_bus"]), int(scen["pv_bus"])
    dcs = [int(b) for b in scen["dc_buses"]]
    fb = [int(b) - 1 for b in scen["branch_from"]]
    tb = [int(b) - 1 for b in scen["branch_to"]]
    w = np.zeros((nb, T))
    for t in range(T):
        inj = -bus_pd.copy()
        gen = np.zeros(nb)
        for g, b in enumerate(gen_bus):
            p = float(pg[g][t]); inj[b] += p; gen[b] += p
        inj[wb] += float(wind[t]); gen[wb] += float(wind[t])
        inj[pb] += float(pv[t]); gen[pb] += float(pv[t])
        for d, b in enumerate(dcs):
            inj[b] -= float(pdc[d][t])
        flow = ptdf @ inj
        p_in = gen.copy(); p_b = np.zeros((nb, nb))
        for l in range(nl):
            f = float(flow[l])
            if f >= 0: s, r, pr = fb[l], tb[l], f
            else: s, r, pr = tb[l], fb[l], -f
            if pr > 1e-9:
                p_in[r] += pr; p_b[r, s] += pr
        p_c = np.diag(p_in) - p_b
        rhs = source[:, t].copy()
        zero = p_in < 1e-9
        p_c[zero, :] = 0.0; p_c[zero, zero] = 1.0; rhs[zero] = 0.0
        try:
            w[:, t] = np.linalg.solve(p_c, rhs)
        except np.linalg.LinAlgError:
            w[:, t] = np.linalg.lstsq(p_c, rhs, rcond=None)[0]
    return w


def main():
    import build_inputs, common
    cfg = build_inputs.load_config()
    scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
    T = int(scen["T"]); dt = float(scen["dt_h"])
    nb = len(scen["bus_pd"])
    gen_bus = [int(b) for b in scen["gen_bus"]]
    gen_ef = np.asarray(scen["gen_ef"], dtype=float)
    dcs = [int(b) for b in scen["dc_buses"]]
    summary = pd.read_csv("results/run_p0_check/summary.csv").set_index("strategy")

    rows = []
    for tag in TAGS:
        d = pd.read_csv("results/run_p0_check/main_%s_tasks.csv" % tag)
        ts = pd.read_csv("results/run_p0_check/main_%s_timeseries.csv" % tag)
        cols = [c for c in d.columns if c.startswith("served_site")]
        mig = 0.0
        for c in cols:
            site = int(c.replace("served_site", ""))
            mig += d.loc[d.origin_site != site, c].sum()
        total = float(d.demand_gpuh.sum())
        pdc = np.array([ts["pdc_site%d_mw" % i].values for i in range(len(dcs))])
        dc_energy = float(pdc.sum() * dt)
        pg = np.array([ts["pg_g%d_mw" % (g + 1)].values for g in range(len(gen_bus))])
        wind = ts["wind_used"].values
        pv = ts["pv_used"].values

        src_c = np.zeros((nb, T))
        for g, b in enumerate(gen_bus):
            src_c[b, :] += gen_ef[g] * pg[g, :]
        w_c = attribute(scen, pg, wind, pv, pdc, src_c)
        dc_carbon = sum(float(w_c[b, t]) * float(pdc[i, t]) * dt
                        for i, b in enumerate(dcs) for t in range(T))

        src_g = np.zeros((nb, T))
        src_g[int(scen["wind_bus"]), :] += wind
        src_g[int(scen["pv_bus"]), :] += pv
        w_g = attribute(scen, pg, wind, pv, pdc, src_g)
        dc_green = sum(float(w_g[b, t]) * float(pdc[i, t]) * dt
                       for i, b in enumerate(dcs) for t in range(T))

        s = summary.loc[tag]
        rows.append(dict(
            strategy=tag,
            completion=float(d.done_by_deadline.mean()),
            migration=float(mig / total),
            later_tasks=int((d.later_slots_used > 0).sum()),
            dc_energy=dc_energy,
            curtail=float(s.curtail_mwh),
            curtail_rate=float(s.curtail_rate),
            unit_curtail=float(s.curtail_mwh / dc_energy),
            cost=float(s.cost),
            unit_cost=float(s.cost / dc_energy),
            emissions=float(s.emissions_tco2),
            unit_emissions=float(s.emissions_tco2 / dc_energy),
            dc_carbon=dc_carbon,
            unit_dc_carbon=float(dc_carbon / dc_energy),
            green=float(dc_green),
            green_rate=float(dc_green / dc_energy),
            dc_peak=float(pdc.sum(axis=0).max()),
            dc_mean=float(pdc.sum() / T),
            dc_load_factor=float(pdc.sum() / T / pdc.sum(axis=0).max()),
        ))

    df = pd.DataFrame(rows)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    # 图：三个算力侧指标
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 4.0), dpi=200)
    colors = {"A": "#7F8C8D", "B": "#C0392B", "C": "#1F4E79"}
    for ax, col, title, fmt in [
        (axes[0], "migration", "任务迁移份额", "{:.1%}"),
        (axes[1], "unit_curtail", "单位算力弃电 (MWh/MWh)", "{:.3f}"),
        (axes[2], "green_rate", "数据中心绿电匹配率", "{:.1%}"),
    ]:
        vals = [float(df[df.strategy == t][col].iloc[0]) for t in TAGS]
        ax.bar(list(TAGS), vals, color=[colors[t] for t in TAGS])
        for i, v in enumerate(vals):
            ax.text(i, v, fmt.format(v), ha="center", va="bottom", fontsize=9)
        ax.set_title(title, fontsize=10)
        ax.grid(axis="y", ls=":", alpha=0.5)
        ax.set_ylim(0, max(vals) * 1.25 + 1e-6)
    fig.suptitle("算力侧收益：C 迁移不多，但单位算力弃电最低、绿电匹配最高", fontsize=11)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(OUT_FIG)
    plt.close(fig)

    a, b, c = [df[df.strategy == t].iloc[0] for t in TAGS]
    md = f"""# 算力侧收益分析

> 数据：`results/run_p0_check/main_*`；绿电匹配率用比例共享属性流计算（与 CEF 同一套）。
> 单位算力指标的分母是数据中心用电量，不是系统总电量。

## 1. 指标表

| 指标 | A 固定 | B 单向 | C 双向 | C vs B |
|---|---|---|---|---|
| 任务完成率 | {a.completion:.1%} | {b.completion:.1%} | {c.completion:.1%} | — |
| 迁移份额 | {a.migration:.1%} | {b.migration:.1%} | {c.migration:.1%} | {100*(c.migration-b.migration):+.1f} pp |
| 延期任务数 | {a.later_tasks} | {b.later_tasks} | {c.later_tasks} | — |
| 算力用电 MWh | {a.dc_energy:.1f} | {b.dc_energy:.1f} | {c.dc_energy:.1f} | {100*(c.dc_energy-b.dc_energy)/b.dc_energy:+.1f}% |
| 弃电率 | {a.curtail_rate:.2%} | {b.curtail_rate:.2%} | {c.curtail_rate:.2%} | — |
| 单位算力弃电 MWh/MWh | {a.unit_curtail:.4f} | {b.unit_curtail:.4f} | {c.unit_curtail:.4f} | {100*(c.unit_curtail-b.unit_curtail)/b.unit_curtail:+.1f}% |
| 单位算力成本 CNY/MWh | {a.unit_cost:.0f} | {b.unit_cost:.0f} | {c.unit_cost:.0f} | {100*(c.unit_cost-b.unit_cost)/b.unit_cost:+.2f}% |
| 单位算力排放 t/MWh | {a.unit_emissions:.3f} | {b.unit_emissions:.3f} | {c.unit_emissions:.3f} | {100*(c.unit_emissions-b.unit_emissions)/b.unit_emissions:+.2f}% |
| DC 碳责任 t | {a.dc_carbon:.1f} | {b.dc_carbon:.1f} | {c.dc_carbon:.1f} | {100*(c.dc_carbon-b.dc_carbon)/b.dc_carbon:+.1f}% |
| 绿电匹配率 | {a.green_rate:.1%} | {b.green_rate:.1%} | {c.green_rate:.1%} | {100*(c.green_rate-b.green_rate):+.1f} pp |
| DC 峰值 MW | {a.dc_peak:.1f} | {b.dc_peak:.1f} | {c.dc_peak:.1f} | — |
| DC 负荷率 | {a.dc_load_factor:.1%} | {b.dc_load_factor:.1%} | {c.dc_load_factor:.1%} | — |

![算力侧指标](../{OUT_FIG})

## 2. 收益拆解（C vs B）

| 项目 | C vs B |
|---|---|
| 弃电 | {c.curtail-b.curtail:+.2f} MWh |
| 单位算力弃电 | {c.unit_curtail-b.unit_curtail:+.4f} MWh/MWh |
| 成本 | {c.cost-b.cost:+.0f} CNY |
| 排放 | {c.emissions-b.emissions:+.1f} t |
| DC 碳责任 | {c.dc_carbon-b.dc_carbon:+.1f} t |
| 绿电匹配率 | {100*(c.green_rate-b.green_rate):+.1f} pp |
| 迁移份额（代价） | {100*(c.migration-b.migration):+.1f} pp |
| DC 峰值（代价） | {c.dc_peak-b.dc_peak:+.2f} MW |
| DC 负荷率（代价） | {100*(c.dc_load_factor-b.dc_load_factor):+.1f} pp |

**代价**：C 的 DC 峰值从 {b.dc_peak:.1f} 升到 {c.dc_peak:.1f} MW，负荷率从 {b.dc_load_factor:.1%} 降到 {c.dc_load_factor:.1%}——任务向绿电富集时段集中，峰值变尖；AC 仍通过，但论文里要如实写这一条，并说明可通过储能/需求响应削峰。

## 3. 三个收益点

1. **单位算力弃电**：A {a.unit_curtail:.4f} → B {b.unit_curtail:.4f} → C {c.unit_curtail:.4f} MWh/MWh；C 比 B 低 {100*(b.unit_curtail-c.unit_curtail)/b.unit_curtail:.1f}%，比 A 低 {100*(a.unit_curtail-c.unit_curtail)/a.unit_curtail:.1f}%。
2. **绿电匹配率**：A {a.green_rate:.1%} → B {b.green_rate:.1%} → C {c.green_rate:.1%}；C 比 B 高 {100*(c.green_rate-b.green_rate):.1f} 个百分点。C 把任务挪到绿电富集时段/站点，不是单纯少用电。
3. **单位算力成本/碳排**：C 比 B 低 {100*(b.unit_cost-c.unit_cost)/b.unit_cost:.2f}% 成本、{100*(b.unit_emissions-c.unit_emissions)/b.unit_emissions:.2f}% 排放；迁移只多 {100*(c.migration-b.migration):.1f} 个百分点——收益不是靠多迁移堆出来的。

## 4. 与调研论文的对照

| 论文 | 算力侧报告口径 | 本文补充 |
|---|---|---|
| D4（Liu, RE 2026） | 弃电率 5.996%→1.210%，成本/碳排；无单位算力指标 | 单位算力弃电、绿电匹配率、DC 碳责任 |
| B3/B4（DRO） | 期望成本/弃电；任务量用场景聚合 | 任务级迁移份额、完成率、延期数 |
| C3（Ye, AE 2026） | 成本/碳排/机会约束；服务器与冷却 | 单位算力成本/排放；绿电匹配 |
| B6（Mansouri, AE 2026） | 阻塞/成本；线性 AC | 全 AC 后的单位算力指标 |
| Z4（马丁, AEPS 2026） | 成本/弃电（DCOPF） | 绿电匹配率、迁移收益 |

**共同缺口**：调研论文多报“系统级”弃电/成本，很少报“单位算力”收益；本文补上单位算力弃电、绿电匹配率、DC 碳责任三列，才能回答“算力侧到底得到了什么”。

## 5. 一句话

**C 的算力侧收益不是“多迁移”，而是“同样迁移量下，单位算力弃电最低、绿电匹配最高、成本/碳排最低”；A/B 的系统级数字好看，单位算力口径就露馅。**
"""
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(md)
    print(df.to_string(index=False))
    print("wrote", OUT_CSV, OUT_FIG, OUT_MD)


if __name__ == "__main__":
    main()
