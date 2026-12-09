import json, cdsapi
c = cdsapi.Client()
j = c.client.get_jobs()
print("type:", type(j))
print("attrs:", [a for a in dir(j) if not a.startswith("_")])
try:
    print("status:", j.response.status_code)
    data = j.response.json()
    print(json.dumps(data, ensure_ascii=False, default=str)[:4000])
except Exception as e:
    print("ERR response", e)
