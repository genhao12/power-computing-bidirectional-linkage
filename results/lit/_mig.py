import pandas as pd
for tag in ("A","B","C"):
    p = "results/run_p0_check/main_%s_tasks.csv" % tag
    d = pd.read_csv(p)
    cols = [c for c in d.columns if c.startswith("served_site")]
    mig = 0.0
    for c in cols:
        site = int(c.replace("served_site",""))
        mig += d.loc[d.origin_site != site, c].sum()
    tot = d.demand_gpuh.sum()
    late = d.later_slots_used.sum() if "later_slots_used" in d else None
    print(tag, "demand %.0f GPU·h, migrated %.0f (%.1f%%), later_slots %s" % (tot, mig, 100*mig/tot, late))
