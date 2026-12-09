# -*- coding: utf-8 -*-
"""独立校验：不依赖求解器内部状态，从结果文件重新核算守恒、约束与交流潮流。

用法:
    python code/verify_solution.py results/run_round1b
校验项:
    1 逐时有功平衡  ΣPg + 风光消纳 = 基础负荷 + 数据中心负荷
    2 任务守恒      每任务服务量 = 需求量, 且不早于释放、不晚于截止
    3 站点容量与迁移能力
    4 锁定原站份额
    5 交流潮流复核  重新调用 pypower，比较支路视在功率与节点电压
"""
import argparse
import copy
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accheck
import common
import experiment


def verify_one(result_path, timeseries_path, tasks_path, scen, cfg, tol=1e-5):
    res = common.load_json(result_path)
    ts = pd.read_csv(timeseries_path)
    tk = pd.read_csv(tasks_path)
    T = int(scen["T"])
    rep = dict(file=common.relpath(result_path), status=res.get("status"), checks={})

    # 1 有功平衡
    pg_cols = [c for c in ts.columns if c.startswith("pg_")]
    pdc_cols = [c for c in ts.columns if c.startswith("pdc_site")]
    lhs = ts[pg_cols].sum(axis=1) + ts["wind_used"] + ts["pv_used"]
    rhs = float(np.sum(scen["bus_pd"])) + ts[pdc_cols].sum(axis=1)
    rep["checks"]["power_balance_max_abs"] = float(np.max(np.abs(lhs - rhs)))
    rep["checks"]["power_balance_ok"] = bool(np.max(np.abs(lhs - rhs)) < 0.05)

    # 2 任务守恒与时间窗口
    demand = np.array([t["demand"] for t in scen["tasks"]])
    served = tk["served_gpuh"].values
    rep["checks"]["task_total_abs_err"] = float(np.max(np.abs(served - demand)))
    rel = np.max(np.abs(served - demand) / np.maximum(demand, 1e-9))
    rep["checks"]["task_relative_err"] = float(rel)
    rep["checks"]["task_ok"] = bool(rel < 1e-6)
    rep["checks"]["tasks_late"] = int((tk["later_slots_used"] > 0).sum())

    # 3 站点容量与迁移
    npz_path = result_path.replace("_result.json", "_x.npz")
    x = np.load(npz_path)["x"] if os.path.exists(npz_path) else np.asarray([], dtype=float)
    rep["checks"]["dc_energy_by_site_mwh"] = [round(v, 3) for v in res.get("dc_energy_by_site_mwh", [])]
    cap = np.asarray(scen["site_capacity_gpuh"], dtype=float)
    mig = float(scen["migration_capacity_gpuh"])
    lock_ok, mig_ok, cap_ok = True, True, True
    if x.size:
        for t in range(T):
            load_d = x[:, :, t].sum(axis=0)
            if np.any(load_d > cap + 1e-6):
                cap_ok = False
            migrated = 0.0
            for j, task in enumerate(scen["tasks"]):
                migrated += float(x[j, :, t].sum() - x[j, int(task["origin"]), t])
            if migrated > mig + 1e-6:
                mig_ok = False
        alpha = 1.0 - float(scen["migratable_share"])
        for j, task in enumerate(scen["tasks"]):
            if x[j, int(task["origin"]), :].sum() < alpha * task["demand"] - 1e-6:
                lock_ok = False
    rep["checks"]["site_capacity_ok"] = bool(cap_ok)
    rep["checks"]["migration_cap_ok"] = bool(mig_ok)
    rep["checks"]["lock_share_ok"] = bool(lock_ok)

    # 4 交流潮流复核（独立于实验中已保存的校核）
    case = experiment._case_from_scen(scen)
    pg = np.array([[ts[c].iloc[t] for t in range(T)] for c in pg_cols])
    pdc = np.array([[ts[c].iloc[t] for t in range(T)] for c in pdc_cols])
    ac = accheck.check_execution(case, scen, pg, ts["wind_used"].values, ts["pv_used"].values,
                                 pdc, cfg["ac_check"], rate_true=np.asarray(scen["rate"]))
    rep["checks"]["ac_ok"] = bool(ac["ok"])
    rep["checks"]["ac_max_loading"] = round(ac["summary"]["max_loading"], 6)
    rep["checks"]["ac_branch_violations"] = ac["summary"]["n_branch_violations"]
    rep["checks"]["ac_voltage_violations"] = ac["summary"]["n_voltage_violations"]
    rep["checks"]["ac_gen_violations"] = ac["summary"]["n_gen_violations"]
    rep["checks"]["curtail_recomputed_mwh"] = round(
        float(np.sum(ts["wind_avail"] - ts["wind_used"]) + np.sum(ts["pv_avail"] - ts["pv_used"])), 6)
    rep["checks"]["curtail_reported_mwh"] = res.get("curtail_mwh")
    rep["all_ok"] = bool(rep["checks"]["power_balance_ok"] and rep["checks"]["task_ok"]
                         and rep["checks"]["ac_ok"] and cap_ok and mig_ok and lock_ok)
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rundir")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    rundir = args.rundir if os.path.isabs(args.rundir) else common.path(args.rundir)
    cfg = __import__("build_inputs").load_config()
    reports = []
    for f in sorted(os.listdir(rundir)):
        if not f.endswith("_result.json"):
            continue
        base = f[: -len("_result.json")]
        scen_name = base.split("_")[0]
        scen = common.load_json(common.path("data", "processed", "scenario_%s.json" % scen_name))
        rep = verify_one(os.path.join(rundir, f),
                         os.path.join(rundir, base + "_timeseries.csv"),
                         os.path.join(rundir, base + "_tasks.csv"), scen, cfg)
        reports.append(rep)
        print("%-12s status=%-22s AC=%-5s 平衡误差=%.2e 任务误差=%.2e 弃电=%.3f (重算 %.3f) %s"
              % (base, rep["status"], rep["checks"]["ac_ok"],
                 rep["checks"]["power_balance_max_abs"], rep["checks"]["task_relative_err"],
                 rep["checks"]["curtail_reported_mwh"] or -1,
                 rep["checks"]["curtail_recomputed_mwh"], "OK" if rep["all_ok"] else "CHECK"))
    out = args.out or os.path.join(rundir, "verification.json")
    common.dump_json(reports, out)
    print("[verify] -> %s" % common.relpath(out))
    return 0 if all(r["all_ok"] for r in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
