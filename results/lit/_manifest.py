import json, os
m = json.load(open("data/manifest.json", encoding="utf-8"))
for k, v in m.items():
    print("%-24s %-10s %12s  %s" % (k, v.get("status","")[:10], v.get("bytes",0), v.get("dest","")))
