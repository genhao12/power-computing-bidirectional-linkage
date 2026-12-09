import io
p="code/indicators.py"; t=io.open(p,encoding="utf-8").read()
t=t.replace("$G_{CR}$","$G_{{CR}}$")
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
