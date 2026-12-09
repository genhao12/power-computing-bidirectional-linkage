import json, cdsapi
from collections import Counter
c = cdsapi.Client()
j = c.client.get_jobs()
data = j.response.json()
jobs = data.get("jobs", [])
print("n jobs on page:", len(jobs))
print("status counts:", Counter(x.get("status") for x in jobs))
print("top-level keys:", list(data.keys()))
for x in sorted(jobs, key=lambda z: z.get("created",""))[-8:]:
    print(x.get("created"), x.get("status"), x.get("jobID"), (x.get("metadata",{}).get("results",{}) or {}).get("traceback","")[:120])
print("--- non-terminal ---")
for x in jobs:
    if x.get("status") not in ("rejected","successful","failed","dismissed","deleted"):
        print(x.get("created"), x.get("status"), x.get("jobID"))
