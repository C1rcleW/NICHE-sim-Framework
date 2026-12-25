"""实验脚本在 Windows GBK 控制台下不得因进度符号崩溃。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def _gbk_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "gbk"
    env.pop("PYTHONUTF8", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


@pytest.mark.parametrize(
    "module",
    [
        "experiments.mechanism_validation",
        "experiments.sensitivity_analysis",
        "experiments.life_stage_reducibility",
    ],
)
def test_experiment_modules_print_unicode_with_gbk_console(module: str) -> None:
    code = (
        f"import {module} as m; "
        "m.configure_console(); "
        "print('✓ ✗ R²')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_gbk_env(),
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "✓" in result.stdout and "R²" in result.stdout


def test_reducibility_script_prints_r2_under_gbk_console() -> None:
    """实际脚本入口在 --seeds 1 的护栏报错中会打印 R²，GBK 下不能崩溃。"""
    result = subprocess.run(
        [sys.executable, "experiments/life_stage_reducibility.py", "--seeds", "1"],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_gbk_env(),
        timeout=120,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "R²" in output
    assert "UnicodeEncodeError" not in output


def test_mechanism_validation_script_runs_under_gbk_console() -> None:
    """机制验证脚本在 GBK 控制台下完整跑通（含新增稳定性诊断输出）。"""
    result = subprocess.run(
        [
            sys.executable, "experiments/mechanism_validation.py",
            "--steps", "20", "--seeds", "1",
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_gbk_env(),
        timeout=120,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "UnicodeEncodeError" not in output
    assert "E2" in output and "阶段臂稳定性" in output
