import sys
sys.path.insert(0, "code")
import matpower_io, network, numpy as np
mpc = matpower_io.parse_matpower_m("data/raw/matpower/case118.m")
print(matpower_io.summarize_network(mpc))
print("RATE_A>0:", int((mpc["branch"][:,5] > 0).sum()), "of", mpc["branch"].shape[0])
print("baseMVA", mpc["_scalars"].get("baseMVA"))
print("gencost model", mpc["gencost"][0,:4])
