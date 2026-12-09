import io
p=r"report/文献综述_电力算力双向联动_2023-2026.md"
b=open(p,"rb").read()
print("bytes",len(b),"crlf",b.count(b"\r\n"),"lf",b.count(b"\n"))
t=b.decode("utf-8")
print("chars",len(t),"lines",len(t.splitlines()))
print("stars",t.count("★"))
print("refs",sum(1 for l in t.splitlines() if l.startswith("[") and "] " in l[:5]))
print("tail repr:", repr(t[-260:]))
