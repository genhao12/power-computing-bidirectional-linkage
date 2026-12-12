# 纯 5-IDC 论文资产汇总（IEEE 14 节点 × 5 计算中心 + IEEE 118 节点）

> 本报告由 `python code/v5idc_paper.py` 从 `results/v5idc/**`、`results/round3/case14_5idc/`、`results/round4/n1_scan/`（仅 5-IDC 行）与 IEEE 118 节点既有结果自动生成；生成时间 2026-12-12 15:27:51。全文仅含 5-IDC 与 IEEE 118 节点数据，不混入 3-IDC 结果。

> 锁定口径：默认求解器 + 单步 120 s 超时保护（default_guard120s）+ `min_migration`；开环策略 qaware 规划 -> 冻结任务 -> 真实限额 AC 执行；B-SSP 场景数 S=10；分片 6 进程 × 4 线程。

## 1. 5-IDC 确定性主结果与外部基线

| 指标 | A | B-Linear | B-AC | C |
|---|---|---|---|---|
| 主工况弃电 MWh | 55.4868 | 45.9814 | 1.0711 | 0.0000 |
| 压力工况弃电 MWh | 105.0508 | 105.3224 | 10.4401 | 5.5933 |
| 主工况 AC | ✓ | ✓ | ✓ | ✓ |
| 压力工况 AC | ✓ | ✓ | ✓ | ✓ |

共享收紧限额交叉检验（C ≤ A 单调性）：主工况 A 56.6919 → C 0.0001 MWh；压力工况 A 110.8862 → C 14.7357 MWh。

- **主工况**：B-TOU / B-Carbon-avg / B-Carbon-MEF 的 RT 弃电分别为 3.9369 / 0.0000 / 0.0000 MWh，交流可行性 ✓ / ✓ / ✗；MEF 均值 0.775 t/MWh（平均碳强度 0.505），MEF 计划峰值/均值 3.26（平均碳强度计划 2.51）。

- **压力工况**：B-TOU / B-Carbon-avg / B-Carbon-MEF 的 RT 弃电分别为 18.4101 / 3.6712 / 0.0000 MWh，交流可行性 ✓ / ✓ / ✗；MEF 均值 0.782 t/MWh（平均碳强度 0.505），MEF 计划峰值/均值 3.26（平均碳强度计划 2.46）。

**结论**：5-IDC 下 MEF 聚峰效应复现——仅碳信号（边际）驱动时计划功率峰值/均值显著高于平均碳强度信号，并在真实限额 AC 校核下不可行；分时电价与平均碳强度基线保持可行。

## 2. WP1 主线：预测误差、信息×灵活性分解

| NRMSE | A | B-Linear | B-AC | C-Rolling |
|---|---|---|---|---|
| 5% | 34.926 | 40.078 | 21.259 | 19.255 |
| 10% | 34.926 | 41.162 | 23.857 | 19.350 |
| 15% | 34.926 | 43.408 | 26.878 | 19.547 |

信息×灵活性分解（10% NRMSE，弃电 MWh）：$C_{err}$=19.350，$C_{perfect}$=19.808，EVPI=-0.458，冻结代价=$B_{AC}-C_{err}$=4.507；C-perfect 14 窗口，AC 不可行 0。

B-AC 相对 C-Rolling 的弃电配对差：均值 2.005 MWh（95% CI [0.744, 3.480]，Wilcoxon p=1.29e-05，42 配对）。

**需要如实报告的边界**：WP1 的 126 个样本中，A / B-Linear / B-AC / C-Rolling 的真实限额 AC 不可行次数分别为 18 / 1 / 0 / 1；另有 3/14 个窗口出现 $C_{err}<C_{perfect}$（负 EVPI），来自 AC 反馈路径噪声，故 EVPI 的符号与小样本窗口结论需谨慎。

## 3. WP1 6 组合稳健性与论文措辞边界

B-AC−C 弃电差在部分组合下方向/显著性不稳定：论文措辞需限定为“默认口径（min_migration+default_guard120s）下的显著差异”

| 组合 | B-AC−C 均值 MWh | 95% CI | p |
|---|---|---|---|
| max_migration / barrier | -0.140 | [-3.912, 3.185] | 0.709 |
| max_migration / default_guard120s | 2.724 | [0.753, 4.942] | 0.0684 |
| min_migration / barrier | 4.379 | [1.907, 7.229] | 1.5e-05 |
| min_migration / default_guard120s | 4.507 | [1.951, 7.481] | 1.66e-05 |
| none / barrier | 4.379 | [1.907, 7.229] | 1.5e-05 |
| none / default_guard120s | 4.507 | [1.951, 7.481] | 1.66e-05 |

## 4. 非高斯爬坡误差与 B-SSP

