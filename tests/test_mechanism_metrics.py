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
    CLAMP_LIMIT,
    E2_STRENGTH,
    e1_susceptibility_staircase,
    e2_stage_profile,
    e3_dose_response,
    e4_lagged_effect,
)
from family_abm.family.influence import ADULTHOOD_AGE, ERIKSON_STAGES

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
    """派生表必须把恒定易感性与易感性之比分列，并标明比值链与稳定性诊断。"""
    from tools import export_experiment_tables as tables

    data = json.loads(
        (REPO_ROOT / "experiments/results/mechanism_validation.json").read_text(encoding="utf-8")
    )
    text = tables.mechanism_section(data)
    e2_text = text.split("### E2", 1)[1].split("### E3", 1)[0]
    header = next(line for line in e2_text.splitlines()
                  if line.startswith("| 阶段 | 进入比值链 |"))
    for column in ("恒定易感性", "易感性之比", "效力比 SD", "原始效力比",
                   "阶段触界", "恒定触界", "阶段振荡", "恒定振荡"):
        assert column in header

    first = data["e2"]["per_stage"][0]
    row = next(line for line in e2_text.splitlines() if line.startswith(f"| {first['stage']} |"))
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    assert cells[1] == "是"
    assert cells[3] == f"{first['constant_openness']:.4f}"
    assert cells[4] == f"{first['openness_ratio']:.4f}"
    assert cells[5] == f"**{first['observed_ratio']:.3f}**"
    assert cells[6] == f"{first['observed_ratio_sd']:.3f}"
    assert cells[7] == f"{first['raw_observed_ratio']:.3f}"
    adult = data["e2"]["per_stage"][-1]
    if adult.get("structural_zero"):
        adult_row = next(line for line in e2_text.splitlines()
                         if line.startswith(f"| {adult['stage']} |"))
        adult_cells = [cell.strip() for cell in adult_row.strip("|").split("|")]
        assert adult_cells[1] == "否（结构性 0）"
        assert "触界比例" in e2_text and "振荡比例" in e2_text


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


def test_e2_stable_strength_has_small_clamping_and_adult_structural_zero() -> None:
    """E2 稳定强度下两臂均稳定；成年阶段结构性 0 且不参与 ratio 链。"""
    e2 = e2_stage_profile([1000], strength=E2_STRENGTH, steps=180)
    assert e2["stable"] is True
    assert e2["strength"] == pytest.approx(E2_STRENGTH)
    assert e2["ratio_decreasing"] is True

    for arm in ("constant", "staged"):
        diag = e2["diagnostics"][arm]
        assert diag["clamped_fraction"] < CLAMP_LIMIT
        assert diag["max_effective_gain"] < 1.0
        assert diag["gain_unstable"] is False
        assert diag["stable"] is True
        assert diag["oscillation_fraction"] >= 0.0

    adult = next(row for row in e2["per_stage"] if row["stage"] == "成年早期")
    assert adult["is_adult_stage"] is True
    assert adult["structural_zero"] is True
    assert adult["ratio_included"] is False
    assert adult["observed_ratio"] == 0.0
    assert adult["per_seed_ratios"] == [0.0]
    assert "成年早期" in e2["structural_zero_stages"]
    assert "成年早期" not in e2["ratio_chain_stages"]
    assert e2["ratios"] == [
        row["observed_ratio"] for row in e2["per_stage"] if row["ratio_included"]
    ]


def test_e2_diagnostics_detect_unstable_high_strength_arm() -> None:
    """旧的高强度设置（strength=4）应被诊断标记为触界/振荡失稳，而非正常结论。"""
    e2 = e2_stage_profile([1000], strength=4.0, steps=180)
    assert e2["stable"] is False
    constant = e2["diagnostics"]["constant"]
    assert constant["clamped_fraction"] >= CLAMP_LIMIT
    assert constant["max_effective_gain"] >= 1.0
    assert constant["gain_unstable"] is True
    assert constant["oscillation_fraction"] > 0.3
    assert constant["stable"] is False
    assert e2["diagnostics"]["staged"]["max_effective_gain"] >= 1.0


