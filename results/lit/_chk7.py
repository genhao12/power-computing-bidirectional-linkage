import io
p = r"report/方法_两阶段动态碳强度协同优化.md"
lines = io.open(p, encoding="utf-8").read().splitlines()
block=[]; start=0; bad=0
def check(b, st):
    global bad
    if len(b) < 2: return
    counts = {len(x.split("|")) for x in b}
    if len(counts) > 1:
        bad += 1; print("INCONSISTENT at line", st, counts)
for i,l in enumerate(lines):
    if l.strip().startswith("|"):
        if not block: start = i+1
        block.append(l.strip())
    else:
        check(block,start); block=[]
check(block,start)
print("bad tables:", bad, "lines:", len(lines))
