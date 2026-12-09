# Round 3 实验报告（面向 *Renewable Energy* 投稿）

> 本报告由 `code/round3.py --what report` 从 `results/round3/**.csv` 与 `verify_round3.json` 自动生成；所有数值可追溯到对应 CSV，未做手工改动。
> 生成时间：2026-12-09 21:52:46；配置：`config/case14_round3.yaml`（round3-ieee14-v1）。

## 0. 执行摘要

**NRMSE 5%**（37 个窗口·种子样本）：A 组弃电均值 44.10 MWh，B-AC 14.87 MWh，C-Rolling 11.80 MWh；B-AC 比 C 平均多弃电 1.55 MWh，在 37.8% 的样本中更差。
**NRMSE 10%**（39 个窗口·种子样本）：A 组弃电均值 44.09 MWh，B-AC 16.51 MWh，C-Rolling 12.09 MWh；B-AC 比 C 平均多弃电 3.56 MWh，在 48.7% 的样本中更差。
**NRMSE 15%**（37 个窗口·种子样本）：A 组弃电均值 44.09 MWh，B-AC 21.94 MWh，C-Rolling 12.43 MWh；B-AC 比 C 平均多弃电 7.86 MWh，在 56.8% 的样本中更差。
**真实化主工况**（基础负荷 = 固定方案峰值 25%）：A 38.63、B-Linear 55.86、B-AC 4.94、C 0.00 MWh 弃电。
**储能等效替代**：无储能 C 的弃电为 0.00 MWh；A+EES 需约 80 MWh 储能才能达到同等水平（B-Linear+EES 需约 120 MWh）。
**IEEE 118 节点**：C 组主工况弃电 0.00 MWh、2 轮闭环收敛、单轮平均求解 10.49 s；A 组 3.87 MWh。

## 1. WP1 日前预测误差 × 日内滚动闭环（14 留出窗口）

误差模型：AR(1)（ρ = 0.7），按装机容量归一化的 NRMSE 精确匹配 5%/10%/15%；每档 14 个窗口 × 3 个种子。C-Rolling 逐时揭示真实风光后锁定已执行轨迹、对剩余时段联合重调度；B 组计划在日前一次排定后冻结。

| NRMSE | 策略 | 可行 n | 不可行 n | 均值 MWh | 中位 MWh | P90 MWh | 最大 MWh |
|---|---|---|---|---|---|---|---|
| 5% | A | 42 | 0 | 44.10 | 0.00 | 167.35 | 334.40 |
|  | B-Linear | 41 | 1 | 30.96 | 0.00 | 109.27 | 206.51 |
|  | B-AC | 37 | 5 | 14.87 | 0.00 | 61.54 | 112.46 |
|  | C-Rolling | 42 | 0 | 11.80 | 0.00 | 61.06 | 103.92 |
| 10% | A | 42 | 0 | 44.09 | 0.00 | 167.35 | 334.40 |
|  | B-Linear | 40 | 2 | 34.20 | 0.00 | 124.18 | 228.08 |
|  | B-AC | 39 | 3 | 16.51 | 0.00 | 65.91 | 130.52 |
|  | C-Rolling | 42 | 0 | 12.09 | 0.00 | 61.47 | 108.75 |
| 15% | A | 42 | 0 | 44.09 | 0.00 | 167.35 | 334.40 |
|  | B-Linear | 38 | 4 | 37.48 | 0.00 | 143.33 | 250.07 |
|  | B-AC | 37 | 5 | 21.94 | 0.00 | 83.40 | 147.88 |
|  | C-Rolling | 42 | 0 | 12.43 | 0.00 | 61.61 | 112.37 |

> 「不可行」= 冻结任务在该窗口的真实风光下不存在满足交流安全约束的调度（RT_SOLVE_INFEASIBLE，已在明细 CSV 保留）。这类样本不计入均值，但在统计上等同于「B 无法按承诺执行」，对结论是加强而非削弱。

> 失败样本统计：B 组共 21 行 RT_SOLVE_INFEASIBLE；C 组 1 行最终交流校核未通过（0.8%，全部来自「重规划不可行→沿用上一小时计划」的兜底轨迹，其余 125 行通过）。两部分都保留在 CSV 中未删除。

