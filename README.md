# 绿电消纳的电力—算力双向联动调控 · IEEE 14 节点实验（第一轮 + 第二轮）

本目录是对《绿电消纳的电力算力双向联动调控研究实施方案》与《AI 执行任务书》的
实际执行结果：**IEEE 14 节点、小时级、主工况与压力工况各跑 A/B/C 共六组**，并在
第二轮补齐了三个会被审稿人直接追问的对照实验。

工作区原有内容只有 论文/ 目录下的公开文献；**未发现 V7.0 v2 源码**，因此本轮是
按实施方案第 2 节重建的独立实现，见 docs/assumptions.md 第 1 节。

---

## 0. 一句话结论

> 单向灵活性（B）能不能兑现，取决于日前模型准不准；双向联动（C）把它变成
> **不依赖模型保真度的承诺**——同一批窗口里，C 的弃电对规划方式几乎不变
> （最大差 0.98 MWh），B 的弃电却可以差 108 MWh。

## 1. 主结果（第二轮口径：线性规划 + 稳定化并列规则）

| 工况 | A 固定任务 | B 单向灵活 | C 双向联动 | A−B | B−C |
|---|---|---|---|---|---|
| 主工况 | 79.64 MWh | 92.66 MWh | **0.00 MWh** | −13.01 | **92.66** |
| 压力工况 | 152.09 MWh | 146.69 MWh | **0.00 MWh** | 5.40 | **146.69** |

六组全部通过交流潮流校核，600/600 任务按期完成，独立复核（守恒、容量、迁移、
锁定份额、交流重算）全部通过。

> 注意 A−B 在主工况为负：**朴素规划下的 B 可能比不迁移更差**。这不是 bug，
> 而是本文的核心发现之一——见下一节。

## 2. 第二轮回答的三个问题

### 2.1 B−C 的差距是不是线性模型忽略无功造成的假象？

| 规划方式 | 主工况 A / B / C | 主工况 B−C | 压力工况 B−C |
|---|---|---|---|
| 线性（朴素） | 79.64 / 92.66 / 0.00 | 92.66 | 146.69 |
| AC 感知（无功折算） | 81.78 / 4.74 / 0.00 | **4.74** | **2.25** |
| 统一 5% 保守裕度 | 79.02 / 87.51 / 0.00 | 87.51 | — |

**结论**：是的，主要是模型的锅。把日前模型换成"扣掉无功后的有功限额"后，
B 的弃电从 92.66 掉到 4.74。而且**统一保守裕度无法替代**（B 仍有 87.51），
说明起作用的是无功的时空信息，不是单纯更保守。

### 2.2 结论会不会被某一天挑出来？（14 个留出窗口）

| 规划方式 | B−C 中位 | B−C 均值 | B−C 最大 | B 劣于 C | B 劣于 A |
|---|---|---|---|---|---|
| 线性 | 1.20 | 17.39 | 108.34 | 9/14 | 5/14 |
| AC 感知 | 0.00 | 0.12 | 1.71 | 1/14 | 0/14 |

**C 的规划不变性**：同一窗口下换规划方式，C 的弃电最大只差 0.98 MWh；
B 的最大差是 108.34 MWh。

### 2.3 B 的结果稳定吗？（三种并列最优规则）

| 并列规则 | A | B | C |
|---|---|---|---|
| 无（解算器自然顶点） | 84.00 | 68.89 | 0.00 |
| 最少迁移 | 79.64 | 92.66 | 0.00 |
| 最多迁移 | 79.64 | 61.91 | 0.00 |
| **极差** | **4.35** | **30.74** | **0.00** |

**结论**：B 不可承诺，C 稳定。A 有约 4 MWh 的实现相关波动（写论文时建议报区间）。

## 3. 容量扫描（关键支路 7-8 号）

| 限额系数 | A | B | C | B−C |
|---|---|---|---|---|
| 1.10 | 35.40 | 57.27 | 0.00 | 57.27 |
| 1.00 | 79.64 | 92.66 | 0.00 | 92.66 |
| 0.90 | 152.09 | 146.69 | 0.00 | 146.69 |
| 0.85 | 209.17 | 209.93 | 4.43 | 205.49 |

容量越紧，反馈越值钱；到 0.85 倍时连 C 也开始弃电。

## 3b. V7.0 官方实现（v70_lcc_v3）统一口径结果

