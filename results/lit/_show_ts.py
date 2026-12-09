import pandas as pd
df = pd.read_csv("results/two_stage_carbon.csv")
cols = ["case","status","iters","gen_cost","tou_cost","carbon_cost","emissions","curtail","migrated_share","dc_carbon"]
print(df[cols].to_string(index=False))