| 误差模型/基线 | 策略 | 均值 MWh | 中位 | IQR |
|---|---|---|---|---|
| Gaussian AR(1) | A | 34.926 | 1.704 | 42.313 |
| Gaussian AR(1) | B-Linear | 41.550 | 3.115 | 34.335 |
| Gaussian AR(1) | B-AC | 23.998 | 0.000 | 16.393 |
| Gaussian AR(1) | C-Rolling | 19.384 | 0.000 | 1.270 |
| Heavy-tail ramp | A | 34.926 | 1.704 | 42.313 |
| Heavy-tail ramp | B-AC | 25.344 | 0.865 | 21.101 |
| Heavy-tail ramp | C-Rolling | 19.252 | 0.000 | 1.218 |
| B-SSP (S=10) | A | 34.926 | 1.704 | 42.313 |
| B-SSP (S=10) | B-AC | 23.857 | 0.000 | 19.876 |
| B-SSP (S=10) | C-Rolling | 19.350 | 0.000 | 1.271 |
| B-SSP (S=10) | B-SSP | 16.485 | 0.000 | 1.663 |

B-SSP−B-AC 配对差：均值 -7.372 MWh（95% CI [-13.835, -2.760]，p=4.33e-05）。

B-SSP−C 配对差：均值 -2.865 MWh（95% CI [-8.748, 0.556]，p=0.735）。

**B-SSP 的执行边界**：开环 B-SSP 规划显著降低相对 B-AC 的弃电（−7.372 MWh，p<1e-4），但相对 C-Rolling 不显著（p=0.735）；且其冻结计划在真实限额下执行时 AC 不可行 18/42 次（B-AC 0/42、C-Rolling 0/42），说明两阶段开环方案不能替代闭环 AC 反馈，论文中只能作为“信息价值上界/开环对照”，不能作为推荐策略。

## 5. 储能、动态 PUE、基础负荷与敏感性

储能等效：无储能 C 弃电 0.0000 MWh；补测 160/220/240/260 MWh（A）与 140 MWh（B-Linear）后，按 <=1e-4 MWh 残差判定的等效零弃电容量 **A ≈ 260.00 MWh、B-Linear ≈ 140.00 MWh**（线性插值）。

动态 PUE(t)（均值精确 1.250000，区间 [1.15, 1.38]）主工况弃电 A 54.532 / B-Linear 69.212 / C 0.0000 MWh；不可行案例：main/B-AC；stress/A；stress/B-Linear。

| 维度 | A | B-Linear | B-AC | C |
|---|---|---|---|---|
| branch_limit_scale | 34.85–146.85 | 17.18–148.94 | 0.00–32.58 | 0.00–24.76 |
| migratable_share | 55.49–55.49 | 42.78–45.98 | 1.02–1.09 | 0.00–0.00 |
| deadline_slack_h | 55.49–55.49 | 45.98–54.93 | 1.07–2.54 | 0.00–0.00 |
| re_penetration_scale | 0.88–192.52 | 0.00–152.32 | 0.00–59.77 | 0.00–60.26 |

## 6. N-1 静态安全与 IEEE 118 节点

5-IDC N-1（8 案例）：交流不收敛率 0%、电压越限 0%，热稳定越限率 >100% 为 66.67–78.07%，最严重负载率 1.8680。

IEEE 118 节点：原生主/压四策略弃电 0.000–4.450 MWh；scenario118_highRE 弃电 1177.333–1178.312 MWh；共享限额交叉检验见总表。

## 7. 复核与图件

全量复核：`results/v5idc/verify_v5idc.json`，2049/2049 项通过，all_ok=True（容差 ≤1e-4；含独立抽样重跑、场景重建、统计复算、AC 重放与冻结区零改动）。

正文图件（双栏 7.1 in；矢量 PDF fonttype=42 + 600 dpi PNG）：

| 图 | 文件 |
|---|---|
| Fig. 1 | report/figures_v5idc/fig_1_5idc_overview.{pdf,png} |
| Fig. 2 | report/figures_v5idc/fig_2_5idc_spatiotemporal.{pdf,png} |
| Fig. 3 | report/figures_v5idc/fig_3_5idc_ac_mechanism.{pdf,png} |
| Fig. 4 | report/figures_v5idc/fig_4_5idc_wp1_ssp.{pdf,png} |
| Fig. 5 | report/figures_v5idc/fig_5_5idc_ees_pue_sens.{pdf,png} |
| Fig. 6 | report/figures_v5idc/fig_6_5idc_mef_peaking.{pdf,png} |

论文表格：`report/paper_tables_5idc.tex`（13 张）；数字索引：`report/paper_numbers_5idc.json`（244 个指标）。

