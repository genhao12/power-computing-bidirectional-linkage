import io
p="code/indicators.py"; t=io.open(p,encoding="utf-8").read()
t=t.replace("> 8 项指标：经济 4 + 碳 3 + 可靠 2（AC 通过率与 N-1）；权重见 `config/indicators.yaml`。",
            "> 8 项指标：经济、碳、绿电、可靠（含 N-1）；权重见 `config/indicators.yaml`。")
t=t.replace("C 综合改善 36%、B 8.6%","C 综合改善 33.3%、B 8.6%")
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
