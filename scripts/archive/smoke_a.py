# -*- coding: utf-8 -*-
import sys, os, json, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import common, build_inputs, experiment

cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
t0 = time.time()
res = experiment.run_group(scen, "A", cfg, caps=None, run_id="smoke",
                           out_dir=common.path("results", "smoke"))
print(json.dumps({k: v for k, v in res.items()
                  if k in ("status", "curtail_mwh", "curtail_rate", "avail_mwh", "cost",
                           "emissions_tco2", "ac_ok", "n_rounds", "dc_energy_by_site_mwh",
                           "task_delivered_ratio", "tasks_completed", "n_tasks")},
                 ensure_ascii=False, indent=1))
print("rounds:")
for r in res["rounds"]:
    print("  ", {k: r.get(k) for k in ("round", "solve_status", "curtail_mwh", "elapsed_s")},
          (r.get("ac") or {}).get("ok"), (r.get("ac") or {}).get("max_loading"),
          (r.get("ac") or {}).get("n_branch_violations"), (r.get("ac") or {}).get("n_voltage_violations"))
print("elapsed", round(time.time() - t0, 2), "s")
