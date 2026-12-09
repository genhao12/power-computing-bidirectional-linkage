# -*- coding: utf-8 -*-
import json, sys
sys.stdout.reconfigure(encoding="utf-8")
v = json.load(open(r"results/run_round1c/verification.json", encoding="utf-8"))
for x in v:
    c = x["checks"]
    print("%-10s all_ok=%-5s AC=%-5s 平衡=%.2e 任务=%.2e 弃电重算=%.4f 站点=%s 迁移=%s 锁定=%s"
          % (x["file"].split("/")[-1], x["all_ok"], c["ac_ok"], c["power_balance_max_abs"],
             c["task_relative_err"], c["curtail_recomputed_mwh"], c["site_capacity_ok"],
             c["migration_cap_ok"], c["lock_share_ok"]))
r = json.load(open(r"results/rerun_check/rerun_report.json", encoding="utf-8"))
print("rerun:", r["input_fingerprint_match"], r["status"], "passed=", r["passed"])
print("metrics:", {k: v["diff"] for k, v in r["metrics"].items()})
