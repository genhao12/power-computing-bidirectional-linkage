import pandas as pd
df = pd.read_csv("results/s1_pi_main.csv")
print(df[["strategy","planner","tie_break","status","ac_ok","curtail_real","curtail_plan","rounds"]].to_string(index=False))
