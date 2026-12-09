import json
s=json.load(open("data/processed/scenario_main.json",encoding="utf-8"))
for k in ["wind_cap","pv_cap","wind_bus","pv_bus","bus_pd","gen_pmax","T","rate","dc_buses"]:
    print(k, s.get(k))