def test_e3_reports_staged_only_applicability() -> None:
    e3 = e3_dose_response([1000], [0.0, 1.0, 4.0], steps=40)
    assert e3["arm"] == "staged"
    assert e3["arm_params"] == {
        "use_life_stage_susceptibility": 1.0,
        "role_switch": 1.0,
    }
    assert e3["strengths"] == [0.0, 1.0, 4.0]
    assert e3["boundary_test_strengths"] == [4.0]
    assert "staged" in e3["applicability"] and "boundary" in e3["applicability"]


def test_e4_reports_stability_diagnostics() -> None:
    e4 = e4_lagged_effect([1000], strength=1.0, steps=40)
    diag = e4["diagnostics"]
    assert e4["strength"] == pytest.approx(1.0)
    assert diag["arm"] == "staged"
    assert diag["max_effective_gain"] < 1.0
    assert diag["clamped_fraction"] < CLAMP_LIMIT
    assert diag["stable"] is True


@pytest.mark.parametrize("shift", [-3.0, -2.0, 2.0, 3.0])
def test_e2_splits_shifted_bins_at_actual_adulthood(shift: float) -> None:
    """平移后的阶段 bin 跨过成年阈值时必须切分，不能整段按名义起点判定。"""
    e2 = e2_stage_profile(
        [1000],
        strength=E2_STRENGTH,
        extra_params={"stage_shift_years": shift},
        steps=180,
    )
    rows = e2["per_stage"]
    assert len({row["stage"] for row in rows}) == len(rows), "阶段行名称必须唯一"
    for row in rows:
        low, high = row["age_range"]
        assert low < high
        assert not (low < ADULTHOOD_AGE < high), f"行跨越 18 岁阈值却未切分：{row}"
        if low < ADULTHOOD_AGE:
            assert row["is_adult_stage"] is False
            assert row["structural_zero"] is False
            assert row["ratio_included"] is True
            assert row["stage_segment"] == "minor"
            assert row["observed_ratio"] == pytest.approx(row["raw_observed_ratio"])
        else:
            assert row["is_adult_stage"] is True
            assert row["structural_zero"] is True
            assert row["ratio_included"] is False
            assert row["stage_segment"] == "adult"
            assert row["observed_ratio"] == 0.0
    assert e2["ratio_chain_stages"] == [
        row["stage"] for row in rows if row["ratio_included"]
    ]
    assert e2["structural_zero_stages"] == [
        row["stage"] for row in rows if row["structural_zero"]
    ]

    parent = "成年早期" if shift < 0 else "青春期"
    crossing = [
        row for row in rows if row["parent_stage"] == parent and row["split_at_adulthood"]
    ]
    assert len(crossing) == 2, f"shift={shift} 的 {parent} 应拆为未成年段与成年段"
    minor = next(row for row in crossing if row["stage_segment"] == "minor")
    adult = next(row for row in crossing if row["stage_segment"] == "adult")
    expected_nominal = next(
        stage for stage in ERIKSON_STAGES if stage[4] == parent
    )
    assert minor["age_range"] == pytest.approx(
        [expected_nominal[0] + shift, ADULTHOOD_AGE]
    )
    assert adult["age_range"] == pytest.approx(
        [ADULTHOOD_AGE, expected_nominal[1] + shift]
    )
    assert minor["ratio_included"] is True
    assert minor["raw_observed_ratio"] > 0.0, "未成年段仍接收影响，真实观测不能被清零"
    assert minor["observed_ratio"] == pytest.approx(minor["raw_observed_ratio"])
    assert minor["stage"] in e2["ratio_chain_stages"]
    assert adult["is_adult_stage"] is True
    assert adult["structural_zero"] is True
    assert adult["ratio_included"] is False
    assert adult["raw_observed_ratio"] == pytest.approx(0.0, abs=1e-12)
    assert adult["stage"] in e2["structural_zero_stages"]
    assert adult["stage"] not in e2["ratio_chain_stages"]
