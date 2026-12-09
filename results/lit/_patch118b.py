import io
p="config/case118.yaml"; t=io.open(p,encoding="utf-8").read()
t=t.replace("margin: 1.50","margin: 1.70").replace("floor_mva: 150.0","floor_mva: 180.0")
io.open(p,"w",encoding="utf-8").write(t)
print("patched 1.70/180")
