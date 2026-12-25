"""核心语义回归（R0 §4 / 0.3.0）：时间口径、易感性刷新、存量清零与步长边界。"""
from __future__ import annotations

import pytest

from family_abm import (
    Environment,
    FamilyMember,
    Household,
    Scheduler,
    Simulation,
    StateRecorder,
)
from family_abm.family.family_member import PERSONALITY_DIMENSIONS
from family_abm.family.influence import (
    ADULTHOOD_AGE,
    INFLUENCE_DECAY,
    INITIAL_INFLUENCE,
    effective_susceptibility,
    susceptibility,
)


def _build(
    method: str = "sequential",
    *,
    seed: int = 42,
    params: dict[str, float] | None = None,
    ages: tuple[float, ...] = (40, 38, 6),
):
    env = Environment()
    sim = Simulation(env, scheduler=Scheduler(method), seed=seed)
    if params:
        env.params = dict(params)
    household = Household(name="H", household_id="h", environment=env)
    env.add_agent(household)
    members = []
    for index, age in enumerate(ages):
        member = FamilyMember(
            name=f"M{index}",
            age=age,
            agent_id=f"m{index}",
            environment=env,
        )
        household.add_member(member)
        members.append(member)
    recorder = StateRecorder(record_agents=True)
    sim.add_recorder(recorder)
    return env, sim, household, members, recorder


def _member_rows(recorder: StateRecorder, agent_id: str):
    df = recorder.to_dataframe()
    return df[df["agent_id"] == agent_id].sort_values("time")


# ── 初始易感性与每步刷新 ────────────────────────────────────────────────────


def test_initial_susceptibility_uses_environment_params() -> None:
    """FamilyMember.__init__ 必须按有效 scale/shift 计算初始易感性。"""
    _env, _sim, _hh, members, _rec = _build(
        params={
            "susceptibility_scale": 1.3,
            "stage_shift_years": 2.0,
            "influence_strength": 0.0,
        },
        ages=(8,),
    )
    expected = susceptibility(8.0, scale=1.3, shift=2.0)
    assert expected == pytest.approx(0.8125, abs=1e-9)
    assert members[0].get_state_value("susceptibility") == pytest.approx(expected)


def test_susceptibility_is_refreshed_every_step_for_all_members() -> None:
    """任意 params 下每步（含 strength=0 与成年成员）都等于当前年龄的有效值。"""
    params = {
        "influence_strength": 0.0,
        "susceptibility_scale": 1.3,
        "stage_shift_years": 2.0,
    }
    _env, sim, _hh, _members, rec = _build(params=params, ages=(40, 8))
    sim.run(36)

    df = rec.to_dataframe()
    member_rows = df[df["agent_type"] == "FamilyMember"]
    assert len(member_rows) == 2 * 37
    for _, row in member_rows.iterrows():
        expected = susceptibility(float(row["attr_age"]), scale=1.3, shift=2.0)
        assert float(row["state_susceptibility"]) == pytest.approx(expected, abs=1e-12), (
            f"t={row['time']} age={row['attr_age']} 的 susceptibility 未按有效参数刷新"
        )


def test_constant_susceptibility_ablation_still_refreshes() -> None:
    """关闭阶段易感性（消融）时，每步刷新的值应是恒定 0.50。"""
    params = {"use_life_stage_susceptibility": 0.0, "influence_strength": 0.0}
    _env, sim, _hh, members, rec = _build(params=params, ages=(8,))
    assert members[0].get_state_value("susceptibility") == pytest.approx(0.50)
    sim.run(5)
    rows = _member_rows(rec, members[0].id)
    assert all(float(v) == pytest.approx(0.50) for v in rows["state_susceptibility"])


# ── 时间口径：年龄/易感性与成年边界 ────────────────────────────────────────


