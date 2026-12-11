# -*- coding: utf-8 -*-
"""Round 4 严密性强化包：四项独立增量实验的编排、产物与报表。

实验（按耗时由快到慢实施）：
    n1    N-1 交流静态安全扫描（3-IDC + 5-IDC 的 WP2 真 实化主/压四策略）
    pue   动态时变 PUE + 静态基础负荷 15/25/35% 扫描 + B-Carbon-MEF 边际碳因子基线
    ramp  非高斯（厚尾 + 爬坡滞后）预测误差 42 样本 A/B-AC/C-Rolling 稳健性
    ssp   两阶段随机规划开环基线 B-SSP（42 样本，S=10/自动降级 S=5）
    report 汇总导出 report/ROUND4.md、paper_tables.tex、paper_numbers.json、README

用法：
    python code/round4.py --what n1
    python code/round4.py --what pue
    python code/round4.py --what ramp [--threads 8]
    python code/round4.py --what ssp  [--ssp-scenarios 10] [--budget-min 60]
    python code/round4.py --what report
    python code/round4.py --what all

全局约束（对应任务书）：
    * 不改 config/case14*.yaml、results/round2/、results/round3/ 的任何既有文件；
      全部新增产物写 results/round4/。
    * 统一主口径：默认 Gurobi 参数（不锁 Method/Seed）+ min_migration；
      开环策略一律 qaware 规划 -> 冻结任务 -> 真实限额 AC 执行。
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
import accheck  # noqa: E402
import build_inputs as bi  # noqa: E402
import common  # noqa: E402
import experiment  # noqa: E402
import pypower.api as pp  # noqa: E402
import qaware as qa  # noqa: E402
import rolling  # noqa: E402
import round3 as R  # noqa: E402
from round4_models import (pue_curve, scenario_with_pue, scenario_with_base_ratio,  # noqa: E402
                           ramp_forecast, mef_from_dispatch, TwoStagePlan)

OUT4 = "results/round4"
CFG3 = "config/case14_round3.yaml"
CFG5 = "config/case14_5idc.yaml"
TIE = "min_migration"
COMBOS = (("A", "A", "naive"), ("B-Linear", "B", "naive"),
          ("B-AC", "B", "qaware"), ("C", "C", "naive"))
GRID3 = "ieee14_3idc"
GRID5 = "ieee14_5idc"
WP1_SEEDS = [42, 43, 44]


# ==================================================================== 通用
def cfg_round3():
    return R.cfg_round3()


def cfg_default():
    """主口径：默认 Gurobi 参数（去掉 case14_round3.yaml 的 solver 锁定节）。"""
    c = copy.deepcopy(R.cfg_round3())
    c.pop("solver", None)
    return c


def cfg_physical():
    """WP1 物理基线（与 WP1 3-IDC 同口径：基础负荷 0、站点 [8,3,9]）+ 默认求解器。"""
    c = copy.deepcopy(R.cfg_baseline_r3sections())
    c.pop("solver", None)
    return c


def out_dir(*parts):
    return common.ensure_dir(common.path(OUT4, *parts))


def _r(v, nd=4):
    return R._r(v, nd)


def _f(v, nd=2, dash="—"):
    return R._f(v, nd, dash)


def _std_row(res, **extra):
    return R._std_row(res, **extra)


def _caps(a_ref, margin):
    return R._caps(a_ref, margin)


def scenario_path(grid, name):
    if grid == GRID3:
        return common.path("data", "processed", "scenario_r3_%s.json" % name)
    return common.path("data", "processed", "scenario14_5idc_%s.json" % name)


def load_scen(grid, name):
    return common.load_json(scenario_path(grid, name))


def _refresh_qaware(cfg, scen):
    """对副本场景重算 AC 感知规划限额（用于动态 PUE / 基础负荷 / 5-IDC 变体）。"""
    scen.pop("rate_mw_qaware", None)
    scen.pop("qaware_stats", None)
    try:
        lim = qa.add_qaware_limits(cfg, scen)
        if lim:
            scen["rate_mw_qaware"] = lim["rate_mw_qaware"]
            scen["qaware_stats"] = lim["q_stats"]
    except Exception as exc:  # noqa: BLE001
        print("[r4][warn] qaware 重算失败：%s" % exc)
    return scen


def _write_artifacts(outdir, scen, label, res, caps):
    """按 Round 1/2 审计口径落盘 result/timeseries/tasks/x（复用 round3 写盘器）。"""
    if res is None or res.get("sol") is None:
        return
    R._write_118_artifacts(outdir, scen, label, res, caps,
                           limit_changes=scen.get("limit_changes"))


def run_four_on_scen(scen, cfg, outdir, scen_name, tags=None, label_prefix=""):
    """在给定场景上跑 A / B-Linear / B-AC / C 四组（主口径），落审计产物与行记录。"""
    margin = float(cfg["objective"]["cap_margin"])
    a_free = R._static_run(scen, "A", cfg, caps=None, tie_break=TIE)
    if a_free.get("curtail_mwh") is None:
        raise RuntimeError("%s A 组无可执行解（%s）" % (scen_name, a_free.get("status")))
    caps = _caps(a_free, margin)
    rows = []
    for label, strat, planner in COMBOS:
        t0 = time.time()
        res = R._static_run(scen, strat, cfg, caps=caps, planner=planner,
                            tie_break=TIE, keep_sol=True)
        wall = time.time() - t0
        _write_artifacts(outdir, scen, label, res, caps)
        rnds = res.get("rounds") or []
        avg_solve = (sum((r or {}).get("elapsed_s") or 0.0 for r in rnds)
                     / max(len(rnds), 1))
        rows.append(_std_row(res, scenario=scen_name, strategy=label,
                             migration_cost_usd_per_gpuh=0.0,
                             avg_solve_s=round(avg_solve, 3),
                             total_wall_s=round(wall, 3),
                             limit_changes=json.dumps(scen.get("limit_changes") or {},
                                                      ensure_ascii=False)))
        print("[r4] %-12s %-8s status=%-12s curt=%8.4f emis=%9.2f cost=%10.1f "
              "rounds=%d ac=%s (%.1fs)"
              % (scen_name, label, res.get("status"),
                 res.get("curtail_mwh") if res.get("curtail_mwh") is not None else -1,
                 res.get("emissions_tco2") or -1, res.get("cost") or -1,
                 res.get("n_rounds") or 0, res.get("ac_ok"), wall))
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(outdir, "summary.csv"), index=False, encoding="utf-8-sig")
    return df


# ==================================================================== 步骤 1：N-1
def _archived_realistic():
    p = common.path("results", "round3", "realistic", "summary.csv")
    df = pd.read_csv(p)
    return df[df["migration_cost_usd_per_gpuh"] == 0.0]


def dispatch_3idc(force=False):
    """重建 3-IDC WP2 真实化主/压四策略的最终 24h 调度（WP2 未存档数组）。

    用与 WP2 相同的封版代码路径（含 solver 锁定节）重算，并逐值对照
    results/round3/realistic/summary.csv（mc=0），容差 1e-4 不通过则报错。
    封版循环中若某策略最终没有可执行解（如压力工况 A 组 SOLVE_SUBOPTIMAL、无存档数组），
    则该案例登记为 unavailable（不静默丢数），后续 N-1 扫描覆盖率如实统计。
    重建结果缓存到 results/round4/n1_scan/dispatch/（数组 npz + 校验 json）。
    """
    outdir = out_dir("n1_scan", "dispatch")
    cache = os.path.join(outdir, "dispatch_3idc.json")
    dispatch, unavailable = {}, []
    if not force and os.path.exists(cache):
        obj = common.load_json(cache)
        ok = True
        for key, rec in (obj.get("reconstructed") or {}).items():
            grid, name, label = key.split("|")
            npz = os.path.join(outdir, "dispatch_%s_%s_%s.npz" % (grid, name, label))
            if not os.path.exists(npz):
                ok = False
                break
            z = np.load(npz)
            dispatch[(grid, name, label)] = dict(
                scenario=name, strategy=label,
                pg=z["pg"], wind_used=z["wind_used"], pv_used=z["pv_used"],
                pdc=z["pdc"], x=z["x"],
                curtail_mwh=float(rec["curtail_mwh"]),
                ac_ok=bool(rec.get("ac_ok", True)), status="CACHED",
                archived_curtail_mwh=float(rec["archived_curtail_mwh"]))
        unavailable = obj.get("unavailable") or []
        if ok:
            print("[r4-n1] 3-IDC 调度重建结果命中缓存（%d 组，%d 组 unavailable）"
                  % (len(dispatch), len(unavailable)))
            return dispatch, unavailable
    cfg = cfg_round3()   # 与 WP2 相同的锁定求解路径（读取封版产物口径）
    arch = _archived_realistic()
    dispatch, unavailable = {}, []
    for name in ("main", "stress"):
        scen = load_scen(GRID3, name)
        a_free = R._static_run(scen, "A", cfg, caps=None, tie_break=TIE)
        caps = _caps(a_free, float(cfg["objective"]["cap_margin"])) \
            if a_free.get("curtail_mwh") is not None else None
        for label, strat, planner in COMBOS:
            res = R._static_run(scen, strat, cfg, caps=caps, planner=planner,
                                tie_break=TIE, keep_sol=True)
            sol = res.get("sol")
            ref_rows = arch[(arch["scenario"] == name) & (arch["strategy"] == label)]
            ref = float(ref_rows["curtail_mwh"].iloc[0]) if len(ref_rows) else float("nan")
            if sol is None:
                unavailable.append(dict(
                    grid=GRID3, scenario=name, strategy=label,
                    reason=("封版 WP2 闭环未产出可执行解（status=%s，存档弃电=%s），"
                            "无 24h 调度数组可扫描" % (res.get("status"), _f(ref))),
                    status=res.get("status"),
                    archived_curtail_mwh=None if pd.isna(ref) else ref))
                print("[r4-n1] 3-IDC %s/%s 无存档调度，登记 unavailable（%s）"
                      % (name, label, res.get("status")))
                continue
            got = float(res["curtail_mwh"])
            if not (pd.notna(ref) and abs(got - ref) <= 1e-4):
                raise RuntimeError("3-IDC 调度重建与封版存档不一致：%s/%s got=%.6f ref=%.6f"
                                   % (name, label, got, ref))
            dispatch[(GRID3, name, label)] = dict(
                scenario=name, strategy=label,
                pg=np.asarray(sol["pg"], float), wind_used=np.asarray(sol["wind_used"], float),
                pv_used=np.asarray(sol["pv_used"], float),
                pdc=np.asarray(sol["pdc"], float),
                x=np.asarray(sol["x"], float),
                curtail_mwh=got, ac_ok=bool(res.get("ac_ok")),
                status=res.get("status"), archived_curtail_mwh=ref,
            )
            np.savez_compressed(
                os.path.join(outdir, "dispatch_%s_%s_%s.npz" % (GRID3, name, label)),
                pg=np.asarray(sol["pg"], float), wind_used=np.asarray(sol["wind_used"], float),
                pv_used=np.asarray(sol["pv_used"], float), pdc=np.asarray(sol["pdc"], float),
                x=np.asarray(sol["x"], float))
    common.dump_json(dict(
        reconstructed={k[0] + "|" + k[1] + "|" + k[2]:
                       dict(scenario=v["scenario"], strategy=v["strategy"],
                            curtail_mwh=round(v["curtail_mwh"], 6),
                            archived_curtail_mwh=round(v["archived_curtail_mwh"], 6),
                            ac_ok=v["ac_ok"])
                       for k, v in dispatch.items()},
        unavailable=unavailable), cache)
    print("[r4-n1] 3-IDC 调度重建：%d 组通过封版存档校验，%d 组无存档调度"
          % (len(dispatch), len(unavailable)))
    return dispatch, unavailable


def dispatch_5idc():
    """直接读取 5-IDC 已存档的最终 24h 调度产物（timeseries + result）。"""
    outdir = out_dir("n1_scan", "dispatch")
    base = common.path("results", "round3", "case14_5idc")
    slugs = (("A", "a"), ("B-Linear", "blinear"), ("B-AC", "bac"), ("C", "c"))
    dispatch = {}
    for name in ("main", "stress"):
        scen = load_scen(GRID5, name)
        for label, slug in slugs:
            stem = os.path.join(base, "%s_%s" % (name, slug))
            ts = pd.read_csv(stem + "_timeseries.csv")
            res = common.load_json(stem + "_result.json")
            pg_cols = [c for c in ts.columns if c.startswith("pg_")]
            pdc_cols = [c for c in ts.columns if c.startswith("pdc_site")]
            pg = np.array([ts[c].values for c in pg_cols], dtype=float)
            pdc = np.array([ts[c].values for c in pdc_cols], dtype=float)
            wind = ts["wind_used"].values.astype(float)
            pv = ts["pv_used"].values.astype(float)
            rec = float(np.sum(ts["wind_avail"] - ts["wind_used"])
                        + np.sum(ts["pv_avail"] - ts["pv_used"]))
            if abs(rec - float(res["curtail_mwh"])) > 1e-4:
                raise RuntimeError("5-IDC 产物存档与重算弃电不一致：%s/%s %.6f vs %.6f"
                                   % (name, label, rec, float(res["curtail_mwh"])))
            x = np.load(stem + "_x.npz")["x"]
            dispatch[(GRID5, name, label)] = dict(
                scenario=name, strategy=label, pg=pg, wind_used=wind, pv_used=pv,
                pdc=pdc, x=x, curtail_mwh=float(res["curtail_mwh"]),
                ac_ok=bool(res.get("ac_ok")), status=res.get("status"),
                archived_curtail_mwh=float(res["curtail_mwh"]))
            np.savez_compressed(
                os.path.join(outdir, "dispatch_%s_%s_%s.npz" % (GRID5, name, label)),
                pg=pg, wind_used=wind, pv_used=pv, pdc=pdc, x=x)
    print("[r4-n1] 5-IDC 调度产物读取完成并通过存档重算校验（8 组）")
    return dispatch


def _radial_branches(scen):
    """识别"开断后导致解列/孤岛"的辐射状支路（用支路状态与连通性判定）。"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    case = experiment._case_from_scen(scen)
    br = case["branch"]
    nb = case["bus"].shape[0]
    ins = (br[:, 10] > 0)
    f = br[:, 0].astype(int) - 1
    t = br[:, 1].astype(int) - 1

    def ncomp(extra_dead=None):
        dead = np.zeros(len(br), dtype=bool)
        if extra_dead is not None:
            dead[extra_dead] = True
        m = ins & (~dead)
        A = coo_matrix((np.ones(int(m.sum())), (f[m], t[m])), shape=(nb, nb))
        n, _ = connected_components(A + A.T, directed=False)
        return int(n)

    base_n = ncomp()
    radial, nonradial = [], []
    for l in range(len(br)):
        if not ins[l]:
            continue
        if ncomp(l) > base_n:
            radial.append(l + 1)
        else:
            nonradial.append(l + 1)
    return radial, nonradial


