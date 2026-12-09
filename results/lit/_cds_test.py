import cdsapi, os, time, sys
os.makedirs(os.path.join("data","raw","era5"), exist_ok=True)
out = os.path.join("data","raw","era5","test_2t_20240101.nc")
t0 = time.time()
c = cdsapi.Client()
c.retrieve(
    "reanalysis-era5-single-levels",
    {
        "product_type": ["reanalysis"],
        "variable": ["2m_temperature"],
        "year": ["2024"], "month": ["01"], "day": ["01"],
        "time": ["00:00"],
        "area": [42.0, 114.0, 40.0, 116.0],
        "data_format": "netcdf",
    },
    out,
)
print("OK", round(time.time()-t0,1), "s", os.path.getsize(out), "bytes", out)