def test_adult_boundary_frame_has_zero_influence_received() -> None:
    """年龄先于影响预计算推进：跨过 18 岁的边界帧起不再接收影响。"""
    _env, sim, _hh, members, rec = _build(
        params={"influence_strength": 1.0},
        ages=(40, 12),
    )
    child = members[-1]
    sim.run(74)
    rows = _member_rows(rec, child.id)
    adult_rows = rows[rows["attr_age"] >= ADULTHOOD_AGE]
    minor_rows = rows[rows["attr_age"] < ADULTHOOD_AGE]
    assert not adult_rows.empty and not minor_rows.empty
    assert minor_rows["state_influence_received"].abs().max() > 0.0, (
        "未成年阶段应能观测到影响量，否则测试场景无判别力"
    )
    assert all(float(v) == 0.0 for v in adult_rows["state_influence_received"]), (
        "跨过成年阈值后的记录行仍收到影响（年龄/影响时间口径未对齐）"
    )
    for _, row in adult_rows.iterrows():
        expected = effective_susceptibility(float(row["attr_age"]))
        assert float(row["state_susceptibility"]) == pytest.approx(expected, abs=1e-12)


def test_happiness_target_uses_updated_stress() -> None:
    """happiness 目标值使用本步更新后的 stress（与其他已更新状态一致）。"""
    env = Environment()
    Simulation(env, seed=7)
    env.params = {"randomness": 0.0, "stress_pressure_gain": 0.04}
    personality = dict.fromkeys(PERSONALITY_DIMENSIONS, 0.5)
    member = FamilyMember(name="M", age=40, personality=personality, environment=env)
    member.set_state_value("stress", 0.2)
    member.set_state_value("happiness", 0.5)
    member.set_state_value("economic_pressure", 1.0)

    old_stress = float(member.get_state_value("stress"))
    member.step()

    new_stress = float(member.get_state_value("stress"))
    hp = float(member.get_state_value("health"))
    income = float(member.get_state_value("income"))
    edu = float(member.get_state_value("education"))
    params = member._params_dict()

    def target(stress_value: float) -> float:
        return max(0.0, min(1.0, (
            params["happiness_baseline"]
            + params["happiness_health_weight"] * hp
            + params["happiness_income_weight"] * min(1.0, income * 3)
            + params["happiness_edu_weight"] * edu
            - params["happiness_stress_penalty"] * stress_value
        )))

    recovery = params["happiness_recovery"]
    expected_new = max(0.0, min(1.0, 0.5 + (target(new_stress) - 0.5) * recovery))
    expected_old = max(0.0, min(1.0, 0.5 + (target(old_stress) - 0.5) * recovery))
    assert new_stress != pytest.approx(old_stress, abs=1e-4)
    assert expected_new != pytest.approx(expected_old, abs=1e-6), "测试场景不足以区分新/旧 stress"
    assert member.get_state_value("happiness") == pytest.approx(expected_new, abs=1e-12)


def test_near_threshold_float_age_is_treated_as_adult() -> None:
    """逐月累加导致的 17.999999999999993 在阈值处按成年处理，不产生非零边界帧。"""
    _env, sim, _hh, members, rec = _build(
        params={"influence_strength": 1.0},
        ages=(40, 17.5),
    )
    child = members[-1]
    sim.run(8)
    rows = _member_rows(rec, child.id)
    crossing = rows.iloc[6]
    assert float(crossing["attr_age"]) == pytest.approx(ADULTHOOD_AGE, abs=1e-9)
    assert float(crossing["state_influence_received"]) == 0.0
    assert float(crossing["state_influence"]) == pytest.approx(
        INITIAL_INFLUENCE * (1.0 - INFLUENCE_DECAY), abs=1e-12
    )


# ── 家庭经济压力：步前预计算与调度解耦 ────────────────────────────────────


