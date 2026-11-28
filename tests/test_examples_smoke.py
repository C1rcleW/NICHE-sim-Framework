"""examples/ 冒烟测试：模块可导入、核心入口可调用。

回归：``fitting_viz_demo.py`` 缺 ``import pandas as pd``（Python <3.14 下
函数注解 ``df: pd.DataFrame`` 在定义时求值 → 模块导入即 NameError），
且 ``make_fitter("influence", ...)`` 只给 2 个初值而模型有 4 个参数
（gamma/delta/target1/target2）→ 拟合段 ValueError。示例从未被 CI 触达。
"""
from __future__ import annotations

import importlib
import importlib.util

import pytest


@pytest.mark.parametrize("module_name", [
    "examples.simple_family",
    "examples.ml_ready",
    "examples.fitting_viz_demo",
])
def test_example_module_imports(module_name: str) -> None:
    module = importlib.import_module(module_name)
    assert hasattr(module, "main"), f"{module_name} 缺少 main() 入口"


def test_fitting_viz_demo_short_simulation() -> None:
    """fitting_viz_demo.run_simulation 短步数可跑通并产出 DataFrame。"""
    mod = importlib.import_module("examples.fitting_viz_demo")
    sim, recorder = mod.run_simulation(steps=5)
    df = recorder.to_dataframe()
    assert len(df) > 0
    assert {"agent_id", "time"} <= set(df.columns)
    assert sim.environment.get_agents(), "仿真后环境为空"


def test_fitting_viz_demo_fitting_section(tmp_path, monkeypatch) -> None:
    """demo_fitting 跑通：曾因 influence p0 少 2 个参数而 ValueError。"""
    mod = importlib.import_module("examples.fitting_viz_demo")
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path)

    _, recorder = mod.run_simulation(steps=30)
    mod.demo_fitting(recorder.to_dataframe())

    assert (tmp_path / "08_fit_wellbeing.png").exists()
    assert (tmp_path / "09_fit_influence.png").exists()


def test_fitting_viz_demo_niche_section(tmp_path, monkeypatch) -> None:
    """demo_niche_plots 不再把成员宽表里的 NaN 当坐标。

    回归：成员没有 state_social_capital，但宽表因 Household 行存在该列，
    ``rec.get(..., 0.5)`` 返回 NaN，MicroNiche.set_position 抛 ValueError。
    """
    mod = importlib.import_module("examples.fitting_viz_demo")
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path)

    sim, recorder = mod.run_simulation(steps=5)
    mod.demo_niche_plots(sim.environment, recorder.to_dataframe())

    assert (tmp_path / "05_niche_3d.png").exists()
    assert (tmp_path / "06_niche_2d.png").exists()


def test_fitting_viz_demo_network_section(tmp_path, monkeypatch) -> None:
    """demo_network_plot 在有 networkx 时出图，在缺失时也不应崩溃。"""
    mod = importlib.import_module("examples.fitting_viz_demo")
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path)

    sim, _ = mod.run_simulation(steps=5)
    mod.demo_network_plot(sim.environment)

    if importlib.util.find_spec("networkx") is None:
        assert not (tmp_path / "07_network.png").exists()
    else:
        assert (tmp_path / "07_network.png").exists()


def test_fitting_viz_demo_network_skips_without_networkx(tmp_path, monkeypatch, capsys) -> None:
    """networkx 缺失时必须给出明确跳过信息，而不是让 main() 崩溃。"""
    mod = importlib.import_module("examples.fitting_viz_demo")
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path)

    sim, _ = mod.run_simulation(steps=5)

    def missing_networkx(*_args, **_kwargs):
        raise ImportError("plot_family_network requires networkx. Run: pip install networkx")

    monkeypatch.setattr(mod, "plot_family_network", missing_networkx)
    mod.demo_network_plot(sim.environment)

    captured = capsys.readouterr()
    assert "[skip]" in captured.out
    assert "networkx" in captured.out.lower()
    assert not (tmp_path / "07_network.png").exists()