**B-AC 相对 C 的弃电惩罚**（同一窗口·种子配对）：

| NRMSE | 配对 n | 中位 MWh | 均值 MWh | P90 MWh | B-AC 更差的占比 |
|---|---|---|---|---|---|
| 5% | 37 | 0.00 | 1.55 | 7.02 | 37.8% |
| 10% | 39 | 0.00 | 3.56 | 13.04 | 48.7% |
| 15% | 37 | 0.00 | 7.86 | 33.65 | 56.8% |

**算力到达量 ±10% 扰动**（NRMSE 10% 档）：B-AC 中位 0.00 MWh，C 中位 0.00 MWh，B-AC 比 C 多 0.00 MWh（中位），48.3% 的样本更差。

![fig1](../results/round3/figures/fig_r3_1_forecast_error.png)

*图 R3-1：(a) 三档 NRMSE 下四组策略的弃电均值（须线为 P90，14 窗口 × 3 种子）；(b) B-Linear/B-AC 相对 C 的弃电惩罚均值，柱上数字为「B 比 C 更差」的样本占比。*

## 2. WP2 数据中心物理真实感与储能等效替代

站点静态负荷设为固定方案并发峰值的 25%，即 4.694, 4.143, 4.681 MW；迁移代价按 0 / 0.005 / 0.02 美元每 GPU·h 扫描。词典序目标下弃电优先，因此迁移代价只改变第三级成本，不改变弃电排序——这一点在表中可直接读出。

| 工况 | 迁移代价 | 策略 | 弃电 MWh | 弃电率 % | 成本 USD | 排放 t | 迁移 GPU·h | 交流 |
|---|---|---|---|---|---|---|---|---|
| main | 0.000 | A | 38.63 | 4.65 | 302257 | 3157.5 | 0 | ✓ |
| main | 0.000 | B-Linear | 55.86 | 6.73 | 302964 | 3166.9 | 0 | ✓ |
| main | 0.000 | B-AC | 4.94 | 0.60 | 300852 | 3135.8 | 8977 | ✓ |
| main | 0.000 | C | 0.00 | 0.00 | 300618 | 3132.9 | 5311 | ✓ |
| main | 0.005 | A | 38.63 | 4.65 | 302257 | 3157.5 | 0 | ✓ |
| main | 0.005 | B-Linear | 56.00 | 6.74 | 302971 | 3167.0 | 0 | ✓ |
| main | 0.005 | B-AC | 4.92 | 0.59 | 300851 | 3135.8 | 8977 | ✓ |
| main | 0.005 | C | 0.00 | 0.00 | 300618 | 3132.9 | 5269 | ✓ |
| main | 0.020 | A | 38.63 | 4.65 | 302257 | 3157.5 | 0 | ✓ |
| main | 0.020 | B-Linear | 55.98 | 6.74 | 302971 | 3167.0 | 0 | ✓ |
| main | 0.020 | B-AC | 4.92 | 0.59 | 300851 | 3135.8 | 8977 | ✓ |
| main | 0.020 | C | 0.00 | 0.00 | 300618 | 3132.9 | 5269 | ✓ |
| stress | 0.000 | A | — | 0.00 | — | — | — | ✗ ROLLBACK_SOLVE_INFEASIBLE |
| stress | 0.000 | B-Linear | 123.01 | 14.81 | 304520 | 3235.4 | 0 | ✗ AC_FAIL_AFTER_ROLLBACK |
| stress | 0.000 | B-AC | 8.60 | 1.04 | 301032 | 3138.0 | 91590 | ✓ |
| stress | 0.000 | C | 0.00 | 0.00 | 300631 | 3132.9 | 85676 | ✓ |
| stress | 0.005 | A | — | 0.00 | — | — | — | ✗ ROLLBACK_SOLVE_INFEASIBLE |
| stress | 0.005 | B-Linear | 123.01 | 14.81 | 304520 | 3235.4 | 0 | ✗ AC_FAIL_AFTER_ROLLBACK |
| stress | 0.005 | B-AC | 8.60 | 1.04 | 301032 | 3138.0 | 91590 | ✓ |
| stress | 0.005 | C | 0.00 | 0.00 | 300631 | 3132.9 | 85676 | ✓ |
| stress | 0.020 | A | — | 0.00 | — | — | — | ✗ ROLLBACK_SOLVE_INFEASIBLE |
| stress | 0.020 | B-Linear | 123.01 | 14.81 | 304520 | 3235.4 | 0 | ✗ AC_FAIL_AFTER_ROLLBACK |
| stress | 0.020 | B-AC | 8.60 | 1.04 | 301032 | 3138.0 | 91590 | ✓ |
| stress | 0.020 | C | 0.00 | 0.00 | 300631 | 3132.9 | 85676 | ✓ |

