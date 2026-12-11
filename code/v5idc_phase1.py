#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""5-IDC（IEEE 14 节点 × 5 计算中心）第一阶段确定性 / 敏感性轻量模块。

所有结果独立写入 ``results/v5idc/<module>/``，不读改 `results/round3|round4`
既有文件（仅只读引用封版 config/case14_5idc.yaml 与 data/processed 场景），
统一主口径：默认求解器 + ``min_migration``；开环策略（B-AC / B-Carbon* / B-TOU）
一律 qaware 规划 -> 冻结任务 -> 真实限额 AC 执行。

模块
----
    baselines      A / B-TOU / B-Carbon-avg / B-Carbon-MEF / C（主/压）+ 24h 聚合功率
    ees_cost       主工况 EES 0/20/40/80/120 MWh（A、B-Linear）+ 迁移成本扫描（主/压）
    pue_baseload   动态 PUE(t)（主/压）+ 静态基础负荷 15/25/35%%（主）
    sensitivity    四维单因素敏感性（主）：支路限额/可迁移份额/截止期/风光渗透率
    robust_det     3 tie-break × 2 solver × 4 策略 × 主/压 = 48 次运行

用法
----
    python code/v5idc_phase1.py --what baselines,ees_cost,pue_baseload,sensitivity,robust_det
    python code/v5idc_phase1.py --what all
