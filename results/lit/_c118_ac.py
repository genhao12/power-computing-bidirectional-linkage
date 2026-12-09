import sys, numpy as np
sys.path.insert(0, "code")
import build_inputs, common, model, accheck
cfg = build_inputs.load_config("config/case118.yaml")
scen = common.load_json("data/processed/scenario118_main.json")
rate = np.asarray(scen["rate"], dtype=float)
jm = model.JointModel(scen, rate, task_mode="fixed", time_limit=120, threads=8)
sol = jm.solve_lexicographic(tol_curt=cfg["objective"]["tol_curtailment_mwh"],
                             tol_emis=cfg["objective"]["tol_emissions_tco2"])
case = __import__("experiment")._case_from_scen(scen)
ac = accheck.check_execution(case, scen, sol["pg"], sol["wind_used"], sol["pv_used"], sol["pdc"],
                             cfg["ac_check"], rate_true=rate)
print("curt", round(sol["curtail_mwh"],1), "AC ok", ac["ok"], "maxload", round(ac["summary"]["max_loading"],3),
      "branch_viol", ac["summary"]["n_branch_violations"], "volt", ac["summary"]["n_voltage_violations"],
      "conv", ac["summary"]["converged_hours"])