def test_first_step_household_economics_match_across_schedulers() -> None:
    """sequential / random / random_activation 首步压力与家庭总收入一致。"""
    observed = {}
    for method in ("sequential", "random", "random_activation"):
        _env, sim, _hh, members, rec = _build(method=method, seed=7)
        members[0].set_state_value("income", 0.10)
        members[1].set_state_value("income", 0.05)
        sim.run(1)
        df = rec.to_dataframe()
        at_t1 = df[df["time"] == 1]
        household_row = at_t1[at_t1["agent_type"] == "Household"].iloc[0]
        member_pressures = tuple(
            float(at_t1[at_t1["agent_id"] == m.id]["state_economic_pressure"].iloc[0])
            for m in members
        )
        observed[method] = (
            float(household_row["state_total_income"]),
            float(household_row["state_economic_pressure"]),
            member_pressures,
        )

    assert observed["sequential"] == observed["random"] == observed["random_activation"], (
        f"调度顺序改变了首步经济状态：{observed}"
    )
    total_income, pressure, member_pressures = observed["sequential"]
    assert total_income == pytest.approx(0.15)
    assert pressure == pytest.approx((0.25 - 0.05) / 0.25)
    assert member_pressures == pytest.approx((pressure, pressure, pressure))


def test_household_income_baseline_fallback_matches_defaults(monkeypatch) -> None:
    """Household 的防御性 fallback 与 DEFAULT_PARAMS['income_baseline']=0.25 一致。"""
    import family_abm.family.family_member as family_member_module

    env = Environment()
    Simulation(env, seed=1)
    household = Household(name="H", environment=env)
    env.add_agent(household)
    member = FamilyMember(name="M", age=40, environment=env)
    household.add_member(member)
    member.set_state_value("income", 0.125)

    # 模拟 DEFAULT_PARAMS 缺键时的防御性 fallback
    monkeypatch.delitem(family_member_module.DEFAULT_PARAMS, "income_baseline")
    household.step()
    expected = (0.25 - 0.125) / 0.25
    assert household.get_state_value("economic_pressure") == pytest.approx(expected), (
        "fallback 值漂移：0.08 会把压力算成 0，而默认口径 0.25 应为 0.5"
    )


# ── 成年存量清零与随机激活 ─────────────────────────────────────────────────


def test_explicit_zero_adult_influence_stays_zero() -> None:
    """成年成员 influence=0（耗尽/干预清零）后不得被重新赋为 0.8。"""
    _env, sim, _hh, members, _rec = _build(
        params={"influence_strength": 1.0},
        ages=(40, 38, 6),
    )
    drained, intact = members[0], members[1]
    drained.set_state_value("influence", 0.0)
    sim.run(2)
    assert drained.get_state_value("influence") == 0.0
    assert intact.get_state_value("influence") > 0.0, "未清零的成年成员应保持正常存量演化"


def test_random_activation_records_only_applied_influence() -> None:
    """未激活成员的记录 influence_received 必须为 0；存量衰减仍按时间步发生。"""
    chosen = None
    for seed in range(1, 60):
        _env, sim, _household, members, rec = _build(
            method="random_activation",
            seed=seed,
            params={"influence_strength": 1.0},
            ages=(40, 38, 6),
        )
        called: set[str] = set()
        for member in members:
            original_step = member.step

            def wrapped_step(original=original_step, member_id=member.id, called=called):
                called.add(member_id)
                original()

            member.step = wrapped_step
        sim.run(1)
        if members[-1].id in called and len(called) < len(members):
            chosen = (members, rec, called)
            break
    else:
        pytest.fail("在 seed 1..59 中未找到部分激活且包含儿童的 random_activation 场景")

    members, rec, called = chosen
    df = rec.to_dataframe()
    t1 = df[df["time"] == 1]
    child_row = t1[t1["agent_id"] == members[-1].id].iloc[0]
    assert abs(float(child_row["state_influence_received"])) > 0.0, (
        "被激活的儿童应记录实际应用的影响量"
    )

    for member in members:
        row = t1[t1["agent_id"] == member.id].iloc[0]
        if member.id not in called:
            assert float(row["state_influence_received"]) == 0.0, (
                f"未激活成员 {member.id} 记录了未实际应用的影响量"
            )
            # 存量衰减不依赖激活：每个时间步对所有成员各执行一次
            if member.get_attribute("age") >= ADULTHOOD_AGE:
                assert float(row["state_influence"]) == pytest.approx(
                    INITIAL_INFLUENCE * (1.0 - INFLUENCE_DECAY), abs=1e-12
                )
        assert getattr(member, "_pending_influence_received", None) is None, (
            "一步结束后不得残留可被外部 step() 误用的 pending 影响量"
        )

