"""Phase 1 micro-intervention engineering layer tests.

These tests only exercise scheduling/registry/audit plumbing; they do not
change default dynamics. Baseline neutrality is guarded separately by
``tools/baseline.py --check``.
"""
from __future__ import annotations

import pytest

from family_abm import (
    Environment,
    FamilyMember,
    Household,
    Intervention,
    InterventionRegistry,
    Scheduler,
    Simulation,
    StateRecorder,
)
from family_abm.core.simulation import HOOK_STAGES


def _build(seed: int = 42):
    env = Environment()
    sim = Simulation(env, scheduler=Scheduler("sequential"), seed=seed)
    household = Household(name="H", environment=env)
    env.add_agent(household)
    member = FamilyMember(name="M", age=30, role_name="parent", environment=env)
    household.add_member(member)
    return env, sim, household, member


def test_intervention_schema_and_window() -> None:
    intervention = Intervention(
        id=" boost ",
        kind=" income ",
        start_step=2,
        end_step=4,
        target="member-1",
        dose=0.5,
        params={"source": "test"},
    )
    assert intervention.id == "boost"
    assert intervention.kind == "income"
    assert not intervention.is_active(1)
    assert intervention.is_active(2) and intervention.is_active(4)
    assert not intervention.is_active(5)
    payload = intervention.to_dict()
    assert payload["params"] == {"source": "test"}

    with pytest.raises(ValueError):
        Intervention(id="", kind="x")
    with pytest.raises(ValueError):
        Intervention(id="x", kind="")
    with pytest.raises(ValueError):
        Intervention(id="x", kind="k", start_step=-1)
    with pytest.raises(ValueError):
        Intervention(id="x", kind="k", start_step=3, end_step=2)
    with pytest.raises(ValueError):
        Intervention(id="x", kind="k", dose=float("inf"))


def test_registry_apply_and_unknown_kind() -> None:
    _, _, household, _ = _build()
    registry = InterventionRegistry()
    registry.register("touch", lambda intervention, env, step: {
        "household": household.id,
        "step": step,
        "dose": intervention.dose,
    })
    result = registry.apply(
        Intervention(id="i", kind="touch", dose=0.25),
        household.environment,
        3,
    )
    assert result == {"household": household.id, "step": 3, "dose": 0.25}

    with pytest.raises(ValueError, match="未注册"):
        registry.apply(Intervention(id="j", kind="missing"), household.environment, 0)
    with pytest.raises(TypeError, match="Mapping"):
        registry.register("bad", lambda *_: object())
        registry.apply(Intervention(id="k", kind="bad"), household.environment, 0)


def test_simulation_applies_interventions_and_audits_them(tmp_path) -> None:
    _, sim, household, _ = _build()
    calls: list[int] = []

    def grant(intervention, env, step):
        calls.append(step)
        savings = household.get_state_value("savings", 0.0) + intervention.dose
        household.set_state_value("savings", savings)
        return {"savings": savings}

    registry = InterventionRegistry()
    registry.register("grant", grant)
    sim.intervention_registry = registry
    recorder = StateRecorder(record_agents=True)
    sim.add_recorder(recorder)
    sim.add_intervention(Intervention(
        id="boost",
        kind="grant",
        start_step=1,
        end_step=2,
        target=household.id,
        dose=0.25,
        params={"source": "test"},
    ))
    sim.run(4)

    assert calls == [1, 2]
    assert household.get_state_value("savings") == pytest.approx(0.5)
    audits = recorder.to_interventions_dataframe()
    assert len(audits) == 2
    assert audits["step"].tolist() == [1, 2]
    assert set(audits["status"]) == {"applied"}
    assert set(audits["intervention_id"]) == {"boost"}
    assert audits["target"].tolist() == [household.id, household.id]
    assert recorder.get_data()["interventions"] == recorder.intervention_history
    # 干预审计不改变 agent 状态宽表的列契约。
    assert "intervention_id" not in recorder.to_dataframe().columns

    csv_path = tmp_path / "interventions.csv"
    recorder.to_csv(str(csv_path), level="interventions")
    assert "boost" in csv_path.read_text(encoding="utf-8")


def test_hook_stages_run_in_fixed_order() -> None:
    _, sim, _, _ = _build()
    order: list[str] = []
    for stage in HOOK_STAGES:
        sim.add_hook(stage, lambda _sim, name=stage: order.append(name))
    sim.run(1)
    assert order == list(HOOK_STAGES)


def test_unknown_hook_stage_is_rejected() -> None:
    """拼错的 hook stage 必须立即报错并列出可用阶段，而不是静默忽略。"""
    _, sim, _, _ = _build()
    with pytest.raises(ValueError, match="pre_agentstep") as exc_info:
        sim.add_hook("pre_agentstep", lambda _sim: None)
    message = str(exc_info.value)
    assert "pre_agent_step" in message
    for stage in HOOK_STAGES:
        assert stage in message, f"错误信息应列出可用阶段 {stage}：{message}"


def test_unknown_kind_is_audited_before_failing() -> None:
    _, sim, _, _ = _build()
    recorder = StateRecorder(record_agents=True)
    sim.add_recorder(recorder)
    sim.add_intervention(Intervention(id="bad", kind="not-registered", start_step=0))
    with pytest.raises(ValueError, match="未注册"):
        sim.run(1)
    assert len(recorder.intervention_history) == 1
    audit = recorder.intervention_history[0]
    assert audit["status"] == "error"
    assert "未注册" in audit["error"]


def test_duplicate_intervention_ids_are_rejected() -> None:
    _, sim, _, _ = _build()
    sim.add_intervention(Intervention(id="dup", kind="noop"))
    with pytest.raises(ValueError, match="重复"):
        sim.add_intervention(Intervention(id="dup", kind="noop", start_step=1))