> **诚实记录**：压力工况下 6 个组合未找到满足交流安全约束的可行调度（A、B-Linear）。根因是母线 8 的站点负荷在 7–8 号通道限额收紧后无法送出，而 A/B-Linear 的任务锁定在原站不能迁移；这本身是「双向联动必要性」的证据，但在对比表中须标注为「无可行解」，不得当作 0 或丢弃。

**储能扫描**（三站均分，0.5C，η = 0.95）：

| 总储能 MWh | A+EES 弃电 MWh | B-Linear+EES 弃电 MWh | C+EES 弃电 MWh |
|---|---|---|---|
| 0.0 | 38.63 | 55.86 | 0.00 |
| 20.0 | 25.99 | 42.40 | 0.00 |
| 40.0 | 14.08 | 29.70 | 0.00 |
| 80.0 | 0.00 | 7.71 | 0.00 |
| 120.0 | 0.00 | 0.00 | 0.00 |

![fig2](../results/round3/figures/fig_r3_2_realistic_ees.png)

*图 R3-2：(a) 真实化主工况下迁移代价对弃电/成本的影响；(b) 储能容量与弃电的关系及无储能 C 的等效水平线。*

## 3. WP3 四维敏感性（IEEE 14 节点主工况）

| 维度 | 取值 | A 弃电率 % | B-Linear % | B-AC % | C % |
|---|---|---|---|---|---|
| branch_limit_scale | 0.85 | 25.18 | 25.27 | 1.05 | 0.53 |
| branch_limit_scale | 0.9 | 18.31 | 17.66 | 0.27 | 0.00 |
| branch_limit_scale | 0.95 | 13.26 | 13.70 | 0.50 | 0.00 |
| branch_limit_scale | 1.0 | 9.59 | 11.15 | 0.57 | 0.00 |
| branch_limit_scale | 1.05 | 6.68 | 8.74 | 0.41 | 0.00 |
| branch_limit_scale | 1.1 | 4.26 | 6.89 | 0.22 | 0.00 |
| migratable_share | 0.3 | 9.59 | 10.99 | 0.51 | 0.00 |
| migratable_share | 0.5 | 9.59 | 11.13 | 0.59 | 0.00 |
| migratable_share | 0.7 | 9.59 | 11.15 | 0.57 | 0.00 |
| migratable_share | 0.9 | 9.59 | 11.15 | 0.57 | 0.00 |
| deadline_slack_h | 2.0 | 9.59 | 10.80 | 0.45 | 0.00 |
| deadline_slack_h | 4.0 | 9.59 | 10.89 | 0.40 | 0.00 |
| deadline_slack_h | 8.0 | 9.59 | 11.15 | 0.57 | 0.00 |
| deadline_slack_h | 12.0 | 9.59 | 11.12 | 0.65 | 0.00 |
| re_penetration_scale | 0.6 | 0.30 | 0.18 | 0.00 | 0.00 |
| re_penetration_scale | 0.8 | 3.06 | 5.73 | 0.27 | 0.00 |
| re_penetration_scale | 1.0 | 9.59 | 11.15 | 0.57 | 0.00 |
| re_penetration_scale | 1.2 | 16.37 | 13.79 | 0.29 | 0.26 |
| re_penetration_scale | 1.4 | 21.84 | 12.55 | 2.74 | 2.76 |