def _n1_case_scan(scen, sol, grid, label, nonradial, check_buses, rate_true):
    """单个工况的 N-1 交流扫描。

    返回 (per-contingency rows, per-hour base rows, aggregate dict)。
    """
    case_base = experiment._case_from_scen(scen)
    ac_cfg = {"vmin": 0.90, "vmax": 1.10,
              "check_buses": check_buses}
    pf_opt = pp.ppoption(VERBOSE=0, OUT_ALL=0, PF_ALG=1, PF_TOL=1e-8, PF_MAX_IT=30)
    T = int(scen["T"])
    pg, wind, pv, pdc = sol["pg"], sol["wind_used"], sol["pv_used"], sol["pdc"]
    check0 = [int(b) - 1 for b in check_buses]
    rows, base_rows = [], []
    n_conv = n_over100 = n_over110 = n_volt = 0
    n_br_over100 = n_br_over110 = 0
    sum_worst = 0.0
    sum_over100_branches = 0.0
    worst_loading = 0.0
    worst_loading_branch = None
    worst_loading_hour = None
    min_vm, min_vm_hour, min_vm_bus = 2.0, None, None
    max_vm, max_vm_hour, max_vm_bus = -1.0, None, None
    base_conv = 0
    for t in range(T):
        case_h = accheck._build_case(case_base, scen, t, pg, wind, pv, pdc, ac_cfg)
        try:
            base_res = pp.runpf(copy.deepcopy(case_h), pf_opt)
        except Exception:  # noqa: BLE001
            base_res = [dict(success=False)]
        if not base_res[0]["success"]:
            base_rows.append(dict(grid=grid, scenario=label, hour=t, converged=False))
            for l in nonradial:
                rows.append(dict(grid=grid, scenario=label, hour=t, branch=l,
                                 converged=False, base_converged=False))
            continue
        base_conv += 1
        bus_o = base_res[0]["bus"]
        vm0 = bus_o[check0, 10 - 1] if False else bus_o[check0, 7]
        base_rows.append(dict(grid=grid, scenario=label, hour=t, converged=True,
                              base_max_loading=round(float(np.max(
                                  np.maximum(np.hypot(base_res[0]["branch"][:, 13],
                                                      base_res[0]["branch"][:, 14]),
                                             np.hypot(base_res[0]["branch"][:, 15],
                                                      base_res[0]["branch"][:, 16]))
                                  / rate_true)), 6),
                              base_min_vm=round(float(np.min(vm0)), 6),
                              base_max_vm=round(float(np.max(vm0)), 6)))
        for l in nonradial:
            if not bool(base_res[0]["branch"][l - 1, 10] > 0):
                rows.append(dict(grid=grid, scenario=label, hour=t, branch=l,
                                 converged=False, base_converged=True))
                continue
            case_c = accheck._build_case(case_base, scen, t, pg, wind, pv, pdc, ac_cfg)
            case_c["branch"][l - 1, 10] = 0.0
            # 以基态电压为初值 (加速收敛)
            case_c["bus"][:, 7] = bus_o[:, 7]
            case_c["bus"][:, 8] = bus_o[:, 8]
            try:
                res = pp.runpf(copy.deepcopy(case_c), pf_opt)
            except Exception:  # noqa: BLE001
                res = [dict(success=False)]
            if not res[0]["success"]:
                rows.append(dict(grid=grid, scenario=label, hour=t, branch=l,
                                 converged=False, base_converged=True))
                continue
            br_o = res[0]["branch"]
            S = np.maximum(np.hypot(br_o[:, 13], br_o[:, 14]),
                           np.hypot(br_o[:, 15], br_o[:, 16]))
            ratio = S / rate_true
            kmax = int(np.argmax(ratio))
            ml = float(ratio[kmax])
            vm = res[0]["bus"][check0, 7]
            vmin = float(np.min(vm))
            vmax = float(np.max(vm))
            n_conv += 1
            sum_worst += ml
            n_over100_b = int(np.sum(ratio > 1.0))
            n_over110_b = int(np.sum(ratio > 1.1))
            n_br_over100 += n_over100_b
            n_br_over110 += n_over110_b
            sum_over100_branches += n_over100_b
            over100 = bool(ml > 1.0)
            over110 = bool(ml > 1.1)
            volt = bool(vmin < 0.90 or vmax > 1.10)
            n_over100 += int(over100)
            n_over110 += int(over110)
            n_volt += int(volt)
            if ml > worst_loading:
                worst_loading, worst_loading_branch, worst_loading_hour = ml, l, t
            jmin = int(np.argmin(vm))
            if vmin < min_vm:
                min_vm, min_vm_hour = vmin, t
                min_vm_bus = int(check0[jmin]) + 1
            jmax = int(np.argmax(vm))
            if vmax > max_vm:
                max_vm, max_vm_hour = vmax, t
                max_vm_bus = int(check0[jmax]) + 1
            rows.append(dict(
                grid=grid, scenario=label, hour=t, branch=l, converged=True,
                base_converged=True, max_loading=round(ml, 6),
                worst_branch=int(kmax) + 1, min_vm=round(vmin, 6),
                max_vm=round(vmax, 6), over100=int(over100), over110=int(over110),
                voltage_viol=int(volt), n_br_over100=n_over100_b,
                n_br_over110=n_over110_b))
    n_cases = T * len(nonradial)
    n_eval_branchh = n_conv * len(nonradial)
    agg = dict(
        grid=grid, scenario=label,
        n_hours=int(T), n_nonradial=len(nonradial), n_cases=int(n_cases),
        base_converged=int(base_conv), n_converged=int(n_conv),
        conv_rate_pct=round(100.0 * n_conv / max(n_cases, 1), 4),
        n_over100=int(n_over100), n_over110=int(n_over110), n_voltage=int(n_volt),
        over100_pct=round(100.0 * n_over100 / max(n_conv, 1), 4),
        over110_pct=round(100.0 * n_over110 / max(n_conv, 1), 4),
        voltage_viol_pct=round(100.0 * n_volt / max(n_conv, 1), 4),
        n_branch_over100=int(n_br_over100), n_branch_over110=int(n_br_over110),
        branch_over100_pct=round(100.0 * n_br_over100 / max(n_eval_branchh, 1), 4),
        branch_over110_pct=round(100.0 * n_br_over110 / max(n_eval_branchh, 1), 4),
        mean_over100_branches_per_case=round(
            sum_over100_branches / max(n_conv, 1), 4),
        mean_worst_loading=round(sum_worst / max(n_conv, 1), 6),
        worst_loading=round(float(worst_loading), 6),
        worst_loading_branch=worst_loading_branch,
        worst_loading_hour=worst_loading_hour,
        min_vm=round(float(min_vm), 6), min_vm_bus=min_vm_bus,
        min_vm_hour=min_vm_hour,
        max_vm=round(float(max_vm), 6), max_vm_bus=max_vm_bus,
        max_vm_hour=max_vm_hour,
    )
    return rows, base_rows, agg


