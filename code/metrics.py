# -*- coding: utf-8 -*-
"""S1 核心指标：规划不变性、承诺可执行性、虚假灵活性。

定义见 report/研究方案_物理可行域反馈的双向联动.md 第 5 节：
    I_PI   = 1 - (max_theta C_real - min_theta C_real) / C_ref
    G_CR   = E[max(0, C_real - C_plan)]
    rho    = [(C_plan_A - C_plan_B) - (C_real_A - C_real_B)] / (C_plan_A - C_plan_B)

用法：
    python code/metrics.py          # 运行内置自检
"""


def plan_invariance(curt_by_theta, curt_ref):
    """curt_by_theta: dict{theta_name: realized_curtailment_MWh}.

    curt_ref: 无灵活性基准（A 组）的弃电，用于归一化；必须 > 0。
    返回 I_PI，越接近 1 表示换规划模型后结果越不变。
    """
    vals = [float(v) for v in curt_by_theta.values() if v is not None]
    if not vals:
        raise ValueError("curt_by_theta 为空")
    ref = float(curt_ref)
    if ref <= 0:
        raise ValueError("curt_ref 必须为正，当前 %r" % (curt_ref,))
    return 1.0 - (max(vals) - min(vals)) / ref


def realizability_gap(planned, realized):
    """单场景：实际弃电超过承诺值的部分（MWh），不小于 0。"""
    return max(0.0, float(realized) - float(planned))


def realizability_gap_mean(pairs):
    """pairs: [(planned, realized), ...] -> 平均缺口。"""
    if not pairs:
        return 0.0
    return sum(realizability_gap(p, r) for p, r in pairs) / float(len(pairs))


def spurious_share(plan_a, plan_b, real_a, real_b):
    """虚假灵活性份额。

    plan_a/plan_b: A/B 的计划弃电；real_a/real_b: 经 AC 校核后的实际弃电。
    返回 (rho, delta_plan, delta_real)；delta_plan 接近 0 时 rho 记为 None。
    """
    d_plan = float(plan_a) - float(plan_b)
    d_real = float(real_a) - float(real_b)
    if abs(d_plan) < 1e-9:
        return None, d_plan, d_real
    return (d_plan - d_real) / d_plan, d_plan, d_real


def _self_test():
    # 规划不变性：C 的极差 0.98，A 的弃电 79.64 -> I_PI ≈ 0.9877
    i_pi = plan_invariance({"naive": 0.00, "qaware": 0.98, "conservative": 0.50}, 79.64)
    assert abs(i_pi - (1 - 0.98 / 79.64)) < 1e-9
    # 可承诺性缺口
    assert realizability_gap(10.0, 12.5) == 2.5
    assert realizability_gap(10.0, 8.0) == 0.0
    # 虚假灵活性：计划改善 92.66，真实改善 4.74 -> 95% 左右是"水分"
    rho, dp, dr = spurious_share(79.64, 0.0, 81.78, 77.04)
    assert abs(dp - 79.64) < 1e-9
    assert abs(rho - (79.64 - 4.74) / 79.64) < 1e-9
    print("metrics self-test OK: I_PI=%.4f rho=%.4f" % (i_pi, rho))


if __name__ == "__main__":
    _self_test()
