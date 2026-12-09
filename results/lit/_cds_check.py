import os, sys, json, urllib.request, urllib.error
from importlib.metadata import version, PackageNotFoundError
home = os.path.expanduser("~")
for f in [".cdsapirc", ".ecmwfapirc"]:
    p = os.path.join(home, f)
    print(f, "exists:", os.path.exists(p))
print("env CDSAPI_URL:", os.environ.get("CDSAPI_URL"))
print("env CDSAPI_KEY:", "set" if os.environ.get("CDSAPI_KEY") else None)
try:
    print("cdsapi version:", version("cdsapi"))
except PackageNotFoundError:
    print("cdsapi version: unknown")
for url in ["https://cds.climate.copernicus.eu/api",
            "https://cds.climate.copernicus.eu/api/v2",
            "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels"]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent":"check/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            print(url, "->", r.status, r.headers.get("content-type"))
    except urllib.error.HTTPError as e:
        print(url, "-> HTTP", e.code)
    except Exception as e:
        print(url, "-> ERR", type(e).__name__, str(e)[:120])
