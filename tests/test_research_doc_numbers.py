"""研究设计文档的数字/命令守卫。

`test_experiment_numbers.py` 已把 README 与 `docs/experiments.md` 绑定到结果 JSON；
本文件补上研究设计 Markdown：它由 `tools/build_research_doc.py` 从同一批 JSON 派生，
不能在手写/重生成后悄悄漂移。同时守住 README 快速开始与文档附录中的可执行命令。
"""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RESULTS = REPO / "experiments" / "results"
RESEARCH = REPO / "docs" / "研究设计.md"
README = REPO / "README.md"


def _load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def _doc() -> str:
    return RESEARCH.read_text(encoding="utf-8")


def _fmt(value: float, digits: int = 4) -> str:
    return f"{value:.{digits}f}"


def test_research_doc_cites_current_mechanism_numbers() -> None:
    text = _doc()
    mech = _load("mechanism_validation")

    ratio_chain = " → ".join(_fmt(value, 3) for value in mech["e2"]["ratios"])
    assert ratio_chain in text, f"研究设计未引用当前 E2 效力比序列 {ratio_chain}"

    e3 = mech["e3"]
    clean = [
        point for point in e3["points"]
        if point["clamped_fraction"] < e3.get("clamp_limit", 0.01) and point["strength"] > 0
    ]
    assert clean, "E3 没有无钳位点"
    snrs = [point["snr"] for point in clean]
    assert f"强度 ≤ {e3['clean_upper_bound']:g}" in text
    assert f"信噪比在 {_fmt(min(snrs), 2)}–{_fmt(max(snrs), 2)} 之间" in text

    clamped = next(
        (point for point in e3["points"]
         if point["clamped_fraction"] >= e3.get("clamp_limit", 0.01)),
        None,
    )
    assert clamped is not None
    assert f"{clamped['clamped_fraction']:.0%} 的时间步" in text

    e4 = mech["e4"]
    threshold = e4.get("persistence_snr_threshold", 1.0)
    if e4.get("persists_into_adulthood"):
        assert f"信噪比 {_fmt(e4['adulthood']['snr'], 2)} > {threshold:g}" in text
    else:
        assert f"信噪比 {_fmt(e4['adulthood']['snr'], 2)}" in text
    assert f"**{e4['decay_ratio']:.1%}**" in text
    assert "结构性 0" in text and "进入比值链" in text


def test_research_doc_cites_current_sensitivity_tallies() -> None:
    text = _doc()
    summary = _load("sensitivity_analysis")["summary"]

    for tally in summary["tallies"].values():
        assert tally.replace("/", " / ") in text, f"研究设计未引用敏感性 tally {tally}"

    p5 = summary.get("p5_adult_snr") or {}
    if p5:
        assert (
            f"{_fmt(p5['min'], 2)} / {_fmt(p5['median'], 2)} / {_fmt(p5['max'], 2)}" in text
        ), "研究设计未引用 P5 成年 SNR 分布"
    for failure in summary.get("p2_failures") or []:
        marker = f"shift={failure['shift']:+.1f}/scale={failure['scale']:.2f}"
        assert marker in text, f"研究设计未列出 P2 失效组合 {marker}"
    p2_unstable = summary.get("p2_unstable") or []
    for item in p2_unstable:
        marker = f"shift={item['shift']:+.1f}/scale={item['scale']:.2f}"
        assert marker in text, f"研究设计未列出 P2/P3 失稳组合 {marker}"
    p5_unstable = summary.get("p5_unstable") or []
    if p5_unstable:
        assert f"{len(p5_unstable)}/{len(_load('sensitivity_analysis')['p5'])}" in text, (
            "研究设计未说明 P5 失稳排除比例"
        )


def test_research_doc_cites_current_reducibility_medians() -> None:
    text = _doc()
    reducibility = _load("life_stage_reducibility")

    for code, condition in reducibility["conditions"].items():
        value = condition["reducibility"]["full"]["r_squared"]
        assert f"{code}={_fmt(value, 3)}" in text, (
            f"研究设计未引用 {code} 全窗口中位 R²={value:.3f}"
        )
    for item in reducibility.get("weak_fit_windows") or []:
        marker = f"{item['condition']} {item['window']}={_fmt(item['r_squared'], 3)}"
        assert marker in text, f"研究设计未列出弱拟合窗口 {marker}"
    overall = {
        code: cond.get("influence", {}).get("overall", {})
        for code, cond in reducibility["conditions"].items()
    }
    if any(isinstance(values.get("temporal_std"), (int, float))
           for values in overall.values()):
        assert "temporal_std" in text and "cross_sectional_std" in text
        for code, values in overall.items():
            if isinstance(values.get("temporal_std"), (int, float)):
                assert f"{code}（时间σ={_fmt(values['temporal_std'], 4)}" in text, (
                    f"研究设计未引用 {code} 的时间变异"
                )


def test_shared_docs_drop_stale_unsourced_claims() -> None:
    research = _doc()
    readme = README.read_text(encoding="utf-8")

    assert "1.00000" not in research and "1.00000" not in readme, (
        "自生成数据 R²=1.00000 没有可追溯脚本，不应继续出现在共享文档"
    )
    assert "这个否定结果本身是一个结论" not in research
    assert "R² 约 0.4" not in readme
    assert "0.38–0.90" not in research and "0.38–0.90" not in readme
    assert "R²≈0.88" in readme, "README 应给出当前默认 Dashboard 聚合拟合的口径"


def test_reproduction_commands_are_runnable_from_the_documented_environment() -> None:
    research = _doc()
    readme = README.read_text(encoding="utf-8")

    assert 'pip install -e ".[dev]"' in research, "研究设计附录缺少 [dev] 安装"
    assert "python experiments/sensitivity_analysis.py --seeds 6" in research
    assert "python experiments/life_stage_reducibility.py --seeds 3 --n-starts 8" in research

    assert 'pip install "family_abm[viz]"' in readme, "README 快速开始缺少 [viz] 说明"
    assert 'pip install -e ".[dev]"' in readme