任务书要求"优先复用已有代码"。V7.0 源码位于
R:\支撑绿电消纳的电-算-碳协同联动机制\v70_lcc_v3（v2 在 v70_lcc_v2，初版在 v70_lcc）。
**原交付里的 benchmark 臂没有碳预算（carbon_cap_status=not_applicable），与 linked 不可比**，
所以本轮用 v3 新增的 fixed_task_same_objective 臂重跑了同目标、同碳预算、同安全校核的三臂：

| 工况 | 策略 | 弃电 MWh | 弃电率 | 每 MWh 算力弃电 | 排放 t | 成本 CNY | 完成率 | 回退次数 |
|---|---|---|---|---|---|---|---|---|
| 主 | A 固定任务 | 51.33 | 1.78% | 0.0498 | 2896.5 | 176841 | 1.000 | 3 |
| 主 | B 无线路反馈 | 429.24 | 14.84% | 0.4559 | 3004.8（超预算） | 177955 | 1.000 | 20 |
| 主 | C 双向联动 | 19.91 | 0.69% | 0.0212 | 2879.9（合规） | 159241 | 1.000 | 1 |
| 压力 | A 固定任务 | 52.16 | 1.80% | 0.0693 | 2975.3 | 152479 | 1.000 | 3 |
| 压力 | B 无线路反馈 | 402.57 | 13.92% | 0.7425 | 3109.1（超预算） | 149046（含 SLA 161134） | 0.989 | 13 |
| 压力 | C 双向联动 | 138.38 | 4.79% | 0.2504 | 2975.2（合规） | 136499（含 SLA 142776） | 0.995 | 3 |

配对：主工况 A-B = −377.9、B-C = 409.3 MWh；压力工况 A-B = −350.4、B-C = 264.2 MWh。
**B 在两种工况下都是灾难性的**（20/13 次回退、回退弃掉 428.5/379.3 MWh 可再生、碳预算超 110.5/133.6 t），
与独立实现的"B 不可承诺"结论同向；C 在主工况最优，压力工况弃电高于 A 但成本与碳预算更优。

三个必须写进论文的口径提醒：
1. A 臂只能用 fixed_task_same_objective，不能用 benchmark（无碳预算）。
2. 三臂算力用电量不同（A 1030 vs C 941 MWh），弃电要同时报绝对值与每 MWh 算力弃电。
3. 压力工况 C 的回退弃了 97.7 MWh 可再生（A 仅 43.3），兜底顺序应改为"先降算力、再调电压、最后弃可再生"。

数据：results/v70_unified/six_groups.csv；报告：report/V70_UNIFIED.md；图：results/round2/figures/fig5_v70_unified.png。
复跑命令（输出目录须在 C:，R: 盘上 Gurobi 无法写日志）：

    cd "R:\支撑绿电消纳的电-算-碳协同联动机制"
    & "D:\Anaconda\python.exe" -m v70_lcc_v3.runner --config v70_lcc_v3\configs\base.json `
        --out "C:\Users\genhao\v70_unified\base" --run-id unified_base `
        --modes no_carbon_budget,fixed_task_same_objective,linked,no_line_feedback
    & "D:\Anaconda\python.exe" -m v70_lcc_v3.runner --config v70_lcc_v3\configs\stress.json --stress `
        --out "C:\Users\genhao\v70_unified\stress" --run-id unified_stress `
        --modes no_carbon_budget,fixed_task_same_objective,linked,no_line_feedback

## 4. 运行环境

| 项目 | 值 |
|---|---|
| 解释器 | D:\Anaconda\python.exe（Python 3.9.13） |
| 关键依赖 | gurobipy 10.0.1、numpy 1.24.4、pandas 2.3.3、scipy 1.11.4、PYPOWER 5.1.19、PyYAML 6.0 |
| 求解器 | Gurobi 10.0.1（节点许可证：D:\Programs\gurobi\win64\bin\gurobi.lic） |
| 自检 | python code/env_check.py → results/env_report.json |

## 5. 从零复跑

