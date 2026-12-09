# -*- coding: utf-8 -*-
import sys, os
import pandas as pd
import numpy as np
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

RA = os.path.join("data", "raw", "alibaba", "extracted")
job = pd.read_csv(os.path.join(RA, "pai_job_table.csv"),
                  names=["job_name", "inst_id", "user", "status", "start_time", "end_time"])
task = pd.read_csv(os.path.join(RA, "pai_task_table.csv"),
                   names=["job_name", "task_name", "inst_num", "status", "start_time", "end_time",
                          "plan_cpu", "plan_mem", "plan_gpu", "gpu_type"])
print("jobs", len(job), "tasks", len(task))
print(job["status"].value_counts().to_dict())
print(task["status"].value_counts().to_dict())
print("gpu_type", task["gpu_type"].value_counts(dropna=False).to_dict())
g = task[task["plan_gpu"] > 0]
print("GPU tasks", len(g), "plan_gpu uniques", sorted(g["plan_gpu"].unique())[:20])
print("inst_num", g["inst_num"].describe().to_dict())
d = (g["end_time"] - g["start_time"])
print("duration s quantiles", d.describe(percentiles=[.05,.25,.5,.75,.95]).to_dict())
print("time span", job["start_time"].min(), job["start_time"].max(), "days", (job["start_time"].max()-job["start_time"].min())/86400)
print("t0 mod 86400 of min", job["start_time"].min() % 86400)