"""
import argparse
import copy
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accheck  # noqa: E402,F401  (保持与封版同依赖面)
import case14_5idc as C5  # noqa: E402
import common  # noqa: E402
import experiment  # noqa: E402
import qaware as qa  # noqa: E402
import rolling  # noqa: E402
import round3 as R  # noqa: E402
import round4 as R4  # noqa: E402
import round4_models as R4M  # noqa: E402

ROOT = common.ROOT
V5 = "results/v5idc"
TIE = "min_migration"
COMBOS = (("A", "A", "naive"), ("B-Linear", "B", "naive"),
          ("B-AC", "B", "qaware"), ("C", "C", "naive"))
TIE_BREAKS = ("none", "min_migration", "max_migration")
SOLVERS = (("default", None), ("barrier", {"Method": 2, "Seed": 42}))


# ==================================================================== 通用工具
def v5(*parts):
    return common.path(V5, *parts)


def ensure(*parts):
    return common.ensure_dir(v5(*parts))


def cfg5():
    c = C5.load_cfg()
    return c


def load_scens(cfg=None):
    cfg = cfg or cfg5()
    return C5.load_scenarios(cfg)


def _tag(name):
    return str(name).replace("/", "_").replace(" ", "_")


def refresh_qaware(cfg, scen):
    """场景结构变化后重算 qaware 规划限额（只读、不落盘）。"""
    s = copy.deepcopy(scen)
    s.pop("rate_mw_qaware", None)
    s.pop("qaware_stats", None)
    try:
        lim = qa.add_qaware_limits(cfg, s)
        if lim:
            s["rate_mw_qaware"] = lim["rate_mw_qaware"]
            s["qaware_stats"] = lim.get("q_stats")
    except Exception as exc:  # noqa: BLE001
        print("[v5][warn] qaware 重算失败：%s" % exc)
    return s


def _solver_section(params):
    sec = {}
    for k, val in (params or {}).items():
        name = {"Method": "method", "Seed": "seed"}.get(k, k)
        sec[name] = val
    return sec


def run_exact(scen, strategy, planner, cfg, caps, tie, solver_params=None,
              ees_cfg=None, migration_cost=0.0):
    """严格求解器参数口径（robust_det 用；不做求解器回退）。"""
    cfg_e = copy.deepcopy(cfg)
    if solver_params:
        cfg_e["solver"] = _solver_section(solver_params)
    else:
        cfg_e.pop("solver", None)
    if planner == "qaware":
        plan = rolling.solve_plan(scen, cfg_e, planner="qaware", caps=caps,
                                  tie_break=tie, migration_cost=migration_cost,
                                  name="v5_exact_plan")
        if plan.get("solve_status") not in ("OPTIMAL", "SUBOPTIMAL"):
            return dict(status="DA_SOLVE_%s" % plan.get("solve_status"),
                        curtail_mwh=None, ac_ok=False, n_rounds=0, rounds=[])
        x_fix = np.asarray(plan["x"], dtype=float)
        res = rolling.ac_loop(scen, cfg_e, rolling._rates(scen, "naive"), "flex",
                              x_fix=x_fix, caps=caps, tie_break=tie,
                              migration_cost=migration_cost)
        res["da_curtail_mwh"] = plan.get("curtail_mwh")
        return res
    return experiment.run_group(scen, strategy, cfg_e, caps=caps, out_dir=None,
                                planner="naive", tie_break=tie,
                                migration_cost=migration_cost, ees_cfg=ees_cfg,
                                solver_params=solver_params, keep_sol=True)


def write_artifacts(outdir, scen, tag, label, res, caps, extra=None):
    """审计产物：result.json + timeseries.csv（不写 x.npz，控制仓库体积）。"""
    common.ensure_dir(outdir)
    stem = os.path.join(outdir, "%s_%s" % (_tag(tag), label.replace("-", "").lower()))
    sol = res.get("sol") or res
    if sol is None or sol.get("pg") is None:
        common.dump_json(dict(scenario=tag, strategy=label,
                              status=res.get("status"), ac_ok=res.get("ac_ok"),
                              curtail_mwh=res.get("curtail_mwh"),
                              caps=caps, extra=extra or {}),
                         stem + "_result.json")
        return None
    T = int(scen["T"])
    pg = np.asarray(sol["pg"], dtype=float)
    wind = np.asarray(sol["wind_used"], dtype=float)
    pv = np.asarray(sol["pv_used"], dtype=float)
    pdc = np.asarray(sol["pdc"], dtype=float)
    x = np.asarray(sol["x"], dtype=float)
    aw = np.asarray(scen["wind_avail"], dtype=float)
    ap = np.asarray(scen["pv_avail"], dtype=float)
    curtail = float(np.sum(aw - wind) + np.sum(ap - pv))
    payload = dict(
        scenario=tag, strategy=label, status=res.get("status"),
        curtail_mwh=round(curtail, 6),
        avail_mwh=round(float(np.sum(aw) + np.sum(ap)), 6),
        wind_used_mwh=round(float(np.sum(wind)), 6),
        pv_used_mwh=round(float(np.sum(pv)), 6),
        emissions_tco2=res.get("emissions_tco2"),
        cost_usd=res.get("cost"),
        rounds=res.get("n_rounds"), ac_ok=res.get("ac_ok"),
        ac=res.get("ac"), caps=caps,
        limit_changes=scen.get("limit_changes") or {},
        dc_energy_by_site_gpuh=[round(float(v), 6) for v in
                                (x.sum(axis=(0, 2)) * 1.0).tolist()],
        meta=extra or {},
    )
    common.dump_json(payload, stem + "_result.json")
    ts = dict(hour=np.arange(T), wind_avail=aw.round(6), pv_avail=ap.round(6),
              wind_used=wind.round(6), pv_used=pv.round(6),
              curtail_mwh=(aw + ap - wind - pv).round(6))
    for g in range(pg.shape[0]):
        ts["pg_%d" % g] = pg[g].round(6)
    for d in range(pdc.shape[0]):
        ts["pdc_site%d" % d] = pdc[d].round(6)
    # EES 审计列（若该运行启用站内储能）：净站点功率 = base + IT + charge - discharge
    if sol.get("ees_charge_mw") is not None:
        chg = np.asarray(sol["ees_charge_mw"], dtype=float)
        dis = np.asarray(sol["ees_discharge_mw"], dtype=float)
        soc = np.asarray(sol.get("ees_soc_mwh") or [], dtype=float)
        for d in range(chg.shape[0]):
            ts["ees_charge_site%d_mw" % d] = chg[d].round(6)
            ts["ees_discharge_site%d_mw" % d] = dis[d].round(6)
        if soc.ndim == 2 and soc.shape[0] == chg.shape[0]:
            for d in range(soc.shape[0]):
                ts["ees_soc_site%d_mwh_tplus1" % d] = soc[d, 1:].round(6)
    pd.DataFrame(ts).to_csv(stem + "_timeseries.csv", index=False,
                            encoding="utf-8-sig")
    return payload


def record(outdir, scen, tag, label, res, caps, module, wall, extra=None,
           solver="default", tie=TIE, ees_mwh=0.0, migration_cost=0.0):
    payload = write_artifacts(outdir, scen, tag, label, res, caps,
                              extra=dict(extra or {}, solver=solver,
                                         tie_break=tie,
                                         ees_mwh_total=float(ees_mwh),
                                         migration_cost=float(migration_cost)))
    e = dict(extra or {})
    row = R._std_row(res, scenario=tag, strategy=label, module=module,
                     wall_s=round(float(wall), 3), solver=solver,
                     tie_break=str(tie),
                     migration_cost_usd_per_gpuh=float(migration_cost),
                     ees_mwh_total=float(ees_mwh))
    row.update({k: e[k] for k in e})
    if payload is not None:
        row["ac_ok"] = bool(payload.get("ac_ok"))
        row["curtail_mwh"] = payload.get("curtail_mwh")
    return row


def append(path, rows, keys, rename_ok=True):
    if not rows:
        return
    try:
        R._append_rows(path, rows, keys)
    except Exception:  # noqa: BLE001
        # 列不一致时按并集整写
        old = pd.read_csv(path).to_dict("records") if os.path.exists(path) else []
        pd.DataFrame(old + rows).to_csv(path, index=False, encoding="utf-8-sig")


def caps_from_a(scen, cfg, tie=TIE):
    a0 = R._static_run(scen, "A", cfg, caps=None, tie_break=tie, keep_sol=False)
    margin = float(cfg["objective"]["cap_margin"])
    if a0.get("curtail_mwh") is None:
        return a0, dict(cost=None, emissions=None)
    return a0, R._caps(a0, margin)


def write_meta(path, **kwargs):
    kwargs.setdefault("created", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    kwargs.setdefault("grid", "ieee14_5idc")
    kwargs.setdefault("tie_break", TIE)
    kwargs.setdefault("note", "统一主口径：默认求解器 + min_migration；"
                              "开环策略 qaware 规划 -> 冻结任务 -> 真实限额 AC 执行")
    common.dump_json(kwargs, path)


# ==================================================================== 模块 1：外部基线
def mod_baselines(cfg):
    root = ensure("baselines")
    adir = ensure("baselines", "artifacts")
    path = os.path.join(root, "summary.csv")
    keys = ["scenario", "strategy"]
    rows = []
    scen_all = load_scens(cfg)
    meta, agg = {}, []
    cp = float(cfg["round3"]["carbon_price_usd_per_tco2"])
    tou = R._tou_prices(cfg, 24)
    for name in ("main", "stress"):
        scen = scen_all[name]
        tag = "baselines_%s" % name
        t0 = time.time()
        a0 = R._static_run(scen, "A", cfg, caps=None, tie_break=TIE, keep_sol=False)
        caps = R._caps(a0, float(cfg["objective"]["cap_margin"]))
        # 与 WP2 归档口径一致：A 组也在 caps（=A0*0.95/0.95 上限）下执行
        a_cap = R._static_run(scen, "A", cfg, caps=caps, tie_break=TIE, keep_sol=True)
        rows.append(record(adir, scen, tag, "A", a_cap, caps, "baselines",
                           time.time() - t0, extra=dict(role="baseline-anchor"),
                           solver="default"))
        print("[v5-base] %-6s A curt=%s（caps 口径）" % (name, R._f(a_cap.get("curtail_mwh"), 4)))
        # A 组规划执行点（固定任务、真实限额）用于碳强度 / MEF 信号
        a_plan = R4._a_plan_dispatch(scen, cfg)
        nbus = len(scen["bus_pd"])
        ci_avg, ci_avg_t = R._carbon_intensity_from_a(cfg, scen)
        mef_res = R4M.mef_from_dispatch(scen, cfg, a_plan["wind_used"],
                                        a_plan["pv_used"], a_plan["pdc"])
        mef = np.asarray(mef_res["mef"], dtype=float)
        ci_mef = np.tile(mef[None, :], (nbus, 1))
        rate_q = rolling._rates(scen, "qaware")
        signals = (("B-TOU", dict(tou=tou)),
                   ("B-Carbon-avg", dict(carbon_ci=ci_avg, carbon_price=cp)),
                   ("B-Carbon-MEF", dict(carbon_ci=ci_mef, carbon_price=cp)))
        peaks = {}
        for label, kw in signals:
            t1 = time.time()
            jm = rolling.model_mod.JointModel(
                scen, rate_q, task_mode="flex",
                name="v5_%s_%s" % (name, label),
                time_limit=cfg["runtime"]["time_limit_s"],
                threads=cfg["runtime"]["threads"], solver_params=None)
            if label == "B-TOU":
                solp = jm.solve_cost(tou=kw.get("tou"))
            else:
                solp = jm.solve_cost(carbon_ci=kw.get("carbon_ci"),
                                     carbon_price=kw.get("carbon_price", 0.0))
            if solp.get("solve_status") != "OPTIMAL":
                rows.append(R._std_row(dict(status="PLAN_%s" % solp.get("solve_status"),
                                            ac_ok=False, curtail_mwh=None),
                                       scenario=tag, strategy=label,
                                       module="baselines", wall_s=round(time.time() - t1, 3),
                                       solver="default", tie_break=TIE,
                                       migration_cost_usd_per_gpuh=0.0,
                                       ees_mwh_total=0.0, role="external"))
                print("[v5-base] %-6s %-14s 规划失败 %s" % (name, label,
                                                            solp.get("solve_status")))
                continue
            x_fix = np.asarray(solp["x"], dtype=float)
            res = rolling.ac_loop(scen, cfg, rolling._rates(scen, "naive"), "flex",
                                  x_fix=x_fix, caps=caps, tie_break=TIE)
            res["da_curtail_mwh"] = float(solp["curtail_mwh"])
            wall = time.time() - t1
            pdc_t = float(scen["kappa"]) * x_fix.sum(axis=1).sum(axis=0)
            peaks[label] = dict(
                status="OPTIMAL",
                pdc_total_hourly_mw=[round(float(v), 6) for v in pdc_t],
                max_hourly_mw=round(float(pdc_t.max()), 6),
                min_hourly_mw=round(float(pdc_t.min()), 6),
                peak_over_mean=round(float(pdc_t.max()
                                           / max(float(pdc_t.mean()), 1e-9)), 6))
            rows.append(record(adir, scen, tag, label, res, caps, "baselines",
                               wall, solver="default",
                               extra=dict(role="external",
                                          da_curtail_mwh=round(float(solp["curtail_mwh"]), 4),
                                          plan_cost_usd=round(float(solp.get("cost", 0.0)), 3))))
            print("[v5-base] %-6s %-14s DA=%7.3f RT=%7.3f ac=%s (%.1fs)"
                  % (name, label, solp["curtail_mwh"],
                     res.get("curtail_mwh") or -1, res.get("ac_ok"), wall))
        # C 参照（连续闭环）
        t2 = time.time()
        c_res = R._static_run(scen, "C", cfg, caps=caps, planner="naive",
                              tie_break=TIE, keep_sol=True)
        rows.append(record(adir, scen, tag, "C", c_res, caps, "baselines",
                           time.time() - t2, solver="default",
                           extra=dict(role="reference")))
        meta[name] = dict(
            A_curtail_mwh=R._r(a0.get("curtail_mwh")),
            C_curtail_mwh=R._r(c_res.get("curtail_mwh")),
            carbon_price_usd_per_tco2=cp,
            avg_ci_tco2_per_mwh=[round(float(v), 6) for v in ci_avg_t],
            avg_ci_mean=round(float(ci_avg_t.mean()), 6),
            mef_tco2_per_mwh=[round(float(v), 6) for v in mef],
            mef_mean=round(float(mef.mean()), 6),
            mef_min=round(float(mef.min()), 6),
            mef_max=round(float(mef.max()), 6),
            mef_site_tco2_per_mwh=[[round(float(v), 6) for v in row]
                                   for row in mef_res["mef_site"]],
            mef_fallback_perturbations=int(mef_res["fallback"]),
            mef_delta_mw=float(mef_res["delta_mw"]),
            plan_peaks=peaks,
        )
        # 24h 聚合功率曲线（逐时总算力电功率，MW）
        for label in ("A", "B-TOU", "B-Carbon-avg", "B-Carbon-MEF", "C"):
            rrow = [r for r in rows if r.get("scenario") == tag
                    and r.get("strategy") == label]
            if not rrow:
                continue
            stem = os.path.join(adir, "%s_%s_timeseries.csv"
                                % (tag, label.replace("-", "").lower()))
            if os.path.exists(stem):
                df = pd.read_csv(stem, encoding="utf-8-sig")
                cols = [c for c in df.columns if c.startswith("pdc_site")]
                agg.append(dict(hour=df["hour"].values, run="%s|%s" % (name, label),
                                pdc_total_mw=df[cols].sum(axis=1).round(6).values))
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")
    if agg:
        out = pd.DataFrame([dict(hour=int(r["hour"][i]), run=r["run"],
                                 pdc_total_mw=float(r["pdc_total_mw"][i]))
                            for r in agg for i in range(len(r["hour"]))])
        out.to_csv(os.path.join(root, "aggregate_power_24h.csv"), index=False,
                   encoding="utf-8-sig")
    write_meta(os.path.join(root, "baselines_meta.json"),
               modules="A / B-TOU / B-Carbon-avg / B-Carbon-MEF / C",
               mef_algorithm=(
                   "MEF = 逐时网络约束经济调度（二次成本最小、DC-PTF、真实支路限额、"
                   "风光按 A 组执行点消纳量固定）的站点负荷扰动法：站点母线 +1 MW "
                   "负荷重解，Δ排放/Δ负荷 得站点边际碳因子，再按 A 组站点功率加权成"
                   "逐时标量；扰动不可行时回退为全网平均排放因子并计数。"),
               signals=meta)
    print("[v5-base] -> %s" % common.relpath(path))
    return pd.read_csv(path)


# ==================================================================== 模块 2：储能 / 迁移成本
def mod_ees_cost(cfg):
    root = ensure("ees_and_cost")
    adir = ensure("ees_and_cost", "artifacts")
    scen_all = load_scens(cfg)
    margin = float(cfg["objective"]["cap_margin"])
    # ---------------- (a) 主工况 EES 扫描
    scen = scen_all["main"]
    a0, caps = caps_from_a(scen, cfg)
    rows = []
    t0 = time.time()
    c0 = R._static_run(scen, "C", cfg, caps=caps, planner="naive", tie_break=TIE,
                       keep_sol=True)
    rows.append(record(adir, scen, "ees_main", "C", c0, caps, "ees_cost",
                       time.time() - t0, ees_mwh=0.0))
    target = float(c0.get("curtail_mwh") or 0.0)
    ndc = len(scen["dc_buses"])
    ees_rows = []
    for total in [0.0, 20.0, 40.0, 80.0, 120.0]:
        ees = None
        if total > 0:
            emax = [round(total / ndc, 6)] * ndc
            ees = dict(e_max_mwh=emax, p_max_mw=[round(0.5 * e, 6) for e in emax],
                       eta=float(cfg["ees"]["eta"]),
                       soc_min=float(cfg["ees"]["soc_min"]),
                       soc_max=float(cfg["ees"]["soc_max"]),
                       soc_init=float(cfg["ees"]["soc_init"]))
        for label, strat, planner in (("A", "A", "naive"),
                                      ("B-Linear", "B", "naive")):
            t1 = time.time()
            res = R._static_run(scen, strat, cfg, caps=caps, planner=planner,
                                tie_break=TIE, ees_cfg=ees, keep_sol=True)
            row = record(adir, scen, "ees_%03d" % int(total), label, res, caps,
                         "ees_cost", time.time() - t1, ees_mwh=total,
                         extra=dict(ees_per_site_mwh=round(total / ndc, 6)))
            ees_rows.append(row)
            print("[v5-ees] EES=%5.1f %-8s curt=%8.3f ac=%s (%.1fs)"
                  % (total, label, res.get("curtail_mwh") or -1,
                     res.get("ac_ok"), time.time() - t1))
    df_ees = pd.DataFrame(rows + ees_rows)
    df_ees.to_csv(os.path.join(root, "ees_scan.csv"), index=False,
                  encoding="utf-8-sig")
    eq = {}
    for strat in ("A", "B-Linear"):
        sub = [r for r in ees_rows if r["strategy"] == strat
               and bool(r.get("ac_ok"))]
        sub = sorted(sub, key=lambda r: float(r["ees_mwh_total"]))
        xs = [float(r["ees_mwh_total"]) for r in sub]
        ys = [float(r["curtail_mwh"]) for r in sub]
        eq[strat] = None
        if ys and ys[-1] <= target + 1e-9:
            for i in range(1, len(xs)):
                if ys[i] <= target + 1e-9:
                    if abs(ys[i] - ys[i - 1]) < 1e-12:
                        eq[strat] = xs[i]
                    else:
                        eq[strat] = xs[i - 1] + (ys[i - 1] - target) \
                            * (xs[i] - xs[i - 1]) / (ys[i - 1] - ys[i])
                    break
    # ---------------- (b) 迁移成本扫描
    rows2 = []
    for mc in (0.0, 0.005, 0.02):
        for name in ("main", "stress"):
            scen_m = scen_all[name]
            s_caps = caps if name == "main" else caps_from_a(scen_m, cfg)[1]
            for label, strat, planner in COMBOS:
                t1 = time.time()
                res = R._static_run(scen_m, strat, cfg, caps=s_caps,
                                    planner=planner, tie_break=TIE,
                                    migration_cost=mc, keep_sol=True)
                rows2.append(record(adir, scen_m, "mc_%s_%g" % (name, mc), label,
                                    res, s_caps, "ees_cost", time.time() - t1,
                                    migration_cost=mc))
                print("[v5-mc] %-6s mc=%.3f %-8s curt=%8.3f mig=%8.1f ac=%s"
                      % (name, mc, label, res.get("curtail_mwh") or -1,
                         res.get("migrated_gpuh") or 0, res.get("ac_ok")))
    df_mc = pd.DataFrame(rows2)
    df_mc.to_csv(os.path.join(root, "migration_cost.csv"), index=False,
                 encoding="utf-8-sig")
    write_meta(os.path.join(root, "ees_and_cost_meta.json"),
               target_curtailment_mwh=R._r(target),
               equivalent_ees_mwh=eq,
               ees_scan_mwh=[0.0, 20.0, 40.0, 80.0, 120.0],
               migration_costs_usd_per_gpuh=[0.0, 0.005, 0.02],
               ees_params={k: cfg["ees"][k] for k in
                           ("eta", "soc_min", "soc_max", "soc_init")})
    print("[v5-ees] EES 等效替代：target=%s MWh，A 需 %s MWh，B-Linear 需 %s MWh"
          % (R._f(target), R._f(eq.get("A"), 2, "未达"), R._f(eq.get("B-Linear"), 2, "未达")))
    return df_ees, df_mc


# ==================================================================== 模块 3：动态 PUE / 基础负荷
def mod_pue_baseload(cfg):
    root = ensure("pue_baseload")
    adir = ensure("pue_baseload", "artifacts")
    scen_all = load_scens(cfg)
    T = int(scen_all["main"]["T"])
    pue, pue_meta = R4M.pue_curve(T)
    # ---------------- (a) 动态 PUE(t)（主/压）
    rows = []
    for name in ("main", "stress"):
        scen = refresh_qaware(cfg, R4M.scenario_with_pue(scen_all[name], pue=pue))
        caps = caps_from_a(scen, cfg)[1]
        for label, strat, planner in COMBOS:
            t1 = time.time()
            res = R._static_run(scen, strat, cfg, caps=caps, planner=planner,
                                tie_break=TIE, keep_sol=True)
            rows.append(record(adir, scen, "pue_%s" % name, label, res, caps,
                               "pue_baseload", time.time() - t1,
                               extra=dict(pue="dynamic")))
            print("[v5-pue] %-6s %-8s curt=%8.3f ac=%s"
                  % (name, label, res.get("curtail_mwh") or -1, res.get("ac_ok")))
    pd.DataFrame(rows).to_csv(os.path.join(root, "pue_summary.csv"), index=False,
                              encoding="utf-8-sig")
    pm = dict(pue_meta)
    pm.update(kappa_base_mwh_per_gpuh=float(scen_all["main"]["kappa"]),
              kappa_t_mean=round(float(scen_all["main"]["kappa"]) * float(pue.mean()) / 1.25, 12),
              energy_mean_preserved=bool(abs(float(pue.mean()) - 1.25) < 1e-12))
    common.dump_json(pm, os.path.join(root, "pue_meta.json"))
    # ---------------- (b) 静态基础负荷 15/25/35%（主）
    scan = []
    for ratio in (0.15, 0.25, 0.35):
        scen = refresh_qaware(cfg, R4M.scenario_with_base_ratio(scen_all["main"], ratio))
        caps = caps_from_a(scen, cfg)[1]
        for label, strat, planner in COMBOS:
            t1 = time.time()
            res = R._static_run(scen, strat, cfg, caps=caps, planner=planner,
                                tie_break=TIE, keep_sol=True)
            scan.append(record(adir, scen, "base%02d" % int(round(ratio * 100)),
                               label, res, caps, "pue_baseload", time.time() - t1,
                               extra=dict(base_load_ratio=float(ratio))))
            print("[v5-base] ratio=%.2f %-8s curt=%8.3f ac=%s"
                  % (ratio, label, res.get("curtail_mwh") or -1, res.get("ac_ok")))
    pd.DataFrame(scan).to_csv(os.path.join(root, "base_scan.csv"), index=False,
                              encoding="utf-8-sig")
    write_meta(os.path.join(root, "pue_baseload_meta.json"),
               pue_formula=pm.get("formula"),
               pue_values=pm.get("pue_values"),
               pue_mean=round(float(pue.mean()), 12),
               pue_min=float(pue.min()), pue_max=float(pue.max()),
               base_load_ratios=[0.15, 0.25, 0.35],
               archive_ref="results/round3/case14_5idc/summary.csv")
    return pd.read_csv(os.path.join(root, "pue_summary.csv")), \
        pd.read_csv(os.path.join(root, "base_scan.csv"))


# ==================================================================== 模块 4：四维敏感性
def _deadline_variant(scen, slack_h):
    s = copy.deepcopy(scen)
    for tk in s["tasks"]:
        tk["deadline"] = int(min(int(scen["T"]) - 1,
                                 int(tk["release"]) + int(tk["dur_slots"]) + int(slack_h)))
    return s


def _sens_variants(base):
    b = R.STRESS_BRANCH - 1
    out = []
    for scale in (1.10, 1.05, 1.00, 0.95, 0.90, 0.85):
        s = copy.deepcopy(base)
        s["name"] = "sens_branch_%.2f" % scale
        if abs(float(scale) - 1.0) > 1e-12:
            s["rate"][b] = round(float(base["rate"][b]) * scale, 6)
        s.pop("rate_mw_qaware", None)
        out.append(("branch_limit_scale", scale, s))
    for share in (0.30, 0.50, 0.70, 0.90):
        s = copy.deepcopy(base)
        s["name"] = "sens_share_%.2f" % share
        s["migratable_share"] = float(share)
        out.append(("migratable_share", share, s))
    for slack in (2, 4, 8, 12):
        s = _deadline_variant(base, slack)
        s["name"] = "sens_slack_%dh" % slack
        out.append(("deadline_slack_h", slack, s))
    for k in (0.60, 0.80, 1.00, 1.20, 1.40):
        s = copy.deepcopy(base)
        s["name"] = "sens_re_%.2f" % k
        s["wind_avail"] = [float(v) * k for v in base["wind_avail"]]
        s["pv_avail"] = [float(v) * k for v in base["pv_avail"]]
        s["wind_capacity"] = float(base["wind_capacity"]) * k
        s["pv_capacity"] = float(base["pv_capacity"]) * k
        s.pop("rate_mw_qaware", None)
        out.append(("re_penetration_scale", k, s))
    return out


def _implied_price(df, path):
    out = []
    for (dim, val), g in df.groupby(["dim", "param_value"], sort=False):
        ga = g[g["strategy"] == "A"]
        if ga.empty:
            out.append(g)
            continue
        a_cost = float(ga.iloc[0]["cost_usd"])
        a_ems = float(ga.iloc[0]["emissions_tco2"])
        g = g.copy()
        g["implied_carbon_price_usd_per_tco2"] = [
            round((float(r["cost_usd"]) - a_cost) / (a_ems - float(r["emissions_tco2"])), 4)
            if abs(a_ems - float(r["emissions_tco2"])) > 1e-9 else None
            for _, r in g.iterrows()]
        out.append(g)
    pd.concat(out, ignore_index=True).to_csv(path, index=False,
                                             encoding="utf-8-sig")
    return pd.read_csv(path)


def mod_sensitivity(cfg):
    root = ensure("sensitivity")
    adir = ensure("sensitivity", "artifacts")
    base = load_scens(cfg)["main"]
    rows = []
    for dim, val, scen in _sens_variants(base):
        scen = refresh_qaware(cfg, scen)
        caps = caps_from_a(scen, cfg)[1]
        for label, strat, planner in COMBOS:
            t1 = time.time()
            res = R._static_run(scen, strat, cfg, caps=caps, planner=planner,
                                tie_break=TIE, keep_sol=True)
            rows.append(record(adir, scen, "sens_%s_%s" % (dim, val), label, res,
                               caps, "sensitivity", time.time() - t1,
                               extra=dict(dim=dim, param_value=float(val))))
            print("[v5-sens] %-20s %6.2f %-8s curt=%8.3f ac=%s"
                  % (dim, val, label, res.get("curtail_mwh") or -1,
                     res.get("ac_ok")))
    path = os.path.join(root, "sensitivity_all.csv")
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")
    df = _implied_price(pd.read_csv(path), path)
    write_meta(os.path.join(root, "sensitivity_meta.json"),
               dims=dict(branch_limit_scale=[0.85, 0.90, 0.95, 1.00, 1.05, 1.10],
                         migratable_share=[0.30, 0.50, 0.70, 0.90],
                         deadline_slack_h=[2, 4, 8, 12],
                         re_penetration_scale=[0.60, 0.80, 1.00, 1.20, 1.40]),
               branch_scaled="branch 14 (Bus 7-8) rate scaled",
               implied_carbon_price_csv="implied_carbon_price_usd_per_tco2 列见 CSV")
    return df


# ==================================================================== 模块 5：确定性 6 组合稳健性
def mod_robust_det(cfg):
    root = ensure("robust_det")
    adir = ensure("robust_det", "artifacts")
    scen_all = load_scens(cfg)
    margin = float(cfg["objective"]["cap_margin"])
    rows = []
    for name in ("main", "stress"):
        scen = scen_all[name]
        # caps 由同求解器下 A 组自由解派生（tie-break 不影响 A0 物理解）
        caps_by_solver = {}
        for sname, sp in SOLVERS:
            a0 = run_exact(scen, "A", "naive", cfg, None, TIE, sp)
            caps_by_solver[sname] = (None if a0.get("curtail_mwh") is None
                                     else R._caps(a0, margin))
        for tie in TIE_BREAKS:
            for sname, sp in SOLVERS:
                caps = caps_by_solver[sname]
                # A 组也在 caps 下执行（与 WP2 归档口径一致）
                for label, strat, planner in COMBOS:
                    t1 = time.time()
                    res = run_exact(scen, strat, planner, cfg, caps, tie, sp)
                    rows.append(record(adir, scen, "rob_%s_%s_%s" % (name, tie, sname),
                                       label, res, caps, "robust_det",
                                       time.time() - t1, solver=sname, tie=tie,
                                       extra=dict(tie_break=tie, solver=sname)))
                    print("[v5-rob] %-6s %-13s %-7s %-8s curt=%8.3f ac=%s"
                          % (name, tie, sname, label, res.get("curtail_mwh") or -1,
                             res.get("ac_ok")))
    path = os.path.join(root, "summary.csv")
    df = pd.DataFrame(rows)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    intervals = {}
    for name in ("main", "stress"):
        intervals[name] = {}
        for label in ("A", "B-Linear", "B-AC", "C"):
            sub = df[df["scenario"].str.startswith("rob_%s_" % name)
                     & (df["strategy"] == label)
                     & df["curtail_mwh"].notna()]
            vals = [float(v) for v in sub["curtail_mwh"]]
            intervals[name][label] = dict(
                n=int(len(vals)),
                min_mwh=R._r(min(vals)) if vals else None,
                max_mwh=R._r(max(vals)) if vals else None,
                mean_mwh=R._r(float(np.mean(vals))) if vals else None,
                ac_feasible=int(sub["ac_ok"].astype(bool).sum()),
            )
    write_meta(os.path.join(root, "robust_det_meta.json"),
               tie_breaks=list(TIE_BREAKS),
               solvers=[{"name": n, "params": p} for n, p in SOLVERS],
               n_runs=len(df), intervals=intervals)
    print("[v5-rob] -> %s（%d 次运行）" % (common.relpath(path), len(df)))
    return df


# ==================================================================== 入口
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--what", default="all", help="逗号分隔: baselines,ees_cost,"
                    "pue_baseload,sensitivity,robust_det,all")
    ap.add_argument("--threads", type=int, default=None)
    args = ap.parse_args(argv)
    cfg = cfg5()
    if args.threads:
        cfg["runtime"]["threads"] = int(args.threads)
    t_all = time.time()
    wanted = [x.strip() for x in args.what.split(",") if x.strip()]
    if "all" in wanted:
        wanted = ["baselines", "ees_cost", "pue_baseload", "sensitivity",
                  "robust_det"]
    for name in wanted:
        t0 = time.time()
        print("\n[v5] ===== 模块 %s =====" % name)
        if name == "baselines":
            mod_baselines(cfg)
        elif name == "ees_cost":
            mod_ees_cost(cfg)
        elif name == "pue_baseload":
            mod_pue_baseload(cfg)
        elif name == "sensitivity":
            mod_sensitivity(cfg)
        elif name == "robust_det":
            mod_robust_det(cfg)
        else:
            raise SystemExit("未知模块：%s" % name)
        print("[v5] 模块 %s 完成（%.1f 分钟）" % (name, (time.time() - t0) / 60.0))
    print("\n[v5] 全部完成（%.1f 分钟）-> %s" % ((time.time() - t_all) / 60.0,
                                              common.relpath(v5())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
