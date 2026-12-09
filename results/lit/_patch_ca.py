import io
p="code/compute_analysis.py"; t=io.open(p,encoding="utf-8").read()
old='''## 2. 三个收益点'''
new='''## 2. 收益拆解（C vs B）

| 项目 | C vs B |
|---|---|
| 弃电 | {b.curtail-c.curtail:+.2f} MWh |
| 单位算力弃电 | {b.unit_curtail-c.unit_curtail:+.4f} MWh/MWh |
| 成本 | {c.cost-b.cost:+.0f} CNY |
| 排放 | {c.emissions-b.emissions:+.1f} t |
| DC 碳责任 | {c.dc_carbon-b.dc_carbon:+.1f} t |
| 绿电匹配率 | {100*(c.green_rate-b.green_rate):+.1f} pp |
| 迁移份额（代价） | {100*(c.migration-b.migration):+.1f} pp |
| DC 峰值（代价） | {c.dc_peak-b.dc_peak:+.2f} MW |
| DC 负荷率（代价） | {100*(c.dc_load_factor-b.dc_load_factor):+.1f} pp |

**代价**：C 的 DC 峰值从 {b.dc_peak:.1f} 升到 {c.dc_peak:.1f} MW，负荷率从 {b.dc_load_factor:.1%} 降到 {c.dc_load_factor:.1%}——任务向绿电富集时段集中，峰值变尖；AC 仍通过，但论文里要如实写这一条，并说明可通过储能/需求响应削峰。

## 3. 三个收益点'''
assert old in t
t=t.replace(old,new)
t=t.replace("## 3. 与调研论文的对照","## 4. 与调研论文的对照")
t=t.replace("## 4. 一句话","## 5. 一句话")
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
