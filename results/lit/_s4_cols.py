import pandas as pd
for p in ["results/run_p0_check/summary.csv","results/s1_pi_main.csv","results/s1_pi_stress.csv","results/s1_capacity.csv"]:
    df=pd.read_csv(p)
    print("==",p,"==")
    print(df.columns.tolist())
    print(df.head(4).to_string(index=False))
    print()
