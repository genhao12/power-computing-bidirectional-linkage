import cdsapi
from collections import Counter
c = cdsapi.Client()
data = c.client.get_jobs().response.json()
jobs = data.get("jobs", [])
print(Counter(x.get("status") for x in jobs))
for x in sorted(jobs, key=lambda z: z.get("created",""))[-5:]:
    print(x.get("created"), x.get("status"), x.get("jobID"))
