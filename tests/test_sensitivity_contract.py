"""敏感性分析的契约测试。

覆盖复审关注的三个口径：
1. 默认种子数为 6（与 README 结果基线一致）；
2. E2 的阶段分箱随 ``stage_shift_years`` 平移，不再用名义年龄段统计平移后的阶段；
3. P5 使用成年 SNR>2（而不是 SNR>1），并输出失效组合/SNR 分布。
"""
from __future__ import annotations

import pytest

import experiments.sensitivity_analysis as sensitivity
from experiments.mechanism_validation import e2_stage_profile


def test_default_seed_count_matches_readme_baseline() -> None:
    assert sensitivity.DEFAULT_SEEDS == 6


def test_e2_bins_follow_stage_shift() -> None:
    e2 = e2_stage_profile(
        [1000], strength=4.0,
        extra_params={"stage_shift_years": 3.0}, steps=40,
    )

    assert e2["stage_shift_years"] == pytest.approx(3.0)
    assert e2["per_stage"], "40 步应至少覆盖一个平移后的阶段"
    for row in e2["per_stage"]:
        start, end = row["nominal_age_range"]
        assert row["age_range"] == pytest.approx([start + 3.0, end + 3.0])


def test_p2_p3_reports_failure_combinations(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_e2(_seeds, strength, extra_params=None, steps=sensitivity.STEPS):
        return {
            "ratios": [1.0, 1.2, 0.5, 0.1],
            "per_stage": [
                {"stage": "A", "age_range": [0, 3], "staged_openness": 0.9},
                {"stage": "B", "age_range": [3, 6], "staged_openness": 0.3},
            ],
            "ratio_decreasing": False,
            "weaker_when_openness_below_half": True,
            "stage_shift_years": 0.0,
        }

    monkeypatch.setattr(sensitivity, "e2_stage_profile", fake_e2)
    result = sensitivity.p2_p3_stage_ratios([1000], shift=0.0, scale=1.0, strength=4.0, steps=40)

    assert result["p2_decreasing"] is False
    assert result["p3_weaker_below_half"] is True
    assert any("P2" in note for note in result["failure_notes"])


def test_p5_requires_adult_snr_above_two(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_e4(_seeds, strength, extra_params=None, steps=sensitivity.STEPS):
        return {
            "childhood": {"snr": 5.0},
            "adulthood": {"snr": 1.9, "mean_deviation": 0.01, "paired_noise": 0.005},
            "decay_ratio": 0.1,
        }

    monkeypatch.setattr(sensitivity, "e4_lagged_effect", fake_e4)
    weak = sensitivity.p5_lagged([1000], shift=0.0, scale=1.0, strength=4.0, steps=40)
    assert weak["snr_threshold"] == pytest.approx(2.0)
    assert weak["passed"] is False

    def fake_e4_strong(*_args, **_kwargs):
        return {
            "childhood": {"snr": 5.0},
            "adulthood": {"snr": 2.1, "mean_deviation": 0.02, "paired_noise": 0.005},
            "decay_ratio": 0.1,
        }

    monkeypatch.setattr(sensitivity, "e4_lagged_effect", fake_e4_strong)
    strong = sensitivity.p5_lagged([1000], shift=0.0, scale=1.0, strength=4.0, steps=40)
    assert strong["passed"] is True