```
cd "R:\绿电消纳的电力-算力双向联动调控方法"

# (1) 环境与许可证自检
& "D:\Anaconda\python.exe" code\env_check.py

# (2) 下载公开数据（约 790 MB）并登记来源/哈希/许可证
& "D:\Anaconda\python.exe" code\download_data.py
tar -xzf data\raw\alibaba\pai_job_table.tar.gz      -C data\raw\alibaba\extracted
tar -xzf data\raw\alibaba\pai_task_table.tar.gz     -C data\raw\alibaba\extracted
tar -xzf data\raw\alibaba\pai_instance_table.tar.gz -C data\raw\alibaba\extracted

# (3) 预处理
cd code
& "D:\Anaconda\python.exe" profiles.py
& "D:\Anaconda\python.exe" make_daily_profiles.py
& "D:\Anaconda\python.exe" tasks.py

# (4) 冻结输入（含 AC 感知限额）
& "D:\Anaconda\python.exe" build_inputs.py

# (5) 第一轮：六组 + 独立复核 + 复跑检查
& "D:\Anaconda\python.exe" run_all.py --tag round1c
& "D:\Anaconda\python.exe" verify_solution.py results/run_round1c
& "D:\Anaconda\python.exe" rerun_check.py --ref results/run_round1c --scenario main --strategy B

# (6) 第二轮：对照、扫描、留出、多解
& "D:\Anaconda\python.exe" round2.py --what all

# (7) 图表与报告
& "D:\Anaconda\python.exe" figures.py
& "D:\Anaconda\python.exe" verify_solution.py results/round2/canonical
& "D:\Anaconda\python.exe" final_report.py     # -> report/ROUND2.md
```

## 6. 交付物

| 任务书要求 | 产物 |
|---|---|
| 可重跑命令与代码 | 本 README 第 5 节；code/*.py |
| 公开数据清单 | data/manifest.json、data/manifest.csv、docs/data_manifest.md |
| 逐组求解状态 | results/round2/canonical/groups.csv、results/run_round1c/summary.csv |
| 交流潮流校核日志 | results/round2/canonical/<工况>_<策略>_ac_flows.csv |
| B 与 C 的弃电差 | report/ROUND2.md、results/round2/*/pairs.*、docs/round1_results.md |
| 第二轮报告 | report/ROUND2.md（数据驱动生成） |
| 协议与变更说明 | docs/round2_method.md |
| 图表 | results/round2/figures/fig1-4.png |
| 独立复核 | results/round2/canonical/verification.json、results/run_round1c/verification.json |
| 复跑一致性 | results/rerun_check/rerun_report.json |
| 校准记录 | results/calibration/ |
| 假设与偏差 | docs/assumptions.md |

## 7. 代码结构

| 文件 | 作用 |
|---|---|
| code/env_check.py | 环境/依赖/Gurobi 许可证自检 |
| code/download_data.py | 公开数据下载与来源登记 |
| code/matpower_io.py | MATPOWER .m 解析与 pypower 交叉校验 |
| code/network.py | 基准交流潮流、支路限额标定、PTDF |
| code/profiles.py / make_daily_profiles.py | RTS-GMLC 风光 -> 小时容量因子（单日与全年） |
| code/tasks.py | Alibaba 轨迹 -> 可迁移批任务表（含窗口切分与机器映射） |
| code/build_inputs.py | 组装两个工况的冻结输入 |
| code/qaware.py | 由交流潮流折算 AC 感知的有功限额（对照实验） |
| code/model.py | 联合调度模型（词典序 + 稳定化并列规则） |
| code/accheck.py | 最终执行点的完整交流潮流校核 |
| code/experiment.py | A/B/C 闭环：校核 -> 越界反馈 -> 重调度 -> 回退 |
| code/run_all.py | 第一轮六组编排 |
| code/round2.py | 第二轮四类实验编排 |
| code/calibrate.py | 校准记录 |
| code/verify_solution.py | 独立复核 |
| code/rerun_check.py | 冻结配置复跑一致性 |
| code/figures.py / final_report.py / gen_docs.py | 图表与文档生成 |

## 8. 阻塞项与已知局限

1. **ERA5 不可下载**：本机无 CDS 账号与 API token，风光改用 RTS-GMLC 公开实时出力，
   已逐项登记；补齐凭据后可原接口替换。
2. **V7.0 v2 源码缺失**：本轮为独立实现并已标注。
3. **RTS-GMLC 未声明许可证**：仅作研究复现，对外发布派生数据前需确认。
4. **样本量有限**：留出验证是 14 个（轨迹窗口, 风光日）配对样本，且风光只来自
   同一个 RTS-GMLC 年份；四季度统计区间、预测误差与滚动决策属后续批次。
