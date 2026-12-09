# -*- coding: utf-8 -*-
"""容量扫描结果：表 + 图 + 短文档。"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

CSV = "results/s1_capacity.csv"
OUT_MD = "report/S1_容量扫描.md"
OUT_PNG = "results/s1_capacity.png"


def main():
    df = pd.read_csv(CSV).sort_values("scale", ascending=False)
    fig, ax = plt.subplots(figsize=(8.6, 4.8), dpi=200)
    ax.plot(df.scale, df.A_real, "o-", color="#7F8C8D", label="A 固定任务")
    ax.plot(df.scale, df.B_real, "s-", color="#C0392B", label="B 单向灵活")
    ax.plot(df.scale, df.C_real, "^-", color="#1F4E79", label="C 双向联动")
    bad = df[~df.A_ac.astype(bool)]
    if len(bad):
        ax.scatter(bad.scale, bad.A_real, s=110, facecolors="none", edgecolors="#7F8C8D",
                   linewidths=1.6, zorder=5, label="A 未通过 AC")
    ax.set_xlabel("关键支路 14 的容量系数", fontsize=10)
    ax.set_ylabel("AC 校核后实际弃电（MWh）", fontsize=10)
    ax.set_title("容量收紧下的实际弃电：C 保持近零，A 在 0.85 失效", fontsize=11)
    ax.grid(ls=":", alpha=0.5)
    ax.legend(fontsize=9, frameon=False)
    ax.invert_xaxis()
    fig.tight_layout()
    fig.savefig(OUT_PNG)
    plt.close(fig)

    rows = "\n".join(
        "| %.2f | %.2f | %.2f | %.2f | %s | %s | %s |" % (
            r.scale, r.A_real, r.B_real, r.C_real,
            "✓" if r.A_ac else "✗", "✓" if r.B_ac else "✗", "✓" if r.C_ac else "✗")
        for r in df.itertuples())

    md = """# S1 容量扫描：阻塞加剧时 C 仍可承诺，A 先失效

> 14 节点，只改关键支路 14（7–8 通道）的容量系数；其余输入与主工况相同。
> 弃电为 AC 校核并完成反馈后的实际值。

## 结果

| 容量系数 | A 实际弃电 | B 实际弃电 | C 实际弃电 | A AC | B AC | C AC |
|---|---|---|---|---|---|---|
%s

## 三个事实

1. **A 与 B 的弃电随阻塞单调上升**：A 从 37.66 升到 211.80 MWh，B 从 43.13 升到 129.02 MWh。
2. **C 基本不随容量变化**：0.00 → 0.29 MWh；0.85 时 A 已经无法通过 AC 校核，C 仍通过。
3. **B 相对 A 的改善随阻塞扩大，但仍远不及 C**：A−B 从 −5.47 MWh（1.10，B 反而更差）变为 82.78 MWh（0.85）；0.85 时 A 已失效，B 的 129.02 MWh 仍远高于 C 的 0.29 MWh。

## 对命题 3 的修正

原方案命题 3（C 的计划弃电不低于 B）被数据否定：C 在所有容量下都远低于 B。原因不是“不变性免费”，而是 B 的冻结策略把任务锁死，C 通过再调度扩大了可行域——两者不是内近似/外近似的关系，而是两种策略。

因此论文中应把命题 3 改写为：

> **C 的可承诺性不是靠保守换来的；在容量收紧时，C 仍保持 AC 可行，而 A 的固定计划先失效。**

代价应改在“迁移量/成本/SLA”上度量，而不是弃电；这部分留待迁移量统计（下一步）。

## 复现

```
& "D:\\Anaconda\\python.exe" code\\run_capacity.py
& "D:\\Anaconda\\python.exe" code\\make_capacity_results.py
```

![容量扫描](../results/s1_capacity.png)
""" % rows

    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(md)
    print("wrote", OUT_MD, OUT_PNG)


if __name__ == "__main__":
    main()
