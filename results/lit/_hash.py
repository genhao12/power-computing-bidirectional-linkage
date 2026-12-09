import json, hashlib, os, time
def sha(p, chunk=1<<20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b: break
            h.update(b)
    return h.hexdigest()
m = json.load(open("data/manifest.json", encoding="utf-8"))
t0=time.time()
for k, v in m.items():
    p = v.get("dest","")
    if not p or not os.path.exists(p):
        print("%-24s MISSING %s" % (k, p)); continue
    got = sha(p)
    exp = (v.get("sha256") or "")
    ok = (not exp) or got == exp
    print("%-24s %s  %s" % (k, "OK" if ok else "MISMATCH", got[:16]))
print("sec", round(time.time()-t0,1))
