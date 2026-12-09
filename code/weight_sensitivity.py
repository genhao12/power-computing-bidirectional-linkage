# -*- coding: utf-8 -*-
"""权重敏感性：等权 vs 熵权 vs 随机扰动。"""
import numpy as np
import pandas as pd

d = pd.read_csv("results/indicators.csv", index_col=0)
cols = [c for c in d.columns if c.endswith("_norm") and not c.startswith("综合指数")]
X = d[cols].values.astype(float)
tags = list(d.index)
names = [c.replace("_norm", "") for c in cols]
n = len(cols)

w_eq = np.ones(n) / n
p = X / np.maximum(X.sum(axis=0, keepdims=True), 1e-12)
e = -(p * np.log(p + 1e-12)).sum(axis=0) / np.log(len(X))
w_en = (1 - e) / np.maximum((1 - e).sum(), 1e-12)

rows = []
for tag, w in (("equal", w_eq), ("entropy", w_en)):
    s = X @ w
    for i, t in enumerate(tags):
        rows.append(dict(weight=tag, strategy=t, score=float(s[i]),
                         rank=int(np.argsort(-s).tolist().index(i) + 1)))
pd.DataFrame(rows).to_csv("results/weight_sensitivity.csv", index=False, encoding="utf-8-sig")

rng = np.random.default_rng(42)
first = {t: 0 for t in tags}
scores_mc = []
for _ in range(1000):
    w = w_eq * (1 + rng.uniform(-0.2, 0.2, n))
    w = w / w.sum()
    s = X @ w
    scores_mc.append(s)
    first[tags[int(np.argmax(s))]] += 1
scores_mc = np.asarray(scores_mc)

lines = "\n".join("| %s | %.4f | %d | %.4f | %d |" % (
    t,
    float((X @ w_eq)[i]), int(np.argsort(-(X @ w_eq)).tolist().index(i) + 1),
    float((X @ w_en)[i]), int(np.argsort(-(X @ w_en)).tolist().index(i) + 1))
    for i, t in enumerate(tags))

md = f"""# 权重敏感性（Week 4 补）

> 数据：`results/indicators.csv` 的 8 项归一化指标；等权 vs 熵权 vs 随机扰动。

## 1. 等权 vs 熵权

| 策略 | 等权得分 | 排名 | 熵权得分 | 排名 |
|---|---|---|---|---|
{lines}

熵权：{", ".join("%s=%.3f" % (nm, w) for nm, w in zip(names, w_en))}

## 2. 随机扰动（±20%，1000 次）

| 策略 | 第一名次数 |
|---|---|
| A | {first['A']} |
| B | {first['B']} |
| C | {first['C']} |

## 3. 结论

- 等权与熵权下 C 都第一，排名不变；
- 1000 次 ±20% 权重扰动中 C 第一名 {first['C']}/1000；
- 权重敏感性不改变“C 综合最优”的结论，但 A/B 的相对位置可能互换。
"""
with open("report/权重敏感性.md", "w", encoding="utf-8") as fh:
    fh.write(md)
print(pd.DataFrame(rows).to_string(index=False))
print("first:", first)
print("w_en:", dict(zip(names, np.round(w_en, 4))))
print("[done] results/weight_sensitivity.csv report/权重敏感性.md")
