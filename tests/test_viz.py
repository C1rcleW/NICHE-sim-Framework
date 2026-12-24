"""可视化回归测试：plot_timeseries 的多 agent 聚合与边界行为。"""
from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from family_abm import plot_timeseries


def _wide_df() -> pd.DataFrame:
    # 故意打乱行序：验证输出按时间排序，而不是依赖输入顺序。
    rows = [
        (1, "h", "Household", 0.2, None),
        (0, "h", "Household", 0.1, None),
        (2, "h", "Household", 0.3, None),
        (0, "a", "FamilyMember", None, 0.2),
        (2, "a", "FamilyMember", None, 0.4),
        (1, "a", "FamilyMember", None, 0.3),
        (0, "b", "FamilyMember", None, 0.4),
        (1, "b", "FamilyMember", None, 0.5),
        (2, "b", "FamilyMember", None, 0.8),
    ]
    return pd.DataFrame(
        rows,
        columns=["time", "agent_id", "agent_type", "state_stress", "state_happiness"],
    )


def test_multi_agent_timeseries_aggregates_by_time_without_zigzag() -> None:
    """多 agent 宽表按时间聚合均值：每个时间点只出现一次，NaN 不参与均值。"""
    fig = plot_timeseries(
        _wide_df(),
        state_columns=["state_happiness", "state_stress"],
        title="Aggregated",
    )
    try:
        lines = fig.axes[0].lines
        assert [line.get_label() for line in lines] == ["happiness", "stress"]

        happiness, stress = lines
        np.testing.assert_allclose(happiness.get_xdata(), [0.0, 1.0, 2.0])
        # Household 的 state_happiness 是 NaN，应跳过而不是当 0 拉低均值
        np.testing.assert_allclose(happiness.get_ydata(), [0.3, 0.4, 0.6])
        # Household 专属列在成员行是 NaN，同理只对 Household 取均值
        np.testing.assert_allclose(stress.get_ydata(), [0.1, 0.2, 0.3])

        for line in lines:
            x = np.asarray(line.get_xdata(), dtype=float)
            assert np.all(np.diff(x) > 0), f"同一 agent 的数据不应交替连线：{x}"
    finally:
        plt.close(fig)


def test_single_agent_timeseries_keeps_original_behavior() -> None:
    """显式传 agent_id 时只画该 agent 的原始序列，图例仍为状态名。"""
    fig = plot_timeseries(
        _wide_df(),
        state_columns=["state_happiness"],
        agent_id="a",
        title="Member A",
    )
    try:
        lines = fig.axes[0].lines
        assert len(lines) == 1
        line = lines[0]
        assert line.get_label() == "happiness"
        np.testing.assert_allclose(line.get_xdata(), [0.0, 1.0, 2.0])
        np.testing.assert_allclose(line.get_ydata(), [0.2, 0.3, 0.4])
    finally:
        plt.close(fig)


def test_multi_agent_timeseries_ignores_non_finite_values() -> None:
    """聚合均值只使用有限值：+inf/-inf 视为缺失，全非有限时间点保留 NaN。"""
    df = pd.DataFrame({
        "time": [0, 0, 0, 1, 1, 2, 2],
        "agent_id": ["a", "b", "c", "a", "b", "a", "b"],
        "state_x": [1.0, np.inf, 3.0, -np.inf, np.inf, np.nan, 5.0],
    })
    fig = plot_timeseries(df, state_columns=["state_x"])
    try:
        lines = fig.axes[0].lines
        assert [line.get_label() for line in lines] == ["x"]
        line = lines[0]
        np.testing.assert_allclose(line.get_xdata(), [0.0, 1.0, 2.0])
        np.testing.assert_allclose(
            line.get_ydata(), [2.0, np.nan, 5.0], equal_nan=True,
        )
    finally:
        plt.close(fig)


def test_timeseries_all_missing_columns_raise_clear_error() -> None:
    """请求的列全部不存在时必须报出可用列，而不是原始 KeyError。"""
    df = _wide_df()
    with pytest.raises(ValueError, match="state_missing") as exc_info:
        plot_timeseries(df, state_columns=["state_missing"])
    assert "state_happiness" in str(exc_info.value)
    assert "state_stress" in str(exc_info.value)

    no_state_columns = pd.DataFrame({
        "time": [0, 1],
        "agent_id": ["a", "a"],
        "attr_name": ["A", "A"],
    })
    with pytest.raises(ValueError, match="没有可绘制"):
        plot_timeseries(no_state_columns)


def test_timeseries_partially_missing_columns_raise_clear_error() -> None:
    """只要任一请求列不存在就报错，并列出可用列（与 docstring 一致）。"""
    df = _wide_df()
    with pytest.raises(ValueError, match="state_missing") as exc_info:
        plot_timeseries(df, state_columns=["state_happiness", "state_missing"])
    message = str(exc_info.value)
    assert "state_happiness" in message
    assert "state_stress" in message
