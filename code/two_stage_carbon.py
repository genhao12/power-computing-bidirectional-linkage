# -*- coding: utf-8 -*-
"""动态碳强度两阶段协同优化（参考 Liu et al., Renewable Energy 2026 的框架）。

Stage 1：IDC 按分时电价 + 系统发电成本调度任务/迁移，输出站点负荷。
Grid：DC 潮流 + 碳排放流（CEF），得到逐节点逐时碳强度。
Stage 2：把动态碳强度反馈回 IDC，加入碳成本，重新调度；迭代到碳强度收敛。

用法：
    python code/two_stage_carbon.py
"""
import argparse
import copy

import numpy as np
import pandas as pd

import build_inputs
import carbon_flow
import common
import model as model_mod


def tou_profile(T, offset=12):
    """分时电价 CNY/MWh；t=0 对应当地 12:00。"""
    out = []
    for t in range(T):
        h = (t + offset) % 24
        if h < 8:
            p = 350.0
        elif 11 <= h <= 14 or 18 <= h <= 21:
            p = 1000.0
        else:
            p = 650.0
        out.append(p)
    return np.asarray(out, dtype=float)


def metrics(scen, sol, tou, price):
    x = np.asarray(sol["x"], dtype=float)
    origin = [int(tk["origin"]) for tk in scen["tasks"]]
    mig = 0.0
    for j, o in enumerate(origin):
        for d in range(x.shape[1]):
            if d != o:
                mig += x[j, d, :].sum()
    dt = float(scen["dt_h"])
    dc_energy = float(np.asarray(sol["pdc"], dtype=float).sum() * dt)
    ren = (sum(sol["wind_used"]) + sum(sol["pv_used"])) * dt
    avail = (sum(scen["wind_avail"]) + sum(scen["pv_avail"])) * dt
    return dict(
        gen_cost=float(sol["gen_cost"]),
        tou_cost=float(sol["tou_cost"]),
        carbon_cost=float(sol["carbon_cost"]),
        objective=float(sol["objective"]),
        emissions=float(sol["emissions_tco2"]),
        curtail=float(sol["curtail_mwh"]),
        dc_energy=dc_energy,
        migrated=mig,
        migrated_share=mig / max(x.sum(), 1e-9),
        ren_share=ren / max(avail, 1e-9),
    )


def run_case(scen0, cfg, name, carbon=False, static=False, price=100.0,
             no_spatial=False, max_iter=12, tol=0.1):
    scen = copy.deepcopy(scen0)
    if no_spatial:
        scen["migration_capacity_gpuh"] = 0.0
    T = int(scen["T"])
    tou = tou_profile(T)
    rate = np.asarray(scen["rate"], dtype=float)
    jm = model_mod.JointModel(scen, rate, task_mode="flex",
                             time_limit=cfg["runtime"]["time_limit_s"],
                             threads=cfg["runtime"]["threads"])

    sol = jm.solve_cost(tou=tou)
    if sol.get("solve_status") not in ("OPTIMAL", "SUBOPTIMAL"):
        return dict(case=name, status=sol.get("solve_status"))
    ci = carbon_flow.nodal_intensity(scen, sol["pg"], sol["wind_used"],
                                     sol["pv_used"], sol["pdc"])
    iters, diffs = 1, []
    if carbon:
        if static:
            ci_use = carbon_flow.mean_intensity(ci)
            sol = jm.solve_cost(tou=tou, carbon_ci=ci_use, carbon_price=price)
            ci = carbon_flow.nodal_intensity(scen, sol["pg"], sol["wind_used"],
                                             sol["pv_used"], sol["pdc"])
            iters = 2
        else:
            for k in range(1, max_iter + 1):
                sol = jm.solve_cost(tou=tou, carbon_ci=ci, carbon_price=price)
                if sol.get("solve_status") not in ("OPTIMAL", "SUBOPTIMAL"):
                    break
                ci_new = carbon_flow.nodal_intensity(scen, sol["pg"], sol["wind_used"],
                                                     sol["pv_used"], sol["pdc"])
                diff = float(np.max(np.abs(ci_new - ci)))
                diffs.append(diff)
                ci = 0.5 * ci + 0.5 * ci_new   # 阻尼固定点，抑制 2-cycle
                iters = k + 1
                if diff < tol:
                    break
    out = dict(case=name, status=sol.get("solve_status"), iters=iters,
               ci_diff=(diffs[-1] if diffs else 0.0), price=price)
    out.update(metrics(scen, sol, tou, price))
    out["dc_carbon"] = carbon_flow.dc_carbon(scen, ci, sol["pdc"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="main")
    ap.add_argument("--out", default="results/two_stage_carbon.csv")
    args = ap.parse_args()

    cfg = build_inputs.load_config()
    scen = common.load_json(common.path("data", "processed", "scenario_%s.json" % args.scenario))

    cases = [
        dict(name="S1_无碳", carbon=False),
        dict(name="S2_静态碳", carbon=True, static=True, price=100.0),
        dict(name="S2_动态碳", carbon=True, static=False, price=100.0),
        dict(name="S2_动态碳300", carbon=True, static=False, price=300.0),
        dict(name="S2_动态碳1000", carbon=True, static=False, price=1000.0),
        dict(name="S2_动态碳无空间迁移", carbon=True, static=False, price=100.0,
             no_spatial=True),
    ]
    rows = []
    for c in cases:
        r = run_case(scen, cfg, **c)
        rows.append(r)
        print("%-18s status=%-8s iters=%s  gen=%.1f tou=%.1f carb=%.1f  emis=%.2f  curt=%.2f  mig=%.1f%%"
              % (r.get("case"), r.get("status"), r.get("iters"), r.get("gen_cost") or -1,
                 r.get("tou_cost") or -1, r.get("carbon_cost") or -1,
                 r.get("emissions") or -1, r.get("curtail") or -1,
                 100 * (r.get("migrated_share") or 0)))
    df = pd.DataFrame(rows)
    df.to_csv(args.out, index=False, encoding="utf-8-sig")
    common.dump_json(dict(rows=rows), args.out.replace(".csv", ".json"))
    print("[done]", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
