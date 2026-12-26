"""可约性实验的拟合口径测试。

覆盖复审关注的三点：
1. ``wellbeing`` 的 ``income`` 固定后，合成数据能被稳健拟合恢复；
2. 多起点设置与拟合诊断被记录到结果中；
3. 多种子聚合返回中位数与 min–max 分布，而不是单点。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.integrate import solve_ivp

from experiments.life_stage_reducibility import (
    CONDITIONS,
    STAGE_WINDOWS,
    build_verdicts,
    fit_reducibility,
    influence_intensity,
    run_condition,
    summarize_fits,
)
from family_abm import wellbeing_balance

REPO_ROOT = Path(__file__).resolve().parent.parent


def _verdict_results(full: dict[str, float], stages: dict[str, tuple[float, float]]) -> dict:
    return {
        "conditions": {
            key: {
                "reducibility": {
                    "full": {"r_squared": value},
                    "stages": {
                        window: {"r_squared": stages[key][index]}
                        for index, (window, _, _) in enumerate(STAGE_WINDOWS)
                    },
                },
            }
            for key, value in full.items()
        },
    }


def _synthetic_trajectory(steps: int = 60) -> pd.DataFrame:
    t = np.arange(steps, dtype=float)
    solution = solve_ivp(
        lambda _t, y: wellbeing_balance(_t, list(y), 0.05, 0.5, 0.4, 0.2, income=1.0),
        [0, steps - 1], [0.5, 0.3], t_eval=t, method="RK45",
    )
    return pd.DataFrame({
        "time": t,
        "state_happiness": solution.y[0],
        "state_stress": solution.y[1],
        "agent_type": "FamilyMember",
    })


def test_fit_reducibility_recovers_synthetic_model() -> None:
    df = _synthetic_trajectory()
    result = fit_reducibility(df, n_starts=2, fit_seed=7)

    assert result["r_squared"] == pytest.approx(1.0, abs=1e-3)
    assert result["converged"] is True
    assert result["n_starts"] == 2
    assert result["income"] == 1.0
    assert result["n"] == len(df)
    methods = {candidate["method"] for candidate in result["candidates"]}
    assert {"p0=0.5", "fit_robust"} <= methods
    candidate_r2 = [
        candidate["r_squared"] for candidate in result["candidates"]
        if candidate.get("r_squared") is not None
    ]
    assert result["r_squared"] == pytest.approx(max(candidate_r2))


def test_fit_reducibility_rejects_too_short_trajectory() -> None:
    df = _synthetic_trajectory(steps=8)
    result = fit_reducibility(df, n_starts=1)
    assert result["error"] == "样本点过少"
    assert result["n"] == len(df)


def test_build_verdicts_supports_and_rejects_pre_registered_patterns() -> None:
    supported = _verdict_results(
        {"C0": 0.8, "C1": 0.8, "C2": 0.5, "C3": 0.5},
        {"C0": (0.8, 0.8), "C1": (0.8, 0.8), "C2": (0.8, 0.8), "C3": (0.8, 0.8)},
    )
    verdicts, conclusion, medians, _weak = build_verdicts(supported)
    assert all(verdict["passed"] for verdict in verdicts)
    assert conclusion == "supported"
    assert len(medians) == 4

    rejected = _verdict_results(
        {"C0": 0.8, "C1": 0.8, "C2": 0.9, "C3": 0.7},
        {"C0": (0.8, 0.8), "C1": (0.8, 0.8), "C2": (0.9, 0.9), "C3": (0.7, 0.7)},
    )
    verdicts, conclusion, medians, _weak = build_verdicts(rejected)
    assert not any(verdict["passed"] for verdict in verdicts)
    assert conclusion == "not_supported"
    assert len(medians) == 4


def test_summarize_fits_reports_distribution() -> None:
    fits = [
        {"seed": 42, "r_squared": 0.1, "converged": True, "n": 10, "n_starts": 8, "income": 1.0},
        {"seed": 43, "r_squared": 0.3, "converged": True, "n": 10, "n_starts": 8, "income": 1.0},
        {"seed": 44, "r_squared": None, "converged": False, "n": 10, "n_starts": 8,
         "income": 1.0, "error": "All fitting attempts failed."},
    ]
    summary = summarize_fits(fits)

    assert summary["r_squared"] == pytest.approx(0.2)
    assert summary["r_squared_min"] == pytest.approx(0.1)
    assert summary["r_squared_max"] == pytest.approx(0.3)
    assert summary["converged_count"] == 2
    assert summary["n_seeds"] == 3
    assert summary["r_squared_samples"][0]["seed"] == 42


def test_result_json_records_distribution_and_verdicts() -> None:
    path = REPO_ROOT / "experiments/results/life_stage_reducibility.json"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert len(data["seeds"]) >= 2
    assert data["fit_settings"]["fixed_params"]["income"] == 1.0
    assert data["fit_settings"]["n_starts"] >= 1
    assert data["verdicts"] and data["conclusion"]
    assert "weak_fit_windows" in data

    full = data["conditions"]["C1"]["reducibility"]["full"]
    assert len(full["r_squared_samples"]) == len(data["seeds"])
    assert full["r_squared_min"] <= full["r_squared"] <= full["r_squared_max"]


def _influence_df(rows: list[tuple[int, str, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "time": time,
                "agent_id": agent_id,
                "agent_type": "FamilyMember",
                "state_susceptibility": openness,
                "state_influence_received": received,
            }
            for time, agent_id, openness, received in rows
        ]
    )


def test_influence_intensity_separates_temporal_and_cross_sectional_std() -> None:
    """截面 std 不把成员间差异算作时间变异；t=0 初始帧不进入任何指标。"""
    rows = [
        # t=0 故意放极端初始值与非零 received，若未排除会污染结果
        (0, "a", 0.95, 10.0),
        (0, "b", 0.05, 10.0),
        (1, "a", 0.5, 0.2),
        (1, "b", 0.8, 0.2),
        (2, "a", 0.5, 0.4),
        (2, "b", 0.8, 0.4),
        (3, "a", 0.5, 0.6),
        (3, "b", 0.8, 0.6),
    ]
    metric = influence_intensity(_influence_df(rows))

    assert metric["initial_frame_excluded"] is True
    assert metric["n_rows"] == 6
    assert metric["n_agents"] == 2
    assert metric["n_timepoints"] == 3
    assert metric["temporal_std"] == pytest.approx(0.0, abs=1e-12)
    expected_cross = float(pd.Series([0.5, 0.8]).std(ddof=1))
    assert metric["cross_sectional_std"] == pytest.approx(expected_cross)
    assert metric["mean_openness"] == pytest.approx((0.5 + 0.8) / 2)
    assert metric["mean_received"] == pytest.approx(0.4)
    assert "std_openness" not in metric


def test_influence_intensity_reports_within_agent_temporal_change() -> None:
    rows = [
        (1, "a", 0.4, 0.1), (2, "a", 0.6, 0.1), (3, "a", 0.8, 0.1),
        (1, "b", 0.8, 0.2), (2, "b", 0.6, 0.2), (3, "b", 0.4, 0.2),
    ]
    metric = influence_intensity(_influence_df(rows))

    expected_temporal = float(
        _influence_df(rows).groupby("agent_id")["state_susceptibility"].std(ddof=1).mean()
    )
    expected_cross = float(
        _influence_df(rows).groupby("time")["state_susceptibility"].std(ddof=1).mean()
    )
    assert metric["temporal_std"] == pytest.approx(expected_temporal)
    assert metric["cross_sectional_std"] == pytest.approx(expected_cross)
    assert metric["temporal_std"] > 0.0


def test_influence_intensity_empty_after_initial_frame_returns_none() -> None:
    metric = influence_intensity(_influence_df([(0, "a", 0.5, 0.0)]))
    assert metric["temporal_std"] is None
    assert metric["cross_sectional_std"] is None
    assert metric["mean_openness"] is None
    assert metric["mean_received"] is None
    assert metric["n_rows"] == 0
    assert metric["initial_frame_excluded"] is True


def test_real_condition_metrics_c1_has_zero_temporal_variation() -> None:
    """I-19 每步刷新后：C0 是年龄曲线的真实时间变异，C1 恒 0.50 应无变异。"""
    frames = {
        key: run_condition(dict(params), steps=24, seed=42)
        for key, _label, params in CONDITIONS
    }
    metrics = {key: influence_intensity(df) for key, df in frames.items()}

    assert metrics["C0"]["temporal_std"] > 0.0, "C0 仍应按年龄曲线刷新易感性"
    for key in ("C1", "C3"):
        assert metrics[key]["temporal_std"] >= 0.0
    assert metrics["C1"]["temporal_std"] == pytest.approx(0.0, abs=1e-12)
    assert metrics["C1"]["cross_sectional_std"] == pytest.approx(0.0, abs=1e-12)
    for key in ("C2", "C3"):
        assert metrics[key]["temporal_std"] > 0.0, f"{key} 应显示真实的正时间变异"


def test_reducibility_plot_uses_new_influence_fields(tmp_path) -> None:
    from experiments.life_stage_reducibility import _plot

    conditions = {}
    for index, (key, label, _params) in enumerate(CONDITIONS):
        conditions[key] = {
            "label": label,
            "deviation": {"mean_abs": 0.01 * index},
            "influence": {
                "overall": {
                    "temporal_std": 0.1 * index,
                    "cross_sectional_std": 0.05 * index,
                },
            },
            "reducibility": {
                "stages": {
                    lab: {
                        "r_squared": 0.5,
                        "r_squared_min": 0.4,
                        "r_squared_max": 0.6,
                    }
                    for lab, _, _ in STAGE_WINDOWS
                },
            },
        }
    out = tmp_path / "reducibility.png"
    _plot({"conditions": conditions}, out)
    assert out.is_file() and out.stat().st_size > 0
