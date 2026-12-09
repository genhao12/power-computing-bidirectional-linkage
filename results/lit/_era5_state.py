import os, glob, time
print("--- era5 dir ---")
d = os.path.join("data","raw","era5")
print(d, os.path.exists(d))
if os.path.exists(d):
    for f in sorted(glob.glob(os.path.join(d,"*"))):
        print("  ", f, os.path.getsize(f), time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(f))))
print("--- recent nc under R: and Downloads ---")
roots = [r"R:\\", os.path.join(os.path.expanduser("~"), "Downloads")]
for root in roots:
    try:
        for f in glob.glob(os.path.join(root, "**", "*.nc"), recursive=True)[:20]:
            print("  ", f, os.path.getsize(f), time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(f))))
    except Exception as e:
        print("  ERR", root, e)
