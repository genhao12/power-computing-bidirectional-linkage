# -*- coding: utf-8 -*-
import json, re, io
rows = json.load(open(r"results/lit/openalex_by_journal.json", encoding="utf-8"))
bad = re.compile(r"cooling|chiller|thermal manage|waste heat|hvac|dehumidif|immersion|liquid-cool|heat pipe|refriger|adsorption|desiccant|phase.change|heat sink|heat exchanger|perovskite|hydrogen storage|compressor|turbine|boiler|combust|electroly", re.I)
good = re.compile(r"grid|power|electric|renewable|curtail|flexib|schedul|migrat|coordinat|market|price|carbon|dispatch|demand response|computing|workload|energy", re.I)
keep = []
for r in rows:
    t = r["title"]
    if bad.search(t) and not re.search(r"grid|renewable|curtail|market|demand response|flexib", t, re.I):
        continue
    if not good.search(t):
        continue
    keep.append(r)
keep.sort(key=lambda r: (r["journal"], -(r["cites"] or 0)))
with io.open("results/lit/candidates_screen.md", "w", encoding="utf-8") as f:
    cur = None
    for r in keep:
        if r["journal"] != cur:
            cur = r["journal"]; f.write("\n## %s (%d)\n" % (cur, sum(1 for x in keep if x["journal"]==cur)))
        f.write("- %s | %s | `%s` | %s\n" % (r["year"], r["cites"], r["doi"], r["title"]))
print("kept", len(keep), "of", len(rows))
