"""机制验证实验的度量口径测试。

覆盖三项容易静默漂移的口径：
1. E1 必须覆盖全部 7 个阶段（婴儿期取阶段起点，而不是跳过）；
2. E2 的效力比必须是 seed 内配对后再平均，而不是先平均再相除；
3. E3 必须把机制饱和与边界钳位分开报告。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from experiments.mechanism_validation import (
    e1_susceptibility_staircase,
    e2_stage_profile,
    e3_dose_response,
)
from family_abm.family.influence import ERIKSON_STAGES

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_e1_covers_all_seven_stages() -> None:
    e1 = e1_susceptibility_staircase()
    rows = e1["plateaus"]

    assert [row["stage"] for row in rows] == [stage[4] for stage in ERIKSON_STAGES]
    assert len(rows) == len(ERIKSON_STAGES) == 7

    infancy = rows[0]
    assert infancy["stage"] == "婴儿期"
    assert infancy["probe_kind"] == "entry"
    assert infancy["probe_age"] == pytest.approx(0.0)
    assert infancy["actual"] == pytest.approx(infancy["expected"])

    for row in rows[1:]:
        assert row["probe_kind"] == "midpoint"
        assert row["actual"] == pytest.approx(row["expected"], abs=1e-9)


def test_e2_uses_seed_paired_ratios() -> None:
    e2 = e2_stage_profile([1000, 1001], strength=4.0, steps=40)

    assert e2["n_seeds"] == 2
    assert e2["per_stage"], "40 步应至少覆盖一个阶段"
    for key in ("ratios", "ratio_decreasing", "weaker_when_openness_below_half"):
        assert key in e2

    for row in e2["per_stage"]:
        assert row["n_seeds"] == 2
        assert len(row["per_seed_ratios"]) == 2
        assert row["observed_ratio"] == pytest.approx(
            float(np.mean(row["per_seed_ratios"]))
        )
        assert row["observed_ratio_sd"] >= 0.0
        assert "ratio_of_ensemble_means" in row

    assert e2["ratios"] == [row["observed_ratio"] for row in e2["per_stage"]]


def test_e2_derived_table_labels_constant_and_ratio() -> None:
    """派生表必须把 0.50（恒定易感性）与 1.445（易感性之比）分列，并展示 SD。"""
    from tools import export_experiment_tables as tables

    data = json.loads(
        (REPO_ROOT / "experiments/results/mechanism_validation.json").read_text(encoding="utf-8")
    )
    text = tables.mechanism_section(data)
    e2_text = text.split("### E2", 1)[1].split("### E3", 1)[0]
    header = next(line for line in e2_text.splitlines() if line.startswith("| 阶段 | 阶段化易感性"))
    assert "恒定易感性" in header
    assert "易感性之比" in header
    assert "效力比 SD" in header

    first = data["e2"]["per_stage"][0]
    row = next(line for line in e2_text.splitlines() if line.startswith(f"| {first['stage']} |"))
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    assert cells[2] == f"{first['constant_openness']:.4f}"
    assert cells[3] == f"{first['openness_ratio']:.4f}"
    assert cells[5] == f"{first['observed_ratio_sd']:.3f}"


def test_e3_separates_saturation_from_clamping() -> None:
    e3 = e3_dose_response([1000], [0.0, 1.0], steps=40)
    strengths = [point["strength"] for point in e3["points"]]

    assert isinstance(e3["saturation_observed"], bool)
    assert isinstance(e3["clamping_observed"], bool)
    assert e3["clamp_limit"] == pytest.approx(0.01)

    if e3["saturation_observed"]:
        assert e3["saturation_strength"] in strengths
    else:
        assert e3["saturation_strength"] is None

    if e3["clamping_observed"]:
        assert e3["first_clamped_strength"] in strengths
    else:
        assert e3["first_clamped_strength"] is None