def run_n1(cfg=None, args=None):
    """步骤 1：N-1 交流静态安全扫描（3-IDC + 5-IDC，主/压 × 四策略）。"""
    t_all = time.time()
    outdir = out_dir("n1_scan")
    dispatch, unavailable = dispatch_3idc(force=bool(getattr(args, "rebuild_dispatch", False)))
    dispatch.update(dispatch_5idc())
    meta = dict(created=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                algorithm=("对每个时段非辐射状支路逐一开断（BR_STATUS=0），"
                           "以基态交流潮流电压为初值重解 AC 潮流；辐射状支路"
                           "（开断后解列/孤岛）在扫描前剔除并登记。"),
                pypower_pf=dict(alg="Newton", tol=1e-8, max_it=30),
                thermal_thresholds=[1.0, 1.1],
                voltage_band=[0.90, 1.10],
                rate_basis="scenario.rate（真实限额；压力工况含支路 14 ×0.90）",
                check_buses=None,
                unavailable_cases=unavailable,
                coverage=dict(n_cases_available=int(len(dispatch)),
                              n_cases_planned=16,
                              unavailable=[u["grid"] + "/" + u["scenario"] + "/"
                                           + u["strategy"] for u in unavailable]),
                grids={}, dispatch_sources={})
    all_rows, all_base, all_agg = [], [], []
    for grid in (GRID3, GRID5):
        scen0 = load_scen(grid, "main")
        radial, nonradial = _radial_branches(scen0)
        check_buses = list(cfg_default()["ac_check"]["check_buses"])
        rate_true = np.asarray(scen0["rate"], dtype=float)
        meta["grids"][grid] = dict(
            n_bus=int(len(scen0["bus_pd"])), n_branch=int(len(rate_true)),
            n_nonradial=int(len(nonradial)), radial_excluded=radial,
            nonradial=nonradial)
        meta["check_buses"] = check_buses
        print("[r4-n1] %-12s 支路 %d，辐射状剔除 %s，有效 N-1 支路=%d"
              % (grid, len(rate_true), radial, len(nonradial)))
        for name in ("main", "stress"):
            scen = load_scen(grid, name)
            rt = np.asarray(scen["rate"], dtype=float)
            for label, _s, _p in COMBOS:
                if (grid, name, label) not in dispatch:
                    print("[r4-n1] %-12s %-6s %-8s 跳过（无存档调度）"
                          % (grid, name, label))
                    continue
                d = dispatch[(grid, name, label)]
                sol = dict(pg=d["pg"], wind_used=d["wind_used"],
                           pv_used=d["pv_used"], pdc=d["pdc"])
                rows, brows, agg = _n1_case_scan(scen, sol, grid, name + "/" + label,
                                                nonradial, check_buses, rt)
                agg["scenario"] = name
                agg["strategy"] = label
                agg["curtail_mwh"] = round(float(d["curtail_mwh"]), 6)
                agg["base_ac_ok"] = bool(d.get("ac_ok", True))
                all_rows += rows
                all_base += brows
                all_agg.append(agg)
                print("[r4-n1] %-12s %-6s %-8s conv=%.2f%% >100%%=%.2f%% >110%%=%.2f%% "
                      "V=%.2f%% worst=%.3f"
                      % (grid, name, label, agg["conv_rate_pct"], agg["over100_pct"],
                         agg["over110_pct"], agg["voltage_viol_pct"],
                         agg["worst_loading"]))
    meta["dispatch_sources"] = dict(
        ieee14_3idc=("由封版 WP2 代码路径确定性重建（WP2 未存档数组），逐值对照 "
                     "results/round3/realistic/summary.csv（mc=0，容差 1e-4）"),
        ieee14_5idc="直接读取 results/round3/case14_5idc/*_timeseries.csv 与 *_x.npz",
    )
    df_agg = pd.DataFrame(all_agg)
    df_base = pd.DataFrame(all_base)
    # 基态（非 N-1）参考指标并入逐案例汇总
    base_ref = []
    for _, r in df_agg.iterrows():
        case_label = "%s/%s" % (r["scenario"], r["strategy"])
        sub = df_base[(df_base["grid"] == r["grid"])
                      & (df_base["scenario"] == case_label)]
        conv = sub[sub["converged"] == True]  # noqa: E712
        base_ref.append(dict(
            base_hours_converged=int(len(conv)),
            base_worst_loading=(round(float(conv["base_max_loading"].max()), 6)
                                if len(conv) else None),
            base_mean_max_loading=(round(float(conv["base_max_loading"].mean()), 6)
                                   if len(conv) else None),
            base_min_vm=(round(float(conv["base_min_vm"].min()), 6)
                         if len(conv) else None),
        ))
    df_agg = pd.concat([df_agg.reset_index(drop=True),
                        pd.DataFrame(base_ref)], axis=1)
    df_agg.to_csv(os.path.join(outdir, "n1_cases.csv"), index=False, encoding="utf-8-sig")
    df_base.to_csv(os.path.join(outdir, "n1_base_hours.csv"),
                   index=False, encoding="utf-8-sig")
    det_cols = ["grid", "scenario", "hour", "branch", "converged", "base_converged",
                "max_loading", "worst_branch", "min_vm", "max_vm", "over100",
                "over110", "voltage_viol", "n_br_over100", "n_br_over110"]
    df_det = pd.DataFrame(all_rows)[det_cols]
    df_det.to_csv(os.path.join(outdir, "n1_contingencies.csv"), index=False,
                  encoding="utf-8-sig")
    common.dump_json(meta, os.path.join(outdir, "n1_meta.json"))
    print("[r4-n1] 完成（%.1f 分钟）-> %s" % ((time.time() - t_all) / 60.0,
                                             common.relpath(outdir)))
    return df_agg


# ==================================================================== 入口
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--what", default="all",
                    help="逗号分隔: n1,pue,ramp,ssp,report,all")
    ap.add_argument("--threads", type=int, default=0, help="覆盖 Gurobi 线程数")
    ap.add_argument("--ssp-scenarios", type=int, default=10, help="B-SSP 场景数（默认 10）")
    ap.add_argument("--budget-min", type=float, default=60.0,
                    help="B-SSP 总耗时预算（分钟），超出则从 S=10 自动降为 S=5")
    ap.add_argument("--limit-windows", type=int, default=0, help="只跑前 N 个窗口（调试）")
    ap.add_argument("--rebuild-dispatch", action="store_true",
                    help="强制重建 N-1 的 3-IDC 调度快照")
    args = ap.parse_args(argv)
    todo = ["n1", "pue", "ramp", "ssp", "report"] if args.what == "all" else \
        [x.strip() for x in args.what.split(",")]
    cfg = cfg_default()
    if "n1" in todo:
        run_n1(cfg, args)
    if "pue" in todo:
        run_step2(cfg, args)
    if "ramp" in todo:
        run_ramp(cfg, args)
    if "ssp" in todo:
        run_ssp(cfg, args)
    if "report" in todo:
        run_report(cfg, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