5. **14 节点是机理验证网架**：燃料映射、站点位置、机队缩放均为登记假设。
6. **A 组有约 4 MWh 的实现相关波动**：来自并列最优解，写论文建议报区间。

## 9. 仓库说明（对外发布口径）

本仓库是研究工作区的公开镜像，收录**代码、配置、冻结输入、算例结果与过程文档**
（约 593 个文件、42 MB），用于复现与审阅。以下内容按体积与版权口径不入库，
可按第 5 节重新生成：

| 未入库内容 | 体积 | 原因 | 获取方式 |
|---|---|---|---|
| `data/raw/alibaba/` | 约 2.9 GB | 单文件超过 GitHub 100 MB 上限 | `python code/download_data.py`，再解压三个 `tar.gz` 到 `extracted/` |
| `论文/` | 约 65 MB | 第三方文献 PDF，版权原因 | 按 `data/manifest.json` 与 `results/lit/key_papers.csv` 登记的 DOI/链接自行获取 |
| `results/lit/txt/` | 0.6 MB | 上述 PDF 的全文抽取，版权原因 | 同上 |
| `code/__pycache__/` | — | 本地缓存 | 运行期自动生成 |

`data/raw/rts_gmlc/`（13 MB 风光实时出力）与 `data/raw/matpower/`（case14 / case118）
体量小且为公开数据，保留在库内：不下载 Alibaba 轨迹也能复现风光序列与网架基准。

## 10. 第三轮（Round 3）：预测误差闭环、数据中心真实化与规模验证

第三轮针对审稿人最可能提出的四类质疑新增实验，**不改动第一/二轮的任何冻结结果**
（`config/case14.yaml`、`results/round1c/`、`results/round2/` 保持原样）。完整数据驱动报告见
[`report/ROUND3.md`](report/ROUND3.md)，机器可读汇总见 `results/round3/round3_summary.json`。

### 10.1 新增内容

| 内容 | 产物 |
|---|---|
| 日前预测误差 × 日内滚动闭环（WP1） | `code/rolling.py`、`results/round3/forecast_error/{pairs,summary,summary_dual_basis}.csv` |
| 真实化（25% 基础负荷 + 迁移代价）与储能等效（WP2） | `config/case14_round3.yaml`、`results/round3/{realistic,ees}/summary.csv` |
| 四维单因素敏感性（WP3） | `results/round3/sensitivity/sensitivity_all.csv` |
| 外部单向基线 + IEEE 118 节点（WP4） | `results/round3/{baselines,case118}/summary.csv` |
| 图（300 dpi PNG + 矢量 PDF） | `results/round3/figures/fig_r3_1..5_{png,pdf}` |
| 论文表格与数字索引 | `code/export_paper_assets.py` → `report/paper_tables.tex`、`report/paper_numbers.json` |
| 独立复核 | `python code/verify_solution.py --round3` → `results/round3/verify_round3.json` |
| Round 1/2 向后兼容自检 | `python code/check_backward_compat.py` → `results/round3/backward_compat_r2.json` |
| 复跑命令 | `python code/round3.py --what all`（WP1 可用 `--shard i/3` 并行后 `--what merge-shards,dual-basis`） |

**求解器路径锁定**：`config/case14_round3.yaml` 新增 `solver` 节（`method: 2` = Barrier、
`seed: 42`），由 `code/model.py:resolve_solver_params` 解析并作用于 WP1 滚动闭环的每次
历史重调度；`config/case14.yaml` 无此节，解析结果为 `None`，第一/二轮结果不受影响。
所用参数写入 `results/round3/round3_summary.json` 的 `solver` 字段。

风/光预测误差用 AR(1)（ρ=0.7）生成并按装机容量精确匹配 NRMSE 5%/10%/15%；
C-Rolling 逐时揭示真实风光、锁定已执行轨迹并对剩余时段联合重调度。

### 10.2 关键结果（由 `python code/round3.py --what report` 从结果文件自动同步）

<!-- ROUND3:AUTO:BEGIN -->
**复核状态**：`verify_solution.py --round3` 11/11 执行点通过（8 个结果文件逐行一致）；`check_backward_compat.py` Round 2 六组 6/6 逐值一致（容差 0.0001）。

