# 论文 Method 部分初稿：绿电消纳的电力—算力双向联动调控方法

> 说明：本稿是“方法”章，不含算例数字；公式编号按论文顺序预留。
> 方法模块分别来自调研论文 B1/B4/C3/Z4/A4/B6，评价指标与 A/B/C 消融为本工作自己的设计。

---

## 3.1 框架总览

本文把电力—算力协同拆成三层：

1. **规划层**：以 DC-PTDF 为网络模型，联合优化任务分配、机组出力与风光消纳；
2. **执行层**：把规划解代回完整 AC 潮流，校核支路视在功率与母线电压；
3. **反馈层**：把越限的（支路、时隙、程度、无功）回传规划层，收紧约束后重解。

三层构成“规划—校核—反馈”闭环（图 1）。与已有工作不同的是：本文不把 AC 校核当作“事后验证”，而是把它作为**协调信号**；并设置 A/B/C 三种策略，隔离“反馈是否到达算力侧”。

---

## 3.2 数学模型

### 3.2.1 集合与变量

| 符号 | 含义 |
|---|---|
| $\mathcal T=\{1,\dots,T\}$ | 时段（$T=24$） |
| $\mathcal D$ | 数据中心站点 |
| $\mathcal J$ | 批任务 |
| $\mathcal G,\mathcal L,\mathcal B$ | 机组、支路、母线 |
| $x_{j,d,t}\ge0$ | 任务 $j$ 在站点 $d$ 时隙 $t$ 执行的 GPU·h |
| $p_{g,t}$ | 机组有功 |
| $w_t,v_t$ | 风电、光伏实际消纳 |
| $P^{DC}_{d,t}$ | 站点用电功率 |

任务参数：需求 $E_j$（GPU·h）、窗口 $[r_j,\bar d_j]$、原站点 $o_j$、可迁移份额 $\alpha$；站点容量 $\bar C_d$、迁移能力 $\bar M_t$、单卡电耗 $\kappa_d$。

### 3.2.2 算力侧约束

$$
\sum_{d\in\mathcal D}\sum_{t=r_j}^{\bar d_j}x_{j,d,t}=E_j,\quad\forall j \tag{1}
$$

$$
\sum_t x_{j,o_j,t}\ge(1-\alpha)E_j,\quad\forall j \tag{2}
$$

$$
\sum_j x_{j,d,t}\le\bar C_d,\qquad
\sum_j\sum_{d\ne o_j}x_{j,d,t}\le\bar M_t \tag{3}
$$

式（2）表示“运行中不可中断”的份额锁定在原站；A 组把 $x$ 进一步固定到实际起止窗口。

### 3.2.3 电力侧约束

站点功率与算力线性耦合：

$$
P^{DC}_{d,t}=P^{base}_d+\kappa_d\sum_j x_{j,d,t}/\Delta t \tag{4}
$$

功率平衡与 DC 潮流：

$$
\sum_g p_{g,t}+w_t+v_t=\sum_b P^{load}_b+\sum_d P^{DC}_{d,t} \tag{5}
$$

$$
f_{l,t}=\sum_b PTDF_{l,b}\Big(\sum_{g\in b}p_{g,t}+w_t\mathbb 1_{b=wind}+v_t\mathbb 1_{b=pv}-P^{load}_{b,t}-P^{DC}_{b,t}\Big) \tag{6}
$$

$$
|f_{l,t}|\le\bar F_{l,t},\qquad p_g^{\min}\le p_{g,t}\le p_g^{\max} \tag{7}
$$

### 3.2.4 目标函数

采用词典序（A4 的思路）：

$$
\operatorname{lexmin}\ \big(C^{curt},C^{em},C^{cost}\big) \tag{8}
$$

$$
C^{curt}=\Delta t\sum_t\big[(\bar W_t-w_t)+(\bar V_t-v_t)\big] \tag{9}
$$

$$
C^{em}=\Delta t\sum_{g,t}e_gp_{g,t},\qquad
C^{cost}=\Delta t\sum_{g,t}\big(a_gp_{g,t}^2+b_gp_{g,t}+c_g\big) \tag{10}
$$

排放/成本上限取 A 组解的 1.20 倍，A/B/C 共用；并列最优时加第四级“少迁移、少开机”，消除 LP 多解对执行点的影响。

### 3.2.5 AC 校核

执行层用完整 AC 潮流：

