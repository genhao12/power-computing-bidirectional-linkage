import pandas as pd, json
for tag in ("A","B","C"):
    t=pd.read_csv("results/run_p0_check/main_%s_timeseries.csv"%tag)
    print("==",tag,"timeseries==",t.columns.tolist())
    print(t.head(2).to_string(index=False))
    d=pd.read_csv("results/run_p0_check/main_%s_tasks.csv"%tag)
    print("tasks cols:",d.columns.tolist())
    print("done",d.done_by_deadline.mean(),"later",d.later_slots_used.sum())
    break