**WP1（14 留出窗口 × 3 种子 × 3 档误差，锁定求解路径）**：弃电均值（MWh/日）

| NRMSE | A（任务锁定） | B-Linear | B-AC | C（双向滚动） | B-AC 比 C 更差占比 |
|---|---|---|---|---|---|
| 5% | 44.10 | 30.46 | 13.33 | 11.71 | 52.4% |
| 10% | 44.10 | 32.44 | 15.88 | 12.03 | 54.8% |
| 15% | 44.10 | 34.75 | 19.66 | 12.35 | 50.0% |

本批 RT AC-Feasible Rate 最低 100%（每档 42/42 样本四组均可执行），共同可行子集等于全集。预测误差越大，单向 AC 感知规划的收益衰减越快，而双向滚动闭环基本持平。

**信息 × 灵活性分解**（完美预测 Oracle）：C-perfect 均值 11.97 MWh/日；EVPI（5%/10%/15%）= -0.26 / 0.06 / 0.38 MWh，冻结代价 = 1.62 / 3.86 / 7.31 MWh，总差距 = 1.37 / 3.91 / 7.69 MWh。

**配对统计**：B-AC − C 全样本均值 4.26 MWh（95% CI [2.70, 6.01]，Wilcoxon p=0.0000，n≠0=68）；C-Rolling − C-perfect 均值 0.06 MWh（95% CI [-0.15, 0.28]，p=0.0990，不显著）——滚动闭环已基本达到完美信息基准，收益主要来自灵活性而非预测精度。

**WP2（真实化 + 储能）**：主工况弃电 A 38.63 / B-Linear 55.86 / B-AC 4.86 / C 0.00 MWh；压力工况 A —（×） / B-Linear 123.01（×） / B-AC 8.45 / C 0.00 MWh（× 表示无交流可行调度）。

储能等效：无储能 C 弃电 0.00 MWh；要让 A 达到同等水平需约 **80 MWh** 站内储能（B-Linear 约 120 MWh）。迁移代价在词典序目标下只改变第三级成本、不改变弃电排序。

**B-AC 口径统一**：Round 2 旧口径（qaware 规划+执行）与新口径（qaware 规划+真实限额执行）的弃电差为 -0.09（主）/ -0.04（压）MWh，不改变定性结论；全文统一采用新口径。

**共享限额协议**：14 与 118 节点、主与压力工况下，四组策略在同一套收紧限额下比较，C ≤ A 全部成立（是）；14 节点共享限额下 C 仍为 0.0001 MWh。

**稳健性（WP2，3 tie-break × 2 求解器）**：B-AC 弃电区间 [0.00, 8.45] MWh、C 区间 [0.00, 0.00] MWh；区间主要来自并列规则，论文以 min_migration 为主口径并报告区间。

**稳健性（WP1 10% 子集，6 种组合）**：配对差区间 [-0.71, 4.03] MWh。仅 `min_migration` 主口径下显著为正（+3.90 MWh，p<1e-4）；`none`/`max_migration` 下不显著甚至可为负——**B-AC 相对 C 的劣势依赖并列规则**，正文须声明主口径并同时给出区间；C 相对 A 的优势在所有组合下成立。可行性方面：主口径下两者均 42/42 可行，6 组合中 B-AC 不可行 0–1 例、C 不可行 0–7 例——**可行性优势不属于 C**，不应写成 C 更可执行。

**WP3（四维敏感性）**：关键支路限额 0.85 倍时 A 弃电率 25.2%、C 0.5%；风光渗透率 1.4 倍时 A 弃电 253.97 MWh、C 32.10 MWh。

**WP4（外部基线）**：main/B-TOU 13.87 MWh、main/B-Carbon 15.22 MWh、stress/B-TOU 32.56 MWh（×）、stress/B-Carbon 58.10 MWh；C 在同等口径下为 0.00 MWh。

**IEEE 118 节点**（6 站点、800 MW 风光；各策略独立交流反馈闭环）：弃电 MWh（闭环轮次）

| 工况 | A | B-Linear | B-AC | C |
|---|---|---|---|---|
| main | 3.78（7 轮） | 2.77（7 轮） | 2.70（7 轮） | 4.45（9 轮） |
| stress | 3.92（7 轮） | 2.60（7 轮） | 2.59（7 轮） | 0.00（3 轮） |

