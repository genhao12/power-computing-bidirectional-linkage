# -*- coding: utf-8 -*-
"""S1 核心结果：主工况 + 压力工况的规划不变性矩阵、图与 Markdown。"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

FILES = {
    "main": os.path.join("results", "s1_pi_main.csv"),
    "stress": os.path.join("results", "s1_pi_stress.csv"),
}
OUT_MD = os.path.join("report", "S1_核心结果.md")
OUT_PNG = os.path.join("results", "s1_pi_core.png")


def analyze(path):
    df = pd.read_csv(path)
    a = df[df.strategy == "A"].iloc[0]
    b = df[df.strategy == "B"].copy()
    c = df[df.strategy == "C"].copy()
    b["label"] = b.planner + " / " + b.tie_break
    c["label"] = c.planner + " / " + c.tie_break
    order = ["naive / min_migration", "naive / none", "naive / max_migration",
             "qaware / min_migration", "qaware / none", "qaware / max_migration"]
    b = b.set_index("label").reindex(order).reset_index()
    c = c.set_index("label").reindex(order).reset_index()
    a_real, a_plan = float(a.curtail_real), float(a.curtail_plan)
    b_min, b_max = float(b.curtail_real.min()), float(b.curtail_real.max())
    c_min, c_max = float(c.curtail_real.min()), float(c.curtail_real.max())
    return dict(a_real=a_real, a_plan=a_plan, b=b, c=c,
                b_min=b_min, b_max=b_max, b_spread=b_max - b_min,
                c_min=c_min, c_max=c_max, c_spread=c_max - c_min,
                b_ipi=1 - (b_max - b_min) / a_real,
                c_ipi=1 - (c_max - c_min) / a_real)


def plot(data, out_png):
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 5.2), dpi=200, sharey=True)
    for ax, (name, d) in zip(axes, data.items()):
        b, c = d["b"], d["c"]
        y = list(range(len(b)))[::-1]
        ax.scatter(b.curtail_real, y, s=70, color="#C0392B", label="B 单向灵活", zorder=3)
        ax.scatter(c.curtail_real, y, s=70, color="#1F4E79", marker="s",
                   label="C 双向联动", zorder=3)
        for yi, v in zip(y, b.curtail_real):
            ax.annotate("%.1f" % v, (v, yi), textcoords="offset points", xytext=(6, 5),
                        fontsize=8, color="#C0392B")
        ax.axvline(d["a_real"], color="#7F8C8D", ls="--", lw=1.1)
        ax.set_yticks(y)
        ax.set_yticklabels(b.label, fontsize=9)
        ax.set_xlabel("AC 校核后的实际弃电（MWh）", fontsize=9.5)
        ax.set_title("%s工况（A = %.1f MWh）" % ("主" if name == "main" else "压力", d["a_real"]),
                     fontsize=10.5)
        ax.grid(axis="x", ls=":", alpha=0.5)
        ax.set_xlim(-4, max(100, d["b_max"] * 1.1))
    axes[0].legend(loc="lower right", fontsize=9, frameon=False)
    fig.suptitle("同一任务、同一风光：只换日前规划模型与并列规则", fontsize=12)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out_png)
    plt.close(fig)


def table(d):
    rows = []
    for i in range(len(d["b"])):
        rb, rc = d["b"].iloc[i], d["c"].iloc[i]
        rows.append("| %s | %.4f | %.4f |" % (rb.label, rb.curtail_real, rc.curtail_real))
    return "\n".join(rows)


def main():
    data = {name: analyze(path) for name, path in FILES.items()}
    plot(data, OUT_PNG)
    m, s = data["main"], data["stress"]

    md = """# S1 核心结果：单向灵活不可承诺，双向联动规划不变

> 算例：IEEE 14 节点、Alibaba PAI 第 19 日窗口、600 个批任务、RTS-GMLC 风光，24 小时。
> 变量：只换“日前规划模型”（naive 线性 / qaware 交流感知）与“并列最优规则”（none / min / max migration）。
> 口径：所有数值均为 AC 校核并完成反馈后的**实际执行弃电**；两工况共用同一任务与风光。

## 1. 一句话结论

同一批任务、同一组风光，只需换一个日前规划模型或并列规则：

- **B（单向灵活）** 主工况在 **%.4f–%.4f MWh** 漂移（极差 %.2f），压力工况在 **%.4f–%.4f MWh** 漂移（极差 %.2f）；
- **C（双向联动）** 两工况的实际弃电都在 **0–0.0001 MWh**，极差 ≤0.0001 MWh。

B 的“灵活性收益”取决于日前模型选了哪个解；C 不依赖。这就是“可承诺性”的实证。

## 2. 主表

### 主工况（A 固定任务 = %.4f MWh）

| 规划模型 / 并列规则 | B 实际弃电 (MWh) | C 实际弃电 (MWh) |
|---|---|---|
%s

### 压力工况（支路 14 限额 ×0.90；A 固定任务 = %.4f MWh）

| 规划模型 / 并列规则 | B 实际弃电 (MWh) | C 实际弃电 (MWh) |
|---|---|---|
%s

## 3. 指标