$$
P_i=V_i\sum_kV_k(G_{ik}\cos\theta_{ik}+B_{ik}\sin\theta_{ik}) \tag{11}
$$

$$
Q_i=V_i\sum_kV_k(G_{ik}\sin\theta_{ik}-B_{ik}\cos\theta_{ik}) \tag{12}
$$

$$
S_{l,t}^2=P_{l,t}^2+Q_{l,t}^2\le\bar S_l^2,\qquad
\underline V_i\le V_{i,t}\le\bar V_i \tag{13}
$$

数据中心无功按功率因数 0.98 折算；校核支路两端视在功率、负荷母线电压、机组有功。

### 3.2.6 反馈约束

对越限支路 $(l,t)$：

$$
\bar F_{l,t}\leftarrow\sqrt{\bar S_l^2-Q_{l,t}^2}\times\eta,\qquad\eta=0.95 \tag{14}
$$

下限 $0.3\bar S_l$；达到最大轮数仍未通过，统一乘 0.90 回退。

---

## 3.3 协调策略 A/B/C

| 策略 | 任务权限 | 越限后的行为 | 现实对应 |
|---|---|---|---|
| A 固定 | 锁在原站原窗口 | 只重调度电力 | 刚性负荷 |
| B 单向 | 首轮可迁移/延期 | 任务冻结，只重调度电力 | 价格/碳信号一次性响应 |
| C 双向 | 首轮可迁移/延期 | 任务与电力联合再调度 | 物理可行域反馈闭环 |

A/B/C 的**唯一区别**是“越限信息是否回传到算力侧”；目标、约束、数据、AC 口径完全相同。

---

## 3.4 评价指标

规划不变性：

$$
I_{PI}=1-\frac{\max_\theta C^{real}_\theta-\min_\theta C^{real}_\theta}{C_A} \tag{15}
$$

承诺缺口：

$$
G_{CR}=\mathbb E_\xi\big[\max(0,C^{real}-C^{plan})\big] \tag{16}
$$

计划-实际差用于检验“只报计划值”的文献口径。

---

## 3.5 求解流程

```
输入：任务、风光、网架、限额、目标
1 解联合优化（词典序）
2 代回 AC 潮流，得越限集合
3 if 无越限: 输出
4 按式(14)收紧越限支路限额
5 if 达到最大轮数: 回退并标记
6 else: 回到 1
```

单次求解为 LP/QP（成本二次时），Gurobi 直接求解；AC 校核为 pypower 牛顿法。

---

## 3.6 方法模块来源（与调研论文的对应）

| 模块 | 来源 | 借什么 | 本文改什么 |
|---|---|---|---|
| 任务时空变量/延迟窗口 | B4、B1 | 批任务迁移+延期、站点聚合 | 合成 $x_{j,d,t}$，省去两层 $\nu/q$ |
| 站点功率 | B1/B4/C3 | idle+load 线性映射 | 只保留 $\kappa$，不含 PUE/温度 |
| DC 规划 | Z4/C3 | DC-OPF | 限额用基准潮流标定，AC 校核外置 |
| 字典序 | A4 | 多目标优先级 | 严格词典序 + 稳定化并列规则 |
| 反馈 | B6 | 上下层越限/阻塞信号 | 不用价格，回传支路-时隙-程度 |
| 碳（可选） | D2/D4 | CEF/动态碳强度 | 只作第二级目标或扩展模块，不进主线 |

---

## 3.7 可扩展模块（不进入主线实验）

1. **不确定性**：用 B3/B4 的 Wasserstein 球/场景，把式（1）—（7）扩展为两阶段 DRO；主实验仍用确定性日前 + 预测误差评估 $G_{CR}$。
2. **碳**：用 D2 的 CEF 把式（10）扩展为碳预算/碳成本；主实验只用排放目标。
3. **多时间尺度**：用 B4 的日内滚动，把 24 h 日前扩展为“日前 + 6 h 滚动”；主实验仍为日前。

上述模块在正文中作为“适用范围/局限”说明，不作为主结果。

---

## 3.8 复杂度

变量规模 $O(|\mathcal J||\mathcal D|T)$，约束规模 $O(|\mathcal L|T+|\mathcal J||\mathcal D|T)$；14 节点单组求解秒级，AC 校核 24 次/轮。反馈轮数上限 12，实际 3–5 轮收敛。
