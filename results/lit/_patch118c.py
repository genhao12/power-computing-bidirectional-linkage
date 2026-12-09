import io
p="config/case118.yaml"; t=io.open(p,encoding="utf-8").read()
t=t.replace("max_rounds: 12","max_rounds: 25").replace("rate_tighten_safety: 0.95","rate_tighten_safety: 0.98")
io.open(p,"w",encoding="utf-8").write(t)
print("patched rounds/safety")