**IEEE 118 高比例风光变体（×1.50：600+600 MW，独立登记）**：A 组弃电率 9.46%；四组弃电 1177.3–1178.3 MWh（极差 0.98 MWh），共享限额下同为 1186.10 MWh——弃电由网架外送通道决定，灵活性收益不随规模出现（算力负荷占比 4.0%，14 节点真实化工况 13.2%）。

**5-IDC 空间站点扩展（独立登记）**：站点 `[8,3,9,4,14]`（新增 Bus 4 枢纽 / Bus 14 低压末端）；作业集、总容量（≈90115 GPU·h）与 25% 静态基础负荷（13.5174 MW）与 3-IDC 守恒，仅按固定种子 168359 重分配站点。主工况弃电 A 55.49 / B-Linear 45.98 / B-AC 1.07 / C 0.00 MWh；压力工况 A 105.05 / B-Linear 105.32 / B-AC 10.44 / C 5.59 MWh（全部交流可行；压力工况 C 仍有残余弃电，是弱末端 Bus 14 + 支路 14 限额的真实约束）。

**5-IDC 共享限额交叉检验**：main A=56.69 / C=0.00（C≤A 成立）；stress A=110.89 / C=14.74（C≤A 成立）；结果已并入 `results/round3/shared_limit_all.csv`（grid=ieee14_5idc）。

**5-IDC 的 WP1 10% 子集（可选）**：按预算条款跳过（`ho_00` 试算平均 42 s/样本，外推 42 样本约 29.4 分钟 > 20 分钟预算，且默认求解器出现退化 LP 长尾；未保留半成品）。

**5-IDC 复核**：已纳入 `verify_solution.py --round3` 派生复核（8 个产物级重算，存档/重算弃电差 ≤1e-4，共享限额 C≤A），结论 **全部通过**；复核输出写入 `results/round3/case14_5idc/`，冻结区产物零改动。

<!-- ROUND3:AUTO:END -->

### 10.3 复核与已知局限

- 复核结论（通过组数、逐值一致性）由 `code/round3.py --what report` 写入上方
  「复核状态」，对应 `results/round3/verify_round3.json` 与
  `results/round3/backward_compat_r2.json`，本处不再手工抄写数字。
- `verify_solution.py --round3` 对结果文件做逐行一致性检查，并对代表性执行点
  **独立重算**功率平衡、任务守恒、截止期、站点容量、迁移上限、锁定份额与交流潮流；
  IEEE 118 的 8 个执行点另有产物级重算（`*_result.json`/`*_timeseries.csv`/
  `*_tasks.csv`/`*_x.npz`，见 `results/round3/case118/`）。
- `check_backward_compat.py` 用当前代码按 Round 2 同口径复跑规范六组，与
  `results/round2/canonical/groups.csv` 逐值一致，证明 Round 3 的扩展
  （迁移代价、EES、滚动锁定、求解参数兜底）默认关闭时不改变第一/二轮数值。
- 复算同时暴露了**求解路径依赖**：退化 LP 上 barrier 与对偶单纯形会给出不同的并列最优解，
  进而改变冻结计划在交流反馈中的可行性判定。本轮把 Method=2/Seed=42 写入配置并整批重跑
  WP1，结果不再随批次漂移；若再改求解参数，必须**整批重跑**，不可逐样本混用。
- WP1 的「双口径统计」（`summary_dual_basis.csv`）同时给出实时交流可行率与共同可行子集
  指标；口径二在出现失败样本时是避免幸存者偏差的依据。
- 碳强度基线使用 A 组首轮发电的逐时系统平均碳强度（全网统一），因工作区无节点碳流
  （CEF）矩阵；已在 `results/round3/baselines/baseline_meta.json` 登记口径。
- 仓库根目录新增标准 MIT `LICENSE`（含第三方数据声明；Alibaba 轨迹与论文 PDF 不入库）。

## 11. 第四轮（Round 4）：严密性强化包

本节的数值由 `python code/round4.py --what report` 从 `results/round4/**` 与 `results/round4/verify_round4.json` 自动生成，禁止手工抄写。

<!-- ROUND4:AUTO:BEGIN -->
**Round 4 严密性强化包（4 项独立增量实验，`python code/round4.py --what report` 自动同步）**