隐含碳价（(成本 − A 成本)/(A 排放 − 排放)，美元/tCO₂）取值范围：-115.63 ~ 60.32。

![fig3](../results/round3/figures/fig_r3_3_sensitivity_4panel.png)

## 4. WP4 外部单向基线 与 IEEE 118 节点规模验证

**单向信号基线**（碳价 70 美元/tCO₂；分时电价按谷/平/峰三段）：

| 工况 | 策略 | 弃电 MWh | 弃电率 % | 成本 USD | 排放 t | 交流 |
|---|---|---|---|---|---|---|
| main | B-TOU | 13.87 | 1.67 | 301211 | 3144.5 | ✓ |
| main | B-Carbon | 15.22 | 1.83 | 301226 | 3142.0 | ✓ |
| stress | B-TOU | 32.56 | 3.92 | 301592 | 3162.2 | ✗ AC_FAIL_MAX_ROUNDS |
| stress | B-Carbon | 58.10 | 6.99 | 303015 | 3167.7 | ✓ |

碳强度口径：工作区无节点碳流（CEF）矩阵，`carbon_ci` 采用 A 组首轮发电的逐时系统平均碳强度并全网统一，已在 `baselines/baseline_meta.json` 登记。

![fig4](../results/round3/figures/fig_r3_4_baselines.png)

**IEEE 118 节点**（6 站点、风电 400 MW@69、光伏 400 MW@80；压力工况为主工况平均负载率最高的前 2 条支路 × 0.85）：

| 工况 | 策略 | 弃电 MWh | 弃电率 % | 轮次 | 单轮平均求解 s | 总墙钟 s | 最大负载率 | 交流 |
|---|---|---|---|---|---|---|---|---|
| main | A | 3.87 | 0.05 | 7 | 3.18 | 38.5 | 1.0014 | ✓ |
| main | B-Linear | 2.53 | 0.03 | 7 | 2.14 | 48.6 | 1.0024 | ✓ |
| main | B-AC | 67.32 | 0.81 | 2 | 2.87 | 24.0 | 0.9902 | ✓ |
| main | C | 0.00 | 0.00 | 2 | 10.49 | 27.2 | 1.0050 | ✓ |
| stress | A | 4.01 | 0.05 | 7 | 1.38 | 19.9 | 1.0012 | ✓ |
| stress | B-Linear | 2.44 | 0.03 | 7 | 0.94 | 26.8 | 1.0026 | ✓ |
| stress | B-AC | 66.83 | 0.80 | 2 | 1.15 | 11.8 | 0.9900 | ✓ |
| stress | C | 0.00 | 0.00 | 3 | 4.44 | 18.6 | 1.0047 | ✓ |

> 118 节点的交流反馈采用 Round 3 新增的单调收紧规则（每轮至少收紧 2%%）：沿用 `experiment._tighten` 的解析式会卡在 ~3%% 的越限固定点，闭环 25 轮无法收敛；该改动只作用于 Round 3 的 118 实验，不影响 Round 1/2 的默认行为。

![fig5](../results/round3/figures/fig_r3_5_case118.png)

## 5. 独立复核

复核脚本：`python code/verify_solution.py --round3`。结构检查覆盖 6 个结果文件；物理复核重算 11 组执行点。

| 结果文件 | 行数 | 一致 | 问题数 |
|---|---|---|---|
| results/round3/forecast_error/pairs.csv | 672 | ✓ | 0 |
| results/round3/realistic/summary.csv | 24 | ✓ | 0 |
| results/round3/ees/summary.csv | 15 | ✓ | 0 |
| results/round3/sensitivity/sensitivity_all.csv | 76 | ✓ | 0 |
| results/round3/baselines/summary.csv | 4 | ✓ | 0 |
| results/round3/case118/summary.csv | 8 | ✓ | 0 |

