# -*- coding: utf-8 -*-
"""承诺缺口 G_CR：预测误差下冻结计划、按实际风光执行。"""
import copy
import os

import numpy as np
import pandas as pd

import accheck
import build_inputs
import common
import experiment
import model as model_mod


def perturb(base, level, seed):
    rng = np.random.default_rng(seed)
    T = int(base["T"])
    ew = 1.0 + rng.uniform(-level, level, T)
    ep = 1.0 + rng.uniform(-level, level, T)
    scen = copy.deepcopy(base)
    scen["name"] = "forecast"
    scen["wind_avail"] = (np.asarray(base["wind_avail"], float) * ew).clip(min=0).tolist()
    scen["pv_avail"] = (np.asarray(base["pv_avail"], float) * ep).clip(min=0).tolist()
    return scen


def execute(actual, x_plan, cfg, tag):
    T = int(actual["T"])
    rate_true = np.asarray(actual["rate"], float)
    rate_t = np.tile(rate_true[:, None], (1, T))
    safety = float(cfg["experiment"]["rate_tighten_safety"])
    case = experiment._case_from_scen(actual)
    sol = ac = None
    for _ in range(13):
        jm = model_mod.JointModel(actual, rate_t, task_mode="flex", x_fix=x_plan,
                                 name="exec_%s" % tag,
                                 time_limit=cfg["runtime"]["time_limit_s"],
                                 threads=cfg["runtime"]["threads"])
        sol = jm.solve_lexicographic(tol_curt=cfg["objective"]["tol_curtailment_mwh"],
                                     tol_emis=cfg["objective"]["tol_emissions_tco2"])
        if sol.get("solve_status") != "OPTIMAL":
            return None, sol.get("solve_status"), None
        ac = accheck.check_execution(case, actual, sol["pg"], sol["wind_used"],
                                     sol["pv_used"], sol["pdc"], cfg["ac_check"],
                                     rate_true=rate_true, rate_used=rate_t)
        if ac["ok"]:
            return sol, "AC_PASS", ac
        branch_v = [v for v in ac["violations"] if v["type"] == "branch"]
        if not branch_v:
            return sol, "AC_FAIL_NONBRANCH", ac
        rate_t, _ = experiment._tighten(rate_t, branch_v, rate_true, safety)
    return sol, "AC_FAIL_MAX", ac


def main():
    cfg = build_inputs.load_config()
    base = common.load_json(common.path("data", "processed", "scenario_main.json"))
    rows = []
    for level in (0.10, 0.20):
        for seed in (42, 7):
            fc = perturb(base, level, seed)
            for strat in ("B", "C"):
                out = "results/gcr_%s_%d_%d" % (strat, int(level * 100), seed)
                plan = experiment.run_group(fc, strat, cfg, run_id="gcr_%s" % strat,
                                            out_dir=out)
                xp = np.load(os.path.join(out, "forecast_%s_x.npz" % strat))["x"]
                sol, st, ac = execute(base, xp, cfg, "%s_%d_%d" % (strat, int(level * 100), seed))
                if sol is None:
                    rows.append(dict(strategy=strat, level=level, seed=seed,
                                     plan=plan.get("curtail_mwh"), actual=None,
                                     gcr=None, status=st))
                    print(strat, level, seed, "exec", st)
                    continue
                plan_c = float(plan.get("curtail_mwh") or 0.0)
                act_c = float(sol["curtail_mwh"])
                rows.append(dict(strategy=strat, level=level, seed=seed,
                                 plan=plan_c, actual=act_c,
                                 gcr=max(0.0, act_c - plan_c),
                                 gcr_rate=max(0.0, act_c - plan_c) / max(plan.get("avail_mwh") or 1, 1e-9),
                                 ac_ok=ac["ok"], ac_max_loading=ac["summary"]["max_loading"],
                                 status=st))
                print("%s level=%.0f seed=%d plan=%.2f actual=%.2f GCR=%.2f ac=%s"
                      % (strat, 100 * level, seed, plan_c, act_c, rows[-1]["gcr"], ac["ok"]))
    pd.DataFrame(rows).to_csv("results/gcr.csv", index=False, encoding="utf-8-sig")
    print("[done] results/gcr.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
