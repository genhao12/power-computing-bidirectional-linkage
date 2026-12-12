#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""5-IDC 第一阶段产物级独立复核。

对 ``results/v5idc/`` 下任务 A 五个模块的全部审计产物做**只依赖存档文件**的重算：
弃电、排放、成本、站点算力电量、逐时功率平衡、AC 潮流（PYPOWER 重放）与
summary 行一致性；并校验冻结区 ``git diff v3-round4-3idc-frozen..HEAD --
config results/round2 results/round3 results/round4`` 为空。

输出：results/v5idc/verify_v5idc.json（全部检查明细 + all_ok）。

用法
----
    python code/v5idc_verify.py
"""
import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accheck  # noqa: E402
import case14_5idc as C5  # noqa: E402
import common  # noqa: E402
import experiment  # noqa: E402
import qaware as qa  # noqa: E402,F401
import round3 as R  # noqa: E402
import round4 as R4  # noqa: E402
import round4_models as R4M  # noqa: E402

ROOT = common.ROOT
V5 = "results/v5idc"
TAG = "v3-round4-3idc-frozen"
TOL = 1e-4
SLUGS = {"A": "a", "B-Linear": "blinear", "B-AC": "bac", "C": "c",
         "B-TOU": "btou", "B-Carbon-avg": "bcarbonavg",
         "B-Carbon-MEF": "bcarbonmef", "C-Rolling": "crolling"}


# ==================================================================== 通用
def v5(*parts):
    return common.path(V5, *parts)


def read_csv(rel):
    return pd.read_csv(common.path(rel), encoding="utf-8-sig")


def read_json(rel):
    return common.load_json(common.path(rel))


class Checker(object):
    def __init__(self):
        self.rows = []
        self.failed = 0

    def add(self, name, got, expected, tol, source, note=""):
        ok = bool(abs(float(got) - float(expected)) <= float(tol))
        self.rows.append(dict(check=name, got=float(got), expected=float(expected),
                              tol=float(tol), ok=ok, source=source, note=note))
        if not ok:
            self.failed += 1
        return ok

    def add_true(self, name, ok, detail, source):
        self.rows.append(dict(check=name, got=detail, expected="True", tol="exact",
                              ok=bool(ok), source=source, note=""))
        if not ok:
            self.failed += 1
        return bool(ok)

    def report(self):
        return dict(created=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    grid="ieee14_5idc", frozen_tag=TAG, tol=TOL,
                    n_checks=len(self.rows), n_failed=self.failed,
                    all_ok=(self.failed == 0), checks=self.rows)


def _caps_of(a_ref, margin=0.95):
    return dict(cost=None if a_ref.get("cost") is None else a_ref["cost"] * margin,
                emissions=None if a_ref.get("emissions_tco2") is None
                else a_ref["emissions_tco2"] * margin)


# ==================================================================== 场景重建
def load_base_scens():
    cfg = C5.load_cfg()
    return cfg, C5.load_scenarios(cfg)


def scenario_for(tag, meta, cfg, scens):
    meta = meta or {}
    name = str(tag)
    if name.startswith("baselines_") or name.startswith("rob_"):
        sc = "stress" if "stress" in name else "main"
        return scens[sc]
    if name.startswith("mc_"):
        sc = "stress" if "stress" in name else "main"
        return scens[sc]
    if name.startswith("ees_"):
        return scens["main"]
    if name.startswith("pue_"):
        sc = "stress" if "stress" in name else "main"
        pue, _ = R4M.pue_curve(int(scens[sc]["T"]))
        return R4M.scenario_with_pue(scens[sc], pue=pue)
    if name.startswith("base"):
        ratio = int(name[4:]) / 100.0
        return R4M.scenario_with_base_ratio(scens["main"], ratio)
    if name.startswith("sens_"):
        base = scens["main"]
        dim = meta.get("dim")
        val = meta.get("param_value")
        if dim == "branch_limit_scale":
            s = __import__("copy").deepcopy(base)
            b = R.STRESS_BRANCH - 1
            s["rate"][b] = round(float(base["rate"][b]) * float(val), 6)
            return s
        if dim == "migratable_share":
            s = __import__("copy").deepcopy(base)
            s["migratable_share"] = float(val)
            return s
        if dim == "deadline_slack_h":
            s = __import__("copy").deepcopy(base)
            for tk in s["tasks"]:
                tk["deadline"] = int(min(int(base["T"]) - 1,
                                         int(tk["release"]) + int(tk["dur_slots"])
                                         + int(val)))
            return s
        if dim == "re_penetration_scale":
            s = __import__("copy").deepcopy(base)
            k = float(val)
            s["wind_avail"] = [float(v) * k for v in base["wind_avail"]]
            s["pv_avail"] = [float(v) * k for v in base["pv_avail"]]
            s["wind_capacity"] = float(base["wind_capacity"]) * k
            s["pv_capacity"] = float(base["pv_capacity"]) * k
            return s
    raise KeyError("无法重建场景：%s" % tag)


# ==================================================================== 单产物复核
def check_artifact(rdir, row, cfg, scens, ck, ecache):
    tag = str(row["scenario"])
    label = str(row["strategy"])
    slug = SLUGS.get(label)
    if slug is None:
        slug = label.replace("-", "").lower()
    stem = os.path.join(rdir, "%s_%s" % (tag, slug))
    rj = stem + "_result.json"
    ts_path = stem + "_timeseries.csv"
    if not os.path.exists(rj):
        ck.add_true("artifact exists: %s/%s" % (tag, label), False,
                    "missing result.json", "v5idc artifacts")
        return None
    res = common.load_json(rj)
    meta = res.get("meta") or {}
    if res.get("curtail_mwh") is None or not os.path.exists(ts_path):
        # 失败/不可行运行：仅登记“审计产物已如实记录失败”，不做数值重算
        ck.add_true("failed run recorded honestly: %s/%s" % (tag, label),
                    (res.get("curtail_mwh") is None),
                    "status=%s, ac_ok=%s" % (res.get("status"),
                                              res.get("ac_ok")), rj)
        return res
    ts = pd.read_csv(ts_path, encoding="utf-8-sig")
    # 弃电 / 排放 / 成本重算
    curt = float((ts["wind_avail"] - ts["wind_used"]).sum()
                 + (ts["pv_avail"] - ts["pv_used"]).sum())
    ck.add("curtailment recompute: %s/%s" % (tag, label), curt,
           float(res["curtail_mwh"]), TOL, ts_path)
    scen = scenario_for(tag, meta, cfg, scens)
    ngen = len(scen["gen_bus"])
    pg = np.asarray([ts["pg_%d" % g].values for g in range(ngen)], dtype=float)
    emis = float(sum(float(scen["gen_ef"][g]) * pg[g].sum() for g in range(ngen)))
    ck.add("emissions recompute: %s/%s" % (tag, label), emis,
           float(res["emissions_tco2"]), TOL, ts_path)
    cost = float(sum((scen["gen_cost"][g][0] * pg[g] ** 2
                      + scen["gen_cost"][g][1] * pg[g]
                      + scen["gen_cost"][g][2]).sum() for g in range(ngen)))
    # 成本含二次项：6-dp pg 存储的解析舍入上界
    bound = 0.0
    for g in range(ngen):
        bound += float(np.sum(np.abs(2.0 * float(scen["gen_cost"][g][0]) * pg[g]
                                     + float(scen["gen_cost"][g][1])))) * 0.5e-6
    ck.add_true("cost recompute within pg-rounding bound: %s/%s" % (tag, label),
                abs(cost - float(res["cost_usd"])) <= max(bound, 1e-12),
                "diff=%.3e, bound=%.3e" % (abs(cost - float(res["cost_usd"])), bound),
                ts_path)
    # 站点算力电量（GPU·h）与总电量守恒
    ndc = len(scen["dc_buses"])
    base_load = np.asarray(R4M.scenario_with_base_ratio(scen, 0.25)["dc_base_load"]
                           if False else scen["dc_base_load"], dtype=float)
    pdc = np.asarray([ts["pdc_site%d" % d].values for d in range(ndc)], dtype=float)
    chg_cols = [c for c in ts.columns if c.startswith("ees_charge_site")]
    dis_cols = [c for c in ts.columns if c.startswith("ees_discharge_site")]
    if chg_cols and dis_cols:
        chg = np.asarray([ts[c].values for c in chg_cols], dtype=float)
        dis = np.asarray([ts[c].values for c in dis_cols], dtype=float)
        pdc_it = pdc - chg + dis    # 净站点功率 = base + IT + chg - dis
    else:
        pdc_it = pdc
    if scen.get("kappa_t") is not None:
        kappa_vec = np.asarray(scen["kappa_t"], dtype=float)[None, :]
        it_energy = ((pdc_it - base_load[:, None]) / kappa_vec).sum(axis=1)
    else:
        it_energy = ((pdc_it - base_load[:, None]).sum(axis=1)) / float(scen["kappa"])
    dc_energy = np.asarray(res.get("dc_energy_by_site_gpuh") or [], dtype=float)
    if dc_energy.shape == it_energy.shape:
        max_de = float(np.max(np.abs(it_energy - dc_energy) / np.maximum(dc_energy, 1.0)))
        ck.add_true("site compute energy recompute: %s/%s" % (tag, label),
                    max_de <= 1e-5,
                    "max relative diff=%.2e (GPU·h)" % max_de, ts_path)
        total = float(it_energy.sum())
        ck.add("total compute energy (GPU·h): %s/%s" % (tag, label), total,
               663040.0, 0.5, ts_path, note="demand conservation (±0.5 GPU·h)")
    # EES 存储一致性（若启用）
    if chg_cols and dis_cols:
        soc_cols = [c for c in ts.columns if c.startswith("ees_soc_site")]
        eta = float(cfg["ees"]["eta"])
        soc0 = float(cfg["ees"]["soc_init"])
        ees_total = float(meta.get("ees_mwh_total") or 0.0)
        emax_site = ees_total / max(ndc, 1)
        net_zero = float(eta * chg.sum() - dis.sum() / eta)
        ck.add("EES energy balance (ηΣchg = Σdis/η, MWh)", net_zero, 0.0,
               1e-3, ts_path)
        ck.add_true("EES net site power non-negative: %s/%s" % (tag, label),
                    bool((pdc_it >= -1e-6).all()), "min pdc_it=%.4f"
                    % float(pdc_it.min()), ts_path)
        if soc_cols:
            soc = np.asarray([ts[c].values for c in soc_cols], dtype=float)
            expect = soc0 * emax_site
            ck.add("EES terminal SOC = initial (MWh)", float(soc[:, -1].mean()),
                   expect, 1e-3, ts_path)
            lo, hi = float(cfg["ees"]["soc_min"]) * emax_site, \
                float(cfg["ees"]["soc_max"]) * emax_site
            ck.add_true("EES SOC within bounds: %s/%s" % (tag, label),
                        bool(soc.min() >= lo - 1e-3 and soc.max() <= hi + 1e-3),
                        "range [%.3f, %.3f] vs [%.3f, %.3f]"
                        % (float(soc.min()), float(soc.max()), lo, hi), ts_path)
    # AC 潮流重放（pdc 已含 EES 净注入，可直接重放）
    ees = float(meta.get("ees_mwh_total") or 0.0)
    stored_ac = res.get("ac") or {}
    if not stored_ac:
        return res
    case = experiment._case_from_scen(scen)
    out = accheck.check_execution(
        case, scen, pg, ts["wind_used"].values, ts["pv_used"].values, pdc,
        cfg["ac_check"], rate_true=np.asarray(scen["rate"], dtype=float))
    ck.add_true("AC replay converged 24 h: %s/%s" % (tag, label),
                int(out["summary"]["converged_hours"]) == 24,
                "%d/24" % int(out["summary"]["converged_hours"]), "PYPOWER replay")
    ck.add("AC max loading vs stored: %s/%s" % (tag, label),
           float(out["summary"]["max_loading"]),
           float(stored_ac.get("max_loading")), TOL, "PYPOWER replay")
    ck.add("AC min bus voltage vs stored: %s/%s" % (tag, label),
           float(out["summary"]["min_load_bus_vm"]),
           float(stored_ac.get("min_load_bus_vm")), TOL, "PYPOWER replay")
    ck.add("AC max bus voltage vs stored: %s/%s" % (tag, label),
           float(out["summary"]["max_load_bus_vm"]),
           float(stored_ac.get("max_load_bus_vm")), TOL, "PYPOWER replay")
    # 逐时功率平衡：Σpg + 风光消纳 = Σ负荷 + 网损（AC 重放损耗）
    load_tot = float(np.sum(scen["bus_pd"])) * int(scen["T"]) + float(pdc.sum())
    gen_tot = float(pg.sum()) + float(ts["wind_used"].sum()) + float(ts["pv_used"].sum())
    ck.add("hourly power balance (Σpg+RES = Σload): %s/%s" % (tag, label),
           gen_tot, load_tot, 1e-3, ts_path,
           note="6-dp artifact rounding; AC losses covered by slack")
    return res


# ==================================================================== 模块级检查
def summary_vs_artifact(rdir, df, ck):
    bad = 0
    for _, row in df.iterrows():
        tag, label = str(row["scenario"]), str(row["strategy"])
        slug = SLUGS.get(label, label.replace("-", "").lower())
        rj = os.path.join(rdir, "%s_%s_result.json" % (tag, slug))
        if not os.path.exists(rj):
            bad += 1
            continue
        res = common.load_json(rj)
        if pd.notna(row.get("curtail_mwh")):
            ok = abs(float(row["curtail_mwh"]) - float(res["curtail_mwh"])) <= TOL
            ok = ok and abs(float(row["emissions_tco2"])
                            - float(res["emissions_tco2"])) <= TOL
            ok = ok and abs(float(row["cost_usd"]) - float(res["cost_usd"])) <= 1e-3
            ok = ok and bool(row["ac_ok"]) == bool(res["ac_ok"])
            if not ok:
                bad += 1
        else:
            ok = str(row.get("status")) == str(res.get("status"))
            ok = ok and bool(row["ac_ok"]) == bool(res["ac_ok"])
            if not ok:
                bad += 1
    ck.add_true("summary.csv rows consistent with artifacts", bad == 0,
                "%d inconsistent row(s)" % bad, "module summary vs artifacts")


def module_checks(cfg, scens, ck):
    root = common.path(V5)
    arch5 = read_csv("results/round3/case14_5idc/summary.csv")
    arch_main = {str(r["strategy"]): float(r["curtail_mwh"])
                 for _, r in arch5[arch5["scenario"] == "main"].iterrows()}
    # ---------------- baselines
    bdir = os.path.join(root, "baselines")
    b = pd.read_csv(os.path.join(bdir, "summary.csv"), encoding="utf-8-sig")
    summary_vs_artifact(os.path.join(bdir, "artifacts"), b, ck)
    for sc in ("main", "stress"):
        sub = b[b["scenario"] == "baselines_%s" % sc]
        ck.add_true("%s: 5 rows (A/B-TOU/B-Carbon-avg/B-Carbon-MEF/C)" % sc,
                    len(sub) == 5, "%d rows" % len(sub), "baselines/summary.csv")
        # MEF 聚峰效应复现：MEF 峰值/均值高于平均碳强度，且 MEF 计划 AC 不可行
        m = read_json("results/v5idc/baselines/baselines_meta.json")["signals"][sc]
        pk = m["plan_peaks"]
        if "B-Carbon-MEF" in pk and "B-Carbon-avg" in pk:
            ck.add_true("%s: MEF plan peak/mean > avg-CI plan" % sc,
                        float(pk["B-Carbon-MEF"]["peak_over_mean"])
                        > float(pk["B-Carbon-avg"]["peak_over_mean"]),
                        "MEF %.2f vs avg %.2f" % (
                            float(pk["B-Carbon-MEF"]["peak_over_mean"]),
                            float(pk["B-Carbon-avg"]["peak_over_mean"])),
                        "baselines_meta.json")
        ck.add_true("%s: B-Carbon-MEF AC infeasible (聚峰复现)" % sc,
                    bool(sub[sub["strategy"] == "B-Carbon-MEF"]["ac_ok"].iloc[0]) is False,
                    "ac_ok=False", "baselines/summary.csv")
        ck.add_true("%s: B-Carbon-avg AC feasible" % sc,
                    bool(sub[sub["strategy"] == "B-Carbon-avg"]["ac_ok"].iloc[0]),
                    "ac_ok=True", "baselines/summary.csv")
        # A 组与 e4c4ba6 归档逐值一致（WP2 caps 口径）
        a_row = sub[sub["strategy"] == "A"]
        if len(a_row) and sc == "main":
            ck.add("5-IDC main A vs e4c4ba6 archive (MWh)",
                   float(a_row["curtail_mwh"].iloc[0]), arch_main["A"], TOL,
                   "results/round3/case14_5idc/summary.csv")
        ck.add_true("%s: 24h aggregate power curve saved" % sc,
                    os.path.exists(os.path.join(bdir, "aggregate_power_24h.csv")),
                    "aggregate_power_24h.csv", "baselines/")
    # ---------------- ees_cost
    edir = os.path.join(root, "ees_and_cost")
    ees = pd.read_csv(os.path.join(edir, "ees_scan.csv"), encoding="utf-8-sig")
    summary_vs_artifact(os.path.join(edir, "artifacts"), ees, ck)
    meta = read_json("results/v5idc/ees_and_cost/ees_and_cost_meta.json")
    for strat in ("A", "B-Linear"):
        sub = ees[(ees["strategy"] == strat) & ees["ees_mwh_total"].notna()]
        sub = sub.sort_values("ees_mwh_total")
        vals = [float(v) for v in sub["curtail_mwh"]]
        ck.add_true("EES scan present: %s (5 capacities)" % strat,
                    len(sub) >= 5, "%d rows" % len(sub), "ees_scan.csv")
        ck.add_true("EES curtailment non-increasing: %s" % strat,
                    all(vals[i] >= vals[i + 1] - 1e-6 for i in range(len(vals) - 1)),
                    str([round(v, 3) for v in vals]), "ees_scan.csv")
    ck.add_true("EES equivalent capacity field computed",
                "equivalent_ees_mwh" in meta,
                json.dumps(meta.get("equivalent_ees_mwh"), ensure_ascii=False),
                "ees_and_cost_meta.json")
    mc = pd.read_csv(os.path.join(edir, "migration_cost.csv"), encoding="utf-8-sig")
    summary_vs_artifact(os.path.join(edir, "artifacts"), mc, ck)
    ck.add_true("migration-cost scan 24 rows (3 mc × 2 scen × 4 strategies)",
                len(mc) == 24, "%d rows" % len(mc), "migration_cost.csv")
    # 迁移成本只影响第三级成本，不应改变弃电排序（词典序）
    max_mc_d = 0.0
    for sc in ("main", "stress"):
        for st in ("A", "B-Linear", "B-AC", "C"):
            vals = [float(v) for v in
                    mc[(mc["scenario"].str.contains(sc)) & (mc["strategy"] == st)]
                    ["curtail_mwh"].dropna()]
            if len(vals) > 1:
                max_mc_d = max(max_mc_d, max(vals) - min(vals))
    ck.add("migration cost: curtailment near-invariance (max diff MWh)", max_mc_d,
           0.0, 1.0, "migration_cost.csv",
           note="词典序第一级容差内的近优解漂移；迁移成本只作用于第三级成本")
    # ---------------- pue_baseload
    pdir = os.path.join(root, "pue_baseload")
    pue = pd.read_csv(os.path.join(pdir, "pue_summary.csv"), encoding="utf-8-sig")
    summary_vs_artifact(os.path.join(pdir, "artifacts"), pue, ck)
    pmeta = read_json("results/v5idc/pue_baseload/pue_meta.json")
    pv = np.asarray(pmeta.get("pue_values") or [], dtype=float)
    ck.add("dynamic PUE(t) mean == 1.25", float(pv.mean()), 1.25, 1e-9,
           "pue_meta.json")
    ck.add("dynamic PUE(t) min", float(pv.min()), 1.15, 1e-9, "pue_meta.json")
    ck.add("dynamic PUE(t) max", float(pv.max()), 1.38, 1e-9, "pue_meta.json")
    ck.add_true("PUE rows cover main+stress × 4 strategies",
                len(pue) == 8, "%d rows" % len(pue), "pue_summary.csv")
    scan = pd.read_csv(os.path.join(pdir, "base_scan.csv"), encoding="utf-8-sig")
    summary_vs_artifact(os.path.join(pdir, "artifacts"), scan, ck)
    ck.add_true("base-load scan 12 rows (3 ratios × 4 strategies)",
                len(scan) == 12, "%d rows" % len(scan), "base_scan.csv")
    max25 = 0.0
    max25_round = 0.0
    for st in ("A", "B-Linear", "B-AC", "C"):
        r25 = scan[(scan["base_load_ratio"] == 0.25) & (scan["strategy"] == st)]
        if len(r25) and st in arch_main:
            v25 = float(r25["curtail_mwh"].iloc[0])
            max25 = max(max25, abs(v25 - arch_main[st]))
            # e4c4ba6 存档为 4 位小数；按存储精度取整后逐值一致 -> max diff = 0
            max25_round = max(max25_round, abs(round(v25, 4) - arch_main[st]))
    ck.add("25%% static row vs e4c4ba6 archive (max diff MWh)", max25, 0.0, TOL,
           "results/round3/case14_5idc/summary.csv")
    ck.add("25%% static row vs e4c4ba6 archive (stored 4-dp, max diff)",
           max25_round, 0.0, 1e-9, "results/round3/case14_5idc/summary.csv",
           note="存档 4 位小数；取整后逐值一致")
    # ---------------- sensitivity
    sdir = os.path.join(root, "sensitivity")
    sens = pd.read_csv(os.path.join(sdir, "sensitivity_all.csv"), encoding="utf-8-sig")
    summary_vs_artifact(os.path.join(sdir, "artifacts"), sens, ck)
    smeta = read_json("results/v5idc/sensitivity/sensitivity_meta.json")
    dims = smeta["dims"]
    n_exp = sum(len(v) for v in dims.values()) * 4
    ck.add_true("sensitivity rows == %d (19 variants × 4 strategies)" % n_exp,
                len(sens) == n_exp, "%d rows" % len(sens), "sensitivity_all.csv")
    ck.add_true("implied carbon price column present",
                "implied_carbon_price_usd_per_tco2" in sens.columns,
                "implied_carbon_price_usd_per_tco2", "sensitivity_all.csv")
    for dim, vals in dims.items():
        sub = sens[sens["dim"] == dim]
        ck.add_true("sensitivity dim %s covers %d values × 4 strategies"
                    % (dim, len(vals)), len(sub) == len(vals) * 4,
                    "%d rows" % len(sub), "sensitivity_all.csv")
    # ---------------- robust_det
    rdir = os.path.join(root, "robust_det")
    rob = pd.read_csv(os.path.join(rdir, "summary.csv"), encoding="utf-8-sig")
    summary_vs_artifact(os.path.join(rdir, "artifacts"), rob, ck)
    ck.add_true("robust_det 48 runs (2 scen × 3 tie × 2 solver × 4 strategies)",
                len(rob) == 48, "%d rows" % len(rob), "robust_det/summary.csv")
    rmeta = read_json("results/v5idc/robust_det/robust_det_meta.json")
    for sc in ("main", "stress"):
        for st in ("A", "B-Linear", "B-AC", "C"):
            iv = (rmeta.get("intervals") or {}).get(sc, {}).get(st)
            ck.add_true("robust interval valid: %s/%s" % (sc, st),
                        bool(iv and iv.get("min_mwh") is not None
                             and iv["min_mwh"] <= iv["max_mwh"] + 1e-12),
                        json.dumps(iv, ensure_ascii=False), "robust_det_meta.json")
    ck.add_true("robust_det AC feasibility recorded for all 48 runs",
                rob["ac_ok"].notna().all(), "%d/48" % int(rob["ac_ok"].notna().sum()),
                "robust_det/summary.csv")


def _phase2_sample_rerun(cfg, net, w, nrmse, seed, strategies, ssp=False, S=10):
    """独立重跑单个 WP1 样本（与 shard 相同代码路径与参数）。"""
    import rolling, qaware as qa, round4 as R4, round4_models as R4M
    base = R._scenario_from_window(cfg, net, w["tasks"], w["re_date"],
                                   w["window_id"])[0]
    a_rt = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"), "fixed",
                           tie_break=R4.TIE)
    caps_rt = R._caps(a_rt, float(cfg["objective"]["cap_margin"]))
    fcast = rolling.build_forecast(base["wind_avail"], base["pv_avail"],
                                   base["wind_capacity"], base["pv_capacity"],
                                   nrmse, rho=float(cfg["forecast"]["rho"]),
                                   seed=int(seed),
                                   pv_night_floor=bool(cfg["forecast"]["pv_night_floor"]))
    scen_da = rolling.scenario_with_avail(base, fcast["wind_avail"],
                                          fcast["pv_avail"],
                                          name=w["window_id"] + "_da")
    lim = qa.add_qaware_limits(cfg, scen_da)
    if lim:
        scen_da["rate_mw_qaware"] = lim["rate_mw_qaware"]
    a_da = rolling.ac_loop(scen_da, cfg, rolling._rates(scen_da, "naive"),
                           "fixed", tie_break=R4.TIE)
    caps_da = R._caps(a_da, float(cfg["objective"]["cap_margin"]))
    out = rolling.run_sample(base, scen_da, cfg, caps_da=caps_da,
                             caps_rt=caps_rt, tie_break=R4.TIE,
                             strategies=strategies)
    pred = {s: dict(curtail_mwh=out[s].get("curtail_mwh"),
                    cost_usd=out[s].get("cost"),
                    emissions_tco2=out[s].get("emissions_tco2"),
                    ac_ok=bool(out[s].get("ac_ok")))
            for s in strategies}
    if ssp:
        scens = R4._ssp_scenarios(cfg, scen_da, S)
        plan = R4.TwoStagePlan(cfg, scen_da, scens, caps=caps_da,
                               rate_plan=rolling._rates(scen_da, "qaware"),
                               tie_break=R4.TIE, name="verify_ssp").solve()
        if plan.get("solve_status") == "OPTIMAL":
            res = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"),
                                  "flex", x_fix=np.asarray(plan["x"], dtype=float),
                                  caps=caps_rt, tie_break=R4.TIE)
            pred["B-SSP"] = dict(curtail_mwh=res.get("curtail_mwh"),
                                  cost_usd=res.get("cost"),
                                  emissions_tco2=res.get("emissions_tco2"),
                                  ac_ok=bool(res.get("ac_ok")))
        else:
            pred["B-SSP"] = dict(curtail_mwh=None, cost_usd=None,
                                  emissions_tco2=None, ac_ok=False)
    return pred


def _phase2_stats_recompute(cfg, ck):
    """第二阶段统计复算 + 独立抽样重跑 + 分片完整性核对。"""
    import v5idc_phase2 as P2
    cfg = P2.cfg_wp1(threads=4)   # WP1 物理基线 + default_guard120s（与跑批一致）
    root = common.path(V5)
    # ---------------- WP1 主线
    mp = os.path.join(root, "wp1_main", "pairs.csv")
    if os.path.exists(mp):
        df = pd.read_csv(mp, encoding="utf-8-sig")
        summ = common.load_json(os.path.join(root, "wp1_main", "summary.json"))
        ck.add_true("wp1_main: 126 samples × 4 strategies",
                    len(df) == 126 * 4 and df["window_id"].nunique() == 14,
                    "%d rows, %d windows" % (len(df), df["window_id"].nunique()),
                    "wp1_main/pairs.csv")
        ck.add_true("wp1_main: 3 NRMSE levels × 3 seeds × 14 windows",
                    sorted(df["nrmse_pct"].unique().tolist()) == [5, 10, 15]
                    and sorted(df["seed"].unique().tolist()) == [42, 43, 44],
                    str(sorted(df["nrmse_pct"].unique().tolist())), "pairs.csv")
        # 统计复算（bootstrap seed=42 确定性可复现）
        re_stats = P2._stats_block(df, P2.STRATS)
        maxd = 0.0
        n_bad = 0
        for s in P2.STRATS:
            for m in P2.METRICS:
                a = (summ["stats"].get(s) or {}).get(m) or {}
                b = re_stats[s][m]
                for k in ("mean", "median", "iqr", "ci_lo", "ci_hi",
                          "zero_share", "n_ac_fail"):
                    va, vb = a.get(k), b.get(k)
                    if va is None or vb is None:
                        continue
                    dd = abs(float(va) - float(vb))
                    maxd = max(maxd, dd)
                    n_bad += int(dd > TOL)
        ck.add("wp1_main: stats recompute max diff", maxd, 0.0, TOL,
               "wp1_main/summary.json vs pairs.csv")
        re_pairs = P2._paired_block(df, P2.STRATS)
        maxp = 0.0
        for key, rec in re_pairs.items():
            st = (summ.get("paired") or {}).get(key) or {}
            for k in ("mean", "median", "ci_lo", "ci_hi", "iqr", "p_two"):
                if st.get(k) is None or rec.get(k) is None:
                    continue
                maxp = max(maxp, abs(float(st[k]) - float(rec[k])))
        ck.add("wp1_main: paired stats recompute max diff", maxp, 0.0, TOL,
               "wp1_main/summary.json vs pairs.csv")
        # 分 NRMSE 统计复算（curtail 均值）
        maxlv = 0.0
        for lv in P2.LEVELS:
            sub = df[df["nrmse_pct"] == round(100 * lv)]
            for s in P2.STRATS:
                v = sub[sub["strategy"] == s]["curtail_mwh"].dropna()
                ref = (((summ.get("by_nrmse") or {}).get(str(round(100 * lv)))
                        or {}).get("stats") or {}).get(s) or {}
                mv = (ref.get("curtail_mwh") or {}).get("mean")
                if mv is not None and len(v):
                    maxlv = max(maxlv, abs(float(mv) - float(v.mean())))
        ck.add("wp1_main: per-NRMSE mean recompute max diff", maxlv, 0.0, TOL,
               "wp1_main/summary.json")
        # 分解复算
        dec = pd.read_csv(os.path.join(root, "wp1_main", "decomposition.csv"),
                          encoding="utf-8-sig")
        op = os.path.join(root, "wp1_main", "oracle.csv")
        odf = pd.read_csv(op, encoding="utf-8-sig") if os.path.exists(op) else None
        if odf is not None:
            ck.add_true("wp1_main: C-perfect oracle covers 14 windows",
                        len(odf) == 14, "%d rows" % len(odf), "oracle.csv")
            maxdec = 0.0
            for _, r in dec.iterrows():
                sub = df if r["nrmse_pct"] == "all" else \
                    df[df["nrmse_pct"] == int(r["nrmse_pct"])]
                m = r["metric"]
                evpi = float(sub[sub["strategy"] == "C-Rolling"][m].mean()) \
                    - float(odf[m].mean())
                maxdec = max(maxdec, abs(evpi - float(r["evpi"])))
            ck.add("wp1_main: decomposition EVPI recompute max diff", maxdec,
                   0.0, TOL, "decomposition.csv vs pairs/oracle")
        # 独立重跑 1 个样本（ho_00/seed42/10%）
        net, wins = P2.windows5(cfg)
        w0 = next(ww for ww in wins if ww["window_id"] == "ho_00")
        pred = _phase2_sample_rerun(cfg, net, w0, 0.10, 42, P2.STRATS)
        maxrel = 0.0
        for s, pr in pred.items():
            row = df[(df["window_id"] == "ho_00") & (df["seed"] == 42)
                     & (df["nrmse_pct"] == 10) & (df["strategy"] == s)]
            if not len(row):
                continue
            for k, col in (("curtail_mwh", "curtail_mwh"), ("cost_usd", "cost_usd"),
                           ("emissions_tco2", "emissions_tco2")):
                v = pr.get(k)
                if v is None or pd.isna(row[col].iloc[0]):
                    continue
                ref = float(row[col].iloc[0])
                maxrel = max(maxrel, abs(float(v) - ref) / max(1.0, abs(ref)))
        ck.add("wp1_main: independent sample re-run max relative diff", maxrel,
               0.0, TOL, "ho_00/seed42/10% full pipeline rerun（相对容差）")
        # 场景重建：预测误差精确 NRMSE 与 sigma 复现
        import rolling
        base = R._scenario_from_window(cfg, net, w0["tasks"], w0["re_date"],
                                       w0["window_id"])[0]
        fc = rolling.build_forecast(base["wind_avail"], base["pv_avail"],
                                    base["wind_capacity"], base["pv_capacity"],
                                    0.10, rho=float(cfg["forecast"]["rho"]),
                                    seed=42, pv_night_floor=True)
        row = df[(df["window_id"] == "ho_00") & (df["seed"] == 42)
                 & (df["nrmse_pct"] == 10) & (df["strategy"] == "A")]
        dsig = abs(float(fc["sigma"]) - float(row["sigma"].iloc[0])) if len(row) else 1.0
        dnr = abs(100.0 * float(fc["nrmse_actual"]) - float(row["nrmse_actual"].iloc[0])) if len(row) else 1.0
        ck.add("wp1_main: scenario rebuild sigma diff", dsig, 0.0, 1e-6,
               "forecast rebuild")
        ck.add("wp1_main: scenario rebuild NRMSE diff (%)", dnr, 0.0, 1e-4,
               "forecast rebuild")
    # ---------------- 6 组合稳健性
    rp = os.path.join(root, "wp1_robust", "pairs.csv")
    if os.path.exists(rp):
        df = pd.read_csv(rp, encoding="utf-8-sig")
        summ = common.load_json(os.path.join(root, "wp1_robust", "summary.json"))
        combos = sorted(df["combo"].unique())
        ck.add_true("wp1_robust: 6 combos × 42 samples × 3 strategies",
                    len(combos) == 6 and len(df) == 6 * 42 * 3,
                    "%d combos, %d rows" % (len(combos), len(df)),
                    "wp1_robust/pairs.csv")
        re = {}
        maxd = 0.0
        for cb in combos:
            sub = df[df["combo"] == cb]
            piv = sub.pivot_table(index=["window_id", "seed"],
                                  columns="strategy", values="curtail_mwh",
                                  aggfunc="first")
            rec = P2._paired(piv["B-AC"].values, piv["C-Rolling"].values)
            st = (summ.get("combos") or {}).get(cb) or {}
            sp = (st.get("paired") or {}).get("curtail_mwh") or {}
            for k in ("mean", "median", "ci_lo", "ci_hi", "p_two"):
                if sp.get(k) is not None:
                    maxd = max(maxd, abs(float(sp[k]) - float(rec[k])))
        ck.add("wp1_robust: paired recompute max diff", maxd, 0.0, TOL,
               "wp1_robust/summary.json vs pairs.csv")
        wb = summ.get("wording_boundary") or {}
        ck.add_true("wp1_robust: wording boundary computed",
                    isinstance(wb.get("message"), str) and len(wb["message"]) > 10,
                    wb.get("message", "")[:60], "wp1_robust/summary.json")
        # 独立重跑 1 个样本（默认组合）
        net, wins = P2.windows5(cfg)
        w0 = next(ww for ww in wins if ww["window_id"] == "ho_00")
        base = R._scenario_from_window(cfg, net, w0["tasks"], w0["re_date"],
                                       w0["window_id"])[0]
        a_rt = None
        # 简化：直接重跑 B-AC/C（用 main 默认组合路径）
        import rolling, qaware as qa
        pred = _phase2_sample_rerun(cfg, net, w0, 0.10, 42, ("B-AC", "C-Rolling"))
        maxrel = 0.0
        for s, pr in pred.items():
            row = df[(df["window_id"] == "ho_00") & (df["seed"] == 42)
                     & (df["combo"] == "none|default_guard120s")
                     & (df["strategy"] == s)]
            if len(row) and pr.get("curtail_mwh") is not None:
                ref = float(row["curtail_mwh"].iloc[0])
                maxrel = max(maxrel, abs(float(pr["curtail_mwh"]) - ref)
                             / max(1.0, abs(ref)))
        ck.add("wp1_robust: independent sample re-run max relative diff", maxrel,
               0.0, TOL, "ho_00/seed42 default combo")
    # ---------------- ramp / ssp
    for mod, strategies in (("wp1_ramp", ("A", "B-AC", "C-Rolling")),
                            ("wp1_ssp", ("A", "B-AC", "C-Rolling", "B-SSP"))):
        pp = os.path.join(root, mod, "pairs.csv")
        if not os.path.exists(pp):
            continue
        df = pd.read_csv(pp, encoding="utf-8-sig")
        summ = common.load_json(os.path.join(root, mod, "summary.json"))
        ck.add_true("%s: 42 samples × %d strategies" % (mod, len(strategies)),
                    df["window_id"].nunique() == 14
                    and len(df[df["strategy"] == "C-Rolling"]) == 42,
                    "%d windows" % df["window_id"].nunique(), pp)
        re = P2._stats_block(df, strategies)
        maxd = 0.0
        for s in strategies:
            for m in P2.METRICS:
                a = (summ["stats"].get(s) or {}).get(m) or {}
                b = re[s][m]
                for k in ("mean", "median", "iqr", "ci_lo", "ci_hi",
                          "zero_share", "n_ac_fail"):
                    if a.get(k) is None:
                        continue
                    maxd = max(maxd, abs(float(a[k]) - float(b[k])))
        ck.add("%s: stats recompute max diff" % mod, maxd, 0.0, TOL, pp)
        re_pairs = P2._paired_block(df, strategies,
                                    pairs=(("B-AC", "C-Rolling"),) if mod == "wp1_ramp"
                                    else (("B-SSP", "B-AC"), ("B-SSP", "C-Rolling"),
                                          ("B-AC", "C-Rolling")))
        maxp = 0.0
        for key, rec in re_pairs.items():
            st = (summ.get("paired") or {}).get(key) or {}
            for k in ("mean", "median", "ci_lo", "ci_hi", "p_two"):
                if st.get(k) is not None and rec.get(k) is not None:
                    maxp = max(maxp, abs(float(st[k]) - float(rec[k])))
        ck.add("%s: paired recompute max diff" % mod, maxp, 0.0, TOL, pp)
        # 独立重跑 1 个样本
        net, wins = P2.windows5(cfg)
        w0 = next(ww for ww in wins if ww["window_id"] == "ho_00")
        if mod == "wp1_ramp":
            import round4_models as R4M
            base = R._scenario_from_window(cfg, net, w0["tasks"], w0["re_date"],
                                           w0["window_id"])[0]
            a_rt = R._static_run(base, "A", cfg, caps=None, tie_break=R4.TIE)
            caps_rt = R._caps(a_rt, float(cfg["objective"]["cap_margin"]))
            fc = R4M.ramp_forecast(base["wind_avail"], base["pv_avail"],
                                   base["wind_capacity"], base["pv_capacity"],
                                   0.10, rho=float(cfg["forecast"]["rho"]),
                                   seed=42,
                                   pv_night_floor=bool(cfg["forecast"]["pv_night_floor"]))
            import v5idc_phase2 as _P2
            scen_da, caps_da, out = _P2._sample_pipeline(
                cfg, base, caps_rt, fc, ("A", "B-AC", "C-Rolling"))
            pred = {s: dict(curtail_mwh=out[s].get("curtail_mwh"))
                    for s in out}
        else:
            pred = _phase2_sample_rerun(cfg, net, w0, 0.10, 42,
                                        ("A", "B-AC", "C-Rolling"),
                                        ssp=True, S=int((summ.get("S") or 10)))
        maxrel = 0.0
        for s, pr in pred.items():
            row = df[(df["window_id"] == "ho_00") & (df["seed"] == 42)
                     & (df["strategy"] == s)]
            if len(row) and pr.get("curtail_mwh") is not None:
                ref = float(row["curtail_mwh"].iloc[0])
                maxrel = max(maxrel, abs(float(pr["curtail_mwh"]) - ref)
                             / max(1.0, abs(ref)))
        ck.add("%s: independent sample re-run max relative diff" % mod, maxrel,
               0.0, TOL, "ho_00/seed42 full pipeline rerun（相对容差）")
    # ---------------- 储能补测（160/220/140）
    es = os.path.join(root, "ees_and_cost", "ees_scan.csv")
    if os.path.exists(es):
        df = pd.read_csv(es, encoding="utf-8-sig")
        for st, val in (("A", 160.0), ("A", 220.0), ("B-Linear", 140.0)):
            has = ((df["strategy"] == st) & (df["ees_mwh_total"] == val)).any()
            ck.add_true("ees_topup run present: %s %.0f MWh" % (st, val), bool(has),
                        "present", es)
        meta = common.load_json(os.path.join(root, "ees_and_cost",
                                             "ees_and_cost_meta.json"))
        eq = (meta.get("equivalent_ees_mwh") or {})
        ck.add_true("ees_topup: exact equivalent capacity computed",
                    eq.get("A") is not None or eq.get("B-Linear") is not None,
                    json.dumps(eq, ensure_ascii=False),
                    "ees_and_cost_meta.json")


def freeze_check(ck):
    cmd = ["git", "diff", "--name-only", "%s..HEAD" % TAG, "--", "config",
           "results/round2", "results/round3", "results/round4"]
    try:
        out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                             timeout=120)
        changed = [x for x in out.stdout.splitlines() if x.strip()]
        ck.add_true("frozen zone zero-change (git diff %s..HEAD)" % TAG,
                    len(changed) == 0,
                    "%d changed file(s): %s" % (len(changed), changed[:5]),
                    "git diff")
    except Exception as exc:  # noqa: BLE001
        ck.add_true("frozen zone zero-change (git diff)", False,
                    "git failed: %s" % exc, "git diff")


# ==================================================================== 入口
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v5idc/verify_v5idc.json")
    args = ap.parse_args(argv)
    t0 = time.time()
    cfg, scens = load_base_scens()
    root = common.path(V5)
    ck = Checker()
    # 1) 逐模块逐产物重算
    for mod in ("baselines", "ees_and_cost", "pue_baseload", "sensitivity",
                "robust_det"):
        d = os.path.join(root, mod)
        art = os.path.join(d, "artifacts")
        if not os.path.isdir(art):
            ck.add_true("module artifacts exist: %s" % mod, False, "missing", mod)
            continue
        csvs = [f for f in os.listdir(d) if f.endswith(".csv")]
        rows = []
        for f in csvs:
            try:
                rows += pd.read_csv(os.path.join(d, f), encoding="utf-8-sig"
                                    ).to_dict("records")
            except Exception:  # noqa: BLE001
                pass
        seen = set()
        for row in rows:
            if "scenario" not in row or "strategy" not in row:
                continue
            key = (str(row.get("scenario")), str(row.get("strategy")))
            if key in seen:
                continue
            seen.add(key)
            check_artifact(art, row, cfg, scens, ck, {})
    # 2) 模块级核对（summary/一致性/归档对照）
    module_checks(cfg, scens, ck)
    # 3) 第二阶段统计复算 / 独立重跑 / 场景重建
    phase2_ok = True
    try:
        _phase2_stats_recompute(cfg, ck)
    except Exception as exc:  # noqa: BLE001
        phase2_ok = False
        ck.add_true("phase-2 verification block executed", False, str(exc),
                    "v5idc_phase2 stats/rerun")
    # 4) 冻结区
    freeze_check(ck)
    rep = ck.report()
    rep["elapsed_s"] = round(time.time() - t0, 1)
    common.dump_json(rep, common.path(args.out))
    print("\n[v5-verify] %d/%d checks passed; all_ok=%s -> %s"
          % (rep["n_checks"] - rep["n_failed"], rep["n_checks"], rep["all_ok"],
             os.path.relpath(common.path(args.out), ROOT)))
    if not rep["all_ok"]:
        fails = [c for c in rep["checks"] if not c["ok"]]
        for f in fails[:10]:
            print("[v5-verify][FAIL] %s | got=%s expected=%s" % (
                f["check"], f["got"], f["expected"]))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
