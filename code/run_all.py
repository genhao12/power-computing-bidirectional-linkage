# -*- coding: utf-8 -*-
"""首轮六组实验编排：主工况 + 压力工况 × A/B/C。

用法:
    python code/run_all.py
    python code/run_all.py --tag round1
    python code/run_all.py --scenario main

产物（每个工况-策略一组）:
    <out>/<工况>_<策略>_result.json     求解状态、指标、反馈与回退记录
    <out>/<工况>_<策略>_timeseries.csv  逐时风光消纳、机组出力、站点负荷、交流校核
    <out>/<工况>_<策略>_tasks.csv       逐任务服务量与站点分配
    <out>/<工况>_<策略>_ac_flows.csv    逐时逐支路交流潮流与负载率
汇总:
    <out>/summary.csv / summary.json / report.md
"""
import argparse
import os
import time

import numpy as np
import pandas as pd

import build_inputs
import common
import experiment


def _r(v, nd):
    if v is None:
        return None
    try:
        return round(float(v), nd)
    except Exception:  # noqa: BLE001
        return v


def _group_row(scen_name, strategy, res):
    ac = res.get("ac") or {}
    rounds = res.get("rounds", [])
    n_rollback = sum(1 for r in rounds if r.get("rollback"))
    solve_s = sum(r.get("elapsed_s") or 0.0 for r in rounds)
    return dict(
        scenario=scen_name, strategy=strategy, status=res.get("status"),
        ac_pass=bool(res.get("ac_ok", False)),
        curtail_mwh=_r(res.get("curtail_mwh"), 4),
        curtail_rate=_r(res.get("curtail_rate"), 6),
        avail_mwh=_r(res.get("avail_mwh"), 3),
        cost=_r(res.get("cost"), 3),
        emissions_tco2=_r(res.get("emissions_tco2"), 4),
        task_completion_rate=_r(res.get("task_delivered_ratio"), 6),
        tasks_completed=res.get("tasks_completed"), n_tasks=res.get("n_tasks"),
        ac_max_loading=_r(ac.get("max_loading"), 5),
        ac_worst_hour=ac.get("worst_hour"),
        ac_branch_violations=ac.get("n_branch_violations"),
        ac_voltage_violations=ac.get("n_voltage_violations"),
        ac_gen_violations=ac.get("n_gen_violations"),
        ac_min_loadbus_vm=_r(ac.get("min_load_bus_vm"), 5),
        ac_max_loadbus_vm=_r(ac.get("max_load_bus_vm"), 5),
        ac_avg_loss_mw=_r(ac.get("avg_loss_mw"), 3),
        rounds=res.get("n_rounds"), rollbacks=n_rollback,
        solve_elapsed_s=round(solve_s, 3),
        candidate_curtail_mwh=_r((rounds[0] or {}).get("curtail_mwh") if rounds else None, 4),
        dc_energy_by_site_mwh=[_r(v, 2) for v in (res.get("dc_energy_by_site_mwh") or [])],
        task_frozen=res.get("task_frozen"),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default=None)
    ap.add_argument("--scenario", default="all", choices=["all", "main", "stress"])
    ap.add_argument("--outdir", default=None)
    args = ap.parse_args()

    cfg = build_inputs.load_config()
    tag = args.tag or time.strftime("%Y%m%dT%H%M%S")
    outdir = args.outdir or common.path("results", "run_%s" % tag)
    common.ensure_dir(outdir)

    names = ["main", "stress"] if args.scenario == "all" else [args.scenario]
    scen_map = {n: common.load_json(common.path("data", "processed", "scenario_%s.json" % n)) for n in names}

    meta = dict(
        tag=tag, created=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        config_sha256=common.sha256_file(common.path("config", "case14.yaml")),
        input_fingerprint=common.load_json(common.path("data", "processed", "input_fingerprint.json")),
        env_report=common.relpath(common.path("results", "env_report.json")),
        implementation="独立实现（工作区未提供 V7.0 v2 源码，按实施方案与任务书重建）",
        solver="Gurobi 10.0.1",
    )
    common.dump_json(meta, os.path.join(outdir, "run_meta.json"))

    rows, pair, caps_by_scen = [], [], {}
    for name in names:
        scen = scen_map[name]
        print("=" * 72)
        print("[%s] 开始" % name)
        a_free = experiment.run_group(scen, "A", cfg, caps=None, run_id=tag, out_dir=None)
        if a_free.get("status") not in ("AC_PASS", "AC_PASS_AFTER_ROLLBACK"):
            print("[%s] A 组未通过交流校核（%s），仍继续并记录" % (name, a_free.get("status")))
        cap_margin = float(cfg["objective"]["cap_margin"])
        caps = dict(cost=None if a_free.get("cost") is None else a_free["cost"] * cap_margin,
                    emissions=None if a_free.get("emissions_tco2") is None else a_free["emissions_tco2"] * cap_margin)
        caps_by_scen[name] = caps
        print("[%s] 共享上限：成本 <= %.1f, 排放 <= %.3f（参考方案 A × %.2f）"
              % (name, caps["cost"] or 0, caps["emissions"] or 0, cap_margin))

        results = {}
        for strat in ("A", "B", "C"):
            res = experiment.run_group(scen, strat, cfg, caps=caps, run_id=tag, out_dir=outdir)
            results[strat] = res
            row = _group_row(name, strat, res)
            rows.append(row)
            print("  %s: status=%-22s AC=%-5s rounds=%s curt=%s MWh (%.2f%%)  maxLoad=%s  cost=%s"
                  % (strat, row["status"], row["ac_pass"], row["rounds"], row["curtail_mwh"],
                     100 * (row["curtail_rate"] or 0.0), row["ac_max_loading"], row["cost"]))
        a, b, c = results["A"], results["B"], results["C"]
        d_ab = None if (a.get("curtail_mwh") is None or b.get("curtail_mwh") is None) else a["curtail_mwh"] - b["curtail_mwh"]
        d_bc = None if (b.get("curtail_mwh") is None or c.get("curtail_mwh") is None) else b["curtail_mwh"] - c["curtail_mwh"]
        pair.append(dict(scenario=name, A_curtail=_r(a.get("curtail_mwh"), 4), B_curtail=_r(b.get("curtail_mwh"), 4),
                         C_curtail=_r(c.get("curtail_mwh"), 4),
                         A_minus_B_MWh=_r(d_ab, 4), B_minus_C_MWh=_r(d_bc, 4),
                         A_candidate=_r(((a.get("rounds") or [{}])[0]).get("curtail_mwh"), 4),
                         B_candidate=_r(((b.get("rounds") or [{}])[0]).get("curtail_mwh"), 4),
                         C_candidate=_r(((c.get("rounds") or [{}])[0]).get("curtail_mwh"), 4),
                         caps=caps,
                         valid_pair=bool(a.get("ac_ok") and b.get("ac_ok") and c.get("ac_ok"))))
        print("[%s] A-B = %s MWh, B-C = %s MWh" % (name, _r(d_ab, 4), _r(d_bc, 4)))

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(outdir, "summary.csv"), index=False, encoding="utf-8-sig")
    common.dump_json(dict(meta=meta, groups=rows, pairs=pair, caps=caps_by_scen),
                     os.path.join(outdir, "summary.json"))
    _write_report(outdir, meta, rows, pair, caps_by_scen)
    print("=" * 72)
    print("[done] 汇总: %s" % common.relpath(os.path.join(outdir, "summary.csv")))
    for p in pair:
        print("  %s: A=%s B=%s C=%s | A-B=%s | B-C=%s"
              % (p["scenario"], p["A_curtail"], p["B_curtail"], p["C_curtail"],
                 p["A_minus_B_MWh"], p["B_minus_C_MWh"]))
    return 0


