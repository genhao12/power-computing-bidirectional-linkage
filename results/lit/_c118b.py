import sys, numpy as np, pandas as pd
sys.path.insert(0, "code")
import matpower_io, network
mpc = matpower_io.parse_matpower_m("data/raw/matpower/case118.m")
case = matpower_io.to_pypower_case(mpc)
base = network.base_ac_flow(case)
print("PF success", base["success"], "S_base max %.1f median %.1f" % (base["S_base"].max(), np.median(base["S_base"])))
bus = mpc["bus"]
order = np.argsort(-bus[:,2])[:10]
print("top load buses:", [(int(bus[i,0]), round(float(bus[i,2]),1)) for i in order])
print("total load", bus[:,2].sum())
print("gen buses:", mpc["gen"][:10,0].astype(int).tolist(), "...")
t = pd.read_csv("data/processed/tasks.csv")
print("tasks", len(t), "demand sum GPU·h", round(t.demand_gpuh.sum(),1), "sites", t.origin_site.unique().tolist())
print("demand per task mean", round(t.demand_gpuh.mean(),2), "max", round(t.demand_gpuh.max(),1))
