import pandas as pd, numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.sans-serif"]=["Microsoft YaHei","SimHei"]; plt.rcParams["axes.unicode_minus"]=False
df = pd.read_csv("results/two_stage_carbon.csv")
df["total_cost"] = df.gen_cost + df.tou_cost + df.carbon_cost
base = df.iloc[0]
df["d_emis"] = df.emissions - base.emissions
df["d_emis_pct"] = 100*df.d_emis/base.emissions
df["d_cost"] = df.total_cost - base.total_cost
df["dc_carbon_pct"] = 100*(df.dc_carbon-base.dc_carbon)/base.dc_carbon
cols=["case","iters","gen_cost","tou_cost","carbon_cost","total_cost","emissions","d_emis","d_emis_pct","curtail","migrated_share","dc_carbon","dc_carbon_pct"]
print(df[cols].round(2).to_string(index=False))
fig, axes = plt.subplots(1,2, figsize=(11,4.2), dpi=200)
labels=["S1","静碳","动碳","碳300","碳1000","无空间"]
x=np.arange(len(df))
axes[0].bar(x, df.emissions, color="#4C78A8")
axes[0].set_xticks(x); axes[0].set_xticklabels(labels, fontsize=8)
axes[0].set_ylabel("系统排放 (tCO2)"); axes[0].set_title("系统排放")
for i,v in enumerate(df.emissions): axes[0].text(i, v+2, "%.0f"%v, ha="center", fontsize=7)
axes[1].bar(x, df.dc_carbon, color="#E45756")
axes[1].set_xticks(x); axes[1].set_xticklabels(labels, fontsize=8)
axes[1].set_ylabel("DC 碳责任 (tCO2)"); axes[1].set_title("数据中心碳责任")
for i,v in enumerate(df.dc_carbon): axes[1].text(i, v+4, "%.0f"%v, ha="center", fontsize=7)
for ax in axes: ax.grid(axis="y", ls=":", alpha=.5)
fig.tight_layout(); fig.savefig("results/two_stage_carbon.png"); plt.close(fig)
print("figure saved")
