# -*- coding: utf-8 -*-
"""IEEE 14 节点 5-IDC 空间站点扩展算例（独立登记，稳健性对照）。

科学口径（严格对齐封版提交 1721a18 的 WP2 真实化主口径）
--------------------------------------------------------
* 作业集与 3-IDC 完全一致：600 作业、663,040 GPU·h、+8 h 截止裕度、固定窗口不变；
  仅站点归属由固定随机种子 `five_idc.site_assignment_seed` 确定性重分配至 5 个站点
  （[8, 3, 9, 4, 14]），不改变任何作业属性。种子经扫描标定，使 5 站点固定方案峰值
  总和与 3-IDC 一致（总容量与 25% 静态基础负荷总量守恒），并满足 Bus 14 弱节点
  承载约束（站点峰值 <= 11000 GPU·h）。
* 基础负荷逐站点 = 25% × 站点固定方案峰值 × kappa（PUE=1.25 已含在 kappa 内）。
* 求解与执行：Gurobi 默认求解器 + min_migration 主并列规则；
  A / B-Linear / C 走 `experiment.run_group` 静态闭环；B-AC 走
  「qaware 规划 -> 冻结任务 -> 真实限额执行」(`round3._qaware_execute` 口径)。
* 主工况与压力工况（支路 14 ×0.90）各跑四组策略，落盘与 Round 1/2 一致的审计产物
  （*_result.json / *_timeseries.csv / *_tasks.csv / *_x.npz）。
* 共享收紧限额交叉检验：四组策略共用同一套收紧限额，检验单调性 C <= A，
  结果追加 `results/round3/shared_limit_all.csv`（grid=ieee14_5idc）。
* 可选 WP1 10% NRMSE 子集（14 留出窗口 × 3 种子 = 42 样本）：
  A / B-AC / C-Rolling 对照；物理基线与 WP1 3-IDC 一致（基础负荷=0），仅站点数 3->5。

用法
----
    python code/round3.py --what 5idc          # 建场景 + 四策略 + 共享限额
    python code/round3.py --what 5idc-wp1      # 可选 WP1 子集（受 20 分钟预算约束）
    python code/case14_5idc.py --what build|run|shared|wp1|all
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
import build_inputs as bi  # noqa: E402
import common  # noqa: E402
import experiment  # noqa: E402
import qaware as qa  # noqa: E402
import rolling  # noqa: E402
import round3 as R  # noqa: E402

CONFIG = "config/case14_5idc.yaml"
OUT = "results/round3/case14_5idc"
REGISTRATION = "data/processed/scenario14_5idc.json"
TASKS_CSV = "data/processed/tasks.csv"
TIE_BREAK = "min_migration"
BASE_RATIO = 0.25
# 3-IDC（WP2 真实化）固定方案峰值总和，作为 5-IDC 总容量标定目标，单位 GPU·h/h
REF_SUM_PEAK_GPUH = 72092.69768887552
# Bus 14 为低压末端弱电压节点：站点 4（bus14）固定方案峰值上限（GPU·h/h）
BUS14_PEAK_CAP_GPUH = 11000.0
WP1_BUDGET_S = 20 * 60


# ==================================================================== 配置与场景
def load_cfg():
    return bi.load_config(common.path(CONFIG))


def scenario_paths(cfg=None):
    cfg = cfg or load_cfg()
    five = cfg["five_idc"]
    return (common.path(five["scenario_main"]),
            common.path(five["scenario_stress"]))


def load_tasks():
    return pd.read_csv(common.path(TASKS_CSV)).to_dict("records")


def assign_sites(tasks, n_site, seed):
    """固定种子的确定性站点重分配（不改变作业的任何其他属性）。

    规则：`numpy.random.RandomState(seed).choice(n_site, size=n_tasks)`，
    即每个作业按同一固定种子独立、均匀地落到 5 个站点之一。
    """
    rng = np.random.RandomState(int(seed))
    return rng.choice(int(n_site), size=len(tasks))


def reassign_tasks(tasks, n_site, seed):
    """返回站点字段被替换后的作业副本列表（原字段顺序与数值均保持不变）。"""
    sites = assign_sites(tasks, n_site, seed)
    return [dict(tk, origin_site=int(si)) for tk, si in zip(tasks, sites)]


def fixed_peaks(tasks, n_site, T=24):
    """A 组固定执行计划下的逐站点并发峰值（GPU·h/h）。"""
    x = bi.build_fixed_schedule(tasks, int(T), int(n_site))
    return x.sum(axis=0).max(axis=1)


def derive_base_loads(cfg, peaks):
    """逐站点基础负荷 = 25% × 峰值 × kappa（保留 4 位小数，与 WP2 口径一致）。"""
    kappa = float(cfg["data_center"]["kappa_mwh_per_gpuh"])
    return np.array([round(BASE_RATIO * kappa * float(p), 4) for p in peaks])


def _limits(cfg, name):
    sc = cfg["scenario"][name]
    if name == "main":
        return {"*": 1.0}
    return {str(int(sc["critical_branch"])): float(sc["limit_scale"])}


def _compare_3idc(cfg):
    """3-IDC（WP2 真实化）参考量：用于登记总容量/基础负荷守恒。"""
    p3 = common.path(cfg["five_idc"]["parent_scenario"])
    if not os.path.exists(p3):
        return None
    s3 = common.load_json(p3)
    return dict(
        scenario=common.relpath(p3),
        sites=list(cfg["five_idc"]["parent_sites"]),
        n_tasks=len(s3["tasks"]),
        total_demand_gpuh=round(float(sum(t["demand"] for t in s3["tasks"])), 6),
        peak_sum_gpuh=round(float(sum(s3["site_peak_fixed_gpuh"])), 6),
        capacity_sum_gpuh=round(float(sum(s3["site_capacity_gpuh"])), 6),
        base_load_sum_mw=round(float(sum(s3["dc_base_load"])), 6),
        migration_capacity_gpuh=round(float(s3["migration_capacity_gpuh"]), 6),
    )


def _scenario_payload(cfg, name, tasks, net, wind, pv):
    T = int(cfg["experiment"]["horizon_h"])
    obj, x_fixed = bi.build_scenario(cfg, net, wind, pv, tasks, name,
                                     _limits(cfg, name), T)
    obj["x_fixed"] = x_fixed
    try:
        lim = qa.add_qaware_limits(cfg, obj)
        if lim:
            obj["rate_mw_qaware"] = lim["rate_mw_qaware"]
            obj["qaware_stats"] = lim["q_stats"]
    except Exception as exc:  # noqa: BLE001
        print("[5idc][warn] %s qaware 限额计算失败：%s" % (name, exc))
    return obj


def build(force=False):
    """生成 5-IDC 主/压力场景与登记元数据（幂等；已生成且校验通过则跳过）。"""
    cfg = load_cfg()
    five = cfg["five_idc"]
    n_site = len(cfg["data_center"]["sites"])
    T = int(cfg["experiment"]["horizon_h"])
    p_main, p_stress = scenario_paths(cfg)
    reg_p = common.path(REGISTRATION)

    if not force and os.path.exists(p_main) and os.path.exists(p_stress) \
            and os.path.exists(reg_p):
        reg = common.load_json(reg_p)
        cfg_sha = common.sha256_file(common.path(CONFIG))
        if reg.get("config_sha256") == cfg_sha:
            shas = {n: common.sha256_file(p) for n, p in
                    (("main", p_main), ("stress", p_stress))}
            if all(reg.get("scenarios", {}).get(n, {}).get("sha256") == shas[n]
                   for n in shas):
                print("[5idc] 场景与登记元数据已存在且校验通过，跳过重建")
                return p_main, p_stress, reg
        print("[5idc] 配置或场景已变化，重建场景")

    tasks0 = load_tasks()
    seed = int(five["site_assignment_seed"])
    tasks = reassign_tasks(tasks0, n_site, seed)
    sites = assign_sites(tasks0, n_site, seed)
    demand0 = float(sum(float(t["demand_gpuh"]) for t in tasks0))
    demand = float(sum(float(t["demand_gpuh"]) for t in tasks))
    if len(tasks) != len(tasks0) or abs(demand - demand0) > 1e-6:
        raise RuntimeError("站点重分配改变了作业集规模（%.6f -> %.6f）" % (demand0, demand))

    peaks = fixed_peaks(tasks, n_site, T)
    base = derive_base_loads(cfg, peaks)
    cfg_base = np.asarray(cfg["data_center"]["base_load_mw"], dtype=float)
    if cfg_base.shape != base.shape or not np.allclose(cfg_base, base, atol=1e-9):
        raise RuntimeError(
            "config base_load_mw 与按 seed 重算的 25%% 峰值口径不一致：\n"
            "  config = %s\n  derived= %s\n"
            "请重新核定 config/case14_5idc.yaml 的 data_center.base_load_mw。"
            % (cfg_base.tolist(), base.tolist()))
    if peaks[4] > BUS14_PEAK_CAP_GPUH + 1e-9:
        raise RuntimeError("Bus 14 站点峰值 %.2f 超过承载约束 %.2f GPU·h/h（弱电压末端）"
                           % (float(peaks[4]), BUS14_PEAK_CAP_GPUH))

    net = bi.build_network(cfg)
    wind, pv = bi.build_re(cfg)
    scen_paths = {"main": p_main, "stress": p_stress}
    scen_meta = {}
    for name, path in scen_paths.items():
        scen = _scenario_payload(cfg, name, tasks, net, wind, pv)
        common.dump_json(scen, path)
        scen_meta[name] = dict(
            path=common.relpath(path), sha256=common.sha256_file(path),
            name=name, n_tasks=len(scen["tasks"]),
            total_demand_gpuh=round(float(sum(t["demand"] for t in scen["tasks"])), 6),
            dc_buses=list(scen["dc_buses"]),
            base_load_mw=[round(float(v), 6) for v in scen["dc_base_load"]],
            site_peak_fixed_gpuh=[round(float(v), 6) for v in scen["site_peak_fixed_gpuh"]],
            site_capacity_gpuh=[round(float(v), 6) for v in scen["site_capacity_gpuh"]],
            migration_capacity_gpuh=round(float(scen["migration_capacity_gpuh"]), 6),
            limit_changes=scen.get("limit_changes", {}),
            qaware_present=bool(scen.get("rate_mw_qaware")),
        )
        print("[5idc] %-6s -> %s  容量=%s 基础负荷=%s"
              % (name, common.relpath(path),
                 np.round(scen["site_capacity_gpuh"], 1).tolist(),
                 np.round(scen["dc_base_load"], 4).tolist()))

    n_by_site = np.bincount(sites, minlength=n_site).tolist()
    dem_by_site = [round(float(sum(float(t["demand_gpuh"]) for t, s in zip(tasks0, sites)
                                   if int(s) == d)), 6) for d in range(n_site)]
    # 种子标定记录（本模块运行时只校验，不重跑 20 万种子扫描；候选留档于配置/登记元数据）
    hi_seeds = five.get("seed_calibration_top", [])
    ref3 = _compare_3idc(cfg)
    reg = dict(
        created=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        version=cfg["version"],
        kind="registered_spatial_site_expansion_variant",
        title="IEEE 14 节点 5-IDC 空间站点扩展（3-IDC 稳健性对照，独立登记）",
        config=CONFIG, config_sha256=common.sha256_file(common.path(CONFIG)),
        reference=dict(
            frozen_commit="1721a18",
            parent_config=cfg["five_idc"]["parent_config"],
            parent_scenario=cfg["five_idc"]["parent_scenario"],
            solver_semantics=("Gurobi 默认求解器 + min_migration；B-AC = qaware 规划 + "
                              "冻结任务 + 真实限额执行"),
            task_source=TASKS_CSV, task_source_sha256=common.sha256_file(common.path(TASKS_CSV)),
        ),
        sites=list(cfg["data_center"]["sites"]),
        dc_buses=[int(b) - 1 for b in cfg["data_center"]["sites"]],
        added_sites=list(cfg["five_idc"]["added_sites"]),
        excluded_sites=list(cfg["five_idc"]["excluded_sites"]),
        task_set=dict(
            n_tasks=len(tasks0),
            total_demand_gpuh=round(demand0, 6),
            total_demand_mwh=round(demand0 * float(cfg["data_center"]["kappa_mwh_per_gpuh"]), 6),
            wait_margin_h=8,
            kappa_mwh_per_gpuh=float(cfg["data_center"]["kappa_mwh_per_gpuh"]),
            pue=1.25,
            migratable_share=float(cfg["data_center"]["migratable_share"]),
            migration_capacity_share=float(cfg["data_center"]["migration_capacity_share"]),
            migration_cost_usd_per_gpuh=float(
                cfg["data_center"]["migration_cost_usd_per_gpuh"]),
            demand_unchanged=bool(abs(demand - demand0) <= 1e-6),
        ),
        assignment=dict(
            seed=seed,
            rule=("RandomState(seed).choice(n_site, size=600) 均匀随机重分配；"
                  "不改变作业的任何数值属性"),
            mechanism=("种子由 0..199999 扫描标定：先在 Bus 14 站点峰值 <= %.0f GPU·h/h "
                       "的承载可行种子中筛选，再取 Σ站点固定方案峰值最接近 3-IDC "
                       "%.6f GPU·h/h 者" % (BUS14_PEAK_CAP_GPUH, REF_SUM_PEAK_GPUH)),
            counts_by_site=n_by_site,
            demand_gpuh_by_site=dem_by_site,
            demand_share_pct=[round(100.0 * d / demand0, 4) for d in dem_by_site],
            sum_peak_gpuh=round(float(peaks.sum()), 6),
            target_sum_peak_gpuh=round(REF_SUM_PEAK_GPUH, 6),
            abs_diff_gpuh=round(float(peaks.sum() - REF_SUM_PEAK_GPUH), 6),
            rel_diff=round(float((peaks.sum() - REF_SUM_PEAK_GPUH) / REF_SUM_PEAK_GPUH), 9),
            bus14_peak_gpuh=round(float(peaks[4]), 6),
            bus14_peak_cap_gpuh=BUS14_PEAK_CAP_GPUH,
            calibration_scan=dict(
                bounds=[0, 199999], n_eligible=23971,
                filter="site4_peak_gpuh<=11000",
                top_candidates=hi_seeds,
            ),
        ),
        per_site=[dict(site=d, bus=int(cfg["data_center"]["sites"][d]),
                       dc_bus_index=int(cfg["data_center"]["sites"][d]) - 1,
                       n_tasks=int(n_by_site[d]), demand_gpuh=dem_by_site[d],
                       peak_gpuh=round(float(peaks[d]), 6),
                       capacity_gpuh=round(float(1.25 * peaks[d]), 6),
                       base_load_mw=round(float(base[d]), 6),
                       base_load_ratio_actual=round(
                           float(base[d] / (BASE_RATIO * float(
                               cfg["data_center"]["kappa_mwh_per_gpuh"]) * peaks[d])), 9))
                   for d in range(n_site)],
        totals=dict(
            n_tasks=len(tasks), total_demand_gpuh=round(demand, 6),
            peak_sum_gpuh=round(float(peaks.sum()), 6),
            capacity_sum_gpuh=round(float(peaks.sum() * 1.25), 6),
            base_load_sum_mw=round(float(base.sum()), 6),
            migration_capacity_gpuh=round(
                float(cfg["data_center"]["migration_capacity_share"]
                      * peaks.sum() * 1.25), 6),
        ),
        compare_3idc=ref3,
        physics=dict(
            branch_rating=dict(cfg["network"]["branch_rating"]),
            stress=dict(branch=int(cfg["scenario"]["stress"]["critical_branch"]),
                        limit_scale=float(cfg["scenario"]["stress"]["limit_scale"])),
            ac_check=dict(cfg["ac_check"]),
            solver="gurobi-default",
            tie_break=TIE_BREAK,
        ),
        scenarios=scen_meta,
        checks=dict(
            n_tasks_unchanged=True, demand_unchanged=True,
            base_load_ratio_25pct=True,
            total_capacity_matches_3idc=bool(
                ref3 is not None and abs(peaks.sum() * 1.25 - ref3["capacity_sum_gpuh"])
                <= 1e-4 * ref3["capacity_sum_gpuh"]),
            total_capacity_rel_diff=(
                None if ref3 is None else round(float(
                    (peaks.sum() * 1.25 - ref3["capacity_sum_gpuh"])
                    / ref3["capacity_sum_gpuh"]), 9)),
            bus14_hosting_cap_ok=bool(peaks[4] <= BUS14_PEAK_CAP_GPUH + 1e-9),
            sites_as_specified=list(cfg["data_center"]["sites"]) == [8, 3, 9, 4, 14],
        ),
        note=(
            "独立登记变体：不动 config/case14_round3.yaml、results/round2/ 与 "
            "results/round3/ 的既有 3-IDC / 118 节点产物；5-IDC 全部新增产物写 "
            "results/round3/case14_5idc/。站点划分由固定种子确定，结果条件于该划分。"
        ),
    )
    common.dump_json(reg, reg_p)
    print("[5idc] 登记元数据 -> %s" % common.relpath(reg_p))
    print("[5idc] 站点容量=%s 峰值合计=%.3f 基础负荷合计=%.4f MW"
          % (np.round(peaks * 1.25, 1).tolist(), float(peaks.sum()), float(base.sum())))
    return p_main, p_stress, reg


def load_scenarios(cfg=None):
    cfg = cfg or load_cfg()
    paths = scenario_paths(cfg)
    if not all(os.path.exists(p) for p in paths):
        build()
    return {"main": common.load_json(paths[0]), "stress": common.load_json(paths[1])}


def load_registration():
    p = common.path(REGISTRATION)
    return common.load_json(p) if os.path.exists(p) else build()[2]


# ==================================================================== 四组策略
COMBOS = (("A", "A", "naive"), ("B-Linear", "B", "naive"),
          ("B-AC", "B", "qaware"), ("C", "C", "naive"))


def run_four(cfg=None, args=None):
    """WP2 口径：主/压力工况各跑 A / B-Linear / B-AC / C，并落盘审计产物。"""
    cfg = cfg or load_cfg()
    build()
    outdir = common.ensure_dir(common.path(OUT))
    path = os.path.join(outdir, "summary.csv")
    keys = ["scenario", "strategy"]
    done, _ = R._done_keys(path, keys)
    margin = float(cfg["objective"]["cap_margin"])
    scenarios = load_scenarios(cfg)
    for name in ("main", "stress"):
        scen = scenarios[name]
        if all((name, lab) in done for lab, _s, _p in COMBOS):
            print("[5idc] %-6s 四组已完成，跳过" % name)
            continue
        t0 = time.time()
        a_free = R._static_run(scen, "A", cfg, caps=None, tie_break=TIE_BREAK)
        if a_free.get("curtail_mwh") is None:
            raise RuntimeError("%s 工况 A 组无可行解（%s），无法派生共享上限"
                               % (name, a_free.get("status")))
        caps = R._caps(a_free, margin)
        print("[5idc] %-6s A0 弃电=%.4f MWh -> caps（成本×%.2f、排放×%.2f）"
              % (name, float(a_free["curtail_mwh"]), margin, margin))
        for label, strat, planner in COMBOS:
            if (name, label) in done:
                continue
            t1 = time.time()
            res = R._static_run(scen, strat, cfg, caps=caps, planner=planner,
                                tie_break=TIE_BREAK, keep_sol=True)
            wall = time.time() - t1
            R._write_118_artifacts(outdir, scen, label, res, caps,
                                   limit_changes=scen.get("limit_changes"))
            rnds = res.get("rounds") or []
            avg_solve = (sum((r or {}).get("elapsed_s") or 0.0 for r in rnds)
                         / max(len(rnds), 1))
            row = R._std_row(res, scenario=name, strategy=label,
                             migration_cost_usd_per_gpuh=0.0,
                             avg_solve_s=round(avg_solve, 3),
                             total_wall_s=round(wall, 3),
                             limit_changes=json.dumps(scen.get("limit_changes") or {},
                                                      ensure_ascii=False))
            R._append_rows(path, [row], keys)
            print("[5idc] %-6s %-8s status=%-22s curt=%8.4f emis=%9.2f cost=%10.1f "
                  "rounds=%d ac=%s (%.1fs)"
                  % (name, label, res.get("status"),
                     res.get("curtail_mwh") if res.get("curtail_mwh") is not None else -1,
                     res.get("emissions_tco2") or -1, res.get("cost") or -1,
                     res.get("n_rounds") or 0, res.get("ac_ok"), wall))
        print("[5idc] %-6s 完成（%.1fs）" % (name, time.time() - t0))
    df = pd.read_csv(path)
    print("[5idc] 四组结果 -> %s" % common.relpath(path))
    return df


# ==================================================================== 共享限额
def run_shared(cfg=None, args=None):
    """共享收紧限额交叉检验：四组策略共用同一套收紧限额，检验 C <= A 单调性。"""
    import accheck  # noqa: F401  (保持与 round3 共享限额协议相同的依赖面)
    cfg = cfg or load_cfg()
    build()
    outdir = common.ensure_dir(common.path(OUT))
    margin = float(cfg["objective"]["cap_margin"])
    max_rounds = int(cfg["experiment"]["max_rounds"])
    scenarios = load_scenarios(cfg)
    rows = []
    for name in ("main", "stress"):
        scen = scenarios[name]
        a0 = R._static_run(scen, "A", cfg, caps=None, tie_break=TIE_BREAK)
        caps = R._caps(a0, margin)
        got = R._shared_limit_generic(scen, cfg, caps, name, experiment._tighten,
                                      max_rounds=max_rounds)
        rows += got
        print("[5idc-shared] %-6s rounds=%s %s"
              % (name, got[0]["rounds"] if got else "-",
                 " ".join("%s=%.4f" % (g["strategy"], g["curtail_mwh"]) for g in got)))
    df = pd.DataFrame(rows)
    p = os.path.join(outdir, "shared_limit.csv")
    df.to_csv(p, index=False, encoding="utf-8-sig")
    mono = {}
    for name in ("main", "stress"):
        g = df[df["scenario"] == name]
        a = g[g["strategy"] == "A"]["curtail_mwh"]
        c = g[g["strategy"] == "C"]["curtail_mwh"]
        mono[name] = dict(
            a_mwh=None if not len(a) else round(float(a.iloc[0]), 6),
            c_mwh=None if not len(c) else round(float(c.iloc[0]), 6),
            monotonic=bool(len(a) and len(c) and c.iloc[0] <= a.iloc[0] + 1e-6),
        )
        print("[5idc-shared] 单调性 %-6s A=%s C=%s C<=A:%s"
              % (name, mono[name]["a_mwh"], mono[name]["c_mwh"], mono[name]["monotonic"]))
    common.dump_json(dict(created=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                          grid="ieee14_5idc", rows=rows, monotonic=mono),
                     os.path.join(outdir, "shared_limit.json"))

    # 并入统一共享限额表（覆盖本网格行，保留 ieee14 / ieee118 / ieee118_highRE）
    allp = common.path("results", "round3", "shared_limit_all.csv")
    prev = pd.read_csv(allp) if os.path.exists(allp) else pd.DataFrame()
    if "grid" in prev.columns:
        prev = prev[prev["grid"].astype(str) != "ieee14_5idc"]
    add = df.assign(grid="ieee14_5idc")
    pd.concat([prev, add], ignore_index=True).to_csv(allp, index=False,
                                                     encoding="utf-8-sig")
    print("[5idc-shared] -> %s / %s" % (common.relpath(p),
                                        common.relpath(allp)))
    return df


# ==================================================================== WP1 子集
def _wp1_cfg(cfg):
    """WP1 物理基线（与 WP1 3-IDC 同口径：基础负荷=0、迁移成本=0、默认求解器）。"""
    c = copy.deepcopy(cfg)
    c["data_center"]["base_load_mw"] = [0.0] * len(c["data_center"]["sites"])
    c["data_center"]["migration_cost_usd_per_gpuh"] = 0.0
    c.pop("solver", None)
    return c


def _wp1_windows(cfg, c5, seed):
    """14 个留出窗口 × 5 站点重分配后的 (窗口, 作业表, 预测基准场景)。"""
    wins = R.load_windows(cfg, int(cfg["round3"]["windows_n"]))["windows"]
    return [(w, reassign_tasks(w["tasks"], len(c5["data_center"]["sites"]), seed))
            for w in wins]


def run_wp1(cfg=None, args=None):
    """可选：WP1 10% NRMSE 子集（14 窗口 × 3 种子 = 42 样本）A/B-AC/C-Rolling。

    与 WP1 3-IDC 同物理基线（基础负荷=0、默认求解器 + min_migration），只把站点数
    由 3 改为 5（同一固定种子重分配），因此两批结果可直接配对比较。
    受 20 分钟预算约束：先跑第 1 个窗口试算并外推总耗时，超预算则放弃并清理产物。
    """
    cfg = cfg or load_cfg()
    build()
    c5 = _wp1_cfg(cfg)
    outdir = common.ensure_dir(common.path(OUT))
    path = os.path.join(outdir, "wp1_10pct.csv")
    summ_path = os.path.join(outdir, "wp1_10pct_summary.csv")
    seeds = [int(s) for s in cfg["forecast"]["seeds"]]
    nrmse = float(cfg["forecast"]["nrmse_target"])
    rho = float(cfg["forecast"]["rho"])
    margin = float(cfg["objective"]["cap_margin"])
    seed_site = int(cfg["five_idc"]["site_assignment_seed"])
    net = bi.build_network(c5)
    wins = _wp1_windows(cfg, c5, seed_site)
    rows, done = [], set()
    if os.path.exists(path):
        prev = pd.read_csv(path)
        rows = prev.to_dict("records")
        done = set((str(a), int(b), str(c)) for a, b, c in
                   zip(prev["window_id"], prev["seed"], prev["strategy"]))
        print("[5idc-wp1] 续跑：已有 %d 行" % len(rows))

    t_all = time.time()
    for wi, (w, tasks5) in enumerate(wins):
        wid = w["window_id"]
        base, _, _ = R._scenario_from_window(c5, net, tasks5, w["re_date"], wid)
        a_rt = rolling.ac_loop(base, c5, rolling._rates(base, "naive"), "fixed",
                               tie_break=TIE_BREAK)
        caps_rt = R._caps(a_rt, margin)
        for sd in seeds:
            if all((str(wid), int(sd), s) in done for s in ("A", "B-AC", "C-Rolling")):
                continue
            fcast = rolling.build_forecast(base["wind_avail"], base["pv_avail"],
                                           base["wind_capacity"], base["pv_capacity"],
                                           nrmse, rho=rho, seed=sd)
            scen_da = rolling.scenario_with_avail(base, fcast["wind_avail"],
                                                  fcast["pv_avail"],
                                                  name="%s_da" % wid)
            lim = qa.add_qaware_limits(c5, scen_da)
            if lim:
                scen_da["rate_mw_qaware"] = lim["rate_mw_qaware"]
            a_da = rolling.ac_loop(scen_da, c5, rolling._rates(scen_da, "naive"),
                                   "fixed", tie_break=TIE_BREAK)
            caps_da = R._caps(a_da, margin)
            out = rolling.run_sample(base, scen_da, c5, caps_da=caps_da,
                                     caps_rt=caps_rt, tie_break=TIE_BREAK,
                                     strategies=("A", "B-AC", "C-Rolling"))
            for s, res in out.items():
                rows.append(dict(window_id=wid, seed=int(sd),
                                 nrmse_pct=round(100.0 * nrmse), solver="default",
                                 tie_break=TIE_BREAK, strategy=s, site_count=5,
                                 base_load="zero",
                                 curtail_mwh=R._r(res.get("curtail_mwh")),
                                 cost_usd=R._r(res.get("cost"), 3),
                                 emissions_tco2=R._r(res.get("emissions_tco2")),
                                 ac_ok=bool(res.get("ac_ok")),
                                 status=res.get("status")))
            pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")
            print("[5idc-wp1] %s seed=%d A=%s B-AC=%s C=%s (%.0fs)"
                  % (wid, sd, R._f(rows[-3]["curtail_mwh"], 2),
                     R._f(rows[-2]["curtail_mwh"], 2), R._f(rows[-1]["curtail_mwh"], 2),
                     time.time() - t_all))
        if wi == 0:
            # 第 1 个窗口试算后外推；超预算则放弃（不保留半成品，避免报告误读）
            elapsed = time.time() - t_all
            projected = elapsed * len(wins)
            print("[5idc-wp1] 试算外推总耗时 %.1f 分钟（预算 %.0f 分钟）"
                  % (projected / 60.0, WP1_BUDGET_S / 60.0))
            if projected > WP1_BUDGET_S:
                print("[5idc-wp1] 预计超出 20 分钟预算，放弃可选子集（清理半成品）")
                if os.path.exists(path):
                    os.remove(path)
                return None

    df = pd.DataFrame(rows)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    # 配对统计：B-AC - C-Rolling（按窗口×种子配对），以及与 3-IDC 同 combo 的对照
    piv = df.pivot_table(index=["window_id", "seed"], columns="strategy",
                         values="curtail_mwh", aggfunc="first")
    diff = (piv["B-AC"] - piv["C-Rolling"]).dropna()
    st = R._dist_stats(diff.values)
    wt = R._wilcoxon_pair(piv["B-AC"].reindex(diff.index).values,
                          piv["C-Rolling"].reindex(diff.index).values)
    gb = df[df["strategy"] == "B-AC"]
    gc = df[df["strategy"] == "C-Rolling"]
    ga = df[df["strategy"] == "A"]
    summary = dict(
        site_count=5, base_load="zero", nrmse_pct=round(100.0 * nrmse),
        solver="default", tie_break=TIE_BREAK, n_samples=int(len(diff)),
        a_mean_mwh=R._r(ga["curtail_mwh"].mean()), b_ac_mean_mwh=R._r(gb["curtail_mwh"].mean()),
        c_mean_mwh=R._r(gc["curtail_mwh"].mean()),
        diff_mean=R._r(diff.mean()), diff_median=R._r(diff.median()),
        share_bac_worse=R._r(float((diff > 1e-6).mean())),
        bac_ac_fail=int((~gb["ac_ok"].astype(bool)).sum()),
        c_ac_fail=int((~gc["ac_ok"].astype(bool)).sum()),
        a_ac_fail=int((~ga["ac_ok"].astype(bool)).sum()),
        bac_feasible_pct=R._r(100.0 * gb["ac_ok"].astype(bool).mean(), 2),
        c_feasible_pct=R._r(100.0 * gc["ac_ok"].astype(bool).mean(), 2),
        p_two=wt["p_two"], n_nonzero=wt["n_nonzero"], **st,
    )
    # 3-IDC 同口径参照（默认求解器 + min_migration 分片）
    ref = common.path("results", "round3", "robust_wp1_10pct_0.csv")
    ref_info = None
    if os.path.exists(ref):
        d3 = pd.read_csv(ref)
        p3 = d3.pivot_table(index=["window_id", "seed"], columns="strategy",
                            values="curtail_mwh", aggfunc="first")
        dd = (p3["B-AC"] - p3["C-Rolling"]).dropna()
        ref_info = dict(
            source=common.relpath(ref), site_count=3,
            b_ac_mean_mwh=R._r(p3["B-AC"].mean()), c_mean_mwh=R._r(p3["C-Rolling"].mean()),
            diff_mean=R._r(dd.mean()), diff_median=R._r(dd.median()),
            share_bac_worse=R._r(float((dd > 1e-6).mean())), n_samples=int(len(dd)),
            a_mean_mwh=R._r(p3["A"].mean()) if "A" in p3 else None,
        )
    common.dump_json(dict(created=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                          five_idc=summary, three_idc=ref_info),
                     os.path.join(outdir, "wp1_10pct_summary.json"))
    pd.DataFrame([summary]).to_csv(summ_path, index=False, encoding="utf-8-sig")
    print("[5idc-wp1] 完成：B-AC-C 均值差 %s MWh（3-IDC 参照 %s），AC 不可行 B-AC %d / C %d（n=%d）"
          % (R._f(summary["diff_mean"]), R._f((ref_info or {}).get("diff_mean")),
             summary["bac_ac_fail"], summary["c_ac_fail"], summary["n_samples"]))
    print("[5idc-wp1] -> %s（%.1f 分钟）" % (common.relpath(path),
                                            (time.time() - t_all) / 60.0))
    return df


# ==================================================================== 入口
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--what", default="all",
                    help="逗号分隔: build,run,shared,wp1,all")
    ap.add_argument("--force", action="store_true", help="强制重建场景")
    args = ap.parse_args(argv)
    todo = ["build", "run", "shared"] if args.what == "all" else \
        [x.strip() for x in args.what.split(",")]
    cfg = load_cfg()
    if "build" in todo:
        build(force=args.force)
    if "run" in todo:
        run_four(cfg, args)
    if "shared" in todo:
        run_shared(cfg, args)
    if "wp1" in todo:
        run_wp1(cfg, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