- **N-1 交流静态安全**：有效支路-小时 6840，覆盖率 15/16 案例；主工况 C 组 >100% 热稳定越限率 69.52%、>110% 为 38.16%；全策略最严重 N-1 负载率 1.868；电压越限率 0%（3-IDC 压力 A 组封版即无调度，已如实剔除）。
- **动态 PUE 与基础负荷/MEF**：PUE(t) 均值 1.2500、区间 [1.15, 1.38]；主工况弃电 A 38.63→37.83、B-Linear 55.86→66.55、B-AC 4.86→1.44、C 0.0001→0.0000 MWh（基线→动态 PUE）。基础负荷 15/25/35% 扫描中主工况 A 组弃电 48.85/38.63/28.54 MWh。MEF 均值 0.790（平均碳强度 0.505 t/MWh）；MEF 开环计划在真实限额 AC 校核下不可行（负荷向低 MEF 时段集中，逐时峰值 67.6 MW），B-Carbon-avg 可行。
- **非高斯爬坡误差（42 样本）**：A 均值 44.10、B-AC 16.47、C-Rolling 11.76 MWh；B-AC−C 配对差 4.71 MWh（95% CI [2.17, 7.64]，p=3.12e-05），高斯 AR(1) 参照为 3.90 MWh；B-AC/C 交流不可行 0/0 次。结论（C ≤ A、B-AC 劣于 C）不依赖高斯对称假设。
- **B-SSP 两阶段随机规划（S=10，42 样本）**：A 44.10、B-AC 15.99、C-Rolling 12.05、B-SSP 11.97 MWh；B-SSP−B-AC 配对差 -4.02 MWh（95% CI [-6.42, -1.88]），B-SSP−C-Rolling -0.08 MWh；单样本平均 SSP 求解 1.73 s；AC 不可行 A/B-AC/C/B-SSP = 0/0/0/0。
- **复核**：`verify_solution.py --round4` 28/28 项检查通过，产物级最大差 4.9e-05（容差 1e-4）；`--round3` 11/11、`check_backward_compat.py` 6/6 继续全部通过；冻结区零改动。

<!-- ROUND4:AUTO:END -->

### 11.1 图件（Round 4 + `case14_5idc`，`report/figures_round4/`）

3 张双栏宽（7.1 in）出版级英文图件，每张同时输出矢量 PDF（`pdf.fonttype = 42`，TrueType 嵌入）与 600 dpi PNG；不覆盖 Round 3 的 5 组图件（`results/round3/figures/`）。

| 图 | 内容 | 文件（PDF + 600 dpi PNG） |
|---|---|---|
| 图 1 | WP1 不确定性与随机规划权衡：42 样本 10% NRMSE 弃电（均值柱 + Bootstrap 95% CI，IQR 标注；B-SSP 11.97 MWh / 1.73 s vs C-Rolling 12.05 MWh / 28.3 s，p = 0.246；B-SSP−B-AC = −4.02 MWh，p = 0.0050），以及高斯 AR(1) vs 非高斯爬坡厚尾下 B-AC−C 配对差的稳健性（+3.90 vs +4.71 MWh） | `report/figures_round4/fig_r4_1_uncertainty_ssp.{pdf,png}` |
| 图 2 | 空间扩展与物理真实性：(a) 3-IDC vs 5-IDC 主/压工况弃电对照（3-IDC 压力 A 不可行、B-Linear AC 失效；5-IDC 8/8 全可行，压力 C 残余 5.59 MWh）；(b) 静态 PUE=1.25 vs 动态 PUE(t)（B-Linear +10.69 MWh，C 仍 ≈0）；(c) 静态基础负荷 15/25/35% 敏感性（C ≈ 0 稳健） | `report/figures_round4/fig_r4_2_5idc_pue_baseload.{pdf,png}` |
| 图 3 | 边际碳因子聚峰机理：(a) 平均碳强度（均值 0.505）vs 逐时 MEF（主/压均值 0.790/0.798，峰谷 0.92/0.57）的陡峭度差异；(b) 24 h 数据中心聚合 IT 功率（B-Carbon-avg 峰值 51.6 MW 可行、B-Carbon-MEF 峰值 67.6 MW 且 `RT_SOLVE_INFEASIBLE`、C 闭环峰值 40.1 MW 可行） | `report/figures_round4/fig_r4_3_mef_peaking.{pdf,png}` |

