import json, cdsapi
c = cdsapi.Client()
print("underlying:", type(c.client))
for name in ["get_accepted_licences", "get_jobs"]:
    try:
        v = getattr(c.client, name)()
        s = json.dumps(v, ensure_ascii=False, default=str)
        print("---", name, "---")
        print(s[:3000])
    except Exception as e:
        print("ERR", name, type(e).__name__, str(e)[:300])
