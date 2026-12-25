"""敏感性分析的契约测试。

覆盖复审关注的三个口径：
1. 默认种子数为 6（与 README 结果基线一致）；
2. E2 的阶段分箱随 ``stage_shift_years`` 平移，不再用名义年龄段统计平移后的阶段；
3. P5 使用成年 SNR>2（而不是 SNR>1），并输出失效组合/SNR 分布。
"""
from __future__ import annotations

import pytest

import experiments.sensitivity_analysis as sensitivity
from experiments.mechanism_validation import E2_STRENGTH, E3_STRENGTHS, e2_stage_profile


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


def _fake_e2_payload(*, stable: bool = True, p2: bool = True, p3: bool = True) -> dict:
    return {
        "ratios": [0.9, 0.5],
        "per_stage": [
            {
                "stage": "学前期", "age_range": [3, 6], "staged_openness": 0.7,
                "ratio_included": True, "structural_zero": False,
            },
            {
                "stage": "学龄期", "age_range": [6, 12], "staged_openness": 0.5,
                "ratio_included": True, "structural_zero": False,
            },
            {
                "stage": "成年早期", "age_range": [18, 40], "staged_openness": 0.15,
                "ratio_included": False, "structural_zero": True,
            },
        ],
        "ratio_decreasing": p2,
        "weaker_when_openness_below_half": p3,
        "stage_shift_years": 0.0,
        "stable": stable,
        "diagnostics": {
            "constant": {"stable": stable},
            "staged": {"stable": stable},
        },
    }


def test_p2_uses_stable_strength_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, float] = {}

    def fake_e2(_seeds, strength, extra_params=None, steps=sensitivity.STEPS):
        captured["strength"] = strength
        return _fake_e2_payload()

    monkeypatch.setattr(sensitivity, "e2_stage_profile", fake_e2)
    result = sensitivity.p2_p3_stage_ratios([1000], shift=0.0, scale=1.0, steps=40)

    assert captured["strength"] == pytest.approx(E2_STRENGTH) == pytest.approx(1.0)
    assert result["unstable"] is False
    assert result["ratio_stages"] == ["学前期", "学龄期"]
    assert result["structural_zero_stages"] == ["成年早期"]


def test_p2_p3_marks_unstable_combinations_not_ratio_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_e2(_seeds, strength, extra_params=None, steps=sensitivity.STEPS):
        payload = _fake_e2_payload(stable=False, p2=False, p3=False)
        payload["diagnostics"]["constant"]["clamped_fraction"] = 0.4
        payload["diagnostics"]["staged"]["max_effective_gain"] = 2.0
        return payload

    monkeypatch.setattr(sensitivity, "e2_stage_profile", fake_e2)
    result = sensitivity.p2_p3_stage_ratios(
        [1000], shift=2.0, scale=1.3, strength=4.0, steps=40,
    )

    assert result["unstable"] is True
    assert result["p2_decreasing"] is False
    assert any("excluded from P2/P3 verdict" in note for note in result["failure_notes"])
    assert not any(note.startswith("P2:") or note.startswith("P3:")
                   for note in result["failure_notes"])
    assert result["diagnostics"]["constant"]["clamped_fraction"] == pytest.approx(0.4)


def test_p4_uses_e3_boundary_grid_and_reports_applicability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[list[float]] = []
    real_e3 = sensitivity.e3_dose_response

    def spy_e3(seeds, strengths, extra_params=None, steps=sensitivity.STEPS):
        recorded.append(list(strengths))
        return real_e3(seeds, strengths, extra_params=extra_params, steps=steps)

    monkeypatch.setattr(sensitivity, "e3_dose_response", spy_e3)
    result = sensitivity.p4_dose_response([1000], shift=0.0, scale=1.0, steps=20)

    assert recorded == [E3_STRENGTHS]
    assert result["arm"] == "staged"
    assert "boundary" in result["applicability"]
    assert 4.0 in result["boundary_test_strengths"]
    assert 16.0 in result["boundary_test_strengths"]


def test_p5_flags_unstable_and_passes_diagnostics(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_e4(*_args, **_kwargs):
        return {
            "childhood": {"snr": 5.0},
            "adulthood": {"snr": 5.0, "mean_deviation": 0.02, "paired_noise": 0.001},
            "decay_ratio": 0.2,
            "diagnostics": {"stable": False, "clamped_fraction": 0.2,
                            "max_effective_gain": 2.0},
        }

    monkeypatch.setattr(sensitivity, "e4_lagged_effect", fake_e4)
    result = sensitivity.p5_lagged([1000], shift=0.0, scale=1.0, strength=4.0, steps=40)

    assert result["unstable"] is True
    assert result["passed"] is False
    assert result["diagnostics"]["stable"] is False


def test_p5_plot_rates_exclude_unstable_combinations(tmp_path) -> None:
    results = [
        {"shift": 0.0, "scale": 1.0, "strength": 1.0, "passed": True, "unstable": False},
        {"shift": 0.0, "scale": 1.3, "strength": 1.0, "passed": False, "unstable": True},
        {"shift": 0.0, "scale": 1.0, "strength": 2.0, "passed": False, "unstable": True},
        {"shift": 2.0, "scale": 1.3, "strength": 2.0, "passed": True, "unstable": False},
        {"shift": 0.0, "scale": 1.0, "strength": 4.0, "passed": True, "unstable": False},
        {"shift": 2.0, "scale": 1.3, "strength": 4.0, "passed": False, "unstable": False},
        {"shift": 0.0, "scale": 1.0, "strength": 8.0, "passed": False, "unstable": True},
    ]
    rates = sensitivity._p5_pass_rates(results)
    assert [
        (row["strength"], row["n_stable"], row["n_unstable"], row["pass_rate"])
        for row in rates
    ] == [
        (1.0, 1, 1, 1.0),
        (2.0, 1, 1, 1.0),
        (4.0, 2, 0, 0.5),
    ], "全失稳强度应跳过，失稳组合不得进入通过率分母"

    report = {
        "p1": [{"shift": 0.0, "scale": 1.0, "monotone_violations": 0}],
        "p2_p3": [
            {"shift": 0.0, "scale": 1.0, "ratios": [0.5], "unstable": False},
            {"shift": 2.0, "scale": 1.3, "ratios": [0.5], "unstable": True},
        ],
        "p4": [{"shift": 0.0, "scale": 1.0, "clean_upper_bound": 2.0}],
        "p5": results,
    }
    out = tmp_path / "sensitivity.png"
    sensitivity._plot(report, out)
    assert out.is_file() and out.stat().st_size > 0


def test_p4_best_snr_ignores_clamped_points(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_e3(_seeds, strengths, extra_params=None, steps=sensitivity.STEPS):
        return {
            "arm": "staged",
            "applicability": "staged susceptibility arm only; boundary tests",
            "boundary_test_strengths": [4.0, 8.0],
            "points": [
                {"strength": 1.0, "snr": 1.5, "clamped_fraction": 0.0},
                {"strength": 8.0, "snr": 10.0, "clamped_fraction": 0.5},
            ],
            "monotone": True,
            "clean_upper_bound": 1.0,
        }

    monkeypatch.setattr(sensitivity, "e3_dose_response", fake_e3)
    result = sensitivity.p4_dose_response([1000], shift=0.0, scale=1.0, steps=20)

    assert result["best_snr"] == pytest.approx(1.5), "best_snr 不得被 8 的高钳位点抬高"
    assert result["passed"] is False
    assert result["best_snr_scope"] == "clean (unclamped) points only"
