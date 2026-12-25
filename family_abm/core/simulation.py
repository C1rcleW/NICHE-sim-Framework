from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

from .environment import Environment
from .interventions import Intervention, InterventionAudit, InterventionRegistry
from .scheduler import Scheduler

# 未显式指定 seed 时使用的默认值：保证"不传 seed"也可复现
DEFAULT_SEED = 42

# 固定阶段 hooks：顺序由 Simulation.step 决定，不允许调用方重排。
HOOK_STAGES: tuple[str, ...] = (
    "pre_step",
    "pre_interventions",
    "post_interventions",
    "pre_influence",
    "post_influence",
    "pre_agent_step",
    "post_agent_step",
    "post_step",
)


class Simulation:
    def __init__(
        self,
        environment: Environment,
        scheduler: Scheduler | None = None,
        record_initial: bool = True,
        seed: int | None = None,
        interventions: list[Intervention] | None = None,
        intervention_registry: InterventionRegistry | None = None,
    ):
        """
        Parameters
        ----------
        environment : Environment
            被步进的环境。
        scheduler : Scheduler, optional
            调度器；默认 sequential。
        record_initial : bool, default True
            在第一次 ``step()`` 之前额外记录一次 ``t=0`` 的初始状态。

            ABM 输出缺基线时，拟合器会取 ``y_true[0]`` 当作初值（那其实是"走完
            第一步之后"的状态），导致整条轨迹相差一步。开启后时间轴为 ``[0..n]``，
            ``recorder`` 的第一行即可直接作为 ODE 的初值。
        interventions : list[Intervention], optional
            按 ``start_step``/``end_step`` 调度的干预列表。为空时默认路径、
            RNG 消耗与基线完全不变。
        intervention_registry : InterventionRegistry, optional
            ``kind`` → handler 的注册表；handler 接收
            ``(intervention, environment, step)`` 并可返回可序列化的结果字典。
        seed : int, optional
            随机种子。默认 ``42``（见 :data:`DEFAULT_SEED`），因此**不传 seed 也可复现**。
            仿真始终创建独立的 ``random.Random(seed)`` 并注入 ``environment.rng``，
            不读也不写全局 ``random``，因此不会扰动进程内其它随机数使用。

            **推荐用法**：先建立随机数上下文，再构造智能体，并为需要稳定身份的对象
            提供固定 id（跨运行复现关系初值所需）::

                env = Environment()
                sim = Simulation(env, seed=42)              # 先注入 RNG
                hh = Household(name="Smith", household_id="smith", environment=env)
                env.add_agent(hh)
                hh.add_member(FamilyMember(name="Father", age=40, agent_id="father",
                                           environment=env))

            成员状态的随机数来自环境的这条流，初始化顺序决定取值，因此**先建
            Simulation 再建智能体**才能复现完整的初始状态。关系变量的随机流则按
            ``(seed, 双方身份, 关系类型)`` 派生，互不干扰、也不依赖迭代顺序。
        """
        self.environment = environment
        self.scheduler = scheduler or Scheduler()
        self.record_initial = bool(record_initial)
        self.recorders: list[Any] = []
        self.hooks: dict[str, list[Callable]] = {stage: [] for stage in HOOK_STAGES}
        self.current_step = 0
        self.interventions: list[Intervention] = []
        self.intervention_registry = intervention_registry or InterventionRegistry()
        for intervention in interventions or []:
            self.add_intervention(intervention)

        # 随机数上下文：始终建立独立随机流。
        # 未显式给出 seed 时使用 DEFAULT_SEED，使"不传 seed"也得到可复现结果——
        # 否则智能体初始化会退回全局 random，同一份配置两次运行结果不同，
        # 这对研究用途是不可接受的行为。
        effective_seed = DEFAULT_SEED if seed is None else seed
        environment.rng = random.Random(effective_seed)
        environment.seed = effective_seed
        self.seed = effective_seed
        # 调度器与智能体必须共享同一条随机流，否则无法复现
        self.scheduler.rng = environment.rng

        # 第一个 step 前（以及 reset 之后）需要补记基线
        self._needs_initial_recording = self.record_initial

    def add_recorder(self, recorder: Any) -> None:
        self.recorders.append(recorder)

    def add_intervention(self, intervention: Intervention) -> None:
        """Schedule an intervention, keeping a deterministic application order."""
        if not isinstance(intervention, Intervention):
            raise TypeError("intervention 必须是 Intervention 实例")
        if any(existing.id == intervention.id for existing in self.interventions):
            raise ValueError(f"重复的 intervention id: {intervention.id!r}")
        self.interventions.append(intervention)
        self.interventions.sort(key=lambda item: (item.start_step, item.id))

    def _record_all(self) -> None:
        for recorder in self.recorders:
            recorder.record(self.environment)

    def _record_intervention(self, audit: InterventionAudit) -> None:
        payload = audit.to_dict()
        for recorder in self.recorders:
            record = getattr(recorder, "record_intervention", None)
            if callable(record):
                record(payload)

    def _apply_interventions(self) -> None:
        if not self.interventions:
            return
        for intervention in self.interventions:
            if not intervention.is_active(self.current_step):
                continue
            try:
                result = self.intervention_registry.apply(
                    intervention, self.environment, self.current_step,
                )
            except Exception as exc:
                self._record_intervention(InterventionAudit(
                    step=self.current_step,
                    intervention_id=intervention.id,
                    kind=intervention.kind,
                    target=intervention.target,
                    dose=intervention.dose,
                    params=dict(intervention.params),
                    status="error",
                    result=None,
                    error=f"{type(exc).__name__}: {exc}",
                ))
                raise
            self._record_intervention(InterventionAudit(
                step=self.current_step,
                intervention_id=intervention.id,
                kind=intervention.kind,
                target=intervention.target,
                dose=intervention.dose,
                params=dict(intervention.params),
                status="applied",
                result=result,
            ))

    def add_hook(self, stage: str, func: Callable) -> None:
        if stage not in self.hooks:
            raise ValueError(
                f"未知的 hook stage: {stage!r}；可用阶段：{list(HOOK_STAGES)}"
            )
        self.hooks[stage].append(func)

    def _run_hooks(self, stage: str) -> None:
        for hook in self.hooks.get(stage, []):
            hook(self)

    def _effective_params(self) -> dict[str, float]:
        from ..family.family_member import DEFAULT_PARAMS, validate_dt_months

        params = dict(DEFAULT_PARAMS)
        params.update(getattr(self.environment, "params", None) or {})
        validate_dt_months(params.get("dt_months", 1.0))
        return params

    def _refresh_susceptibility(self, params: dict[str, float]) -> None:
        """在记录初始状态前按当前有效参数刷新易感性。"""
        for agent in self.environment.get_agents():
            refresh = getattr(agent, "refresh_susceptibility", None)
            if callable(refresh):
                refresh(params)

    def _prepare_influence(self, params: dict[str, float]) -> None:
        """在步进前预计算各家庭成员的"本步接受影响量"。

        必要性：影响量依赖同一步内其它成员的状态。若在各成员 ``step()`` 里边算边用，
        结果会取决于调度顺序（后更新者读到已被更新的兄弟状态）。预计算把影响量固定为
        **步初状态**的函数，使机制与调度顺序解耦，也让效果与"同步更新"一致。

        年龄在预计算前由调度器推进，因此易感性与成年判定使用本步记录一致的年龄。
        候选量先写入 state 供 ``post_influence`` / ``pre_agent_step`` hooks 读取与
        修改，在 hooks 结束后同步为内部待应用值并清空 state；只有本步实际被调度
        激活的成员在 ``step()`` 中应用并写入 ``influence_received``，未激活成员的
        记录保持 0。

        本方法单独成层，是为了让 core 不必了解 family 层的机制细节：它只调用
        环境暴露的钩子，没有家庭时自动跳过。
        """
        from ..family.influence import prepare_received_influence

        for agent in self.environment.get_agents():
            members = getattr(agent, "members", None)
            if not isinstance(members, dict) or not members:
                continue
            for member in members.values():
                member._pending_influence_received = None
                member.set_state_value("influence_received", 0.0)
            pending = prepare_received_influence(agent, params, rng=self.environment.rng)
            for member in members.values():
                # 候选量放回 state：post_influence / pre_agent_step hooks 可读取或修改
                member.set_state_value("influence_received", float(pending.get(member.id, 0.0)))

    def _freeze_pending_influence(self) -> None:
        """在 hook 阶段结束后冻结（可能被 hook 修改过的）影响量并复位 state。"""
        for agent in self.environment.get_agents():
            members = getattr(agent, "members", None)
            if not isinstance(members, dict):
                continue
            for member in members.values():
                value = member.get_state_value("influence_received", 0.0)
                member._pending_influence_received = float(value or 0.0)
                member.set_state_value("influence_received", 0.0)

    def _prepare_household_economics(self, params: dict[str, float]) -> None:
        """按步初成员收入预计算家庭总收入和成员共享的经济压力。"""
        for agent in self.environment.get_agents():
            members = getattr(agent, "members", None)
            if not isinstance(members, dict):
                continue
            update = getattr(agent, "update_economic_state", None)
            if callable(update):
                update(params)
                agent._economics_precomputed_for_step = True

    def step(self) -> None:
        # 入口先校验参数（尤其 dt_months），避免记录/状态发生一半才失败。
        initial_params = self._effective_params()
        # 首个步进（或 reset 之后）先落盘初始状态，使时间轴从 0 开始
        if self._needs_initial_recording:
            self._needs_initial_recording = False
            self._refresh_susceptibility(initial_params)
            self._record_all()
        self._run_hooks("pre_step")
        self._run_hooks("pre_interventions")
        self._apply_interventions()
        self._run_hooks("post_interventions")
        # 年龄先于步前预计算推进：影响判定/易感性与本步记录使用同一时点年龄。
        self.scheduler.advance_time(self.environment)
        self._run_hooks("pre_influence")
        self._prepare_influence(self._effective_params())
        self._run_hooks("post_influence")
        self._prepare_household_economics(self._effective_params())
        self._run_hooks("pre_agent_step")
        self._freeze_pending_influence()
        self.scheduler.step(self.environment, advance=False)
        for agent in self.environment.get_agents():
            if hasattr(agent, "_economics_precomputed_for_step"):
                agent._economics_precomputed_for_step = False
            members = getattr(agent, "members", None)
            if isinstance(members, dict):
                for member in members.values():
                    if hasattr(member, "_pending_influence_received"):
                        member._pending_influence_received = None
        self._run_hooks("post_agent_step")
        self._record_all()
        self._run_hooks("post_step")
        self.current_step += 1

    def run(self, steps: int) -> None:
        for _ in range(steps):
            self.step()

    def run_until(self, condition: Callable[[Environment], bool], max_steps: int = 1000) -> None:
        for _ in range(max_steps):
            if condition(self.environment):
                break
            self.step()

    def reset(self) -> None:
        """仅清空记录器，不是完整重跑。

        R0 D5（0.1.x）：本方法 **不重置 Scheduler 时钟、不回滚智能体状态**，
        只清空记录历史并将环境时间置零。需要从初始状态重新运行时，请新建
        :class:`Simulation` 与智能体，而不是调用 reset。
        """
        self.environment.time = 0
        self.current_step = 0
        self._needs_initial_recording = self.record_initial
        for recorder in self.recorders:
            recorder.reset()

    def get_results(self) -> dict[str, Any]:
        return {
            "steps": self.current_step,
            "environment": self.environment.get_global_state(),
            "recordings": [r.get_data() for r in self.recorders],
        }
