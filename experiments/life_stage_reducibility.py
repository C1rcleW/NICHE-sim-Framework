"""生命阶段可约性实验：常系数 ODE 能否刻画家庭聚合动力学？

研究问题
--------
家庭内的代际影响强度随子代发展阶段下降（"年长成员越来越难影响孩子"）。
这种**影响系数本身随时间变化**的结构，是否会让宏观聚合动力学无法被
单一常系数 ODE 描述？

设计
----
四代结构（祖辈 68 / 父辈 40 / 子代 12 / 幼子 4），使得 240 步内子代跨越
成年阈值、幼子经历多个发展阶段——"代际更新"因此在观测窗口内真实发生。

四种消融条件：

    C0  无影响            影响强度 = 0（基线）
    C1  影响恒定          易感性固定 0.50，与年龄无关
    C2  阶段易感性        易感性随埃里克森阶段下降
    C3  阶段易感性+角色切换  子代成年后转为施加影响

三类度量：

    1. 轨迹偏离：各条件相对同 seed C0 的聚合轨迹偏离（机制是否可见）
    2. 离散度趋势：成员间变异系数随时间的变化（累积优势：差距发散/收敛）
    3. 可约性：用常系数 ODE 拟合聚合轨迹的 R²（全窗口 vs 分段）

拟合口径
--------
- ``wellbeing`` 的 ``p`` 与 ``income`` 只以乘积 ``p * income`` 出现，固定
  ``income=1.0`` 消除不可辨识方向；此时 ``p`` 即有效乘积。
- 每个条件/窗口先尝试确定性起点，再运行 ``fit_robust`` 随机多起点，取最优；
  只跑随机起点会漏掉默认 p0 的好盆地。最终在多个 seed 上重复，报告 R² 的
  中位数与 min–max，而不是单个初值的点估计。
- 判定规则先写死在本文件：H1 = C2/C3 全窗口中位 R² 均低于 C1（≥0.05）；
  H2 = C2/C3 分段中位 R² 均高于各自全窗口（≥0.05）。结论只陈述这些条件
  是否成立，不把单点 R² 当作无条件结论。

预期
----
影响系数在 C1 中近似恒定、在 C2/C3 中随阶段快速变化。
因此 C2/C3 的"全窗口单一 ODE"拟合应比 C1 更差，而分段拟合能部分恢复。

用法
----
    python experiments/life_stage_reducibility.py
    python experiments/life_stage_reducibility.py --steps 240 --seeds 3 \
        --n-starts 8 --json results.json --plot fig.png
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

from experiments._console import configure_console
from family_abm import (
    Environment,
    FamilyMember,
    Household,
    Scheduler,
    Simulation,
    StateRecorder,
)
from family_abm.fitting.fitter import make_fitter

# ── 实验配置 ────────────────────────────────────────────────────────────────

SEED = 42
DEFAULT_SEEDS = 3
DEFAULT_N_STARTS = 8
FIT_SEED = 42
FIXED_INCOME = 1.0
# 随机起点会漏掉默认 p0 所在的好盆地；确定性起点保证不劣于单起点拟合。
DETERMINISTIC_STARTS = (0.05, 0.5, 2.0)

# 四代结构：让"代际更新"在观测窗口内真实发生
#   Child 12 岁 -> 240 步后 32 岁（跨越成年阈值）
#   Toddler 4 岁 -> 24 岁（完整经历学前期到成年）
FAMILIES = [
    ("Smith", [
        ("Grandfather", 68, "male", "elder"),
        ("Father", 40, "male", "parent"),
        ("Mother", 38, "female", "parent"),
        ("Child", 12, "male", "child"),
        ("Toddler", 4, "female", "child"),
    ]),
    ("Jones", [
        ("Grandmother", 64, "female", "elder"),
        ("Mother2", 34, "female", "parent"),
        ("Daughter", 12, "female", "child"),
    ]),
]

# 影响强度：诊断表明 ~4 时机制效应清晰可见（偏离 0.077）且未饱和
INFLUENCE_STRENGTH = 4.0

CONDITIONS = [
    ("C0", "无影响（基线）", {"influence_strength": 0.0}),
    ("C1", "影响恒定", {"influence_strength": INFLUENCE_STRENGTH,
                        "use_life_stage_susceptibility": 0.0, "role_switch": 0.0}),
    ("C2", "阶段易感性", {"influence_strength": INFLUENCE_STRENGTH,
                          "use_life_stage_susceptibility": 1.0, "role_switch": 0.0}),
    ("C3", "阶段易感性 + 角色切换", {"influence_strength": INFLUENCE_STRENGTH,
                                      "use_life_stage_susceptibility": 1.0, "role_switch": 1.0}),
]

# 阶段窗口（步 = 月），对齐子代的发展阶段：
#   Window A  子代 12->20 岁（青春期，易感性 0.28 快速下降）
#   Window B  子代 20->32 岁（成年，易感性稳定 0.15 且角色反转）
# C1 中易感性恒为 0.50，两窗口的影响系数相同；C2/C3 中两窗口显著不同。
STAGE_WINDOWS = [
    ("A 青春期(12-20岁)", 0, 96),
    ("B 成年后(20-32岁)", 96, 240),
]

STATE_COLUMNS = ["state_happiness", "state_stress"]

# 图表英文标签（图会被单独放进幻灯片，避免字体依赖）
EN_LABELS: dict[str, str] = {
    "A 青春期(12-20岁)": "A adolescence\n(12-20y)",
    "B 成年后(20-32岁)": "B adulthood\n(20-32y)",
    "无影响（基线）": "no influence\n(baseline)",
    "影响恒定": "constant\ninfluence",
    "阶段易感性": "stage\nsusceptibility",
    "阶段易感性 + 角色切换": "stage +\nrole switch",
}


# ── 仿真 ────────────────────────────────────────────────────────────────────


def run_condition(params: dict, steps: int = 240, seed: int = SEED):
    env = Environment()
    sim = Simulation(env, scheduler=Scheduler("sequential"), seed=seed)
    env.params = dict(params)

    for family_name, members in FAMILIES:
        household = Household(name=family_name, household_id=family_name.lower(), environment=env)
        env.add_agent(household)
        for index, (name, age, gender, role) in enumerate(members):
            household.add_member(FamilyMember(
                name=name, age=age, gender=gender, role_name=role,
                agent_id=f"{family_name.lower()}-{index}", environment=env,
            ))

    recorder = StateRecorder(record_agents=True)
    sim.add_recorder(recorder)
    sim.run(steps)
    return recorder.to_dataframe()


def aggregate(df, low=0, high=None):
    """家庭聚合轨迹：每时刻成员均值（宏观观测量）。"""
    members = df[df["agent_type"] == "FamilyMember"]
    members = members[members["time"] >= low]
    if high is not None:
        members = members[members["time"] < high]
    grouped = members.groupby("time")[STATE_COLUMNS].mean().dropna()
    grouped = grouped.reset_index()
    grouped.columns = ["time", "happiness", "stress"]
    return grouped


def trajectory_deviation(baseline: np.ndarray, other: np.ndarray) -> dict:
    """相对基线的偏离：用基线幅度归一化，便于跨状态量比较。"""
    n = min(len(baseline), len(other))
    delta = other[:n] - baseline[:n]
    scale = max(float(np.abs(baseline[:n]).mean()), 1e-9)
    return {
        "mean_abs": float(np.abs(delta).mean()),
        "max_abs": float(np.abs(delta).max()),
        "normalized": float(np.abs(delta).mean() / scale),
    }


def dispersion(df) -> list[dict]:
    """成员间变异系数随时间的变化——累积优势检验（+ 发散 / − 收敛）。"""
    members = df[df["agent_type"] == "FamilyMember"]
    records = []
    for column in STATE_COLUMNS:
        grouped = members.groupby("time")[column]
        mean = grouped.mean()
        std = grouped.std().fillna(0.0)
        cv = (std / mean.replace(0.0, np.nan)).dropna()
        if len(cv) < 5:
            continue
        slope = float(np.polyfit(cv.index.values.astype(float), cv.values.astype(float), 1)[0])
        records.append({
            "state": column,
            "first": float(cv.iloc[0]),
            "last": float(cv.iloc[-1]),
            "slope": slope,
            "direction": "diverging" if slope > 0 else "converging",
        })
    return records


def influence_intensity(df, low=0, high=None) -> dict:
    """影响系数（强度 × 易感性）的强度与变异，区分时间变异与截面变异。

    只统计数据帧 ``time > 0``（排除记录初始帧 t=0）：初始帧的易感性是成员构造值，
    尚未经历任何一步更新，把它混入时间变异会把初始帧差异误读为"随时间变化"。

    字段语义（均基于过滤后的成员行）：
    - ``temporal_std``：先对每个 agent 求其时间序列的 std（ddof=1），再对 agent 取均值；
      度量同一成员在时间上的变化（I-19 后年龄驱动的易感性刷新会体现为该值）。
    - ``cross_sectional_std``：先对每个时间点求跨 agent 的 std（ddof=1），再对
      时间点取均值；度量同一时刻成员之间的差异，而不是时间变化。
    - ``mean_openness`` / ``mean_received``：过滤后所有成员行的均值（received 取绝对值）。
    - 窗口内没有过滤后的行时返回 None，并保留计数与 ``initial_frame_excluded=True``。
    """
    members = df[df["agent_type"] == "FamilyMember"]
    members = members[members["time"] > 0]
    members = members[members["time"] >= low]
    if high is not None:
        members = members[members["time"] < high]
    if members.empty:
        return {
            "mean_openness": None,
            "temporal_std": None,
            "cross_sectional_std": None,
            "mean_received": None,
            "n_agents": 0,
            "n_timepoints": 0,
            "n_rows": 0,
            "initial_frame_excluded": True,
        }

    openness = members["state_susceptibility"].astype(float)
    received = members["state_influence_received"].abs().astype(float)
    per_agent_std = (
        members.groupby("agent_id")["state_susceptibility"]
        .std(ddof=1)
        .fillna(0.0)
    )
    per_time_std = (
        members.groupby("time")["state_susceptibility"]
        .std(ddof=1)
        .dropna()
    )
    return {
        "mean_openness": float(openness.mean()),
        "temporal_std": float(per_agent_std.mean()) if len(per_agent_std) else 0.0,
        "cross_sectional_std": float(per_time_std.mean()) if len(per_time_std) else 0.0,
        "mean_received": float(received.mean()),
        "n_agents": int(members["agent_id"].nunique()),
        "n_timepoints": int(members["time"].nunique()),
        "n_rows": len(members),
        "initial_frame_excluded": True,
    }


# ── 可约性：常系数 ODE 拟合 ─────────────────────────────────────────────────


def _make_fitter(model: str, income: float):
    return make_fitter(
        model,
        state_mapping={"happiness": "happiness", "stress": "stress"},
        income=income,
    )


def _fit_candidate(fitter, method: str) -> dict:
    summary = fitter.summary_json()
    return {
        "method": method,
        "r_squared": float(summary["r_squared"]) if summary.get("r_squared") is not None else None,
        "converged": bool(summary.get("converged")),
        "params": summary.get("params", {}),
        "params_at_bounds": summary.get("params_at_bounds", []),
    }


def fit_reducibility(
    df,
    window=None,
    model="wellbeing",
    *,
    n_starts: int = DEFAULT_N_STARTS,
    fit_seed: int = FIT_SEED,
    income: float = FIXED_INCOME,
) -> dict:
    """用常系数 ODE 拟合聚合轨迹，返回拟合优度与诊断。

    映射：``wellbeing`` 的状态变量是 (happiness, stress)，对应这里的两个聚合观测量。
    ``income`` 固定为 1.0：模型只通过 ``p * income`` 使用它，固定后才能唯一确定
    ``p`` 的有效乘积。

    拟合先尝试确定性起点（``DETERMINISTIC_STARTS``），再运行 ``fit_robust`` 的
    随机多起点，取 R² 最优的解。只跑随机起点可能漏掉默认 p0 所在的好盆地；
    把确定性起点纳入候选后，多起点策略才不劣于默认单起点。
    """
    low, high = (0, None) if window is None else window
    trajectory = aggregate(df, low, high)
    if len(trajectory) < 12:
        return {"error": "样本点过少", "n": len(trajectory), "n_starts": n_starts}
    candidates = []
    for scale in DETERMINISTIC_STARTS:
        method = f"p0={scale:g}"
        try:
            fitter = _make_fitter(model, income)
            fitter.fit_from_dataframe(trajectory, p0=[scale] * fitter.n_params)
            candidates.append(_fit_candidate(fitter, method))
        except Exception as exc:
            candidates.append({"method": method, "error": f"{type(exc).__name__}: {exc}"})
    try:
        fitter = _make_fitter(model, income)
        fitter.fit_robust(trajectory, n_starts=n_starts, seed=fit_seed)
        candidates.append(_fit_candidate(fitter, "fit_robust"))
    except Exception as exc:
        candidates.append({"method": "fit_robust", "error": f"{type(exc).__name__}: {exc}"})

    valid = [candidate for candidate in candidates if candidate.get("r_squared") is not None]
    if not valid:
        return {
            "error": "所有拟合起点均失败",
            "n": len(trajectory),
            "n_starts": n_starts,
            "income": income,
            "candidates": candidates,
        }
    best = max(valid, key=lambda candidate: float(candidate["r_squared"]))
    return {
        **best,
        "n": len(trajectory),
        "n_starts": n_starts,
        "income": income,
        "candidates": candidates,
    }


# ── 多种子聚合 ──────────────────────────────────────────────────────────────


def _summarize_values(values: list[float | None]) -> dict:
    finite = [float(v) for v in values if v is not None and np.isfinite(float(v))]
    if not finite:
        return {"median": None, "min": None, "max": None, "n": 0}
    return {
        "median": float(np.median(finite)),
        "min": float(np.min(finite)),
        "max": float(np.max(finite)),
        "n": len(finite),
    }


def summarize_fits(fits: list[dict]) -> dict:
    """把同一条件/窗口的多种子拟合汇总为分布；保留标量 median 供派生工具使用。"""
    r2_values = []
    samples = []
    converged = 0
    for fit in fits:
        r2 = fit.get("r_squared")
        samples.append({
            "seed": fit.get("seed"),
            "method": fit.get("method"),
            "r_squared": r2,
            "converged": bool(fit.get("converged")),
            "params": fit.get("params"),
            "params_at_bounds": fit.get("params_at_bounds", []),
            "error": fit.get("error"),
        })
        if r2 is not None and np.isfinite(float(r2)):
            r2_values.append(float(r2))
        if fit.get("converged"):
            converged += 1
    stats = _summarize_values(r2_values)
    first = fits[0] if fits else {}
    return {
        "r_squared": stats["median"],
        "r_squared_min": stats["min"],
        "r_squared_max": stats["max"],
        "r_squared_samples": samples,
        "converged_count": converged,
        "n_seeds": len(fits),
        "n": first.get("n"),
        "n_starts": first.get("n_starts"),
        "income": first.get("income"),
    }


def summarize_deviation(per_seed: list[dict]) -> dict:
    stats = _summarize_values([entry["mean_abs"] for entry in per_seed])
    normalized = _summarize_values([entry["normalized"] for entry in per_seed])
    return {
        "per_seed": per_seed,
        "mean_abs": stats["median"],
        "max_abs": max((entry["max_abs"] for entry in per_seed), default=0.0),
        "normalized": normalized["median"],
        "mean_abs_min": stats["min"],
        "mean_abs_max": stats["max"],
        "n_seeds": len(per_seed),
    }


def _median_metrics(entries: list[dict]) -> dict:
    if not entries:
        return {}
    metric_keys = ("mean_openness", "temporal_std", "cross_sectional_std", "mean_received")
    return {
        key: _summarize_values([entry.get(key) for entry in entries])["median"]
        for key in metric_keys
        if key in entries[0]
    }


def summarize_influence(per_seed: list[dict]) -> dict:
    return {
        "per_seed": per_seed,
        "overall": _median_metrics([entry["overall"] for entry in per_seed]),
        "window_a": _median_metrics([entry["window_a"] for entry in per_seed]),
        "window_b": _median_metrics([entry["window_b"] for entry in per_seed]),
    }


def summarize_dispersion(per_seed: list[list[dict]]) -> list[dict]:
    by_state: dict[str, list[dict]] = {}
    for records in per_seed:
        for record in records:
            by_state.setdefault(record["state"], []).append(record)

    result = []
    for state in STATE_COLUMNS:
        records = by_state.get(state)
        if not records:
            continue
        slopes = _summarize_values([record["slope"] for record in records])
        first = _summarize_values([record["first"] for record in records])
        last = _summarize_values([record["last"] for record in records])
        median_slope = slopes["median"]
        result.append({
            "state": state,
            "first": first["median"],
            "last": last["median"],
            "slope": median_slope,
            "slope_min": slopes["min"],
            "slope_max": slopes["max"],
            "direction": "diverging" if (median_slope or 0.0) > 0 else "converging",
            "n_seeds": len(records),
        })
    return result


# ── 判定 ────────────────────────────────────────────────────────────────────


def _condition_r2(results: dict, key: str, window: str | None = None) -> float | None:
    reducibility = results["conditions"].get(key, {}).get("reducibility", {})
    fit = reducibility.get("full", {}) if window is None else reducibility.get("stages", {}).get(window, {})
    value = fit.get("r_squared")
    return float(value) if isinstance(value, (int, float)) and np.isfinite(value) else None


def _stage_median(results: dict, key: str) -> float | None:
    values = [
        value for window, _, _ in STAGE_WINDOWS
        if (value := _condition_r2(results, key, window)) is not None
    ]
    return float(np.median(values)) if values else None


def build_verdicts(results: dict) -> tuple[list[dict], str, list[dict], list[dict]]:
    """按预先写死的 H1/H2 生成判定；返回 verdicts、结论标签、窗口中位数、弱拟合窗口。"""
    full = {key: _condition_r2(results, key) for key, _, _ in CONDITIONS}
    c1 = full["C1"]
    gaps = {
        "C2": None if c1 is None or full["C2"] is None else full["C2"] - c1,
        "C3": None if c1 is None or full["C3"] is None else full["C3"] - c1,
    }
    full_passed = all(gap is not None and gap <= -0.05 for gap in gaps.values())

    recovery = {}
    for key in ("C2", "C3"):
        base = full[key]
        stage_median = _stage_median(results, key)
        per_window = {}
        for window, _, _ in STAGE_WINDOWS:
            value = _condition_r2(results, key, window)
            per_window[window] = None if base is None or value is None else value - base
        recovery[key] = {
            "full": base,
            "stage_median": stage_median,
            "delta": None if base is None or stage_median is None else stage_median - base,
            "per_window": per_window,
        }
    recovery_passed = all(
        item["delta"] is not None and item["delta"] >= 0.05
        for item in recovery.values()
    )

    verdicts = [
        {
            "claim": "C2/C3 的全窗口中位 R² 均比 C1 低至少 0.05",
            "passed": full_passed,
            "effect": {
                "C1": c1,
                "C2": full["C2"],
                "C3": full["C3"],
                "gap_C2_vs_C1": gaps["C2"],
                "gap_C3_vs_C1": gaps["C3"],
            },
        },
        {
            "claim": "C2/C3 的分段中位 R² 均比各自全窗口高至少 0.05",
            "passed": recovery_passed,
            "effect": recovery,
        },
    ]

    if full_passed and recovery_passed:
        conclusion = "supported"
    elif full_passed:
        conclusion = "partial_full_window_only"
    elif recovery_passed:
        conclusion = "partial_stage_only"
    else:
        conclusion = "not_supported"

    medians = []
    weak = []
    for key, _, _ in CONDITIONS:
        stages = {window: _condition_r2(results, key, window) for window, _, _ in STAGE_WINDOWS}
        medians.append({"condition": key, "full": full[key], "stages": stages})
        for window, value in stages.items():
            if value is not None and value < 0.5:
                weak.append({"condition": key, "window": window, "r_squared": value})

    return verdicts, conclusion, medians, weak


# ── 主流程 ──────────────────────────────────────────────────────────────────


def main(argv=None) -> int:
    configure_console()
    parser = argparse.ArgumentParser(description="生命阶段可约性实验")
    parser.add_argument("--steps", type=int, default=240)
    parser.add_argument("--seeds", type=int, default=DEFAULT_SEEDS,
                        help="每个条件的仿真种子数（从 42 开始）")
    parser.add_argument("--n-starts", type=int, default=DEFAULT_N_STARTS,
                        help="fit_robust 的起点数")
    parser.add_argument("--fit-seed", type=int, default=FIT_SEED,
                        help="fit_robust 随机起点的 seed")
    parser.add_argument("--json", type=Path, help="结构化结果写入 JSON")
    parser.add_argument("--plot", type=Path, help="结果图写入 PNG")
    args = parser.parse_args(argv)

    if args.seeds < 2:
        raise SystemExit("--seeds 至少为 2：单一种子无法报告 R² 分布。")
    if args.n_starts < 1:
        raise SystemExit("--n-starts 至少为 1。")

    seeds = [SEED + index for index in range(args.seeds)]
    results: dict = {
        "steps": args.steps,
        "seeds": seeds,
        "influence_metric": {
            "initial_frame": "excluded (time > 0)",
            "temporal_std": "mean within-agent temporal std over time (ddof=1)",
            "cross_sectional_std": "mean between-agent std per time point (ddof=1)",
            "mean_openness": "mean state_susceptibility over filtered member rows",
            "mean_received": "mean absolute state_influence_received over filtered member rows",
        },
        "fit_settings": {
            "model": "wellbeing",
            "state_mapping": {"happiness": "happiness", "stress": "stress"},
            "fixed_params": {"income": FIXED_INCOME},
            "method": "deterministic_starts + fit_robust",
            "deterministic_starts": list(DETERMINISTIC_STARTS),
            "n_starts": args.n_starts,
            "start_seed": args.fit_seed,
        },
        "conditions": {},
    }

    per_seed: dict[str, dict] = {}
    for seed in seeds:
        print(f"\n{'=' * 76}")
        print(f"seed {seed}（{len(CONDITIONS)} 个条件）")
        print("=" * 76)

        dfs = {}
        happiness = {}
        for key, _label, params in CONDITIONS:
            dfs[key] = run_condition(params, steps=args.steps, seed=seed)
            happiness[key] = aggregate(dfs[key])["happiness"].values

        baseline = happiness["C0"]
        for key, label, params in CONDITIONS:
            df = dfs[key]
            if key == "C0":
                deviation = {"mean_abs": 0.0, "max_abs": 0.0, "normalized": 0.0, "seed": seed}
            else:
                deviation = {**trajectory_deviation(baseline, happiness[key]), "seed": seed}

            full = fit_reducibility(
                df, n_starts=args.n_starts, fit_seed=args.fit_seed,
            )
            full["seed"] = seed
            stages = {}
            for stage_label, low, high in STAGE_WINDOWS:
                if high > args.steps:
                    continue
                fit = fit_reducibility(
                    df, (low, high), n_starts=args.n_starts, fit_seed=args.fit_seed,
                )
                fit["seed"] = seed
                stages[stage_label] = fit

            intensity = influence_intensity(df)
            intensity_a = influence_intensity(df, *STAGE_WINDOWS[0][1:])
            intensity_b = influence_intensity(df, *STAGE_WINDOWS[1][1:])

            per_seed.setdefault(key, {"label": label, "params": params, "entries": []})["entries"].append({
                "seed": seed,
                "deviation": deviation,
                "influence": {
                    "seed": seed,
                    "overall": intensity,
                    "window_a": intensity_a,
                    "window_b": intensity_b,
                },
                "reducibility": {"full": full, "stages": stages},
                "dispersion": dispersion(df),
            })

            print(f"  {key}: full R²={_fmt(full.get('r_squared'))}"
                  + "".join(
                      f"  {stage[:1]}={_fmt(stages[stage].get('r_squared'))}"
                      for stage, _, _ in STAGE_WINDOWS if stage in stages
                  ))

    for key, label, params in CONDITIONS:
        entries = per_seed[key]["entries"]
        results["conditions"][key] = {
            "label": label,
            "params": params,
            "deviation": summarize_deviation([entry["deviation"] for entry in entries]),
            "influence": summarize_influence([entry["influence"] for entry in entries]),
            "reducibility": {
                "full": summarize_fits([entry["reducibility"]["full"] for entry in entries]),
                "stages": {
                    stage: summarize_fits([
                        entry["reducibility"]["stages"][stage]
                        for entry in entries
                        if stage in entry["reducibility"]["stages"]
                    ])
                    for stage, _, _ in STAGE_WINDOWS
                    if any(stage in entry["reducibility"]["stages"] for entry in entries)
                },
            },
            "dispersion": summarize_dispersion([entry["dispersion"] for entry in entries]),
        }

    verdicts, conclusion, medians, weak = build_verdicts(results)
    results["verdicts"] = verdicts
    results["conclusion"] = conclusion
    results["window_medians"] = medians
    results["weak_fit_windows"] = weak
    results["caveats"] = [
        "in-sample fit on the same trajectory used for fitting; no held-out segment",
        "best-of-n_starts R² is optimistic; conditions are compared with the same settings",
        "one simulated trajectory per seed; the distribution is across seeds, not within-seed uncertainty",
        "income is fixed at 1.0 because p and income enter the model only as a product",
    ]

    print(f"\n{'=' * 76}")
    print("汇总（中位数）")
    print("=" * 76)
    header = (f"{'条件':<30}{'轨迹偏离':>10}{'时间σ':>10}{'截面σ':>10}{'全窗口R²':>11}"
              + "".join(f"{lab[:6]:>10}" for lab, _, _ in STAGE_WINDOWS))
    print(header)
    print("-" * len(header))
    for key, label, _ in CONDITIONS:
        entry = results["conditions"][key]
        influence = entry["influence"]["overall"]
        stages = entry["reducibility"]["stages"]
        row = (f"{key + ' ' + label:<30}"
               f"{_fmt(entry['deviation']['mean_abs']):>10}"
               f"{_fmt(influence['temporal_std']):>10}"
               f"{_fmt(influence['cross_sectional_std']):>10}"
               f"{_fmt(entry['reducibility']['full'].get('r_squared')):>11}")
        for stage, _, _ in STAGE_WINDOWS:
            row += f"{_fmt(stages.get(stage, {}).get('r_squared')):>10}"
        print(row)

    print("\n可约性分布（中位 [min–max]，n seeds）：")
    for key, _, _ in CONDITIONS:
        full = results["conditions"][key]["reducibility"]["full"]
        print(f"  {key} full={_fmt(full.get('r_squared'))} "
              f"[{_fmt(full.get('r_squared_min'))}, {_fmt(full.get('r_squared_max'))}]"
              f"  n={full.get('n_seeds')}  converged={full.get('converged_count')}")
        for stage, _, _ in STAGE_WINDOWS:
            fit = results["conditions"][key]["reducibility"]["stages"].get(stage)
            if fit:
                print(f"      {stage}: {_fmt(fit.get('r_squared'))} "
                      f"[{_fmt(fit.get('r_squared_min'))}, {_fmt(fit.get('r_squared_max'))}]")

    print("\n判定：")
    for verdict in verdicts:
        print(f"  [{'成立' if verdict['passed'] else '不成立'}] {verdict['claim']}")
    print(f"  结论标签: {conclusion}")
    if weak:
        print("  描述性弱拟合窗口（中位 R² < 0.5）："
              + "；".join(f"{item['condition']} {item['window']}={_fmt(item['r_squared'])}"
                         for item in weak))
    else:
        print("  描述性弱拟合窗口（中位 R² < 0.5）：无")

    print("\n成员间离散度趋势（中位斜率）：")
    for key, _label, _params in CONDITIONS:
        for record in results["conditions"][key]["dispersion"]:
            print(f"  {key} {record['state']:<18} {record['direction']:<11} "
                  f"slope={_fmt(record['slope'])}  首={_fmt(record['first'])} 末={_fmt(record['last'])}")

    if args.json:
        args.json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n结构化结果已写入 {args.json}")

    if args.plot:
        _plot(results, args.plot)
        print(f"结果图已写入 {args.plot}")

    return 0


def _fmt(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float) and not np.isfinite(value):
        return "非有限"
    return f"{value:.4f}"


def _plot(results: dict, path: Path) -> None:
    """三张图：轨迹偏离、分段 R²、易感性的成员内时间变异与成员间截面变异。

    图表标签一律用英文：中文字形依赖系统字体（DejaVu Sans 无 CJK 字形，
    中文会渲染成方块），而实验图常被单独取出放进幻灯片，不应带上字体依赖。
    中文说明见 README。
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    keys = list(results["conditions"])
    labels = [f"{key}\n{EN_LABELS.get(results['conditions'][key]['label'], results['conditions'][key]['label'])}"
              for key in keys]

    fig, axes = plt.subplots(1, 3, figsize=(17, 5))

    axes[0].bar(labels, [results["conditions"][k]["deviation"]["mean_abs"] for k in keys],
                color="#4c72b0")
    axes[0].set_title("Aggregate trajectory deviation (vs C0)")
    axes[0].set_ylabel("Mean absolute deviation")
    axes[0].tick_params(axis="x", labelsize=8)

    windows = [lab for lab, _, _ in STAGE_WINDOWS
               if lab in results["conditions"][keys[0]]["reducibility"]["stages"]]
    width = 0.8 / max(1, len(keys))
    positions = np.arange(len(windows))
    all_values = []
    for index, key in enumerate(keys):
        fits = [results["conditions"][key]["reducibility"]["stages"][lab] for lab in windows]
        values = [fit["r_squared"] if fit.get("r_squared") is not None else 0.0 for fit in fits]
        lower = [value - (fit["r_squared_min"] if fit.get("r_squared_min") is not None else value)
                 for value, fit in zip(values, fits, strict=True)]
        upper = [(fit["r_squared_max"] if fit.get("r_squared_max") is not None else value) - value
                 for value, fit in zip(values, fits, strict=True)]
        axes[1].bar(positions + index * width, values, width, label=key,
                    yerr=[lower, upper], capsize=2)
        all_values.extend(values)
        all_values.extend(
            value for fit in fits
            if (value := fit.get("r_squared_min")) is not None
        )
        all_values.extend(
            value for fit in fits
            if (value := fit.get("r_squared_max")) is not None
        )
    axes[1].set_xticks(positions + 0.4 - width / 2)
    axes[1].set_xticklabels([EN_LABELS.get(lab, lab) for lab in windows], rotation=10)
    axes[1].set_title("Constant-coefficient ODE fit per life stage")
    axes[1].set_ylabel("R² (median, min–max)")
    axes[1].set_ylim(min(-0.05, min(all_values, default=0.0) - 0.05), 1)
    axes[1].legend(fontsize=8)

    temporal = [
        results["conditions"][k]["influence"]["overall"].get("temporal_std") or 0.0
        for k in keys
    ]
    cross_sectional = [
        results["conditions"][k]["influence"]["overall"].get("cross_sectional_std") or 0.0
        for k in keys
    ]
    positions = np.arange(len(keys))
    bar_width = 0.38
    axes[2].bar(positions - bar_width / 2, temporal, bar_width,
                label="temporal (within-agent)", color="#dd8452")
    axes[2].bar(positions + bar_width / 2, cross_sectional, bar_width,
                label="cross-sectional (between-agent)", color="#8172b3")
    axes[2].set_xticks(positions)
    axes[2].set_xticklabels(labels, fontsize=8)
    axes[2].set_title("Susceptibility variation: temporal vs cross-sectional")
    axes[2].set_ylabel("Mean susceptibility std")
    axes[2].legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    raise SystemExit(main())