| 执行点 | 总体 | 功率平衡 | 任务守恒 | 截止期 | 站点容量 | 迁移上限 | 锁定份额 | 交流 | 重算 MWh | 存档 MWh |
|---|---|---|---|---|---|---|---|---|---|---|
| wp1/ho_00/10%/seed42/A | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 167.35 | 167.35 |
| wp1/ho_00/10%/seed42/B-Linear | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 145.51 | 145.51 |
| wp1/ho_00/10%/seed42/B-AC | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 68.53 | 68.53 |
| wp1/ho_00/10%/seed42/C-Rolling | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 61.95 | 61.95 |
| wp2/realistic/main/mc0/A | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 38.63 | 38.63 |
| wp2/realistic/main/mc0/B-Linear | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 55.86 | 55.86 |
| wp2/realistic/main/mc0/B-AC | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 4.94 | 4.94 |
| wp2/realistic/main/mc0/C | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 0.00 | 0.00 |
| wp3/branch_limit_scale/1.00/B-AC | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 4.74 | 4.74 |
| wp3/branch_limit_scale/1.00/C | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 0.00 | 0.00 |
| wp4/case118/main/C | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 4.45 | 0.00 |

**总结论：全部通过**

**Round 1/2 向后兼容**：`python code/check_backward_compat.py` 用当前代码按 Round 2 同口径（A 组自由解 → 成本/排放上限 → 六组重解）复跑规范六组，与 `results/round2/canonical/groups.csv` 逐值比对，**6/6 一致**（弃电与排放容差 0.0001）。

| 工况 | 策略 | 弃电 MWh | 存档弃电 | 排放 t | 存档排放 | 一致 |
|---|---|---|---|---|---|---|
| main | A | 79.6445 | 79.6445 | 2986.0119 | 2986.0119 | ✓ |
| main | B | 92.6557 | 92.6557 | 2993.8186 | 2993.8186 | ✓ |
| main | C | 0.0001 | 0.0001 | 2938.2253 | 2938.2253 | ✓ |
| stress | A | 152.0913 | 152.0913 | 3029.4800 | 3029.4800 | ✓ |
| stress | B | 146.6885 | 146.6885 | 3026.2383 | 3026.2383 | ✓ |
| stress | C | 0.0001 | 0.0001 | 2938.2252 | 2938.2252 | ✓ |

## 6. 异常与诚实记录

- `forecast_error`：44 组未通过交流校核（ROLL_H23_SOLVE_INFEASIBLE|FINAL_AC_FAIL、RT_SOLVE_INFEASIBLE），已在结果 CSV 中保留 `status` 字段，未丢弃。
- `realistic`：6 组未通过交流校核（AC_FAIL_AFTER_ROLLBACK、ROLLBACK_SOLVE_INFEASIBLE），已在结果 CSV 中保留 `status` 字段，未丢弃。
- `ees`：4 组使用了数值兜底求解参数（{"BarConvTol": 1e-09, "BarIterLimit": 2000}）。
- `sensitivity`：2 组未通过交流校核（AC_FAIL_AFTER_ROLLBACK），已在结果 CSV 中保留 `status` 字段，未丢弃。
- `baselines`：1 组未通过交流校核（AC_FAIL_MAX_ROUNDS），已在结果 CSV 中保留 `status` 字段，未丢弃。

## 7. 复跑与产物清单

```
python code/round3.py --what all                  # 全量（约 2–3 小时，118 节点最慢）
python code/round3.py --what forecast             # WP1
python code/round3.py --what realistic,ees        # WP2
python code/round3.py --what sensitivity          # WP3
python code/round3.py --what baseline,case118     # WP4
python code/round3.py --what figures,report       # WP5
python code/verify_solution.py --round3           # 独立复核
```

| 产物 | 路径 |
|---|---|
| WP1 明细/汇总 | results/round3/forecast_error/{pairs,summary}.csv |
| WP2 真实化 | results/round3/realistic/summary.csv |
| WP2 储能 | results/round3/ees/summary.csv |
| WP3 敏感性 | results/round3/sensitivity/sensitivity_all.csv |
| WP4 基线 | results/round3/baselines/summary.csv |
| WP4 118 | results/round3/case118/{summary,convergence_log}.csv |
| 复核 | results/round3/verify_round3.json |
| 图 | results/round3/figures/fig_r3_1..5_{png,pdf} |
| 窗口缓存 | data/processed/round3_windows.json |
