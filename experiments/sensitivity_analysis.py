"""敏感性分析：机制验证的结论对关键参数的依赖程度。

为什么需要
----------
阶段易感性曲线的取值取自埃里克森阶段理论的**含义**，不是实证测量值；阶段年龄
边界同样没有权威精确值。评委必然追问："你的参数是拍的，结论可靠吗？"

本脚本把这条质疑变成一个可回答的问题：扰动这些参数，逐个检验机制验证实验
（`mechanism_validation.py`）的四条结论是否依然成立，并报告结论的成立范围。

被扰动的参数
------------
- ``stage_shift_years``       所有阶段边界整体±N 年（埃里克森未给精确年龄）
- ``susceptibility_scale``    易感性曲线整体缩放（阶段取值未知）
- ``influence_strength``      影响强度（机制强度本身未知）

被检验的结论（来自机制验证实验）
--------------------------------
- P1  易感性呈阶梯下降且边界连续（确定性，只需检验曲线本身）
- P2  效力比随发展阶段单调递减（稳定强度；阶段分箱随 stage_shift_years 平移；成年阶段排除）
- P3  易感性 < 0.50 的阶段，影响确实弱于恒定设定（同上）
- P4  无边界钳位区间内，剂量-反应单调（阶段臂；4–16 为边界压力测试）
- P5  早期影响在成年后仍可分辨（成年 SNR > 2 且衰减比 > 0；不是 SNR > 1）

有效增益 >= 1 或触界比例过高的参数组合标记为失稳区间，排除出 P2/P3/P5 判定。

用法
----
    python experiments/sensitivity_analysis.py
    python experiments/sensitivity_analysis.py --seeds 6 --json out.json --plot fig.png
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# 复用机制验证实验的仿真与度量，避免两套实现漂移
from experiments._console import configure_console
from experiments.mechanism_validation import (
    E2_STRENGTH,
    E3_STRENGTHS,
    STEPS,
    e2_stage_profile,
    e3_dose_response,
    e4_lagged_effect,
    susceptibility,
)

# ── 扰动范围 ────────────────────────────────────────────────────────────────

SHIFTS = [-3.0, -2.0, 0.0, 2.0, 3.0]
SCALES = [0.70, 0.85, 1.00, 1.15, 1.30]
STRENGTHS = [1.0, 2.0, 4.0]

# 判定阈值：P4/P5 与 E3 的"信噪比显著高于噪声"口径保持一致（>2）。
DEFAULT_SEEDS = 6
P4_SNR_THRESHOLD = 2.0
P5_SNR_THRESHOLD = 2.0
# 次要描述指标：成年 SNR 超过该值的组合比例（不参与 verdict）。
P5_STRICT_SNR_THRESHOLD = 3.0
CLAMP_LIMIT = 0.01

# P2 需要子代在观测窗口内走完足够多的阶段（见 main 中的护栏）
MIN_STEPS_FOR_STAGE_COVERAGE = 300


def p1_curve_properties(shift: float, scale: float) -> dict:
    """P1：易感性阶梯是否仍单调不增、边界是否仍连续。"""
    ages = np.arange(0.0, 60.0, 0.25)
    curve = np.array([susceptibility(float(a), scale=scale, shift=shift) for a in ages])
    violations = int(np.sum(np.diff(curve) > 1e-12))

    jumps = []
    for boundary in (1.0, 3.0, 6.0, 12.0, 18.0, 40.0):
        # 边界随 shift 平移
        shifted = boundary + shift
        if shifted <= 0.5:
            continue
        left = susceptibility(shifted - 1e-4, scale=scale, shift=shift)
        right = susceptibility(shifted + 1e-4, scale=scale, shift=shift)
        jumps.append(abs(left - right))

    max_jump = max(jumps) if jumps else 0.0
    return {
        "monotone_violations": violations,
        "max_boundary_jump": float(max_jump),
        "max_susceptibility": float(curve.max()),
        "min_susceptibility": float(curve.min()),
        "passed": violations == 0 and max_jump < 1e-3,
    }


def p2_p3_stage_ratios(seeds: list[int], shift: float, scale: float,
                       strength: float = E2_STRENGTH, steps: int = STEPS) -> dict:
    """P2/P3：效力比是否随阶段单调递减、易感性<0.50 的阶段是否更弱。

    阶段分箱随 ``shift`` 平移，与易感性曲线的边界对齐；否则在平移条件下
    会用名义年龄段统计已经移动的阶段，产生看似"不稳健"的假失效。
    成年阶段由 E2 标记为结构性 0 并从 ``ratios`` 链中排除。

    若 E2 诊断显示有效增益 >=1 或触界比例过高（``unstable=True``），
    该参数组合被标记为失稳区间，不计入 P2/P3 的判定或失效列表。
    """
    params = {"stage_shift_years": shift, "susceptibility_scale": scale}
    e2 = e2_stage_profile(seeds, strength=strength, extra_params=params, steps=steps)
    raw_p2_decreasing = bool(e2["ratio_decreasing"])
    raw_p3_weaker = bool(e2["weaker_when_openness_below_half"])
    unstable = not bool(e2.get("stable", True))
    diagnostics = e2.get("diagnostics", {})
    failure_notes = []
    if unstable:
        failure_notes.append(
            "unstable: effective gain/clamping outside stable region; "
            "excluded from P2/P3 verdict"
        )
    else:
        if not raw_p2_decreasing:
            failure_notes.append("P2: ratios not monotonically decreasing")
        if not raw_p3_weaker:
            failure_notes.append("P3: a stage with openness<0.50 is not weaker")
    return {
        "ratios": e2["ratios"],
        "stages": [row["stage"] for row in e2["per_stage"]],
        "ratio_stages": [
            row["stage"] for row in e2["per_stage"]
            if row.get("ratio_included", True)
        ],
        "structural_zero_stages": [
            row["stage"] for row in e2["per_stage"]
            if row.get("structural_zero", False)
        ],
        "age_ranges": [row["age_range"] for row in e2["per_stage"]],
        "stage_shift_years": e2["stage_shift_years"],
        "openness": [row["staged_openness"] for row in e2["per_stage"]],
        "p2_decreasing": raw_p2_decreasing,
        "p3_weaker_below_half": raw_p3_weaker,
        "unstable": unstable,
        "diagnostics": diagnostics,
        "failure_notes": failure_notes,
    }


def p4_dose_response(seeds: list[int], shift: float, scale: float, steps: int = STEPS) -> dict:
    """P4：无钳位区间内剂量-反应是否单调、可信强度上限是多少。

    E3 仅测试阶段易感性臂；4–16 的高强度点是边界钳位压力测试，不是
    可信剂量-反应范围（可信范围见 ``clean_upper_bound``）。
    """
    params = {"stage_shift_years": shift, "susceptibility_scale": scale}
    e3 = e3_dose_response(seeds, list(E3_STRENGTHS), extra_params=params, steps=steps)
    # 只在可信（无显著钳位）区间内评估信噪比，避免 8/16 边界压力点抬高判定。
    clean_points = [p for p in e3["points"] if p["clamped_fraction"] < CLAMP_LIMIT]
    best_snr = max((p["snr"] for p in clean_points), default=0.0)
    clamped = [p for p in e3["points"] if p["clamped_fraction"] >= CLAMP_LIMIT]
    return {
        "arm": e3.get("arm", "staged"),
        "applicability": e3.get("applicability"),
        "boundary_test_strengths": e3.get("boundary_test_strengths", []),
        "best_snr_scope": "clean (unclamped) points only",
        "monotone": e3["monotone"],
        "clean_upper_bound": e3["clean_upper_bound"],
        "best_snr": best_snr,
        "first_clamped_strength": clamped[0]["strength"] if clamped else None,
        "passed": bool(e3["monotone"] and best_snr > P4_SNR_THRESHOLD),
    }


def p5_lagged(seeds: list[int], shift: float, scale: float, strength: float,
              steps: int = STEPS) -> dict:
    """P5：早期影响在成年后是否仍可分辨。

    判据不是"SNR>1"的存在性，而是成年窗口 SNR > 2（与 E3 的显著性口径一致）
    且效应衰减比 > 0；同时输出成年偏离、配对噪声、SNR 与 E4 稳定性诊断。
    若 E4 诊断显示有效增益>=1 或触界比例过高，该组合标记 ``unstable=True``，
    不参与通过率统计。
    """
    params = {"stage_shift_years": shift, "susceptibility_scale": scale}
    e4 = e4_lagged_effect(seeds, strength=strength, extra_params=params, steps=steps)
    adult = e4["adulthood"]
    diagnostics = e4.get("diagnostics", {})
    unstable = bool(diagnostics and not diagnostics.get("stable", True))
    passed = bool(
        not unstable
        and adult["snr"] > P5_SNR_THRESHOLD
        and e4["decay_ratio"] > 0.0
    )
    return {
        "childhood_snr": e4["childhood"]["snr"],
        "adulthood_snr": adult["snr"],
        "adulthood_mean_deviation": adult["mean_deviation"],
        "adulthood_paired_noise": adult["paired_noise"],
        "decay_ratio": e4["decay_ratio"],
        "snr_threshold": P5_SNR_THRESHOLD,
        "strict_snr_threshold": P5_STRICT_SNR_THRESHOLD,
        "diagnostics": diagnostics,
        "unstable": unstable,
        "passed": passed,
    }


# ── 主流程 ──────────────────────────────────────────────────────────────────


def _fmt(value) -> str:
    return "—" if value is None else f"{float(value):.2f}"


def main(argv=None) -> int:
    configure_console()
    parser = argparse.ArgumentParser(description="机制验证结论的敏感性分析")
    parser.add_argument("--seeds", type=int, default=DEFAULT_SEEDS, help="每个参数组合的种子数")
    parser.add_argument("--steps", type=int, default=STEPS)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--plot", type=Path)
    args = parser.parse_args(argv)

    # P2 需要子代在观测窗口内走完足够多的阶段：最年幼成员 4 岁起步，
    # 覆盖学前期→学龄期→青春期→成年早期需要约 300 步（25 年）。
    # 窗口过短时"效力比随阶段递减"本身欠定义，却会产出一份看似"不稳健"的报告，
    # 因此在这里直接拒绝，而不是静默继续。
    if args.steps < MIN_STEPS_FOR_STAGE_COVERAGE:
        raise SystemExit(
            f"--steps 至少需要 {MIN_STEPS_FOR_STAGE_COVERAGE}（当前 {args.steps}）："
            "子代必须走完足够的生命阶段，P2（效力比随阶段递减）才有定义。"
        )

    seeds = [1000 + i for i in range(args.seeds)]
    report: dict = {"seeds": seeds, "steps": args.steps, "runs": []}

    print("=" * 82)
    print("P1  易感性阶梯的曲线性质（确定性，逐参数组合）")
    print("=" * 82)
    print(f"  {'平移(年)':>10}{'缩放':>8}{'单调违例':>10}{'边界跳变':>12}"
          f"{'最大易感性':>12}{'判定':>8}")
    p1_results = []
    for shift, scale in itertools.product(SHIFTS, SCALES):
        result = p1_curve_properties(shift, scale)
        p1_results.append({"shift": shift, "scale": scale, **result})
        print(f"  {shift:>10.1f}{scale:>8.2f}{result['monotone_violations']:>10}"
              f"{result['max_boundary_jump']:>12.2e}{result['max_susceptibility']:>12.3f}"
              f"{'通过' if result['passed'] else '未通过':>8}")
    report["p1"] = p1_results
    p1_all_pass = all(r["passed"] for r in p1_results)

    print()
    print("=" * 82)
    print(f"P2/P3  效力比的阶段结构（按 平移 × 缩放 扫描，稳定强度={E2_STRENGTH:g}；成年阶段结构性 0 已排除）")
    print("=" * 82)
    print(f"  {'平移':>6}{'缩放':>7}{'效力比序列':>42}{'P2递减':>8}{'P3更弱':>8}{'稳定性':>8}")
    p23_results = []
    for shift, scale in itertools.product(SHIFTS, SCALES):
        result = p2_p3_stage_ratios(
            seeds, shift, scale, strength=E2_STRENGTH, steps=args.steps,
        )
        p23_results.append({"shift": shift, "scale": scale, **result})
        ratios = " ".join(f"{r:.3f}" for r in result["ratios"])
        stability = "失稳" if result["unstable"] else "稳定"
        print(f"  {shift:>6.1f}{scale:>7.2f}{ratios:>42}"
              f"{'✓' if result['p2_decreasing'] else '✗':>8}"
              f"{'✓' if result['p3_weaker_below_half'] else '✗':>8}"
              f"{stability:>8}")
    report["p2_p3"] = p23_results
    p23_evaluable = [r for r in p23_results if not r["unstable"]]
    p23_unstable = [r for r in p23_results if r["unstable"]]
    p2_all_pass = bool(p23_evaluable) and all(r["p2_decreasing"] for r in p23_evaluable)
    p3_all_pass = bool(p23_evaluable) and all(
        r["p3_weaker_below_half"] for r in p23_evaluable
    )
    p2_failures = [
        {"shift": row["shift"], "scale": row["scale"], "ratios": row["ratios"]}
        for row in p23_evaluable if not row["p2_decreasing"]
    ]
    p3_failures = [
        {"shift": row["shift"], "scale": row["scale"], "ratios": row["ratios"],
         "openness": row["openness"]}
        for row in p23_evaluable if not row["p3_weaker_below_half"]
    ]
    p23_unstable_reports = [
        {"shift": row["shift"], "scale": row["scale"], "ratios": row["ratios"],
         "diagnostics": row["diagnostics"]}
        for row in p23_unstable
    ]
    report["p2_failures"] = p2_failures
    report["p3_failures"] = p3_failures
    report["p2_unstable"] = p23_unstable_reports
    report["p3_unstable"] = p23_unstable_reports
    if p2_failures:
        print("\n  P2 失效组合（稳定区间内比值序列未严格下降）：")
        for row in p2_failures:
            ratios = " ".join(f"{value:.3f}" for value in row["ratios"])
            print(f"    shift={row['shift']:+.1f} scale={row['scale']:.2f}: {ratios}")
    if p3_failures:
        print("\n  P3 失效组合（稳定区间内）：")
        for row in p3_failures:
            print(f"    shift={row['shift']:+.1f} scale={row['scale']:.2f}")
    if p23_unstable:
        print("\n  失稳组合（有效增益>=1 或触界比例过高，已排除出 P2/P3 判定）：")
        for row in p23_unstable:
            print(f"    shift={row['shift']:+.1f} scale={row['scale']:.2f}")

    print()
    print("=" * 82)
    print("P4  剂量-反应的单调性与可信强度上限")
    print("=" * 82)
    print(f"  {'平移':>6}{'缩放':>7}{'单调':>8}{'可信上限':>10}{'最佳信噪比':>12}"
          f"{'首个钳位强度':>14}{'判定':>8}")
    p4_results = []
    for shift, scale in itertools.product(SHIFTS, SCALES):
        result = p4_dose_response(seeds, shift, scale, steps=args.steps)
        p4_results.append({"shift": shift, "scale": scale, **result})
        bound = result["clean_upper_bound"]
        clamp = result["first_clamped_strength"]
        print(f"  {shift:>6.1f}{scale:>7.2f}{'✓' if result['monotone'] else '✗':>8}"
              f"{(f'{bound:.1f}' if bound is not None else '—'):>10}"
              f"{result['best_snr']:>12.2f}"
              f"{(f'{clamp:.1f}' if clamp is not None else '无'):>14}"
              f"{'通过' if result['passed'] else '未通过':>8}")
    report["p4"] = p4_results
    p4_all_pass = all(r["passed"] for r in p4_results)

    print()
    print("=" * 82)
    print("P5  成年后留痕（按 平移 × 缩放 × 强度 扫描）")
    print("=" * 82)
    print(f"  {'平移':>6}{'缩放':>7}{'强度':>7}{'童年信噪比':>12}{'成年信噪比':>12}"
          f"{'衰减比':>10}{'判定':>8}")
    p5_results = []
    for shift, scale, strength in itertools.product(SHIFTS, SCALES, STRENGTHS):
        result = p5_lagged(seeds, shift, scale, strength, steps=args.steps)
        p5_results.append({"shift": shift, "scale": scale, "strength": strength, **result})
        status = "失稳" if result["unstable"] else ("通过" if result["passed"] else "未通过")
        print(f"  {shift:>6.1f}{scale:>7.2f}{strength:>7.1f}"
              f"{result['childhood_snr']:>12.2f}{result['adulthood_snr']:>12.2f}"
              f"{result['decay_ratio']:>10.4f}{status:>8}")
    report["p5"] = p5_results
    p5_evaluable = [r for r in p5_results if not r["unstable"]]
    p5_unstable = [r for r in p5_results if r["unstable"]]
    p5_pass_rate = (
        sum(1 for r in p5_evaluable if r["passed"]) / max(1, len(p5_evaluable))
    )
    adult_snrs = [r["adulthood_snr"] for r in p5_evaluable if r.get("adulthood_snr") is not None]
    p5_snr_stats = {
        "min": float(np.min(adult_snrs)) if adult_snrs else None,
        "median": float(np.median(adult_snrs)) if adult_snrs else None,
        "max": float(np.max(adult_snrs)) if adult_snrs else None,
    }
    p5_strict_pass_rate = (
        sum(1 for r in p5_evaluable if r["adulthood_snr"] > P5_STRICT_SNR_THRESHOLD)
        / max(1, len(p5_evaluable))
    )
    p5_unstable_reports = [
        {"shift": r["shift"], "scale": r["scale"], "strength": r["strength"],
         "diagnostics": r.get("diagnostics", {})}
        for r in p5_unstable
    ]
    report["p5_unstable"] = p5_unstable_reports

    print()
    print("=" * 82)
    print("汇总：结论的稳健性")
    print("=" * 82)
    summary = [
        ("P1 易感性阶梯单调且连续", f"{sum(1 for r in p1_results if r['passed'])}/{len(p1_results)}"),
        ("P2 效力比随阶段单调递减", f"{sum(1 for r in p23_evaluable if r['p2_decreasing'])}/{len(p23_evaluable)}"),
        ("P3 易感性<0.5 阶段影响更弱", f"{sum(1 for r in p23_evaluable if r['p3_weaker_below_half'])}/{len(p23_evaluable)}"),
        ("P4 剂量-反应单调且信噪比>2", f"{sum(1 for r in p4_results if r['passed'])}/{len(p4_results)}"),
        ("P5 成年后留痕（成年 SNR>2）", f"{sum(1 for r in p5_evaluable if r['passed'])}/{len(p5_evaluable)}"),
    ]
    for label, tally in summary:
        print(f"  {label:<34}{tally:>10}")
    print(f"\n  P5 成年 SNR: min={_fmt(p5_snr_stats['min'])} "
          f"median={_fmt(p5_snr_stats['median'])} max={_fmt(p5_snr_stats['max'])}")
    print(f"  P5 严格口径（SNR>{P5_STRICT_SNR_THRESHOLD:g}）通过率: "
          f"{p5_strict_pass_rate * 100:.0f}%（次要描述，不参与 verdict）")
    if p23_unstable:
        print(f"  P2/P3 失稳组合（已排除出判定）: {len(p23_unstable)}/{len(p23_results)}")
    if p5_unstable:
        print(f"  P5 失稳组合（已排除出判定）: {len(p5_unstable)}/{len(p5_results)}")

    bounds = sorted({r["clean_upper_bound"] for r in p4_results if r["clean_upper_bound"] is not None})
    print(f"\n  可信强度上限的取值范围: {bounds[0]:.1f} ~ {bounds[-1]:.1f}"
          if bounds else "\n  未测得可信强度上限")

    robust = {
        "p1_all_pass": p1_all_pass,
        "p2_all_pass": p2_all_pass,
        "p3_all_pass": p3_all_pass,
        "p4_all_pass": p4_all_pass,
        "p5_pass_rate": p5_pass_rate,
    }
    report["summary"] = {
        "robustness": robust,
        "tallies": dict(summary),
        "e2_strength": E2_STRENGTH,
        "clean_upper_bound_range": bounds,
        "p2_failures": p2_failures,
        "p3_failures": p3_failures,
        "p2_unstable": p23_unstable_reports,
        "p3_unstable": p23_unstable_reports,
        "p5_unstable": p5_unstable_reports,
        "p5_snr_threshold": P5_SNR_THRESHOLD,
        "p5_strict_snr_threshold": P5_STRICT_SNR_THRESHOLD,
        "p5_adult_snr": p5_snr_stats,
        "p5_strict_pass_rate": p5_strict_pass_rate,
    }

    print()
    print("=" * 82)
    print("结论")
    print("=" * 82)
    verdicts = [
        (f"P1 在全部 {len(p1_results)} 个参数组合下成立", p1_all_pass),
        (f"P2 在全部 {len(p23_evaluable)} 个稳定参数组合下成立", p2_all_pass),
        (f"P3 在全部 {len(p23_evaluable)} 个稳定参数组合下成立", p3_all_pass),
        (f"P4 在全部 {len(p4_results)} 个参数组合下成立", p4_all_pass),
        (f"P5（成年 SNR>2）在 {p5_pass_rate * 100:.0f}% 的稳定参数组合下成立", p5_pass_rate > 0.9),
    ]
    for label, passed in verdicts:
        print(f"  [{'稳健' if passed else '不稳健'}] {label}")
    report["verdicts"] = [{"claim": label, "robust": bool(passed)} for label, passed in verdicts]

    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n结构化结果已写入 {args.json}")

    if args.plot:
        _plot(report, args.plot)
        print(f"结果图已写入 {args.plot}")

    return 0


def _p5_pass_rates(p5_results: list[dict]) -> list[dict]:
    """按强度汇总 P5 稳定组合通过率（失稳组合排除；全失稳强度跳过）。"""
    strengths = sorted({float(row["strength"]) for row in p5_results})
    summary = []
    for strength in strengths:
        subset = [row for row in p5_results if float(row["strength"]) == strength]
        stable = [row for row in subset if not row.get("unstable", False)]
        if not stable:
            continue
        summary.append({
            "strength": strength,
            "label": f"{strength:.1f}",
            "pass_rate": sum(1 for row in stable if row.get("passed")) / len(stable),
            "n_stable": len(stable),
            "n_unstable": len(subset) - len(stable),
        })
    return summary


def _plot(report: dict, path: Path) -> None:
    """四张图：P1 通过数、P2 效力比热图、P4 可信上限、P5 通过率。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 4, figsize=(21, 4.6))

    # P1：单调违例数（全部应为 0）
    p1 = report["p1"]
    axes[0].scatter([r["scale"] for r in p1], [r["shift"] for r in p1],
                    c=[r["monotone_violations"] for r in p1], s=90, cmap="OrRd")
    axes[0].set_title("P1  Monotonicity violations")
    axes[0].set_xlabel("susceptibility scale")
    axes[0].set_ylabel("stage shift (years)")

    # P2：效力比热图（最后一个进入 ratio 链的阶段；失稳组合遮罩为灰色）
    p23 = report["p2_p3"]
    scales = sorted({r["scale"] for r in p23})
    shifts = sorted({r["shift"] for r in p23})
    grid = np.full((len(shifts), len(scales)), np.nan)
    unstable_grid = np.zeros((len(shifts), len(scales)), dtype=bool)
    for row in p23:
        i = shifts.index(row["shift"])
        j = scales.index(row["scale"])
        if row.get("unstable", False):
            unstable_grid[i, j] = True
            continue
        grid[i, j] = row["ratios"][-1] if row["ratios"] else np.nan
    cmap = plt.get_cmap("viridis").copy()
    cmap.set_bad("lightgrey")
    masked_grid = np.ma.masked_where(unstable_grid | np.isnan(grid), grid)
    image = axes[1].imshow(masked_grid, aspect="auto", cmap=cmap, origin="lower")
    axes[1].set_xticks(range(len(scales)))
    axes[1].set_xticklabels([f"{s:.2f}" for s in scales])
    axes[1].set_yticks(range(len(shifts)))
    axes[1].set_yticklabels([f"{s:+.0f}" for s in shifts])
    axes[1].set_title("P2  Realised ratio, last included stage (grey = unstable)")
    axes[1].set_xlabel("susceptibility scale")
    axes[1].set_ylabel("stage shift (years)")
    fig.colorbar(image, ax=axes[1], fraction=0.046)

    # P4：可信强度上限
    p4 = report["p4"]
    axes[2].scatter([r["scale"] for r in p4], [r["shift"] for r in p4],
                    c=[r["clean_upper_bound"] or 0.0 for r in p4], s=90, cmap="Blues")
    axes[2].set_title("P4  Trustworthy strength upper bound")
    axes[2].set_xlabel("susceptibility scale")
    axes[2].set_ylabel("stage shift (years)")

    # P5：稳定组合通过率（按强度分组，失稳组合排除）
    p5_rates = _p5_pass_rates(report.get("p5", []))
    if p5_rates:
        axes[3].bar(
            [row["label"] for row in p5_rates],
            [row["pass_rate"] for row in p5_rates],
            color="#55a868",
        )
    else:
        axes[3].text(
            0.5, 0.5, "no stable combinations",
            ha="center", va="center", transform=axes[3].transAxes,
        )
    axes[3].set_ylim(0, 1.05)
    axes[3].set_title(f"P5  Stable-only pass rate (adult SNR>{P5_SNR_THRESHOLD:g})")
    axes[3].set_xlabel("influence strength")
    axes[3].set_ylabel("pass rate")

    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    raise SystemExit(main())
