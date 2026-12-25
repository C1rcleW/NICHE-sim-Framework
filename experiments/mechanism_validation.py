"""机制验证：代际影响机制是否产生了理论预期的现象？

与 `life_stage_reducibility.py` 的区别
--------------------------------------
那个实验用"常系数 ODE 的拟合优度"当主指标，但该指标会被 ODE 与 ABM 之间的
**结构错配**以及拟合设置（起点、窗口、种子数）主导，机制效应容易被淹没。
可约性实验现在报告多起点/多种子的分布与条件性结论；本脚本改测**机制直接产生的
可观测量**：

    E1  易感性阶梯        易感性是否随埃里克森阶段呈阶梯下降
    E2  影响量的年龄结构   稳定强度下阶段/恒定易感性的实际承受影响量之比；两臂触界/振荡诊断，
                           成年阶段为结构性 0、不进入比值链
    E3  剂量-反应关系      仅阶段易感性臂；0–16 网格含 4–16 边界钳位压力测试，可信范围另见 clean_upper_bound
    E4  代际更新的滞后效应 父母影响力是否在子代成年后仍留下可测的差异（阶段臂稳定性诊断）

E1 是确定性的（纯函数），E2–E4 用多种子系综取均值以降噪。

用法
----
    python experiments/mechanism_validation.py
    python experiments/mechanism_validation.py --seeds 8 --json out.json --plot fig.png
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import itertools

from experiments._console import configure_console
from family_abm import (
    Environment,
    FamilyMember,
    Household,
    Scheduler,
    Simulation,
    StateRecorder,
)
from family_abm.family.influence import ADULTHOOD_AGE, ERIKSON_STAGES, is_adult, susceptibility

# ── 配置 ────────────────────────────────────────────────────────────────────

# 三代同堂：让"代际更新"在观测窗口内真实发生
FAMILY = [
    ("Grandfather", 68, "male", "elder"),
    ("Father", 40, "male", "parent"),
    ("Mother", 38, "female", "parent"),
    ("Child", 12, "male", "child"),
    ("Toddler", 4, "female", "child"),
]

# 关注的子代：用**最年幼**成员，才能覆盖从学前期到成年的完整阶段序列
FOCUS_CHILD_INDEX = 4        # Toddler，4 岁起
STEPS = 300                  # 25 年

# E2/P2 的稳定区强度：有效增益 strength × openness × share 需 < 1，
# 且无边界钳位。1.0 在全部阶段平移/缩放组合下保持稳定；4.0 仅用于 E3 边界压力测试。
E2_STRENGTH = 1.0
E4_STRENGTH = 1.0
GAIN_STABILITY_LIMIT = 1.0
CLAMP_EPS = 1e-9
E3_STRENGTHS = [0.0, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0]
E3_BOUNDARY_TEST_MIN = 4.0

# 图表英文标签（图会被单独取出放进幻灯片，避免系统字体依赖：
# DejaVu Sans 无 CJK 字形，中文标签会渲染成方块）
STAGE_EN: dict[str, str] = {
    "婴儿期": "infancy",
    "幼儿期": "toddler",
    "学前期": "preschool",
    "学龄期": "school age",
    "青春期": "adolescence",
    "成年早期": "early adult",
    "成年中期后": "mid adult",
}

STATE_COLUMNS = ["state_happiness", "state_stress", "state_health"]

# 边界钳位判定阈值：钳位帧占比达到该值即视为进入钳位区间，
# 该区间内的剂量-反应由截断主导，不能再当作机制性质解读。
CLAMP_LIMIT = 0.01

# 配对比较：同一 seed 下"有影响 vs 无影响"，消除种子间差异
# （跨种子比较会把种子间方差误当作噪声，人为压低信噪比）


def build_env(seed: int, params: dict):
    env = Environment()
    sim = Simulation(env, scheduler=Scheduler("sequential"), seed=seed)
    env.params = dict(params)
    household = Household(name="Family", household_id="family", environment=env)
    env.add_agent(household)
    for index, (name, age, gender, role) in enumerate(FAMILY):
        household.add_member(FamilyMember(
            name=name, age=age, gender=gender, role_name=role,
            agent_id=f"family-{index}", environment=env,
        ))
    return env, sim, household


def run_once(seed: int, params: dict, steps: int = STEPS):
    _env, sim, _household = build_env(seed, params)
    recorder = StateRecorder(record_agents=True)
    sim.add_recorder(recorder)
    sim.run(steps)
    return recorder.to_dataframe()


# ── E1 易感性阶梯 ───────────────────────────────────────────────────────────


def e1_susceptibility_staircase() -> dict:
    """易感性是否随年龄阶梯下降，且阶段边界处连续。"""
    ages = np.arange(0.0, 45.0, 0.25)
    curve = np.array([susceptibility(float(a)) for a in ages])

    # 单调性
    violations = int(np.sum(np.diff(curve) > 1e-12))

    # 各阶段内部平台值：宽阶段取中点；窄阶段（婴儿期 0–1）完全落在边界
    # 过渡带内，标称值只在阶段起点成立，因此取起点并标注 probe_kind。
    plateaus = []
    for start, end, expected, source, label in ERIKSON_STAGES:
        end = min(end, 45.0)
        width = end - start
        if width < 2:
            probe_age = start
            probe_kind = "entry"
        else:
            probe_age = start + width / 2
            probe_kind = "midpoint"
        plateaus.append({
            "stage": label,
            "age_range": [float(start), float(end)],
            "age_mid": float(start + width / 2),
            "probe_age": float(probe_age),
            "probe_kind": probe_kind,
            "expected": float(expected),
            "actual": float(susceptibility(float(probe_age))),
            "source": source,
        })

    # 边界连续性
    jumps = []
    for boundary in (1.0, 3.0, 6.0, 12.0, 18.0, 40.0):
        left = susceptibility(boundary - 1e-4)
        right = susceptibility(boundary + 1e-4)
        jumps.append({"boundary": boundary, "jump": float(abs(left - right))})

    return {
        "monotone_violations": violations,
        "curve_samples": [{"age": float(a), "susceptibility": float(v)}
                          for a, v in zip(ages[::8], curve[::8], strict=False)],
        "plateaus": plateaus,
        "max_boundary_jump": max(j["jump"] for j in jumps),
        "boundary_jumps": jumps,
    }


# ── 共用：跑一组条件 ────────────────────────────────────────────────────────


def run_ensemble(seeds: list[int], params: dict, steps: int = STEPS) -> dict:
    """多种子系综：返回每个种子的子代轨迹（按 attr_name 索引）。"""
    output = {"child_happiness": [], "child_received": [], "child_influence": [],
              "child_susceptibility": [], "child_age": [], "minor_share": [], "aggregate": []}
    for seed in seeds:
        df = run_once(seed, params, steps=steps)
        child = df[df["attr_name"] == FAMILY[FOCUS_CHILD_INDEX][0]].sort_values("time")
        if child.empty:
            continue
        times = child["time"].to_numpy()
        output["child_happiness"].append(child["state_happiness"].to_numpy(dtype=float))
        output["child_received"].append(child["state_influence_received"].to_numpy(dtype=float))
        output["child_influence"].append(child["state_influence"].to_numpy(dtype=float))
        output["child_susceptibility"].append(child["state_susceptibility"].to_numpy(dtype=float))
        output["child_age"].append(child["attr_age"].to_numpy(dtype=float))
        members = df[df["agent_type"] == "FamilyMember"]
        minor_counts = (
            members.assign(
                _minor=members["attr_age"].map(lambda age: not is_adult(float(age))).astype(float)
            )
            .groupby("time")["_minor"]
            .sum()
            .reindex(times)
            .fillna(0.0)
            .to_numpy(dtype=float)
        )
        output["minor_share"].append(1.0 / np.maximum(1.0, minor_counts))
        output["aggregate"].append(
            members.groupby("time")["state_happiness"].mean().to_numpy(dtype=float)
        )
    return output


def stack_mean(series_list: list[np.ndarray]) -> np.ndarray:
    """对齐长度后取均值（多种子降噪）。"""
    if not series_list:
        return np.array([])
    length = min(len(s) for s in series_list)
    return np.mean(np.vstack([s[:length] for s in series_list]), axis=0)


def stack_std(series_list: list[np.ndarray]) -> np.ndarray:
    if not series_list:
        return np.array([])
    length = min(len(s) for s in series_list)
    return np.std(np.vstack([s[:length] for s in series_list]), axis=0)


def _clamped_fraction(happiness_series: list[np.ndarray]) -> float:
    """所有子代幸福帧中触界（≤1e-9 或 ≥1-1e-9）的比例。"""
    clamped = 0
    total = 0
    for series in happiness_series:
        array = np.asarray(series, dtype=float)
        clamped += int(np.sum((array <= CLAMP_EPS) | (array >= 1.0 - CLAMP_EPS)))
        total += int(array.size)
    return float(clamped / total) if total else 0.0


def _oscillation_fraction(received: np.ndarray, ages: np.ndarray,
                          mask: np.ndarray | None = None) -> float:
    """相邻非零影响量符号翻转的比例（默认只看未成年接收窗口）。

    分母只计相邻且两者均非零的步对，避免零值（成年后结构性 0）夸大或稀释
    振荡率；单个种子没有可比步对时返回 0。
    """
    values = np.asarray(received, dtype=float)
    age_array = np.asarray(ages, dtype=float)
    length = min(values.size, age_array.size)
    values = values[:length]
    age_array = age_array[:length]
    if mask is None:
        active_mask = np.array([not is_adult(float(age)) for age in age_array], dtype=bool)
    else:
        active_mask = np.asarray(mask, dtype=bool)[:length]
    active = values[active_mask]
    if active.size < 2:
        return 0.0
    signs = np.sign(active)
    comparable = (signs[:-1] != 0) & (signs[1:] != 0)
    denominator = int(comparable.sum())
    if denominator == 0:
        return 0.0
    flips = int(np.sum(comparable & (signs[:-1] != signs[1:])))
    return float(flips / denominator)


def _arm_diagnostics(arm: dict, strength: float) -> dict:
    """单臂稳定性诊断：触界比例、振荡比例、最大有效增益与失稳帧占比。"""
    happiness_series = arm.get("child_happiness", [])
    received_series = arm.get("child_received", [])
    openness_series = arm.get("child_susceptibility", [])
    age_series = arm.get("child_age", [])
    share_series = arm.get("minor_share") or [
        np.ones_like(np.asarray(series, dtype=float)) for series in received_series
    ]
    max_gain = 0.0
    unstable_frames = 0
    gain_frames = 0
    oscillations: list[float] = []
    for received, openness, ages, shares in zip(
        received_series, openness_series, age_series, share_series, strict=False,
    ):
        received_array = np.asarray(received, dtype=float)
        openness_array = np.asarray(openness, dtype=float)
        age_array = np.asarray(ages, dtype=float)
        share_array = np.asarray(shares, dtype=float)
        length = min(
            received_array.size, openness_array.size, age_array.size, share_array.size,
        )
        received_array = received_array[:length]
        openness_array = openness_array[:length]
        age_array = age_array[:length]
        share_array = share_array[:length]
        minor = np.array([not is_adult(float(age)) for age in age_array], dtype=bool)
        if np.any(minor):
            gains = strength * openness_array[minor] * share_array[minor]
            max_gain = max(max_gain, float(np.max(gains)))
            unstable_frames += int(np.sum(gains >= GAIN_STABILITY_LIMIT))
            gain_frames += int(gains.size)
        oscillations.append(_oscillation_fraction(received_array, age_array))
    clamped_fraction = _clamped_fraction(happiness_series)
    oscillation_fraction = float(np.mean(oscillations)) if oscillations else 0.0
    unstable_fraction = float(unstable_frames / gain_frames) if gain_frames else 0.0
    gain_unstable = max_gain >= GAIN_STABILITY_LIMIT
    clamping_unstable = clamped_fraction >= CLAMP_LIMIT
    return {
        "clamped_fraction": clamped_fraction,
        "oscillation_fraction": oscillation_fraction,
        "max_effective_gain": float(max_gain),
        "unstable_fraction": unstable_fraction,
        "gain_unstable": bool(gain_unstable),
        "clamping_unstable": bool(clamping_unstable),
        "stable": bool(not gain_unstable and not clamping_unstable),
    }


def _stage_diagnostics(arm: dict, low: float, high: float) -> tuple[float, float]:
    """阶段窗口内（触界比例, 振荡比例）：逐 seed 用实际年龄掩码计算。"""
    clamped = 0
    total = 0
    oscillations: list[float] = []
    for happiness, received, ages in zip(
        arm.get("child_happiness", []),
        arm.get("child_received", []),
        arm.get("child_age", []),
        strict=False,
    ):
        hap_array = np.asarray(happiness, dtype=float)
        rec_array = np.asarray(received, dtype=float)
        age_array = np.asarray(ages, dtype=float)
        length = min(hap_array.size, rec_array.size, age_array.size)
        hap_array = hap_array[:length]
        rec_array = rec_array[:length]
        age_array = age_array[:length]
        mask = (age_array >= low) & (age_array < high)
        if not np.any(mask):
            continue
        values = hap_array[mask]
        clamped += int(np.sum((values <= CLAMP_EPS) | (values >= 1.0 - CLAMP_EPS)))
        total += int(values.size)
        signs = np.sign(rec_array[mask])
        if signs.size >= 2:
            comparable = (signs[:-1] != 0) & (signs[1:] != 0)
            denominator = int(comparable.sum())
            if denominator:
                flips = int(np.sum(comparable & (signs[:-1] != signs[1:])))
                oscillations.append(float(flips / denominator))
            else:
                oscillations.append(0.0)
        else:
            oscillations.append(0.0)
    clamped_fraction = float(clamped / total) if total else 0.0
    oscillation_fraction = float(np.mean(oscillations)) if oscillations else 0.0
    return clamped_fraction, oscillation_fraction


# ── E2 影响量的年龄结构 ─────────────────────────────────────────────────────


def e2_stage_profile(seeds: list[int], strength: float = E2_STRENGTH,
                     extra_params: dict | None = None, steps: int = STEPS) -> dict:
    """阶段易感性在各发展阶段的**实际效力**：承受影响量之比。

    注意（这是对最初假设的修正）
    ---------------------------
    最初假设"实际承受的影响量随阶段递减"，实测不成立：影响量是
    `易感性 × 幸福差距 × 养育者存量` 的乘积。学龄期易感性虽低于学前期，
    但此时亲子幸福差距最大，使影响量峰值出现在学龄期。
    **机制没错，是假设的表述错了。**

    本函数度量与假设直接对应的可观测量：**等强度下承受影响量之比**
    （阶段易感性 / 恒定易感性）。两组除易感性外完全相同，因此该比值反映
    阶段结构是否真的传导到子代。

    关于判据（这里做过一次修正）
    --------------------------
    最初断言"比值应精确等于易感性之比"，实测不成立且**不该**成立：影响存在
    反馈——影响越强，子代幸福越向父母靠拢，差距缩小又反过来压低单位影响量。
    实测比值因此被放大（青春期：易感性之比 0.575，实测效力之比仅 0.026）。

    正确的可证伪判据是两条：
      1. 比值随发展阶段**单调下降**（效力真的在衰减）
      2. 在易感性低于 0.50 的阶段，比值**小于 1**（阶段设定确实削弱了影响）

    估计口径
    --------
    同一 seed 内先计算两种条件的阶段平均 ``|received|`` 之比，再对 seed 求均值
    （paired ratio）。``ratio_of_ensemble_means`` 保留"先平均再相除"的旧口径
    仅供对照，不再作为 ``ratios`` 的来源。阶段分箱随 ``stage_shift_years`` 平移，
    使 bin 与易感性曲线的阶段边界保持对齐。

    稳定性与成年人排除
    ------------------
    ``role_switch=1`` 时实际年龄 >= 18 岁的成员不接收影响，属于**结构性 0**。
    当 ``stage_shift_years`` 使阶段 bin 跨过实际成年阈值时，该 bin 按实际年龄
    拆成未成年段与成年段两行（如 ``青春期（未成年段）`` / ``青春期（成年段）``）：
    未成年段进入 ``ratios`` 链，成年段标记 ``structural_zero=True`` /
    ``ratio_included=False``；未跨阈值的成年阶段（如默认 ``成年早期``）整行
    标记结构性 0，不进入 ``ratios`` 单调性判定，也不参与
    ``weaker_when_openness_below_half``。``diagnostics`` 对恒定性/阶段性两臂分别
    报告触界比例、振荡比例、最大有效增益与失稳帧占比；有效增益
    ``strength × susceptibility × share >= 1`` 或触界比例达到 ``CLAMP_LIMIT``
    时 ``stable=False``，该条件的比值不应作为机制结论证据。
    """
    ensembles = {}
    for label, flag in (("constant", 0.0), ("staged", 1.0)):
        ensembles[label] = run_ensemble(seeds, {
            "influence_strength": strength,
            "use_life_stage_susceptibility": flag,
            "role_switch": 1.0,
            **(extra_params or {}),
        }, steps=steps)

    staged = ensembles["staged"]
    constant = ensembles["constant"]
    diagnostics = {
        "gain_threshold": GAIN_STABILITY_LIMIT,
        "clamp_limit": CLAMP_LIMIT,
        "constant": _arm_diagnostics(constant, strength),
        "staged": _arm_diagnostics(staged, strength),
    }
    stable = bool(diagnostics["constant"]["stable"] and diagnostics["staged"]["stable"])

    ages = stack_mean(staged["child_age"])
    shift = float((extra_params or {}).get("stage_shift_years", 0.0))
    length = min(
        len(ages),
        *(len(series) for series in staged["child_received"]),
        *(len(series) for series in constant["child_received"]),
    )
    ages = ages[:length]
    openness = stack_mean(staged["child_susceptibility"])[:length]
    # 旧口径对照：先对种子求带符号均值、取绝对值，再按阶段求比。
    staged_ensemble = np.abs(stack_mean(staged["child_received"]))[:length]
    constant_ensemble = np.abs(stack_mean(constant["child_received"]))[:length]

    per_stage = []
    adult_by_age = np.array([is_adult(float(age)) for age in ages], dtype=bool)
    for start, end, _expected, _source, label in ERIKSON_STAGES:
        low = start + shift
        high = end + shift
        shifted_mask = (ages >= low) & (ages < high)
        if not np.any(shifted_mask):
            continue
        # 平移后的阶段 bin 可能跨过实际成年阈值（18 岁）：按实际年龄切分，
        # 未成年段仍接收影响并进入 ratio 链，成年段才是结构性 0。
        segments: list[tuple[str, float, float, np.ndarray]] = []
        minor_mask = shifted_mask & ~adult_by_age
        if np.any(minor_mask):
            segments.append(("minor", low, min(high, ADULTHOOD_AGE), minor_mask))
        adult_mask = shifted_mask & adult_by_age
        if np.any(adult_mask):
            segments.append(("adult", max(low, ADULTHOOD_AGE), high, adult_mask))
        split_segment = len(segments) > 1

        for segment, seg_low, seg_high, mask in segments:
            is_adult_stage = segment == "adult"
            if split_segment:
                stage_name = f"{label}（{'成年段' if is_adult_stage else '未成年段'}）"
            else:
                stage_name = label
            staged_seed_means = [
                float(np.abs(np.asarray(series[:length])[mask]).mean())
                for series in staged["child_received"]
            ]
            constant_seed_means = [
                float(np.abs(np.asarray(series[:length])[mask]).mean())
                for series in constant["child_received"]
            ]
            raw_per_seed_ratios = [
                staged_value / max(constant_value, 1e-12)
                for staged_value, constant_value in zip(
                    staged_seed_means, constant_seed_means, strict=True,
                )
            ]
            staged_ensemble_mean = float(staged_ensemble[mask].mean())
            constant_ensemble_mean = float(constant_ensemble[mask].mean())
            if is_adult_stage:
                # 成年成员在 role_switch=1 下不接收影响：结构性 0，不参与比值链。
                observed_ratio = 0.0
                observed_ratio_sd = 0.0
                per_seed_ratios = [0.0 for _ in raw_per_seed_ratios]
                ratio_of_ensemble_means = 0.0
                ratio_note = (
                    "structural zero: adults do not receive influence under role_switch=1; "
                    "excluded from ratio chain"
                )
            else:
                observed_ratio = float(np.mean(raw_per_seed_ratios))
                observed_ratio_sd = (
                    float(np.std(raw_per_seed_ratios, ddof=1))
                    if len(raw_per_seed_ratios) > 1 else 0.0
                )
                per_seed_ratios = raw_per_seed_ratios
                ratio_of_ensemble_means = (
                    staged_ensemble_mean / constant_ensemble_mean
                    if constant_ensemble_mean > 1e-12 else 0.0
                )
                ratio_note = None
            stage_openness = float(openness[mask].mean())
            staged_clamped, staged_oscillation = _stage_diagnostics(
                staged, seg_low, seg_high,
            )
            constant_clamped, constant_oscillation = _stage_diagnostics(
                constant, seg_low, seg_high,
            )
            per_stage.append({
                "stage": stage_name,
                "parent_stage": label,
                "stage_segment": segment,
                "split_at_adulthood": split_segment,
                "age_range": [float(seg_low), float(seg_high)],
                "nominal_age_range": [float(start), float(end)],
                "shifted_stage_range": [float(low), float(high)],
                "stage_shift_years": shift,
                "n_steps": int(mask.sum()),
                "n_seeds": len(raw_per_seed_ratios),
                "staged_openness": stage_openness,
                "constant_openness": 0.50,
                "openness_ratio": stage_openness / 0.50,
                "observed_ratio": observed_ratio,
                "observed_ratio_sd": observed_ratio_sd,
                "raw_observed_ratio": float(np.mean(raw_per_seed_ratios)),
                "ratio_of_ensemble_means": ratio_of_ensemble_means,
                "per_seed_ratios": per_seed_ratios,
                "per_seed_staged_mean": staged_seed_means,
                "per_seed_constant_mean": constant_seed_means,
                "staged_mean_influence": staged_ensemble_mean,
                "constant_mean_influence": constant_ensemble_mean,
                "is_adult_stage": is_adult_stage,
                "structural_zero": is_adult_stage,
                "ratio_included": not is_adult_stage,
                "ratio_note": ratio_note,
                "staged_clamped_fraction": staged_clamped,
                "constant_clamped_fraction": constant_clamped,
                "staged_oscillation_fraction": staged_oscillation,
                "constant_oscillation_fraction": constant_oscillation,
            })

    ratio_rows = [row for row in per_stage if row["ratio_included"]]
    ratios = [row["observed_ratio"] for row in ratio_rows]
    weakening = [row for row in ratio_rows if row["staged_openness"] < 0.50]
    return {
        "per_stage": per_stage,
        "ratios": ratios,
        "ratio_chain_stages": [row["stage"] for row in ratio_rows],
        "structural_zero_stages": [row["stage"] for row in per_stage if row["structural_zero"]],
        "n_seeds": len(staged["child_received"]),
        "strength": float(strength),
        "stage_shift_years": shift,
        "estimator": (
            "within-seed ratio of stage mean |received| (staged / constant), "
            "averaged over seeds; adult stages excluded as structural zero"
        ),
        # 判据 1：效力随发展阶段单调下降（只含非成年阶段）
        "ratio_decreasing": all(b <= a * 1.05 + 1e-9 for a, b in itertools.pairwise(ratios)),
        # 判据 2：易感性低于 0.50 的非成年阶段，影响确实弱于恒定设定
        "weaker_when_openness_below_half": bool(
            weakening and all(row["observed_ratio"] < 1.0 for row in weakening)
        ),
        "diagnostics": diagnostics,
        "stable": stable,
        "amplification": [
            {"stage": row["stage"],
             "openness_ratio": row["openness_ratio"],
             "observed_ratio": row["observed_ratio"],
             "amplification_factor": (row["openness_ratio"] / row["observed_ratio"]
                                      if row["observed_ratio"] > 1e-12 else None)}
            for row in per_stage
        ],
    }


# ── E3 剂量-反应关系 ────────────────────────────────────────────────────────


def e3_dose_response(seeds: list[int], strengths: list[float],
                     extra_params: dict | None = None, steps: int = STEPS) -> dict:
    """影响强度 → 轨迹偏离：应单调增大，并呈现饱和。

    输出把**机制饱和**（剂量-反应趋于平缓）与**边界钳位**（状态量被
    [0, 1] 取值边界截断）分开：``saturation_observed`` 只在无钳位区间内
    检测；``clamping_observed`` / ``first_clamped_strength`` 单独报告。

    **适用范围**：本函数只测试阶段易感性臂（``use_life_stage_susceptibility=1``
    + ``role_switch=1``）。高强度（>=4，尤其 8/16）进入边界压力测试区间，
    用于暴露状态钳位与可信上限，不代表可解释的剂量-反应效应范围；恒定
    易感性对照臂不参与本函数的高强度边界测试（其稳定性由 E2 的
    ``diagnostics`` 单独诊断）。

    **配对设计**：同一 seed 下比较"有影响"与"无影响"的子代轨迹，再对差值取
    系综均值。跨种子直接比较会把种子间方差（本模型约 0.03）当作噪声，
    而机制效应只有 0.02 量级——配对后噪声来自种子内的随机时间序列，
    量级小得多，信噪比才能反映真实可分辨性。
    """
    baseline_by_seed = run_ensemble(seeds, {
        "influence_strength": 0.0,
        "use_life_stage_susceptibility": 1.0,
        "role_switch": 1.0,
        **(extra_params or {}),
    }, steps=steps)["child_happiness"]

    points = []
    for strength in strengths:
        ensemble = run_ensemble(seeds, {"influence_strength": strength,
                                        "use_life_stage_susceptibility": 1.0,
                                        "role_switch": 1.0,
                                        **(extra_params or {})}, steps=steps)
        paired = []
        for base_series, treat_series in zip(baseline_by_seed, ensemble["child_happiness"], strict=False):
            length = min(len(base_series), len(treat_series))
            if length == 0:
                continue
            paired.append(treat_series[:length] - base_series[:length])
        if not paired:
            continue
        stacked = np.vstack(paired)
        mean_deviation = np.abs(stacked.mean(axis=0))
        # 配对后的噪声：各 seed 偏离方向不一致的程度
        paired_noise = float(stacked.std(axis=0).mean())

        # 边界钳位：幸福被截断在 [0,1] 的帧占比。钳位会使系统对参数高度敏感，
        # 此时"剂量-反应"关系不再可信（实测 strength≥8 时近半帧触界）。
        clamped = 0
        total = 0
        for series in ensemble["child_happiness"]:
            array = np.asarray(series, dtype=float)
            clamped += int(np.sum((array <= 1e-9) | (array >= 1 - 1e-9)))
            total += int(array.size)

        points.append({
            "strength": float(strength),
            # 系综平均后的偏离幅度（机制的系统性效应）
            "mean_abs_deviation": float(mean_deviation.mean()),
            "max_abs_deviation": float(mean_deviation.max()),
            "final_deviation": float(mean_deviation[-1]),
            # 配对噪声：机制效应必须显著大于它才算可分辨
            "paired_noise": paired_noise,
            "snr": float(mean_deviation.mean() / max(paired_noise, 1e-12)),
            "clamped_fraction": float(clamped / total) if total else 0.0,
        })

    # 只在"未发生明显钳位"的区间判定单调性与饱和——钳位区间的变化由截断
    # 主导，不是机制本身的性质。
    clean = [p for p in points if p["clamped_fraction"] < CLAMP_LIMIT]
    clamped = [p for p in points if p["clamped_fraction"] >= CLAMP_LIMIT]
    clean_deviations = [p["mean_abs_deviation"] for p in clean]
    monotone_clean = all(b >= a - 1e-9 for a, b in itertools.pairwise(clean_deviations))
    saturation_strength = next(
        (clean[i]["strength"] for i in range(1, len(clean))
         if clean[i]["strength"] > 0
         and clean_deviations[i] > 0
         and (clean_deviations[i] - clean_deviations[i - 1])
             / max(clean_deviations[i], 1e-12) < 0.05),
        None,
    )
    return {
        "arm": "staged",
        "arm_params": {
            "use_life_stage_susceptibility": 1.0,
            "role_switch": 1.0,
        },
        "strengths": [float(strength) for strength in strengths],
        "boundary_test_strengths": [
            float(strength) for strength in strengths if float(strength) >= E3_BOUNDARY_TEST_MIN
        ],
        "applicability": (
            "staged susceptibility arm only; strengths >= 4 are boundary-clamping "
            "stress tests, not a credible dose-response range"
        ),
        "points": points,
        "monotone": bool(monotone_clean),
        "clean_upper_bound": max((p["strength"] for p in clean), default=None),
        # 机制饱和与边界钳位是两件事：前者是剂量-反应趋于平缓，
        # 后者是状态量被取值边界截断；这里分开报告。
        "saturation_observed": saturation_strength is not None,
        "saturation_strength": saturation_strength,
        "clamping_observed": bool(clamped),
        "first_clamped_strength": clamped[0]["strength"] if clamped else None,
        "clamp_limit": CLAMP_LIMIT,
    }


# ── E4 代际更新的滞后效应 ───────────────────────────────────────────────────


def e4_lagged_effect(seeds: list[int], strength: float = E4_STRENGTH,
                     extra_params: dict | None = None, steps: int = STEPS) -> dict:
    """父母影响是否在子代成年后仍留下可测差异（滞后效应）。

    **配对设计**：同一 seed 下比较"全程有影响"与"无影响"，对差值取系综均值。

    本模型的幸福是均值回归的，因此早期扰动会随时间衰减——预期成年后的
    差异远小于童年期。这里如实测量衰减幅度，而不是假定它必然持久。
    ``persists_into_adulthood`` 使用存在性阈值 SNR>1；敏感性 P5 另行采用更严格
    的 SNR>2 判据，两者差异为有意设计。

    仅使用阶段易感性臂（``use_life_stage_susceptibility=1``、``role_switch=1``）；
    ``diagnostics`` 输出该臂的触界比例、最大有效增益与稳定性，便于在失稳
    强度/参数组合下识别滞后效应是否仍可信。
    """
    full = run_ensemble(seeds, {"influence_strength": strength,
                                "use_life_stage_susceptibility": 1.0, "role_switch": 1.0,
                                **(extra_params or {})}, steps=steps)
    none = run_ensemble(seeds, {"influence_strength": 0.0, **(extra_params or {})}, steps=steps)

    ages = stack_mean(full["child_age"])
    paired = []
    for base_series, treat_series in zip(none["child_happiness"], full["child_happiness"], strict=False):
        length = min(len(base_series), len(treat_series), len(ages))
        if length == 0:
            continue
        paired.append(treat_series[:length] - base_series[:length])
    stacked = np.vstack(paired)
    length = stacked.shape[1]
    mean_deviation = stacked.mean(axis=0)
    paired_noise_series = stacked.std(axis=0)

    adult_mask = ages[:length] >= ADULTHOOD_AGE
    child_mask = ages[:length] < ADULTHOOD_AGE

    def summarize(mask):
        if not np.any(mask):
            return {"n": 0, "mean_deviation": 0.0, "max_deviation": 0.0,
                    "signed_mean": 0.0, "paired_noise": 0.0, "snr": 0.0}
        delta = mean_deviation[mask]
        noise = float(paired_noise_series[mask].mean())
        return {
            "n": int(mask.sum()),
            "mean_deviation": float(np.abs(delta).mean()),
            "max_deviation": float(np.abs(delta).max()),
            "signed_mean": float(delta.mean()),
            "paired_noise": noise,
            "snr": float(np.abs(delta).mean() / max(noise, 1e-12)),
        }

    childhood = summarize(child_mask)
    adulthood = summarize(adult_mask)
    diagnostics = _arm_diagnostics(full, strength)
    diagnostics["arm"] = "staged"
    return {
        "childhood": childhood,
        "adulthood": adulthood,
        "strength": float(strength),
        "diagnostics": diagnostics,
        # E4 只检验“成年后是否仍可分辨”（SNR>1）；敏感性 P5 使用更严格的 SNR>2 判据。
        "persistence_snr_threshold": 1.0,
        "persists_into_adulthood": bool(adulthood["snr"] > 1.0),
        "decay_ratio": float(
            adulthood["mean_deviation"] / max(childhood["mean_deviation"], 1e-12)
        ),
    }


# ── 主流程 ──────────────────────────────────────────────────────────────────


def main(argv=None) -> int:
    configure_console()
    parser = argparse.ArgumentParser(description="代际影响机制的验证实验")
    parser.add_argument("--seeds", type=int, default=6, help="系综种子数（降噪用）")
    parser.add_argument("--steps", type=int, default=STEPS)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--plot", type=Path)
    args = parser.parse_args(argv)

    seeds = [1000 + i for i in range(args.seeds)]
    report: dict = {"seeds": seeds, "steps": args.steps}

    print("=" * 78)
    print("E1  易感性阶梯（确定性的纯函数检验）")
    print("=" * 78)
    e1 = e1_susceptibility_staircase()
    report["e1"] = e1
    print(f"  单调性违例次数: {e1['monotone_violations']}（应为 0）")
    print(f"  阶段边界最大跳变: {e1['max_boundary_jump']:.2e}（应接近 0，表连续）")
    print(f"  {'阶段':<10}{'年龄中点':>10}{'理论值':>10}{'实际值':>10}")
    for plateau in e1["plateaus"]:
        flag = "" if abs(plateau["actual"] - plateau["expected"]) < 1e-9 else "  <-- 不符"
        print(f"  {plateau['stage']:<10}{plateau['age_mid']:>10.1f}"
              f"{plateau['expected']:>10.3f}{plateau['actual']:>10.3f}{flag}")

    print()
    print("=" * 78)
    print("E2  阶段易感性的实际效力（承受影响量之比 = 阶段/恒定）")
    print("=" * 78)
    e2 = e2_stage_profile(seeds, strength=E2_STRENGTH, steps=args.steps)
    report["e2"] = e2
    print(f"  {'阶段':<10}{'年龄区间':>12}{'步数':>6}{'易感性':>9}"
          f"{'易感性比':>10}{'效力比':>10}{'放大倍数':>11}")
    for row, amp in zip(e2["per_stage"], e2["amplification"], strict=False):
        age_range = f"{row['age_range'][0]:.0f}-{row['age_range'][1]:.0f}"
        factor = amp["amplification_factor"]
        factor_text = f"{factor:.2f}" if factor else "—"
        print(f"  {row['stage']:<10}{age_range:>12}{row['n_steps']:>6}"
              f"{row['staged_openness']:>9.4f}{row['openness_ratio']:>10.3f}"
              f"{row['observed_ratio']:>10.3f}{factor_text:>11}")
    print(f"  效力随发展阶段单调递减: {e2['ratio_decreasing']}（成年阶段结构性 0 已排除）")
    print(f"  易感性<0.50 的阶段影响确实更弱: {e2['weaker_when_openness_below_half']}")
    for arm_label, arm_diag in (("恒定臂", e2["diagnostics"]["constant"]),
                                ("阶段臂", e2["diagnostics"]["staged"])):
        print(f"  {arm_label}: 触界比例={arm_diag['clamped_fraction'] * 100:.2f}%"
              f"  振荡比例={arm_diag['oscillation_fraction'] * 100:.1f}%"
              f"  最大有效增益={arm_diag['max_effective_gain']:.3f}"
              f"  失稳={not arm_diag['stable']}")

    print()
    print("=" * 78)
    print("E3  剂量-反应关系（配对设计：同一 seed 下有无影响之差）")
    print("=" * 78)
    strengths = list(E3_STRENGTHS)
    e3 = e3_dose_response(seeds, strengths, steps=args.steps)
    report["e3"] = e3
    print(f"  {'强度':>8}{'平均偏离':>13}{'最大偏离':>13}{'配对噪声':>13}"
          f"{'信噪比':>9}{'触界比例':>11}")
    for point in e3["points"]:
        print(f"  {point['strength']:>8.1f}{point['mean_abs_deviation']:>13.6f}"
              f"{point['max_abs_deviation']:>13.6f}{point['paired_noise']:>13.6f}"
              f"{point['snr']:>9.2f}{point['clamped_fraction'] * 100:>10.2f}%")
    print(f"  无钳位区间内的单调递增: {e3['monotone']}"
          f"   可信强度上限: {e3['clean_upper_bound']}")
    print(f"  适用范围: {e3['applicability']}")
    saturation = e3["saturation_strength"]
    print(f"  机制饱和是否观测到: {e3['saturation_observed']}"
          + (f"（饱和强度 {saturation:g}）" if saturation is not None else ""))
    first_clamped = e3["first_clamped_strength"]
    print(f"  边界钳位是否出现: {e3['clamping_observed']}"
          + (f"（首个钳位强度 {first_clamped:g}，阈值 {e3['clamp_limit']:.2f}）"
             if first_clamped is not None else ""))

    print()
    print("=" * 78)
    print("E4  代际更新的滞后效应（配对设计）")
    print("=" * 78)
    e4 = e4_lagged_effect(seeds, strength=E4_STRENGTH, steps=args.steps)
    report["e4"] = e4
    child = e4["childhood"]
    adult = e4["adulthood"]
    print(f"  童年期偏离: 均值={child['mean_deviation']:.6f}  最大={child['max_deviation']:.6f}"
          f"  (n={child['n']})")
    print(f"  成年后偏离: 均值={adult['mean_deviation']:.6f}  最大={adult['max_deviation']:.6f}"
          f"  (n={adult['n']})")
    print(f"  配对噪声:   童年={child['paired_noise']:.6f}  成年后={adult['paired_noise']:.6f}")
    print(f"  信噪比:     童年={child['snr']:.2f}  成年后={adult['snr']:.2f}")
    print(f"  效应衰减比（成年后/童年）: {e4['decay_ratio']:.4f}")
    print(f"  差异在成年后仍可分辨: {e4['persists_into_adulthood']}")
    e4_diag = e4["diagnostics"]
    print(f"  阶段臂稳定性: 触界比例={e4_diag['clamped_fraction'] * 100:.2f}%"
          f"  最大有效增益={e4_diag['max_effective_gain']:.3f}"
          f"  稳定={e4_diag['stable']}")

    print()
    print("=" * 78)
    print("结论")
    print("=" * 78)
    best_snr = max((p["snr"] for p in e3["points"]), default=0.0)
    verdicts = [
        ("E1 易感性呈阶梯下降且边界连续", e1["monotone_violations"] == 0
         and e1["max_boundary_jump"] < 1e-3),
        ("E2 两臂均处于稳定区间（有效增益<1 且无显著触界）", e2["stable"]),
        ("E2 效力随发展阶段单调递减（成年阶段结构性 0 已排除）", e2["ratio_decreasing"]),
        ("E2 易感性<0.50 的非成年阶段影响更弱", e2["weaker_when_openness_below_half"]),
        ("E3 无钳位区间内剂量-反应单调", e3["monotone"]),
        ("E3 效应显著高于配对噪声（信噪比>2）", best_snr > 2.0),
        ("E4 影响在成年后仍留痕（信噪比>1）", e4["persists_into_adulthood"]),
    ]
    for label, passed in verdicts:
        print(f"  [{'通过' if passed else '未通过'}] {label}")
    report["verdicts"] = [{"claim": label, "passed": bool(passed)} for label, passed in verdicts]

    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n结构化结果已写入 {args.json}")

    if args.plot:
        _plot(report, args.plot)
        print(f"结果图已写入 {args.plot}")

    return 0


def _is_decreasing(values: list[float]) -> bool:
    """允许微小噪声的递减判定。"""
    return all(b <= a * 1.05 + 1e-9 for a, b in itertools.pairwise(values))


def _plot(report: dict, path: Path) -> None:
    """四张图：易感性曲线、影响量年龄剖面、剂量-反应、滞后效应。

    标签一律英文：图会被单独取出放进幻灯片，不应依赖系统中文字体。
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 4, figsize=(21, 4.6))

    # E1 易感性曲线
    curve = report["e1"]["curve_samples"]
    ages = [p["age"] for p in curve]
    values = [p["susceptibility"] for p in curve]
    axes[0].plot(ages, values, linewidth=2)
    for start, _end, _v, _s, _label in ERIKSON_STAGES:
        if start <= max(ages):
            axes[0].axvline(start, color="grey", linestyle=":", linewidth=0.8)
    axes[0].set_title("E1  Susceptibility by Erikson stage")
    axes[0].set_xlabel("age (years)")
    axes[0].set_ylabel("susceptibility")
    axes[0].set_ylim(0, 1)

    # E2 阶段易感性的效力（承受影响量之比 vs 易感性之比）；成年结构性 0 不画入比值链
    stages = [row for row in report["e2"]["per_stage"] if row.get("ratio_included", True)]
    positions = np.arange(len(stages))
    axes[1].bar(positions - 0.2, [r["openness_ratio"] for r in stages], 0.4,
                label="openness ratio", color="#4c72b0")
    axes[1].bar(positions + 0.2, [r["observed_ratio"] for r in stages], 0.4,
                label="realised influence ratio", color="#dd8452")
    axes[1].axhline(1.0, color="black", linewidth=0.8, linestyle=":")
    axes[1].set_xticks(positions)

    def _stage_plot_label(row: dict) -> str:
        base = STAGE_EN.get(row.get("parent_stage", row["stage"]), row["stage"])
        if row.get("split_at_adulthood"):
            return f"{base} ({row.get('stage_segment', 'minor')})"
        return base

    axes[1].set_xticklabels([_stage_plot_label(r) for r in stages], rotation=20)
    axes[1].set_title("E2  Stage susceptibility: realised effect")
    axes[1].set_ylabel("ratio (staged / constant)")
    axes[1].legend(fontsize=8)

    # E3 剂量-反应
    points = report["e3"]["points"]
    axes[2].plot([p["strength"] for p in points], [p["mean_abs_deviation"] for p in points],
                 marker="o", linewidth=2, label="paired mean deviation")
    axes[2].plot([p["strength"] for p in points], [p["paired_noise"] for p in points],
                 marker="s", linestyle="--", color="red", linewidth=1, label="paired noise")
    axes[2].set_xscale("symlog", linthresh=0.5)
    axes[2].set_title("E3  Dose-response: strength vs deviation")
    axes[2].set_xlabel("influence strength (log)")
    axes[2].set_ylabel("deviation")
    axes[2].legend(fontsize=8)
    # 标注钳位区间的起点（该区间结论不可信）
    clamped = [p for p in points if p["clamped_fraction"] >= 0.01]
    if clamped:
        axes[2].axvspan(clamped[0]["strength"] * 0.8, max(p["strength"] for p in points) * 1.2,
                        color="red", alpha=0.12)
        axes[2].text(clamped[0]["strength"], axes[2].get_ylim()[1] * 0.6,
                     "boundary\nclamping", fontsize=8, color="darkred")

    # E4 滞后效应：童年 vs 成年后的偏离幅度（含配对噪声参考）
    axes[3].bar(["childhood", "adulthood"],
                [report["e4"]["childhood"]["mean_deviation"],
                 report["e4"]["adulthood"]["mean_deviation"]], color="#55a868",
                label="paired mean deviation")
    axes[3].plot([-0.4, 0, 1, 1.4],
                 [0, report["e4"]["childhood"]["paired_noise"],
                  report["e4"]["adulthood"]["paired_noise"], 0],
                 color="red", linestyle="--", linewidth=1, label="paired noise")
    axes[3].set_title("E4  Lagged effect of parental influence")
    axes[3].set_ylabel("deviation")
    axes[3].legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    raise SystemExit(main())
