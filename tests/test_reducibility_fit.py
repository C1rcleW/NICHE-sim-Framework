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
    STAGE_WINDOWS,
    build_verdicts,
    fit_reducibility,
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
