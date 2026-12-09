import pandas as pd
d=pd.read_csv("results/indicators.csv", index_col=0)
cols=[c for c in d.columns if c.endswith("_relA")]
print(d[cols].round(4).to_string())
