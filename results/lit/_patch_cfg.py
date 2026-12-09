import io
p="config/indicators.yaml"; t=io.open(p,encoding="utf-8").read()
t=t.replace("""  单位算力弃电:
    column: unit_curtail
    direction: down
    weight: 0.10""","""  单位算力弃电:
    column: unit_curtail
    direction: down
    weight: 0.10
  N-1通过率:
    column: n1_pass_rate
    direction: up
    weight: 0.15""")
t=t.replace("#   N-1 通过率（direction up）\n","")
io.open(p,"w",encoding="utf-8").write(t)
print(t)
