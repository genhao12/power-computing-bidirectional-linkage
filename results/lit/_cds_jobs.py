import json
from ecmwf.datastores import Client
c = Client()
print("--- accepted licences ---")
try:
    lic = c.get_accepted_licences()
    print(json.dumps(lic, ensure_ascii=False, default=str)[:2000])
except Exception as e:
    print("ERR", type(e).__name__, str(e)[:300])
print("--- jobs ---")
try:
    jobs = c.get_jobs()
    print(type(jobs), len(jobs) if hasattr(jobs, "__len__") else "")
    print(json.dumps(jobs, ensure_ascii=False, default=str)[:3000])
except Exception as e:
    print("ERR", type(e).__name__, str(e)[:300])