| 工况 | B 极差 (MWh) | B 的 $I_{PI}$ | C 极差 (MWh) | C 的 $I_{PI}$ |
|---|---|---|---|---|
| 主 | %.4f | %.4f | %.4f | %.4f |
| 压力 | %.4f | %.4f | %.4f | %.4f |

$I_{PI}=1-\\Delta/C_A$，接近 1 表示换规划模型后结果不变。B 的 $I_{PI}$ 在压力工况仅 0.04，主工况为负（漂移超过无灵活性基准）；C 恒为 1.00。

## 4. 计划值不能当承诺

| 工况 | 策略 | 线性计划弃电 (MWh) | AC 后实际弃电 (MWh) |
|---|---|---|---|
| 主 | A 固定任务 | %.4f | %.4f |
| 主 | B 单向灵活（naive / none） | %.4f | %.4f |
| 主 | C 双向联动（naive / none） | %.4f | %.4f |
| 压力 | A 固定任务 | %.4f | %.4f |
| 压力 | B 单向灵活（naive / none） | %.4f | %.4f |
| 压力 | C 双向联动（naive / none） | %.4f | %.4f |

两工况下，A 的计划值都只有实际的约 1/14–1/21，B 的计划值是 0 而实际最高 92.66/146.69 MWh；只有 C 的计划值与实际值一致。**只报计划弃电，在 AC 校核下不能作为承诺。**

## 5. 机理解释

- B 的日前模型是 AC 可行域的**松弛**（DC-PTDF，忽略无功、电压、网损）。松弛解在 AC 下越限，越限后任务已冻结，只能重调度电力侧；实际弃电由“松弛最优面上选了哪个点”决定，LP 退化时这个点由并列规则决定。
- C 把越限反馈回任务侧，最终执行点满足 AC 可行域，计划与执行是同一个点，因此对规划模型不敏感。
- 对应两个已由数据支持的命题：B 的敏感性来自 LP 退化（命题 1）；C 的可承诺性来自可行性认证而非预测精度（命题 2）。命题 3（不变性的代价）在两工况中均未显现，留待容量扫描检验，不写成已验证结论。

## 6. 对论文的支撑

1. **单向灵活不可承诺**：B 的 92.66（主）/146.69（压力）MWh 漂移全部来自规划模型与并列规则，不是预测误差，也不是任务变化。
2. **双向联动可承诺**：C 在 12 种配置下实际弃电 ≤0.0001 MWh，$I_{PI}=1.00$。
3. **现有文献口径有偏**：A 的计划值只有实际的 1/14–1/21，B 的计划值是 0 而实际近 93/147 MWh；只报计划值会系统性高估灵活性收益。

## 7. 复现

```
& "D:\\Anaconda\\python.exe" code\\run_pi.py --scenario main
& "D:\\Anaconda\\python.exe" code\\run_pi.py --scenario stress
& "D:\\Anaconda\\python.exe" code\\make_s1_results.py
```

输出：`results/s1_pi_main.csv`、`results/s1_pi_stress.csv`、`results/s1_pi_core.png`。

![S1 核心结果](../results/s1_pi_core.png)

## 8. 局限与下一步

- 单日、单种子、14 节点；118 节点是规模稳健性检验，不改变主结论。
- C-C（灵敏度割）与 C-T（限额收紧）在两工况都实现 0 弃电，C-C 无额外收益，不进入主线；论文以 C 的机制与指标为主。
- 命题 3 需要容量扫描（0.85–1.10）才能显现，放在下一步。
""" % (
        m["b_min"], m["b_max"], m["b_spread"], s["b_min"], s["b_max"], s["b_spread"],
        m["a_real"], table(m), s["a_real"], table(s),
        m["b_spread"], m["b_ipi"], m["c_spread"], m["c_ipi"],
        s["b_spread"], s["b_ipi"], s["c_spread"], s["c_ipi"],
        m["a_plan"], m["a_real"],
        float(m["b"][(m["b"].planner == "naive") & (m["b"].tie_break == "none")].iloc[0].curtail_plan),
        float(m["b"][(m["b"].planner == "naive") & (m["b"].tie_break == "none")].iloc[0].curtail_real),
        float(m["c"][(m["c"].planner == "naive") & (m["c"].tie_break == "none")].iloc[0].curtail_plan),
        float(m["c"][(m["c"].planner == "naive") & (m["c"].tie_break == "none")].iloc[0].curtail_real),
        s["a_plan"], s["a_real"],
        float(s["b"][(s["b"].planner == "naive") & (s["b"].tie_break == "none")].iloc[0].curtail_plan),
        float(s["b"][(s["b"].planner == "naive") & (s["b"].tie_break == "none")].iloc[0].curtail_real),
        float(s["c"][(s["c"].planner == "naive") & (s["c"].tie_break == "none")].iloc[0].curtail_plan),
        float(s["c"][(s["c"].planner == "naive") & (s["c"].tie_break == "none")].iloc[0].curtail_real),
    )

    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(md)
    print("wrote", OUT_MD, "and", OUT_PNG)
    for name, d in data.items():
        print("%s: B %.4f-%.4f (I_PI %.4f) | C %.4f-%.4f (I_PI %.4f)" % (
            name, d["b_min"], d["b_max"], d["b_ipi"], d["c_min"], d["c_max"], d["c_ipi"]))


if __name__ == "__main__":
    main()
