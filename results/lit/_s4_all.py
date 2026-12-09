import pandas as pd
for p in ["results/s1_pi_main.csv","results/s1_pi_stress.csv"]:
    df=pd.read_csv(p)
    print("==",p,"==")
    print(df[["strategy","planner","tie_break","ac_ok","curtail_real","curtail_plan","cost","emissions","rounds"]].to_string(index=False))
