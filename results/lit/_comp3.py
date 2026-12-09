import pandas as pd
r=pd.read_csv("results/complementarity_daily.csv")
row=r[r["date"]=="2020-03-18"]
print(row.to_string(index=False))
