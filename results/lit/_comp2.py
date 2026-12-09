import pandas as pd, numpy as np, json
df = pd.read_csv("data/processed/re_profiles_daily.csv")
g = df[["wind_cf","pv_cf"]].corr().iloc[0,1]
rows=[]
for d, sub in df.groupby("date"):
    if sub.pv_cf.std() > 1e-6 and sub.wind_cf.std() > 1e-6:
        c = sub[["wind_cf","pv_cf"]].corr().iloc[0,1]
        rows.append(dict(date=d, corr=c, comp=1-c))
r=pd.DataFrame(rows)
r.to_csv("results/complementarity_daily.csv", index=False, encoding="utf-8-sig")
meta=json.load(open("data/processed/re_profile_meta.json", encoding="utf-8"))
print("global corr %.4f" % g)
print("daily corr mean %.4f median %.4f min %.4f max %.4f" % (r["corr"].mean(), r["corr"].median(), r["corr"].min(), r["corr"].max()))
print("comp mean %.4f" % r["comp"].mean())
print("selected day", meta.get("selected_day"), "spring p90", meta.get("spring_p90"))