def _write_report(outdir, meta, rows, pair, caps_by_scen):
    lines = ["# 首轮 IEEE 14 节点 A/B/C 六组实验结果", "",
             "- 运行标签：%s" % meta["tag"],
             "- 生成时间：%s" % meta["created"],
             "- 实现方式：%s" % meta["implementation"],
             "- 求解器：%s" % meta["solver"],
             "- 配置哈希：%s" % meta["config_sha256"],
             "", "## 1. 逐组状态", "",
             "| 工况 | 策略 | 状态 | 交流合格 | 轮数 | 弃电量 MWh | 弃电率 | 成本 | 排放 tCO2 | 按期完成率 | 最大负载率 |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| %s | %s | %s | %s | %s | %s | %.2f%% | %s | %s | %s | %s |" % (
            r["scenario"], r["strategy"], r["status"], r["ac_pass"], r["rounds"],
            r["curtail_mwh"], 100 * (r["curtail_rate"] or 0), r["cost"], r["emissions_tco2"],
            r["task_completion_rate"], r["ac_max_loading"]))
    lines += ["", "## 2. 配对结果", "",
              "| 工况 | A 弃电 | B 弃电 | C 弃电 | A-B | B-C | 成本上限 | 排放上限 | 可配对 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for p in pair:
        c = p["caps"]
        lines.append("| %s | %s | %s | %s | %s | %s | %.1f | %.3f | %s |" % (
            p["scenario"], p["A_curtail"], p["B_curtail"], p["C_curtail"],
            p["A_minus_B_MWh"], p["B_minus_C_MWh"], c["cost"] or 0, c["emissions"] or 0, p["valid_pair"]))
    lines += ["", "## 3. 口径", "",
              "- 弃电量 = Σ(可用风光功率 - 最终执行消纳功率)·Δt，全部来自通过交流校核的执行点。",
              "- A-B 为任务时空灵活性收益；B-C 为线路/电压反馈带来的双向联动增量；正负均保留。",
              "- candidate 值为未做交流校核的线性模型解，仅用于诊断，不进入比较。",
              ""]
    with open(os.path.join(outdir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())
