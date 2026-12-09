import cdsapi
c = cdsapi.Client()
data = c.client.get_jobs().response.json()
for x in data.get("jobs", []):
    if x.get("status") != "rejected":
        print(x.get("created"), x.get("status"), x.get("jobID"))