def test_hooks_can_read_and_modify_influence_received() -> None:
    """post_influence / pre_agent_step hooks 可读取候选量并覆盖最终应用值。"""
    _env, sim_base, _hh, members_base, rec_base = _build(
        params={"influence_strength": 1.0},
        ages=(40, 38, 6),
    )
    sim_base.run(1)
    child_base = members_base[-1]
    base_row = _member_rows(rec_base, child_base.id)
    base_t1 = base_row[base_row["time"] == 1].iloc[0]
    candidate = float(base_t1["state_influence_received"])
    assert candidate > 0.0, "该场景应产生非零影响量"

    _env, sim, _hh, members, rec = _build(
        params={"influence_strength": 1.0},
        ages=(40, 38, 6),
    )
    child = members[-1]
    seen: dict[str, float] = {}

    def post_hook(sim_obj):
        value = float(child.get_state_value("influence_received", 0.0))
        seen["post"] = value
        child.set_state_value("influence_received", value * 0.5)

    def pre_hook(sim_obj):
        value = float(child.get_state_value("influence_received", 0.0))
        seen["pre"] = value
        child.set_state_value("influence_received", value * 0.5)

    sim.add_hook("post_influence", post_hook)
    sim.add_hook("pre_agent_step", pre_hook)
    sim.run(1)

    hooked_row = _member_rows(rec, child.id)
    hooked_t1 = hooked_row[hooked_row["time"] == 1].iloc[0]
    assert seen["post"] == pytest.approx(candidate)
    assert seen["pre"] == pytest.approx(candidate * 0.5)
    assert float(hooked_t1["state_influence_received"]) == pytest.approx(candidate * 0.25)
    # 两次运行除 hook 后的 received 外输入完全一致；happiness 差值应等于被削减的影响量
    applied_without_hook = candidate
    applied_with_hook = candidate * 0.25
    assert float(base_t1["state_happiness"]) - float(hooked_t1["state_happiness"]) == pytest.approx(
        applied_without_hook - applied_with_hook, abs=1e-12
    )


def test_influence_stock_decay_is_step_based_not_activation_dependent() -> None:
    """sequential 与 random_activation 下成年成员存量按相同步数衰减。"""
    steps = 5
    expected = INITIAL_INFLUENCE * (1.0 - INFLUENCE_DECAY) ** steps
    stocks = []
    for method in ("sequential", "random_activation"):
        _env, sim, _hh, members, _rec = _build(
            method=method,
            seed=2,
            params={"influence_strength": 0.0},
            ages=(40, 38, 6),
        )
        sim.run(steps)
        stocks.append([m.get_state_value("influence") for m in members[:2]])
    assert stocks[0] == pytest.approx(stocks[1])
    assert stocks[0] == pytest.approx([expected, expected])


# ── dt_months 入口校验 ────────────────────────────────────────────────────


@pytest.mark.parametrize("dt_months", [0.5, 2.0, float("nan")])
def test_non_unit_dt_months_is_rejected(dt_months: float) -> None:
    """当前动力学只实现 dt_months=1.0；其它步长必须在入口拒绝。"""
    _env, sim, _hh, _members, rec = _build(params={"dt_months": dt_months})
    with pytest.raises(ValueError, match="dt_months"):
        sim.run(1)
    assert len(rec.to_dataframe().columns) == 0, "非法步长应在任何记录发生前被拒绝"


def test_family_member_direct_step_rejects_non_unit_dt_months() -> None:
    env = Environment()
    Simulation(env, seed=1)
    env.params = {"dt_months": 0.5}
    member = FamilyMember(name="M", age=30, environment=env)
    initial_state = dict(member.get_state()["state"])
    with pytest.raises(ValueError, match="dt_months"):
        member.advance_time()
    with pytest.raises(ValueError, match="dt_months"):
        member.step()
    assert member.get_state()["state"] == initial_state, "非法步长失败前不应修改成员状态"


def test_unit_dt_months_remains_accepted() -> None:
    _env, sim, _hh, _members, _rec = _build(params={"dt_months": 1.0})
    sim.run(2)
