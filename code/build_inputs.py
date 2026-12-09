# -*- coding: utf-8 -*-
"""组装两个工况的完整求解输入（网架 + 风光 + 任务 + 站点容量 + 支路限额）。

输入: config/case14.yaml, data/processed/{re_profile.csv, tasks.csv}
输出: data/processed/scenario_main.json, data/processed/scenario_stress.json
      data/processed/input_fingerprint.json

口径:
  * 支路限额 rate = max(margin * S_base, floor_mva)，S_base 为公开基准负荷下
    交流潮流支路两端视在功率较大者（方案第 3 节）
  * 压力工况只缩放 scenario.stress.critical_branch 的限额
  * 站点算力容量与迁移能力由 A 组固定执行计划核定（注册假设，见 assumptions.md）
"""
import os

import numpy as np
import pandas as pd
import yaml

import common
import matpower_io
import network


def load_config(path=None):
    p = path or common.path("config", "case14.yaml")
    with open(p, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def build_network(cfg):
    case_path = common.path(cfg["network"]["case_m"])
    mpc, case = network.build_case(case_path)
    base = network.base_ac_flow(case)
    if not base["success"]:
        raise RuntimeError("基准交流潮流不收敛")
    rating_cfg = cfg["network"]["branch_rating"]
    rate = network.branch_ratings(base["S_base"], rating_cfg["margin"], rating_cfg["floor_mva"])
    ptdf, ref = network.ptdf_matrix(case)

    gen = mpc["gen"]
    gencost = mpc["gencost"]
    gen_bus = [int(b) - 1 for b in gen[:, 0]]
    gen_pmax = gen[:, 8].astype(float)
    gen_pmin = gen[:, 9].astype(float)
    # gencost 模型 2: c2 P^2 + c1 P + c0
    if int(gencost[0, 0]) != 2:
        raise RuntimeError("仅支持 MATPOWER 多项式成本模型 2")
    coeff = np.zeros((gen.shape[0], 3))
    n = int(gencost[0, 3])
    coeff[:, 2] = gencost[:, 4 + n - 1]
    coeff[:, 1] = gencost[:, 4 + n - 2]
    coeff[:, 0] = gencost[:, 4 + n - 3] if n >= 3 else 0.0

    fuel = cfg["grid_carbon"]["gen_fuel"]
    factors = cfg["grid_carbon"]["factors_tco2_per_mwh"]
    default_fuel = cfg["grid_carbon"].get("default_fuel")
    # 燃料按机组接入母线登记；未登记的机组用 default_fuel（118 节点用统一口径）
    gen_ef = []
    for b in gen[:, 0]:
        f = fuel.get(str(int(b)), default_fuel)
        if f is None:
            raise KeyError("机组母线 %d 未登记燃料，且未设置 default_fuel" % int(b))
        gen_ef.append(float(factors[f]))
    gen_ef = np.array(gen_ef)

    return dict(
        case_path=case_path, mpc=mpc, case=case, base_ac=base,
        bus_pd=mpc["bus"][:, 2].astype(float),
        gen_bus=gen_bus, gen_pmax=gen_pmax, gen_pmin=gen_pmin,
        gen_cost=coeff, gen_ef=gen_ef, ptdf=ptdf, ref_bus=int(ref),
        rate_base=rate, S_base=base["S_base"],
        branch_fbus=[int(x) for x in mpc["branch"][:, 0]],
        branch_tbus=[int(x) for x in mpc["branch"][:, 1]],
    )


def build_re(cfg):
    """风光可用出力；按任务窗口起点做当地时刻对齐。

    任务窗口起点为轨迹当地 12:00（tasks_meta.window_offset_h），而 RTS-GMLC
    序列以当地 0 时为 0 号时隙，因此模型时隙 t 对应风光小时 (t + offset) % 24。
    """
    re_cfg = cfg["renewables"]
    df = pd.read_csv(common.path(re_cfg["profile_csv"]))
    if len(df) != cfg["experiment"]["horizon_h"]:
        raise RuntimeError("风光序列长度与 horizon 不一致")
    offset = 0
    tmeta = common.path(cfg["tasks"]["meta"])
    if os.path.exists(tmeta):
        offset = int(common.load_json(tmeta).get("window", {}).get("window_offset_h", 0))
    order = [(t + offset) % 24 for t in range(len(df))]
    wind = re_cfg["wind_capacity_mw"] * df["wind_cf"].values[order]
    pv = re_cfg["pv_capacity_mw"] * df["pv_cf"].values[order]
    return wind, pv


def build_fixed_schedule(tasks, T, n_site=3):
    """A 组固定执行计划：原站点、固定窗口内均匀执行。"""
    x = np.zeros((len(tasks), n_site, T))
    for i, tk in enumerate(tasks):
        d0 = int(tk["origin_site"]) % n_site
        t0, t1 = int(tk["fixed_start_slot"]), int(tk["fixed_end_slot"])
        n = max(1, t1 - t0 + 1)
        x[i, d0, t0:t1 + 1] = tk["demand_gpuh"] / n
    return x


def site_capacities(cfg, x_fixed):
    marg = cfg["data_center"]["capacity_margin"]
    peak = x_fixed.sum(axis=0).max(axis=1)  # 每站点每小时 GPU·h 峰值
    return peak * marg, peak


def build_scenario(cfg, net, wind, pv, tasks, name, limit_scale_map, T):
    dc = cfg["data_center"]
    n_site = len(dc["sites"])
    x_fixed = build_fixed_schedule(tasks, T, n_site)
    cap, peak = site_capacities(cfg, x_fixed)
    mig_cap = cfg["data_center"]["migration_capacity_share"] * cap.sum()

    rate = net["rate_base"].copy()
    scaled = {}
    for key, scale in limit_scale_map.items():
        if key == "*":
            continue
        b = int(key) - 1
        rate[b] *= float(scale)
        scaled[key] = dict(branch=b + 1, scale=float(scale),
                           from_mva=round(float(net["rate_base"][b]), 4),
                           to_mva=round(float(rate[b]), 4))

    obj = dict(
        name=name,
        case_path=common.relpath(net["case_path"]),
        T=T,
        dt_h=cfg["experiment"]["dt_h"],
        base_mva=float(net["mpc"]["_scalars"]["baseMVA"]),
        bus_pd=net["bus_pd"].tolist(),
        gen_bus=net["gen_bus"],
        gen_pmax=net["gen_pmax"].tolist(),
        gen_pmin=net["gen_pmin"].tolist(),
        gen_cost=net["gen_cost"].tolist(),
        gen_ef=net["gen_ef"].tolist(),
        ptdf=net["ptdf"].tolist(),
        rate=rate.tolist(),
        rate_base=net["rate_base"].tolist(),
        branch_from=net["branch_fbus"], branch_to=net["branch_tbus"],
        wind_bus=int(cfg["renewables"]["wind_bus"]),
        pv_bus=int(cfg["renewables"]["pv_bus"]),
        wind_avail=wind.tolist(), pv_avail=pv.tolist(),
        wind_capacity=cfg["renewables"]["wind_capacity_mw"],
        pv_capacity=cfg["renewables"]["pv_capacity_mw"],
        dc_buses=[int(b) - 1 for b in dc["sites"]],
        kappa=cfg["data_center"]["kappa_mwh_per_gpuh"],
        dc_base_load=[float(v) for v in dc["base_load_mw"]],
        site_capacity_gpuh=cap.tolist(),
        site_peak_fixed_gpuh=peak.tolist(),
        migratable_share=cfg["data_center"]["migratable_share"],
        migration_capacity_gpuh=mig_cap,
        tasks=[dict(job=tk["job_name"], task=tk["task_name"], demand=float(tk["demand_gpuh"]),
                    release=int(tk["release_slot"]), deadline=int(tk["deadline_slot"]),
                    fixed_start=int(tk["fixed_start_slot"]), fixed_end=int(tk["fixed_end_slot"]),
                    origin=int(tk["origin_site"]), dur_slots=int(tk["dur_slots"]))
               for tk in tasks],
        limit_changes=scaled,
        slack_loss_reserve_mw=float(cfg["network"]["slack_loss_reserve_mw"]),
    )
    x_fixed_list = x_fixed.tolist()
    return obj, x_fixed_list


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/case14.yaml")
    ap.add_argument("--prefix", default="scenario",
                    help="输出文件名前缀，如 scenario118 -> scenario118_main.json")
    args = ap.parse_args(argv)

    cfg_path = args.config if os.path.isabs(args.config) else common.path(args.config)
    cfg = load_config(cfg_path)
    T = int(cfg["experiment"]["horizon_h"])
    net = build_network(cfg)
    wind, pv = build_re(cfg)
    tasks = pd.read_csv(common.path(cfg["tasks"]["csv"])).to_dict("records")

    print("[net] %s 基准潮流收敛=%s  S_base 最大=%.2f MVA  rate 中位=%.2f MVA"
          % (os.path.basename(cfg["network"]["case_m"]), net["base_ac"]["success"],
             net["S_base"].max(), float(np.median(net["rate_base"]))))
    print("[re ] 风电装机 %.1f MW 峰值可用 %.2f MW; 光伏装机 %.1f MW 峰值可用 %.2f MW"
          % (cfg["renewables"]["wind_capacity_mw"], wind.max(),
             cfg["renewables"]["pv_capacity_mw"], pv.max()))
    print("[task] %d 个任务, 需求 %.1f GPU·h" % (len(tasks), sum(t["demand_gpuh"] for t in tasks)))

    out = {}
    for name in ("main", "stress"):
        sc = cfg["scenario"].get(name, {})
        if name == "stress" and not sc.get("critical_branch"):
            print("[warn] 压力工况关键支路尚未校准（scenario.stress.critical_branch 为空），跳过")
            continue
        scale_map = {"*": 1.0} if name == "main" else {str(sc["critical_branch"]): float(sc["limit_scale"])}
        obj, x_fixed = build_scenario(cfg, net, wind, pv, tasks, name, scale_map, T)
        obj["x_fixed"] = x_fixed
        p = common.path("data", "processed", "%s_%s.json" % (args.prefix, name))
        common.dump_json(obj, p)
        # AC 感知规划限额（对照实验）：由 A 组候选计划的交流潮流估计无功，折算有功限额
        try:
            import qaware
            qa = qaware.add_qaware_limits(cfg, obj)
            if qa is not None:
                obj["rate_mw_qaware"] = qa["rate_mw_qaware"]
                obj["qaware_stats"] = qa["q_stats"]
                common.dump_json(obj, p)
                print("[%s] AC 感知限额: 无功均值 %.2f MVAr, 有功/视在限额比 %.3f"
                      % (name, qa["q_stats"]["mean_q_mva"], qa["q_stats"]["mean_ratio_mw_over_mva"]))
        except Exception as exc:  # noqa: BLE001
            print("[warn] %s AC 感知限额计算失败: %s" % (name, exc))
        out[name] = dict(path=common.relpath(p), limit_changes=obj["limit_changes"],
                         site_capacity_gpuh=obj["site_capacity_gpuh"],
                         migration_capacity_gpuh=obj["migration_capacity_gpuh"])
        print("[%s] -> %s  容量=%s 迁移上限=%.1f" % (name, common.relpath(p),
              np.round(obj["site_capacity_gpuh"], 1).tolist(), obj["migration_capacity_gpuh"]))

    fp = dict(config=common.sha256_file(cfg_path),
              re_profile=common.sha256_file(common.path(cfg["renewables"]["profile_csv"])),
              tasks=common.sha256_file(common.path(cfg["tasks"]["csv"])),
              case_m=common.sha256_file(common.path(cfg["network"]["case_m"])),
              scenario_main=common.sha256_file(
                  common.path("data", "processed", "%s_main.json" % args.prefix)))
    sp = common.path("data", "processed", "%s_stress.json" % args.prefix)
    if os.path.exists(sp):
        fp["scenario_stress"] = common.sha256_file(sp)
    fp_name = "input_fingerprint.json" if args.prefix == "scenario" else \
        "input_fingerprint_%s.json" % args.prefix
    common.dump_json(fp, common.path("data", "processed", fp_name))
    print("[fp ] 输入指纹写入 data/processed/%s" % fp_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