生成与核对：`python code/plot_round4_figures.py`。绘图数值只读自 `results/round3/`、`results/round4/` 与 `report/paper_numbers.json`（仅 `config/case14_round3.yaml` 只读用于从执行态功率中扣除静态基础负荷以还原 IT 功率），采用色盲友好低饱和配色 + 斜线填充/线型/标记以兼容灰度打印；脚本末尾自动打印并落盘核对日志 `report/figures_round4/figure_verification.log`（68 项数值断言，容差 ≤ 1e-4，全部 PASS；另含版式无文字重叠/越界、PNG 600 dpi 与 PDF TrueType 嵌入检查，任一失败退出码非 0）。

### 11.2 图件（5-IDC 确定性机理章，`report/figures_5idc/`）

3 张双栏宽（7.1 in）出版级英文图件（`case14_5idc` 核心展示案例），每张同时输出矢量 PDF（`pdf.fonttype = 42`，无 Type3 字体）与 600 dpi PNG；不覆盖 Round 3（5 组）与 Round 4（3 组）既有图件。

| 图 | 内容 | 文件（PDF + 600 dpi PNG） |
|---|---|---|
| 图 1 | 综合性能与共享限额单调性：(a) 主/压工况四策略弃电——自由交流反馈（柱）vs 共享收紧限额（◆），8/8 交流可行，压力工况 C 相对 A 降 94.7%（105.05→5.59 MWh），共享限额 C ≤ A 单调性成立；(b) B-Linear / B-AC / C 相对固定算力 A 的日减碳与日成本降幅（C：主工况 33.29 t / \$2,335.5，压力工况 60.35 t / \$4,109.3） | `report/figures_5idc/fig_5idc_1_overview.{pdf,png}` |
| 图 2 | 5 站点 24 h 算力时空迁移机理：(a) 压力工况 A 与 C 的 5 站点聚合 IT 功率堆叠对比（右轴虚线为 24 h 可用风光总出力；C 向风光高峰时段与光伏接入点平移）；(b) 主/压工况各站点净日用电迁移量 C−A（压力工况 Bus 8 +61.0 MWh、Bus 14 −12.0 MWh，主工况为纯时间平移、净空间迁移 = 0） | `report/figures_5idc/fig_5idc_2_spatiotemporal_migration.{pdf,png}` |
| 图 3 | 压力工况交流潮流瓶颈与弱末端机理：(a) 支路 14（Bus 7–8，×0.90 限额）与 Bus 14 最紧馈线支路 17（Bus 9–14，15 MVA）的 24 h 视在功率负载率（A/B-Linear/B-AC/C，标出 100% 热稳定上限；支路 14 峰值 A 100.2%、C 99.7%，支路 17 峰值仅 90.2%）；(b) Bus 14 电压（1.023–1.037 p.u.，0.90–1.10 安全界内）与 A/B-AC/C 逐时弃电（105.05 / 10.44 / 5.59 MWh），说明电压与馈线均非紧约束、热稳定断面支路 14 决定 C 的 5.59 MWh 残余弃电 | `report/figures_5idc/fig_5idc_3_ac_mechanism.{pdf,png}` |

生成与核对：`python code/plot_5idc_figures.py`。绘图数值只读自 `results/round3/case14_5idc/`、`data/processed/scenario14_5idc_{main,stress}.json`（封版冻结输入）与 `report/paper_numbers.json`；时间序列未直接存支路视在负载率与 Bus 14 电压，脚本只读重放 24 h 调度并调用 PYPOWER 重算交流潮流（复用封版 `accheck.check_execution` 口径），并自动打印并落盘核对日志 `report/figures_5idc/figure_verification.log`（69 项断言全部 PASS：弃电/排放由审计产物重算 vs `*_result.json` ≤ 1e-4、成本在 6-dp pg 存储的解析舍入上界内（观测/上界 = 0.15）、`summary.csv` 与 `result.json` 存储精度一致、AC 重算负载率/电压与 summary 一致、8 组算例 IT 能量守恒 497.28 MWh，另含潮流收敛、版式无文字重叠/越界、PNG 600 dpi 与 PDF TrueType 嵌入检查；任一失败退出码非 0）。全部产物零改动封版配置与 `results/` 既有数据。
