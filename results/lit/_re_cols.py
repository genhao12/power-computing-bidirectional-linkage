import pandas as pd, numpy as np
p="data/processed/re_profiles_daily.csv"
df=pd.read_csv(p)
print(df.columns.tolist(), len(df))
print(df.head(3).to_string())
print(df.tail(3).to_string())
