# -*- coding: utf-8 -*-
import json, re, io
rows = json.load(open(r"results/lit/openalex_by_journal.json", encoding="utf-8"))
core = re.compile(r"data ?cent|datacenter|computing power|compute power|power[- ]computing|computing[- ]power|cloud|workload|server|ai data|gpu|large language model|llm", re.I)
bad = re.compile(r"cooling|chiller|thermal manage|waste heat|hvac|dehumidif|immersion|liquid-cool|heat pipe|refriger|adsorption|desiccant|phase.change|heat sink|heat exchanger|perovskite|compressor|turbine|boiler", re.I)
keep=[r for r in rows if core.search(r["title"]) and not bad.search(r["title"])]
keep.sort(key=lambda r:(r["journal"], -(r["cites"] or 0)))
with io.open("results/lit/candidates_core.md","w",encoding="utf-8") as f:
    cur=None
    for r in keep:
        if r["journal"]!=cur:
            cur=r["journal"]; f.write("\n## %s (%d)\n"%(cur,sum(1 for x in keep if x["journal"]==cur)))
        f.write("- %s | %s | `%s` | %s\n"%(r["year"],r["cites"],r["doi"],r["title"]))
print("core",len(keep))
